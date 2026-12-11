"""consent_versions — katalog verzí textu souhlasu pro daný účel (D-01).

Každý (purpose, version, locale) je 1 řádek s otiskem consent textu (text_hash).
user_consents.consent_version odkazuje na `version` zdejšího řádku — VOLNÁ
reference, ne DB FK (texty žijí nezávisle na uživatelských záznamech).

Řádky se needitují: nová revize textu = nový řádek s vyšší `version` a
is_active=True (starší lze deaktivovat). Multi-user pozn.: tabulka je GLOBÁLNÍ
(NENÍ per-user) — je to katalog textů, ne uživatelská data.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ConsentVersion(Base):
    __tablename__ = "consent_versions"
    __table_args__ = (
        UniqueConstraint(
            "purpose",
            "version",
            "locale",
            name="uq_consent_versions_purpose_version_locale",
        ),
        Index("ix_consent_versions_purpose", "purpose"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # Účel — hodnota z ConsentPurpose (models/consent_purpose.py).
    purpose: Mapped[str] = mapped_column(String(50), nullable=False)
    # Pořadové číslo verze textu daného účelu (1, 2, …).
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    # Otisk (hash) consent textu — sha256 hex (64 znaků). Nullable: teď stačí
    # schéma, skutečný text se doplní později (mobil / web).
    text_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # Jazyk textu (ISO 639-1), default 'cs'.
    locale: Mapped[str] = mapped_column(String(10), nullable=False, server_default="cs")
    # Aktivní verze textu (starší revize lze deaktivovat).
    is_active: Mapped[bool] = mapped_column(
        # POZOR: `func.true()` renderuje `true()` = neplatná PG syntaxe (rozbije
        # Base.metadata.create_all v testech). `text("true")` = literál `true`.
        Boolean, nullable=False, server_default=text("true")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
