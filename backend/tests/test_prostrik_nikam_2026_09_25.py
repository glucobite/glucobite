"""V2a-A1 — C18: prostřik (``is_prime``) nevstupuje NIKAM (DK3).

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md)
-------------------------------------------------------------------------
* **DK3 / Q3b / K2-6:** *„dávka prostřiku se tvrdě označí a nikdy nevstupuje
  NIKAM“* — ven ze 4 míst: historie jídla (protokol), pizza efekt,
  automatické párování, vyhodnocení návrhu. Při označení se dávka **odpojí**
  od jídla i návrhu a zasažené záznamy se **přepočítají**.
  ⭐ Jediná výjimka: odečet zásoby inzulinu v peru (tady se NEtestuje ani nemění).

Modelová situace ze zadání: prostřik 2 U v 11:58 + 6 U ve 12:02 k obědu ve
12:00 ⇒ protokol oběda má jen 6 U; po 3 obědech návrh 6 U (dnes 2 U).
Čísla jsou testovací, ne doporučení dávky.

⭐ Každý test na kódu před opravou SPADL (viz záznam V2a-A1).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import database
import services.insulin_service as insulin_service_mod
import services.meal_protocol_service as mps
from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from services import bolus_calculator_service as bcs
from tasks import bolus_outcome_monitor as bom
from tests.test_bolus_golden import (
    FakeDb,
    bez_vypocteneho_isf,  # noqa: F401 — V2c-B/K5-2: autouse, vypočtený ISF mimo FakeDb
    FakeResult,
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _server_iob,
)

URL = "/api/v1/insulin/doses/"


# ── pomůcky ────────────────────────────────────────────────────────────────

@pytest.fixture
def invalidace(monkeypatch):
    volani: list[tuple] = []

    async def _fake(user_id, old_ts, new_ts=None, recompute_iob=True):
        volani.append((user_id, old_ts, new_ts, recompute_iob))

    monkeypatch.setattr(
        insulin_service_mod, "invalidate_after_dose_mutation", _fake, raising=False
    )
    return volani


def _obed(dni_zpet: int) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=12, minute=0, second=0, microsecond=0)


def _polozka(amount, ts, key=None, **kw) -> dict:
    return {
        "amount": amount, "insulin_type": "rapid", "insulin_name": "NovoRapid",
        "timestamp": ts.isoformat(), "source": "novopen6",
        "idempotency_key": key or str(uuid.uuid4()), **kw,
    }


async def _jidlo(db, uid, meal, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=300.0, portion_unit="g", source="mobile",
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


async def _protokol(db, me_id) -> MealProtocol:
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .execution_options(populate_existing=True)
    )).scalar_one()


def _bolusy(p: MealProtocol) -> list[float]:
    return [a["amount"] for a in (p.actions or []) if a.get("type") == "bolus"]


# ═══════════════════════════════════════════════════════════════════════════
# 1) Historie jídla (protokol) + návrh
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_c18_obed_s_prostrikem_protokol_jen_6_u_a_navrh_6_u(
    client, auth_headers, db, test_user, test_meal, invalidace, monkeypatch
):
    """⭐ 3 obědy: prostřik 2 U v 11:58 + 6 U ve 12:02 ⇒ protokol má jen 6 U
    a návrh z historie je 6 U. Dnes se prostřik naváže na oběd jako „první
    dávka" (auto-párování ho nevylučuje) a builder ho zapíše ⇒ návrh 2 U."""
    protokoly = []
    for den in (1, 2, 3):
        t = _obed(den)
        me = await _jidlo(db, test_user.id, test_meal, t)
        r = await client.post(URL, json={"doses": [
            _polozka(2.0, t - timedelta(minutes=2), is_prime=True),
            _polozka(6.0, t + timedelta(minutes=2)),
        ]}, headers=auth_headers)
        assert r.json()["accepted_count"] == 2, r.text
        await mps.build_protocol(db, test_user.id, me.id)
        protokoly.append(await _protokol(db, me.id))

    # Návrh z historie: kanonická cesta kalkulačky (FakeDb jen podává data).
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    fdb = FakeDb([
        FakeResult(scalar=0),                      # mixed insulin
        FakeResult(scalars_all=protokoly),         # historie oběda (reálné protokoly)
        FakeResult(fetchone=_profile_row()),       # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                      # matched IOB probe
        FakeResult(scalars_all=[]),                # TDD
        FakeResult(scalar=0),                      # G10
        FakeResult(scalars_all=[]),                # historie protokolů
    ])
    navrh = await bcs.suggest_dose(
        db=fdb, user_id=1, meal_id=10, portions=300.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        portion_unit="g", catalog_portion_unit="g", catalog_portion_value=300.0,
    )
    assert navrh["suggested_dose"] == 6.0, (
        f"návrh {navrh['suggested_dose']} U (dnes 2 U = prostřik jako první dávka)"
    )
    assert navrh["breakdown"]["meal_dose"] == 6.0
    for p in protokoly:
        assert _bolusy(p) == [6.0], p.actions


# ═══════════════════════════════════════════════════════════════════════════
# 2) Automatické párování (jídlo i návrh)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_c18_novy_prostrik_se_nenavaze_na_jidlo_ani_navrh(
    client, auth_headers, db, test_user, test_meal, invalidace
):
    """⭐ Prostřik u jídla ⇒ ``meal_event_id`` NULL; poslaný
    ``bolus_suggestion_id`` se u prostřiku neuloží."""
    t = _obed(1)
    await _jidlo(db, test_user.id, test_meal, t)
    s = BolusSuggestion(user_id=test_user.id, suggested_dose=6.0, current_cgm=7.0)
    db.add(s)
    await db.flush()
    key = str(uuid.uuid4())
    await client.post(URL, json={"doses": [_polozka(
        2.0, t - timedelta(minutes=2), key, is_prime=True, bolus_suggestion_id=s.id,
    )]}, headers=auth_headers)
    d = await _davka(db, test_user.id, key)
    assert d.meal_event_id is None
    assert d.bolus_suggestion_id is None


# ═══════════════════════════════════════════════════════════════════════════
# 3) Dodatečné označení ⇒ odpojit + přestavět + přepočítat
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("update_existing", [True, False], ids=["nova_appka", "stara_appka"])
@pytest.mark.asyncio
async def test_c18_oznaceni_prostriku_odpoji_a_prestavi_protokol(
    client, auth_headers, db, test_user, test_meal, invalidace, update_existing
):
    """⭐ 2 U (zatím jako běžná dávka) se naváže na oběd i návrh; uživatel ji
    pak označí jako prostřik (re-push is_prime=true — nová appka s
    update_existing, stará bez něj) ⇒ odpojena od jídla i návrhu, protokol
    oběda přestavěn jen s 6 U, IOB se přepočítá. Dnes se změní jen příznak."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    s = BolusSuggestion(user_id=test_user.id, suggested_dose=6.0, current_cgm=7.0)
    db.add(s)
    await db.flush()
    k2, k6 = str(uuid.uuid4()), str(uuid.uuid4())
    await client.post(URL, json={"doses": [
        _polozka(2.0, t - timedelta(minutes=2), k2, bolus_suggestion_id=s.id),
        _polozka(6.0, t + timedelta(minutes=2), k6),
    ]}, headers=auth_headers)
    d2 = await _davka(db, test_user.id, k2)
    assert d2.meal_event_id == me.id and d2.bolus_suggestion_id == s.id
    await mps.build_protocol(db, test_user.id, me.id)
    assert sorted(_bolusy(await _protokol(db, me.id))) == [2.0, 6.0]

    extra = {"update_existing": True} if update_existing else {}
    r = await client.post(URL, json={"doses": [_polozka(
        2.0, t - timedelta(minutes=2), k2, is_prime=True, **extra,
    )]}, headers=auth_headers)
    assert r.status_code == 201, r.text

    d2 = await _davka(db, test_user.id, k2)
    assert d2.is_prime is True
    assert d2.meal_event_id is None, "prostřik musí být odpojen od jídla"
    assert d2.meal_carbs_snapshot is None
    assert d2.bolus_suggestion_id is None, "prostřik musí být odpojen od návrhu"
    assert _bolusy(await _protokol(db, me.id)) == [6.0], "protokol se musí přestavět"
    assert invalidace and invalidace[-1][3] is True, "prostřik mění IOB ⇒ přepočet"

    # Opakované doručení téhož označení ⇒ nic dalšího.
    n = len(invalidace)
    await client.post(URL, json={"doses": [_polozka(
        2.0, t - timedelta(minutes=2), k2, is_prime=True, **extra,
    )]}, headers=auth_headers)
    assert len(invalidace) == n


@pytest.mark.asyncio
async def test_c18_patch_prostrik_taky_odpoji(
    client, auth_headers, db, test_user, test_meal, monkeypatch
):
    """⭐ Totéž přes PATCH /insulin/doses/{id} (is_prime=true)."""
    import routers.insulin as ri

    async def _nic(*a, **k):
        return None

    monkeypatch.setattr(ri, "invalidate_after_dose_mutation", _nic)
    monkeypatch.setattr(insulin_service_mod, "invalidate_after_dose_mutation", _nic,
                        raising=False)
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    k2 = str(uuid.uuid4())
    await client.post(URL, json={"doses": [
        _polozka(2.0, t - timedelta(minutes=2), k2),
        _polozka(6.0, t + timedelta(minutes=2)),
    ]}, headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    d2 = await _davka(db, test_user.id, k2)
    assert d2.meal_event_id == me.id

    r = await client.patch(f"{URL}{d2.id}", json={"is_prime": True}, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["meal_event_id"] is None
    d2 = await _davka(db, test_user.id, k2)
    assert d2.is_prime is True and d2.meal_event_id is None
    assert _bolusy(await _protokol(db, me.id)) == [6.0]


# ═══════════════════════════════════════════════════════════════════════════
# 4) Pizza efekt
# ═══════════════════════════════════════════════════════════════════════════

def _krivka(m: int) -> float:
    """Oběd s druhým vzestupem: 6 → 9 (40 min) → 6,3 (100 min) → 9 (180 min)."""
    if m <= 40:
        return 6.0 + 3.0 * m / 40
    if m <= 100:
        return 9.0 - 2.7 * (m - 40) / 60
    if m <= 180:
        return 6.3 + 2.7 * (m - 100) / 80
    return 9.0 - (m - 180) / 60


@pytest.mark.asyncio
async def test_c18_prostrik_neni_dalsi_bolus_ktery_potlaci_pizza_efekt(
    db, test_user, test_meal
):
    """⭐ 3 obědy s druhým vzestupem, v okně 30–180 min jen prostřik (60. min)
    ⇒ pizza efekt se detekuje. Dnes prostřik počítá jako „další bolus" a
    druhý vzestup potlačí ⇒ nedetekováno."""
    for den in (1, 2, 3):
        t = _obed(den)
        me = await _jidlo(db, test_user.id, test_meal, t)
        db.add(MealProtocol(
            user_id=test_user.id, meal_id=test_meal.id, meal_event_id=me.id,
            cgm_before=6.0, outcome_evaluated=True,
            actions=[{"time_offset_min": 0, "type": "meal", "portions": 300.0}],
        ))
        db.add(InsulinDose(
            user_id=test_user.id, amount=2.0, insulin_type="rapid",
            insulin_name="NovoRapid", timestamp=t + timedelta(minutes=60),
            source="novopen6", idempotency_key=str(uuid.uuid4()), is_prime=True,
        ))
        for m in range(0, 241, 10):
            db.add(GlucoseReading(
                user_id=test_user.id, value=round(_krivka(m), 2),
                timestamp=t + timedelta(minutes=m), source="dexcom_share",
                idempotency_key=str(uuid.uuid4()),
            ))
    await db.flush()

    r = await mps._detect_from_protocols(db, test_user.id, test_meal.id)
    assert r["detected"] is True, r
    assert r["protocols_with_second_dose"] == 0


@pytest.mark.asyncio
async def test_c18_prostrik_neni_druhy_bolus_v_protokolu(
    client, auth_headers, db, test_user, test_meal, invalidace
):
    """⭐ 6 U ve 12:02 + prostřik ve 13:00 (před druhou dávkou) ⇒ v protokolu
    žádný „druhý bolus" (offset > 30 min). Dnes tam prostřik je a pizza efekt
    ho počítá jako druhou dávku."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await client.post(URL, json={"doses": [
        _polozka(6.0, t + timedelta(minutes=2)),
        _polozka(1.0, t + timedelta(minutes=60), is_prime=True),
    ]}, headers=auth_headers)
    await mps.build_protocol(db, test_user.id, me.id)
    p = await _protokol(db, me.id)
    druhe = [a for a in p.actions if a.get("type") == "bolus" and a["time_offset_min"] > 30]
    assert druhe == []


# ═══════════════════════════════════════════════════════════════════════════
# 5) Vyhodnocení návrhu (bolus_outcome_monitor)
# ═══════════════════════════════════════════════════════════════════════════

class _Ctx:
    def __init__(self, db):
        self._db = db

    async def __aenter__(self):
        return self._db

    async def __aexit__(self, *exc):
        return False


@pytest.fixture
def monitor_db(db, monkeypatch):
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _Ctx(db))
    return db


async def _sug_znovu(db, sug):
    return (await db.execute(
        select(BolusSuggestion).where(BolusSuggestion.id == sug.id)
        .execution_options(populate_existing=True)
    )).scalar_one()


def _dose(uid, ts, amount, sug_id, is_prime=False):
    return InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="Fiasp",
        timestamp=ts, source="manual", idempotency_key=str(uuid.uuid4()),
        bolus_suggestion_id=sug_id, is_prime=is_prime,
    )


async def _cteni(db, uid, start, minuty):
    for m in minuty:
        db.add(GlucoseReading(
            user_id=uid, value=7.0, timestamp=start + timedelta(minutes=m),
            source="dexcom_share", idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()


@pytest.mark.asyncio
async def test_c18_navrh_navazany_jen_na_prostrik_se_nevyhodnoti(monitor_db, test_user):
    """⭐ Starý řádek: návrh navázaný jen na prostřik ⇒ ❔ žádný outcome
    (návrh reálně podán nebyl). Dnes se vyhodnotí od času prostřiku."""
    db = monitor_db
    t = datetime.now(timezone.utc) - timedelta(hours=5)
    sug = BolusSuggestion(user_id=test_user.id, suggested_dose=3.0, current_cgm=7.0)
    db.add(sug)
    await db.flush()
    db.add(_dose(test_user.id, t, 2.0, sug.id, is_prime=True))
    await _cteni(db, test_user.id, t, range(0, 241, 5))

    await bom._evaluate_user(test_user.id)
    assert (await _sug_znovu(db, sug)).outcome is None


@pytest.mark.asyncio
async def test_c18_okno_vyhodnoceni_zacina_skutecnou_davkou_ne_prostrikem(
    monitor_db, test_user
):
    """⭐ Prostřik 30 min před skutečnou dávkou (oba navázané, starý stav) ⇒
    okno 4 h začíná skutečnou dávkou a vyhodnotí se. Dnes začíná prostřikem,
    prvních 30 min bez dat ⇒ díra > 15 min ⇒ outcome NULL navždy."""
    db = monitor_db
    t = datetime.now(timezone.utc) - timedelta(hours=5)
    sug = BolusSuggestion(user_id=test_user.id, suggested_dose=6.0, current_cgm=7.0)
    db.add(sug)
    await db.flush()
    db.add(_dose(test_user.id, t - timedelta(minutes=30), 2.0, sug.id, is_prime=True))
    db.add(_dose(test_user.id, t, 6.0, sug.id))
    await _cteni(db, test_user.id, t, range(0, 241, 5))

    await bom._evaluate_user(test_user.id)
    sug = await _sug_znovu(db, sug)
    assert sug.outcome is not None
    assert sug.outcome["n_readings"] == 49
