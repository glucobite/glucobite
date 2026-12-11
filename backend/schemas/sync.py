from typing import Optional

from pydantic import AwareDatetime, BaseModel, Field

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py. T2-B: SyncPushMealEvent
# dědí FiniteFloatModel přes NutritionSnapshotIn (schemas/meal_event.py).
from schemas.glucose import GlucoseReadingItem, GlucoseReadingRead
from schemas.insulin import InsulinDoseItem, InsulinDoseRead
from schemas.meal_event import MealEventRead, NutritionSnapshotIn


class SyncPushMealEvent(NutritionSnapshotIn):
    """Meal event in a sync push request.

    T2-B (O4b A): volitelný snímek výživy ``nutrition_*`` (viz
    ``NutritionSnapshotIn``) — staré APK ho neposílá ⇒ server dopočítá
    z katalogu.
    """

    meal_id: Optional[int] = None
    meal_name_override: Optional[str] = Field(None, max_length=255)
    idempotency_key: str = Field(min_length=1, max_length=36)
    timestamp: AwareDatetime
    portion_value: float = Field(ge=0.01, le=2000)
    portion_unit: str = Field(min_length=1, max_length=50)
    note: Optional[str] = Field(None, max_length=1000)
    source: str = Field(default="mobile", max_length=50)


# ⛔ DoS STROPY (2026-08-28). Backend jede na JEDNOM uvicorn workeru
# (docker/Dockerfile: --workers 1) a push zpracovává položky PO JEDNÉ. Bez stropu
# šlo poslat desítky tisíc řádků v jednom requestu a položit API VŠEM uživatelům
# (včetně cesty, po které chodí CGM data pro hypo alarmy).
#
# Hodnoty odpovídají už existujícím stropům jednotlivých batch endpointů:
#   glucose  1440 = /glucose/batch (GlucoseReadingsBatchCreate) = 1 den á 1 min
#   insulin   500 = /insulin/batch (InsulinDosesBatchCreate)
#   jídla     500 = řádově víc, než kolik jich vznikne mezi dvěma synchronizacemi
# Klient, co má víc, musí poslat víc dávek — push je idempotentní, takže je to
# bezpečné (opakovaná položka se počítá jako duplicate).
MAX_PUSH_MEAL_EVENTS = 500
MAX_PUSH_GLUCOSE_READINGS = 1440
MAX_PUSH_INSULIN_DOSES = 500


class SyncPushRequest(BaseModel):
    """Bulk sync push from mobile app."""

    meal_events: list[SyncPushMealEvent] = Field(
        default_factory=list, max_length=MAX_PUSH_MEAL_EVENTS
    )
    glucose_readings: list[GlucoseReadingItem] = Field(
        default_factory=list, max_length=MAX_PUSH_GLUCOSE_READINGS
    )
    insulin_doses: list[InsulinDoseItem] = Field(
        default_factory=list, max_length=MAX_PUSH_INSULIN_DOSES
    )


class SyncEntityResult(BaseModel):
    accepted: int = 0
    duplicates: int = 0
    # D1-fix (2026-07): existující dávky, u kterých push doplnil is_prime /
    # bolus_suggestion_id (re-push backfill). push() pak commitne i když bylo
    # accepted == 0 ale updated > 0. Zrcadlí insulin_service.create_batch.
    updated: int = 0
    conflicts: list = Field(default_factory=list)


class SyncPushResponse(BaseModel):
    meal_events: SyncEntityResult
    glucose_readings: SyncEntityResult
    insulin_doses: SyncEntityResult
    server_time: AwareDatetime


class SyncPullResponse(BaseModel):
    meal_events: list[MealEventRead] = []
    glucose_readings: list[GlucoseReadingRead] = []
    insulin_doses: list[InsulinDoseRead] = []
    server_time: AwareDatetime
    next_cursor: Optional[str] = None


# ── M3-003 Vlna B/C: vedlejší domény ve v2 change-feedu ──────────────────────
# Vlastní Read modely (ne ty z routerů) — feed MUSÍ nést navíc `is_deleted`
# (tombstone), `updated_at` (change-time) a `idempotency_key` (aby mobil dokázal
# spárovat řádek, který sám vytvořil, a nevložil ho podruhé — vzor AUD7-006).
# Rescue idempotency_key NEMÁ (server ho nikdy nezaváděl) → páruje se jen dle id.


class SyncBloodPressureChange(BaseModel):
    id: int
    timestamp: AwareDatetime
    systolic: int
    diastolic: int
    pulse: Optional[int] = None
    arm: Optional[str] = None
    position: Optional[str] = None
    note: Optional[str] = None
    idempotency_key: str
    is_deleted: bool = False
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}


class SyncHealthReadingChange(BaseModel):
    """Společný tvar pro hba1c_readings i weight_readings."""

    id: int
    measured_at: AwareDatetime
    value: float
    note: Optional[str] = None
    idempotency_key: str
    is_deleted: bool = False
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}


class SyncRescueEventChange(BaseModel):
    """Léčba hypoglykémie. Od migrace 0071 nese GRAMY, ne jen pseudojednotku.

    ``unit_type`` je popisek („kostky", „tableta", „100 ml"), ``amount`` počet
    kusů — ale spočítat se dá jen ``carbs_grams``. ``carbs_source`` říká, jak
    gramáž vznikla ('declared' | 'catalog' | 'estimated'); cokoliv jiného než
    'declared' je ODHAD a klient to tak musí zobrazit.

    Pole jsou ADITIVNÍ a nullable → starší APK je ignoruje (JSON navíc)
    a synchronizace se mu nerozbije.
    """

    id: int
    timestamp: AwareDatetime
    unit_type: Optional[str] = None
    amount: Optional[float] = None
    carbs_grams: Optional[float] = None
    carbs_source: Optional[str] = None
    carb_type: Optional[str] = None
    rescue_item_key: Optional[str] = None
    note: Optional[str] = None
    hypo_event_id: Optional[int] = None
    # V4-Z (PŘEDAT V4-F1, M20, migrace 0091): klíč, podle kterého mobil páruje
    # serverový řádek se svým lokálním (`_upsertRescueFromServer`) — dřív ho
    # nesl jen `/rescue/list`. ADITIVNÍ a nullable ⇒ starší APK ho ignoruje,
    # záznam bez klíče (stará APK) má None.
    idempotency_key: Optional[str] = None
    is_deleted: bool = False
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}


class SyncChangeFeedResponse(BaseModel):
    """GB-012 v2 change feed.

    Each stream is ordered by change-time ``(updated_at, id)`` (NOT clinical
    ``timestamp``) and INCLUDES tombstones (``is_deleted`` on glucose/insulin,
    ``deleted_at`` on meal events). Consume until ``has_more`` is False, then
    persist ``next_cursor`` atomically. Idempotent — a repeated page is safe.
    """

    meal_events: list[MealEventRead] = []
    glucose_readings: list[GlucoseReadingRead] = []
    insulin_doses: list[InsulinDoseRead] = []
    # M3-003 Vlna B/C — ADITIVNÍ kolekce. Starší APK je nezná a ignoruje je
    # (JSON navíc), takže zůstávají zpětně kompatibilní; kurzor je per-stream,
    # takže neznalý klient jen posouvá i tyto pozice, aniž by o data přišel
    # (jeho vlastní 3 streamy jsou nedotčené).
    blood_pressure: list[SyncBloodPressureChange] = []
    hba1c_readings: list[SyncHealthReadingChange] = []
    weight_readings: list[SyncHealthReadingChange] = []
    rescue_events: list[SyncRescueEventChange] = []
    server_time: AwareDatetime
    next_cursor: Optional[str] = None
    has_more: bool = False
