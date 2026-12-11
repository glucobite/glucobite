"""AUDIT-FIX 2026-06: O(n+m) párování stress × CGM.

Dříve router `get_stress_cgm` dělal pro KAŽDÝ Garmin bod `min(cgm_list, key=...)`
přes celý seznam CGM → O(n·m) (7 dní dat = klidně miliony porovnání, pomalý
endpoint na dashboardu).

Tato čistá funkce dělá totéž v O(n + m·log m) přes `bisect` na seřazených CGM
timestampech. Výsledek je IDENTICKÝ s původní naivní implementací — viz
`tests/test_stress_cgm_pairing.py` (equivalence test proti `naive_pair_stress_with_cgm`).

Čistá (bez DB / Pydantic) → snadno testovatelná v sandboxu bez Postgresu.
"""
from __future__ import annotations

from bisect import bisect_left
from datetime import datetime
from typing import List, Sequence, Tuple

# (timestamp, stress)
StressPoint = Tuple[datetime, float]
# (timestamp, cgm_value)
CgmPoint = Tuple[datetime, float]
# (timestamp, stress, cgm_value_rounded2)
PairedPoint = Tuple[datetime, float, float]


def pair_stress_with_cgm(
    stress_points: Sequence[StressPoint],
    cgm_points: Sequence[CgmPoint],
    max_diff_min: float = 7.5,
    round_ndigits: int | None = 2,
) -> List[PairedPoint]:
    """Spáruj každý stress bod s NEJBLIŽŠÍM CGM bodem (do `max_diff_min` minut).

    Pořadí výstupu = pořadí `stress_points` na vstupu (router je předává
    vzestupně podle času, stejně jako původní implementace).

    Tie-break: při shodné vzdálenosti dvou CGM bodů se bere DŘÍVĚJŠÍ (menší
    timestamp) — replikuje chování `min()` nad vzestupně seřazeným seznamem,
    který vrací první nalezené minimum.

    AUDIT-FIX 2026-07 (kap. 2.4): `round_ndigits` — výchozí 2 (beze změny pro
    statistics.py). `None` vrací SUROVÉ CGM hodnoty: export_report počítá
    z párů Pearsonovo r a zaokrouhluje až výstup, takže pro byte-stabilní
    přepojení nesmí být hodnoty předzaokrouhlené.
    """
    if not stress_points or not cgm_points:
        return []

    # bisect vyžaduje vzestupné řazení; defenzivně seřadíme (router už řadí).
    cgm_sorted = sorted(cgm_points, key=lambda c: c[0])
    cgm_ts = [c[0] for c in cgm_sorted]
    n = len(cgm_sorted)

    out: List[PairedPoint] = []
    for s_ts, stress in stress_points:
        i = bisect_left(cgm_ts, s_ts)
        # Nejbližší prvek v seřazeném seznamu je vždy soused vlevo (i-1) nebo
        # vpravo (i). Projdeme je v pořadí (i-1, i) → na remíze zvítězí dřívější.
        best_idx = None
        best_diff = None
        for idx in (i - 1, i):
            if 0 <= idx < n:
                diff = abs((cgm_sorted[idx][0] - s_ts).total_seconds())
                if best_diff is None or diff < best_diff:
                    best_diff = diff
                    best_idx = idx
        if best_idx is None:
            continue
        if best_diff / 60.0 <= max_diff_min:
            _val = cgm_sorted[best_idx][1]
            if round_ndigits is not None:
                _val = round(_val, round_ndigits)
            out.append((s_ts, stress, _val))
    return out
