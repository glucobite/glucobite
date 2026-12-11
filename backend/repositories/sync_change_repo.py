"""M3-003 Vlna B/C — change-feed repozitáře pro vedlejší zdravotní domény.

Krevní tlak, HbA1c, váha a rescue eventy (léčba hypo) jedou na PŘESNĚ stejném
kontraktu jako glucose/insulin/meal_events:

- keyset paginace dle POŘADÍ ZÁPISU ``(change_txid, change_seq)`` — NE dle
  klinického ``timestamp`` a od migrace 0070 ani dle ``updated_at``
  (``transaction_timestamp()`` = začátek transakce → tichá ztráta dat; celý
  scénář a důkaz opravy: ``repositories/change_feed_keyset.py``),
- VČETNĚ soft-smazaných řádků (tombstones) → smazání na zařízení A se propíše
  na zařízení B,
- každý dotaz filtruje ``user_id`` (K2 izolace účtů).

✅ ``rescue_events`` z vlny 0070 vypadly (model byl vyhrazený paralelní práci)
a jely na starém časovém kurzoru. **Migrace 0071 je dojela** — mají
``change_txid``/``change_seq`` i trigger, takže jedou na stejném kontraktu jako
všechno ostatní a žádný stream už není výjimka.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import and_, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.blood_pressure import BloodPressureReading
from models.health_readings import Hba1cReading, WeightReading
from models.rescue_event import RescueEvent
from repositories.change_feed_keyset import ChangeWatermark, list_changes_by_seq
from utils.logging import get_logger

logger = get_logger(__name__)


class _ChangeSeqRepository:
    """Sdílená keyset paginace dle ``(change_txid, change_seq)``.

    Potomek nastaví ``model``. Chování 1:1 s GlucoseReadingRepository.list_changes.
    """

    model = None  # nastaví potomek

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_changes(
        self,
        user_id: int,
        *,
        after_change_txid: Optional[int] = None,
        after_change_seq: int = 0,
        limit: int = 501,
        watermark: Optional[ChangeWatermark] = None,
    ) -> list:
        """Change feed dle pořadí zápisu, včetně tombstonů."""
        return await list_changes_by_seq(
            self.db,
            self.model,
            user_id,
            after_change_txid=after_change_txid,
            after_change_seq=after_change_seq,
            limit=limit,
            watermark=watermark,
        )


class _UpdatedAtChangeRepository:
    """LEGACY keyset dle ``(updated_at, id)``.

    ⚠️ Od migrace 0071 **nemá uživatele** — všech sedm streamů jede sekvenčně.
    Schválně se nemaže: je to jediná implementace časové cesty a
    ``services/sync_service.py`` ji potřebuje pro případ, kdy by přibyl nový
    stream dřív, než mu doběhne migrace (a jako doklad, jak feed vypadal).
    Nepoužívat pro nic nového: ``updated_at`` je razítko ZAČÁTKU transakce,
    ne okamžiku zápisu — přesně ta tichá ztráta dat, kvůli které vzniklo 0070.
    """

    model = None  # nastaví potomek

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def list_changes(
        self,
        user_id: int,
        *,
        after_updated_at: Optional[datetime] = None,
        after_id: int = 0,
        limit: int = 501,
        watermark: Optional[ChangeWatermark] = None,
    ) -> list:
        """Change-time feed including soft-delete tombstones.

        ``watermark`` se tu ignoruje — časový kurzor nemá čím se o ID transakcí
        opřít. Parametr je v signatuře jen kvůli jednotnému volání ze služby.
        """
        del watermark
        model = self.model
        query = select(model).where(model.user_id == user_id)
        if after_updated_at is not None:
            query = query.where(or_(
                model.updated_at > after_updated_at,
                and_(
                    model.updated_at == after_updated_at,
                    model.id > after_id,
                ),
            ))
        query = query.order_by(
            model.updated_at.asc(), model.id.asc()
        ).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())


class BloodPressureChangeRepository(_ChangeSeqRepository):
    """Change feed pro ``blood_pressure_readings`` (tombstone = is_deleted)."""

    model = BloodPressureReading


class Hba1cChangeRepository(_ChangeSeqRepository):
    """Change feed pro ``hba1c_readings`` (tombstone = is_deleted)."""

    model = Hba1cReading


class WeightChangeRepository(_ChangeSeqRepository):
    """Change feed pro ``weight_readings`` (tombstone = is_deleted)."""

    model = WeightReading


class RescueEventChangeRepository(_ChangeSeqRepository):
    """Change feed pro ``rescue_events`` (tombstone = is_deleted, migrace 0061).

    Migrace 0071: přepnuto z časového kurzoru na ``(change_txid, change_seq)``.
    Starý (v1, časový) kurzor od klienta se při prvním pullu jednorázově
    přepočte — ``services/sync_service.py::pull_change_feed``.
    """

    model = RescueEvent
