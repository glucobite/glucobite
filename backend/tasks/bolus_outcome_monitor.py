"""F1 (2026-07): Bolus outcome monitor — background task.

Ke každému bolus návrhu (`bolus_suggestions`) apka nabídla dávku; tenhle task
zpětně zhodnotí, jak dopadla glykemie v okně [návrh, +4h], a výsledek zapíše do
`bolus_suggestions.outcome` (JSONB) + `outcome_evaluated_at`. Z logu rozhodnutí
se tím stává trénovací signál (reálné ICR/ISF dle denní doby, override rate,
outcome dávky) pro budoucí model — viz docs/DESIGN-logging-feature.md (Fáze 1).

Vyhodnocují se JEN návrhy starší než ~4 h (post-dose okno už doběhlo), které
mají outcome IS NULL. CGM se čte SENZOROVĚ (source != 'manual', bez kalibrací) —
stejný filtr jako doktorský report (routers/export_report.py, CGM_SENSOR_ONLY);
manuální glukometr a kalibrace nejsou kontinuální a zkreslily by TIR/min. Když
je v okně málo čtení, návrh se přeskočí (outcome zůstane NULL, zkusí se příště,
dokud nevypadne z lookback okna). ⭐ 2026-09-25 (C16): totéž, když čtení
nepokrývají celé okno (max. mezera > 15 min, včetně začátku a konce).

Pattern zrcadlí tasks/post_meal_monitor.py / tasks/recalc_monitor.py: tenký
scheduler loop, per-user try/except, každý uživatel ve vlastní DB session,
select(User.id) přes VŠECHNY uživatele (multi-user, nic natvrdo).
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select

# structlog get_logger jako zbytek backendu — stdlib logging.getLogger neumí
# kwargs (logger.info("x.y", user_id=...)) -> TypeError -> create_task spolkne
# výjimku -> monitor by nikdy neběžel (viz komentáře v sesterských taskech).
from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_BOLUS_OUTCOME,
    record_error,
    record_success,
    record_tick,
)

# S-01 (AUDIT-CODEX-3 2026-07): multi-instance koordinace scheduler smyček
# přes Postgres advisory lock (single instance = zámek vždy volný → no-op).
from utils.db_locks import scheduler_lock

# AUD8-035: signál pro graceful zastavení scheduler smyček při shutdownu.
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

# Kontrola 2× za hodinu. Návrhy se „usadí" až za 4 h, častěji nemá smysl.
CHECK_INTERVAL_SEC = 30 * 60  # 30 min

# Post-dose okno, které musí nejdřív celé doběhnout, než návrh vyhodnotíme.
SETTLE_HOURS = 4
# Nejstarší návrhy, které ještě bereme. Starší ignorujeme, ať donekonečna
# nerescanujeme návrhy, ke kterým už senzorové CGM nikdy nedorazí.
MAX_LOOKBACK_DAYS = 14
# Min. počet senzorových čtení v okně pro smysluplný outcome (jinak skip).
MIN_READINGS = 6
# ⭐ 2026-09-25 (C16): ROZLOŽENÍ, ne jen počet. Max. mezera mezi senzorovými
# čteními v okně [dávka, +4 h] — včetně začátku a konce okna. 6 čtení
# nahromaděných v první půlhodině (výpadek CGM potom) ⛔ není 4h outcome.
# 15 min = týž práh „mám data“ jako vyhodnocení alarmů v2 (DK2).
MAX_MEZERA_MIN = 15.0

# Klinické meze (mmol/L). TIR cíl 3.9–10.0, hypo < 3.9 — shodné s post_meal_monitor.
_HYPO = 3.9
_TIR_LOW = 3.9
_TIR_HIGH = 10.0


def _max_mezera_min(casy: list, w_start: datetime, w_end: datetime) -> float:
    """Největší díra (min) v okně — ⭐ včetně začátku a konce. Prázdné = celé okno.

    ⚠️ Záměrně stejná definice jako
    ``notification_outcome_monitor._max_mezera_min`` (C16: „totéž okno“).
    """
    body = sorted(t for t in casy if t is not None and w_start <= t <= w_end)
    hrany = [w_start, *body, w_end]
    nejvic = max(
        (hrany[i + 1] - hrany[i]).total_seconds() for i in range(len(hrany) - 1)
    )
    return round(nejvic / 60.0, 1)


def _compute_outcome(values: list[float], start_ref: Optional[float]) -> dict:
    """Z chronologické posloupnosti senzorových CGM hodnot spočítá outcome dict.

    `start_ref` = glykemie v čase dávky (bolus_suggestion.current_cgm); když chybí
    (None), použije se první čtení v okně. `delta` = konec − start_ref (čistá změna
    glykemie za post-dose okno — kladné = vzestup). `n_readings` je navíc oproti
    minimálnímu spec, ať je u outcome vidět, z kolika bodů se počítal (confidence).
    """
    min_cgm = round(min(values), 2)
    end_cgm = round(values[-1], 2)
    start = start_ref if start_ref is not None else values[0]
    in_range = sum(1 for v in values if _TIR_LOW <= v <= _TIR_HIGH)
    tir_pct = round(100.0 * in_range / len(values), 1)
    return {
        "min_cgm": min_cgm,
        "hypo": min_cgm < _HYPO,
        "end_cgm": end_cgm,
        "tir_pct": tir_pct,
        "delta": round(end_cgm - start, 2),
        "n_readings": len(values),
    }


async def _evaluate_user(user_id: int) -> int:
    """Vyhodnotí čekající bolus outcomes jednoho uživatele. Vrací počet zapsaných."""
    from database import AsyncSessionLocal
    from models.bolus_suggestion import BolusSuggestion
    from models.glucose_reading import GlucoseReading
    from models.insulin_dose import InsulinDose

    now = datetime.now(timezone.utc)
    settle_before = now - timedelta(hours=SETTLE_HOURS)
    lookback_after = now - timedelta(days=MAX_LOOKBACK_DAYS)

    async with AsyncSessionLocal() as db:
        # C1-fix (2026-07): vyhodnocuj JEN návrhy s REÁLNĚ podanou dávkou —
        # JOIN na insulin_doses přes bolus_suggestion_id (železný link z F1).
        # Bez toho se outcome počítal i pro návrhy, které uživatel nikdy nepodal
        # (nechal si je jen spočítat) → zkreslený trénovací signál. Okno outcome
        # začíná ČASEM DÁVKY (dose.timestamp), ne časem návrhu. Návrhy se
        # suggested_dose <= 0 (hypo guardrail / neterapeutické) přeskakujeme.
        # Settle + lookback meze teď platí na čas dávky (okno = [dávka, +4h]).
        sug_r = await db.execute(
            select(BolusSuggestion, InsulinDose.timestamp)
            .join(
                InsulinDose,
                InsulinDose.bolus_suggestion_id == BolusSuggestion.id,
            )
            .where(
                BolusSuggestion.user_id == user_id,
                # B5 (2026-07): obranný tenant filtr i na straně dávky. Návrh je
                # sice user-scoped, ale FK InsulinDose.bolus_suggestion_id není
                # tenant-scoped — bez tohoto by cizí dávka navázaná na návrh
                # (kdyby prošla zápisovou validací) mohla zkreslit outcome.
                InsulinDose.user_id == user_id,
                BolusSuggestion.outcome.is_(None),
                BolusSuggestion.suggested_dose > 0,
                InsulinDose.is_deleted == False,  # noqa: E712
                # ⭐ C18 / DK3 (V2a-A1, 2026-09-25): prostřik není „podaný
                # návrh" a nezačíná okno vyhodnocení (starší řádky mohou být
                # na návrh ještě navázané).
                InsulinDose.is_prime.is_(False),
                InsulinDose.timestamp <= settle_before,
                InsulinDose.timestamp >= lookback_after,
            )
            .order_by(InsulinDose.timestamp.asc())
        )
        rows = list(sug_r.all())
        if not rows:
            return 0

        processed = 0
        seen: set[int] = set()
        for sug, dose_ts in rows:
            # Jeden návrh může mít víc navázaných dávek (pizza 2. dávka) —
            # bereme NEJDŘÍVĚJŠÍ (řazeno asc); okno začíná první podanou dávkou.
            if sug.id in seen:
                continue
            seen.add(sug.id)

            window_start = dose_ts
            window_end = dose_ts + timedelta(hours=SETTLE_HOURS)

            # Senzorová CGM čtení v okně (bez manuálních a kalibrací) — stejný
            # filtr jako report (export_report.CGM_SENSOR_ONLY), chronologicky.
            rows_r = await db.execute(
                select(GlucoseReading.value, GlucoseReading.timestamp)
                .where(
                    GlucoseReading.user_id == user_id,
                    GlucoseReading.source != "manual",
                    GlucoseReading.is_calibration == False,  # noqa: E712
                    GlucoseReading.is_deleted == False,  # noqa: E712
                    GlucoseReading.timestamp >= window_start,
                    GlucoseReading.timestamp <= window_end,
                )
                .order_by(GlucoseReading.timestamp.asc())
            )
            cteni = list(rows_r.all())
            values = [float(r[0]) for r in cteni]
            if len(values) < MIN_READINGS:
                # Málo dat → necháme NULL a zkusíme příště (retry), dokud návrh
                # nevypadne z lookback okna. Odpovídá „Skip if too few readings".
                continue
            # ⭐ C16 (2026-09-25): i dost bodů může mít díru (výpadek CGM) ⇒
            # min/TIR/konec by se počítaly z kusu okna. ❔ Nevíme ⇒ NULL, retry.
            if _max_mezera_min(
                [r[1] for r in cteni], window_start, window_end
            ) > MAX_MEZERA_MIN:
                continue

            sug.outcome = _compute_outcome(values, sug.current_cgm)
            sug.outcome_evaluated_at = now
            processed += 1

        if processed:
            await db.commit()
            logger.info("bolus_outcome.evaluated", user_id=user_id, count=processed)
        return processed


async def check_all_users() -> int:
    """Jeden tik — fan-out přes VŠECHNY uživatele (multi-user). Vrací počet zapsaných outcomes."""
    from database import AsyncSessionLocal
    from models.user import User

    async with AsyncSessionLocal() as db:
        # AUD7-018 (2026-07): analyzuj JEN aktivní účty. Deaktivace nastaví
        # users.is_active=False (data_subject_service.deactivate); bez filtru
        # by na deaktivovaném účtu dál běžela analýza/integrace/notifikace.
        result = await db.execute(
            select(User.id).where(User.is_active == True)  # noqa: E712
        )
        user_ids = [r[0] for r in result.fetchall()]

    total = 0
    for uid in user_ids:
        try:
            total += await _evaluate_user(uid)
        except Exception as e:
            logger.error(f"bolus_outcome.check_error user={uid}: {e}")
    if total > 0:
        logger.info("bolus_outcome.batch_complete", total_evaluated=total)
    return total


async def schedule_bolus_outcome_monitor() -> None:
    """Hlavní smyčka — běží každých CHECK_INTERVAL_SEC. Startuje se přes
    asyncio.create_task v main.py (vedle ostatních monitorů)."""
    logger.info("bolus_outcome_monitor.started", interval_sec=CHECK_INTERVAL_SEC)
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_BOLUS_OUTCOME, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_BOLUS_OUTCOME) as got_lock:
                if got_lock:
                    processed = await check_all_users()
                else:
                    logger.info("bolus_outcome_monitor.skip_locked")
                    processed = 0
            record_success(TASK_BOLUS_OUTCOME, processed=processed or 0)
        except Exception as e:
            record_error(TASK_BOLUS_OUTCOME, e)
            logger.error(f"bolus_outcome_monitor.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
