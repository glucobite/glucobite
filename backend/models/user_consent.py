"""user_consents — per-user aktuální stav souhlasu k danému účelu (D-01).

Aktuální stav (granted / revoked) souhlasu uživatele pro každý účel zpracování.
JEDEN „živý" řádek per (user_id, purpose) — grant/revoke ho přepisují in-place
(status + timestampy). Kompletní historie změn žije v audit_logs
(consent.granted / consent.revoked), takže tato tabulka drží jen current state.

Multi-user od začátku: user_id FK ondelete CASCADE + index; veškeré čtení/zápis
scopované na current_usera (service/router). Žádné hardcoded ID.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class UserConsent(Base):
    __tablename__ = "user_consents"
    __table_args__ = (
        Index("ix_user_consents_user_id", "user_id"),
        Index("ix_user_consents_user_purpose", "user_id", "purpose"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Účel — hodnota z ConsentPurpose (models/consent_purpose.py).
    purpose: Mapped[str] = mapped_column(String(50), nullable=False)
    # 'granted' | 'revoked'.
    status: Mapped[str] = mapped_column(String(20), nullable=False)
    # Na kterou verzi consent textu se souhlas vztahuje (consent_versions.version).
    # Volná reference (ne DB FK) — nullable.
    consent_version: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # ⚖️ Jazyk, o který klient POŽÁDAL (ISO 639-1) — ⛔ NE nutně ten, který
    # člověk viděl. ⚠️ Do 22. 9. 2026 tenhle komentář tvrdil „jazyk, ve kterém
    # uživatel souhlas viděl", ⛔ jenže `grant()` sem ukládal hodnotu z těla
    # požadavku: appka poslala `sk`, katalog má jen `cs` ⇒ v DB vznikl řádek
    # „souhlas v sk" nad **českým** textem.
    # ⇒ ⭐ Doklad o tom, co člověk **doopravdy četl**, je `shown_locale` níž.
    # ⛔ Tenhle sloupec se ⛔ nepředefinoval (staré řádky by tím změnily
    # význam a už by nešlo poznat, který je který) — ⭐ jen se přestal
    # vydávat za něco, čím nikdy nebyl.
    locale: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    # ⚖️🔴 Jazyk, ve kterém se text souhlasu ČLOVĚKU SKUTEČNĚ ZOBRAZIL
    # (`services/consent_katalog.pouzity_locale`) — migrace 0086.
    #
    # ⭐⭐ *Doklad o souhlasu musí říct, CO ČLOVĚK VIDĚL, ⛔ ne co si přál
    # vidět.* Tohle je ten údaj, který by rozhodoval u soudu nebo při
    # kontrole ÚOOÚ.
    #
    # ❔ `NULL` ⛔ NENÍ „čeština" — je to **NEVÍME**: řádek vznikl před
    # 22. 9. 2026, kdy se použitý jazyk ⛔ nikam nezapisoval.
    # ⛔ Staré řádky se ⛔ NEDOPLŇUJÍ domněnkou (ani tou velmi
    # pravděpodobnou, že to byla čeština) — ⭐ dohad v dokladu o souhlasu
    # je horší než přiznaná mezera.
    shown_locale: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    # Odkud přišel zápis: 'mobile' | 'web' | 'api' | 'seed'.
    source: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    # Kdy naposledy udělen / odvolán (timezone-aware).
    granted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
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
