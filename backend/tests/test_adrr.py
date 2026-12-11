"""AUDIT-FIX 2026-07 (kap. 3): ADRR dle Kovatchev 2006 (Diabetes Care
29(11):2433) — prumer dennich souctu (max riziko hypo LR + max riziko
hyper HR daneho dne) pres PRAZSKE dny s >= 3 ctenimi. Referencni
implementace: iglu::adrr().

Drivejsi `ADRR = LBGI + HBGI` byla CHYBNA definice (prumery pres vsechna
cteni misto dennich maxim; nesrovnatelna s prahy 0-19 / 20-40 / >=40).

Testy NEVYZADUJI PostgreSQL (no-op setup_schema, cista funkce gs.adrr).
Ocekavani pocitana zrcadlovym vzorcem `_f_r` (stejny postup jako
`_kovatchev_r` v tests/test_glucose_stats.py) + rucni sanity hodnoty.
"""
import math
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from services import glucose_stats as gs


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


# ── zrcadlovy referencni vypocet rizika jednoho cteni ────────────────────────
def _f_r(bg_mmol: float) -> tuple:
    """f = 1.509 × (ln(BG_mg)^1.084 − 5.381); r = 10 × f². Vraci (f, r)."""
    bg_mg = bg_mmol * 18.0  # jedna konstanta (majitel 27. 10. 2026)
    f = 1.509 * ((math.log(bg_mg) ** 1.084) - 5.381)
    return f, 10 * (f ** 2)


def _day_rows(day: date, values: list) -> list:
    """Cteni v 10:00+ UTC (= 12:00+ Praha v lete) — cely den jednoznacne
    v JEDNOM prazskem dni, zadny pulnocni presah."""
    base = datetime(day.year, day.month, day.day, 10, 0, tzinfo=timezone.utc)
    return [SimpleNamespace(timestamp=base + timedelta(minutes=5 * i), value=v)
            for i, v in enumerate(values)]


def _expected_day_sum(values: list) -> float:
    """LR_den + HR_den zrcadlove: max r pres f<0 a max r pres f>0 (0 kdyz chybi)."""
    lr = 0.0
    hr = 0.0
    for v in values:
        f, r = _f_r(v)
        if f < 0:
            lr = max(lr, r)
        elif f > 0:
            hr = max(hr, r)
    return lr + hr


# ═════════════════════════════════════════════════════════════════════════════
# Hodnota ADRR — rucne overeny vypocet
# ═════════════════════════════════════════════════════════════════════════════

def test_adrr_hand_computed_two_days():
    """Den 1: [3.0, 10.0, 6.0] → LR=r(3.0)≈18.42 (f(6.0)<0, ale mensi),
    HR=r(10.0)≈7.75 → soucet ≈26.17.
    Den 2: [5.0, 15.0, 7.0] → LR=r(5.0)≈1.71, HR=r(15.0)≈27.02 → ≈28.73.
    ADRR = prumer ≈ 27.45 (rucni sanity ±0.15)."""
    day1 = [3.0, 10.0, 6.0]
    day2 = [5.0, 15.0, 7.0]
    rows = _day_rows(date(2026, 7, 13), day1) + _day_rows(date(2026, 7, 14), day2)

    res = gs.adrr(rows)

    expected = round((_expected_day_sum(day1) + _expected_day_sum(day2)) / 2, 2)
    assert res["adrr"] == pytest.approx(expected, abs=1e-9)
    assert res["adrr"] == pytest.approx(27.45, abs=0.15)   # rucni sanity
    assert res["n_days"] == 2
    assert res["category"] == "stredni"                    # 20 <= 27.45 < 40


def test_adrr_daily_max_not_average():
    """ADRR bere denni MAXIMA, ne prumery: pridani mnoha neutralnich cteni
    (6.2 mmol/L ≈ nulove riziko) NESMI hodnotu rozredit (LBGI/HBGI by ano)."""
    # >=3 cteni/den (Kovatchev guard); 6.2 mmol/L ≈ nulove riziko, tj. jen
    # doplnuje pocet, denni max hypo/hyper riziko nemeni.
    core = [3.0, 15.0, 6.2]
    diluted = core + [6.2] * 50
    rows_core = _day_rows(date(2026, 7, 13), core)
    rows_diluted = _day_rows(date(2026, 7, 14), diluted)
    res_core = gs.adrr(rows_core)
    res_diluted = gs.adrr(rows_diluted)
    # f(6.2) je tesne pod nulou → r(6.2) < r(3.0), denni max se nezmeni
    assert res_core["adrr"] == pytest.approx(res_diluted["adrr"], abs=0.01)


# ═════════════════════════════════════════════════════════════════════════════
# Kategorie dle publikovanych prahu (nizke <20 / stredni 20-40 / vysoke >=40)
# ═════════════════════════════════════════════════════════════════════════════

def test_adrr_category_nizke():
    """Stabilni dny [5.5, 7.5, 6.5] → denni soucet ≈1.7 << 20 → nizke."""
    rows = (_day_rows(date(2026, 7, 13), [5.5, 7.5, 6.5])
            + _day_rows(date(2026, 7, 14), [5.5, 7.5, 6.5]))
    res = gs.adrr(rows)
    assert res["adrr"] < 20
    assert res["category"] == "nizke"


def test_adrr_category_vysoke():
    """Rozkymacene dny [3.0, 20.0, 6.0] → r(3.0)≈18.4 + r(20.0)≈47.9 ≈ 66
    >= 40 → vysoke."""
    rows = (_day_rows(date(2026, 7, 13), [3.0, 20.0, 6.0])
            + _day_rows(date(2026, 7, 14), [3.0, 20.0, 6.0]))
    res = gs.adrr(rows)
    assert res["adrr"] == pytest.approx(66.4, abs=0.5)     # rucni sanity
    assert res["adrr"] >= 40
    assert res["category"] == "vysoke"


# ═════════════════════════════════════════════════════════════════════════════
# Guardy: min. 3 cteni/den, prazske dny, prazdny vstup
# ═════════════════════════════════════════════════════════════════════════════

def test_day_with_fewer_than_3_readings_excluded():
    """Den s < 3 ctenimi se do ADRR nepocita (Kovatchev 2006: >=3/den)."""
    rows = (_day_rows(date(2026, 7, 13), [3.0, 10.0, 6.0])     # 3 cteni → OK
            + _day_rows(date(2026, 7, 14), [2.5, 18.0]))       # 2 cteni → ven
    res = gs.adrr(rows)
    assert res["n_days"] == 1
    assert res["adrr"] == pytest.approx(
        round(_expected_day_sum([3.0, 10.0, 6.0]), 2), abs=1e-9)


def test_adrr_groups_by_prague_day_not_utc():
    """3 cteni v jednom UTC dni (21:00/21:30/23:30 UTC 15.7.) se v Praze
    rozpadnou na 23:00+23:30 (15.7.) a 01:30 (16.7.) → ZADNY prazsky den
    nema >= 3 cteni → adrr None. Pod UTC by vysel 1 den."""
    base = date(2026, 7, 15)
    rows = [
        SimpleNamespace(timestamp=datetime(base.year, base.month, base.day, 21, 0,
                                           tzinfo=timezone.utc), value=3.0),
        SimpleNamespace(timestamp=datetime(base.year, base.month, base.day, 21, 30,
                                           tzinfo=timezone.utc), value=10.0),
        SimpleNamespace(timestamp=datetime(base.year, base.month, base.day, 23, 30,
                                           tzinfo=timezone.utc), value=6.0),
    ]
    res = gs.adrr(rows)
    assert res == {"adrr": None, "n_days": 0, "category": None}


def test_adrr_empty_input():
    assert gs.adrr([]) == {"adrr": None, "n_days": 0, "category": None}


# ═════════════════════════════════════════════════════════════════════════════
# LBGI/HBGI se prepracovanim ADRR NEZMENILY (stejna cisla jako pred opravou)
# ═════════════════════════════════════════════════════════════════════════════

def test_lbgi_hbgi_values_unchanged_by_adrr_rework():
    """Stejne rucne overene ocekavani jako v tests/test_glucose_stats.py —
    LBGI = rl(2.0)/10, HBGI = 9×rh(10.0)/10 pro [2.0] + [10.0]*9."""
    values = [2.0] + [10.0] * 9
    lbgi, hbgi = gs.calculate_lbgi_hbgi(values)
    f_low, r_low = _f_r(2.0)
    f_high, r_high = _f_r(10.0)
    assert f_low < 0 and f_high > 0
    assert lbgi == pytest.approx(round(r_low / 10, 2), abs=1e-9)
    assert hbgi == pytest.approx(round(9 * r_high / 10, 2), abs=1e-9)
