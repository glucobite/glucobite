"""Životnost CGM senzoru — serverová záloha sessions (`/api/v1/sensors/sessions`).

Kryje tři věci, na kterých stojí feature (návrh
``docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md``):

1. **SYNC** — upsert je idempotentní dle ``client_session_id``, chybějící
   session se NEMAŽE, tombstone jde jen explicitním DELETE. To je celý smysl
   serverové tabulky: po výměně telefonu se session obnoví (secure storage se
   nepřenáší).
2. **PER-USER IZOLACE** — B nikdy nevidí ani nesmaže session uživatele A
   (vzor ``tests/test_multiuser_isolation.py``).
3. **DETEKCE Z LLU** — ``/sessions/detected`` jen NAVRHUJE (nic nezakládá)
   a pozná, že aktivaci už máme zaznamenanou.

⚠️ Vyžaduje PostgreSQL (conftest) — v ``--noconftest`` běhu se nesbírá.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

from models.libre_connection import LibreConnection
from models.sensor_session import SensorSession
from models.user import User
from utils.security import hash_password

_PW = "SenzorTest123!"
_PATH = "/api/v1/sensors/sessions"


@pytest_asyncio.fixture
async def sensor_user_a(db) -> User:
    u = User(
        email="sensor_a@glucobite.local", username="sensor_user_a",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def sensor_user_b(db) -> User:
    u = User(
        email="sensor_b@glucobite.local", username="sensor_user_b",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, f"login {email} failed: {r.text}"
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _payload(client_session_id: str, *, started_at=None, days: int = 15, **kw) -> dict:
    started = started_at or (datetime.now(timezone.utc) - timedelta(days=3))
    body = {
        "client_session_id": client_session_id,
        "started_at": started.isoformat(),
        "expected_duration_days": days,
        "sensor_type": "libre2plus",
        "source": "manual",
    }
    body.update(kw)
    return body


# ── SYNC ────────────────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_put_creates_and_get_returns_countdown(client, sensor_user_a):
    """Založení session → GET vrací odpočet zbývajících dní.

    ⚠️ ⛔ NENÍ TO CHYBA VÝPOČTU (prošetřeno 2026-09-10).
    ``remaining_days`` je ZÁMĚRNĚ **floor** celých 24h bloků
    (``services/sensor_lifetime.py``: „appka radši řekne zbývá 1 den než 2",
    podle toho si člověk balí náhradní senzor). Test ale posílal začátek
    ``now − 3 d`` na PŘESNÉ hraně: server si své ``now`` bere o pár desítek
    milisekund POZDĚJI, takže zbývalo ``12 d − 40 ms`` → floor = **11**.
    Tenhle test tedy soutěžil sám se sebou a prohrával vždycky.
    ⭐ Proto si bere hodinu rezervy — chráněná vlastnost je „odpočet sedí",
    ⛔ ne „přesně na milisekundu na přechodu mezi 11 a 12".
    """
    h = await _login(client, sensor_user_a.email)
    cid = str(uuid.uuid4())
    started = datetime.now(timezone.utc) - timedelta(days=3) + timedelta(hours=1)

    r = await client.put(
        _PATH, json={"sessions": [_payload(cid, started_at=started, days=15)]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert len(body) == 1
    assert body[0]["client_session_id"] == cid
    assert body[0]["remaining_days"] == 12
    assert body[0]["state"] == "ok"

    g = await client.get(_PATH, headers=h)
    assert g.status_code == 200
    rows = g.json()
    assert len(rows) == 1
    assert rows[0]["expected_duration_days"] == 15
    assert rows[0]["overdue_days"] == 0


@pytest.mark.asyncio
async def test_overdue_session_is_still_returned(client, sensor_user_a):
    """PŘETEČENÍ: senzor běží déle, než měl → server ho DÁL vrací se `overdue`.

    Kdyby ho skryl, karta na dashboardu by zmizela a uživatel by netušil, že
    má neaktuální záznam (pravidlo pozitivní detekce).

    ⚠️ Táž hrana jako výš, jen z druhé strany: ``overdue_days`` je **ceil**
    (upozornit dřív, ne později). Začátek ``now − 18 d`` znamenal překročení
    ``3 d + pár ms`` → ceil = **4**. Hodina rezervy to drží na pevných 3.
    """
    h = await _login(client, sensor_user_a.email)
    cid = str(uuid.uuid4())
    started = datetime.now(timezone.utc) - timedelta(days=18) + timedelta(hours=1)
    r = await client.put(
        _PATH, json={"sessions": [_payload(cid, started_at=started, days=15)]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()[0]["state"] == "overdue"
    assert r.json()[0]["overdue_days"] == 3

    g = await client.get(_PATH, headers=h)
    assert [row["client_session_id"] for row in g.json()] == [cid]


@pytest.mark.asyncio
async def test_put_is_idempotent(client, sensor_user_a):
    """Opakovaný PUT téže session nevytvoří duplicitu (klíč = client_session_id)."""
    h = await _login(client, sensor_user_a.email)
    cid = str(uuid.uuid4())
    payload = {"sessions": [_payload(cid)]}
    for _ in range(3):
        r = await client.put(_PATH, json=payload, headers=h)
        assert r.status_code == 200, r.text
    g = await client.get(_PATH, headers=h)
    assert len(g.json()) == 1


@pytest.mark.asyncio
async def test_put_does_not_delete_missing_sessions(client, sensor_user_a):
    """Session, která v těle CHYBÍ, se nemaže — jinak by zkrácený push
    po nedokončené obnově smazal historii výměn."""
    h = await _login(client, sensor_user_a.email)
    old, new = str(uuid.uuid4()), str(uuid.uuid4())
    await client.put(_PATH, json={"sessions": [_payload(old)]}, headers=h)
    await client.put(_PATH, json={"sessions": [_payload(new)]}, headers=h)
    g = await client.get(_PATH, headers=h)
    assert {row["client_session_id"] for row in g.json()} == {old, new}


@pytest.mark.asyncio
async def test_delete_is_tombstone_and_hidden_from_get(client, sensor_user_a):
    h = await _login(client, sensor_user_a.email)
    cid = str(uuid.uuid4())
    await client.put(_PATH, json={"sessions": [_payload(cid)]}, headers=h)
    d = await client.delete(f"{_PATH}/{cid}", headers=h)
    assert d.status_code == 204
    g = await client.get(_PATH, headers=h)
    assert g.json() == []
    # Opakovaný DELETE = no-op (idempotentní).
    assert (await client.delete(f"{_PATH}/{cid}", headers=h)).status_code == 204


@pytest.mark.asyncio
async def test_absurd_duration_is_clamped_not_500(client, sensor_user_a):
    """Nesmyslná délka projde validací jako 422 (mimo rozsah) — nikdy 500."""
    h = await _login(client, sensor_user_a.email)
    r = await client.put(
        _PATH, json={"sessions": [_payload(str(uuid.uuid4()), days=0)]}, headers=h
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_unknown_source_normalized_instead_of_422(client, sensor_user_a):
    """Neznámý `source` se znormalizuje na 'manual' — PUT nesmí spadnout,
    jinak by starší/novější klient přišel o zálohu session."""
    h = await _login(client, sensor_user_a.email)
    r = await client.put(
        _PATH,
        json={"sessions": [_payload(str(uuid.uuid4()), source="z_budoucnosti")]},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()[0]["source"] == "manual"


@pytest.mark.asyncio
async def test_ended_session_is_archived_not_counted(client, sensor_user_a):
    h = await _login(client, sensor_user_a.email)
    cid = str(uuid.uuid4())
    started = datetime.now(timezone.utc) - timedelta(days=20)
    ended = started + timedelta(days=15)
    r = await client.put(
        _PATH,
        json={
            "sessions": [
                _payload(cid, started_at=started, days=15, ended_at=ended.isoformat())
            ]
        },
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()[0]["state"] == "ended"


# ── PER-USER IZOLACE ────────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_sessions_are_isolated_between_users(
    client, sensor_user_a, sensor_user_b
):
    ha = await _login(client, sensor_user_a.email)
    hb = await _login(client, sensor_user_b.email)
    cid_a = str(uuid.uuid4())
    await client.put(_PATH, json={"sessions": [_payload(cid_a)]}, headers=ha)

    # B nevidí nic
    gb = await client.get(_PATH, headers=hb)
    assert gb.status_code == 200
    assert gb.json() == []
    assert cid_a not in gb.text


@pytest.mark.asyncio
async def test_user_cannot_delete_foreign_session(
    client, db, sensor_user_a, sensor_user_b
):
    """B podstrčí client_session_id uživatele A → 204 (no-op), řádek A žije."""
    ha = await _login(client, sensor_user_a.email)
    hb = await _login(client, sensor_user_b.email)
    cid_a = str(uuid.uuid4())
    await client.put(_PATH, json={"sessions": [_payload(cid_a)]}, headers=ha)

    d = await client.delete(f"{_PATH}/{cid_a}", headers=hb)
    assert d.status_code == 204  # žádné prozrazení existence cizí session

    ga = await client.get(_PATH, headers=ha)
    assert [row["client_session_id"] for row in ga.json()] == [cid_a]

    row = (
        await db.execute(
            select(SensorSession).where(
                SensorSession.user_id == sensor_user_a.id,
                SensorSession.client_session_id == cid_a,
            )
        )
    ).scalar_one()
    assert row.is_deleted is False


@pytest.mark.asyncio
async def test_same_client_id_for_two_users_does_not_collide(
    client, sensor_user_a, sensor_user_b
):
    """Stejné UUID u dvou uživatelů = dva NEZÁVISLÉ řádky (unique je per user)."""
    ha = await _login(client, sensor_user_a.email)
    hb = await _login(client, sensor_user_b.email)
    cid = str(uuid.uuid4())
    ra = await client.put(
        _PATH, json={"sessions": [_payload(cid, days=15)]}, headers=ha
    )
    rb = await client.put(
        _PATH, json={"sessions": [_payload(cid, days=10)]}, headers=hb
    )
    assert ra.status_code == 200 and rb.status_code == 200
    assert (await client.get(_PATH, headers=ha)).json()[0][
        "expected_duration_days"
    ] == 15
    assert (await client.get(_PATH, headers=hb)).json()[0][
        "expected_duration_days"
    ] == 10


@pytest.mark.asyncio
async def test_endpoints_require_auth(client):
    assert (await client.get(_PATH)).status_code in (401, 403)
    assert (await client.put(_PATH, json={"sessions": []})).status_code in (401, 403)
    assert (await client.get(f"{_PATH}/detected")).status_code in (401, 403)


# ── DETEKCE Z LIBRELINKUP ───────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_detected_without_libre_connection(client, sensor_user_a):
    h = await _login(client, sensor_user_a.email)
    r = await client.get(f"{_PATH}/detected", headers=h)
    assert r.status_code == 200
    assert r.json()["available"] is False
    assert r.json()["reason"] == "no_libre_connection"


@pytest.mark.asyncio
async def test_detected_offers_activation_and_marks_tracked(
    client, db, sensor_user_a
):
    """LLU zná sérium + čas aktivace → nabídneme ho; po založení session
    už se neptáme znovu (`already_tracked`). NIC se přitom nezakládá samo."""
    activated = datetime.now(timezone.utc) - timedelta(days=2)
    db.add(
        LibreConnection(
            user_id=sensor_user_a.id,
            enc_email="enc", enc_password="enc",
            sensor_serial="SN-TEST-1",
            sensor_activated_at=activated,
        )
    )
    await db.flush()

    h = await _login(client, sensor_user_a.email)
    r = await client.get(f"{_PATH}/detected", headers=h)
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["available"] is True
    assert data["sensor_serial"] == "SN-TEST-1"
    assert data["already_tracked"] is False
    assert data["suggested_duration_days"] == 15

    # Detekce sama nic nezaložila.
    assert (await client.get(_PATH, headers=h)).json() == []

    # Uživatel návrh POTVRDÍ → session se založí a už se nenabízí.
    await client.put(
        _PATH,
        json={
            "sessions": [
                _payload(
                    str(uuid.uuid4()),
                    started_at=activated,
                    days=15,
                    source="auto_llu",
                    sensor_serial="SN-TEST-1",
                )
            ]
        },
        headers=h,
    )
    r2 = await client.get(f"{_PATH}/detected", headers=h)
    assert r2.json()["already_tracked"] is True


@pytest.mark.asyncio
async def test_detected_not_muted_by_concurrent_dexcom(client, db, sensor_user_a):
    """SOUBĚŽNÉ SENZORY: běžící Dexcom nesmí umlčet detekci Libre.

    Shoda „už to mám" podle ČASU má okno 12 h. Kdyby se dívala i na senzory
    jiné rodiny, stačilo by nasadit Dexcom pár hodin před Librem a banner
    „LibreLinkUp hlásí senzor" by se uživateli nikdy neukázal — tedy by mu
    o druhém senzoru appka mlčela.
    """
    activated = datetime.now(timezone.utc) - timedelta(days=2)
    db.add(
        LibreConnection(
            user_id=sensor_user_a.id,
            enc_email="enc", enc_password="enc",
            sensor_serial="SN-LIBRE-9",
            sensor_activated_at=activated,
        )
    )
    await db.flush()
    h = await _login(client, sensor_user_a.email)

    # Dexcom nasazený 3 h před Librem (jiné sérium, jiná rodina).
    await client.put(
        _PATH,
        json={
            "sessions": [
                _payload(
                    str(uuid.uuid4()),
                    started_at=activated - timedelta(hours=3),
                    days=10,
                    sensor_type="dexcom_one_plus",
                    sensor_serial="SN-DEX-1",
                )
            ]
        },
        headers=h,
    )

    r = await client.get(f"{_PATH}/detected", headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["already_tracked"] is False, "Dexcom umlčel detekci Libre"


@pytest.mark.asyncio
async def test_two_sessions_run_concurrently_each_with_own_countdown(
    client, sensor_user_a
):
    """Dvě session bez `ended_at` naráz — každá si počítá SVOU životnost.

    Server žádné omezení „jen jedna aktivní" nemá a mít nesmí: uživatel nosí
    Libre (15 dní) a Dexcom (10 dní) zároveň.

    ⚠️ Hodina rezervy ze stejného důvodu jako u
    ``test_put_creates_and_get_returns_countdown`` — ``remaining_days`` je
    floor 24h bloků, takže přesná hrana ``now − 3 d`` dá o den míň.
    """
    h = await _login(client, sensor_user_a.email)
    started = datetime.now(timezone.utc) - timedelta(days=3) + timedelta(hours=1)

    r = await client.put(
        _PATH,
        json={
            "sessions": [
                _payload(str(uuid.uuid4()), started_at=started, days=15),
                _payload(
                    str(uuid.uuid4()),
                    started_at=started,
                    days=10,
                    sensor_type="dexcom_one_plus",
                ),
            ]
        },
        headers=h,
    )
    assert r.status_code == 200, r.text

    rows = (await client.get(_PATH, headers=h)).json()
    assert len(rows) == 2
    assert all(row["ended_at"] is None for row in rows)
    by_type = {row["sensor_type"]: row for row in rows}
    assert by_type["libre2plus"]["remaining_days"] == 12
    assert by_type["dexcom_one_plus"]["remaining_days"] == 7
    assert (
        by_type["libre2plus"]["ends_at"] != by_type["dexcom_one_plus"]["ends_at"]
    )


@pytest.mark.asyncio
async def test_detected_without_activation_timestamp(client, db, sensor_user_a):
    """Bez `sensor.a` z Abbottu nelze start odvodit → ruční zadání."""
    db.add(
        LibreConnection(
            user_id=sensor_user_a.id,
            enc_email="enc", enc_password="enc",
            sensor_serial="SN-NO-A",
        )
    )
    await db.flush()
    h = await _login(client, sensor_user_a.email)
    r = await client.get(f"{_PATH}/detected", headers=h)
    assert r.json()["available"] is False
    assert r.json()["reason"] == "no_activation_timestamp"


@pytest.mark.asyncio
async def test_detected_is_user_scoped(client, db, sensor_user_a, sensor_user_b):
    """Senzor uživatele A se NIKDY nenabídne uživateli B."""
    db.add(
        LibreConnection(
            user_id=sensor_user_a.id,
            enc_email="enc", enc_password="enc",
            sensor_serial="SN-ONLY-A",
            sensor_activated_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
    )
    await db.flush()
    hb = await _login(client, sensor_user_b.email)
    r = await client.get(f"{_PATH}/detected", headers=hb)
    assert r.json()["available"] is False
    assert "SN-ONLY-A" not in r.text
