"""
Repository-layer unit tests — UserRepository, MealCategoryRepository,
MealEventRepository. All tests use the savepoint-based `db` fixture.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal_event import MealEvent
from repositories.meal_category_repo import MealCategoryRepository
from repositories.meal_event_repo import MealEventRepository
from repositories.user_repo import UserRepository
from utils.security import hash_password


# ── UserRepository ────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_user_repo_get_by_email_found(db: AsyncSession, test_user):
    """get_by_email returns the correct user."""
    repo = UserRepository(db)
    found = await repo.get_by_email(test_user.email)

    assert found is not None
    assert found.id == test_user.id


@pytest.mark.asyncio
async def test_user_repo_get_by_email_not_found(db: AsyncSession):
    """get_by_email returns None for an unknown email."""
    repo = UserRepository(db)
    result = await repo.get_by_email("nobody@nowhere.invalid")

    assert result is None


@pytest.mark.asyncio
async def test_user_repo_create(db: AsyncSession):
    """UserRepository.create persists a new user and returns it with an id."""
    repo = UserRepository(db)
    uid = uuid.uuid4().hex[:8]
    user = await repo.create(
        email=f"repo_{uid}@test.local",
        username=f"repo_{uid}",
        hashed_password=hash_password("Password1!"),
        is_admin=False,
    )

    assert user.id is not None
    assert user.email == f"repo_{uid}@test.local"
    assert user.is_admin is False


@pytest.mark.asyncio
async def test_user_repo_get_by_id(db: AsyncSession, test_user):
    """get_by_id returns the user for a known id."""
    repo = UserRepository(db)
    found = await repo.get_by_id(test_user.id)

    assert found is not None
    assert found.email == test_user.email


# ── MealCategoryRepository ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_meal_category_repo_list_active_returns_only_active(
    db: AsyncSession, test_user, test_category
):
    """list_active returns active categories and excludes inactive ones."""
    repo = MealCategoryRepository(db)

    # Create an inactive category
    inactive = await repo.create(
        user_id=test_user.id,
        name="Inactive Category",
        name_normalized="inactive category",
    )
    await repo.soft_delete(inactive)

    active = await repo.list_active(test_user.id)
    active_ids = [c.id for c in active]

    assert test_category.id in active_ids
    assert inactive.id not in active_ids


@pytest.mark.asyncio
async def test_meal_category_repo_get_by_name_normalized(
    db: AsyncSession, test_user, test_category
):
    """get_by_name_normalized finds a category by its normalized name."""
    repo = MealCategoryRepository(db)
    found = await repo.get_by_name_normalized(
        test_category.name_normalized, test_user.id
    )

    assert found is not None
    assert found.id == test_category.id


@pytest.mark.asyncio
async def test_meal_category_repo_soft_delete(db: AsyncSession, test_user):
    """soft_delete sets is_active=False."""
    repo = MealCategoryRepository(db)
    cat = await repo.create(
        user_id=test_user.id,
        name="Delete Me",
        name_normalized="delete me",
    )

    await repo.soft_delete(cat)
    await db.flush()

    refreshed = await repo.get_by_id(cat.id, test_user.id)
    assert refreshed is not None
    assert refreshed.is_active is False


@pytest.mark.asyncio
async def test_meal_category_repo_update(db: AsyncSession, test_user, test_category):
    """update persists changes to arbitrary fields."""
    repo = MealCategoryRepository(db)
    updated = await repo.update(test_category, name="Nový název", color="#6d28d9")

    assert updated.name == "Nový název"
    assert updated.color == "#6d28d9"


# ── MealEventRepository ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_meal_event_repo_create(db: AsyncSession, test_user, test_meal):
    """create persists a new meal event and returns it with an id."""
    repo = MealEventRepository(db)
    event = await repo.create(
        user_id=test_user.id,
        idempotency_key=str(uuid.uuid4()),
        meal_name_snapshot=test_meal.name,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=10),
        portion_value=1.5,
        portion_unit="porce",
        meal_id=test_meal.id,
    )

    assert event.id is not None
    assert event.meal_name_snapshot == test_meal.name


@pytest.mark.asyncio
async def test_meal_event_repo_idempotency(db: AsyncSession, test_user, test_meal):
    """
    Calling create twice with the same idempotency_key returns the same record.
    No duplicate rows are inserted.
    """
    repo = MealEventRepository(db)
    key = str(uuid.uuid4())
    ts = datetime.now(timezone.utc) - timedelta(minutes=5)

    event1 = await repo.create(
        user_id=test_user.id,
        idempotency_key=key,
        meal_name_snapshot=test_meal.name,
        timestamp=ts,
        portion_value=1.0,
        portion_unit="porce",
    )
    event2 = await repo.create(
        user_id=test_user.id,
        idempotency_key=key,
        meal_name_snapshot=test_meal.name,
        timestamp=ts,
        portion_value=1.0,
        portion_unit="porce",
    )

    assert event1.id == event2.id


@pytest.mark.asyncio
async def test_meal_event_repo_soft_delete(db: AsyncSession, test_user, test_meal):
    """soft_delete sets deleted_at; get_by_id no longer returns the event."""
    repo = MealEventRepository(db)
    event = await repo.create(
        user_id=test_user.id,
        idempotency_key=str(uuid.uuid4()),
        meal_name_snapshot=test_meal.name,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=5),
        portion_value=1.0,
        portion_unit="porce",
    )
    event_id = event.id

    await repo.soft_delete(event)
    await db.flush()

    result = await repo.get_by_id(event_id, test_user.id)
    assert result is None, "Soft-deleted event must not be returned by get_by_id"


@pytest.mark.asyncio
async def test_meal_event_repo_list_paginated(db: AsyncSession, test_user, test_meal):
    """list_paginated returns events for the user, excluding soft-deleted ones."""
    repo = MealEventRepository(db)
    key1, key2 = str(uuid.uuid4()), str(uuid.uuid4())

    await repo.create(
        user_id=test_user.id,
        idempotency_key=key1,
        meal_name_snapshot=test_meal.name,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=30),
        portion_value=1.0,
        portion_unit="porce",
    )
    await repo.create(
        user_id=test_user.id,
        idempotency_key=key2,
        meal_name_snapshot=test_meal.name,
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=20),
        portion_value=2.0,
        portion_unit="porce",
    )

    events, total = await repo.list_paginated(test_user.id, page=1, page_size=50)

    assert total >= 2
    assert len(events) >= 2


@pytest.mark.asyncio
async def test_meal_event_repo_cleanup_deleted(db: AsyncSession, test_user):
    """
    cleanup_deleted hard-deletes events with deleted_at older than the cutoff.
    Recent soft-deletes are kept.
    """
    repo = MealEventRepository(db)

    # Manually create an event with an old deleted_at
    old_event = MealEvent(
        user_id=test_user.id,
        meal_name_snapshot="Old Event",
        idempotency_key=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc) - timedelta(days=10),
        portion_value=1.0,
        portion_unit="porce",
        deleted_at=datetime.now(timezone.utc) - timedelta(days=91),
    )
    db.add(old_event)
    await db.flush()
    old_id = old_event.id

    # Recent soft-delete — should survive
    recent_event = MealEvent(
        user_id=test_user.id,
        meal_name_snapshot="Recent Event",
        idempotency_key=str(uuid.uuid4()),
        timestamp=datetime.now(timezone.utc) - timedelta(hours=1),
        portion_value=1.0,
        portion_unit="porce",
        deleted_at=datetime.now(timezone.utc) - timedelta(days=1),
    )
    db.add(recent_event)
    await db.flush()
    recent_id = recent_event.id

    deleted_count = await repo.cleanup_deleted(older_than_days=90)

    assert deleted_count >= 1

    # Old event must be gone
    result = await db.get(MealEvent, old_id)
    assert result is None

    # Recent event must survive
    result = await db.get(MealEvent, recent_id)
    assert result is not None
