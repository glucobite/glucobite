"""T2-B / T1-34 (2026-09-29): formát JSON katalogu jídel (verze 1) a jeho PŘÍSNÁ validace.

🗣️ Majitel: import katalogu z JSON připraveného přes AI mimo appku — „muselo by
to být samozřejmě striktně tak, aby to nemohla být zbraň proti naší aplikaci".

Formát popisuje ``docs/tester1/FORMAT-KATALOG-JSON.md``, vzor
``docs/tester1/katalog-vzor.json``. Stejným formátem se katalog i EXPORTUJE.

ZÁSADY
------
* Pevné schéma s verzí; neznámé klíče = chyba (na úrovni souboru 422, na
  úrovni položky „odmítnuto" s důvodem).
* Jen text + čísla. Čísla MUSÍ být JSON čísla — ⛔ text „12", ⛔ true/false,
  ⛔ NaN/Infinity.
* Název: ořez, NFC, 2–120 znaků (DB vyžaduje ≥ 2), ⛔ řídicí/neviditelné
  znaky, ⛔ HTML (``<``, ``>``, entity), ⛔ URL / domény.
* Meze: sacharidy/bílkoviny/tuky/vláknina ≥ 0 a ≤ gramy porce (když jsou
  gramy známé), kcal 0–5000, porce > 0, jednotka jen g/ml/ks/porce.
* Chybějící nebo ``null`` hodnota = „nevím" (DK11) — ⛔ nikdy 0.
* Hodnoty jsou NA PORCI (``portion`` × ``unit``), volitelně s hmotností porce
  v gramech (``portion_grams``) — přesně jako ``meals.carbs_grams``.

Tenhle modul je ČISTÝ (bez DB, bez importu služeb) — používá ho import
(``services/meal_catalog_io.py``) i běžná cesta zakládání jídla
(``MealCreate`` se ``source='import'``).
"""
from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any, Optional

from pydantic import BaseModel

FORMAT_ID = "glucobite-meal-catalog"
FORMAT_VERSION = 1

#: Strop položek v jednom souboru / požadavku.
MAX_ITEMS = 500
#: Strop velikosti těla požadavku importu (1 MiB).
MAX_BYTES = 1024 * 1024

UNITS: tuple[str, ...] = ("g", "ml", "ks", "porce")

NAME_MIN = 2
NAME_MAX = 120
PORTION_MIN = 0.01
PORTION_MAX = 2000.0
PORTION_GRAMS_MAX = 5000.0
MACRO_MAX = 2000.0
KCAL_MAX = 5000.0
#: U ml bez udané hmotnosti bereme horní odhad hustoty (sirup, med ≈ 1,4 g/ml).
ML_DENSITY_MAX = 1.5
#: Tolerance zaokrouhlení u součtu maker a u shody gramů pro jednotku g.
SUM_TOLERANCE = 1.05

ITEM_KEYS_REQUIRED = ("name", "portion", "unit")
ITEM_KEYS_OPTIONAL = ("portion_grams", "carbs_g", "kcal", "protein_g", "fat_g", "fiber_g")
ITEM_KEYS = ITEM_KEYS_REQUIRED + ITEM_KEYS_OPTIONAL
ENVELOPE_KEYS = ("format", "version", "exported_at", "items")

_URL_RE = re.compile(
    r"(?i)(?:[a-z][a-z0-9+.\-]*://"
    r"|\bwww\."
    r"|\b(?:javascript|data|file|vbscript|mailto)\s*:"
    r"|\b[\w\-]+\.(?:cz|sk|com|net|org|eu|io|de|at|pl|info|biz|app|ly|me|co|us|uk|ru|xyz|online|shop)\b)"
)
_ENTITY_RE = re.compile(r"&(?:#\d+|#x[0-9a-fA-F]+|[a-zA-Z][a-zA-Z0-9]*);")
_FORBIDDEN_CATEGORIES = {"Cc", "Cf", "Cs", "Co", "Cn"}


@dataclass
class ItemError:
    code: str
    message: str
    field: Optional[str] = None


@dataclass
class CatalogItem:
    """Jedna ZVALIDOVANÁ položka (hodnoty na porci)."""

    name: str
    portion: float
    unit: str
    portion_grams: Optional[float] = None
    carbs_g: Optional[float] = None
    kcal: Optional[float] = None
    protein_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None
    extra: dict = field(default_factory=dict)


class ImportFormatError(ValueError):
    """Soubor jako celek neodpovídá formátu (⇒ 422 celého požadavku)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


# ── název ──────────────────────────────────────────────────────────────────

def clean_name(raw: Any) -> tuple[Optional[str], Optional[ItemError]]:
    """Ořez + NFC + sloučení mezer; odmítne řídicí znaky, HTML a URL."""
    if not isinstance(raw, str):
        return None, ItemError("name_invalid", "Název musí být text.", "name")
    text = unicodedata.normalize("NFC", raw)
    for ch in text:
        if unicodedata.category(ch) in _FORBIDDEN_CATEGORIES:
            return None, ItemError(
                "name_forbidden_chars",
                "Název obsahuje řídicí nebo neviditelné znaky.",
                "name",
            )
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) < NAME_MIN or len(text) > NAME_MAX:
        return None, ItemError(
            "name_length",
            f"Název musí mít {NAME_MIN}–{NAME_MAX} znaků (má {len(text)}).",
            "name",
        )
    if "<" in text or ">" in text or _ENTITY_RE.search(text):
        return None, ItemError(
            "name_forbidden_chars", "Název nesmí obsahovat HTML (znaky < > ani entity).", "name"
        )
    if _URL_RE.search(text):
        return None, ItemError(
            "name_forbidden_chars", "Název nesmí obsahovat odkaz ani adresu webu.", "name"
        )
    return text, None


def name_key(name: str) -> str:
    """Klíč duplicity: bez ohledu na velikost písmen a mezery (ne diakritiku)."""
    return re.sub(r"\s+", " ", unicodedata.normalize("NFC", name)).strip().casefold()


# ── čísla ──────────────────────────────────────────────────────────────────

def _number(raw: Any, fld: str) -> tuple[Optional[float], Optional[ItemError]]:
    if raw is None:
        return None, None
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return None, ItemError(
            "number_invalid", f"Pole „{fld}“ musí být číslo nebo null (ne text).", fld
        )
    try:
        f = float(raw)
    except OverflowError:
        # Revize 30. 9. 2026: JSON celé číslo mimo rozsah float (např. 1 a 400
        # nul) dřív shodilo celý import na 500 ⇒ teď odmítnutí položky s důvodem.
        return None, ItemError("number_invalid", f"Pole „{fld}“ není konečné číslo.", fld)
    if not math.isfinite(f):
        return None, ItemError("number_invalid", f"Pole „{fld}“ není konečné číslo.", fld)
    return f, None


def check_values(
    *,
    portion: float,
    unit: str,
    portion_grams: Optional[float],
    carbs_g: Optional[float],
    kcal: Optional[float],
    protein_g: Optional[float],
    fat_g: Optional[float],
    fiber_g: Optional[float],
) -> Optional[ItemError]:
    """Meze a vzájemná kontrola čísel jedné položky. ``None`` = v pořádku."""
    if unit not in UNITS:
        return ItemError(
            "unit_invalid", f"Jednotka musí být jedna z: {', '.join(UNITS)}.", "unit"
        )
    if not (PORTION_MIN <= portion <= PORTION_MAX):
        return ItemError(
            "out_of_range",
            f"Velikost porce musí být {PORTION_MIN:g}–{PORTION_MAX:g}.",
            "portion",
        )
    if portion_grams is not None and not (0 < portion_grams <= PORTION_GRAMS_MAX):
        return ItemError(
            "out_of_range",
            f"Hmotnost porce musí být větší než 0 a nejvýš {PORTION_GRAMS_MAX:g} g.",
            "portion_grams",
        )
    for fld, val in (("carbs_g", carbs_g), ("protein_g", protein_g),
                     ("fat_g", fat_g), ("fiber_g", fiber_g)):
        if val is not None and not (0 <= val <= MACRO_MAX):
            return ItemError(
                "out_of_range", f"„{fld}“ musí být 0–{MACRO_MAX:g} g.", fld
            )
    if kcal is not None and not (0 <= kcal <= KCAL_MAX):
        return ItemError("out_of_range", f"kcal musí být 0–{KCAL_MAX:g}.", "kcal")

    if unit == "g" and portion_grams is not None:
        if abs(portion_grams - portion) > max(0.01, portion * (SUM_TOLERANCE - 1)):
            return ItemError(
                "portion_grams_mismatch",
                "U jednotky g musí hmotnost porce odpovídat velikosti porce.",
                "portion_grams",
            )

    grams: Optional[float]
    if portion_grams is not None:
        grams = portion_grams
    elif unit == "g":
        grams = portion
    elif unit == "ml":
        grams = portion * ML_DENSITY_MAX
    else:
        grams = None  # ks/porce bez hmotnosti — jen absolutní meze výš

    if grams is not None:
        for fld, val in (("carbs_g", carbs_g), ("protein_g", protein_g),
                         ("fat_g", fat_g), ("fiber_g", fiber_g)):
            if val is not None and val > grams:
                return ItemError(
                    "exceeds_portion_grams",
                    f"„{fld}“ ({val:g} g) je víc, než kolik váží celá porce ({grams:g} g).",
                    fld,
                )
        total = sum(v for v in (carbs_g, protein_g, fat_g) if v is not None)
        if total > grams * SUM_TOLERANCE:
            return ItemError(
                "macros_exceed_portion",
                f"Součet sacharidů, bílkovin a tuků ({total:g} g) je víc, než kolik "
                f"váží celá porce ({grams:g} g).",
                None,
            )
    return None


def validate_item(raw: Any) -> tuple[Optional[CatalogItem], Optional[ItemError]]:
    """Zvaliduje jednu položku ze souboru. Vrací (položka, None) nebo (None, chyba)."""
    if not isinstance(raw, dict):
        return None, ItemError("item_invalid", "Položka musí být objekt { … }.")
    unknown = sorted(str(k)[:40] for k in raw.keys() if k not in ITEM_KEYS)
    if unknown:
        return None, ItemError(
            "unknown_field", f"Neznámé pole: {', '.join(unknown[:5])}.", unknown[0]
        )
    for req in ITEM_KEYS_REQUIRED:
        if raw.get(req) is None:
            return None, ItemError("missing_field", f"Chybí povinné pole „{req}“.", req)

    name, err = clean_name(raw.get("name"))
    if err:
        return None, err

    unit_raw = raw.get("unit")
    if not isinstance(unit_raw, str):
        return None, ItemError(
            "unit_invalid", f"Jednotka musí být jedna z: {', '.join(UNITS)}.", "unit"
        )
    unit = unit_raw.strip().lower()

    nums: dict[str, Optional[float]] = {}
    for fld in ("portion",) + ITEM_KEYS_OPTIONAL:
        val, err = _number(raw.get(fld), fld)
        if err:
            return None, err
        nums[fld] = val

    err = check_values(
        portion=nums["portion"],  # type: ignore[arg-type]  (povinné, None odchyceno výš)
        unit=unit,
        portion_grams=nums["portion_grams"],
        carbs_g=nums["carbs_g"],
        kcal=nums["kcal"],
        protein_g=nums["protein_g"],
        fat_g=nums["fat_g"],
        fiber_g=nums["fiber_g"],
    )
    if err:
        return None, err
    return CatalogItem(
        name=name,  # type: ignore[arg-type]
        portion=nums["portion"],  # type: ignore[arg-type]
        unit=unit,
        portion_grams=nums["portion_grams"],
        carbs_g=nums["carbs_g"],
        kcal=nums["kcal"],
        protein_g=nums["protein_g"],
        fat_g=nums["fat_g"],
        fiber_g=nums["fiber_g"],
    ), None


def validate_envelope(doc: Any) -> list:
    """Obálka souboru. Vrací syrový seznam položek, jinak ``ImportFormatError``."""
    if not isinstance(doc, dict):
        raise ImportFormatError("format_invalid", "Soubor musí být JSON objekt { … }.")
    unknown = sorted(str(k)[:40] for k in doc.keys() if k not in ENVELOPE_KEYS)
    if unknown:
        raise ImportFormatError(
            "unknown_field", f"Neznámé pole souboru: {', '.join(unknown[:5])}."
        )
    if doc.get("format") != FORMAT_ID:
        raise ImportFormatError(
            "format_invalid", f"Pole „format“ musí být „{FORMAT_ID}“."
        )
    version = doc.get("version")
    if isinstance(version, bool) or version != FORMAT_VERSION:
        raise ImportFormatError(
            "version_unsupported",
            f"Nepodporovaná verze formátu (umím jen {FORMAT_VERSION}).",
        )
    exported_at = doc.get("exported_at")
    if exported_at is not None and (not isinstance(exported_at, str) or len(exported_at) > 40):
        raise ImportFormatError("format_invalid", "Pole „exported_at“ musí být krátký text.")
    items = doc.get("items")
    if not isinstance(items, list):
        raise ImportFormatError("format_invalid", "Pole „items“ musí být seznam.")
    if len(items) > MAX_ITEMS:
        raise ImportFormatError(
            "too_many_items",
            f"Soubor má {len(items)} položek, najednou jde nejvýš {MAX_ITEMS}.",
        )
    return items


# ── OpenAPI / export (výstup) ──────────────────────────────────────────────

class MealCatalogItemV1(BaseModel):
    name: str
    portion: float
    unit: str
    portion_grams: Optional[float] = None
    carbs_g: Optional[float] = None
    kcal: Optional[float] = None
    protein_g: Optional[float] = None
    fat_g: Optional[float] = None
    fiber_g: Optional[float] = None


class MealCatalogFileV1(BaseModel):
    format: str = FORMAT_ID
    version: int = FORMAT_VERSION
    exported_at: Optional[str] = None
    items: list[MealCatalogItemV1]


class MealImportItemResult(BaseModel):
    index: int
    name: Optional[str] = None
    #: created | filled | skipped_duplicate | rejected
    status: str
    meal_id: Optional[int] = None
    reason_code: Optional[str] = None
    reason: Optional[str] = None
    field: Optional[str] = None
    filled_fields: list[str] = []


class MealImportSummary(BaseModel):
    total: int
    created: int
    filled: int
    skipped_duplicate: int
    rejected: int


class MealImportResponse(BaseModel):
    format: str = FORMAT_ID
    version: int = FORMAT_VERSION
    dry_run: bool
    summary: MealImportSummary
    items: list[MealImportItemResult]


# EOF buffer for OneDrive integrity.
# ..............................................
