"""T2-B (2026-09-29): výživa u jídel — snímek při zápisu (O4b A) a denní souhrn (O5 A).

CO TU JE
--------
* :func:`snapshot_from_catalog` — přepočet katalogových hodnot (na VÝCHOZÍ
  porci) na SNĚDENOU porci. Jen když jednotky sedí; jinak ``None`` = nevíme.
* :func:`snapshot_fields` — co zapsat do ``meal_events.nutrition_*`` při
  založení záznamu: hodnoty od klienta (``'client'``), jinak dopočet z katalogu
  (``'catalog'``), jinak nic.
* :func:`rescaled_snapshot` — úprava porce u existujícího záznamu.
* :func:`summarize_day` — denní součty ze SNÍMKŮ.

⭐ DK11 — NEZNÁMÉ ≠ 0
--------------------
``None`` znamená „nevím" a ⛔ nikdy se nesčítá jako 0. Souhrn vrací pro každou
živinu součet JEN ze známých hodnot + ``known_count`` / ``unknown_count``
a příznak ``is_complete``. Když není známé nic, součet je ``None`` (ne 0).

⛔ DÁVKA
--------
Nic z tohoto modulu nevstupuje do výpočtu dávky. Bolus kalkulačka čte
z katalogu jen ``default_portion_*`` a ``carbs_grams`` (routers/bolus_calculator).
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

#: (klíč v API souhrnu / formátu, sloupec ``meals``, sloupec ``meal_events``)
NUTRIENTS: tuple[tuple[str, str, str], ...] = (
    ("carbs_g", "carbs_grams", "nutrition_carbs_g"),
    ("kcal", "kcal", "nutrition_kcal"),
    ("protein_g", "protein_g", "nutrition_protein_g"),
    ("fat_g", "fat_g", "nutrition_fat_g"),
    ("fiber_g", "fiber_g", "nutrition_fiber_g"),
)

#: Sloupce snímku na ``meal_events`` (pořadí = NUTRIENTS).
EVENT_NUTRITION_COLUMNS: tuple[str, ...] = tuple(e for _k, _m, e in NUTRIENTS)

SOURCE_CATALOG = "catalog"
SOURCE_CLIENT = "client"


def _num(v: Any) -> Optional[float]:
    """Konečné nezáporné číslo, jinak ``None`` (= nevím)."""
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(f) or f < 0:
        return None
    return f


def _same_unit(a: Any, b: Any) -> bool:
    if not isinstance(a, str) or not isinstance(b, str):
        return False
    return a.strip().casefold() == b.strip().casefold()


def snapshot_from_catalog(
    catalog: Any, portion_value: Any, portion_unit: Any
) -> Optional[dict[str, Optional[float]]]:
    """Katalogové hodnoty přepočtené na snědenou porci, nebo ``None``.

    ``None`` (celý snímek) = přepočet NEJDE: chybí katalog, výchozí porce ≤ 0,
    snědená porce ≤ 0, nebo nesedí jednotky (``ks`` vs ``g``) — ⛔ nehádáme.
    Jednotlivá živina ``None`` = v katalogu není vyplněná (nevím).
    """
    if catalog is None:
        return None
    dpv = _num(getattr(catalog, "default_portion_value", None))
    pv = _num(portion_value)
    if not dpv or not pv:
        return None
    if not _same_unit(getattr(catalog, "default_portion_unit", None), portion_unit):
        return None
    factor = pv / dpv
    out: dict[str, Optional[float]] = {}
    for _key, meal_col, event_col in NUTRIENTS:
        val = _num(getattr(catalog, meal_col, None))
        out[event_col] = None if val is None else round(val * factor, 3)
    return out


def snapshot_fields(
    *,
    catalog: Any,
    portion_value: Any,
    portion_unit: Any,
    client_values: Optional[dict[str, Optional[float]]] = None,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Sloupce ``meal_events.nutrition_*`` pro NOVÝ záznam jídla.

    * ``client_values`` není ``None`` ⇒ telefon poslal vlastní snímek
      (i částečný) ⇒ uloží se tak, jak přišel, chybějící živina = ``None``.
    * jinak se snímek spočítá z katalogu (staré APK nic neposílá).
    * když nejde ani jedno ⇒ všechno ``None`` (bez snímku).
    """
    ts = now or datetime.now(timezone.utc)
    if client_values is not None:
        fields: dict[str, Any] = {
            col: _num(client_values.get(col)) for col in EVENT_NUTRITION_COLUMNS
        }
        fields["nutrition_source"] = SOURCE_CLIENT
        fields["nutrition_snapshot_at"] = ts
        return fields
    snap = snapshot_from_catalog(catalog, portion_value, portion_unit)
    if snap is None:
        fields = {col: None for col in EVENT_NUTRITION_COLUMNS}
        fields["nutrition_source"] = None
        fields["nutrition_snapshot_at"] = None
        return fields
    fields = dict(snap)
    fields["nutrition_source"] = SOURCE_CATALOG
    fields["nutrition_snapshot_at"] = ts
    return fields


def client_values_from(data: Any) -> Optional[dict[str, Optional[float]]]:
    """Vytáhne snímek ze vstupního schématu, POKUD ho klient poslal.

    Rozhoduje ``model_fields_set``: staré APK pole nezná ⇒ nic neposlalo ⇒
    ``None`` (server dopočítá z katalogu). Výslovné ``null`` = „nevím" a je to
    platná odpověď klienta.
    """
    fields_set = getattr(data, "model_fields_set", set()) or set()
    if not any(col in fields_set for col in EVENT_NUTRITION_COLUMNS):
        return None
    return {col: getattr(data, col, None) for col in EVENT_NUTRITION_COLUMNS}


def rescaled_snapshot(
    event: Any, new_portion_value: float
) -> Optional[dict[str, Optional[float]]]:
    """Úprava porce se STEJNOU jednotkou: existující snímek se přeškáluje
    poměrem porcí (zůstane původ i hodnoty katalogu z doby zápisu).
    ``None`` = škálovat nejde (bez snímku / stará porce ≤ 0)."""
    if getattr(event, "nutrition_source", None) is None:
        return None
    old = _num(getattr(event, "portion_value", None))
    new = _num(new_portion_value)
    if not old or not new:
        return None
    factor = new / old
    out: dict[str, Optional[float]] = {}
    for col in EVENT_NUTRITION_COLUMNS:
        val = _num(getattr(event, col, None))
        out[col] = None if val is None else round(val * factor, 3)
    return out


def summarize_day(events: Iterable[Any]) -> dict[str, Any]:
    """Denní součty ze SNÍMKŮ (DK11: neznámé se nesčítá jako 0).

    Vrací ``{"meal_count", "is_complete", "fully_known_count",
    "nutrients": {klíč: {"sum", "known_count", "unknown_count",
    "is_complete"}}}``. ``sum`` je ``None``, když není známá žádná hodnota.
    """
    events = list(events)
    nutrients: dict[str, dict[str, Any]] = {}
    for key, _meal_col, event_col in NUTRIENTS:
        known = [
            v for v in (_num(getattr(e, event_col, None)) for e in events)
            if v is not None
        ]
        unknown = len(events) - len(known)
        nutrients[key] = {
            "sum": round(sum(known), 1) if known else None,
            "known_count": len(known),
            "unknown_count": unknown,
            "is_complete": unknown == 0,
        }
    fully_known = sum(
        1 for e in events
        if all(_num(getattr(e, c, None)) is not None for c in EVENT_NUTRITION_COLUMNS)
    )
    return {
        "meal_count": len(events),
        "fully_known_count": fully_known,
        "is_complete": all(n["is_complete"] for n in nutrients.values()),
        "nutrients": nutrients,
    }


# EOF buffer for OneDrive integrity.
# ..............................................
