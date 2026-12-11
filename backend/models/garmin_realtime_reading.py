"""
Garmin Connect IQ realtime readings — per-minute sensor data from widget.
Data pushed from Garmin watch widget via HTTP POST.

AUD8-028 (migrace 0063): (user_id, timestamp) je UNIQUE — hodinky při ztrátě
spojení tentýž vzorek pushnou znovu a slepý INSERT dělal duplicity, které
zkreslovaly denní agregaci (AVG stresu) a nafukovaly tabulku. Zápis proto jde
přes UPSERT (routers/garmin_ciq.py). Retenci raw dat řeší
cleanup_tasks.cleanup_garmin_realtime_readings (denní rollup zůstává).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminRealtimeReading(Base):
    __tablename__ = "garmin_realtime_readings"
    __table_args__ = (
        # 0063: idempotence pushe z hodinek (nahradilo neunikátní
        # ix_garmin_rt_user_timestamp — pokrývá tytéž dotazy).
        Index(
            "ux_garmin_rt_user_timestamp", "user_id", "timestamp", unique=True
        ),
        # 0063: inkrementální agregace „co přibylo od watermarku".
        Index("ix_garmin_rt_user_created", "user_id", "created_at"),
        # 0063: retence — DELETE ... WHERE timestamp < cutoff napříč uživateli.
        Index("ix_garmin_rt_timestamp", "timestamp"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    body_battery: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    stress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    steps: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    source: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default="garmin_ciq"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
