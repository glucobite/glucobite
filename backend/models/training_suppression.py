"""training_suppressions — tombstone / suppression list pro trénink modelů (K7).

GDPR „právo být zapomenut" / odvolání ``model_training`` souhlasu. Když uživatel
odvolá souhlas, jeho ``subject_id`` (PSEUDONYM, nikdy user_id → list sám je
de-identifikovaný) se sem zapíše jako tombstone. ``build_deid_dataset`` konzultuje
tento list jako DRUHOU, nezávislou bránu — obrana do hloubky:

  - Primární brána = ``consent_data_gate.eligible_training_user_ids`` (čte
    ``user_consents``). Odvolaný účet z ní vypadne sám.
  - Tato tabulka drží výmaz i tehdy, když se ``user_consents`` dostane do
    NEKONZISTENTNÍHO stavu (např. obnova ze zálohy vrátí řádek na 'granted').
    Suppression list se po obnově zachová / znovu aplikuje (ops postup) →
    vyřazený subjekt se do aktivního datasetu NEVRÁTÍ.

``superseded=True`` = uživatel později znovu udělil souhlas EXPLICITNÍ akcí
(``ConsentService.grant``) → smí zpět. Nikdy se neodvozuje z (možná obnovených)
timestampů consent tabulky.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class TrainingSuppression(Base):
    __tablename__ = "training_suppressions"
    __table_args__ = (
        Index("ix_training_suppressions_subject", "subject_id", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Pseudonym (gb-<hmac>), NE user_id → suppression list je de-identifikovaný.
    subject_id: Mapped[str] = mapped_column(String(64), nullable=False)
    # Důvod výmazu (výchozí odvolání souhlasu).
    reason: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default="consent_revoked"
    )
    # True = pozdější EXPLICITNÍ re-consent zrušil výmaz (subjekt smí zpět).
    superseded: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    superseded_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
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
