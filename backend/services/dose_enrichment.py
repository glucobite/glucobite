"""AUDIT-FIX 2026-06 v2: sdilena logika obohaceni inzulinove davky.

Drive zila auto-link (davka ↔ meal_event) + subtype-resolve logika JEN v
services/sync_service.py, takze davky zapsane druhou cestou pres
POST /insulin/doses/ (InsulinService.create_batch) nikdy nedostaly
`meal_event_id` ani `insulin_subtype` → rozbity matched/free IOB split
a MIDI statistiky pro tuto zapisovou cestu.

Ted logiku volaji OBE zapisove cesty:
  - services/sync_service.SyncService.push_insulin   (sync push z mobilu)
  - services/insulin_service.InsulinService.create_batch (primy batch POST)

Kod je presunut 1:1 ze SyncService (Sprint 10 B / Sprint 9 FIX-1 / M236c),
jen `self.db` → parametr `db`. Logovaci eventy zachovavaji puvodni nazvy
("sync.auto_link.*"), aby fungovaly existujici log dashboardy.
"""
from datetime import datetime, timedelta, timezone
from typing import Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.bolus_suggestion import BolusSuggestion
from models.insulin_dose import InsulinDose
from models.insulin_pen_subtype import InsulinPenSubtype
from models.meal import Meal
from models.meal_event import MealEvent
from utils.db_locks import (  # C5 (AUDIT-CODEX-2 2026-07) / forward-fix (2026-07)
    try_dose_meal_link_lock,
    try_dose_suggestion_link_lock,
)
from utils.logging import get_logger

logger = get_logger(__name__)


def resolve_meal_carbs(meal_event: MealEvent, catalog: Optional[Meal]) -> Optional[float]:
    """Point-in-time carbs jídla = **katalogová** hodnota přepočtená na porci.

    Zrcadlí catalog větev `services/model_b_personal_data._carbs_available_for`:
    ``carbs_grams × portion_value ÷ default_portion_value``, jen když jednotky sedí
    a hodnoty jsou kladné. ``meal_events.estimated_carbs`` se NEpoužívá — je to mrtvý
    stub (v DB vždy NULL, žádná zápisová cesta v backendu). ``None`` = carbs
    neurčitelné (bez katalogu / bez carbs / nesouhlas jednotek).
    """
    if catalog is None:
        return None
    cg = getattr(catalog, "carbs_grams", None)
    dpv = getattr(catalog, "default_portion_value", None)
    dpu = getattr(catalog, "default_portion_unit", None)
    pv = getattr(meal_event, "portion_value", None)
    pu = getattr(meal_event, "portion_unit", None)
    if (
        cg is None or cg <= 0
        or dpv is None or dpv <= 0
        or pv is None or pv <= 0
        or dpu != pu
    ):
        return None
    return float(cg) * float(pv) / float(dpv)


async def set_dose_meal_link(
    db: AsyncSession, dose: InsulinDose, meal_event: Optional[MealEvent]
) -> None:
    """Naváže dávku na jídlo A ZÁROVEŇ zmrazí point-in-time snapshot sacharidů NA
    dávce (Model B M0).

    Proč: ``meal_events.updated_at`` má ``onupdate=func.now()`` → jakákoli pozdější
    editace jídla (dopočet meal_response, re-sync…) posune ``updated_at`` za čas
    dávky, takže Model B kontrakt (``_carbs_available_for``) neumí doložit, že carbs
    byly známé v čase dávky, a epizodu vyřadí. Snímek uložený NA dávce je vůči
    pozdějším editacím jídla imunní.

    Snímkuje **katalogové** carbs (viz :func:`resolve_meal_carbs`) v čase navázání —
    u auto-linku běží ~v čase dávky, takže snímek ≈ hodnota známá v čase dávky.
    ``meal_event=None`` → odpojení (vynuluje FK i snímek).

    JEDINÉ místo, kde by se na dávce mělo nastavovat ``meal_event_id`` — volat
    (``await``) ze VŠECH linkovacích cest, aby žádná nezapomněla na snímek.
    """
    if meal_event is None:
        dose.meal_event_id = None
        dose.meal_carbs_snapshot = None
        dose.meal_carbs_snapshot_at = None
        return
    dose.meal_event_id = meal_event.id
    catalog = (
        await db.get(Meal, meal_event.meal_id)
        if meal_event.meal_id is not None
        else None
    )
    dose.meal_carbs_snapshot = resolve_meal_carbs(meal_event, catalog)
    dose.meal_carbs_snapshot_at = datetime.now(timezone.utc)


async def odpoj_prostrik(db: AsyncSession, dose: InsulinDose) -> Optional[int]:
    """⭐ C18 / DK3 (V2a-A1, 2026-09-25): prostřik nevstupuje NIKAM.

    Dávku označenou jako prostřik (``is_prime``) odpojí od jídla (FK + snímek
    sacharidů přes :func:`set_dose_meal_link`) i od bolus návrhu. Vrací
    PŮVODNÍ ``meal_event_id`` (nebo ``None``), aby volající věděl, který
    protokol jídla přestavět. Nic necommituje.

    Rozhodnutí majitele: Q3b A + K2-6 — *„dávka prostřiku se tvrdě označí a
    nikdy nevstupuje NIKAM"*; při označení odpojit od jídla/návrhu a
    přepočítat. ⭐ Výjimka DK3 (odečet zásoby pera) se tady neřeší.
    """
    stary_meal_event_id = dose.meal_event_id
    if dose.meal_event_id is not None or dose.meal_carbs_snapshot is not None:
        await set_dose_meal_link(db, dose, None)
    dose.bolus_suggestion_id = None
    return stary_meal_event_id


async def resolve_bolus_suggestion_id(
    db: AsyncSession, suggestion_id: Optional[int], user_id: int
) -> Optional[int]:
    """B5 (2026-07): tenant-scope validace klientem dodaného bolus_suggestion_id.

    Vrátí `suggestion_id` JEN když BolusSuggestion existuje a patří `user_id`;
    jinak None. Bez toho šlo dávku navázat na CIZÍ návrh (globální FK
    `bolus_suggestions.id` není tenant-scoped) a zkreslit outcome monitor jiného
    uživatele. Volá se z OBOU zápisových cest (InsulinService.create_batch,
    SyncService.push_insulin) — create i duplicate-update větev.
    """
    if suggestion_id is None:
        return None
    result = await db.execute(
        select(BolusSuggestion.id).where(
            BolusSuggestion.id == suggestion_id,
            BolusSuggestion.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def load_pen_subtypes(db: AsyncSession, user_id: int) -> dict:
    """M236c: Načte per-pero mapování insulin_name → subtype z DB."""
    result = await db.execute(
        select(InsulinPenSubtype.insulin_name, InsulinPenSubtype.insulin_subtype)
        .where(InsulinPenSubtype.user_id == user_id)
    )
    return {row.insulin_name: row.insulin_subtype for row in result}


def resolve_insulin_subtype(
    item_subtype: Optional[str],
    insulin_name: Optional[str],
    pen_subtypes: dict,
) -> Optional[str]:
    """M236c: Resolve insulin_subtype — priorita:
    1. item_subtype (poslal Flutter — nejvyšší priorita)
    2. pen_subtypes[insulin_name] (aktuální nastavení pera)
    3. None (IOB service použije fallback detekci)
    """
    return item_subtype or pen_subtypes.get(insulin_name)


async def auto_link_dose_to_meal_event(
    db: AsyncSession,
    dose: InsulinDose,
    first_dose_window_min: int = 30,
    followup_window_min: int = 180,
    enable_followup: bool = False,
) -> bool:
    """Sprint 10 B: multi-dose pairing (single source of truth).

    Phase 1 — FIRST DOSE:
        Is there an UNPAIRED meal_event within ±``first_dose_window_min``?
        If yes, this dose is the first bolus for that meal — link to it.

    Phase 2 — FOLLOW-UP (pizza / slow meal) — **DISABLED by default**:
        Gated behind ``enable_followup`` (default ``False``). See below.

    Phase 3 — CORRECTION:
        No match in either window. Leave ``meal_event_id`` NULL so the
        matched/free IOB split treats this as free IOB.

    2026-07 SINGLE-SOURCE-OF-TRUTH FIX (USER DECISION):
        The user takes exactly ONE bolus per meal, within a few minutes of
        logging the meal. A rapid bolus that lands MORE than ±30 min after a
        meal is therefore a CORRECTION, not a delayed meal follow-up. So the
        Phase-2 follow-up window (30–180 min after an already-paired meal) is
        now DISABLED by default (``enable_followup=False``): only the Phase-1
        ±30-min first-dose link is made; every other rapid dose stays NULL and
        is treated as free IOB / correction downstream.

        The Phase-2 block is kept in the code but gated so the behaviour is
        fully reversible — pass ``enable_followup=True`` to restore the old
        3-phase pairing. ``meal_event_id`` is now the SINGLE source of truth
        for meal↔bolus pairing; report analytics read the link instead of
        re-deriving pairing with their own ad-hoc windows.

    Sprint 9 FIX-1 guarantees:
      * Takes the ORM dose — no idempotency_key re-query
      * Explicit flush on every link
      * Structured logs for each phase outcome
    """
    if dose.meal_event_id is not None:
        return False
    if dose.insulin_type != "rapid":
        return False
    # ⭐ C18 / DK3 (2026-09-25): prostřik se na jídlo NIKDY nenavazuje. Dřív se
    # vylučoval jen z POČTU navázaných dávek (níž), ale sám se navázal jako
    # „první dávka" ⇒ protokol jídla a návrh z historie vzaly prostřik (2 U)
    # místo skutečné dávky (6 U).
    if dose.is_prime:
        return False

    user_id = dose.user_id
    dose_ts = dose.timestamp

    # ── Phase 1: unpaired meal_event in ±FIRST_DOSE_WINDOW ──────
    win1 = timedelta(minutes=first_dose_window_min)
    phase1_r = await db.execute(
        select(MealEvent).where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= dose_ts - win1,
            MealEvent.timestamp <= dose_ts + win1,
        )
    )
    phase1_candidates = list(phase1_r.scalars().all())
    phase1_candidates.sort(
        key=lambda me: abs((me.timestamp - dose_ts).total_seconds())
    )
    for cand in phase1_candidates:
        # C5 (AUDIT-CODEX-2 2026-07): non-blocking advisory lock na tento meal
        # PŘED spočítáním navázaných dávek. Bez zámku dvě souběžné rapid dávky
        # kolem stejného jídla obě přečtou count==0 (každá ve své transakci) a
        # obě se navážou → rozbitý předpoklad "první dávka k jídlu". Když zámek
        # drží jiná souběžná dávka, tento meal jako kandidáta přeskoč (link
        # udělá jen jedna); dávka spadne na další kandidát / korekci. Count se
        # čte AŽ POD zámkem, takže count==0 je autoritativní (druhá dávka po
        # commitu první uvidí count==1 a nespojí se). Vědomě NE unique index —
        # nerozbít reverzibilní multi-dose/pizza párování (Phase-2).
        if not await try_dose_meal_link_lock(db, cand.id):
            continue
        linked_r = await db.execute(
            select(func.count(InsulinDose.id)).where(
                InsulinDose.meal_event_id == cand.id,
                InsulinDose.insulin_type == "rapid",
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                InsulinDose.id != dose.id,
            )
        )
        if (linked_r.scalar() or 0) == 0:
            await set_dose_meal_link(db, dose, cand)
            await db.flush()
            logger.info(
                "sync.auto_link.first_dose",
                dose_id=dose.id,
                meal_event_id=cand.id,
                delta_min=round(
                    (cand.timestamp - dose_ts).total_seconds() / 60, 2
                ),
            )
            return True

    # ── Phase 2: follow-up to an earlier, already-paired meal ───
    # DISABLED by default (2026-07 single-source-of-truth fix). Only runs
    # when ``enable_followup=True``. A bolus >30 min after a meal is treated
    # as a CORRECTION (stays NULL), not a delayed meal follow-up.
    # Window (when enabled): 30–180 min BEFORE the dose. Candidate must
    # already have ≥1 linked rapid bolus (so we know it's the "same meal").
    phase2_candidates: list = []
    if enable_followup:
        win2_early = timedelta(minutes=followup_window_min)
        win2_late = timedelta(minutes=first_dose_window_min)
        phase2_r = await db.execute(
            select(MealEvent).where(
                MealEvent.user_id == user_id,
                MealEvent.deleted_at.is_(None),
                MealEvent.timestamp >= dose_ts - win2_early,
                MealEvent.timestamp <= dose_ts - win2_late,
            )
        )
        phase2_candidates = list(phase2_r.scalars().all())
        # Closest (most recent) first — follow-ups usually cover the latest meal
        phase2_candidates.sort(
            key=lambda me: abs((me.timestamp - dose_ts).total_seconds())
        )
        for cand in phase2_candidates:
            linked_r = await db.execute(
                select(func.count(InsulinDose.id)).where(
                    InsulinDose.meal_event_id == cand.id,
                    InsulinDose.insulin_type == "rapid",
                    InsulinDose.is_deleted == False,  # noqa: E712
                    InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                    InsulinDose.id != dose.id,
                )
            )
            already_linked = linked_r.scalar() or 0
            if already_linked > 0:
                await set_dose_meal_link(db, dose, cand)
                await db.flush()
                logger.info(
                    "sync.auto_link.followup_dose",
                    dose_id=dose.id,
                    meal_event_id=cand.id,
                    followup_min=round(
                        (dose_ts - cand.timestamp).total_seconds() / 60, 2
                    ),
                    amount=float(dose.amount),
                )
                return True

    # ── Phase 3: correction / free IOB ─────────────────────────
    logger.info(
        "sync.auto_link.no_match",
        dose_id=dose.id,
        user_id=user_id,
        dose_ts=dose_ts.isoformat(),
        phase1_candidates=len(phase1_candidates),
        phase2_candidates=len(phase2_candidates),
    )
    return False


async def auto_link_meal_to_dose(
    db: AsyncSession,
    meal_event: MealEvent,
    user_id: int,
    window_min: int = 30,
) -> bool:
    """SYSTEMFIX 2026-07: ZRCADLO :func:`auto_link_dose_to_meal_event` z pohledu
    JÍDLA — re-link dávka↔jídlo i PŘI ULOŽENÍ JÍDLA (jídlo→dávka).

    Proč: :func:`auto_link_dose_to_meal_event` běží JEN při ingestu DÁVKY
    (InsulinService.create_batch, SyncService.push_insulin). Když uživatel
    naskenuje pero DŘÍV, než zaloguje jídlo, dávka se uloží, v jejím okně žádné
    jídlo není → zůstane volná (``meal_event_id IS NULL``). Když pak jídlo přidá,
    dosud se NEDĚLAL ŽÁDNÝ re-link → dávka zůstala volná napořád. Tato funkce
    doplňuje symetrii: PŘI INGESTU JÍDLA najde volnou rapid ne-prime dávku v
    ±``window_min`` a naváže ji na toto jídlo. Výsledek: dávka i jídlo se spojí
    BEZ OHLEDU na pořadí zápisu, ale pořád platí „1 dávka na jídlo".

    Respektuje design „Phase-2 off / 1 dávka na jídlo" (2026-07 single-source-
    of-truth fix): okno je ±``window_min`` (default 30 min), NE širší; víc rapid
    dávek na jedno jídlo (pizza) se touto cestou NEdělá.

    Pravidla (klinická data → safety > vše; additivní, jen do NULL FK):
      * Guard: linkuj JEN když jídlo JEŠTĚ NEMÁ navázanou rapid ne-prime
        (ne-smazanou) dávku. Když už má → přeskoč (drží „1 dávka na jídlo";
        idempotence při opětovném volání / duplicitním re-pushi jídla).
      * Kandidát = ``InsulinDose`` téhož uživatele (tenant scope),
        ``insulin_type == "rapid"``, ``is_prime == False``, ``is_deleted ==
        False`` a ``meal_event_id IS NULL`` (VOLNÁ — píšeme jen do NULL FK),
        ``timestamp`` v ±``window_min`` OD ČASU JÍDLA (``meal_event.timestamp``).
        Z kandidátů vezmi ČASOVĚ nejbližší (stejné kritérium jako dose→meal).
      * Souběh: non-blocking TRANSAKČNÍ advisory lock na ``meal_event.id``
        (:func:`try_dose_meal_link_lock` — TÝŽ zámek i klíč (LOCK_CLASS_DOSE_
        MEAL_LINK, meal_id) jako dose→meal cesta, takže „první dávka k tomuto
        jídlu" se serializuje i když se ingest dávky a ingest jídla potkají
        současně) + re-check „jídlo pořád nemá dávku" POD zámkem → 1 jídlo →
        1 dávka i pod souběhem. Když zámek drží souběžná dávka, radši NElinkuj
        (bezpečný default = jídlo zůstane bez dávky; dose→meal ho spojí).
      * Idempotence & forward-only: píše jen do NULL FK; opětovné volání na už
        spojeném jídle je no-op; žádný historický backfill (volá se jen na
        čerstvě zapsaném / re-pushnutém jídle z ingestu).

    Vrací ``True``, když link vznikl.
    """
    # ── Guard: jídlo musí být flushnuté (má id) ─────────────────
    # Bez id nelze zamknout ani nastavit FK; volající (repo.create) vždy flushuje.
    if meal_event.id is None:
        return False

    meal_ts = meal_event.timestamp
    win = timedelta(minutes=window_min)

    # ── Guard (pre-check): jídlo JEŠTĚ NEMÁ rapid ne-prime dávku ─
    # Levný pre-check PŘED zámkem (autoritativní re-check je POD zámkem níž).
    # Počítá se STEJNĚ jako v dose→meal Phase 1: rapid, ne-prime, ne-smazané
    # dávky navázané na toto jídlo. is_prime ("průtok pera") se do „dávky k
    # jídlu" nepočítá.
    pre_r = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.meal_event_id == meal_event.id,
            InsulinDose.insulin_type == "rapid",
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
        )
    )
    if (pre_r.scalar() or 0) > 0:
        return False

    # ── Kandidáti: VOLNÉ rapid ne-prime dávky v ±window OD ČASU JÍDLA ──
    cand_r = await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == user_id,            # tenant scope
            InsulinDose.insulin_type == "rapid",
            InsulinDose.is_prime.is_(False),           # priming ("průtok pera") se nepočítá
            InsulinDose.is_deleted == False,           # noqa: E712
            InsulinDose.meal_event_id.is_(None),       # jen VOLNÁ (píšeme jen do NULL FK)
            InsulinDose.timestamp >= meal_ts - win,
            InsulinDose.timestamp <= meal_ts + win,
        )
    )
    candidates = list(cand_r.scalars().all())
    if not candidates:
        return False
    # ČASOVĚ nejbližší dávka k času jídla první.
    candidates.sort(key=lambda d: abs((d.timestamp - meal_ts).total_seconds()))

    # ── Souběh: advisory lock na meal.id + re-check pod zámkem ──
    # TÝŽ zámek (try_dose_meal_link_lock, klíč = meal_id) jako dose→meal cesta:
    # obě strany zamykají meal.id, takže „první rapid dávka k tomuto jídlu" se
    # serializuje i při souběhu ingest-dávka × ingest-jídlo. Bez zámku by
    # dose→meal (přidá dávku k jídlu) a meal→dose (přidá jídlo k dávce) mohly obě
    # přečíst count==0 a obě navázat → 2 dávky na jídlo. Non-blocking → když
    # zámek drží souběžná dávka, tento link NEDĚLÁME (bezpečný default = jídlo
    # zůstane bez dávky; dose→meal ho spojí).
    if not await try_dose_meal_link_lock(db, meal_event.id):
        logger.info(
            "sync.auto_link.meal_to_dose.skip_locked",
            meal_id=meal_event.id,
            user_id=user_id,
        )
        return False
    # Re-check POD zámkem je autoritativní: souběžná dose→meal, která by k tomuto
    # jídlu navázala dávku, buď drží zámek (pak jsme sem nedošli), nebo už
    # commitla (pak count>0 → přeskočíme). Tím drží „1 dávka na jídlo".
    recheck_r = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.meal_event_id == meal_event.id,
            InsulinDose.insulin_type == "rapid",
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
        )
    )
    if (recheck_r.scalar() or 0) > 0:
        return False  # mezitím jídlo dostalo dávku (souběžná dose→meal) — NElinkuj

    best = candidates[0]
    await set_dose_meal_link(db, best, meal_event)
    await db.flush()
    logger.info(
        "sync.auto_link.meal_to_dose",
        meal_id=meal_event.id,
        dose_id=best.id,
        delta_min=round((best.timestamp - meal_ts).total_seconds() / 60, 2),
    )
    return True


# ── Forward-fix (2026-07): dávka ↔ bolus návrh auto-link ─────────────────────
# Ref: docs/DESIGN-forward-fix-dose-suggestion-link.md +
#      docs/ANALYZA-parovani-davek-backfill.md
# Časové okno od ČASU DÁVKY (dose.timestamp, ne created_at dávky) k created_at
# návrhu — chyba backfillu byla kotvit na created_at návrhu.
_SUGGESTION_LINK_WINDOW_MIN = 90
# Unambiguous-only: když je DRUHÝ nejbližší návrh (v čase) blíž než tato mez k
# nejbližšímu, je match nejednoznačný → NElinkujeme (radši NULL než špatně).
_SUGGESTION_LINK_AMBIGUITY_MARGIN_MIN = 15.0


def _suggestion_target_amount(sug: BolusSuggestion) -> Optional[float]:
    """Cílové množství návrhu pro AMOUNT-MATCH pojistku.

    ⭐ C19 (V2a-A1, 2026-09-25, rozhodnutí Q9): cíl = PŘIJATÉ množství.
    Priorita: ``actual_dose`` (potvrzená dávka) → ``suggested_dose``
    (+ ``override_amount`` jako ROZDÍL, pokud je vyplněný) → ``None``.

    Proč: ``bolus_calculator_service.confirm`` ukládá
    ``override_amount = actual_dose − suggested_dose`` (ROZDÍL). Dřív se tu
    bral jako ABSOLUTNÍ množství s nejvyšší prioritou ⇒ návrh přijatý beze
    změny (rozdíl 0,0) vypadal jako „nepřijatý" a nespároval se nikdy;
    potvrzených 8 U z 6 U mělo cíl 2 U. ⛔ ``override_amount`` nikdy není
    množství. Vrátí ``None``, když cíl není kladný.
    """
    if sug.actual_dose is not None:
        target = float(sug.actual_dose)
    elif sug.suggested_dose is not None:
        target = float(sug.suggested_dose)
        if sug.override_amount is not None:
            target += float(sug.override_amount)
    else:
        return None
    return target if target > 0 else None


async def auto_link_dose_to_suggestion(
    db: AsyncSession,
    dose: InsulinDose,
    user_id: int,
    window_min: int = _SUGGESTION_LINK_WINDOW_MIN,
    ambiguity_margin_min: float = _SUGGESTION_LINK_AMBIGUITY_MARGIN_MIN,
) -> bool:
    """Forward-fix (2026-07): server-side auto-link rapid dávky na nedávný bolus
    návrh PŘI INGESTU — sbírá trénovací signál dávka↔návrh (Model B) i když
    mobil explicitní ``bolus_suggestion_id`` nepošle (NFC pero skenováno se
    zpožděním >30 min → token propadl; dávka bez in-app kalkulačky token nemá).

    Zrcadlí :func:`auto_link_dose_to_meal_event`, ale pro ``BolusSuggestion`` a
    s TVRDOU pojistkou shody MNOŽSTVÍ — klíčový rozdíl vs. rizikový fuzzy
    backfill (``docs/ANALYZA-parovani-davek-backfill.md`` §C1), který amount
    kontrolu neměl a kotvil na created_at návrhu.

    Pravidla (klinická data → safety > vše; radši NULL než ŠPATNÝ link):
      * Jen ``insulin_type == "rapid"``, ``is_prime == False`` a dávka, která
        JEŠTĚ nemá link (``bolus_suggestion_id IS NULL``). NIKDY nepřepíše
        klientem poslaný / dřív navázaný link (píše jen do NULL).
      * Kandidát = ``BolusSuggestion`` téhož uživatele (tenant scope),
        ``suggested_dose > 0``, ``created_at`` v okně ±``window_min`` OD ČASU
        DÁVKY (``dose.timestamp``), který ještě NENÍ navázaný na JINOU dávku
        (žádná ``InsulinDose.bolus_suggestion_id == sug.id``) → 1 návrh → max
        1 dávka.
      * AMOUNT-MATCH (POVINNÝ): ``|dose.amount − target| ≤ tolerance``, kde
        ``target`` = actual_dose → suggested_dose (+ override_amount jako
        rozdíl) — viz :func:`_suggestion_target_amount` (C19) — a
        ``tolerance = max(1.0, 0.20 * target)``. Bez shody
        množství NElinkuje.
      * Unambiguous-only: z kandidátů (čas+množství) vezme ČASOVĚ nejbližší;
        když je druhý srovnatelně blízko (≤ ``ambiguity_margin_min``) →
        NElinkuje.
      * Forward-only: žádný historický backfill (volá se jen na čerstvě
        zapsané dávce z ingestu).

    Idempotence & souběh: píše jen do NULL FK; návrh už navázaný na jinou dávku
    se přeskočí; duplicitní push téže dávky sem vůbec nedojde (volá se jen na
    nově vytvořené dávce, ne na idempotency-duplicate větvi); souběh dvou
    různých dávek na týž návrh serializuje transakční advisory lock
    (:func:`try_dose_suggestion_link_lock`) + re-check pod zámkem → 1 návrh →
    max 1 dávka i pod souběhem. Vrací ``True``, když link vznikl.

    Outcome: nové linky pak sám dopočítá ``tasks/bolus_outcome_monitor`` (JOIN
    na ``bolus_suggestion_id``, do 14 dní od času dávky) — monitor needitujeme.
    """
    # ── Guardy: jen rapid, ne-prime, dosud NEnavázaná dávka ─────
    # Pořadí guardů = od nejlevnějšího; bolus_suggestion_id != NULL znamená, že
    # link už dodal klient (resolve_bolus_suggestion_id) nebo dřívější běh —
    # NIKDY nepřepisovat.
    if dose.bolus_suggestion_id is not None:
        return False
    if dose.insulin_type != "rapid":
        return False
    if dose.is_prime:
        return False

    dose_ts = dose.timestamp
    dose_amount = float(dose.amount)
    win = timedelta(minutes=window_min)

    # ── Kandidáti: návrhy téhož usera v ±window OD ČASU DÁVKY ────
    cand_r = await db.execute(
        select(BolusSuggestion).where(
            BolusSuggestion.user_id == user_id,          # tenant scope
            BolusSuggestion.suggested_dose > 0,          # neterapeutický/hypo-guard návrh přeskoč
            BolusSuggestion.created_at >= dose_ts - win,
            BolusSuggestion.created_at <= dose_ts + win,
        )
    )
    candidates = list(cand_r.scalars().all())
    if not candidates:
        return False

    # ── Filtr: AMOUNT-MATCH + jen dosud NEnavázané návrhy ───────
    # eligible = (sug, target, delta_min) — kandidáti splňující čas i množství.
    eligible: list[tuple[BolusSuggestion, float, float]] = []
    for sug in candidates:
        target = _suggestion_target_amount(sug)
        if target is None:
            continue
        tolerance = max(1.0, 0.20 * target)
        if abs(dose_amount - target) > tolerance:
            continue  # AMOUNT-MATCH pojistka — bez shody množství NElinkuj
        # 1 návrh → max 1 dávka: přeskoč návrh už navázaný na JINOU dávku.
        linked_r = await db.execute(
            select(func.count(InsulinDose.id)).where(
                InsulinDose.bolus_suggestion_id == sug.id,
                InsulinDose.id != dose.id,
            )
        )
        if (linked_r.scalar() or 0) > 0:
            continue
        delta_min = abs((sug.created_at - dose_ts).total_seconds()) / 60.0
        eligible.append((sug, target, delta_min))

    if not eligible:
        return False

    # ── Unambiguous-only: časově nejbližší; nejednoznačné → NElinkuj ──
    eligible.sort(key=lambda e: e[2])
    if (
        len(eligible) >= 2
        and (eligible[1][2] - eligible[0][2]) <= ambiguity_margin_min
    ):
        logger.info(
            "sync.auto_link_suggestion.ambiguous",
            dose_id=dose.id,
            user_id=user_id,
            candidates=len(eligible),
            nearest_delta_min=round(eligible[0][2], 2),
            second_delta_min=round(eligible[1][2], 2),
        )
        return False

    best_sug, best_target, best_delta = eligible[0]

    # ── Souběh: transakční advisory lock na návrh + re-check pod zámkem ──
    # Bez zámku by dvě souběžné dávky (každá ve své transakci) přečetly
    # "nenavázaný" a obě se navázaly na týž návrh. Non-blocking → když zámek
    # drží jiná souběžná dávka, radši NElinkuj (bezpečný default = NULL).
    if not await try_dose_suggestion_link_lock(db, best_sug.id):
        logger.info(
            "sync.auto_link_suggestion.skip_locked",
            dose_id=dose.id,
            suggestion_id=best_sug.id,
        )
        return False
    # Re-check POD zámkem je autoritativní (souběžná transakce se buď ještě
    # necommitla — pak její link zatím nevidíme, ale ona drží zámek a my sem
    # nedojdeme; nebo už commitla — pak count > 0 a přeskočíme).
    recheck_r = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.bolus_suggestion_id == best_sug.id,
            InsulinDose.id != dose.id,
        )
    )
    if (recheck_r.scalar() or 0) > 0:
        return False  # mezitím navázala jiná dávka — NElinkuj

    dose.bolus_suggestion_id = best_sug.id
    await db.flush()
    logger.info(
        "sync.auto_link_suggestion.matched",
        dose_id=dose.id,
        suggestion_id=best_sug.id,
        dose_amount=round(dose_amount, 2),
        target=round(best_target, 2),
        delta_min=round(best_delta, 2),
    )
    return True


# ── ⭐ V2a-2 (b)/(c) (V2b-A2, 2026-09-25): znovu napárovat po (od)značení prostřiku ──


async def znovu_naparovat_po_prostriku(
    db: AsyncSession,
    user_id: int,
    *,
    uvolnena_jidla: "list[Optional[int]] | tuple" = (),
    uvolnene_navrhy: "list[Optional[int]] | tuple" = (),
    odznacene_davky: "list[InsulinDose] | tuple" = (),
) -> int:
    """⭐ V2a-2 (b)/(c) (PREDAT.md, otázky O36–O38; V2b-A2): po OZNAČENÍ
    prostřiku se jídlo a návrh, na které byl navázaný, uvolní ⇒ znovu je
    napárovat; po ODZNAČENÍ prostřiku dávku napárovat jako novou.

    ⛔ Pravidla párování se NEMĚNÍ — volají se tytéž funkce jako při ingestu:
      * uvolněné jídlo ⇒ :func:`auto_link_meal_to_dose` (volná rapid ne-prime
        dávka ±30 min, jen když jídlo dávku nemá),
      * uvolněný návrh ⇒ volné dávky v okně návrhu (±90 min) postupně přes
        :func:`auto_link_dose_to_suggestion` (shoda množství, jednoznačnost),
      * odznačená dávka ⇒ :func:`auto_link_dose_to_meal_event` +
        :func:`auto_link_dose_to_suggestion` (jen do prázdných vazeb).
    Každý krok ve vlastním SAVEPOINTu — chyba párování ⛔ neshodí uloženou
    opravu. Nic necommituje (commit dělá volající). Vrací počet nových vazeb.
    """
    novych = 0

    for me_id in {i for i in uvolnena_jidla if i is not None}:
        try:
            async with db.begin_nested():
                me = (await db.execute(
                    select(MealEvent).where(
                        MealEvent.id == me_id,
                        MealEvent.user_id == user_id,
                        MealEvent.deleted_at.is_(None),
                    )
                )).scalar_one_or_none()
                if me is not None and await auto_link_meal_to_dose(db, me, user_id):
                    novych += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("prime.relink_meal_failed", meal_event_id=me_id, error=str(exc)[:200])

    for sug_id in {i for i in uvolnene_navrhy if i is not None}:
        try:
            async with db.begin_nested():
                sug = (await db.execute(
                    select(BolusSuggestion).where(
                        BolusSuggestion.id == sug_id,
                        BolusSuggestion.user_id == user_id,
                    )
                )).scalar_one_or_none()
                if sug is None or sug.created_at is None:
                    continue
                win = timedelta(minutes=_SUGGESTION_LINK_WINDOW_MIN)
                volne = list((await db.execute(
                    select(InsulinDose).where(
                        InsulinDose.user_id == user_id,
                        InsulinDose.insulin_type == "rapid",
                        InsulinDose.is_prime.is_(False),
                        InsulinDose.is_deleted == False,  # noqa: E712
                        InsulinDose.bolus_suggestion_id.is_(None),
                        InsulinDose.timestamp >= sug.created_at - win,
                        InsulinDose.timestamp <= sug.created_at + win,
                    )
                )).scalars().all())
                volne.sort(key=lambda d: abs((d.timestamp - sug.created_at).total_seconds()))
                for d in volne:
                    if await auto_link_dose_to_suggestion(db, d, user_id):
                        novych += 1
                    if d.bolus_suggestion_id == sug.id:
                        break
        except Exception as exc:  # noqa: BLE001
            logger.warning("prime.relink_suggestion_failed", suggestion_id=sug_id, error=str(exc)[:200])

    for dose in odznacene_davky:
        if dose is None or dose.is_prime or dose.is_deleted:
            continue
        try:
            async with db.begin_nested():
                if dose.meal_event_id is None and await auto_link_dose_to_meal_event(db, dose):
                    novych += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("prime.unmark_link_meal_failed", dose_id=dose.id, error=str(exc)[:200])
        try:
            async with db.begin_nested():
                if (
                    dose.bolus_suggestion_id is None
                    and await auto_link_dose_to_suggestion(db, dose, user_id)
                ):
                    novych += 1
        except Exception as exc:  # noqa: BLE001
            logger.warning("prime.unmark_link_suggestion_failed", dose_id=dose.id, error=str(exc)[:200])

    return novych
