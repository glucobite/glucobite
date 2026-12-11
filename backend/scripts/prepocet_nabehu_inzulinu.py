"""⭐ B30.2 fáze 1 (medicínský audit 2026-10, O6; 2. 10. 2026): RUČNÍ přepočet
odhadu doby náběhu rychlého inzulinu z vlastních čistých korekcí (NANEČISTO).

═══ CO DĚLÁ ═══
Pro každého uživatele s rychlými dávkami (nebo jen ``--uzivatel``):
  1. načte dávky, jídla, záchrany za posledních ``--dni`` dní (výchozí 180),
  2. vybere čisté korekce PŘESNĚ podle dotazu 2b (``services.iob_nabeh``),
     CGM z jednoho senzoru na korekci (prioritní z profilu; B24.0 ještě není),
  3. zvlášť pro každý subtyp inzulinu spočítá fit náběhu (DIA = dnešní
     nastavení uživatele z B7), bootstrap po dnech 1000× (95% interval)
     a „co by se navrhlo" podle runbooku,
  4. vypíše souhrn; s ``--apply`` přidá řádky do ``iob_nabeh_odhady``.

⛔ ``user_iob_settings``, ``iob_timeline`` ani výpočet dávky se NEMĚNÍ —
zapisuje se jen nová tabulka ``iob_nabeh_odhady`` (appka ji ukáže s 🔬).
Žádný plánovač: spouští se ručně (runbook: přepočet 1× měsíčně).

═══ BEZPEČNOST ═══
  * Výchozí režim = ``--dry-run`` (NANEČISTO): nic se nezapíše, transakce se
    vrátí.
  * ``--apply`` zapíše (jedna transakce: všechno, nebo nic). Opakovaný běh
    přidá nové řádky (historie odhadů; platí nejnovější).
  * Registruje VŠECHNY modely (runbook kap. 0 bod 9).
  * ⛔ Spouští MAJITEL po migraci 0102, ⛔ nikdy agent.

═══ POUŽITÍ (na serveru) ═══
    docker exec glucobite python -m scripts.prepocet_nabehu_inzulinu            # 1) nanečisto
    docker exec glucobite python -m scripts.prepocet_nabehu_inzulinu --apply    # 2) zapsat
    (volitelně ``--uzivatel 1``, ``--dni 180``)
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import pkgutil
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Dict, Iterable, List, Optional

import models as _models_pkg

# models/__init__ je NEÚPLNÝ ⇒ načti všechny modely (jinak NoReferencedTableError).
for _m in pkgutil.iter_modules(_models_pkg.__path__):
    importlib.import_module(f"models.{_m.name}")

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

from services import iob_nabeh as nab  # noqa: E402

VYCHOZI_DNI = 180


@dataclass
class DataUzivatele:
    """Vše, co výpočet potřebuje (odpojené od ORM)."""

    davky: List[nab.Davka]
    jidla: List[datetime]
    zachrany: List[datetime]
    prioritni: Optional[str]
    #: {subtyp: (dia, peak, zdroj)} — dnešní nastavení B7 (jen čtení)
    nastaveni: Dict[str, tuple]
    #: načte CGM body pro okno (od, do)
    nacti_cgm: Callable[[datetime, datetime], Awaitable[List[nab.BodCgm]]]
    poznamky: List[str] = field(default_factory=list)


# ═════════════════════════════════════════════════════════════════════════════
# DB (jen ČTENÍ)
# ═════════════════════════════════════════════════════════════════════════════

def _utc(t: datetime) -> datetime:
    return t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t


def subtyp_davky(dose, pen_subtypes: dict) -> str:
    """Stejné pořadí jako ``iob_service.calculate_iob_at_time`` (M236c)."""
    from services.iob_service import _detect_subtype_from_name, _is_fiasp

    s = getattr(dose, "insulin_subtype", None)
    name = getattr(dose, "insulin_name", None)
    if not s and pen_subtypes and name in pen_subtypes:
        s = pen_subtypes[name]
    if not s:
        s = _detect_subtype_from_name(name)
    if not s and _is_fiasp(name):
        s = "fiasp"
    s = (s or "novorapid").lower()
    from services.iob_parametry import SUBTYPY
    return s if s in SUBTYPY else "novorapid"


async def _uzivatele(session: AsyncSession, od: datetime) -> List[int]:
    from models.insulin_dose import InsulinDose

    r = await session.execute(
        select(InsulinDose.user_id).where(InsulinDose.timestamp >= od).distinct()
    )
    return sorted(u for (u,) in r.all() if u is not None)


async def nacti_data_z_db(session: AsyncSession, uid: int, od: datetime,
                          do: datetime) -> DataUzivatele:
    from models.glucose_reading import GlucoseReading
    from models.insulin_dose import InsulinDose
    from models.meal_event import MealEvent
    from models.rescue_event import RescueEvent
    from services.dose_enrichment import load_pen_subtypes
    from services.iob_parametry import SUBTYPY, efektivni_iob_parametry
    from services.meal_protocol_service import _klic_zdroje_cgm, _prioritni_zdroj_cgm

    # 4 h před oknem kvůli „jiná dávka / jídlo před" (2b).
    od_pred = od - timedelta(hours=4)
    pen = await load_pen_subtypes(session, uid)
    davky_orm = (await session.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == uid,
            InsulinDose.is_deleted.is_not(True),
            InsulinDose.is_prime.is_not(True),
            InsulinDose.timestamp >= od_pred, InsulinDose.timestamp <= do,
        )
    )).scalars().all()
    davky = [
        nab.Davka(id=d.id, ts=_utc(d.timestamp), amount=float(d.amount),
                  subtyp=subtyp_davky(d, pen), meal_event_id=d.meal_event_id)
        for d in davky_orm if nab.je_rychla_2b(d.insulin_type)
    ]
    jidla = [_utc(t) for (t,) in (await session.execute(
        select(MealEvent.timestamp).where(
            MealEvent.user_id == uid, MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= od_pred,
            MealEvent.timestamp <= do + timedelta(hours=6),
        )
    )).all()]
    zachrany = [_utc(t) for (t,) in (await session.execute(
        select(RescueEvent.timestamp).where(
            RescueEvent.user_id == uid, RescueEvent.is_deleted.is_not(True),
            RescueEvent.timestamp >= od_pred,
            RescueEvent.timestamp <= do + timedelta(hours=6),
        )
    )).all()]
    par = await efektivni_iob_parametry(session, uid)
    akt = par.aktualni()
    nastaveni = {}
    for s in SUBTYPY:
        r = par.aktualni_radek(s)
        nastaveni[s] = (int(akt[s]["dia"]), int(akt[s]["peak"]),
                        r.zdroj if r is not None else "sablona")
    prioritni = await _prioritni_zdroj_cgm(session, uid)

    async def nacti_cgm(a: datetime, b: datetime) -> List[nab.BodCgm]:
        rows = (await session.execute(
            select(GlucoseReading.timestamp, GlucoseReading.value, GlucoseReading.source)
            .where(
                GlucoseReading.user_id == uid,
                GlucoseReading.is_deleted.is_not(True),
                GlucoseReading.is_calibration.is_not(True),
                ~GlucoseReading.source.ilike("mock%"),
                GlucoseReading.timestamp >= a, GlucoseReading.timestamp <= b,
            )
        )).all()
        return [nab.BodCgm(ts=_utc(t), value=float(v), senzor=_klic_zdroje_cgm(s))
                for t, v, s in rows]

    return DataUzivatele(davky=[d for d in davky if d.ts >= od_pred],
                         jidla=jidla, zachrany=zachrany, prioritni=prioritni,
                         nastaveni=nastaveni, nacti_cgm=nacti_cgm)


# ═════════════════════════════════════════════════════════════════════════════
# Jádro (testovatelné bez DB přes ``nacti_data``)
# ═════════════════════════════════════════════════════════════════════════════

async def odhady_uzivatele(data: DataUzivatele, od: datetime, *,
                           iteraci: int = nab.BOOTSTRAP_ITERACI
                           ) -> tuple[List[nab.OdhadNabehu], Dict[str, int]]:
    # Korekce jen z okna (dávky před ``od`` slouží jen jako „jiná dávka před").
    kandidati, pocty = nab.kandidati_korekci(data.davky, data.jidla, data.zachrany, od)
    pocty.update({"bez_cgm_pred": 0, "start_pod_limitem": 0})
    korekce: List[nab.Korekce] = []
    for k in kandidati:
        a, b = nab.okno_cgm(k)
        body = await data.nacti_cgm(a, b)
        kor, duvod = nab.vyhodnot_korekci(k, body, data.prioritni)
        if kor is None:
            pocty[duvod] = pocty.get(duvod, 0) + 1
        else:
            korekce.append(kor)
    pocty["pouzitelnych"] = len(korekce)
    odhady = []
    for subtyp, ks in sorted(nab.podle_subtypu(korekce).items()):
        dia, peak, zdroj = data.nastaveni.get(subtyp, data.nastaveni["novorapid"])
        odhad = nab.odhad_nabehu(ks, subtyp=subtyp, dia=dia, peak_dnes=peak,
                                 zdroj_nastaveni=zdroj, iteraci=iteraci)
        odhad.detail["vyrazeno"] = dict(pocty)
        odhad.detail["prioritni_senzor"] = data.prioritni
        odhad.detail["omezeni"] = "B24.0 ještě není — jeden senzor na korekci podle priority"
        odhady.append(odhad)
    return odhady, pocty


def radek_z_odhadu(uid: int, o: nab.OdhadNabehu):
    from models.iob_parametry import IobNabehOdhad

    return IobNabehOdhad(
        user_id=uid, insulin_subtype=o.subtyp, stav=o.stav, duvod=o.duvod,
        dia_min=o.dia_min, peak_aktualni_min=o.peak_aktualni_min,
        zdroj_nastaveni=o.zdroj_nastaveni, n_korekci=o.n_korekci, n_dni=o.n_dni,
        nabeh_fit_min=o.nabeh_fit_min, interval_od_min=o.interval_od_min,
        interval_do_min=o.interval_do_min, navrh_min=o.navrh_min,
        na_hrane_mrizky=o.na_hrane_mrizky, sse=o.sse,
        bootstrap_platnych=o.bootstrap_platnych, krivka=o.krivka,
        detail=o.detail, verze_vypoctu=o.verze_vypoctu,
    )


def _f(x) -> str:
    return "—" if x is None else str(x)


async def prepocet(
    session,
    *,
    apply: bool,
    user_ids: Optional[Iterable[int]] = None,
    dni: int = VYCHOZI_DNI,
    ted: Optional[datetime] = None,
    nacti_data: Optional[Callable[..., Awaitable[DataUzivatele]]] = None,
    vypis: Callable[[str], object] = print,
    iteraci: int = nab.BOOTSTRAP_ITERACI,
) -> dict:
    """Jádro skriptu nad jednou session (volající drží transakci). V režimu
    ``apply`` jen ``session.add(IobNabehOdhad)``; jinak NIC nezapisuje."""
    ted = ted or datetime.now(timezone.utc)
    od = ted - timedelta(days=dni)
    nacti = nacti_data or nacti_data_z_db
    rezim = "ZÁPIS (--apply)" if apply else "NANEČISTO (--dry-run)"
    vypis(f"== B30.2 f1: náběh inzulinu z vlastních dat — {rezim}, okno {dni} dní ==")
    vypis("⛔ Výpočet dávky ani aktivního inzulinu se nemění (jen 🔬 odhad).")
    ids = list(user_ids) if user_ids is not None else await _uzivatele(session, od)
    souhrn: dict = {"rezim": rezim, "uzivatele": {}}
    for uid in ids:
        data = await nacti(session, uid, od, ted)
        odhady, pocty = await odhady_uzivatele(data, od, iteraci=iteraci)
        souhrn["uzivatele"][uid] = {"pocty": pocty, "odhady": [o.to_dict() for o in odhady]}
        vypis(f"\n-- uživatel {uid}: {pocty} (prioritní senzor: {_f(data.prioritni)}) --")
        if not odhady:
            vypis("   žádná čistá korekce ⇒ nevím (nic se neukládá)")
        for o in odhady:
            vypis(f"   {o.subtyp:<10} stav={o.stav:<10} důvod={_f(o.duvod):<24} "
                  f"korekcí={o.n_korekci} dní={o.n_dni} DIA={o.dia_min} "
                  f"dnes={o.peak_aktualni_min} fit={_f(o.nabeh_fit_min)} "
                  f"95%={_f(o.interval_od_min)}–{_f(o.interval_do_min)} "
                  f"návrh={_f(o.navrh_min)}")
            for t, v in o.krivka.items():
                vypis(f"      {t:>3} min: medián {_f(v['median_pokles_na_u'])} /U "
                      f"(n={v['korekci']}), data {_f(v['podil_dat'])}, "
                      f"model fit {_f(v['podil_model_fit'])}, dnes {_f(v['podil_model_dnes'])}")
            if apply:
                session.add(radek_z_odhadu(uid, o))
    if apply:
        await session.flush()
    return souhrn


async def _hlavni(args: argparse.Namespace) -> int:
    from database import AsyncSessionLocal, engine

    async with AsyncSessionLocal() as session:
        try:
            await prepocet(session, apply=args.apply,
                           user_ids=args.uzivatel or None, dni=args.dni)
            if args.apply:
                await session.commit()
                print("\n✅ ZAPSÁNO (jen iob_nabeh_odhady).")
            else:
                await session.rollback()
                print("\nℹ️ NANEČISTO: nic se nezapsalo. Zápis: --apply")
        except BaseException:
            await session.rollback()
            raise
    await engine.dispose()
    return 0


def main(argv: Optional[list] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.prepocet_nabehu_inzulinu",
        description="B30.2 f1: odhad náběhu inzulinu z vlastních korekcí (výchozí: nanečisto).",
    )
    parser.add_argument("--dry-run", action="store_true", help="jen vypsat (výchozí)")
    parser.add_argument("--apply", action="store_true",
                        help="zapsat odhady do iob_nabeh_odhady")
    parser.add_argument("--uzivatel", type=int, action="append",
                        help="jen tento user_id (lze opakovat)")
    parser.add_argument("--dni", type=int, default=VYCHOZI_DNI,
                        help=f"okno dat ve dnech (výchozí {VYCHOZI_DNI})")
    args = parser.parse_args(argv)
    if args.apply and args.dry_run:
        print("⛔ --apply a --dry-run se vylučují.", file=sys.stderr)
        return 2
    if args.dni < 14:
        print("⛔ --dni musí být aspoň 14.", file=sys.stderr)
        return 2
    return asyncio.run(_hlavni(args))


if __name__ == "__main__":
    sys.exit(main())
