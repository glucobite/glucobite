"""
Alembic migration tests — upgrade to head, downgrade to base, upgrade again.

⚠️  CRITICAL: These tests MUST run against real PostgreSQL — NEVER SQLite.
    SQLite does not support TIMESTAMPTZ, PG CHECK constraint syntax, or JSON types.
    False-green migration tests on SQLite hide bugs that only appear in production.

How to run locally:
    docker compose -f docker/docker-compose.yml up -d db
    TEST_DATABASE_URL=postgresql+asyncpg://glucobite:PASSWORD@localhost:5432/glucobite_test \
        pytest backend/tests/test_migrations.py -v

In CI: GitHub Actions spins up a PostgreSQL 15 service container automatically.
"""
import os

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

# ── DB URL (synchronous driver for DDL + Alembic) ────────────────────────────
_ASYNC_URL = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test",
)
# Convert async URL to sync for DDL operations (psycopg2 fallback)
_BASE_SYNC_URL = _ASYNC_URL.replace("+asyncpg", "")

# ═══════════════════════════════════════════════════════════════════════════
# 🔴🔴 VLASTNÍ DATABÁZE (17. 9. 2026) — ⛔ NIKDY zpátky na sdílenou
# ═══════════════════════════════════════════════════════════════════════════
# Do teď tenhle soubor pracoval nad TOUTÉŽ `glucobite_test`, kterou používají
# všechny ostatní testy, a jeho fixtura dělala:
#
#     DROP SCHEMA public CASCADE
#
# ⇒ 🔴 **Zahazoval schéma ostatním testům pod rukama** a na konci ho stavěl
#   zpátky přes `Base.metadata.create_all`.
#
# 🪤 CO SE STALO 17. 9. 2026, když sada poprvé doběhla až sem
# (do té doby se ⛔ nesesbírala — chyběl `psycopg2`, viz requirements-dev):
#
#  1. ⏳ **Zásek na 10+ minut.** `DROP SCHEMA` čeká na zámek, dokud jiné
#     spojení drží otevřenou transakci nad těmi tabulkami. A drží ji —
#     conftest má session-scoped engine. ⇒ Čekání **bez konce**.
#  2. 💥 **Po Ctrl+C zůstala `glucobite_test` BEZ SCHÉMATU.** Přerušení padlo
#     mezi `DROP` a obnovu. Další běh vrátil **136 chyb**
#     `sqlalchemy.exc.ProgrammingError` — a vypadalo to jako 136 NOVÝCH vad.
#
# ⭐⭐ PRAVIDLO: *Test, který mění GLOBÁLNÍ stav sdílený s jinými testy, je
# bomba s časovačem — nezáleží na tom, jak pečlivě po sobě uklízí. Úklid se
# totiž nemusí spustit.*
# ⭐⭐ A druhé: *Destruktivní operaci dělej na vlastním hřišti, ⛔ ne na cizím
# s příslibem, že to vrátíš.*
#
# ⇒ Řešení: **samostatná databáze** `…_migtest`, kterou si tenhle soubor sám
#   založí a sám zahodí. ⛔ Sdílené `glucobite_test` se ⛔ NEDOTKNE.
#   ✅ Nemůže se zaseknout na cizím zámku a ✅ přerušení nikomu neuškodí.
_MIG_DB = "glucobite_migtest"
#: ⭐ SYNCHRONNÍ (psycopg2) — pro DDL a `inspect()` přímo v testu.
_SYNC_URL = _BASE_SYNC_URL.rsplit("/", 1)[0] + "/" + _MIG_DB
#: ⭐ ASYNCHRONNÍ (asyncpg) — pro Alembic. ⛔ Nezaměnit: `migrations/env.py`
#: staví async engine a se synchronním ovladačem skončí na
#: „The asyncio extension requires an async driver to be used".
_ASYNC_MIG_URL = _ASYNC_URL.rsplit("/", 1)[0] + "/" + _MIG_DB
#: Připojení na servisní databázi — jen kvůli CREATE/DROP DATABASE, které
#: ⛔ nejdou spustit zevnitř databáze, které se týkají.
_ADMIN_URL = _BASE_SYNC_URL.rsplit("/", 1)[0] + "/postgres"


def _make_sync_engine():
    """Create a synchronous SQLAlchemy engine pointing to the test DB."""
    try:
        import psycopg2  # noqa: F401 — check driver is available
        return create_engine(_SYNC_URL)
    except ImportError:
        # Fall back to asyncpg DBAPI mode — not ideal but workable for DDL
        return create_engine(_SYNC_URL.replace("postgresql://", "postgresql+psycopg2://"))


@pytest.fixture(scope="module")
def alembic_cfg(tmp_path_factory):
    """Alembic config pointing to backend/alembic.ini."""
    cfg = Config("alembic.ini")
    # Override url in case env var differs — use same DB as tests
    cfg.set_main_option("sqlalchemy.url", _SYNC_URL)
    return cfg


@pytest.fixture(scope="module", autouse=False)
def clean_migration_schema():
    """Prázdná databáze JEN PRO TENHLE SOUBOR (viz blok nahoře).

    ⭐ Založí `glucobite_migtest` nanovo a na konci ji zahodí.
    ⛔ Sdílené `glucobite_test` se ⛔ NEDOTKNE — ani při přerušení.

    🪤 Kdyby po předchozím přerušeném běhu databáze zůstala, `DROP … IF EXISTS`
    ji zahodí. ⇒ Test je **samoopravný**: rozbitý zbytek z minula ⛔ nezpůsobí
    záhadné chyby v dalším běhu (přesně to se 17. 9. stalo).
    """
    # 🔴🔴 NUTNÉ: přesměrovat i ALEMBIC, ⛔ nejen náš engine.
    # 🪤 Past, do které jsem 17. 9. spadl: `cfg.set_main_option("sqlalchemy.url", …)`
    # **nemá žádný účinek**, protože `migrations/env.py:78` si URL bere po svém:
    #     configuration["sqlalchemy.url"] = get_url()   # = settings.database_url
    # ⇒ Alembic dál migroval SDÍLENOU `glucobite_test`, zatímco test se díval
    #   do prázdné `_MIG_DB`. Vypadalo to jako vada migrací; nebyla.
    # ⭐⭐ *Konfigurace, kterou volaný kód přepíše vlastním zdrojem, ⛔ není
    # konfigurace — je to přání.*
    #
    # ⛔ `env.py` ZÁMĚRNĚ neměníme: je to cesta, kterou se migrují ostrá data.
    #    Test si místo toho na dobu svého běhu přepíše `settings.database_url`
    #    a na konci ho vrátí. ⇒ Produkční chování ⛔ beze změny.
    # 🪤 A DRUHÁ past, do které jsem hned nato spadl (17. 9., třetí kolo):
    # dosadil jsem sem `_SYNC_URL` (`postgresql://…`, psycopg2). Jenže
    # `env.py` staví **asynchronní** engine ⇒
    #     InvalidRequestError: The asyncio extension requires an async driver
    #     to be used. The loaded 'psycopg2' is not async.
    # ⭐⭐ *Tatáž databáze potřebuje DVA různé zápisy URL podle toho, kdo se
    # připojuje. Alembic chce async, DDL v testu chce sync — a jméno databáze
    # je jediné, co mají společné.*
    from config import settings as _settings
    _orig_url = _settings.database_url
    try:
        _settings.database_url = _ASYNC_MIG_URL
    except Exception:  # noqa: BLE001 — pydantic může mít model zamčený
        object.__setattr__(_settings, "database_url", _ASYNC_MIG_URL)

    # ⚠️ CREATE/DROP DATABASE ⛔ nesmí běžet v transakci → AUTOCOMMIT.
    admin = create_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        # ⛔ Ukonči cizí spojení, jinak DROP DATABASE čeká. Týká se VÝHRADNĚ
        # `_MIG_DB` — ⛔ nikdy sdílené testovací ani ostré databáze.
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :db AND pid <> pg_backend_pid()"
        ), {"db": _MIG_DB})
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_MIG_DB}"'))
        conn.execute(text(f'CREATE DATABASE "{_MIG_DB}"'))
    admin.dispose()

    yield

    # 🔴 Vrátit URL ostatním testům — ⛔ jinak by po tomhle souboru sahaly
    # na `_MIG_DB`, kterou za chvíli zahodíme.
    try:
        _settings.database_url = _orig_url
    except Exception:  # noqa: BLE001
        object.__setattr__(_settings, "database_url", _orig_url)

    # ⭐ Úklid. Kdyby se nepovedl, ⛔ nikomu to nevadí — příští běh databázi
    # stejně zahodí a založí znovu (viz `DROP … IF EXISTS` výš).
    admin = create_engine(_ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = :db AND pid <> pg_backend_pid()"
        ), {"db": _MIG_DB})
        conn.execute(text(f'DROP DATABASE IF EXISTS "{_MIG_DB}"'))
    admin.dispose()


# ── migration tests (synchronous — alembic uses asyncio.run internally) ───────

def test_upgrade_head_creates_all_tables(
    alembic_cfg, clean_migration_schema
):
    """
    alembic upgrade head must create all 7 expected tables.
    Running this from a synchronous context is intentional:
    env.py calls asyncio.run() internally which requires no running event loop.
    """
    command.upgrade(alembic_cfg, "head")

    engine = _make_sync_engine()
    inspector = inspect(engine)
    existing_tables = set(inspector.get_table_names())
    engine.dispose()

    expected = {
        "users",
        "refresh_tokens",
        "meal_categories",
        "meals",
        "meal_aliases",
        "meal_events",
        "audit_logs",
    }
    assert expected.issubset(existing_tables), (
        f"Missing tables after upgrade head: {expected - existing_tables}"
    )


def test_downgrade_base_drops_all_tables(
    alembic_cfg, clean_migration_schema
):
    """
    alembic downgrade base must remove all application tables.
    alembic_version table is kept by Alembic; application tables must be gone.
    """
    # Ensure we're at head first
    command.upgrade(alembic_cfg, "head")

    command.downgrade(alembic_cfg, "base")

    engine = _make_sync_engine()
    inspector = inspect(engine)
    remaining = set(inspector.get_table_names()) - {"alembic_version"}
    engine.dispose()

    assert remaining == set(), (
        f"Tables still present after downgrade base: {remaining}"
    )


def test_upgrade_after_downgrade_is_idempotent(
    alembic_cfg, clean_migration_schema
):
    """
    Running upgrade head → downgrade base → upgrade head must succeed without errors.
    This is the critical migration round-trip test.
    """
    command.upgrade(alembic_cfg, "head")
    command.downgrade(alembic_cfg, "base")
    command.upgrade(alembic_cfg, "head")   # must not raise

    engine = _make_sync_engine()
    inspector = inspect(engine)
    tables = set(inspector.get_table_names())
    engine.dispose()

    assert "users" in tables
    assert "meal_events" in tables
