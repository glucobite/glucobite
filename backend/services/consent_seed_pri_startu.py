"""⭐ U12 / F3 (18. 10. 2026): texty souhlasů v DB při startu backendu.

🔴 Nález zkušebny U11 (F3): čistá instalace (GlucoBite Open, zkušebna)
má po migracích v ``consent_versions`` jen verzi 1, ``consent_texts.json``
je ale na vyšší verzi ⇒ ``POST /consents`` = 409 ``stale_or_unknown_version``,
dokud někdo ručně nepustí ``scripts/seed_consent_versions.py``.

⭐ Rozhodnutí (koordinátor U12, F3): při startu se nesoulad ZMĚŘÍ stejnou
logikou jako ``scripts/check_consent_versions.py`` a když chybí řádky,
pustí se idempotentní seed (``scripts/seed_consent_versions.upsert_texty``).
⛔ Žádná druhá kopie pravidel — obojí se importuje.

KDY SE SEEDUJE
  * stav ``ok`` ⇒ ⛔ nic (produkce: no-op, jen 1 SELECT);
  * stav ``nesoulad`` a VŠECHNY rozdíly jsou ``neseedovano`` (chybí řádek
    verze z JSON — čistá instalace, nebo zapomenutý seed po zvednutí verze)
    ⇒ seed + nová kontrola + WARNING;
  * jiný rozdíl (``otisk_nesedi`` = změněný text BEZ nové verze, ``neaktivni``,
    ``db_ma_vyssi_aktivni_verzi``) ⇒ ⛔ automaticky NEPŘEPISOVAT, jen WARNING
    — tohle rozhoduje člověk (dosavadní pravidlo „nesoulad se měří, seed
    pouští člověk" pro už existující řádky platí dál);
  * ❔ ``nevime`` (JSON nejde přečíst, nic k porovnání) ⇒ WARNING.

⛔ FAIL-SAFE: jakákoli chyba nebo překročený čas ⇒ WARNING a start jede
dál. Alarmy (telefon) ani CGM smyčky na tom nezávisí; souhlas bez řádku se
stejně jen odmítne (409), nic se nepovolí.
"""
from __future__ import annotations

import asyncio
import json
from typing import Any, Callable, Optional

from utils.logging import get_logger

logger = get_logger(__name__)

#: Strop celé kontroly + seedu při startu (s). ⛔ Start se nesmí zaseknout.
LIMIT_S = 15.0

STAV_OK = "ok"
STAV_NASEEDOVANO = "naseedovano"
STAV_NESOULAD = "nesoulad"
STAV_NEVIME = "nevime"
STAV_CHYBA = "chyba"


def _nacti_json() -> Any:
    from scripts.seed_consent_versions import _JSON

    return json.loads(_JSON.read_text(encoding="utf-8"))


def _popis(rozdily: list[dict]) -> str:
    # ⚠️ Hodnoty v logu MUSÍ být str (redact_log_context zahazuje list/dict).
    return ", ".join(
        f"{r['purpose']}/{r['locale']} v{r['version']}:{r['duvod']}" for r in rozdily
    )


async def _proved(session_factory: Callable[[], Any], data: Any) -> str:
    from scripts.check_consent_versions import nacti_radky, vyhodnot
    from scripts.seed_consent_versions import upsert_texty

    async with session_factory() as db:
        radky = await nacti_radky(db)
        pred = vyhodnot(data, radky)
        if pred["status"] == STAV_OK:
            await db.rollback()  # jen čtení
            logger.info("consent.seed_pri_startu.ok",
                        zkontrolovano=str(pred["zkontrolovano"]))
            return STAV_OK
        if pred["status"] != "nesoulad":
            await db.rollback()
            logger.warning("consent.seed_pri_startu.nevime",
                           nevime="; ".join(pred["nevime"]))
            return STAV_NEVIME
        jen_chybi = all(r["duvod"] == "neseedovano" for r in pred["rozdily"])
        if not jen_chybi:
            await db.rollback()
            logger.warning(
                "consent.seed_pri_startu.nesoulad_rucne",
                rozdily=_popis(pred["rozdily"]),
                oprava="python scripts/seed_consent_versions.py (rozhoduje clovek)",
            )
            return STAV_NESOULAD
        upserts, _verze = await upsert_texty(db, data)
        await db.commit()
        po = vyhodnot(data, await nacti_radky(db))
        await db.rollback()
    logger.warning(
        "consent.seed_pri_startu.naseedovano",
        upserts=str(upserts),
        chybelo=_popis(pred["rozdily"]),
        stav_po=po["status"],
    )
    return STAV_NASEEDOVANO if po["status"] == STAV_OK else STAV_NESOULAD


async def zajisti_texty_souhlasu(
    session_factory: Optional[Callable[[], Any]] = None,
    *,
    limit_s: float = LIMIT_S,
    data: Any = None,
) -> str:
    """Změř soulad ``consent_versions`` × ``consent_texts.json``; chybí-li
    řádky, naseeduj je. Vrací stav (``ok`` / ``naseedovano`` / ``nesoulad`` /
    ``nevime`` / ``chyba``). ⛔ Nikdy nevyhazuje."""
    try:
        if session_factory is None:
            from database import AsyncSessionLocal

            session_factory = AsyncSessionLocal
        if data is None:
            data = _nacti_json()
        return await asyncio.wait_for(_proved(session_factory, data), timeout=limit_s)
    except Exception as exc:  # noqa: BLE001 — ⛔ start nesmí spadnout
        logger.warning("consent.seed_pri_startu.chyba", error=type(exc).__name__)
        return STAV_CHYBA
