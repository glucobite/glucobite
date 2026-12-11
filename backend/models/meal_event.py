from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    JSON,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base
from models.change_seq import ChangeSeqMixin


class MealEvent(ChangeSeqMixin, Base):
    __tablename__ = "meal_events"
    __table_args__ = (
        # Kurzor v2 change-feedu (migrace 0070): keyset dle POŘADÍ ZÁPISU.
        Index(
            "ix_meal_events_user_change_seq",
            "user_id", "change_txid", "change_seq",
        ),
        Index("ix_meal_events_user_id", "user_id"),
        Index("ix_meal_events_timestamp", "timestamp"),
        Index("ix_meal_events_user_timestamp", "user_id", "timestamp"),
        Index("ix_meal_events_deleted_at", "deleted_at"),
        Index("ix_meal_events_meal_id", "meal_id"),
        # Idempotency: prevents duplicate writes on mobile network retry
        UniqueConstraint("user_id", "idempotency_key", name="uq_meal_events_idempotency"),
        CheckConstraint(
            "portion_value >= 0.01 AND portion_value <= 2000",
            name="ck_events_portion_range",
        ),
        CheckConstraint("char_length(note) <= 1000", name="ck_events_note_max"),
        # T2-B (migrace 0095): snímek výživy nesmí být záporný. NULL = nevím.
        CheckConstraint(
            "(nutrition_carbs_g IS NULL OR nutrition_carbs_g >= 0) AND "
            "(nutrition_kcal IS NULL OR nutrition_kcal >= 0) AND "
            "(nutrition_protein_g IS NULL OR nutrition_protein_g >= 0) AND "
            "(nutrition_fat_g IS NULL OR nutrition_fat_g >= 0) AND "
            "(nutrition_fiber_g IS NULL OR nutrition_fiber_g >= 0)",
            name="ck_events_nutrition_nonneg",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    meal_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("meals.id", ondelete="SET NULL")
    )
    # Snapshot preserves readable history even if the meal record is later deleted
    meal_name_snapshot: Mapped[str] = mapped_column(String(255), nullable=False)
    category_snapshot: Mapped[Optional[str]] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
        # UTC — the time the user actually ate
    )
    portion_value: Mapped[float] = mapped_column(nullable=False)
    portion_unit: Mapped[str] = mapped_column(String(50), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(1000))
    # STUB ONLY — photo upload is Phase 2 (enable_photo_upload=false)
    photo_path: Mapped[Optional[str]] = mapped_column(String(500))
    source: Mapped[str] = mapped_column(String(50), default="web", nullable=False)
    # Soft delete — never hard-delete events
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # ── T2-B (2026-09-29, migrace 0095): SNÍMEK VÝŽIVY — O4b A ─────────────
    # Hodnoty za SNĚDENOU porci (už přepočtené), zmrazené v čase zápisu ⇒
    # pozdější oprava položky v katalogu minulé dny NEPŘEPÍŠE.
    # `nutrition_source`: 'catalog' = server spočítal z katalogu (staré APK),
    # 'client' = poslal telefon; NULL = snímek neexistuje (záznam před 0095
    # nebo jídlo bez katalogu). NULL hodnota = „nevím" (DK11), ⛔ nikdy 0.
    # ⛔ Do výpočtu dávky NEVSTUPUJE. Logika: services/meal_nutrition.py.
    nutrition_carbs_g: Mapped[Optional[float]] = mapped_column(Float)
    nutrition_kcal: Mapped[Optional[float]] = mapped_column(Float)
    nutrition_protein_g: Mapped[Optional[float]] = mapped_column(Float)
    nutrition_fat_g: Mapped[Optional[float]] = mapped_column(Float)
    nutrition_fiber_g: Mapped[Optional[float]] = mapped_column(Float)
    nutrition_snapshot_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True)
    )
    nutrition_source: Mapped[Optional[str]] = mapped_column(String(12))

    # Sprint 11: post-meal CGM check (PostMealMonitor, 2h after meal).
    # - post_meal_notified flips to true once the task has evaluated the event
    # - post_meal_alert_level ∈ {"high","hypo","low", None} — None = in-range
    # - post_meal_cgm_at_check is the CGM reading that drove the decision
    post_meal_notified: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    post_meal_alert_level: Mapped[Optional[str]] = mapped_column(String(16))
    post_meal_cgm_at_check: Mapped[Optional[float]] = mapped_column(Float)

    # AI columns — STUB ONLY: schema defined now so no ALTER TABLE needed in Phase 3.
    # Do NOT wire any runtime logic until Phase 3 begins.
    estimated_carbs: Mapped[Optional[float]] = mapped_column(Float)
    ai_confidence: Mapped[Optional[float]] = mapped_column(Float)
    photo_analysis_status: Mapped[Optional[str]] = mapped_column(String(50))
    pre_meal_glucose: Mapped[Optional[float]] = mapped_column(Float)
    post_meal_peak_glucose: Mapped[Optional[float]] = mapped_column(Float)
    glycemic_response_score: Mapped[Optional[float]] = mapped_column(Float)
    linked_insulin_event_ids: Mapped[Optional[dict]] = mapped_column(JSON)
