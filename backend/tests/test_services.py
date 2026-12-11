"""
Service-layer unit tests — MealCategoryService, MealEventService, AuditService.
All tests use the savepoint-based `db` fixture for isolation.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.audit_log import AuditLog
from models.meal_category import MealCategory
from schemas.meal_category import MealCategoryCreate, MealCategoryUpdate
from schemas.meal_event import MealEventCreate
from services.audit_service import AuditService
from services.meal_category_service import MealCategoryService
from services.meal_event_service import MealEventService


# ── MealCategoryService ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_category_service_create_success(db: AsyncSession, test_user):
    """Creating a category with a clean name succeeds and returns the saved record."""
    service = MealCategoryService(db)
    data = MealCategoryCreate(name="Snídaně", color="#f59e0b", sort_order=1)
    cat = await service.create(data, user_id=test_user.id)

    assert cat.id is not None
    assert cat.name == "Snídaně"
    assert cat.user_id == test_user.id


@pytest.mark.asyncio
async def test_category_service_create_xss_stripped(db: AsyncSession, test_user):
    """XSS tags in the name must be stripped by sanitize_text (bleach)."""
    service = MealCategoryService(db)
    data = MealCategoryCreate(name="<script>alert(1)</script>Oběd")
    cat = await service.create(data, user_id=test_user.id)

    assert "<script>" not in cat.name
    assert "Oběd" in cat.name


@pytest.mark.asyncio
async def test_category_service_create_duplicate_raises_409(
    db: AsyncSession, test_user, test_category: MealCategory
):
    """Creating a category with the same normalized name raises 409."""
    service = MealCategoryService(db)
    data = MealCategoryCreate(name=test_category.name)

    with pytest.raises(HTTPException) as exc:
        await service.create(data, user_id=test_user.id)

    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_category_service_soft_delete(db: AsyncSession, test_user):
    """Deleting a category sets is_active=False; it no longer appears in list_active."""
    service = MealCategoryService(db)
    data = MealCategoryCreate(name="Mazaná Kategorie")
    cat = await service.create(data, user_id=test_user.id)
    cat_id = cat.id

    await service.delete(cat_id, user_id=test_user.id)

    active = await service.list_active(test_user.id)
    ids = [c.id for c in active]
    assert cat_id not in ids


@pytest.mark.asyncio
async def test_category_service_update_name(db: AsyncSession, test_user, test_category):
    """Updating the name persists the new value."""
    service = MealCategoryService(db)
    data = MealCategoryUpdate(name="Přejmenovaná Kategorie")
    updated = await service.update(test_category.id, data, user_id=test_user.id)

    assert updated.name == "Přejmenovaná Kategorie"


@pytest.mark.asyncio
async def test_category_service_get_or_404_missing(db: AsyncSession, test_user):
    """get_or_404 raises 404 when category does not exist."""
    service = MealCategoryService(db)

    with pytest.raises(HTTPException) as exc:
        await service.get_or_404(999999, user_id=test_user.id)

    assert exc.value.status_code == 404


# ── MealEventService ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_meal_event_service_create_resolves_name_snapshot(
    db: AsyncSession, test_user, test_meal
):
    """
    MealEventService.create resolves meal_name_snapshot from the linked meal.
    """
    service = MealEventService(db)
    data = MealEventCreate(
        meal_id=test_meal.id,
        portion_value=1.5,
        portion_unit="porce",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=5),
        idempotency_key=str(uuid.uuid4()),
    )
    event = await service.create(data, user_id=test_user.id)

    assert event.meal_name_snapshot == test_meal.name
    assert event.user_id == test_user.id


@pytest.mark.asyncio
async def test_meal_event_service_create_with_name_override(
    db: AsyncSession, test_user
):
    """meal_name_override is used when no meal_id is provided."""
    service = MealEventService(db)
    data = MealEventCreate(
        meal_id=None,
        meal_name_override="Domácí Polévka",
        portion_value=2.0,
        portion_unit="šálek",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=5),
        idempotency_key=str(uuid.uuid4()),
    )
    event = await service.create(data, user_id=test_user.id)

    assert "Domácí Polévka" in event.meal_name_snapshot


@pytest.mark.asyncio
async def test_meal_event_service_idempotency(
    db: AsyncSession, test_user, test_meal
):
    """Sending the same idempotency_key twice returns the same event (no duplicate)."""
    service = MealEventService(db)
    key = str(uuid.uuid4())

    data = MealEventCreate(
        meal_id=test_meal.id,
        portion_value=1.0,
        portion_unit="porce",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=5),
        idempotency_key=key,
    )
    event1 = await service.create(data, user_id=test_user.id)
    event2 = await service.create(data, user_id=test_user.id)

    assert event1.id == event2.id


@pytest.mark.asyncio
async def test_meal_event_service_soft_delete(
    db: AsyncSession, test_user, test_meal
):
    """Soft-deleting an event sets deleted_at and hides it from get_or_404."""
    service = MealEventService(db)
    data = MealEventCreate(
        meal_id=test_meal.id,
        portion_value=1.0,
        portion_unit="porce",
        timestamp=datetime.now(timezone.utc) - timedelta(minutes=5),
        idempotency_key=str(uuid.uuid4()),
    )
    event = await service.create(data, user_id=test_user.id)
    event_id = event.id

    await service.delete(event_id, user_id=test_user.id)

    with pytest.raises(HTTPException) as exc:
        await service.get_or_404(event_id, user_id=test_user.id)

    assert exc.value.status_code == 404


# ── AuditService ──────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_audit_service_log_creates_record(db: AsyncSession, test_user):
    """AuditService.log persists an AuditLog row in the database."""
    audit = AuditService(db)
    await audit.log(
        action="meal_event.created",
        user_id=test_user.id,
        entity_type="meal_event",
        entity_id=42,
        new_value={"meal_name": "Pizza", "portion": "1.0 porce"},
    )
    await db.flush()

    result = await db.execute(
        select(AuditLog).where(
            AuditLog.user_id == test_user.id,
            AuditLog.entity_id == 42,
            AuditLog.action == "meal_event.created",
        )
    )
    entry = result.scalar_one_or_none()

    assert entry is not None
    assert entry.entity_type == "meal_event"
    assert entry.new_value["meal_name"] == "Pizza"


@pytest.mark.asyncio
async def test_audit_service_log_no_user(db: AsyncSession):
    """AuditService.log works with user_id=None (e.g. system/failed-login events)."""
    audit = AuditService(db)
    await audit.log(
        action="auth.login_failed",
        user_id=None,
        ip_address="1.2.3.4",
    )
    await db.flush()

    result = await db.execute(
        select(AuditLog).where(
            AuditLog.action == "auth.login_failed",
            AuditLog.ip_address == "1.2.3.4",
        )
    )
    entry = result.scalar_one_or_none()
    assert entry is not None
    assert entry.user_id is None
