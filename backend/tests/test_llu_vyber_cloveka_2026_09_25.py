"""LibreLinkUp — výběr člověka (INT01, Q16 B, 🆕NEW06) — 25. 9. 2026.

ROZHODNUTÍ MAJITELE (ROZHODNUTI-FINAL.md, Q16 🔁 B):
    *„při připojení LLU účtu se zeptat ‚koho sledovat?', pak brát vždy jen toho
    (uložené patient_id se nikdy nepřepíše jiným); zmizí-li ze seznamu ⇒ data se
    přestanou brát a appka to řekne."*

CO BYLO ŠPATNĚ (před opravou)
-----------------------------
Jeden LLU účet umí sledovat VÍC lidí (rodič sleduje dítě, kamaráda …).
Poller bral z ``/llu/connections`` vždycky ``data[0]`` a KAŽDÝ tik tím
přepsal uložené ``patient_id``. Stačilo, aby Abbott prohodil pořadí, a do
``glucose_readings`` uživatele tekla glykémie CIZÍHO člověka — včetně alarmů.

Modelová situace z otázek: Abbott vrátí ``[kamarád 3,2, ty 9,0]``, uložené
``patient_id`` = ty ⇒ do DB smí jít jen 9,0.

Test jde přes SKUTEČNÝ poller (včetně skutečného ``_get_connections``) —
podvržená je jen HTTP vrstva Abbottu (``httpx.MockTransport``) — a přes
SKUTEČNÝ ``HTTPException`` handler v ``main.py`` (kontrakt pro mobil V1-B).
"""
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from config import settings
from models.glucose_reading import GlucoseReading
from models.libre_connection import LibreConnection
from services import libre_link_up_poller as llu

FERNET_KEY = Fernet.generate_key().decode()

TY = "11111111-aaaa-4bbb-8ccc-000000000001"
KAMARAD = "22222222-aaaa-4bbb-8ccc-000000000002"
ZMIZELY = "33333333-aaaa-4bbb-8ccc-000000000003"


def _now() -> datetime:
    # ⛔ Žádné pevné datum (viz test_libre_poller_no_sensor_2026_08.py) —
    # poller se ptá skutečných hodin.
    return datetime.now(timezone.utc)


def _person(pid: str, first: str, last: str, mmol: float) -> dict:
    ts = (_now() - timedelta(minutes=1)).replace(microsecond=0).isoformat()
    return {
        "patientId": pid,
        "firstName": first,
        "lastName": last,
        "sensor": {"sn": f"SN-{pid[:4]}",
                   "a": int((_now() - timedelta(days=2)).timestamp())},
        "glucoseMeasurement": {"Value": mmol, "GlucoseUnits": 0, "Timestamp": ts},
    }


class _FakeAbbott:
    """Podvržený LibreLinkUp cloud: login + /connections + /graph."""

    def __init__(self, people: list[dict]):
        self.people = people
        self.graph_calls: list[str] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/llu/auth/login":
            return httpx.Response(200, json={"data": {
                "authTicket": {"token": "tok", "expires": _now().timestamp() + 3600},
                "user": {"id": "user-1"},
            }})
        if path == "/llu/connections":
            return httpx.Response(200, json={"data": self.people})
        if path.startswith("/llu/connections/") and path.endswith("/graph"):
            pid = path.split("/")[3]
            self.graph_calls.append(pid)
            person = next((p for p in self.people if p["patientId"] == pid), None)
            if person is None:
                return httpx.Response(404, json={})
            return httpx.Response(200, json={"data": {
                "connection": {
                    "patientId": pid,
                    "glucoseMeasurement": person["glucoseMeasurement"],
                },
                "graphData": [],
            }})
        return httpx.Response(404, json={})


@pytest.fixture
def abbott(monkeypatch):
    """Nasměruje httpx klienta POLLERU na podvržený Abbott."""
    state = {"fake": _FakeAbbott([])}
    real_client = httpx.AsyncClient

    def _factory(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(state["fake"].handler)
        return real_client(*args, **kwargs)

    monkeypatch.setattr(llu.httpx, "AsyncClient", _factory)
    monkeypatch.setattr(settings, "credentials_encryption_key", FERNET_KEY)
    llu._auth_cache.clear()
    llu._patient_state.clear() if hasattr(llu, "_patient_state") else None

    def _set(people):
        state["fake"] = _FakeAbbott(people)
        return state["fake"]

    yield _set
    llu._auth_cache.clear()
    if hasattr(llu, "_patient_state"):
        llu._patient_state.clear()


async def _stored_connection(db, user_id: int, patient_id):
    poller = llu.LibreLinkUpPoller(db, FERNET_KEY)
    conn = LibreConnection(
        user_id=user_id,
        enc_email=poller._encrypt("rodic@example.test"),
        enc_password=poller._encrypt("x"),
        region="api-eu.libreview.io",
        patient_id=patient_id,
        is_active=True,
    )
    db.add(conn)
    await db.flush()
    return poller, conn


async def _values(db, user_id: int) -> list[float]:
    res = await db.execute(
        select(GlucoseReading.value).where(GlucoseReading.user_id == user_id)
    )
    return sorted(round(v, 1) for v in res.scalars().all())


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ Poller: bere VŽDY uloženého člověka, nikdy ho nepřepíše
# ═══════════════════════════════════════════════════════════════════════════

async def test_poller_bere_ulozeneho_cloveka_i_kdyz_je_v_seznamu_druhy(
    db, test_user, abbott
):
    """⭐ Modelová situace Q16: [kamarád 3,2, ty 9,0], uložené = ty ⇒ 9,0."""
    fake = abbott([
        _person(KAMARAD, "Karel", "Novák", 3.2),
        _person(TY, "Jana", "Černá", 9.0),
    ])
    poller, conn = await _stored_connection(db, test_user.id, TY)

    res = await poller.sync_from_db(test_user.id)

    assert res["status"] == "ok", res
    assert fake.graph_calls == [TY], "graf se musí stahovat pro ULOŽENÉHO člověka"
    assert await _values(db, test_user.id) == [9.0], (
        "do glucose_readings smí jít jen glykémie uloženého člověka, ne kamarádova 3,2"
    )
    assert conn.patient_id == TY, "uložené patient_id se NIKDY nepřepíše jiným"


async def test_poller_zmizely_clovek_nebere_nic_a_hlasi_patient_missing(
    db, test_user, abbott
):
    """⭐ Uložený člověk v seznamu není ⇒ nic se neuloží + status patient_missing."""
    fake = abbott([
        _person(KAMARAD, "Karel", "Novák", 3.2),
        _person(TY, "Jana", "Černá", 9.0),
    ])
    poller, conn = await _stored_connection(db, test_user.id, ZMIZELY)

    res = await poller.sync_from_db(test_user.id)

    assert res["status"] == "patient_missing", res
    assert res.get("patients_count") == 2
    assert fake.graph_calls == [], "cizí graf se nesmí ani stáhnout"
    assert await _values(db, test_user.id) == []
    assert conn.patient_id == ZMIZELY, "uložené ID se nepřepíše ani když chybí"
    # appka to řekne: stav je vidět v /status (viz test níž přes API)
    assert llu.patient_state(test_user.id)["status"] == "patient_missing"


async def test_legacy_jeden_clovek_ktery_sedi_je_beze_zmeny(db, test_user, abbott):
    fake = abbott([_person(TY, "Jana", "Černá", 9.0)])
    poller, conn = await _stored_connection(db, test_user.id, TY)

    res = await poller.sync_from_db(test_user.id)

    assert res["status"] == "ok"
    assert fake.graph_calls == [TY]
    assert await _values(db, test_user.id) == [9.0]
    assert llu.patient_state(test_user.id) == {
        "status": "ok", "patients_count": 1,
        "checked_at": llu.patient_state(test_user.id)["checked_at"],
    }


async def test_legacy_bez_ulozeneho_id_a_jeden_clovek_si_ho_prevezme(
    db, test_user, abbott
):
    abbott([_person(TY, "Jana", "Černá", 9.0)])
    poller, conn = await _stored_connection(db, test_user.id, None)

    res = await poller.sync_from_db(test_user.id)

    assert res["status"] == "ok"
    assert conn.patient_id == TY
    assert await _values(db, test_user.id) == [9.0]


async def test_legacy_bez_ulozeneho_id_a_vic_lidi_nehada(db, test_user, abbott):
    """Bez uloženého ID a se 2 lidmi se NEHÁDÁ ``data[0]`` — čeká se na volbu."""
    fake = abbott([
        _person(KAMARAD, "Karel", "Novák", 3.2),
        _person(TY, "Jana", "Černá", 9.0),
    ])
    poller, conn = await _stored_connection(db, test_user.id, None)

    res = await poller.sync_from_db(test_user.id)

    assert res["status"] == "patient_selection_required", res
    assert fake.graph_calls == []
    assert await _values(db, test_user.id) == []
    assert conn.patient_id is None


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐ API /libre/connect — kontrakt pro mobil (přes skutečný handler main.py)
# ═══════════════════════════════════════════════════════════════════════════

async def _row(db, user_id):
    res = await db.execute(
        select(LibreConnection).where(LibreConnection.user_id == user_id)
    )
    return res.scalar_one_or_none()


async def test_connect_se_dvema_lidmi_bez_volby_vrati_409_se_seznamem(
    client, db, test_user, auth_headers, abbott
):
    """⭐ 2 lidé bez volby ⇒ 409 ``LLU_MULTIPLE_PATIENTS`` + seznam; nic se neuloží."""
    abbott([
        _person(KAMARAD, "Karel", "Novák", 3.2),
        _person(TY, "Jana", "Černá", 9.0),
    ])

    r = await client.post("/api/v1/libre/connect", headers=auth_headers, json={
        "email": "rodic@example.test", "password": "x",
    })

    assert r.status_code == 409, r.text
    body = r.json()
    assert body["error"] == "LLU_MULTIPLE_PATIENTS"
    assert body["status_code"] == 409
    assert isinstance(body["message"], str) and body["message"]
    assert body["patients"] == [
        {"patient_id": KAMARAD, "initials": "K. N."},
        {"patient_id": TY, "initials": "J. Č."},
    ]
    # celé jméno z Abbottu do odpovědi nejde (jen iniciály)
    assert "Karel" not in r.text and "Novák" not in r.text
    assert await _row(db, test_user.id) is None


async def test_connect_se_zvolenym_clovekem_ulozi_jeho_patient_id(
    client, db, test_user, auth_headers, abbott
):
    """⭐ S volbou ⇒ 200 a uloží se ZVOLENÝ člověk (ne první v seznamu)."""
    abbott([
        _person(KAMARAD, "Karel", "Novák", 3.2),
        _person(TY, "Jana", "Černá", 9.0),
    ])

    r = await client.post("/api/v1/libre/connect", headers=auth_headers, json={
        "email": "rodic@example.test", "password": "x", "patient_id": TY,
    })

    assert r.status_code == 200, r.text
    row = await _row(db, test_user.id)
    assert row is not None and row.patient_id == TY


async def test_connect_se_zvolenym_ktery_v_uctu_neni_vrati_422(
    client, db, test_user, auth_headers, abbott
):
    abbott([_person(TY, "Jana", "Černá", 9.0)])

    r = await client.post("/api/v1/libre/connect", headers=auth_headers, json={
        "email": "rodic@example.test", "password": "x", "patient_id": ZMIZELY,
    })

    assert r.status_code == 422, r.text
    body = r.json()
    assert body["error"] == "LLU_PATIENT_NOT_FOUND"
    assert body["status_code"] == 422
    assert body["patients"] == [{"patient_id": TY, "initials": "J. Č."}]
    assert await _row(db, test_user.id) is None


async def test_connect_s_jednim_clovekem_bez_volby_funguje_jako_dnes(
    client, db, test_user, auth_headers, abbott
):
    abbott([_person(TY, "Jana", "Černá", 9.0)])

    r = await client.post("/api/v1/libre/connect", headers=auth_headers, json={
        "email": "rodic@example.test", "password": "x",
    })

    assert r.status_code == 200, r.text
    assert (await _row(db, test_user.id)).patient_id == TY


async def test_connect_patient_id_mimo_tvar_neprojde_validaci(
    client, test_user, auth_headers, abbott
):
    """patient_id jde do URL cesty (/connections/{id}/graph) ⇒ jen [A-Za-z0-9-]."""
    abbott([_person(TY, "Jana", "Černá", 9.0)])

    r = await client.post("/api/v1/libre/connect", headers=auth_headers, json={
        "email": "rodic@example.test", "password": "x", "patient_id": "../admin",
    })

    assert r.status_code == 422


async def test_status_rekne_patient_missing(
    client, db, test_user, auth_headers, abbott
):
    """„…zmizí-li ze seznamu ⇒ data se přestanou brát a appka to ŘEKNE." (Q16)"""
    abbott([_person(KAMARAD, "Karel", "Novák", 3.2)])
    poller, _ = await _stored_connection(db, test_user.id, ZMIZELY)
    await poller.sync_from_db(test_user.id)

    r = await client.get("/api/v1/libre/status", headers=auth_headers)

    assert r.status_code == 200, r.text
    body = r.json()
    assert body["connected"] is True
    assert body["patient_id"] == ZMIZELY
    assert body["patient_status"] == "patient_missing"
    assert body["patients_count"] == 1
