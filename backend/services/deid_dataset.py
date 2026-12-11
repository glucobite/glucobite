"""K7 — De-identifikovaný dataset pro trénink modelů (read-only KOSTRA).

JEDINÝ vstup do trénovacích / validačních / testovacích dat. Bere VÝHRADNĚ účty
s aktivním ``model_training`` granted (přes ``consent_data_gate.eligible_training_
user_ids`` — odmítající / odvolavší se NIKDY neobjeví). Emituje pseudonymní
``subject_id`` (HMAC nad user_id, salt = server secret) — ŽÁDNÉ přímé identifikátory
(user_id, e-mail, jméno, sériová čísla, volný text). Read-only (jen SELECT), mimo
klinickou cestu. Audit ``dataset.extracted`` (jen počty, bez PII).

Struktura subjektu krmí VŠECHNY tři modely (Claude doplněk #1):
  - ``cgm``     → Model A (čisté CGM řady) + Model C (derivace L2),
  - ``insulin`` → Model B (dávka+časy+carbs) + Model C,
  - ``meals``   → Model B/C (carbs+časy),
  - ``rescue``  → léčba hypoglykémie v GRAMECH + typ sacharidu (migrace 0071).

PROČ TAM PATŘÍ RESCUE (2026-08-05)
----------------------------------
Bez něj model vidí hypoglykémii, ale ne to, co ji ukončilo — vzestup po hypo
vypadá jako spontánní, i když ho způsobilo 15 g glukózy. To zkresluje úplně
všechno, co se od dat pod hypoglykemickou epizodou dá naučit.

Klíčové je, že se posílají GRAMY a TYP SACHARIDU, ne pseudojednotka: „2 kusy"
může být 2 g (bonbon) i 10 g (kostky), a glukóza vs. sacharóza se liší
RYCHLOSTÍ NÁSTUPU (disacharid musí tělo nejdřív rozštěpit). Bez obojího by
řádek nešel použít k ničemu kvantitativnímu.

⚠️ ``src`` (``carbs_source``) je součást kontraktu, ne metadata navíc. Říká,
jestli gramáž uživatel POTVRDIL (``declared``), jestli je z neověřeného
předvyplněného návrhu (``catalog``), nebo jestli je jen dopočtená ze staré
pseudojednotky (``estimated``, historie před migrací 0071). Trénink si podle
toho MUSÍ filtrovat — dopočtená gramáž nemá přesnost měřené.

KOSTRA: NENÍ live endpoint (extrakce jen skriptem ``scripts/export_deid_dataset``,
aby nešla omylem vystavit). Ostrý sběr = až ``consent_enforced=True`` + reálné
právní texty. Vylučuje: dávky ``is_prime`` (průtok pera) / ``is_deleted`` /
``source='mock'``; CGM ``is_deleted`` / ``is_calibration`` / ``source='mock'``;
meal ``deleted_at`` (soft-delete se u jídel liší!).
"""
from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal import Meal
from models.meal_event import MealEvent
from models.rescue_event import RescueEvent
from services.audit_service import AuditService
from services.consent_data_gate import eligible_training_user_ids
from services.dose_enrichment import resolve_meal_carbs
from services.training_suppression import active_suppressed_subject_ids
# Pseudonymizace vydělena do utils (lehký modul bez ML závislostí); re-export zde
# kvůli zpětné kompatibilitě (volající i testy importují ze services.deid_dataset).
from utils.pseudonym import pseudonymous_subject_id  # noqa: F401

DATASET_ID = "glucobite-personal"


async def _cgm_rows(db: AsyncSession, uid: int) -> list[dict]:
    rows = (
        await db.execute(
            select(
                GlucoseReading.timestamp,
                GlucoseReading.value,
                GlucoseReading.source,
                # CGM GUARD 2026-08: příznak kvality z ingestu (NULL = čistá).
                GlucoseReading.quality_flag,
            )
            .where(
                GlucoseReading.user_id == uid,
                GlucoseReading.is_deleted.is_(False),
                GlucoseReading.is_calibration.is_(False),
                GlucoseReading.source != "mock",
            )
            .order_by(GlucoseReading.timestamp)
        )
    ).all()
    # ⚠️ Podezřelé hodnoty se ZÁMĚRNĚ NEVYHAZUJÍ — model se má učit i na
    # špinavých úsecích a hlavně VĚDĚT, které to jsou. Pole "q" je NULL u čisté
    # hodnoty, jinak `services.cgm_ingest_guard.ALL_FLAGS`. Trénink si filtruje
    # sám (typicky `q is None or q == 'trend_unreliable'`).
    return [
        {"t": t.isoformat(), "v": v, "src": s, "q": q} for t, v, s, q in rows
    ]


async def _insulin_rows(db: AsyncSession, uid: int) -> list[dict]:
    rows = (
        await db.execute(
            select(
                InsulinDose.timestamp,
                InsulinDose.amount,
                InsulinDose.insulin_type,
                InsulinDose.meal_carbs_snapshot,
            )
            .where(
                InsulinDose.user_id == uid,
                InsulinDose.is_deleted.is_(False),
                InsulinDose.is_prime.is_(False),  # průtok pera VEN (není terapie)
                InsulinDose.source != "mock",
            )
            .order_by(InsulinDose.timestamp)
        )
    ).all()
    return [
        {"t": t.isoformat(), "amount": a, "type": ty, "carbs": c}
        for t, a, ty, c in rows
    ]


async def _meal_rows(db: AsyncSession, uid: int) -> list[dict]:
    catalog = {
        m.id: m
        for m in (
            await db.execute(select(Meal).where(Meal.user_id == uid))
        ).scalars().all()
    }
    events = (
        await db.execute(
            select(MealEvent)
            .where(MealEvent.user_id == uid, MealEvent.deleted_at.is_(None))
            .order_by(MealEvent.timestamp)
        )
    ).scalars().all()
    out: list[dict] = []
    for ev in events:
        cat = catalog.get(ev.meal_id) if ev.meal_id else None
        carbs = resolve_meal_carbs(ev, cat) if cat is not None else None
        out.append(
            {
                "t": ev.timestamp.isoformat(),
                "portion": ev.portion_value,
                "unit": ev.portion_unit,
                "carbs": carbs,
            }
        )
    return out


async def _rescue_rows(db: AsyncSession, uid: int) -> list[dict]:
    """Léčba hypoglykémie — GRAMY + typ sacharidu + původ gramáže.

    ⚠️ ``note`` se ZÁMĚRNĚ neposílá: je to volný text, tedy potenciální přímý
    identifikátor („u babičky v Brně"). Stejné pravidlo jako všude jinde v
    tomhle modulu.

    ``unit_type`` se taky neposílá — od migrace 0071 je to volný popisek, který
    si uživatel pojmenoval sám (může obsahovat značku i vlastní jméno), a pro
    model nenese nic navíc oproti ``g`` + ``ctype``.
    """
    rows = (
        await db.execute(
            select(
                RescueEvent.timestamp,
                RescueEvent.carbs_grams,
                RescueEvent.carbs_source,
                RescueEvent.carb_type,
                RescueEvent.amount,
            )
            .where(
                RescueEvent.user_id == uid,
                RescueEvent.is_deleted.is_(False),
            )
            .order_by(RescueEvent.timestamp)
        )
    ).all()
    return [
        {
            "t": t.isoformat(),
            # Numeric → Decimal; float() ať je JSON serializovatelný a
            # porovnatelný se zbytkem datasetu.
            "g": float(g) if g is not None else None,
            "src": src,      # 'declared' | 'catalog' | 'estimated' | None
            "ctype": ctype,  # 'glucose' | 'sucrose' | 'mixed' | 'other' | None
            # Počet kusů — jen jako doplněk (napříč položkami NENÍ srovnatelný,
            # počítat se má z `g`).
            "count": float(a) if a is not None else None,
        }
        for t, g, src, ctype, a in rows
    ]


async def build_deid_dataset(db: AsyncSession) -> dict:
    """Sestaví de-id dataset přes VŠECHNY účty s ``model_training`` granted.

    Vrací ``{dataset_id, subjects:[{subject_id, cgm, insulin, meals, rescue,
    metadata}], counts}``. ŽÁDNÉ přímé identifikátory. Přidá audit
    ``dataset.extracted`` (jen počty) — caller commituje (skript ``--apply``).

    ``rescue`` je ADITIVNÍ klíč (2026-08-05). Starší konzumenti datasetu ho
    ignorují; ``counts`` má stejný tvar plus ``rescue_rows``."""
    eligible = sorted(await eligible_training_user_ids(db))
    # 2. brána (obrana do hloubky): tombstone/suppression list. I kdyby se
    # user_consents obnovou vrátil na 'granted', odvolaný subjekt zůstane venku.
    suppressed = await active_suppressed_subject_ids(db)
    subjects: list[dict] = []
    n_cgm = n_ins = n_meal = n_rescue = 0
    for uid in eligible:
        sid = pseudonymous_subject_id(uid)
        if sid in suppressed:
            continue  # odvolaný / vymazaný subjekt — nikdy do aktivního datasetu
        cgm = await _cgm_rows(db, uid)
        insulin = await _insulin_rows(db, uid)
        meals = await _meal_rows(db, uid)
        rescue = await _rescue_rows(db, uid)
        n_cgm += len(cgm)
        n_ins += len(insulin)
        n_meal += len(meals)
        n_rescue += len(rescue)
        subjects.append(
            {
                "subject_id": sid,
                "dataset_id": DATASET_ID,
                "cgm": cgm,
                "insulin": insulin,
                "meals": meals,
                "rescue": rescue,
                "metadata": {
                    "cgm_count": len(cgm),
                    "insulin_count": len(insulin),
                    "meal_count": len(meals),
                    "rescue_count": len(rescue),
                },
            }
        )
    await AuditService(db).log(
        action="dataset.extracted",
        entity_type="dataset",
        new_value={
            "subjects": len(subjects),
            "cgm_rows": n_cgm,
            "insulin_rows": n_ins,
            "meal_rows": n_meal,
            "rescue_rows": n_rescue,
        },
    )
    return {
        "dataset_id": DATASET_ID,
        "subjects": subjects,
        "counts": {
            "subjects": len(subjects),
            "cgm_rows": n_cgm,
            "insulin_rows": n_ins,
            "meal_rows": n_meal,
            "rescue_rows": n_rescue,
        },
    }
