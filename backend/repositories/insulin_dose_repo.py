from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.insulin_dose import InsulinDose
from repositories.change_feed_keyset import ChangeWatermark, list_changes_by_seq
from utils.logging import get_logger

logger = get_logger(__name__)


class InsulinDoseRepository:
    """All SQL for InsulinDose lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_idempotency_key(
        self, user_id: int, idempotency_key: str
    ) -> Optional[InsulinDose]:
        result = await self.db.execute(
            select(InsulinDose).where(
                InsulinDose.user_id == user_id,
                InsulinDose.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        user_id: int,
        amount: float,
        insulin_type: str,
        insulin_name: str,
        timestamp: datetime,
        source: str,
        idempotency_key: str,
        pen_serial: Optional[str] = None,
        note: Optional[str] = None,
        insulin_subtype: Optional[str] = None,  # M236c: per-dose subtype
        is_prime: bool = False,  # 2026-07: "Průtok pera" (pen priming)
        bolus_suggestion_id: Optional[int] = None,  # F1: link na bolus návrh
    ) -> InsulinDose:
        dose = InsulinDose(
            user_id=user_id,
            amount=amount,
            insulin_type=insulin_type,
            insulin_name=insulin_name,
            timestamp=timestamp,
            source=source,
            idempotency_key=idempotency_key,
            pen_serial=pen_serial,
            note=note,
            insulin_subtype=insulin_subtype,  # M236c
            is_prime=is_prime,  # 2026-07: pen priming
            bolus_suggestion_id=bolus_suggestion_id,  # F1: link návrh↔dávka
        )
        self.db.add(dose)
        await self.db.flush()
        await self.db.refresh(dose)
        return dose

    async def list_since(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 500,
    ) -> list[InsulinDose]:
        query = select(InsulinDose).where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted.is_(False),
        )
        if since:
            query = query.where(InsulinDose.timestamp > since)
        query = query.order_by(InsulinDose.timestamp.asc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def list_changes(
        self,
        user_id: int,
        *,
        after_change_txid: Optional[int] = None,
        after_change_seq: int = 0,
        limit: int = 501,
        watermark: Optional[ChangeWatermark] = None,
    ) -> list[InsulinDose]:
        """Change feed dle POŘADÍ ZÁPISU, včetně tombstonů (migrace 0070).

        Detail a důkaz, proč to zavírá tichou ztrátu dat, je
        v ``repositories/change_feed_keyset.py``.
        """
        return await list_changes_by_seq(
            self.db,
            InsulinDose,
            user_id,
            after_change_txid=after_change_txid,
            after_change_seq=after_change_seq,
            limit=limit,
            watermark=watermark,
        )
