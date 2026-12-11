import asyncio
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime, BaseModel, Field, field_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.consent_purpose import ConsentPurpose
from models.insulin_dose import InsulinDose
from routers.auth import get_current_user
from schemas.batch_polozky import VALIDACNI_KODY  # PA-P1 (O48)
from schemas.insulin import (
    InsulinDoseRead,
    InsulinDosesBatchCreate,
    InsulinDosesBatchResponse,
    InsulinTypeLiteral,  # AUDIT-FIX 2026-06 v2
    validate_dose_timestamp,
)
from services.dose_enrichment import (
    odpoj_prostrik,  # C18 / DK3 (V2a-A1)
    znovu_naparovat_po_prostriku,  # ⭐ V2a-2 (b)/(c) (V2b-A2)
)
from services.insulin_service import InsulinService
# ⭐ C04 (V2b-A2, Q4 A 🔁): přestavba historie jídla po každé změně dávky.
from services.meal_protocol_rebuild import prestav_po_zmene_davky
# L-03 (AUDIT-CODEX 2026-07): jednotný invalidační hook pro mutace dávky.
from services.recalc_invalidation import invalidate_after_dose_mutation
from utils.consent_gate import require_consent
from utils.logging import get_logger
from utils.tasks import fire_and_forget

logger = get_logger(__name__)

router = APIRouter(prefix="/insulin", tags=["insulin"])


def _service(db: AsyncSession = Depends(get_db)) -> InsulinService:
    return InsulinService(db)


@router.post(
    "/doses/",
    response_model=InsulinDosesBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Batch create insulin doses",
    description="Accept batch of insulin doses with idempotency. Invalid doses are "
    "rejected one by one in rejected_items (code, permanent) — the valid ones are "
    "stored (PA-P1 / O48).",
    # D-01 consent-gate (care_analytics). NEBLOKUJÍCÍ dokud consent_enforced=False.
    dependencies=[Depends(require_consent(ConsentPurpose.CARE_ANALYTICS.value))],
)
async def create_doses_batch(
    data: InsulinDosesBatchCreate,
    current_user=Depends(get_current_user),
    service: InsulinService = Depends(_service),
) -> InsulinDosesBatchResponse:
    # ⭐ PA-P1 (O48): validace PO POLOŽKÁCH — vadná dávka ⇒ jen ona
    # v rejected_items, platné dávky (vstup IOB) se uloží. Dřív 422 na vše.
    accepted, duplicates, rejected = await service.prijmi_z_mobilu(
        data.doses, current_user.id
    )
    return InsulinDosesBatchResponse(
        accepted_count=accepted,
        duplicate_count=duplicates,
        rejected_items=rejected,
        rejected_invalid_count=sum(
            1 for r in rejected
            if isinstance(r, dict) and r.get("code") in VALIDACNI_KODY
        ),
    )


@router.get(
    "/doses/",
    summary="List insulin doses",
    description="Get insulin doses since timestamp.",
)
async def list_doses(
    since: Optional[datetime] = Query(None, description="ISO8601 timestamp"),
    limit: int = Query(default=500, ge=1, le=1440),
    current_user=Depends(get_current_user),
    service: InsulinService = Depends(_service),
):
    doses = await service.list_since(
        current_user.id, since=since, limit=limit
    )
    return {
        "items": [InsulinDoseRead.model_validate(d) for d in doses],
        "next_cursor": None,
        "server_time": datetime.now(timezone.utc),
    }


# ─── M290b: PATCH + DELETE for individual doses ──────────────


class InsulinDoseUpdate(FiniteFloatModel):
    """M290b: Partial update for an insulin dose."""
    amount: Optional[float] = Field(None, gt=0, le=100)
    timestamp: Optional[AwareDatetime] = None
    insulin_subtype: Optional[str] = Field(None, max_length=50)
    # AUDIT-FIX 2026-06 v2: drive volny str(20) → datovy drift typu
    insulin_type: Optional[InsulinTypeLiteral] = None
    # ⭐ Q2a (V2a-A1, 2026-09-25): oprava prostřiku i přes PATCH. True ⇒ dávka se
    # odpojí od jídla i návrhu a protokoly jídel se přestaví (C18 / DK3).
    is_prime: Optional[bool] = None

    _timestamp_not_in_future = field_validator("timestamp")(validate_dose_timestamp)


@router.patch(
    "/doses/{dose_id}",
    response_model=InsulinDoseRead,
    summary="M290b: Update an insulin dose",
)
async def update_dose(
    dose_id: int,
    body: InsulinDoseUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> InsulinDoseRead:
    # 🪤 V2b-A2: přestavba historie po commitu může při chybě udělat rollback,
    # který „expiruje" ORM objekty session (i current_user) ⇒ id si vzít hned.
    uid = current_user.id
    result = await db.execute(
        select(InsulinDose).where(
            InsulinDose.id == dose_id,
            InsulinDose.user_id == uid,
        )
    )
    dose = result.scalar()
    if dose is None:
        raise HTTPException(status_code=404, detail="Dose not found")

    # L-03: zachyť PŮVODNÍ čas PŘED editací — IOB timeline se přepočítá od
    # min(starý, nový) času, aby se pokrylo i okno, kde dávka působila dřív.
    old_ts = dose.timestamp

    if body.amount is not None:
        dose.amount = body.amount
    if body.timestamp is not None:
        dose.timestamp = body.timestamp
    if body.insulin_subtype is not None:
        dose.insulin_subtype = body.insulin_subtype
    if body.insulin_type is not None:
        dose.insulin_type = body.insulin_type

    # ⭐ C18 / DK3 (V2a-A1): prostřik nevstupuje nikam — odpojit od jídla/návrhu
    # a po commitu přestavět protokoly jídel, v jejichž okně dávka leží.
    prime_changed = body.is_prime is not None and body.is_prime != dose.is_prime
    odznaceno = prime_changed and body.is_prime is False  # ⭐ V2a-2 (c)
    stary_meal_event_id = dose.meal_event_id
    stary_navrh = None
    if body.is_prime is not None:
        dose.is_prime = body.is_prime
    if dose.is_prime and (
        dose.meal_event_id is not None or dose.bolus_suggestion_id is not None
    ):
        stary_navrh = dose.bolus_suggestion_id
        stary_meal_event_id = await odpoj_prostrik(db, dose)
        prime_changed = True

    await db.commit()
    await db.refresh(dose)
    logger.info("insulin.dose_updated", dose_id=dose_id, user_id=uid)
    # ⭐ V2a-2 (b)/(c) (V2b-A2): po (od)značení prostřiku znovu napárovat
    # uvolněné jídlo/návrh, resp. odznačenou dávku (pravidla párování beze
    # změny). Best-effort — oprava je už uložená.
    if prime_changed:
        try:
            if await znovu_naparovat_po_prostriku(
                db, uid,
                uvolnena_jidla=(stary_meal_event_id,) if dose.is_prime else (),
                uvolnene_navrhy=(stary_navrh,),
                odznacene_davky=(dose,) if odznaceno else (),
            ):
                await db.commit()
        except Exception as exc:  # noqa: BLE001
            logger.warning("insulin.prime_relink_failed", dose_id=dose_id,
                           error=str(exc)[:200])
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
        try:
            await db.refresh(dose)
        except Exception:  # noqa: BLE001
            pass
    odpoved = InsulinDoseRead.model_validate(dose)
    # ⭐ C04 (V2b-A2): oprava dávky (množství, čas, typ, prostřik) ⇒ přestavět
    # protokoly jídel zasažených starým i novým časem + starou i novou vazbou.
    # ⛔ Nikdy nevyhodí (oprava je už uložená).
    await prestav_po_zmene_davky(
        db, uid, (old_ts, odpoved.timestamp),
        (stary_meal_event_id, odpoved.meal_event_id), duvod="dose_patch",
    )
    # L-03 (AUDIT-CODEX 2026-07): edit amount/timestamp/subtype/type mění IOB
    # timeline i navazné meal/ISF výpočty. Přepočet best-effort na pozadí —
    # nesmí shodit už commitnutý edit.
    asyncio.create_task(fire_and_forget(
        invalidate_after_dose_mutation(
            uid, old_ts, odpoved.timestamp, recompute_iob=True),
        "dose_update_invalidation",
    ))
    return odpoved


@router.delete(
    "/doses/{dose_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="M290b: Soft-delete an insulin dose",
)
async def delete_dose(
    dose_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    # 🪤 V2b-A2: přestavba historie po commitu může při chybě udělat rollback,
    # který „expiruje" ORM objekty session (i current_user) ⇒ id si vzít hned.
    uid = current_user.id
    result = await db.execute(
        select(InsulinDose).where(
            InsulinDose.id == dose_id,
            InsulinDose.user_id == uid,
        )
    )
    dose = result.scalar()
    if dose is None:
        raise HTTPException(status_code=404, detail="Dose not found")

    old_ts = dose.timestamp  # L-03: čas smazané dávky = začátek dotčeného IOB okna
    stary_meal_event_id = dose.meal_event_id
    dose.is_deleted = True
    await db.commit()
    logger.info("insulin.dose_deleted", dose_id=dose_id, user_id=uid)
    # ⭐ C04 (V2b-A2): smazaná dávka zmizí z historie jídel. ⛔ Nikdy nevyhodí.
    await prestav_po_zmene_davky(
        db, uid, (old_ts,), (stary_meal_event_id,), duvod="dose_delete",
    )
    # L-03 (AUDIT-CODEX 2026-07): soft-delete dávky vypadne z IOB → přepočítej
    # IOB od jejího času do teď + navazná meal/ISF okna. Best-effort.
    asyncio.create_task(fire_and_forget(
        invalidate_after_dose_mutation(
            uid, old_ts, None, recompute_iob=True),
        "dose_delete_invalidation",
    ))


# ── ⭐ B8.2 (medicínský audit 2026-10, M-041): „Byla to pizza dávka?" ──────


class PizzaLabelUpdate(BaseModel):
    """`ano` = pizza (druhá) dávka, `ne` = korekce (⛔ do pizza detekce ani
    velikosti druhé dávky), `null` = vzít odpověď zpět (neoznačeno)."""
    # Povinný klíč (smí být null) — prázdné tělo odpověď potichu nesmaže.
    pizza_label: Optional[Literal["ano", "ne"]]


@router.get(
    "/pizza-dotazy",
    summary="B8.2: otevřené dotazy „Byla to pizza dávka?“",
    description=(
        "Neoznačené rychlé dávky posledních 6 h, které jsou > 30 min po jídle "
        "s první dávkou (a nejsou k jinému jídlu ani prostřik). Mobil je ukáže "
        "jako kartu. Jen informace — nic se samo neuloží."
    ),
)
async def list_pizza_dotazy(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    from services.meal_protocol_service import pizza_dotazy

    return {"items": await pizza_dotazy(db, current_user.id)}


async def _vlastni_davka(db: AsyncSession, dose_id: int, uid: int) -> InsulinDose:
    r = await db.execute(
        select(InsulinDose).where(
            InsulinDose.id == dose_id,
            InsulinDose.user_id == uid,
            InsulinDose.is_deleted == False,  # noqa: E712
        )
    )
    dose = r.scalar_one_or_none()
    if dose is None:
        raise HTTPException(status_code=404, detail="Dose not found")
    return dose


@router.get(
    "/doses/{dose_id}/pizza-label",
    summary="B8.2: odpověď „Byla to pizza dávka?“ u dávky",
)
async def get_pizza_label(
    dose_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    from services.meal_protocol_service import pizza_dotaz_k_davce

    uid = current_user.id
    dose = await _vlastni_davka(db, dose_id, uid)
    return {
        "dose_id": dose_id,
        "pizza_label": dose.pizza_label,
        # Neoznačená dávka, na kterou by se appka ptala (detail dávky může
        # nabídnout volbu i u označené — odpověď jde změnit).
        "dotaz": await pizza_dotaz_k_davce(db, uid, dose),
    }


@router.patch(
    "/doses/{dose_id}/pizza-label",
    summary="B8.2: uložit / změnit odpověď „Byla to pizza dávka?“",
    description=(
        "Uloží odpověď k dávce a přestaví protokoly jídel, v jejichž okně dávka "
        "leží (NOC-OTAZKY B23). `ne` ⇒ dávka se do pizza detekce ani velikosti "
        "druhé dávky nepočítá. Do IOB, TDD ani návrhu první dávky nevstupuje."
    ),
)
async def update_pizza_label(
    dose_id: int,
    body: PizzaLabelUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    # 🪤 V2b-A2: přestavba po commitu může udělat rollback ⇒ id si vzít hned.
    uid = current_user.id
    dose = await _vlastni_davka(db, dose_id, uid)
    stary = dose.pizza_label
    cas_davky = dose.timestamp
    meal_event_id = dose.meal_event_id
    dose.pizza_label = body.pizza_label
    await db.commit()
    logger.info(
        "insulin.pizza_label", dose_id=dose_id, user_id=uid,
        old=stary, new=body.pizza_label,
    )
    if stary != body.pizza_label:
        # ⭐ NOC-OTAZKY B23: změna odpovědi ⇒ přestavět protokol jídla, aby se
        # `pizza_label` dostal do akcí. ⛔ Nikdy nevyhodí (odpověď je uložená).
        await prestav_po_zmene_davky(
            db, uid, (cas_davky,), (meal_event_id,), duvod="pizza_label",
        )
    return {"dose_id": dose_id, "pizza_label": body.pizza_label}


# ── Sprint 13: Manual dose ↔ meal_event relink ────────────────────

class DoseLinkUpdate(BaseModel):
    """Payload for PATCH /doses/{id}/link — pass meal_event_id=null to
    unpair (the dose becomes a "free" correction)."""
    meal_event_id: Optional[int] = None


@router.patch(
    "/doses/{dose_id}/link",
    summary="Sprint 13: ru\u010Dn\u011B p\u0159ep\u00E1rovat / odp\u00E1rovat d\u00E1vku",
    description=(
        "Set or clear insulin_doses.meal_event_id for a single dose. "
        "Passing meal_event_id=null unpairs the dose so the matched/free "
        "IOB split treats it as free (correction). Requires the dose AND "
        "the target meal_event to belong to the current user."
    ),
)
async def update_dose_link(
    dose_id: int,
    body: DoseLinkUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    # 🪤 V2b-A2: přestavba historie po commitu může při chybě udělat rollback,
    # který „expiruje" ORM objekty session (i current_user) ⇒ id si vzít hned.
    uid = current_user.id
    dose_r = await db.execute(
        select(InsulinDose).where(
            InsulinDose.id == dose_id,
            InsulinDose.user_id == uid,
            InsulinDose.is_deleted == False,  # noqa: E712
        )
    )
    dose = dose_r.scalar_one_or_none()
    if dose is None:
        raise HTTPException(status_code=404, detail="Dose not found")

    new_meal_event_id = body.meal_event_id

    # Ownership check — a user can only link their own meal_events.
    meal_event_obj = None
    if new_meal_event_id is not None:
        from models.meal_event import MealEvent

        me_r = await db.execute(
            select(MealEvent).where(
                MealEvent.id == new_meal_event_id,
                MealEvent.user_id == uid,
                MealEvent.deleted_at.is_(None),
            )
        )
        meal_event_obj = me_r.scalar_one_or_none()
        if meal_event_obj is None:
            raise HTTPException(
                status_code=404, detail="meal_event_not_found"
            )

    old_meal_event_id = dose.meal_event_id
    cas_davky = dose.timestamp
    # Model B M0: nastav FK + point-in-time carbs snapshot naráz (jediné místo linku).
    from services.dose_enrichment import set_dose_meal_link
    await set_dose_meal_link(db, dose, meal_event_obj)
    await db.commit()
    logger.info(
        "insulin.dose_manual_relink",
        dose_id=dose_id,
        user_id=uid,
        old_meal_event_id=old_meal_event_id,
        new_meal_event_id=new_meal_event_id,
    )
    # L-03 (AUDIT-CODEX 2026-07): přepárování mění, které jídlo má/nemá bolus →
    # meal AUC bolus_timing, missed-bolus (staré jídlo může nově chybět bolus,
    # nové ho získá) a ISF izolaci (navázaná dávka není izolovaná korekce).
    # IOB SOUČET se linkem nemění (IOBTimeline ukládá total, ne matched/free
    # split) → recompute_iob=False. Jen když se link reálně změnil (best-effort).
    if old_meal_event_id != new_meal_event_id:
        asyncio.create_task(fire_and_forget(
            invalidate_after_dose_mutation(
                uid, cas_davky, None, recompute_iob=False),
            "dose_link_invalidation",
        ))
        # ⭐ C04 (V2b-A2, Q4 A 🔁): ruční přiřazení mění historii obou jídel ⇒
        # přestavět staré i nové. ⛔ Nikdy nevyhodí (vazba je už uložená).
        await prestav_po_zmene_davky(
            db, uid, (cas_davky,),
            (old_meal_event_id, new_meal_event_id), duvod="dose_link",
        )
    return {
        "dose_id": dose_id,
        "meal_event_id": new_meal_event_id,
        "status": "unlinked" if new_meal_event_id is None else "linked",
    }
