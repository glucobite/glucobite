"""
M236b: Per-pero IOB subtype mapování.
GET    /api/v1/pens/subtypes              → seznam {insulin_name, insulin_subtype}
PUT    /api/v1/pens/subtypes/{name}       → upsert mapování
DELETE /api/v1/pens/subtypes/{name}       → smazat mapování

Nahrazuje globální user_profiles.rapid_insulin_subtype (M236).
Umožňuje mít dvě rapid pera s různými inzulíny a správnými IOB parametry.

Validní subtypes: novorapid, aspart, humalog, lispro, apidra, glulisine, fiasp, lyumjev, other
"""
from datetime import datetime, timezone
from typing import List

from fastapi import APIRouter, Depends, Path, status
from pydantic import BaseModel, field_validator
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.insulin_pen_subtype import InsulinPenSubtype
from routers.auth import get_current_user
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/pens", tags=["pens"])

# M236b: Povolené hodnoty insulin_subtype
VALID_SUBTYPES = frozenset({
    "novorapid", "aspart",     # Aspart (NovoNordisk)
    "humalog",   "lispro",     # Lispro (Eli Lilly)
    "apidra",    "glulisine",  # Glulisine (Sanofi)
    "fiasp",                   # Faster Aspart (NovoNordisk)
    "lyumjev",                 # Ultra-rapid Lispro (Eli Lilly)
    "other",                   # Neznámý rychlý inzulín
})

# Normalizace aliasů na kanonický subtype (pro IOB lookup)
_SUBTYPE_CANONICAL = {
    "aspart":    "novorapid",
    "lispro":    "humalog",
    "glulisine": "apidra",
}


class PenSubtypeResponse(BaseModel):
    insulin_name: str
    insulin_subtype: str


class PenSubtypeRequest(BaseModel):
    insulin_subtype: str

    @field_validator("insulin_subtype")
    @classmethod
    def validate_subtype(cls, v: str) -> str:
        v = v.strip().lower()
        if v not in VALID_SUBTYPES:
            raise ValueError(
                f"insulin_subtype musí být jedna z: {', '.join(sorted(VALID_SUBTYPES))}"
            )
        return v


@router.get(
    "/subtypes",
    response_model=List[PenSubtypeResponse],
    summary="M236b: Seznam per-pero IOB subtype mapování",
)
async def get_pen_subtypes(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Vrátí všechna mapování insulin_name → subtype pro aktuálního uživatele."""
    result = await db.execute(
        select(InsulinPenSubtype)
        .where(InsulinPenSubtype.user_id == current_user.id)
        .order_by(InsulinPenSubtype.insulin_name)
    )
    rows = result.scalars().all()
    return [
        PenSubtypeResponse(insulin_name=r.insulin_name, insulin_subtype=r.insulin_subtype)
        for r in rows
    ]


@router.put(
    "/subtypes/{insulin_name}",
    response_model=PenSubtypeResponse,
    summary="M236b: Upsert per-pero IOB subtype",
)
async def upsert_pen_subtype(
    insulin_name: str = Path(..., max_length=200, description="Název pera z insulin_doses.insulin_name"),
    body: PenSubtypeRequest = ...,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Vytvoří nebo aktualizuje mapování insulin_name → subtype.
    Normalizuje aliasy (aspart→novorapid, lispro→humalog, glulisine→apidra).
    """
    canonical = _SUBTYPE_CANONICAL.get(body.insulin_subtype, body.insulin_subtype)

    existing_result = await db.execute(
        select(InsulinPenSubtype).where(
            InsulinPenSubtype.user_id == current_user.id,
            InsulinPenSubtype.insulin_name == insulin_name,
        )
    )
    row = existing_result.scalar_one_or_none()

    if row is None:
        row = InsulinPenSubtype(
            user_id=current_user.id,
            insulin_name=insulin_name,
            insulin_subtype=canonical,
        )
        db.add(row)
        action = "created"
    else:
        row.insulin_subtype = canonical
        row.updated_at = datetime.now(timezone.utc)
        action = "updated"

    await db.commit()
    await db.refresh(row)

    logger.info(
        "pen_subtype.upserted",
        user_id=current_user.id,
        insulin_name=insulin_name,
        subtype=canonical,
        action=action,
    )
    return PenSubtypeResponse(insulin_name=row.insulin_name, insulin_subtype=row.insulin_subtype)


@router.delete(
    "/subtypes/{insulin_name}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="M236b: Smazat per-pero IOB subtype mapování",
)
async def delete_pen_subtype(
    insulin_name: str = Path(..., max_length=200),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Smaže mapování insulin_name → subtype. IOB poté použije auto-detekci."""
    await db.execute(
        delete(InsulinPenSubtype).where(
            InsulinPenSubtype.user_id == current_user.id,
            InsulinPenSubtype.insulin_name == insulin_name,
        )
    )
    await db.commit()
    logger.info("pen_subtype.deleted", user_id=current_user.id, insulin_name=insulin_name)
