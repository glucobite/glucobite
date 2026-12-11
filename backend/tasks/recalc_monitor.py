"""Report recalc monitor — background task.

Keeps the doctor-report's pre-computed tables fresh WITHOUT the user having
to hit the manual POST endpoints (``/statistics/recalculate-meals`` and
``/statistics/recalculate-isf``). Those endpoints are the ONLY thing that
fills ``meal_responses`` / ``missed_bolus_events`` (via
``meal_auc_service.run_full_historical``) and ``isf_estimates`` (via
``isf_service.calculate_isf_from_corrections``), so without this loop the
report goes stale and shows "insufficient data" until a manual re-run.

Every ``CHECK_INTERVAL_SEC`` we iterate all users and, per user, run the
full historical meal recalculation followed by the ISF recalculation, each
in its own DB session. The service logic is untouched — this module only
schedules the existing services.

Pattern mirrors :mod:`tasks.outcome_monitor` / :mod:`tasks.post_meal_monitor`:
a thin scheduler loop that delegates per-user work, each user wrapped in
try/except so one bad user never aborts the batch and the loop body itself
is guarded so a failure never crashes the app.
"""
from datetime import datetime, timezone
from typing import Dict

# AUDIT-FIX 2026-06 v2: structlog get_logger jako zbytek backendu — stdlib
# logging.getLogger neumí kwargs (logger.info("x.y", user_id=...)) -> TypeError
# pri prvnim logu -> asyncio.create_task vyjimku spolkne -> monitor nikdy nebezi.
from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_RECALC,
    record_error,
    record_success,
    record_tick,
)

# S-01 (AUDIT-CODEX-3 2026-07): multi-instance koordinace scheduler smyček přes
# Postgres advisory lock (single instance = zámek vždy volný → no-op). Nezávislé
# na per-user C2 zámcích uvnitř _recalc_user (jiná lock class, jiná granularita).
from utils.db_locks import scheduler_lock

# AUD8-035: signál pro graceful zastavení scheduler smyček při shutdownu.
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

# Nightly-ish refresh. The sibling monitors all use a fixed second-interval
# sleep loop (risk=5min, post_meal=15min, outcome=1h) rather than wall-clock
# scheduling, so we stay in that idiom with a fixed 12h interval: the report
# tables get refreshed twice a day, which is plenty for a personal DM1 app
# whose data only changes when the user logs meals/doses. A full run
# (run_full_historical walks ~90d per user) is heavy, so we deliberately do
# NOT run it more often than needed.
CHECK_INTERVAL_SEC = 12 * 60 * 60  # 12 hours

_last_run: Dict[int, datetime] = {}


class RecalcTickError(RuntimeError):
    """Tik doběhl přes všechny pacienty, ale přepočet někde selhal (SECOPS15)."""


async def _recalc_user(user_id: int) -> int:
    """Run the full report recalc for one user.

    Mirrors ``routers.statistics._bg_meal_recalc`` + ``_bg_isf_calc``: each
    service call gets its OWN AsyncSessionLocal and its own try/except, so a
    failure in the meal recalc still lets the ISF recalc run (and vice versa).

    ⭐ SECOPS15 (2026-09-25): vrací POČET selhaných částí (0 = vše OK). Chyba
    se dál nepropaguje hned (nezávislost meal/ISF zůstává), ale volající ji
    po doběhnutí všech pacientů ohlásí ⇒ ``record_error``. ``_last_run`` se
    posune ⛔ jen po bezchybném přepočtu.
    """
    failed = 0
    from database import AsyncSessionLocal
    from services.isf_service import calculate_isf_from_corrections
    from services.meal_auc_service import run_full_historical
    from utils.db_locks import (
        LOCK_CLASS_ISF_RECALC,
        LOCK_CLASS_MEAL_RECALC,
        user_recalc_lock,
    )

    # C2 (AUDIT-CODEX-2 2026-07): STEJNÝ per-user advisory zámek jako ruční
    # endpointy (routers/statistics). Kdyby uživatel spustil ruční přepočet a
    # tenhle plánovaný tik se trefil do stejného okna, jeden z nich zámek
    # nezíská a přeskočí — místo aby oba závodily na delete+insert/upsert a
    # jeden spadl na unique constraint.

    # --- Meals: fills meal_responses + missed_bolus_events ------------------
    try:
        async with user_recalc_lock(user_id, LOCK_CLASS_MEAL_RECALC) as got_lock:
            if not got_lock:
                logger.info("recalc.meal.skip_locked", user_id=user_id)
            else:
                async with AsyncSessionLocal() as db:
                    auc, missed = await run_full_historical(db, user_id)
                    logger.info("recalc.meal.done", user_id=user_id, auc=auc, missed=missed)
    except Exception as e:
        failed += 1
        logger.error("recalc.meal.error", user_id=user_id, error=str(e)[:200])

    # --- ISF: fills isf_estimates ------------------------------------------
    try:
        async with user_recalc_lock(user_id, LOCK_CLASS_ISF_RECALC) as got_lock:
            if not got_lock:
                logger.info("recalc.isf.skip_locked", user_id=user_id)
            else:
                async with AsyncSessionLocal() as db:
                    blocks = await calculate_isf_from_corrections(db=db, user_id=user_id)
                    logger.info("recalc.isf.done", user_id=user_id, blocks=blocks)
    except Exception as e:
        failed += 1
        logger.error("recalc.isf.error", user_id=user_id, error=str(e)[:200])

    # --- ⭐ C21 (V2a-A3, Q13 A): pravidelná kontrola IOB za 24 h -------------
    # Dožene přepočet grafu IOB, který se ztratil (restart backendu s
    # čekajícím požadavkem, chyba dřívějšího přepočtu, appka nestihla
    # /iob/recalculate). Stejná fronta jako router/hooky ⇒ neběží přes jiný
    # přepočet (běží-li, zapamatuje se). Chyba = `failed` (SECOPS15).
    try:
        from services.recalc_invalidation import reconcile_iob_recent

        iob_status = await reconcile_iob_recent(user_id)
        if iob_status == "error":
            failed += 1
            logger.error("recalc.iob.error", user_id=user_id)
        else:
            logger.info("recalc.iob.done", user_id=user_id, status=iob_status)
    except Exception as e:
        failed += 1
        logger.error("recalc.iob.error", user_id=user_id, error=str(e)[:200])

    if not failed:
        _last_run[user_id] = datetime.now(timezone.utc)
    return failed


async def recalc_all_users() -> int:
    """One tick — fan out the report recalc across all users. Returns users processed."""
    from sqlalchemy import select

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

    logger.info("recalc.batch_start", users=len(user_ids))
    processed = 0
    failed = 0
    for user_id in user_ids:
        try:
            if await _recalc_user(user_id):
                failed += 1
            else:
                processed += 1
        except Exception as e:
            # Belt-and-suspenders: _recalc_user already guards each service,
            # but keep the per-user boundary so one user never aborts the batch.
            failed += 1
            logger.error("recalc.user.error", user_id=user_id, error=str(e)[:200])
    logger.info(
        "recalc.batch_complete", processed=processed, failed=failed, total=len(user_ids)
    )
    # ⭐ SECOPS15 (2026-09-25): polknutá chyba ⛔ není úspěch. Až po VŠECH
    # pacientech ⇒ výjimka ⇒ smyčka ``record_error`` ⇒ dohled to uvidí.
    if failed:
        raise RecalcTickError(f"recalc: selhalo {failed} z {len(user_ids)} uživatelů")
    return processed


async def schedule_recalc_monitor() -> None:
    """Main loop — runs every :data:`CHECK_INTERVAL_SEC`. Use with
    ``asyncio.create_task`` at app startup (alongside risk_monitor,
    outcome_monitor and post_meal_monitor)."""
    logger.info("recalc_monitor.started", interval_sec=CHECK_INTERVAL_SEC)
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_RECALC, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_RECALC) as got_lock:
                if got_lock:
                    processed = await recalc_all_users()
                else:
                    logger.info("recalc_monitor.skip_locked")
                    processed = 0
            record_success(TASK_RECALC, processed=processed or 0)
        except Exception as e:
            record_error(TASK_RECALC, e)
            logger.error(f"recalc_monitor.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
