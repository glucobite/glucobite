"""Pydantic schemas for Garmin Connect API endpoints."""
from typing import Optional

from pydantic import BaseModel, EmailStr

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel


class GarminConnectRequest(BaseModel):
    email: EmailStr
    password: str


class GarminConnectResponse(BaseModel):
    connected: bool
    message: str


class GarminStatusResponse(BaseModel):
    connected: bool
    last_sync: Optional[str] = None
    garmin_email: Optional[str] = None
    rate_limited: bool = False
    rate_limited_until: Optional[str] = None


class GarminBodyBattery(BaseModel):
    charged: Optional[int] = None
    drained: Optional[int] = None
    highest: Optional[int] = None
    lowest: Optional[int] = None


class GarminStress(BaseModel):
    avg: Optional[int] = None
    max: Optional[int] = None


class GarminSleep(BaseModel):
    duration_seconds: Optional[int] = None
    score: Optional[int] = None
    deep_seconds: Optional[int] = None
    light_seconds: Optional[int] = None
    rem_seconds: Optional[int] = None
    awake_seconds: Optional[int] = None


class GarminSpo2(BaseModel):
    avg: Optional[float] = None


class GarminHeartRate(BaseModel):
    resting: Optional[int] = None
    avg: Optional[int] = None


class GarminTodayResponse(BaseModel):
    date: str
    steps: Optional[int] = None
    step_goal: Optional[int] = None
    body_battery: GarminBodyBattery = GarminBodyBattery()
    stress: GarminStress = GarminStress()
    sleep: GarminSleep = GarminSleep()
    spo2: GarminSpo2 = GarminSpo2()
    heart_rate: GarminHeartRate = GarminHeartRate()
    last_sync: Optional[str] = None


class GarminSyncResponse(BaseModel):
    synced: bool
    message: str


# M134: Schemas for Flutter direct push
class GarminPushDataRequest(FiniteFloatModel):
    """Data pushed from Flutter after fetching from Garmin Connect directly."""
    date: str  # YYYY-MM-DD
    steps: Optional[int] = None
    step_goal: Optional[int] = None
    body_battery_high: Optional[int] = None
    body_battery_low: Optional[int] = None
    avg_stress: Optional[int] = None
    max_stress: Optional[int] = None
    sleep_duration_seconds: Optional[int] = None
    sleep_score: Optional[int] = None
    deep_sleep_seconds: Optional[int] = None
    light_sleep_seconds: Optional[int] = None
    rem_sleep_seconds: Optional[int] = None
    resting_heart_rate: Optional[int] = None
    avg_spo2: Optional[float] = None
    calories: Optional[int] = None
    source: str = "flutter_direct"


class GarminDailyDataResponse(BaseModel):
    """Response for daily Garmin data."""
    date: str
    steps: Optional[int] = None
    step_goal: Optional[int] = None
    body_battery_high: Optional[int] = None
    body_battery_low: Optional[int] = None
    avg_stress: Optional[int] = None
    max_stress: Optional[int] = None
    sleep_duration_seconds: Optional[int] = None
    sleep_score: Optional[int] = None
    deep_sleep_seconds: Optional[int] = None
    light_sleep_seconds: Optional[int] = None
    rem_sleep_seconds: Optional[int] = None
    resting_heart_rate: Optional[int] = None
    avg_spo2: Optional[float] = None
    calories: Optional[int] = None
    # ── migrace 0078: metriky, které widget v2 posílal, ale nikdo nečetl ──
    # ⚠️ Název pole říká agregaci schválně (viz model GarminDailyData).
    # Všechna pole jsou volitelná a aditivní — starší APK je ignoruje.
    avg_respiration_rate: Optional[float] = None
    min_respiration_rate: Optional[float] = None
    min_spo2: Optional[float] = None
    #: ⭐ Počet měření SpO₂ — bez něj je `avg_spo2` nečitelný.
    spo2_measurements: Optional[int] = None
    floors_climbed: Optional[int] = None
    #: ⚠️ Widget je dnes neposílá → zůstává NULL (připraveno).
    active_minutes: Optional[int] = None
    distance_meters: Optional[int] = None
    source: str = "flutter_direct"
    updated_at: Optional[str] = None
