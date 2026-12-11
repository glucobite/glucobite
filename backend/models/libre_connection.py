"""
LibreLinkUp (LLU) integrace — serverový redundantní CGM zdroj pro Libre (2026-07).

CO TO JE
--------
Zrcadlo :mod:`models.dexcom_connection`. Libre už běží na telefonu
(``libre_link_up_service.dart`` — 60s foreground + WorkManager). Tenhle model
drží per-user LLU přihlašovací údaje (Fernet-šifrované), aby **serverový poller
(24/7 záloha)** mohl znovu-přihlásit LibreLinkUp API a stahovat glukózu do
``glucose_readings`` (``source='libre_api'``) NEZÁVISLE na telefonu → žádné díry
v datech pro +30 model. Přesně jako Dexcom „běží dvakrát".

BEZPEČNOST
----------
Stejně jako Dexcom Share: LLU při KAŽDÉM (re)loginu potřebuje email+heslo (žádný
trvalý token exchange), proto držíme OBOJE — **Fernet-šifrované** přes
``settings.cred_encryption_key`` (žádný nový klíč). Plaintext se do DB nikdy
neukládá a hesla se NIKDY nelogují.

Creds sem posílá MOBIL (POST /libre/connect) po přihlášení k LibreLinkUp, nebo
je jednorázově naseeduje ``scripts/seed_libre_connection.py`` (než vyjde nový APK).

ODCHYLKA OD DEXCOMU
-------------------
Navíc oproti dexcom_connections drží:
- ``patient_id`` — LLU patientId (z /llu/connections), cache pro /graph i /status.
- ``sensor_*`` — poslední známé info o senzoru (serial / aktivace / expirace),
  které poller aktualizuje po každém úspěšném tiku. Díky tomu ``GET /libre/status``
  vrátí sensor info z DB BEZ živého LLU volání (mirror: Dexcom status je taky
  jen DB read a nevyžaduje šifrovací klíč).
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class LibreConnection(Base):
    __tablename__ = "libre_connections"
    __table_args__ = (
        Index("ix_libre_connections_user_id", "user_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # Fernet-šifrované LLU přihlašovací údaje. NIKDY plaintext.
    enc_email: Mapped[str] = mapped_column(Text, nullable=False)
    enc_password: Mapped[str] = mapped_column(Text, nullable=False)

    # LLU API host (region-specific). LLU login vrací region redirect → host se
    # může po přihlášení změnit (např. api-de.libreview.io); poller ho persistuje.
    region: Mapped[str] = mapped_column(
        String(255), nullable=False, server_default="api-eu.libreview.io"
    )

    # LLU patientId (z /llu/connections) — cache pro /graph a /status. Nullable,
    # naplní ho poller po prvním úspěšném connections callu.
    patient_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    last_sync_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Poslední známé info o senzoru (poller updatuje) → /status ho čte z DB.
    sensor_serial: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    sensor_activated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    sensor_expires_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # O112 B (migrace 0093, V4-20): kdy server POPRVÉ uviděl „senzor není"
    # (v /connections chybí objekt `sensor`). `sensor_inactive` se značí jen
    # měřením OD tohoto okamžiku (⛔ ne zpětně celých ~12 h z /graph).
    # Poller ho smaže, když se senzor vrátí. NULL = senzor je / nevíme.
    sensor_absent_since: Mapped[Optional[datetime]] = mapped_column(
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
