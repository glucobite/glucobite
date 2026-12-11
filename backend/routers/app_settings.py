"""F3: App settings sync — celý lokální cluster nastavení zrcadlený per user.

PUT /api/v1/app-settings — upsert settings blob pro current usera
GET /api/v1/app-settings — přečíst aktuální settings

Notifikační config, pen config, CGM source prefs, UX (jazyk/jednotka/téma) —
mobil to celé pushne jako JSON, ať je chování na serveru reprodukovatelné.
Vše user-scoped (Depends(get_current_user)).
"""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from repositories.user_app_settings_repo import UserAppSettingsRepository
from routers.auth import get_current_user
from schemas.app_settings import AppSettingsRead, AppSettingsUpdate
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/app-settings", tags=["app-settings"])


@router.put(
    "",
    response_model=AppSettingsRead,
    summary="Upsert app settings",
    description="Uloží (upsert) celý lokální cluster nastavení pro current usera.",
)
async def put_app_settings(
    body: AppSettingsUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> AppSettingsRead:
    db.info["profile_history_source"] = "api_app_settings"  # K9: jen štítek zdroje historie
    repo = UserAppSettingsRepository(db)
    row = await repo.upsert(current_user.id, body.settings)
    await db.commit()
    await db.refresh(row)
    logger.info("app_settings.upsert", user_id=current_user.id)
    return AppSettingsRead(settings=row.settings, updated_at=row.updated_at)


@router.get(
    "",
    response_model=AppSettingsRead,
    summary="Get app settings",
    description="Vrátí aktuální uložený cluster nastavení pro current usera.",
)
async def get_app_settings(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> AppSettingsRead:
    repo = UserAppSettingsRepository(db)
    row = await repo.get_by_user(current_user.id)
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="app_settings_not_found",
        )
    return AppSettingsRead(settings=row.settings, updated_at=row.updated_at)
