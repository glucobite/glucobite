"""O111 → C (V4-20, 2026-09-26): opravit stará „skóre spánku" Oury, ve kterých je připravenost.

═══ PROČ ═══
Do 26. 9. 2026 ukládal `oura_sync_service` do `oura_daily_sleep.score` skóre
PŘIPRAVENOSTI (`sleep.readiness.score`) místo skóre spánku. Nové noci už jsou
správně (z `/daily_sleep`, V4-H INT02), staré dny zůstaly. Modelová situace:
20. 9. spánek **58**, připravenost **83** ⇒ v historii i reportu „spánek 83".
🗣️ Majitel 26. 9.: O111 → **C** = přepsat, ale ⭐ NEJDŘÍV zálohovat staré číslo.

═══ CO DĚLÁ ═══
1. Najde řádky, kde je v `score` ještě připravenost — stejné pravidlo jako
   sync (`oura_sync_service._is_legacy_readiness_score`: `score` ==
   `raw_json.readiness.score` a záloha `score_legacy_readiness` je prázdná).
2. Pro každého uživatele stáhne z Oury `/daily_sleep` za rozsah těch dnů
   (jeho token, stránkování jako sync).
3. U každého řádku:
     * `prepsat`  — Oura má skóre spánku jiné ⇒ záloha = staré, score = nové,
     * `shoda`    — skóre spánku je stejné ⇒ číslo se nemění, jen záloha =
                    staré (řádek je „zpracovaný" a sync ho pak smí aktualizovat),
     * `nezname`  — Oura pro ten den skóre spánku nemá ⇒ score = NULL
                    (= neznámo, DK11), záloha = staré. ⛔ Nikdy potichu: je
                    ve výpisu výslovně.
   ⛔ Když Oura u uživatele selže (chybí token, HTTP chyba, i jen částečně),
   NIC se u něj nemění ani na NULL — je ve výpisu „nelze ověřit" a skript
   jde pustit znovu.
⛔ Nic se nemaže. Záloha starého čísla je (a) ve sloupci
`score_legacy_readiness` (migrace 0093) a (b) v JSON souboru (`--zaloha` /
`--ostre`). Návrat: `UPDATE oura_daily_sleep SET score = score_legacy_readiness,
score_legacy_readiness = NULL WHERE score_legacy_readiness IS NOT NULL;`

═══ POUŽITÍ (spouští MAJITEL při B2, po migraci 0093; ⛔ agent nikdy) ═══
    python -m scripts.oprava_oura_skore_spanku               # nanečisto: jen vypíše
    python -m scripts.oprava_oura_skore_spanku --zaloha      # + JSON záloha dotčených řádků, nic nemění
    python -m scripts.oprava_oura_skore_spanku --ostre       # JSON záloha + zápis (záloha do sloupce, pak přepis)
Idempotentní: po `--ostre` už žádný řádek podmínku nesplní (záloha vyplněná).
⚠️ I nanečisto se ptá Oury (bez toho nejde říct, co by se změnilo); když má
uživatel prošlý přístupový token, jeho obnova se zapíše stejně jako při
běžném syncu (jen token, ⛔ žádná zdravotní data).
"""
from __future__ import annotations

import argparse
import asyncio
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Awaitable, Callable, Optional

from sqlalchemy import select, text

from models.oura_daily_sleep import OuraDailySleep

NAZEV = "oprava_oura_skore_spanku"
VYCHOZI_ZALOHA_DIR = "data/zalohy-skriptu"

#: (session, user_id, od, do) → ({den: skóre spánku}, chyba | None)
Fetch = Callable[[object, int, date, date], Awaitable[tuple[dict, Optional[str]]]]


def _zapis_zalohu(zaloha_dir, obsah: dict) -> str:
    d = Path(zaloha_dir or VYCHOZI_ZALOHA_DIR)
    d.mkdir(parents=True, exist_ok=True)
    razitko = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    cesta = d / f"zaloha_{NAZEV}_{razitko}.json"
    cesta.write_text(json.dumps(obsah, ensure_ascii=False, indent=1, default=str),
                     encoding="utf-8")
    return str(cesta)


async def _fetch_oura_daily_sleep(session, user_id: int, od: date, do: date):
    """Skóre spánku z Oury `/daily_sleep` (stejné stránkování jako sync)."""
    import httpx

    from services.oura_auth_service import get_valid_token
    from services.oura_sync_service import _fetch_all_pages, _safe_int

    token = await get_valid_token(session, user_id)
    if not token:
        return {}, "no_token"
    headers = {"Authorization": f"Bearer {token}"}
    # Konec rozsahu +1 den: jistota, že poslední den v okně je (navíc se zahodí).
    params = {"start_date": od.isoformat(), "end_date": (do + timedelta(days=1)).isoformat()}
    async with httpx.AsyncClient(timeout=30.0) as client:
        data, err = await _fetch_all_pages(client, "daily_sleep", headers, params)
    out: dict = {}
    for item in data:
        day_str = item.get("day")
        score = _safe_int(item.get("score"))
        if not day_str or score is None or not 0 <= score <= 100:
            continue
        try:
            out[date.fromisoformat(day_str)] = score
        except ValueError:
            continue
    return out, err


async def _kandidati(session) -> list:
    from services.oura_sync_service import _is_legacy_readiness_score

    rows = (await session.execute(
        select(OuraDailySleep)
        .where(OuraDailySleep.score.is_not(None),
               OuraDailySleep.score_legacy_readiness.is_(None))
        .order_by(OuraDailySleep.user_id, OuraDailySleep.date)
        # Druhý běh ve stejné session nesmí číst zastaralé objekty z paměti.
        .execution_options(populate_existing=True)
    )).scalars().all()
    return [r for r in rows if _is_legacy_readiness_score(r)]


async def proved(session, *, rezim: str = "nanecisto", zaloha_dir=None,
                 fetch: Optional[Fetch] = None) -> dict:
    """Jádro skriptu. rezim: 'nanecisto' | 'zaloha' | 'ostre'.

    Vrací {'rezim', 'kandidatu', 'zmeneno', 'zmeny', 'nelze_overit', 'zaloha'};
    položka `zmeny`: {user_id, id, date, stara, nova, stav}.
    """
    if rezim not in ("nanecisto", "zaloha", "ostre"):
        raise ValueError(rezim)
    fetch = fetch or _fetch_oura_daily_sleep
    rows = await _kandidati(session)
    v: dict = {"rezim": rezim, "kandidatu": len(rows), "zmeneno": 0,
               "zmeny": [], "nelze_overit": [], "zaloha": None}
    if not rows:
        return v

    by_user: dict[int, list] = {}
    for r in rows:
        by_user.setdefault(r.user_id, []).append(r)

    for uid, urows in by_user.items():
        od, do = min(r.date for r in urows), max(r.date for r in urows)
        try:
            skore, err = await fetch(session, uid, od, do)
        except Exception as e:  # síť / token — nic se nemění, jen se to řekne
            skore, err = {}, type(e).__name__
        if err:
            v["nelze_overit"].append({"user_id": uid, "dnu": len(urows), "chyba": err})
            continue
        for r in urows:
            nova = skore.get(r.date)
            stav = "nezname" if nova is None else ("shoda" if nova == r.score else "prepsat")
            v["zmeny"].append({"user_id": uid, "id": r.id, "date": r.date,
                               "stara": r.score, "nova": nova, "stav": stav})

    if rezim == "nanecisto" or not v["zmeny"]:
        return v

    ids = [z["id"] for z in v["zmeny"]]
    zal = (await session.execute(text(
        "SELECT id, user_id, date, score, raw_json->'readiness'->>'score' AS readiness_score "
        "FROM oura_daily_sleep WHERE id = ANY(:ids) ORDER BY id"), {"ids": ids})).fetchall()
    v["zaloha"] = _zapis_zalohu(zaloha_dir, {
        "skript": NAZEV,
        "oura_daily_sleep": [
            {"id": r.id, "user_id": r.user_id, "date": r.date.isoformat(),
             "score": r.score, "readiness_score": r.readiness_score} for r in zal],
    })
    if rezim == "zaloha":
        return v

    for z in v["zmeny"]:
        # ⭐ Záloha a přepis v JEDNOM příkazu; podmínka hlídá, že řádek mezitím
        # nikdo nezměnil a že ještě nebyl zpracován (idempotence).
        res = await session.execute(text(
            "UPDATE oura_daily_sleep "
            "SET score_legacy_readiness = score, score = :nova "
            "WHERE id = :id AND score = :stara AND score_legacy_readiness IS NULL"
        ), {"id": z["id"], "nova": z["nova"], "stara": z["stara"]})
        v["zmeneno"] += res.rowcount or 0
    await session.commit()
    return v


_POPIS = {
    "prepsat": "přepsat",
    "shoda": "stejné — jen označit zálohou",
    "nezname": "⚠️ Oura skóre spánku nemá ⇒ NEZNÁMO (NULL)",
}


def _vypis(v: dict) -> None:
    print(f"== {NAZEV} — režim: {v['rezim'].upper()} ==")
    print(f"řádků se starou připraveností místo skóre spánku: {v['kandidatu']}")
    for z in v["zmeny"]:
        nova = "NULL" if z["nova"] is None else z["nova"]
        print(f"  uživatel {z['user_id']} {z['date']}: spánek {z['stara']} → {nova}"
              f"   ({_POPIS[z['stav']]})")
    for n in v["nelze_overit"]:
        print(f"  ⛔ uživatel {n['user_id']}: {n['dnu']} dnů NELZE OVĚŘIT ({n['chyba']})"
              " — nic se nemění, pusť skript znovu")
    souhrn: dict = {}
    for z in v["zmeny"]:
        souhrn[z["stav"]] = souhrn.get(z["stav"], 0) + 1
    print("souhrn: " + ", ".join(f"{_POPIS[k]}: {n}" for k, n in sorted(souhrn.items()))
          if souhrn else "souhrn: nic k opravě")
    if v["zaloha"]:
        print(f"záloha: {v['zaloha']}")
    if v["rezim"] == "ostre":
        print(f"zapsáno řádků: {v['zmeneno']}")
    elif v["zmeny"]:
        print("⚠️  Nic nezapsáno. Zápis: --ostre (udělá i zálohu).")


async def _run(rezim: str, zaloha_dir: str) -> None:
    from database import AsyncSessionLocal

    async with AsyncSessionLocal() as session:
        _vypis(await proved(session, rezim=rezim, zaloha_dir=zaloha_dir))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--zaloha", action="store_true", help="uložit JSON zálohu dotčených řádků (nic nemění)")
    ap.add_argument("--ostre", action="store_true", help="ZAPSAT (předtím uloží zálohu)")
    ap.add_argument("--zaloha-dir", default=VYCHOZI_ZALOHA_DIR, help="kam uložit JSON zálohu")
    a = ap.parse_args()
    rezim = "ostre" if a.ostre else ("zaloha" if a.zaloha else "nanecisto")
    asyncio.run(_run(rezim, a.zaloha_dir))


if __name__ == "__main__":
    main()
