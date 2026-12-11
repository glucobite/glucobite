"""Health Connect heart rate readings — one row per minute per user."""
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
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class HealthConnectHRReading(Base):
    __tablename__ = "health_connect_hr_readings"
    __table_args__ = (
        Index("ix_hc_hr_user_timestamp", "user_id", "timestamp"),
        # C3 (AUDIT-CODEX-2 2026-07): unique (user_id, timestamp) — arbiter pro
        # bulk ON CONFLICT DO NOTHING v save_hr_batch. V produkční DB constraint
        # existuje už od migrace 0008 (uq_hc_hr_user_timestamp); doplněn i do
        # modelu, aby ho měl i create_all (test schema) a model odpovídal reálné DB.
        UniqueConstraint("user_id", "timestamp", name="uq_hc_hr_user_timestamp"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    heart_rate: Mapped[int] = mapped_column(Integer, nullable=False)
    source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
