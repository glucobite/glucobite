"""supply_operation_receipts — účtenky odečtu / doplnění zásob (HR07, migrace 0092).

Telefon pošle hlavičku ``Idempotency-Key``; server si u TÉ zásoby zapamatuje
klíč + operaci + množství. Když se odpověď ztratí a telefon požadavek zopakuje
se stejným klíčem, zásoba se ⛔ NEodečte podruhé — vrátí se její aktuální stav
s ``idempotent_replay: true``. Stejný klíč s jinou operací / jiným ``amount``
= 409 (klient klíč použil pro jinou věc; na rozdíl od léčby hypa, kde je replay
vždy fail-open — tady jde o sklad, ne o zdravotní záznam).

Vlastnictví jde PŘES zásobu (``supply_id`` → ``user_supplies`` ON DELETE
CASCADE): router účtenku čte až po ``_get_owned`` (id + user_id) ⇒ klíč platí
jen v rámci jedné (vlastní) zásoby; smazání zásoby / účtu účtenky uklidí.
Bez klíče (APK ≤ 1.15.0) se nic nezapisuje a chování je jako dřív.

V4-8 (PREDAT, vlna V5-B): model přesunut sem z ``routers/supplies.py`` (V4-G
nesměl sahat do ``models/``) a zapsán do ``data_subject_service.OWNED_TABLES``
se scope přes ``user_supplies`` ⇒ je v exportu podle čl. 20 GDPR.
⚠️ Schéma se NEMĚNÍ (tabulka i constraint přesně podle migrace 0092).
"""
from datetime import datetime

from sqlalchemy import (
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base

# HR07: max. délka klíče `Idempotency-Key` (delší / prázdný router ignoruje).
IDEMPOTENCY_KEY_MAX_LEN = 100


class SupplyOperationReceipt(Base):
    """HR07 (audit 2026-09-23, migrace 0092): účtenka odečtu / doplnění zásoby."""

    __tablename__ = "supply_operation_receipts"
    __table_args__ = (
        UniqueConstraint(
            "supply_id", "idempotency_key", name="uq_supply_operation_receipts_supply_key"
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    supply_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("user_supplies.id", ondelete="CASCADE"), nullable=False
    )
    idempotency_key: Mapped[str] = mapped_column(String(IDEMPOTENCY_KEY_MAX_LEN), nullable=False)
    # 'consume' | 'restock'
    operation: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
