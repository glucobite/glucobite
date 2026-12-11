"""PERF-FIX 2026-07: rovnocennost cistych funkci po odstraneni O(n^2) smycek
v routers/export_report.py.

Overuje BYTE-STABILITU dvou refaktoru (report se srovnava napric verzemi):
  * FIX 3 — `_calc_conga`: puvodni vnoreny zpetny sken nahrazen bisectem nad
    predpocitanym seznamem timestampu (sdilenym pres 3 CONGA volani).
  * FIX 2 — `_calc_eating_window`: puvodni per-pozdni-den rescan CELEHO cgm
    pole (`for r in cgm_rows`) pro nocni okno [D 22:00, (D+1) 04:00) nahrazen
    jednim predpoctem lokalnich casu + O(1) lookupem v dictu klicovanem
    prazskym datem noci.

ORAKULUM = PUVODNI algoritmus zkopirovany 1:1 z git HEAD (pred perf-fixem):
  - `_orig_conga` = puvodni `_calc_conga` telo (commit zavedeni CONGA),
  - `_orig_night_vals` = puvodni nocni sken uvnitr `_calc_eating_window`
    (HEAD verze okna [22:00, 04:00) na instantech pres astimezone).
Assertujeme NEW == OLD na vice fixturach vc. hranicnich pripadu (prazdna,
jeden den, DST-ovske casy jaro/podzim, husta data, presne hranice okna).

Testy NEVYZADUJI PostgreSQL (no-op setup_schema override — jako test_adrr.py).
Spusteni:  python -m pytest tests/test_perf_conga_eating_2026_07.py -q
"""
import statistics as pystats
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

from routers.export_report import _calc_conga, _calc_eating_window

_TZ = ZoneInfo("Europe/Prague")


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


# ═════════════════════════════════════════════════════════════════════════════
# ORAKULA — puvodni algoritmy zkopirovane 1:1 z git HEAD (pred perf-fixem)
# ═════════════════════════════════════════════════════════════════════════════

def _orig_conga(cgm_rows: list, n_hours: int) -> dict:
    """PUVODNI `_calc_conga` (O(n^2) zpetny sken) — verbatim z git historie."""
    n_minutes = n_hours * 60
    diffs = []
    for i in range(len(cgm_rows)):
        ts_i = cgm_rows[i].timestamp
        val_i = cgm_rows[i].value
        best = None
        for j in range(i - 1, -1, -1):
            ts_j = cgm_rows[j].timestamp
            diff_min = (ts_i - ts_j).total_seconds() / 60
            if diff_min > n_minutes + 7.5:
                break
            if abs(diff_min - n_minutes) <= 7.5:
                best = cgm_rows[j].value
                break
        if best is not None:
            diffs.append(val_i - best)
    if len(diffs) < 10:
        return {"conga_value": None, "n_pairs": len(diffs)}
    return {"conga_value": round(pystats.stdev(diffs), 3), "n_pairs": len(diffs)}


def _orig_night_vals(cgm_rows: list, date_key) -> list:
    """PUVODNI nocni sken z `_calc_eating_window` (HEAD) — okno
    [D 22:00, (D+1) 04:00) na instantech pres astimezone."""
    next_day = date_key + timedelta(days=1)
    night_start = datetime(date_key.year, date_key.month, date_key.day, 22, 0, tzinfo=_TZ)
    night_end = datetime(next_day.year, next_day.month, next_day.day, 4, 0, tzinfo=_TZ)
    night_vals = []
    for r in cgm_rows:
        rts = r.timestamp
        if rts.tzinfo is None:
            rts = rts.replace(tzinfo=timezone.utc)
        local_rts = rts.astimezone(_TZ)
        if night_start <= local_rts < night_end:
            night_vals.append(r.value)
    return night_vals


def _orig_late_hyper_pct(meal_times: list, cgm_rows: list):
    """PUVODNI vypocet `late_meal_night_hyper_pct` (HEAD): pro kazdy pozdni den
    (last_meal > 19:00) sken puvodniho okna → hyper flag → procenta."""
    from collections import defaultdict
    if not meal_times:
        return None
    day_hours: dict = defaultdict(list)
    for ts in meal_times:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        local_ts = ts.astimezone(_TZ)
        day_hours[local_ts.date()].append(local_ts.hour + local_ts.minute / 60.0)
    late_day_hyper_results = []
    for date_key in sorted(day_hours.keys()):
        last_h = max(day_hours[date_key])
        if last_h > 19.0:
            night_vals = _orig_night_vals(cgm_rows, date_key)
            if len(night_vals) >= 3:
                avg_night = sum(night_vals) / len(night_vals)
                max_night = max(night_vals)
                late_day_hyper_results.append(avg_night > 9.0 or max_night > 11.0)
    if not late_day_hyper_results:
        return None
    return round(sum(1 for x in late_day_hyper_results if x)
                 / len(late_day_hyper_results) * 100, 1)


# ── generatory in-memory CGM radku ───────────────────────────────────────────

def _row(ts, val):
    return SimpleNamespace(timestamp=ts, value=val)


def _series(start_utc: datetime, step_min: float, vals: list) -> list:
    """CGM radky od start_utc s krokem step_min minut, hodnoty vals."""
    return [_row(start_utc + timedelta(minutes=step_min * i), v)
            for i, v in enumerate(vals)]


def _meal(ts):
    return ts


# ═════════════════════════════════════════════════════════════════════════════
# FIX 3 — _calc_conga: NEW == OLD
# ═════════════════════════════════════════════════════════════════════════════

def _assert_conga_equiv(rows: list):
    """Sdileny ts_list (jako v produkci) → 3 CONGA volani; new == old pro n=1,2,4."""
    ts_list = [r.timestamp for r in rows]
    for n in (1, 2, 4):
        new = _calc_conga(rows, n, ts_list=ts_list)
        old = _orig_conga(rows, n)
        assert new == old, f"CONGA(n={n}) mismatch: new={new} old={old}"
        # ts_list=None cesta (bez sdileni) musi dat identicky vysledek
        new_noshare = _calc_conga(rows, n)
        assert new_noshare == old


def test_conga_empty():
    _assert_conga_equiv([])


def test_conga_single_row():
    base = datetime(2026, 7, 13, 10, 0, tzinfo=timezone.utc)
    _assert_conga_equiv([_row(base, 6.0)])


def test_conga_below_10_pairs_returns_none():
    """< 10 paru → conga_value None u obou (n_pairs identicky)."""
    base = datetime(2026, 7, 13, 10, 0, tzinfo=timezone.utc)
    # 5 radku po 60 min → pro n=1 vznikne 4 paru (< 10) → None
    rows = _series(base, 60, [5.0, 6.0, 7.0, 8.0, 9.0])
    _assert_conga_equiv(rows)


def test_conga_dense_5min_one_day():
    """Husta 5-min data (288 bodu / den) — hlavni realny scenar."""
    base = datetime(2026, 7, 13, 0, 0, tzinfo=timezone.utc)
    vals = [6.0 + 3.0 * ((i % 24) / 24.0) for i in range(288)]
    _assert_conga_equiv(_series(base, 5, vals))


def test_conga_alternating_values():
    """Ostre kolisajici hodnoty — nenulova SD, nekonstantni diffs."""
    base = datetime(2026, 7, 13, 8, 0, tzinfo=timezone.utc)
    vals = [4.0 if i % 2 == 0 else 12.0 for i in range(120)]
    _assert_conga_equiv(_series(base, 5, vals))


def test_conga_irregular_gaps():
    """Nepravidelne mezery (senzor vypadky) — hranice okna +/-7.5 min klicova."""
    base = datetime(2026, 7, 13, 6, 0, tzinfo=timezone.utc)
    rows = []
    t = base
    steps = [5, 5, 55, 5, 60, 5, 5, 5, 65, 62, 58, 5, 5, 5, 5, 63, 5, 5, 5, 5]
    v = 5.0
    for i, s in enumerate(steps * 3):
        rows.append(_row(t, v))
        v = 5.0 + (i % 7)
        t = t + timedelta(minutes=s)
    _assert_conga_equiv(rows)


def test_conga_exact_window_boundaries():
    """Radky presne na hranicich okna n*60 +/- 7.5 min pro n=1
    (52.5 / 60 / 67.5 min diff) — overuje shodne tie-break i inkluzi hranic."""
    base = datetime(2026, 7, 13, 12, 0, tzinfo=timezone.utc)
    # partner presne na dolni (52.5), stredni (60), horni (67.5) hranici
    offsets_min = [0, 52.5, 60, 67.5, 120, 172.5, 180, 187.5, 240,
                   292.5, 300, 307.5, 360, 412.5, 420, 427.5]
    rows = [_row(base + timedelta(minutes=o), 5.0 + (i % 5))
            for i, o in enumerate(offsets_min)]
    rows.sort(key=lambda r: r.timestamp)
    _assert_conga_equiv(rows)


def test_conga_dst_autumn_times():
    """Data pres podzimni DST fold (Praha 2026-10-25 03:00→02:00). Instanty
    v UTC, zadny problem s wall-clock — new/old ctou tytez ts."""
    base = datetime(2026, 10, 25, 0, 0, tzinfo=timezone.utc)  # kolem DST
    vals = [6.0 + (i % 11) * 0.5 for i in range(200)]
    _assert_conga_equiv(_series(base, 5, vals))


def test_conga_dst_spring_times():
    """Data pres jarni DST gap (Praha 2026-03-29 02:00→03:00)."""
    base = datetime(2026, 3, 29, 0, 0, tzinfo=timezone.utc)
    vals = [7.0 + (i % 9) * 0.4 for i in range(200)]
    _assert_conga_equiv(_series(base, 5, vals))


def test_conga_multi_day_span():
    """Vice dni souvisle — potvrzuje, ze bisect na indexy < i drzi j<i tie-break."""
    base = datetime(2026, 7, 10, 0, 0, tzinfo=timezone.utc)
    vals = [5.0 + 4.0 * ((i % 288) / 288.0) for i in range(288 * 4)]
    _assert_conga_equiv(_series(base, 5, vals))


# ═════════════════════════════════════════════════════════════════════════════
# FIX 2 — _calc_eating_window: nocni bucketing NEW == OLD
# ═════════════════════════════════════════════════════════════════════════════

def _late_hyper_from_result(res):
    return res.get("late_meal_night_hyper_pct")


def test_eating_empty_meals():
    """Prazdna jidla → days_with_data 0 (obe cesty)."""
    res = _calc_eating_window([], [])
    assert res == {"days_with_data": 0}


def _breakfast(day_utc_date) -> datetime:
    """Snidane 07:00 UTC (09:00 Praha leto / 08:00 zima) daneho dne — zajisti
    avg_first != None, cimz obchazime PRE-EXISTUJICI (mimo perf-fix) pad log
    radku `EATING_WINDOW_DEBUG` na `{avg_first:.2f}` kdyz je None. Snidane je
    mimo nocni okno 22-04, takze na late_meal_night_hyper_pct NEMA vliv a
    predava se STEJNE realne funkci i oraklu."""
    return datetime(day_utc_date.year, day_utc_date.month, day_utc_date.day,
                    7, 0, tzinfo=timezone.utc)


def test_eating_single_late_day_no_night_data():
    """Jeden pozdni den bez nocnich CGM → hyper_pct None (nemeni se)."""
    # snidane + pozdni jidlo 20:00 Praha (18:00 UTC leto) dne 13.7.
    late = datetime(2026, 7, 13, 18, 0, tzinfo=timezone.utc)
    meals = [_breakfast(late.date()), late]
    res = _calc_eating_window(meals, [])
    assert _late_hyper_from_result(res) is None
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, [])


def test_eating_late_day_with_night_hyper():
    """Pozdni jidlo + husta nocni data s hyperem → hyper_pct == oracle."""
    # snidane + jidlo 21:00 Praha (19:00 UTC leto), 13.7.
    late = datetime(2026, 7, 13, 19, 0, tzinfo=timezone.utc)
    meals = [_breakfast(late.date()), late]
    # nocni CGM 22:00-04:00 Praha = 20:00 UTC .. 02:00 UTC (leto)
    night = _series(datetime(2026, 7, 13, 20, 0, tzinfo=timezone.utc), 5,
                    [11.5] * 60)  # avg > 9 → hyper True
    res = _calc_eating_window(meals, night)
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, night)
    assert _late_hyper_from_result(res) == 100.0


def test_eating_late_day_night_in_range():
    """Pozdni jidlo, nocni CGM v normě → hyper False, pct == oracle."""
    late = datetime(2026, 7, 13, 19, 0, tzinfo=timezone.utc)
    meals = [_breakfast(late.date()), late]
    night = _series(datetime(2026, 7, 13, 20, 0, tzinfo=timezone.utc), 5,
                    [6.0] * 60)
    res = _calc_eating_window(meals, night)
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, night)
    assert _late_hyper_from_result(res) == 0.0


def test_eating_boundary_exact_2200_and_0400():
    """Cteni presne na 22:00 (in) a 04:00 (out) hranici — bucketing == instant
    okno [22:00, 04:00). 22:00 patri noci, 04:00 uz NE."""
    # snidane + pozdni jidlo (20:30 Praha), 13.7.
    late = datetime(2026, 7, 13, 18, 30, tzinfo=timezone.utc)
    meals = [_breakfast(late.date()), late]
    # Praha leto = UTC+2: 22:00 Praha = 20:00 UTC; 04:00(+1) Praha = 02:00(+1) UTC
    rows = [
        _row(datetime(2026, 7, 13, 20, 0, tzinfo=timezone.utc), 12.0),   # 22:00 Praha IN
        _row(datetime(2026, 7, 13, 23, 0, tzinfo=timezone.utc), 12.0),   # 01:00 Praha IN
        _row(datetime(2026, 7, 14, 1, 59, tzinfo=timezone.utc), 12.0),   # 03:59 Praha IN
        _row(datetime(2026, 7, 14, 2, 0, tzinfo=timezone.utc), 3.0),     # 04:00 Praha OUT
    ]
    res = _calc_eating_window(meals, rows)
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, rows)


def test_eating_multi_late_days_mixed():
    """Vice pozdnich dnu, ruzne noci (hyper/ne), + husta data → pct == oracle."""
    meals = []
    rows = []
    for d in range(5):
        late = datetime(2026, 7, 10 + d, 19, 0, tzinfo=timezone.utc)  # 21:00 Praha
        meals.append(_breakfast(late.date()))
        meals.append(late)
        # sude dny hyper (11.0), liche v normě (6.0)
        val = 11.0 if d % 2 == 0 else 6.0
        rows += _series(datetime(2026, 7, 10 + d, 20, 0, tzinfo=timezone.utc), 5,
                        [val] * 60)
    res = _calc_eating_window(meals, rows)
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, rows)


def test_eating_night_readings_spill_previous_day():
    """Cteni s hodinou < 4 patri noci PREDCHOZIHO dne (D-1) — kriticka cast
    bucketingu. Pozdni jidlo 13.7. 21:00, nocni data az po pulnoci 14.7. brzy rano."""
    late = datetime(2026, 7, 13, 19, 0, tzinfo=timezone.utc)  # 21:00 Praha 13.7.
    meals = [_breakfast(late.date()), late]
    # data 00:30-03:30 Praha 14.7. (22:30 UTC 13.7 .. 01:30 UTC 14.7) → noc 13.7.
    rows = _series(datetime(2026, 7, 13, 22, 30, tzinfo=timezone.utc), 10,
                   [10.5] * 18)
    res = _calc_eating_window(meals, rows)
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, rows)


def test_eating_dst_autumn_night():
    """Pozdni jidlo pres podzimni DST noc (Praha 2026-10-24 → 25, fold 03:00).
    Okno 22:00-04:00 obsahuje fold; new/old ctou tytez UTC instanty."""
    late = datetime(2026, 10, 24, 18, 0, tzinfo=timezone.utc)  # 20:00 Praha (CEST)
    meals = [_breakfast(late.date()), late]
    # noc 24→25.10: husta data pres pulnoc a DST fold
    rows = _series(datetime(2026, 10, 24, 20, 0, tzinfo=timezone.utc), 5,
                   [10.0 + (i % 5) for i in range(90)])
    res = _calc_eating_window(meals, rows)
    assert _late_hyper_from_result(res) == _orig_late_hyper_pct(meals, rows)


def test_eating_full_result_matches_oracle_hyper():
    """Sanity: cely dict ma late_meal_night_hyper_pct shodny s oraklem pro
    smiseny realisticky vstup (naive timestampy → UTC branch)."""
    meals = [
        datetime(2026, 7, 11, 6, 30),    # naive → UTC 08:30 Praha (snidane)
        datetime(2026, 7, 11, 18, 30),   # 20:30 Praha (pozdni vecere)
        datetime(2026, 7, 12, 7, 0),
        datetime(2026, 7, 12, 19, 0),    # 21:00 Praha
    ]
    rows = (_series(datetime(2026, 7, 11, 20, 0, tzinfo=timezone.utc), 5, [11.0] * 50)
            + _series(datetime(2026, 7, 12, 20, 0, tzinfo=timezone.utc), 5, [6.5] * 50))
    res = _calc_eating_window(meals, rows)
    assert res["late_meal_night_hyper_pct"] == _orig_late_hyper_pct(meals, rows)
