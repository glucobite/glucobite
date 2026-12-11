"""AUDIT-FIX 2026-07 (kap. 2.6): calc_wellness_scores — prazska pulnoc
+ sensor-only CGM filtr.

Co se MENI (a proc je to zamer):
  1. Denni okna byla UTC pulnoc -> cteni po 22:00/23:00 UTC (zima/leto)
     padala do spatneho dne; denni TIR nesedelo na hlavicku reportu.
     Nyni dny [prazska pulnoc, dalsi prazska pulnoc).
  2. CGM dotaz nefiltroval manualni glukometr/kalibrace -> jine TIR nez
     hlavni vypocet (CGM_SENSOR_ONLY). Nyni filtr shodny s hlavickou.

⚠️ PREPSANO 2026-08-28 — proc, at to nikdo neprepise zpatky
--------------------------------------------------------
Tenhle modul byl DLOUHODOBE CERVENY (5 padu na
``AttributeError: 'tuple' object has no attribute 'timestamp'``,
``routers/export_report.py:1785``) a v backlogu se u nej psalo „produkce je
v poradku, rozbita je jen pojistka". **To tvrzeni bylo tentokrat pravdive** —
overeno primo proti PostgreSQL v ``tests/test_wellness_db_2026_08.py``.

Pricina padu: v 7/2026 se ``calc_wellness_scores`` prepsala kvuli N+1
(PERF-FIX) — misto DVOU dotazu NA KAZDY DEN dela **jeden RANGE dotaz** na
zdroj a dny si bucketuje v pameti podle ``to_local(row.timestamp).date()``.
CGM dotaz proto vybira ``(value, timestamp)``, ne jen ``value``. Falesna DB
v testu ale porad vracela **jednoprvkove tuply ``(5.0,)``** a testy porad
pocitaly statementy „per den". Testovaly tedy IMPLEMENTACI, ktera uz rok
neexistuje.

⛔ Kdyz tenhle soubor zase zcervena, NENI to duvod ho vypnout: bud se rozesla
falesna DB s dotazem v kodu (pak srovnej ``select(...)`` v obou), nebo se
opravdu rozbilo bucketovani dnu. Rozhodne pomuze DB varianta vedle.

DB vrstva je mockovana (RoutingFakeDb) — testy overuji PRIMO bind parametry
a WHERE klauzule SQL dotazu + bucketovani vysledku do prazskych dnu.
Bez PostgreSQL:
    python -m pytest tests/test_wellness_prague_2026_07.py -q --noconftest
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from routers.export_report import (
    REPORT_TZ,
    calc_wellness_scores,
    prague_period_start,
    to_local,
)


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


class _CgmRow:
    """Nahrada za ``sqlalchemy.Row`` z ``select(value, timestamp)``.

    ⚠️ Musi mit TYTEZ atributy jako sloupce v dotazu — presne na tomhle se
    puvodni verze testu rozesla s produkci (vracela ``(5.0,)``)."""

    __slots__ = ("value", "timestamp")

    def __init__(self, value, timestamp):
        self.value = value
        self.timestamp = timestamp


class _GarminRow:
    """Nahrada za ``Row`` z ``select(body_battery, stress, timestamp)``."""

    __slots__ = ("body_battery", "stress", "timestamp")

    def __init__(self, body_battery, stress, timestamp):
        self.body_battery = body_battery
        self.stress = stress
        self.timestamp = timestamp


class FakeResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class RoutingFakeDb:
    """Routuje dotazy podle tabulky, zaznamenava statementy pro inspekci.

    Od PERF-FIXu 7/2026 padne na kazdy zdroj **jeden** RANGE dotaz za cele
    obdobi (drive dva dotazy na kazdy den), takze `cgm_rows` / `garmin_rows`
    jsou ploche seznamy radku, ne seznam dnu.
    """

    def __init__(self, cgm_rows, garmin_rows=None):
        self._cgm = list(cgm_rows)
        self._garmin = list(garmin_rows) if garmin_rows is not None else []
        self.cgm_stmts = []
        self.garmin_stmts = []

    async def execute(self, stmt):
        s = str(stmt)
        if "glucose_readings" in s:
            self.cgm_stmts.append(stmt)
            return FakeResult(self._cgm)
        if "garmin_realtime_readings" in s:
            self.garmin_stmts.append(stmt)
            return FakeResult(self._garmin)
        raise AssertionError(f"Neocekavany dotaz: {s[:120]}")


def _dt_params(stmt):
    """Datetime bind parametry statementu (bool neni datetime — safe)."""
    vals = [v for v in stmt.compile().params.values()
            if isinstance(v, datetime)]
    return sorted(vals)


def _run(coro):
    return asyncio.run(coro)


def _period(y, m, d, days):
    """period_from/period_to jako v endpointu (M215 + kap. 2.7)."""
    _to_local = datetime(y, m, d, tzinfo=REPORT_TZ)
    return prague_period_start(_to_local, days), _to_local.astimezone(timezone.utc)


def _cgm_at(y, m, d, hh, mm=0, value=5.0):
    """CGM cteni v UTC (tak, jak prijde z TIMESTAMPTZ sloupce)."""
    return _CgmRow(value, datetime(y, m, d, hh, mm, tzinfo=timezone.utc))


# == 1. Denni buckety = prazske pulnoci (leto, UTC+2) =========================
def test_days_are_bucketed_by_prague_midnight_summer():
    """⭐ Regrese, kvuli ktere oprava vznikla: cteni ve 23:30 UTC patri do
    NASLEDUJICIHO prazskeho dne (01:30 letniho casu), ne do toho UTC."""
    period_from, period_to = _period(2026, 7, 16, 3)
    rows = [
        _cgm_at(2026, 7, 13, 10),          # 12:00 Praha → 13. 7.
        _cgm_at(2026, 7, 13, 23, 30),      # 01:30 Praha 14. 7. → 14. 7. (!)
        _cgm_at(2026, 7, 14, 10),          # 14. 7.
        _cgm_at(2026, 7, 14, 22, 30),      # 00:30 Praha 15. 7. → 15. 7. (!)
    ]
    db = RoutingFakeDb(cgm_rows=rows)
    scores = _run(calc_wellness_scores(1, db, period_from, period_to))

    assert [s["date"] for s in scores] == ["2026-07-13", "2026-07-14",
                                           "2026-07-15"]
    # ⛔ PERF-FIX 7/2026: JEDEN range dotaz na zdroj, ne dotaz na kazdy den.
    assert len(db.cgm_stmts) == 1
    assert len(db.garmin_stmts) == 1


# == 2. Hranice RANGE dotazu jsou prazske pulnoci (leto) ======================
def test_range_query_bounds_are_prague_midnights():
    period_from, period_to = _period(2026, 7, 16, 3)
    db = RoutingFakeDb(cgm_rows=[_cgm_at(2026, 7, 13, 10)])
    _run(calc_wellness_scores(1, db, period_from, period_to))

    lo, hi = _dt_params(db.cgm_stmts[0])
    assert to_local(lo).hour == 0 and to_local(lo).minute == 0
    assert to_local(lo).date() == datetime(2026, 7, 13).date()
    assert to_local(hi).hour == 0
    assert to_local(hi).date() == datetime(2026, 7, 16).date()
    # ...cili v UTC 22:00 predchoziho dne (leto) — presne ten posun, ktery
    # driv posilal nocni cteni do spatneho dne.
    assert lo.astimezone(timezone.utc).hour == 22


# == 3. DST tyden: obdobi 3 kalendarnich dnu ma v UTC jen 71 h ================
def test_window_and_buckets_across_spring_dst():
    period_from, period_to = _period(2026, 3, 31, 3)  # 28.–30. 3., 29. 3. = DST
    rows = [
        _cgm_at(2026, 3, 28, 12),
        _cgm_at(2026, 3, 29, 1, 30),   # 03:30 CEST → porad 29. 3.
        _cgm_at(2026, 3, 30, 12),
    ]
    db = RoutingFakeDb(cgm_rows=rows)
    scores = _run(calc_wellness_scores(1, db, period_from, period_to))

    lo, hi = _dt_params(db.cgm_stmts[0])
    assert to_local(lo).hour == 0 and to_local(hi).hour == 0
    # 3 KALENDARNI dny pres jarni zmenu casu = 71 h (ne 72) — wall-clock okno.
    # ⚠️ Prevod do UTC je nutny: odecteni dvou aware datetimu se STEJNYM
    # tzinfo objektem Python dela NAIVNE (dokumentovane chovani) → dalo by 72 h.
    _span_h = ((hi.astimezone(timezone.utc) - lo.astimezone(timezone.utc))
               .total_seconds() / 3600)
    assert _span_h == 71.0
    assert [s["date"] for s in scores] == ["2026-03-28", "2026-03-29",
                                           "2026-03-30"]


# == 4. Sensor-only filtr v CGM dotazu (konzistence s hlavnim TIR) ===========
def test_cgm_query_filters_manual_and_calibration():
    period_from, period_to = _period(2026, 7, 16, 1)
    db = RoutingFakeDb(cgm_rows=[_cgm_at(2026, 7, 15, 10)])
    _run(calc_wellness_scores(1, db, period_from, period_to))

    stmt = db.cgm_stmts[0]
    sql = str(stmt)
    # ⚠️ 2026-08-28: filtr se mezitim zobecnil ze `source != 'manual'` na
    # `source NOT IN (...)` (CGM_SENSOR_ONLY + segmenty vlastnictvi zdroje).
    # Puvodni test to nezachytil, protoze padal uz o par radku vys.
    assert "source NOT IN" in sql, "chybi filtr na zdroj (manual)"
    assert "is_calibration" in sql, "chybi filtr is_calibration == False"
    assert "is_deleted" in sql, "chybi filtr is_deleted == False"
    assert "quality_flag" in sql, "chybi CGM guard (quality_flag)"
    params = stmt.compile().params
    _strs = [v for v in params.values() if isinstance(v, str)]
    _lists = [v for v in params.values() if isinstance(v, (list, tuple))]
    assert "manual" in _strs or any("manual" in list(v) for v in _lists)
    # Garminovy dotaz zustava NEfiltrovany (neni CGM)
    g_sql = str(db.garmin_stmts[0])
    assert "source" not in g_sql and "is_calibration" not in g_sql


# == 5. Vypocet score na znamych datech (formule beze zmeny) =================
def test_score_formula_unchanged():
    period_from, period_to = _period(2026, 7, 16, 1)
    # 8x v cili + 2x hypo (<3.9) -> tir 80 %, hypo 20 %
    # ⭐ N3 / CL-NEW-04 (28. 9. 2026): den se vyhodnotí jen při pokrytí CGM
    # ≥ 70 % ⇒ STEJNÝ poměr 80 : 20, ale na celém dni (224 + 56 = 280 měření
    # po 5 min od pražské půlnoci = 97 % pokrytí). Vzorec se nemění.
    _day = datetime(2026, 7, 15, 10, tzinfo=timezone.utc)
    _pulnoc = datetime(2026, 7, 15, tzinfo=REPORT_TZ)
    rows = [_CgmRow(5.0, _pulnoc + timedelta(minutes=5 * i)) for i in range(224)]
    rows += [_CgmRow(3.5, _pulnoc + timedelta(minutes=5 * (224 + i))) for i in range(56)]
    garmin = [_GarminRow(80, 20, _day), _GarminRow(60, 40, _day)]
    db = RoutingFakeDb(cgm_rows=rows, garmin_rows=garmin)
    scores = _run(calc_wellness_scores(1, db, period_from, period_to))

    assert len(scores) == 1
    s = scores[0]
    assert s["tir_pct"] == 80.0
    # tir_sc = min(40, 80/70*40)=40; hypo_sc = max(0, 30-20*7.5)=0
    # bb_sc = min(20, 70/100*20)=14; st_sc = max(0, 10-30/10)=7 -> 61
    assert s["score"] == 61
    assert s["is_red_flag"] is True  # hypo_pct 20 % > 5


def test_day_without_data_is_skipped():
    period_from, period_to = _period(2026, 7, 16, 2)
    # data jen pro 15. 7.; 14. 7. je prazdny → vypadne uplne
    db = RoutingFakeDb(cgm_rows=[_cgm_at(2026, 7, 15, 10)])
    scores = _run(calc_wellness_scores(1, db, period_from, period_to))
    assert [s["date"] for s in scores] == ["2026-07-15"]


# == 6. is_red_flag musi byt BOOL, ne prazdny seznam =========================
def test_red_flag_is_always_bool():
    """`tir < 50 or hypo > 5 or (bbv and mean(bbv) < 25)` vracelo pri
    CHYBEJICICH Garmin datech prazdny SEZNAM misto False (Python vraci
    posledni operand). Do JSON to slo jako `[]` — pravdivostne spravne, typove
    ne, a kazdy prisnejsi konzument (mobil/HTML sablona) na tom muze uklouznout.
    """
    period_from, period_to = _period(2026, 7, 16, 1)
    _day = datetime(2026, 7, 15, 10, tzinfo=timezone.utc)
    rows = [_CgmRow(5.5, _day + timedelta(minutes=5 * i)) for i in range(10)]
    db = RoutingFakeDb(cgm_rows=rows)  # zadna Garmin data
    scores = _run(calc_wellness_scores(1, db, period_from, period_to))

    assert scores[0]["is_red_flag"] is False
