"""Backfill ``insulin_doses.meal_carbs_snapshot`` na STÁVAJÍCÍ navázané dávky
(Model B point-in-time carbs).

Reálné carbs = **katalogová** hodnota (``meals.carbs_grams``) přepočtená na porci
jídla (viz ``services.dose_enrichment.resolve_meal_carbs`` — TÝŽ resolver jako
forward cesta, žádný skew). ``meal_events.estimated_carbs`` je mrtvý stub (vždy
NULL).

⭐ RS04 (V6-C, 2026-09-26): carbs = katalog × PORCE. Katalog má vlastní
razítka, ale PORCE je na záznamu jídla (``meal_events.portion_value``) a jde
změnit i po dávce. Bez historie jednotlivých polí nejde odlišit pozdější
změnu porce od změny metadat (``onupdate=func.now()`` posune ``updated_at``
při JAKÉKOLI editaci, třeba 2h post-meal monitorem). Konzervativně proto
přeskočíme KAŽDÉ jídlo změněné po dávce (i neznámé razítko) — nižší výtěžnost
je přiznaná neznalost (DK11), ne zpětně vymyšlená historie. Modelově: katalog
30 g/100 g, dávka ve 12:00 u 100 g (= 30 g), ve 13:00 porce opravena na 200 g
⇒ dřív se k dávce z 12:00 zapsalo „60 g platných ve 12:00", teď nic.
Forward cesta (``dose_enrichment.set_dose_meal_link``) snímek plní v čase
navázání — backfill je jen doplněk pro staré dávky.

Píše JEN tam, kde jsou doložené všechny podmínky:
  * carbs určitelné (katalog + kladné hodnoty + shoda jednotek porce),
  * ``catalog.created_at <= dose.timestamp`` a ``catalog.updated_at <= dose.timestamp``,
  * ``meal_event.created_at <= dose.timestamp`` (záznam jídla existoval před dávkou),
  * ``meal_event.updated_at <= dose.timestamp`` (jídlo se po dávce neměnilo).
``meal_carbs_snapshot_at`` se u backfillu nastaví na ``dose.timestamp`` (hodnota
platná v čase dávky; forward cesta dává ``now()``). Idempotentní — bere jen dávky
s NULL snímkem. Forward-only zbytek zůstává NULL.

    python -m scripts.backfill_meal_carbs_snapshot            # DRY-RUN (nic nezapíše)
    python -m scripts.backfill_meal_carbs_snapshot --apply    # ZAPÍŠE

PŘED --apply udělej zálohu DB.
"""
from __future__ import annotations

import argparse
import asyncio
import statistics

from sqlalchemy import select

from database import AsyncSessionLocal

# Zaregistruj VŠECHNY modely do Base.metadata, jinak NoReferencedTableError na FK
# při commit() (models/__init__ je NEÚPLNÝ). Načti každý modul v models/ dynamicky.
import importlib
import pkgutil

import models as _models_pkg  # noqa: F401
for _m in pkgutil.iter_modules(_models_pkg.__path__):
    importlib.import_module(f"models.{_m.name}")

from models.insulin_dose import InsulinDose
from models.meal import Meal
from models.meal_event import MealEvent
from services.dose_enrichment import resolve_meal_carbs


async def _run(apply: bool) -> None:
    async with AsyncSessionLocal() as session:
        # Navázané, ne-smazané, ne-prime dávky BEZ platného snímku carbs.
        doses = (await session.execute(
            select(InsulinDose).where(
                InsulinDose.meal_event_id.isnot(None),
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime.is_(False),
                InsulinDose.meal_carbs_snapshot.is_(None),
            )
        )).scalars().all()

        # Předsbírej jídla + katalog (2 dotazy).
        meal_ids = {d.meal_event_id for d in doses}
        meals = {}
        if meal_ids:
            meals = {m.id: m for m in (await session.execute(
                select(MealEvent).where(MealEvent.id.in_(meal_ids))
            )).scalars().all()}
        cat_ids = {m.meal_id for m in meals.values() if m.meal_id is not None}
        cats = {}
        if cat_ids:
            cats = {c.id: c for c in (await session.execute(
                select(Meal).where(Meal.id.in_(cat_ids))
            )).scalars().all()}

        n_recover = n_late_meal = n_cat_edited = n_not_resolvable = n_no_meal = 0
        n_meal_edited = 0
        recovered = []

        for d in doses:
            me = meals.get(d.meal_event_id)
            if me is None:
                n_no_meal += 1
                continue
            cat = cats.get(me.meal_id) if me.meal_id is not None else None
            carbs = resolve_meal_carbs(me, cat)
            if carbs is None:
                n_not_resolvable += 1
                continue
            # Kauzalita katalogu (razítka katalogu, NE jídla — ta se editací jídla neposouvají).
            cat_clean = (
                cat is not None
                and cat.created_at is not None and cat.created_at <= d.timestamp
                and cat.updated_at is not None and cat.updated_at <= d.timestamp
            )
            if not cat_clean:
                n_cat_edited += 1
                continue
            if me.created_at is None or me.created_at > d.timestamp:
                # Jídlo zalogováno PO dávce (#202 meal→dose). Carbs jsou katalogové,
                # ale záznam jídla postdatuje dávku → NEcháváme na rozhodnutí Codexe.
                n_late_meal += 1
                continue
            if me.updated_at is None or me.updated_at > d.timestamp:
                # RS04: jídlo (a tedy možná PORCE) změněno po dávce / razítko
                # neznámé ⇒ nevíme, jaké carbs platily v čase dávky ⇒ nezapsat.
                n_meal_edited += 1
                continue
            n_recover += 1
            recovered.append(carbs)
            if apply:
                d.meal_carbs_snapshot = float(carbs)
                d.meal_carbs_snapshot_at = d.timestamp  # platné v čase dávky

        total = len(doses)
        mode = "APPLY (zapisuje)" if apply else "DRY-RUN (nic nezapíše)"
        print(f"=== BACKFILL meal_carbs_snapshot ({mode}) ===")
        print(f"  navázané dávky bez snímku:            {total}")
        print(f"  RECOVERABLE (zapíše se):              {n_recover}")
        print(f"  jídlo zalogováno PO dávce (Codex?):   {n_late_meal}  (NEzapisuje se)")
        print(f"  katalog editován po dávce:            {n_cat_edited}")
        print(f"  jídlo změněno po dávce / neznámé:     {n_meal_edited}  (NEzapisuje se, RS04)")
        print(f"  carbs neurčitelné (katalog/jednotky): {n_not_resolvable}")
        print(f"  jídlo nenalezeno:                     {n_no_meal}")
        if recovered:
            print(
                f"  carbs g (recoverable): min={min(recovered):.0f} "
                f"med={statistics.median(recovered):.0f} max={max(recovered):.0f}"
            )
        if apply:
            await session.commit()
            print(f"  >> ZAPSÁNO {n_recover} snímků do DB.")
        else:
            await session.rollback()
            print("  >> DRY-RUN: nic nezapsáno. Zkontroluj výpis, pak spusť s --apply.")


def main() -> None:
    ap = argparse.ArgumentParser(
        description="Backfill meal_carbs_snapshot z katalogu (dry-run default)."
    )
    ap.add_argument("--apply", action="store_true", help="skutečně zapiš (jinak dry-run)")
    asyncio.run(_run(ap.parse_args().apply))


if __name__ == "__main__":
    main()
