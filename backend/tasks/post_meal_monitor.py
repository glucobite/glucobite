"""Sprint 11: Post-meal CGM monitor — background task.

Every ``CHECK_INTERVAL_SEC`` walks through meal_events that are between
1.5 h and 2.5 h old for each user. For each event we read the latest
CGM value and decide whether the user should be notified that:

  * CGM > 10.0 mmol/L  → ``high`` (possible correction needed)
  * CGM < 3.9 mmol/L   → ``hypo`` (rescue carbs!)
  * CGM < 4.5 mmol/L   → ``low``  (approaching hypo)
  * otherwise          → in range, no alert

The decision is persisted on the meal_event row (post_meal_notified=True
plus post_meal_alert_level / post_meal_cgm_at_check). The mobile client
polls :mod:`routers.post_meal_alerts` for pending rows and shows a local
notification via ``flutter_local_notifications`` — there is no push
infrastructure on the backend today.

Pattern mirrors :mod:`tasks.outcome_monitor`: a thin scheduler loop that
delegates per-user work, plus structured log events for observability.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# AUDIT-FIX 2026-06 v2: stdlib logging.getLogger neumí structlog kwargs
# (logger.info("x.y", user_id=...)) -> TypeError pri prvnim logu ->
# asyncio.create_task vyjimku spolkne -> post-meal monitor NIKDY nebezel.
# Sjednoceno na structlog get_logger jako zbytek backendu.
from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_POST_MEAL,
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

# 15 min keeps the review window tight without hammering the DB.
# The window below (1.5–2.5h) means each event is visited 4× at most
# before it falls out of the range; the ``post_meal_notified`` flag
# prevents us from acting twice.
CHECK_INTERVAL_SEC = 15 * 60

# Decision thresholds — keep in sync with NotificationService's channel names.
# Sprint 14 FIX-2: the "high" threshold is now per-user (user_profiles.
# post_meal_threshold), loaded in _evaluate_user. ``_DEFAULT_HIGH_THRESHOLD``
# is the fallback when the user has no profile row or left the field NULL.
# Hypo/low remain hardcoded because they are clinical boundaries.
_DEFAULT_HIGH_THRESHOLD = 10.0
_HYPO_THRESHOLD = 3.9
_LOW_THRESHOLD = 4.5


def _classify(cgm: float, high_threshold: float) -> Optional[str]:
    """Return alert level for a CGM reading, or None if in range."""
    if cgm > high_threshold:
        return "high"
    if cgm < _HYPO_THRESHOLD:
        return "hypo"
    if cgm < _LOW_THRESHOLD:
        return "low"
    return None


async def _get_high_threshold(db: AsyncSession, user_id: int) -> float:
    """Sprint 14 FIX-2: load the user's post_meal_threshold override from
    user_profiles, falling back to 10.0 when no profile / NULL."""
    from models.user_profile import UserProfile

    r = await db.execute(
        select(UserProfile.post_meal_threshold).where(
            UserProfile.user_id == user_id
        )
    )
    value = r.scalar_one_or_none()
    if value is None:
        return _DEFAULT_HIGH_THRESHOLD
    try:
        return float(value)
    except (TypeError, ValueError):
        return _DEFAULT_HIGH_THRESHOLD


async def _get_latest_cgm(db: AsyncSession, user_id: int) -> Optional[tuple[float, datetime]]:
    """Latest glucose reading for the user — returns (value, timestamp) or None."""
    from models.glucose_reading import GlucoseReading

    r = await db.execute(
        select(GlucoseReading.value, GlucoseReading.timestamp)
        .where(
            GlucoseReading.user_id == user_id,
            # R1 (RUN8, majitel 5. 11. 2026): smazaná ruční glykémie není vstup.
            GlucoseReading.is_deleted.is_(False),
        )
        .order_by(GlucoseReading.timestamp.desc())
        .limit(1)
    )
    row = r.first()
    return (float(row.value), row.timestamp) if row else None


async def _evaluate_user(user_id: int) -> int:
    """Evaluate pending post-meal checks for a single user. Returns the
    number of meal_events whose flag we flipped this tick."""
    from database import AsyncSessionLocal
    from models.meal_event import MealEvent

    now = datetime.now(timezone.utc)
    window_start = now - timedelta(hours=2, minutes=30)
    window_end = now - timedelta(hours=1, minutes=30)

    async with AsyncSessionLocal() as db:
        events_r = await db.execute(
            select(MealEvent).where(
                MealEvent.user_id == user_id,
                MealEvent.deleted_at.is_(None),
                MealEvent.post_meal_notified == False,  # noqa: E712
                MealEvent.timestamp >= window_start,
                MealEvent.timestamp <= window_end,
            )
        )
        events = list(events_r.scalars().all())
        if not events:
            return 0

        latest = await _get_latest_cgm(db, user_id)
        if latest is None:
            # No CGM at all — leave flags unchanged, we'll try again
            # next tick. If the event ages out of the window we'll
            # simply skip it forever (better than a bogus alert).
            return 0
        cgm_value, cgm_ts = latest

        # Reject stale CGM — e.g. the sensor stopped reporting. The
        # freshness bound mirrors the outer 15-min tick: anything older
        # than 20 min is not a reliable "current" reading.
        if (now - cgm_ts).total_seconds() > 20 * 60:
            logger.info(
                "post_meal.stale_cgm",
                user_id=user_id,
                cgm_age_sec=int((now - cgm_ts).total_seconds()),
            )
            return 0

        # Sprint 14 FIX-2: per-user threshold (falls back to 10.0). Looked
        # up once per tick — negligible cost.
        high_threshold = await _get_high_threshold(db, user_id)

        processed = 0
        for event in events:
            level = _classify(cgm_value, high_threshold)
            event.post_meal_notified = True
            event.post_meal_alert_level = level
            event.post_meal_cgm_at_check = round(cgm_value, 2)
            logger.info(
                "post_meal.evaluated",
                user_id=user_id,
                meal_event_id=event.id,
                meal_name=event.meal_name_snapshot,
                cgm=cgm_value,
                alert_level=level,
                hours_after_meal=round(
                    (now - event.timestamp).total_seconds() / 3600, 1
                ),
            )
            processed += 1
        await db.commit()
        return processed


async def check_all_users_post_meal() -> int:
    """One tick — fan out per-user evaluation. Returns total events processed."""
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
            logger.error(f"post_meal.check_error user={uid}: {e}")
    if total > 0:
        logger.info("post_meal.batch_complete", total_processed=total)
    return total


async def schedule_post_meal_monitor() -> None:
    """Main loop — runs every :data:`CHECK_INTERVAL_SEC`. Use with
    ``asyncio.create_task`` at app startup (alongside risk_monitor and
    outcome_monitor)."""
    logger.info(
        "post_meal_monitor.started", interval_sec=CHECK_INTERVAL_SEC
    )
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_POST_MEAL, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_POST_MEAL) as got_lock:
                if got_lock:
                    processed = await check_all_users_post_meal()
                else:
                    logger.info("post_meal_monitor.skip_locked")
                    processed = 0
            record_success(TASK_POST_MEAL, processed=processed or 0)
        except Exception as e:
            record_error(TASK_POST_MEAL, e)
            logger.error(f"post_meal_monitor.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
