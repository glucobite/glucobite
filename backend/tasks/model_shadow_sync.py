"""Model A SHADOW scheduler — SAMOSTATNÝ, izolovaný sběr predikce↔realita.

Mirror :mod:`tasks.dexcom_sync` (advisory scheduler_lock, task_registry
record_tick/success/error, tenký try/except loop). Běží jen pro ``user_id=1``.

── KILL-SWITCH ──────────────────────────────────────────────────────────────
Na začátku KAŽDÉHO tiku se čte ``settings.model_shadow_enabled`` (env
``MODEL_SHADOW_ENABLED``, default **False**). Když False → shadow je DORMANT:
tik jen vynuluje in-process rollback stav (aby toggle false→true fungoval jako
manuální reset po auto-disable) a NIC dalšího nedělá. Deploy je tím pádem tichý —
subsystém se probudí, teprve až provozovatel flag zapne (po nasazení modelu).

── IZOLACE / FAIL-SAFE ──────────────────────────────────────────────────────
Nesahá na klinickou cestu (bolus/IOB/notifikace/alerty). ``run_shadow_cycle`` a
``run_actual_fill`` jsou každý ve vlastní session i ve vlastním try/except — pád
jednoho nezhodí druhý ani smyčku. Volání modelu má timeout (viz service). Když
shadow spadne/je pomalý, spolkne se to a appka jede dál, jako by neexistoval.
"""

from utils.logging import get_logger

# O-01: observabilita scheduler smyček (in-memory registry stavu).
from tasks.task_registry import (
    TASK_MODEL_SHADOW,
    record_error,
    record_success,
    record_tick,
)

# S-01: multi-instance koordinace scheduler smyček přes Postgres advisory lock
# (single instance = zámek vždy volný → no-op).
from utils.db_locks import scheduler_lock

# AUD8-035: signál pro graceful zastavení scheduler smyček při shutdownu.
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

# 5 min: shadow není real-time — sbírá data. Delší interval = menší zátěž.
CHECK_INTERVAL_SEC = 5 * 60

# SCOPE guardrail: celý subsystém běží výhradně pro JEDEN účet.
# ⭐ VV-S3 (29. 10. 2026): ⛔ natvrdo `1` — účet z konfigurace
# (`MODEL_SHADOW_USER_ID`, viz `model_shadow_service.shadow_user_id`).
# Nenastaveno ⇒ tik nic nedělá a JEDNOU to řekne v logu (DK11).
_hlaseno_bez_uctu = False


async def _run_once() -> int:
    """Jeden tik práce (uvnitř advisory zámku). Vrací počet nových predikcí."""
    from config import settings
    from database import AsyncSessionLocal
    from services import model_shadow_service as svc

    # KILL-SWITCH — čte se KAŽDÝ tik. False = DORMANT (+ reset rollback stavu).
    if not getattr(settings, "model_shadow_enabled", False):
        svc.reset_shadow_runtime_state()
        return 0

    global _hlaseno_bez_uctu
    uid = svc.shadow_user_id()
    if uid is None:
        if not _hlaseno_bez_uctu:
            # ⭐ R3-5 (3. 11. 2026, DK11): WARNING, ⛔ ne info — shadow je
            # ZAPNUTÝ, a přesto nic neběží (chybí MODEL_SHADOW_USER_ID).
            logger.warning("model_shadow.skipped", reason=svc.SHADOW_NENASTAVEN_REASON,
                           hint="Set MODEL_SHADOW_USER_ID to the account the shadow model runs for")
            _hlaseno_bez_uctu = True
        return 0
    _hlaseno_bez_uctu = False

    processed = 0

    # 1) Nové predikce (izolovaná session + try/except).
    try:
        async with AsyncSessionLocal() as db:
            processed += await svc.run_shadow_cycle(db, uid)
    except Exception as e:  # noqa: BLE001 - chyba cyklu nesmí shodit tik ani fill
        logger.error("model_shadow.cycle_error", error=type(e).__name__)

    # 2) Doplnění reality — vždy, i když cyklus výše selhal (vlastní session).
    try:
        async with AsyncSessionLocal() as db:
            await svc.run_actual_fill(db, uid)
    except Exception as e:  # noqa: BLE001 - chyba fillu nesmí shodit tik
        logger.error("model_shadow.fill_error", error=type(e).__name__)

    return processed


async def schedule_model_shadow() -> None:
    """Hlavní loop — každých :data:`CHECK_INTERVAL_SEC`. Start přes
    ``asyncio.create_task`` při startu aplikace (main.py)."""
    logger.info("model_shadow_sync.started", interval_sec=CHECK_INTERVAL_SEC)
    # AUD8-035: `while True` -> podmínka na signál vypínání. Právě běžící tik
    # DOBĚHNE a další už nezačne, takže se engine nedisposne pod rozdělanou
    # DB prací (viz utils/tasks.shutdown_scheduler_tasks).
    while not scheduler_stopping():
        record_tick(TASK_MODEL_SHADOW, interval_sec=CHECK_INTERVAL_SEC)
        try:
            # S-01: pracuje jen instance, která získá advisory lock; ostatní tik
            # přeskočí. Single instance zámek získá vždy.
            async with scheduler_lock(TASK_MODEL_SHADOW) as got_lock:
                if got_lock:
                    processed = await _run_once()
                else:
                    logger.info("model_shadow_sync.skip_locked")
                    processed = 0
            record_success(TASK_MODEL_SHADOW, processed=processed or 0)
        except Exception as e:  # noqa: BLE001 - loop se NIKDY nesmí ukončit chybou
            record_error(TASK_MODEL_SHADOW, e)
            logger.error(f"model_shadow_sync.loop_error: {e}")
        # AUD8-035: interval, který se při vypínání probudí hned (jinak by se
        # podmínka while vyhodnotila až za minuty/hodiny → nutný cancel).
        await scheduler_sleep(CHECK_INTERVAL_SEC)
