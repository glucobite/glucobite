"""M284: OuraToken — OAuth2 token storage for Oura Ring API."""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class OuraToken(Base):
    """AUDIT-FIX 2026-07 (B3): `access_token` a `refresh_token` jsou v DB ulozene
    Fernet-SIFROVANE (stejny app-wide cred klic jako Garmin/Dexcom). Sifrovani
    i desifrovani resi services.oura_auth_service (_encrypt/_decrypt); sloupce
    zustavaji Text (sifrovany ciphertext je delsi nez plaintext), takze zadna
    schema zmena. DB leak tak neodhali pouzitelne Oura tokeny."""

    __tablename__ = "oura_tokens"
    __table_args__ = (UniqueConstraint("user_id", name="uq_oura_tokens_user"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    access_token: Mapped[str] = mapped_column(Text, nullable=False)  # Fernet ciphertext (B3)
    refresh_token: Mapped[str] = mapped_column(Text, nullable=False)  # Fernet ciphertext (B3)
    token_type: Mapped[Optional[str]] = mapped_column(String(50), server_default="bearer")
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    scopes: Mapped[Optional[str]] = mapped_column(Text)
    # 🔴 AUD-07/2 dodelavka (15. 9. 2026, migrace 0083) — VYPINAC sberu.
    #
    # False = odvolani souhlasu `third_party_integrations` sber ZASTAVILO.
    # ⛔ Token se ZAMERNE nemaze: odvolani ma sber zastavit, ⛔ ne sebrat
    # cestu zpatky (jinak by se clovek musel znovu proklikat OAuth u Oury).
    # Tentyz vzor jako DexcomConnection.is_active / LibreConnection.is_active.
    #
    # ⭐ JEDINA brana, ktera to vynucuje, je `oura_auth_service.get_valid_token`
    # — tudy prochazi KAZDE volani Oura API. ⛔ Nepridavat druhou kontrolu
    # jinam; dve mista = dve pravdy.
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default="true", nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
