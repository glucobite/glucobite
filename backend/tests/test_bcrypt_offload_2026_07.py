"""AUD8-030 (2026-07-31, P2): bcrypt nesmí blokovat event loop.

`utils/security.hash_password` / `verify_password` (bcrypt rounds=12, ~300 ms
čistého CPU) se volaly PŘÍMO z async cest (login, změna hesla, registrace, reset).
Backend běží s jedním workerem → po dobu hashe neprošel ŽÁDNÝ jiný request
(ani zápis CGM, ani vyhodnocení alarmu). Burst loginů = zamrzlá aplikace.

Testy ověřují (a) že se hashovací parametry NEZMĚNILY, (b) že async varianty
opravdu pouští loop dál.

Bez PostgreSQL:
    python -m pytest tests/test_bcrypt_offload_2026_07.py -q --noconftest
"""
import asyncio
import time

import pytest

from utils import security


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


PW = "Sprava-Dlouhe-Heslo-2026!"


def _run(coro):
    return asyncio.run(coro)


def test_async_wrappers_are_compatible_with_sync_hashes():
    """Async varianta MUSÍ ověřit hash vyrobený synchronní variantou a naopak —
    jinak by nasazení odstřihlo všechny existující uživatele."""
    sync_hash = security.hash_password(PW)
    assert _run(security.verify_password_async(PW, sync_hash)) is True
    assert _run(security.verify_password_async("spatne", sync_hash)) is False

    async_hash = _run(security.hash_password_async(PW))
    assert security.verify_password(PW, async_hash) is True
    assert async_hash != sync_hash  # náhodná sůl


def test_hashing_parameters_unchanged():
    """rounds=12, schéma bcrypt — audit výslovně zakazuje měnit parametry."""
    h = security.hash_password(PW)
    assert h.startswith("$2b$12$"), h[:10]
    assert security.pwd_context.schemes() == ("bcrypt",)


def test_event_loop_stays_responsive_during_password_burst():
    """Během souběžných ověření hesla musí loop dál obsluhovat jiné korutiny.

    Měří se počet tiků „srdce" (sleep 5 ms). Při blokujícím bcryptu na loopu jich
    proběhne řádově jednotky; při offloadu do vlákna stovky. Práh je záměrně
    velmi nízký, aby test nebyl citlivý na výkon stroje.
    """
    hashed = security.hash_password(PW)

    async def scenario():
        ticks = 0
        stop = False

        async def heartbeat():
            nonlocal ticks
            while not stop:
                await asyncio.sleep(0.005)
                ticks += 1

        hb = asyncio.create_task(heartbeat())
        await asyncio.sleep(0.02)  # ať se srdce rozběhne
        t0 = time.monotonic()
        await asyncio.gather(*[
            security.verify_password_async(PW, hashed) for _ in range(8)
        ])
        elapsed = time.monotonic() - t0
        stop = True
        hb.cancel()
        try:
            await hb
        except asyncio.CancelledError:
            pass
        return ticks, elapsed

    ticks, elapsed = _run(scenario())
    # Sanity: bcrypt opravdu něco počítal (jinak by test nic neměřil).
    assert elapsed > 0.05, f"bcrypt podezřele rychlý ({elapsed:.3f}s)"
    expected = elapsed / 0.005
    assert ticks > max(5, expected * 0.2), (
        f"loop byl během hashování zablokovaný: {ticks} tiků za {elapsed:.2f}s"
    )


def test_concurrency_is_bounded():
    """Semafor drží počet souběžných bcryptů pod stropem (ochrana thread poolu,
    který sdílí zbytek aplikace)."""
    peak = 0
    live = 0
    real = security.verify_password

    def _spy(plain, hashed):
        nonlocal peak, live
        live += 1
        peak = max(peak, live)
        try:
            return real(plain, hashed)
        finally:
            live -= 1

    async def burst():
        await asyncio.gather(*[
            security.verify_password_async(PW, hashed) for _ in range(12)
        ])

    hashed = security.hash_password(PW)
    security.verify_password = _spy
    try:
        _run(burst())
    finally:
        security.verify_password = real

    assert peak <= security._BCRYPT_MAX_CONCURRENCY, peak
