"""KOTVA: `_pending_states` je ZÁLOHA, ⛔ ne úložiště OAuth `state`.

CO SE TU ZMĚŘILO (23. 9. 2026) — a proč se NIC nepřepsalo
---------------------------------------------------------
Otázka zněla: *co se stane, když backend restartuje uprostřed přihlašování
k Ouře?* Odpověď z repa:

* ``routers/oura.py::_create_state`` vydává `state` **primárně do tabulky
  ``oauth_states``** (migrace ``0074_oauth_states.py`` je v repu),
* paměťová mapa ``_pending_states`` se použije **jen tehdy, když DB vrstva
  selže** (typicky ještě neproběhlá migrace),
* ⇒ restart mezi ``/login`` a ``/callback`` flow ⛔ **nerozbije** — `state`
  přežije v DB. Přežití restartu, jednorázovost, TTL a „v DB jen hash" už
  hlídá ``tests/test_oauth_state_persistence_2026_08.py``.

⇒ ⛔ **Oprava není co dělat.** Nepokryté zůstávalo jediné: že se na ŠŤASTNÉ
CESTĚ do paměti ⛔ vůbec nesáhne. Kdyby se někdo vrátil k „rychlejšímu" dictu
(nebo prohodil pořadí DB → paměť), testy výš by pořád svítily zeleně.

🪤 Mutace, na které tenhle soubor musí zčervenat: v ``_create_state`` volat
``_create_state_signed`` rovnou (bez pokusu o DB), nebo v
``_pop_state_user_id`` zkusit zálohu dřív než DB.

⭐ 28. 10. 2026: záloha už ⛔ není dict ``_pending_states`` v paměti, ale
podepsaný `state` (HMAC, expirace) — hlídá
``tests/test_oura_podepsany_state_2026_10_28.py``.
"""
from __future__ import annotations

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from models.base import Base
from models.oauth_state import OAuthState
from routers import oura


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul si veze vlastní SQLite."""
    yield


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[OAuthState.__table__])
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


@pytest.fixture(autouse=True)
def cista_pamet():
    """Každý test začíná s prázdnou ochranou proti opakování — a uklidí po sobě."""
    oura._spotrebovane_podpisy.clear()
    yield
    oura._spotrebovane_podpisy.clear()


async def test_stastna_cesta_se_pameti_vubec_nedotkne(db):
    """Se zdravou DB se záložní (podepsaná) vrstva nepoužije — tam i zpátky."""
    state = await oura._create_state(db, user_id=7)
    assert not state.startswith("s1."), (
        "`state` skončil v paměti procesu ⇒ restart backendu uprostřed "
        "přihlašování by flow rozbil (a při víc workerech by selhal i bez "
        "restartu). ⭐ Primární cesta je tabulka `oauth_states`."
    )

    assert await oura._pop_state_user_id(db, state) == 7
    assert oura._spotrebovane_podpisy == {}


async def test_state_z_db_prezije_vyprazdneni_pameti(db):
    """Restart = prázdná paměť. `state` z DB musí projít i tak."""
    state = await oura._create_state(db, user_id=42)
    oura._spotrebovane_podpisy.clear()    # ← „restart procesu"
    assert await oura._pop_state_user_id(db, state) == 42


async def test_zaloha_se_pouzije_jen_kdyz_db_selze():
    """Bez DB (rozbitá session) se spadne do paměti — ⛔ nikdy ne dřív."""
    class RozbitaSession:
        async def execute(self, *a, **kw):
            raise RuntimeError("relation \"oauth_states\" does not exist")

        async def rollback(self):
            return None

        async def commit(self):
            raise RuntimeError("no db")

        def add(self, *a, **kw):
            raise RuntimeError("no db")

    state = await oura._create_state(RozbitaSession(), user_id=9)
    assert state.startswith("s1.")
    assert await oura._pop_state_user_id(RozbitaSession(), state) == 9
    # jednorázovost platí i v záloze
    assert await oura._pop_state_user_id(RozbitaSession(), state) is None


def test_poradi_je_DB_pak_pamet_a_je_to_v_kodu_videt():
    """Zdrojová pojistka: paměť je popsaná jako fail-safe, ⛔ ne jako úložiště."""
    import inspect

    src = inspect.getsource(oura._pop_state_user_id)
    poradi_db = src.index("oauth_state_service.consume_state")
    poradi_pamet = src.index("_pop_state_user_id_signed")
    assert poradi_db < poradi_pamet, "paměť se ptá dřív než DB — ⛔ obráceně"

    modul = inspect.getsource(oura)
    assert "JEN JAKO FAIL-SAFE" in modul.upper()


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
