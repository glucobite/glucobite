import asyncio
import uuid
from typing import Optional

from fastapi import HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal_event import MealEvent
from repositories.meal_category_repo import MealCategoryRepository
from repositories.meal_event_repo import MealEventRepository
from repositories.meal_repo import MealRepository
from schemas.meal_event import MealEventCreate, MealEventUpdate
from services.audit_service import AuditService
# SYSTEMFIX 2026-07: symetrický re-link jídlo→dávka PŘI INGESTU JÍDLA. Dose→meal
# auto-link běží jen při ingestu DÁVKY, takže dávka naskenovaná DŘÍV než se
# zaloguje jídlo zůstala volná napořád. Tato cesta doplňuje opačný směr.
from services.dose_enrichment import auto_link_meal_to_dose
# T2-B (O4b A): snímek výživy při zápisu jídla. ⛔ Do výpočtu dávky nevstupuje.
from services import meal_nutrition
# ⭐ C04 / NEW18 (V2b-A2, Q4 A 🔁): jednotná přestavba historie jídla.
from services.meal_protocol_rebuild import (
    po_zalozeni_jidel,
    prestav_po_zmene_jidla,
)
from services.recalc_invalidation import invalidate_after_meal_change
from utils.errors import AppError
from utils.logging import get_logger
from utils.tasks import fire_and_forget
from utils.text import sanitize_text
from utils.time_utils import now_utc

logger = get_logger(__name__)


class MealEventService:
    """
    Business logic for meal events.
    Orchestrates: repo → audit → fire_and_forget background work.
    SQL only in repositories. All create_task() calls go through fire_and_forget().

    🗑️ 2026-09-17: odsud zmizel ``_dispatch_owner_integrations`` — odchozí zápis
    každého jídla do Home Assistantu a InfluxDB. ⛔ Nevracet ho v původní podobě
    (uměl jediného uživatele z ``INTEGRATIONS_USER_ID``).
    Celý příběh: ``docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md``.
    """

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = MealEventRepository(db)
        self.meal_repo = MealRepository(db)
        self.cat_repo = MealCategoryRepository(db)
        self.audit = AuditService(db)

    async def _obnov(self, event: MealEvent) -> None:
        """Po přestavbě (vlastní commit/rollback) znovu načti vrácený záznam —
        rollback by ho jinak nechal „expired" a serializace odpovědi by
        spadla. ⛔ Nikdy nevyhodí."""
        try:
            await self.db.refresh(event)
        except Exception as exc:  # noqa: BLE001
            logger.warning("meal_event.refresh_after_rebuild_failed",
                           event_id=getattr(event, "id", None), error=str(exc)[:200])

    async def get_or_404(self, event_id: int, user_id: int) -> MealEvent:
        event = await self.repo.get_by_id(event_id, user_id)
        if not event:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=AppError.EVENT_NOT_FOUND,
            )
        return event

    async def list_paginated(
        self,
        user_id: int,
        page: int = 1,
        page_size: int = 20,
        from_dt=None,
        to_dt=None,
    ) -> tuple[list[MealEvent], int]:
        page_size = min(page_size, 100)
        return await self.repo.list_paginated(
            user_id, page=page, page_size=page_size, from_dt=from_dt, to_dt=to_dt
        )

    async def search(
        self,
        user_id: int,
        q: str,
        limit: int = 50,
    ) -> list[MealEvent]:
        """H2: Server-side search of meal events by name/note (ILIKE).

        Mirrors list_paginated's clamping — caps the result set so a huge match
        can't blow up the response. Min query length is enforced at the router.
        """
        limit = min(max(limit, 1), 200)
        return await self.repo.search(user_id, q.strip(), limit=limit)

    async def create(self, data: MealEventCreate, user_id: int) -> MealEvent:
        # Resolve name snapshot — required even when meal is later deleted
        meal_name_snapshot: str = ""
        category_snapshot: Optional[str] = None
        meal = None

        if data.meal_id:
            # ⭐ U2-F1-2 (7. 10. 2026, „Zmrzlina 404"): záznam jídla je HISTORIE
            # (co člověk snědl), ne úprava katalogu. Telefon může poslat záznam
            # s odkazem na VLASTNÍ položku, kterou mezitím soft-smazal
            # (`meals.is_active = false`) — dřív `get_by_id` (jen aktivní) ⇒
            # 404 MEAL_NOT_FOUND ⇒ záznam v telefonu navždy blokovaný.
            # Teď se najde i smazaná vlastní položka; `meal_id` se PONECHÁ
            # (stejně jako u záznamů zapsaných před smazáním — smazání katalogu
            # meal_events ani protokoly nemění). Smazanou položku katalog,
            # /recent, /favorites, /search ani /stats dál nenabízí (filtrují
            # `is_active`) ⇒ nic se „neoživí". Cizí / neexistující id dál 404.
            meal = await self.meal_repo.get_by_id_any_state(data.meal_id, user_id)
            if not meal:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=AppError.MEAL_NOT_FOUND,
                )
            meal_name_snapshot = meal.name
            if meal.category_id:
                cat = await self.cat_repo.get_by_id(meal.category_id, user_id)
                category_snapshot = cat.name if cat else None

        if data.meal_name_override:
            meal_name_snapshot = meal_name_snapshot or sanitize_text(data.meal_name_override)

        if not meal_name_snapshot:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=AppError.VALIDATION_ERROR,
            )

        event = await self.repo.create(
            user_id=user_id,
            idempotency_key=data.idempotency_key,
            meal_name_snapshot=sanitize_text(meal_name_snapshot),
            timestamp=data.timestamp,
            portion_value=data.portion_value,
            portion_unit=sanitize_text(data.portion_unit),
            meal_id=data.meal_id,
            category_snapshot=category_snapshot,
            note=sanitize_text(data.note) if data.note else None,
            source=data.source,
            # T2-B (O4b A): snímek výživy — od klienta, jinak z katalogu.
            nutrition=meal_nutrition.snapshot_fields(
                catalog=meal,
                portion_value=data.portion_value,
                portion_unit=data.portion_unit,
                client_values=meal_nutrition.client_values_from(data),
            ),
        )

        # SYSTEMFIX 2026-07: symetrický re-link jídlo→dávka PŘI INGESTU JÍDLA.
        # Když pero bylo naskenováno DŘÍV než jídlo, dávka zůstala volná; teď ji
        # (rapid, ne-prime, ±30 min, jen pokud jídlo dávku nemá) navážeme. Vlastní
        # SAVEPOINT + try/except — chyba re-linku NIKDY neshodí uložení jídla
        # (zrcadlí insulin_service.create_batch dose→meal cestu).
        try:
            async with self.db.begin_nested():
                await auto_link_meal_to_dose(self.db, event, user_id)
        except Exception as link_exc:
            logger.warning(
                "meal_event.meal_to_dose_link_failed",
                event_id=event.id,
                error=str(link_exc),
            )

        await self.audit.log(
            action="meal_event.created",
            user_id=user_id,
            entity_type="meal_event",
            entity_id=event.id,
            new_value={
                "meal_name": meal_name_snapshot,
                "portion": f"{data.portion_value} {data.portion_unit}",
            },
        )
        await self.db.commit()

        # M261: protokol jídla (kontext pro návrh z historie).
        # ⭐ C04 / NEW18 (V2b-A2): dřív fire-and-forget ve vlastní session ⇒
        # závod s přestavbou po dávce, která přijde hned po jídle (mobil posílá
        # jídla a pak dávky, R2 bod C) — dva souběžné zápisy mohly založit dva
        # protokoly jednomu jídlu. Teď inline PO commitu přes modul přestavby;
        # ⛔ nikdy nevyhodí (uložení jídla je už commitnuté).
        cas_jidla = event.timestamp  # 🪤 před přestavbou (rollback by objekt expiroval)
        await po_zalozeni_jidel(self.db, user_id, (event.id,), duvod="meal_create")
        await self._obnov(event)
        # ⭐ K4 (N1, Q-A4 A): nové jídlo mění ISF izolaci korekcí kolem sebe
        # (K5-1 bod 2/3) a meal AUC ⇒ stejná invalidace jako úprava/smazání,
        # ISF jen v úzkém okně kolem času jídla. Na pozadí, ⛔ nikdy nevyhodí.
        asyncio.create_task(fire_and_forget(
            invalidate_after_meal_change(user_id, casy_jidel=[cas_jidla]),
            "meal_create_recalc"))

        logger.info("meal_event.created", event_id=event.id, user_id=user_id)
        return event

    async def update(self, event_id: int, data: MealEventUpdate, user_id: int) -> MealEvent:
        event = await self.get_or_404(event_id, user_id)
        stary_cas = event.timestamp  # ⭐ C04: přestavět i okolí starého času

        fields: dict = {}
        if data.timestamp is not None:
            fields["timestamp"] = data.timestamp
        if data.portion_value is not None:
            fields["portion_value"] = data.portion_value
        if data.portion_unit is not None:
            fields["portion_unit"] = sanitize_text(data.portion_unit)
        if data.note is not None:
            fields["note"] = sanitize_text(data.note)
        fields.update(await self._nutrition_after_update(event, data, user_id))

        event = await self.repo.update(event, **fields)
        await self.db.commit()
        logger.info("meal_event.updated", event_id=event_id, user_id=user_id)
        # L-02 (AUDIT-CODEX 2026-07): editace času/porce mění AUC/missed-bolus
        # (recalc je přepíše dle nového času) i ISF izolaci → přepočítej
        # navazná meal + ISF okna (best-effort, nesmí shodit už commitnutý edit).
        asyncio.create_task(fire_and_forget(
            invalidate_after_meal_change(user_id), "meal_update_recalc"))
        # ⭐ C04 (Q4 A 🔁, V2b-A2): změna porce/času ⇒ přestavět protokol jídla
        # a sousedů (starý i nový čas), vyhodnocení spočítat znovu.
        # ⛔ Nikdy nevyhodí (úprava je už commitnutá).
        await prestav_po_zmene_jidla(
            self.db, user_id, (stary_cas, event.timestamp), (event_id,),
            duvod="meal_update",
        )
        await self._obnov(event)
        return event

    async def _nutrition_after_update(
        self, event: MealEvent, data: MealEventUpdate, user_id: int
    ) -> dict:
        """T2-B (O4b A): co se stane se snímkem výživy při úpravě záznamu.

        1. Klient poslal snímek ⇒ uloží se jeho (``'client'``).
        2. Změnila se porce se STEJNOU jednotkou ⇒ existující snímek se
           přeškáluje poměrem porcí (hodnoty katalogu z doby zápisu zůstanou —
           pozdější oprava katalogu historii nepřepíše).
        3. Změnila se jednotka / snímek nešel přeškálovat ⇒ nový snímek
           z AKTUÁLNÍHO katalogu, a když nejde, snímek se vynuluje
           (⛔ radši „nevím" než staré číslo k jiné porci).
        Jinak beze změny.
        """
        client = meal_nutrition.client_values_from(data)
        if client is not None:
            return meal_nutrition.snapshot_fields(
                catalog=None, portion_value=None, portion_unit=None,
                client_values=client,
            )
        new_pv = data.portion_value if data.portion_value is not None else event.portion_value
        new_pu = (
            sanitize_text(data.portion_unit) if data.portion_unit is not None
            else event.portion_unit
        )
        unit_changed = (new_pu or "").strip().casefold() != (event.portion_unit or "").strip().casefold()
        value_changed = new_pv != event.portion_value
        if not unit_changed and not value_changed:
            return {}
        if not unit_changed:
            scaled = meal_nutrition.rescaled_snapshot(event, new_pv)
            if scaled is not None:
                return scaled
        catalog = (
            await self.meal_repo.get_by_id(event.meal_id, user_id)
            if event.meal_id else None
        )
        return meal_nutrition.snapshot_fields(
            catalog=catalog, portion_value=new_pv, portion_unit=new_pu,
        )

    async def set_photo_path(self, event_id: int, user_id: int, path: str) -> MealEvent:
        """F5: uloží relativní cestu k fotce na meal event (po uložení souboru
        přes storage_service). Ověří vlastnictví přes get_or_404."""
        event = await self.get_or_404(event_id, user_id)
        event = await self.repo.update(event, photo_path=path)
        await self.db.commit()
        logger.info("meal_event.photo_set", event_id=event_id, user_id=user_id)
        return event

    async def delete(self, event_id: int, user_id: int) -> None:
        event = await self.get_or_404(event_id, user_id)
        cas_jidla = event.timestamp  # ⭐ C04: sousedé smazaného jídla
        await self.repo.soft_delete(event)
        # L-02 (AUDIT-CODEX 2026-07): odvozená data jídla zneplatni ATOMICKY v
        # téže transakci jako soft-delete (FK CASCADE/SET NULL se u soft-delete
        # nespustí, proto ručně) — meal_responses, missed_bolus_events,
        # meal_protocols smaž; navázané dávky odpoj (meal_event_id → NULL).
        await self.repo.invalidate_derived_for_meal(user_id, event_id)
        await self.audit.log(
            action="meal_event.deleted",
            user_id=user_id,
            entity_type="meal_event",
            entity_id=event_id,
        )
        await self.db.commit()
        # L-02: best-effort přepočet navazných oken (meal AUC + ISF) — odpojené
        # dávky mění ISF izolaci a full-historical uklidí případné sirotky.
        # Fire-and-forget: chyba přepočtu NESMÍ shodit už commitnuté mazání.
        asyncio.create_task(fire_and_forget(
            invalidate_after_meal_change(user_id), "meal_delete_recalc"))
        # ⭐ C04 (V2b-A2): smazání mění sdílený bolus, „hodin od posledního
        # jídla" a uvolní dávky ⇒ přestavět sousední jídla (samo smazané se
        # přeskočí). ⛔ Nikdy nevyhodí.
        await prestav_po_zmene_jidla(
            self.db, user_id, (cas_jidla,), (), duvod="meal_delete",
        )
        logger.info("meal_event.deleted", event_id=event_id, user_id=user_id)

    async def duplicate(self, event_id: int, user_id: int) -> MealEvent:
        """
        Create a copy of an existing event with current timestamp and a new idempotency key.
        Used by the 'repeat last meal' button in Quick Add.
        """
        source = await self.get_or_404(event_id, user_id)

        new_event = await self.repo.create(
            user_id=user_id,
            idempotency_key=str(uuid.uuid4()),
            meal_name_snapshot=source.meal_name_snapshot,
            timestamp=now_utc(),
            portion_value=source.portion_value,
            portion_unit=source.portion_unit,
            meal_id=source.meal_id,
            category_snapshot=source.category_snapshot,
            note=source.note,
            source="duplicate",
            # T2-B (O4b A): stejná porce ⇒ stejný snímek (i jeho původ).
            nutrition={
                col: getattr(source, col, None)
                for col in (*meal_nutrition.EVENT_NUTRITION_COLUMNS,
                            "nutrition_source", "nutrition_snapshot_at")
            },
        )

        # SYSTEMFIX 2026-07: „opakovat jídlo" je taky ingest jídla → symetrický
        # re-link jídlo→dávka (viz create). Vlastní SAVEPOINT — chyba re-linku
        # NIKDY neshodí uložení duplikátu.
        try:
            async with self.db.begin_nested():
                await auto_link_meal_to_dose(self.db, new_event, user_id)
        except Exception as link_exc:
            logger.warning(
                "meal_event.meal_to_dose_link_failed",
                event_id=new_event.id,
                error=str(link_exc),
            )

        await self.audit.log(
            action="meal_event.created",
            user_id=user_id,
            entity_type="meal_event",
            entity_id=new_event.id,
            new_value={"duplicated_from": event_id},
        )
        await self.db.commit()

        # ⭐ NEW18 (V2b-A2): „opakovat jídlo" dřív protokol nezaložilo vůbec.
        # Stejná cesta jako create; ⛔ nikdy nevyhodí.
        cas_jidla = new_event.timestamp
        await po_zalozeni_jidel(self.db, user_id, (new_event.id,), duvod="meal_duplicate")
        await self._obnov(new_event)
        # ⭐ K4 (N1, Q-A4 A): jako create.
        asyncio.create_task(fire_and_forget(
            invalidate_after_meal_change(user_id, casy_jidel=[cas_jidla]),
            "meal_duplicate_recalc"))

        logger.info("meal_event.duplicated", source_id=event_id, new_id=new_event.id)
        return new_event

    async def get_last(self, user_id: int) -> Optional[MealEvent]:
        return await self.repo.get_last_for_user(user_id)


async def _build_meal_protocol(db: AsyncSession, user_id: int, meal_event_id: int) -> None:
    """M261/M288: Fire-and-forget wrapper for building meal protocol.

    🔁 V2b-A2 (2026-09-25): ``create`` už tudy nejde (inline přes
    ``services/meal_protocol_rebuild.po_zalozeni_jidel``). Ponecháno pro
    případné externí volající.

    IMPORTANT: Creates its own DB session — the request session (db) is closed
    after the HTTP response returns, so we cannot use it in a background task.
    """
    from database import AsyncSessionLocal
    from services.meal_protocol_service import build_protocol
    async with AsyncSessionLocal() as session:
        await build_protocol(session, user_id, meal_event_id)
