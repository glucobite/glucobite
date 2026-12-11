
from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal_category import MealCategory
from repositories.meal_category_repo import MealCategoryRepository
from schemas.meal_category import MealCategoryCreate, MealCategoryUpdate
from services.user_bootstrap_service import ensure_default_meal_categories
from utils.errors import AppError
from utils.logging import get_logger
from utils.text import normalize_text, sanitize_text

logger = get_logger(__name__)


class MealCategoryService:
    """Business logic for meal categories. SQL only in repositories."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = MealCategoryRepository(db)

    async def list_active(self, user_id: int) -> list[MealCategory]:
        cats = await self.repo.list_active(user_id)
        if not cats:
            # Účty založené PŘED opravou „den 1" nemají kategorie žádné a mobil
            # si je vytvořit neumí (volá jen GET). Doplníme je líně — jen když
            # uživatel nemá ani jednu (ani soft-smazanou), takže kdo si je sám
            # smazal, o ně nepřijde. Fail-open, viz ensure_default_meal_categories.
            if await ensure_default_meal_categories(self.db, user_id):
                cats = await self.repo.list_active(user_id)
        return cats

    async def get_or_404(self, category_id: int, user_id: int) -> MealCategory:
        cat = await self.repo.get_by_id(category_id, user_id)
        if not cat:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=AppError.CATEGORY_NOT_FOUND,
            )
        return cat

    async def create(self, data: MealCategoryCreate, user_id: int) -> MealCategory:
        name = sanitize_text(data.name)
        name_normalized = normalize_text(name)

        existing = await self.repo.get_by_name_normalized(name_normalized, user_id)
        if existing and existing.is_active:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=AppError.CATEGORY_NAME_DUPLICATE,
            )
        if existing:
            # GAP03 (V4-H 2026-09-26): soft-smazaná kategorie stejného jména.
            # Unikátní klíč (user_id, name_normalized) nezná `is_active` ⇒ INSERT
            # dřív spadl na IntegrityError → 500. Konzervativně 409 s návodem
            # na obnovu (⛔ tichá reaktivace by vrátila i staré barvy/pořadí).
            # Tvar `{"error", "message", …}` rozbalí main.http_exception_handler
            # do těla odpovědi (konvence INCIDENT-PORTION #4).
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": "category_inactive_restore_required",
                    "message": (
                        "Kategorie s tímto názvem existuje, ale je smazaná. "
                        "Obnovte ji (is_active=true) místo založení nové."
                    ),
                    "category_id": existing.id,
                    "restore_via": f"PUT /api/v1/meal-categories/{existing.id}",
                    "restore_fields": {"is_active": True},
                },
            )

        cat = await self.repo.create(
            user_id=user_id,
            name=name,
            name_normalized=name_normalized,
            color=data.color,
            icon=data.icon,
            sort_order=data.sort_order,
        )
        await self.db.commit()
        logger.info("meal_category.created", category_id=cat.id, user_id=user_id)
        return cat

    async def update(
        self, category_id: int, data: MealCategoryUpdate, user_id: int
    ) -> MealCategory:
        cat = await self.get_or_404(category_id, user_id)

        fields: dict = {}
        if data.name is not None:
            name = sanitize_text(data.name)
            name_normalized = normalize_text(name)
            existing = await self.repo.get_by_name_normalized(name_normalized, user_id)
            if existing and existing.id != category_id:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=AppError.CATEGORY_NAME_DUPLICATE,
                )
            fields["name"] = name
            fields["name_normalized"] = name_normalized
        if data.color is not None:
            fields["color"] = data.color
        if data.icon is not None:
            fields["icon"] = data.icon
        if data.sort_order is not None:
            fields["sort_order"] = data.sort_order
        if data.is_active is not None:
            fields["is_active"] = data.is_active

        cat = await self.repo.update(cat, **fields)
        await self.db.commit()
        logger.info("meal_category.updated", category_id=cat.id, user_id=user_id)
        return cat

    async def delete(self, category_id: int, user_id: int) -> None:
        cat = await self.get_or_404(category_id, user_id)
        await self.repo.soft_delete(cat)
        await self.db.commit()
        logger.info("meal_category.deleted", category_id=category_id, user_id=user_id)
