"""AUD8-035 (2026-07-31, P2): schedulery bez supervize a bez graceful drainu.

11 nekonečných smyček vznikalo holým `asyncio.create_task` — nikdo nedržel
referenci, nikdo se nedozvěděl, když smyčka umřela, a při shutdownu se
NEZASTAVOVALY: `shutdown_background_tasks` zná jen `fire_and_forget` tasky,
takže se rovnou disposnul engine POD BĚŽÍCÍM tikem (přerušená DB práce).

Bez PostgreSQL:
    python -m pytest tests/test_scheduler_drain_2026_07.py -q --noconftest
"""
import asyncio
import time

import pytest

from utils import tasks as ut


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


@pytest.fixture(autouse=True)
def _clean_registry():
    ut.reset_scheduler_stop()
    ut._scheduler_tasks.clear()
    yield
    ut.reset_scheduler_stop()
    ut._scheduler_tasks.clear()


def _run(coro):
    return asyncio.run(coro)


def test_running_tick_finishes_before_shutdown_returns():
    """Smyčka uprostřed „DB práce" nesmí být useknutá — má tik DOKONČIT.

    To je jádro nálezu: dřív se hned po drainu fire-and-forget tasků disposnul
    engine, i když scheduler zrovna zapisoval.
    """
    state = {"started": False, "finished": False}

    async def loop_():
        # Struktura je ZÁMĚRNĚ stejná jako u reálných monitorů v tasks/*.py.
        while not ut.scheduler_stopping():
            state["started"] = True
            await asyncio.sleep(0.2)              # „DB práce"
            state["finished"] = True
            await ut.scheduler_sleep(600)         # interval mezi tiky

    async def scenario():
        ut.start_scheduler(loop_(), "fake")
        await asyncio.sleep(0.05)         # ať se tik rozjede
        return await ut.shutdown_scheduler_tasks(grace=1.0, cancel_timeout=0.5)

    cancelled = _run(scenario())
    assert state["started"] and state["finished"], "tik byl useknutý uprostřed práce"
    assert cancelled == 0, "smyčka měla skončit dobrovolně, ne cancelem"


def test_idle_loop_exits_immediately_without_cancel():
    """Smyčka spící mezi tiky se probudí HNED a skončí sama (bez cancelu).

    Bez `scheduler_sleep` by čekala celý interval (5 min – 12 h), takže by ji
    shutdown musel vždycky zrušit.
    """
    async def loop_():
        while not ut.scheduler_stopping():
            await ut.scheduler_sleep(3600)

    async def scenario():
        ut.start_scheduler(loop_(), "idler")
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        cancelled = await ut.shutdown_scheduler_tasks(grace=1.0, cancel_timeout=0.3)
        return cancelled, time.monotonic() - t0

    cancelled, elapsed = _run(scenario())
    assert cancelled == 0, "zaparkovaná smyčka se musí probudit sama"
    assert elapsed < 0.5, f"probuzení trvalo {elapsed:.2f}s"


def test_uninterruptible_sleep_is_cancelled_within_bound():
    """Smyčka v obyčejném `asyncio.sleep` se zruší — a rychle (tvrdý strop)."""
    async def loop_():
        while not ut.scheduler_stopping():
            await asyncio.sleep(3600)

    async def scenario():
        ut.start_scheduler(loop_(), "sleeper")
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        cancelled = await ut.shutdown_scheduler_tasks(grace=0.3, cancel_timeout=0.3)
        return cancelled, time.monotonic() - t0

    cancelled, elapsed = _run(scenario())
    assert cancelled == 1
    assert elapsed < 1.5, f"drain trval {elapsed:.2f}s"


def test_shutdown_is_bounded_even_if_loop_ignores_signal():
    """Zaseknutá smyčka NESMÍ zablokovat vypnutí natrvalo."""
    async def stubborn():
        while True:                      # signál schválně ignoruje
            await asyncio.sleep(0.01)

    async def scenario():
        ut.start_scheduler(stubborn(), "stubborn")
        await asyncio.sleep(0.05)
        t0 = time.monotonic()
        cancelled = await ut.shutdown_scheduler_tasks(grace=0.3, cancel_timeout=0.3)
        return cancelled, time.monotonic() - t0

    cancelled, elapsed = _run(scenario())
    assert cancelled == 1
    assert elapsed < 1.5, f"shutdown se zasekl ({elapsed:.2f}s)"


def test_crashed_loop_is_reported(monkeypatch):
    """Supervize: smrt smyčky se musí objevit v logu (dřív úplně neviditelná)."""
    errors = []
    monkeypatch.setattr(ut.logger, "error",
                        lambda ev, **kw: errors.append((ev, kw)))

    async def boom():
        raise RuntimeError("prasklo")

    async def scenario():
        ut.start_scheduler(boom(), "boomer")
        await asyncio.sleep(0.05)

    _run(scenario())
    assert any(e[0] == "scheduler.crashed" for e in errors), errors
    assert all("prasklo" not in str(e[1].get("task_name")) for e in errors)


def test_silent_exit_is_reported(monkeypatch):
    """Smyčka, která skončí sama bez chyby a mimo shutdown, je taky porucha."""
    errors = []
    monkeypatch.setattr(ut.logger, "error",
                        lambda ev, **kw: errors.append((ev, kw)))

    async def quitter():
        return

    async def scenario():
        ut.start_scheduler(quitter(), "quitter")
        await asyncio.sleep(0.05)

    _run(scenario())
    assert any(e[0] == "scheduler.exited_unexpectedly" for e in errors), errors


def test_all_scheduler_modules_use_the_pattern():
    """Regresní pojistka: nový monitor nesmí vzniknout holým `while True` +
    `asyncio.sleep` — jinak by se zase nezastavil při vypínání."""
    import pathlib

    root = pathlib.Path(__file__).resolve().parent.parent
    offenders = []
    for path in sorted((root / "tasks").glob("*.py")):
        src = path.read_text(encoding="utf-8")
        if "async def schedule" not in src:
            continue
        if "while not scheduler_stopping():" not in src:
            offenders.append(f"{path.name}: chybí `while not scheduler_stopping()`")
        if "await asyncio.sleep(CHECK_INTERVAL_SEC)" in src:
            offenders.append(f"{path.name}: nepřerušitelný interval mezi tiky")
    assert not offenders, offenders


def test_main_starts_schedulers_supervised():
    """main.py nesmí startovat scheduler smyčky holým `asyncio.create_task`."""
    import pathlib
    import re

    src = (pathlib.Path(__file__).resolve().parent.parent / "main.py").read_text(
        encoding="utf-8")
    bare = re.findall(r"asyncio\.create_task\(\s*schedule_\w+", src)
    assert not bare, bare
    assert src.count("start_scheduler(") >= 11


def test_registry_holds_strong_reference():
    """Bez silné reference může asyncio task GC-nout dřív, než doběhne."""
    async def loop_():
        while not ut.scheduler_stopping():
            await asyncio.sleep(0.01)

    async def scenario():
        ut.start_scheduler(loop_(), "ref")
        await asyncio.sleep(0.02)
        held = len(ut._scheduler_tasks)
        await ut.shutdown_scheduler_tasks(grace=0.2, cancel_timeout=0.2)
        return held, len(ut._scheduler_tasks)

    held, after = _run(scenario())
    assert held == 1
    assert after == 0, "task zůstal viset v registru i po vypnutí"
