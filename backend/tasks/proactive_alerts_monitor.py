"""FB-F (2026-07): Proaktivní alert monitor — background task (hodinově).

Pre-computuje per-user proaktivní signály (services/proactive_alerts_service) a
pro GENUINNĚ NOVÉ jemné alerty je EDGE-TRIGGERED zaloguje do notification_log,
aby je mobil mohl surface-nout přes /alerts/proactive BEZ spamu:

  - night_hypo_nudge    (FB-F3) — večer 20–23 h, když je noční-hypo skóre zvýšené;
                                   max 1× za večer.
  - post_exercise_watch (FB-F6) — když bylo dnes cvičení; max 1× za den (od 17 h).
  - weekly_recovery     (FB-F8) — nízká recovery + vysoká variabilita; max 1× / 7 dní.

Edge-trigger = před zápisem se ptáme notification_log, jestli stejný typ už v
příslušném okně padl; když ano, přeskočíme (to je celý anti-spam). FB-F4 (recovery
flag), FB-F5 (rizikové hodiny) a FB-F10 (pokrytí) se NELOGUJÍ — surface-uje je jen
endpoint (poll), ať monitor zůstane jemný. NIC neupravuje inzulín.

Pattern zrcadlí tasks/notification_outcome_monitor.py + post_meal_monitor.py:
tenký scheduler loop, per-user try/except, vlastní DB session, select(User.id)
přes VŠECHNY uživatele (multi-user).
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

# structlog get_logger jako zbytek backendu (kwargs v logu) — viz sesterské tasky.
from utils.logging import get_logger
# P-04 (2026-07): okna alertů jedou v zóně UŽIVATELE z profilu (fallback Prague).
from utils.time_utils import resolve_user_timezone

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_PROACTIVE,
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

CHECK_INTERVAL_SEC = 60 * 60  # 1 h — jemné alerty, hodinová granularita stačí

# Večerní okno pro FB-F3 (LOKÁLNÍ hodina uživatele; P-04 — dřív pražská).
# Ne dřív (ať to není celý den), do 23 ať to stihne padnout i pozdě večer.
EVENING_START_HOUR = 20
EVENING_END_HOUR = 23
# FB-F6 „watch tonight" smí padnout už odpoledne (po cvičení) → vlastní práh.
EXERCISE_START_HOUR = 17


async def _already_logged(db, user_id: int, ntype: str, since: datetime) -> bool:
    """Edge-trigger: padl už stejný typ alertu od `since`? (jádro anti-spamu)."""
    from models.notification_log import NotificationLog

    res = await db.execute(
        select(NotificationLog.id).where(
            NotificationLog.user_id == user_id,
            NotificationLog.type == ntype,
            NotificationLog.fired_at >= since,
        ).limit(1)
    )
    return res.first() is not None


async def _log_alert(db, user_id: int, ntype: str, message: str, extra: dict) -> None:
    """Zaloguj jemný alert do notification_log (mobil ho pak surface-uje přes
    /alerts/proactive). Vzor zápisu = routers/notifications.py."""
    from models.notification_log import NotificationLog

    row = NotificationLog(
        user_id=user_id,
        type=ntype[:40],
        fired_at=datetime.now(timezone.utc),
        # extra = plain JSONB (queryovatelné pro budoucí model → NEšifrujeme; revert D-02).
        extra={"message": message, **(extra or {})},
    )
    db.add(row)
    await db.commit()
    logger.info("proactive.alert_logged", user_id=user_id, type=ntype)


async def _evaluate_user(user_id: int) -> int:
    """Spočítej signály jednoho uživatele a edge-triggered zaloguj nové jemné
    alerty. Vrací počet nově zalogovaných alertů."""
    from database import AsyncSessionLocal
    from services import proactive_alerts_service as pas

    now = datetime.now(timezone.utc)

    logged = 0
    async with AsyncSessionLocal() as db:
        # P-04 (2026-07): večerní okno (20–23 h), kotvy „1× za den/večer" i
        # signály jedou v ZÓNĚ UŽIVATELE z profilu (fallback Europe/Prague) —
        # pro pražské uživatele bitově stejné jako dřívější PRAGUE_TZ.
        user_tz = await resolve_user_timezone(db, user_id)
        now_local = now.astimezone(user_tz)
        hour = now_local.hour
        # Lokální půlnoc dneška → okno „1× za den" (FB-F6).
        today_midnight = now_local.replace(
            hour=0, minute=0, second=0, microsecond=0
        ).astimezone(timezone.utc)
        # Lokálních 18:00 dneška → okno „1× za večer" (FB-F3).
        evening_anchor = now_local.replace(
            hour=18, minute=0, second=0, microsecond=0
        ).astimezone(timezone.utc)

        signals = await pas.compute_proactive_signals(db, user_id, tz=user_tz)

        # --- FB-F3: večerní nudge rizika noční hypo (20–23 h, 1×/večer) ------
        night = signals["night_hypo_risk"]
        if EVENING_START_HOUR <= hour <= EVENING_END_HOUR and night["level"] == "elevated":
            if not await _already_logged(db, user_id, "night_hypo_nudge", evening_anchor):
                await _log_alert(
                    db, user_id, "night_hypo_nudge", pas.MSG_NIGHT_HYPO,
                    {"score": night["score"], "factors": night["factors"]},
                )
                logged += 1

        # --- FB-F6: post-exercise watch (od 17 h, 1×/den) --------------------
        exercise = signals["post_exercise"]
        if exercise["detected"] and hour >= EXERCISE_START_HOUR:
            if not await _already_logged(db, user_id, "post_exercise_watch", today_midnight):
                await _log_alert(
                    db, user_id, "post_exercise_watch", pas.MSG_POST_EXERCISE,
                    {"steps_today": exercise["steps_today"]},
                )
                logged += 1

        # --- FB-F8: týdenní recovery × variabilita (1×/7 dní) ----------------
        weekly = signals["weekly_recovery_variability"]
        if weekly["flag"]:
            week_ago = now - timedelta(days=7)
            if not await _already_logged(db, user_id, "weekly_recovery", week_ago):
                await _log_alert(
                    db, user_id, "weekly_recovery", pas.MSG_WEEKLY_RECOVERY,
                    {"glucose_cv": weekly["glucose_cv"], "hrv_z": weekly["hrv_z"]},
                )
                logged += 1

    return logged


async def check_all_users() -> int:
    """Jeden tik — fan-out přes VŠECHNY uživatele (multi-user). Vrací počet zalogovaných alertů."""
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
    failed = 0
    for uid in user_ids:
        try:
            total += await _evaluate_user(uid)
        except Exception as e:
            failed += 1
            logger.error(f"proactive.check_error user={uid}: {e}")
    if total > 0:
        logger.info("proactive.batch_complete", total_logged=total)
    # ⭐ SECOPS15 (2026-09-25): chyba pacienta se už ⛔ nepolkne do „úspěchu“.
    # Až po doběhnutí VŠECH pacientů (⛔ nikdo nepřijde o svůj běh kvůli cizí
    # chybě) se tik ohlásí jako chybový ⇒ smyčka ``record_error`` ⇒ dohled
    # uvidí ``consecutive_failures`` místo zelené smyčky, která nic nedělá.
    # ⛔ V textu výjimky žádné user_id (registr stejně drží jen název třídy).
    if failed:
        raise ProactiveTickError(
            f"proactive: selhalo {failed} z {len(user_ids)} uživatelů"
        )
    return total


class ProactiveTickError(RuntimeError):
    """Tik doběhl přes všechny pacienty, ale u některých selhal (SECOPS15)."""


async def schedule_proactive_alerts_monitor() -> None:
    """Hlavní smyčka — běží každých CHECK_INTERVAL_SEC. Startuje se přes
    asyncio.create_task v main.py (vedle ostatních monitorů)."""
    logger.info("proactive_alerts_monitor.started", interval_sec=CHECK_INTERVAL_SEC)
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_PROACTIVE, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní
            # tento tik přeskočí (spí dál). Single instance zámek získá vždy.
            async with scheduler_lock(TASK_PROACTIVE) as got_lock:
                if got_lock:
                    processed = await check_all_users()
                else:
                    logger.info("proactive_alerts_monitor.skip_locked")
                    processed = 0
            record_success(TASK_PROACTIVE, processed=processed or 0)
        except Exception as e:
            record_error(TASK_PROACTIVE, e)
            logger.error(f"proactive_alerts_monitor.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
