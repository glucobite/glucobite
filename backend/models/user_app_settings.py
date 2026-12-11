"""F3: user_app_settings — celý lokální cluster nastavení zrcadlený per user.

Notifikační prahy/rychlosti/snooze, pen config, sensor config, CGM source prefs,
UX (jazyk/jednotka/téma) — to všechno appka dnes drží jen lokálně, takže chování
uživatele NENÍ na serveru reprodukovatelné. Tady to držíme jako jeden JSONB blob
(1 řádek na uživatele, UNIQUE user_id) — mobil ho celý pushne přes PUT /app-settings.

Schválně volný JSONB (ne typované sloupce): cluster se rychle mění a nechceme na
každé nové UX pole migraci. Důležité věci (ICR/ISF/target) zůstávají typované jinde.
"""
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, Integer, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class UserAppSettings(Base):
    __tablename__ = "user_app_settings"
    __table_args__ = (
        # 1 řádek na uživatele → UNIQUE index (stejný vzor jako dexcom_connections).
        Index("ix_user_app_settings_user_id", "user_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )

    # Celý cluster nastavení jako JSON objekt. NOT NULL, default prázdný objekt.
    settings: Mapped[dict] = mapped_column(
        JSONB, nullable=False, server_default="{}"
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
