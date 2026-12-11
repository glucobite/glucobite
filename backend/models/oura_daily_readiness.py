"""M284: OuraDailyReadiness — Oura Ring readiness score (daily)."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class OuraDailyReadiness(Base):
    __tablename__ = "oura_daily_readiness"
    __table_args__ = (UniqueConstraint("user_id", "date", name="uq_oura_readiness_user_date"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    oura_id: Mapped[Optional[str]] = mapped_column(String(100))

    score: Mapped[Optional[int]] = mapped_column(Integer)
    temperature_deviation: Mapped[Optional[float]] = mapped_column(Float)
    temperature_trend_deviation: Mapped[Optional[float]] = mapped_column(Float)
    activity_balance: Mapped[Optional[float]] = mapped_column(Float)
    body_temperature: Mapped[Optional[float]] = mapped_column(Float)
    hrv_balance: Mapped[Optional[float]] = mapped_column(Float)
    previous_day_activity: Mapped[Optional[float]] = mapped_column(Float)
    previous_night: Mapped[Optional[float]] = mapped_column(Float)
    recovery_index: Mapped[Optional[float]] = mapped_column(Float)
    resting_heart_rate: Mapped[Optional[float]] = mapped_column(Float)
    sleep_balance: Mapped[Optional[float]] = mapped_column(Float)

    raw_json: Mapped[Optional[dict]] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
