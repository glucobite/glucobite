from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal_category import MealCategory


class MealCategoryRepository:
    """All SQL for MealCategory model lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_active(self, user_id: int) -> list[MealCategory]:
        result = await self.db.execute(
            select(MealCategory)
            .where(MealCategory.user_id == user_id, MealCategory.is_active.is_(True))
            .order_by(MealCategory.sort_order, MealCategory.name)
        )
        return list(result.scalars().all())

    async def get_by_id(self, category_id: int, user_id: int) -> Optional[MealCategory]:
        result = await self.db.execute(
            select(MealCategory).where(
                MealCategory.id == category_id,
                MealCategory.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_name_normalized(
        self, name_normalized: str, user_id: int
    ) -> Optional[MealCategory]:
        result = await self.db.execute(
            select(MealCategory).where(
                MealCategory.name_normalized == name_normalized,
                MealCategory.user_id == user_id,
            )
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        user_id: int,
        name: str,
        name_normalized: str,
        color: Optional[str] = None,
        icon: Optional[str] = None,
        sort_order: int = 0,
    ) -> MealCategory:
        cat = MealCategory(
            user_id=user_id,
            name=name,
            name_normalized=name_normalized,
            color=color,
            icon=icon,
            sort_order=sort_order,
        )
        self.db.add(cat)
        await self.db.flush()
        await self.db.refresh(cat)
        return cat

    async def update(self, category: MealCategory, **fields) -> MealCategory:
        for key, value in fields.items():
            setattr(category, key, value)
        await self.db.flush()
        await self.db.refresh(category)
        return category

    async def soft_delete(self, category: MealCategory) -> None:
        category.is_active = False
        await self.db.flush()
