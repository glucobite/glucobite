"""AUDIT-FIX 2026-07 (kap. 1 timezone): analyzy dle denni doby v reportu
pocitaji z PRAZSKEHO casu (Europe/Prague), ne z UTC.

Testy NEVYZADUJI PostgreSQL — DB vrstva je mockovana (FakeDb/FakeResult)
a session-scoped PG fixture `setup_schema` z conftest.py je pro tento
modul prepsana no-op verzi (stejny vzor jako tests/test_glucose_stats.py).

Klicova data (overeno rucne):
  - LETO (CEST = UTC+2):  2026-07-15 23:30 UTC = 2026-07-16 01:30 Praha
      2026-07-15 = streda (weekday 2), 2026-07-16 = ctvrtek (weekday 3)
  - ZIMA (CET = UTC+1):   2026-01-15 23:30 UTC = 2026-01-16 00:30 Praha
      2026-01-15 = ctvrtek (weekday 3), 2026-01-16 = patek (weekday 4)

Pokryva akceptacni kriteria ulohy 1.1: heatmapa 7x24, nocni okno 22-06
(noc/den blok + night safety), nalacno 02-05, AGP slot, dawn okna,
detect_hypo_events nocturnal/hour — pro letni i zimni datum (DST).
+ uloha 1.2: denni TIR bucket (/statistics/daily-tir) dle prazskeho data,
sjednoceny s reportem.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers.export_report import (
    _agp_block_index,
    _calc_block_stats,
    _calc_fasting_stats,
    _calc_heatmap,
    _calc_night_safety,
    detect_dawn_phenomenon,
    detect_hypo_events,
    to_local,
)
from routers.statistics import _prague_day_str


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


# ── pomocnici ─────────────────────────────────────────────────────────────────
def _r(ts: datetime, value: float) -> SimpleNamespace:
    return SimpleNamespace(timestamp=ts, value=value)


def _utc(y, m, d, hh, mm=0) -> datetime:
    return datetime(y, m, d, hh, mm, tzinfo=timezone.utc)


class FakeResult:
    def __init__(self, fetchall=None):
        self._fetchall = fetchall if fetchall is not None else []

    def fetchall(self):
        return list(self._fetchall)


class FakeDb:
    """Vraci pripravene FakeResult v poradi volani db.execute()."""

    def __init__(self, results):
        self._results = list(results)

    async def execute(self, *args, **kwargs):
        assert self._results, "Test nepripravil dost FakeResult pro db.execute()"
        return self._results.pop(0)


# ═════════════════════════════════════════════════════════════════════════════
# Heatmapa 7×24 — den v tydnu i hodina z prazskeho casu
# ═════════════════════════════════════════════════════════════════════════════

def _heatmap_cell(hm: dict, wd: int, h: int) -> dict:
    return next(c for c in hm["grid"] if c["weekday"] == wd and c["hour"] == h)


def test_heatmap_prague_cell_summer():
    """23:30 UTC ve stredu 15.7. = 01:30 CTVRTEK v Praze (leto, +2 h)."""
    rows = [_r(_utc(2026, 7, 15, 23, 30), 6.0),
            _r(_utc(2026, 7, 15, 23, 35), 6.2),
            _r(_utc(2026, 7, 15, 23, 40), 6.4)]
    hm = _calc_heatmap(rows)
    assert _heatmap_cell(hm, 3, 1)["count"] == 3      # ctvrtek 01h Praha
    assert _heatmap_cell(hm, 2, 23)["count"] == 0     # NE streda 23h UTC


def test_heatmap_prague_cell_winter_dst():
    """23:30 UTC ve ctvrtek 15.1. = 00:30 PATEK v Praze (zima, +1 h)."""
    rows = [_r(_utc(2026, 1, 15, 23, 30), 6.0),
            _r(_utc(2026, 1, 15, 23, 35), 6.2)]
    hm = _calc_heatmap(rows)
    assert _heatmap_cell(hm, 4, 0)["count"] == 2      # patek 00h Praha
    assert _heatmap_cell(hm, 3, 23)["count"] == 0     # NE ctvrtek 23h UTC


# ═════════════════════════════════════════════════════════════════════════════
# Nocni okno 22-06 — noc/den blok (_calc_block_stats) + night safety
# ═════════════════════════════════════════════════════════════════════════════

def test_night_block_uses_prague_hour_summer():
    """20:30 UTC = 22:30 Praha (leto) → patri do NOCI 22-06; pod UTC by nepatrilo."""
    rows = [_r(_utc(2026, 7, 15, 20, 30), 5.0),   # 22:30 Praha → noc
            _r(_utc(2026, 7, 15, 12, 0), 7.0)]    # 14:00 Praha → den
    night = _calc_block_stats(rows, 22, 6)
    day = _calc_block_stats(rows, 6, 22)
    assert night["reading_count"] == 1
    assert night["avg_cgm"] == 5.0
    assert day["reading_count"] == 1
    assert day["avg_cgm"] == 7.0


def test_night_block_uses_prague_hour_winter_dst():
    """21:30 UTC = 22:30 Praha (zima, +1) → noc; 05:30 UTC = 06:30 Praha → uz den."""
    rows = [_r(_utc(2026, 1, 15, 21, 30), 4.5),   # 22:30 Praha → noc
            _r(_utc(2026, 1, 15, 5, 30), 8.0)]    # 06:30 Praha → den (UTC 5h by byla noc!)
    night = _calc_block_stats(rows, 22, 6)
    assert night["reading_count"] == 1
    assert night["avg_cgm"] == 4.5


def test_night_safety_prague_window():
    """min_cgm nocni bezpecnosti bere jen prazske nocni okno."""
    from services import denni_okna
    rows = [_r(_utc(2026, 7, 15, 20, 30), 4.2),   # 22:30 Praha → pozdni vecer
            _r(_utc(2026, 7, 15, 12, 0), 3.5)]    # 14:00 Praha → den (nizsi, ale mimo okno)
    # 🟡 B20.2 (3. 10. 2026; změna existujícího testu k potvrzení): dřív jedno
    # okno „noc 22–06" ⇒ 22:30 = noc (min 4,2). Nově noc = 00:00–05:59 a 22:30
    # patří do POZDNÍHO VEČERA (22:00–23:59) ⇒ min 4,2 je tam; noc je bez dat.
    ns = _calc_night_safety(rows, rapid_doses=[], okno=denni_okna.POZDNI_VECER)
    assert ns["min_cgm"] == 4.2
    assert _calc_night_safety(rows, rapid_doses=[])["min_cgm"] is None


# ═════════════════════════════════════════════════════════════════════════════
# Nalacno 02-05 — prazska hodina + prazsky denni klic (async, FakeDb)
# ═════════════════════════════════════════════════════════════════════════════

async def test_fasting_window_uses_prague_hour():
    """01:30 UTC (leto) = 03:30 Praha → V okne nalacno 02-05.
    04:30 UTC = 06:30 Praha → MIMO okno (pod UTC by bylo naopak)."""
    rows = []
    vals_in = [5.0, 5.2, 5.4]
    for i, v in enumerate(vals_in):       # 3 dny v okne (Praha 03:30)
        rows.append(_r(_utc(2026, 7, 13 + i, 1, 30), v))
    for i in range(3):                    # 3 dny mimo okno (Praha 06:30)
        rows.append(_r(_utc(2026, 7, 13 + i, 4, 30), 9.0))
    db = FakeDb([FakeResult(fetchall=[]),   # meal_events
                 FakeResult(fetchall=[])])  # iob_timeline
    res = await _calc_fasting_stats(
        1, db, rows, [],
        period_from=_utc(2026, 7, 12, 22), period_to=_utc(2026, 7, 16, 22),
        avg_tdd=0.0)
    assert res["days_with_fasting_data"] == 3
    # median dennich medianu z hodnot V OKNE (5.0/5.2/5.4), NE z 9.0
    assert res["median_fasting_cgm"] == 5.2
    assert res["avg_fasting_cgm"] == 5.2


# ═════════════════════════════════════════════════════════════════════════════
# AGP slot — 5min index z prazskeho casu (leto i zima)
# ═════════════════════════════════════════════════════════════════════════════

def test_agp_slot_prague_summer():
    """23:30 UTC = 01:30 Praha (leto) → slot 18 (01:30), NE 282 (23:30)."""
    assert _agp_block_index(_utc(2026, 7, 15, 23, 30)) == (1 * 60 + 30) // 5
    assert _agp_block_index(_utc(2026, 7, 15, 23, 30)) != (23 * 60 + 30) // 5


def test_agp_slot_prague_winter_dst():
    """23:30 UTC = 00:30 Praha (zima) → slot 6 (00:30)."""
    assert _agp_block_index(_utc(2026, 1, 15, 23, 30)) == (0 * 60 + 30) // 5


# ═════════════════════════════════════════════════════════════════════════════
# detect_hypo_events — nocturnal + hour z prazske hodiny
# ═════════════════════════════════════════════════════════════════════════════

def test_hypo_event_nocturnal_prague_summer():
    """Hypo 22:00-22:20 UTC (leto) = 00:00-00:20 Praha → NOCNI (h=0);
    pod UTC (h=22) by nocturnal bylo False."""
    rows = [_r(_utc(2026, 7, 15, 22, 0) + timedelta(minutes=5 * i), 3.5)
            for i in range(5)]
    rows.append(_r(_utc(2026, 7, 15, 22, 25), 5.0))   # recovery uzavre epizodu
    events = detect_hypo_events(rows)
    assert len(events) == 1
    assert events[0]["hour"] == 0
    assert events[0]["nocturnal"] is True
    assert events[0]["start_local"] == "00:00"


def test_hypo_event_nocturnal_prague_winter_dst():
    """Hypo 23:30-23:50 UTC (zima) = 00:30-00:50 Praha → NOCNI (h=0)."""
    rows = [_r(_utc(2026, 1, 15, 23, 30) + timedelta(minutes=5 * i), 3.4)
            for i in range(5)]
    rows.append(_r(_utc(2026, 1, 15, 23, 55), 5.0))
    events = detect_hypo_events(rows)
    assert len(events) == 1
    assert events[0]["hour"] == 0
    assert events[0]["nocturnal"] is True


# ═════════════════════════════════════════════════════════════════════════════
# Dawn fenomen — okna 02-04 / 04-08 z prazske hodiny
# ═════════════════════════════════════════════════════════════════════════════

def test_dawn_windows_prague_summer():
    """00:30 UTC = 02:30 Praha → baseline; 03:00 UTC = 05:00 Praha → dawn.
    Pod UTC by baseline byla prazdna → detected False i pri vzestupu."""
    rows = [_r(_utc(2026, 7, 16, 0, 30), 5.0),    # 02:30 Praha → baseline
            _r(_utc(2026, 7, 16, 3, 0), 7.0)]     # 05:00 Praha → dawn
    res = detect_dawn_phenomenon(rows)
    assert res["baseline"] == 5.0
    assert res["dawn_avg"] == 7.0
    assert res["detected"] is True                # rise 2.0 > 1.5


# ═════════════════════════════════════════════════════════════════════════════
# Uloha 1.2 — denni TIR bucket dle prazskeho data + soulad s reportem
# ═════════════════════════════════════════════════════════════════════════════

def test_daily_tir_prague_bucket_summer():
    """Cteni 23:30 UTC 15.7. patri do prazskeho dne 16.7. (leto +2 h)."""
    assert _prague_day_str(_utc(2026, 7, 15, 23, 30)) == "2026-07-16"


def test_daily_tir_prague_bucket_winter_dst():
    """Cteni 23:30 UTC 15.1. patri do prazskeho dne 16.1. (zima +1 h)."""
    assert _prague_day_str(_utc(2026, 1, 15, 23, 30)) == "2026-01-16"


def test_daily_tir_midday_stays_same_day():
    assert _prague_day_str(_utc(2026, 7, 15, 12, 0)) == "2026-07-15"


def test_daily_tir_aligned_with_report_to_local():
    """Statistiky (/daily-tir) a report (to_local) bucketuji do STEJNEHO dne."""
    for ts in [_utc(2026, 7, 15, 23, 30), _utc(2026, 1, 15, 23, 30),
               _utc(2026, 7, 15, 21, 59), _utc(2026, 3, 29, 0, 30),
               _utc(2026, 10, 25, 0, 30)]:
        assert _prague_day_str(ts) == to_local(ts).date().isoformat()
