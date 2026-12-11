"""Seed / upsert consent_versions z `backend/data/consent_texts.json` (D-01, K0).

Zdroj pravdy textů souhlasů = ten JSON (snadno vyměnitelný, NE hardcoded). Tenhle
skript z něj spočítá sha256 otisk každého textu a upsertne řádek consent_versions
(purpose × version × locale). **Idempotentní** — spouštět po každé úpravě JSON:

    docker exec -it glucobite python scripts/seed_consent_versions.py
    (nebo lokálně: python scripts/seed_consent_versions.py)

⚖️ Texty jsou V PROVOZU od 23. 9. 2026 rozhodnutím majitele (⛔ ne DRAFT).
Právní revize proběhne později jako revize CELÉ aplikace — ⛔ není podmínkou
nasazení. Otázky pro tu revizi leží v JSON pod
`_meta.k_overeni_pravnikem_2026_09_23` (podklad, ⛔ ne blokace).
Skript NIC nemaže — nová revize = zvyš `version` v JSON, staré řádky zůstanou
jako historie (audit „na co kdo kývl").
"""
import sys

# Když skript běží z /tmp v containeru, ať najde balíčky aplikace (/app).
sys.path.insert(0, "/app")

import asyncio
import hashlib
import importlib
import json
import pkgutil
from pathlib import Path

# POZOR: backend/ root, NE backend/data/ — /app/data je v containeru překryté
# volume mountem model registry (../data:/app/data), takže tam by soubor nebyl vidět.
_JSON = Path(__file__).resolve().parents[1] / "consent_texts.json"


def _register_all_models() -> None:
    """Registrace všech modelů (gotcha standalone skriptů se session.commit)."""
    import models
    for _, name, _ in pkgutil.iter_modules(models.__path__):
        importlib.import_module(f"models.{name}")


def _text_hash(title: str, body: str) -> str:
    """Otisk celého zobrazeného textu (title + body). BEZ pepperu — text je
    veřejný, hash slouží k auditu „na jakou verzi textu uživatel kývl", ne jako
    tajemství. Musí sedět s tím, jak text skládá klient (title + prázdný řádek + body)."""
    combined = f"{title}\n\n{body}".strip()
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()


async def upsert_texty(db, data: dict) -> tuple[int, dict[str, int]]:
    """Upsert ``consent_versions`` z načteného JSON v DANÉ session (⛔ bez commitu).

    ⭐ U12 / F3 (18. 10. 2026): vytaženo z ``main()`` beze změny logiky, aby
    stejný kód mohl pustit i start backendu (``services.consent_seed_pri_startu``)
    — ⛔ žádná druhá kopie pravidel seedu. Vrací (počet upsertů, verze per účel).
    Commit dělá volající.
    """
    from sqlalchemy import select
    from models.consent_version import ConsentVersion
    from models.consent_purpose import CONSENT_PURPOSES

    # ⚖️ 18. 9. 2026 — VERZE PER ÚČEL (rozhodnutí majitele, otázka 4).
    # ⭐ `verze_ucelu` vrátí vlastní verzi účelu, a když ji nemá, zdědí
    # globální ⇒ soubor BEZ verzí u položek se seeduje ⭐ přesně jako dosud.
    from services.consent_katalog import verze_ucelu

    locales = data["locales"]
    upserts = 0
    verze_pouzite: dict[str, int] = {}
    for locale, purposes in locales.items():
        for purpose in CONSENT_PURPOSES:
            entry = purposes.get(purpose)
            if not entry:
                print(f"⚠️  chybí text pro {purpose}/{locale} — přeskočeno")
                continue
            version = verze_ucelu(purpose, locale, data)
            if version is None:
                # ❔ NEVÍME, jaká verze to je ⇒ ⛔ NESEEDOVAT.
                # 🪤 Dosadit `1` by založilo aktivní řádek s vymyšlenou
                # verzí — a `needs_reconsent` by se pak počítal proti
                # číslu, které ⛔ nikdo nezvolil.
                print(f"⛔ {purpose}/{locale}: verze je NEČITELNÁ — přeskočeno")
                continue
            verze_pouzite[f"{purpose}/{locale}"] = version
            h = _text_hash(entry["title"], entry["body"])
            row = (await db.execute(
                select(ConsentVersion).where(
                    ConsentVersion.purpose == purpose,
                    ConsentVersion.version == version,
                    ConsentVersion.locale == locale,
                )
            )).scalar_one_or_none()
            if row is None:
                db.add(ConsentVersion(
                    purpose=purpose, version=version, locale=locale,
                    text_hash=h, is_active=True,
                ))
                upserts += 1
            elif row.text_hash != h:
                row.text_hash = h
                row.is_active = True
                upserts += 1
    return upserts, verze_pouzite


async def main() -> int:
    _register_all_models()
    from database import AsyncSessionLocal, wait_for_db

    data = json.loads(_JSON.read_text(encoding="utf-8"))
    locales = data["locales"]

    await wait_for_db()
    async with AsyncSessionLocal() as db:
        upserts, verze_pouzite = await upsert_texty(db, data)
        await db.commit()

    print(f"✅ consent_versions: {upserts} upsertů, locales={list(locales)}.")
    print(f"   verze per účel: {verze_pouzite}")
    # ⚖️ Do 23. 9. 2026 tu stálo „DRAFT texty — před ostrým během verifikovat
    # právníkem." Majitel 23. 9. rozhodl: texty se POUŽÍVAJÍ; právní revize
    # přijde později jako revize celé aplikace, ⛔ ne jako podmínka nasazení.
    print("   ⚖️ Texty v provozu od 23. 9. 2026 (rozhodnutí majitele).")
    print("      Právní revize proběhne později jako revize celé aplikace — ⛔ není podmínkou nasazení;")
    print("      podklady pro ni: consent_texts.json → _meta.k_overeni_pravnikem_2026_09_23.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
