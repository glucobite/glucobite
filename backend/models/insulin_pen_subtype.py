"""
M236b: InsulinPenSubtype — per-pero mapování insulin_name → IOB subtype.

Jedna tabulka místo globálního rapid_insulin_subtype v user_profiles.
Umožňuje mít dvě rapid pera s různými inzulíny a správnými IOB parametry.

Priorita v IOB výpočtu:
  1. insulin_pen_subtypes[insulin_name]  ← tato tabulka
  2. _detect_subtype_from_name(insulin_name)  ← substring fallback
  3. FIASP_NAMES check  ← legacy pojistka
  4. default novorapid (DIA=300, peak=75)

Validní hodnoty insulin_subtype:
  novorapid, aspart, humalog, lispro, apidra, glulisine, fiasp, lyumjev, other
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class InsulinPenSubtype(Base):
    __tablename__ = "insulin_pen_subtypes"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "insulin_name",
            name="uq_insulin_pen_subtypes_user_name",
        ),
        Index("ix_insulin_pen_subtypes_user_id", "user_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Název pera z insulin_doses.insulin_name (např. "NovoPen 6", "Rychlý")
    insulin_name: Mapped[str] = mapped_column(String(200), nullable=False)
    # Normalizovaný subtype (fiasp, novorapid, humalog, apidra, lyumjev, other…)
    insulin_subtype: Mapped[str] = mapped_column(String(50), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
