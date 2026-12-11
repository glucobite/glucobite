from datetime import datetime
from typing import Optional

from sqlalchemy.ext.asyncio import AsyncSession

from repositories.app_event_log_repo import AppEventLogRepository
from schemas.app_event import AppEventItem, RejectedItem
from utils.logging import get_logger

logger = get_logger(__name__)


class AppEventService:
    """Business logic for the generic app-event log (F4 catch-all).

    S-04 (AUDIT-CODEX-3 2026-07): ingest předělán z per-event zpracování
    (dedup SELECT + SAVEPOINT/begin_nested + insert + flush + refresh na
    KAŽDOU položku) na JEDEN bulk INSERT ... ON CONFLICT (user_id,
    idempotency_key) DO NOTHING pro celou dávku — viz repo.create_batch_bulk.
    Kontrakt API zůstává: (accepted, duplicate, rejected); idempotence dál
    přes unique uq_app_event_log_idem; D-02 šifrování payloadu ZŮSTÁVÁ
    (encrypt_json volá repositář těsně před INSERTem).

    Audit se sem VĚDOMĚ nepíše — app_event_log je sám o sobě log a je
    vysokoobjemový (F4 = „logovat všechno"); audit každého batche by jen
    zbytečně nafukoval audit_logs. Retention řeší cleanup_tasks (S-04).
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = AppEventLogRepository(db)

    async def create_batch(
        self, items: list[AppEventItem], user_id: int
    ) -> tuple[int, int, list[RejectedItem]]:
        """
        Process batch of app events with idempotency (bulk upsert).
        Returns (accepted_count, duplicate_count, rejected_items).
        """
        duplicates = 0
        rejected: list[RejectedItem] = []

        # In-batch dedup podle idempotency_key — první výskyt vyhrává, další
        # počítáme jako duplicate (stejné chování jako dřívější per-event
        # SELECT, který uviděl flushnutý první výskyt). payload tu zůstává
        # PLAINTEXT — D-02 šifrování dělá repo.create_batch_bulk těsně před
        # INSERTem (jediné místo, ať se token nezabalí dvakrát).
        pending: list[tuple[int, AppEventItem]] = []
        seen_keys: set[str] = set()
        for idx, item in enumerate(items):
            if item.idempotency_key in seen_keys:
                duplicates += 1
                continue
            seen_keys.add(item.idempotency_key)
            pending.append((idx, item))

        accepted = 0
        try:
            accepted = await self.repo.create_batch_bulk(
                [
                    {
                        "user_id": user_id,
                        "event_type": item.event_type,
                        "event_ts": item.event_ts,
                        "idempotency_key": item.idempotency_key,
                        "payload": item.payload,
                    }
                    for _, item in pending
                ]
            )
            # ON CONFLICT DO NOTHING: co RETURNING nevrátil, už bylo v DB.
            duplicates += len(pending) - accepted
        except Exception as exc:
            # Selhání celého statementu — typicky FieldCryptoError (chybějící
            # DATA_ENCRYPTION_KEY → fail-fast, žádný plaintext zápis, viz D-02)
            # nebo výpadek DB. Session může být otrávená → rollback a odmítni
            # všechny pokoušené položky. Klient batch pošle znovu; idempotence
            # zaručí dedup toho, co by případně už uložené bylo.
            await self.db.rollback()
            logger.warning(
                "app_event.bulk_insert_failed",
                user_id=user_id,
                items=len(pending),
                error=str(exc),
            )
            rejected = [
                RejectedItem(index=idx, reason=str(exc)) for idx, _ in pending
            ]

        if accepted > 0:
            await self.db.commit()

        logger.info(
            "app_event.batch_processed",
            user_id=user_id,
            accepted=accepted,
            duplicates=duplicates,
            rejected=len(rejected),
        )
        return accepted, duplicates, rejected

    async def list_since(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 500,
    ):
        return await self.repo.list_since(user_id, since=since, limit=limit)
