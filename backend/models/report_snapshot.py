"""M320 (Uloha 5.2): ReportSnapshot — denni snapshot klicovych metrik reportu.

Pri kazdem vygenerovani report dat (get_report_data_internal) se ulozi /
aktualizuje (UPSERT) snapshot metrik pro klic (user_id, prazske datum,
period_days). Opakovane generovani tehoz dne se stejnym obdobim tedy
NEzdvojuje radky — jen prepise `metrics`. Slouzi pro sekci dlouhodobeho
trendu v HTML reportu a endpoint /statistics/metric-trend.

`generated_at` je PRAZSKE kalendarni datum (Date, ne timestamp) — stejna
konvence jako denni bucketovani v reportu (Europe/Prague).
`metrics` = JSONB s dostupnymi metrikami (tir_pct, titr_pct, tbr1_pct,
tbr2_pct, tar1_pct, tar2_pct, gmi_pct, cv_pct, mean_glucose, gri, adrr,
tdd, tdd_per_kg, sensor_active_pct); chybejici metriky se vynechavaji.
"""
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, Index, Integer, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ReportSnapshot(Base):
    __tablename__ = "report_snapshots"
    __table_args__ = (
        Index("ix_report_snapshots_user_generated", "user_id", "generated_at"),
        UniqueConstraint(
            "user_id", "generated_at", "period_days",
            name="uq_report_snapshots_user_date_period",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    generated_at: Mapped[date] = mapped_column(Date, nullable=False)  # prazske datum
    period_days: Mapped[int] = mapped_column(Integer, nullable=False)
    metrics: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
