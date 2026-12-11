"""E2: OAuth2 CSRF `state` musí přežít restart backendu — a nesmí zeslábnout.

CO SE DĚLO
----------
``routers/oura.py`` držel rozdělané `state` hodnoty v obyčejném dictu v paměti
procesu (``_pending_states``). Restart backendu uprostřed přihlašování (deploy,
``docker compose up -d``, OOM) mapu vyprázdnil → callback z Oury skončil
hláškou „odkaz je neplatný nebo vypršel" a uživatel neměl jak zjistit proč.
Při víc workerech to selhávalo i bez restartu.

CO SE TÍM ZAJIŠŤUJE
-------------------
A) DOSTUPNOST: `state` vydaný před „restartem" projde i po něm.
B) BEZPEČNOST (nesmí se ztratit):
   * neznámý / podvržený `state` → ODMÍTNUT,
   * prošlý `state` → ODMÍTNUT (a řádek zmizí, nejde „zkusit znovu"),
   * `state` jde použít JEN JEDNOU (replay → odmítnut),
   * `state` z jiného providera se neuplatní,
   * v DB je jen SHA-256 hash, ne plaintext.

DB: in-memory **SQLite** (aiosqlite) — PostgreSQL se nevyžaduje. Tabulka
``oauth_states`` se zakládá z modelu, takže test zároveň ověřuje, že model
i ``DELETE ... RETURNING`` dávají smysl. (Produkce jede na PostgreSQL; ten
RETURNING podporuje taktéž.)

Spuštění (z adresáře backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_oauth_state_persistence_2026_08.py -q --noconftest
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from models.base import Base
from models.oauth_state import OAuthState
from services import oauth_state_service as svc

PROVIDER = "oura"


# ── override: tenhle modul nepotřebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest_asyncio.fixture
async def db():
    """Čerstvá in-memory SQLite session jen s tabulkou ``oauth_states``.

    FK na ``users`` se nevynucuje (SQLite ho má ve výchozím stavu vypnutý),
    takže není potřeba tahat celé schéma.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all, tables=[OAuthState.__table__])
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


async def _row_count(db) -> int:
    return await db.scalar(select(func.count()).select_from(OAuthState))


# ═══════════════════════════════════════════════════════════════════════════
# A) DOSTUPNOST — kvůli tomu to celé je
# ═══════════════════════════════════════════════════════════════════════════
async def test_state_survives_process_restart(db) -> None:
    """Hlavní regrese E2: `state` vydaný „před restartem" projde i po něm.

    Restart se simuluje vyprázdněním paměťové mapy v ``routers/oura.py`` —
    přesně to, co s ní udělá nový proces.
    """
    from routers import oura

    state = await oura._create_state(db, user_id=42)
    assert not state.startswith("s1."), (
        "state se má primárně ukládat do DB, ne do záložní (podepsané) vrstvy")

    oura._spotrebovane_podpisy.clear()  # ← „restart backendu"

    assert await oura._pop_state_user_id(db, state) == 42


async def test_login_url_contains_the_issued_state(db) -> None:
    """Vydaný `state` se opravdu dostane do autorizační URL Oury."""
    from services import oura_auth_service

    state = await svc.create_state(db, 7, PROVIDER)
    assert f"state={state}" in oura_auth_service.get_authorize_url(state)


# ═══════════════════════════════════════════════════════════════════════════
# B) BEZPEČNOST — oprava nesmí nic z toho zeslabit
# ═══════════════════════════════════════════════════════════════════════════
async def test_unknown_state_is_rejected(db) -> None:
    """Podvržený / cizí `state` (CSRF) nesmí projít."""
    await svc.create_state(db, 1, PROVIDER)  # existuje JINÝ, platný state
    assert await svc.consume_state(db, "u" * 64, PROVIDER) is None


@pytest.mark.parametrize("bogus", ["", "   ", "short", "x" * 31])
async def test_empty_or_trivial_state_is_rejected(db, bogus) -> None:
    """Prázdný nebo příliš krátký `state` se odmítne bez sáhnutí do DB."""
    assert await svc.consume_state(db, bogus, PROVIDER) is None


async def test_expired_state_is_rejected_and_removed(db) -> None:
    """Prošlý `state` → odmítnut, a řádek zmizí (nejde „zkusit znovu")."""
    state = await svc.create_state(db, 5, PROVIDER, ttl=timedelta(minutes=10))
    row = await db.scalar(select(OAuthState))
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()

    assert await svc.consume_state(db, state, PROVIDER) is None
    assert await _row_count(db) == 0
    assert await svc.consume_state(db, state, PROVIDER) is None


async def test_state_is_single_use(db) -> None:
    """Replay téhož `state` (odposlechnutá URL) musí selhat."""
    state = await svc.create_state(db, 9, PROVIDER)
    assert await svc.consume_state(db, state, PROVIDER) == 9
    assert await svc.consume_state(db, state, PROVIDER) is None


async def test_state_is_namespaced_by_provider(db) -> None:
    """`state` vydaný pro Ouru se nesmí uplatnit u jiné integrace."""
    state = await svc.create_state(db, 3, PROVIDER)
    assert await svc.consume_state(db, state, "dexcom") is None
    assert await svc.consume_state(db, state, PROVIDER) == 3


async def test_plaintext_state_is_never_stored(db) -> None:
    """V DB smí být jen SHA-256 hash — `state` prochází Ourou, URL a logy."""
    state = await svc.create_state(db, 11, PROVIDER)
    stored = await db.scalar(select(OAuthState.state_hash))
    assert stored != state
    assert stored == svc.hash_state(state)
    assert len(stored) == 64


async def test_states_are_unpredictable(db) -> None:
    """Dvě volání = dvě různé, dostatečně dlouhé náhodné hodnoty."""
    first = await svc.create_state(db, 1, PROVIDER)
    second = await svc.create_state(db, 1, PROVIDER)
    assert first != second
    assert len(first) >= 40 and len(second) >= 40


async def test_expired_rows_are_purged_on_new_login(db) -> None:
    """Úklid: prošlé řádky se zahodí při zahájení dalšího přihlášení."""
    await svc.create_state(db, 1, PROVIDER)
    row = await db.scalar(select(OAuthState))
    row.expires_at = datetime.now(timezone.utc) - timedelta(hours=1)
    await db.commit()

    await svc.create_state(db, 2, PROVIDER)
    assert await _row_count(db) == 1


# ═══════════════════════════════════════════════════════════════════════════
# C) FAIL-SAFE PŘI NEDOSTUPNÉ DB (nasazení kódu před migrací 0074)
# ═══════════════════════════════════════════════════════════════════════════
class _BrokenDb:
    """Session, které každý dotaz spadne (např. tabulka ještě neexistuje)."""

    async def execute(self, *_a, **_kw):
        raise RuntimeError("relation \"oauth_states\" does not exist")

    async def commit(self):
        raise RuntimeError("no transaction")

    async def rollback(self):
        return None

    def add(self, _obj):
        return None


async def test_falls_back_to_memory_when_db_is_unavailable() -> None:
    """Bez DB záložní vrstva — od 28. 10. 2026 podepsaný `state` (⛔ dict
    v paměti) — nikdy ne hůř.

    Důležité pro pořadí nasazení: kód může být na serveru dřív než migrace.
    """
    from routers import oura

    oura._spotrebovane_podpisy.clear()
    broken = _BrokenDb()
    state = await oura._create_state(broken, user_id=77)
    assert state.startswith("s1.")

    assert await oura._pop_state_user_id(broken, state) == 77
    # I ve fallbacku platí jednorázovost…
    assert await oura._pop_state_user_id(broken, state) is None
    # …a neznámý state se odmítne.
    assert await oura._pop_state_user_id(broken, "z" * 64) is None
    oura._spotrebovane_podpisy.clear()


async def test_memory_fallback_still_expires() -> None:
    """I záložní paměťová větev drží 10minutové TTL."""
    from routers import oura

    oura._spotrebovane_podpisy.clear()
    # Podepsaný `state` vydaný před 11 minutami (TTL 10 min).
    state = oura._create_state_signed(
        88, now=datetime.now(timezone.utc) - timedelta(minutes=11))

    assert await oura._pop_state_user_id(_BrokenDb(), state) is None
    oura._spotrebovane_podpisy.clear()
