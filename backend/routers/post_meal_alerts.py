"""Sprint 11: Post-meal alert polling endpoints.

The mobile client polls :func:`get_pending` to learn which meal_events
the :mod:`tasks.post_meal_monitor` task flagged since its last visit,
shows a local notification for each, and calls :func:`mark_seen` so
the same alert is not surfaced twice.

There is no push/FCM infrastructure on the backend — this is strictly
a pull mechanism. The mobile service wakes up on CGM-sync ticks and
app-resume events and drains any pending rows.
"""
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime, BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from routers.auth import get_current_user

router = APIRouter(prefix="/post-meal-alerts", tags=["post-meal-alerts"])


class PostMealAlert(BaseModel):
    meal_event_id: int
    meal_name: str
    meal_timestamp: AwareDatetime
    alert_level: str  # "high" | "hypo" | "low"
    cgm_at_check: float
    linked_dose_total_u: Optional[float] = None
    linked_dose_count: int = 0


@router.get(
    "/pending",
    response_model=list[PostMealAlert],
    summary="Pending post-meal alerts for the current user",
    description=(
        "Returns meal_events whose post-meal CGM check produced an alert "
        "(high / hypo / low) that the client has not yet consumed. The "
        "client is expected to POST /{meal_event_id}/seen once the local "
        "notification has been shown."
    ),
)
async def get_pending(
    limit: int = Query(default=20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> list[PostMealAlert]:
    # `post_meal_notified=False` means the task hasn't looked at it yet;
    # `alert_level IS NULL` means it looked and found the CGM in range.
    # Only rows where both are truthy/non-null are actionable alerts.
    events_r = await db.execute(
        select(MealEvent)
        .where(
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.post_meal_notified == True,  # noqa: E712
            MealEvent.post_meal_alert_level.is_not(None),
        )
        .order_by(MealEvent.timestamp.desc())
        .limit(limit)
    )
    events = list(events_r.scalars().all())
    if not events:
        return []

    # Aggregate any linked rapid doses so the notification body can show
    # something concrete ("po jídle + 8U fiasp").
    meal_ids = [e.id for e in events]
    doses_r = await db.execute(
        select(
            InsulinDose.meal_event_id,
            InsulinDose.amount,
        ).where(
            InsulinDose.user_id == current_user.id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.insulin_type == "rapid",
            InsulinDose.meal_event_id.in_(meal_ids),
        )
    )
    totals: dict[int, list[float]] = {mid: [] for mid in meal_ids}
    for row in doses_r.fetchall():
        totals.setdefault(row.meal_event_id, []).append(float(row.amount))

    result: list[PostMealAlert] = []
    for e in events:
        doses = totals.get(e.id, [])
        result.append(
            PostMealAlert(
                meal_event_id=e.id,
                meal_name=e.meal_name_snapshot,
                meal_timestamp=e.timestamp,
                alert_level=e.post_meal_alert_level or "",
                cgm_at_check=float(e.post_meal_cgm_at_check or 0.0),
                linked_dose_total_u=(
                    round(sum(doses), 1) if doses else None
                ),
                linked_dose_count=len(doses),
            )
        )
    return result


@router.post(
    "/{meal_event_id}/seen",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Mark a post-meal alert as consumed",
    description=(
        "Clears the alert level so subsequent /pending calls no longer "
        "return this row. The notified flag is left at true so the task "
        "does not re-evaluate the event."
    ),
)
async def mark_seen(
    meal_event_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    r = await db.execute(
        select(MealEvent).where(
            MealEvent.id == meal_event_id,
            MealEvent.user_id == current_user.id,
        )
    )
    event = r.scalar_one_or_none()
    if event is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="meal_event_not_found"
        )
    event.post_meal_alert_level = None
    await db.commit()
    return None


@router.get(
    "/status",
    summary="Debug: raw post-meal state for the current user",
    description=(
        "Returns recent meal_events with their post-meal fields. "
        "Intended for diagnostics — not used by the mobile UI."
    ),
)
async def debug_status(
    hours: int = Query(default=12, ge=1, le=72),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> list[dict]:
    from datetime import timedelta, timezone

    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    r = await db.execute(
        select(
            MealEvent.id,
            MealEvent.meal_name_snapshot,
            MealEvent.timestamp,
            MealEvent.post_meal_notified,
            MealEvent.post_meal_alert_level,
            MealEvent.post_meal_cgm_at_check,
        )
        .where(
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= since,
        )
        .order_by(MealEvent.timestamp.desc())
        .limit(50)
    )
    return [
        {
            "meal_event_id": row.id,
            "meal_name": row.meal_name_snapshot,
            "timestamp": row.timestamp.isoformat(),
            "notified": row.post_meal_notified,
            "alert_level": row.post_meal_alert_level,
            "cgm_at_check": row.post_meal_cgm_at_check,
        }
        for row in r.fetchall()
    ]
