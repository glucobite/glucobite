"""study_invites — jednorázové zvací kódy pro STUDIJNÍ režim (invite-only).

Uzavřená klinická studie (lékař studie, ~10–15 DM1). Admin vydá kód, účastník se
s ním jednou zaregistruje (`POST /auth/register` v `study_mode`). Kód se ukládá
JEN jako **SHA-256 hash** (`code_hash`) — plaintext se vrátí adminovi JEDNOU při
vytvoření a víc nikde není. Jednorázový: po použití `used_by_user_id` + `used_at`.

Není to consent — právní krytí studie = papírový informovaný souhlas. Tento model
jen kontroluje „KDO" smí založit účet, dokud je veřejná registrace zavřená.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class StudyInvite(Base):
    __tablename__ = "study_invites"
    __table_args__ = (
        Index("ix_study_invites_code_hash", "code_hash", unique=True),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # SHA-256 hex kódu (nikdy plaintext). Unikátní → lookup při registraci.
    code_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    # Štítek účastníka pro admina (např. „P01" / iniciály) — NE PII navíc.
    note: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    # Admin, který kód vydal (user_id). Volná reference (ne FK) — audit stačí.
    created_by: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Kdo kód použil (user_id nového účtu) + kdy. NULL = nepoužitý.
    used_by_user_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    used_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Volitelná expirace (NULL = bez expirace).
    expires_at: Mapped[Optional[datetime]] = mapped_column(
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
