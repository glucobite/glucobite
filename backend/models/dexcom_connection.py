"""
Dexcom Share integrace — per-user připojení se šifrovanými přihlašovacími údaji.

BEZPEČNOST: na rozdíl od Garminu (OAuth token) používá Dexcom Share při KAŽDÉM
volání znovu username+heslo (žádný token exchange). Proto musíme uložit OBOJE —
oboje **Fernet-šifrované** (klíč z DEXCOM_ENCRYPTION_KEY). Plaintext se do DB
nikdy neukládá a hesla se NIKDY nelogují.

Creds sem posílá MOBIL po přihlášení k Dexcomu (POST /dexcom/connect) → tím se
rozjede i serverová (záložní) 24/7 cesta sběru vedle telefonní real-time cesty.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class DexcomConnection(Base):
    __tablename__ = "dexcom_connections"
    __table_args__ = (
        Index("ix_dexcom_connections_user_id", "user_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # Fernet-šifrované přihlašovací údaje k Dexcom Share. NIKDY plaintext.
    enc_username: Mapped[str] = mapped_column(Text, nullable=False)
    enc_password: Mapped[str] = mapped_column(Text, nullable=False)

    # "us" | "ous" (EU/mimo USA) | "jp"
    region: Mapped[str] = mapped_column(String(10), nullable=False, server_default="ous")

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    last_sync_at: Mapped[Optional[datetime]] = mapped_column(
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
