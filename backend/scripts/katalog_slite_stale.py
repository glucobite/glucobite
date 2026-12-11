"""C17 / Q10 A (2026-09-25): označit SLITÉ řádky katalogu potravin k novému stažení.

═══ PROČ ═══
`services/food_lookup_service._upsert_food` do 25. 9. 2026 hledal po
nenalezeném barcode výrobek podle `name`+`source`. Dva různé výrobky stejného
názvu (jogurt A 5 g/100 g, jogurt B 14 g/100 g) se tak slily do jednoho řádku:
sken B přepsal řádku A sacharidy, značku i `source_id`, ale barcode nechal A.
Další sken A pak vrátil data B (150 g jogurtu A: 2,1 U místo 0,8 U).

Kód je opravený (hledání podle jména jen pro řádky BEZ barcode a se stejným
`source_id`). Tenhle skript uklidí to, co se slilo DŘÍV: OFF řádek, kde
`source_id` ≠ `barcode`, dostane `last_fetched_at = NULL` ⇒ při dalším skenu
toho barcode ho server stáhne z OFF znovu a přepíše správnými daty.
Do té doby ho hledání v cache vrací s příznakem `needs_refresh: true`.

⛔ Nic se nemaže. Mění se jen `last_fetched_at` (+ `updated_at`).
Seed a USDA řádky se nemění (slití vzniká jen u OFF řádků s barcode).

═══ POUŽITÍ (spouští MAJITEL při nasazení; ⛔ agent nikdy) ═══
    python -m scripts.katalog_slite_stale                 # nanečisto: jen vypíše
    python -m scripts.katalog_slite_stale --zaloha        # + uloží zálohu dotčených řádků (JSON), nic nemění
    python -m scripts.katalog_slite_stale --ostre         # záloha + zápis
Idempotentní: druhý běh `--ostre` nic nenajde (označené řádky mají
`last_fetched_at IS NULL`).
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

NAZEV = "katalog_slite_stale"
VYCHOZI_ZALOHA_DIR = "data/zalohy-skriptu"

_KANDIDATI_SQL = text(
    """
    SELECT * FROM public_foods
    WHERE source = 'off'
      AND barcode IS NOT NULL AND source_id IS NOT NULL
      AND source_id <> barcode
      AND last_fetched_at IS NOT NULL
    ORDER BY id
    """
)


def _zapis_zalohu(zaloha_dir, obsah: dict) -> str:
    d = Path(zaloha_dir or VYCHOZI_ZALOHA_DIR)
    d.mkdir(parents=True, exist_ok=True)
    razitko = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    cesta = d / f"zaloha_{NAZEV}_{razitko}.json"
    cesta.write_text(json.dumps(obsah, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return str(cesta)


async def proved(session, *, rezim: str = "nanecisto", zaloha_dir=None) -> dict:
    """Jádro skriptu (testovatelné nad libovolnou session).

    rezim: 'nanecisto' (jen výpis) | 'zaloha' (výpis + soubor) | 'ostre' (soubor + zápis).
    Vrací {'rezim', 'id': [...], 'kandidatu', 'zmeneno', 'zaloha', 'radky'}.
    """
    if rezim not in ("nanecisto", "zaloha", "ostre"):
        raise ValueError(rezim)
    radky = [dict(r._mapping) for r in (await session.execute(_KANDIDATI_SQL)).fetchall()]
    ids = [r["id"] for r in radky]
    vysledek = {"rezim": rezim, "id": ids, "kandidatu": len(ids), "zmeneno": 0,
                "zaloha": None,
                "radky": [{k: r[k] for k in ("id", "barcode", "source_id", "name", "carbs_per_100g")}
                          for r in radky]}
    if rezim == "nanecisto" or not ids:
        return vysledek

    vysledek["zaloha"] = _zapis_zalohu(zaloha_dir, {"skript": NAZEV, "public_foods": radky})
    if rezim == "zaloha":
        return vysledek

    res = await session.execute(
        text(
            "UPDATE public_foods SET last_fetched_at = NULL, updated_at = now() "
            "WHERE id = ANY(:ids) AND last_fetched_at IS NOT NULL"
        ),
        {"ids": ids},
    )
    await session.commit()
    vysledek["zmeneno"] = res.rowcount or 0
    return vysledek


def _vypis(v: dict) -> None:
    print(f"== {NAZEV} — režim: {v['rezim'].upper()} ==")
    print(f"slitých OFF řádků (source_id ≠ barcode, zatím neoznačených): {v['kandidatu']}")
    for r in v["radky"]:
        print(f"  id={r['id']:>6}  barcode={r['barcode']}  source_id={r['source_id']}  "
              f"carbs={r['carbs_per_100g']}  {r['name']!r}")
    if v["zaloha"]:
        print(f"záloha: {v['zaloha']}")
    if v["rezim"] == "ostre":
        print(f"označeno k novému stažení (last_fetched_at = NULL): {v['zmeneno']}")
    elif v["kandidatu"]:
        print("⚠️  Nic nezapsáno. Zápis: --ostre (udělá i zálohu).")


async def _run(rezim: str, zaloha_dir: str) -> None:
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        _vypis(await proved(session, rezim=rezim, zaloha_dir=zaloha_dir))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zaloha", action="store_true", help="uložit zálohu dotčených řádků (nic nemění)")
    ap.add_argument("--ostre", action="store_true", help="ZAPSAT (předtím uloží zálohu)")
    ap.add_argument("--zaloha-dir", default=VYCHOZI_ZALOHA_DIR, help="kam uložit JSON zálohu")
    a = ap.parse_args()
    rezim = "ostre" if a.ostre else ("zaloha" if a.zaloha else "nanecisto")
    asyncio.run(_run(rezim, a.zaloha_dir))


if __name__ == "__main__":
    main()
