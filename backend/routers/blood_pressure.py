"""M295: Blood pressure CRUD endpoints."""
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import AwareDatetime, BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.blood_pressure import BloodPressureReading
from routers.auth import get_current_user
from utils.logging import get_logger

logger = get_logger(__name__)
router = APIRouter(prefix="/blood-pressure", tags=["blood-pressure"])


class BPCreate(BaseModel):
    timestamp: AwareDatetime
    systolic: int = Field(..., ge=80, le=250)
    diastolic: int = Field(..., ge=40, le=150)
    pulse: Optional[int] = Field(None, ge=30, le=220)
    arm: Optional[str] = Field(None, max_length=10)
    position: Optional[str] = Field(None, max_length=20)
    note: Optional[str] = Field(None, max_length=500)
    idempotency_key: str = Field(..., max_length=36)

    @field_validator("diastolic")
    @classmethod
    def systolic_gt_diastolic(cls, v, info):
        sys = info.data.get("systolic")
        if sys is not None and v >= sys:
            raise ValueError("Diastolicky musi byt nizsi nez systolicky")
        return v


class BPUpdate(BaseModel):
    timestamp: Optional[AwareDatetime] = None
    systolic: Optional[int] = Field(None, ge=80, le=250)
    diastolic: Optional[int] = Field(None, ge=40, le=150)
    pulse: Optional[int] = Field(None, ge=30, le=220)
    note: Optional[str] = Field(None, max_length=500)


class BPRead(BaseModel):
    id: int
    timestamp: str
    systolic: int
    diastolic: int
    pulse: Optional[int]
    arm: Optional[str]
    position: Optional[str]
    note: Optional[str]
    classification: str  # normal/elevated/hypertension1/hypertension2

    model_config = {"from_attributes": True}


def _classify(sys: int, dia: int) -> str:
    if sys >= 140 or dia >= 90:
        return "hypertension2"
    if sys >= 130 or dia >= 80:
        return "hypertension1"
    if sys >= 120:
        return "elevated"
    return "normal"


def _to_read(r: BloodPressureReading) -> BPRead:
    return BPRead(
        id=r.id,
        timestamp=r.timestamp.isoformat(),
        systolic=r.systolic,
        diastolic=r.diastolic,
        pulse=r.pulse,
        arm=r.arm,
        position=r.position,
        note=r.note,
        classification=_classify(r.systolic, r.diastolic),
    )


@router.post("/", response_model=BPRead, status_code=status.HTTP_201_CREATED)
async def create_bp(
    body: BPCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> BPRead:
    # Dedup
    existing = await db.execute(
        select(BloodPressureReading).where(
            BloodPressureReading.user_id == current_user.id,
            BloodPressureReading.idempotency_key == body.idempotency_key,
        )
    )
    # V2-fix (2026-07): idempotentní dedup — vrať EXISTUJÍCÍ řádek (200/201)
    # místo 409, ať mobil může řádek označit jako synced. Zrcadlí
    # routers/health_readings.py::_create. Dřív 409 nechal mobilní řádek viset
    # v pending (opakovaně selhával na stejném idempotency_key).
    existing_row = existing.scalar()
    if existing_row:
        logger.info("bp.duplicate", id=existing_row.id)
        return _to_read(existing_row)

    reading = BloodPressureReading(
        user_id=current_user.id,
        timestamp=body.timestamp,
        systolic=body.systolic,
        diastolic=body.diastolic,
        pulse=body.pulse,
        arm=body.arm,
        position=body.position,
        note=body.note,
        idempotency_key=body.idempotency_key,
    )
    db.add(reading)
    await db.commit()
    await db.refresh(reading)
    logger.info("bp.created", id=reading.id, sys=body.systolic, dia=body.diastolic)
    return _to_read(reading)


@router.get("/", response_model=list[BPRead])
async def list_bp(
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> list[BPRead]:
    q = select(BloodPressureReading).where(
        BloodPressureReading.user_id == current_user.id,
        BloodPressureReading.is_deleted == False,  # noqa: E712
    )
    if from_date:
        q = q.where(BloodPressureReading.timestamp >= from_date)
    if to_date:
        q = q.where(BloodPressureReading.timestamp <= to_date)
    # M3-003 FIX (2026-07-29): limit 100 → 1000. Pri dennim mereni pokryl
    # limit 100 jen ~3 mesice z rocniho okna → starsi zaznamy se na novy
    # telefon nikdy nedosynchronizovaly. Razeni desc (nejnovejsi) zustava.
    q = q.order_by(BloodPressureReading.timestamp.desc()).limit(1000)
    result = await db.execute(q)
    return [_to_read(r) for r in result.scalars()]


@router.patch("/{bp_id}", response_model=BPRead)
async def update_bp(
    bp_id: int,
    body: BPUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> BPRead:
    result = await db.execute(
        select(BloodPressureReading).where(
            BloodPressureReading.id == bp_id,
            BloodPressureReading.user_id == current_user.id,
        )
    )
    r = result.scalar()
    if not r:
        raise HTTPException(404)
    # HR04 (audit 2026-09-23): create kontroluje pár sys > dia, PATCH dřív
    # přiřadil každou složku zvlášť ⇒ 130/80 + diastolic=135 uložilo 130/135
    # (nesmysl, klasifikace hypertension2). Výsledný pár se ověří PŘED
    # jakoukoli změnou řádku ⇒ 422 a řádek zůstane beze změny.
    new_sys = body.systolic if body.systolic is not None else r.systolic
    new_dia = body.diastolic if body.diastolic is not None else r.diastolic
    if new_dia >= new_sys:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Diastolicky musi byt nizsi nez systolicky",
        )
    if body.systolic is not None:
        r.systolic = body.systolic
    if body.diastolic is not None:
        r.diastolic = body.diastolic
    if body.pulse is not None:
        r.pulse = body.pulse
    if body.timestamp is not None:
        r.timestamp = body.timestamp
    if body.note is not None:
        r.note = body.note
    r.updated_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(r)
    return _to_read(r)


@router.delete("/{bp_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_bp(
    bp_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    result = await db.execute(
        select(BloodPressureReading).where(
            BloodPressureReading.id == bp_id,
            BloodPressureReading.user_id == current_user.id,
        )
    )
    r = result.scalar()
    if not r:
        raise HTTPException(404)
    r.is_deleted = True
    # M3-003 Vlna B: change-time MUSÍ poskočit, jinak tombstone nikdy neprojde
    # v2 change-feedem (řazení dle updated_at) → smazání by se na druhé
    # zařízení nepropsalo. (Model má i onupdate — tohle je explicitní pojistka.)
    r.updated_at = datetime.now(timezone.utc)
    await db.commit()
