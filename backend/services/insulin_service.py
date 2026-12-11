import asyncio
from datetime import datetime
from typing import Any, Iterable, Optional

from sqlalchemy.ext.asyncio import AsyncSession

from repositories.insulin_dose_repo import InsulinDoseRepository
# ⭐ PA-P1 (O48): odmítání po položkách (společné s glykémiemi).
from schemas.batch_polozky import RejectedItem, rozdel_polozky
from schemas.insulin import InsulinDoseItem
from services.audit_service import AuditService
# M05/M19 (V2a-A1): oprava z fronty má stejný post-commit přepočet jako PATCH.
from services.recalc_invalidation import invalidate_after_dose_mutation
from utils.tasks import fire_and_forget
# AUDIT-FIX 2026-06 v2: sdilena logika auto-link + subtype-resolve — drive ji
# mela jen sync cesta (SyncService.push_insulin), takze davky pres
# POST /insulin/doses/ nikdy nedostaly meal_event_id ani insulin_subtype.
from services.dose_enrichment import (
    auto_link_dose_to_meal_event,
    auto_link_dose_to_suggestion,
    load_pen_subtypes,
    odpoj_prostrik,
    resolve_bolus_suggestion_id,
    resolve_insulin_subtype,
    znovu_naparovat_po_prostriku,  # ⭐ V2a-2 (b)/(c) (V2b-A2)
)
# ⭐ C04 (V2b-A2, Q4 A 🔁): jednotná přestavba historie jídla po změně dávky.
from services.meal_protocol_rebuild import prestav_po_zmene_davky
from utils.logging import get_logger

logger = get_logger(__name__)

# M05 (V2a-A1): zachovaná mez EDITACE množství z PATCH (InsulinDoseUpdate
# le=100). Založení dávky dál přijímá rozsah batch (0,1–300 U). ⛔ Není to nový
# terapeutický práh — jen se nerozšiřuje, co už platilo pro opravu.
EDIT_AMOUNT_MAX_U = 100.0

# Okno protokolu jídla a výběr zasažených jídel: viz
# services/meal_protocol_rebuild.py (OKNO_DAVKY_*; V2b-A2).


async def prestav_protokoly_po_prostriku(
    db: AsyncSession,
    user_id: int,
    casy_davky: Iterable[datetime],
    meal_event_ids: Iterable[Optional[int]] = (),
) -> int:
    """⭐ C18 / Q3b (V2a-A1): po označení prostřiku přestaví protokoly jídel,
    jejichž okno dávku obsahovalo (+ jídlo, na které byla navázaná).

    🔁 V2b-A2 (C04, 2026-09-25): deleguje na jednotný modul přestavby
    ``services/meal_protocol_rebuild.prestav_po_zmene_davky`` (chybějící
    protokol založí, vyhodnocení resetuje a spočítá znovu). Volat PO commitu.
    ⛔ Nikdy nevyhodí. Vrací počet přestavěných protokolů.
    """
    from services.meal_protocol_rebuild import prestav_po_zmene_davky

    v = await prestav_po_zmene_davky(
        db, user_id, casy_davky, meal_event_ids, duvod="prostrik"
    )
    return v.prestaveno if v is not None else 0


class InsulinService:
    """Business logic for insulin doses."""

    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.repo = InsulinDoseRepository(db)
        self.audit = AuditService(db)

    async def prijmi_z_mobilu(
        self, polozky: list[Any], user_id: int
    ) -> tuple[int, int, list]:
        """⭐ PA-P1 (O48): příjem dávky z mobilu PO POLOŽKÁCH.

        Každá dávka se validuje zvlášť (:class:`InsulinDoseItem`); vadná
        (``out_of_range`` / ``future_timestamp`` / ``invalid_item``) se odmítne
        SAMA s indexem do odeslaného pole a platné dávky projdou
        :meth:`create_batch` — dávky jsou vstup IOB, platná se musí uložit
        vždy. ⛔ Vadná dávka se neuloží (0,1–300 U, GB-002, typ beze změny).
        """
        platne, odmitnute = rozdel_polozky(
            polozky, InsulinDoseItem, udalost="insulin.batch_item_rejected"
        )
        return await self.create_batch(
            [item for _, item in platne],
            user_id,
            _indexy=[idx for idx, _ in platne],
            _odmitnuto_predem=odmitnute,
        )

    async def create_batch(
        self,
        items: list[InsulinDoseItem],
        user_id: int,
        *,
        _indexy: Optional[list[int]] = None,
        _odmitnuto_predem: Optional[list[RejectedItem]] = None,
    ) -> tuple[int, int, list]:
        """
        Process batch of insulin doses with idempotency.
        Returns (accepted_count, duplicate_count, rejected_items).

        ⭐ PA-P1: ``_indexy`` = původní index každé dávky v ODESLANÉM poli
        (dávky odmítnuté validací v ``_odmitnuto_predem`` v ``items`` chybí);
        ``rejected_items`` se vrací seřazené podle indexu.
        """
        accepted = 0
        duplicates = 0
        # existující dávky s opravou (M05), změnou is_prime nebo odkazu na návrh
        updated = 0
        # PA-P1: odmítnutí validací jako dict (tvar {index, reason, code,
        # permanent}); existující odmítnutí oprav dál {index, reason}.
        rejected: list = [r.model_dump() for r in (_odmitnuto_predem or ())]
        rejected_invalid = len(rejected)
        # M05/M19: časy (před i po opravě) dávek, jejichž klinický obsah se změnil
        # ⇒ post-commit přepočet IOB/jídel/ISF od nejdřívějšího z nich.
        changed_times: list[datetime] = []
        # C18: prostřiky odpojené v tomto batchi ⇒ přestavět protokoly jídel.
        prime_times: list[datetime] = []
        prime_meal_ids: list[Optional[int]] = []
        # ⭐ C21 (Q13 A, V2a-Z podle V2a-A3 „Předat"): časy NOVĚ přijatých dávek
        # ⇒ po commitu serverový přepočet IOB (jako /sync/push).
        accepted_times: list[datetime] = []
        # ⭐ C04 / V2a-2 (V2b-A2): jídla výslovně zasažená změnou (vazba opravené
        # dávky) + co po (od)značení prostřiku znovu napárovat.
        zasazena_jidla: list[Optional[int]] = []
        uvolnene_navrhy: list[Optional[int]] = []
        odznacene: list = []

        # AUDIT-FIX 2026-06 v2: per-pero mapovani insulin_name → subtype,
        # nacteno jednou pro cely batch (stejny vzor jako sync push).
        pen_subtypes = await load_pen_subtypes(self.db, user_id)

        for pos, item in enumerate(items):
            # PA-P1: index do ODESLANÉHO pole (kontrakt rejected_items).
            idx = _indexy[pos] if _indexy is not None else pos
            try:
                existing = await self.repo.get_by_idempotency_key(
                    user_id, item.idempotency_key
                )
                if existing:
                    # ⭐ M05/M19 (V2a-A1, Q2a): nejdřív všechna odmítnutí, pak
                    # teprve změny — odmítnutá položka nesmí nechat v session
                    # rozdělané ORM změny, které by commitla jiná položka batche.
                    if item.update_existing and existing.is_deleted:
                        # Oprava nesmí vzkřísit smazanou dávku.
                        rejected.append({"index": idx, "reason": "dose_deleted"})
                        continue
                    if (
                        item.update_existing
                        and item.amount != existing.amount
                        and item.amount > EDIT_AMOUNT_MAX_U
                    ):
                        # Zachovaná mez editace z PATCH; už uložená dávka > 100 U
                        # jde dál opravit v čase/typu/prostřiku, když se množství
                        # nemění.
                        rejected.append({
                            "index": idx,
                            "reason": "edited_amount_exceeds_100_units",
                        })
                        continue
                    old_ts = existing.timestamp
                    # B5 (2026-07): cizí/neexistující bolus_suggestion_id NIKDY
                    # neukládej — ověř vlastnictví (resolved=None při cizím).
                    # Dotaz PŘED změnami (viz výš). U prostřiku se odkaz nebere
                    # vůbec (C18).
                    resolved_sid = None
                    if item.bolus_suggestion_id is not None and not item.is_prime:
                        resolved_sid = await resolve_bolus_suggestion_id(
                            self.db, item.bolus_suggestion_id, user_id
                        )
                    clinical_changed = False
                    if item.update_existing:
                        # ⭐ M05: výslovná oprava — server ji OPRAVDU přepíše.
                        for field in ("amount", "insulin_type", "timestamp"):
                            value = getattr(item, field)
                            if getattr(existing, field) != value:
                                setattr(existing, field, value)
                                clinical_changed = True
                    # is_prime backfill 2026-07: mobil chodí na /insulin/doses/
                    # (NE /sync/push), takže is_prime se tu historicky NEUKLÁDAL
                    # ani neaktualizoval. Re-push aktualizuje flag na existující
                    # dávce VŽDY (i bez update_existing — starší appka).
                    prime_changed = existing.is_prime != item.is_prime
                    if prime_changed:
                        existing.is_prime = item.is_prime
                        clinical_changed = True  # prostřik mění IOB
                        # C18: dávka vstoupí do / vystoupí z protokolů jídel
                        prime_times.extend((old_ts, existing.timestamp))
                        if not existing.is_prime:
                            # ⭐ V2a-2 (c): odznačený prostřik ⇒ napárovat.
                            odznacene.append(existing)
                    if existing.is_prime:
                        # ⭐ C18 / DK3 (Q3b, K2-6): prostřik je vždy odpojený
                        # od jídla i návrhu (i starší, dřív navázaný řádek).
                        if (
                            existing.meal_event_id is not None
                            or existing.bolus_suggestion_id is not None
                            or existing.meal_carbs_snapshot is not None
                        ):
                            # ⭐ V2a-2 (b): uvolněný návrh znovu napárovat.
                            uvolnene_navrhy.append(existing.bolus_suggestion_id)
                            stary_me = await odpoj_prostrik(self.db, existing)
                            prime_meal_ids.append(stary_me)
                            prime_times.extend((old_ts, existing.timestamp))
                            clinical_changed = True
                    elif (
                        item.bolus_suggestion_id is not None
                        and existing.bolus_suggestion_id != resolved_sid
                    ):
                        # jen když přijde neprázdné (nepřepsat serverovou
                        # hodnotu null-em)
                        existing.bolus_suggestion_id = resolved_sid
                        updated += 1
                    if clinical_changed:
                        updated += 1
                        changed_times.extend((old_ts, existing.timestamp))
                        zasazena_jidla.append(existing.meal_event_id)
                    duplicates += 1
                    continue

                # AUDIT-FIX 2026-06 v2: subtype resolve (drive se zahazoval
                # i subtype poslany Flutterem — repo.create ho nedostal).
                resolved_subtype = resolve_insulin_subtype(
                    item.insulin_subtype, item.insulin_name, pen_subtypes
                )
                # B5 (2026-07): tenant-scope validace bolus_suggestion_id —
                # cizí/neexistující id se uloží jako None (nepersistovat cizí FK).
                # ⭐ C18 / DK3 (V2a-A1): prostřik se na návrh nikdy nenaváže.
                resolved_sid = (
                    None
                    if item.is_prime
                    else await resolve_bolus_suggestion_id(
                        self.db, item.bolus_suggestion_id, user_id
                    )
                )
                # AUDIT-FIX 2026-06 v2: SAVEPOINT per polozka — drive prvni
                # IntegrityError nechal session v pending-rollback stavu a
                # cely zbytek batche selhal (session poisoning).
                async with self.db.begin_nested():
                    dose = await self.repo.create(
                        user_id=user_id,
                        amount=item.amount,
                        insulin_type=item.insulin_type,
                        insulin_name=item.insulin_name,
                        timestamp=item.timestamp,
                        source=item.source,
                        idempotency_key=item.idempotency_key,
                        pen_serial=item.pen_serial,
                        note=item.note,
                        insulin_subtype=resolved_subtype,
                        bolus_suggestion_id=resolved_sid,  # F1 link + B5 tenant-scope
                        is_prime=item.is_prime,  # 2026-07: dřív se tu zahazoval (routing bug)
                    )
                # AUDIT-FIX 2026-06 v2: auto-link na meal_event — stejne jako
                # sync push. Chyba linku nesmi shodit/ztratit davku, proto
                # vlastni try + SAVEPOINT.
                if item.insulin_type == "rapid" and dose.meal_event_id is None:
                    try:
                        async with self.db.begin_nested():
                            await auto_link_dose_to_meal_event(self.db, dose)
                    except Exception as link_exc:
                        logger.warning(
                            "insulin.auto_link_failed",
                            dose_id=dose.id,
                            error=str(link_exc),
                        )
                # Forward-fix (2026-07): server-side auto-link dávka↔bolus návrh
                # PŘI INGESTU. JEN rapid ne-prime dávka, které po
                # resolve_bolus_suggestion_id zůstal link NULL (mobil ho neposlal
                # — NFC zpoždění / dávka bez in-app kalkulačky). Amount+time match
                # s tvrdými pojistkami (viz services/dose_enrichment). Vlastní
                # SAVEPOINT — chyba linku nesmí shodit/ztratit dávku; nepřepisuje
                # klientem poslaný link (píše jen do NULL).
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
                            "insulin.auto_link_suggestion_failed",
                            dose_id=dose.id,
                            error=str(sug_link_exc),
                        )
                accepted += 1
                accepted_times.append(dose.timestamp)  # C21
            except Exception as exc:
                logger.warning(
                    "insulin.batch_item_failed",
                    index=idx,
                    error=str(exc),
                )
                rejected.append({"index": idx, "reason": str(exc)})

        if accepted > 0:
            await self.audit.log(
                action="insulin.batch_created",
                user_id=user_id,
                entity_type="insulin_dose",
                new_value={"accepted": accepted, "duplicates": duplicates},
            )
        # commit i když bylo jen updated (oprava / re-push backfill is_prime při
        # 0 accepted). ⭐ M05: oprava musí být trvale uložená PŘED odpovědí,
        # protože odpověď (mutation_ack_version=1) je pro mobil potvrzení.
        if accepted > 0 or updated > 0:
            await self.db.commit()

        # ⭐ C21 (V2a-A3 → V2a-Z, rozhodnutí Q13 A): serverový přepočet grafu IOB
        # PO COMMITU nově přijatých dávek. Tohle je skutečná cesta mobilu
        # (POST /insulin/doses/). Běží na pozadí přes frontu `run_iob_recalc`.
        # ⛔ Chyba přepočtu ani jeho naplánování NIKDY nezablokuje uložení
        # dávky (dávka je už commitnutá; ⛔ balík 22).
        if accepted_times:
            try:
                from services import recalc_invalidation

                recalc_invalidation.schedule_iob_recalc_after_dose_save(
                    user_id, list(accepted_times)
                )
            except Exception as exc:  # noqa: BLE001
                logger.error(
                    "insulin.iob_recalc_schedule_failed",
                    user_id=user_id,
                    error=str(exc)[:200],
                )

        # ⭐ V2a-2 (b)/(c) (V2b-A2): po (od)značení prostřiku znovu napárovat
        # uvolněné jídlo/návrh a odznačenou dávku (pravidla párování beze
        # změny). PŘED přestavbou, aby protokol viděl nové vazby. Best-effort:
        # oprava je už uložená, chyba ji ⛔ nesmí shodit.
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
                logger.warning("insulin.prime_relink_failed", error=str(exc)[:200])
                try:
                    await self.db.rollback()
                except Exception:  # noqa: BLE001
                    pass

        # ⭐ C04 (Q4 A 🔁, V2b-A2): přestavět protokoly jídel zasažených novou
        # dávkou (pozdní sken pera), opravou dávky (starý i nový čas) i
        # (od)značením prostřiku (C18). Inline, aby další návrh už viděl
        # opravenou historii; velký import jde na pozadí. ⛔ Nikdy nevyhodí.
        casy_prestavby = [*accepted_times, *changed_times, *prime_times]
        jidla_prestavby = [*zasazena_jidla, *prime_meal_ids]
        if casy_prestavby or any(i is not None for i in jidla_prestavby):
            await prestav_po_zmene_davky(
                self.db, user_id, casy_prestavby, jidla_prestavby,
                duvod="insulin_batch",
            )

        if changed_times:
            # ⭐ M05/M19: stejný post-commit přepočet jako PATCH (L-03) — IOB od
            # nejdřívějšího z původního/nového času + jídla/ISF. Best-effort.
            asyncio.create_task(fire_and_forget(
                invalidate_after_dose_mutation(
                    # V2b-Z: druhý čas (nejpozdější) jen pro přestavbu
                    # historie po přepočtu IOB; okno IOB = min ⇒ beze změny.
                    user_id, min(changed_times),
                    max(changed_times) if max(changed_times) != min(changed_times) else None,
                    recompute_iob=True,
                ),
                "insulin_batch_edit_invalidation",
            ))

        rejected.sort(key=lambda r: r["index"])
        logger.info(
            "insulin.batch_processed",
            user_id=user_id,
            accepted=accepted,
            duplicates=duplicates,
            rejected=len(rejected),
            # ⭐ PA-P1 (O48, DK11): kolik dávek odmítla validace.
            rejected_invalid=rejected_invalid,
        )
        return accepted, duplicates, rejected

    async def list_since(
        self,
        user_id: int,
        since: Optional[datetime] = None,
        limit: int = 500,
    ):
        return await self.repo.list_since(user_id, since=since, limit=limit)
