"""
M305a: CZ seed food data — basic staples (+ hypo treatment items).

GlucoBite Open - VEREJNA NAHRADA (tools/export/nahrady-core.toml): nutricni udaje
restauraci / retezcu ve verejne verzi NEJSOU (rozhodnuti 4. 11. 2026); obecne
potraviny jsou beze zmeny.

All nutritional data from publicly available sources:
- Generic foods: USDA FoodData Central (public domain)

NOT scraped from NutriDatabaze.cz (copyright).
"""
import logging
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.public_food import PublicFood

logger = logging.getLogger("glucobite.seed")

# ── Czech basic staples (per 100g) ─────────────────────────────────
# Source: USDA FoodData Central (public domain) + CZ naming
CZ_BASICS: list[dict] = [
    # Pecivo a obiloviny
    {"name": "Chleb zitny", "name_cs": "Chleb zitny", "carbs_per_100g": 48, "fat_per_100g": 1, "protein_per_100g": 7, "energy_kcal_per_100g": 230, "fiber_per_100g": 6, "category": "Pecivo", "confidence": "A"},
    {"name": "Chleb celozrnny", "name_cs": "Chleb celozrnny", "carbs_per_100g": 43, "fat_per_100g": 3, "protein_per_100g": 10, "energy_kcal_per_100g": 247, "fiber_per_100g": 7, "category": "Pecivo", "confidence": "A"},
    {"name": "Rohliky", "name_cs": "Rohliky", "carbs_per_100g": 52, "fat_per_100g": 3, "protein_per_100g": 9, "energy_kcal_per_100g": 276, "fiber_per_100g": 2, "serving_size_g": 43, "serving_description": "1 rohlik (43g)", "category": "Pecivo", "confidence": "A"},
    {"name": "Ryze bila varena", "name_cs": "Ryze bila varena", "carbs_per_100g": 28, "fat_per_100g": 0.3, "protein_per_100g": 2.7, "energy_kcal_per_100g": 130, "category": "Obiloviny", "confidence": "A"},
    {"name": "Ryze hneda varena", "name_cs": "Ryze hneda varena", "carbs_per_100g": 23, "fat_per_100g": 0.9, "protein_per_100g": 2.6, "energy_kcal_per_100g": 112, "fiber_per_100g": 1.8, "category": "Obiloviny", "confidence": "A"},
    {"name": "Testoviny varene", "name_cs": "Testoviny varene", "carbs_per_100g": 25, "fat_per_100g": 0.9, "protein_per_100g": 5, "energy_kcal_per_100g": 131, "category": "Obiloviny", "confidence": "A"},
    {"name": "Ovesne vlocky", "name_cs": "Ovesne vlocky", "carbs_per_100g": 66, "fat_per_100g": 7, "protein_per_100g": 13, "energy_kcal_per_100g": 379, "fiber_per_100g": 10, "category": "Obiloviny", "confidence": "A"},
    {"name": "Kuskus vareny", "name_cs": "Kuskus vareny", "carbs_per_100g": 23, "fat_per_100g": 0.2, "protein_per_100g": 3.8, "energy_kcal_per_100g": 112, "category": "Obiloviny", "confidence": "A"},
    {"name": "Knedliky houskove", "name_cs": "Knedliky houskove", "carbs_per_100g": 36, "fat_per_100g": 1, "protein_per_100g": 6, "energy_kcal_per_100g": 180, "category": "Prilohy", "confidence": "B"},
    {"name": "Knedliky bramborove", "name_cs": "Knedliky bramborove", "carbs_per_100g": 30, "fat_per_100g": 0.5, "protein_per_100g": 3, "energy_kcal_per_100g": 140, "category": "Prilohy", "confidence": "B"},

    # Zelenina
    {"name": "Brambory varene", "name_cs": "Brambory varene", "carbs_per_100g": 17, "fat_per_100g": 0.1, "protein_per_100g": 1.7, "energy_kcal_per_100g": 77, "fiber_per_100g": 1.8, "category": "Zelenina", "confidence": "A"},
    {"name": "Brambory pecene", "name_cs": "Brambory pecene", "carbs_per_100g": 21, "fat_per_100g": 0.1, "protein_per_100g": 2.5, "energy_kcal_per_100g": 93, "category": "Zelenina", "confidence": "A"},
    {"name": "Bataty varene", "name_cs": "Bataty varene", "carbs_per_100g": 20, "fat_per_100g": 0.1, "protein_per_100g": 1.4, "energy_kcal_per_100g": 86, "fiber_per_100g": 3, "category": "Zelenina", "confidence": "A"},
    {"name": "Mrkev varena", "name_cs": "Mrkev varena", "carbs_per_100g": 8, "fat_per_100g": 0.2, "protein_per_100g": 0.8, "energy_kcal_per_100g": 35, "fiber_per_100g": 3, "category": "Zelenina", "confidence": "A"},
    {"name": "Hrach zeleny vareny", "name_cs": "Hrach zeleny vareny", "carbs_per_100g": 14, "fat_per_100g": 0.2, "protein_per_100g": 5, "energy_kcal_per_100g": 84, "category": "Zelenina", "confidence": "A"},
    {"name": "Kukurice varena", "name_cs": "Kukurice varena", "carbs_per_100g": 19, "fat_per_100g": 1.5, "protein_per_100g": 3.4, "energy_kcal_per_100g": 96, "category": "Zelenina", "confidence": "A"},

    # Ovoce
    {"name": "Banan", "name_cs": "Banan", "carbs_per_100g": 23, "fat_per_100g": 0.3, "protein_per_100g": 1.1, "energy_kcal_per_100g": 89, "fiber_per_100g": 2.6, "serving_size_g": 120, "serving_description": "1 banan (120g)", "category": "Ovoce", "confidence": "A"},
    {"name": "Jablko", "name_cs": "Jablko", "carbs_per_100g": 14, "fat_per_100g": 0.2, "protein_per_100g": 0.3, "energy_kcal_per_100g": 52, "fiber_per_100g": 2.4, "serving_size_g": 180, "serving_description": "1 jablko (180g)", "category": "Ovoce", "confidence": "A"},
    {"name": "Pomeranc", "name_cs": "Pomeranc", "carbs_per_100g": 12, "fat_per_100g": 0.1, "protein_per_100g": 0.9, "energy_kcal_per_100g": 47, "fiber_per_100g": 2.4, "serving_size_g": 150, "category": "Ovoce", "confidence": "A"},
    {"name": "Hruska", "name_cs": "Hruska", "carbs_per_100g": 15, "fat_per_100g": 0.1, "protein_per_100g": 0.4, "energy_kcal_per_100g": 57, "fiber_per_100g": 3.1, "category": "Ovoce", "confidence": "A"},
    {"name": "Jahody", "name_cs": "Jahody", "carbs_per_100g": 8, "fat_per_100g": 0.3, "protein_per_100g": 0.7, "energy_kcal_per_100g": 32, "fiber_per_100g": 2, "category": "Ovoce", "confidence": "A"},
    {"name": "Boruvky", "name_cs": "Boruvky", "carbs_per_100g": 14, "fat_per_100g": 0.3, "protein_per_100g": 0.7, "energy_kcal_per_100g": 57, "fiber_per_100g": 2.4, "category": "Ovoce", "confidence": "A"},
    {"name": "Hrozny", "name_cs": "Hrozny", "carbs_per_100g": 18, "fat_per_100g": 0.2, "protein_per_100g": 0.7, "energy_kcal_per_100g": 69, "category": "Ovoce", "confidence": "A"},
    {"name": "Mandarinka", "name_cs": "Mandarinka", "carbs_per_100g": 13, "fat_per_100g": 0.3, "protein_per_100g": 0.8, "energy_kcal_per_100g": 53, "category": "Ovoce", "confidence": "A"},
    {"name": "Kiwi", "name_cs": "Kiwi", "carbs_per_100g": 15, "fat_per_100g": 0.5, "protein_per_100g": 1.1, "energy_kcal_per_100g": 61, "fiber_per_100g": 3, "category": "Ovoce", "confidence": "A"},

    # Mlecne vyrobky
    {"name": "Mleko polotuche 1.5%", "name_cs": "Mleko polotuche 1.5%", "carbs_per_100g": 5, "fat_per_100g": 1.5, "protein_per_100g": 3.4, "energy_kcal_per_100g": 47, "category": "Mlecne", "confidence": "A"},
    {"name": "Mleko plnotuche 3.5%", "name_cs": "Mleko plnotuche 3.5%", "carbs_per_100g": 4.7, "fat_per_100g": 3.5, "protein_per_100g": 3.3, "energy_kcal_per_100g": 64, "category": "Mlecne", "confidence": "A"},
    {"name": "Jogurt bily", "name_cs": "Jogurt bily", "carbs_per_100g": 4.5, "fat_per_100g": 3.5, "protein_per_100g": 3.3, "energy_kcal_per_100g": 63, "serving_size_g": 150, "serving_description": "1 kelimek (150g)", "category": "Mlecne", "confidence": "A"},
    {"name": "Jogurt ovocny", "name_cs": "Jogurt ovocny", "carbs_per_100g": 14, "fat_per_100g": 2.5, "protein_per_100g": 3, "energy_kcal_per_100g": 92, "serving_size_g": 150, "category": "Mlecne", "confidence": "B"},
    {"name": "Tvaroh polotucny", "name_cs": "Tvaroh polotucny", "carbs_per_100g": 3, "fat_per_100g": 4, "protein_per_100g": 12, "energy_kcal_per_100g": 98, "serving_size_g": 250, "category": "Mlecne", "confidence": "A"},
    {"name": "Syr Eidam 30%", "name_cs": "Syr Eidam 30%", "carbs_per_100g": 0.5, "fat_per_100g": 18, "protein_per_100g": 27, "energy_kcal_per_100g": 274, "category": "Mlecne", "confidence": "B"},
    {"name": "Syr Gouda", "name_cs": "Syr Gouda", "carbs_per_100g": 2, "fat_per_100g": 27, "protein_per_100g": 25, "energy_kcal_per_100g": 356, "category": "Mlecne", "confidence": "A"},

    # Maso a proteiny
    {"name": "Kureci prsa bez kuze", "name_cs": "Kureci prsa bez kuze", "carbs_per_100g": 0, "fat_per_100g": 3.6, "protein_per_100g": 31, "energy_kcal_per_100g": 165, "category": "Maso", "confidence": "A"},
    {"name": "Veprovy rizek", "name_cs": "Veprovy rizek smazeny", "carbs_per_100g": 12, "fat_per_100g": 15, "protein_per_100g": 22, "energy_kcal_per_100g": 275, "category": "Maso", "confidence": "B"},
    {"name": "Hovezi mlete", "name_cs": "Hovezi mlete", "carbs_per_100g": 0, "fat_per_100g": 15, "protein_per_100g": 20, "energy_kcal_per_100g": 217, "category": "Maso", "confidence": "A"},
    {"name": "Losos filety", "name_cs": "Losos filety", "carbs_per_100g": 0, "fat_per_100g": 13, "protein_per_100g": 20, "energy_kcal_per_100g": 208, "category": "Ryby", "confidence": "A"},
    {"name": "Vejce varene", "name_cs": "Vejce varene", "carbs_per_100g": 1.1, "fat_per_100g": 11, "protein_per_100g": 13, "energy_kcal_per_100g": 155, "serving_size_g": 50, "serving_description": "1 vejce (50g)", "category": "Proteiny", "confidence": "A"},
    {"name": "Sunka varena", "name_cs": "Sunka varena", "carbs_per_100g": 1.5, "fat_per_100g": 5, "protein_per_100g": 18, "energy_kcal_per_100g": 126, "category": "Masne vyrobky", "confidence": "B"},

    # Tuky a oleiny
    {"name": "Maslo", "name_cs": "Maslo", "carbs_per_100g": 0.1, "fat_per_100g": 81, "protein_per_100g": 0.9, "energy_kcal_per_100g": 717, "category": "Tuky", "confidence": "A"},
    {"name": "Olivovy olej", "name_cs": "Olivovy olej", "carbs_per_100g": 0, "fat_per_100g": 100, "protein_per_100g": 0, "energy_kcal_per_100g": 884, "category": "Tuky", "confidence": "A"},

    # Lusteniny
    {"name": "Cocka varena", "name_cs": "Cocka varena", "carbs_per_100g": 20, "fat_per_100g": 0.4, "protein_per_100g": 9, "energy_kcal_per_100g": 116, "fiber_per_100g": 8, "category": "Lusteniny", "confidence": "A"},
    {"name": "Fazole bile varene", "name_cs": "Fazole bile varene", "carbs_per_100g": 21, "fat_per_100g": 0.5, "protein_per_100g": 8, "energy_kcal_per_100g": 127, "fiber_per_100g": 7, "category": "Lusteniny", "confidence": "A"},
    {"name": "Cizrna varena", "name_cs": "Cizrna varena", "carbs_per_100g": 27, "fat_per_100g": 2.6, "protein_per_100g": 9, "energy_kcal_per_100g": 164, "fiber_per_100g": 8, "category": "Lusteniny", "confidence": "A"},

    # Sladkosti a snacky
    {"name": "Cokolada mlecna", "name_cs": "Cokolada mlecna", "carbs_per_100g": 56, "fat_per_100g": 30, "protein_per_100g": 8, "energy_kcal_per_100g": 535, "sugar_per_100g": 51, "category": "Sladkosti", "confidence": "A"},
    {"name": "Cokolada horka 70%", "name_cs": "Cokolada horka 70%", "carbs_per_100g": 46, "fat_per_100g": 43, "protein_per_100g": 8, "energy_kcal_per_100g": 598, "sugar_per_100g": 24, "category": "Sladkosti", "confidence": "A"},
    {"name": "Med", "name_cs": "Med", "carbs_per_100g": 82, "fat_per_100g": 0, "protein_per_100g": 0.3, "energy_kcal_per_100g": 304, "sugar_per_100g": 82, "category": "Sladkosti", "confidence": "A"},
    {"name": "Dzem ovocny", "name_cs": "Dzem ovocny", "carbs_per_100g": 60, "fat_per_100g": 0.1, "protein_per_100g": 0.4, "energy_kcal_per_100g": 244, "sugar_per_100g": 49, "category": "Sladkosti", "confidence": "B"},
    {"name": "Chipsy bramborove", "name_cs": "Chipsy bramborove", "carbs_per_100g": 53, "fat_per_100g": 35, "protein_per_100g": 6, "energy_kcal_per_100g": 536, "serving_size_g": 30, "category": "Snacky", "confidence": "A"},
    {"name": "Gumove medvidky", "name_cs": "Gumove medvidky", "carbs_per_100g": 77, "fat_per_100g": 0, "protein_per_100g": 7, "energy_kcal_per_100g": 343, "sugar_per_100g": 46, "serving_size_g": 20, "category": "Sladkosti", "confidence": "B"},

    # Napoje
    {"name": "Dzus pomerancovy", "name_cs": "Dzus pomerancovy", "carbs_per_100g": 11, "fat_per_100g": 0, "protein_per_100g": 0.5, "energy_kcal_per_100g": 45, "sugar_per_100g": 9, "serving_size_g": 250, "serving_description": "1 sklenice (250ml)", "category": "Napoje", "confidence": "A"},
    {"name": "Coca Cola", "name_cs": "Coca Cola", "carbs_per_100g": 11, "fat_per_100g": 0, "protein_per_100g": 0, "energy_kcal_per_100g": 42, "sugar_per_100g": 11, "serving_size_g": 330, "serving_description": "1 plechovka (330ml)", "category": "Napoje", "confidence": "A"},
    {"name": "Pivo svetle 12°", "name_cs": "Pivo svetle 12°", "carbs_per_100g": 3.5, "fat_per_100g": 0, "protein_per_100g": 0.5, "energy_kcal_per_100g": 43, "serving_size_g": 500, "serving_description": "1 pul (500ml)", "category": "Napoje", "confidence": "B"},

    # Hotova jidla - CZ klasiky
    {"name": "Svickova na smetane", "name_cs": "Svickova na smetane", "carbs_per_100g": 8, "fat_per_100g": 6, "protein_per_100g": 10, "energy_kcal_per_100g": 128, "serving_size_g": 350, "serving_description": "1 porce (350g)", "category": "Hotova jidla", "confidence": "B"},
    {"name": "Gulas hovezi", "name_cs": "Gulas hovezi", "carbs_per_100g": 5, "fat_per_100g": 8, "protein_per_100g": 12, "energy_kcal_per_100g": 142, "serving_size_g": 300, "category": "Hotova jidla", "confidence": "B"},
    {"name": "Rizek smazeny (kureci)", "name_cs": "Rizek smazeny kureci", "carbs_per_100g": 12, "fat_per_100g": 12, "protein_per_100g": 20, "energy_kcal_per_100g": 240, "serving_size_g": 150, "category": "Hotova jidla", "confidence": "B"},
    {"name": "Polevka cesnekova", "name_cs": "Polevka cesnekova", "carbs_per_100g": 5, "fat_per_100g": 2, "protein_per_100g": 2, "energy_kcal_per_100g": 45, "serving_size_g": 300, "category": "Polevky", "confidence": "B"},
    {"name": "Pizza Margherita", "name_cs": "Pizza Margherita", "carbs_per_100g": 33, "fat_per_100g": 10, "protein_per_100g": 12, "energy_kcal_per_100g": 271, "serving_size_g": 300, "serving_description": "1 pizza (300g)", "category": "Hotova jidla", "confidence": "B"},
]

# ── Hypo treatment items (per serving) ────────────────────────────
# (GlucoBite Open: polozky restauraci / retezcu vypusteny; jmeno seznamu zustava.)
RESTAURANT_CHAINS: list[dict] = [
    # Hypo treatment — glucose tabs / juice
    {"name": "Glukozove tablety (hypo lecba)", "name_cs": "Glukozove tablety", "carbs_per_100g": 96, "sugar_per_100g": 96, "energy_kcal_per_100g": 384, "serving_size_g": 4, "serving_description": "1 tableta (4g)", "category": "Hypo lecba", "confidence": "A"},
    {"name": "Dzus jablecny (hypo lecba)", "name_cs": "Dzus jablecny", "carbs_per_100g": 11, "sugar_per_100g": 10, "energy_kcal_per_100g": 46, "serving_size_g": 200, "serving_description": "1 krabicka (200ml)", "category": "Hypo lecba", "confidence": "A"},
]


async def run_seed(db: AsyncSession) -> dict:
    """Run seed import. Returns {"seeded": N, "updated": M}."""
    seeded = 0
    updated = 0

    all_items = CZ_BASICS + RESTAURANT_CHAINS
    for item in all_items:
        # Set defaults
        item.setdefault("source", "manual" if not item.get("brand") else "restaurant")
        item.setdefault("confidence", "A" if item.get("source") == "manual" else "D")

        # Check if exists (by name + source)
        result = await db.execute(
            select(PublicFood).where(
                PublicFood.name == item["name"],
                PublicFood.source == item["source"],
            ).limit(1)
        )
        existing = result.scalar()

        if existing:
            # Update
            for key, val in item.items():
                if val is not None and key not in ("source",):
                    setattr(existing, key, val)
            existing.updated_at = datetime.now(timezone.utc)
            updated += 1
        else:
            food = PublicFood(
                name=item["name"],
                name_cs=item.get("name_cs"),
                brand=item.get("brand"),
                carbs_per_100g=item.get("carbs_per_100g"),
                fat_per_100g=item.get("fat_per_100g"),
                protein_per_100g=item.get("protein_per_100g"),
                energy_kcal_per_100g=item.get("energy_kcal_per_100g"),
                fiber_per_100g=item.get("fiber_per_100g"),
                sugar_per_100g=item.get("sugar_per_100g"),
                serving_size_g=item.get("serving_size_g"),
                serving_description=item.get("serving_description"),
                source=item["source"],
                confidence=item.get("confidence", "B"),
                category=item.get("category"),
            )
            db.add(food)
            seeded += 1

    await db.commit()
    logger.info("seed.completed", extra={"seeded": seeded, "updated": updated})
    return {"seeded": seeded, "updated": updated, "total": seeded + updated}
