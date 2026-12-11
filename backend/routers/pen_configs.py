"""M3-003 Vlna D: serverová ZÁLOHA konfigurace inzulínových per (vč. stavu náplně).

GET    /api/v1/pens/configs            → seznam per current usera (bez smazaných)
PUT    /api/v1/pens/configs            → upsert celé sady (idempotentně dle pen_id)
DELETE /api/v1/pens/configs/{pen_id}   → soft delete (tombstone)

PROČ: mobilní `PenConfig` (název, typ, stav náplně, počítadlo jehly) žije jen ve
`FlutterSecureStorage`, která se NEPŘENÁŠÍ na nový telefon → uživatel nevratně
ztratí „zbývá 120 U, jehla 3. vpich, náplň vyměněna 25. 7.". Tady je záloha.

⚠️ ZDROJ PRAVDY = MOBIL. Mobil odečítá náplň offline (NFC), takže jeho stav je
vždycky „živější". Server proto:
  • na PUT bezvýhradně přepíše svůj řádek tím, co poslal mobil,
  • na GET jen VYDÁ poslední nahlášený stav (mobil ho aplikuje POUZE když má
    lokálně prázdno = nový telefon / reinstalace),
  • NIKDY z těchto sloupců nic klinicky nepočítá (IOB/bolus/TDD je z insulin_doses).

⚠️ PUT NEMAŽE pera, která v těle chybí (jen upsert). Kdyby telefon poslal
zkrácený/prázdný seznam (např. po nedokončené obnově), nesmí to smazat zálohu.
Mazání jde výhradně explicitním DELETE.

⚠️ SUBTYP: `insulin_pen_subtypes` (M236b, klíč user+insulin_NAME) zůstává JEDINÝM
zdrojem pravdy pro serverový IOB. `user_pen_configs.insulin_subtype` (klíč
user+SERIAL) je jen mirror pro obnovu zařízení a tenhle router ho do
`insulin_pen_subtypes` nepropisuje — jinak by push z telefonu mohl přepsat
mapování, které si uživatel nastavil ručně.

Multi-user od začátku: vše přes Depends(get_current_user), žádné hardcoded ID.
"""
from datetime import datetime, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Path, status
from pydantic import BaseModel, Field, field_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.user_pen_config import UserPenConfig
from routers.auth import get_current_user
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/pens", tags=["pens"])

# Bezpečnostní strop na jeden PUT (reálně má uživatel 1–4 pera).
MAX_PENS_PER_REQUEST = 50


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Naive datetime → UTC (asyncpg neumí naive do timestamptz).

    Mobil posílá časy v UTC (`toUtc().toIso8601String()`), tohle je jen pojistka
    pro starší/cizí klienty, aby request neskončil 500.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# --------------------------------------------------------------------------- IO
class PenConfigIn(FiniteFloatModel):
    pen_id: str = Field(..., min_length=1, max_length=100)
    name: str = Field("", max_length=100)
    # ZÁMĚRNĚ volný string (ne Literal): mobil zná i 'mixed' a případné budoucí
    # hodnoty. Kdyby server 422-oval neznámý typ, spadl by CELÝ PUT → ztratila
    # by se záloha STAVU NÁPLNĚ všech per. Server z tohoto sloupce nic nepočítá.
    insulin_type: str = Field("rapid", max_length=20)
    color: str = Field("none", max_length=20)
    insulin_subtype: Optional[str] = Field(None, max_length=50)
    # I11: náplň
    cartridge_full_u: Optional[float] = Field(None, ge=0, le=10000)
    cartridge_remaining_u: Optional[float] = Field(None, ge=0, le=10000)
    low_threshold_u: Optional[float] = Field(None, ge=0, le=10000)
    cartridge_changed_at: Optional[datetime] = None
    tracking_enabled: bool = False
    # I15: jehla
    needle_tracking_enabled: bool = False
    needle_injection_count: int = Field(0, ge=0, le=100000)
    needle_changed_at: Optional[datetime] = None
    needle_max_injections: Optional[int] = Field(None, ge=1, le=1000)
    # B6 (medicinsky audit 2026-10): krok pera v U (0,5 / 1,0) - jen ZALOHA.
    # Server ho pro vypocet ani pro "Na pero" NECTE (krok jde v /suggest).
    # Stary klient pole neposila => sloupec se NEPREPISE (viz upsert).
    dose_step_u: Optional[float] = Field(None, gt=0, le=5)

    @field_validator("insulin_type")
    @classmethod
    def _norm_type(cls, v: str) -> str:
        v = (v or "").strip().lower()
        return v or "rapid"

    @field_validator("insulin_subtype")
    @classmethod
    def _norm_subtype(cls, v: Optional[str]) -> Optional[str]:
        # Záměrně BEZ whitelistu — tohle je mirror pro obnovu displeje, ne vstup
        # do IOB. Odmítnout neznámý subtyp 422 by zablokovalo zálohu STAVU NÁPLNĚ.
        if v is None:
            return None
        v = v.strip().lower()
        return v or None


class PenConfigsPut(BaseModel):
    pens: List[PenConfigIn] = Field(..., max_length=MAX_PENS_PER_REQUEST)


class PenConfigResponse(BaseModel):
    pen_id: str
    name: str
    insulin_type: str
    color: str
    insulin_subtype: Optional[str] = None
    cartridge_full_u: Optional[float] = None
    cartridge_remaining_u: Optional[float] = None
    low_threshold_u: Optional[float] = None
    cartridge_changed_at: Optional[datetime] = None
    tracking_enabled: bool = False
    needle_tracking_enabled: bool = False
    needle_injection_count: int = 0
    needle_changed_at: Optional[datetime] = None
    needle_max_injections: Optional[int] = None
    dose_step_u: Optional[float] = None  # B6: jen zaloha
    updated_at: Optional[datetime] = None


def _to_response(row: UserPenConfig) -> PenConfigResponse:
    return PenConfigResponse(
        pen_id=row.pen_id,
        name=row.name or "",
        insulin_type=row.insulin_type or "rapid",
        color=row.color or "none",
        insulin_subtype=row.insulin_subtype,
        cartridge_full_u=row.cartridge_full_u,
        cartridge_remaining_u=row.cartridge_remaining_u,
        low_threshold_u=row.low_threshold_u,
        cartridge_changed_at=row.cartridge_changed_at,
        tracking_enabled=bool(row.tracking_enabled),
        needle_tracking_enabled=bool(row.needle_tracking_enabled),
        needle_injection_count=int(row.needle_injection_count or 0),
        needle_changed_at=row.needle_changed_at,
        needle_max_injections=row.needle_max_injections,
        dose_step_u=row.dose_step_u,
        updated_at=row.updated_at,
    )


# ------------------------------------------------------------------- endpoints
@router.get(
    "/configs",
    response_model=List[PenConfigResponse],
    summary="M3-003: záloha konfigurace per — seznam (pro obnovu na novém telefonu)",
)
async def list_pen_configs(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[PenConfigResponse]:
    """Vrátí poslední nahlášený stav per current usera (bez soft-smazaných)."""
    result = await db.execute(
        select(UserPenConfig)
        .where(
            UserPenConfig.user_id == current_user.id,
            UserPenConfig.is_deleted.is_(False),
        )
        .order_by(UserPenConfig.pen_id)
    )
    return [_to_response(r) for r in result.scalars().all()]


@router.put(
    "/configs",
    response_model=List[PenConfigResponse],
    summary="M3-003: záloha konfigurace per — upsert sady (idempotentně dle pen_id)",
)
async def upsert_pen_configs(
    body: PenConfigsPut,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[PenConfigResponse]:
    """Upsert per z mobilu. Mobil = zdroj pravdy → přepisujeme svůj řádek.

    Idempotentní: opakovaný PUT se stejným tělem nic nezmění (kromě updated_at).
    Pero, které v těle CHYBÍ, se nemaže (viz docstring modulu).
    """
    if not body.pens:
        return []

    # Jeden dotaz na existující řádky usera (i soft-smazané — push je „vzkřísí",
    # když uživatel pero v appce znovu přidal).
    existing_rows = (
        await db.execute(
            select(UserPenConfig).where(UserPenConfig.user_id == current_user.id)
        )
    ).scalars().all()
    by_pen_id = {r.pen_id: r for r in existing_rows}

    now = datetime.now(timezone.utc)
    touched: list[UserPenConfig] = []
    created = 0

    for p in body.pens:
        row = by_pen_id.get(p.pen_id)
        if row is None:
            row = UserPenConfig(user_id=current_user.id, pen_id=p.pen_id)
            db.add(row)
            by_pen_id[p.pen_id] = row
            created += 1
        row.name = p.name or ""
        row.insulin_type = p.insulin_type
        row.color = p.color or "none"
        row.insulin_subtype = p.insulin_subtype
        row.cartridge_full_u = p.cartridge_full_u
        row.cartridge_remaining_u = p.cartridge_remaining_u
        row.low_threshold_u = p.low_threshold_u
        row.cartridge_changed_at = _as_utc(p.cartridge_changed_at)
        row.tracking_enabled = p.tracking_enabled
        row.needle_tracking_enabled = p.needle_tracking_enabled
        row.needle_injection_count = p.needle_injection_count
        row.needle_changed_at = _as_utc(p.needle_changed_at)
        row.needle_max_injections = p.needle_max_injections
        # B6: stary klient krok neposila => nechat, co tam je.
        if "dose_step_u" in p.model_fields_set:
            row.dose_step_u = p.dose_step_u
        row.is_deleted = False
        row.updated_at = now
        touched.append(row)

    await db.commit()
    for row in touched:
        await db.refresh(row)

    logger.info(
        "pen_config.upserted",
        user_id=current_user.id,
        count=len(touched),
        created=created,
    )
    return [_to_response(r) for r in touched]


@router.delete(
    "/configs/{pen_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="M3-003: záloha konfigurace per — soft delete (tombstone)",
)
async def delete_pen_config(
    pen_id: str = Path(..., min_length=1, max_length=100),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft delete. Cizí/neexistující pen_id = no-op (204) — tenant izolace
    přes user_id v predikátu, žádné prozrazení existence cizího pera."""
    row = (
        await db.execute(
            select(UserPenConfig).where(
                UserPenConfig.user_id == current_user.id,
                UserPenConfig.pen_id == pen_id,
            )
        )
    ).scalar_one_or_none()
    if row is None or row.is_deleted:
        return
    row.is_deleted = True
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    logger.info("pen_config.deleted", user_id=current_user.id, pen_id=pen_id)
