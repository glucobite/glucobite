"""NEW14 / K4-3, K5-4 (2026-09-25): sloučit duplicitní položku katalogu jídel
„Tvaroh + semínka - bez přídavku" **id 34 → id 11** (ponechá se 11).

═══ PROČ ═══
Katalog má dvě položky stejného jídla (id 11 a 34). Historie (jídla, protokoly,
návrhy dávek) je rozdělená mezi ně ⇒ „Z historie" vidí u každé jen část
podání. Majitel rozhodl sloučit do 11.

═══ CO DĚLÁ ═══
1. Ověří pojistky: obě položky existují, patří STEJNÉMU uživateli, cílová (11)
   je aktivní a obě mají stejný název (po normalizaci; jinak jen s `--vynutit`).
2. Najde **všechny cizí klíče na `meals.id`** přímo v katalogu PostgreSQL
   (`pg_constraint`) — dnes `meal_events`, `meal_protocols`,
   `bolus_suggestions`, `meal_aliases`; kdyby přibyl další, přesune se taky.
3. Přesune všechny odkazy z 34 na 11 (`UPDATE … SET meal_id = 11`, u tabulek
   s `updated_at` i `updated_at = now()` ⇒ mobil si změnu stáhne).
   Aliasy: alias, který už 11 má (stejné `alias_normalized`), se nepřesouvá
   ⛔ ani nemaže (V2b-OPRAVY, revize V2b bod 11 / O-B-2: nic natvrdo) — jen se
   přeskočí, vypíše a zůstane u neaktivní 34 (tabulka nemá příznak, kterým by
   šel deaktivovat; hledání jídla bere jen aktivní položky). Ostatní se přesunou.
4. Položku 34 ⛔ NEMAŽE: `is_active = false`, `is_favorite = false` a do
   poznámky značka „Sloučeno do položky #11 …". Řádek i jeho `key` zůstávají.

═══ POUŽITÍ (spouští MAJITEL při nasazení; ⛔ agent nikdy) ═══
    python -m scripts.sloucit_tvaroh_34_do_11                # nanečisto: výpis odkazů
    python -m scripts.sloucit_tvaroh_34_do_11 --zaloha       # + JSON záloha obou položek a všech odkazů
    python -m scripts.sloucit_tvaroh_34_do_11 --ostre        # záloha + sloučení
    (volitelně --z 34 --do 11; --vynutit jen když se názvy liší)
Idempotentní: druhý běh najde 0 odkazů a 34 už neaktivní ⇒ nic nezmění.
Po ostrém běhu vypíše počty PŘED/PO (porovnat).
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text

from utils.text import normalize_text

NAZEV = "sloucit_tvaroh_34_do_11"
VYCHOZI_ZALOHA_DIR = "data/zalohy-skriptu"
VYCHOZI_Z, VYCHOZI_DO = 34, 11
ZNACKA = "Sloučeno do položky #{do_id}"

_FK_SQL = text(
    """
    SELECT cl.relname AS tabulka, att.attname AS sloupec
    FROM pg_constraint con
    JOIN pg_class cl ON cl.oid = con.conrelid
    JOIN pg_attribute att ON att.attrelid = con.conrelid AND att.attnum = ANY (con.conkey)
    WHERE con.contype = 'f' AND con.confrelid = 'meals'::regclass
    ORDER BY cl.relname, att.attname
    """
)


def _zapis_zalohu(zaloha_dir, obsah: dict) -> str:
    d = Path(zaloha_dir or VYCHOZI_ZALOHA_DIR)
    d.mkdir(parents=True, exist_ok=True)
    razitko = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    cesta = d / f"zaloha_{NAZEV}_{razitko}.json"
    cesta.write_text(json.dumps(obsah, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return str(cesta)


async def _odkazy(session) -> list[tuple[str, str]]:
    return [(r.tabulka, r.sloupec) for r in (await session.execute(_FK_SQL)).fetchall()]


async def _pocty(session, fks, meal_id: int) -> dict[str, int]:
    out = {}
    for t, c in fks:
        out[f"{t}.{c}"] = (await session.execute(
            text(f"SELECT count(*) FROM {t} WHERE {c} = :m"), {"m": meal_id}
        )).scalar_one()
    return out


async def _ma_updated_at(session, tabulka: str) -> bool:
    r = await session.execute(text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = :t AND column_name = 'updated_at'"
    ), {"t": tabulka})
    return r.scalar() is not None


async def proved(session, *, rezim: str = "nanecisto", z_id: int = VYCHOZI_Z,
                 do_id: int = VYCHOZI_DO, zaloha_dir=None, vynutit: bool = False) -> dict:
    """Jádro skriptu. rezim: 'nanecisto' | 'zaloha' | 'ostre'.

    Pojistka nesplněna ⇒ `SystemExit` (nic se nezapíše).
    Vrací {'rezim', 'odkazy' (počty PŘED na z_id), 'po_z', 'po_do', 'zmeneno',
    'zaloha', 'aliasy_duplicitni', 'z_aktivni'}.
    """
    if rezim not in ("nanecisto", "zaloha", "ostre"):
        raise ValueError(rezim)
    if z_id == do_id:
        raise SystemExit("⛔ z a do jsou stejné id")

    meals = {r.id: dict(r._mapping) for r in (await session.execute(
        text("SELECT * FROM meals WHERE id = ANY(:ids)"), {"ids": [z_id, do_id]}
    )).fetchall()}
    if z_id not in meals or do_id not in meals:
        raise SystemExit(f"⛔ položka {z_id} nebo {do_id} neexistuje — nic nedělám")
    z, do = meals[z_id], meals[do_id]
    if z["user_id"] != do["user_id"]:
        raise SystemExit("⛔ položky patří různým uživatelům — nic nedělám")
    if not do["is_active"]:
        raise SystemExit(f"⛔ cílová položka {do_id} není aktivní — nic nedělám")
    if normalize_text(z["name"]) != normalize_text(do["name"]) and not vynutit:
        raise SystemExit(
            f"⛔ názvy se liší ({z['name']!r} × {do['name']!r}) — zkontroluj id; "
            "sloučit i tak jen s --vynutit"
        )

    fks = await _odkazy(session)
    pred = await _pocty(session, fks, z_id)
    pred_do = await _pocty(session, fks, do_id)

    # Aliasy, které cíl už má (stejný normalizovaný text).
    dup_alias_ids: list[int] = []
    if ("meal_aliases", "meal_id") in fks:
        dup_alias_ids = list((await session.execute(text(
            "SELECT a.id FROM meal_aliases a WHERE a.meal_id = :z AND EXISTS ("
            "  SELECT 1 FROM meal_aliases b WHERE b.meal_id = :d "
            "  AND b.alias_normalized = a.alias_normalized) ORDER BY a.id"
        ), {"z": z_id, "d": do_id})).scalars().all())

    znacka = ZNACKA.format(do_id=do_id)
    ceka_deaktivace = bool(z["is_active"]) or znacka not in (z["notes"] or "")
    v = {"rezim": rezim, "z_id": z_id, "do_id": do_id, "odkazy": pred, "pred_do": pred_do,
         "po_z": None, "po_do": None, "zmeneno": 0, "zaloha": None,
         "aliasy_duplicitni": dup_alias_ids, "z_aktivni": bool(z["is_active"]),
         "z_oblibena": bool(z["is_favorite"]), "do_oblibena": bool(do["is_favorite"])}

    # V2b-OPRAVY: duplicitní aliasy zůstávají u z ⇒ do „co přesunout" se nepočítají.
    k_presunu = sum(pred.values()) - len(dup_alias_ids)
    neni_co_delat = k_presunu <= 0 and not ceka_deaktivace
    if rezim == "nanecisto" or neni_co_delat:
        return v

    zaloha: dict = {"skript": NAZEV, "z_id": z_id, "do_id": do_id,
                    "meals": [z, do]}
    for t, c in fks:
        zaloha[f"{t}.{c}"] = [dict(r._mapping) for r in (await session.execute(
            text(f"SELECT * FROM {t} WHERE {c} = :m ORDER BY 1"), {"m": z_id}
        )).fetchall()]
    v["zaloha"] = _zapis_zalohu(zaloha_dir, zaloha)
    if rezim == "zaloha":
        return v

    zmeneno = 0
    for t, c in fks:
        upd = ", updated_at = now()" if await _ma_updated_at(session, t) else ""
        if (t, c) == ("meal_aliases", "meal_id") and dup_alias_ids:
            # V2b-OPRAVY: ⛔ nemazat — duplicitní aliasy jen přeskočit (zůstanou u z).
            res = await session.execute(
                text(f"UPDATE {t} SET {c} = :d{upd} WHERE {c} = :z "
                     "AND NOT (id = ANY(:dup))"),
                {"d": do_id, "z": z_id, "dup": dup_alias_ids})
        else:
            res = await session.execute(
                text(f"UPDATE {t} SET {c} = :d{upd} WHERE {c} = :z"), {"d": do_id, "z": z_id})
        zmeneno += res.rowcount or 0
    if ceka_deaktivace:
        razitko = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        pozn = (z["notes"] or "")
        if znacka not in pozn:
            pozn = (f"{znacka} ({razitko}, K4-3). " + pozn)[:1000]
        await session.execute(text(
            "UPDATE meals SET is_active = false, is_favorite = false, notes = :n, "
            "updated_at = now() WHERE id = :z"
        ), {"n": pozn, "z": z_id})
        zmeneno += 1
    await session.commit()

    v["zmeneno"] = zmeneno
    v["po_z"] = await _pocty(session, fks, z_id)
    v["po_do"] = await _pocty(session, fks, do_id)
    return v


def _vypis(v: dict) -> None:
    print(f"== {NAZEV} — režim: {v['rezim'].upper()} — {v['z_id']} → {v['do_id']} ==")
    print(f"položka {v['z_id']}: aktivní={v['z_aktivni']}, oblíbená={v['z_oblibena']}; "
          f"položka {v['do_id']}: oblíbená={v['do_oblibena']}")
    print("odkazy PŘED:        na z | na do")
    for k, n in v["odkazy"].items():
        print(f"  {k:<32} {n:>4} | {v['pred_do'].get(k, 0):>4}")
    if v["aliasy_duplicitni"]:
        print(f"duplicitní aliasy (cíl je už má) — PŘESKOČENY, ⛔ nemažou se, "
              f"zůstávají u neaktivní {v['z_id']}: {v['aliasy_duplicitni']}")
    if v["zaloha"]:
        print(f"záloha: {v['zaloha']}")
    if v["po_z"] is not None:
        print("odkazy PO:          na z | na do")
        for k, n in v["po_z"].items():
            print(f"  {k:<32} {n:>4} | {v['po_do'].get(k, 0):>4}")
        print(f"změněno řádků: {v['zmeneno']}")
    elif v["rezim"] != "ostre":
        print("⚠️  Nic nezapsáno. Zápis: --ostre (udělá i zálohu).")
    else:
        print("Není co dělat (už sloučeno).")


async def _run(rezim: str, z_id: int, do_id: int, zaloha_dir: str, vynutit: bool) -> None:
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        _vypis(await proved(session, rezim=rezim, z_id=z_id, do_id=do_id,
                            zaloha_dir=zaloha_dir, vynutit=vynutit))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--z", type=int, default=VYCHOZI_Z, help="id položky, která se zruší (výchozí 34)")
    ap.add_argument("--do", dest="do_id", type=int, default=VYCHOZI_DO, help="id položky, která zůstane (výchozí 11)")
    ap.add_argument("--zaloha", action="store_true", help="uložit zálohu (nic nemění)")
    ap.add_argument("--ostre", action="store_true", help="ZAPSAT (předtím uloží zálohu)")
    ap.add_argument("--vynutit", action="store_true", help="sloučit i při různých názvech")
    ap.add_argument("--zaloha-dir", default=VYCHOZI_ZALOHA_DIR, help="kam uložit JSON zálohu")
    a = ap.parse_args()
    rezim = "ostre" if a.ostre else ("zaloha" if a.zaloha else "nanecisto")
    asyncio.run(_run(rezim, a.z, a.do_id, a.zaloha_dir, a.vynutit))


if __name__ == "__main__":
    main()
