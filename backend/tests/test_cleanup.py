"""
Cleanup task tests — cleanup_deleted_events, cleanup_expired_tokens.

⚠️  These tests use the `committed_db` fixture (real commits, NOT savepoint-based).
    The cleanup functions open their own DB sessions via AsyncSessionLocal;
    they can only see data that has been COMMITTED to the database at the
    transaction level, not data merely flushed in a savepoint.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from cleanup_tasks import cleanup_deleted_events, cleanup_expired_tokens
from models.meal_event import MealEvent
from models.refresh_token import RefreshToken
from models.user import User
from utils.security import hash_password


# ── fixtures ──────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _always_fresh_pool(fresh_engine_pool):
    """🪤 „Task … attached to a different loop" — proč to tady je.

    Úklidové funkce si **schválně** otevírají vlastní session přes
    ``database.AsyncSessionLocal`` (viz docstring modulu: musí vidět
    COMMITNUTÁ data, ne savepoint). Ta visí na modulovém ``database.engine``
    **s poolem**, kdežto pytest-asyncio dává každému testu vlastní event loop
    ⇒ druhý test si vypůjčí spojení narozené ve smyčce prvního.
    ⇒ Tyhle dva testy padaly **jen ve dvojici** a samostatně procházely.

    Vlastní vysvětlení i léčba jsou u fixture ``fresh_engine_pool``
    v ``tests/conftest.py`` — ⛔ ať to nemá dvě různé verze pravdy.
    """


# ── helpers ───────────────────────────────────────────────────────────────────

async def _create_committed_user(session: AsyncSession) -> User:
    """Create and commit a user for cleanup tests."""
    user = User(
        email=f"cleanup_{uuid.uuid4().hex[:8]}@test.local",
        username=f"cleanup_{uuid.uuid4().hex[:8]}",
        hashed_password=hash_password("TestPass123!"),
        is_active=True,
        is_admin=False,
    )
    session.add(user)
    await session.commit()
    await session.refresh(user)
    return user


# ── cleanup_deleted_events ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cleanup_deleted_events_removes_old(committed_db: AsyncSession):
    """
    Soft-deleted events older than the retention window must be hard-deleted.
    From ZADANI.md section 28.3 TestCleanup specification.
    """
    user = await _create_committed_user(committed_db)
    user_id = user.id  # save before any expire calls

    # Create a soft-deleted event older than 90 days
    old_event = MealEvent(
        user_id=user_id,
        meal_name_snapshot="Stará Pizza",
        idempotency_key=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc),
        portion_value=1.0,
        portion_unit="porce",
        deleted_at=datetime.now(timezone.utc) - timedelta(days=91),
    )
    committed_db.add(old_event)
    await committed_db.commit()
    old_id = old_event.id

    # Create a non-deleted event (should NOT be removed)
    live_event = MealEvent(
        user_id=user_id,
        meal_name_snapshot="Živá Pizza",
        idempotency_key=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc),
        portion_value=1.0,
        portion_unit="porce",
        deleted_at=None,
    )
    committed_db.add(live_event)
    await committed_db.commit()
    live_id = live_event.id

    # Run cleanup (opens its own session via AsyncSessionLocal)
    await cleanup_deleted_events(days=90)

    # Expire to force re-fetch from DB
    committed_db.expire_all()

    # Old soft-deleted event must be gone
    result = await committed_db.get(MealEvent, old_id)
    assert result is None, "Old soft-deleted event was NOT cleaned up"

    # Non-deleted event must remain
    result = await committed_db.get(MealEvent, live_id)
    assert result is not None, "Live event was incorrectly cleaned up"

    # Cleanup after test
    await committed_db.execute(delete(MealEvent).where(MealEvent.user_id == user_id))
    await committed_db.execute(delete(User).where(User.id == user_id))
    await committed_db.commit()


@pytest.mark.asyncio
async def test_cleanup_deleted_events_keeps_recent_soft_deleted(
    committed_db: AsyncSession,
):
    """
    Soft-deleted events within the retention window must NOT be removed.
    """
    user = await _create_committed_user(committed_db)
    user_id = user.id  # save before any expire calls

    # Soft-deleted just 1 day ago — within retention window
    recent_deleted = MealEvent(
        user_id=user_id,
        meal_name_snapshot="Nedávno smazaná Pizza",
        idempotency_key=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc),
        portion_value=1.0,
        portion_unit="porce",
        deleted_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    committed_db.add(recent_deleted)
    await committed_db.commit()
    event_id = recent_deleted.id

    await cleanup_deleted_events(days=90)
    committed_db.expire_all()

    result = await committed_db.get(MealEvent, event_id)
    assert result is not None, "Recently soft-deleted event was cleaned up prematurely"

    # Cleanup
    await committed_db.execute(delete(MealEvent).where(MealEvent.user_id == user_id))
    await committed_db.execute(delete(User).where(User.id == user_id))
    await committed_db.commit()


# ── cleanup_expired_tokens ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_cleanup_expired_tokens_removes_old(committed_db: AsyncSession):
    """
    Expired refresh tokens past the grace period must be hard-deleted.
    From ZADANI.md section 28.3 TestCleanup specification.
    """
    user = await _create_committed_user(committed_db)
    user_id = user.id  # save before any expire calls

    # Token expired 10 days ago (> 7 day grace period)
    expired_token = RefreshToken(
        user_id=user_id,
        token=f"expired_token_{uuid.uuid4().hex}",
        expires_at=datetime.now(timezone.utc) - timedelta(days=10),
    )
    committed_db.add(expired_token)

    # Token still valid (expires in 25 days)
    valid_token = RefreshToken(
        user_id=user_id,
        token=f"valid_token_{uuid.uuid4().hex}",
        expires_at=datetime.now(timezone.utc) + timedelta(days=25),
    )
    committed_db.add(valid_token)
    await committed_db.commit()

    expired_id = expired_token.id
    valid_id = valid_token.id

    await cleanup_expired_tokens(days_grace=7)
    committed_db.expire_all()

    assert await committed_db.get(RefreshToken, expired_id) is None, (
        "Expired token was NOT cleaned up"
    )
    assert await committed_db.get(RefreshToken, valid_id) is not None, (
        "Valid token was incorrectly cleaned up"
    )

    # Cleanup
    await committed_db.execute(
        delete(RefreshToken).where(RefreshToken.user_id == user_id)
    )
    await committed_db.execute(delete(User).where(User.id == user_id))
    await committed_db.commit()


@pytest.mark.asyncio
async def test_cleanup_expired_tokens_keeps_within_grace(
    committed_db: AsyncSession,
):
    """
    Tokens that expired within the grace period must NOT be deleted.
    """
    user = await _create_committed_user(committed_db)
    user_id = user.id  # save before any expire calls

    # Token expired 3 days ago — within 7 day grace period
    grace_token = RefreshToken(
        user_id=user_id,
        token=f"grace_token_{uuid.uuid4().hex}",
        expires_at=datetime.now(timezone.utc) - timedelta(days=3),
    )
    committed_db.add(grace_token)
    await committed_db.commit()
    token_id = grace_token.id

    await cleanup_expired_tokens(days_grace=7)
    committed_db.expire_all()

    result = await committed_db.get(RefreshToken, token_id)
    assert result is not None, "Token within grace period was incorrectly deleted"

    # Cleanup
    await committed_db.execute(
        delete(RefreshToken).where(RefreshToken.user_id == user_id)
    )
    await committed_db.execute(delete(User).where(User.id == user_id))
    await committed_db.commit()
