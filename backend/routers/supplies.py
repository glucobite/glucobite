"""Hlídání zásob (v1): insulin + senzory.

GET    /api/v1/supplies             → seznam zásob current usera + computed status
POST   /api/v1/supplies             → vytvoř zásobu
PATCH  /api/v1/supplies/{id}        → uprav (quantity/label/thresholdy/…)
DELETE /api/v1/supplies/{id}        → smaž
POST   /api/v1/supplies/{id}/consume → sniž quantity o 1 (výměna senzoru / načatí pera)

Multi-user od začátku: vše přes Depends(get_current_user); KAŽDÝ endpoint s {id}
ověří vlastnictví (id + user_id, jinak 404). Žádné hardcoded ID.

Computed status u každé zásoby:
  - sensor  → days_left = quantity * (days_per_item or 14); is_low = quantity <= low_threshold
  - insulin → reserve_iu = quantity * (units_per_item or 300);
              avg_daily = prům. denní spotřeba inzulínu DANÉHO typu (insulin_type):
              'rapid' → jen rychlé dávky, 'long' → jen bazální/dlouhé dávky,
              NULL (starý řádek) → fallback na celkový avg TDD. Zdroj typů:
              utils.insulin_types (is_rapid_type / is_basal_type), is_prime/is_deleted
              vyloučeny, per LOKÁLNÍ den, /počet dnů s daty; days_left = reserve_iu /
              avg_daily (None když daný typ nemá data); is_low = days_left != None and
              <= low_threshold. avg_daily_use = avg_daily (pro UI „spotřeba ~X j/den").
              HR06: quantity <= 0 ⇒ is_low=True vždy (i bez dat o spotřebě).

HR07 (migrace 0092): consume/restock přijímají volitelnou hlavičku
``Idempotency-Key`` (účtenka v ``supply_operation_receipts``) — viz
``SupplyOperationReceipt``.
"""
from datetime import datetime, timedelta, timezone
from typing import Literal, NamedTuple, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, status
from pydantic import BaseModel, Field

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.insulin_dose import InsulinDose
from models.supply_operation_receipt import (  # V4-8: model přesunut do models/
    IDEMPOTENCY_KEY_MAX_LEN,
    SupplyOperationReceipt,
)
from models.user_supplies import UserSupply
from routers.auth import get_current_user
from utils.insulin_types import (
    avg_tdd_from_daily,
    daily_sum_local,
    daily_tdd_local,
    is_basal_type,
    is_rapid_type,
)
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/supplies", tags=["supplies"])

# Kind-specific defaulty (uplatní se při čtení, když je sloupec NULL / nezadán).
DEFAULT_INSULIN_UNITS_PER_ITEM = 300.0  # IU na jedno pero/cartridge
DEFAULT_SENSOR_DAYS = 14                 # dny na jeden senzor (Libre)
DEFAULT_LOW_THRESHOLD_SENSOR = 2.0       # min. POČET senzorů
DEFAULT_LOW_THRESHOLD_INSULIN = 14.0     # min. DNY do dojití
# Okno pro průměrnou denní spotřebu inzulínu — shodné s doktorským reportem /
# bolus kalkulačkou (_TDD_WINDOW_DAYS=14).
_AVG_TDD_WINDOW_DAYS = 14

# ------------------------------------------------------ HR07: účtenky operací
# V4-8 (vlna V5-B): model `SupplyOperationReceipt` žije v
# `models/supply_operation_receipt.py` (import výš; jméno zůstává dostupné
# i odsud kvůli stávajícím testům `from routers.supplies import ...`).


def _normalize_idempotency_key(raw: Optional[str]) -> Optional[str]:
    """Prázdný / příliš dlouhý klíč ⇒ None (fail-open: chová se jako bez klíče)."""
    if raw is None:
        return None
    key = raw.strip()
    if not key or len(key) > IDEMPOTENCY_KEY_MAX_LEN:
        if key:
            logger.warning("supply.idempotency_key_ignored", length=len(key))
        return None
    return key


async def _find_receipt(
    db: AsyncSession, supply_id: int, key: str
) -> Optional[SupplyOperationReceipt]:
    res = await db.execute(
        select(SupplyOperationReceipt).where(
            SupplyOperationReceipt.supply_id == supply_id,
            SupplyOperationReceipt.idempotency_key == key,
        )
    )
    return res.scalar_one_or_none()


def _receipt_conflict() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="idempotency_key_reused_for_different_operation",
    )


async def _apply_supply_operation(
    db: AsyncSession,
    supply_id: int,
    user_id: int,
    *,
    operation: Literal["consume", "restock"],
    amount: float,
    key: Optional[str],
) -> tuple[UserSupply, bool]:
    """Odečet / doplnění pod řádkovým zámkem (AUD7-012) + HR07 idempotence.

    Vrací ``(zásoba, replay)``. ``replay=True`` ⇒ operace s tímto klíčem už
    proběhla dřív a teď se NIC nezměnilo.
    """
    # Zamkni řádek na dobu transakce → atomická změna i při souběhu; souběžný
    # požadavek se stejným klíčem čeká na zámek a pak účtenku už uvidí.
    supply = await _get_owned(db, supply_id, user_id, for_update=True)
    if key is not None:
        receipt = await _find_receipt(db, supply.id, key)
        if receipt is not None:
            if receipt.operation != operation or abs(receipt.amount - amount) > 1e-9:
                raise _receipt_conflict()
            return supply, True

    if operation == "consume":
        supply.quantity = max(0.0, supply.quantity - amount)  # clamp: nikdy < 0
    else:
        supply.quantity = min(10000.0, supply.quantity + amount)  # strop 10000
    supply.updated_at = datetime.now(timezone.utc)
    if key is not None:
        db.add(SupplyOperationReceipt(
            supply_id=supply.id, idempotency_key=key, operation=operation, amount=amount,
        ))
    try:
        await db.commit()
    except IntegrityError:
        # Pojistka (zámek souběh vylučuje): účtenka mezitím vznikla ⇒ nic nezměnit.
        await db.rollback()
        supply = await _get_owned(db, supply_id, user_id)
        receipt = await _find_receipt(db, supply.id, key) if key is not None else None
        if receipt is None:
            raise
        if receipt.operation != operation or abs(receipt.amount - amount) > 1e-9:
            raise _receipt_conflict()
        return supply, True
    await db.refresh(supply)
    return supply, False


# --------------------------------------------------------------------------- IO
class SupplyCreate(FiniteFloatModel):
    kind: Literal["insulin", "sensor"]
    label: Optional[str] = Field(None, max_length=100)
    quantity: float = Field(..., ge=0, le=10000)
    units_per_item: Optional[float] = Field(None, ge=1, le=10000)  # insulin IU/pero
    days_per_item: Optional[int] = Field(None, ge=1, le=90)        # sensor dny/senzor
    # insulin: KRÁTKÝ (rapid) / DLOUHÝ (long). NULL = neurčeno → fallback avg TDD.
    insulin_type: Optional[Literal["rapid", "long"]] = None
    low_threshold: Optional[float] = Field(None, ge=0, le=10000)
    auto_track: Optional[bool] = None


class SupplyUpdate(FiniteFloatModel):
    label: Optional[str] = Field(None, max_length=100)
    quantity: Optional[float] = Field(None, ge=0, le=10000)
    units_per_item: Optional[float] = Field(None, ge=1, le=10000)
    days_per_item: Optional[int] = Field(None, ge=1, le=90)
    insulin_type: Optional[Literal["rapid", "long"]] = None
    low_threshold: Optional[float] = Field(None, ge=0, le=10000)
    auto_track: Optional[bool] = None


class SupplyRestock(FiniteFloatModel):
    # „Doplnil jsem zásoby" — o kolik navýšit quantity (default 1 kus/pero).
    amount: float = Field(1, gt=0, le=10000)


class SupplyResponse(BaseModel):
    id: int
    kind: str
    label: Optional[str] = None
    quantity: float
    units_per_item: Optional[float] = None
    days_per_item: Optional[int] = None
    insulin_type: Optional[str] = None    # jen insulin: 'rapid' | 'long' | None
    low_threshold: float
    auto_track: bool
    updated_at: Optional[datetime] = None
    # computed status
    is_low: bool = False
    days_left: Optional[float] = None
    reserve_iu: Optional[float] = None    # jen insulin
    avg_daily: Optional[float] = None     # jen insulin (prům. denní spotřeba IU daného typu)
    avg_daily_use: Optional[float] = None  # alias pro UI: „spotřeba ~X j/den" (daný typ)
    # HR07: True = odpověď na opakovaný consume/restock se stejným Idempotency-Key
    # (zásoba se podruhé NEzměnila). Volitelné pole — stará APK ho ignoruje.
    idempotent_replay: bool = False


# ----------------------------------------------------------------- avg TDD util
class _InsulinAverages(NamedTuple):
    """Prům. denní spotřeba inzulínu (IU/den) rozpadlá na typy — jeden DB dotaz.

    Každá složka None, když pro daný typ nejsou v okně žádná data.
    """
    rapid: Optional[float]   # jen rychlé (bolus) dávky — is_rapid_type
    long: Optional[float]    # jen bazální/dlouhé dávky — is_basal_type
    total: Optional[float]   # celkový avg TDD (rapid + bazál) — fallback


async def _avg_daily_insulin(db: AsyncSession, user_id: int) -> _InsulinAverages:
    """Průměrná denní spotřeba inzulínu (IU/den) rozpadlá na KRÁTKÝ / DLOUHÝ / CELKEM.

    Jeden DB dotaz, jedno okno (~14 dní). Konzistentní s doktorským reportem /
    bolus kalkulačkou (utils.insulin_types): is_prime + is_deleted vyloučeny,
    seskupení per LOKÁLNÍ (Europe/Prague) den, průměr = sum(denních) / počet dnů
    S DATY. Rozpad na typy přes is_rapid_type / is_basal_type; total = kanonický
    avg TDD (daily_tdd_local). Každá složka None, když daný typ nemá data.
    """
    since = datetime.now(timezone.utc) - timedelta(days=_AVG_TDD_WINDOW_DAYS)
    result = await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # priming se nepočítá do statistik
            InsulinDose.timestamp >= since,
        )
    )
    doses = result.scalars().all()

    def _avg(daily: dict) -> Optional[float]:
        if not daily:
            return None
        avg = avg_tdd_from_daily(daily)
        return avg if avg and avg > 0 else None

    return _InsulinAverages(
        rapid=_avg(daily_sum_local(doses, is_rapid_type)),
        long=_avg(daily_sum_local(doses, is_basal_type)),
        total=_avg(daily_tdd_local(doses)),  # {local_day: tdd_units}, filtr TDD_TYPES
    )


def _to_response(s: UserSupply, avgs: Optional[_InsulinAverages]) -> SupplyResponse:
    """Sestav response + computed status. `avgs` použij jen pro insulin.

    U inzulínu vybere spotřebu DANÉHO typu (insulin_type): rapid → avgs.rapid,
    long → avgs.long, NULL/neznámý → avgs.total (fallback, nerozbít staré řádky).
    """
    days_left: Optional[float] = None
    reserve_iu: Optional[float] = None
    used_avg: Optional[float] = None
    is_low = False

    if s.kind == "sensor":
        per = s.days_per_item or DEFAULT_SENSOR_DAYS
        days_left = round(s.quantity * per, 1)
        is_low = s.quantity <= s.low_threshold
    elif s.kind == "insulin":
        upi = s.units_per_item or DEFAULT_INSULIN_UNITS_PER_ITEM
        reserve_iu = round(s.quantity * upi, 1)
        # Napojení na reálnou spotřebu DANÉHO typu; NULL (starý řádek) → celkový TDD.
        if avgs is not None:
            if s.insulin_type == "rapid":
                used_avg = avgs.rapid
            elif s.insulin_type == "long":
                used_avg = avgs.long
            else:
                used_avg = avgs.total
        if used_avg and used_avg > 0:
            days_left = round(reserve_iu / used_avg, 1)
            is_low = days_left <= s.low_threshold
        # Když daný typ nemá data → days_left=None, is_low=False (žádný falešný „dochází").
        # HR06 (audit 2026-09-23): ALE nulová zásoba je naměřený fakt, ne neznámá
        # spotřeba — 0 per = došlo, bez ohledu na to, jestli známe spotřebu.
        if s.quantity <= 0:
            is_low = True

    return SupplyResponse(
        id=s.id,
        kind=s.kind,
        label=s.label,
        quantity=s.quantity,
        units_per_item=s.units_per_item,
        days_per_item=s.days_per_item,
        insulin_type=s.insulin_type,
        low_threshold=s.low_threshold,
        auto_track=s.auto_track,
        updated_at=s.updated_at,
        is_low=is_low,
        days_left=days_left,
        reserve_iu=reserve_iu,
        avg_daily=used_avg,
        avg_daily_use=used_avg,
    )


async def _get_owned(
    db: AsyncSession, supply_id: int, user_id: int, *, for_update: bool = False
) -> UserSupply:
    """Načti zásobu ve vlastnictví usera, jinak 404 (tenant izolace).

    AUD7-012 (2026-07): `for_update=True` přidá `SELECT ... FOR UPDATE`, takže
    consume/restock zamknou řádek na dobu transakce a souběžné NFC/mobilní
    požadavky se serializují (žádný lost update z read-modify-write). Owner
    predikát (id + user_id) zůstává, takže cizí/neexistující zásoba = 404
    a zámek se nedrží na nic. Čtecí cesty (GET/PATCH/DELETE) běží beze změny.
    """
    stmt = select(UserSupply).where(
        UserSupply.id == supply_id,
        UserSupply.user_id == user_id,
    )
    if for_update:
        stmt = stmt.with_for_update()
    result = await db.execute(stmt)
    supply = result.scalar_one_or_none()
    if supply is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="supply_not_found")
    return supply


# ------------------------------------------------------------------- endpoints
@router.get("", response_model=list[SupplyResponse])
async def list_supplies(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[SupplyResponse]:
    """GET /api/v1/supplies — všechny zásoby current usera + computed status."""
    result = await db.execute(
        select(UserSupply)
        .where(UserSupply.user_id == current_user.id)
        .order_by(UserSupply.kind, UserSupply.id)
    )
    supplies = result.scalars().all()

    # avg spotřeba (rozpad rapid/long/total) jen když má uživatel aspoň jednu
    # insulin zásobu (drahé — 1 dotaz na všechny insulin řádky dohromady).
    avgs: Optional[_InsulinAverages] = None
    if any(s.kind == "insulin" for s in supplies):
        avgs = await _avg_daily_insulin(db, current_user.id)

    return [_to_response(s, avgs) for s in supplies]


@router.post("", response_model=SupplyResponse, status_code=status.HTTP_201_CREATED)
async def create_supply(
    body: SupplyCreate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SupplyResponse:
    """POST /api/v1/supplies — vytvoř zásobu pro current usera."""
    # Kind-specific default prahu, pokud uživatel nezadal (sensor=2 ks, insulin=14 dní).
    low_threshold = body.low_threshold
    if low_threshold is None:
        low_threshold = (
            DEFAULT_LOW_THRESHOLD_SENSOR
            if body.kind == "sensor"
            else DEFAULT_LOW_THRESHOLD_INSULIN
        )

    supply = UserSupply(
        user_id=current_user.id,
        kind=body.kind,
        label=body.label,
        quantity=body.quantity,
        units_per_item=body.units_per_item,
        days_per_item=body.days_per_item,
        # insulin_type dává smysl jen u inzulínu (u senzoru necháme NULL).
        insulin_type=body.insulin_type if body.kind == "insulin" else None,
        low_threshold=low_threshold,
        auto_track=body.auto_track if body.auto_track is not None else True,
    )
    db.add(supply)
    await db.commit()
    await db.refresh(supply)
    logger.info("supply.created", user_id=current_user.id, supply_id=supply.id, kind=supply.kind)

    avgs = (
        await _avg_daily_insulin(db, current_user.id) if supply.kind == "insulin" else None
    )
    return _to_response(supply, avgs)


@router.patch("/{supply_id}", response_model=SupplyResponse)
async def update_supply(
    supply_id: int,
    body: SupplyUpdate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SupplyResponse:
    """PATCH /api/v1/supplies/{id} — partial update. Ověří vlastnictví (jinak 404)."""
    supply = await _get_owned(db, supply_id, current_user.id)

    update_data = body.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(supply, field, value)
    supply.updated_at = datetime.now(timezone.utc)

    await db.commit()
    await db.refresh(supply)
    logger.info(
        "supply.updated", user_id=current_user.id, supply_id=supply.id,
        fields=list(update_data.keys()),
    )

    avgs = (
        await _avg_daily_insulin(db, current_user.id) if supply.kind == "insulin" else None
    )
    return _to_response(supply, avgs)


@router.delete("/{supply_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_supply(
    supply_id: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """DELETE /api/v1/supplies/{id} — smaž. Ověří vlastnictví (jinak 404)."""
    supply = await _get_owned(db, supply_id, current_user.id)
    await db.delete(supply)
    await db.commit()
    logger.info("supply.deleted", user_id=current_user.id, supply_id=supply_id)


@router.post("/{supply_id}/consume", response_model=SupplyResponse)
async def consume_supply(
    supply_id: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
) -> SupplyResponse:
    """POST /api/v1/supplies/{id}/consume — sniž quantity o 1 (výměna senzoru /
    výměna náplně pera). Nikdy pod 0. Ověří vlastnictví (jinak 404).

    AUD7-012 (2026-07): atomicky přes SELECT ... FOR UPDATE (řádkový zámek),
    takže souběžné NFC/mobilní odečty se neztratí (dřív read-modify-write).

    HR07: volitelná hlavička ``Idempotency-Key`` — opakovaný požadavek se stejným
    klíčem zásobu NEodečte podruhé (``idempotent_replay: true``); bez klíče jako dřív."""
    supply, replay = await _apply_supply_operation(
        db, supply_id, current_user.id, operation="consume", amount=1.0,
        key=_normalize_idempotency_key(idempotency_key),
    )
    logger.info(
        "supply.consumed", user_id=current_user.id, supply_id=supply.id,
        remaining=supply.quantity, replay=replay,
    )

    avgs = (
        await _avg_daily_insulin(db, current_user.id) if supply.kind == "insulin" else None
    )
    resp = _to_response(supply, avgs)
    resp.idempotent_replay = replay
    return resp


@router.post("/{supply_id}/restock", response_model=SupplyResponse)
async def restock_supply(
    supply_id: int,
    body: Optional[SupplyRestock] = None,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    idempotency_key: Optional[str] = Header(None, alias="Idempotency-Key"),
) -> SupplyResponse:
    """POST /api/v1/supplies/{id}/restock — „Doplnil jsem zásoby": zvyš quantity
    o `amount` (default 1). Strop 10000. Ověří vlastnictví (jinak 404).

    AUD7-012 (2026-07): atomicky přes SELECT ... FOR UPDATE (mirror /consume),
    takže souběžné doplnění/odečet se neztratí (dřív read-modify-write).

    HR07: volitelná ``Idempotency-Key`` jako u /consume; stejný klíč s jiným
    ``amount`` ⇒ 409."""
    amount = body.amount if body is not None else 1.0
    supply, replay = await _apply_supply_operation(
        db, supply_id, current_user.id, operation="restock", amount=amount,
        key=_normalize_idempotency_key(idempotency_key),
    )
    logger.info(
        "supply.restocked", user_id=current_user.id, supply_id=supply.id,
        added=amount, total=supply.quantity, replay=replay,
    )

    avgs = (
        await _avg_daily_insulin(db, current_user.id) if supply.kind == "insulin" else None
    )
    resp = _to_response(supply, avgs)
    resp.idempotent_replay = replay
    return resp
