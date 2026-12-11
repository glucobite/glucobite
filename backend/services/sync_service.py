import base64
import binascii
import json
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.blood_pressure import BloodPressureReading
from models.glucose_reading import GlucoseReading
from models.health_readings import Hba1cReading, WeightReading
from models.insulin_dose import InsulinDose  # Sprint 8 P2: meal_event_id auto-link
from models.meal_event import MealEvent
from models.rescue_event import RescueEvent
# Kurzor v2 feedu na POŘADÍ ZÁPISU (migrace 0070) — celý důkaz a vodoznak xmin
# žijí tam, tenhle soubor jen orchestruje streamy.
from repositories.change_feed_keyset import (
    convert_time_position,
    read_change_watermark,
    supports_change_seq,
)
from repositories.glucose_reading_repo import GlucoseReadingRepository
from repositories.insulin_dose_repo import InsulinDoseRepository
from repositories.meal_event_repo import MealEventRepository
from repositories.meal_repo import MealRepository
# M3-003 Vlna B/C: change-feed repozitáře vedlejších domén (BP/HbA1c/váha/rescue)
from repositories.sync_change_repo import (
    BloodPressureChangeRepository,
    Hba1cChangeRepository,
    RescueEventChangeRepository,
    WeightChangeRepository,
)
from schemas.sync import SyncEntityResult, SyncPushMealEvent
from services.audit_service import AuditService
# AUDIT-FIX 2026-06 v2: auto-link + subtype-resolve extrahovany do
# services/dose_enrichment.py, aby je mohla volat i druha zapisova cesta
# (InsulinService.create_batch). Zdejsi metody jen deleguji.
from services.dose_enrichment import (
    auto_link_dose_to_meal_event,
    auto_link_dose_to_suggestion,
    auto_link_meal_to_dose,  # SYSTEMFIX 2026-07: symetrický re-link jídlo→dávka
    load_pen_subtypes,
    odpoj_prostrik,  # C18 / DK3 (V2a-Z)
    resolve_bolus_suggestion_id,
    resolve_insulin_subtype,
    znovu_naparovat_po_prostriku,  # ⭐ V2a-2 (b)/(c) (V2b-A2)
)
# ⭐ C04 / NEW18 (V2b-A2, Q4 A 🔁): jednotná přestavba historie jídla.
from services.meal_protocol_rebuild import (
    po_zalozeni_jidel,
    prestav_po_zmene_davky,
)
# T2-B (O4b A): snímek výživy u jídel z pushe. ⛔ Do výpočtu dávky nevstupuje.
from services import meal_nutrition
from utils.logging import get_logger
from utils.text import sanitize_text

logger = get_logger(__name__)


class SyncService:
    """Orchestrates bulk sync push/pull for mobile app."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.glucose_repo = GlucoseReadingRepository(db)
        self.insulin_repo = InsulinDoseRepository(db)
        self.meal_event_repo = MealEventRepository(db)
        self.meal_repo = MealRepository(db)
        # M3-003 Vlna B/C — read-only change-feed repozitáře (push cesty těchto
        # domén zůstávají v jejich routerech, sync je jen čte).
        self.bp_change_repo = BloodPressureChangeRepository(db)
        self.hba1c_change_repo = Hba1cChangeRepository(db)
        self.weight_change_repo = WeightChangeRepository(db)
        self.rescue_change_repo = RescueEventChangeRepository(db)
        self.audit = AuditService(db)

    async def push_meal_events(
        self, items: list[SyncPushMealEvent], user_id: int
    ) -> SyncEntityResult:
        accepted = 0
        duplicates = 0
        conflicts: list = []
        # ⭐ NEW18 (V2b-A2): jídla z tohoto pushe ⇒ po commitu založit protokol.
        self._meal_event_ids = []

        for item in items:
            meal_name_snapshot = ""
            category_snapshot: Optional[str] = None
            # B6 (2026-07): meal_id přichází od klienta a smí odkazovat JEN na
            # vlastní meal. Cizí/neexistující meal_id NEUKLÁDEJ (→ None) — jinak
            # vznikne cross-tenant reference (meal_event uživatele A → meal B).
            resolved_meal_id: Optional[int] = None
            catalog_meal = None  # T2-B: zdroj snímku výživy (jen VLASTNÍ jídlo)

            if item.meal_id:
                # ⭐ U2-F1-2 (7. 10. 2026): jako MealEventService.create — i
                # soft-smazaná VLASTNÍ položka (záznam = historie); dřív se
                # meal_id zahodil a bez override vznikl název „Unknown".
                # Cizí / neexistující dál → None (B6).
                meal = await self.meal_repo.get_by_id_any_state(item.meal_id, user_id)
                if meal:
                    catalog_meal = meal
                    resolved_meal_id = item.meal_id
                    meal_name_snapshot = meal.name
                    category_snapshot = meal.category_snapshot

            if item.meal_name_override:
                meal_name_snapshot = meal_name_snapshot or sanitize_text(
                    item.meal_name_override
                )

            try:
                # AUDIT-FIX 2026-06 v2: SAVEPOINT per polozka — drive prvni
                # IntegrityError nechal session v pending-rollback stavu a
                # cely zbytek batche tise selhal (session poisoning).
                # begin_nested() omezi rollback jen na vadnou polozku.
                async with self.db.begin_nested():
                    # create() has built-in idempotency — returns existing on duplicate
                    event = await self.meal_event_repo.create(
                        user_id=user_id,
                        idempotency_key=item.idempotency_key,
                        meal_name_snapshot=sanitize_text(meal_name_snapshot) if meal_name_snapshot else "Unknown",
                        timestamp=item.timestamp,
                        portion_value=item.portion_value,
                        portion_unit=sanitize_text(item.portion_unit),
                        meal_id=resolved_meal_id,  # B6: cizí meal_id → None
                        category_snapshot=category_snapshot,
                        note=sanitize_text(item.note) if item.note else None,
                        source=item.source,
                        # T2-B (O4b A): snímek výživy — od klienta, jinak
                        # z katalogu (staré APK). ⛔ Do dávky nevstupuje.
                        nutrition=meal_nutrition.snapshot_fields(
                            catalog=catalog_meal,
                            portion_value=item.portion_value,
                            portion_unit=item.portion_unit,
                            client_values=meal_nutrition.client_values_from(item),
                        ),
                    )
                # If the returned event has a different timestamp than what we
                # submitted, it means it was an existing record (idempotency hit)
                if event.idempotency_key == item.idempotency_key and event.source != item.source:
                    duplicates += 1
                else:
                    accepted += 1
                self._meal_event_ids.append(getattr(event, "id", None))
                # SYSTEMFIX 2026-07: symetrický re-link jídlo→dávka PŘI INGESTU
                # JÍDLA (sync cesta). Když pero bylo naskenováno DŘÍV než jídlo,
                # dávka zůstala volná; teď ji (rapid, ne-prime, ±30 min, jen když
                # jídlo dávku nemá) navážeme. Vlastní SAVEPOINT + try/except —
                # chyba re-linku NIKDY neshodí uložení jídla (zrcadlí dose→meal
                # cestu v push_insulin). Idempotentní i pro duplicitní re-push.
                try:
                    async with self.db.begin_nested():
                        await auto_link_meal_to_dose(self.db, event, user_id)
                except Exception as link_exc:
                    logger.warning(
                        "sync.meal_to_dose_link_failed",
                        meal_event_id=getattr(event, "id", None),
                        error=str(link_exc),
                    )
            except Exception as exc:
                logger.warning("sync.meal_event_failed", error=str(exc))
                conflicts.append({"idempotency_key": item.idempotency_key, "reason": str(exc)})

        return SyncEntityResult(accepted=accepted, duplicates=duplicates, conflicts=conflicts)

    async def push_glucose(self, items, user_id: int) -> SyncEntityResult:
        accepted = 0
        duplicates = 0

        for item in items:
            existing = await self.glucose_repo.get_by_idempotency_key(
                user_id, item.idempotency_key
            )
            if existing:
                duplicates += 1
                continue

            try:
                # AUDIT-FIX 2026-06 v2: SAVEPOINT per polozka (session poisoning,
                # viz push_meal_events).
                async with self.db.begin_nested():
                    await self.glucose_repo.create(
                        user_id=user_id,
                        value=item.value,
                        timestamp=item.timestamp,
                        source=item.source,
                        idempotency_key=item.idempotency_key,
                        sensor_serial=item.sensor_serial,
                        raw_value=item.raw_value,
                        is_calibration=item.is_calibration,
                    )
                accepted += 1
            except Exception as exc:
                logger.warning("sync.glucose_failed", error=str(exc))

        return SyncEntityResult(accepted=accepted, duplicates=duplicates)

    async def _load_pen_subtypes(self, user_id: int) -> dict:
        """M236c — deleguje na services/dose_enrichment (AUDIT-FIX 2026-06 v2)."""
        return await load_pen_subtypes(self.db, user_id)

    async def push_insulin(self, items, user_id: int) -> SyncEntityResult:
        accepted = 0
        duplicates = 0
        updated = 0  # D1-fix: existující dávky s doplněným is_prime / bolus_suggestion_id

        # ⭐ C21 (V2a-A3): časy dávek, které mění IOB (nové + změna is_prime)
        # ⇒ po COMMITU z nich ``push`` naplánuje serverový přepočet IOB.
        self._iob_dirty_timestamps = []
        # ⭐ C18 (V2a-Z): prostřiky označené/odpojené v tomto pushi ⇒ po commitu
        # přestavět protokoly jídel (stejně jako create_batch).
        self._prime_times = []
        self._prime_meal_ids = []
        # ⭐ V2a-2 (b)/(c) (V2b-A2): co po (od)značení prostřiku znovu napárovat.
        self._uvolnene_navrhy = []
        self._odznacene = []

        # M236c: Načíst per-pero mapování jednou pro celý batch
        pen_subtypes = await self._load_pen_subtypes(user_id)

        for item in items:
            existing = await self.insulin_repo.get_by_idempotency_key(
                user_id, item.idempotency_key
            )
            if existing:
                # 2026-07: mobil = zdroj pravdy pro "průtok pera". Když se is_prime
                # na už synced dávce liší (uživatel ji označil dodatečně / před
                # zavedením pole na serveru), oprav JEN tento příznak — nic jiného
                # na existující dávce neměníme (idempotence zůstává zachována).
                # D1-fix (2026-07): počítej `updated` a doplň i bolus_suggestion_id
                # (jen když přijde neprázdné a liší se — nepřepiš serverovou hodnotu
                # null-em). Zrcadlí insulin_service.create_batch. Bez počítání se
                # backfill v push() nikdy necommitnul (0 accepted → žádný commit).
                if existing.is_prime != item.is_prime:
                    existing.is_prime = item.is_prime
                    updated += 1
                    # C21: prostřik se do IOB nepočítá ⇒ změna příznaku mění IOB.
                    self._iob_dirty_timestamps.append(existing.timestamp)
                    # C18: dávka vstoupí do / vystoupí z protokolů jídel.
                    self._prime_times.append(existing.timestamp)
                    if not existing.is_prime:
                        self._odznacene.append(existing)  # ⭐ V2a-2 (c)
                if existing.is_prime:
                    # ⭐ C18 / DK3 (Q3b A, K2-6; V2a-Z podle V2a-A1 „Předat"):
                    # prostřik je vždy odpojený od jídla i návrhu — stejný vzor
                    # jako insulin_service.create_batch. Dřív se tu měnil jen
                    # příznak a dávka zůstala navázaná na jídlo/návrh.
                    if (
                        existing.meal_event_id is not None
                        or existing.bolus_suggestion_id is not None
                        or existing.meal_carbs_snapshot is not None
                    ):
                        # ⭐ V2a-2 (b): uvolněný návrh znovu napárovat.
                        self._uvolnene_navrhy.append(existing.bolus_suggestion_id)
                        stary_me = await odpoj_prostrik(self.db, existing)
                        self._prime_meal_ids.append(stary_me)
                        self._prime_times.append(existing.timestamp)
                        updated += 1
                elif item.bolus_suggestion_id is not None:
                    # B5 (2026-07): cizí/neexistující bolus_suggestion_id
                    # neukládej — ověř vlastnictví (zrcadlí create_batch).
                    # ⭐ C18: u prostřiku se odkaz na návrh nebere vůbec.
                    resolved_sid = await resolve_bolus_suggestion_id(
                        self.db, item.bolus_suggestion_id, user_id
                    )
                    if existing.bolus_suggestion_id != resolved_sid:
                        existing.bolus_suggestion_id = resolved_sid
                        updated += 1
                duplicates += 1
                continue

            try:
                # M236c: Resolve insulin_subtype — sdilena logika v
                # services/dose_enrichment.py (AUDIT-FIX 2026-06 v2).
                resolved_subtype = resolve_insulin_subtype(
                    item.insulin_subtype, item.insulin_name, pen_subtypes
                )
                # B5 (2026-07): tenant-scope validace bolus_suggestion_id —
                # cizí/neexistující id se uloží jako None (nepersistovat cizí FK).
                # ⭐ C18 / DK3 (V2a-Z): prostřik se na návrh nikdy nenaváže
                # (zrcadlí insulin_service.create_batch).
                resolved_sid = (
                    None
                    if item.is_prime
                    else await resolve_bolus_suggestion_id(
                        self.db, item.bolus_suggestion_id, user_id
                    )
                )
                # AUDIT-FIX 2026-06 v2: SAVEPOINT per polozka (session poisoning,
                # viz push_meal_events).
                async with self.db.begin_nested():
                    dose = await self.insulin_repo.create(
                        user_id=user_id,
                        amount=item.amount,
                        insulin_type=item.insulin_type,
                        insulin_name=item.insulin_name,
                        timestamp=item.timestamp,
                        source=item.source,
                        idempotency_key=item.idempotency_key,
                        pen_serial=item.pen_serial,
                        note=item.note,
                        insulin_subtype=resolved_subtype,  # M236c
                        is_prime=item.is_prime,  # 2026-07: "Průtok pera"
                        bolus_suggestion_id=resolved_sid,  # F1 link + B5 tenant-scope
                    )
                # Sprint 9 FIX-1: Sprint 8 tried to look the dose up via its
                # idempotency_key but auto-link silently failed — pass the
                # ORM object directly so there's no chance of the "fresh row
                # not found" edge case, and isolate the link in its own
                # try/except so a query error doesn't fail the whole dose.
                if item.insulin_type == "rapid" and dose.meal_event_id is None:
                    try:
                        # AUDIT-FIX 2026-06 v2: vlastni SAVEPOINT — chyba v
                        # auto-linku nesmi otravit session a zahodit davku.
                        async with self.db.begin_nested():
                            await self._auto_link_dose_to_meal_event(dose)
                    except Exception as link_exc:
                        logger.warning(
                            "sync.auto_link_failed",
                            dose_id=dose.id,
                            error=str(link_exc),
                        )
                # Forward-fix (2026-07): server-side auto-link dávka↔bolus návrh
                # PŘI INGESTU (zrcadlí insulin_service.create_batch). JEN rapid
                # ne-prime dávka bez linku (mobil ho neposlal — NFC zpoždění /
                # dávka bez in-app kalkulačky). Vlastní SAVEPOINT — chyba linku
                # nesmí otravit session ani zahodit dávku; píše jen do NULL.
                if (
                    dose.insulin_type == "rapid"
                    and not dose.is_prime
                    and dose.bolus_suggestion_id is None
                ):
                    try:
                        async with self.db.begin_nested():
                            await auto_link_dose_to_suggestion(
                                self.db, dose, user_id
                            )
                    except Exception as sug_link_exc:
                        logger.warning(
                            "sync.auto_link_suggestion_failed",
                            dose_id=dose.id,
                            error=str(sug_link_exc),
                        )
                accepted += 1
                self._iob_dirty_timestamps.append(dose.timestamp)  # C21
            except Exception as exc:
                logger.warning("sync.insulin_failed", error=str(exc))

        return SyncEntityResult(
            accepted=accepted, duplicates=duplicates, updated=updated
        )

    async def _auto_link_dose_to_meal_event(
        self,
        dose: InsulinDose,
        first_dose_window_min: int = 30,
        followup_window_min: int = 180,
    ) -> bool:
        """Sprint 10 B: 3-phase multi-dose pairing.

        AUDIT-FIX 2026-06 v2: implementace presunuta 1:1 do
        services/dose_enrichment.auto_link_dose_to_meal_event, aby ji mohla
        volat i druha zapisova cesta (InsulinService.create_batch). Tato
        metoda jen deleguje — chovani sync push/backfill se nemeni.
        """
        return await auto_link_dose_to_meal_event(
            self.db,
            dose,
            first_dose_window_min=first_dose_window_min,
            followup_window_min=followup_window_min,
        )

    async def backfill_dose_meal_links(
        self, user_id: int, limit: int = 500
    ) -> dict:
        """Sprint 9 FIX-1: retroactively link existing rapid doses that
        still have meal_event_id=NULL. Safe to call repeatedly — already
        linked doses are skipped by the guard in _auto_link.
        """
        unlinked_r = await self.db.execute(
            select(InsulinDose)
            .where(
                InsulinDose.user_id == user_id,
                InsulinDose.insulin_type == "rapid",
                InsulinDose.meal_event_id.is_(None),
                InsulinDose.is_deleted == False,  # noqa: E712
            )
            .order_by(InsulinDose.timestamp.desc())
            .limit(limit)
        )
        unlinked = list(unlinked_r.scalars().all())
        linked = 0
        no_match = 0
        for dose in unlinked:
            try:
                ok = await self._auto_link_dose_to_meal_event(dose)
                if ok:
                    linked += 1
                else:
                    no_match += 1
            except Exception as exc:
                logger.warning(
                    "sync.backfill_auto_link_failed",
                    dose_id=dose.id,
                    error=str(exc),
                )
        if linked > 0:
            await self.db.commit()
        logger.info(
            "sync.backfill_complete",
            user_id=user_id,
            examined=len(unlinked),
            linked=linked,
            no_match=no_match,
        )
        return {
            "examined": len(unlinked),
            "linked": linked,
            "no_match": no_match,
        }

    async def push(self, data, user_id: int) -> dict:
        """Process full sync push and commit once."""
        me_result = await self.push_meal_events(data.meal_events, user_id)
        gr_result = await self.push_glucose(data.glucose_readings, user_id)
        id_result = await self.push_insulin(data.insulin_doses, user_id)

        total_accepted = me_result.accepted + gr_result.accepted + id_result.accepted
        if total_accepted > 0:
            await self.audit.log(
                action="sync.push",
                user_id=user_id,
                entity_type="sync",
                new_value={
                    "meal_events": me_result.accepted,
                    "glucose_readings": gr_result.accepted,
                    "insulin_doses": id_result.accepted,
                },
            )
        # D1-fix (2026-07): commit i když bylo jen `updated` (is_prime /
        # bolus_suggestion_id backfill na duplicitních dávkách) — jinak se
        # legacy /sync/push backfill NIKDY neuložil (0 accepted → žádný commit).
        # Zrcadlí services/insulin_service.py::create_batch.
        if total_accepted > 0 or id_result.updated > 0:
            await self.db.commit()
            # ⭐ C21 (V2a-A3, Q13 A, 2026-09-25): serverový přepočet grafu IOB
            # PO COMMITU dávek — dřív závisel jen na tom, jestli appka stihne
            # poslat /iob/recalculate (souběžně se syncem, pen_scan_helper).
            # Běží na pozadí (fire_and_forget) přes frontu `run_iob_recalc`
            # (souběžný požadavek se ⛔ nezahodí). ⛔ Chyba přepočtu ani chyba
            # jeho naplánování NIKDY neshodí uložení dávky (⛔ balík 22).
            dirty = getattr(self, "_iob_dirty_timestamps", None)
            if dirty:
                try:
                    from services import recalc_invalidation

                    recalc_invalidation.schedule_iob_recalc_after_dose_save(
                        user_id, list(dirty)
                    )
                except Exception as exc:  # noqa: BLE001
                    logger.error(
                        "sync.iob_recalc_schedule_failed",
                        user_id=user_id,
                        error=str(exc)[:200],
                    )

            # ⭐ V2a-2 (b)/(c) (V2b-A2): po (od)značení prostřiku znovu
            # napárovat uvolněné jídlo/návrh a odznačenou dávku (pravidla
            # párování beze změny) — PŘED přestavbou. Best-effort.
            prime_times = getattr(self, "_prime_times", None) or []
            prime_meal_ids = getattr(self, "_prime_meal_ids", None) or []
            uvolnene_navrhy = getattr(self, "_uvolnene_navrhy", None) or []
            odznacene = getattr(self, "_odznacene", None) or []
            if odznacene or any(i is not None for i in (*prime_meal_ids, *uvolnene_navrhy)):
                try:
                    if await znovu_naparovat_po_prostriku(
                        self.db, user_id,
                        uvolnena_jidla=prime_meal_ids,
                        uvolnene_navrhy=uvolnene_navrhy,
                        odznacene_davky=odznacene,
                    ):
                        await self.db.commit()
                except Exception as exc:  # noqa: BLE001
                    logger.warning("sync.prime_relink_failed", error=str(exc)[:200])
                    try:
                        await self.db.rollback()
                    except Exception:  # noqa: BLE001
                        pass

            # ⭐ NEW18 (V2b-A2): /sync/push dřív protokol jídla nezaložil vůbec.
            # ⭐ C04 + C18: přestavět protokoly jídel zasažených novými dávkami
            # (pozdní sken) i (od)značením prostřiku — inline jako create_batch,
            # aby další návrh už viděl opravenou historii. ⛔ Obojí nikdy
            # nevyhodí (push je už uložený).
            nova_jidla = getattr(self, "_meal_event_ids", None) or []
            if nova_jidla:
                await po_zalozeni_jidel(self.db, user_id, nova_jidla, duvod="sync_push")
                # ⭐ K4 (N1, Q-A4 A): nová jídla ⇒ meal AUC + ISF (úzké okno
                # kolem jejich časů) jako po úpravě jídla. Na pozadí, best-effort.
                try:
                    import asyncio

                    from services import recalc_invalidation
                    from utils.tasks import fire_and_forget

                    casy_jidel = list((await self.db.execute(
                        select(MealEvent.timestamp).where(
                            MealEvent.user_id == user_id,
                            MealEvent.id.in_(list(nova_jidla)),
                        )
                    )).scalars().all())
                    if casy_jidel:
                        asyncio.create_task(fire_and_forget(
                            recalc_invalidation.invalidate_after_meal_change(
                                user_id, casy_jidel=casy_jidel),
                            "sync_meal_recalc",
                        ))
                except Exception as exc:  # noqa: BLE001
                    logger.warning("sync.meal_invalidation_failed", error=str(exc)[:200])
            casy_davek = [*(dirty or []), *prime_times]
            if casy_davek or any(i is not None for i in prime_meal_ids):
                await prestav_po_zmene_davky(
                    self.db, user_id, casy_davek, prime_meal_ids, duvod="sync_push",
                )
                try:
                    if prime_times:
                        import asyncio

                        from services.recalc_invalidation import (
                            invalidate_after_dose_mutation,
                        )
                        from utils.tasks import fire_and_forget

                        asyncio.create_task(fire_and_forget(
                            invalidate_after_dose_mutation(
                                user_id, min(prime_times), None,
                                recompute_iob=False,
                            ),
                            "sync_prime_invalidation",
                        ))
                except Exception as exc:  # noqa: BLE001
                    logger.warning(
                        "sync.prime_invalidation_failed", error=str(exc)[:200]
                    )

        logger.info(
            "sync.push_complete",
            user_id=user_id,
            meal_events=me_result.accepted,
            glucose=gr_result.accepted,
            insulin=id_result.accepted,
        )

        return {
            "meal_events": me_result,
            "glucose_readings": gr_result,
            "insulin_doses": id_result,
            "server_time": datetime.now(timezone.utc),
        }

    async def pull(
        self, user_id: int, since: Optional[datetime] = None, limit: int = 500
    ) -> dict:
        """Pull all entities changed since timestamp."""
        # Meal events: query directly (existing repo doesn't have list_since_timestamp)
        query = select(MealEvent).where(
            MealEvent.user_id == user_id,
        )
        if since:
            query = query.where(MealEvent.updated_at > since)
        query = query.order_by(MealEvent.updated_at.asc()).limit(limit)
        result = await self.db.execute(query)
        meal_events = list(result.scalars().all())

        glucose = await self.glucose_repo.list_since(
            user_id, since=since, limit=limit
        )
        insulin = await self.insulin_repo.list_since(
            user_id, since=since, limit=limit
        )

        return {
            "meal_events": meal_events,
            "glucose_readings": glucose,
            "insulin_doses": insulin,
            "server_time": datetime.now(timezone.utc),
            "next_cursor": None,
        }

    # M3-003 Vlna B/C: streamy v2 change-feedu.
    #  • CORE = původní 3 (glukóza/inzulín/jídla) — servírují se VŽDY,
    #    ať klient posílá cokoliv (nikdy nesmíme rozbít stávající sync).
    #  • OPTIONAL = nové domény. Klient si je musí VÝSLOVNĚ vyžádat parametrem
    #    `streams`. Proč: kurzor je opaque a per-stream. Kdyby server nové
    #    streamy servíroval i starším APK, ta by je ignorovala, ale kurzor by je
    #    posunul → po updatu APK by nové APK jejich historii NIKDY nedostalo.
    #    Nevyžádaný stream se v kurzoru NECHÁVÁ nedotčený (viz pull_change_feed).
    CORE_CHANGE_STREAMS = ("meal_events", "glucose_readings", "insulin_doses")
    OPTIONAL_CHANGE_STREAMS = (
        "blood_pressure",
        "hba1c_readings",
        "weight_readings",
        "rescue_events",
    )

    @classmethod
    def parse_change_streams(cls, raw: Optional[str]) -> tuple[str, ...]:
        """`streams=bp,hba1c,...` → validovaná n-tice. Neznámé jméno ignoruj.

        Fail-open: neznámý/prázdný vstup = jen CORE streamy (chování před
        Vlnou B). Nikdy nevyhazuje výjimku — klient nesmí kvůli překlepu
        ztratit glukózový sync.
        """
        if not raw:
            return cls.CORE_CHANGE_STREAMS
        wanted = {part.strip() for part in raw.split(",") if part.strip()}
        extra = tuple(s for s in cls.OPTIONAL_CHANGE_STREAMS if s in wanted)
        return cls.CORE_CHANGE_STREAMS + extra

    # Model za každým streamem — potřebný pro jednorázový přepočet starého
    # (časového) kurzoru na sekvenční pozici.
    _STREAM_MODELS = {
        "meal_events": MealEvent,
        "glucose_readings": GlucoseReading,
        "insulin_doses": InsulinDose,
        "blood_pressure": BloodPressureReading,
        "hba1c_readings": Hba1cReading,
        "weight_readings": WeightReading,
        "rescue_events": RescueEvent,
    }

    # Verze kurzoru:
    #   v1 = pozice ``[ISO čas, id]``   (feed řazený dle updated_at) — už jen ČTEME
    #   v2 = pozice ``[change_txid, change_seq]`` (feed dle pořadí zápisu)
    # Server přijímá OBĚ; vydává v2. Typ pozice se pozná z hodnoty (řetězec =
    # čas, číslo = sekvence), takže obě verze můžou koexistovat v jednom
    # kurzoru. Od migrace 0071 jedou sekvenčně VŠECHNY streamy (rescue_events
    # dojely jako poslední), ale časovou pozici pořád ČTEME — klient posílá
    # zpátky kurzor, který dostal před nasazením, a ten se jednorázově přepočte.
    CURSOR_VERSION = 2
    _SUPPORTED_CURSOR_VERSIONS = (1, 2)

    @staticmethod
    def _decode_change_cursor(cursor: Optional[str]) -> dict:
        empty = {
            "meal_events": (None, 0),
            "glucose_readings": (None, 0),
            "insulin_doses": (None, 0),
            # Vlna B/C — aditivní. Starý kurzor (v1 bez těchto klíčů) je
            # `payload.get(entity) is None` → pozice (None, 0) = stream se
            # dopullne od nuly (kompletní historie), přesně jak chceme.
            "blood_pressure": (None, 0),
            "hba1c_readings": (None, 0),
            "weight_readings": (None, 0),
            "rescue_events": (None, 0),
        }
        if not cursor:
            return empty
        try:
            padding = "=" * (-len(cursor) % 4)
            payload = json.loads(base64.urlsafe_b64decode(cursor + padding))
            if payload.get("v") not in SyncService._SUPPORTED_CURSOR_VERSIONS:
                raise ValueError("unsupported cursor version")
            decoded = {}
            for entity in empty:
                raw = payload.get(entity)
                if raw is None:
                    decoded[entity] = empty[entity]
                    continue
                head = raw[0]
                if isinstance(head, str):
                    # v1 pozice = čas. Přepočet na sekvenční proběhne
                    # v pull_change_feed (potřebuje DB), tady jen naparsujeme.
                    parsed_at = datetime.fromisoformat(head)
                    if parsed_at.tzinfo is None:
                        raise ValueError("cursor timestamp must include timezone")
                    decoded[entity] = (parsed_at.astimezone(timezone.utc), int(raw[1]))
                elif isinstance(head, bool) or not isinstance(head, int):
                    # bool je podtyp int → odmítnout výslovně, ať se z `true`
                    # nestane pozice 1 a klient tiše nepřeskočí historii.
                    raise ValueError("invalid cursor position")
                else:
                    decoded[entity] = (int(head), int(raw[1]))
            return decoded
        except (binascii.Error, ValueError, TypeError, KeyError, json.JSONDecodeError) as exc:
            raise ValueError("invalid sync change-feed cursor") from exc

    @staticmethod
    def _encode_change_cursor(positions: dict) -> str:
        payload = {"v": SyncService.CURSOR_VERSION}
        for entity, (head, tail) in positions.items():
            if head is None:
                payload[entity] = None
            elif isinstance(head, datetime):
                # Legacy časová pozice — vzniká už jen u streamů, které ještě
                # nejsou na sekvenci (rescue_events).
                payload[entity] = [head.astimezone(timezone.utc).isoformat(), tail]
            else:
                payload[entity] = [int(head), int(tail)]
        raw = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    async def pull_change_feed(
        self,
        user_id: int,
        *,
        cursor: Optional[str] = None,
        limit: int = 500,
        streams: Optional[tuple[str, ...]] = None,
    ) -> dict:
        """GB-012 v2 feed v POŘADÍ ZÁPISU ``(change_txid, change_seq)``, s tombstony.

        Migrace 0070: feed se dřív řadil dle ``(updated_at, id)``. ``updated_at``
        je ``transaction_timestamp()`` = razítko ZAČÁTKU transakce, takže dlouhý
        push commitnul PO krátkém zápisu polleru, ale se STARŠÍM razítkem —
        klient, který se zeptal mezi těmi commity, posunul kurzor za poller
        a řádky dlouhé transakce **už nikdy nedostal**. Detail + důkaz, proč
        samotná sekvence nestačí a co dělá vodoznak ``xmin``, je
        v ``repositories/change_feed_keyset.py``.

        The opaque aggregate cursor contains an independent pair for every
        entity stream. That avoids skipping equal positions or starving a
        low-volume stream when glucose consumes most of a page.

        M3-003 Vlna B/C: `streams` = které streamy klient umí zpracovat. CORE 3
        se servírují vždy; nevyžádané volitelné streamy se ANI NEČTOU a jejich
        pozice v kurzoru zůstane nedotčená (viz CORE/OPTIONAL_CHANGE_STREAMS) —
        včetně nepřepočtené staré časové pozice, aby si ji novější build mohl
        přepočítat sám, až si stream vyžádá.
        """
        if limit < 1 or limit > 2000:
            raise ValueError("limit must be between 1 and 2000")
        served = tuple(streams) if streams else self.CORE_CHANGE_STREAMS
        positions = self._decode_change_cursor(cursor)

        # Vodoznak se čte JEDNOU za pull a platí pro všechny streamy. Použít
        # starší (nižší) vodoznak je vždy bezpečné — jen se servíruje míň.
        watermark = await read_change_watermark(self.db)

        # Repo per stream — všechny mají identickou signaturu list_changes()
        # (keyset, včetně tombstonů, filtr user_id).
        repos = {
            "meal_events": self.meal_event_repo,
            "glucose_readings": self.glucose_repo,
            "insulin_doses": self.insulin_repo,
            "blood_pressure": self.bp_change_repo,
            "hba1c_readings": self.hba1c_change_repo,
            "weight_readings": self.weight_change_repo,
            "rescue_events": self.rescue_change_repo,
        }

        page: dict = {}
        has_more = False
        for entity in served:
            repo = repos.get(entity)
            if repo is None:  # obrana proti překlepu v seznamu streamů
                continue
            model = self._STREAM_MODELS[entity]
            pos = positions.get(entity, (None, 0))

            if not supports_change_seq(model):
                # Stream, který ještě jede časově. Od migrace 0071 takový
                # neexistuje (rescue_events dojely jako poslední) — větev
                # zůstává jako záchyt pro stream, kterému by migrace ještě
                # neproběhla, a pro downgrade serveru.
                if pos[0] is not None and not isinstance(pos[0], datetime):
                    # Sekvenční pozice u časového streamu = kurzor z budoucnosti
                    # (downgrade serveru). Radši ten JEDEN stream dotáhnout celý
                    # znovu než tiše přeskočit historii; klient aplikuje
                    # idempotentně.
                    logger.warning(
                        "sync v2: sekvenční pozice u časového streamu %s — "
                        "dotahuji ho od nuly", entity,
                    )
                    pos = (None, 0)
                    positions[entity] = pos
                rows = await repo.list_changes(
                    user_id, after_updated_at=pos[0], after_id=pos[1],
                    limit=limit + 1)
            else:
                if isinstance(pos[0], datetime):
                    # JEDNORÁZOVÝ přechod ze starého (časového) kurzoru. Musí
                    # se zapsat i do `positions`, aby se propsal do next_cursor
                    # i ve chvíli, kdy je stránka prázdná — jinak by se hojivé
                    # okno posílalo při každém pullu znovu.
                    pos = await convert_time_position(
                        self.db, model, user_id,
                        after_updated_at=pos[0], watermark=watermark,
                    )
                    positions[entity] = pos
                    logger.info(
                        "sync v2: kurzor streamu %s přepočten z času na pozici %s",
                        entity, pos,
                    )
                rows = await repo.list_changes(
                    user_id, after_change_txid=pos[0], after_change_seq=pos[1],
                    limit=limit + 1, watermark=watermark)

            if len(rows) > limit:
                has_more = True
            page[entity] = rows[:limit]

        next_positions = dict(positions)
        for entity, rows in page.items():
            if rows:
                last = rows[-1]
                if supports_change_seq(self._STREAM_MODELS[entity]):
                    next_positions[entity] = (last.change_txid, last.change_seq)
                else:
                    next_positions[entity] = (last.updated_at, last.id)

        return {
            **page,
            "server_time": datetime.now(timezone.utc),
            "next_cursor": self._encode_change_cursor(next_positions),
            "has_more": has_more,
        }
