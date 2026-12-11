"""Meal events since endpoint for M14.

GET /api/v1/meal-events/since?timestamp= — returns events since timestamp.
New endpoint, does not modify existing meal_events router.
"""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.meal_event import MealEvent
from routers.auth import get_current_user
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/meal-events", tags=["meal-events"])


@router.get(
    "/since",
    summary="List meal events since timestamp",
    description=(
        "Returns meal events created or updated after the given timestamp. "
        "Used by mobile sync engine for incremental pull."
    ),
)
async def list_since(
    timestamp: datetime = Query(
        ..., description="ISO8601 timestamp — returns events after this time"
    ),
    limit: int = Query(500, ge=1, le=2000),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(MealEvent)
        .where(
            MealEvent.user_id == current_user.id,
            MealEvent.updated_at >= timestamp,
        )
        .order_by(MealEvent.updated_at.asc())
        .limit(limit)
    )
    events = result.scalars().all()

    items = []
    for e in events:
        items.append(
            {
                "id": e.id,
                "user_id": e.user_id,
                "meal_id": e.meal_id,
                "meal_name_snapshot": e.meal_name_snapshot,
                "category_snapshot": e.category_snapshot,
                "portion_value": float(e.portion_value),
                "portion_unit": e.portion_unit,
                "event_time": e.timestamp.isoformat() if e.timestamp else None,
                "note": e.note,
                "is_deleted": e.deleted_at is not None,
            }
        )

    return {
        "items": items,
        "count": len(items),
        # AUDIT-FIX 2026-07 (kap. 4.1): UTC-aware server_time — drive naivni
        # lokalni cas serveru (riziko driftu sync kurzoru pri DST; vsechny
        # ostatni endpointy vraceji UTC-aware).
        "server_time": datetime.now(timezone.utc).isoformat(),
    }
