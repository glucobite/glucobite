"""F4: app_event_log — generický catch-all log „úplně všeho", co appka udělá.

Zachytí dlouhý ocas (zobrazené predikce, akce, obrazovky, override), co nepokrývají
typované tabulky (glucose/insulin/meal_events/bolus_suggestions/notification_log).
Typované tabulky zůstávají pro to důležité, ať se tohle nezvrhne ve smetiště.

Sync z mobilu jede stejným vzorem jako glucose/insulin: batch + idempotency dedup
přes (user_id, idempotency_key). Vše user_id-keyed (multi-user).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class AppEventLog(Base):
    __tablename__ = "app_event_log"
    __table_args__ = (
        # Idempotence per user — druhý push téhož eventu je duplicate, ne error.
        UniqueConstraint(
            "user_id", "idempotency_key", name="uq_app_event_log_idem"
        ),
        # Kurzorové čtení „od kdy" (GET /app-events?since=).
        Index("ix_app_event_log_user_ts", "user_id", "event_ts"),
        # S-04: retention — týdenní cleanup (cleanup_tasks.cleanup_app_event_log)
        # maže řádky s created_at < cutoff; bez indexu by to byl seq scan nad
        # vysokoobjemovou tabulkou. V DB od migrace 0049.
        Index("ix_app_event_log_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # Krátký typ eventu (např. "prediction_shown", "screen_view", "override").
    event_type: Mapped[str] = mapped_column(String(60), nullable=False)
    # Kdy se to na klientovi stalo (ne kdy dorazilo na server).
    event_ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Volný kontext eventu. Nullable — některé eventy payload nepotřebují.
    payload: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    idempotency_key: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
