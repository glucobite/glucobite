"""All SQL for UserConsent lives here and only here (D-01).

consent_versions je zatím jen katalog (čte se výjimečně) — jeho SQL sem přibude,
až ho bude potřebovat víc endpointů.
"""
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user_consent import UserConsent


class ConsentRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_by_user(self, user_id: int) -> list[UserConsent]:
        """Všechny consent řádky daného uživatele (tenant scoping v service/routeru)."""
        result = await self.db.execute(
            select(UserConsent).where(UserConsent.user_id == user_id)
        )
        return list(result.scalars().all())

    async def get(self, user_id: int, purpose: str) -> Optional[UserConsent]:
        """„Živý" řádek pro (user_id, purpose), nebo None.

        (user_id, purpose) je jen indexovaný (ne UNIQUE), tak defenzivně bereme
        nejnovější řádek — service invariant je stejně 1 řádek per dvojici.
        """
        result = await self.db.execute(
            select(UserConsent)
            .where(
                UserConsent.user_id == user_id,
                UserConsent.purpose == purpose,
            )
            .order_by(UserConsent.id.desc())
        )
        return result.scalars().first()
