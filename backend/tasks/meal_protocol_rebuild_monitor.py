"""⭐ NEW16 (V2b-A2, 2026-09-25): TÝDENNÍ přestavba historie jídel.

ROZHODNUTÍ MAJITELE: Q4 A 🔁 — *„… cron job jednou týdně …"* (pojistka k
přestavbě po každé změně jídla/dávky, C04). KOLO-3 C-3: přestavba do té doby
běžela jen ručně (3. 7. 2026) a nic automatického neexistovalo.

Co dělá: jednou týdně pro každého aktivního uživatele přestaví protokoly jídel
za posledních ``OKNO_DNI`` dní a znovu je vyhodnotí — přes jednotný modul
``services/meal_protocol_rebuild`` (⛔ vlastní pravidla nemá; co smí do
historie a kdy je úspěch, rozhoduje ``meal_protocol_service``).
Hlásí do dohledu (``task_registry``: tick / success / error).

⚠️ Registr je v paměti procesu ⇒ po každém restartu (nasazení) proběhne
první běh ``PRVNI_BEH_PO_STARTU_SEC`` po startu a pak každých 7 dní. Přestavba
je idempotentní, takže běh navíc nevadí.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Callable, Iterable, Optional

from tasks.task_registry import (
    TASK_MEAL_PROTOCOL_REBUILD,
    record_error,
    record_success,
    record_tick,
)
from utils.logging import get_logger
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

TASK_NAME = TASK_MEAL_PROTOCOL_REBUILD
INTERVAL_SEC = 7 * 24 * 60 * 60  # jednou týdně
PRVNI_BEH_PO_STARTU_SEC = 15 * 60  # nezatěžovat start aplikace
OKNO_DNI = 14


async def _aktivni_uzivatele(session_factory: Callable) -> list[int]:
    from sqlalchemy import select

    from models.user import User

    async with session_factory() as db:
        r = await db.execute(select(User.id).where(User.is_active == True))  # noqa: E712
        return [row[0] for row in r.fetchall()]


async def _prestav_vsechny(
    session_factory: Callable, user_ids: Optional[Iterable[int]] = None
) -> int:
    """Přestaví posledních ``OKNO_DNI`` dní u všech (aktivních) uživatelů.
    Chyba jednoho uživatele nezastaví ostatní; na konci se ale nahlásí
    (výjimkou ⇒ ``record_error``), aby ji dohled viděl."""
    from services.meal_protocol_rebuild import prestav_okno

    if user_ids is None:
        user_ids = await _aktivni_uzivatele(session_factory)
    od = datetime.now(timezone.utc) - timedelta(days=OKNO_DNI)
    celkem = 0
    selhalo: list[int] = []
    for uid in user_ids:
        try:
            async with session_factory() as db:
                v = await prestav_okno(db, uid, od, None)
            celkem += v.prestaveno
            logger.info("meal_protocol_rebuild_monitor.user_done", user_id=uid, **v.jako_dict())
            if v.chyb:
                selhalo.append(uid)
        except Exception as exc:  # noqa: BLE001
            selhalo.append(uid)
            logger.error(
                "meal_protocol_rebuild_monitor.user_failed",
                user_id=uid, error_type=type(exc).__name__, error=str(exc)[:200],
            )
    if selhalo:
        raise RuntimeError(f"přestavba selhala u {len(selhalo)} uživatel(ů)")
    return celkem


async def jeden_tik(
    session_factory: Optional[Callable] = None,
    user_ids: Optional[Iterable[int]] = None,
) -> int:
    """Jeden běh úlohy s hlášením do dohledu. ⛔ Nikdy nevyhodí."""
    record_tick(TASK_NAME, interval_sec=INTERVAL_SEC)
    try:
        if session_factory is None:
            from database import AsyncSessionLocal

            session_factory = AsyncSessionLocal
        n = await _prestav_vsechny(session_factory, user_ids)
        record_success(TASK_NAME, processed=n)
        logger.info("meal_protocol_rebuild_monitor.done", prestaveno=n)
        return n
    except Exception as exc:  # noqa: BLE001
        record_error(TASK_NAME, exc)
        logger.error(
            "meal_protocol_rebuild_monitor.error",
            error_type=type(exc).__name__, error=str(exc)[:200],
        )
        return 0


async def schedule_meal_protocol_rebuild_monitor():
    """Hlavní smyčka pro ``start_scheduler`` (main.py)."""
    logger.info("meal_protocol_rebuild_monitor.started", interval_sec=INTERVAL_SEC)
    # Tik hned při startu ⇒ dohled úlohu nevidí jako „chybějící" (missing),
    # dokud neproběhne první běh.
    record_tick(TASK_NAME, interval_sec=INTERVAL_SEC)
    await scheduler_sleep(PRVNI_BEH_PO_STARTU_SEC)
    while not scheduler_stopping():
        # S-01: zámek proti souběhu instancí, jakmile má úloha přidělené číslo
        # v utils/db_locks.SCHEDULER_LOCK_IDS (viz záznam V2b-A2 „Předat").
        # Bez něj běží bez zámku — přestavba je idempotentní (single instance).
        try:
            from utils.db_locks import SCHEDULER_LOCK_IDS, scheduler_lock
        except Exception:  # noqa: BLE001
            SCHEDULER_LOCK_IDS, scheduler_lock = {}, None
        if scheduler_lock is not None and TASK_NAME in SCHEDULER_LOCK_IDS:
            try:
                async with scheduler_lock(TASK_NAME) as got_lock:
                    if got_lock:
                        await jeden_tik()
                    else:
                        logger.info("meal_protocol_rebuild_monitor.skip_locked")
            except Exception as exc:  # noqa: BLE001
                record_error(TASK_NAME, exc)
        else:
            await jeden_tik()
        await scheduler_sleep(INTERVAL_SEC)
