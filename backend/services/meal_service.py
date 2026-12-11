from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal import Meal
from models.user_profile import UserProfile
from repositories.meal_category_repo import MealCategoryRepository
from repositories.meal_repo import MealRepository
from schemas.meal import MealCreate, MealUpdate
from services.audit_service import AuditService
from utils.errors import AppError
from utils.logging import get_logger
from utils.text import normalize_text, sanitize_text

logger = get_logger(__name__)


class MealService:
    """Business logic for meals and meal aliases. SQL only in repositories."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = MealRepository(db)
        self.cat_repo = MealCategoryRepository(db)
        self.audit = AuditService(db)

    async def get_or_404(self, meal_id: int, user_id: int) -> Meal:
        meal = await self.repo.get_by_id(meal_id, user_id)
        if not meal:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=AppError.MEAL_NOT_FOUND,
            )
        return meal

    async def _carbs_max_for(self, user_id: int) -> float:
        """D2 (task #170): per-user strop sacharidů na jídlo.

        Čte user_profiles.carbs_max_g. Když profil neexistuje nebo je hodnota
        NULL, vrací 500 g — shodně se server_default sloupce i s historickým
        hardcode `le=500`, takže chování dosavadního uživatele je BEZE ZMĚNY.
        """
        result = await self.db.execute(
            select(UserProfile.carbs_max_g).where(UserProfile.user_id == user_id)
        )
        val = result.scalar_one_or_none()
        return float(val) if val is not None else 500.0

    async def _enforce_carbs_limit(
        self, carbs_grams: Optional[float], user_id: int
    ) -> None:
        """D2: odmítni jídlo nad per-user stropem (dřív natvrdo 500 g)."""
        if carbs_grams is None:
            return
        carbs_max = await self._carbs_max_for(user_id)
        if carbs_grams > carbs_max:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=(
                    f"Sacharidy na jídlo ({carbs_grams:g} g) překračují váš "
                    f"bezpečnostní strop {int(carbs_max)} g. Pokud opravdu jíte "
                    f"víc, zvyšte limit v pacientském profilu."
                ),
            )

    async def list_active(
        self,
        user_id: int,
        category_id: Optional[int] = None,
        is_favorite: Optional[bool] = None,
        page: int = 1,
        page_size: int = 20,
    ) -> tuple[list[Meal], int]:
        page_size = min(page_size, 100)  # hard cap
        return await self.repo.list_active(
            user_id,
            category_id=category_id,
            is_favorite=is_favorite,
            page=page,
            page_size=page_size,
        )

    async def search(self, q: str, user_id: int) -> list[Meal]:
        q = q.strip()
        if len(q) < 2:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Hledaný výraz musí mít alespoň 2 znaky",
            )
        return await self.repo.search(normalize_text(q), user_id)

    async def get_favorites(self, user_id: int) -> list[Meal]:
        return await self.repo.get_favorites(user_id)

    async def get_recent(self, user_id: int) -> list[Meal]:
        return await self.repo.get_recent(user_id)

    async def create(self, data: MealCreate, user_id: int) -> Meal:
        existing = await self.repo.get_by_key(data.key, user_id)
        if existing:
            # M255: Return existing meal ID in 409 response so client can link serverId
            # Sprint 8 P1: also surface is_active so the client can honour an earlier
            # deletion across reinstalls. Without this, a freshly-seeded local row
            # would link to an existing-but-inactive server meal and stay visible
            # forever (server-side filtering hides it from /meals/, so the local
            # row is never corrected back to inactive).
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={"message": AppError.MEAL_KEY_DUPLICATE,
                        "id": existing.id, "name": existing.name,
                        "is_active": existing.is_active},
            )

        # D2 (task #170): per-user strop sacharidů (default 500 g) místo hardcode.
        await self._enforce_carbs_limit(data.carbs_grams, user_id)

        # Capture category name as snapshot so events stay readable if category is deleted
        # B6 (2026-07): category_id přichází od klienta a smí odkazovat JEN na
        # vlastní kategorii. Když neexistuje / patří jinému uživateli, cizí FK
        # NEUKLÁDEJ (→ None) — jinak v datech vznikne cross-tenant reference.
        resolved_category_id: Optional[int] = None
        cat_snapshot: Optional[str] = None
        if data.category_id:
            cat = await self.cat_repo.get_by_id(data.category_id, user_id)
            if cat:
                resolved_category_id = data.category_id
                cat_snapshot = cat.name

        name = sanitize_text(data.name)
        meal = await self.repo.create(
            user_id=user_id,
            key=data.key,
            name=name,
            name_normalized=normalize_text(name),
            category_id=resolved_category_id,
            category_snapshot=cat_snapshot,
            default_portion_unit=sanitize_text(data.default_portion_unit),
            default_portion_value=data.default_portion_value,
            notes=sanitize_text(data.notes) if data.notes else None,
            # Sprint 8 P4: was silently dropped — barcode/food-DB items had
            # carbs_grams in the POST payload but the server stored NULL,
            # so the next pull returned a meal without nutrition data.
            carbs_grams=data.carbs_grams,
            # T2-B (migrace 0095): makra + původ. Staré APK je neposílá ⇒ None.
            kcal=data.kcal,
            protein_g=data.protein_g,
            fat_g=data.fat_g,
            fiber_g=data.fiber_g,
            portion_grams=data.portion_grams,
            source=data.source,
        )

        for alias_str in data.aliases:
            alias_clean = sanitize_text(alias_str).strip()
            if alias_clean:
                await self.repo.add_alias(
                    meal.id, alias_clean, normalize_text(alias_clean)
                )

        await self.audit.log(
            action="meal.created",
            user_id=user_id,
            entity_type="meal",
            entity_id=meal.id,
            new_value={"name": meal.name, "key": meal.key},
        )
        await self.db.commit()
        logger.info("meal.created", meal_id=meal.id, user_id=user_id)
        return meal

    async def update(self, meal_id: int, data: MealUpdate, user_id: int) -> Meal:
        # 2026-09-23 (obnova smazaného jídla): PUT s `is_active: true` je
        # jediná cesta, jak vzkřísit soft-smazané jídlo (klient se na to po
        # 409 + `is_active=false` ptá uživatele). `get_or_404` smazané jídlo
        # schválně nevidí → pro obnovu hledáme bez ohledu na stav. Všechny
        # ostatní úpravy zůstávají na aktivních jídlech (404 na smazané).
        restoring = data.is_active is True
        if restoring:
            meal = await self.repo.get_by_id_any_state(meal_id, user_id)
            if not meal:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=AppError.MEAL_NOT_FOUND,
                )
        else:
            meal = await self.get_or_404(meal_id, user_id)
        was_inactive = not meal.is_active

        fields: dict = {}
        if data.name is not None:
            name = sanitize_text(data.name)
            fields["name"] = name
            fields["name_normalized"] = normalize_text(name)
        if data.category_id is not None:
            # B6 (2026-07): cizí/neexistující kategorii neukládej — reset na None
            # (nepersistovat cross-tenant FK). Vlastní kategorie se uloží beze změny.
            cat = await self.cat_repo.get_by_id(data.category_id, user_id)
            fields["category_id"] = data.category_id if cat else None
            fields["category_snapshot"] = cat.name if cat else None
        if data.default_portion_unit is not None:
            fields["default_portion_unit"] = sanitize_text(data.default_portion_unit)
        if data.default_portion_value is not None:
            fields["default_portion_value"] = data.default_portion_value
        if data.notes is not None:
            fields["notes"] = sanitize_text(data.notes)
        if data.is_favorite is not None:
            fields["is_favorite"] = data.is_favorite
        if data.is_active is not None:
            fields["is_active"] = data.is_active
        # Sprint 8 P4: PUT was also silently dropping carbs_grams updates.
        if data.carbs_grams is not None:
            # D2: per-user strop sacharidů (default 500 g) místo hardcode.
            await self._enforce_carbs_limit(data.carbs_grams, user_id)
            fields["carbs_grams"] = data.carbs_grams
        elif "carbs_grams" in data.model_fields_set:
            # ⭐ V2b-7 / O67 (V5-Z2): VÝSLOVNÉ `"carbs_grams": null` = „nevím"
            # (DK11 — platná hodnota, stará ji nesmí přepsat). Vynechané pole
            # dál znamená „beze změny" (stará APK 1.15 null neposílá nikdy).
            fields["carbs_grams"] = None
        # T2-B (migrace 0095): makra — stejná sémantika jako carbs_grams:
        # vynechané = beze změny (staré APK je nezná ⇒ nikdy je nesmaže),
        # výslovné null = „nevím", číslo = nová hodnota.
        for _pole in ("kcal", "protein_g", "fat_g", "fiber_g", "portion_grams"):
            if _pole in data.model_fields_set:
                fields[_pole] = getattr(data, _pole)

        meal = await self.repo.update(meal, **fields)
        if restoring and was_inactive:
            await self.audit.log(
                action="meal.restored",
                user_id=user_id,
                entity_type="meal",
                entity_id=meal.id,
                new_value={"name": meal.name, "key": meal.key},
            )
        await self.db.commit()
        logger.info("meal.updated", meal_id=meal_id, user_id=user_id)
        return meal

    async def set_photo_path(
        self, meal_id: int, user_id: int, path: Optional[str]
    ) -> Meal:
        """2026-09-23 (migrace 0087): uloží relativní cestu k fotce položky
        katalogu (po uložení souboru přes storage_service) — stejný vzor jako
        ``MealEventService.set_photo_path``. ``None`` = fotka odstraněna.
        Ověří vlastnictví přes get_or_404 (cizí jídlo ⇒ 404)."""
        meal = await self.get_or_404(meal_id, user_id)
        meal = await self.repo.update(meal, photo_path=path)
        await self.db.commit()
        logger.info(
            "meal.photo_set", meal_id=meal_id, user_id=user_id,
            has_photo=path is not None,
        )
        return meal

    async def delete(self, meal_id: int, user_id: int) -> None:
        meal = await self.get_or_404(meal_id, user_id)
        await self.repo.soft_delete(meal)
        await self.audit.log(
            action="meal.deleted",
            user_id=user_id,
            entity_type="meal",
            entity_id=meal_id,
        )
        await self.db.commit()
        logger.info("meal.deleted", meal_id=meal_id, user_id=user_id)
