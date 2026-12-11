"""V3-D — AUC jídel a pokrytí (C06, C13, V2b-9 / O55, V2c-4 / O85).

ROZHODNUTÍ (docs/audit-realizace-2026-09-25/)
------------------------------------------------------------------------------
* **C06** (STAV, patch PREPSAT): AUC ve vyhodnocení jídla lichoběžníkově přes
  skutečné časy bodů, epizody nad / pod rozmezím podle skutečné délky
  v minutách, přerušení mezerou > 20 min. ⛔ Úspěch jídla (a tím dávka) se
  nemění — na AUC ani epizodách nezávisí.
* **O55** (PRUBEH, ⚖️ výchozí, majitel *„otázky … dle doporučení"*): AUC
  a epizody počítat ČASEM, ne ``× 5 min`` na bod / „6 bodů = 30 min".
* **O85** (V2c-Z/2, majitel *„O84, O85 ⇒ V3-D"*): metriky mimo úspěch
  (AUC, epizody, výchozí hodnota pro AUC, trend) ze STEJNÉHO výběru jako
  úspěch (``vyber_zdroj_cgm`` + ``cgm_ingest_guard.stats_exclusion_clause``).
  ⛔🔒 Uložené ``cgm_before`` se NEMĚNÍ — čte ho detekce pizza efektu
  (``_detect_from_protocols``), tedy vstup nabídky druhé dávky (O84 bez
  souhlasu majitele). Proto se výchozí hodnota pro AUC bere zvlášť.
* **C13** (STAV): pokrytí okna v ``meal_auc_service`` z časového rozsahu
  (dřív počet bodů / 36 ⇒ minutové CGM mělo 100 % po 35 minutách).

Čísla jsou testovací, ne doporučení dávky. ⭐ = na kódu před opravou SPADL
(záznam ``docs/audit-realizace-2026-09-25/vlny/zaznamy/V3-D.md``).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import services.meal_auc_service as mas
import services.meal_protocol_service as mps
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.meal_response import MealResponse
from models.user_profile import UserProfile

DEXCOM = "dexcom_g7"      # senzor dexcom_share
LIBRE = "libre3"          # senzor libre_linkup


# ── pomůcky ────────────────────────────────────────────────────────────────

def _den(dni_zpet: int, hodina: int, minuta: int = 0) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=hodina, minute=minuta, second=0, microsecond=0)


async def _jidlo(db, uid, meal, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _davka(db, uid, amount, ts, meal_event_id=None) -> None:
    db.add(InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=False,
    ))
    await db.flush()


def _cgm(db, uid, ts, value, source=DEXCOM, **kw):
    db.add(GlucoseReading(
        user_id=uid, value=round(value, 2), timestamp=ts, source=source,
        idempotency_key=str(uuid.uuid4()), **kw,
    ))


async def _protokol(db, me_id) -> MealProtocol:
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def _priorita(db, uid, preferred: str | None):
    prefs = (
        {"cgm": {"mode": "prefer", "preferred": preferred}} if preferred
        else {"cgm": {"mode": "latest"}}
    )
    db.add(UserProfile(user_id=uid, icr=10.0, isf_manual=2.0,
                       target_postmeal=6.0, data_source_preferences=prefs))
    await db.flush()


async def _obed(db, uid, meal, body, *, den=2):
    """Oběd ve 12:00 + 6 U. ``body`` = seznam ``(minuta, hodnota, zdroj)``
    (minuta záporná = před jídlem). Vrátí protokol po ``build_protocol``."""
    t = _den(den, 12)
    me = await _jidlo(db, uid, meal, t)
    await _davka(db, uid, 6.0, t, meal_event_id=me.id)
    for m, v, z in body:
        _cgm(db, uid, t + timedelta(minutes=m), v, source=z)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    return await _protokol(db, me.id)


def _trojuhelnik(m: float) -> float:
    """6,0 → 10,0 (60. min) → 6,0 (120. min) → dál 6,0. Plocha nad 6,0 =
    120 min × 4 mmol/l / 2 = 240 mmol/l·min (po částech lineární ⇒
    lichoběžník je přesný při 1 i 5min kadenci)."""
    if m <= 60:
        return 6.0 + 4.0 * m / 60
    if m <= 120:
        return 10.0 - 4.0 * (m - 60) / 60
    return 6.0


# ═══════════════════════════════════════════════════════════════════════════
# C06 / O55 — AUC a epizody ČASEM (ne × 5 min na bod)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_c06_stejna_krivka_1_a_5_min_stejne_auc(db, test_user, test_meal):
    """⭐ C06 (STAV testy): stejná křivka jednou z Dexcomu (bod à 5 min),
    podruhé z Libre (bod à 1 min) ⇒ stejné AUC (240 mmol/l·min).
    Dnes: Libre ``× 5`` na KAŽDÝ minutový bod ⇒ AUC ~5× větší (~1200)."""
    uid = test_user.id
    p5 = await _obed(db, uid, test_meal,
                     [(m, _trojuhelnik(m), DEXCOM) for m in range(0, 241, 5)], den=2)
    p1 = await _obed(db, uid, test_meal,
                     [(m, _trojuhelnik(m), LIBRE) for m in range(0, 241)], den=3)
    await mps.vyhodnot_protokol(db, uid, p5)
    await mps.vyhodnot_protokol(db, uid, p1)
    assert p5.auc == pytest.approx(240.0, abs=1.0), p5.auc
    assert p1.auc == pytest.approx(240.0, abs=1.0), (
        f"minutová kadence nafoukne AUC: Libre {p1.auc} vs. Dexcom {p5.auc}")


@pytest.mark.asyncio
async def test_c06_nepravidelne_body_auc_podle_casu(db, test_user, test_meal):
    """⭐ C06 (V3 zadání): nepravidelné body — do 60. min po 5 min, potom
    historie Libre po 15 min; celou dobu 9,0, před jídlem 6,0 ⇒ plocha
    3 mmol/l × 235 min = 705. Dnes 24 bodů × 5 min × 3 = 360 (poloviční),
    protože 15min bod se počítá jako 5 min."""
    uid = test_user.id
    body = [(-3, 6.0, LIBRE)]
    body += [(m, 9.0, LIBRE) for m in range(5, 61, 5)]
    body += [(m, 9.0, LIBRE) for m in range(75, 241, 15)]
    p = await _obed(db, uid, test_meal, body)
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert stav in (mps.USPECH, mps.NEUSPECH), stav
    assert p.auc == pytest.approx(705.0, abs=1.0), p.auc


def _libre_s_vykyvem(od: int, do: int, hodnota: float, jinak: float = 7.0):
    return [(m, hodnota if od <= m < do else jinak, LIBRE) for m in range(0, 241)]


@pytest.mark.asyncio
async def test_c06_tar_10_minut_minutoveho_cgm_neni_epizoda(db, test_user, test_meal):
    """⭐ C06: Libre (bod à 1 min) 10 minut na 11,0 ⇒ ⛔ není 30min epizoda
    nad rozmezím. Dnes: 6 po sobě jdoucích bodů = 6 minut ⇒ „epizoda"."""
    uid = test_user.id
    p = await _obed(db, uid, test_meal, _libre_s_vykyvem(60, 70, 11.0))
    await mps.vyhodnot_protokol(db, uid, p)
    assert p.tar_episode is False


@pytest.mark.asyncio
async def test_c06_tar_30_minut_je_epizoda_pri_1_i_5_min(db, test_user, test_meal):
    """Stráž C06 (STAV: „tar_episode podle 30 min"): 30 min na 11,0 je
    epizoda při minutové i pětiminutové kadenci; 25 min při 5min není."""
    uid = test_user.id
    p1 = await _obed(db, uid, test_meal, _libre_s_vykyvem(60, 90, 11.0), den=2)
    p5 = await _obed(db, uid, test_meal,
                     [(m, 11.0 if 60 <= m < 90 else 7.0, DEXCOM) for m in range(0, 241, 5)],
                     den=3)
    p5k = await _obed(db, uid, test_meal,
                      [(m, 11.0 if 60 <= m < 85 else 7.0, DEXCOM) for m in range(0, 241, 5)],
                      den=4)
    for p in (p1, p5, p5k):
        await mps.vyhodnot_protokol(db, uid, p)
    assert p1.tar_episode is True
    assert p5.tar_episode is True
    assert p5k.tar_episode is False


@pytest.mark.asyncio
async def test_c06_tbr_5_minut_minutoveho_cgm_neni_epizoda(db, test_user, test_meal):
    """⭐ C06: Libre 5 minut na 3,5 ⇒ ⛔ není 15min epizoda pod rozmezím.
    Dnes: 3 po sobě jdoucí body = 3 minuty ⇒ „epizoda".
    Úspěch se NEMĚNÍ: nadir 3,5 < 3,9 ⇒ neúspěch před i po opravě."""
    uid = test_user.id
    p = await _obed(db, uid, test_meal, _libre_s_vykyvem(60, 65, 3.5))
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert stav == mps.NEUSPECH and p.success is False
    assert p.tbr_episode is False


@pytest.mark.asyncio
async def test_c06_tbr_15_minut_je_epizoda_pri_5_min(db, test_user, test_meal):
    """Stráž C06: Dexcom 3 body (15 min) na 3,5 ⇒ epizoda jako dřív."""
    uid = test_user.id
    p = await _obed(db, uid, test_meal,
                    [(m, 3.5 if 60 <= m < 75 else 7.0, DEXCOM) for m in range(0, 241, 5)])
    await mps.vyhodnot_protokol(db, uid, p)
    assert p.tbr_episode is True


@pytest.mark.asyncio
async def test_c06_mezera_nad_20_min_preruzi_epizodu(db, test_user, test_meal):
    """⭐ C06: Dexcom 11,0 v 60.–80. min, pak 30 min bez dat, 11,0 ve
    110.–125. min ⇒ dva úseky 25 a 20 min, ⛔ žádný 30min. Dnes 9 bodů
    „po sobě" ⇒ epizoda přes díru, kterou nikdo neměřil."""
    uid = test_user.id
    body = []
    for m in range(0, 241, 5):
        if 60 <= m <= 80 or 110 <= m <= 125:
            body.append((m, 11.0, DEXCOM))
        elif 85 <= m <= 105:
            continue
        else:
            body.append((m, 7.0, DEXCOM))
    p = await _obed(db, uid, test_meal, body)
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert stav in (mps.USPECH, mps.NEUSPECH), stav
    assert p.tar_episode is False


def test_c06_ciste_funkce():
    """⭐ C06: pravidla jsou čisté funkce (jedno místo) a mezera = 20 min
    jako v ``meal_auc_service`` (A5)."""
    t0 = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)
    body5 = [(t0 + timedelta(minutes=m), 9.0) for m in range(0, 61, 5)]
    body1 = [(t0 + timedelta(minutes=m), 9.0) for m in range(0, 61)]
    assert mps.auc_nad_baseline(body5, 6.0) == pytest.approx(180.0)
    assert mps.auc_nad_baseline(body1, 6.0) == pytest.approx(180.0)
    # díra 30 min se neintegruje
    dira = [(t0, 9.0), (t0 + timedelta(minutes=30), 9.0)]
    assert mps.auc_nad_baseline(dira, 6.0) == 0.0
    assert mps.METRIKY_MAX_MEZERA_MIN == mas.MAX_AUC_GAP_MIN
    assert mps.ma_epizodu(body1[:30], lambda v: v > 8.0, 30.0) is True
    assert mps.ma_epizodu(body1[:29], lambda v: v > 8.0, 30.0) is False


# ═══════════════════════════════════════════════════════════════════════════
# V2c-4 / O85 — metriky mimo úspěch ze STEJNÉHO výběru jako úspěch
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_v2c4_auc_a_epizody_jen_z_vybraneho_senzoru(db, test_user, test_meal):
    """Stráž O85: prioritní Dexcom celou dobu 7,0 (úspěch), neprioritní Libre
    10,5. Úspěch se počítá z Dexcomu (O53) — AUC a epizoda taky.
    ℹ️ Ověřeno na kódu před V3-D: PROŠLO by (AUC 235 = 47 bodů × 5, bez
    epizody) — V2c-Z (O51/O53) už zúžil body na vybraný senzor PŘED výpočtem
    metrik. Rozdíl 235 → 232,5 je jen lichoběžník C06 (tolerance 3)."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    body = [(0, 6.0, DEXCOM), (0, 6.0, LIBRE)]
    body += [(m, 7.0, DEXCOM) for m in range(5, 240, 5)]
    body += [(m, 10.5, LIBRE) for m in range(1, 240)]
    p = await _obed(db, uid, test_meal, body)
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert stav == mps.USPECH and p.success is True          # O53 beze změny
    assert p.auc == pytest.approx(232.5, abs=3.0), p.auc
    assert p.tar_episode is False


@pytest.mark.asyncio
async def test_v2c4_vychozi_hodnota_auc_bez_rucniho_mereni(db, test_user, test_meal):
    """⭐ O85: v okamžiku jídla ruční glukometr 12,0, senzor před jídlem 6,0,
    po jídle 9,0. Výchozí hodnota pro AUC ze senzoru (6,0) ⇒ AUC
    3 × 230 = 690. Dnes: ``cgm_before`` = ruční 12,0 ⇒ AUC 0.
    ⛔🔒 Uložené ``cgm_before`` zůstává 12,0 — čte ho detekce pizza efektu
    (vstup nabídky druhé dávky, O84 bez souhlasu majitele)."""
    uid = test_user.id
    body = [(m, 6.0, DEXCOM) for m in range(-25, 0, 5)]
    body += [(0, 12.0, "manual")]
    body += [(m, 9.0, DEXCOM) for m in range(6, 241, 5)]
    p = await _obed(db, uid, test_meal, body)
    assert p.cgm_before == 12.0
    await mps.vyhodnot_protokol(db, uid, p)
    assert p.auc == pytest.approx(690.0, abs=1.0), p.auc
    assert p.cgm_before == 12.0, "🔒 cgm_before (vstup pizza efektu) se nesmí změnit"


@pytest.mark.asyncio
async def test_v2c4_trend_jen_z_vybraneho_senzoru(db, test_user, test_meal):
    """⭐ O85: před jídlem prioritní Dexcom rovně 6,0, neprioritní Libre
    (à 1 min) stoupá 5 → 9. Trend musí být z Dexcomu = stabilní.
    Dnes: první 4 body podle času jsou většinou Libre ⇒ „stoupá / klesá"."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    body = [(m, 6.0, DEXCOM) for m in range(-25, 1, 5)]
    body += [(m, 5.0 + 4.0 * (m + 25) / 24, LIBRE) for m in range(-25, 0)]
    body += [(m, 7.0, DEXCOM) for m in range(5, 241, 5)]
    p = await _obed(db, uid, test_meal, body)
    assert p.cgm_trend == "stable", f"po sestavení: {p.cgm_trend} {p.cgm_trend_rate}"
    await mps.vyhodnot_protokol(db, uid, p)
    assert p.cgm_trend == "stable", f"po vyhodnocení: {p.cgm_trend} {p.cgm_trend_rate}"
    assert p.cgm_trend_rate == pytest.approx(0.0, abs=1e-6)


@pytest.mark.asyncio
async def test_v2c4_detekce_pizzy_nedotcena(db, test_user, test_meal):
    """Stráž (PŘEPSÁNA vědomě — O94 → B, PRUBEH.md 26. 9. 2026: 🗣️ *„ok diky
    za vysvetleni te otazky ok necham na tvem doporuceni"*, balík V3-5).

    Dřív (🔒 O84): detekce čte dál ``cgm_before`` a CGM bez filtrů. Od O94 B
    čte „druhý vzestup" z čisté křivky vybraného senzoru (test
    ``test_o94_pizza_krivka_2026_09_26.py``). Tahle stráž teď hlídá, že na
    ČISTÉ křivce jednoho senzoru se nic nezměnilo: tři večeře se dvěma
    vzestupy a druhou dávkou 2 U ⇒ rozpoznání, čas připomínky i velikost
    druhé dávky přesně jako před V3-D. Uložené ``cgm_before`` se nemění.

    ⭐ UPRAVENO V4-PIZZA — O103 → B (PRUBEH.md 26. 9. 2026 večer, 🗣️ *„ok
    udelejme to jako dalsi projekt po auditu"*): čas připomínky = tvůj
    obvyklý čas druhé dávky (75 min, ⛔ bez −15) má přednost před vrcholem
    (180 − 15 = 165). Rozpoznání (vrchol 180), velikost (2,0 U) i počet
    večerů beze změny."""
    uid = test_user.id

    def krivka(m):
        if m <= 40:
            return 6.0 + 3.0 * m / 40
        if m <= 100:
            return 9.0 - 2.7 * (m - 40) / 60
        if m <= 180:
            return 6.3 + 2.7 * (m - 100) / 80
        return 9.0 - (m - 180) / 60

    for den in (2, 3, 4):
        t = _den(den, 18)
        me = await _jidlo(db, uid, test_meal, t)
        await _davka(db, uid, 5.0, t, meal_event_id=me.id)
        await _davka(db, uid, 2.0, t + timedelta(minutes=75))
        for m in range(0, 241, 10):
            _cgm(db, uid, t + timedelta(minutes=m), krivka(m))
        await db.flush()
        await mps.build_protocol(db, uid, me.id)
        p = await _protokol(db, me.id)
        p.outcome_evaluated = True
        await db.flush()
        assert p.cgm_before == 6.0
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 3
    assert r["protocols_with_second_dose"] == 3
    assert r["avg_second_dose"] == 2.0
    assert r["detected"] is True
    assert r["frequency"] == "3/3"
    assert r["avg_second_rise_time_min"] == 180
    assert r["suggested_notification_delay_min"] == 75  # O103 B (dřív 180 − 15 = 165)


# ═══════════════════════════════════════════════════════════════════════════
# C13 — pokrytí okna AUC (meal_auc_service) ČASEM
# ═══════════════════════════════════════════════════════════════════════════

async def _meal_response(db, uid, meal, body):
    """Jídlo ve 12:00 předevčírem, baseline 6,0 v 11:50, ``body`` =
    ``(minuta, hodnota)`` Libre ⇒ denní výpočet ⇒ řádek ``meal_responses``."""
    t = _den(2, 12)
    me = await _jidlo(db, uid, meal, t)
    _cgm(db, uid, t - timedelta(minutes=10), 6.0, source=LIBRE)
    for m, v in body:
        _cgm(db, uid, t + timedelta(minutes=m), v, source=LIBRE)
    await db.flush()
    await mas.run_daily_meal_calculations(db, uid, t)
    return (await db.execute(
        select(MealResponse).where(MealResponse.meal_event_id == me.id)
    )).scalar_one_or_none()


@pytest.mark.asyncio
async def test_c13_36_minutovych_bodu_v_prvnich_35_min(db, test_user, test_meal):
    """⭐ C13 (STAV testy): 36 minutových bodů v prvních 35 min ⇒ pokrytí
    cca 19 % (35 ze 180 min), ne 100 % (dnes 36 bodů / 36 očekávaných)."""
    mr = await _meal_response(db, test_user.id, test_meal,
                              [(m, 8.0) for m in range(0, 36)])
    assert mr is not None
    assert mr.cgm_coverage_pct == pytest.approx(19.4, abs=0.5), mr.cgm_coverage_pct
    assert mas.je_okno_srovnatelne(mr.cgm_coverage_pct) is False


@pytest.mark.asyncio
async def test_c13_libre_34_bodu_pokryti_nizke(db, test_user, test_meal):
    """⭐ C13 (V3 zadání): Libre (à 1 min) poslal za okno jen 34 bodů
    (100.–133. min, telefon jinak mimo dosah) ⇒ pokrytí ~18 %.
    Dnes 34 / 36 = 94 % ⇒ jídlo by se řadilo mezi „nejlepší / nejhorší"."""
    mr = await _meal_response(db, test_user.id, test_meal,
                              [(m, 8.0) for m in range(100, 134)])
    assert mr is not None
    assert mr.cgm_coverage_pct < 25.0, mr.cgm_coverage_pct
    assert mas.je_okno_srovnatelne(mr.cgm_coverage_pct) is False


@pytest.mark.asyncio
async def test_c13_historie_libre_15_min_je_plne_pokryta(db, test_user, test_meal):
    """⭐ C13: historie Libre po 15 min přes celé okno (13 bodů) ⇒ 100 %.
    Dnes 13 / 36 = 36 % ⇒ plně změřené jídlo by vypadlo ze srovnání."""
    mr = await _meal_response(db, test_user.id, test_meal,
                              [(m, 8.0) for m in range(0, 181, 15)])
    assert mr is not None
    assert mr.cgm_coverage_pct == pytest.approx(100.0, abs=0.1), mr.cgm_coverage_pct
    assert mas.je_okno_srovnatelne(mr.cgm_coverage_pct) is True


@pytest.mark.asyncio
async def test_c13_dira_nad_20_min_se_do_pokryti_nepocita(db, test_user, test_meal):
    """C13: Dexcom-like 5min řada s dírou 40 min (60 → 100) ⇒ pokrytí
    (180 − 40) / 180 = 77,8 %; AUC přes díru se neintegruje (A5)."""
    body = [(m, 8.0) for m in range(0, 181, 5) if not 60 < m < 100]
    mr = await _meal_response(db, test_user.id, test_meal, body)
    assert mr is not None
    assert mr.cgm_coverage_pct == pytest.approx(77.8, abs=0.1), mr.cgm_coverage_pct
    assert mas.je_okno_srovnatelne(mr.cgm_coverage_pct) is True


def test_c13_kontrakt_pro_report():
    """⭐ C13 kontrakt pro V3-A: práh a podmínka srovnatelnosti na jednom
    místě. ``None`` (neznámé pokrytí) ⇒ ⛔ nesrovnávat (DK11)."""
    assert mas.MIN_POKRYTI_SROVNANI_PCT == 70.0
    assert mas.je_okno_srovnatelne(None) is False
    assert mas.je_okno_srovnatelne(69.9) is False
    assert mas.je_okno_srovnatelne(70.0) is True
    t0 = datetime(2026, 9, 1, 12, tzinfo=timezone.utc)
    assert mas.pokryti_okna_casem(
        [t0 + timedelta(minutes=m) for m in range(0, 36)], t0) == pytest.approx(19.44, abs=0.01)
    klauzule = str(mas.srovnatelne_okno_clause())
    assert "cgm_coverage_pct" in klauzule
