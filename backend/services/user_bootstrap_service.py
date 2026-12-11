"""Výbava nového účtu („den 1").

PROČ: registrace do 2026-08 vytvořila jen `User` + `UserProfile`. Nový uživatel
tak dostal ÚPLNĚ prázdný tenant — nula kategorií jídel. V mobilu jsou kategorie
jen ke čtení (`GET /meal-categories`, `sync_service._pullCategories`), takže
uživatel neměl JAK si je vytvořit → filtry kategorií v katalogu i v QuickAdd
byly mrtvý UI prvek a v detailu jídla svítilo „Žádné kategorie".

⛔ ZÁMĚRNĚ SE NESEEDUJÍ ŽÁDNÁ JÍDLA. Katalog jídel nese `carbs_grams`, a
vymyšlené/odhadnuté sacharidy jsou u diabetika 1. typu přímo nebezpečné
(vstupují do výpočtu bolusu). Uživatel si jídla zakládá sám, nebo je bere
z veřejné databáze potravin (`GET /foods`, Open Food Facts) — tam je zdroj
dohledatelný. Kategorie žádnou klinickou hodnotu nenesou, jsou jen štítek,
proto je bezpečné je předvyplnit.

Použití:
  * `AuthService.register` / `register_study` — v téže transakci jako User.
  * `MealCategoryService.list_active` — líné doplnění pro účty, které vznikly
    dřív (self-healing, idempotentní).
"""

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal_category import MealCategory
from utils.logging import get_logger

logger = get_logger(__name__)

# Shodné se `seed_data.json` (adminův seed) — jen štítky, žádné sacharidy.
DEFAULT_MEAL_CATEGORIES: tuple[dict, ...] = (
    {"name": "Snídaně", "name_normalized": "snidane", "color": "#f59e0b", "icon": "🌅", "sort_order": 1},
    {"name": "Oběd", "name_normalized": "obed", "color": "#10b981", "icon": "☀️", "sort_order": 2},
    {"name": "Večeře", "name_normalized": "vecere", "color": "#6366f1", "icon": "🌙", "sort_order": 3},
    {"name": "Svačina", "name_normalized": "svacina", "color": "#f97316", "icon": "🍎", "sort_order": 4},
    {"name": "Nápoj", "name_normalized": "napoj", "color": "#0ea5e9", "icon": "🥤", "sort_order": 5},
    {"name": "Rychlé CU", "name_normalized": "rychle cu", "color": "#ef4444", "icon": "🎯", "sort_order": 6},
)


def build_default_meal_categories(user_id: int) -> list[MealCategory]:
    """ORM objekty defaultních kategorií (bez zápisu do DB)."""
    return [
        MealCategory(
            user_id=user_id,
            name=c["name"],
            name_normalized=c["name_normalized"],
            color=c["color"],
            icon=c["icon"],
            sort_order=c["sort_order"],
        )
        for c in DEFAULT_MEAL_CATEGORIES
    ]


def add_default_meal_categories(db: AsyncSession, user_id: int) -> int:
    """Přidá defaultní kategorie do OTEVŘENÉ transakce (bez commitu).

    Volá se z registrace — commit dělá volající, takže při chybě nevznikne
    poloúčet. Vrací počet přidaných kategorií.
    """
    cats = build_default_meal_categories(user_id)
    for cat in cats:
        db.add(cat)
    return len(cats)


async def ensure_default_meal_categories(db: AsyncSession, user_id: int) -> int:
    """Idempotentní doplnění pro účty, které vznikly PŘED touto opravou.

    Provede se JEN když uživatel nemá ani jednu kategorii (včetně soft-smazaných)
    — kdo si všechny kategorie sám smazal, ať mu nenaskočí zpátky. Vrací počet
    vytvořených kategorií (0 = nic se nedělo).

    Fail-open: souběžný požadavek může narazit na `uq_categories_user_name`;
    v takovém případě se transakce vrátí a vrací se 0 — čtení kategorií nesmí
    kvůli kosmetickému doplnění spadnout.
    """
    existing = await db.execute(
        select(func.count()).select_from(MealCategory).where(MealCategory.user_id == user_id)
    )
    if (existing.scalar() or 0) > 0:
        return 0

    add_default_meal_categories(db, user_id)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        logger.info("user_bootstrap.categories_race", user_id=user_id)
        return 0
    logger.info(
        "user_bootstrap.categories_backfilled",
        user_id=user_id,
        count=len(DEFAULT_MEAL_CATEGORIES),
    )
    return len(DEFAULT_MEAL_CATEGORIES)
