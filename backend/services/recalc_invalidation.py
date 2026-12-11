"""L-02 / L-03 (AUDIT-CODEX 2026-07): jednotná invalidace odvozených dat po
editaci ZDROJŮ (inzulinová dávka, jídlo).

Kontext problému
----------------
Recalc služby (``meal_auc_service`` / ``isf_service`` / ``iob_service``) umí
odvozené řádky přepsat i (nově, viz L-02) smazat, ale SAMY OD SEBE se po
editaci/mazání/přepárování zdroje NESPUSTÍ — běžely jen na 12h scheduler tik
(meal/ISF) nebo po NFC scanu z mobilu (IOB). Po ``PATCH/DELETE /insulin/doses``
a ``PATCH /insulin/doses/{id}/link`` (L-03) a po soft-delete jídla (L-02) tedy
odvozená data (IOBTimeline, meal AUC, missed-bolus, ISF) zůstala stará až do
ručního/plánovaného přepočtu. IOB je přitom vstup pro hypo predikci, report i
bolus kontext → tichá špatná data.

Řešení
------
BEST-EFFORT hooky volané HNED po commitnuté mutaci. Každý přepočet:
  * běží ve VLASTNÍ DB session (request session je po HTTP odpovědi zavřená),
  * je obalený try/except (chyba přepočtu NESMÍ shodit samotný edit/delete),
  * je serializovaný proti souběžnému přepočtu:
      - meal + ISF: per-user Postgres advisory lock (``utils.db_locks``),
        stejný, jaký drží scheduler i ruční ``/statistics/recalculate-*``;
      - IOB: sdílený in-memory mutex ``_running_recalculations`` (definovaný
        tady níž, router ho re-exportuje jako
        ``routers.iob._running_recalculations``; od C21 s frontou čekajících
        požadavků ``run_iob_recalc``), stejný, jaký drží
        ``/iob/recalculate`` — IOBTimeline NEMÁ
        unique(user_id, timestamp), takže dva paralelní delete+insert by
        vyrobily duplicitní/ztracené body. (Backend běží 1 worker → in-memory
        mutex plně stačí; použití TÉHOŽ mutexu je záměr, ať hook a mobilní
        recalc neběží přes sebe.)

Hooky se volají přes ``asyncio.create_task(fire_and_forget(...))`` z mutačních
cest (routers/insulin.py, services/meal_event_service.py).

Poznámka k rozsahu (TODO): meal + ISF přepočet je zatím FULL-HISTORICAL (stejná
cesta jako scheduler) — korektní, ale u časté editace dávek zbytečně široké.
Bezpečné jádro teď; zúžení na dotčené dny je následný optimalizační krok.
⭐ N1 (28. 9. 2026): nové hooky (založení jídla K4, léčba hypa CL-NEW-02)
počítají ISF jen v ÚZKÉM okně (``_recalc_isf(user_id, od, do)``); při
obsazeném zámku se požadavek nezahodí, ale zařadí (K1, ``_s_frontou``).
⭐ R-1 (revize N1, Q-N1-1, 29. 9. 2026): po ZALOŽENÍ jídla i meal AUC jen
dotčené UTC dny (``meal_auc_service.run_meal_days``); úprava / smazání jídla
a změny dávek dál full-historical.
"""
import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Set

from utils.logging import get_logger

logger = get_logger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ C21 (V2a-A3, rozhodnutí Q13 A, 2026-09-25): SPOLEHLIVÝ přepočet IOB,
# který ⛔ NIKDY neblokuje uložení dávky.
#
# Dřív: in-memory mutex (M149c) — když už přepočet běžel, NOVÝ požadavek se
# ZAHODIL („already_running" v routeru, „skip_mutex" v hooku). Pozdě zapsaná
# dávka (sken pera + sync souběžně, pen_scan_helper.dart) tak v grafu IOB
# chyběla až do dalšího náhodného přepočtu.
#
# Teď: požadavek během běžícího přepočtu se ZAPAMATUJE (per-user „dirty"
# příznak se sloučeným oknem = nejdřívější začátek) a běžící přepočet ho po
# doběhnutí sám provede. Bez nové tabulky (⛔ migrace) — backend běží na
# 1 workeru, in-process stav plně stačí; co by se ztratilo restartem, dožene
# pravidelná kontrola za 24 h (``tasks.recalc_monitor``).
#
# ⛔ Chyba přepočtu se jen zaloguje a vrátí jako stav — NIKDY nepropadne do
# cesty, která ukládá dávku (⛔ balík 22 / PG triggery zamítnuty, DK10).
# ⛔ Vzorec IOB se tu nemění — volají se stávající funkce ``iob_service``.
# ═══════════════════════════════════════════════════════════════════════════

# Sdílený mutex (re-exportovaný jako ``routers.iob._running_recalculations``).
_running_recalculations: Set[int] = set()


@dataclass
class _PendingIob:
    """Sloučený čekající požadavek na přepočet IOB jednoho uživatele."""

    from_time: Optional[datetime] = None  # inkrementální okno (od … do teď)
    full: bool = False                     # čeká „od nejstarší dávky"
    full_from: Optional[datetime] = None   # None + full = od nejstarší dávky


_pending_recalculations: Dict[int, _PendingIob] = {}

# Pojistka proti nekonečné smyčce (požadavky chodí rychleji, než se počítají).
# Co zbude, provede další požadavek nebo pravidelná kontrola.
MAX_PENDING_ROUNDS = 10
# Stejný strop jako ``routers.iob.MAX_RECALC_WINDOW_DAYS`` (C20).
PENDING_MAX_WINDOW_DAYS = 90
# Okno pravidelné kontroly (Q13 A: „reconcile 24 h").
RECONCILE_WINDOW_HOURS = 24


def _aware(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _clamp_window_start(from_time: Optional[datetime]) -> datetime:
    now = datetime.now(timezone.utc)
    if from_time is None:
        return now - timedelta(hours=RECONCILE_WINDOW_HOURS)
    from_time = _aware(from_time)
    floor = now - timedelta(days=PENDING_MAX_WINDOW_DAYS)
    return min(max(from_time, floor), now)


def _merge_pending(
    user_id: int,
    *,
    from_time: Optional[datetime] = None,
    full: bool = False,
    full_from: Optional[datetime] = None,
) -> None:
    """Zapamatuj si požadavek; sloučení = nejdřívější začátek okna.
    Synchronní (bez ``await``) ⇒ atomické vůči běžícímu přepočtu."""
    p = _pending_recalculations.get(user_id)
    if p is None:
        p = _pending_recalculations[user_id] = _PendingIob()
    if full:
        full_from = _aware(full_from) if full_from is not None else None
        if not p.full:
            p.full, p.full_from = True, full_from
        elif p.full_from is not None and (full_from is None or full_from < p.full_from):
            p.full_from = full_from
    else:
        ft = _clamp_window_start(from_time)
        if p.from_time is None or ft < p.from_time:
            p.from_time = ft


async def _execute_iob_job(
    user_id: int,
    *,
    kind: str,
    from_time: Optional[datetime] = None,
    to_time: Optional[datetime] = None,
    new_dose_timestamps: Optional[List[datetime]] = None,
    calculation_basis: str = "pen_scan",
) -> bool:
    """Jeden přepočet ve VLASTNÍ DB session. Vrací True/False, ⛔ nikdy nehodí."""
    try:
        from database import AsyncSessionLocal
        from services import iob_service  # modul (ne jméno) ⇒ jde podvrhnout v testu
        from services.dose_enrichment import load_pen_subtypes

        async with AsyncSessionLocal() as db:
            pen_subtypes = await load_pen_subtypes(db, user_id)
            if kind == "new_doses":
                points = await iob_service.recalculate_iob_since_new_doses(
                    db=db, user_id=user_id,
                    new_dose_timestamps=list(new_dose_timestamps or []),
                    pen_subtypes=pen_subtypes,
                )
            elif kind == "full":
                points = await iob_service.recalculate_iob_full(
                    db=db, user_id=user_id, from_time=from_time,
                    pen_subtypes=pen_subtypes,
                )
            else:  # "window"
                points = await iob_service.recalculate_iob_timeline(
                    db=db, user_id=user_id,
                    from_time=from_time, to_time=to_time,
                    calculation_basis=calculation_basis,
                    pen_subtypes=pen_subtypes,
                )
        logger.info("iob.recalc.done", user_id=user_id, kind=kind, points=points)
        return True
    except Exception as e:  # noqa: BLE001 — best-effort, dávka je už uložená
        logger.error(
            "iob.recalc.error", user_id=user_id, kind=kind,
            error=str(e)[:200], error_type=type(e).__name__,
        )
        return False


async def _execute_pending(user_id: int, p: _PendingIob) -> bool:
    if p.full:
        full_from = p.full_from
        # Inkrementální okno starší než začátek „full" ⇒ rozšiř „full".
        if full_from is not None and p.from_time is not None and p.from_time < full_from:
            full_from = p.from_time
        return await _execute_iob_job(user_id, kind="full", from_time=full_from)
    return await _execute_iob_job(
        user_id, kind="window", from_time=p.from_time,
        calculation_basis="pending",
    )


async def run_iob_recalc(
    user_id: int,
    *,
    kind: str = "window",
    from_time: Optional[datetime] = None,
    to_time: Optional[datetime] = None,
    new_dose_timestamps: Optional[List[datetime]] = None,
    calculation_basis: str = "pen_scan",
    source: str = "api",
) -> str:
    """⭐ C21: JEDINÁ vstupní brána přepočtu IOB (router, hooky, sync, kontrola).

    ``kind``: ``"window"`` (from/to), ``"new_doses"`` (od nejstarší nové dávky
    s kotvou), ``"full"`` (od nejstarší dávky, ``from_time`` volitelně).

    Vrací ``"done"`` | ``"error"`` (přepočet proběhl / spadl — zalogováno)
    nebo ``"queued"`` (už běží jiný ⇒ zapamatováno, provede se po něm).
    ⛔ Nikdy nehodí výjimku (kromě ``CancelledError`` při vypínání).
    """
    if user_id in _running_recalculations:
        if kind == "full":
            _merge_pending(user_id, full=True, full_from=from_time)
        elif kind == "new_doses":
            ts = [_aware(t) for t in (new_dose_timestamps or [])]
            _merge_pending(user_id, from_time=min(ts) if ts else None)
        else:
            _merge_pending(user_id, from_time=from_time)
        logger.info("iob.recalc.queued", user_id=user_id, kind=kind, source=source)
        return "queued"

    _running_recalculations.add(user_id)
    status = "done"
    try:
        ok = await _execute_iob_job(
            user_id, kind=kind, from_time=from_time, to_time=to_time,
            new_dose_timestamps=new_dose_timestamps,
            calculation_basis=calculation_basis,
        )
        if not ok:
            status = "error"
        rounds = 0
        # ⚠️ Mezi posledním `in` a `discard` ve `finally` není žádný `await`
        # ⇒ nový požadavek nemůže propadnout mezi „nic nečeká" a „mutex volný".
        while user_id in _pending_recalculations and rounds < MAX_PENDING_ROUNDS:
            p = _pending_recalculations.pop(user_id)
            rounds += 1
            logger.info("iob.recalc.pending_run", user_id=user_id, round=rounds,
                        full=p.full)
            if not await _execute_pending(user_id, p):
                status = "error"
        if user_id in _pending_recalculations:
            logger.warning("iob.recalc.pending_left", user_id=user_id,
                           rounds=rounds)
    finally:
        _running_recalculations.discard(user_id)
    return status


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ V2b-Z (předání V2b-A2 bod 3, 2026-09-25): přestavba historie jídel PO
# přepočtu IOB timeline.
#
# Přestavba po dávce (``meal_protocol_rebuild.prestav_po_zmene_davky``) běží
# inline v požadavku — tedy DŘÍV, než doběhne přepočet IOB na pozadí. U dávky
# píchnuté PŘED časem jídla by ``iob_before`` (a IOB skupina) protokolu vyšel
# ze STARÉ timeline. Proto se po doběhnutí přepočtu protokoly zasažených jídel
# přestaví ještě jednou (jen existující — ⛔ nezakládá, viz
# ``jen_existujici``). Pravidla historie ani výpočet dávky se nemění.
#
# ⛔ Q13 A: chyba přestavby NIKDY neshodí přepočet ani uložení dávky — dávka je
# commitnutá, přepočet už doběhl; tady se chyba jen zaloguje.
# ═══════════════════════════════════════════════════════════════════════════

#: Jak dlouho (s) počkat, když byl náš požadavek na přepočet jen zařazen do
#: fronty (``"queued"``) a provede ho běžící přepočet.
PRESTAVBA_CEKANI_NA_PREPOCET_S = 300.0
_PRESTAVBA_KROK_CEKANI_S = 0.5


async def _prestav_historii_po_iob(
    user_id: int,
    casy_davek: List[Optional[datetime]],
    *,
    duvod: str = "po_prepoctu_iob",
) -> None:
    """Po doběhnutí přepočtu IOB přestaví protokoly jídel v okně dávek
    (vlastní DB session). ⛔ Nikdy nevyhodí (kromě ``CancelledError``)."""
    casy = [_aware(c) for c in (casy_davek or []) if c is not None]
    if not casy:
        return
    try:
        # Požadavek mohl skončit ve frontě („queued") ⇒ počkat, až běžící
        # přepočet doběhne (provede i náš požadavek), ať nečteme starou timeline.
        cekano = 0.0
        while (user_id in _running_recalculations
               and cekano < PRESTAVBA_CEKANI_NA_PREPOCET_S):
            await asyncio.sleep(_PRESTAVBA_KROK_CEKANI_S)
            cekano += _PRESTAVBA_KROK_CEKANI_S

        from database import AsyncSessionLocal
        from services import meal_protocol_rebuild

        async with AsyncSessionLocal() as db:
            await meal_protocol_rebuild.prestav_po_zmene_davky(
                db, user_id, casy, (), duvod=duvod, jen_existujici=True,
            )
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 — ⛔ Q13 A: nesmí nic shodit
        logger.error(
            "iob.recalc.rebuild_error", user_id=user_id,
            error=str(e)[:200], error_type=type(e).__name__,
        )


async def _prepocet_po_ulozeni_davek(
    user_id: int, dose_timestamps: List[datetime]
) -> str:
    """Přepočet IOB po uložení dávek + následná přestavba historie jídel."""
    status = await run_iob_recalc(
        user_id, kind="new_doses",
        new_dose_timestamps=list(dose_timestamps),
        source="dose_save",
    )
    await _prestav_historii_po_iob(user_id, list(dose_timestamps))
    return status


def schedule_iob_recalc_after_dose_save(
    user_id: int, dose_timestamps: List[datetime]
) -> None:
    """⭐ C21: serverový přepočet IOB PO COMMITU uložených dávek (sync push).

    Naplánuje se na pozadí (``fire_and_forget``) ⇒ odpověď na uložení dávky
    na přepočet nečeká a jeho chyba ji nemůže shodit. Volající to navíc
    obaluje vlastním try/except (i chyba naplánování ⛔ neblokuje dávku)."""
    if not dose_timestamps:
        return
    from utils.tasks import fire_and_forget

    # ⭐ V2b-Z: po přepočtu ještě přestavba historie jídel (``iob_before``).
    asyncio.create_task(fire_and_forget(
        _prepocet_po_ulozeni_davek(user_id, list(dose_timestamps)),
        "iob_recalc_after_dose_save",
    ))


async def reconcile_iob_recent(user_id: int) -> str:
    """⭐ C21: pravidelná kontrola — přepočti IOB za posledních 24 h.
    Dožene, co se ztratilo (restart backendu s čekajícím požadavkem, chyba
    dřívějšího přepočtu, appka nestihla poslat /iob/recalculate)."""
    now = datetime.now(timezone.utc)
    return await run_iob_recalc(
        user_id, kind="window",
        from_time=now - timedelta(hours=RECONCILE_WINDOW_HOURS), to_time=now,
        calculation_basis="reconcile", source="reconcile",
    )


def _iob_lookback_minutes() -> int:
    """Kolik minut PŘED (nej)dřívějším časem dávky začít IOB přepočet, aby se
    pokryla celá doba účinku i nejpomalejšího subtypu. = max DIA napříč subtypy
    a env override ``DIA_MINUTES``."""
    from services.iob_service import DIA_MINUTES, INSULIN_SUBTYPE_PARAMS

    return max([DIA_MINUTES] + [p["dia"] for p in INSULIN_SUBTYPE_PARAMS.values()])


async def _recompute_iob_window(user_id: int, from_time: datetime) -> None:
    """L-03: přepočti IOBTimeline od ``from_time`` do teď.

    Reuse EXISTUJÍCÍ IOB matematiky (``iob_service.recalculate_iob_timeline`` —
    stejná funkce, kterou volá router ``/iob/recalculate``) i TÉHOŽ mutexu
    (aby hook a mobilní recalc neběžely paralelně).

    ⭐ C21 (V2a-A3): když přepočet už běží, požadavek se ⛔ nezahodí
    („skip_mutex"), ale zapamatuje a provede po doběhnutí (``run_iob_recalc``)."""
    status = await run_iob_recalc(
        user_id,
        kind="window",
        from_time=from_time,
        to_time=datetime.now(timezone.utc),
        calculation_basis="dose_edit",
        source="dose_edit",
    )
    logger.info(
        "invalidate.iob.result",
        user_id=user_id,
        status=status,
        from_time=from_time.isoformat(),
    )


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ K1 (N1, rozhodnutí Q-A6 A, 28. 9. 2026): přepočet meal AUC / ISF se při
# obsazeném zámku ⛔ NEZAHODÍ — stejný vzor jako IOB C21 výš.
#
# Dřív: ``user_recalc_lock`` (pg_try_advisory_lock) obsazený ⇒ jen log
# „skip_locked" a konec. Běžící přepočet si ale data načetl na začátku ⇒ druhou
# změnu (oprava dávky + hned oprava jídla, nový hook po léčbě hypa, …) nemusel
# vidět ⇒ ISF / AUC zastaralé až 12 h.
#
# Teď: požadavek se ZAPAMATUJE (per-uživatel, sloučené okno) a jediný
# „pracovník" daného uživatele ho provede, jakmile zámek získá — i když zámek
# drží někdo mimo tuhle frontu (12h úloha, ruční /statistics/recalculate-*):
# pak pracovník krátce čeká (``ZAMEK_KROK_S``) a zkusí to znovu, nejdéle
# ``ZAMEK_CEKANI_S``. Bez nové tabulky (⛔ migrace) — 1 worker, in-process
# stav stačí; co se ztratí restartem, dožene 12h tik ``tasks.recalc_monitor``.
# Vše běží na pozadí (``fire_and_forget``) ⇒ ⛔ nikdy neblokuje požadavek.
# ⛔ Výpočty samotné (``meal_auc_service``, ``isf_service``) se nemění.
# ═══════════════════════════════════════════════════════════════════════════

#: Krok čekání na zámek držený jiným během (s).
ZAMEK_KROK_S = 2.0
#: Jak dlouho nejvýš čekat na zámek držený jiným během (s); pak zbytek dožene
#: další požadavek nebo 12h tik (zalogováno „pending_left").
ZAMEK_CEKANI_S = 600.0


@dataclass
class _PendingOkno:
    """Sloučený čekající požadavek na přepočet ISF jednoho uživatele."""

    full: bool = False                  # celé okno (97 dní) — přebije úzká okna
    od: Optional[datetime] = None       # úzké okno (nejdřívější začátek)
    do: Optional[datetime] = None       # úzké okno (nejpozdější konec)


@dataclass
class _PendingDny:
    """⭐ R-1: sloučený čekající požadavek na přepočet meal AUC."""

    full: bool = False                              # celá historie — přebije dny
    dny: Set[datetime] = field(default_factory=set)  # jen tyto UTC dny


_pending_isf: Dict[int, _PendingOkno] = {}
_isf_worker: Set[int] = set()
_pending_meals: Dict[int, _PendingDny] = {}
_meals_worker: Set[int] = set()


def _merge_meals(user_id: int, dny: Optional[List[datetime]]) -> None:
    """Synchronní (bez ``await``) ⇒ atomické vůči pracovníkovi. ``None`` =
    celá historie (přebije dny); jinak se dny sjednotí."""
    p = _pending_meals.get(user_id)
    if p is None:
        p = _pending_meals[user_id] = _PendingDny()
    if dny is None:
        p.full = True
        p.dny.clear()
        return
    if not p.full:
        p.dny.update(dny)


def _merge_isf(user_id: int, od: Optional[datetime], do: Optional[datetime]) -> None:
    """Synchronní (bez ``await``) ⇒ atomické vůči pracovníkovi."""
    p = _pending_isf.get(user_id)
    if p is None:
        p = _pending_isf[user_id] = _PendingOkno()
    if od is None or do is None:
        p.full, p.od, p.do = True, None, None
        return
    if p.full:
        return
    od, do = _aware(od), _aware(do)
    p.od = od if p.od is None or od < p.od else p.od
    p.do = do if p.do is None or do > p.do else p.do


async def _s_frontou(
    user_id: int,
    *,
    druh: str,
    lock_class: int,
    ceka,
    vezmi,
    proved,
) -> str:
    """Společný pracovník fronty (ISF / jídla). ``ceka()`` — čeká něco?,
    ``vezmi()`` — vyjme čekající požadavek (synchronně), ``proved(p)`` —
    provede ho (vlastní session). Vrací ``"done"`` | ``"error"`` | ``"left"``.
    ⛔ Nevyhodí (kromě ``CancelledError``)."""
    from utils.db_locks import user_recalc_lock

    stav = "done"
    kola = 0
    cekano = 0.0
    while ceka() and kola < MAX_PENDING_ROUNDS:
        async with user_recalc_lock(user_id, lock_class) as got_lock:
            if got_lock:
                p = vezmi()
                kola += 1
                try:
                    await proved(p)
                except asyncio.CancelledError:
                    raise
                except Exception as e:  # noqa: BLE001 — best-effort
                    stav = "error"
                    logger.error(f"invalidate.{druh}.error", user_id=user_id,
                                 error=str(e)[:200], error_type=type(e).__name__)
                continue
        # Zámek drží jiný běh (12h úloha / ruční přepočet / jiný proces) ⇒
        # ⛔ nezahazovat: počkat a zkusit znovu (jeho data mohla být stará).
        if cekano >= ZAMEK_CEKANI_S:
            logger.warning(f"invalidate.{druh}.pending_left", user_id=user_id,
                           cekano_s=cekano)
            return "left"
        logger.info(f"invalidate.{druh}.wait_locked", user_id=user_id)
        await asyncio.sleep(ZAMEK_KROK_S)
        cekano += ZAMEK_KROK_S
    if ceka():
        logger.warning(f"invalidate.{druh}.pending_left", user_id=user_id, kola=kola)
    return stav


async def _recalc_meals(user_id: int, dny: Optional[List[datetime]] = None) -> str:
    """L-02/L-03: full-historical meal recalc (plní/uklízí meal_responses +
    missed_bolus_events) pod meal advisory lockem — přesně jako scheduler a
    ruční ``/statistics/recalculate-meals``. Negativní idempotence je uvnitř
    ``meal_auc_service`` (L-02).

    ⭐ K1 (N1, Q-A6 A): když lock drží jiný běh, požadavek se ⛔ nezahodí —
    zapamatuje se a provede po jeho doběhnutí (viz blok výš). Vrací
    ``"queued"`` (už běží pracovník — provede ho), ``"done"``, ``"error"``
    nebo ``"left"``.

    ⭐ R-1: ``dny`` (UTC půlnoci) ⇒ jen tyto dny (``run_meal_days``, jen
    ≤ včera — výsledek dne totožný s plným přepočtem); bez nich celá
    historie. Ve frontě plný požadavek přebije dny, dny se sjednotí."""
    from utils.db_locks import LOCK_CLASS_MEAL_RECALC

    _merge_meals(user_id, dny)
    if user_id in _meals_worker:
        logger.info("invalidate.meal.queued", user_id=user_id)
        return "queued"
    _meals_worker.add(user_id)

    def _vezmi():
        return _pending_meals.pop(user_id, None) or _PendingDny(full=True)

    async def _proved(p: _PendingDny) -> None:
        from database import AsyncSessionLocal
        from services import meal_auc_service  # modul ⇒ jde podvrhnout v testu

        async with AsyncSessionLocal() as db:
            if p.full:
                auc, missed = await meal_auc_service.run_full_historical(db, user_id)
                logger.info(
                    "invalidate.meal.done", user_id=user_id, auc=auc, missed=missed
                )
                return
            auc, missed = await meal_auc_service.run_meal_days(db, user_id, p.dny)
            logger.info(
                "invalidate.meal.done", user_id=user_id, auc=auc, missed=missed,
                dny=len(p.dny),
            )

    try:
        return await _s_frontou(
            user_id, druh="meal", lock_class=LOCK_CLASS_MEAL_RECALC,
            ceka=lambda: user_id in _pending_meals, vezmi=_vezmi, proved=_proved,
        )
    finally:
        # ⚠️ Mezi posledním `ceka()` a `discard` není `await` ⇒ nový požadavek
        # nepropadne mezi „nic nečeká" a „pracovník skončil".
        _meals_worker.discard(user_id)


async def _recalc_isf(
    user_id: int,
    od: Optional[datetime] = None,
    do: Optional[datetime] = None,
) -> str:
    """L-02/L-03: ISF recalc (plní/uklízí isf_korekce + isf_estimates) pod ISF
    advisory lockem. Negativní idempotence uvnitř ``isf_service`` (L-02).

    ``od``/``do`` = ÚZKÉ okno časů korekcí (N1: po jídle / léčbě hypa); bez
    nich celé okno (97 dní) jako dřív. Konec se ořízne na „teď − 3 h" (korekce
    s nedoběhlým 3h oknem se ⛔ nevyhodnocuje — stejně jako 12h tik).

    ⭐ K1 (N1, Q-A6 A): při obsazeném zámku se požadavek ⛔ nezahodí (viz blok
    výš); souběžné požadavky se sloučí (celé okno přebije úzká)."""
    from utils.db_locks import LOCK_CLASS_ISF_RECALC

    _merge_isf(user_id, od, do)
    if user_id in _isf_worker:
        logger.info("invalidate.isf.queued", user_id=user_id)
        return "queued"
    _isf_worker.add(user_id)

    def _vezmi():
        return _pending_isf.pop(user_id, None) or _PendingOkno(full=True)

    async def _proved(p: _PendingOkno) -> None:
        from database import AsyncSessionLocal
        from services import isf_service  # modul ⇒ jde podvrhnout v testu

        if p.full:
            async with AsyncSessionLocal() as db:
                saved = await isf_service.calculate_isf_from_corrections(
                    db=db, user_id=user_id)
            logger.info("invalidate.isf.done", user_id=user_id, blocks=saved)
            return
        hranice = datetime.now(timezone.utc) - timedelta(hours=isf_service.CGM_WINDOW_H)
        do_ = min(p.do, hranice)
        if p.od > do_:
            # Žádná korekce v okně nemá doběhlé 3h měření ⇒ není co měnit
            # (do tabulky se dostane až 12h tikem, už s novými daty).
            logger.info("invalidate.isf.window_empty", user_id=user_id)
            return
        async with AsyncSessionLocal() as db:
            saved = await isf_service.calculate_isf_from_corrections(
                db=db, user_id=user_id, from_time=p.od, to_time=do_)
        logger.info("invalidate.isf.done", user_id=user_id, blocks=saved,
                    okno_od=p.od.isoformat(), okno_do=do_.isoformat())

    try:
        return await _s_frontou(
            user_id, druh="isf", lock_class=LOCK_CLASS_ISF_RECALC,
            ceka=lambda: user_id in _pending_isf, vezmi=_vezmi, proved=_proved,
        )
    finally:
        _isf_worker.discard(user_id)


async def invalidate_after_dose_mutation(
    user_id: int,
    old_timestamp: datetime,
    new_timestamp: Optional[datetime] = None,
    recompute_iob: bool = True,
) -> None:
    """L-03: jednotný invalidační hook po mutaci ``InsulinDose``
    (PATCH edit / DELETE soft-delete / PATCH ``/link``).

    Best-effort — každá část izolovaná v try/except, chyba nesmí ovlivnit už
    commitnutý edit (volá se přes ``fire_and_forget``).

    Parametry
    ---------
    old_timestamp / new_timestamp : čas dávky PŘED / PO editaci. IOB se
        přepočítá od ``min(old, new) - maxDIA`` do teď (dřív aktivní dávky
        pokryje interní lookback recalcu).
    recompute_iob : pro edit (amount/timestamp/subtype/type) a delete = True.
        Pro čistou změnu linku (meal_event_id) = False — link neovlivní SOUČET
        IOB (IOBTimeline ukládá total, ne matched/free split), jen párování
        jídlo↔bolus → stačí meal/ISF přepočet.
    """
    # 1) IOB timeline — jen když se mohl změnit součet IOB (edit/delete).
    if recompute_iob:
        anchor = old_timestamp
        if new_timestamp is not None and new_timestamp < anchor:
            anchor = new_timestamp
        from_time = anchor - timedelta(minutes=_iob_lookback_minutes())
        try:
            await _recompute_iob_window(user_id, from_time)
        except Exception as e:
            logger.error("invalidate.iob.error", user_id=user_id, error=str(e)[:200])
        # ⭐ V2b-Z: IOB timeline je nová ⇒ přestavět protokoly jídel v okně
        # dávky (``iob_before``). ⛔ Nikdy nevyhodí.
        await _prestav_historii_po_iob(user_id, [old_timestamp, new_timestamp])

    # 2) meal AUC / missed-bolus okna (dávka mohla ovlivnit párování jídlo↔bolus).
    try:
        await _recalc_meals(user_id)
    except Exception as e:
        logger.error("invalidate.meal.error", user_id=user_id, error=str(e)[:200])

    # 3) ISF okna (dávka je/byla izolovaná korekce; link ji z izolace vyřadí).
    try:
        await _recalc_isf(user_id)
    except Exception as e:
        logger.error("invalidate.isf.error", user_id=user_id, error=str(e)[:200])


async def invalidate_after_meal_change(
    user_id: int,
    casy_jidel: Optional[List[Optional[datetime]]] = None,
) -> None:
    """L-02: po soft-delete NEBO editaci jídla (timestamp/porce) přepočti
    navazná meal + ISF okna (best-effort).

    * soft-delete: odvozené řádky KONKRÉTNÍHO jídla jsou už smazané ATOMICKY v
      mazací transakci (viz ``MealEventRepository.invalidate_derived_for_meal``);
      tenhle přepočet doladí okolí — dávky odpojené od smazaného jídla mohou
      nově splnit ISF izolaci a full-historical uklidí případné sirotky.
    * edit timestampu/porce: meal_responses/missed_bolus jsou klíčované
      meal_event_id → recalc je jen UPSERTNE s novými hodnotami (žádný sirotek),
      ale bez tohoto hooku by staré hodnoty žily až do 12h scheduler tiku. Změna
      času jídla navíc mění ISF izolaci (jídlo ±2h okolo korekce).

    IOB SOUČET se změnou jídla nemění (žádná dávka nezmizela/neposunula se),
    takže IOB nepřepočítáváme.

    ⭐ K4 (N1, Q-A4 A): volá se i po ZALOŽENÍ jídla (create, duplicate,
    ``/sync/push``) — dopsané jídlo v okně korekce ji dělá nečistou (K5-1
    bod 2/3). ``casy_jidel`` ⇒ ISF jen v úzkém okně korekcí, které jídlo
    v čase M může zasáhnout: [M − 3 h, M + 5 h] (jídlo během 3h okna korekce;
    jídlo < 3 h, s pizza efektem < 5 h před korekcí). Bez časů celé okno
    (úprava/smazání jídla — beze změny).

    ⭐ R-1 (Q-N1-1): s ``casy_jidel`` i meal AUC jen dotčené UTC dny
    (``meal_auc_service.dny_po_zalozeni_jidel`` — den jídla ± okraj 4 h přes
    půlnoc). Jídla jen z dneška ⇒ AUC se ⛔ nepočítá vůbec (plný přepočet
    dnešek nezpracuje nikdy). Bez (platných) časů dál celá historie."""
    try:
        casy_m = [_aware(c) for c in (casy_jidel or []) if c is not None]
        if casy_m:
            from services import meal_auc_service

            dny = meal_auc_service.dny_po_zalozeni_jidel(casy_m)
            vcera = meal_auc_service.posledni_zpracovany_den()
            if any(d <= vcera for d in dny):
                await _recalc_meals(user_id, dny=dny)
            else:
                logger.info("invalidate.meal.skip_today", user_id=user_id)
        else:
            await _recalc_meals(user_id)
    except Exception as e:
        logger.error("invalidate.meal.error", user_id=user_id, error=str(e)[:200])
    try:
        casy = [_aware(c) for c in (casy_jidel or []) if c is not None]
        if casy:
            from services.isf_service import CGM_WINDOW_H, MEAL_BEFORE_PIZZA_H

            await _recalc_isf(
                user_id,
                min(casy) - timedelta(hours=CGM_WINDOW_H),
                max(casy) + timedelta(hours=MEAL_BEFORE_PIZZA_H),
            )
        else:
            await _recalc_isf(user_id)
    except Exception as e:
        logger.error("invalidate.isf.error", user_id=user_id, error=str(e)[:200])


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ CL-NEW-02 (N1, rozhodnutí Q-A2 A, 28. 9. 2026): po zápisu / opravě /
# smazání LÉČBY HYPA (``RescueEvent``) hned přepočítat ISF a historii jídel.
#
# Dřív: POST/PATCH/DELETE ``/rescue`` jen commitly. ISF dál počítal s „čistou"
# korekcí, během níž se jedl cukr (menší ISF ⇒ větší korekce, ≤ 12 h do tiku),
# a jídlo, po kterém bylo nutné jíst cukr, zůstalo v historii „úspěšné"
# (≤ 7 dní do týdenní přestavby, starší nikdy).
#
# ⛔ Pravidla se nemění (K5-1 bod 3 + O70 b: záchrana v (t0 − 3 h, t0 + 3 h]
# ⇒ korekce ven; Q3 c A: záchrana v okně jídla ⇒ neúspěch) — jen se uplatní
# HNED i na pozdě zapsaná data. Běží na pozadí PO commitu (⛔ nikdy neblokuje
# ani neshodí uložení léčby hypa — DK10 / Q13 A; alarmová cesta netknutá).
# ═══════════════════════════════════════════════════════════════════════════


async def invalidate_after_rescue_change(
    user_id: int, casy: List[Optional[datetime]]
) -> None:
    """Přestavba jídel v okně léčby (jen existující protokoly — ⛔ nezakládá)
    + ISF v úzkém okně [min(R) − 3 h, max(R) + 3 h]. Předej STARÝ i NOVÝ čas.
    ⛔ Nikdy nevyhodí (kromě ``CancelledError``)."""
    casy_ok = [_aware(c) for c in (casy or []) if c is not None]
    if not casy_ok:
        return
    # 1) historie jídel
    try:
        from sqlalchemy import select

        from database import AsyncSessionLocal
        from models.meal_protocol import MealProtocol
        from services import meal_protocol_rebuild

        async with AsyncSessionLocal() as db:
            ids = await meal_protocol_rebuild.jidla_zasazena_zachranou(
                db, user_id, casy_ok)
            if ids:
                s_protokolem = set((await db.execute(
                    select(MealProtocol.meal_event_id).where(
                        MealProtocol.user_id == user_id,
                        MealProtocol.meal_event_id.in_(ids),
                    )
                )).scalars().all())
                ids = [i for i in ids if i in s_protokolem]
            if ids:
                v = await meal_protocol_rebuild.prestav_jidla(db, user_id, ids)
                logger.info("invalidate.rescue.meals_done", user_id=user_id,
                            **v.jako_dict())
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001 — best-effort
        logger.error("invalidate.rescue.meals_error", user_id=user_id,
                     error=str(e)[:200], error_type=type(e).__name__)
    # 2) ISF (K5-1 bod 3 + O70 b: záchrana v (t0 − 3 h, t0 + 3 h])
    try:
        from services.isf_service import CGM_WINDOW_H, ZACHRANA_PRED_H

        await _recalc_isf(
            user_id,
            min(casy_ok) - timedelta(hours=CGM_WINDOW_H),
            max(casy_ok) + timedelta(hours=ZACHRANA_PRED_H),
        )
    except asyncio.CancelledError:
        raise
    except Exception as e:  # noqa: BLE001
        logger.error("invalidate.isf.error", user_id=user_id, error=str(e)[:200])


def naplanuj_po_zmene_zachrany(user_id: int, casy: List[Optional[datetime]]) -> None:
    """Naplánuje :func:`invalidate_after_rescue_change` na pozadí
    (``fire_and_forget``) — odpověď na uložení léčby hypa na nic nečeká.
    Volající to navíc obaluje try/except (chyba plánování ⛔ neblokuje)."""
    casy = [c for c in (casy or []) if c is not None]
    if not casy:
        return
    from utils.tasks import fire_and_forget

    asyncio.create_task(fire_and_forget(
        invalidate_after_rescue_change(user_id, casy), "rescue_change_recalc",
    ))
