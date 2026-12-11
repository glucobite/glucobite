"""V2b-A2 — přestavba historie jídla (C04, NEW16, NEW17, NEW18, V2a-2).

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md)
-------------------------------------------------------------------------
* **Q4 A 🔁** — *„přezkoumat celou databázi až do začátku a celé to přestavět …
  cron job jednou týdně … a po každé změně jídla přestavět, případně při
  naskenování pera"*.
* **Q13 A** — chyba přepočtu ⛔ nesmí shodit uložení dávky/jídla.
* **DK3** — prostřik nevstupuje nikam (ani přestavbou se nevrátí).
* **V2a-2** (PREDAT.md) — oprava dávky ⇒ přestavět; (od)značení prostřiku ⇒
  znovu napárovat jídlo a návrh (pravidla párování beze změny).

Modelová situace ze zadání: svíčková zapsaná ve 12:00, pero naskenované ve
12:10 (6 U). Mobil posílá nejdřív jídla, pak dávky (R2 bod C) ⇒ dnes protokol
oběda dávku nemá. Čísla jsou testovací, ne doporučení dávky.

⭐ Testy označené ⭐ na kódu před opravou SPADLY (viz záznam V2b-A2).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select, text

import services.insulin_service as insulin_service_mod
import services.meal_event_service as meal_event_service_mod
import services.meal_protocol_service as mps
from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol

URL_DAVKY = "/api/v1/insulin/doses/"
URL_JIDLA = "/api/v1/meal-events/"


# ── pomůcky ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _bez_prepoctu_na_pozadi(monkeypatch):
    """Přepočty IOB/AUC/ISF na pozadí (vlastní session) s testem nesouvisí a
    testovací transakci stejně nevidí ⇒ ztlumit (jako test_prostrik_nikam)."""
    import routers.insulin as ri
    from services import recalc_invalidation

    async def _nic(*a, **k):
        return None

    monkeypatch.setattr(ri, "invalidate_after_dose_mutation", _nic, raising=False)
    monkeypatch.setattr(insulin_service_mod, "invalidate_after_dose_mutation", _nic,
                        raising=False)
    monkeypatch.setattr(meal_event_service_mod, "invalidate_after_meal_change", _nic,
                        raising=False)
    monkeypatch.setattr(recalc_invalidation, "schedule_iob_recalc_after_dose_save",
                        lambda *a, **k: None, raising=False)


def _obed(dni_zpet: int = 1) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=12, minute=0, second=0, microsecond=0)


def _polozka(amount, ts, key=None, **kw) -> dict:
    return {
        "amount": amount, "insulin_type": "rapid", "insulin_name": "NovoRapid",
        "timestamp": ts.isoformat(), "source": "novopen6",
        "idempotency_key": key or str(uuid.uuid4()), **kw,
    }


async def _jidlo(db, uid, meal, ts, porce=1.0) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=porce, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _davka(db, uid, key) -> InsulinDose:
    return (await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == uid, InsulinDose.idempotency_key == key
        ).execution_options(populate_existing=True)
    )).scalar_one()


async def _protokol(db, me_id):
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .execution_options(populate_existing=True)
    )).scalars().first()


async def _pocet_protokolu(db, me_id) -> int:
    return int((await db.execute(
        select(func.count(MealProtocol.id)).where(MealProtocol.meal_event_id == me_id)
    )).scalar() or 0)


def _vlastni(p) -> list[float]:
    """Bolusy přiřazené k TOMUTO jídlu (K2-2 B: jen ty smějí do historie)."""
    return [a["amount"] for a in (p.actions or [])
            if a.get("type") == "bolus" and a.get("linked_to") == "this_meal"]


def _porce(p):
    return next(a.get("portions") for a in p.actions if a.get("type") == "meal")


async def _cgm(db, uid, t, hodnota=6.5):
    """Plná 5min křivka 0–240 min v cíli ⇒ vyhodnotitelné a úspěšné jídlo."""
    for m in range(0, 241, 5):
        db.add(GlucoseReading(
            user_id=uid, value=hodnota, timestamp=t + timedelta(minutes=m),
            source="dexcom_share", idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()


# ═══════════════════════════════════════════════════════════════════════════
# 1) C04 — pozdní sken pera, oprava porce
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_c04_svickova_12_00_sken_12_10_protokol_ma_6_u(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Svíčková zapsaná 12:00 (POST /meal-events/, protokol vznikne hned),
    pero naskenované 12:10 (6 U) ⇒ protokol oběda obsahuje 6 U přiřazené
    k tomuto jídlu. Dnes zůstane protokol bez dávky."""
    t = _obed(1)
    r = await client.post(URL_JIDLA, json={
        "meal_id": test_meal.id, "timestamp": t.isoformat(),
        "portion_value": 1.0, "portion_unit": "porce", "source": "mobile",
    }, headers=auth_headers)
    assert r.status_code == 201, r.text
    me_id = r.json()["id"]
    # Stav po uložení jídla v provozu: protokol je sestavený (dnes na pozadí,
    # které testovací transakci nevidí ⇒ sestavit ručně, pokud chybí).
    if await _protokol(db, me_id) is None:
        await mps.build_protocol(db, test_user.id, me_id)
    assert _vlastni(await _protokol(db, me_id)) == []

    k = str(uuid.uuid4())
    r = await client.post(URL_DAVKY, json={"doses": [
        _polozka(6.0, t + timedelta(minutes=10), k),
    ]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    assert (await _davka(db, test_user.id, k)).meal_event_id == me_id

    p = await _protokol(db, me_id)
    assert _vlastni(p) == [6.0], f"protokol musí obsahovat pozdní dávku: {p.actions}"
    assert await _pocet_protokolu(db, me_id) == 1, "přestavba nesmí zdvojit protokol"


@pytest.mark.asyncio
async def test_c04_oprava_porce_1_na_2_prestavi_a_znovu_vyhodnoti(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Oběd zapsaný jako 1 porce, 6 U, vyhodnocený. Oprava porce 1 → 2 ⇒
    protokol má 2 porce (6 U / 2 porce ⇒ 1 porce = 3 U, ne 6 U) a vyhodnocení
    je nové. Dnes se protokol nepřestaví (porce 1, staré vyhodnocení)."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t, porce=1.0)
    await _cgm(db, test_user.id, t)
    db.add(InsulinDose(
        user_id=test_user.id, amount=6.0, insulin_type="rapid",
        insulin_name="NovoRapid", timestamp=t + timedelta(minutes=5),
        source="novopen6", idempotency_key=str(uuid.uuid4()), meal_event_id=me.id,
    ))
    await db.flush()
    await mps.build_protocol(db, test_user.id, me.id)
    p = await _protokol(db, me.id)
    # Staré (zastaralé) vyhodnocení — přestavba ho musí zahodit a spočítat znovu.
    p.outcome_evaluated = True
    p.success = False
    p.success_score = 1.0
    await db.commit()

    r = await client.put(f"{URL_JIDLA}{me.id}", json={"portion_value": 2.0},
                         headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["portion_value"] == 2.0

    p = await _protokol(db, me.id)
    assert _porce(p) == 2.0, f"protokol musí mít novou porci: {p.actions}"
    assert _vlastni(p) == [6.0]
    assert _vlastni(p)[0] / _porce(p) == 3.0  # 1 porce ⇒ 3 U, ne 6 U
    assert p.outcome_evaluated is True and p.success is True, (
        "vyhodnocení musí být nové (plná křivka v cíli ⇒ úspěch)"
    )
    assert p.success_score != 1.0


@pytest.mark.asyncio
async def test_c04_zmena_casu_jidla_prestavi_okno(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Jídlo omylem zapsané 15:00 (dávka 12:05 mimo okno −90 min), oprava
    času na 12:00 ⇒ protokol vidí dávku (přiřazenou ručně). Dnes zůstane
    protokol z 15:00 bez dávky."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t + timedelta(hours=3))
    db.add(InsulinDose(
        user_id=test_user.id, amount=6.0, insulin_type="rapid",
        insulin_name="NovoRapid", timestamp=t + timedelta(minutes=5),
        source="novopen6", idempotency_key=str(uuid.uuid4()), meal_event_id=me.id,
    ))
    await db.flush()
    await mps.build_protocol(db, test_user.id, me.id)
    assert _vlastni(await _protokol(db, me.id)) == []

    r = await client.put(f"{URL_JIDLA}{me.id}", json={"timestamp": t.isoformat()},
                         headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _vlastni(await _protokol(db, me.id)) == [6.0]


# ═══════════════════════════════════════════════════════════════════════════
# 2) V2a-2 — oprava dávky, smazání, vazba, prostřik
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_v2a2_oprava_mnozstvi_update_existing_prestavi(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Oprava dávky z fronty (update_existing) 6 → 4 U ⇒ protokol 4 U.
    Dnes zůstane v historii 6 U."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    k = str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [_polozka(6.0, t + timedelta(minutes=3), k)]},
                      headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    assert _vlastni(await _protokol(db, me.id)) == [6.0]

    r = await client.post(URL_DAVKY, json={"doses": [
        _polozka(4.0, t + timedelta(minutes=3), k, update_existing=True),
    ]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    assert _vlastni(await _protokol(db, me.id)) == [4.0]


@pytest.mark.asyncio
async def test_v2a2_patch_mnozstvi_prestavi(client, auth_headers, db, test_user, test_meal):
    """⭐ PATCH /insulin/doses/{id} amount 6 → 5 U ⇒ protokol 5 U. Dnes 6 U."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    k = str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [_polozka(6.0, t + timedelta(minutes=3), k)]},
                      headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    d = await _davka(db, test_user.id, k)
    r = await client.patch(f"{URL_DAVKY}{d.id}", json={"amount": 5.0}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _vlastni(await _protokol(db, me.id)) == [5.0]


@pytest.mark.asyncio
async def test_v2a2_smazani_davky_prestavi(client, auth_headers, db, test_user, test_meal):
    """⭐ Smazaná dávka zmizí z historie. Dnes v protokolu zůstane."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    k = str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [_polozka(6.0, t + timedelta(minutes=3), k)]},
                      headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    d = await _davka(db, test_user.id, k)
    r = await client.delete(f"{URL_DAVKY}{d.id}", headers=auth_headers)
    assert r.status_code == 204, r.text
    assert _vlastni(await _protokol(db, me.id)) == []


@pytest.mark.asyncio
async def test_v2a2_rucni_prirazeni_davky_prestavi_obe_jidla(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Ruční přesun dávky z oběda na svačinu (PATCH …/link) ⇒ oběd ji ztratí,
    svačina ji získá. Dnes zůstanou oba protokoly staré."""
    t = _obed(1)
    obed = await _jidlo(db, test_user.id, test_meal, t)
    svacina = await _jidlo(db, test_user.id, test_meal, t + timedelta(minutes=50))
    k = str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [_polozka(6.0, t + timedelta(minutes=3), k)]},
                      headers=auth_headers)
    await mps.build_protocol(db, test_user.id, obed.id)
    await mps.build_protocol(db, test_user.id, svacina.id)
    d = await _davka(db, test_user.id, k)
    assert d.meal_event_id == obed.id

    r = await client.patch(f"{URL_DAVKY}{d.id}/link", json={"meal_event_id": svacina.id},
                           headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _vlastni(await _protokol(db, obed.id)) == []
    assert _vlastni(await _protokol(db, svacina.id)) == [6.0]


@pytest.mark.asyncio
async def test_v2a2_oznaceni_prostriku_znovu_naparuje_jidlo_i_navrh(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ 2 U v 11:58 se napárovala na oběd i návrh (jako „první dávka"),
    skutečná 6 U ve 12:02 zůstala volná. Po označení 2 U jako prostřiku se
    oběd i návrh uvolní ⇒ 6 U se na ně napáruje (stejná pravidla párování) a
    historie oběda má 6 U. Dnes zůstane 6 U volná a oběd bez dávky."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    s = BolusSuggestion(user_id=test_user.id, suggested_dose=6.0, current_cgm=7.0,
                        created_at=t - timedelta(minutes=3))
    db.add(s)
    await db.flush()
    k2, k6 = str(uuid.uuid4()), str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [
        _polozka(2.0, t - timedelta(minutes=2), k2, bolus_suggestion_id=s.id),
        _polozka(6.0, t + timedelta(minutes=2), k6),
    ]}, headers=auth_headers)
    assert (await _davka(db, test_user.id, k6)).meal_event_id is None
    await mps.build_protocol(db, test_user.id, me.id)

    r = await client.post(URL_DAVKY, json={"doses": [_polozka(
        2.0, t - timedelta(minutes=2), k2, is_prime=True, update_existing=True,
    )]}, headers=auth_headers)
    assert r.status_code == 201, r.text

    d2 = await _davka(db, test_user.id, k2)
    d6 = await _davka(db, test_user.id, k6)
    assert d2.meal_event_id is None and d2.bolus_suggestion_id is None
    assert d6.meal_event_id == me.id, "uvolněné jídlo se musí znovu napárovat"
    assert d6.bolus_suggestion_id == s.id, "uvolněný návrh se musí znovu napárovat"
    assert _vlastni(await _protokol(db, me.id)) == [6.0]


@pytest.mark.asyncio
async def test_v2a2_odznaceni_prostriku_napáruje_davku(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ 6 U omylem uložená jako prostřik (nenapárovaná), pak odznačená ⇒
    napáruje se na oběd a je v historii. Dnes zůstane volná."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    k = str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [
        _polozka(6.0, t + timedelta(minutes=2), k, is_prime=True),
    ]}, headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    assert _vlastni(await _protokol(db, me.id)) == []

    r = await client.post(URL_DAVKY, json={"doses": [_polozka(
        6.0, t + timedelta(minutes=2), k, is_prime=False, update_existing=True,
    )]}, headers=auth_headers)
    assert r.status_code == 201, r.text
    assert (await _davka(db, test_user.id, k)).meal_event_id == me.id
    assert _vlastni(await _protokol(db, me.id)) == [6.0]


@pytest.mark.asyncio
async def test_v2a2_patch_odznaceni_prostriku_napáruje_davku(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Totéž přes PATCH (is_prime=false)."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    k = str(uuid.uuid4())
    await client.post(URL_DAVKY, json={"doses": [
        _polozka(6.0, t + timedelta(minutes=2), k, is_prime=True),
    ]}, headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    d = await _davka(db, test_user.id, k)
    r = await client.patch(f"{URL_DAVKY}{d.id}", json={"is_prime": False}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["meal_event_id"] == me.id
    assert _vlastni(await _protokol(db, me.id)) == [6.0]


@pytest.mark.asyncio
async def test_prestavba_nevrati_prostrik(client, auth_headers, db, test_user, test_meal):
    """DK3: přestavba po nové dávce nikdy nevloží prostřik do historie."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await client.post(URL_DAVKY, json={"doses": [
        _polozka(2.0, t - timedelta(minutes=2), is_prime=True),
        _polozka(6.0, t + timedelta(minutes=2)),
    ]}, headers=auth_headers)
    p = await _protokol(db, me.id)
    assert p is not None
    assert sorted(a["amount"] for a in p.actions if a.get("type") == "bolus") == [6.0]


# ═══════════════════════════════════════════════════════════════════════════
# 3) Chyba přestavby ⛔ neshodí uložení (Q13 A)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_chyba_prestavby_davka_i_jidlo_ulozene(
    client, auth_headers, db, test_user, test_meal, monkeypatch
):
    async def _boom(*a, **k):
        raise RuntimeError("přestavba spadla")

    monkeypatch.setattr(mps, "build_protocol", _boom)
    uid = test_user.id  # 🪤 test sdílí session s požadavkem; po rollbacku je objekt expired
    t = _obed(1)
    r = await client.post(URL_JIDLA, json={
        "meal_id": test_meal.id, "timestamp": t.isoformat(),
        "portion_value": 1.0, "portion_unit": "porce", "source": "mobile",
    }, headers=auth_headers)
    assert r.status_code == 201, r.text
    me_id = r.json()["id"]

    k = str(uuid.uuid4())
    r = await client.post(URL_DAVKY, json={"doses": [_polozka(6.0, t + timedelta(minutes=10), k)]},
                          headers=auth_headers)
    assert r.status_code == 201, r.text
    assert r.json()["accepted_count"] == 1
    d = await _davka(db, uid, k)
    assert d.amount == 6.0
    d_id = d.id

    r = await client.put(f"{URL_JIDLA}{me_id}", json={"portion_value": 2.0}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["portion_value"] == 2.0

    r = await client.patch(f"{URL_DAVKY}{d_id}", json={"amount": 5.0}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["amount"] == 5.0
    r = await client.patch(f"{URL_DAVKY}{d_id}/link", json={"meal_event_id": None},
                           headers=auth_headers)
    assert r.status_code == 200, r.text
    r = await client.post(f"{URL_JIDLA}{me_id}/duplicate", headers=auth_headers)
    assert r.status_code == 201, r.text
    r = await client.delete(f"{URL_DAVKY}{d_id}", headers=auth_headers)
    assert r.status_code == 204, r.text
    r = await client.delete(f"{URL_JIDLA}{me_id}", headers=auth_headers)
    assert r.status_code == 204, r.text


@pytest.mark.asyncio
async def test_mnoho_jidel_jde_na_pozadi(db, test_user, test_meal, monkeypatch):
    """Nad LIMIT_INLINE zasažených jídel se přestavba neprovádí v požadavku,
    ale naplánuje na pozadí (první import historie pera nezdrží mobil)."""
    from services import meal_protocol_rebuild as mpr

    t = _obed(1)
    for i in range(4):
        await _jidlo(db, test_user.id, test_meal, t + timedelta(minutes=i))
    naplanovano = []
    monkeypatch.setattr(mpr, "LIMIT_INLINE", 2)
    monkeypatch.setattr(mpr, "_na_pozadi", lambda uid, ids, duvod: naplanovano.append(ids))
    v = await mpr.prestav_po_zmene_davky(db, test_user.id, [t])
    assert v is None and len(naplanovano) == 1 and len(naplanovano[0]) == 4


# ═══════════════════════════════════════════════════════════════════════════
# 4) NEW18 — duplicate a /sync/push založí protokol
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_new18_duplicate_zalozi_protokol(client, auth_headers, db, test_user, test_meal):
    """⭐ „Zopakovat jídlo" ⇒ protokol vznikne. Dnes nevznikne vůbec."""
    me = await _jidlo(db, test_user.id, test_meal, _obed(1))
    r = await client.post(f"{URL_JIDLA}{me.id}/duplicate", headers=auth_headers)
    assert r.status_code == 201, r.text
    assert await _protokol(db, r.json()["id"]) is not None


@pytest.mark.asyncio
async def test_new18_sync_push_zalozi_protokol_s_davkou(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ /sync/push: jídlo 12:00 + dávka 12:10 v jednom pushi ⇒ protokol
    existuje a má 6 U. Dnes protokol nevznikne."""
    t = _obed(1)
    k_jidla = str(uuid.uuid4())
    r = await client.post("/api/v1/sync/push/", json={
        "meal_events": [{
            "meal_id": test_meal.id, "idempotency_key": k_jidla,
            "timestamp": t.isoformat(), "portion_value": 1.0,
            "portion_unit": "porce", "source": "mobile",
        }],
        "insulin_doses": [_polozka(6.0, t + timedelta(minutes=10))],
    }, headers=auth_headers)
    assert r.status_code in (200, 201), r.text
    me_id = (await db.execute(select(MealEvent.id).where(
        MealEvent.idempotency_key == k_jidla))).scalar_one()
    p = await _protokol(db, me_id)
    assert p is not None, "push musí založit protokol"
    assert _vlastni(p) == [6.0]


# ═══════════════════════════════════════════════════════════════════════════
# 5) NEW16 — týdenní úloha
# ═══════════════════════════════════════════════════════════════════════════

class _Tovarna:
    """Náhrada ``AsyncSessionLocal`` — vrací testovací session (nezavírá ji)."""

    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *a):
        return False


@pytest.mark.asyncio
async def test_new16_uloha_registrovana_a_hlasi_uspech(db, test_user, test_meal):
    """⭐ Týdenní úloha je v registru dohledu a jeden tik přestaví protokol,
    jehož dávka přišla po sestavení; hlásí úspěch."""
    from tasks import meal_protocol_rebuild_monitor as mon
    from tasks import task_registry as reg

    assert mon.TASK_NAME in reg.EXPECTED_TASKS
    t = _obed(2)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await mps.build_protocol(db, test_user.id, me.id)
    db.add(InsulinDose(
        user_id=test_user.id, amount=6.0, insulin_type="rapid",
        insulin_name="NovoRapid", timestamp=t + timedelta(minutes=10),
        source="novopen6", idempotency_key=str(uuid.uuid4()), meal_event_id=me.id,
    ))
    await db.flush()

    reg.reset_for_tests()
    n = await mon.jeden_tik(session_factory=_Tovarna(db), user_ids=[test_user.id])
    assert n >= 1
    assert _vlastni(await _protokol(db, me.id)) == [6.0]
    zaznam = reg.snapshot()["tasks"][mon.TASK_NAME]
    assert zaznam["success_count"] == 1 and zaznam["error_count"] == 0


@pytest.mark.asyncio
async def test_new16_uloha_hlasi_chybu(db, test_user, monkeypatch):
    from tasks import meal_protocol_rebuild_monitor as mon
    from tasks import task_registry as reg

    async def _boom(*a, **k):
        raise RuntimeError("DB pryč")

    monkeypatch.setattr(mon, "_prestav_vsechny", _boom)
    reg.reset_for_tests()
    await mon.jeden_tik(session_factory=_Tovarna(db))
    zaznam = reg.snapshot()["tasks"][mon.TASK_NAME]
    assert zaznam["error_count"] == 1 and zaznam["success_count"] == 0


def test_new16_uloha_se_startuje_v_main():
    import pathlib

    zdroj = (pathlib.Path(__file__).resolve().parents[1] / "main.py").read_text(encoding="utf-8")
    assert "schedule_meal_protocol_rebuild_monitor" in zdroj


# ═══════════════════════════════════════════════════════════════════════════
# 6) NEW17 — datový skript celé historie
# ═══════════════════════════════════════════════════════════════════════════

async def _scenar_historie(db, uid, meal):
    """Tři staré obědy (40–42 dní ⇒ mimo 14denní okno týdenní úlohy; skript
    jde od prvního jídla):
    A: protokol bez dávky, dávka 6 U přiřazená později (C04),
    B: protokol vůbec neexistuje (5 U přiřazená),
    C: protokol bez dávky, pak prostřik 2 U + 4 U přiřazená — přestavba
       prostřik nesmí vrátit (DK3).
    """
    jidla = []
    for den, davky in ((40, [(6.0, False)]), (41, [(5.0, False)]), (42, [(2.0, True), (4.0, False)])):
        t = _obed(den)
        me = await _jidlo(db, uid, meal, t)
        await _cgm(db, uid, t)
        jidla.append(me)
        if den != 41:
            await mps.build_protocol(db, uid, me.id)
            p = await _protokol(db, me.id)
            p.outcome_evaluated = True
            p.success = False  # staré vyhodnocení, které se musí přepočítat
        for i, (u, prime) in enumerate(davky):
            db.add(InsulinDose(
                user_id=uid, amount=u, insulin_type="rapid", insulin_name="NovoRapid",
                timestamp=t + timedelta(minutes=5 + i), source="novopen6",
                idempotency_key=str(uuid.uuid4()), is_prime=prime,
                meal_event_id=None if prime else me.id,
            ))
    await db.flush()
    await db.commit()
    return jidla


async def _otisk(db, uid) -> list:
    rows = (await db.execute(
        select(MealProtocol.meal_event_id, MealProtocol.actions, MealProtocol.success,
               MealProtocol.outcome_evaluated)
        .where(MealProtocol.user_id == uid).order_by(MealProtocol.meal_event_id)
        .execution_options(populate_existing=True)
    )).all()
    return [(r[0], sorted((a["amount"], a.get("linked_to")) for a in r[1] if a.get("type") == "bolus"),
             r[2], r[3]) for r in rows]


@pytest.mark.asyncio
async def test_new17_nanecisto_nic_nezapise(db, test_user, test_meal):
    """⭐ Výchozí režim (nanečisto) vypíše, co by se změnilo, a ⛔ nic nezapíše."""
    from scripts import prestavba_historie_jidel as skript

    await _scenar_historie(db, test_user.id, test_meal)
    pred = await _otisk(db, test_user.id)
    vystup: list[str] = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=False, zaloha=False,
                                    user_ids=[test_user.id], vypis=vystup.append)
    assert await _otisk(db, test_user.id) == pred, "nanečisto nesmí nic zapsat"
    u = souhrn["uzivatele"][test_user.id]
    assert u["pred"]["C04_davka_je_ale_v_historii_chybi"] == 2  # A i C
    assert u["pred"]["jidel_bez_protokolu"] == 1
    assert u["po"]["C04_davka_je_ale_v_historii_chybi"] == 0
    assert u["po"]["jidel_bez_protokolu"] == 0
    assert u["po"]["historie_s_vlastni_davkou"] == 3
    assert any("NANEČISTO" in radek for radek in vystup)


@pytest.mark.asyncio
async def test_new17_ostre_prestavi_resetuje_a_druhy_beh_je_idempotentni(db, test_user, test_meal):
    """⭐ Ostře: A dostane 6 U, B protokol s 5 U, C jen 4 U (bez prostřiku);
    vyhodnocení je nové (plná křivka ⇒ úspěch). Druhý běh nic nezmění."""
    from scripts import prestavba_historie_jidel as skript

    a, b, c = await _scenar_historie(db, test_user.id, test_meal)
    conn = await db.connection()
    await skript.prestavba(conn, ostre=True, zaloha=True, user_ids=[test_user.id],
                           vypis=lambda *_: None)
    po1 = await _otisk(db, test_user.id)
    podle_jidla = {r[0]: r for r in po1}
    assert podle_jidla[a.id][1] == [(6.0, "this_meal")]
    assert podle_jidla[b.id][1] == [(5.0, "this_meal")]
    assert podle_jidla[c.id][1] == [(4.0, "this_meal")], "prostřik se nesmí vrátit (DK3)"
    assert all(r[3] is True and r[2] is True for r in po1), po1

    souhrn = await skript.prestavba(conn, ostre=True, zaloha=True, user_ids=[test_user.id],
                                    vypis=lambda *_: None)
    assert await _otisk(db, test_user.id) == po1, "druhý běh musí být idempotentní"
    u = souhrn["uzivatele"][test_user.id]
    assert u["pred"] == u["po"]
    assert u["zmena_zdroje_navrhu"] == []


@pytest.mark.asyncio
async def test_new17_zaloha_zkopiruje_meal_protocols(db, test_user, test_meal):
    from scripts import prestavba_historie_jidel as skript

    await _scenar_historie(db, test_user.id, test_meal)
    conn = await db.connection()
    pocet = (await conn.execute(text("SELECT count(*) FROM meal_protocols"))).scalar()
    souhrn = await skript.prestavba(conn, ostre=True, zaloha=True, user_ids=[test_user.id],
                                    vypis=lambda *_: None)
    tabulka = souhrn["zaloha"]
    assert tabulka.startswith("meal_protocols_zaloha_")
    kopie = (await conn.execute(text(f'SELECT count(*) FROM "{tabulka}"'))).scalar()
    assert kopie == pocet == 2


def test_new17_ostre_bez_zalohy_odmitne(monkeypatch):
    """⭐ ``--ostre`` bez ``--zaloha`` ⇒ odmítne (a na DB ani nesáhne)."""
    from scripts import prestavba_historie_jidel as skript

    def _nesahat(*a, **k):
        raise AssertionError("na DB se nesmí sáhnout")

    monkeypatch.setattr(skript, "_spust", _nesahat)
    assert skript.main(["--ostre"]) == 2
    with pytest.raises(AssertionError):
        skript.main(["--ostre", "--zaloha"])


@pytest.mark.asyncio
async def test_backfill_endpoint_jde_pres_prestavbu(client, auth_headers, db, test_user, test_meal):
    """Admin ``/bolus-calculator/backfill`` přestaví protokoly novou cestou
    (reset vyhodnocení + nové vyhodnocení), strop 365 dní zůstává."""
    t = _obed(3)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await _cgm(db, test_user.id, t)
    await mps.build_protocol(db, test_user.id, me.id)
    p = await _protokol(db, me.id)
    p.outcome_evaluated, p.success = True, False
    db.add(InsulinDose(
        user_id=test_user.id, amount=6.0, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=t + timedelta(minutes=5), source="novopen6",
        idempotency_key=str(uuid.uuid4()), meal_event_id=me.id,
    ))
    await db.commit()
    r = await client.post("/api/v1/bolus-calculator/backfill?days=30", headers=auth_headers)
    assert r.status_code == 200, r.text
    p = await _protokol(db, me.id)
    assert _vlastni(p) == [6.0] and p.success is True
    r = await client.post("/api/v1/bolus-calculator/backfill?days=400", headers=auth_headers)
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_new17_vyhodnoti_vse_ne_jen_20(db, test_user, test_meal):
    """⭐ Celá historie se vyhodnotí v jednom běhu (dřív backfill 20 kusů,
    zbytek po 20 za hodinu). 25 starých obědů se zastaralým vyhodnocením ⇒
    po ostrém běhu všech 25 znovu vyhodnoceno (plná křivka ⇒ úspěch)."""
    from scripts import prestavba_historie_jidel as skript

    for den in range(30, 55):
        t = _obed(den)
        me = await _jidlo(db, test_user.id, test_meal, t)
        await _cgm(db, test_user.id, t)
        db.add(InsulinDose(
            user_id=test_user.id, amount=6.0, insulin_type="rapid", insulin_name="NovoRapid",
            timestamp=t + timedelta(minutes=5), source="novopen6",
            idempotency_key=str(uuid.uuid4()), meal_event_id=me.id,
        ))
        await db.flush()
        await mps.build_protocol(db, test_user.id, me.id)
        p = await _protokol(db, me.id)
        p.outcome_evaluated, p.success = True, False
    await db.commit()
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=True, zaloha=True, user_ids=[test_user.id],
                                    vypis=lambda *_: None)
    u = souhrn["uzivatele"][test_user.id]
    assert u["prestavba"]["vyhodnoceno"] == 25
    assert u["po"]["pouzitelne_s_vlastni_davkou"] == 25
    assert u["pred"]["pouzitelne_s_vlastni_davkou"] == 0
    zmena = u["zmena_zdroje_navrhu"]
    assert len(zmena) == 1 and zmena[0]["zdroj_po"] == "historie"
