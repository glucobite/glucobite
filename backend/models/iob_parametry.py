"""⭐ B7 (medicínský audit 2026-10, K6 + K14 kolo 8): parametry aktivního
inzulinu (IOB) — šablona výchozích hodnot + skutečné hodnoty každého uživatele.

* ``iob_parameter_sets`` = ŠABLONA pro nové uživatele (verze 1 = Loop presety).
  Nová verze šablony se týká JEN nových registrací (runbook B7.6).
* ``user_iob_settings`` = skutečné hodnoty uživatele S HISTORIÍ. Každý uživatel
  má vlastní řádky vždy (i „výchozí" jsou zkopírované při registraci) ⇒ nová
  verze šablony nikdy nezmění stávající uživatele potichu.
  Aktivní = poslední neodvolaný řádek pro (``user_id``, ``insulin_subtype``);
  starší řádky = historie (výpočet „k okamžiku" je v
  ``services/iob_parametry.py`` — NOC-OTAZKY A6).

Migrace ``0101_iob_parametry.py``. ⛔ Do bolusové matematiky tyhle tabulky
vstupují jen přes ``services.iob_parametry`` (jeden zdroj pravdy).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class IobParameterSet(Base):
    """Šablona výchozích hodnot (verze × subtyp)."""

    __tablename__ = "iob_parameter_sets"
    __table_args__ = (
        UniqueConstraint(
            "version", "insulin_subtype",
            name="uq_iob_parameter_sets_version_subtype",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    insulin_subtype: Mapped[str] = mapped_column(String(50), nullable=False)
    dia_min: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_min: Mapped[int] = mapped_column(Integer, nullable=False)
    source_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approved_by: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    valid_from: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class UserIobSetting(Base):
    """Skutečné hodnoty uživatele (s historií změn)."""

    __tablename__ = "user_iob_settings"
    __table_args__ = (
        Index(
            "ix_user_iob_settings_user_subtype",
            "user_id", "insulin_subtype", "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    insulin_subtype: Mapped[str] = mapped_column(String(50), nullable=False)
    dia_min: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_min: Mapped[int] = mapped_column(Integer, nullable=False)
    # 'migrace' | 'vychozi_v{N}' | 'uzivatel' | 'spravce'
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    changed_by_user_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
    )
    note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class IobNabehOdhad(Base):
    """⭐ B30.2 fáze 1 (NANEČISTO, migrace 0102): odhad doby náběhu (vrcholu
    účinku) rychlého inzulinu z vlastních čistých korekcí uživatele.

    Jen ZÁZNAM výpočtu (ruční skript ``scripts/prepocet_nabehu_inzulinu.py
    --apply``; každý běh = nové řádky, nejnovější řádek subtypu = platný
    odhad). ⛔ Do výpočtu IOB ani dávky NEVSTUPUJE — ``user_iob_settings`` se
    nemění; nabídka „Použít / Ponechat" je až fáze 2 (runbook B30.2).
    Chybějící hodnota = NULL (DK11: „nevím", ne 0).
    """

    __tablename__ = "iob_nabeh_odhady"
    __table_args__ = (
        Index(
            "ix_iob_nabeh_odhady_user_subtype",
            "user_id", "insulin_subtype", "created_at",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
    )
    insulin_subtype: Mapped[str] = mapped_column(String(50), nullable=False)
    # 'malo_dat' | 'nevim' | 'beze_zmeny' | 'navrh'
    stav: Mapped[str] = mapped_column(String(20), nullable=False)
    duvod: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    dia_min: Mapped[int] = mapped_column(Integer, nullable=False)
    peak_aktualni_min: Mapped[int] = mapped_column(Integer, nullable=False)
    zdroj_nastaveni: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    n_korekci: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    n_dni: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    nabeh_fit_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    interval_od_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    interval_do_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    navrh_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    na_hrane_mrizky: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    sse: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    bootstrap_platnych: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    krivka: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    detail: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    verze_vypoctu: Mapped[str] = mapped_column(String(30), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
