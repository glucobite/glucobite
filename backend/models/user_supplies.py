"""Hlídání zásob (v1): insulin + senzory.

Per-user zásoba spotřebního materiálu, kterou má uživatel „v lednici/šuplíku".
Appka z ní počítá, na jak dlouho vydrží, a upozorní, když dochází.

Dvě „kind" zásoby:
  - 'sensor'  — quantity = počet senzorů, days_per_item = kolik dní vydrží jeden
                (Libre 14, Dexcom G7 10). „vydrží ~ quantity * days_per_item dní",
                low = quantity <= low_threshold (min. POČET, default 2).
  - 'insulin' — quantity = počet per/cartridge, units_per_item = IU na pero
                (default 300). Rezerva = quantity * units_per_item IU. Dny do
                dojití = rezerva / prům. denní spotřeba inzulínu (avg TDD).
                low = days_left <= low_threshold (min. DNY, default 14).

Multi-user od začátku: user_id FK ondelete CASCADE + index; veškeré čtení/zápis
scopované na current_usera v routeru. Žádné hardcoded ID. Všechny „volitelné"
sloupce nullable — kind-specific pole (days_per_item pro sensor, units_per_item
pro insulin) se u druhého druhu nevyplňují.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class UserSupply(Base):
    __tablename__ = "user_supplies"
    __table_args__ = (
        Index("ix_user_supplies_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # 'insulin' | 'sensor'
    kind: Mapped[str] = mapped_column(String(20), nullable=False)
    # Volitelný lidský štítek — např. „Fiasp" / „Libre 2".
    label: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    # Aktuální zásoba: počet per (insulin) / počet senzorů (sensor).
    quantity: Mapped[float] = mapped_column(Float, nullable=False, server_default="0")
    # insulin: IU na jedno pero (při čtení default 300, pokud NULL).
    units_per_item: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # sensor: kolik dní vydrží jeden senzor (při čtení default 14, pokud NULL).
    days_per_item: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # insulin: rozlišení KRÁTKÝ (bolus) / DLOUHÝ (bazál) — 'rapid' | 'long'.
    # NULL u senzorů a u starých zásob (zpětná kompatibilita) → days_left
    # fallbackne na celkovou avg TDD. Napojuje odhad zásob na spotřebu daného typu.
    insulin_type: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # Práh „dochází" — kind-specific: sensor = min. počet (default 2),
    # insulin = min. dny do dojití (default 14).
    low_threshold: Mapped[float] = mapped_column(
        Float, nullable=False, server_default="2"
    )
    # Rezervováno pro auto-odečet (výměna senzoru / načatí pera). Default True.
    auto_track: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="true"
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
