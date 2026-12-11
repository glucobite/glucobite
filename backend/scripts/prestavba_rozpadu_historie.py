"""⭐ B3 (medicínský audit 2026-10, M-003 + M-004; 2. 10. 2026): doplnění
ROZPADU první dávky u uložené historie jídel (NANEČISTO).

═══ CO DĚLÁ ═══
Pro každého uživatele (nebo jen ``--uzivatel``) a každý protokol jídla
(``meal_protocols``, jen nejnovější protokol každého jídla) spočítá rozpad
první vlastní dávky (``this_meal``) na jídlo / korekci / IOB / trend —
STEJNOU funkcí jako ``build_protocol`` (``meal_protocol_service.
rozpad_pro_protokol`` → ``historie_rozpad.rozpad_davky``) — a vypíše po
jídlech z katalogu:

    dnešní průměr celých prvních dávek × nový medián části „jídlo" × počet
    vyřazených (jídlo ≤ 0 nebo > 3× medián) × protokolů bez vlastní dávky

(jen úspěšná, vyhodnocená jídla bez sdíleného bolusu, každé jídlo jednou,
max. 30 nejnovějších — jako ``suggest_dose``; bez rozdělení podle skupiny IOB,
takže číslo se může od karty dávky mírně lišit).

⛔ Výpočet dávky se tím NEMĚNÍ — nová pole jen čeká B4 (🟡 po 2–4 týdnech
a výslovném souhlasu majitele). Protokoly se ⛔ nepřestavují (akce, výsledek,
IOB skupina zůstávají) — mění se jen 7 sloupců rozpadu.

═══ BEZPEČNOST ═══
  * Výchozí režim = ``--dry-run`` (NANEČISTO): vše proběhne v transakci,
    vypíše se výsledek a transakce se ⛔ VRÁTÍ.
  * ``--apply`` zapíše (jedna transakce: všechno, nebo nic).
  * Idempotentní: druhý běh dá stejná čísla.
  * Registruje VŠECHNY modely (runbook kap. 0 bod 9 — ``models/__init__.py``
    je neúplný ⇒ jinak ``NoReferencedTableError``).
  * ⛔ Spouští MAJITEL při nasazení (po migraci 0098), ⛔ nikdy agent.

═══ POUŽITÍ (na serveru) ═══
    docker exec glucobite python -m scripts.prestavba_rozpadu_historie            # 1) nanečisto
    docker exec glucobite python -m scripts.prestavba_rozpadu_historie --apply    # 2) zapsat
    (volitelně ``--uzivatel 1``; opakovatelné)
"""
from __future__ import annotations

import argparse
import asyncio
import importlib
import pkgutil
import statistics
import sys
from typing import Callable, Iterable, Optional

import models as _models_pkg

# models/__init__ je NEÚPLNÝ ⇒ načti všechny modely (jinak NoReferencedTableError).
for _m in pkgutil.iter_modules(_models_pkg.__path__):
    importlib.import_module(f"models.{_m.name}")

from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession  # noqa: E402

#: Stejný strop jako `suggest_dose` (`_MIDI_MAX_PROTOKOLU`).
MAX_PROTOKOLU = 30


def souhrn_jidla(protokoly: list, catalog_portion_value: float | None) -> dict:
    """Čistá funkce (bez DB): dnešní průměr × nový medián pro JEDNO jídlo.

    ``protokoly`` = už vybrané protokoly (úspěch, vlastní dávka, nejnovější,
    seřazené od nejnovějšího); rozpad musí být v ``meal_part_u``."""
    from services.bolus_calculator_service import (
        _normalize_first_doses,
        _protocol_portion_value,
    )
    from services.historie_rozpad import novy_zaklad_nanecisto
    from services.meal_protocol_service import davky_k_jidlu

    vybrane = [p for p in protokoly if davky_k_jidlu(p)][:MAX_PROTOKOLU]
    if not vybrane:
        return {"pocet": 0, "prumer_dnes": None, "novy_median": None,
                "vyrazeno": 0, "bez_rozpadu": 0}
    prvni = [davky_k_jidlu(p)[0] for p in vybrane]
    porce = [_protocol_portion_value(p) for p in vybrane]
    prumer = statistics.mean(
        _normalize_first_doses(prvni, porce, catalog_portion_value))
    novy = novy_zaklad_nanecisto(vybrane, catalog_portion_value) or {}
    return {
        "pocet": len(vybrane),
        "prumer_dnes": round(prumer, 2),
        "novy_median": novy.get("zaklad_u"),
        "vyrazeno": novy.get("vyrazeno", 0),
        "bez_rozpadu": novy.get("bez_rozpadu", 0),
    }


async def _uzivatele(session: AsyncSession) -> list[int]:
    from models.meal_protocol import MealProtocol

    r = await session.execute(select(MealProtocol.user_id).distinct())
    return sorted(u for (u,) in r.all() if u is not None)


async def _rozloz_uzivatele(session: AsyncSession, uid: int) -> dict:
    """Spočítá a nastaví rozpad u všech (nejnovějších) protokolů uživatele."""
    from models.meal_event import MealEvent
    from models.meal_protocol import MealProtocol
    from services import meal_protocol_service as mps

    r = await session.execute(
        select(MealProtocol, MealEvent.timestamp)
        .join(MealEvent, MealEvent.id == MealProtocol.meal_event_id)
        .where(
            MealProtocol.user_id == uid,
            MealEvent.deleted_at.is_(None),
            mps.jen_nejnovejsi_protokol_jidla(),
        )
    )
    stat = {"protokolu": 0, "s_rozpadem": 0, "bez_vlastni_davky": 0,
            "chyb": 0, "zdroje": {}}
    for p, meal_ts in r.all():
        stat["protokolu"] += 1
        try:
            async with session.begin_nested():
                davka = await mps.nacti_prvni_vlastni_davku(
                    session, uid, p.meal_event_id, meal_ts)
                rozpad = await mps.rozpad_pro_protokol(
                    session, uid, prvni_davka=davka,
                    cgm_before=p.cgm_before, iob_before=p.iob_before,
                    cgm_trend=p.cgm_trend, cgm_trend_rate=p.cgm_trend_rate,
                )
            mps.nastav_rozpad(p, rozpad)
        except Exception as exc:  # noqa: BLE001 — po protokolech, nic neshodit
            stat["chyb"] += 1
            print(f"   ⚠️ protokol {p.id}: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        if rozpad is None:
            stat["bez_vlastni_davky"] += 1
        else:
            stat["s_rozpadem"] += 1
            z = rozpad["split_source"]
            stat["zdroje"][z] = stat["zdroje"].get(z, 0) + 1
    await session.flush()
    return stat


async def _souhrn_po_jidlech(session: AsyncSession, uid: int) -> list[dict]:
    from models.meal import Meal
    from models.meal_protocol import MealProtocol
    from services import meal_protocol_service as mps

    r = await session.execute(
        select(MealProtocol)
        .where(
            MealProtocol.user_id == uid,
            MealProtocol.meal_id.is_not(None),
            MealProtocol.success == True,  # noqa: E712
            MealProtocol.shared_bolus == False,  # noqa: E712
            MealProtocol.outcome_evaluated == True,  # noqa: E712
            mps.jen_nejnovejsi_protokol_jidla(),
        )
        .order_by(MealProtocol.created_at.desc(), MealProtocol.id.desc())
    )
    po_jidlech: dict[int, list] = {}
    for p in r.scalars().all():
        po_jidlech.setdefault(p.meal_id, []).append(p)
    if not po_jidlech:
        return []
    m_r = await session.execute(
        select(Meal.id, Meal.name, Meal.default_portion_value)
        .where(Meal.id.in_(list(po_jidlech)))
    )
    katalog = {mid: (nazev, porce) for mid, nazev, porce in m_r.all()}
    radky = []
    for mid, protokoly in po_jidlech.items():
        nazev, porce = katalog.get(mid, (f"jídlo {mid}", None))
        s = souhrn_jidla(protokoly, porce)
        if s["pocet"]:
            radky.append({"meal_id": mid, "nazev": nazev, **s})
    radky.sort(key=lambda x: -x["pocet"])
    return radky


def _f(x) -> str:
    return "—" if x is None else f"{x:.2f}"


async def prestavba(
    session: AsyncSession,
    *,
    apply: bool,
    user_ids: Optional[Iterable[int]] = None,
    vypis: Callable[[str], object] = print,
) -> dict:
    """Jádro skriptu nad jednou session (volající drží transakci)."""
    rezim = "ZÁPIS (--apply)" if apply else "NANEČISTO (--dry-run)"
    vypis(f"== B3: rozpad dávky v historii jídel — {rezim} ==")
    ids = list(user_ids) if user_ids is not None else await _uzivatele(session)
    souhrn: dict = {"rezim": rezim, "uzivatele": {}}
    for uid in ids:
        stat = await _rozloz_uzivatele(session, uid)
        radky = await _souhrn_po_jidlech(session, uid)
        souhrn["uzivatele"][uid] = {"stat": stat, "jidla": radky}
        vypis(f"\n-- uživatel {uid}: protokolů {stat['protokolu']}, s rozpadem "
              f"{stat['s_rozpadem']} {stat['zdroje']}, bez vlastní dávky "
              f"{stat['bez_vlastni_davky']}, chyb {stat['chyb']} --")
        vypis(f"{'jídlo':<36}{'podání':>7}{'dnes ⌀':>9}{'nový medián':>13}"
              f"{'vyřazeno':>10}{'bez rozpadu':>13}")
        for z in radky:
            vypis(f"{str(z['nazev'])[:35]:<36}{z['pocet']:>7}{_f(z['prumer_dnes']):>9}"
                  f"{_f(z['novy_median']):>13}{z['vyrazeno']:>10}{z['bez_rozpadu']:>13}")
    return souhrn


async def _hlavni(args: argparse.Namespace) -> int:
    from database import AsyncSessionLocal, engine

    async with AsyncSessionLocal() as session:
        try:
            await prestavba(session, apply=args.apply,
                            user_ids=args.uzivatel or None)
            if args.apply:
                await session.commit()
                print("\n✅ ZAPSÁNO.")
            else:
                await session.rollback()
                print("\nℹ️ NANEČISTO: nic se nezapsalo. Zápis: --apply")
        except BaseException:
            await session.rollback()
            raise
    await engine.dispose()
    return 0


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m scripts.prestavba_rozpadu_historie",
        description="B3: rozpad první dávky v historii jídel (výchozí: nanečisto).",
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="jen vypsat (výchozí)")
    parser.add_argument("--apply", action="store_true", help="opravdu zapsat")
    parser.add_argument("--uzivatel", type=int, action="append",
                        help="jen tento user_id (lze opakovat)")
    args = parser.parse_args(argv)
    if args.apply and args.dry_run:
        print("⛔ --apply a --dry-run se vylučují.", file=sys.stderr)
        return 2
    return asyncio.run(_hlavni(args))


if __name__ == "__main__":
    sys.exit(main())
