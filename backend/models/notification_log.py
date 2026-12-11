"""N5: NotificationLog — log vyvolaných notifikací pro zpětné vyhodnocení.

Každá vyvolaná notifikace (alarm, predikce, hypo-risk, noční vzorec,
výpadek zdroje…) se zaloguje. Sloupec `outcome` se doplní zpětně
(vyhodnocení, zda se predikce naplnila) → další vrstva hlídání.

2026-08 (migrace 0063) — „UKLÁDÁME VŠE": archivujeme i CELÝ TEXT notifikace
(`title` / `body`), aby šlo zpětně říct, co uživatel opravdu viděl. Podklad
pro AI model i pro klinickou studii.

⚠️ ŠIFROVÁNÍ (D-02) — rozhodnutí a hranice, NEMĚNIT bez rozmyslu:
  * `title` / `body` = **ŠIFROVANÉ** (Fernet, utils.field_crypto.encrypt_str).
    Je to volný text se zdravotními údaji (glykémie, jídla, dávky) a server
    ho NIKDY nefiltruje ani neagreguje v SQL → přesně třída „neagregovaný
    blob" jako `app_event_log.payload` / `report_snapshots.metrics`.
    Čtení je přechodné (decrypt_str vrátí legacy plaintext beze změny).
  * `extra` = **PLAINTEXT** (vědomá výjimka z D-02, zavedená dřív) — musí být
    queryovatelné v JSONB pro budoucí model.
  * `type`, `cgm_value`, `trend`, `predicted_value`, `threshold`, `outcome`,
    `channel_id`, `is_actionable`, `idempotency_key` = **PLAINTEXT** — typované
    a dotazovatelné/agregovatelné, žádný volný text.
Tj. modelovatelný signál zůstává v plaintextu, PHI v textu je zašifrované.
"""
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class NotificationLog(Base):
    __tablename__ = "notification_log"
    __table_args__ = (
        Index("ix_notification_log_user_fired", "user_id", "fired_at"),
        # 0063: dedup opakovaného pushe téhož záznamu z mobilní historie.
        # Částečný index — staří klienti posílají idempotency_key = NULL.
        Index(
            "ux_notification_log_user_idem",
            "user_id",
            "idempotency_key",
            unique=True,
            postgresql_where=text("idempotency_key IS NOT NULL"),
        ),
        # 0063: retence (cleanup_tasks.cleanup_notification_log_text) jede přes
        # created_at (serverový čas) — bez indexu seq scan nad rostoucí tabulkou.
        Index("ix_notification_log_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # low|high|rapid_fall|rapid_rise|rising|falling|rescue|predictive|
    # hypo_risk|night_pattern|signal_loss|source_outage|post_meal|pizza|other
    type: Mapped[str] = mapped_column(String(40), nullable=False)
    fired_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    cgm_value: Mapped[Optional[float]] = mapped_column(Float)
    trend: Mapped[Optional[float]] = mapped_column(Float)  # mmol/L za min
    predicted_value: Mapped[Optional[float]] = mapped_column(Float)
    threshold: Mapped[Optional[float]] = mapped_column(Float)
    extra: Mapped[Optional[dict[str, Any]]] = mapped_column(JSONB)

    # ── 0063: plný text notifikace (ŠIFROVANÝ — viz docstring modulu) ────────
    # V DB drží Fernet token "gAAAAA…". NIKDY nečíst přímo — vždy přes
    # utils.field_crypto.decrypt_str (transitional: legacy plaintext projde).
    title: Mapped[Optional[str]] = mapped_column(Text)
    body: Mapped[Optional[str]] = mapped_column(Text)

    # ── 0063: provozní metadata (plaintext) ─────────────────────────────────
    # Android notification channel (kritický alarm vs. tichý info kanál).
    channel_id: Mapped[Optional[str]] = mapped_column(String(60))
    # Id záznamu v lokální historii mobilu (NotificationCenter.newId) — spáruje
    # „co vidím v appce" s „co je na serveru".
    client_notification_id: Mapped[Optional[str]] = mapped_column(String(64))
    # Měla notifikace akční tlačítka (např. „Zaznamenat cukr")?
    is_actionable: Mapped[Optional[bool]] = mapped_column(Boolean)
    # Dedup opakovaného pushe (ring buffer mobilu se může poslat víckrát).
    idempotency_key: Mapped[Optional[str]] = mapped_column(String(64))

    # vyhodnocení (doplní zpětně tasks/notification_outcome_monitor.py):
    # hit (predikce/alarm se naplnil) | miss (planý poplach) | na (nelze vyhodnotit)
    outcome: Mapped[Optional[str]] = mapped_column(String(20))
    evaluated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
