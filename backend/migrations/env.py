import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.ext.asyncio import async_engine_from_config

# Import all models so Alembic autogenerate can detect them
from models import Base  # noqa: F401 — side-effect: registers all models

config = context.config

# ⛔⛔ 2026-09-04 — TENHLE BLOK OSLEPIL CELÝ BACKEND. Čti, než na něj sáhneš.
#
# 🪤 `logging.config.fileConfig()` má ve výchozím stavu
# **`disable_existing_loggers=True`** a aplikuje `[logger_root] level = WARN`
# z `alembic.ini`. ⇒ Když `main.py` spustí `command.upgrade()` při startu,
# alembic načte tenhle soubor, přepíše logování **celého procesu** na WARN —
# a ⛔ **tak to zůstane do konce jeho života**.
#
# ⛔ Důsledek: od první migrace se zahodí ÚPLNĚ VŠECHNO pod WARNING —
# `startup.migrate_seed.done`, všech 14 `*_sync.started`,
# `wearables.batch_start`, i `wearables.oura.done` se `status=error`.
# ⚠️ **Odhaleno 4. 9. 2026**: backend měl za 48 h v logu **19 řádků** a Oura
# tři dny tiše nesynchronizovala, ⛔ protože to selhání se logovalo jako INFO.
# 📌 Poznávací znamení v logu: prefix `WARNI [jmeno.loggeru]` — to je
# `%(levelname)-5.5s` z `[formatter_generic]` níž v `alembic.ini`,
# ⛔ ne náš structlog (ten píše čistý JSON).
#
# ⭐ OPRAVA MÁ DVĚ ČÁSTI, ⛔ obě jsou nutné:
#   1. `disable_existing_loggers=False` — ⛔ nevypínat cizí loggery
#   2. `configure_logger` — když migraci pouští **aplikace**, logování si
#      nastavuje ⭐ **ona** (`utils/logging.py`) a alembic do toho ⛔ nesmí.
#      `main.py` proto posílá `alembic_cfg.attributes["configure_logger"] = False`.
# ⭐ Při ručním `alembic upgrade head` z příkazové řádky atribut chybí →
#    výchozí `True` → formátování z `alembic.ini` funguje jako dřív.
if config.config_file_name is not None and config.attributes.get(
    "configure_logger", True
):
    fileConfig(config.config_file_name, disable_existing_loggers=False)

target_metadata = Base.metadata


def get_url() -> str:
    """Read DATABASE_URL from environment via Settings (respects .env file)."""
    from config import settings
    return settings.database_url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode (no DB connection — generates SQL script)."""
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection):
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode with an async engine."""
    configuration = config.get_section(config.config_ini_section, {})
    configuration["sqlalchemy.url"] = get_url()

    connectable = async_engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
