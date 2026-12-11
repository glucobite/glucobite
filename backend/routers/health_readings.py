"""Historical HbA1c + weight CRUD endpoints.

Mirrors routers/blood_pressure.py (POST dedup on idempotency_key, GET range,
PATCH, soft DELETE), with two differences dictated by the shared contract:

1. POST dedup is IDEMPOTENT: if (user_id, idempotency_key) already exists we
   RETURN the existing row (200) instead of raising 409.
2. On a successful insert we also refresh the user_profiles "latest cache"
   (lab_hba1c/lab_hba1c_date for HbA1c, weight_kg for weight) IF the new
   reading is the newest (max measured_at among that user's non-deleted rows).
   HR02 (26. 9. 2026): po smazání POSLEDNÍHO záznamu se kopie v profilu
   vymaže — jen když se shoduje se smazaným záznamem (HbA1c hodnota + datum,
   váha hodnota); ručně zadaná jiná hodnota zůstane.

Two routers are exported:
- hba1c_router  -> prefix "/hba1c",  tags ["hba1c"]
- weight_router -> prefix "/weight", tags ["weight"]
"""
import math
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from pydantic import AwareDatetime, BaseModel, Field

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.health_readings import Hba1cReading, WeightReading
from models.user_profile import UserProfile
from routers.auth import get_current_user
from utils.logging import get_logger

# 🔴 AUD-07/2 (14. 9. 2026): souhlas se ZPRACOVANIM dat z tohoto zdroje.
#
# ⚠️ NEBLOKUJE, dokud `CONSENT_ENFORCED=False` (utils/consent_gate.py:49) —
# tohle je PRIPRAVA, ⛔ ne zapnuti. Zamek se zapina jednim registrem, az bude
# vynuceni hotove VSUDE.
#
# ⛔ ZAMERNE NENI na:
#   * `disconnect` / `DELETE` — *cestu VEN nikdy nezamykej.* Kdo odvolal
#     souhlas, se musi umet odpojit; jinak ho odvolani uvezni.
#   * `status` / `GET` cteni — clovek musi videt, v jakem stavu je, aby se
#     mohl rozhodnout.
#   * cokoli na ALARMOVE ceste glykemie — viz
#     `tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py`.
_CONSENT_GATE = Depends(require_consent(ConsentPurpose.CARE_ANALYTICS.value))


logger = get_logger(__name__)

hba1c_router = APIRouter(prefix="/hba1c", tags=["hba1c"])
weight_router = APIRouter(prefix="/weight", tags=["weight"])


# --------------------------------------------------------------------- schemas
#
# ⛔ ROZSAHY MUSÍ ZRCADLIT DB CONSTRAINTY (2026-09-03, K2 brána)
# -------------------------------------------------------------
# `hba1c_readings` má `ck_hba1c_value_range` (3–20) a `weight_readings`
# `ck_weight_value_range` (20–300) — viz migrace 0036 a `models/health_readings`.
# Do teď je NIC nekontrolovalo na vstupu: `value: float` prošlo Pydanticem,
# INSERT porušil check constraint, `IntegrityError` nikdo nechytal a klient
# dostal **HTTP 500** (`unhandled_exception`) místo čitelné validační chyby.
# Našla to K2 brána, když poslala HbA1c v mmol/mol (51) místo v procentech.
#
# ⛔ 500 z uživatelského vstupu je vždycky chyba: mobil na 5xx řádek zařadí do
# fronty a zkouší ho posílat pořád dokola, kdežto 422 umí označit jako trvale
# odmítnutý a ukázat uživateli, co je špatně.
#
# Sjednoceno s `routers/blood_pressure.py`, kde meze v `Field(ge=…, le=…)` jsou
# odjakživa (a proto tenhle router bránou prošel). ⚠️ Když se změní constraint
# v DB, MUSÍ se změnit i tady — jinak se závada vrátí.
#
# Meze nic legitimního neodmítají: dřív takový požadavek stejně skončil chybou,
# jen nečitelnou. Mobil navíc HbA1c validuje 3–20 % už na klientovi
# (`profile_page.dart`, `hba1c_table.dart`).
HBA1C_MIN, HBA1C_MAX = 3.0, 20.0        # % (DCCT) — ck_hba1c_value_range
WEIGHT_MIN, WEIGHT_MAX = 20.0, 300.0    # kg      — ck_weight_value_range


class ReadingCreate(FiniteFloatModel):
    measured_at: AwareDatetime
    value: float
    note: Optional[str] = Field(None, max_length=500)
    idempotency_key: str = Field(..., max_length=36)


class ReadingUpdate(FiniteFloatModel):
    measured_at: Optional[AwareDatetime] = None
    value: Optional[float] = None
    note: Optional[str] = Field(None, max_length=500)


class Hba1cCreate(ReadingCreate):
    value: float = Field(..., ge=HBA1C_MIN, le=HBA1C_MAX)


class Hba1cUpdate(ReadingUpdate):
    value: Optional[float] = Field(None, ge=HBA1C_MIN, le=HBA1C_MAX)


class WeightCreate(ReadingCreate):
    value: float = Field(..., ge=WEIGHT_MIN, le=WEIGHT_MAX)


class WeightUpdate(ReadingUpdate):
    value: Optional[float] = Field(None, ge=WEIGHT_MIN, le=WEIGHT_MAX)


class ReadingRead(BaseModel):
    id: int
    measured_at: str
    value: float
    note: Optional[str]

    model_config = {"from_attributes": True}


def _to_read(r) -> ReadingRead:
    return ReadingRead(
        id=r.id,
        measured_at=r.measured_at.isoformat(),
        value=r.value,
        note=r.note,
    )


def _profile_copy_matches(profile: UserProfile, deleted, kind: str) -> bool:
    """HR02 (V3-E, 26. 9. 2026): je hodnota v profilu KOPIÍ smazaného záznamu?

    Rozhodnutí majitele (ROZHODNUTI-FINAL.md sekce 5, HR02 — „nic nezmizí
    potichu"): kopii v profilu smazat JEN při shodě se smazaným záznamem —
    HbA1c: hodnota + datum, váha: hodnota. Ručně zadaná JINÁ hodnota zůstane.
    Bez migrace (žádný sloupec „původ").

    🪤 Datum a časová zóna: při zápisu se ``lab_hba1c_date`` bere z
    ``measured_at`` s offsetem KLIENTA (00:30 +02:00 ⇒ 10. 6.), při mazání ale
    čas přijde z DB v UTC (9. 6. 22:30Z) a původní offset už neznáme. Proto se
    za shodu bere kterékoli kalendářní datum, které ten okamžik má v některé
    reálné časové zóně (UTC−12 … UTC+14) — spolu s přesnou shodou hodnoty.
    """
    if kind == "hba1c":
        if profile.lab_hba1c is None or not math.isclose(
            profile.lab_hba1c, deleted.value, abs_tol=1e-6
        ):
            return False
        if profile.lab_hba1c_date is None:
            return False
        m = deleted.measured_at
        if m.tzinfo is None:  # pojistka; sloupec je timestamptz
            m = m.replace(tzinfo=timezone.utc)
        m = m.astimezone(timezone.utc)
        earliest = (m - timedelta(hours=12)).date()
        latest = (m + timedelta(hours=14)).date()
        return earliest <= profile.lab_hba1c_date <= latest
    return profile.weight_kg is not None and math.isclose(
        profile.weight_kg, deleted.value, abs_tol=1e-6
    )


async def _refresh_profile_cache(
    db: AsyncSession, model, user_id: int, kind: str, deleted=None
) -> None:
    """Sync the user_profiles latest cache to the NEWEST non-deleted reading.

    kind == "hba1c" -> lab_hba1c + lab_hba1c_date
    kind == "weight" -> weight_kg

    ``deleted`` = právě smazaný záznam (jen z ``_delete``). Když po smazání
    nezbyl žádný záznam, kopie v profilu se vymaže — ale JEN při shodě se
    smazaným záznamem (HR02, viz ``_profile_copy_matches``).
    """
    newest = (
        await db.execute(
            select(model)
            .where(model.user_id == user_id, model.is_deleted == False)  # noqa: E712
            .order_by(model.measured_at.desc())
            .limit(1)
        )
    ).scalar()
    if newest is None:
        # HR02: DŘÍV tady bylo jen `return` ⇒ smazané poslední HbA1c/váha
        # dál „strašily" v profilu i v reportu pro lékaře.
        if deleted is None:
            return
        profile = (
            await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
        ).scalar_one_or_none()
        if profile is None or not _profile_copy_matches(profile, deleted, kind):
            return  # ručně zadaná jiná hodnota zůstane
        if kind == "hba1c":
            profile.lab_hba1c = None
            profile.lab_hba1c_date = None
        else:
            profile.weight_kg = None
        profile.updated_at = datetime.now(timezone.utc)
        logger.info(f"{kind}.profile_copy_cleared", user_id=user_id)
        return

    profile = (
        await db.execute(select(UserProfile).where(UserProfile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        profile = UserProfile(user_id=user_id)
        db.add(profile)

    if kind == "hba1c":
        profile.lab_hba1c = newest.value
        profile.lab_hba1c_date = newest.measured_at.date()
    else:
        profile.weight_kg = newest.value
    profile.updated_at = datetime.now(timezone.utc)


# -------------------------------------------------------------- generic handlers
async def _create(model, kind: str, body: ReadingCreate, db: AsyncSession, user_id: int) -> ReadingRead:
    # Idempotent dedup: return the existing row instead of 409.
    existing = (
        await db.execute(
            select(model).where(
                model.user_id == user_id,
                model.idempotency_key == body.idempotency_key,
            )
        )
    ).scalar()
    if existing:
        return _to_read(existing)

    reading = model(
        user_id=user_id,
        measured_at=body.measured_at,
        value=body.value,
        note=body.note,
        idempotency_key=body.idempotency_key,
    )
    db.add(reading)
    await db.flush()  # assign id + make row visible for the "newest" query below
    await _refresh_profile_cache(db, model, user_id, kind)
    await db.commit()
    await db.refresh(reading)
    logger.info(f"{kind}.created", id=reading.id, value=body.value)
    return _to_read(reading)


async def _list(
    model, from_date, to_date, db: AsyncSession, user_id: int,
    limit: int = 1000,
) -> list[ReadingRead]:
    """M3-003 FIX (2026-07-29): DRIV `order_by(asc()).limit(100)` = pri >100
    zaznamech v okne dostal mobil 100 NEJSTARSICH a nove hodnoty NIKDY
    (denni vazeni = ~365/rok → HbA1c/vaha se na novy telefon nedosynchronizovaly).
    Nyni: vyber NEJNOVEJSICH `limit` (desc) a vrat je vzestupne (zachova
    puvodni kontrakt pro konzumenty, kteri cekali ASC). Default limit zvysen
    100 → 1000 (dost na roky mereni), volitelne parametrem."""
    q = select(model).where(
        model.user_id == user_id,
        model.is_deleted == False,  # noqa: E712
    )
    if from_date:
        q = q.where(model.measured_at >= from_date)
    if to_date:
        q = q.where(model.measured_at <= to_date)
    q = q.order_by(model.measured_at.desc()).limit(limit)
    result = await db.execute(q)
    rows = list(result.scalars())
    rows.reverse()  # zpet na ASC (puvodni kontrakt)
    return [_to_read(r) for r in rows]


async def _update(model, kind: str, reading_id: int, body: ReadingUpdate, db: AsyncSession, user_id: int) -> ReadingRead:
    r = (
        await db.execute(
            select(model).where(model.id == reading_id, model.user_id == user_id)
        )
    ).scalar()
    if not r:
        raise HTTPException(404)
    if body.value is not None:
        r.value = body.value
    if body.measured_at is not None:
        r.measured_at = body.measured_at
    if body.note is not None:
        r.note = body.note
    r.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await _refresh_profile_cache(db, model, user_id, kind)
    await db.commit()
    await db.refresh(r)
    return _to_read(r)


async def _delete(model, kind: str, reading_id: int, db: AsyncSession, user_id: int) -> None:
    r = (
        await db.execute(
            select(model).where(model.id == reading_id, model.user_id == user_id)
        )
    ).scalar()
    if not r:
        raise HTTPException(404)
    # HR02: opakovaný DELETE už smazaného záznamu (retry z fronty mobilu) nesmí
    # vymazat hodnotu, kterou uživatel mezitím zadal do profilu ručně.
    was_deleted = bool(r.is_deleted)
    r.is_deleted = True
    # M3-003 Vlna B: explicitní bump change-time — tombstone se musí objevit ve
    # v2 change-feedu (řazení dle updated_at), jinak se smazání nepropíše na
    # druhé zařízení. (Model má i onupdate; tohle je pojistka.)
    r.updated_at = datetime.now(timezone.utc)
    await db.flush()
    await _refresh_profile_cache(
        db, model, user_id, kind, deleted=None if was_deleted else r
    )
    await db.commit()


# -------------------------------------------------------------------- HbA1c API
@hba1c_router.post("/", response_model=ReadingRead, status_code=status.HTTP_201_CREATED, dependencies=[_CONSENT_GATE])
async def create_hba1c(
    body: Hba1cCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> ReadingRead:
    return await _create(Hba1cReading, "hba1c", body, db, current_user.id)


@hba1c_router.get("/", response_model=list[ReadingRead])
async def list_hba1c(
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> list[ReadingRead]:
    return await _list(Hba1cReading, from_date, to_date, db, current_user.id)


@hba1c_router.patch("/{reading_id}", response_model=ReadingRead, dependencies=[_CONSENT_GATE])
async def update_hba1c(
    reading_id: int,
    body: Hba1cUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> ReadingRead:
    return await _update(Hba1cReading, "hba1c", reading_id, body, db, current_user.id)


@hba1c_router.delete("/{reading_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_hba1c(
    reading_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    await _delete(Hba1cReading, "hba1c", reading_id, db, current_user.id)


# ------------------------------------------------------------------- Weight API
@weight_router.post("/", response_model=ReadingRead, status_code=status.HTTP_201_CREATED, dependencies=[_CONSENT_GATE])
async def create_weight(
    body: WeightCreate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> ReadingRead:
    return await _create(WeightReading, "weight", body, db, current_user.id)


@weight_router.get("/", response_model=list[ReadingRead])
async def list_weight(
    from_date: Optional[datetime] = Query(None),
    to_date: Optional[datetime] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> list[ReadingRead]:
    return await _list(WeightReading, from_date, to_date, db, current_user.id)


@weight_router.patch("/{reading_id}", response_model=ReadingRead, dependencies=[_CONSENT_GATE])
async def update_weight(
    reading_id: int,
    body: WeightUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> ReadingRead:
    return await _update(WeightReading, "weight", reading_id, body, db, current_user.id)


@weight_router.delete("/{reading_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_weight(
    reading_id: int,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    await _delete(WeightReading, "weight", reading_id, db, current_user.id)
