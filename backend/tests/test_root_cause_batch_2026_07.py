"""AUDIT-FIX 2026-07 (kap. 2.5): batch-load hypo/TAR root-cause (byte-stable).

Per-event SQL dotazy v `_add_tar_root_cause` / `_add_hypo_root_cause` byly
nahrazeny prefetchem + bisect parovanim v pameti. Byte-stabilita je zajistena
KONSTRUKCI (stejna okna vcetne/vyjma hranic, stejne poradi pravidel) a zde
dolozena:
  1. fuzz ekvivalenci bisect pomocniku (_rc_nearest/_rc_count_between/slice)
     proti brute-force replice SQL semantiky,
  2. scenarovymi testy obou funkci pres FakeDb (jedno pravidlo = jeden test).

Bez PostgreSQL:
    python -m pytest tests/test_root_cause_batch_2026_07.py -q --noconftest
"""
import asyncio
import random
from datetime import datetime, timedelta, timezone

import pytest

from routers.export_report import (
    _add_hypo_root_cause,
    _add_tar_root_cause,
    _rc_count_between,
    _rc_nearest,
    _rc_slice_incl,
    _rc_slice_left_incl,
)


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


BASE = datetime(2026, 7, 10, 0, 0, tzinfo=timezone.utc)


def _ts(minutes):
    return BASE + timedelta(minutes=minutes)


def _run(coro):
    return asyncio.run(coro)


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class FakeDb:
    """Vraci pripravene FakeResult v poradi volani db.execute()."""

    def __init__(self, results):
        self._results = list(results)
        self.calls = 0

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepripravil dost FakeResult"
        self.calls += 1
        return FakeResult(self._results.pop(0))


# ═════════════════════════════════════════════════════════════════════════════
# 1. Fuzz ekvivalence bisect pomocniku proti brute-force SQL semantice
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("seed", range(30))
def test_rc_nearest_equals_bruteforce(seed):
    """_rc_nearest == "ORDER BY abs(ts-target) LIMIT 1" v okne, remiza->drivejsi."""
    rng = random.Random(seed)
    rows = sorted(
        [(_ts(rng.randint(0, 2000)), round(rng.uniform(1, 20), 3))
         for _ in range(rng.randint(0, 50))],
        key=lambda r: r[0])
    ts_list = [r[0] for r in rows]
    for _ in range(25):
        target = _ts(rng.randint(-100, 2100) + rng.choice([0, 0.5]))
        max_s = rng.choice([300.0, 450.0, 600.0, 3600.0])
        cand = [r for r in rows
                if abs((r[0] - target).total_seconds()) <= max_s]
        expected = (min(cand, key=lambda r: (abs((r[0] - target).total_seconds()), r[0]))
                    if cand else None)
        assert _rc_nearest(ts_list, rows, target, max_s) == expected


@pytest.mark.parametrize("seed", range(30))
def test_rc_count_and_slices_equal_bruteforce(seed):
    """Okna [lo,hi) a [lo,hi] presne replikuji SQL >=/</<= vcetne hranic."""
    rng = random.Random(100 + seed)
    rows = sorted(
        [(_ts(rng.randint(0, 2000)), rng.randint(0, 100))
         for _ in range(rng.randint(0, 60))],
        key=lambda r: r[0])
    ts_list = [r[0] for r in rows]
    for _ in range(25):
        a, b = sorted((rng.randint(-50, 2050), rng.randint(-50, 2050)))
        lo, hi = _ts(a), _ts(b)
        assert _rc_count_between(ts_list, lo, hi) == \
            len([t for t in ts_list if lo <= t < hi])
        assert _rc_slice_left_incl(ts_list, rows, lo, hi) == \
            [r for r in rows if lo <= r[0] < hi]
        assert _rc_slice_incl(ts_list, rows, lo, hi) == \
            [r for r in rows if lo <= r[0] <= hi]


def test_rc_nearest_boundary_inclusive_and_tie():
    rows = [(_ts(0), 1.0), (_ts(10), 2.0)]
    ts_list = [r[0] for r in rows]
    # presne na hranici okna -> VCETNE (jako SQL >= / <=)
    assert _rc_nearest(ts_list, rows, _ts(17.5), 450.0) == (_ts(10), 2.0)
    # tesne za hranici -> None
    assert _rc_nearest(ts_list, rows, _ts(17.51), 450.0) is None
    # remiza (presne mezi) -> drivejsi zaznam
    assert _rc_nearest(ts_list, rows, _ts(5), 3600.0) == (_ts(0), 1.0)


# ═════════════════════════════════════════════════════════════════════════════
# 2. Scenare _add_tar_root_cause
# 🟡 B20.5 (3. 10. 2026; změna existujícího testu k potvrzení): pořadí prefetch
#    je nově jídla (čas, název, sacharidy, meal_id), dávky, stres, IOB; pak
#    podmíněně pizza příznak a historie U/10 g. Hypo dotaz zmizel — „po hypu"
#    = hypo epizoda B20.1 z řady CGM (`cgm_rows`). Jídlo se hledá 0–4 h PŘED
#    začátkem (B31.2). Kategorie jsou souvislosti, ne verdikty (B20.5).
# ═════════════════════════════════════════════════════════════════════════════

def _tar_db(meals=(), doses=(), stress=(), iob=(), extra=()):
    return FakeDb([list(meals), list(doses), list(stress),
                   list(iob), *[list(e) for e in extra]])


def _tar_event(start_min=12 * 60):
    return {"start": _ts(start_min).isoformat(), "hour": 12}


def test_tar_no_events_makes_no_queries():
    db = FakeDb([])
    _run(_add_tar_root_cause([], db, 1, [], {"detected": False}))
    assert db.calls == 0


def test_tar_missed_bolus():
    # 🟡 B20.5: jídlo −10 min (dřív +10 min — jídlo PO začátku se nově nehledá),
    # „Vynechany bolus" → „Bez zapsane davky", 5 → 4 dotazy.
    ev = _tar_event()
    db = _tar_db(meals=[(_ts(12 * 60 - 10), "obed", None, None)])  # bez davky
    _run(_add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Bez zapsane davky"
    assert ev["souvislost"]["bez_davky"] is True
    assert db.calls == 4  # jen prefetch, zadny median ani pizza


def test_tar_late_bolus():
    # 🟡 B20.5: „Pozdni bolus (+30 min po jidle)" → „Davka po jidle" + údaj.
    ev = _tar_event()
    meal_t = _ts(12 * 60 - 30)
    db = _tar_db(meals=[(meal_t, "obed", None, None)],
                 doses=[(meal_t + timedelta(minutes=30), 6.0)])
    _run(_add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Davka po jidle"
    assert ev["souvislost"]["davka_po_jidle_min"] == 30
    assert ev["bolus_timing_min"] == 30


def test_tar_underdose_median_cached_across_events():
    """🟡 B20.5: menší dávka jen po přepočtu na 10 g sacharidů; cache: 2 epizody
    se stejným jídlem = jen 1 dotaz na historii."""
    ev1 = {"start": _ts(12 * 60).isoformat(), "hour": 12}
    ev2 = {"start": _ts(18 * 60).isoformat(), "hour": 18}
    m1, m2 = _ts(12 * 60 - 10), _ts(18 * 60 - 10)
    db = _tar_db(
        meals=[(m1, "pizza", 60.0, None), (m2, "pizza", 60.0, None)],
        doses=[(m1, 3.0), (m2, 3.0)],  # 0,5 U / 10 g
        extra=[[(1, 60.0, 6.0), (2, 60.0, 6.0), (3, 60.0, 6.0)]],  # median 1,0 U / 10 g
    )
    _run(_add_tar_root_cause([ev1, ev2], db, 1, [], {"detected": False}))
    assert ev1["root_cause"] == "Mensi davka nez obvykle"
    assert ev2["root_cause"] == "Mensi davka nez obvykle"
    assert ev1["souvislost"]["u_na_10g"] == 0.5
    assert ev1["souvislost"]["obvykle_u_na_10g"] == 1.0
    assert db.calls == 5  # 4 prefetch + 1 historie (cache hit pro ev2)


def test_tar_rebound_after_hypo():
    # 🟡 B20.5: „Rebound po hypoglykemii" (3 čtení < 3,9 v DB) → „Po hypu"
    # = hypo epizoda B20.1 (≥ 15 min < 3,9) skončila do 3 h před začátkem.
    from types import SimpleNamespace
    ev = _tar_event()
    cgm = ([SimpleNamespace(timestamp=_ts(12 * 60 - 120 + 5 * i), value=3.4)
            for i in range(5)]
           + [SimpleNamespace(timestamp=_ts(12 * 60 - 95 + 5 * i), value=6.0)
              for i in range(19)])
    db = _tar_db()
    _run(_add_tar_root_cause([ev], db, 1, cgm, {"detected": False}))
    assert ev["root_cause"] == "Po hypu"
    assert ev["souvislost"]["po_hypu_cas"]


def test_tar_stress_cortisol():
    # 🟡 B20.5: „Stres (kortizol)" → „Stres (Garmin)" (bez mechanismu).
    ev = _tar_event()
    stress = [(_ts(12 * 60 - 30), 75), (_ts(12 * 60 - 20), 65)]  # avg 70 > 60
    db = _tar_db(stress=stress)
    _run(_add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Stres (Garmin)"
    assert ev["souvislost"]["stres_prumer"] == 70


def test_tar_dawn_phenomenon():
    # 🟡 B20.5: „Dawn fenomen" → „Ranni vzestup".
    ev = {"start": _ts(3 * 60).isoformat(), "hour": 5}  # 05:00 lokalne
    db = _tar_db()
    _run(_add_tar_root_cause([ev], db, 1, [], {"detected": True}))
    assert ev["root_cause"] == "Ranni vzestup"


def test_tar_stress_window_excludes_start():
    """Okno stresu je [start-60min, start) — cteni PRESNE na startu se nepocita."""
    ev = _tar_event()
    stress = [(_ts(12 * 60), 100)]  # presne na startu -> mimo okno
    db = _tar_db(stress=stress)
    _run(_add_tar_root_cause([ev], db, 1, [], {"detected": False}))
    assert ev["root_cause"] == "Nezjistena"


# ═════════════════════════════════════════════════════════════════════════════
# 3. Scenare _add_hypo_root_cause (poradi prefetch: jidla, rapid, CGM-2h, HR)
# ═════════════════════════════════════════════════════════════════════════════

def _hypo_db(meals=(), rapid=(), cgm2h=(), hr=()):
    return FakeDb([[(m,) for m in meals], [(r,) for r in rapid],
                   list(cgm2h), list(hr)])


def _hypo_event(start_min=12 * 60, iob=None, nocturnal=False):
    return {"start": _ts(start_min).isoformat(), "iob_2h_before": iob,
            "nocturnal": nocturnal}


def test_hypo_no_events_makes_no_queries():
    db = FakeDb([])
    _run(_add_hypo_root_cause([], db, 1, 2.0))
    assert db.calls == 0


def test_hypo_stacking():
    ev = _hypo_event(iob=4.5)  # > threshold*2 (2.0*2)
    db = _hypo_db(rapid=[_ts(12 * 60 - 30)])
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Stacking"
    assert db.calls == 4


def test_hypo_exercise_sustained_hr():
    ev = _hypo_event(iob=0.2)
    hr = [(_ts(12 * 60 - 90), 110), (_ts(12 * 60 - 60), 115),
          (_ts(12 * 60 - 40), 120)]  # 3x >100, elevace 90 min pred hypo
    db = _hypo_db(hr=hr)
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Fyzicka zatez"
    assert ev["hr_elevation_start_min"] == 90
    assert ev["avg_hr_2h_before"] == 115.0


def test_hypo_big_bolus():
    ev = _hypo_event(iob=3.0)  # > threshold, jidlo pred 2h
    db = _hypo_db(meals=[_ts(12 * 60 - 120)])
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Velky bolus"


def test_hypo_basal_nocturnal():
    ev = _hypo_event(start_min=2 * 60, iob=0.2, nocturnal=True)
    db = _hypo_db()
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Bazalni preucinek"


def test_hypo_tail_effect():
    ev = _hypo_event(iob=1.5)  # 1.0 <= iob <= threshold, jidlo pred 4h
    db = _hypo_db(meals=[_ts(12 * 60 - 240)])
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Tail efekt"


def test_hypo_overcorrection_with_cgm_2h():
    # iob 2.5 > 1.0; jidlo pred 5h (Velky bolus nechyti, Tail: iob>threshold ne)
    # 🟡 B24.4 (3. 10. 2026; změna existujícího testu k potvrzení): parametr
    # `avg_isf` (záloha 0,85) zmizel — ISF jen z odhadu `isf_service`
    # (`isf_pro_udalost`); bez ISF se pravidlo nepoužije
    # (test_b24_report_vstupy_2026_10_03::test_bez_isf_pravidlo_se_nepouzije_2026_10_03).
    ev = _hypo_event(iob=2.5)
    cgm2h = [(_ts(12 * 60 - 120), 4.5)]  # presne v bode -2h
    db = _hypo_db(meals=[_ts(12 * 60 - 300)], cgm2h=cgm2h)
    _run(_add_hypo_root_cause([ev], db, 1, 2.0, isf_pro_udalost=lambda e: 0.85))
    # 2.5 * 0.85 = 2.125 > (4.5 - 3.9) -> Overcorrection
    assert ev["root_cause"] == "Overcorrection"
    assert ev["cgm_2h_before"] == 4.5


def test_hypo_prolonged_fasting_if():
    # 08:00 lokalne (leto: 06:00 UTC), iob 0.5, jidlo pred 11h
    ev = _hypo_event(start_min=6 * 60, iob=0.5)
    db = _hypo_db(meals=[_ts(6 * 60 - 11 * 60)])
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Prodlouzene lacneni (IF)"


def test_hypo_unknown_and_null_cgm2h():
    ev = _hypo_event(iob=None)
    db = _hypo_db()
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["root_cause"] == "Nezjistena"
    assert ev["cgm_2h_before"] is None
    assert ev["avg_hr_2h_before"] is None


def test_hypo_cgm2h_nearest_within_450s_only():
    """CGM cteni 8 min od bodu -2h je mimo okno +-7,5 min -> None."""
    ev = _hypo_event(iob=None)
    cgm2h = [(_ts(12 * 60 - 120 - 8), 5.0)]
    db = _hypo_db(cgm2h=cgm2h)
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    assert ev["cgm_2h_before"] is None
    # a cteni presne 7,5 min od bodu -2h se pouzije (hranice vcetne)
    ev2 = _hypo_event(iob=None)
    cgm2h2 = [(_ts(12 * 60 - 120 - 7.5), 5.25)]
    db2 = _hypo_db(cgm2h=cgm2h2)
    _run(_add_hypo_root_cause([ev2], db2, 1, 2.0))
    assert ev2["cgm_2h_before"] == 5.25


def test_hypo_last_meal_unbounded_lookback():
    """Posledni jidlo muze byt dny zpet — prefetch nema dolni mez."""
    ev = _hypo_event(start_min=6 * 60, iob=0.5)
    db = _hypo_db(meals=[_ts(6 * 60 - 3 * 24 * 60)])  # jidlo pred 3 dny
    _run(_add_hypo_root_cause([ev], db, 1, 2.0))
    # >10h od jidla + rano + nizky IOB -> IF pravidlo se aktivuje
    assert ev["root_cause"] == "Prodlouzene lacneni (IF)"
