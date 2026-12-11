"""Kontrola: sedí texty souhlasů v DB (``consent_versions``) s ``consent_texts.json``?

(V5-A / MIG02, ROZHODNUTÍ-FINAL sekce 5 — varianta B, 2026-09-26)

═══ O CO JDE ═══
Zdroj pravdy textů souhlasů je ``backend/consent_texts.json``. Do databáze se
nová verze dostane JEN ručním ``scripts/seed_consent_versions.py`` (migrace
seedovaly naposledy verzi 1, start backendu souhlasy neseeduje). Když se text
zvedne (23. 9. 2026: 4 → 5) a seed se nespustí, server dál považuje za
aktivní starou verzi ⇒ appka pošle novou ⇒ ``stale_or_unknown_version`` /
``text_hash_mismatch`` ⇒ člověk **nemůže potvrdit souhlas**. Deploy přitom
hlásil zelenou.
⭐ U12 / F3 (backend 1.41.0, 18. 10. 2026): start backendu tuhle kontrolu
pouští taky (``services/consent_seed_pri_startu.py``) a když CHYBÍ řádky
(``neseedovano``), naseeduje je sám; jiné rozdíly jen zaloguje (WARNING).
Tenhle skript sám dál ⛔ nic nezapisuje.

Tenhle skript to **jen změří**:
  * pro každý účel × jazyk z JSON spočítá verzi (``verze_ucelu``, stejně jako
    seed) a otisk (``_text_hash`` ze seed skriptu — ⛔ ne vlastní kopie),
  * porovná s řádky ``consent_versions``: chybí řádek, nesedí otisk, řádek není
    aktivní, nebo je v DB aktivní VYŠŠÍ verze (server by ji bral za platnou).

⛔ NIC NEZAPISUJE (rozhodnutí: „deploy i gb.ps1 zdravi nesoulad měří a
zčervenají; samy nic nezapisují"). Opravou je seed, a ten pouští člověk.

═══ NÁVRATOVÝ KÓD ═══
    0 = sedí · 1 = NESEDÍ (vypíše co) · 2 = NEVÍME (JSON nejde přečíst, DB
    nedostupná, nebylo co porovnat) — ⭐ „nevíme" ≠ „v pořádku".

═══ POUŽITÍ ═══
    docker compose --env-file ../.env exec -T glucobite python scripts/check_consent_versions.py
Volá ho ``scripts/deploy-backend.ps1`` (G7) a ``scripts/health-check.ps1``
(``gb.ps1 zdravi``). Výstup je ASCII (jde přes ssh do PowerShellu 5.1),
poslední řádek je JSON.
"""
from __future__ import annotations

import sys
from pathlib import Path

# V kontejneru běží z /app; lokálně / v testu z backend/.
sys.path.insert(0, "/app")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import asyncio  # noqa: E402
import json  # noqa: E402
from typing import Any, Iterable, Optional  # noqa: E402

KOD_SOULAD = 0
KOD_NESOULAD = 1
KOD_NEVIME = 2


def ocekavane_radky(data: Any) -> tuple[list[dict], list[str]]:
    """Co MÁ být v ``consent_versions`` podle JSON.

    Vrací (seznam ``{purpose, locale, version, text_hash}``, seznam
    ❔ nevíme-poznámek). Stejná pravidla jako ``seed_consent_versions.py``:
    účel bez textu se přeskočí (seed ho taky nezaloží; grant stejně zamkne
    ``stav_textu``), nečitelná verze = ❔ nevíme (seed ji taky neseeduje).
    """
    from models.consent_purpose import CONSENT_PURPOSES
    from scripts.seed_consent_versions import _text_hash
    from services.consent_katalog import verze_ucelu

    nevime: list[str] = []
    if not isinstance(data, dict) or not isinstance(data.get("locales"), dict):
        return [], ["consent_texts.json nema pole 'locales'"]
    vysledek: list[dict] = []
    for locale, purposes in data["locales"].items():
        if not isinstance(purposes, dict):
            nevime.append(f"{locale}: polozky nejsou objekt")
            continue
        for purpose in CONSENT_PURPOSES:
            entry = purposes.get(purpose)
            if not entry:
                continue
            if not isinstance(entry, dict) or "title" not in entry or "body" not in entry:
                nevime.append(f"{purpose}/{locale}: text nema title/body")
                continue
            version = verze_ucelu(purpose, locale, data)
            if version is None:
                nevime.append(f"{purpose}/{locale}: verze je necitelna")
                continue
            vysledek.append({
                "purpose": purpose,
                "locale": locale,
                "version": int(version),
                "text_hash": _text_hash(entry["title"], entry["body"]),
            })
    return vysledek, nevime


def porovnej(ocekavane: Iterable[dict], radky: Iterable[dict]) -> list[dict]:
    """Rozdíly mezi očekáváním (z JSON) a řádky DB. Prázdný seznam = sedí."""
    radky = list(radky)
    rozdily: list[dict] = []
    for o in ocekavane:
        stejne = [
            r for r in radky
            if r["purpose"] == o["purpose"] and r["locale"] == o["locale"]
        ]
        presny = next((r for r in stejne if int(r["version"]) == o["version"]), None)
        zaklad = {"purpose": o["purpose"], "locale": o["locale"], "version": o["version"]}
        if presny is None:
            rozdily.append({**zaklad, "duvod": "neseedovano"})
            continue
        if presny.get("text_hash") != o["text_hash"]:
            rozdily.append({**zaklad, "duvod": "otisk_nesedi",
                            "db": (presny.get("text_hash") or "")[:12],
                            "json": o["text_hash"][:12]})
            continue
        if not presny.get("is_active"):
            rozdily.append({**zaklad, "duvod": "neaktivni"})
            continue
        # Server bere za platnou NEJVYŠŠÍ aktivní verzi (consent_service
        # `_active_version`) ⇒ vyšší aktivní řádek v DB přebije JSON.
        vyssi = [int(r["version"]) for r in stejne
                 if r.get("is_active") and int(r["version"]) > o["version"]]
        if vyssi:
            rozdily.append({**zaklad, "duvod": "db_ma_vyssi_aktivni_verzi",
                            "db": max(vyssi)})
    return rozdily


async def nacti_radky(spojeni: Any) -> list[dict]:
    """Řádky ``consent_versions`` (AsyncSession i AsyncConnection). Jen SELECT."""
    from sqlalchemy import text

    res = await spojeni.execute(text(
        "SELECT purpose, version, locale, text_hash, is_active FROM consent_versions"
    ))
    return [dict(r._mapping) for r in res]


def vyhodnot(data: Any, radky: Optional[list[dict]]) -> dict:
    """Celý verdikt (bez I/O). ``radky=None`` = DB se nepodařilo přečíst."""
    ocek, nevime = ocekavane_radky(data)
    if radky is None:
        return {"status": "nevime", "zkontrolovano": 0, "rozdily": [],
                "nevime": nevime + ["consent_versions nejde precist"]}
    rozdily = porovnej(ocek, radky)
    if not ocek:
        nevime = nevime + ["v consent_texts.json neni zadny text k porovnani"]
    if rozdily:
        status = "nesoulad"
    elif nevime:
        status = "nevime"
    else:
        status = "ok"
    return {"status": status, "zkontrolovano": len(ocek), "rozdily": rozdily,
            "nevime": nevime}


def kod_pro(vysledek: dict) -> int:
    return {"ok": KOD_SOULAD, "nesoulad": KOD_NESOULAD}.get(vysledek["status"], KOD_NEVIME)


def vypis(vysledek: dict) -> None:
    st = vysledek["status"]
    if st == "ok":
        print(f"SOUHLASY OK - {vysledek['zkontrolovano']} textu v DB sedi s consent_texts.json")
    elif st == "nesoulad":
        print("SOUHLASY NESEDI - consent_versions v DB neodpovida consent_texts.json:")
        for r in vysledek["rozdily"]:
            print(f"  - {r['purpose']}/{r['locale']} v{r['version']}: {r['duvod']}")
        print("  Oprava (idempotentni):  python scripts/seed_consent_versions.py")
    else:
        print("SOUHLASY NEVIME - kontrolu nejde provest:")
    for n in vysledek["nevime"]:
        print(f"  ? {n}")
    print(json.dumps(vysledek, ensure_ascii=True))


async def main() -> int:
    from scripts.seed_consent_versions import _JSON

    try:
        data = json.loads(_JSON.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        v = {"status": "nevime", "zkontrolovano": 0, "rozdily": [],
             "nevime": [f"consent_texts.json nejde precist ({type(exc).__name__})"]}
        vypis(v)
        return KOD_NEVIME

    radky: Optional[list[dict]]
    try:
        from database import AsyncSessionLocal

        async with AsyncSessionLocal() as db:
            radky = await nacti_radky(db)
            await db.rollback()  # jen čtení — nic se necommituje
    except Exception as exc:  # noqa: BLE001 — cokoli ⇒ ❔ nevíme, ⛔ ne ✅
        print(f"  ? DB: {type(exc).__name__}")
        radky = None

    vysledek = vyhodnot(data, radky)
    vypis(vysledek)
    return kod_pro(vysledek)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
