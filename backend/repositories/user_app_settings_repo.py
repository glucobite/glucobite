from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user_app_settings import UserAppSettings
from utils.logging import get_logger

logger = get_logger(__name__)


class UserAppSettingsRepository:
    """All SQL for UserAppSettings lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_user(self, user_id: int) -> Optional[UserAppSettings]:
        result = await self.db.execute(
            select(UserAppSettings).where(UserAppSettings.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def upsert(self, user_id: int, settings: dict) -> UserAppSettings:
        """1 řádek na uživatele — buď přepíšeme existující settings, nebo založíme.

        Commit necháváme na volajícím (router), stejně jako u ostatních repo
        (repo dělá flush, ne commit).
        """
        existing = await self.get_by_user(user_id)
        if existing is not None:
            existing.settings = settings
            await self.db.flush()
            await self.db.refresh(existing)
            return existing

        row = UserAppSettings(user_id=user_id, settings=settings)
        self.db.add(row)
        await self.db.flush()
        await self.db.refresh(row)
        return row
