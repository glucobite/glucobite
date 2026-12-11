"""Kanonický katalog lab markerů (test_code → label / jednotka / ref. rozmezí).

JEDEN zdroj pravdy pro „enum-like" ``lab_results.test_code``. ``lab_results``
drží ``test_code`` jako volný String (rozšiřitelné bez migrace) — tento katalog
dodává lidský název, výchozí jednotku, typické referenční rozmezí a kategorii
pro UI (mobil si ho stáhne přes GET /api/v1/labs/catalog a předvyplní formulář).

Referenční rozmezí jsou VÝCHOZÍ (běžná dospělá) — uživatel je u konkrétní
hodnoty může přepsat dle své laboratoře. Jednotky jsou v ČR obvyklé (SI).

Katalog je zde-facto data — žádné DB ani side-efekty. Router z něj čerpá pro
katalog endpoint; ``test_code`` se HARD nevaliduje proti němu (extensibilita),
jen se v routeru upozorní logem na neznámý kód.
"""
from __future__ import annotations

from typing import Optional, TypedDict


class LabMarker(TypedDict):
    code: str
    label: str          # lidský název (CZ)
    unit: str           # výchozí jednotka (SI, ČR)
    ref_low: Optional[float]
    ref_high: Optional[float]
    category: str       # skupina pro UI (panel)
    decimals: int       # kolik desetinných míst v UI


# Pořadí = pořadí v UI. Rozšiřitelné — přidat řádek stačí sem.
LAB_CATALOG: list[LabMarker] = [
    # --- Diabetes ---
    {"code": "hba1c", "label": "HbA1c", "unit": "%",
     "ref_low": 4.0, "ref_high": 5.7, "category": "Diabetes", "decimals": 1},
    {"code": "glucose_fasting", "label": "Glykémie nalačno", "unit": "mmol/L",
     "ref_low": 3.9, "ref_high": 5.6, "category": "Diabetes", "decimals": 1},
    {"code": "c_peptide", "label": "C-peptid", "unit": "nmol/L",
     "ref_low": 0.37, "ref_high": 1.47, "category": "Diabetes", "decimals": 2},
    # --- Lipidy ---
    {"code": "total_chol", "label": "Cholesterol celkový", "unit": "mmol/L",
     "ref_low": None, "ref_high": 5.0, "category": "Lipidy", "decimals": 2},
    {"code": "ldl", "label": "LDL cholesterol", "unit": "mmol/L",
     "ref_low": None, "ref_high": 3.0, "category": "Lipidy", "decimals": 2},
    {"code": "hdl", "label": "HDL cholesterol", "unit": "mmol/L",
     "ref_low": 1.0, "ref_high": None, "category": "Lipidy", "decimals": 2},
    {"code": "triglycerides", "label": "Triglyceridy", "unit": "mmol/L",
     "ref_low": None, "ref_high": 1.7, "category": "Lipidy", "decimals": 2},
    # --- Ledviny ---
    {"code": "creatinine", "label": "Kreatinin", "unit": "µmol/L",
     "ref_low": 62.0, "ref_high": 106.0, "category": "Ledviny", "decimals": 0},
    {"code": "egfr", "label": "eGFR", "unit": "ml/min/1,73m²",
     "ref_low": 90.0, "ref_high": None, "category": "Ledviny", "decimals": 0},
    {"code": "acr", "label": "Albumin/kreatinin (ACR)", "unit": "mg/mmol",
     "ref_low": None, "ref_high": 3.0, "category": "Ledviny", "decimals": 1},
    # --- Játra ---
    {"code": "alt", "label": "ALT", "unit": "µkat/L",
     "ref_low": 0.1, "ref_high": 0.73, "category": "Játra", "decimals": 2},
    {"code": "ast", "label": "AST", "unit": "µkat/L",
     "ref_low": 0.1, "ref_high": 0.66, "category": "Játra", "decimals": 2},
    {"code": "ggt", "label": "GGT", "unit": "µkat/L",
     "ref_low": 0.1, "ref_high": 0.92, "category": "Játra", "decimals": 2},
    # --- Štítná žláza ---
    {"code": "tsh", "label": "TSH", "unit": "mIU/L",
     "ref_low": 0.27, "ref_high": 4.2, "category": "Štítná žláza", "decimals": 2},
    {"code": "ft4", "label": "Volný T4 (fT4)", "unit": "pmol/L",
     "ref_low": 12.0, "ref_high": 22.0, "category": "Štítná žláza", "decimals": 1},
    # --- Ostatní ---
    {"code": "vit_d", "label": "Vitamin D (25-OH)", "unit": "nmol/L",
     "ref_low": 75.0, "ref_high": 150.0, "category": "Ostatní", "decimals": 0},
]

# Rychlá mapa code → marker (pro lookup v routeru).
LAB_CATALOG_BY_CODE: dict[str, LabMarker] = {m["code"]: m for m in LAB_CATALOG}


def is_known_code(code: str) -> bool:
    """True, když je ``code`` v kanonickém katalogu (jinak povolený, ale neznámý)."""
    return code in LAB_CATALOG_BY_CODE
