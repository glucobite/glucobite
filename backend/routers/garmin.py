"""
Garmin Connect API endpoints.

POST /api/v1/garmin/connect    — Login and store encrypted OAuth token
DELETE /api/v1/garmin/disconnect — Deactivate Garmin connection
GET /api/v1/garmin/status       — Connection status
GET /api/v1/garmin/today        — Today's daily summary (cached or fresh)
POST /api/v1/garmin/sync        — Manual trigger fetch_today
POST /api/v1/garmin/push-data   — M134: Receive data from Flutter direct
GET /api/v1/garmin/daily-data   — M134: Get latest daily data
"""
from datetime import date as date_type, datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.garmin_daily_data import GarminDailyData
from routers.auth import get_current_user
from schemas.garmin import (
    GarminBodyBattery,
    GarminConnectRequest,
    GarminConnectResponse,
    GarminDailyDataResponse,
    GarminHeartRate,
    GarminPushDataRequest,
    GarminSleep,
    GarminSpo2,
    GarminStress,
    GarminStatusResponse,
    GarminSyncResponse,
    GarminTodayResponse,
)
from services.garmin_service import GarminService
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
_CONSENT_GATE = Depends(require_consent(ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value))


logger = get_logger(__name__)

router = APIRouter(prefix="/garmin", tags=["garmin"])


def _get_encryption_key() -> str:
    """Get Garmin token encryption key from settings (app-wide cred key)."""
    key = settings.cred_encryption_key
    if not key:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Garmin encryption key not configured",
        )
    return key


def _service(
    db: AsyncSession = Depends(get_db),
    key: str = Depends(_get_encryption_key),
) -> GarminService:
    return GarminService(db, key)


@router.post(
    "/connect",
    response_model=GarminConnectResponse,
    summary="Connect Garmin account",
    description=(
        "Login to Garmin Connect using email/password. "
        "Password is used ONLY for initial OAuth login — NEVER stored in DB. "
        "Only the encrypted OAuth session token is persisted."
    ),
    responses={
        200: {"description": "Successfully connected"},
        400: {"description": "Invalid credentials"},
        409: {"description": "Already connected"},
    },
    dependencies=[_CONSENT_GATE],
)
async def connect(
    data: GarminConnectRequest,
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
) -> GarminConnectResponse:
    try:
        await service.connect(current_user.id, data.email, data.password)
        return GarminConnectResponse(connected=True, message="Garmin Connect connected successfully")
    except ValueError as e:
        msg = str(e)
        if "ALREADY_CONNECTED" in msg:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Garmin account is already connected",
            )
        # M111+: Differentiate error types with proper HTTP status codes
        if "BAD_CREDENTIALS" in msg:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="BAD_CREDENTIALS",
            )
        if "RATE_LIMITED" in msg:
            # M113: Extract remaining seconds from "RATE_LIMITED:SECONDS" format
            parts = msg.split(":")
            retry_seconds = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 86400
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"error": "RATE_LIMITED", "retry_after_seconds": retry_seconds},
                headers={"Retry-After": str(retry_seconds)},
            )
        if "GARMIN_UNAVAILABLE" in msg:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="GARMIN_UNAVAILABLE",
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="GARMIN_ERROR",
        )


@router.delete(
    "/disconnect",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Disconnect Garmin account",
    description="Deactivate Garmin connection and clear stored token.",
)
async def disconnect(
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
):
    await service.disconnect(current_user.id)
    return None


@router.get(
    "/status",
    response_model=GarminStatusResponse,
    summary="Garmin connection status",
    description="Check if Garmin account is connected and when last synced.",
)
async def get_status(
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
) -> GarminStatusResponse:
    cached = await service.get_cached(current_user.id)
    # M113: Include rate limit info in status
    rl_until = await service.get_rate_limit_until(current_user.id)

    if cached is None:
        return GarminStatusResponse(
            connected=False,
            rate_limited=rl_until is not None,
            rate_limited_until=rl_until,
        )

    # Get email from DB (not from cached summary)
    conn = await service._get_connection(current_user.id)
    return GarminStatusResponse(
        connected=True,
        last_sync=cached.last_sync,
        garmin_email=conn.garmin_email if conn else None,
        rate_limited=rl_until is not None,
        rate_limited_until=rl_until,
    )


@router.get(
    "/today",
    response_model=GarminTodayResponse,
    summary="Today's Garmin daily summary",
    description=(
        "Returns cached daily summary from last sync. "
        "Use POST /garmin/sync to trigger a fresh fetch."
    ),
)
async def get_today(
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
) -> GarminTodayResponse:
    cached = await service.get_cached(current_user.id)
    if cached is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No Garmin connection found",
        )

    return GarminTodayResponse(
        date=cached.date,
        steps=cached.steps,
        step_goal=cached.step_goal,
        body_battery=GarminBodyBattery(
            charged=cached.body_battery_charged,
            drained=cached.body_battery_drained,
            highest=cached.body_battery_highest,
            lowest=cached.body_battery_lowest,
        ),
        stress=GarminStress(
            avg=cached.avg_stress,
            max=cached.max_stress,
        ),
        sleep=GarminSleep(
            duration_seconds=cached.sleep_duration_seconds,
            score=cached.sleep_score,
            deep_seconds=cached.sleep_deep_seconds,
            light_seconds=cached.sleep_light_seconds,
            rem_seconds=cached.sleep_rem_seconds,
            awake_seconds=cached.sleep_awake_seconds,
        ),
        spo2=GarminSpo2(avg=cached.avg_spo2),
        heart_rate=GarminHeartRate(
            resting=cached.resting_heart_rate,
            avg=cached.avg_heart_rate,
        ),
        last_sync=cached.last_sync,
    )


@router.post(
    "/sync",
    response_model=GarminSyncResponse,
    summary="Manual sync trigger",
    description="Trigger a fresh fetch of today's data from Garmin Connect API.",
    dependencies=[_CONSENT_GATE],
)
async def sync(
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
) -> GarminSyncResponse:
    try:
        await service.fetch_today(current_user.id)
        return GarminSyncResponse(synced=True, message="Garmin data synced successfully")
    except ValueError as e:
        msg = str(e)
        if "NOT_CONNECTED" in msg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active Garmin connection",
            )
        if "RATE_LIMITED" in msg:
            parts = msg.split(":")
            retry_seconds = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 86400
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"error": "RATE_LIMITED", "retry_after_seconds": retry_seconds},
                headers={"Retry-After": str(retry_seconds)},
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Garmin sync failed: {msg}",
        )
    except Exception as e:
        # AUD8-037 (2026-08-04): ruff F841 — chyba se zachytávala do `e`, ale
        # nikde se nepoužila: uživatel dostal obecné 502 a v logu NEBYLO NIC,
        # takže „Garmin nejde nasynchronizovat" se nedalo diagnostikovat.
        # Chování endpointu (502 + generický text, žádný detail ven) je beze
        # změny, přibyl jen serverový log.
        logger.warning(
            "garmin.sync.unexpected_error",
            user_id=current_user.id,
            error_type=type(e).__name__,
            error=str(e),
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Garmin API error during sync",
        )


@router.get(
    "/backfill/status",
    summary="AUD8-029: stav historického backfillu (bez volání Garminu)",
    description=(
        "Kolik dní z požadovaného okna už je v garmin_daily_data a kolik "
        "zbývá. Čistě DB dotaz — funguje i během Garmin rate-limitu. Backfill "
        "je bounded (max_fetch_per_call) a resumable, tímhle se pozná, "
        "jestli má smysl ho spustit znovu."
    ),
)
async def backfill_status(
    days: int = 365,
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
):
    return await service.backfill_status(
        current_user.id, days=min(max(days, 1), 365)
    )


@router.post(
    "/backfill",
    summary="Historical backfill of daily Garmin data",
    description=(
        "Fetch the last N days of daily Garmin metrics into history "
        "(garmin_daily_data). Resumable — already-fetched dates are skipped; "
        "may hit Garmin's rate limit (429) and need re-running after cooldown. "
        "AUD8-029: v jednom volání se stáhne nejvýš max_fetch_per_call NOVÝCH "
        "dní (odpověď obsahuje truncated=true) — pokračuje se dalším voláním."
    ),
    dependencies=[_CONSENT_GATE],
)
async def backfill(
    days: int = 90,
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
):
    try:
        return await service.backfill(current_user.id, days=min(max(days, 1), 365))
    except ValueError as e:
        msg = str(e)
        if "NOT_CONNECTED" in msg:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No active Garmin connection",
            )
        if "RATE_LIMITED" in msg:
            parts = msg.split(":")
            retry_seconds = int(parts[1]) if len(parts) > 1 and parts[1].isdigit() else 86400
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={"error": "RATE_LIMITED", "retry_after_seconds": retry_seconds},
                headers={"Retry-After": str(retry_seconds)},
            )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Garmin backfill failed: {msg}",
        )
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="Garmin API error during backfill",
        )


@router.post(
    "/aggregate-daily",
    summary="Aggregate CIQ real-time readings into daily rollups",
    description=(
        "Roll up per-minute garmin_realtime_readings (from the Connect IQ watch "
        "widget) into daily garmin_daily_data (steps, stress, resting HR, body "
        "battery). Pure SQL — no Garmin login needed. Sleep is left untouched."
    ),
    dependencies=[_CONSENT_GATE],
)
async def aggregate_daily(
    days: int | None = None,
    full: bool = False,
    current_user=Depends(get_current_user),
    service: GarminService = Depends(_service),
):
    try:
        # AUD8-028: bez parametrů = INKREMENTÁLNĚ přes watermark.
        # `full=true` = plná reagregace + reset watermarku (záchranná brzda).
        return await service.aggregate_realtime_to_daily(
            current_user.id, days=days, full=full
        )
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Aggregate failed: {e}",
        )


# ─── M134: Flutter direct push endpoints ─────────────────────────

@router.post(
    "/push-data",
    summary="Receive Garmin data from Flutter",
    description=(
        "Stores or updates daily Garmin data pushed by Flutter app "
        "after fetching directly from Garmin Connect mobile API."
    ),
    dependencies=[_CONSENT_GATE],
)
async def push_garmin_data(
    data: GarminPushDataRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    record_date = date_type.fromisoformat(data.date)

    result = await db.execute(
        select(GarminDailyData).where(
            GarminDailyData.user_id == current_user.id,
            GarminDailyData.date == record_date,
        )
    )
    record = result.scalar_one_or_none()

    if record:
        # Update existing — only overwrite non-None fields
        for field, value in data.model_dump(exclude={"date"}).items():
            if value is not None:
                setattr(record, field, value)
        record.updated_at = datetime.now(timezone.utc)
    else:
        record = GarminDailyData(
            user_id=current_user.id,
            date=record_date,
            **data.model_dump(exclude={"date"}),
        )
        db.add(record)

    await db.commit()
    return {"status": "saved", "date": data.date}


@router.get(
    "/daily-data",
    response_model=GarminDailyDataResponse,
    summary="Get latest Garmin daily data",
    description="Returns the most recent daily Garmin data for the current user.",
)
async def get_daily_data(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(
        select(GarminDailyData)
        .where(GarminDailyData.user_id == current_user.id)
        .order_by(GarminDailyData.date.desc())
        .limit(1)
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="No Garmin daily data")
    return GarminDailyDataResponse(
        date=record.date.isoformat(),
        steps=record.steps,
        step_goal=record.step_goal,
        body_battery_high=record.body_battery_high,
        body_battery_low=record.body_battery_low,
        avg_stress=record.avg_stress,
        max_stress=record.max_stress,
        sleep_duration_seconds=record.sleep_duration_seconds,
        sleep_score=record.sleep_score,
        deep_sleep_seconds=record.deep_sleep_seconds,
        light_sleep_seconds=record.light_sleep_seconds,
        rem_sleep_seconds=record.rem_sleep_seconds,
        resting_heart_rate=record.resting_heart_rate,
        avg_spo2=record.avg_spo2,
        calories=record.calories,
        # migrace 0078 — aditivní, starší APK je ignoruje
        avg_respiration_rate=record.avg_respiration_rate,
        min_respiration_rate=record.min_respiration_rate,
        min_spo2=record.min_spo2,
        spo2_measurements=record.spo2_measurements,
        floors_climbed=record.floors_climbed,
        active_minutes=record.active_minutes,
        distance_meters=record.distance_meters,
        source=record.source,
        updated_at=record.updated_at.isoformat() if record.updated_at else None,
    )
