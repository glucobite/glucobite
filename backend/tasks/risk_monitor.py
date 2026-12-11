"""
M153: Hypo Risk Monitor — background task.

Checks Hypo Risk Score for all users every 5 minutes.
If score >= 70 and cooldown expired → logs alert.
Flutter polls GET /statistics/hypo-risk for current score.

⛔ 2026-09-01 — ČTI, NEŽ SE NA TENHLE MODUL SPOLEHNEŠ:

Tahle smyčka **NIKOMU NIC NEPOŠLE**. `logger.warning("risk.alert", …)` je
write-only zápis do logu kontejneru; nikdo ho nečte a nikam nevede. Backend
**nemá žádnou push infrastrukturu** (FCM ani APNs — jediné zmínky v repu jsou
komentáře, které to samy přiznávají, viz `routers/post_meal_alerts.py:8`).
Tabulka `device_tokens` drží device JWT hodinek Garmin, ne push tokeny.

Co pacienta reálně upozorní, je **výhradně jeho telefon**: mobil si sám každý
cyklus vytáhne `GET /api/v1/statistics/hypo-risk` a při skóre ≥ 70 si udělá
LOKÁLNÍ notifikaci (`mobile/lib/core/services/background_cgm_service.dart`,
notifikace id 11, kanál `hypo_prediction_alert`). Když Android appku uspí nebo
ji zabije baterie, **nedozví se to nikdo** — tahle smyčka to nezachrání.

⚠️ Nepřidávej sem „posílání alarmu“ bez toho, že vznikne celá push vrstva
(FCM projekt, registrace/rotace tokenů, consent, dedup proti lokálním alarmům,
testy). Půlka téhle cesty je horší než žádná: vypadala by jako pojistka.
"""
from datetime import datetime, timezone
from typing import Dict

# AUDIT-FIX 2026-06 v2: stdlib logging.getLogger neumí structlog kwargs
# (logger.warning("risk.alert", user_id=...)) -> TypeError -> create_task
# vyjimku spolkne -> risk monitor alerty nikdy nebezely. Sjednoceno na
# structlog get_logger jako zbytek backendu.
from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_RISK,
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

_last_alerts: Dict[int, datetime] = {}
COOLDOWN_MINUTES = 30
RISK_THRESHOLD = 70
CHECK_INTERVAL_SEC = 5 * 60


async def check_all_users_risk() -> int:
    """Check risk for all active users. Returns number of users scanned."""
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

    for user_id in user_ids:
        try:
            await _check_user(user_id)
        except Exception as e:
            logger.error(f"risk.check.error user={user_id}: {e}")
    return len(user_ids)


async def _check_user(user_id: int):
    """Check risk for one user with cooldown."""
    from database import AsyncSessionLocal
    from routers.statistics import calculate_risk_score

    now = datetime.now(timezone.utc)
    last = _last_alerts.get(user_id)
    if last and (now - last).total_seconds() / 60 < COOLDOWN_MINUTES:
        return

    async with AsyncSessionLocal() as db:
        risk = await calculate_risk_score(db, user_id)

    if risk.score < RISK_THRESHOLD:
        return

    logger.warning(
        "risk.alert",
        user_id=user_id,
        score=risk.score,
        factors=risk.contributing_factors,
    )
    _last_alerts[user_id] = now


async def schedule_risk_monitor():
    """Run risk check every 5 minutes. Intended for asyncio.create_task()."""
    logger.info("risk.monitor.started")
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_RISK, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_RISK) as got_lock:
                if got_lock:
                    processed = await check_all_users_risk()
                else:
                    logger.info("risk.monitor.skip_locked")
                    processed = 0
            record_success(TASK_RISK, processed=processed or 0)
        except Exception as e:
            record_error(TASK_RISK, e)
            logger.error(f"risk.monitor.error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
