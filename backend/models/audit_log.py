from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, JSON, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base

# Mandatory actions that must be logged — extend, never remove
AUDIT_ACTIONS = [
    "auth.login",
    "auth.login_failed",   # + IP for brute-force detection
    "auth.logout",
    "auth.register",
    "auth.password_reset_admin_code",   # P1 RUN9: deploy/glucobite.py reset-heslo (bez kodu v logu)
    "meal_event.created",
    "meal_event.deleted",
    "meal.created",
    "meal.deleted",
    "export.downloaded",
    "consent.granted",   # D-01 consent foundation
    "consent.revoked",   # D-01 consent foundation
    "report.viewed",     # D-05: public report token opened (bearer PHI access)
    "report.revoked",    # D-05: owner revoked a public report token
    "data.export",         # D-04: data-subject exported all their data (portability/access)
    "account.deactivated", # D-04: soft, reversible account deactivation
    "account.deleted",     # D-04: hard, irreversible account + data erasure
    "labs.read",           # forward-looking: lab results read (PHI access)
    "labs.write",          # forward-looking: lab results created/updated
    "glucose.manual_updated",  # RUN8 B11: ruční glykémie upravena (old/new value)
    "glucose.manual_deleted",  # RUN8 B11: ruční glykémie smazána (old value)
]


class AuditLog(Base):
    """Audit trail — NEVER delete rows from this table.

    ⭐ Jediná výjimka (R8-D2, majitel 6. 11. 2026): se smazáním účtu se mažou
    záznamy ruční glykémie ``glucose.manual_*`` toho uživatele
    (``data_subject_service.AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU``)."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_logs_user_id", "user_id"),
        Index("ix_audit_logs_action", "action"),
        Index("ix_audit_logs_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[Optional[str]] = mapped_column(String(50))
    entity_id: Mapped[Optional[int]]
    old_value: Mapped[Optional[dict]] = mapped_column(JSON)
    new_value: Mapped[Optional[dict]] = mapped_column(JSON)
    ip_address: Mapped[Optional[str]] = mapped_column(String(45))
    user_agent: Mapped[Optional[str]] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
