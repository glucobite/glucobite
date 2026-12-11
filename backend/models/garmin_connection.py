"""
Garmin Connect integration — per-user connection with encrypted token storage.

SECURITY: garmin_token_json stores Fernet-encrypted OAuth session data.
Plain-text Garmin passwords are NEVER stored in the database.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminConnection(Base):
    __tablename__ = "garmin_connections"
    __table_args__ = (
        Index("ix_garmin_connections_user_id", "user_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    garmin_email: Mapped[str] = mapped_column(String(255), nullable=False)

    # Fernet-encrypted JSON blob containing garminconnect OAuth session token.
    # NEVER store plain Garmin password here.
    garmin_token_json: Mapped[str] = mapped_column(Text, nullable=False)

    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)

    last_sync_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # M113: Rate limit cooldown — if set and in the future, skip Garmin API calls.
    rate_limited_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # --- Daily summary fields (nullable — populated by fetch_today) ---
    steps: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    step_goal: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    body_battery_charged: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    body_battery_drained: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_stress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_stress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_spo2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    resting_heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # --- Sleep detail fields (nullable) ---
    sleep_deep_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_light_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_rem_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_awake_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # --- Body battery detail ---
    body_battery_highest: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    body_battery_lowest: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
