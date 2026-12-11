"""
Meal AUC + Missed Bolus calculation service.

Calculates postprandial CGM response (AUC, peak) for each meal event.
Detects missed boluses (meals without matching insulin dose + CGM rise).

Trigger: Daily CRON at 06:00 UTC or manual /recalculate-meals endpoint.
Pattern: Same as M149 IOB timeline (trigger → calculate → store in DB).
"""
from datetime import datetime, timedelta, timezone
from typing import Iterable, List, Optional, Tuple

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_response import MealResponse
from models.missed_bolus_event import MissedBolusEvent
from utils.insulin_types import is_rapid_type  # AUDIT-FIX 2026-06 2.3
from utils.logging import get_logger

logger = get_logger(__name__)

# Constants
AUC_WINDOW_MIN = 180         # 3h after meal
BASELINE_WINDOW_MIN = 30     # 30min before meal for baseline
MIN_CLEAN_GAP_MIN = 180      # min 3h from previous session for "clean" flag
BOLUS_WINDOW_MIN = 60        # DEPRECATED 2026-07: bolus↔meal pairing now uses
                             # the meal_event_id link, not a ±60min window.
                             # Kept for reference/back-compat; no longer read.
MISSED_BOLUS_RISE = 2.5      # mmol/L CGM rise threshold
MISSED_BOLUS_WINDOW = 90     # check rise within 90min
SESSION_GAP_MIN = 15         # meals within 15min = 1 eating session
# A5 (AUDIT-CODEX-2 2026-07): mezera mezi sousedními CGM čteními, nad kterou
# se AUC segment PŘERUŠÍ (neintegrujeme přes neměřené období). CGM měří po
# ~5 min; 20 min = 4 chybějící body → už reálná díra, ne jitter.
MAX_AUC_GAP_MIN = 20
# ⭐ C13 (V3-D, 2026-09-26): práh pokrytí okna, od kterého smí jídlo do
# SROVNÁNÍ jídel (žebříček „nejlepší / nejhorší" v reportu — V3-A). Stejných
# 70 % jako majitelovo pravidlo Q3 c A pro vyhodnocení jídla (C03). Pod prahem
# se řádek meal_responses dál ukládá (⛔ nic nezmizí potichu, DK11), jen se
# nesrovnává.
MIN_POKRYTI_SROVNANI_PCT = 70.0


def pokryti_okna_casem(casy: List[datetime], meal_ts: datetime) -> float:
    """⭐ C13: pokrytí okna AUC (0–``AUC_WINDOW_MIN``) v % z ČASU, ne z počtu
    bodů. Počítá se přesně ta doba, přes kterou se integruje AUC: úseky mezi
    sousedními body okna s rozestupem ``0 < dt ≤ MAX_AUC_GAP_MIN``. Díra
    > 20 min se nepočítá (A5). Dřív ``počet bodů / 36`` ⇒ minutové CGM mělo
    100 % po 35 minutách a historie Libre po 15 min jen 36 %."""
    konec = meal_ts + timedelta(minutes=AUC_WINDOW_MIN)
    body = sorted(t for t in casy if meal_ts <= t <= konec)
    pokryto = 0.0
    for a, b in zip(body, body[1:]):
        dt = (b - a).total_seconds() / 60.0
        if 0 < dt <= MAX_AUC_GAP_MIN:
            pokryto += dt
    return min(100.0, pokryto / AUC_WINDOW_MIN * 100.0)


def je_okno_srovnatelne(cgm_coverage_pct: Optional[float]) -> bool:
    """⭐ C13 kontrakt pro report (V3-A): smí jídlo do srovnání jídel?
    ``None`` (neznámé pokrytí) ⇒ ⛔ ne (DK11 — chybějící údaj je neznalost)."""
    return cgm_coverage_pct is not None and cgm_coverage_pct >= MIN_POKRYTI_SROVNANI_PCT


def srovnatelne_okno_clause():
    """⭐ C13 kontrakt pro report (V3-A): SQL podmínka do ``.where(...)`` nad
    ``MealResponse`` — totéž co :func:`je_okno_srovnatelne` (NULL ⇒ ne)."""
    return MealResponse.cgm_coverage_pct >= MIN_POKRYTI_SROVNANI_PCT


def _severity(rise: float) -> str:
    if rise < 4.0:
        return "mild"
    if rise < 6.0:
        return "moderate"
    return "severe"


def _cgm_jednoho_senzoru(cgm_all, senzor_podle_id: dict, meal_ts: datetime,
                         prioritni: Optional[str]) -> list:
    """⭐ V3-8 (O96, vlna V5-C): CGM body jen z JEDNOHO senzoru pro jídlo.

    Senzor vybírá TÁŽ funkce jako vyhodnocení jídla
    (``meal_protocol_service.vyber_zdroj_cgm`` nad oknem 0–240 min: jediný
    senzor ⇒ ten; prioritní okno pokryje ⇒ prioritní; jinak ten, který okno
    pokryje sám). Když okno nepokryje sám žádný senzor, ⛔ nemíchá se —
    vezme se prioritní (má-li v okně body), jinak senzor s nejvíc body
    v okně AUC; pokrytí pak vyjde nízké a jídlo do srovnání nejde, ale
    řádek i detekce vynechaného bolusu zůstanou (DK11: nic nezmizí potichu).
    """
    from services.meal_protocol_service import VYHODNOCENI_OKNO_MIN, vyber_zdroj_cgm

    konec = meal_ts + timedelta(minutes=VYHODNOCENI_OKNO_MIN)
    body = [(r.timestamp, senzor_podle_id[id(r)]) for r in cgm_all
            if meal_ts <= r.timestamp <= konec]
    zdroj, _duvod = vyber_zdroj_cgm(body, meal_ts, prioritni)
    if zdroj is None:
        od = meal_ts - timedelta(minutes=BASELINE_WINDOW_MIN)
        do = meal_ts + timedelta(minutes=AUC_WINDOW_MIN)
        pocty: dict = {}
        for r in cgm_all:
            if od <= r.timestamp <= do:
                z = senzor_podle_id[id(r)]
                pocty[z] = pocty.get(z, 0) + 1
        if not pocty:
            return []
        zdroj = prioritni if prioritni in pocty else max(pocty, key=lambda z: (pocty[z], z))
    return [r for r in cgm_all if senzor_podle_id[id(r)] == zdroj]


def _group_into_sessions(
    meals: List[MealEvent],
) -> List[List[MealEvent]]:
    """Group meals within SESSION_GAP_MIN into eating sessions."""
    if not meals:
        return []
    sessions: List[List[MealEvent]] = []
    current: List[MealEvent] = [meals[0]]
    for meal in meals[1:]:
        gap = (meal.timestamp - current[-1].timestamp).total_seconds() / 60
        if gap <= SESSION_GAP_MIN:
            current.append(meal)
        else:
            sessions.append(current)
            current = [meal]
    sessions.append(current)
    return sessions


async def run_daily_meal_calculations(
    db: AsyncSession,
    user_id: int,
    date_to_process: Optional[datetime] = None,
) -> Tuple[int, int]:
    """
    Process meals for one day. Returns (auc_count, missed_count).
    If date_to_process is None, processes yesterday.
    """
    now = datetime.now(timezone.utc)

    if date_to_process is None:
        day = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
    else:
        day = date_to_process.replace(hour=0, minute=0, second=0, microsecond=0)

    day_end = day + timedelta(days=1)

    # FIX 1: Filter out soft-deleted meals
    meals_result = await db.execute(
        select(MealEvent)
        .where(
            MealEvent.user_id == user_id,
            MealEvent.timestamp >= day,
            MealEvent.timestamp < day_end,
            MealEvent.deleted_at.is_(None),
        )
        .order_by(MealEvent.timestamp.asc())
    )
    meals = meals_result.scalars().all()
    if not meals:
        return 0, 0

    # Fetch CGM with ±3h buffer
    # A5 (AUDIT-CODEX-2 2026-07): jen SENZOROVÁ čtení (stejný filtr jako
    # doktorský report CGM_SENSOR_ONLY): NE manuální glukometr (source !=
    # 'manual'), NE kalibrační body, NE smazané. Manuální/kalibrační hodnoty
    # nejsou kontinuální a zkreslují baseline, peak, AUC i missed-bolus detekci.
    # ⭐ V3-8 (O96, vlna V5-C): JEDINÁ definice „reálného CGM" z vyhodnocení
    # jídla (`meal_protocol_service._podminky_realneho_cgm` — navíc bez bodů
    # s příznakem kvality: zamrzlý senzor, zahřívání, neaktivní/prošlý) a
    # ⛔ body DVOU senzorů se nemíchají (DK2) — výběr senzoru níž, per jídlo.
    from services.meal_protocol_service import (
        _klic_zdroje_cgm,
        _podminky_realneho_cgm,
        _prioritni_zdroj_cgm,
    )

    cgm_result = await db.execute(
        select(GlucoseReading)
        .where(*_podminky_realneho_cgm(
            user_id, day - timedelta(hours=3), day_end + timedelta(hours=3)))
        .order_by(GlucoseReading.timestamp.asc())
    )
    cgm_all = cgm_result.scalars().all()
    cgm_senzor = {id(r): _klic_zdroje_cgm(r.source) for r in cgm_all}
    prioritni = await _prioritni_zdroj_cgm(db, user_id)

    # Fetch rapid insulin doses ±1h
    doses_result = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.timestamp >= day - timedelta(hours=1),
            InsulinDose.timestamp <= day_end + timedelta(hours=1),
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
        )
        .order_by(InsulinDose.timestamp.asc())
    )
    doses = doses_result.scalars().all()
    # AUDIT-FIX 2026-06 2.3: lokalni seznam typu nahrazen kanonickym
    # RAPID_TYPES (utils/insulin_types.py) — sjednoceno s IOB a TDD reportem.
    # Nove zahrnuje i "apidra"/"lispro"/"aspart" (stejne jako IOB) a je
    # case-insensitive.
    rapid_doses = [d for d in doses if is_rapid_type(d.insulin_type)]

    # FIX 4: Group meals into sessions for is_clean calculation
    sessions = _group_into_sessions(meals)

    auc_count = 0
    missed_count = 0
    prev_session_time: Optional[datetime] = None
    # L-02 (AUDIT-CODEX 2026-07): sady pro NEGATIVNÍ idempotenci. Recalc uměl
    # jen přepsat/přidat odvozený řádek (upsert), ne ho SMAZAT, když po editaci
    # zdroje už neměl existovat. Tady sbíráme, co po přepočtu má/nemá zůstat, a
    # na konci dne stará neplatná data smažeme.
    evaluated_meal_ids: set = set()   # jídla, která jsme reálně vyhodnotili
    response_meal_ids: set = set()    # jídla s čerstvým MealResponse
    missed_delete_ids: set = set()    # jídla, jejichž missed-bolus MUSÍ zmizet

    for session in sessions:
        session_start = session[0].timestamp

        for meal in session:
            mt = meal.timestamp

            # Skip meals < 3h old (CGM curve incomplete)
            if (now - mt).total_seconds() < AUC_WINDOW_MIN * 60:
                continue
            evaluated_meal_ids.add(meal.id)

            # --- Bolus matching ---
            # 2026-07 single-source-of-truth: a meal's bolus is its LINKED
            # rapid dose (meal_event_id == meal.id, set by auto_link), NOT the
            # closest rapid dose within ±60 min. Timing = linked_dose_ts - meal_ts.
            # If auto_link paired several rapid doses to this meal (only when the
            # Phase-2 follow-up is re-enabled), timing uses the closest one.
            matching = [d for d in rapid_doses if d.meal_event_id == meal.id]
            has_bolus = len(matching) > 0
            bolus_timing = None
            if has_bolus:
                closest = min(matching, key=lambda d: abs((d.timestamp - mt).total_seconds()))
                bolus_timing = int((closest.timestamp - mt).total_seconds() / 60)
                # L-02: jídlo s navázaným bolusem NIKDY není "missed bolus". Když
                # se dávka spárovala až po dřívějším přepočtu (dřív existovala jen
                # přidávací větev `if not has_bolus`, opačná chyběla), starý
                # MissedBolusEvent MUSÍ zmizet. Naplánuj smazání HNED tady (před
                # CGM kontrolami), ať to platí i při řídkém CGM, kdy se k
                # missed-bolus bloku níže vůbec nedostaneme.
                missed_delete_ids.add(meal.id)

            # ⭐ V3-8: body jen JEDNOHO senzoru pro tohle jídlo (DK2).
            cgm = _cgm_jednoho_senzoru(cgm_all, cgm_senzor, mt, prioritni)

            # --- Meal AUC ---
            baseline_readings = [r.value for r in cgm
                                 if (mt - timedelta(minutes=BASELINE_WINDOW_MIN)) <= r.timestamp <= mt]
            if not baseline_readings:
                continue

            baseline = min(baseline_readings)
            auc_end = mt + timedelta(minutes=AUC_WINDOW_MIN)

            # FIX 2: Filter strictly to AUC window for all calculations
            auc_readings = [r for r in cgm if mt <= r.timestamp <= auc_end]

            if len(auc_readings) < 10:
                continue

            # A5 (AUDIT-CODEX-2 2026-07): SKUTEČNÝ lichoběžníkový AUC přes
            # reálné časové rozestupy sousedních čtení (mmol/L·min nad
            # baseline). Dříve fixní `* 5` předpokládal přesně 5min interval →
            # při výpadcích/nepravidelných čteních AUC systematicky zkreslil.
            # Velkou díru (> MAX_AUC_GAP_MIN) segment PŘERUŠÍ (neintegrujeme
            # přes neměřené období) — jinak by lineární interpolace přes díru
            # nadhodnotila/podhodnotila plochu.
            auc = 0.0
            for _a, _b in zip(auc_readings, auc_readings[1:]):
                _dt_min = (_b.timestamp - _a.timestamp).total_seconds() / 60.0
                if _dt_min <= 0 or _dt_min > MAX_AUC_GAP_MIN:
                    continue  # <=0: duplicitní ts; >gap: přerušit přes díru
                _ea = max(0.0, _a.value - baseline)
                _eb = max(0.0, _b.value - baseline)
                auc += (_ea + _eb) / 2.0 * _dt_min
            peak_val = max(r.value for r in auc_readings)
            peak_r = next(r for r in auc_readings if r.value == peak_val)
            peak_min = int((peak_r.timestamp - mt).total_seconds() / 60)

            # ⭐ C13 (V3-D): pokrytí ČASEM (úseky ≤ 20 min, stejné jako AUC),
            # ne `počet bodů / 36` — ta předpokládala 5min kadenci.
            coverage = pokryti_okna_casem([r.timestamp for r in auc_readings], mt)

            # FIX 4: is_clean based on session gap, not individual meal gap
            is_clean = (
                prev_session_time is None
                or (session_start - prev_session_time).total_seconds() >= MIN_CLEAN_GAP_MIN * 60
            )

            # C2 (AUDIT-CODEX-2 2026-07): IDEMPOTENTNÍ upsert místo delete+insert.
            # Dřív dva překryté přepočty oba smazaly starý řádek, oba připravily
            # insert a jeden spadl na uq_meal_response při commitu (500 + částečný
            # stav). ON CONFLICT DO UPDATE (klíč user_id+meal_event_id) je
            # bezpečný i při retry/překryvu. `confirmed`-analogii tu nemáme;
            # `calculated_at` obnovíme na now(), ať odpovídá poslednímu přepočtu
            # (stejně jako dřív nový řádek dostal čerstvý server_default).
            _mr_stmt = pg_insert(MealResponse).values(
                user_id=user_id, meal_event_id=meal.id,
                baseline_cgm=round(baseline, 2), auc_value=round(auc, 1),
                peak_value=round(peak_val, 2), peak_time_min=peak_min,
                cgm_coverage_pct=round(coverage, 1), is_clean=is_clean,
                bolus_timing_min=bolus_timing,
            )
            _mr_stmt = _mr_stmt.on_conflict_do_update(
                index_elements=["user_id", "meal_event_id"],
                set_={
                    "baseline_cgm": _mr_stmt.excluded.baseline_cgm,
                    "auc_value": _mr_stmt.excluded.auc_value,
                    "peak_value": _mr_stmt.excluded.peak_value,
                    "peak_time_min": _mr_stmt.excluded.peak_time_min,
                    "cgm_coverage_pct": _mr_stmt.excluded.cgm_coverage_pct,
                    "is_clean": _mr_stmt.excluded.is_clean,
                    "bolus_timing_min": _mr_stmt.excluded.bolus_timing_min,
                    "calculated_at": func.now(),
                },
            )
            await db.execute(_mr_stmt)
            auc_count += 1
            response_meal_ids.add(meal.id)

            # --- Missed bolus detection ---
            # 2026-07 single-source-of-truth: "missed bolus" = meal with NO
            # linked rapid dose (has_bolus is now the meal_event_id link, above)
            # AND a post-meal CGM rise >= MISSED_BOLUS_RISE. No linked rapid
            # dose == NOT EXISTS a paired bolus for this meal.
            if not has_bolus:
                rise_readings = [r.value for r in cgm
                                 if mt <= r.timestamp <= mt + timedelta(minutes=MISSED_BOLUS_WINDOW)]
                if rise_readings and baseline_readings:
                    rise = max(rise_readings) - min(baseline_readings)
                    if rise >= MISSED_BOLUS_RISE:
                        # C2 (AUDIT-CODEX-2 2026-07): idempotentní upsert (viz
                        # MealResponse výše) místo delete+insert → žádný race na
                        # uq_missed_bolus. `confirmed` VĚDOMĚ nepřepisujeme:
                        # delete+insert ho dřív při každém přepočtu resetoval na
                        # false (a recalc běží po 12 h), takže uživatelovo
                        # potvrzení se ztrácelo — upsert ho teď zachová.
                        _mb_stmt = pg_insert(MissedBolusEvent).values(
                            user_id=user_id, meal_event_id=meal.id,
                            timestamp=mt, cgm_rise_mmol=round(rise, 2),
                            severity=_severity(rise),
                        )
                        _mb_stmt = _mb_stmt.on_conflict_do_update(
                            index_elements=["user_id", "meal_event_id"],
                            set_={
                                "timestamp": _mb_stmt.excluded.timestamp,
                                "cgm_rise_mmol": _mb_stmt.excluded.cgm_rise_mmol,
                                "severity": _mb_stmt.excluded.severity,
                                "calculated_at": func.now(),
                            },
                        )
                        await db.execute(_mb_stmt)
                        missed_count += 1
                    else:
                        # L-02: rise klesl POD práh (např. oprava/smazání CGM
                        # dat) → jídlo už není missed bolus, starý záznam MUSÍ
                        # zmizet (dřív zůstal, protože chyběla mazací větev).
                        missed_delete_ids.add(meal.id)

        # Update prev_session_time after processing entire session
        prev_session_time = session_start

    # L-02 (AUDIT-CODEX 2026-07): negativní idempotence — smaž odvozené řádky,
    # které po tomto přepočtu už nemají existovat. Tenant-scoped (jen daný user).
    #  * MealResponse: jídlo jsme vyhodnotili, ale UŽ nesplnilo podmínky výpočtu
    #    (chybí baseline / < 10 CGM bodů). MealResponse je čistě odvozený (bez
    #    user-confirm pole), takže smazání stale řádku je bezpečné.
    #  * MissedBolusEvent: dávka se spárovala NEBO rise klesl pod práh (viz výše).
    #    Mažeme cíleně (ne set-difference), ať NEzahodíme `confirmed`, dokud
    #    jídlo dál kvalifikuje / když CGM chybí a nelze rozhodnout.
    stale_response_ids = evaluated_meal_ids - response_meal_ids
    if stale_response_ids:
        await db.execute(
            delete(MealResponse).where(
                MealResponse.user_id == user_id,
                MealResponse.meal_event_id.in_(stale_response_ids),
            )
        )
    if missed_delete_ids:
        await db.execute(
            delete(MissedBolusEvent).where(
                MissedBolusEvent.user_id == user_id,
                MissedBolusEvent.meal_event_id.in_(missed_delete_ids),
            )
        )

    await db.commit()
    logger.info("meal_auc.daily.done", user_id=user_id, day=str(day.date()),
                auc=auc_count, missed=missed_count)
    return auc_count, missed_count


async def run_full_historical(db: AsyncSession, user_id: int) -> Tuple[int, int]:
    """Process ALL historical meals. Called on first run or manual trigger."""
    # L-02 (AUDIT-CODEX 2026-07): self-healing invalidace pro SOFT-DELETED
    # jídla. Denní výpočet je z dotazů vylučuje (deleted_at IS NULL) a FK
    # CASCADE se u soft-delete nespustí → jejich meal_responses /
    # missed_bolus_events by tu jinak zůstaly jako sirotci (report by je dál
    # zobrazoval) až do 90d hard-delete. Smažeme je při KAŽDÉM plném přepočtu:
    # uklidí to i historii z doby před touto opravou a případný závod s
    # okamžitou invalidací při mazání jídla. Běží pod meal advisory lockem
    # (drží ho volající — statistics/_bg_meal_recalc, recalc_monitor, hook),
    # takže nekoliduje se souběžným přepočtem.
    _deleted_meal_ids = select(MealEvent.id).where(
        MealEvent.user_id == user_id,
        MealEvent.deleted_at.is_not(None),
    )
    await db.execute(
        delete(MealResponse).where(
            MealResponse.user_id == user_id,
            MealResponse.meal_event_id.in_(_deleted_meal_ids),
        )
    )
    await db.execute(
        delete(MissedBolusEvent).where(
            MissedBolusEvent.user_id == user_id,
            MissedBolusEvent.meal_event_id.in_(_deleted_meal_ids),
        )
    )
    await db.commit()

    # FIX 1: Exclude soft-deleted meals
    oldest_result = await db.execute(
        select(MealEvent.timestamp)
        .where(MealEvent.user_id == user_id, MealEvent.deleted_at.is_(None))
        .order_by(MealEvent.timestamp.asc()).limit(1))
    oldest = oldest_result.scalar()
    if oldest is None:
        return 0, 0

    now = datetime.now(timezone.utc)
    total_auc, total_missed = 0, 0
    current = oldest.replace(hour=0, minute=0, second=0, microsecond=0)
    yesterday = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)

    while current <= yesterday:
        a, m = await run_daily_meal_calculations(db, user_id, current)
        total_auc += a
        total_missed += m
        current += timedelta(days=1)

    return total_auc, total_missed


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ R-1 (revize N1, Q-N1-1, 29. 9. 2026): přepočet jen DOTČENÝCH dnů po
# založení jídla (create / duplicate / ``/sync/push``).
#
# Proč je to totéž jako plný přepočet (pro dotčená jídla):
#   * ``run_daily_meal_calculations`` počítá každý UTC den NEZÁVISLE — jídla
#     dne ``[den, den + 1)``, sezení (≤ 15 min) i ``is_clean`` jen uvnitř dne
#     (``prev_session_time`` začíná každý den od nuly), CGM ±3 h a dávky ±1 h
#     kolem dne jsou jen VSTUP (jídlo je nemění);
#   * nové jídlo tedy změní jen řádky svého dne (samo sebe + sezení / čistotu
#     jídel téhož dne); ``auto_link_meal_to_dose`` váže jen VOLNÉ dávky
#     (``meal_event_id IS NULL``) ⇒ jiným jídlům ``has_bolus`` nemění;
#   * ``run_full_historical`` jde od nejstaršího jídla po VČEREJŠEK (dnešek
#     nezpracuje nikdy) ⇒ totéž omezení tady; den bez živých jídel skončí
#     v ``run_daily_meal_calculations`` hned (nic nemaže) — jako v plném běhu.
# Okraj ±``OKRAJ_DNU_PO_ZALOZENI_H`` h kolem času jídla (sousední den přes
# půlnoc) je pojistka navíc, stejný rozsah jako přestavba sousedů ±4 h (K4).
# ⛔ Výpočet samotný (AUC, baseline, missed bolus, is_clean) beze změny.
# ═══════════════════════════════════════════════════════════════════════════

#: Okraj kolem času nového jídla, ve kterém se berou i sousední UTC dny (h).
OKRAJ_DNU_PO_ZALOZENI_H = 4


def _utc_pulnoc(ts: datetime) -> datetime:
    """UTC půlnoc dne, do kterého ``ts`` patří (naivní čas = UTC)."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


def posledni_zpracovany_den(now: Optional[datetime] = None) -> datetime:
    """Horní mez ``run_full_historical`` (včerejší UTC půlnoc)."""
    now = now or datetime.now(timezone.utc)
    return _utc_pulnoc(now - timedelta(days=1))


def dny_po_zalozeni_jidel(casy: Iterable[Optional[datetime]]) -> List[datetime]:
    """UTC půlnoci dnů, které protíná ``[M − 4 h, M + 4 h]`` pro každé ``M``
    (seřazené, bez duplicit). Bez omezení na „včera" — to se uplatní až při
    výpočtu (``run_meal_days``), stejně jako v ``run_full_historical``."""
    okraj = timedelta(hours=OKRAJ_DNU_PO_ZALOZENI_H)
    dny: set = set()
    for m in casy:
        if m is None:
            continue
        den = _utc_pulnoc(m - okraj)
        konec = _utc_pulnoc(m + okraj)
        while den <= konec:
            dny.add(den)
            den += timedelta(days=1)
    return sorted(dny)


async def run_meal_days(
    db: AsyncSession, user_id: int, dny: Iterable[datetime]
) -> Tuple[int, int]:
    """R-1: ``run_daily_meal_calculations`` jen pro zadané dny (UTC), jen dny
    ≤ včera (jako ``run_full_historical``). Pro každý den výsledek totožný
    s plným přepočtem (den se počítá nezávisle)."""
    vcera = posledni_zpracovany_den()
    total_auc, total_missed = 0, 0
    for den in sorted({_utc_pulnoc(d) for d in dny}):
        if den > vcera:
            continue
        a, m = await run_daily_meal_calculations(db, user_id, den)
        total_auc += a
        total_missed += m
    return total_auc, total_missed
