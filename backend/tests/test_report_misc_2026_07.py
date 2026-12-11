"""AUDIT-FIX 2026-07 — drobne reportove opravy:
  - kap. 4.3: tdd_kg_interp — normativni pasmo dospely DM1 0,5-0,7 U/kg/den
    (drive 0,4-0,7; hodnoty 0,40-0,49 se nove oznacuji "nizka")
  - kap. 2.8: _sleep_morning_window — ranni okno 06-10 v PRAZSKEM case
    (drive UTC -> v lete se realne merilo 08-12 lokalne)
  - kap. 5.1: _build_rescue_section — samostatna sekce Lecba hypoglykemie
    (pocty, odhad gramu z pseudojednotek, rozlozeni dne, rebound rate)

Bez PostgreSQL:
    python -m pytest tests/test_report_misc_2026_07.py -q --noconftest
"""
import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers.export_report import (
    _build_rescue_section,
    _sleep_morning_window,
    tdd_kg_interp,
    to_local,
)


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _run(coro):
    return asyncio.run(coro)


# ═════════════════════════════════════════════════════════════════════════════
# kap. 4.3 — TDD/kg normativni pasmo 0,5-0,7 U/kg/den
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("value,expected", [
    (0.30, "nízká"),
    (0.49, "nízká"),   # drive "norma" (pasmo zacinalo na 0,4) — zamer zmeny
    (0.50, "norma"),   # dolni mez vcetne
    (0.60, "norma"),
    (0.70, "norma"),   # horni mez vcetne
    (0.71, "vysoká"),
    (1.10, "vysoká"),
])
def test_tdd_kg_interp_band(value, expected):
    assert tdd_kg_interp(value) == expected


# ═════════════════════════════════════════════════════════════════════════════
# kap. 2.8 — ranni okno 06-10 v prazskem case (DST-aware)
# ═════════════════════════════════════════════════════════════════════════════

def test_sleep_morning_window_summer_cest():
    ms, me = _sleep_morning_window(date(2026, 7, 16))
    # wall-clock 06:00-10:00 Praha
    assert (to_local(ms).hour, to_local(ms).minute) == (6, 0)
    assert (to_local(me).hour, to_local(me).minute) == (10, 0)
    # leto (CEST = UTC+2): 04:00-08:00 UTC — drive se merilo 06-10 UTC
    assert ms.astimezone(timezone.utc).hour == 4
    assert me.astimezone(timezone.utc).hour == 8
    assert me - ms == timedelta(hours=4)


def test_sleep_morning_window_winter_cet():
    ms, me = _sleep_morning_window(date(2026, 1, 15))
    assert (to_local(ms).hour, to_local(ms).minute) == (6, 0)
    # zima (CET = UTC+1): 05:00-09:00 UTC
    assert ms.astimezone(timezone.utc).hour == 5
    assert me.astimezone(timezone.utc).hour == 9
    assert me - ms == timedelta(hours=4)


# ═════════════════════════════════════════════════════════════════════════════
# kap. 5.1 — rescue sekce (FakeDb; poradi dotazu: rescue_events, meal_events)
# ═════════════════════════════════════════════════════════════════════════════

class ScalarsResult:
    def __init__(self, items):
        self._items = items

    def scalars(self):
        return self

    def all(self):
        return list(self._items)

    def fetchall(self):
        return list(self._items)


class FakeDb:
    def __init__(self, results):
        self._results = list(results)
        self.calls = 0

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepripravil dost výsledku"
        self.calls += 1
        return ScalarsResult(self._results.pop(0))


BASE = datetime(2026, 7, 10, 0, 0, tzinfo=timezone.utc)  # 02:00 Praha (CEST)


def _t(minutes):
    return BASE + timedelta(minutes=minutes)


def _cgm(minutes, value):
    return SimpleNamespace(timestamp=_t(minutes), value=value)


def _rescue(minutes, amount, unit_type, note=None):
    return SimpleNamespace(timestamp=_t(minutes), amount=amount,
                           unit_type=unit_type, note=note)


def test_rescue_section_empty_hides():
    db = FakeDb([[]])
    out = _run(_build_rescue_section(db, 1, _t(0), _t(14 * 24 * 60), []))
    assert out == {"count": 0}
    assert db.calls == 1  # meal dotaz se pri 0 udalostech nespousti


def test_rescue_section_full_scenario():
    # udalost A: 03:00 Praha (01:00 UTC = +60 min), 2 kostky,
    #   CGM pred -5 min (3.4), po lecbe max 12.0 -> rebound, bez jidla
    # udalost B: 14:00 Praha (12:00 UTC = +720 min), 1.5 lzicky,
    #   CGM pred -30 min (mimo 20min okno -> None), po lecbe max 8.0,
    #   jidlo +60 min -> po jidle +-2h
    rescues = [_rescue(60, 2.0, "kostky"), _rescue(720, 1.5, "lžičky")]
    meals = [(_t(780),)]
    cgm_rows = [
        _cgm(55, 3.4),    # 5 min pred A
        _cgm(90, 12.0),   # 30 min po A -> rebound
        _cgm(690, 5.0),   # 30 min pred B (mimo okno "CGM pred")
        _cgm(750, 8.0),   # 30 min po B -> bez reboundu
    ]
    db = FakeDb([rescues, meals])
    out = _run(_build_rescue_section(db, 1, _t(0), _t(14 * 24 * 60), cgm_rows))

    assert out["count"] == 2
    assert out["n_with_amount"] == 2
    assert out["total_units"] == 3.5
    assert out["total_g_est"] == 17.5           # 3.5 j. * 5 g
    assert out["avg_g_est"] == 8.8              # 17.5 / 2
    assert out["time_of_day"] == {"noc": 1, "rano": 0,
                                  "odpoledne": 1, "vecer": 0}
    assert out["rebound_count"] == 1
    assert out["rebound_evaluable"] == 2
    assert out["rebound_rate_pct"] == 50.0

    ev_a, ev_b = out["events"]
    assert ev_a["cgm_before"] == 3.4
    assert ev_a["after_meal_2h"] is False
    assert ev_a["rebound"] is True
    assert ev_a["grams_est"] == 10.0
    assert ev_b["cgm_before"] is None           # 30 min stare cteni se nebere
    assert ev_b["after_meal_2h"] is True
    assert ev_b["rebound"] is False
    assert ev_b["grams_est"] == 7.5
    # cas v tabulce je prazsky (01:00 UTC -> 03:00 CEST)
    assert ev_a["datetime_local"].endswith("03:00")
    assert db.calls == 2


def test_rescue_section_no_post_cgm_not_evaluable():
    """Udalost bez CGM v naslednem 2h okne nevstupuje do rebound rate."""
    rescues = [_rescue(60, 1.0, "kostky")]
    db = FakeDb([rescues, []])
    out = _run(_build_rescue_section(db, 1, _t(0), _t(14 * 24 * 60),
                                     [_cgm(55, 3.4)]))
    assert out["rebound_evaluable"] == 0
    assert out["rebound_rate_pct"] is None
    assert out["events"][0]["rebound"] is None


def test_rescue_section_amount_none_excluded_from_totals():
    rescues = [_rescue(60, None, None), _rescue(120, 2.0, "kostky")]
    db = FakeDb([rescues, []])
    out = _run(_build_rescue_section(db, 1, _t(0), _t(14 * 24 * 60), []))
    assert out["count"] == 2
    assert out["n_with_amount"] == 1
    assert out["total_g_est"] == 10.0
    assert out["avg_g_est"] == 10.0
    assert out["events"][0]["grams_est"] is None
