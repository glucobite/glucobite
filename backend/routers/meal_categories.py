from fastapi import APIRouter, Depends, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from routers.auth import get_current_user
from schemas.meal_category import MealCategoryCreate, MealCategoryRead, MealCategoryUpdate
from services.meal_category_service import MealCategoryService

router = APIRouter(prefix="/meal-categories", tags=["meal-categories"])


def _service(db: AsyncSession = Depends(get_db)) -> MealCategoryService:
    return MealCategoryService(db)


@router.get(
    "/",
    response_model=list[MealCategoryRead],
    summary="Seznam kategorií",
    description="Vrátí všechny aktivní kategorie přihlášeného uživatele, seřazené dle sort_order.",
    responses={
        200: {"description": "OK"},
        401: {"description": "Neautorizováno"},
    },
)
async def list_categories(
    current_user=Depends(get_current_user),
    service: MealCategoryService = Depends(_service),
) -> list[MealCategoryRead]:
    cats = await service.list_active(current_user.id)
    return [MealCategoryRead.model_validate(c) for c in cats]


@router.post(
    "/",
    response_model=MealCategoryRead,
    status_code=status.HTTP_201_CREATED,
    summary="Vytvořit kategorii",
    description="Vytvoří novou kategorii jídel. Jméno musí být unikátní pro daného uživatele.",
    responses={
        201: {"description": "Kategorie vytvořena"},
        401: {"description": "Neautorizováno"},
        409: {"description": "Kategorie s tímto jménem již existuje"},
        422: {"description": "Validační chyba"},
    },
)
async def create_category(
    data: MealCategoryCreate,
    current_user=Depends(get_current_user),
    service: MealCategoryService = Depends(_service),
) -> MealCategoryRead:
    cat = await service.create(data, current_user.id)
    return MealCategoryRead.model_validate(cat)


@router.put(
    "/{category_id}",
    response_model=MealCategoryRead,
    summary="Upravit kategorii",
    description="Aktualizuje jméno, barvu, ikonu nebo pořadí kategorie.",
    responses={
        200: {"description": "Kategorie aktualizována"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Kategorie nenalezena"},
        409: {"description": "Jméno již existuje"},
        422: {"description": "Validační chyba"},
    },
)
async def update_category(
    category_id: int,
    data: MealCategoryUpdate,
    current_user=Depends(get_current_user),
    service: MealCategoryService = Depends(_service),
) -> MealCategoryRead:
    cat = await service.update(category_id, data, current_user.id)
    return MealCategoryRead.model_validate(cat)


@router.delete(
    "/{category_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Smazat kategorii",
    description="Soft delete — nastaví is_active=False. Jídla v kategorii nejsou smazána.",
    responses={
        204: {"description": "Smazáno"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Kategorie nenalezena"},
    },
)
async def delete_category(
    category_id: int,
    current_user=Depends(get_current_user),
    service: MealCategoryService = Depends(_service),
) -> None:
    await service.delete(category_id, current_user.id)
