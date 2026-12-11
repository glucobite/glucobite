"""M261: MealProtocol — kompletní příběh jednoho jídelního eventu.

Ukládá kontext před jídlem, sekvenci akcí (bolusy, jídla, rescue),
CGM výsledek a hodnocení úspěšnosti. Základ pro Insulin Assistant V2.0.

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, DateTime, Float, ForeignKey, Integer, String, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class MealProtocol(Base):
    __tablename__ = "meal_protocols"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    meal_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("meals.id", ondelete="SET NULL"))
    meal_event_id: Mapped[Optional[int]] = mapped_column(Integer, ForeignKey("meal_events.id", ondelete="SET NULL"))

    # Kontext pred jidlem
    cgm_before: Mapped[Optional[float]] = mapped_column(Float)
    cgm_trend: Mapped[Optional[str]] = mapped_column(String(20))
    cgm_trend_rate: Mapped[Optional[float]] = mapped_column(Float)
    iob_before: Mapped[Optional[float]] = mapped_column(Float)
    time_of_day: Mapped[Optional[str]] = mapped_column(String(20))
    stress_level: Mapped[Optional[int]] = mapped_column(Integer)
    heart_rate: Mapped[Optional[int]] = mapped_column(Integer)
    body_battery: Mapped[Optional[int]] = mapped_column(Integer)
    steps_today: Mapped[Optional[int]] = mapped_column(Integer)
    hours_since_last_meal: Mapped[Optional[float]] = mapped_column(Float)
    day_type: Mapped[Optional[str]] = mapped_column(String(20))

    # Actions (JSON array of {time_offset_min, type, amount, insulin_subtype, note})
    actions: Mapped[list] = mapped_column(JSONB, nullable=False, server_default="[]")

    # Outcome (evaluated 4h after meal)
    peak_cgm: Mapped[Optional[float]] = mapped_column(Float)
    peak_time_min: Mapped[Optional[int]] = mapped_column(Integer)
    nadir_cgm: Mapped[Optional[float]] = mapped_column(Float)
    time_in_range_pct: Mapped[Optional[float]] = mapped_column(Float)
    auc: Mapped[Optional[float]] = mapped_column(Float)
    tar_episode: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    tbr_episode: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    rescue_needed: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    second_rise_detected: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    second_rise_time_min: Mapped[Optional[int]] = mapped_column(Integer)
    success: Mapped[Optional[bool]] = mapped_column(Boolean)
    success_score: Mapped[Optional[float]] = mapped_column(Float)

    # ⭐ B3 (medicínský audit 2026-10, M-003/M-004; migrace 0098): rozpad
    # PRVNÍ dávky jídla (`services.historie_rozpad.rozpad_davky`). Části za
    # SKUTEČNOU porci; `iob_part_u` kladně = o kolik byla dávka snížená.
    # `split_source`: navrh / dopocet / dopocet_bez_cgm / dopocet_bez_isf.
    # NULL = rozpad ještě nespočítán. ⛔ Do dávky nevstupuje (B4 až po souhlasu).
    meal_part_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    correction_part_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    iob_part_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    trend_part_u: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    split_source: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    split_isf: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    split_target: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # ⭐ B14.2 / B14.8 (jen sloupce v migraci B3, plní se v B14).
    prvni_davka_offset_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    kontext_aktivity: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # Flags
    shared_bolus: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    outcome_evaluated: Mapped[Optional[bool]] = mapped_column(Boolean, server_default="false")
    # M312: IOB context bucket for cluster filtering
    iob_cluster_bucket: Mapped[Optional[str]] = mapped_column(String(10))

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
