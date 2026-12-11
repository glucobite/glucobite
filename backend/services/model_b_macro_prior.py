"""Nutrition-only, availability-aware macro prior for Model B research.

The prior is deliberately static: it learns nutrient distributions from the
Nutrition #25 food table and matches them to a meal name.  It never reads a
Model B dose, CGM value, outcome, or label.  Missing/weak matches stay missing
and must not make an otherwise eligible Model B episode ineligible.
"""

from __future__ import annotations

from collections import defaultdict
import csv
from dataclasses import dataclass
import math
from pathlib import Path
import re
import statistics
import unicodedata
from typing import Iterable, Mapping, Sequence


MODEL_B_MACRO_PRIOR_VERSION = "model-b-nutrition25-macro-prior-v1"
MINIMUM_SIMILARITY = 0.28
NEIGHBOR_COUNT = 25


@dataclass(frozen=True)
class NutritionReference:
    normalized_name: str
    display_name: str
    sample_count: int
    serving_grams: float
    fat_g: float
    protein_g: float
    carbs_g: float
    glycemic_index: float | None
    glycemic_load: float | None


@dataclass(frozen=True)
class MacroEstimate:
    available: bool
    meal_name: str
    normalized_name: str
    fat_g: float | None
    protein_g: float | None
    reference_carbs_g: float | None
    glycemic_index: float | None
    glycemic_load: float | None
    similarity: float | None
    confidence: str | None
    scale: float | None
    anchor_terms: tuple[str, ...]
    matched_references: tuple[tuple[str, float], ...]
    reason: str


@dataclass(frozen=True)
class NutritionInventory:
    source_row_count: int
    usable_source_row_count: int
    unique_reference_count: int
    component_source_row_count: int
    component_usable_source_row_count: int
    meal_source_row_count: int
    usable_meal_source_row_count: int
    meal_fat_p99_g: float
    meal_protein_p99_g: float


_PHRASE_TRANSLATIONS = (
    ("double cheeseburger", "double cheeseburger"),
    ("kureci prso", "chicken breast"),
    ("kureci maso", "chicken meat"),
    ("kureci stehna", "chicken thighs"),
    ("kureci rizek", "breaded chicken schnitzel"),
    ("veprove maso", "pork meat"),
    ("pecene veprove maso", "roast pork"),
    ("kruti pecena rolada", "roast turkey roll"),
    ("grilovany hermelin", "grilled camembert cheese"),
    ("michana vejce", "scrambled eggs"),
    ("videnske parky", "vienna sausage"),
    ("bile klobasky", "white sausage"),
    ("solene mandle", "salted almonds"),
    ("bramborove rosti", "potato rosti"),
    ("ledova kava", "iced coffee"),
    ("tmava cokolada", "dark chocolate"),
    ("cokolada tmava", "dark chocolate"),
    ("vajickovou pomazankou", "egg spread"),
    ("tresnova rolka", "cherry pastry"),
    ("pistaciove croasan", "pistachio croissant"),
    ("pistaciova kobliha", "pistachio doughnut"),
    ("mini koblinky", "mini doughnuts"),
    ("linecke cukrovi", "butter cookies"),
    ("trhane maso", "pulled meat"),
    ("grilovane maso", "grilled meat"),
    ("oblozeny talir", "deli meat plate"),
    ("bufetova snidane", "breakfast buffet"),
    ("bufetova vecere", "dinner buffet"),
    ("maly dezert", "small dessert"),
    ("krtkuv dort", "chocolate cake"),
    ("vetrnik", "cream pastry"),
    ("tartaletka", "tart"),
    ("cokorolka", "chocolate pastry"),
    ("puding jogurt", "pudding yogurt"),
    ("masove karbanatky", "meat patties"),
    ("masove placky", "meat patties"),
    ("skvarkova placka", "pork crackling pastry"),
)

_WORD_TRANSLATIONS = {
    "ananas": "pineapple",
    "arasidy": "peanuts",
    "baleny": "packaged",
    "bez": "without",
    "bramborove": "potato",
    "cokoladovy": "chocolate",
    "dort": "cake",
    "fazol": "beans",
    "fazole": "beans",
    "grilovany": "grilled",
    "kachni": "duck",
    "karbanatky": "meat patties",
    "klobasa": "sausage",
    "klobasky": "sausage",
    "kobliha": "doughnut",
    "kureci": "chicken",
    "maso": "meat",
    "mandle": "almonds",
    "obalovany": "breaded",
    "obed": "lunch",
    "orechy": "nuts",
    "orisky": "nuts",
    "parek": "sausage",
    "parky": "sausage",
    "pecena": "roast",
    "pecene": "roast",
    "rolada": "roll",
    "rizek": "schnitzel",
    "sekaná": "meatloaf",
    "sekana": "meatloaf",
    "seminka": "seeds",
    "slanina": "bacon",
    "sladkosti": "sweets",
    "snycl": "schnitzel",
    "stehna": "thighs",
    "tvaroh": "cottage cheese",
    "uzeniny": "deli meat",
    "vajickovou": "egg",
    "vejce": "eggs",
    "veprove": "pork",
    "zeleninou": "vegetables",
    "zmrzlina": "ice cream",
}

_STOP_TOKENS = {
    "artick",
    "doma",
    "dobroty",
    "house",
    "kristyny",
    "la",
    "lidl",
    "mcd",
    "obecne",
    "od",
    "ollies",
    "orea",
    "pastorela",
    "pizzeti",
    "postrizin",
    "romda",
    "starsi",
    "svetozor",
}

_ANCHORS = (
    "pizza",
    "cheeseburger",
    "burger",
    "chicken",
    "pork",
    "turkey",
    "sausage",
    "beans",
    "cottage cheese",
    "cheese",
    "almonds",
    "nuts",
    "cake",
    "dessert",
    "cookie",
    "croissant",
    "doughnut",
    "chocolate",
    "tortilla",
    "potato",
    "eggs",
    "coffee",
    "ice cream",
    "pudding",
    "toast",
    "steak",
    "duck",
    "meatloaf",
    "schnitzel",
    "meat",
)


def _repair_mojibake(value: str) -> str:
    current = value
    for _ in range(2):
        try:
            candidate = current.encode("cp1252").decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            break
        if candidate == current:
            break
        current = candidate
    return current


def normalize_meal_name(value: str) -> str:
    repaired = _repair_mojibake(value).strip().lower()
    decomposed = unicodedata.normalize("NFKD", repaired)
    ascii_text = "".join(char for char in decomposed if not unicodedata.combining(char))
    ascii_text = re.sub(r"[^a-z0-9+]+", " ", ascii_text)
    ascii_text = re.sub(r"\s+", " ", ascii_text).strip()
    for source, target in _PHRASE_TRANSLATIONS:
        ascii_text = re.sub(rf"\b{re.escape(source)}\b", target, ascii_text)
    tokens = []
    for token in ascii_text.split():
        replacement = _WORD_TRANSLATIONS.get(token, token)
        tokens.extend(replacement.split())
    tokens = [token for token in tokens if token not in _STOP_TOKENS]
    return " ".join(tokens)


def _float(value: str | None) -> float | None:
    raw = (value or "").strip().replace(",", ".")
    if not raw:
        return None
    try:
        parsed = float(raw)
    except ValueError:
        return None
    return parsed if math.isfinite(parsed) else None


def _median(values: Iterable[float]) -> float:
    finite = [float(value) for value in values if math.isfinite(float(value))]
    if not finite:
        return 0.0
    return float(statistics.median(finite))


def _optional_positive_median(values: Iterable[float | None]) -> float | None:
    finite = [float(value) for value in values if value is not None and value > 0]
    return float(statistics.median(finite)) if finite else None


def _quantile(values: Sequence[float], fraction: float) -> float:
    ordered = sorted(float(value) for value in values if math.isfinite(float(value)))
    if not ordered:
        return 0.0
    index = fraction * (len(ordered) - 1)
    lower = int(math.floor(index))
    upper = int(math.ceil(index))
    if lower == upper:
        return ordered[lower]
    weight = index - lower
    return ordered[lower] * (1.0 - weight) + ordered[upper] * weight


def load_nutrition_references(
    food_path: Path,
    meal_path: Path,
    component_path: Path | None = None,
) -> tuple[tuple[NutritionReference, ...], NutritionInventory]:
    grouped: dict[str, list[dict[str, float | str | None]]] = defaultdict(list)
    source_rows = 0
    usable_rows = 0
    with food_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="|")
        for row in reader:
            source_rows += 1
            parent = (row.get("ParentFoodFileID") or "").strip()
            if parent not in {"", "0"}:
                continue
            name = (row.get("FoodName") or "").strip()
            normalized = normalize_meal_name(name)
            grams = _float(row.get("FoodGrams"))
            fat = _float(row.get("TotFat"))
            carbs = _float(row.get("TotCarb"))
            protein = _float(row.get("TotProtein"))
            if (
                not normalized
                or grams is None
                or grams <= 0
                or fat is None
                or carbs is None
                or protein is None
                or min(fat, carbs, protein) < 0
                or fat + carbs + protein <= 0.05
            ):
                continue
            densities = [100.0 * value / grams for value in (fat, carbs, protein)]
            if max(densities) > 100.0 or sum(densities) > 125.0:
                continue
            grouped[normalized].append(
                {
                    "name": name,
                    "grams": grams,
                    "fat": fat,
                    "carbs": carbs,
                    "protein": protein,
                    "gi": _float(row.get("GlyIndexGR")),
                    "gl": _float(row.get("GlyLoadGR")),
                }
            )
            usable_rows += 1

    references = []
    for normalized, rows in sorted(grouped.items()):
        references.append(
            NutritionReference(
                normalized_name=normalized,
                display_name=str(rows[0]["name"]),
                sample_count=len(rows),
                serving_grams=_median(float(row["grams"]) for row in rows),
                fat_g=_median(float(row["fat"]) for row in rows),
                protein_g=_median(float(row["protein"]) for row in rows),
                carbs_g=_median(float(row["carbs"]) for row in rows),
                glycemic_index=_optional_positive_median(row["gi"] for row in rows),
                glycemic_load=_optional_positive_median(row["gl"] for row in rows),
            )
        )

    component_rows = 0
    usable_components = 0
    if component_path is not None:
        with component_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle, delimiter="|")
            for row in reader:
                component_rows += 1
                name = normalize_meal_name((row.get("FoodName") or "").strip())
                grams = _float(row.get("FoodGrams"))
                fat = _float(row.get("TotFat"))
                carbs = _float(row.get("TotCarb"))
                protein = _float(row.get("TotProtein"))
                if (
                    name
                    and grams is not None
                    and grams > 0
                    and fat is not None
                    and carbs is not None
                    and protein is not None
                    and min(fat, carbs, protein) >= 0
                    and fat + carbs + protein > 0.05
                ):
                    usable_components += 1

    meal_rows = 0
    usable_meals = 0
    meal_fat = []
    meal_protein = []
    with meal_path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle, delimiter="|")
        for row in reader:
            meal_rows += 1
            fat = _float(row.get("TotalFat"))
            protein = _float(row.get("TotalProtein"))
            carbs = _float(row.get("TotalCarbs"))
            if (
                fat is None
                or protein is None
                or carbs is None
                or min(fat, protein, carbs) < 0
                or fat + protein + carbs <= 0.05
            ):
                continue
            usable_meals += 1
            meal_fat.append(fat)
            meal_protein.append(protein)

    inventory = NutritionInventory(
        source_row_count=source_rows,
        usable_source_row_count=usable_rows,
        unique_reference_count=len(references),
        component_source_row_count=component_rows,
        component_usable_source_row_count=usable_components,
        meal_source_row_count=meal_rows,
        usable_meal_source_row_count=usable_meals,
        meal_fat_p99_g=_quantile(meal_fat, 0.99),
        meal_protein_p99_g=_quantile(meal_protein, 0.99),
    )
    return tuple(references), inventory


def _tokens(value: str) -> frozenset[str]:
    return frozenset(token for token in value.split() if len(token) >= 3)


def _ngrams(value: str) -> frozenset[str]:
    compact = f"  {value}  "
    return frozenset(
        compact[index : index + size]
        for size in (3, 4, 5)
        for index in range(max(0, len(compact) - size + 1))
    )


def _cosine_sets(left: frozenset[str], right: frozenset[str]) -> float:
    if not left or not right:
        return 0.0
    return len(left & right) / math.sqrt(len(left) * len(right))


def _jaccard(left: frozenset[str], right: frozenset[str]) -> float:
    union = left | right
    return len(left & right) / len(union) if union else 0.0


def _anchors(value: str) -> tuple[str, ...]:
    return tuple(anchor for anchor in _ANCHORS if anchor in value)


def _weighted_median(values: Sequence[tuple[float, float]]) -> float | None:
    usable = sorted((float(value), float(weight)) for value, weight in values if weight > 0)
    if not usable:
        return None
    threshold = sum(weight for _, weight in usable) / 2.0
    running = 0.0
    for value, weight in usable:
        running += weight
        if running >= threshold:
            return value
    return usable[-1][0]


def estimate_macros(
    meal_name: str,
    *,
    personal_carbs_g: float,
    references: Sequence[NutritionReference],
    inventory: NutritionInventory,
    minimum_similarity: float = MINIMUM_SIMILARITY,
    neighbor_count: int = NEIGHBOR_COUNT,
) -> MacroEstimate:
    normalized = normalize_meal_name(meal_name)
    if not normalized:
        return MacroEstimate(
            False, meal_name, normalized, None, None, None, None, None, None,
            None, None, (), (), "empty_normalized_name",
        )
    query_tokens = _tokens(normalized)
    query_ngrams = _ngrams(normalized)
    query_anchors = _anchors(normalized)
    candidates = []
    for reference in references:
        reference_anchors = _anchors(reference.normalized_name)
        if query_anchors and reference_anchors and not set(query_anchors) & set(reference_anchors):
            continue
        token_score = _jaccard(query_tokens, _tokens(reference.normalized_name))
        char_score = _cosine_sets(query_ngrams, _ngrams(reference.normalized_name))
        shared_anchor_count = len(set(query_anchors) & set(reference_anchors))
        score = min(1.0, 0.35 * token_score + 0.65 * char_score + 0.05 * shared_anchor_count)
        if score >= minimum_similarity:
            candidates.append((score, reference))
    candidates.sort(key=lambda item: (-item[0], item[1].normalized_name))
    selected = candidates[:neighbor_count]
    if not selected:
        return MacroEstimate(
            False, meal_name, normalized, None, None, None, None, None, None,
            None, None, query_anchors, (), "no_reference_above_similarity_threshold",
        )

    weighted = [
        (reference, score * score * math.log1p(reference.sample_count))
        for score, reference in selected
    ]
    reference_fat = _weighted_median([(item.fat_g, weight) for item, weight in weighted])
    reference_protein = _weighted_median([(item.protein_g, weight) for item, weight in weighted])
    reference_carbs = _weighted_median([(item.carbs_g, weight) for item, weight in weighted])
    gi = _weighted_median(
        [(item.glycemic_index, weight) for item, weight in weighted if item.glycemic_index is not None]
    )
    gl = _weighted_median(
        [(item.glycemic_load, weight) for item, weight in weighted if item.glycemic_load is not None]
    )
    assert reference_fat is not None and reference_protein is not None
    assert reference_carbs is not None
    scale = 1.0
    if reference_carbs >= 5.0 and personal_carbs_g > 0:
        scale = min(3.0, max(0.5, personal_carbs_g / reference_carbs))
    fat = min(reference_fat * scale, inventory.meal_fat_p99_g)
    protein = min(reference_protein * scale, inventory.meal_protein_p99_g)
    top_score = selected[0][0]
    confidence = "high" if top_score >= 0.62 else ("med" if top_score >= 0.42 else "low")
    return MacroEstimate(
        available=True,
        meal_name=meal_name,
        normalized_name=normalized,
        fat_g=round(float(fat), 4),
        protein_g=round(float(protein), 4),
        reference_carbs_g=round(float(reference_carbs), 4),
        glycemic_index=(round(float(gi), 4) if gi is not None else None),
        glycemic_load=(round(float(gl), 4) if gl is not None else None),
        similarity=round(float(top_score), 6),
        confidence=confidence,
        scale=round(float(scale), 6),
        anchor_terms=query_anchors,
        matched_references=tuple(
            (reference.display_name, round(float(score), 6))
            for score, reference in selected[:5]
        ),
        reason="available_static_nutrition25_prior",
    )


def estimate_to_dict(estimate: MacroEstimate) -> Mapping[str, object]:
    return {
        "available": estimate.available,
        "meal_name": estimate.meal_name,
        "normalized_name": estimate.normalized_name,
        "fat_g": estimate.fat_g,
        "protein_g": estimate.protein_g,
        "reference_carbs_g": estimate.reference_carbs_g,
        "glycemic_index": estimate.glycemic_index,
        "glycemic_load": estimate.glycemic_load,
        "similarity": estimate.similarity,
        "confidence": estimate.confidence,
        "scale": estimate.scale,
        "anchor_terms": list(estimate.anchor_terms),
        "matched_references": [
            {"name": name, "similarity": score}
            for name, score in estimate.matched_references
        ],
        "reason": estimate.reason,
    }
