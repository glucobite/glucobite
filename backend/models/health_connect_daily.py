"""Health Connect daily summary — one row per user per day."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    or_,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class HealthConnectDaily(Base):
    __tablename__ = "health_connect_daily"
    __table_args__ = (
        Index("ix_health_connect_daily_user_date", "user_id", "date"),
        # AUD8-042 (2026-08-04): unique (user_id, date) v produkcni DB existuje
        # uz od migrace 0007 (`uq_health_connect_daily_user_date`), ale v modelu
        # chybel. Dusledek: testovaci schema z `create_all` bylo VOLNEJSI nez
        # produkcni → duplicitni denni souhrn by v testech prosel a nikdo by si
        # ho nevsiml, a zaroven nebyl arbiter pro ON CONFLICT upsert v routeru.
        # Zadna migrace k tomu nepatri — jen se model srovnava s realitou.
        UniqueConstraint("user_id", "date", name="uq_health_connect_daily_user_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)

    # Steps
    steps: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Sleep
    sleep_duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_deep_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_rem_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_light_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Heart rate
    resting_heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # SpO2
    avg_spo2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Calories
    calories: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Metadata
    data_sources: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    source: Mapped[str] = mapped_column(String(50), nullable=False, server_default="health_connect")

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


#: ⭐ N19 (run5, 31. 10. 2026; DK11 chybějící ≠ 0): sloupce s NAMĚŘENOU
#: hodnotou. ``data_sources`` / ``source`` / časy jsou metadata — řádek jen
#: s nimi (telefon bez oprávnění HC posílá samé ``null``) ⛔ není den s daty.
HC_DAILY_METRIKY: tuple[str, ...] = (
    "steps",
    "sleep_duration_seconds",
    "sleep_deep_seconds",
    "sleep_rem_seconds",
    "sleep_light_seconds",
    "resting_heart_rate",
    "avg_heart_rate",
    "avg_spo2",
    "calories",
)


def hc_den_ma_hodnotu():
    """SQL podmínka „řádek má aspoň jednu naměřenou hodnotu" (N19)."""
    return or_(*(getattr(HealthConnectDaily, pole).isnot(None)
                 for pole in HC_DAILY_METRIKY))
