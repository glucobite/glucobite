"""AUDIT-FIX 2026-07 (kap. 2.7): DST-safe hranice obdobi reportu.

`period_from` se pocita ve WALL-CLOCK prazskem case (N kalendarnich dni zpet,
replace na pulnoc) a az pak prevadi na UTC — misto puvodniho
`period_to - timedelta(days=N)` (pevnych N*24 h), ktere v tydnu se zmenou
casu (brezen/rijen) nepadlo na prazskou pulnoc.

Overena data prechodu DST v Europe/Prague pro rok 2026:
  - jarni (CET -> CEST, +1h -> +2h): nedele 2026-03-29 02:00
  - podzimni (CEST -> CET):          nedele 2026-10-25 03:00

Spousteni bez DB:
    python -m pytest tests/test_report_period_dst_2026_07.py -q --noconftest
"""
from datetime import datetime, timedelta, timezone

import pytest

from routers.export_report import REPORT_TZ, prague_period_start, to_local


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _local_midnight(y, m, d) -> datetime:
    return datetime(y, m, d, 0, 0, 0, tzinfo=REPORT_TZ)


def _is_prague_midnight(dt_utc: datetime) -> bool:
    lt = to_local(dt_utc)
    return (lt.hour, lt.minute, lt.second, lt.microsecond) == (0, 0, 0, 0)


# -- sanity: zoneinfo zna prechody 2026 --------------------------------------
def test_zoneinfo_dst_transitions_2026():
    # den pred jarnim prechodem = CET (+1h), den po = CEST (+2h)
    assert _local_midnight(2026, 3, 28).utcoffset() == timedelta(hours=1)
    assert _local_midnight(2026, 3, 30).utcoffset() == timedelta(hours=2)
    # den pred podzimnim = CEST (+2h), den po = CET (+1h)
    assert _local_midnight(2026, 10, 24).utcoffset() == timedelta(hours=2)
    assert _local_midnight(2026, 10, 26).utcoffset() == timedelta(hours=1)


# -- bezny tyden (bez DST): identicke s puvodnim vypoctem ---------------------
def test_no_dst_week_equals_fixed_24h_arithmetic():
    period_to_local = _local_midnight(2026, 7, 16)
    period_to_utc = period_to_local.astimezone(timezone.utc)
    for days in (7, 14, 30):
        got = prague_period_start(period_to_local, days)
        assert got == period_to_utc - timedelta(days=days)  # stejne jako drive
        assert _is_prague_midnight(got)
        assert to_local(got).date() == (period_to_local.date()
                                        - timedelta(days=days))


# -- BREZEN: jarni prechod (23h den) ------------------------------------------
def test_spring_forward_march_2026():
    # report konci po prechodu (1.4. pulnoc CEST), zacina pred nim (CET)
    period_to_local = _local_midnight(2026, 4, 1)
    assert period_to_local.utcoffset() == timedelta(hours=2)
    period_to_utc = period_to_local.astimezone(timezone.utc)

    got = prague_period_start(period_to_local, 7)

    # spravne: pulnoc 25.3. CET (+1h) -> obdobi ma v UTC 7*24 - 1 = 167 h
    assert _is_prague_midnight(got)
    assert to_local(got).date() == datetime(2026, 3, 25).date()
    assert to_local(got).utcoffset() == timedelta(hours=1)
    assert period_to_utc - got == timedelta(hours=7 * 24 - 1)

    # dukaz puvodni chyby: pevnych N*24h NEpada na prazskou pulnoc
    buggy = period_to_utc - timedelta(days=7)
    assert not _is_prague_midnight(buggy)
    assert to_local(buggy).hour == 23  # 24.3. 23:00 lokalne


# -- RIJEN: podzimni prechod (25h den) ----------------------------------------
def test_fall_back_october_2026():
    period_to_local = _local_midnight(2026, 10, 28)
    assert period_to_local.utcoffset() == timedelta(hours=1)
    period_to_utc = period_to_local.astimezone(timezone.utc)

    got = prague_period_start(period_to_local, 7)

    # spravne: pulnoc 21.10. CEST (+2h) -> obdobi ma v UTC 7*24 + 1 = 169 h
    assert _is_prague_midnight(got)
    assert to_local(got).date() == datetime(2026, 10, 21).date()
    assert to_local(got).utcoffset() == timedelta(hours=2)
    assert period_to_utc - got == timedelta(hours=7 * 24 + 1)

    # dukaz puvodni chyby: pevnych N*24h -> 01:00 lokalne
    buggy = period_to_utc - timedelta(days=7)
    assert not _is_prague_midnight(buggy)
    assert to_local(buggy).hour == 1


# -- pojistka: vstup nemusi byt presne pulnoc ---------------------------------
def test_non_midnight_input_is_normalized():
    noon = datetime(2026, 3, 31, 12, 30, 45, 123, tzinfo=REPORT_TZ)
    got = prague_period_start(noon, 3)
    assert _is_prague_midnight(got)
    assert to_local(got).date() == datetime(2026, 3, 28).date()


# -- invariant pro navazujici vypocty (wellness, denni profily) ---------------
@pytest.mark.parametrize("y,m,d,days", [
    (2026, 4, 1, 7), (2026, 4, 2, 14), (2026, 10, 28, 7),
    (2026, 10, 30, 30), (2026, 7, 16, 14),
])
def test_local_day_count_matches_days(y, m, d, days):
    """Pocet KALENDARNICH prazskych dni v obdobi je vzdy presne `days`."""
    period_to_local = _local_midnight(y, m, d)
    got_local = to_local(prague_period_start(period_to_local, days))
    n = 0
    cur = got_local
    while cur < period_to_local:
        cur = cur + timedelta(days=1)  # wall-clock krok
        n += 1
    assert n == days
