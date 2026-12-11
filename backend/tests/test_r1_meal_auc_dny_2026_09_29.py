"""R-1 (revize N1, Q-N1-1, 29. 9. 2026) — po ZALOŽENÍ jídla přepočet meal AUC
jen dotčených dnů, ne celé historie.

Zadání: po create / duplicate / ``/sync/push`` běžel na pozadí
``run_full_historical`` (smyčka od nejstaršího jídla po včerejšek) — u jídla
zapsaného dnes čistě zbytečný, zátěž rostla s historií. Teď se přepočítají jen
UTC dny kolem času jídla (±4 h), jen ≤ včera (dnešek plný přepočet nezpracuje
nikdy). Úprava / smazání jídla a změny dávek zůstávají na plném přepočtu.

⚖️ Doktrína: výpočet AUC / missed bolus / is_clean se ⛔ nemění, bolus
matematika netknutá (meal AUC do návrhu dávky nevstupuje). Test ekvivalence
hlídá, že omezený přepočet dá STEJNÝ stav tabulek jako plný.

⭐ = na kódu PŘED opravou SPADL. Čísla jsou testovací, ne doporučení dávky.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import services.meal_auc_service as mas
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_response import MealResponse
from models.missed_bolus_event import MissedBolusEvent
from services import recalc_invalidation as ri
from services.dose_enrichment import auto_link_meal_to_dose

URL_JIDLA = "/api/v1/meal-events/"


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


@pytest.fixture(autouse=True)
def _cista_fronta():
    for jmeno in ("_pending_isf", "_pending_meals", "_isf_worker", "_meals_worker"):
        stav = getattr(ri, jmeno, None)
        if stav is not None:
            stav.clear()
    yield


def _pulnoc(dni_zpet: int) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=0, minute=0, second=0, microsecond=0)


async def _jidlo(db, uid, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_name_snapshot="Jídlo", idempotency_key=str(uuid.uuid4()),
        timestamp=ts, portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _davka(db, uid, ts, meal_event_id=None) -> None:
    db.add(InsulinDose(
        user_id=uid, amount=4.0, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=False,
    ))
    await db.flush()


def _pila(ts: datetime) -> float:
    """Pila s periodou 4 h: 0–180 min roste 6 → 12, 180–240 min klesá zpět
    (jídlo na začátku zubu ⇒ vzestup 3 mmol/l za 90 min ⇒ missed bolus)."""
    m = (ts.hour * 60 + ts.minute) % 240
    return 6.0 + 6.0 * m / 180 if m <= 180 else 12.0 - 6.0 * (m - 180) / 60


async def _snimek(db, uid):
    """Stav odvozených tabulek (bez ``calculated_at``) — sloupce, ne ORM
    objekty (identity map by vracela staré hodnoty)."""
    mr = (await db.execute(
        select(MealResponse.meal_event_id, MealResponse.baseline_cgm,
               MealResponse.auc_value, MealResponse.peak_value,
               MealResponse.peak_time_min, MealResponse.cgm_coverage_pct,
               MealResponse.is_clean, MealResponse.bolus_timing_min)
        .where(MealResponse.user_id == uid).order_by(MealResponse.meal_event_id)
    )).all()
    mb = (await db.execute(
        select(MissedBolusEvent.meal_event_id, MissedBolusEvent.timestamp,
               MissedBolusEvent.cgm_rise_mmol, MissedBolusEvent.severity)
        .where(MissedBolusEvent.user_id == uid)
        .order_by(MissedBolusEvent.meal_event_id)
    )).all()
    return [tuple(r) for r in mr], [tuple(r) for r in mb]


# ═══════════════════════════════════════════════════════════════════════════
# 1) Výběr dnů (čistá funkce)
# ═══════════════════════════════════════════════════════════════════════════

def test_r1_dny_kolem_jidla():
    d = datetime(2026, 9, 20, tzinfo=timezone.utc)
    # poledne ⇒ jen ten den
    assert mas.dny_po_zalozeni_jidel([d + timedelta(hours=12)]) == [d]
    # 01:00 ⇒ i předchozí den (okraj −4 h přes půlnoc)
    assert mas.dny_po_zalozeni_jidel([d + timedelta(hours=1)]) == [d - timedelta(days=1), d]
    # 22:30 ⇒ i následující den
    assert mas.dny_po_zalozeni_jidel([d + timedelta(hours=22, minutes=30)]) == [
        d, d + timedelta(days=1)]
    # čas s jiným pásmem ⇒ UTC den (02:00+03:00 = 23:00 UTC předchozího dne)
    tz3 = timezone(timedelta(hours=3))
    assert mas.dny_po_zalozeni_jidel([datetime(2026, 9, 20, 2, 0, tzinfo=tz3)]) == [
        d - timedelta(days=1), d]
    # více jídel ⇒ sjednocení bez duplicit; None se ignoruje
    assert mas.dny_po_zalozeni_jidel(
        [d + timedelta(hours=12), None, d + timedelta(hours=13)]) == [d]
    assert mas.dny_po_zalozeni_jidel([]) == []


# ═══════════════════════════════════════════════════════════════════════════
# 2) Po založení jídla se plný přepočet NEVOLÁ (⭐)
# ═══════════════════════════════════════════════════════════════════════════

def _spehove(monkeypatch, db):
    import database

    volani: dict = {"full": [], "den": []}

    async def _full(db_, user_id):
        volani["full"].append(user_id)
        return 0, 0

    async def _den(db_, user_id, den=None):
        volani["den"].append(den)
        return 0, 0

    async def _isf(*a, **k):
        return "done"

    monkeypatch.setattr(mas, "run_full_historical", _full)
    monkeypatch.setattr(mas, "run_daily_meal_calculations", _den)
    monkeypatch.setattr(ri, "_recalc_isf", _isf)
    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(db))
    return volani


async def _pockej_na_frontu(volani, timeout_s=5.0):
    kroky = int(timeout_s / 0.02)
    for _ in range(kroky):
        await asyncio.sleep(0.02)
        if (volani["full"] or volani["den"]) and not ri._meals_worker:
            return
    # nic se nevolalo (dnešní jídlo) — ještě chvíli nechat doběhnout tasky
    await asyncio.sleep(0.05)


@pytest.mark.asyncio
async def test_r1_post_jidla_vcera_prepocita_jen_jeho_den(
    client, auth_headers, db, test_user, fresh_engine_pool, monkeypatch
):
    """⭐ POST /meal-events (včera 12:00) ⇒ na pozadí přepočet AUC jen
    včerejšího dne, ⛔ ne ``run_full_historical`` (dnes ho volá)."""
    volani = _spehove(monkeypatch, db)
    t = _pulnoc(1) + timedelta(hours=12)
    r = await client.post(URL_JIDLA, json={
        "meal_name_override": "Oběd", "timestamp": t.isoformat(),
        "portion_value": 1.0, "portion_unit": "porce", "source": "mobile",
    }, headers=auth_headers)
    assert r.status_code == 201, r.text
    await _pockej_na_frontu(volani)
    assert volani["full"] == [], "po založení jídla se plný přepočet nevolá"
    assert volani["den"] == [_pulnoc(1)]


@pytest.mark.asyncio
async def test_r1_duplicate_dnes_nepocita_nic(
    client, auth_headers, db, test_user, fresh_engine_pool, monkeypatch
):
    """⭐ „Opakovat jídlo" (čas = teď) ⇒ dnešní den plný přepočet stejně
    nezpracuje ⇒ ⛔ žádný přepočet AUC (kromě okraje přes půlnoc, když je
    právě < 4 h po půlnoci UTC — pak jen včerejšek)."""
    volani = _spehove(monkeypatch, db)
    t = datetime.now(timezone.utc) - timedelta(minutes=1)
    me = await _jidlo(db, test_user.id, t)
    await db.commit()
    r = await client.post(f"{URL_JIDLA}{me.id}/duplicate", headers=auth_headers)
    assert r.status_code == 201, r.text
    await _pockej_na_frontu(volani)
    assert volani["full"] == []
    ted = datetime.now(timezone.utc)
    ocekavano = [_pulnoc(1)] if ted.hour < mas.OKRAJ_DNU_PO_ZALOZENI_H else []
    assert volani["den"] == ocekavano


@pytest.mark.asyncio
async def test_r1_uprava_a_smazani_zustava_plny(
    db, test_user, fresh_engine_pool, monkeypatch
):
    """Úprava / smazání jídla (bez ``casy_jidel``) ⇒ dál plný přepočet
    (úklid sirotků, změna času napříč dny) — beze změny."""
    volani = _spehove(monkeypatch, db)
    await ri.invalidate_after_meal_change(test_user.id)
    assert volani["full"] == [test_user.id]
    assert volani["den"] == []


@pytest.mark.asyncio
async def test_r1_fronta_plny_pozadavek_prebije_dny(
    db, test_user, fresh_engine_pool, monkeypatch
):
    """Fronta K1: během běhu přijde požadavek na dny a pak plný ⇒ provede
    se jeden plný (dny v něm zaniknou), ne obojí."""
    volani = _spehove(monkeypatch, db)
    pust = asyncio.Event()

    async def _full(db_, user_id):
        volani["full"].append(user_id)
        if len(volani["full"]) == 1:
            await pust.wait()
        return 0, 0

    monkeypatch.setattr(mas, "run_full_historical", _full)
    monkeypatch.setattr(ri, "ZAMEK_KROK_S", 0.05, raising=False)
    uid = test_user.id
    prvni = asyncio.create_task(ri._recalc_meals(uid))
    await asyncio.sleep(0.2)
    assert await ri._recalc_meals(uid, dny=[_pulnoc(2)]) == "queued"
    assert await ri._recalc_meals(uid) == "queued"
    pust.set()
    assert await asyncio.wait_for(prvni, 10) == "done"
    assert volani["full"] == [uid, uid]
    assert volani["den"] == []


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⭐⭐ Ekvivalence: omezený přepočet = plný přepočet (syntetická data)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_r1_omezeny_prepocet_da_stejny_stav_jako_plny(
    db, test_user, fresh_engine_pool, monkeypatch
):
    """Historie 5 dnů (CGM à 5 min, jídla s dávkou i bez, sezení, jídla kolem
    půlnoci) ⇒ plný přepočet (výchozí stav). Pak „založení" dvou jídel
    (vložení + ``auto_link_meal_to_dose`` jako create / sync) — jedno mezi
    existující (změní ``is_clean`` jiného jídla téhož dne), jedno ve 23:52
    s volnou dávkou (naváže se, přes půlnoc). Skutečný hook
    ``invalidate_after_meal_change(casy_jidel=…)`` ⇒ stav A; poté plný
    přepočet ⇒ stav B. Musí platit A == B (plný po omezeném nic nezmění)
    a A ≠ výchozí (omezený opravdu přepočítal)."""
    import database

    uid = test_user.id
    d5, d4, d3, d2, d1 = (_pulnoc(n) for n in (5, 4, 3, 2, 1))

    # CGM Dexcom à 5 min od d5 do včerejška 23:55
    t = d5
    while t < _pulnoc(0):
        db.add(GlucoseReading(
            user_id=uid, value=round(_pila(t), 2), timestamp=t, source="dexcom_g7",
            idempotency_key=str(uuid.uuid4()),
        ))
        t += timedelta(minutes=5)
    await db.flush()

    # existující jídla (+ dávky)
    podle_casu = {}
    for ts, s_davkou in (
        (d4 + timedelta(hours=8), True),
        (d4 + timedelta(hours=12), False),          # missed bolus
        (d4 + timedelta(hours=20), True),
        (d3 + timedelta(minutes=20), True),         # hned po půlnoci
        (d3 + timedelta(hours=12), False),
        (d2 + timedelta(hours=12), True),
        (d2 + timedelta(hours=18), False),          # is_clean = True (6 h odstup)
        (d1 + timedelta(hours=12), True),
        (d1 + timedelta(hours=12, minutes=10), False),  # sezení s 12:00
    ):
        me = await _jidlo(db, uid, ts)
        podle_casu[ts] = me.id
        if s_davkou:
            await _davka(db, uid, ts + timedelta(minutes=5), meal_event_id=me.id)
    # volná dávka ve 23:58 (d4) — naváže se až na nové jídlo
    await _davka(db, uid, d4 + timedelta(hours=23, minutes=58))
    await db.commit()

    plny = mas.run_full_historical
    await plny(db, uid)
    vychozi = await _snimek(db, uid)

    # „založení" jídel (jako create / sync push: vložit + re-link jídlo→dávka)
    nova = []
    for ts in (d2 + timedelta(hours=16), d4 + timedelta(hours=23, minutes=52)):
        me = await _jidlo(db, uid, ts)
        async with db.begin_nested():
            await auto_link_meal_to_dose(db, me, uid)
        nova.append(me)
    await db.commit()
    navazana = (await db.execute(
        select(InsulinDose.meal_event_id)
        .where(InsulinDose.user_id == uid,
               InsulinDose.timestamp == d4 + timedelta(hours=23, minutes=58))
    )).scalar_one()
    assert navazana == nova[1].id, "volná dávka se navázala na nové jídlo"

    # skutečný hook (to, co create / sync pustí na pozadí), ISF ztlumené
    plne_volani = []

    async def _plny_spion(db_, user_id):
        plne_volani.append(user_id)
        return await plny(db_, user_id)

    async def _isf(*a, **k):
        return "done"

    monkeypatch.setattr(mas, "run_full_historical", _plny_spion)
    monkeypatch.setattr(ri, "_recalc_isf", _isf)
    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(db))
    await ri.invalidate_after_meal_change(uid, casy_jidel=[me.timestamp for me in nova])
    assert plne_volani == [], "omezený přepočet, ne plný"
    stav_a = await _snimek(db, uid)

    await plny(db, uid)
    stav_b = await _snimek(db, uid)

    assert stav_a == stav_b, "omezený přepočet musí dát totéž co plný"
    assert stav_a != vychozi
    # nová jídla mají řádek; jídlo v 18:00 (d2) už není „čisté" (16:00 před ním)
    ids = {r[0] for r in stav_a[0]}
    assert {me.id for me in nova} <= ids
    vecere = podle_casu[d2 + timedelta(hours=18)]
    is_clean = {s: {r[0]: r[6] for r in snimek[0]}[vecere]
                for s, snimek in (("pred", vychozi), ("po", stav_a))}
    assert is_clean == {"pred": True, "po": False}
