"""⭐ C04 / NEW16 / NEW17 / NEW18 (V2b-A2, 2026-09-25): PŘESTAVBA historie jídla.

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md)
-------------------------------------------------------------------------
* **Q4 A 🔁** — *„přezkoumat celou databázi až do začátku a celé to přestavět …
  cron job jednou týdně … a po každé změně jídla přestavět, případně při
  naskenování pera"*.
* Proč: protokol jídla (``meal_protocols``) se dřív sestavil JEN při založení
  jídla. Mobil posílá nejdřív jídla a pak dávky (R2 bod C) ⇒ dávka naskenovaná
  po jídle se do historie nedostala. KOLO-3 C-1: 303 z 628 jídel (48 %) mělo
  přiřazenou dávku, kterou historie neviděla.

CO TENHLE MODUL DĚLÁ (a co ⛔ NE)
-------------------------------
* Jen **orchestruje**: které protokoly přestavět, reset vyhodnocení a nové
  vyhodnocení. ⛔ Pravidla, co smí do protokolu a kdy je jídlo „úspěšné",
  ⛔ NEVYMÝŠLÍ — volá výhradně ``meal_protocol_service.build_protocol`` a
  ``meal_protocol_service.vyhodnot_protokol`` (ty spravuje V2b-A1: K2-2 B
  jen přiřazené dávky přes ``davky_k_jidlu``, prostřik nikdy (DK3), C03
  pokrytí okna, NEW13 IOB skupina). Přestavba proto nikdy nevrátí prostřik
  do historie — rozhoduje builder a čtení historie.
* ⛔ Chyba přestavby NIKDY neshodí uložení jídla/dávky (jako Q13 A): funkce
  ``*_po_zmene`` / ``po_zalozeni_jidel`` nikdy nevyhodí, volají se AŽ PO commitu.

KDY SE PŘESTAVUJE
-----------------
* po změně jídla (porce, čas, smazání) — jídla ±4 h kolem starého i nového času
  (sdílený bolus ±15 min, „hodin od posledního jídla", uvolněné dávky),
* po nové / opravené / smazané dávce, změně vazby a (od)značení prostřiku —
  jídla, v jejichž okně protokolu dávka leží (starý i nový čas),
* po založení jídla (create, duplicate, ``/sync/push``) — NEW18; ⭐ N1
  (SO-CL-02): i sousední jídla ±4 h,
* ⭐ N1 (CL-NEW-01): dávka zasáhne jídla v [T − 240 min, T + max DIA] (IOB
  skupina), ⭐ N1 (CL-NEW-02): léčba hypa jídla v [R − 240, R + 90 min]
  (``recalc_invalidation.invalidate_after_rescue_change``),
* týdně (``tasks/meal_protocol_rebuild_monitor``, 14 dní zpět) — pojistka,
* jednorázově celá historie (``scripts/prestavba_historie_jidel.py``).
"""
from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from utils.logging import get_logger

logger = get_logger(__name__)

# Okno protokolu jídla (build_protocol, sekce 3 „Actions"): dávky v
# [jídlo − 90 min, jídlo + 240 min]. Dávka v čase T proto leží v protokolu
# každého jídla s časem v [T − 240 min, T + 90 min].
OKNO_DAVKY_PRED_JIDLEM = timedelta(minutes=90)
OKNO_DAVKY_PO_JIDLE = timedelta(minutes=240)


def okno_iob_davky(max_dia_min: Optional[int] = None) -> timedelta:
    """⭐ CL-NEW-01 (N1, Q-A1 B, 28. 9. 2026): jak dlouho po dávce ještě
    ovlivňuje ``iob_before`` (a tím IOB skupinu) protokolu jídla = max doba
    působení inzulinu (DIA) napříč subtypy a env ``IOB_DIA`` (dnes 300 min).

    Stejný zdroj jako ``recalc_invalidation._iob_lookback_minutes`` a
    ``meal_protocol_service._iob_pred_jidlem_z_davek`` (dávky v
    [jídlo − max DIA, jídlo]). ⛔ Vzorec IOB ani hranice skupin se nemění —
    jen KTERÁ jídla se po změně dávky přestaví.

    ⭐ B7: ``max_dia_min`` = nejdelší DIA uživatele (parametry jsou per
    uživatel); ``None`` ⇒ jako dřív (tabulka před B7 + env)."""
    from services.iob_service import DIA_MINUTES, INSULIN_SUBTYPE_PARAMS

    if max_dia_min is not None:
        return timedelta(minutes=max(DIA_MINUTES, int(max_dia_min)))
    return timedelta(minutes=max(
        [DIA_MINUTES] + [p["dia"] for p in INSULIN_SUBTYPE_PARAMS.values()]))

# Změna jídla (čas/porce/smazání) zasáhne i sousední jídla: sdílený bolus
# (±15 min), „hodin od posledního jídla" dalšího jídla a dávky uvolněné
# smazáním (ty leží ±30 min od jídla ⇒ jejich okna jsou uvnitř ±4 h).
OKOLI_ZMENY_JIDLA = timedelta(hours=4)

# Nad tolik zasažených jídel se přestavba z požadavku přesune na pozadí
# (vlastní session), aby první import historie pera (stovky dávek) nezdržel
# odpověď mobilu. Týdenní úloha je pojistka, kdyby pozadí nedoběhlo.
LIMIT_INLINE = 30

# Vyhodnocení (evaluate_pending_outcomes) bere protokoly starší než 4 h.
_VYHODNOCENI_PO = timedelta(hours=4)


@dataclass
class VysledekPrestavby:
    """Souhrn jedné přestavby (pro logy, dohled a datový skript)."""

    prestaveno: int = 0
    chyb: int = 0
    vyhodnoceno: int = 0
    jidla: list[int] = field(default_factory=list)
    #: V2b-OPRAVY bod 8: zneplatněné protokoly smazaných jídel (jen prestav_okno).
    zneplatneno: int = 0

    def jako_dict(self) -> dict:
        return {
            "prestaveno": self.prestaveno,
            "chyb": self.chyb,
            "vyhodnoceno": self.vyhodnoceno,
            "jidel": len(self.jidla),
            "zneplatneno": self.zneplatneno,
        }


def _cisla(ids: Iterable[Optional[int]]) -> set[int]:
    return {int(i) for i in ids if i is not None}


def _casy(casy: Iterable[Optional[datetime]]) -> list[datetime]:
    return [c for c in casy if c is not None]


async def _ziva_jidla(db: AsyncSession, user_id: int, ids: set[int]) -> list[int]:
    """Jen nesmazaná jídla daného uživatele (⛔ ``build_protocol`` sám smazané
    jídlo nerozpozná a protokol by mu znovu založil)."""
    if not ids:
        return []
    r = await db.execute(
        select(MealEvent.id).where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.id.in_(ids),
        )
    )
    return sorted(set(r.scalars().all()))


async def jidla_v_okne(
    db: AsyncSession,
    user_id: int,
    t_od: Optional[datetime],
    t_do: Optional[datetime],
) -> list[int]:
    """Nesmazaná jídla uživatele s časem v [t_od, t_do] (``None`` = bez meze)."""
    q = select(MealEvent.id).where(
        MealEvent.user_id == user_id,
        MealEvent.deleted_at.is_(None),
    )
    if t_od is not None:
        q = q.where(MealEvent.timestamp >= t_od)
    if t_do is not None:
        q = q.where(MealEvent.timestamp <= t_do)
    r = await db.execute(q.order_by(MealEvent.timestamp.asc()))
    return list(r.scalars().all())


async def jidla_zasazena_davkou(
    db: AsyncSession,
    user_id: int,
    casy_davek: Iterable[Optional[datetime]],
    meal_event_ids: Iterable[Optional[int]] = (),
) -> list[int]:
    """Jídla, v jejichž okně protokolu leží některý z časů dávky, + výslovně
    uvedená jídla (stará/nová vazba).

    ⭐ CL-NEW-01 (N1, Q-A1 B): horní mez = T + max(90 min, max DIA). Dávka
    v čase T neleží jen v AKCÍCH jídel do T + 90 min, ale mění i ``iob_before``
    (IOB skupinu) každého jídla v době svého působení — svačina 2 h po obědě
    s 8 U má IOB ~3 U („high"). Dřív se přestavba po pozdním skenu pera
    zastavila na T + 90 min a svačina zůstala „low" až do týdenní přestavby."""
    from services.iob_parametry import max_dia_uzivatele

    ids = _cisla(meal_event_ids)
    # ⭐ B7: okno = max DIA TOHOTO uživatele (u migrovaných 300 min jako dřív).
    horni = max(OKNO_DAVKY_PRED_JIDLEM,
                okno_iob_davky(await max_dia_uzivatele(db, user_id)))
    for t in _casy(casy_davek):
        ids.update(await jidla_v_okne(
            db, user_id, t - OKNO_DAVKY_PO_JIDLE, t + horni,
        ))
    return await _ziva_jidla(db, user_id, ids)


async def jidla_zasazena_zachranou(
    db: AsyncSession,
    user_id: int,
    casy_zachrany: Iterable[Optional[datetime]],
) -> list[int]:
    """⭐ CL-NEW-02 (N1, Q-A2 A): jídla, v jejichž protokolu / vyhodnocení leží
    léčba hypa v čase R — akce protokolu [jídlo − 90, jídlo + 240 min] a okno
    vyhodnocení [jídlo, jídlo + 240 min] ⇒ jídla v [R − 240 min, R + 90 min].
    (⛔ Ne okno max DIA — léčba hypa není inzulin, IOB nemění.)"""
    ids: set[int] = set()
    for t in _casy(casy_zachrany):
        ids.update(await jidla_v_okne(
            db, user_id, t - OKNO_DAVKY_PO_JIDLE, t + OKNO_DAVKY_PRED_JIDLEM,
        ))
    return await _ziva_jidla(db, user_id, ids)


async def jidla_zasazena_zmenou_jidla(
    db: AsyncSession,
    user_id: int,
    casy_jidla: Iterable[Optional[datetime]],
    meal_event_ids: Iterable[Optional[int]] = (),
) -> list[int]:
    """Jídlo samo + sousední jídla ±4 h kolem starého i nového času."""
    ids = _cisla(meal_event_ids)
    for t in _casy(casy_jidla):
        ids.update(await jidla_v_okne(
            db, user_id, t - OKOLI_ZMENY_JIDLA, t + OKOLI_ZMENY_JIDLA,
        ))
    return await _ziva_jidla(db, user_id, ids)


_RESET_POLI = {
    "outcome_evaluated": False,
    "success": None,
    "success_score": None,
    "peak_cgm": None,
    "peak_time_min": None,
    "nadir_cgm": None,
    "time_in_range_pct": None,
    "auc": None,
    "tar_episode": None,
    "tbr_episode": None,
    "rescue_needed": None,
}


async def _reset_vyhodnoceni(db: AsyncSession, user_id: int, meal_event_id: int) -> list:
    """Zahodí staré vyhodnocení protokolu, aby se jídlo vyhodnotilo znovu podle
    dnešních pravidel (``evaluate_pending_outcomes``). Nic necommituje.

    🪤 Přes ORM, ⛔ ne hromadným UPDATE: ``build_protocol`` právě načetl
    protokol do identity mapy; hromadný UPDATE by ho tam nechal se STARÝMI
    hodnotami a vyhodnocení, které nastaví tytéž hodnoty (např.
    ``outcome_evaluated=True``), by pak ORM nepovažoval za změnu a ⛔ nezapsal.
    """
    r = await db.execute(
        select(MealProtocol).where(
            MealProtocol.user_id == user_id,
            MealProtocol.meal_event_id == meal_event_id,
        )
    )
    protokoly = list(r.scalars().all())
    for p in protokoly:
        for pole, hodnota in _RESET_POLI.items():
            setattr(p, pole, hodnota)
    await db.flush()
    return protokoly


async def _pocet_cekajicich(db: AsyncSession, user_id: int) -> int:
    hranice = datetime.now(timezone.utc) - _VYHODNOCENI_PO
    r = await db.execute(
        select(func.count(MealProtocol.id)).where(
            MealProtocol.user_id == user_id,
            MealProtocol.outcome_evaluated == False,  # noqa: E712
            MealProtocol.created_at < hranice,
        )
    )
    return int(r.scalar() or 0)


async def vyhodnot_cekajici(db: AsyncSession, user_id: int, max_kol: int = 100_000) -> int:
    """Záloha pro službu bez ``vyhodnot_protokol``: vyhodnotí čekající
    protokoly (ne jen 20 za hodinu jako ``tasks/outcome_monitor``). Opakuje ``evaluate_pending_outcomes``, dokud
    ubývá čekajících; skončí, když se počet nesníží (zbylé jsou mladé bez dat —
    ty dožene hodinová úloha). Vrací počet vyhodnocených."""
    from services.meal_protocol_service import evaluate_pending_outcomes

    celkem = 0
    predtim = await _pocet_cekajicich(db, user_id)
    kolo = 0
    while predtim > 0 and kolo < max_kol:
        kolo += 1
        celkem += int(await evaluate_pending_outcomes(db, user_id) or 0)
        potom = await _pocet_cekajicich(db, user_id)
        if potom >= predtim:
            break
        predtim = potom
    return celkem


async def prestav_jidla(
    db: AsyncSession,
    user_id: int,
    meal_event_ids: Iterable[Optional[int]],
    *,
    resetovat_vyhodnoceni: bool = True,
    vyhodnotit: bool = True,
) -> VysledekPrestavby:
    """Jádro: pro každé živé jídlo ``build_protocol`` (založí chybějící
    protokol, přepíše existující) + reset vyhodnocení + nové vyhodnocení
    (``meal_protocol_service.vyhodnot_protokol`` — pravidla V2b-A1, Q3 c A).
    Chyba jednoho jídla se zaloguje a pokračuje se dál.

    ⚠️ ``build_protocol`` sám commituje ⇒ volat až PO commitu uložení.

    ⭐ SO-CL-01 (N1, Q-A3 A, 28. 9. 2026): reset vyhodnocení se dělá PŘED
    ``build_protocol`` (pod týmž zámkem sestavení) ⇒ commit uvnitř
    ``build_protocol`` uloží nové vstupy (dávky, porce, IOB skupinu) SPOLU
    s „nevyhodnoceno". Dřív se nové vstupy commitly se STARÝM ``success`` a
    reset přišel až potom — při chybě vyhodnocení ho rollback vrátil a jídlo
    s nikdy nevyhodnocenou dávkou zůstalo „úspěšné" v historii. Teď po chybě
    zůstane „čeká" (mimo historii) a hodinová úloha / ``vyhodnot_cekajici`` ho
    dožene. ⛔ Pravidla vyhodnocení se nemění.
    """
    from services import meal_protocol_service as mps  # late: cyklus importů
    from utils.db_locks import meal_protocol_build_lock

    # ⭐ Vyhodnocení jednoho protokolu je v meal_protocol_service (V2b-A1).
    # Přímé volání (ne smyčka přes evaluate_pending_outcomes bez ORDER BY)
    # vyhodnotí právě přestavěné protokoly. Bez něj (starší služba) záloha
    # přes ``vyhodnot_cekajici``.
    vyhodnot_jeden = getattr(mps, "vyhodnot_protokol", None)
    hodnoceno = {getattr(mps, "USPECH", object()), getattr(mps, "NEUSPECH", object())}

    vysledek = VysledekPrestavby()
    ids = await _ziva_jidla(db, user_id, _cisla(meal_event_ids))
    vysledek.jidla = ids
    for me_id in ids:
        try:
            if resetovat_vyhodnoceni:
                # SO-CL-01: zámek sestavení PŘED resetem (advisory xact lock je
                # v téže transakci re-entrantní — ``build_protocol`` si ho vezme
                # znovu). Bez něj by reset (zámek řádku) a souběžná přestavba
                # téhož jídla (advisory zámek) mohly čekat jedna na druhou.
                await meal_protocol_build_lock(db, me_id)
                await _reset_vyhodnoceni(db, user_id, me_id)
            pid = await mps.build_protocol(db, user_id, me_id)
            if pid is None:
                continue
            if resetovat_vyhodnoceni:
                # Znovu načíst (po commitu) — vč. protokolu, který build právě
                # založil; hodnoty jsou už resetované a uložené.
                protokoly = await _reset_vyhodnoceni(db, user_id, me_id)
                if vyhodnotit and vyhodnot_jeden is not None:
                    now = datetime.now(timezone.utc)
                    for p in protokoly:
                        if p.created_at is not None and p.created_at < now - _VYHODNOCENI_PO:
                            if await vyhodnot_jeden(db, user_id, p, now) in hodnoceno:
                                vysledek.vyhodnoceno += 1
                await db.commit()
            vysledek.prestaveno += 1
        except Exception as exc:  # best-effort po jídlech
            vysledek.chyb += 1
            logger.warning(
                "meal_protocol_rebuild.meal_failed",
                meal_event_id=me_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    if vyhodnotit and vysledek.prestaveno and (
        vyhodnot_jeden is None or not resetovat_vyhodnoceni
    ):
        try:
            vysledek.vyhodnoceno += await vyhodnot_cekajici(db, user_id)
        except Exception as exc:  # vyhodnocení dožene hodinová úloha
            vysledek.chyb += 1
            logger.warning(
                "meal_protocol_rebuild.evaluate_failed",
                user_id=user_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    return vysledek


async def prestav_okno(
    db: AsyncSession,
    user_id: int,
    t_od: Optional[datetime],
    t_do: Optional[datetime],
    **kw,
) -> VysledekPrestavby:
    """Přestaví všechna jídla v okně (``t_od=None`` = od prvního jídla).

    V2b-OPRAVY (revize V2b bod 8): navíc zneplatní protokoly SMAZANÝCH jídel
    v okně, které ještě visí na položce katalogu (typicky protokol založený
    souběžnou přestavbou těsně po smazání) — přes ``build_protocol``, které
    smazané jídlo pozná (⛔ nemaže, jen zneplatní)."""
    ids = await jidla_v_okne(db, user_id, t_od, t_do)
    vysledek = await prestav_jidla(db, user_id, ids, **kw)
    vysledek.zneplatneno = await zneplatnit_protokoly_smazanych_jidel(
        db, user_id, t_od, t_do)
    return vysledek


async def zneplatnit_protokoly_smazanych_jidel(
    db: AsyncSession,
    user_id: int,
    t_od: Optional[datetime],
    t_do: Optional[datetime],
) -> int:
    """V2b-OPRAVY bod 8: protokoly smazaných jídel (v okně), které ještě mají
    ``meal_id`` ⇒ ``build_protocol`` je zneplatní. Chyba jednoho jídla se jen
    zaloguje. Vrací počet zpracovaných jídel."""
    from services import meal_protocol_service as mps  # late: cyklus importů

    q = (
        select(MealEvent.id)
        .join(MealProtocol, MealProtocol.meal_event_id == MealEvent.id)
        .where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_not(None),
            MealProtocol.user_id == user_id,
            MealProtocol.meal_id.is_not(None),
        )
    )
    if t_od is not None:
        q = q.where(MealEvent.timestamp >= t_od)
    if t_do is not None:
        q = q.where(MealEvent.timestamp <= t_do)
    ids = sorted(set((await db.execute(q)).scalars().all()))
    hotovo = 0
    for me_id in ids:
        try:
            await mps.build_protocol(db, user_id, me_id)
            hotovo += 1
        except Exception as exc:  # best-effort po jídlech
            logger.warning(
                "meal_protocol_rebuild.invalidate_failed",
                meal_event_id=me_id,
                error_type=type(exc).__name__,
                error=str(exc)[:200],
            )
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    return hotovo


# ── Post-commit háčky (⛔ nikdy nevyhodí) ─────────────────────────────────────


async def _prestav_v_nove_session(user_id: int, ids: list[int]) -> None:
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        v = await prestav_jidla(session, user_id, ids)
        logger.info("meal_protocol_rebuild.background_done", user_id=user_id, **v.jako_dict())


def _na_pozadi(user_id: int, ids: list[int], duvod: str) -> None:
    from utils.tasks import fire_and_forget

    asyncio.create_task(fire_and_forget(
        _prestav_v_nove_session(user_id, ids), f"meal_protocol_rebuild_{duvod}",
    ))
    logger.info(
        "meal_protocol_rebuild.scheduled_background",
        user_id=user_id, jidel=len(ids), duvod=duvod,
    )


async def _bezpecne(db: AsyncSession, user_id: int, ids: list[int], duvod: str, **kw) -> Optional[VysledekPrestavby]:
    if not ids:
        return VysledekPrestavby()
    if len(ids) > LIMIT_INLINE:
        _na_pozadi(user_id, ids, duvod)
        return None
    v = await prestav_jidla(db, user_id, ids, **kw)
    logger.info("meal_protocol_rebuild.done", user_id=user_id, duvod=duvod, **v.jako_dict())
    return v


async def prestav_po_zmene_davky(
    db: AsyncSession,
    user_id: int,
    casy_davek: Iterable[Optional[datetime]],
    meal_event_ids: Iterable[Optional[int]] = (),
    *,
    duvod: str = "davka",
    jen_existujici: bool = False,
) -> Optional[VysledekPrestavby]:
    """Po nové / opravené / smazané dávce, změně vazby nebo (od)značení
    prostřiku: přestaví jídla, v jejichž okně dávka leží (předej starý i nový
    čas) + výslovně uvedená jídla. ⛔ Nikdy nevyhodí. Volat PO commitu.

    ``jen_existujici=True`` (V2b-Z, volá ``recalc_invalidation`` po přepočtu
    IOB na pozadí): přestaví jen jídla, která protokol UŽ mají — ⛔ nezakládá
    nové. Zakládání dělá inline cesta požadavku; druhá session na pozadí by
    jinak mohla souběžně založit jídlu druhý protokol
    (``meal_protocols.meal_event_id`` nemá unique)."""
    try:
        ids = await jidla_zasazena_davkou(db, user_id, casy_davek, meal_event_ids)
        if jen_existujici and ids:
            r = await db.execute(
                select(MealProtocol.meal_event_id).where(
                    MealProtocol.user_id == user_id,
                    MealProtocol.meal_event_id.in_(ids),
                )
            )
            s_protokolem = set(r.scalars().all())
            ids = [i for i in ids if i in s_protokolem]
        return await _bezpecne(db, user_id, ids, duvod)
    except Exception as exc:  # noqa: BLE001 — ⛔ nesmí shodit uložení
        logger.error(
            "meal_protocol_rebuild.failed",
            user_id=user_id, duvod=duvod,
            error_type=type(exc).__name__, error=str(exc)[:200],
        )
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


async def prestav_po_zmene_jidla(
    db: AsyncSession,
    user_id: int,
    casy_jidla: Iterable[Optional[datetime]],
    meal_event_ids: Iterable[Optional[int]] = (),
    *,
    duvod: str = "jidlo",
) -> Optional[VysledekPrestavby]:
    """Po změně porce/času nebo smazání jídla: jídlo samo + jídla ±4 h kolem
    starého i nového času. ⛔ Nikdy nevyhodí. Volat PO commitu."""
    try:
        ids = await jidla_zasazena_zmenou_jidla(db, user_id, casy_jidla, meal_event_ids)
        return await _bezpecne(db, user_id, ids, duvod)
    except Exception as exc:  # noqa: BLE001 — ⛔ nesmí shodit uložení
        logger.error(
            "meal_protocol_rebuild.failed",
            user_id=user_id, duvod=duvod,
            error_type=type(exc).__name__, error=str(exc)[:200],
        )
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


async def po_zalozeni_jidel(
    db: AsyncSession,
    user_id: int,
    meal_event_ids: Iterable[Optional[int]],
    *,
    duvod: str = "nove_jidlo",
) -> Optional[VysledekPrestavby]:
    """NEW18: po založení jídla (create / duplicate / ``/sync/push``) sestaví
    jeho protokol stejnou cestou jako přestavba. Nové jídlo ještě nemá
    vyhodnocení ⇒ bez resetu a bez vyhodnocení (dožene hodinová úloha).
    ⛔ Nikdy nevyhodí. Volat PO commitu.

    ⭐ SO-CL-02 (N1, Q-A4 A, 28. 9. 2026): nové jídlo mění i SOUSEDY — sdílený
    bolus (±15 min), „hodin od posledního jídla" — stejně jako úprava a
    smazání jídla. Proto se přestaví i existující jídla ±4 h kolem nových
    (s resetem a novým vyhodnocením). Dřív: dezert dopsaný 10 min po obědě
    nechal oběd „samostatně úspěšný" (jedna dávka pokryla obě jídla ⇒ historie
    oběda by příště nabídla víc inzulinu). ⛔ Pravidla (±15 min) beze změny."""
    try:
        ids = await _ziva_jidla(db, user_id, _cisla(meal_event_ids))
        vysledek = await _bezpecne(
            db, user_id, ids, duvod, resetovat_vyhodnoceni=False, vyhodnotit=False,
        )
        if ids:
            casy = list((await db.execute(
                select(MealEvent.timestamp).where(
                    MealEvent.user_id == user_id, MealEvent.id.in_(ids))
            )).scalars().all())
            nova = set(ids)
            sousede = [i for i in await jidla_zasazena_zmenou_jidla(db, user_id, casy)
                       if i not in nova]
            v_sousede = await _bezpecne(db, user_id, sousede, f"{duvod}_sousede")
            if vysledek is not None and v_sousede is not None:
                vysledek.prestaveno += v_sousede.prestaveno
                vysledek.chyb += v_sousede.chyb
                vysledek.vyhodnoceno += v_sousede.vyhodnoceno
                vysledek.jidla = sorted(set(vysledek.jidla) | set(v_sousede.jidla))
        return vysledek
    except Exception as exc:  # noqa: BLE001 — ⛔ nesmí shodit uložení
        logger.error(
            "meal_protocol_rebuild.failed",
            user_id=user_id, duvod=duvod,
            error_type=type(exc).__name__, error=str(exc)[:200],
        )
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


# ── Ruční přehodnocení (POST /bolus-calculator/reevaluate-protocols) ─────────


@dataclass
class VysledekPrehodnoceni:
    """Souhrn ručního přehodnocení (odpověď endpointu ``reevaluate-protocols``)."""

    resetovano: int = 0
    prehodnoceno: int = 0
    stavy: dict = field(default_factory=dict)

    def pocet(self, *stavy: str) -> int:
        return sum(int(self.stavy.get(s, 0)) for s in stavy)


async def prehodnot_protokoly(
    db: AsyncSession,
    user_id: int,
    *,
    vse: bool,
    now: Optional[datetime] = None,
) -> VysledekPrehodnoceni:
    """⭐ V2b-Z: ruční přehodnocení protokolů PODLE PRAVIDEL C03 (V2b-A1).

    Nahrazuje starou logiku endpointu ``reevaluate-protocols``, která
    (a) při ``reset_all`` přepočítala ``success`` z uložených metrik ⛔ bez
    kontroly pokrytí CGM (70 % + díra ≤ 30 min) a (b) při ``reset_null``
    vracela „nelze posoudit" (``success NULL``, vyhodnoceno) zpátky do fronty.

    * ``vse=True``  — všechny protokoly starší než 4 h: zahodí staré
      vyhodnocení (přes ORM, viz ``_reset_vyhodnoceni``) a vyhodnotí znovu
      ``meal_protocol_service.vyhodnot_protokol``.
    * ``vse=False`` — jen „nelze posoudit" (``success NULL``, vyhodnoceno):
      vyhodnotí je znovu PŘÍMO (pozdě dorazivší data je můžou zhodnotit), ale
      ⛔ nevrací je do fronty — bez dat zůstanou „nelze posoudit".

    ⛔ Vlastní pravidla nemá — stav rozhoduje výhradně ``vyhodnot_protokol``.
    Protokol se nepřestavuje (to dělá přestavba / datový skript). Commituje
    po každém protokolu; chyba jednoho protokolu se zaloguje a pokračuje se dál.
    """
    from services import meal_protocol_service as mps  # late: cyklus importů

    now = now or datetime.now(timezone.utc)
    q = select(MealProtocol.id).where(
        MealProtocol.user_id == user_id,
        MealProtocol.created_at < now - _VYHODNOCENI_PO,
    )
    if not vse:
        q = q.where(
            MealProtocol.outcome_evaluated == True,  # noqa: E712
            MealProtocol.success.is_(None),
        )
    ids = list((await db.execute(q.order_by(MealProtocol.id.asc()))).scalars().all())

    vysledek = VysledekPrehodnoceni()
    for pid in ids:
        try:
            p = (await db.execute(
                select(MealProtocol).where(MealProtocol.id == pid)
            )).scalar_one_or_none()
            if p is None:
                continue
            if vse:
                for pole, hodnota in _RESET_POLI.items():
                    setattr(p, pole, hodnota)
                vysledek.resetovano += 1
            stav = await mps.vyhodnot_protokol(db, user_id, p, now)
            vysledek.prehodnoceno += 1
            vysledek.stavy[stav] = vysledek.stavy.get(stav, 0) + 1
            # Commit po každém protokolu ⇒ chyba jednoho (rollback) nevrátí
            # už hotová přehodnocení ostatních.
            await db.commit()
        except Exception as exc:  # noqa: BLE001 — best-effort po protokolech
            vysledek.stavy["chyba"] = vysledek.stavy.get("chyba", 0) + 1
            logger.warning(
                "meal_protocol_rebuild.reevaluate_failed",
                protocol_id=pid, error_type=type(exc).__name__, error=str(exc)[:200],
            )
            try:
                await db.rollback()
            except Exception:  # noqa: BLE001
                pass
    await db.commit()
    logger.info(
        "meal_protocol_rebuild.reevaluated",
        user_id=user_id, vse=vse, prehodnoceno=vysledek.prehodnoceno,
        **{f"stav_{k}": v for k, v in vysledek.stavy.items()},
    )
    return vysledek
