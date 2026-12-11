"""
IOB Timeline — historical Insulin On Board values.

Calculated retroactively after NFC pen scan.
Each record = IOB at a specific time point (5min granularity).
Paired with CGM value for correlation analysis.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class IOBTimeline(Base):
    __tablename__ = "iob_timeline"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    iob_value: Mapped[float] = mapped_column(Float, nullable=False)
    cgm_value: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    active_doses: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    calculation_basis: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="pen_scan"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
