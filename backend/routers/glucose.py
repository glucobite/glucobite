from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.consent_purpose import ConsentPurpose
from routers.auth import get_current_user
from schemas.glucose import (
    REJECT_CODE_UNKNOWN_SOURCE,
    VALIDACNI_KODY,
    CursorResponse,
    GlucoseReadingRead,
    GlucoseReadingsBatchCreate,
    GlucoseReadingsBatchResponse,
    ManualGlucoseUpdate,
)
from services.glucose_service import GlucoseService
from middleware.rate_limit import _client_ip
from utils.consent_gate import require_consent

router = APIRouter(prefix="/glucose", tags=["glucose"])


def _service(db: AsyncSession = Depends(get_db)) -> GlucoseService:
    return GlucoseService(db)


@router.post(
    "/readings/",
    response_model=GlucoseReadingsBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Batch create glucose readings",
    description="Accept batch of glucose readings with idempotency. Max 1440 per request. "
    "Invalid items are rejected one by one in rejected_items (code, permanent) — "
    "the rest of the batch is stored (PA-P1 / O138 B).",
    # D-01 consent-gate (care_analytics). NEBLOKUJÍCÍ dokud consent_enforced=False.
    dependencies=[Depends(require_consent(ConsentPurpose.CARE_ANALYTICS.value))],
)
async def create_readings_batch(
    data: GlucoseReadingsBatchCreate,
    current_user=Depends(get_current_user),
    service: GlucoseService = Depends(_service),
) -> GlucoseReadingsBatchResponse:
    # ⭐ PA-P1 (O138 B): validace PO POLOŽKÁCH — vadná položka ⇒ jen ona
    # v rejected_items, ostatní se uloží (dřív 422 na celou dávku).
    accepted, duplicates, rejected = await service.prijmi_z_mobilu(
        data.readings, current_user.id
    )
    return GlucoseReadingsBatchResponse(
        accepted_count=accepted,
        duplicate_count=duplicates,
        rejected_items=rejected,
        # V5-Z2 (P4 c): aditivní počítadlo odmítnutí kvůli neznámému zdroji.
        rejected_unknown_source_count=sum(
            1 for r in rejected if r.code == REJECT_CODE_UNKNOWN_SOURCE
        ),
        # PA-P1 (O138 B): aditivní počítadlo odmítnutí validací.
        rejected_invalid_count=sum(1 for r in rejected if r.code in VALIDACNI_KODY),
    )


@router.get(
    "/readings/",
    response_model=CursorResponse,
    summary="List glucose readings",
    description="Get glucose readings since timestamp. Cursor-based pagination.",
)
async def list_readings(
    since: Optional[datetime] = Query(None, description="ISO8601 timestamp"),
    limit: int = Query(default=1440, ge=1, le=1440),
    newest_first: bool = Query(
        default=False,
        description="AUDIT-FIX 2026-06: vrátí NEJNOVĚJŠÍCH `limit` záznamů (DESC). "
        "Pro dashboard graf, ať appka dostane recent data, ne nejstarší.",
    ),
    current_user=Depends(get_current_user),
    service: GlucoseService = Depends(_service),
) -> CursorResponse:
    readings = await service.list_since(
        current_user.id, since=since, limit=limit, newest_first=newest_first
    )
    return CursorResponse(
        items=[GlucoseReadingRead.model_validate(r) for r in readings],
        next_cursor=None,
        server_time=datetime.now(timezone.utc),
    )


# ── ⭐ RUN8 B11 (5. 11. 2026): úprava a smazání RUČNÍ glykémie ────────────
# Majitel 5. 11. 2026: *„udělej rovnou v run8“*. Klíč = `idempotency_key`
# (= `localUuid` v telefonu — `serverId` tam bývá 0). Jen `source='manual'`,
# jen vlastní záznam. ⛔ Nic se zpětně nepřepočítává (návrhy dávek, protokoly
# jídel); ⛔ výpočet dávky se nevolá. Audit: `glucose.manual_updated` /
# `glucose.manual_deleted` (kdo, kdy, původní a nová hodnota).

_KLIC_RUCNI = Path(..., min_length=1, max_length=36, description="idempotency_key")


def _audit_kontext(request: Request) -> tuple[Optional[str], Optional[str]]:
    ua = request.headers.get("user-agent")
    return _client_ip(request), (ua[:500] if ua else None)


@router.patch(
    "/readings/manual/{klic}",
    response_model=GlucoseReadingRead,
    summary="RUN8 B11: Update a MANUAL glucose reading",
    description="Only source='manual' (fingerstick). 403 not_manual for sensor "
    "data, 404 unknown / foreign, 409 reading_deleted. Nothing is recalculated "
    "retroactively (stored bolus suggestions, meal protocols).",
)
async def update_manual_reading(
    body: ManualGlucoseUpdate,
    request: Request,
    klic: str = _KLIC_RUCNI,
    current_user=Depends(get_current_user),
    service: GlucoseService = Depends(_service),
) -> GlucoseReadingRead:
    ip, ua = _audit_kontext(request)
    stav, r = await service.uprav_rucni(
        current_user.id, klic, value=body.value, timestamp=body.timestamp,
        ip_address=ip, user_agent=ua,
    )
    if stav == "nenalezeno":
        raise HTTPException(status_code=404, detail="reading_not_found")
    if stav == "neni_rucni":
        raise HTTPException(status_code=403, detail="not_manual")
    if stav == "smazano":
        raise HTTPException(status_code=409, detail="reading_deleted")
    return GlucoseReadingRead.model_validate(r)


@router.delete(
    "/readings/manual/{klic}",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    summary="RUN8 B11: Soft-delete a MANUAL glucose reading",
    description="Only source='manual'. Idempotent (already deleted = 204). "
    "403 not_manual, 404 unknown / foreign.",
)
async def delete_manual_reading(
    request: Request,
    klic: str = _KLIC_RUCNI,
    current_user=Depends(get_current_user),
    service: GlucoseService = Depends(_service),
) -> Response:
    ip, ua = _audit_kontext(request)
    stav = await service.smaz_rucni(current_user.id, klic, ip_address=ip, user_agent=ua)
    if stav == "nenalezeno":
        raise HTTPException(status_code=404, detail="reading_not_found")
    if stav == "neni_rucni":
        raise HTTPException(status_code=403, detail="not_manual")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
