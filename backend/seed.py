"""
Seed script — populates DB on first run.

Run after `alembic upgrade head`:
    python seed.py

Safe to run repeatedly — checks for existing data before inserting.
"""

import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from config import settings
from database import AsyncSessionLocal, wait_for_db
from models.meal import Meal
from models.meal_alias import MealAlias
from models.meal_category import MealCategory
from models.user import User
from utils.logging import get_logger, setup_logging
from utils.security import hash_password
from utils.text import normalize_text

SEED_FILE = Path(__file__).parent / "seed_data.json"

logger = get_logger(__name__)


def validate_seed_data(data: dict) -> None:
    """Raise ValueError on malformed seed_data.json."""
    if "categories" not in data or "meals" not in data:
        raise ValueError("seed_data.json must have 'categories' and 'meals' keys")
    for cat in data["categories"]:
        required = {"name", "name_normalized", "sort_order"}
        if not required.issubset(cat.keys()):
            raise ValueError(f"Category missing fields: {cat}")
    for meal in data["meals"]:
        required = {"key", "name", "category"}
        if not required.issubset(meal.keys()):
            raise ValueError(f"Meal missing fields: {meal}")


async def run_seed_if_empty() -> None:
    """Called from startup hook — only seeds if users table is empty."""
    async with AsyncSessionLocal() as db:
        result = await db.execute(select(User).limit(1))
        if result.scalar_one_or_none() is not None:
            logger.info("seed.skipped", reason="users table not empty")
            return  # ⭐ R3-8: server s účty (majitel) ⇒ žádný instalační kód
        await _seed(db)
    if admin_seed_vypnut():
        vypis_instalacni_kod()


def vypis_instalacni_kod() -> None:
    """⭐ R3-8 (31. 10. 2026, majitel 30. 10. „bod 3 -> ok super udelat prosim!“).

    Prázdný server bez seed správce ⇒ nový jednorázový instalační kód prvního
    správce (``services.setup_token_service``) a JEDEN řádek logu s ním.
    ⛔ Jinam se kód nevypisuje (HTTP, telemetrie, soubor). Varování je bez
    příznaku chyby ⇒ ``telemetry_processor`` ho do ``app_error_log`` nebere.
    Jen ze startu backendu (``run_seed_if_empty``) — ⛔ ne z CLI ``python seed.py``
    (jiný proces by kód znal jen sám pro sebe).
    """
    from services import setup_token_service

    kod = setup_token_service.vytvor()
    logger.warning(
        "seed.first_admin_setup_token",
        setup_kod=kod,
        vysvetleni=(
            "Jednorazovy instalacni kod prvniho spravce. V aplikaci pri registraci "
            "prvniho uctu ho zadej do pole 'Kod pozvanky'. Plati, dokud nevznikne "
            "spravce; po restartu backendu se vypise novy (stary prestane platit). "
            "Nikomu ho neposilej."
        ),
    )


def admin_seed_vypnut() -> bool:
    """⭐ VV-S5 / VV-R1 (29. 10. 2026, majitel 28. 10.: „ok jak doporucujes,
    admin password prazdne = prvni spravce“).

    Prázdné ``ADMIN_PASSWORD`` ⇒ správce se při startu NEzakládá a tabulka
    ``users`` zůstane prázdná ⇒ první účet z ``POST /auth/register`` se stane
    správcem (``AuthService.register_first_admin``). Nastavené heslo ⇒ beze změny.
    """
    return not (settings.admin_password or "").strip()


async def _seed(db) -> None:
    if admin_seed_vypnut():
        # ⛔ Nikdy nezakládat správce s prázdným heslem (DK11: řekni proč).
        logger.info(
            "seed.admin_skipped",
            reason="ADMIN_PASSWORD je prazdne",
            vysvetleni=(
                "Spravce se pri startu nezaklada. Spravcem se stane PRVNI ucet "
                "registrovany v aplikaci (POST /api/v1/auth/register) na prazdnem serveru "
                "s jednorazovym instalacnim kodem z logu (seed.first_admin_setup_token)."
            ),
        )
        # ⭐ R2-3 (29. 10. 2026): bez FIRST_ADMIN_EMAIL není omezený e-mail
        # prvního správce ⇒ nahlas (DK11). ⭐ R3-8 (31. 10.): první účet stejně
        # vznikne jen s instalačním kódem z logu (`seed.first_admin_setup_token`).
        if not (settings.first_admin_email or "").strip():
            logger.warning(
                "seed.first_admin_unprotected",
                reason="ADMIN_PASSWORD i FIRST_ADMIN_EMAIL jsou prazdne",
                vysvetleni=(
                    "Prvniho spravce zalozi kdokoli, kdo zna jednorazovy instalacni "
                    "kod z logu serveru (seed.first_admin_setup_token), s libovolnym "
                    "e-mailem. Nastav FIRST_ADMIN_EMAIL (e-mail budouciho spravce) "
                    "a server do registrace prvniho uctu nepoustej do internetu."
                ),
            )
        return
    logger.info("seed.starting")

    # 1. Load and validate seed data
    raw = SEED_FILE.read_text(encoding="utf-8")
    data = json.loads(raw)
    validate_seed_data(data)

    # 2. Create admin user
    admin = User(
        email=settings.admin_email.lower(),
        username="admin",
        hashed_password=hash_password(settings.admin_password),
        is_active=True,
        is_admin=True,
    )
    db.add(admin)
    await db.flush()
    logger.info("seed.admin_created", email=admin.email)

    # 3. Create categories
    cat_map: dict[str, int] = {}  # name → id
    for cat_data in data["categories"]:
        cat = MealCategory(
            user_id=admin.id,
            name=cat_data["name"],
            name_normalized=cat_data["name_normalized"],
            color=cat_data.get("color"),
            icon=cat_data.get("icon"),
            sort_order=cat_data.get("sort_order", 0),
        )
        db.add(cat)
        await db.flush()
        cat_map[cat_data["name"]] = cat.id
    logger.info("seed.categories_created", count=len(cat_map))

    # 4. Create meals + aliases
    for meal_data in data["meals"]:
        cat_id = cat_map.get(meal_data["category"])
        meal = Meal(
            user_id=admin.id,
            key=meal_data["key"],
            name=meal_data["name"],
            name_normalized=normalize_text(meal_data["name"]),
            category_id=cat_id,
            category_snapshot=meal_data.get("category"),
            default_portion_unit=meal_data.get("default_portion_unit", "porce"),
            default_portion_value=float(meal_data.get("default_portion_value", 1.0)),
        )
        db.add(meal)
        await db.flush()

        for alias_str in meal_data.get("aliases", []):
            db.add(
                MealAlias(
                    meal_id=meal.id,
                    alias=alias_str,
                    alias_normalized=normalize_text(alias_str),
                )
            )

    await db.flush()
    logger.info("seed.meals_created", count=len(data["meals"]))

    await db.commit()
    logger.info("seed.complete")


async def main() -> None:
    setup_logging(debug=True)
    await wait_for_db()
    async with AsyncSessionLocal() as db:
        await _seed(db)


if __name__ == "__main__":
    asyncio.run(main())
