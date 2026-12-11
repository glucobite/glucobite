"""Password reset token model for M14."""

import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class PasswordResetToken(Base):
    """AUDIT-FIX 2026-07 (B2): sloupec `token` drzi POUZE sha256(token + pepper)
    otisk (viz utils.security.hash_token), NIKDY plaintext. Uzivatel dostane
    plaintext jen v e-mailu; validace v routeru hashuje prichozi token a hleda
    podle otisku. DB leak tak neumozni reset cizich hesel."""

    __tablename__ = "password_reset_tokens"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    token: Mapped[str] = mapped_column(
        String(128), unique=True, nullable=False, index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False,
    )
    used: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
    )

    @staticmethod
    def generate_token() -> str:
        return secrets.token_urlsafe(64)

    @staticmethod
    def expiry_time() -> datetime:
        return datetime.now(timezone.utc) + timedelta(hours=1)
