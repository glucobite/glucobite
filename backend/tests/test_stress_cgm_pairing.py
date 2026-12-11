"""AUDIT-FIX 2026-06: Záchranná síť pro O(n+m) párování stress × CGM.

Dokazuje, že nová bisect implementace `services.stress_cgm.pair_stress_with_cgm`
dává IDENTICKÝ výsledek jako původní naivní O(n×m) `min(cgm_list, key=...)`
z routeru `statistics.get_stress_cgm`.

Spouštět bez DB:
    python -m pytest tests/test_stress_cgm_pairing.py -q --noconftest
"""
import random
from datetime import datetime, timedelta, timezone

import pytest

from services.stress_cgm import pair_stress_with_cgm


# ── Oracle: doslovná replika původní naivní implementace z routeru ──────────
def naive_pair(stress_points, cgm_points, max_diff_min=7.5):
    out = []
    for s_ts, stress in stress_points:
        closest = min(
            cgm_points,
            key=lambda c: abs((c[0] - s_ts).total_seconds()),
        )
        diff_min = abs((closest[0] - s_ts).total_seconds() / 60)
        if diff_min <= max_diff_min:
            out.append((s_ts, stress, round(closest[1], 2)))
    return out


BASE = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)


def _ts(minutes):
    return BASE + timedelta(minutes=minutes)


# ── Edge cases ──────────────────────────────────────────────────────────────
def test_empty_inputs():
    assert pair_stress_with_cgm([], []) == []
    assert pair_stress_with_cgm([(_ts(0), 30.0)], []) == []
    assert pair_stress_with_cgm([], [(_ts(0), 6.0)]) == []


def test_within_and_outside_window():
    cgm = [(_ts(0), 5.5), (_ts(10), 7.0)]
    # stress @ +5 min: nejbližší je _ts(0) i _ts(10) (oba 5 min) → remíza → dřívější (_ts0)
    stress = [(_ts(5), 40.0)]
    out = pair_stress_with_cgm(stress, cgm)
    assert out == [(_ts(5), 40.0, 5.5)]
    # stress @ +20 min: nejbližší _ts(10) je 10 min > 7.5 → vypadne
    assert pair_stress_with_cgm([(_ts(20), 40.0)], cgm) == []


def test_boundary_exactly_7_5_min_inclusive():
    cgm = [(_ts(0), 6.0)]
    out = pair_stress_with_cgm([(_ts(7.5), 50.0)], cgm)
    assert out == [(_ts(7.5), 50.0, 6.0)]  # 7.5 min je INCLUSIVE


def test_tie_prefers_earlier_cgm_like_min():
    # stress přesně mezi dvěma CGM → musí vybrat dřívější (jako min na vzestupném listu)
    cgm = [(_ts(0), 4.0), (_ts(10), 9.0)]
    out = pair_stress_with_cgm([(_ts(5), 33.0)], cgm)
    assert out == [(_ts(5), 33.0, 4.0)]


def test_rounding_matches():
    cgm = [(_ts(0), 5.55555)]
    out = pair_stress_with_cgm([(_ts(1), 20.0)], cgm)
    assert out == [(_ts(1), 20.0, 5.56)]


# ── Equivalence: random fuzz proti naivní implementaci ──────────────────────
@pytest.mark.parametrize("seed", range(40))
def test_equivalence_with_naive(seed):
    rng = random.Random(seed)
    n_cgm = rng.randint(1, 60)
    n_stress = rng.randint(0, 40)

    # CGM: distinct, vzestupně seřazené timestampy (jako z DB order_by asc)
    cgm_minutes = sorted(rng.sample(range(0, 600), n_cgm))
    cgm = [(_ts(m), round(rng.uniform(2.5, 18.0), 2)) for m in cgm_minutes]

    # Stress: libovolné (i mimo rozsah CGM), vzestupně (jako Garmin order_by asc)
    stress_minutes = sorted(rng.randint(-30, 630) for _ in range(n_stress))
    stress = [(_ts(m), round(rng.uniform(0, 100), 1)) for m in stress_minutes]

    assert pair_stress_with_cgm(stress, cgm) == naive_pair(stress, cgm)


# ═════════════════════════════════════════════════════════════════════════════
# AUDIT-FIX 2026-07 (kap. 2.4): byte-stabilní přepojení export_report na
# pair_stress_with_cgm(round_ndigits=None) — surové hodnoty pro Pearsonovo r
# ═════════════════════════════════════════════════════════════════════════════

def naive_pair_export_report(garmin, cgm_all, max_diff_s=450):
    """Doslovná replika PŮVODNÍ smyčky z export_report.calc_stress_cgm_corr:
    pairs = [(stress, SUROVÁ cgm hodnota)] — bez zaokrouhlení."""
    pairs = []
    for g_ts, g_stress in garmin:
        closest = min(cgm_all,
                      key=lambda c: abs((c[0] - g_ts).total_seconds()),
                      default=None)
        if closest and abs((closest[0] - g_ts).total_seconds()) <= max_diff_s:
            pairs.append((g_stress, closest[1]))
    return pairs


def _pairs_via_service(stress, cgm):
    """Nová cesta v export_report: round_ndigits=None + projekce na (stress, cgm)."""
    return [(s, v) for _t, s, v in
            pair_stress_with_cgm(stress, cgm, max_diff_min=7.5,
                                 round_ndigits=None)]


def test_round_none_preserves_raw_values():
    # hodnota s >2 desetinnými místy NESMÍ být předzaokrouhlená (r se počítá
    # ze surových hodnot; zaokrouhlí se až výstupní pole "pairs")
    cgm = [(_ts(0), 5.5555555)]
    stress = [(_ts(1), 20.0)]
    assert _pairs_via_service(stress, cgm) == [(20.0, 5.5555555)]
    # výchozí chování (statistics.py) zůstává zaokrouhlené
    assert pair_stress_with_cgm(stress, cgm)[0][2] == 5.56


def test_empty_cgm_matches_original_default_none():
    # původní kód: min(..., default=None) → žádné páry; služba: [] → žádné páry
    assert _pairs_via_service([(_ts(0), 10.0)], []) == []


@pytest.mark.parametrize("seed", range(40))
def test_export_report_pairs_byte_stable(seed):
    """Fuzz: (stress, surová cgm) páry nové cesty == původní O(n×m) smyčka.
    Hodnoty CGM záměrně s plnou float přesností (žádné round na vstupu),
    včetně remíz (stress přesně mezi dvěma čteními)."""
    rng = random.Random(1000 + seed)
    n_cgm = rng.randint(1, 60)
    n_stress = rng.randint(0, 40)

    cgm_minutes = sorted(rng.sample(range(0, 600), n_cgm))
    cgm = [(_ts(m), rng.uniform(2.5, 18.0)) for m in cgm_minutes]

    stress_minutes = sorted(rng.randint(-30, 630) for _ in range(n_stress))
    # polovina bodů posunuta o 0.5 min → vynucené remízy mezi sousedy
    stress = [(_ts(m + (0.5 if rng.random() < 0.5 else 0)),
               round(rng.uniform(0, 100), 1))
              for m in stress_minutes]

    assert _pairs_via_service(stress, cgm) == naive_pair_export_report(
        stress, cgm)
