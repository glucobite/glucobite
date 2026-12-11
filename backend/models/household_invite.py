"""household_invites — pozvánky „člen domácnosti" (⭐ VV-R1, varianta B, 28. 10. 2026).

Majitel 28. 10. 2026: *„ohledne registrace a domacnosti -> prosim B -> jednoznacne“*.
Správce (``users.is_admin``) vydá jednorázový kód s platností 7 dní, pozvaný si
s ním založí VLASTNÍ účet (samostatný tenant, ⛔ sdílení dat). Kód se ukládá jen
jako otisk (``utils.security.hash_token``, jako reset hesla) — plaintext se vrátí
správci jednou při vytvoření. Lze zrušit (``revoked_at``).

Bez sloupce ``user_id`` (⛔ zdravotní data) ⇒ jako ``study_invites`` mimo
``OWNED_TABLES``; ``created_by`` / ``used_by_user_id`` / ``revoked_by`` jsou volné
reference (⛔ FK — smazání účtu pozvánky nemaže; pozvánka smazaného / ne-správce
se při registraci odmítne). Návrh: ``docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md``.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class HouseholdInvite(Base):
    __tablename__ = "household_invites"
    __table_args__ = (
        Index("ix_household_invites_code_hash", "code_hash", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    used_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
