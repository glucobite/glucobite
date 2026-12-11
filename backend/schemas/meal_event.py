import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import AwareDatetime, BaseModel, Field, field_validator, model_validator

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel

# Backstop proti nesmyslně starým datům. Sync historie + backdatování jídel MUSÍ
# projít — dřív tu bylo jen 7 dní, což TRVALE blokovalo sync starších meal_events
# uvízlých ve frontě (permanentní 422) i backdatování. Interaktivní typo-guard
# (uživatel omylem vybere špatné datum) řeší mobilní UI; server je jen sanity
# limit. 2026-07: 7 → 3660 dní (~10 let). Budoucí čas hlídáme dál (clock-skew).
_MAX_PAST_DAYS = 3660

# T2-B (2026-09-29, O4b A, migrace 0095): meze SNÍMKU výživy za snědenou porci.
# Porce smí být až 2000 jednotek ⇒ strop je jen sanity (NaN/Inf odmítá
# FiniteFloatModel). ⛔ Do výpočtu dávky snímek nevstupuje.
NUTRITION_GRAMS_MAX = 20000.0
NUTRITION_KCAL_MAX = 100000.0


class NutritionSnapshotIn(FiniteFloatModel):
    """Volitelný snímek výživy od klienta (hodnoty za SNĚDENOU porci).

    Pošle-li klient ASPOŇ JEDNO z polí, bere se jako jeho snímek
    (``nutrition_source='client'``; neposlaná pole = nevím). Nepošle-li nic
    (staré APK), server snímek dopočítá z katalogu. ``null`` = nevím, ⛔ ne 0.
    """

    nutrition_carbs_g: Optional[float] = Field(None, ge=0, le=NUTRITION_GRAMS_MAX)
    nutrition_kcal: Optional[float] = Field(None, ge=0, le=NUTRITION_KCAL_MAX)
    nutrition_protein_g: Optional[float] = Field(None, ge=0, le=NUTRITION_GRAMS_MAX)
    nutrition_fat_g: Optional[float] = Field(None, ge=0, le=NUTRITION_GRAMS_MAX)
    nutrition_fiber_g: Optional[float] = Field(None, ge=0, le=NUTRITION_GRAMS_MAX)


class MealEventCreate(NutritionSnapshotIn):
    meal_id: Optional[int] = Field(None, gt=0)
    meal_name_override: Optional[str] = Field(None, min_length=2, max_length=255)
    timestamp: AwareDatetime  # Rejects naive datetime — timezone is mandatory
    portion_value: float = Field(ge=0.01, le=2000)
    portion_unit: str = Field(min_length=1, max_length=50)
    note: Optional[str] = Field(None, max_length=1000)
    source: str = Field(default="web", max_length=50)
    idempotency_key: str = Field(default_factory=lambda: str(uuid.uuid4()))

    @field_validator("timestamp")
    @classmethod
    def validate_timestamp(cls, v: datetime) -> datetime:
        now = datetime.now(timezone.utc)
        v_utc = v.astimezone(timezone.utc)
        if v_utc > now + timedelta(minutes=5):
            raise ValueError("Čas nesmí být v budoucnosti")
        if v_utc < now - timedelta(days=_MAX_PAST_DAYS):
            raise ValueError("Čas je nesmyslně starý")
        return v_utc

    @model_validator(mode="after")
    def meal_id_or_name(self) -> "MealEventCreate":
        if not self.meal_id and not self.meal_name_override:
            raise ValueError("Zadejte meal_id nebo meal_name_override")
        return self


class MealEventUpdate(NutritionSnapshotIn):
    timestamp: Optional[AwareDatetime] = None
    portion_value: Optional[float] = Field(None, ge=0.01, le=2000)
    portion_unit: Optional[str] = Field(None, min_length=1, max_length=50)
    note: Optional[str] = Field(None, max_length=1000)

    @field_validator("timestamp", mode="before")
    @classmethod
    def validate_timestamp(cls, v) -> Optional[datetime]:
        if v is None:
            return v
        # M288: Handle ISO string from Flutter PUT requests
        if isinstance(v, str):
            v = datetime.fromisoformat(v)
        now = datetime.now(timezone.utc)
        v_utc = v.astimezone(timezone.utc)
        if v_utc > now + timedelta(minutes=5):
            raise ValueError("Čas nesmí být v budoucnosti")
        if v_utc < now - timedelta(days=_MAX_PAST_DAYS):
            raise ValueError("Čas je nesmyslně starý")
        return v_utc


class MealEventRead(BaseModel):
    id: int
    meal_id: Optional[int]
    meal_name_snapshot: str
    category_snapshot: Optional[str]
    idempotency_key: str
    timestamp: AwareDatetime
    portion_value: float
    portion_unit: str
    note: Optional[str]
    # F5 (2026-07): relativní cesta k fotce ({user_id}/{event_id}.webp) nebo None.
    # Fotku stáhneš přes GET /api/v1/meal-events/{id}/photo.
    photo_path: Optional[str] = None
    source: str
    # T2-B (O4b A, migrace 0095): snímek výživy za snědenou porci. ADITIVNÍ —
    # staré APK neznámé klíče ignoruje. None = nevím (DK11), ⛔ ne 0.
    # nutrition_source: 'catalog' | 'client' | None (= bez snímku).
    nutrition_carbs_g: Optional[float] = None
    nutrition_kcal: Optional[float] = None
    nutrition_protein_g: Optional[float] = None
    nutrition_fat_g: Optional[float] = None
    nutrition_fiber_g: Optional[float] = None
    nutrition_snapshot_at: Optional[AwareDatetime] = None
    nutrition_source: Optional[str] = None
    deleted_at: Optional[AwareDatetime]
    created_at: AwareDatetime
    updated_at: AwareDatetime

    model_config = {"from_attributes": True}
