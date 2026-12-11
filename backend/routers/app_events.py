"""F4: Generic app-event log — catch-all „logovat úplně všechno" (per user).

POST /api/v1/app-events         — batch insert eventů (idempotency dedup jako glucose)
GET  /api/v1/app-events?since=   — kurzorové čtení eventů od timestampu

Zachytí dlouhý ocas (zobrazené predikce, akce, obrazovky), co nepokrývají typované
tabulky. Vše user-scoped (Depends(get_current_user)).
"""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.consent_purpose import ConsentPurpose
from routers.auth import get_current_user
from schemas.app_event import (
    AppEventRead,
    AppEventsBatchCreate,
    AppEventsBatchResponse,
    AppEventsCursorResponse,
)
from services.app_event_service import AppEventService
from utils.consent_gate import require_consent
from utils.field_crypto import decrypt_json

router = APIRouter(prefix="/app-events", tags=["app-events"])


def _service(db: AsyncSession = Depends(get_db)) -> AppEventService:
    return AppEventService(db)


# D-01: consent-gate na ingestion cestě. NEBLOKUJÍCÍ, dokud config.consent_enforced
# je False (default) — pak dependency vždy projde a chování se NEMĚNÍ. Až se
# enforcement zapne, bude tato cesta vyžadovat souhlas 'care_analytics'. Outcome
# monitory + labs processing napojí své účely (model_training / labs_docs_processing).
@router.post(
    "",
    response_model=AppEventsBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Batch create app events",
    description="Accept batch of app events with idempotency. Max 500 per request.",
    dependencies=[Depends(require_consent(ConsentPurpose.CARE_ANALYTICS.value))],
)
async def create_events_batch(
    data: AppEventsBatchCreate,
    current_user=Depends(get_current_user),
    service: AppEventService = Depends(_service),
) -> AppEventsBatchResponse:
    accepted, duplicates, rejected = await service.create_batch(
        data.events, current_user.id
    )
    return AppEventsBatchResponse(
        accepted_count=accepted,
        duplicate_count=duplicates,
        rejected_items=rejected,
    )


@router.get(
    "",
    response_model=AppEventsCursorResponse,
    summary="List app events",
    description="Get app events since timestamp. Cursor-based pagination.",
)
async def list_events(
    since: Optional[datetime] = Query(None, description="ISO8601 timestamp"),
    limit: int = Query(default=500, ge=1, le=1440),
    current_user=Depends(get_current_user),
    service: AppEventService = Depends(_service),
) -> AppEventsCursorResponse:
    events = await service.list_since(
        current_user.id, since=since, limit=limit
    )
    # D-02: payload je v DB šifrovaný ({"_enc": token}). Přechodné čtení:
    # decrypt_json dešifruje nové řádky a legacy plaintext vrátí beze změny.
    # Dešifrujeme na Pydantic modelu (mimo ORM) → žádný write-back do DB.
    items = []
    for e in events:
        read = AppEventRead.model_validate(e)
        read.payload = decrypt_json(read.payload)
        items.append(read)
    return AppEventsCursorResponse(
        items=items,
        next_cursor=None,
        server_time=datetime.now(timezone.utc),
    )
