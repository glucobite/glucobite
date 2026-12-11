import asyncio
from collections.abc import AsyncGenerator

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

engine = create_async_engine(
    settings.database_url,
    pool_size=settings.db_pool_size,
    max_overflow=settings.db_max_overflow,
    pool_pre_ping=True,
    pool_recycle=settings.db_pool_recycle,
    pool_timeout=30,
    echo=settings.debug,  # SQL logs in dev only — never enable in production
    # ⭐ R2-8 (29. 10. 2026): text výjimek SQLAlchemy ⛔ nenese parametry
    # dotazu (e-mail, bcrypt hash, poznámky) — `str(exc)` končil v logu
    # a v `app_error_log`. Na dotazy samotné nemá vliv.
    hide_parameters=True,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency — yields a session and ensures it is closed after the request."""
    async with AsyncSessionLocal() as session:
        yield session


async def wait_for_db(max_attempts: int = 10) -> None:
    """
    Retry with exponential backoff — PostgreSQL may start slower than the app container.
    Used in startup hook. Raises RuntimeError after max_attempts.
    """
    for attempt in range(max_attempts):
        try:
            async with engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            logger.info("db.connected")
            return
        except Exception as exc:
            if attempt == max_attempts - 1:
                raise RuntimeError(f"DB nedostupná po {max_attempts} pokusech: {exc}") from exc
            wait = min(2**attempt, 30)
            logger.warning(
                "db.connecting",
                attempt=attempt + 1,
                max_attempts=max_attempts,
                wait_s=wait,
                error=str(exc),
            )
            await asyncio.sleep(wait)
