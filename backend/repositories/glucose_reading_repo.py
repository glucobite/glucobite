from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from repositories.change_feed_keyset import ChangeWatermark, list_changes_by_seq
from services import cgm_source_priority
from utils.logging import get_logger

logger = get_logger(__name__)

#: Okno, ze kterého se arbitruje „aktuální hodnota". Musí být pohodlně větší než
#: nejřidší kadence zdroje (Dexcom ~5 min) i než práh čerstvosti (15 min), aby
#: pomalejší senzor vůbec byl mezi kandidáty. Jeden krátký indexovaný dotaz.
CURRENT_LOOKBACK = timedelta(minutes=45)


class GlucoseReadingRepository:
    """All SQL for GlucoseReading lives here and only here."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db

    async def get_by_idempotency_key(
        self, user_id: int, idempotency_key: str
    ) -> Optional[GlucoseReading]:
        result = await self.db.execute(
            select(GlucoseReading).where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.idempotency_key == idempotency_key,
            )
        )
        return result.scalar_one_or_none()

    async def create(
        self,
        user_id: int,
        value: float,
        timestamp: datetime,
        source: str,
        idempotency_key: str,
        sensor_serial: Optional[str] = None,
        raw_value: Optional[int] = None,
        is_calibration: bool = False,
        quality_flag: Optional[str] = None,
    ) -> GlucoseReading:
        # `quality_flag` plní VÝHRADNĚ serverový ingest přes
        # `services.cgm_ingest_guard` (pollery; ⭐ B-3 28. 10. 2026 i příjem
        # z telefonu pro zdroje bez polleru — počítá SERVER). Z API (mobil) sem nikdy
        # nepřijde — schéma GlucoseReadingItem ho záměrně nemá, aby si klient
        # nemohl označit/odznačit data sám.
        reading = GlucoseReading(
            user_id=user_id,
            value=value,
            timestamp=timestamp,
            source=source,
            idempotency_key=idempotency_key,
            sensor_serial=sensor_serial,
            raw_value=raw_value,
            is_calibration=is_calibration,
            quality_flag=quality_flag,
        )
        self.db.add(reading)
        await self.db.flush()
        await self.db.refresh(reading)
        return reading

    async def list_since(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 1440,
        newest_first: bool = False,
    ) -> list[GlucoseReading]:
        # AUDIT-FIX 2026-06: newest_first → vrátí NEJNOVĚJŠÍCH `limit` záznamů
        # (DESC). Bez něj `ASC + limit` vracelo NEJSTARŠÍCH 1440 → po reinstalaci
        # appka nedostala recent data (graf prázdný/jen pár hodin), i když server
        # má měsíce historie. Default ASC zachován kvůli stávající kurzorové
        # paginaci.
        query = select(GlucoseReading).where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.is_deleted.is_(False),
        )
        if since:
            query = query.where(GlucoseReading.timestamp > since)
        if newest_first:
            query = query.order_by(GlucoseReading.timestamp.desc()).limit(limit)
        else:
            query = query.order_by(GlucoseReading.timestamp.asc()).limit(limit)
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def list_recent_for_arbitration(
        self,
        user_id: int,
        *,
        now: Optional[datetime] = None,
        lookback: timedelta = CURRENT_LOOKBACK,
    ) -> list[GlucoseReading]:
        """Čerstvá SENZOROVÁ čtení, ze kterých se vybírá „aktuální glykémie".

        JEDINÝ dotaz, který krmí obě arbitráže:
        :func:`services.cgm_source_priority.select_current` (zobrazení/kalkulačka)
        i :func:`services.cgm_source_priority.worst_case_per_source` (alarmy).

        Filtry jsou ZÁMĚRNĚ shodné s tím, co dosud dělala bolusová revalidace
        (nejpřísnější z pěti dřívějších kopií): bez smazaných, bez kalibrací,
        bez ručních zadání, nic z budoucnosti. Kalibrace ani prst z glukometru
        nejsou průběžné měření senzoru a nesmí přebít CGM.

        ⚠️ ``quality_flag`` se ZÁMĚRNĚ nefiltruje — viz `cgm_ingest_guard`
        („označujeme, nezahazujeme"); alarm nesmí přijít o hodnotu kvůli
        heuristice kvality.
        """
        now = now or datetime.now(timezone.utc)
        result = await self.db.execute(
            select(GlucoseReading)
            .where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.is_deleted.is_(False),
                GlucoseReading.is_calibration.is_(False),
                GlucoseReading.source != "manual",
                GlucoseReading.timestamp >= now - lookback,
                GlucoseReading.timestamp <= now,
            )
            .order_by(GlucoseReading.timestamp.desc())
            .limit(200)
        )
        return list(result.scalars().all())

    async def get_current(
        self,
        user_id: int,
        preference: Optional[cgm_source_priority.CgmSourcePreference] = None,
        *,
        now: Optional[datetime] = None,
    ) -> cgm_source_priority.Selection:
        """„Aktuální glykémie" podle uživatelské priority zdroje.

        Bez ``preference`` (nebo s výchozí) je chování TOTOŽNÉ s dosavadním
        „nejnovější vyhrává".

        Alarmová cesta (K2-1 / K3-1, 25. 9. 2026 — *„beru ten s prioritou na
        všechno včetně alarmů"*) vybírá zdroj přes
        ``cgm_source_priority.select_for_alarm`` (= tentýž výběr, prioritní
        mlčí > 15 min ⇒ druhý zdroj). Tahle metoda vrací celý ``Selection``
        pro zobrazení; pro alarm použij ``select_for_alarm``.
        (Do 25. 9. tu stálo „⛔ NEVOLAT z alarmové cesty" — zrušené pravidlo #2.)
        """
        readings = await self.list_recent_for_arbitration(user_id, now=now)
        return cgm_source_priority.select_current(readings, preference, now=now)

    async def get_alarm_worst_case(
        self,
        user_id: int,
        *,
        now: Optional[datetime] = None,
    ) -> Optional[cgm_source_priority.SourceReading]:
        """Nejnižší čerstvá hodnota napříč VŠEMI zdroji — ⚠️ JEN STATISTIKA.

        🔁 K2-1 / K3-1 (25. 9. 2026): ⛔ NEPOUŽÍVÁ SE pro alarm. Dřív to byla
        alarmová metoda podle zrušeného pravidla #2 („hypo z kteréhokoli
        zdroje"). Majitel rozhodl *„beru ten s prioritou na všechno včetně
        alarmů"* ⇒ alarm vybírá ``cgm_source_priority.select_for_alarm``.
        K 25. 9. 2026 ji v produkčním kódu nikdo nevolá (grep, V1-Z);
        ponechána kvůli zpětné kompatibilitě / případné statistice.
        """
        readings = await self.list_recent_for_arbitration(user_id, now=now)
        return cgm_source_priority.worst_case_per_source(readings, now=now)

    async def list_changes(
        self,
        user_id: int,
        *,
        after_change_txid: Optional[int] = None,
        after_change_seq: int = 0,
        limit: int = 501,
        watermark: Optional[ChangeWatermark] = None,
    ) -> list[GlucoseReading]:
        """Change feed dle POŘADÍ ZÁPISU, včetně tombstonů.

        Migrace 0070: řadí ``(change_txid, change_seq)``, ne ``(updated_at, id)``.
        Časové razítko je ``transaction_timestamp()`` = začátek transakce, takže
        dlouhý push glykémií commitnul po krátkém zápisu polleru, ale se starším
        razítkem → kurzor jeho řádky přeskočil a klient je nikdy nedostal.
        Logika (včetně vodoznaku ``xmin``, který zavírá díru mezi INSERT
        a COMMIT) žije v ``repositories/change_feed_keyset.py``.
        """
        return await list_changes_by_seq(
            self.db,
            GlucoseReading,
            user_id,
            after_change_txid=after_change_txid,
            after_change_seq=after_change_seq,
            limit=limit,
            watermark=watermark,
        )
