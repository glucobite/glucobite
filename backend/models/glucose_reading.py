from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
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


class GlucoseReading(ChangeSeqMixin, Base):
    __tablename__ = "glucose_readings"
    __table_args__ = (
        Index("ix_glucose_readings_user_id", "user_id"),
        Index("ix_glucose_readings_timestamp", "timestamp"),
        Index("ix_glucose_readings_user_timestamp", "user_id", "timestamp"),
        UniqueConstraint("user_id", "idempotency_key", name="uq_glucose_readings_idempotency"),
        CheckConstraint("value >= 0.5 AND value <= 40.0", name="ck_glucose_value_range"),
        # Kurzor v2 change-feedu (migrace 0070): keyset dle POŘADÍ ZÁPISU.
        Index(
            "ix_glucose_readings_user_change_seq",
            "user_id", "change_txid", "change_seq",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    value: Mapped[float] = mapped_column(Float, nullable=False)  # mmol/L always
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # AUDIT-FIX 2026-06 v2: povolene hodnoty se validuji na vstupu ve
    # schemas/glucose.py (GlucoseSourceLiteral: libre_api|manual|libre2|
    # libre3|dexcom_g7|mock|libre_ble|dexcom_share|syai_app). DB sloupec
    # zustava volny String(50) kvuli zpetne kompatibilite existujicich dat
    # (⭐ 27. 10. 2026 SYAI-1: `syai_app` = Syai Tag pres telefon, ⛔ migrace
    # netreba — novy zdroj je jen nova hodnota volneho textu, ⛔ enum).
    source: Mapped[str] = mapped_column(String(50), nullable=False)
    sensor_serial: Mapped[Optional[str]] = mapped_column(String(100))
    raw_value: Mapped[Optional[int]] = mapped_column(Integer)
    is_calibration: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    # CGM GUARD 2026-08 (migrace 0069): příznak kvality z ingestu — NULL = čistá
    # hodnota, jinak jeden z `services.cgm_ingest_guard.ALL_FLAGS`
    # ('sensor_inactive' | 'sensor_expired' | 'warmup' | 'frozen' |
    # 'trend_unreliable'). Hodnota se VŽDY uloží, jen se označí (pravidlo
    # „ukládáme VŠE"); statistiky a dataset pro model si označené vyloučí.
    # ⛔ Hypoglykemické hodnoty se ZÁMĚRNĚ neoznačují nikdy — alarmy mají
    # přednost před čistotou dat (viz docstring cgm_ingest_guard).
    quality_flag: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
