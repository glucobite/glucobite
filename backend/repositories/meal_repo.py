from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal import Meal
from models.meal_alias import MealAlias
from models.meal_event import MealEvent


class MealRepository:
    """All SQL for Meal and MealAlias models lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, meal_id: int, user_id: int) -> Optional[Meal]:
        result = await self.db.execute(
            select(Meal).where(
                Meal.id == meal_id,
                Meal.user_id == user_id,
                Meal.is_active.is_(True),
            )
        )
        return result.scalar_one_or_none()

    async def get_by_id_any_state(
        self, meal_id: int, user_id: int
    ) -> Optional[Meal]:
        """Jako `get_by_id`, ale NAJDE i soft-smazané (`is_active=False`).

        2026-09-23 (obnova smazaného jídla): klient po 409 + `is_active=false`
        pošle PUT `{"is_active": true}` = „chci ho zpátky". `get_by_id`
        smazané jídlo schválně nevidí (404), takže obnova potřebuje vlastní
        dotaz. Používat JEN pro tuhle cestu — běžné čtení/úpravy zůstávají
        na `get_by_id`.

        ⭐ U2-F1-2 (7. 10. 2026): druhá povolená cesta = ZÁPIS ZÁZNAMU JÍDLA
        (`MealEventService.create`, `SyncService` push jídel) — záznam je
        historie a smí odkazovat na vlastní položku smazanou mezitím.
        ⛔ Katalog / nabídky dál jen aktivní.
        """
        result = await self.db.execute(
            select(Meal).where(Meal.id == meal_id, Meal.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def get_by_key(self, key: str, user_id: int) -> Optional[Meal]:
        result = await self.db.execute(
            select(Meal).where(Meal.key == key, Meal.user_id == user_id)
        )
        return result.scalar_one_or_none()

    async def list_active(
        self,
        user_id: int,
        category_id: Optional[int] = None,
        is_favorite: Optional[bool] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Meal], int]:
        query = select(Meal).where(Meal.user_id == user_id, Meal.is_active.is_(True))
        if category_id is not None:
            query = query.where(Meal.category_id == category_id)
        if is_favorite is not None:
            query = query.where(Meal.is_favorite.is_(is_favorite))

        count_result = await self.db.execute(
            select(func.count()).select_from(query.subquery())
        )
        total = count_result.scalar_one()

        query = query.order_by(Meal.name).offset((page - 1) * page_size).limit(page_size)
        result = await self.db.execute(query)
        return list(result.scalars().all()), total

    async def search(self, q: str, user_id: int, limit: int = 20) -> list[Meal]:
        """
        Search meals by normalized name or alias.
        Requires min 2 characters (enforced at service layer).
        Returns active meals only.
        """
        # Direct name match
        name_query = (
            select(Meal)
            .where(
                Meal.user_id == user_id,
                Meal.is_active.is_(True),
                Meal.name_normalized.ilike(f"%{q}%"),
            )
        )
        # Alias match
        alias_query = (
            select(Meal)
            .join(MealAlias, MealAlias.meal_id == Meal.id)
            .where(
                Meal.user_id == user_id,
                Meal.is_active.is_(True),
                MealAlias.alias_normalized.ilike(f"%{q}%"),
            )
        )
        # Union both and deduplicate by id
        result_name = await self.db.execute(name_query.limit(limit))
        result_alias = await self.db.execute(alias_query.limit(limit))

        seen: set[int] = set()
        meals: list[Meal] = []
        for meal in list(result_name.scalars()) + list(result_alias.scalars()):
            if meal.id not in seen:
                seen.add(meal.id)
                meals.append(meal)
        return meals[:limit]

    async def get_favorites(self, user_id: int) -> list[Meal]:
        result = await self.db.execute(
            select(Meal)
            .where(
                Meal.user_id == user_id,
                Meal.is_active.is_(True),
                Meal.is_favorite.is_(True),
            )
            .order_by(Meal.name)
        )
        return list(result.scalars().all())

    async def get_recent(self, user_id: int, limit: int = 8) -> list[Meal]:
        """Up to 8 distinct meals used in meal events in the last 30 days."""
        since = datetime.now(timezone.utc) - timedelta(days=30)
        subq = (
            select(MealEvent.meal_id, func.max(MealEvent.timestamp).label("last_used"))
            .where(
                MealEvent.user_id == user_id,
                MealEvent.meal_id.is_not(None),
                MealEvent.deleted_at.is_(None),
                MealEvent.timestamp >= since,
            )
            .group_by(MealEvent.meal_id)
            .order_by(func.max(MealEvent.timestamp).desc())
            .limit(limit)
            .subquery()
        )
        result = await self.db.execute(
            select(Meal)
            .join(subq, Meal.id == subq.c.meal_id)
            .where(Meal.is_active.is_(True))
            .order_by(subq.c.last_used.desc())
        )
        return list(result.scalars().all())

    async def create(
        self,
        user_id: int,
        key: str,
        name: str,
        name_normalized: str,
        category_id: Optional[int] = None,
        category_snapshot: Optional[str] = None,
        default_portion_unit: str = "porce",
        default_portion_value: float = 1.0,
        notes: Optional[str] = None,
        carbs_grams: Optional[float] = None,
        # T2-B (migrace 0095): makra na výchozí porci + původ. None = nevím.
        kcal: Optional[float] = None,
        protein_g: Optional[float] = None,
        fat_g: Optional[float] = None,
        fiber_g: Optional[float] = None,
        portion_grams: Optional[float] = None,
        source: Optional[str] = None,
    ) -> Meal:
        meal = Meal(
            user_id=user_id,
            key=key,
            name=name,
            name_normalized=name_normalized,
            category_id=category_id,
            category_snapshot=category_snapshot,
            default_portion_unit=default_portion_unit,
            default_portion_value=default_portion_value,
            notes=notes,
            carbs_grams=carbs_grams,  # Sprint 8 P4: was silently dropped before
            kcal=kcal,
            protein_g=protein_g,
            fat_g=fat_g,
            fiber_g=fiber_g,
            portion_grams=portion_grams,
            source=source,
        )
        self.db.add(meal)
        await self.db.flush()
        await self.db.refresh(meal)
        return meal

    async def update(self, meal: Meal, **fields) -> Meal:
        for key, value in fields.items():
            setattr(meal, key, value)
        await self.db.flush()
        await self.db.refresh(meal)
        return meal

    async def list_all_active(self, user_id: int) -> list[Meal]:
        """T2-B (export katalogu): VŠECHNA aktivní jídla uživatele, podle názvu.

        Bez stránkování — katalog jednoho uživatele je řádově stovky položek
        a export je ruční akce (limit volajícího hlídá router)."""
        result = await self.db.execute(
            select(Meal)
            .where(Meal.user_id == user_id, Meal.is_active.is_(True))
            .order_by(Meal.name, Meal.id)
        )
        return list(result.scalars().all())

    async def list_keys(self, user_id: int) -> set[str]:
        """T2-B (import): všechny klíče uživatele VČETNĚ smazaných
        (``uq_meals_user_key`` platí i pro ně)."""
        result = await self.db.execute(select(Meal.key).where(Meal.user_id == user_id))
        return {k for (k,) in result.all()}

    async def soft_delete(self, meal: Meal) -> None:
        meal.is_active = False
        await self.db.flush()

    async def add_alias(
        self, meal_id: int, alias: str, alias_normalized: str
    ) -> MealAlias:
        obj = MealAlias(meal_id=meal_id, alias=alias, alias_normalized=alias_normalized)
        self.db.add(obj)
        await self.db.flush()
        return obj
