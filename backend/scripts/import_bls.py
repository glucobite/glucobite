"""⭐ POTRAVINY-BLS (1. 10. 2026): idempotentní import českého výběru BLS 4.0
do sdíleného katalogu ``public_foods`` (⛔ bez migrace — vejde se do
stávajících sloupců).

Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut, CC BY 4.0 —
upraveno, přeloženo. Data: ``services/data_bls/bls_4_0_cz_vyber.json``.

═══ PRAVIDLA ═══
* Klíč: ``source_id = "bls:<BLS kód>"`` (stabilní), ``source = "bls"``.
* Nový kód ⇒ nový řádek.
* Řádek ``source = "bls"`` se stejnými hodnotami ⇒ nic (opakovaný běh
  nic neduplikuje ani nepřepisuje).
* Řádek ``source = "bls"`` s JINÝMI hodnotami (ruční úprava nebo starší
  verze dat) ⇒ **výchozí: nechat být** a jen vypsat. Přepsat jen
  s ``--prepsat-zmenene`` (vědomé rozhodnutí majitele).
* Řádek se stejným ``source_id``, ale jiným ``source`` (např. někdo položku
  ručně převzal jako ``manual``) ⇒ ⛔ nikdy se nemění a nevzniká duplicita.
* Cizí řádky (OFF, USDA, seed, restaurace…) se ⛔ nikdy nečtou ani nemění —
  dotaz bere jen ``source = 'bls'`` nebo ``source_id LIKE 'bls:%'``.
* BLS řádky, které v datech už nejsou, se ⛔ nemažou (jen se vypíšou).
* DK11: chybějící živina ⇒ NULL, ⛔ nikdy 0.

⛔ Nic z toho nevstupuje do výpočtu dávky — jen přibudou položky katalogu,
které člověk vybírá a k nimž zadává porci stejně jako dnes.

═══ POUŽITÍ (spouští MAJITEL; ⛔ agent nikdy na serveru) ═══
    python -m scripts.import_bls                       # nanečisto (výchozí = --dry-run)
    python -m scripts.import_bls --apply               # zapsat nové řádky
    python -m scripts.import_bls --apply --prepsat-zmenene   # + přepsat změněné BLS řádky
"""
from __future__ import annotations

import argparse
import asyncio
from datetime import datetime, timezone

from sqlalchemy import or_, select

from models.public_food import PublicFood
from services import bls_katalog

NAZEV = "import_bls"


def _stejne(a, b) -> bool:
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(float(a) - float(b)) < 1e-6
    return a == b


def _rozdily(radek: PublicFood, novy: dict) -> list[str]:
    return [p for p in bls_katalog.POLE_RADKU if not _stejne(getattr(radek, p), novy[p])]


async def proved(session, *, apply: bool = False, prepsat_zmenene: bool = False,
                 polozky: list[dict] | None = None) -> dict:
    """Jádro importu (testovatelné nad libovolnou session).

    Vrací souhrn: ``novych``, ``beze_zmeny``, ``zmenene`` (seznam kódů),
    ``prepsano``, ``cizi_zdroj`` (kódy převzaté jiným zdrojem),
    ``navic_v_db`` (BLS řádky, které už v datech nejsou), ``celkem_v_datech``,
    ``apply``.
    """
    if polozky is None:
        polozky = bls_katalog.nacti()["polozky"]
    nove_radky = {bls_katalog.source_id(p["kod"]): bls_katalog.polozka_na_radek(p) for p in polozky}

    existujici = (await session.execute(
        select(PublicFood).where(or_(
            PublicFood.source == bls_katalog.SOURCE,
            PublicFood.source_id.like(f"{bls_katalog.SOURCE_ID_PREFIX}%"),
        ))
    )).scalars().all()
    podle_sid: dict[str, list[PublicFood]] = {}
    for r in existujici:
        if r.source_id:
            podle_sid.setdefault(r.source_id, []).append(r)

    souhrn = {"apply": apply, "celkem_v_datech": len(nove_radky), "novych": 0,
              "beze_zmeny": 0, "zmenene": [], "prepsano": 0, "cizi_zdroj": [],
              "navic_v_db": []}
    ted = datetime.now(timezone.utc)

    for sid, novy in nove_radky.items():
        radky = podle_sid.get(sid) or []
        nase = [r for r in radky if r.source == bls_katalog.SOURCE]
        if radky and not nase:
            souhrn["cizi_zdroj"].append(sid)  # převzato ručně / jiným zdrojem ⇒ ⛔ nesahat
            continue
        if not nase:
            souhrn["novych"] += 1
            if apply:
                session.add(PublicFood(**novy, last_fetched_at=ted, created_at=ted, updated_at=ted))
            continue
        radek = nase[0]
        rozdil = _rozdily(radek, novy)
        if not rozdil:
            souhrn["beze_zmeny"] += 1
            continue
        souhrn["zmenene"].append({"source_id": sid, "pole": rozdil})
        if apply and prepsat_zmenene:
            for pole in bls_katalog.POLE_RADKU:
                setattr(radek, pole, novy[pole])  # ⛔ i None (DK11) — data říkají „chybí"
            radek.last_fetched_at = ted
            radek.updated_at = ted
            souhrn["prepsano"] += 1

    souhrn["navic_v_db"] = sorted(
        r.source_id for r in existujici
        if r.source == bls_katalog.SOURCE and r.source_id not in nove_radky)

    if apply:
        await session.commit()
    # Nanečisto se do session nic nepřidalo ani nezměnilo ⇒ není co vracet.
    return souhrn


def _vypis(s: dict) -> None:
    rezim = "ZÁPIS" if s["apply"] else "NANEČISTO (nic se nezapsalo)"
    print(f"== {NAZEV} — {rezim} ==")
    print(f"zdroj: {bls_katalog.ATRIBUCE}")
    print(f"položek v datech: {s['celkem_v_datech']}")
    print(f"nových: {s['novych']}   beze změny: {s['beze_zmeny']}   "
          f"odlišných: {len(s['zmenene'])}   přepsáno: {s['prepsano']}")
    for z in s["zmenene"][:50]:
        print(f"  odlišné: {z['source_id']}  pole: {', '.join(z['pole'])}")
    if s["zmenene"] and not s["prepsano"]:
        print("  ⚠️  Odlišné řádky se NEPŘEPSALY (mohou být ručně upravené). "
              "Přepsat: --apply --prepsat-zmenene")
    if s["cizi_zdroj"]:
        print(f"převzato jiným zdrojem (nesahám): {len(s['cizi_zdroj'])}")
    if s["navic_v_db"]:
        print(f"BLS řádky, které už v datech nejsou (nemažu): {len(s['navic_v_db'])}")


async def _run(apply: bool, prepsat: bool) -> None:
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        _vypis(await proved(session, apply=apply, prepsat_zmenene=prepsat))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    skupina = ap.add_mutually_exclusive_group()
    skupina.add_argument("--dry-run", action="store_true", help="jen vypsat (výchozí)")
    skupina.add_argument("--apply", action="store_true", help="ZAPSAT do public_foods")
    ap.add_argument("--prepsat-zmenene", action="store_true",
                    help="s --apply přepsat i BLS řádky s odlišnými hodnotami")
    a = ap.parse_args()
    if a.prepsat_zmenene and not a.apply:
        ap.error("--prepsat-zmenene má smysl jen s --apply")
    asyncio.run(_run(a.apply, a.prepsat_zmenene))


if __name__ == "__main__":
    main()
