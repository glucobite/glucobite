"""Meal AUC response — postprandial CGM analysis per meal event."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class MealResponse(Base):
    __tablename__ = "meal_responses"
    # C2 (AUDIT-CODEX-2 2026-07): unique (user_id, meal_event_id) — arbiter pro
    # ON CONFLICT DO UPDATE v meal_auc_service (idempotentní recalc). V produkční
    # DB existuje od migrace 0011 (uq_meal_response); doplněno i do modelu, aby
    # ho měl i create_all (test schema) a model odpovídal reálné DB.
    __table_args__ = (
        UniqueConstraint("user_id", "meal_event_id", name="uq_meal_response"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    meal_event_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("meal_events.id", ondelete="CASCADE"), nullable=False)
    baseline_cgm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    auc_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    peak_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    peak_time_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cgm_coverage_pct: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_clean: Mapped[bool] = mapped_column(Boolean, server_default="true", nullable=False)
    bolus_timing_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
