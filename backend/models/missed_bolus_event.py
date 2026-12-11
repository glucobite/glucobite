"""Missed bolus detection — meals without matching insulin dose."""
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class MissedBolusEvent(Base):
    __tablename__ = "missed_bolus_events"
    # C2 (AUDIT-CODEX-2 2026-07): unique (user_id, meal_event_id) — arbiter pro
    # ON CONFLICT DO UPDATE v meal_auc_service (idempotentní recalc). V produkční
    # DB existuje od migrace 0011 (uq_missed_bolus); doplněno i do modelu, aby
    # ho měl i create_all (test schema) a model odpovídal reálné DB.
    __table_args__ = (
        UniqueConstraint("user_id", "meal_event_id", name="uq_missed_bolus"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    meal_event_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meal_events.id", ondelete="CASCADE"), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False)
    cgm_rise_mmol: Mapped[float] = mapped_column(Float, nullable=False)
    severity: Mapped[str] = mapped_column(String(10), nullable=False)  # mild/moderate/severe
    confirmed: Mapped[bool] = mapped_column(Boolean, server_default="false", nullable=False)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
