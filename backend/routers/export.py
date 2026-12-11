from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import Response
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from routers.auth import get_current_user
from schemas.export import ExportFormat
from services.export_service import ExportService
from utils.errors import AppError

router = APIRouter(prefix="/export", tags=["export"])


def _service(db: AsyncSession = Depends(get_db)) -> ExportService:
    return ExportService(db)


@router.get(
    "/meal-events",
    summary="Export meal eventů",
    description=(
        "Exportuje meal eventy ve zvoleném formátu (JSON nebo CSV). "
        "Maximální rozsah je 90 dní. "
        "Vyžaduje enable_export=true v konfiguraci."
    ),
    responses={
        200: {"description": "Export soubor"},
        400: {"description": "Neplatný rozsah dat"},
        401: {"description": "Neautorizováno"},
        403: {"description": "Export není povolen (enable_export=false)"},
        422: {"description": "Validační chyba"},
    },
)
async def export_meal_events(
    format: ExportFormat = Query(default=ExportFormat.json, description="Formát exportu"),
    from_dt: AwareDatetime = Query(..., alias="from", description="Začátek rozsahu (ISO 8601 s timezone)"),
    to_dt: AwareDatetime = Query(..., alias="to", description="Konec rozsahu (ISO 8601 s timezone)"),
    current_user=Depends(get_current_user),
    service: ExportService = Depends(_service),
) -> Response:
    # Feature flag check — STUB ONLY wiring (flag is always checked here, never in service)
    if not settings.enable_export:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=AppError.INSUFFICIENT_PERMISSIONS,
        )

    from datetime import timedelta

    if from_dt >= to_dt:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="'from' must be before 'to'",
        )
    if (to_dt - from_dt) > timedelta(days=90):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=AppError.EXPORT_RANGE_TOO_LARGE,
        )

    content, media_type = await service.export_meal_events(
        user_id=current_user.id,
        from_dt=from_dt,
        to_dt=to_dt,
        fmt=format,
    )

    ext = "json" if format == ExportFormat.json else "csv"
    filename = f"glucobite_export_{from_dt.date()}_{to_dt.date()}.{ext}"

    return Response(
        content=content,
        media_type=media_type,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
