"""Historical HbA1c + weight time-series readings.

Mirrors the blood_pressure time-series feature (models/blood_pressure.py):
one row per manual reading, soft-deletable, idempotent per (user_id,
idempotency_key). The user_profiles "latest cache" (lab_hba1c/lab_hba1c_date,
weight_kg) is kept in sync with the NEWEST reading by the router.

- Hba1cReading  -> table hba1c_readings   (value in %, 3.0..20.0)
- WeightReading -> table weight_readings   (value in kg, 20..300)
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.change_seq import ChangeSeqMixin


class Hba1cReading(ChangeSeqMixin, Base):
    __tablename__ = "hba1c_readings"
    __table_args__ = (
        CheckConstraint("value >= 3.0 AND value <= 20.0", name="ck_hba1c_value_range"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_hba1c_user_ikey"),
        Index("ix_hba1c_user_measured", "user_id", "measured_at"),
        # M3-003 Vlna B (migrace 0061): keyset paginace v2 change-feedu.
        Index("ix_hba1c_user_updated", "user_id", "updated_at", "id"),
        # Migrace 0070: feed jede na POŘADÍ ZÁPISU, ne na čase.
        Index(
            "ix_hba1c_readings_user_change_seq",
            "user_id", "change_txid", "change_seq",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class WeightReading(ChangeSeqMixin, Base):
    __tablename__ = "weight_readings"
    __table_args__ = (
        CheckConstraint("value >= 20 AND value <= 300", name="ck_weight_value_range"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_weight_user_ikey"),
        Index("ix_weight_user_measured", "user_id", "measured_at"),
        # M3-003 Vlna B (migrace 0061): keyset paginace v2 change-feedu.
        Index("ix_weight_user_updated", "user_id", "updated_at", "id"),
        # Migrace 0070: feed jede na POŘADÍ ZÁPISU, ne na čase.
        Index(
            "ix_weight_readings_user_change_seq",
            "user_id", "change_txid", "change_seq",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    measured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    value: Mapped[float] = mapped_column(Float, nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
