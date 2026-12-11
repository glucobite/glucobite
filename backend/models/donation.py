"""F9 Darování dat (migrace 0105): identita dárce, nastavení, log balíčků.

⭐ Server dárce balíčky CHYSTÁ do odchozí složky; od 0106 (F9-S) je s nastavenou
``DONATION_DROPBOX_URL`` odešle do přijímací schránky (jinak ⛔ nikam).
⭐ Výchozí VYPNUTO (``settings.donation_enabled=False`` + prázdní příjemci).
⛔ Výpočet dávky / IOB / alarmy se tím nemění — F9 data jen ČTE.

``donation_identity.secret_enc`` = ``utils.field_crypto.encrypt_json`` (HMAC
klíč pro ``event_uid``, posun kalendáře, odvolací kód) — šifrováno
``DATA_ENCRYPTION_KEY`` (⛔ nikdy nerotovat). Tajné ⇒ ⛔ do exportu subjektu.
"""
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base

IDENTITY_ACTIVE = "active"
IDENTITY_REVOKED = "revoked"

PKG_BUILDING = "building"
PKG_READY = "ready"
PKG_FAILED = "failed"
PKG_DELETED = "deleted"
PKG_DELETED_REVOKED = "deleted_revoked"
#: F9-S (0106): balíček je ve schránce (soubor z odchozí složky smazán).
PKG_SENT = "sent"

KIND_DATA = "data"
KIND_REVOCATION = "revocation"


class DonationIdentity(Base):
    __tablename__ = "donation_identity"
    __table_args__ = (
        Index(
            "uq_donation_identity_active", "user_id", unique=True,
            postgresql_where=text("state = 'active'"),
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    donor_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True
    )
    secret_enc: Mapped[dict] = mapped_column(JSONB, nullable=False)
    revocation_code_hash: Mapped[str] = mapped_column(String(80), nullable=False)
    revocation_code_shown_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    state: Mapped[str] = mapped_column(
        String(16), nullable=False, server_default=IDENTITY_ACTIVE
    )
    package_seq: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    #: ⭐ F9-M (0106): pásma ZMRAZENÁ jednou pro identitu (past M1 posunutý
    #: kalendář, M2 přeskok pásma prozradí narozeniny) — ⛔ nikdy přepočítat.
    #: ``None`` + důvod v ``bands_missing`` (DK11). ⛔ Datum narození se neukládá.
    age_band_at_start: Mapped[Optional[str]] = mapped_column(String(8), nullable=True)
    diabetes_duration_band_at_start: Mapped[Optional[str]] = mapped_column(
        String(8), nullable=True)
    bands_missing: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    bands_frozen_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True)


class DonationSettings(Base):
    __tablename__ = "donation_settings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True
    )
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    categories: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    #: ⭐ F9-S (25. 10.): výchozí 1 den (server posílá 1× denně).
    #: ⭐ RUN8 B8 (5. 11. 2026, majitel „B8 a“): i ``server_default`` v DB = 1
    #: (migrace 0109, dřív 7 z 0105); ⛔ stávající řádky se nemění.
    interval_days: Mapped[int] = mapped_column(Integer, nullable=False, default=1,
                                               server_default="1")
    cursor: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default="{}")
    next_due_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_package_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reason_code: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    adult_confirmed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    enabled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    disabled_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    #: F9-S (0106, majitel 25. 10.: darovat lze volitelně „neanonymně“).
    #: ⭐ E-mail jde do ``meta.json`` (``contact``) JEN při ``contact_opt_in``;
    #: vypnutí opt-in e-mail SMAŽE (⛔ nic potichu nezůstává). Výchozí ne.
    contact_email: Mapped[Optional[str]] = mapped_column(String(254), nullable=True)
    contact_opt_in: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    #: Sdílet serverové ``household_id`` (rodina na jednom serveru)? Výchozí ne.
    share_household: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")


class DonationServer(Base):
    """F9-S (0106): 1 řádek (``id=1``) — náhodné ``household_id`` serveru.

    ⭐ Čistě náhodné (``secrets.token_hex(16)``), ⛔ nikdy z IP / hostname /
    čehokoli identifikujícího. Vznikne jednou (líně, při prvním balíčku dárce
    se ``share_household``). Do manifestu jen u dárců se ``share_household``.
    """
    __tablename__ = "donation_server"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    household_id: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class DonationPackage(Base):
    __tablename__ = "donation_packages"
    __table_args__ = (
        Index("ix_donation_packages_user_created", "user_id", "created_at"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    identity_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("donation_identity.id", ondelete="CASCADE"), nullable=False
    )
    donation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), nullable=False, unique=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False)
    reason_code: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
    trigger: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    package_seq: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: Skutečné období — ⛔ jen na serveru dárce (do balíčku jde posunuté).
    period_from_utc: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    period_to_utc: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    categories: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    counts: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    missing: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    size_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    uncompressed_bytes: Mapped[Optional[int]] = mapped_column(BigInteger, nullable=True)
    sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    manifest_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    preview_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    recipients: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    format_version: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    file_name: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    #: Posunuté období (jak ho vidí příjemce) — pro UI, ⛔ skutečné datum.
    period_shifted: Mapped[Optional[Any]] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ready_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    downloaded_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: F9-S (0106): kdy balíček (data i odvolání) přijala schránka. ⛔ Klíč
    #: objektu ani mazací token se NEUKLÁDAJÍ — odvodí se z tajemství dárce
    #: (``services/donation_schranka.py``), ať DB balíček se schránkou nespojí.
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    #: Poslední chyba odeslání (``reason_code`` schránky, ⛔ obsah / URL / klíč).
    send_error: Mapped[Optional[str]] = mapped_column(String(48), nullable=True)
