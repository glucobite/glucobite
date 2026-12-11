import asyncio
import weakref
from collections.abc import Coroutine
from typing import Any

from utils.logging import get_logger

logger = get_logger(__name__)

# Registr běžících fire-and-forget tasků. Dva důvody:
#  1. Držení SILNÉ reference (asyncio jinak může task GC-nout dřív, než doběhne).
#  2. Graceful drain při shutdownu (shutdown_background_tasks) → event-loop se
#     nezavře uprostřed `async with AsyncSessionLocal()` uvnitř tasku, takže se
#     `AsyncSession.close` v __aexit__ stihne await-nout. Bez toho: RuntimeWarning
#     "coroutine 'AsyncSession.close' was never awaited" + riziko nedokončeného
#     zápisu na pozadí při restartu.
_background_tasks: "set[asyncio.Task]" = set()


async def fire_and_forget(coro: Coroutine[Any, Any, Any], name: str = "task") -> None:
    """
    Mandatory wrapper for all background coroutines (fire-and-forget pattern).

    Catches ALL exceptions and logs them with structured context so integration
    failures are always visible in logs but NEVER propagate to the user response.
    (CancelledError NENÍ Exception → korektně propaguje při shutdown drainu.)

    RULE: Never call asyncio.create_task(raw_coroutine()) without this wrapper.

    Usage:
        asyncio.create_task(fire_and_forget(
            _build_meal_protocol(db, user_id, event.id), "meal_protocol"))
    """
    task = asyncio.current_task()
    if task is not None:
        _background_tasks.add(task)
    try:
        await coro
    except Exception as exc:
        logger.error(
            "fire_and_forget.error",
            task_name=name,
            error=str(exc),
            error_type=type(exc).__name__,
            exc_info=True,
        )
    finally:
        if task is not None:
            _background_tasks.discard(task)


async def shutdown_background_tasks(
    timeout: float = 5.0, cancel_timeout: float = 5.0
) -> int:
    """Graceful drain běžících fire-and-forget tasků při vypínání appky.

    Počká ``timeout`` s na doběhnutí, zbytek zruší a nechá doklidit (aby se
    `AsyncSession.close` v __aexit__ stihl await-nout na ještě živém loopu).
    Volá se z app shutdown handleru. Vrací počet zrušených (nedoběhnutých) tasků.

    ⭐ B4 (29. 9. 2026): i úklid zrušených je OMEZENÝ (``cancel_timeout``) —
    dřív ``gather`` bez limitu ⇒ úloha, která zrušení spolkne nebo visí
    v nepřerušitelném čekání, by zasekla vypínání natrvalo (stejné pravidlo
    jako ``shutdown_scheduler_tasks``). Bere jen úlohy AKTUÁLNÍ smyčky.
    """
    loop = asyncio.get_running_loop()
    pending = [t for t in _background_tasks
               if not t.done() and t.get_loop() is loop]
    if not pending:
        return 0
    logger.info("background_tasks.draining", count=len(pending), timeout=timeout)
    _done, still_running = await asyncio.wait(pending, timeout=timeout)
    for t in still_running:
        t.cancel()
    if still_running:
        # Dej zrušeným OMEZENOU šanci na úklid (await close v __aexit__);
        # `wait` nikdy nevyhodí.
        _uklizeno, nedokoncene = await asyncio.wait(
            still_running, timeout=cancel_timeout)
        logger.warning("background_tasks.cancelled", count=len(still_running),
                       not_finished=len(nedokoncene))
    return len(still_running)


# ─── AUD8-035: supervize + graceful drain SCHEDULER smyček ───────────────────
# Aplikace startuje 11 nekonečných `while True` smyček (risk / post_meal /
# outcome / recalc / wearables / dexcom / libre / bolus_outcome /
# notification_outcome / proactive / model_shadow). Dřív vznikaly holým
# `asyncio.create_task(...)`:
#   1. NIKDO nedržel referenci → task mohl teoreticky odejít do GC,
#   2. když smyčka skončila (výjimka mimo její vnitřní try, BaseException),
#      NIKDO se to nedozvěděl — jen po čase zežloutl /health/ops,
#   3. při shutdownu se NEZASTAVOVALY: `shutdown_background_tasks` zná pouze
#      `fire_and_forget` tasky, takže se rovnou disposnul engine POD BĚŽÍCÍM
#      tikem → spojení zmizelo uprostřed DB práce a rozdělaná transakce se
#      neukončila korektně.
#
# Nový model:
#   * `start_scheduler()` — silná reference + done-callback (supervize),
#   * `scheduler_stopping()` — smyčky ho testují v podmínce `while`, takže
#     PRÁVĚ BĚŽÍCÍ tik DOBĚHNE a další už nezačne (to je ta „drain" část),
#   * `shutdown_scheduler_tasks()` — BOUNDED: krátká čekací lhůta, pak cancel,
#     pak krátký úklid. Nikdy nečeká donekonečna (shutdown se nesmí zaseknout)
#     a při startu nedělá vůbec nic (žádné zpomalení bootu).
_scheduler_tasks: "set[asyncio.Task]" = set()
_scheduler_stop = False
# Per-loop, aby Event nikdy nezůstal navázaný na mrtvý event loop (aplikace má
# jeden; testy/skripty si dělají vlastní). WeakKey → záznam zmizí s loopem.
_scheduler_stop_events: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def scheduler_stopping() -> bool:
    """True = aplikace se vypíná; scheduler smyčka má po dokončení tiku skončit."""
    return _scheduler_stop


def _stop_event() -> asyncio.Event:
    loop = asyncio.get_running_loop()
    ev = _scheduler_stop_events.get(loop)
    if ev is None:
        ev = asyncio.Event()
        if _scheduler_stop:
            ev.set()
        _scheduler_stop_events[loop] = ev
    return ev


async def scheduler_sleep(seconds: float) -> None:
    """Interval mezi tiky scheduler smyčky — probudí se OKAMŽITĚ při vypínání.

    Proč ne prosté ``asyncio.sleep``: smyčky spí 5–720 minut, takže by se
    podmínka ``while not scheduler_stopping()`` po dokončení tiku vyhodnotila
    až za hodiny. Při shutdownu by se tedy KAŽDÁ smyčka musela zrušit — včetně
    té, která zrovna dopsala do DB a stihla by skončit sama. Tímhle probuzením
    je „doběhni tik a skonči" reálně dosažitelné.
    """
    if _scheduler_stop:
        return
    try:
        await asyncio.wait_for(_stop_event().wait(), timeout=seconds)
    except asyncio.TimeoutError:
        return  # normální konec intervalu


def request_scheduler_stop() -> None:
    """Nastaví signál pro scheduler smyčky. Idempotentní, nic neblokuje."""
    global _scheduler_stop
    _scheduler_stop = True
    for ev in list(_scheduler_stop_events.values()):
        try:
            ev.set()
        except Exception:  # noqa: BLE001 — signál nesmí shodit shutdown
            logger.warning("scheduler.stop_event_set_failed")


def reset_scheduler_stop() -> None:
    """Jen pro testy — vrátí příznak do výchozího stavu."""
    global _scheduler_stop
    _scheduler_stop = False
    _scheduler_stop_events.clear()


def _on_scheduler_done(task: "asyncio.Task") -> None:
    _scheduler_tasks.discard(task)
    if task.cancelled():
        logger.info("scheduler.cancelled", task_name=task.get_name())
        return
    exc = task.exception()
    if exc is not None:
        # Smyčka umřela na výjimce, kterou její vnitřní try/except nechytil →
        # od téhle chvíle daný monitor NEBĚŽÍ. Dřív to bylo úplně neviditelné.
        logger.error("scheduler.crashed", task_name=task.get_name(),
                     error=str(exc), error_type=type(exc).__name__, exc_info=exc)
    elif not _scheduler_stop:
        # `while True` smyčka nemá důvod skončit sama od sebe mimo shutdown.
        logger.error("scheduler.exited_unexpectedly", task_name=task.get_name())


def start_scheduler(coro: Coroutine[Any, Any, Any], name: str):
    """Spustí supervizovanou scheduler smyčku. Nikdy nevyhodí (start aplikace
    nesmí spadnout kvůli jednomu monitoru) — při selhání vrátí None."""
    try:
        task = asyncio.create_task(coro, name=name)
    except Exception as exc:  # noqa: BLE001
        logger.error("scheduler.start_failed", task_name=name,
                     error=str(exc), error_type=type(exc).__name__)
        coro.close()
        return None
    _scheduler_tasks.add(task)
    task.add_done_callback(_on_scheduler_done)
    logger.info("scheduler.started", task_name=name)
    return task


async def shutdown_scheduler_tasks(
    grace: float = 1.0, cancel_timeout: float = 1.0
) -> int:
    """Zastaví scheduler smyčky PŘED `engine.dispose()`. Vrací počet zrušených.

    Postup (celkem nejvýš ``grace + cancel_timeout`` sekund — shutdown se NESMÍ
    zaseknout natrvalo):
      1. signál `request_scheduler_stop()` — smyčka po dokončení tiku skončí,
      2. ``grace`` s na dobrovolné doběhnutí (typicky doběhne rozdělaný DB tik),
      3. zbytek (skoro vždy jen ty zaparkované v ``asyncio.sleep``) se zruší,
      4. ``cancel_timeout`` s na úklid (rollback/close session na ŽIVÉM loopu).
    """
    request_scheduler_stop()
    pending = [t for t in _scheduler_tasks if not t.done()]
    if not pending:
        return 0
    logger.info("scheduler.draining", count=len(pending), grace=grace)
    _done, still_running = await asyncio.wait(pending, timeout=grace)
    if not still_running:
        return 0
    for t in still_running:
        t.cancel()
    # Zrušeným dej ohraničený čas doklidit; `wait` nikdy nevyhodí.
    await asyncio.wait(still_running, timeout=cancel_timeout)
    logger.info("scheduler.cancelled_pending", count=len(still_running),
                names=sorted(t.get_name() for t in still_running))
    return len(still_running)
