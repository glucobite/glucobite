"""Pydantic schemas for Health Connect API endpoints."""
from typing import List, Optional

from pydantic import AwareDatetime, BaseModel, Field

# NaN/Infinity guard (2026-08-28) — viz schemas/base.py
from schemas.base import FiniteFloatModel


class HealthConnectDailyCreate(FiniteFloatModel):
    """Daily HC summary pushed from Flutter."""
    date: str  # YYYY-MM-DD
    steps: Optional[int] = None
    sleep_duration_seconds: Optional[int] = None
    sleep_deep_seconds: Optional[int] = None
    sleep_rem_seconds: Optional[int] = None
    sleep_light_seconds: Optional[int] = None
    resting_heart_rate: Optional[int] = None
    avg_heart_rate: Optional[int] = None
    avg_spo2: Optional[float] = None
    calories: Optional[int] = None
    data_sources: Optional[str] = None
    source: str = "health_connect"


class HealthConnectDailyResponse(BaseModel):
    """Daily HC summary response."""
    date: str
    steps: Optional[int] = None
    sleep_duration_seconds: Optional[int] = None
    sleep_deep_seconds: Optional[int] = None
    sleep_rem_seconds: Optional[int] = None
    sleep_light_seconds: Optional[int] = None
    resting_heart_rate: Optional[int] = None
    avg_heart_rate: Optional[int] = None
    avg_spo2: Optional[float] = None
    calories: Optional[int] = None
    data_sources: Optional[str] = None
    source: str = "health_connect"
    updated_at: Optional[str] = None


# M139: HR timeline schemas
class HRPoint(BaseModel):
    # TIMEZONE-FIX D1 2026-07: AwareDatetime = ODMÍTNI naive timestamp (bez
    # offsetu) → 422. Dřív `datetime` přijalo lokální ISO bez `Z`/offsetu a
    # report ho pak bucketoval jako pražský čas → HR posun o lokální offset.
    # Mobil MUSÍ posílat `.toUtc().toIso8601String()`. Normalizace na UTC
    # se dělá v save_hr_batch (ensure_utc) před uložením do timestamptz.
    timestamp: AwareDatetime
    # C3 (AUDIT-CODEX-2 2026-07): fyziologické mantinely tepu — mimo rozsah =
    # 422 (ať se do HR timeline nedostane nesmyslná hodnota). `source` omezeno
    # dle DB sloupce (String(100)), ať dlouhý řetězec neprojde do DB.
    heart_rate: int = Field(ge=20, le=300)
    source: str = Field(default="", max_length=100)


class HRBatchCreate(BaseModel):
    date: str  # YYYY-MM-DD
    # C3 (AUDIT-CODEX-2 2026-07): strop počtu bodů na request — bez něj mohl
    # autentizovaný klient poslat obří batch a vynutit tisíce dotazů / velký
    # zápis v jednom requestu. 2000 bodů ~ 33 h po minutě (běžný denní sync).
    points: List[HRPoint] = Field(max_length=2000)


class HRPointResponse(BaseModel):
    timestamp: str
    heart_rate: int
    source: Optional[str] = None
