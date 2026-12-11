"""T2-B / T1-34 (2026-09-29): import a export katalogu jídel (JSON, formát v1).

Pravidla formátu a validace jedné položky: ``schemas/meal_catalog.py``.
Tady je jen práce s databází:

* **Import** — po položkách: ``created`` / ``skipped_duplicate`` / ``filled`` /
  ``rejected`` + důvod (DK11: nic nezmizí potichu, každá položka má v odpovědi
  svůj řádek se stejným ``index`` jako v souboru).
* **Duplicity** podle názvu (bez ohledu na velikost písmen a mezery, v rámci
  uživatele, jen AKTIVNÍ jídla) se PŘESKOČÍ. Výslovně vybrané duplicity
  (``fill_empty_indexes``) doplní JEN PRÁZDNÁ pole existující položky, a to jen
  když sedí velikost porce (jinak by hodnoty „na porci" znamenaly něco jiného).
* **Export** — všechna aktivní jídla ve stejném formátu, bez fotek.

⚠️ Sacharidy z importu vstupují do návrhu dávky jako každé jiné katalogové
sacharidy ⇒ v appce je náhled povinný krok (T2-C). Server proto drží stejné
meze jako běžné zakládání (per-user strop ``carbs_max_g``) a navíc přísná
pravidla formátu. Makra (kcal/B/T/V) do dávky ⛔ nevstupují.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from models.meal import Meal
from repositories.meal_repo import MealRepository
from schemas import meal_catalog as rules
from schemas.meal_catalog import (
    MealImportItemResult,
    MealImportResponse,
    MealImportSummary,
)
from services.audit_service import AuditService
from utils.logging import get_logger
from utils.text import normalize_text, sanitize_text

logger = get_logger(__name__)

SOURCE_IMPORT = "import"
#: U5-1 (12. 10. 2026): položky navržené AI asistentem v telefonu (obálka v1
#: beze změny; původ nese query parametr ``source=ai`` importu). Štítek
#: „makroživiny odhadnuté nebo nalezené pomocí AI" zmizí, až člověk položku
#: vědomě potvrdí / upraví (``PUT /meals/{id}`` se ``source='manual'``).
#: ⛔ Do výpočtu dávky ``source`` nevstupuje.
SOURCE_AI = "ai"
#: Povolené hodnoty ``source`` importu (router je vynucuje přes ``Literal``).
IMPORT_SOURCES: tuple[str, ...] = (SOURCE_IMPORT, SOURCE_AI)
KEY_MAX = 100

#: (pole ve formátu, sloupec ``meals``) — co umí „doplnit jen prázdná pole".
FILLABLE: tuple[tuple[str, str], ...] = (
    ("carbs_g", "carbs_grams"),
    ("kcal", "kcal"),
    ("protein_g", "protein_g"),
    ("fat_g", "fat_g"),
    ("fiber_g", "fiber_g"),
    ("portion_grams", "portion_grams"),
)


def key_from_name(name: str, taken: set[str]) -> str:
    """Klíč jídla ze jména — STEJNÉ pravidlo jako mobil (``_mealNameToKey``):
    bez diakritiky, malá písmena, mezery/pomlčky → ``_``, zbytek pryč, min 2
    znaky. Kolize s existujícím klíčem (i smazaného jídla) ⇒ ``_2``, ``_3``…"""
    base = normalize_text(name)
    base = re.sub(r"[\s\-]+", "_", base)
    base = re.sub(r"[^a-z0-9_]", "", base)
    if len(base) < 2:
        base = f"{base}meal"
    base = base[: KEY_MAX - 6]
    key = base
    n = 2
    while key in taken:
        key = f"{base}_{n}"
        n += 1
    return key


def _same_portion(meal: Meal, item: rules.CatalogItem) -> bool:
    unit = (meal.default_portion_unit or "").strip().casefold()
    if unit != item.unit:
        return False
    return abs(float(meal.default_portion_value) - item.portion) <= 1e-6


async def _carbs_max_for(db: AsyncSession, user_id: int) -> float:
    # Lazy import: MealService táhne audit/repo; tady jen jeho per-user strop.
    from services.meal_service import MealService

    return await MealService(db)._carbs_max_for(user_id)


async def import_catalog(
    db: AsyncSession,
    user_id: int,
    raw_items: list,
    *,
    fill_empty_indexes: Iterable[int] = (),
    dry_run: bool = False,
    source: str = SOURCE_IMPORT,
) -> MealImportResponse:
    """Naimportuje zvalidované položky. ``raw_items`` = seznam z obálky
    (``schemas.meal_catalog.validate_envelope``).

    U5-1: ``source`` = původ NOVĚ založených položek (``import`` | ``ai``).
    Doplnění duplicity (``filled``) původ existující položky ⛔ nemění."""
    if source not in IMPORT_SOURCES:
        # Pojistka pro volání mimo router (router vrací 422 sám).
        raise ValueError(f"neznámý původ importu: {source!r}")
    repo = MealRepository(db)
    fill_set = {int(i) for i in fill_empty_indexes}
    existing: dict[str, Meal] = {}
    for m in await repo.list_all_active(user_id):
        existing.setdefault(rules.name_key(m.name), m)
    taken_keys = await repo.list_keys(user_id)
    carbs_max = await _carbs_max_for(db, user_id)

    seen_in_file: dict[str, int] = {}
    results: list[MealImportItemResult] = []

    for idx, raw in enumerate(raw_items):
        item, err = rules.validate_item(raw)
        if err is not None:
            raw_name = raw.get("name") if isinstance(raw, dict) else None
            results.append(MealImportItemResult(
                index=idx,
                name=raw_name[:120] if isinstance(raw_name, str) else None,
                status="rejected",
                reason_code=err.code, reason=err.message, field=err.field,
            ))
            continue
        assert item is not None

        if item.carbs_g is not None and item.carbs_g > carbs_max:
            results.append(MealImportItemResult(
                index=idx, name=item.name, status="rejected",
                reason_code="carbs_over_user_limit",
                reason=(f"Sacharidy ({item.carbs_g:g} g) překračují váš bezpečnostní "
                        f"strop {int(carbs_max)} g na jídlo."),
                field="carbs_g",
            ))
            continue

        nk = rules.name_key(item.name)
        if nk in seen_in_file:
            results.append(MealImportItemResult(
                index=idx, name=item.name, status="skipped_duplicate",
                reason_code="duplicate_in_file",
                reason=f"Stejný název už je v souboru (položka č. {seen_in_file[nk] + 1}).",
            ))
            continue
        seen_in_file[nk] = idx

        dup = existing.get(nk)
        if dup is not None:
            results.append(await _handle_duplicate(
                db, idx, item, dup, fill=idx in fill_set, dry_run=dry_run,
            ))
            continue

        key = key_from_name(item.name, taken_keys)
        taken_keys.add(key)
        if dry_run:
            results.append(MealImportItemResult(index=idx, name=item.name, status="created"))
            continue
        name = sanitize_text(item.name)
        try:
            async with db.begin_nested():
                meal = await repo.create(
                    user_id=user_id,
                    key=key,
                    name=name,
                    name_normalized=normalize_text(name),
                    default_portion_unit=item.unit,
                    default_portion_value=item.portion,
                    carbs_grams=item.carbs_g,
                    kcal=item.kcal,
                    protein_g=item.protein_g,
                    fat_g=item.fat_g,
                    fiber_g=item.fiber_g,
                    portion_grams=item.portion_grams,
                    source=source,
                )
        except Exception as exc:  # noqa: BLE001 — položka se odmítne, zbytek jede dál
            logger.warning("meal_import.item_failed", index=idx, error=str(exc)[:200])
            results.append(MealImportItemResult(
                index=idx, name=item.name, status="rejected",
                reason_code="db_error", reason="Položku se nepodařilo uložit.",
            ))
            continue
        results.append(MealImportItemResult(
            index=idx, name=item.name, status="created", meal_id=meal.id,
        ))

    summary = MealImportSummary(
        total=len(results),
        created=sum(1 for r in results if r.status == "created"),
        filled=sum(1 for r in results if r.status == "filled"),
        skipped_duplicate=sum(1 for r in results if r.status == "skipped_duplicate"),
        rejected=sum(1 for r in results if r.status == "rejected"),
    )
    if not dry_run and (summary.created or summary.filled):
        await AuditService(db).log(
            action="meal.imported",
            user_id=user_id,
            entity_type="meal",
            new_value={**summary.model_dump(), "source": source},
        )
        await db.commit()
    # dry_run: nic se nezapsalo (create/update se přeskočily) ⇒ není co vracet.
    logger.info("meal_import.done", user_id=user_id, dry_run=dry_run, source=source,
                **summary.model_dump())
    return MealImportResponse(dry_run=dry_run, summary=summary, items=results)


async def _handle_duplicate(
    db: AsyncSession,
    idx: int,
    item: rules.CatalogItem,
    meal: Meal,
    *,
    fill: bool,
    dry_run: bool,
) -> MealImportItemResult:
    if not fill:
        return MealImportItemResult(
            index=idx, name=item.name, status="skipped_duplicate", meal_id=meal.id,
            reason_code="duplicate_existing",
            reason=f"V katalogu už je „{meal.name}“ — přeskočeno.",
        )
    if not _same_portion(meal, item):
        return MealImportItemResult(
            index=idx, name=item.name, status="rejected", meal_id=meal.id,
            reason_code="fill_portion_mismatch",
            reason=(f"„{meal.name}“ má v katalogu porci {meal.default_portion_value:g} "
                    f"{meal.default_portion_unit}, soubor {item.portion:g} {item.unit} — "
                    f"hodnoty na porci nejdou doplnit."),
        )
    fields: dict[str, Any] = {}
    for fmt_key, col in FILLABLE:
        new_val = getattr(item, fmt_key)
        if new_val is not None and getattr(meal, col) is None:
            fields[col] = new_val
    if not fields:
        return MealImportItemResult(
            index=idx, name=item.name, status="skipped_duplicate", meal_id=meal.id,
            reason_code="nothing_to_fill",
            reason="Existující položka nemá prázdná pole, která by šla doplnit.",
        )
    filled = [fmt for fmt, col in FILLABLE if col in fields]
    if not dry_run:
        try:
            async with db.begin_nested():
                await MealRepository(db).update(meal, **fields)
        except Exception as exc:  # noqa: BLE001
            logger.warning("meal_import.fill_failed", index=idx, error=str(exc)[:200])
            return MealImportItemResult(
                index=idx, name=item.name, status="rejected", meal_id=meal.id,
                reason_code="db_error", reason="Položku se nepodařilo doplnit.",
            )
    return MealImportItemResult(
        index=idx, name=item.name, status="filled", meal_id=meal.id,
        filled_fields=filled,
    )


def _num_out(v: Optional[float]) -> Optional[float]:
    return None if v is None else float(v)


def build_export(meals: Iterable[Meal], now: Optional[datetime] = None) -> dict:
    """Katalog → formát v1 (bez fotek, bez interních id/klíčů).

    Hodnoty se exportují VĚRNĚ (i jednotka mimo g/ml/ks/porce nebo název delší
    než 120 znaků) — takovou položku by pak import odmítl s důvodem, ⛔ export
    ji ale potichu nezahodí ani nepřepíše (DK11).
    """
    ts = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    items = []
    for m in meals:
        items.append({
            "name": m.name,
            "portion": float(m.default_portion_value),
            "unit": m.default_portion_unit,
            "portion_grams": _num_out(m.portion_grams),
            "carbs_g": _num_out(m.carbs_grams),
            "kcal": _num_out(m.kcal),
            "protein_g": _num_out(m.protein_g),
            "fat_g": _num_out(m.fat_g),
            "fiber_g": _num_out(m.fiber_g),
        })
    return {
        "format": rules.FORMAT_ID,
        "version": rules.FORMAT_VERSION,
        "exported_at": ts.isoformat().replace("+00:00", "Z"),
        "items": items,
    }


# EOF buffer for OneDrive integrity.
# ..............................................
