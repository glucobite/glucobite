"""M284: OuraDailySleep — Oura Ring sleep data (nightly summary)."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class OuraDailySleep(Base):
    __tablename__ = "oura_daily_sleep"
    __table_args__ = (UniqueConstraint("user_id", "date", name="uq_oura_sleep_user_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    oura_id: Mapped[Optional[str]] = mapped_column(String(100))

    score: Mapped[Optional[int]] = mapped_column(Integer)
    # O111 C (migrace 0093, V4-20): ZÁLOHA původního čísla ze `score`, které
    # do 26. 9. 2026 byla připravenost (readiness), ne skóre spánku. Plní ji
    # jen `scripts/oprava_oura_skore_spanku.py --ostre` těsně před přepisem.
    # NULL = řádek skript nezpracoval. ⛔ Nečte ji report ani predikce.
    score_legacy_readiness: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    total_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    deep_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    rem_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    light_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer)
    awake_seconds: Mapped[Optional[int]] = mapped_column(Integer)

    bedtime_start: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    bedtime_end: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))

    average_heart_rate: Mapped[Optional[float]] = mapped_column(Float)
    lowest_heart_rate: Mapped[Optional[int]] = mapped_column(Integer)
    average_hrv: Mapped[Optional[float]] = mapped_column(Float)
    temperature_deviation: Mapped[Optional[float]] = mapped_column(Float)
    temperature_trend_deviation: Mapped[Optional[float]] = mapped_column(Float)

    spo2_average: Mapped[Optional[float]] = mapped_column(Float)

    raw_json: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
