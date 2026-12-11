"""M295: BloodPressureReading model."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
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


class BloodPressureReading(ChangeSeqMixin, Base):
    __tablename__ = "blood_pressure_readings"
    # M3-003 Vlna B (migrace 0061): index pro keyset paginaci v2 change-feedu
    # (order by updated_at, id). Od migrace 0070 jede feed na (change_txid,
    # change_seq); časový index zůstává — používá ho legacy pull i jednorázový
    # přepočet starého kurzoru.
    __table_args__ = (
        UniqueConstraint("user_id", "idempotency_key", name="uq_bp_user_ikey"),
        Index("ix_bp_readings_user_updated", "user_id", "updated_at", "id"),
        Index(
            "ix_blood_pressure_readings_user_change_seq",
            "user_id", "change_txid", "change_seq",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    systolic: Mapped[int] = mapped_column(Integer, nullable=False)
    diastolic: Mapped[int] = mapped_column(Integer, nullable=False)
    pulse: Mapped[Optional[int]] = mapped_column(Integer)
    arm: Mapped[Optional[str]] = mapped_column(String(10))
    position: Mapped[Optional[str]] = mapped_column(String(20))
    note: Mapped[Optional[str]] = mapped_column(String(500))
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    is_deleted: Mapped[bool] = mapped_column(Boolean, server_default="false")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # M3-003 Vlna B: onupdate → change-time se hýbe při KAŽDÉM zápisu (i při
    # soft delete). Bez toho by tombstone nikdy neprošel v2 change-feedem.
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
