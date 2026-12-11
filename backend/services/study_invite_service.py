"""Studijní režim — správa jednorázových zvacích kódů (invite-only registrace).

Admin vydá kód → účastník se s ním jednou zaregistruje. Kód se drží JEN jako
SHA-256 hash; plaintext existuje jen v okamžiku vytvoření (vrátí se adminovi
jednou). Ověření + spotřeba jsou atomické s vytvořením účtu (commit dělá caller
= AuthService.register_study), takže kód se „spálí" jen když účet fakt vznikne.
"""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.study_invite import StudyInvite


def hash_code(code: str) -> str:
    """SHA-256 hex zvacího kódu (deterministické → lookup). Plaintext se neukládá."""
    return hashlib.sha256(code.strip().encode("utf-8")).hexdigest()


async def create_invite(
    db: AsyncSession,
    *,
    created_by: Optional[int],
    note: Optional[str] = None,
    ttl_days: Optional[int] = None,
) -> tuple[StudyInvite, str]:
    """Vytvoř zvací kód. Vrací (řádek, PLAINTEXT kód). Plaintext se vrací JEDNOU
    (admin ho bezpečně předá účastníkovi) — v DB je jen hash. NEcommituje."""
    code = secrets.token_urlsafe(12)  # ~16 znaků, URL-safe, kryptograficky náhodný
    expires_at = (
        datetime.now(timezone.utc) + timedelta(days=ttl_days)
        if ttl_days and ttl_days > 0
        else None
    )
    row = StudyInvite(
        code_hash=hash_code(code),
        note=(note or None),
        created_by=created_by,
        expires_at=expires_at,
    )
    db.add(row)
    await db.flush()
    return row, code


async def get_usable(db: AsyncSession, code: str) -> Optional[StudyInvite]:
    """Vrať POUŽITELNÝ invite pro kód (existuje, nepoužitý, neexpirovaný), jinak
    None. Nekonzumuje — jen validace (konzumaci dělá mark_used v téže transakci)."""
    if not code or not code.strip():
        return None
    row = (
        await db.execute(
            select(StudyInvite).where(StudyInvite.code_hash == hash_code(code))
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    if row.used_by_user_id is not None:
        return None  # jednorázový — už použitý
    if row.expires_at is not None and row.expires_at < datetime.now(timezone.utc):
        return None  # expirovaný
    return row


async def mark_used(db: AsyncSession, invite: StudyInvite, user_id: int) -> None:
    """Spotřebuj invite (jednorázově) — atomické s vytvořením účtu (caller commit)."""
    invite.used_by_user_id = user_id
    invite.used_at = datetime.now(timezone.utc)
    await db.flush()
