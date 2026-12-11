"""⭐ POTRAVINY-BLS (1. 10. 2026): český výběr z německé databáze BLS 4.0.

Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut, CC BY 4.0 —
upraveno, přeloženo. Data: ``services/data_bls/bls_4_0_cz_vyber.json``
(verzovaný soubor v repu; sestavuje ho ``scripts/bls_sestav_vyber.py``,
do ``public_foods`` ho dostane ``scripts/import_bls.py``).

Co tu je (a nic víc):
* načtení datového souboru (jednou, v paměti),
* skládání textu bez diakritiky pro hledání (Python i SQL ``translate``),
* synonyma pro hledání — ⛔ žádný nový sloupec v DB: synonyma žijí jen
  v datovém souboru a hledání podle nich přidá ``source_id IN (...)``,
* převod položky na řádek ``public_foods``.

⛔ Nic odtud nevstupuje do výpočtu dávky. BLS je jen další zdroj v katalogu
potravin — člověk vybírá potravinu a porci stejně jako u OFF / USDA / seed.
"""
from __future__ import annotations

import json
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

SOURCE = "bls"
SOURCE_ID_PREFIX = "bls:"
DATA_PATH = Path(__file__).parent / "data_bls" / "bls_4_0_cz_vyber.json"

ATRIBUCE = ("Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut, "
            "CC BY 4.0 — upraveno, přeloženo")

# Pole řádku public_foods, která import plní z datového souboru (a porovnává).
POLE_RADKU = ("name", "name_cs", "category", "confidence",
              "energy_kcal_per_100g", "carbs_per_100g", "sugar_per_100g",
              "fiber_per_100g", "protein_per_100g", "fat_per_100g")

# Klíč v datovém souboru → sloupec public_foods (na 100 g jedlého podílu).
_ZIVINY = {
    "kcal": "energy_kcal_per_100g",
    "sacharidy": "carbs_per_100g",     # BLS CHO = využitelné sacharidy (bez vlákniny)
    "cukry": "sugar_per_100g",
    "vlaknina": "fiber_per_100g",
    "bilkoviny": "protein_per_100g",
    "tuky": "fat_per_100g",
}

# SQL `translate()` — stejné skládání jako `slozit()` pro znaky, které se
# v názvech reálně vyskytují (čeština + němčina). Jen 1:1 znaky (translate
# neumí „ß" → „ss"). Velká písmena zvlášť: `lower()` v Postgresu se
# C-collation nepřevádí Č→č, po translate už je vše ASCII.
SQL_DIAKRITIKA_Z = "áčďéěíňóřšťúůýžÁČĎÉĚÍŇÓŘŠŤÚŮÝŽäöüÄÖÜàâèêëîïôûçñ"
SQL_DIAKRITIKA_NA = "acdeeinorstuuyzACDEEINORSTUUYZaouAOUaaeeeiioucn"
assert len(SQL_DIAKRITIKA_Z) == len(SQL_DIAKRITIKA_NA)


def slozit(text: str | None) -> str:
    """Text pro hledání: bez diakritiky, malá písmena, jedna mezera."""
    if not text:
        return ""
    s = unicodedata.normalize("NFKD", text)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", s.lower()).strip()


def source_id(kod: str) -> str:
    return f"{SOURCE_ID_PREFIX}{kod}"


@lru_cache(maxsize=1)
def nacti() -> dict:
    """Celý datový soubor (dict s hlavičkou a ``polozky``). Chybí-li ⇒ ValueError."""
    data = json.loads(DATA_PATH.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("polozky"), list):
        raise ValueError(f"{DATA_PATH.name}: chybí seznam 'polozky'")
    return data


def polozka_na_radek(p: dict) -> dict:
    """Položka datového souboru → hodnoty sloupců ``public_foods``.

    DK11: chybějící živina zůstává ``None`` (⛔ nikdy 0). `name` = český
    název (unikátní v souboru — mobil deduplikuje výsledky podle
    zdroj + jméno), `name_cs` totéž (mobil zobrazuje `name_cs`).
    """
    radek = {
        "name": p["nazev"],
        "name_cs": p["nazev"],
        "category": p.get("kategorie"),
        "confidence": p.get("confidence") or "B",
        "source": SOURCE,
        "source_id": source_id(p["kod"]),
    }
    for klic, sloupec in _ZIVINY.items():
        hodnota = p.get(klic)
        radek[sloupec] = float(hodnota) if isinstance(hodnota, (int, float)) else None
    return radek


@lru_cache(maxsize=1)
def _index_synonym() -> tuple[tuple[str, tuple[str, ...]], ...]:
    """((source_id, (složené synonymum, ...)), ...) — jen položky se synonymy."""
    try:
        polozky = nacti()["polozky"]
    except Exception:  # noqa: BLE001 — chybějící soubor nesmí shodit hledání
        return ()
    out = []
    for p in polozky:
        syn = tuple(s for s in (slozit(x) for x in (p.get("synonyma") or [])) if s)
        if syn:
            out.append((source_id(p["kod"]), syn))
    return tuple(out)


def source_ids_podle_synonym(dotaz: str, *, strop: int = 200) -> list[str]:
    """`source_id` BLS položek, jejichž synonymum obsahuje dotaz (bez diakritiky).

    Krátký dotaz (< 3 znaky) jen přesnou shodou — jinak by „ry" vrátilo půl
    katalogu. Strop chrání SQL ``IN (...)``.
    """
    q = slozit(dotaz)
    if len(q) < 2:
        return []
    vysledek: list[str] = []
    for sid, synonyma in _index_synonym():
        if any((q == s) if len(q) < 3 else (q in s) for s in synonyma):
            vysledek.append(sid)
            if len(vysledek) >= strop:
                break
    return vysledek
