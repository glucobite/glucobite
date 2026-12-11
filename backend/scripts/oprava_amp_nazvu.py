"""NEW15 / K4-3 (2026-09-25): opravit uložené texty s HTML entitami („&amp;").

═══ PROČ ═══
`utils.text.sanitize_text` do 25. 9. 2026 ukládal výstup `bleach.clean`, který
`&` escapuje na `&amp;`. Text se navíc sanitizoval dvakrát ⇒ v katalogu je
„Nüsse - Allmonds roasted &amp;amp; salted". Kód je opravený (do DB jde čistý
text, escapuje se až při výstupu do HTML). Tenhle skript opraví, co už v DB je.

═══ CO DĚLÁ ═══
Ve vyjmenovaných sloupcích najde hodnoty s HTML entitou (`&amp;`, `&lt;`,
`&#39;` …) a přepíše je na `sanitize_text(hodnota)` — tedy stejný čistý text,
jaký by dnes vznikl při uložení. U názvů přepočítá i `*_normalized`
(hledání). ⛔ Nic se nemaže. Řádek, kde by čištěním vznikl prázdný text nebo
kolize unikátního klíče (např. dvě kategorie „A &amp; B" a „A & B"), se
PŘESKOČÍ a vypíše — rozhodne majitel ručně.

═══ POUŽITÍ (spouští MAJITEL při nasazení; ⛔ agent nikdy) ═══
    python -m scripts.oprava_amp_nazvu               # nanečisto: jen vypíše
    python -m scripts.oprava_amp_nazvu --zaloha      # + uloží zálohu dotčených řádků (JSON), nic nemění
    python -m scripts.oprava_amp_nazvu --ostre       # záloha + zápis
Idempotentní: po `--ostre` už žádná hodnota entitu nemá.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from utils.text import normalize_text, sanitize_text

NAZEV = "oprava_amp_nazvu"
VYCHOZI_ZALOHA_DIR = "data/zalohy-skriptu"

# (tabulka, sloupec, sloupec s normalizovanou podobou | None, max. délka)
# Pevný seznam = jen sloupce, které se ukládají přes sanitize_text
# (grep `sanitize_text` v routers/ a services/). ⛔ Názvy tabulek/sloupců
# nikdy nepřicházejí zvenku ⇒ skládání SQL z nich je bezpečné.
SLOUPCE: list[tuple[str, str, str | None, int]] = [
    ("meals", "name", "name_normalized", 255),
    ("meals", "default_portion_unit", None, 50),
    ("meals", "notes", None, 1000),
    ("meals", "category_snapshot", None, 100),
    ("meal_aliases", "alias", "alias_normalized", 255),
    ("meal_categories", "name", "name_normalized", 100),
    ("meal_events", "meal_name_snapshot", None, 255),
    ("meal_events", "category_snapshot", None, 100),
    ("meal_events", "portion_unit", None, 50),
    ("meal_events", "note", None, 1000),
    ("user_rescue_items", "name", None, 80),
    ("user_rescue_items", "unit_label", None, 20),
    ("user_rescue_items", "note", None, 200),
    ("rescue_events", "unit_type", None, 20),
    ("rescue_events", "note", None, 200),
]

# HTML entita: pojmenovaná (&amp;), desítková (&#39;) nebo šestnáctková (&#x27;).
_ENTITA_RE = r"&(#[0-9]+|#[xX][0-9a-fA-F]+|[A-Za-z][A-Za-z0-9]*);"


def _zapis_zalohu(zaloha_dir, obsah: dict) -> str:
    d = Path(zaloha_dir or VYCHOZI_ZALOHA_DIR)
    d.mkdir(parents=True, exist_ok=True)
    razitko = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    cesta = d / f"zaloha_{NAZEV}_{razitko}.json"
    cesta.write_text(json.dumps(obsah, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return str(cesta)


async def _ma_updated_at(session, tabulka: str) -> bool:
    r = await session.execute(text(
        "SELECT 1 FROM information_schema.columns "
        "WHERE table_schema = current_schema() AND table_name = :t AND column_name = 'updated_at'"
    ), {"t": tabulka})
    return r.scalar() is not None


async def _najdi(session) -> list[dict]:
    """Seznam navržených změn [{tabulka, sloupec, id, stara, nova, norm_sloupec, nova_norm, preskocit}]."""
    zmeny: list[dict] = []
    for tabulka, sloupec, norm, max_len in SLOUPCE:
        rows = (await session.execute(text(
            f"SELECT id, {sloupec} AS hodnota FROM {tabulka} "
            f"WHERE {sloupec} ~ :re ORDER BY id"
        ), {"re": _ENTITA_RE})).fetchall()
        for r in rows:
            nova = sanitize_text(r.hodnota)[:max_len]
            if nova == r.hodnota:
                continue
            zmeny.append({
                "tabulka": tabulka, "sloupec": sloupec, "id": r.id,
                "stara": r.hodnota, "nova": nova,
                "norm_sloupec": norm,
                "nova_norm": normalize_text(nova) if norm else None,
                # Prázdný výsledek (text byl jen zakódovaný tag) ⇒ nerozhoduj za majitele.
                "preskocit": "prázdný výsledek" if not nova.strip() else None,
            })
    return zmeny


async def proved(session, *, rezim: str = "nanecisto", zaloha_dir=None) -> dict:
    """Jádro skriptu. rezim: 'nanecisto' | 'zaloha' | 'ostre'.

    Vrací {'rezim', 'kandidatu', 'zmeneno', 'preskoceno', 'zaloha', 'zmeny'}.
    """
    if rezim not in ("nanecisto", "zaloha", "ostre"):
        raise ValueError(rezim)
    zmeny = await _najdi(session)
    v = {"rezim": rezim, "kandidatu": len(zmeny), "zmeneno": 0,
         "preskoceno": [z for z in zmeny if z["preskocit"]], "zaloha": None, "zmeny": zmeny}
    if rezim == "nanecisto" or not zmeny:
        return v

    # Záloha = celé dotčené řádky (ne jen jeden sloupec).
    zaloha: dict[str, list] = {}
    for tabulka in sorted({z["tabulka"] for z in zmeny}):
        ids = sorted({z["id"] for z in zmeny if z["tabulka"] == tabulka})
        rows = (await session.execute(
            text(f"SELECT * FROM {tabulka} WHERE id = ANY(:ids) ORDER BY id"), {"ids": ids}
        )).fetchall()
        zaloha[tabulka] = [dict(r._mapping) for r in rows]
    v["zaloha"] = _zapis_zalohu(zaloha_dir, {"skript": NAZEV, **zaloha})
    if rezim == "zaloha":
        return v

    ma_upd = {t: await _ma_updated_at(session, t) for t in {z["tabulka"] for z in zmeny}}
    for z in zmeny:
        if z["preskocit"]:
            continue
        sety = [f"{z['sloupec']} = :nova"]
        params = {"nova": z["nova"], "id": z["id"], "stara": z["stara"]}
        if z["norm_sloupec"]:
            sety.append(f"{z['norm_sloupec']} = :nova_norm")
            params["nova_norm"] = z["nova_norm"]
        if ma_upd[z["tabulka"]]:
            sety.append("updated_at = now()")
        # SAVEPOINT na řádek: kolize unikátního klíče nesmí shodit zbytek.
        try:
            async with session.begin_nested():
                res = await session.execute(text(
                    f"UPDATE {z['tabulka']} SET {', '.join(sety)} "
                    f"WHERE id = :id AND {z['sloupec']} = :stara"
                ), params)
            v["zmeneno"] += res.rowcount or 0
        except IntegrityError as e:
            z["preskocit"] = f"kolize: {e.orig.__class__.__name__}"
            v["preskoceno"].append(z)
    await session.commit()
    return v


def _vypis(v: dict) -> None:
    print(f"== {NAZEV} — režim: {v['rezim'].upper()} ==")
    print(f"hodnot s HTML entitou k opravě: {v['kandidatu']}")
    for z in v["zmeny"]:
        pozn = f"   ⚠️ PŘESKOČENO ({z['preskocit']})" if z["preskocit"] else ""
        print(f"  {z['tabulka']}.{z['sloupec']} id={z['id']}: {z['stara']!r} → {z['nova']!r}{pozn}")
    if v["zaloha"]:
        print(f"záloha: {v['zaloha']}")
    if v["rezim"] == "ostre":
        print(f"opraveno: {v['zmeneno']}, přeskočeno: {len(v['preskoceno'])}")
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
