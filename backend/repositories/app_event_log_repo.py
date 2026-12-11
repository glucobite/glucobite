from datetime import datetime
from typing import Optional

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from models.app_event_log import AppEventLog
from utils.field_crypto import encrypt_json
from utils.logging import get_logger

logger = get_logger(__name__)


class AppEventLogRepository:
    """All SQL for AppEventLog lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_idempotency_key(
        self, user_id: int, idempotency_key: str
    ) -> Optional[AppEventLog]:
        result = await self.db.execute(
            select(AppEventLog).where(
                AppEventLog.user_id == user_id,
                AppEventLog.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        user_id: int,
        event_type: str,
        event_ts: datetime,
        idempotency_key: str,
        payload: Optional[dict] = None,
    ) -> AppEventLog:
        """Single-row insert (vrací ORM objekt). Batch ingest nově jede přes
        create_batch_bulk (S-04); tahle metoda zůstává pro jednotlivé zápisy."""
        event = AppEventLog(
            user_id=user_id,
            event_type=event_type,
            event_ts=event_ts,
            idempotency_key=idempotency_key,
            # D-02: payload (JSONB) šifrujeme at-rest → {"_enc": token} (validní
            # JSON pro JSONB). None projde beze změny (nullable sloupec).
            payload=encrypt_json(payload),
        )
        self.db.add(event)
        await self.db.flush()
        await self.db.refresh(event)
        return event

    async def create_batch_bulk(self, rows: list[dict]) -> int:
        """S-04 (AUDIT-CODEX-3 2026-07): bulk upsert celé dávky JEDNÍM
        ``INSERT ... ON CONFLICT (user_id, idempotency_key) DO NOTHING
        ... RETURNING id`` — místo per-event SELECT + SAVEPOINT + flush +
        refresh (stejný vzor jako C3 v routers/health_connect.save_hr_batch).
        Duplicity (ať už proti DB, nebo uvnitř téhož statementu) se
        idempotentně přeskočí a NEshodí zbytek dávky (uq_app_event_log_idem).

        ``rows`` = dicty s klíči user_id / event_type / event_ts /
        idempotency_key / payload, kde payload je PLAINTEXT dict | None.

        ⚠️ D-02: payload se ŠIFRUJE TADY, těsně před INSERTem (encrypt_json →
        ``{"_enc": token}``), úplně stejně jako v create(). Do DB nikdy nejde
        plaintext. encrypt_json je fail-fast: chybějící/rozbitý
        DATA_ENCRYPTION_KEY → výjimka JEŠTĚ PŘED execute → nic se nezapíše
        (service vrstva dávku odmítne; radši selhat než tiše uložit plaintext).

        Vrací počet SKUTEČNĚ vložených řádků (RETURNING konflikty nevrací).
        Záměrně bez flush/refresh per řádek — ingest ORM objekty nepotřebuje.
        """
        if not rows:
            return 0
        encrypted_rows = [
            # D-02 at-rest šifrování payloadu — viz docstring výše.
            {**row, "payload": encrypt_json(row.get("payload"))}
            for row in rows
        ]
        stmt = (
            pg_insert(AppEventLog)
            .values(encrypted_rows)
            .on_conflict_do_nothing(
                index_elements=["user_id", "idempotency_key"]
            )
            .returning(AppEventLog.id)
        )
        result = await self.db.execute(stmt)
        return len(result.fetchall())

    async def list_since(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 500,
    ) -> list[AppEventLog]:
        # Kurzorové čtení „od kdy" — ASC podle event_ts (klient pošle poslední
        # viděný ts jako `since`). Index ix_app_event_log_user_ts to pokrývá.
        query = select(AppEventLog).where(
            AppEventLog.user_id == user_id,
        )
        if since:
            query = query.where(AppEventLog.event_ts > since)
        query = query.order_by(AppEventLog.event_ts.asc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())
