from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from routers.auth import get_current_user, require_admin
from schemas.glucose import GlucoseReadingRead
from schemas.insulin import InsulinDoseRead
from schemas.meal_event import MealEventRead
from schemas.sync import (
    SyncBloodPressureChange,
    SyncChangeFeedResponse,
    SyncHealthReadingChange,
    SyncPullResponse,
    SyncPushRequest,
    SyncPushResponse,
    SyncRescueEventChange,
)
from services.sync_service import SyncService

router = APIRouter(prefix="/sync", tags=["sync"])


def _service(db: AsyncSession = Depends(get_db)) -> SyncService:
    return SyncService(db)


@router.post(
    "/push/",
    response_model=SyncPushResponse,
    summary="Bulk sync push",
    description=(
        "Push meal events, glucose readings, and insulin doses from mobile app. "
        "Idempotent — duplicates are counted but not rejected."
    ),
)
async def sync_push(
    data: SyncPushRequest,
    current_user=Depends(get_current_user),
    service: SyncService = Depends(_service),
) -> SyncPushResponse:
    result = await service.push(data, current_user.id)
    return SyncPushResponse(**result)


@router.post(
    "/admin/link-doses",
    summary="Sprint 9 FIX-1: backfill insulin_doses.meal_event_id",
    description=(
        "Retroactively pair existing rapid insulin doses with the "
        "closest unpaired meal_event (±30 min). Safe to run repeatedly — "
        "already-linked doses are skipped. Returns counters."
    ),
)
async def admin_link_doses(
    limit: int = Query(default=500, ge=1, le=5000),
    # AUDIT-FIX 2026-06 v2: endpoint se jmenuje "admin" → vyzaduje is_admin
    # (drive stacil bezny login). Ne-admin dostane 403.
    current_user=Depends(require_admin),
    service: SyncService = Depends(_service),
) -> dict:
    return await service.backfill_dose_meal_links(current_user.id, limit=limit)


@router.get(
    "/pull/",
    response_model=SyncPullResponse,
    summary="Aggregated sync pull",
    description=(
        "Pull all entity changes since timestamp. "
        "Returns meal events, glucose readings, insulin doses."
    ),
)
async def sync_pull(
    since: Optional[datetime] = Query(None, description="ISO8601 timestamp"),
    limit: int = Query(default=500, ge=1, le=2000),
    current_user=Depends(get_current_user),
    service: SyncService = Depends(_service),
) -> SyncPullResponse:
    result = await service.pull(current_user.id, since=since, limit=limit)
    return SyncPullResponse(
        meal_events=[MealEventRead.model_validate(e) for e in result["meal_events"]],
        glucose_readings=[GlucoseReadingRead.model_validate(r) for r in result["glucose_readings"]],
        insulin_doses=[InsulinDoseRead.model_validate(d) for d in result["insulin_doses"]],
        server_time=result["server_time"],
        next_cursor=result["next_cursor"],
    )


@router.get(
    "/pull/v2",
    response_model=SyncChangeFeedResponse,
    summary="GB-012 change feed pull (v2)",
    description=(
        "Change-time pull ordered by (updated_at, id), INCLUDING tombstones "
        "(is_deleted / deleted_at). Omit `cursor` for the first pull; then pass "
        "back the last `next_cursor`. Keep pulling while `has_more` is true. "
        "Persist `next_cursor` only after a page is fully processed — pages are "
        "idempotent. Guarantees 'new phone = same data' (edits/deletes/late "
        "offline all propagate). The legacy /pull/ endpoint is unchanged. "
        "M3-003: opt-in `streams` (comma-separated) adds blood_pressure, "
        "hba1c_readings, weight_readings and rescue_events. Streams that are "
        "NOT requested are neither served nor advanced in the cursor, so an "
        "older client can never 'consume' history a newer build still needs."
    ),
)
async def sync_pull_v2(
    cursor: Optional[str] = Query(None, description="Opaque base64url cursor from prior pull"),
    limit: int = Query(default=500, ge=1, le=2000, description="Per-stream page size"),
    streams: Optional[str] = Query(
        None,
        description=(
            "Opt-in extra streams, comma-separated: blood_pressure, "
            "hba1c_readings, weight_readings, rescue_events. The 3 core streams "
            "(meal_events, glucose_readings, insulin_doses) are always included."
        ),
    ),
    current_user=Depends(get_current_user),
    service: SyncService = Depends(_service),
) -> SyncChangeFeedResponse:
    try:
        result = await service.pull_change_feed(
            current_user.id,
            cursor=cursor,
            limit=limit,
            streams=SyncService.parse_change_streams(streams),
        )
    except ValueError as exc:
        # Invalid/garbled cursor or out-of-range limit → 400 (never 500).
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
        ) from exc
    return SyncChangeFeedResponse(
        meal_events=[MealEventRead.model_validate(e) for e in result["meal_events"]],
        glucose_readings=[GlucoseReadingRead.model_validate(r) for r in result["glucose_readings"]],
        insulin_doses=[InsulinDoseRead.model_validate(d) for d in result["insulin_doses"]],
        # M3-003 Vlna B/C — prázdné, pokud si je klient nevyžádal (`streams`).
        blood_pressure=[
            SyncBloodPressureChange.model_validate(r)
            for r in result.get("blood_pressure", [])
        ],
        hba1c_readings=[
            SyncHealthReadingChange.model_validate(r)
            for r in result.get("hba1c_readings", [])
        ],
        weight_readings=[
            SyncHealthReadingChange.model_validate(r)
            for r in result.get("weight_readings", [])
        ],
        rescue_events=[
            SyncRescueEventChange.model_validate(r)
            for r in result.get("rescue_events", [])
        ],
        server_time=result["server_time"],
        next_cursor=result["next_cursor"],
        has_more=result["has_more"],
    )
