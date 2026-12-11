from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import delete, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.meal_response import MealResponse
from models.missed_bolus_event import MissedBolusEvent
from repositories.change_feed_keyset import ChangeWatermark, list_changes_by_seq
from utils.logging import get_logger

logger = get_logger(__name__)


class MealEventRepository:
    """All SQL for MealEvent model lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_id(self, event_id: int, user_id: int) -> Optional[MealEvent]:
        result = await self.db.execute(
            select(MealEvent).where(
                MealEvent.id == event_id,
                MealEvent.user_id == user_id,
                MealEvent.deleted_at.is_(None),
            )
        )
        return result.scalar_one_or_none()

    async def list_paginated(
        self,
        user_id: int,
        page: int = 1,
        page_size: int = 20,
        from_dt: Optional[datetime] = None,
        to_dt: Optional[datetime] = None,
        category_id: Optional[int] = None,
    ) -> tuple[list[MealEvent], int]:
        query = select(MealEvent).where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
        )
        if from_dt:
            query = query.where(MealEvent.timestamp >= from_dt)
        if to_dt:
            query = query.where(MealEvent.timestamp <= to_dt)

        count_result = await self.db.execute(
            select(func.count()).select_from(query.subquery())
        )
        total = count_result.scalar_one()

        query = (
            query.order_by(MealEvent.timestamp.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        result = await self.db.execute(query)
        return list(result.scalars().all()), total

    async def search(
        self,
        user_id: int,
        q: str,
        limit: int = 50,
    ) -> list[MealEvent]:
        """
        H2: Search meal events by meal name snapshot or note (ILIKE).
        Returns the user's non-deleted events whose name/note matches, newest
        first. Lets the Deník find historical meals that were never pulled to
        the local DB. Min length is enforced at the service/router layer.
        """
        pattern = f"%{q}%"
        query = (
            select(MealEvent)
            .where(
                MealEvent.user_id == user_id,
                MealEvent.deleted_at.is_(None),
                or_(
                    MealEvent.meal_name_snapshot.ilike(pattern),
                    MealEvent.note.ilike(pattern),
                ),
            )
            .order_by(MealEvent.timestamp.desc())
            .limit(limit)
        )
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def create(
        self,
        user_id: int,
        idempotency_key: str,
        meal_name_snapshot: str,
        timestamp: datetime,
        portion_value: float,
        portion_unit: str,
        meal_id: Optional[int] = None,
        category_snapshot: Optional[str] = None,
        note: Optional[str] = None,
        source: str = "web",
        nutrition: Optional[dict] = None,
    ) -> MealEvent:
        """
        T2-B (O4b A): ``nutrition`` = sloupce ``nutrition_*`` snímku výživy
        (``services.meal_nutrition.snapshot_fields``); None = bez snímku.
        Při idempotency hitu se NEMĚNÍ (vrací se existující záznam).

        Idempotency check: if a record with this user_id + idempotency_key
        already exists, return it without creating a duplicate.
        """
        existing = await self.db.scalar(
            select(MealEvent).where(
                MealEvent.idempotency_key == idempotency_key,
                MealEvent.user_id == user_id,
            )
        )
        if existing:
            logger.info("meal_event.idempotency_hit", event_id=existing.id)
            return existing

        event = MealEvent(
            user_id=user_id,
            meal_id=meal_id,
            meal_name_snapshot=meal_name_snapshot,
            category_snapshot=category_snapshot,
            idempotency_key=idempotency_key,
            timestamp=timestamp,
            portion_value=portion_value,
            portion_unit=portion_unit,
            note=note,
            source=source,
            **(nutrition or {}),
        )
        self.db.add(event)
        await self.db.flush()
        await self.db.refresh(event)
        return event

    async def update(self, event: MealEvent, **fields) -> MealEvent:
        for key, value in fields.items():
            setattr(event, key, value)
        await self.db.flush()
        await self.db.refresh(event)
        return event

    async def soft_delete(self, event: MealEvent) -> None:
        """Soft delete — never hard-delete meal events."""
        event.deleted_at = datetime.now(timezone.utc)
        await self.db.flush()

    async def invalidate_derived_for_meal(
        self, user_id: int, meal_event_id: int
    ) -> None:
        """L-02 (AUDIT-CODEX 2026-07): ručně zneplatní VŠECHNA odvozená data
        jídla při SOFT-delete. DB FK ondelete=CASCADE/SET NULL se u soft-delete
        (jen se nastaví ``deleted_at``) NESPUSTÍ, takže odvozené řádky by jinak
        osiřely a report/statistiky by je dál braly. Děláme to ručně a
        tenant-scoped (jen řádky daného usera):

          * meal_responses      — smaž (AUC/peak výsledek jídla)
          * missed_bolus_events — smaž
          * meal_protocols       — smaž (příběh jídla; FK je SET NULL, ale
                                   protokol bez jídla je bezcenný)
          * insulin_doses.meal_event_id → NULL — zrcadlí FK SET NULL z
                                   hard-delete: dávka navázaná na smazané jídlo
                                   se stane 'free' korekcí (správně pro
                                   matched/free IOB split i ISF izolaci).
                                   AUD8-043: odpojení jde přes kanonický helper
                                   ``set_dose_meal_link(db, dose, None)``, který
                                   kromě FK nuluje i ``meal_carbs_snapshot``.

        AUD8-043 (2026-07-31, P2): dřív se tady dělal BULK UPDATE, který nulo­val
        JEN ``meal_event_id``. Odvozený carb snapshot (``meal_carbs_snapshot`` /
        ``_at``, migrace 0056) na dávce zůstal — a de-id ML export
        (``services/deid_dataset._insulin_rows``) ho čte NEZÁVISLE na jídle.
        Smazané jídlo tak dál posílalo své sacharidy do trénovacích dat modelu
        (a uživatelovo „smaž to" se v derivátech neprojevilo). Nově se používá
        stejná cesta jako u kanonického unlinku, takže existuje JEDNO místo
        pravdy o tom, co všechno se při odpojení dávky od jídla ruší.

        Volá se v rámci mazací transakce (atomicky se soft-delete); commit
        provede volající service (MealEventService.delete).
        """
        await self.db.execute(
            delete(MealResponse).where(
                MealResponse.user_id == user_id,
                MealResponse.meal_event_id == meal_event_id,
            )
        )
        await self.db.execute(
            delete(MissedBolusEvent).where(
                MissedBolusEvent.user_id == user_id,
                MissedBolusEvent.meal_event_id == meal_event_id,
            )
        )
        await self.db.execute(
            delete(MealProtocol).where(
                MealProtocol.user_id == user_id,
                MealProtocol.meal_event_id == meal_event_id,
            )
        )
        # AUD8-043: NE bulk UPDATE — odpojení musí projít kanonickým helperem,
        # jinak na dávce zůstane osiřelý carb snapshot (viz docstring). Dávek
        # na jedno jídlo je jednotky, takže smyčka je zanedbatelná.
        # Lokální import = obrana proti cyklu repositories ↔ services.
        from services.dose_enrichment import set_dose_meal_link

        doses = (
            await self.db.execute(
                select(InsulinDose).where(
                    InsulinDose.user_id == user_id,
                    InsulinDose.meal_event_id == meal_event_id,
                )
            )
        ).scalars().all()
        for dose in doses:
            await set_dose_meal_link(self.db, dose, None)
        await self.db.flush()

    async def get_last_for_user(self, user_id: int) -> Optional[MealEvent]:
        result = await self.db.execute(
            select(MealEvent)
            .where(MealEvent.user_id == user_id, MealEvent.deleted_at.is_(None))
            .order_by(MealEvent.timestamp.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def cleanup_deleted(self, older_than_days: int = 90) -> int:
        """Hard-delete soft-deleted events older than N days. Returns count."""
        from sqlalchemy import delete

        cutoff = datetime.now(timezone.utc)
        from datetime import timedelta
        cutoff = cutoff - timedelta(days=older_than_days)

        result = await self.db.execute(
            delete(MealEvent).where(
                MealEvent.deleted_at.is_not(None),
                MealEvent.deleted_at < cutoff,
            )
        )
        await self.db.flush()
        return result.rowcount

    async def list_changes(
        self,
        user_id: int,
        *,
        after_change_txid: Optional[int] = None,
        after_change_seq: int = 0,
        limit: int = 501,
        watermark: Optional[ChangeWatermark] = None,
    ) -> list[MealEvent]:
        """Change feed dle POŘADÍ ZÁPISU, včetně ``deleted_at`` tombstonů (0070).

        Detail a důkaz, proč to zavírá tichou ztrátu dat, je
        v ``repositories/change_feed_keyset.py``.
        """
        return await list_changes_by_seq(
            self.db,
            MealEvent,
            user_id,
            after_change_txid=after_change_txid,
            after_change_seq=after_change_seq,
            limit=limit,
            watermark=watermark,
        )
