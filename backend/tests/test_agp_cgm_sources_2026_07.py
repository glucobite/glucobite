"""NALEZ-4 (2026-07-31, P2): /export/agp-data zdvojoval body pri souběhu dvou CGM zdrojů.

Verejny endpoint `/export/agp-data` (a jeho interni dvojce pro HTML/PDF report)
NIKDY nedelal arbitraz CGM zdroju — `_cgm_primary_var` bylo v jeho requestu None,
takze se `CGM_SENSOR_ONLY` smrsknul na `source NOT IN ('manual','mock')`. Kdyz
uzivatel ma soubezne Libre i Dexcom, padly do stejneho 5min AGP bloku body OBOU
senzoru → percentily se pocitaly z dvojnasobku vzorku (umele uzka pasma, median
tazeny k hustsimu zdroji).

Testy JEDOU PROTI REALNEMU SQL: statement, ktery endpoint sestavi, se spusti nad
in-memory SQLite s realnym `glucose_readings` schematem. Netestuje se tedy jen
"je v SQL nejaky filtr", ale SKUTECNE VYBRANE RADKY a vysledne percentily.

Bez PostgreSQL:
    python -m pytest tests/test_agp_cgm_sources_2026_07.py -q --noconftest
"""
import asyncio
from collections import namedtuple
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import create_engine

from models.glucose_reading import GlucoseReading
from routers import export_report as er


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


# ── SQLite harness ───────────────────────────────────────────────────────────
class _Result:
    """Vysledek s AWARE timestampy.

    SQLite dialekt pri bindu zahazuje tzinfo (a vraci naive datetime). Protoze
    VSECHNY hodnoty (ulozene i bindovane) jsou UTC, je porovnavani v SQL korektni;
    jen je potreba pri cteni tzinfo vratit, aby aplikacni kod dostal presne to,
    co by dostal z PostgreSQL (timestamptz).
    """

    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)

    def all(self):
        return list(self._rows)


def _aware(rows):
    if not rows:
        return []
    Row = namedtuple("Row", rows[0]._fields)
    out = []
    for r in rows:
        vals = [
            v.replace(tzinfo=timezone.utc)
            if isinstance(v, datetime) and v.tzinfo is None else v
            for v in r
        ]
        out.append(Row(*vals))
    return out


class SqliteDb:
    """Minimalni async fasada nad synchronim SQLite spojenim.

    Zaznamenava (statement, radky) kazdeho dotazu, aby test videl PRESNE, co
    endpoint z DB vytahl.
    """

    def __init__(self, conn):
        self.conn = conn
        self.calls = []  # [(stmt, rows)]

    async def execute(self, stmt):
        rows = _aware(self.conn.execute(stmt).fetchall())
        self.calls.append((stmt, rows))
        return _Result(rows)


class _User:
    def __init__(self, uid=1):
        self.id = uid


def _make_db(readings):
    """readings: [(value, timestamp, source, is_calibration, is_deleted)]"""
    engine = create_engine("sqlite://")
    GlucoseReading.__table__.create(engine)
    conn = engine.connect()
    now = datetime.now(timezone.utc)
    conn.execute(
        GlucoseReading.__table__.insert(),
        [
            dict(
                id=i + 1, user_id=1, value=v, timestamp=ts, source=src,
                sensor_serial=None, raw_value=None, is_calibration=cal,
                idempotency_key=f"k{i}", is_deleted=dele,
                created_at=now, updated_at=now,
            )
            for i, (v, ts, src, cal, dele) in enumerate(readings)
        ],
    )
    return SqliteDb(conn)


def _series(source, value, start, end, step_min=5):
    """Rovnomerna rada cteni [start, end) s krokem step_min minut."""
    out, ts = [], start
    while ts < end:
        out.append((value, ts, source, False, False))
        ts += timedelta(minutes=step_min)
    return out


@pytest.fixture(autouse=True)
def _no_profile_tz(monkeypatch):
    """resolve_user_timezone() by sahalo do user_profiles — v tomto harnessu
    neexistuji. Vracime default report zonu (Praha) = chovani beze zmeny."""
    async def _tz(_db, _uid):
        return er.REPORT_TZ

    monkeypatch.setattr(er, "resolve_user_timezone", _tz)
    # Kazdy test startuje s CISTYM kontextem arbitraze (contextvary jsou
    # modulove; bez resetu by test videl segmenty predchoziho testu).
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)
    yield
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)


def _run(coro):
    return asyncio.run(coro)


def _agp_rows(db):
    """Radky, ktere endpoint realne nacetl pro vypocet percentilu.

    Je to POSLEDNI dotaz — prvni je arbitraz zdroju (_load_cgm_sources).
    """
    return db.calls[-1][1]


# ── 1. SOUBEH dvou zdroju: body se NESMI zdvojit ────────────────────────────
def test_overlapping_sources_are_not_double_counted():
    """Libre (5,0) i Dexcom (10,0) na IDENTICKYCH casech.

    Bez opravy spadly do kazdeho 5min bloku obe hodnoty → median 7,5 (hodnota,
    kterou nikdy nikdo nenamerill). Po oprave vlastni usek prave jeden zdroj →
    median je presne jeho hodnota.
    """
    now = datetime.now(timezone.utc)
    start, end = now - timedelta(days=14), now
    rows = (_series("libre_api", 5.0, start, end)
            + _series("dexcom_g7", 10.0, start, end))
    db = _make_db(rows)

    points = _run(er.get_agp_data(days=14, current_user=_User(), db=db))

    assert points, "AGP nevratilo zadne body"
    medians = {p.p50 for p in points}
    assert medians <= {5.0, 10.0}, f"median z michanice dvou zdroju: {medians}"
    assert 7.5 not in medians, "body obou senzoru se scitaji (regrese NALEZ-4)"

    # A tvrde: dotaz vytahl radky PRAVE JEDNOHO zdroje a je jich presne polovina.
    used = _agp_rows(db)
    assert len(used) == len(rows) // 2
    values = {r.value for r in used}
    assert len(values) == 1, f"vytazeny hodnoty vic zdroju: {values}"


# ── 2. JEDINY zdroj: chovani BEZE ZMENY ─────────────────────────────────────
def test_single_source_behaviour_is_unchanged(monkeypatch):
    """Pri jedinem senzoru musi byt vysledek bit-identicky se stavem PRED opravou.

    "Pred opravou" simulujeme vypnutim arbitraze (no-op `_apply_cgm_sources`) →
    filtr spadne na puvodni `source NOT IN ('manual','mock')`.
    """
    now = datetime.now(timezone.utc)
    start, end = now - timedelta(days=14), now
    rows = _series("libre_api", 6.2, start, end)
    # sum, ktery MUSI zustat odfiltrovany i po oprave
    rows += [(9.9, start + timedelta(hours=3), "manual", False, False)]
    rows += [(9.9, start + timedelta(hours=4), "mock", False, False)]
    rows += [(9.9, start + timedelta(hours=5), "libre_api", True, False)]
    rows += [(9.9, start + timedelta(hours=6), "libre_api", False, True)]

    db_new = _make_db(rows)
    new_points = _run(er.get_agp_data(days=14, current_user=_User(), db=db_new))
    new_rows = sorted((r.value, r.timestamp) for r in _agp_rows(db_new))

    async def _noop(*_a, **_kw):
        return None, None

    monkeypatch.setattr(er, "_apply_cgm_sources", _noop)
    db_old = _make_db(rows)
    old_points = _run(er.get_agp_data(days=14, current_user=_User(), db=db_old))
    old_rows = sorted((r.value, r.timestamp) for r in _agp_rows(db_old))

    assert new_rows == old_rows, "u jedineho zdroje se zmenila mnozina radku"
    assert [p.model_dump() for p in new_points] == [p.model_dump() for p in old_points]
    assert {v for v, _ in new_rows} == {6.2}, "propadl manual/mock/kalibrace/smazany"


# ── 3. PREDANI zdroje: nesmi se ztratit ani jedna cast ──────────────────────
def test_handover_keeps_data_from_both_periods():
    """Libre prvni tyden, Dexcom druhy (bez soubehu).

    Arbitraz nesmi jeden usek zahodit (to byl bug GB-CGM-PRIMARY v reportu) —
    kazdy usek vlastni ten zdroj, ktery v nem realne meril.
    """
    now = datetime.now(timezone.utc)
    start = now - timedelta(days=14)
    mid = now - timedelta(days=7)
    rows = (_series("libre_api", 5.0, start, mid)
            + _series("dexcom_g7", 10.0, mid, now))
    db = _make_db(rows)

    _run(er.get_agp_data(days=14, current_user=_User(), db=db))

    used = _agp_rows(db)
    assert len(used) == len(rows), "pri predani zdroje se ztratily body"
    assert {r.value for r in used} == {5.0, 10.0}


# ── 4. Interni AGP (HTML/PDF report) ma stejnou ochranu ─────────────────────
def test_internal_agp_also_arbitrates_sources():
    now = datetime.now(timezone.utc)
    start, end = now - timedelta(days=14), now
    rows = (_series("libre_api", 5.0, start, end)
            + _series("dexcom_g7", 10.0, start, end))
    db = _make_db(rows)

    points = _run(er.get_agp_data_internal(user_id=1, days=14, db=db))

    assert points
    medians = {p["p50"] for p in points}
    assert medians <= {5.0, 10.0} and 7.5 not in medians
    assert len(_agp_rows(db)) == len(rows) // 2


# ── 5. Zadna senzorova data → puvodni chovani (zadny pad) ───────────────────
def test_no_sensor_data_is_safe():
    now = datetime.now(timezone.utc)
    rows = [(9.9, now - timedelta(hours=1), "manual", False, False)]
    db = _make_db(rows)
    assert _run(er.get_agp_data(days=14, current_user=_User(), db=db)) == []
