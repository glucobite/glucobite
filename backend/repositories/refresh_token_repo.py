from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.refresh_token import RefreshToken
from utils.security import hash_token


class RefreshTokenRepository:
    """All SQL for RefreshToken model lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def create(
        self,
        user_id: int,
        token: str,
        expires_at: datetime,
        ip_address: Optional[str] = None,
        user_agent: Optional[str] = None,
    ) -> RefreshToken:
        # AUDIT-FIX 2026-07 (B2): do DB uklada POUZE otisk tokenu (sha256+pepper),
        # nikdy plaintext. Volajici (auth_service) predava dal plaintext.
        rt = RefreshToken(
            user_id=user_id,
            token=hash_token(token),
            expires_at=expires_at,
            ip_address=ip_address,
            user_agent=user_agent,
        )
        self.db.add(rt)
        await self.db.flush()
        await self.db.refresh(rt)
        return rt

    async def get_valid(self, token: str) -> Optional[RefreshToken]:
        """Returns token only if it exists, is not revoked, and has not expired.

        AUDIT-FIX 2026-07 (B2): prichozi plaintext token zahashujeme a hledame
        podle otisku (v DB je ulozen jen hash)."""
        now = datetime.now(timezone.utc)
        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.token == hash_token(token),
                RefreshToken.is_revoked.is_(False),
                RefreshToken.expires_at > now,
            )
        )
        return result.scalar_one_or_none()

    async def get_by_token(self, token: str) -> Optional[RefreshToken]:
        """U7-2 (15. 10. 2026): token podle otisku BEZ ohledu na stav
        (i prošlý / už revokovaný) — pro odhlášení, které musí zjistit, KOMU
        token patří. ⛔ Nepoužívat pro ověření přihlášení (na to `get_valid`)."""
        result = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token == hash_token(token))
        )
        return result.scalar_one_or_none()

    async def revoke(self, token: str) -> None:
        # AUDIT-FIX 2026-07 (B2): lookup podle otisku (DB drzi jen hash).
        rt = await self.db.execute(
            select(RefreshToken).where(RefreshToken.token == hash_token(token))
        )
        obj = rt.scalar_one_or_none()
        if obj:
            obj.is_revoked = True
            await self.db.flush()

    async def revoke_all_for_user(self, user_id: int) -> None:
        """Revoke all active tokens for a user (e.g. on password change)."""
        result = await self.db.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == user_id,
                RefreshToken.is_revoked.is_(False),
            )
        )
        for rt in result.scalars().all():
            rt.is_revoked = True
        await self.db.flush()

    async def cleanup_expired(self) -> int:
        """Delete expired and revoked tokens. Returns count deleted."""
        from sqlalchemy import delete

        now = datetime.now(timezone.utc)
        result = await self.db.execute(
            delete(RefreshToken).where(
                (RefreshToken.expires_at < now) | (RefreshToken.is_revoked.is_(True))
            )
        )
        await self.db.flush()
        return result.rowcount
