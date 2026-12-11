"""AUDIT-CODEX-2 2026-07, cast D (casove zony) — cista logika BEZ DB.

Pokryva backendovou stranu nalezu D1–D5 na urovni schemat / helperu / date
matematiky (bez PostgreSQL). Endpoint + report-level regrese (D1 422 na API,
D2 vylouceni pulnocniho zaznamu z reportu) jsou v
tests/test_timezone_audit_codex2_db_2026_07.py (marker `db`).

Spousteni bez DB:
    python -m pytest tests/test_timezone_audit_codex2_2026_07.py -q --noconftest

DST prechody Europe/Prague 2026 (overeno v test_report_period_dst_2026_07.py):
  - LETO CEST = UTC+2, ZIMA CET = UTC+1.
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

import utils.time_utils as time_utils
from routers.export_report import REPORT_TZ, prague_period_start, to_local
from schemas.health_connect import HRPoint
from utils.time_utils import (
    PRAGUE_TZ,
    ensure_utc,
    prague_date_range_to_utc,
    today_prague,
)


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _utc(y, m, d, hh, mm=0, ss=0) -> datetime:
    return datetime(y, m, d, hh, mm, ss, tzinfo=timezone.utc)


# ═════════════════════════════════════════════════════════════════════════════
# D1 — Health Connect HR: AwareDatetime (naive → 422) + normalizace na UTC
# ═════════════════════════════════════════════════════════════════════════════

def test_d1_hrpoint_rejects_naive_timestamp():
    """Naive ISO (bez offsetu / Z) musi HRPoint odmitnout → API vrati 422."""
    with pytest.raises(ValidationError):
        HRPoint(timestamp="2026-07-09T06:00:00", heart_rate=70)


def test_d1_hrpoint_accepts_utc_z():
    p = HRPoint(timestamp="2026-07-09T06:00:00Z", heart_rate=70)
    assert p.timestamp.tzinfo is not None
    assert ensure_utc(p.timestamp) == _utc(2026, 7, 9, 6)


def test_d1_utc_reading_buckets_to_0800_prague_summer():
    """`2026-07-09T06:00:00Z` → v reportu (to_local) spadne do 08:00 Praha (CEST)."""
    p = HRPoint(timestamp="2026-07-09T06:00:00Z", heart_rate=70)
    lt = to_local(ensure_utc(p.timestamp))
    assert lt.strftime("%H:%M") == "08:00"
    assert lt.date().isoformat() == "2026-07-09"


def test_d1_offset_timestamp_normalizes_to_utc_then_buckets():
    """Offset `+02:00` (08:00 lokal) se normalizuje na 06:00Z a bucketuje do 08:00 Praha."""
    p = HRPoint(timestamp="2026-07-09T08:00:00+02:00", heart_rate=70)
    ts_utc = ensure_utc(p.timestamp)
    assert ts_utc == _utc(2026, 7, 9, 6)
    assert to_local(ts_utc).strftime("%H:%M") == "08:00"


def test_d1_utc_reading_buckets_to_0700_prague_winter():
    """Zima (CET +1): 06:00Z → 07:00 Praha."""
    p = HRPoint(timestamp="2026-01-09T06:00:00Z", heart_rate=70)
    assert to_local(ensure_utc(p.timestamp)).strftime("%H:%M") == "07:00"


# ═════════════════════════════════════════════════════════════════════════════
# D2 — report okno je half-open [period_from, period_to)
# ═════════════════════════════════════════════════════════════════════════════

def test_d2_period_to_is_prague_midnight():
    _today_local = datetime(2026, 7, 16, 0, 0, tzinfo=REPORT_TZ)
    period_to = _today_local.astimezone(timezone.utc)
    assert to_local(period_to).strftime("%H:%M") == "00:00"
    assert to_local(period_to).date() == date(2026, 7, 16)


def test_d2_reading_exactly_at_period_to_excluded():
    """Zaznam presne o prazske pulnoci DNESKA = prvni okamzik rozdelaneho dne →
    `< period_to` ho vylouci; zaznam 23:55 predchoziho (uzavreneho) dne zustava."""
    _today_local = datetime(2026, 7, 16, 0, 0, tzinfo=REPORT_TZ)
    period_to = _today_local.astimezone(timezone.utc)
    at_midnight = period_to                       # 16.7. 00:00 Praha
    just_before = period_to - timedelta(minutes=5)  # 15.7. 23:55 Praha
    # half-open [from, to): pulnocni ven, 23:55 dovnitr
    assert not (at_midnight < period_to)
    assert just_before < period_to
    # puvodni chyba (`<=`) by pulnocni zaznam CHYBNE zahrnula
    assert at_midnight <= period_to


def test_d2_winter_midnight_boundary():
    _today_local = datetime(2026, 1, 16, 0, 0, tzinfo=REPORT_TZ)
    period_to = _today_local.astimezone(timezone.utc)
    assert to_local(period_to).strftime("%H:%M") == "00:00"
    assert not (period_to < period_to)


# ═════════════════════════════════════════════════════════════════════════════
# D3 — prague_date_range_to_utc: prazsky DEN (ne UTC den) → UTC hranice
# ═════════════════════════════════════════════════════════════════════════════

def test_d3_prague_range_summer_cest():
    s, e = prague_date_range_to_utc(date(2026, 7, 6), date(2026, 7, 9))
    # CEST (+2): prazska pulnoc 6.7. = 5.7. 22:00Z ; 9.7. 23:59:59 = 9.7. 21:59:59Z
    assert s == _utc(2026, 7, 5, 22, 0, 0)
    assert e == _utc(2026, 7, 9, 21, 59, 59)


def test_d3_prague_range_winter_cet():
    s, e = prague_date_range_to_utc(date(2026, 1, 6), date(2026, 1, 9))
    # CET (+1): prazska pulnoc 6.1. = 5.1. 23:00Z ; 9.1. 23:59:59 = 9.1. 22:59:59Z
    assert s == _utc(2026, 1, 5, 23, 0, 0)
    assert e == _utc(2026, 1, 9, 22, 59, 59)


def test_d3_prague_range_differs_from_naive_utc_day_window():
    """Puvodni Oura HR okno `YYYY-MM-DDT00:00:00+00:00` (UTC pulnoc) NEsedi na
    prazsky den — v lete je posunute o 2 h → rozrizne prazsky den 02:00-01:59."""
    s, _ = prague_date_range_to_utc(date(2026, 7, 6), date(2026, 7, 9))
    naive_utc_day_start = _utc(2026, 7, 6, 0, 0, 0)  # stara (chybna) hranice
    assert s != naive_utc_day_start
    assert naive_utc_day_start - s == timedelta(hours=2)


# ═════════════════════════════════════════════════════════════════════════════
# D4 — Oura date-only hranice z prazskeho dne (ne UTC period_from.date())
# ═════════════════════════════════════════════════════════════════════════════

def test_d4_oura_from_date_prague_not_utc_summer():
    """period_from = UTC instant prazske pulnoci. V lete ma period_from.date()
    datum PREDCHOZIHO dne (bug) → to_local(period_from).date() to opravi."""
    _today_local = datetime(2026, 7, 16, 0, 0, tzinfo=REPORT_TZ)
    period_from = prague_period_start(_today_local, 14)  # prazska pulnoc 2.7.
    # BUG: UTC datum je 1.7. (protoze 2.7. 00:00 CEST = 1.7. 22:00Z)
    assert period_from.date() == date(2026, 7, 1)
    # FIX: prazsky prvni den obdobi = 2.7.
    assert to_local(period_from).date() == date(2026, 7, 2)
    # horni mez = dnesni prazsky den
    assert _today_local.date() == date(2026, 7, 16)


def test_d4_oura_from_date_winter_no_shift():
    """V zime (CET +1) je prazska pulnoc 23:00Z predchoziho dne → UTC datum se
    take posune → fix je potreba cely rok (jen v lete je posun vetsi)."""
    _today_local = datetime(2026, 1, 16, 0, 0, tzinfo=REPORT_TZ)
    period_from = prague_period_start(_today_local, 14)  # prazska pulnoc 2.1.
    assert period_from.date() == date(2026, 1, 1)          # UTC = 1.1. 23:00Z
    assert to_local(period_from).date() == date(2026, 1, 2)


# ═════════════════════════════════════════════════════════════════════════════
# D5 — today_prague(): prazsky kalendarni den, ne serverovy (UTC) den
# ═════════════════════════════════════════════════════════════════════════════

def test_d5_prague_date_principle_summer():
    """2026-07-08 22:30Z = 2026-07-09 00:30 Praha (CEST) → prazsky den 9.7."""
    assert _utc(2026, 7, 8, 22, 30).astimezone(PRAGUE_TZ).date() == date(2026, 7, 9)


def test_d5_prague_date_principle_winter():
    """2026-01-08 23:30Z = 2026-01-09 00:30 Praha (CET) → prazsky den 9.1."""
    assert _utc(2026, 1, 8, 23, 30).astimezone(PRAGUE_TZ).date() == date(2026, 1, 9)


def test_d5_today_prague_uses_prague_day_not_server_utc(monkeypatch):
    """Server v UTC ma cas 2026-07-08 22:30Z (date.today()==8.7.), ale prazsky
    kalendarni den uz je 9.7. → today_prague() musi vratit 9.7."""
    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            base = _utc(2026, 7, 8, 22, 30)
            return base.astimezone(tz) if tz is not None else base

    monkeypatch.setattr(time_utils, "datetime", _FrozenDatetime)
    assert today_prague() == date(2026, 7, 9)


def test_d5_today_prague_is_a_date():
    assert isinstance(today_prague(), date)
