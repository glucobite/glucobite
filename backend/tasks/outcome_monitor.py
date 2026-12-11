"""
M313: Outcome Monitor — background task.
Checks pending meal protocols every hour.
Evaluates outcomes (CGM analysis 4h after meal) for all users.

Pattern: Identical to risk_monitor.py (M153).
"""
from datetime import datetime, timezone
from typing import Dict

# AUDIT-FIX 2026-06 v2: sjednoceni loggeru na structlog (konzistence s
# post_meal_monitor / risk_monitor; zdejsi f-string volani fungovala i se
# stdlib, ale mix obou stylu byl zdrojem TypeError bugu v sesterskych tascich).
from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_OUTCOME,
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

CHECK_INTERVAL_SEC = 60 * 60  # 1 hour — protocols settle over 4h
_last_run: Dict[int, datetime] = {}


async def check_all_users_outcomes() -> int:
    """Evaluate pending outcomes for all active users. Returns total evaluated."""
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

    total_evaluated = 0
    for user_id in user_ids:
        try:
            count = await _evaluate_user(user_id)
            total_evaluated += count
        except Exception as e:
            logger.error(f"outcome.check.error user={user_id}: {e}")

    if total_evaluated > 0:
        logger.info(f"outcome.batch_complete total_evaluated={total_evaluated}")
    return total_evaluated


async def _evaluate_user(user_id: int) -> int:
    """Evaluate pending outcomes for one user."""
    from database import AsyncSessionLocal
    from services.meal_protocol_service import evaluate_pending_outcomes

    async with AsyncSessionLocal() as db:
        try:
            count = await evaluate_pending_outcomes(db, user_id)
            if count > 0:
                logger.info(f"outcome.evaluated user={user_id} count={count}")
            _last_run[user_id] = datetime.now(timezone.utc)
            return count
        except Exception as e:
            logger.error(f"outcome.evaluate_error user={user_id}: {e}")
            return 0


async def schedule_outcome_monitor():
    """Main loop — runs every CHECK_INTERVAL_SEC. For asyncio.create_task()."""
    logger.info(f"outcome_monitor.started interval_sec={CHECK_INTERVAL_SEC}")
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_OUTCOME, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_OUTCOME) as got_lock:
                if got_lock:
                    processed = await check_all_users_outcomes()
                else:
                    logger.info("outcome_monitor.skip_locked")
                    processed = 0
            record_success(TASK_OUTCOME, processed=processed or 0)
        except Exception as e:
            record_error(TASK_OUTCOME, e)
            logger.error(f"outcome_monitor.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
