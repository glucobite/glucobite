"""F9 (23. 10. 2026): plánovač darování dat — chystá balíčky do odchozí složky.

⭐ H-5: při ``settings.donation_enabled=False`` tik jen zapíše úspěch
(``processed=0``) a ⛔ NEUDĚLÁ ŽÁDNÝ DB dotaz (vzor ``model_shadow``).
⭐ H-6: max ``MAX_BALICKU_ZA_TIK`` balíčků za tik, každý přes
``sluzba.postav_balicek`` (Semafor(1) + časový strop) ⇒ ⛔ nezdrží jiné smyčky.
⭐ F9-S (25. 10. 2026, majitel: *„to musi byt automaticke … kazdy den se odesle
balicek“*): s nastavenou ``DONATION_DROPBOX_URL`` tik po stavbě odešle čekající
balíčky do přijímací schránky (max ``MAX_ODESLANI_ZA_TIK``, dočasné chyby příští
tik). Bez schránky ⇒ ⛔ nic se neodesílá a ⛔ žádný DB dotaz navíc.
⛔ Výpočet dávky / IOB / alarmy beze změny.
"""
from __future__ import annotations

from typing import Callable, Optional

from config import settings
from tasks.task_registry import (
    TASK_DONATION_EXPORT,
    record_error,
    record_success,
    record_tick,
)
from utils.logging import get_logger
from utils.tasks import scheduler_sleep, scheduler_stopping

logger = get_logger(__name__)

TASK_NAME = TASK_DONATION_EXPORT
INTERVAL_SEC = 3600
PRVNI_BEH_PO_STARTU_SEC = 20 * 60
MAX_BALICKU_ZA_TIK = 3


async def jeden_tik(session_factory: Optional[Callable] = None) -> int:
    """Jeden běh. ⛔ Nikdy nevyhodí. Vrací počet hotových balíčků."""
    record_tick(TASK_NAME, interval_sec=INTERVAL_SEC)
    if not settings.donation_enabled:
        record_success(TASK_NAME, processed=0)  # ⛔ žádný DB dotaz
        return 0
    try:
        if session_factory is None:
            from database import AsyncSessionLocal

            session_factory = AsyncSessionLocal
        from services.donation.konfigurace import R_OK
        from services.donation.sluzba import due_uzivatele, postav_balicek

        async with session_factory() as db:
            uids = await due_uzivatele(db, MAX_BALICKU_ZA_TIK)
        hotovo = 0
        for uid in uids:
            kod = await postav_balicek(uid, "schedule", session_factory=session_factory)
            logger.info("donation_export_monitor.user_done", user_id=uid, reason_code=kod)
            hotovo += 1 if kod == R_OK else 0
        from services.donation.konfigurace import schranka_nastavena

        if schranka_nastavena():
            from services.donation_schranka import odesli_cekajici

            odeslano = await odesli_cekajici(session_factory)
            logger.info("donation_export_monitor.sent", sent=odeslano)
        record_success(TASK_NAME, processed=hotovo)
        return hotovo
    except Exception as exc:  # noqa: BLE001
        record_error(TASK_NAME, exc)
        logger.error("donation_export_monitor.error", error_type=type(exc).__name__)
        return 0


async def schedule_donation_export_monitor():
    """Hlavní smyčka pro ``start_scheduler`` (main.py)."""
    logger.info("donation_export_monitor.started", interval_sec=INTERVAL_SEC,
                enabled=bool(settings.donation_enabled))
    record_tick(TASK_NAME, interval_sec=INTERVAL_SEC)
    await scheduler_sleep(PRVNI_BEH_PO_STARTU_SEC)
    while not scheduler_stopping():
        if not settings.donation_enabled:
            await jeden_tik()  # dormant ⇒ ⛔ ani zámek (ten je DB dotaz)
        else:
            try:
                from utils.db_locks import scheduler_lock

                async with scheduler_lock(TASK_NAME) as got_lock:
                    if got_lock:
                        await jeden_tik()
                    else:
                        logger.info("donation_export_monitor.skip_locked")
            except Exception as exc:  # noqa: BLE001
                record_error(TASK_NAME, exc)
        await scheduler_sleep(INTERVAL_SEC)
