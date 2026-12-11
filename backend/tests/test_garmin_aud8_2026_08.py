"""AUD8-028 + AUD8-029 (2026-08): Garmin — idempotence, retence, watermark,
neblokující klient.

Co se opravovalo:
  * AUD8-028 — `POST /garmin-ciq/data` dělal vždy slepý INSERT (migrace 0009
    neměla unique klíč) → duplicity zkreslovaly denní agregaci; cleanup Garmin
    vůbec nepokrýval; `aggregate_realtime_to_daily` reagregoval CELOU historii
    každých 6 h.
  * AUD8-029 — synchronní `api.login` / `_fetch_summary` běžely PŘÍMO v async
    metodách (blokovaly event loop, tedy i CGM alarmy), backfill až 365 dní.

Bez PostgreSQL:
    python -m pytest tests/test_garmin_aud8_2026_08.py -q --noconftest
"""
import ast
import inspect
import os
from datetime import date, datetime, timedelta, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from cryptography.fernet import Fernet  # noqa: E402

import cleanup_tasks  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402
from services import garmin_service as gs  # noqa: E402


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


# ── AUD8-028: idempotence zápisu ─────────────────────────────────────────────

def test_realtime_readings_have_unique_user_timestamp():
    idx = {i.name: i for i in GarminRealtimeReading.__table__.indexes}
    assert "ux_garmin_rt_user_timestamp" in idx
    assert idx["ux_garmin_rt_user_timestamp"].unique is True
    assert [c.name for c in idx["ux_garmin_rt_user_timestamp"].columns] == [
        "user_id",
        "timestamp",
    ]
    # Indexy pro inkrementální agregaci a pro retenci.
    assert "ix_garmin_rt_user_created" in idx
    assert "ix_garmin_rt_timestamp" in idx


def test_ciq_endpoint_upserts_instead_of_blind_insert():
    from routers import garmin_ciq

    # 2026-08-26 (widget v2): samotný UPSERT se přestěhoval do sdíleného
    # `_upsert_realtime_rows`, aby ho legacy `/data` i nový `/batch` dělaly
    # STEJNĚ (jedna definice toho, jak se do téhle tabulky zapisuje).
    # Kontrolujeme proto obojí — endpoint i helper, na který volá.
    endpoint = inspect.getsource(garmin_ciq.receive_ciq_data)
    upsert = inspect.getsource(garmin_ciq._upsert_realtime_rows)

    assert "_upsert_realtime_rows" in endpoint, "endpoint musí jít přes UPSERT"
    assert "on_conflict_do_update" in upsert
    assert "coalesce" in upsert, "částečný push nesmí přepsat hodnotu na NULL"
    for source in (endpoint, upsert):
        assert "db.add(" not in source, "slepý INSERT se nesmí vrátit"
    # Částečný push nesmí přepsat už uloženou hodnotu na NULL.
    assert "coalesce" in source.lower()


def test_migration_0063_dedupes_before_creating_unique_index():
    path = os.path.join(
        os.path.dirname(os.path.dirname(os.path.abspath(gs.__file__))),
        "migrations",
        "versions",
        "0063_notification_text_garmin_idempotence.py",
    )
    src = open(path, encoding="utf-8").read()
    assert src.count("down_revision = \"0062\"") == 1
    assert "revision = \"0063\"" in src
    dedupe = src.index("DELETE FROM garmin_realtime_readings")
    create = src.index("ux_garmin_rt_user_timestamp")
    assert dedupe < create, "duplicity se musí smazat PŘED unique indexem"


# ── AUD8-028: retence raw dat ────────────────────────────────────────────────

def test_garmin_raw_retention_is_wired_and_fail_safe():
    assert cleanup_tasks.GARMIN_REALTIME_RETENTION_DAYS > 0
    sql = cleanup_tasks.GARMIN_REALTIME_CLEANUP_SQL
    assert "DELETE FROM garmin_realtime_readings" in sql
    # FAIL-SAFE: maž jen dny, které už mají denní rollup.
    assert "EXISTS" in sql and "garmin_daily_data" in sql
    # TZ-PACIENT (2026-09-23): dřív literál 'Europe/Prague', teď zóna
    # PACIENTA přes parametr (fail-safe Praha se dosazuje v Pythonu —
    # viz test_garmin_agregace_zona_pacienta_2026_09_23.py).
    assert ":tz" in sql and "Europe/Prague" not in sql
    src = inspect.getsource(cleanup_tasks)
    assert "await cleanup_garmin_realtime_readings()" in src


# ── AUD8-028: inkrementální agregace přes watermark ──────────────────────────

class _Result:
    def __init__(self, value=None, rowcount=0):
        self._value = value
        self.rowcount = rowcount

    def scalar_one_or_none(self):
        return self._value

    def one(self):
        return self._value


class _FakeDb:
    """Minimální náhrada AsyncSession — zaznamená vykonané SQL."""

    def __init__(self, watermark=None, changed=(None, None), max_created=None):
        self.watermark = watermark
        self.changed = changed
        self.max_created = max_created
        self.statements: list[tuple[str, dict]] = []
        self.committed = False

    async def execute(self, stmt, params=None):
        sql = str(stmt)
        self.statements.append((sql, params or {}))
        if "garmin_ciq_agg_state" in sql and "INSERT" in sql:
            return _Result(rowcount=1)
        if "aggregated_through" in sql and "SELECT" in sql:
            return _Result(self.watermark)
        # 2026-08-27 (migrace 0078): dotaz „které dny se změnily" i výpočet
        # watermarku se ptají OBOU ingest tabulek naráz (UNION ALL), protože
        # respirace/SpO₂/kalorie/patra existují POUZE v `garmin_ciq_samples`.
        # Dávka jen s respirací by watermark opřený o jednu tabulku
        # neposunula → den by se nikdy nepřepočítal.
        if "SELECT MIN(d), MAX(d)" in sql:
            return _Result(self.changed)
        if "SELECT MAX(c) FROM" in sql:
            return _Result(self.max_created)
        if "INSERT INTO garmin_daily_data" in sql:
            return _Result(rowcount=2)
        return _Result()

    async def commit(self):
        self.committed = True


def _service(db):
    return gs.GarminService(db, Fernet.generate_key().decode())


def _run(coro):
    import asyncio

    return asyncio.run(coro)


def test_aggregate_skips_everything_when_nothing_is_new():
    """Watermark existuje a od té doby nic nepřišlo → ŽÁDNÝ přepočet."""
    db = _FakeDb(watermark=datetime(2026, 8, 1, tzinfo=timezone.utc), changed=(None, None))
    out = _run(_service(db).aggregate_realtime_to_daily(1))
    assert out["days_written"] == 0
    assert "no new data" in out["scope"]
    assert not any("INSERT INTO garmin_daily_data" in s for s, _ in db.statements)
    # Watermark se v tomhle případě NESMÍ posunout (jinak by řádek zapsaný
    # se starším created_at nadobro propadl).
    assert not any(
        "garmin_ciq_agg_state" in s and "INSERT" in s for s, _ in db.statements
    )


def test_aggregate_only_recomputes_changed_days():
    wm = datetime(2026, 8, 1, tzinfo=timezone.utc)
    db = _FakeDb(
        watermark=wm,
        changed=(date(2026, 8, 1), date(2026, 8, 2)),
        max_created=datetime(2026, 8, 2, 12, 0, tzinfo=timezone.utc),
    )
    out = _run(_service(db).aggregate_realtime_to_daily(1))
    assert out["scope"] == "incremental"
    insert = next(s for s, _ in db.statements if "INSERT INTO garmin_daily_data" in s)
    assert "BETWEEN :day_min AND :day_max" in insert
    # Watermark se posunul, ale s bezpečnostní rezervou (commit může dorazit
    # až po nastavení created_at).
    wm_stmt = next(
        p for s, p in db.statements if "garmin_ciq_agg_state" in s and "INSERT" in s
    )
    expected = datetime(2026, 8, 2, 12, 0, tzinfo=timezone.utc) - timedelta(
        minutes=gs.AGG_WATERMARK_SAFETY_MINUTES
    )
    assert wm_stmt["wm"] == expected
    assert db.committed


def test_first_run_without_watermark_does_full_aggregation():
    db = _FakeDb(
        watermark=None, max_created=datetime(2026, 8, 2, tzinfo=timezone.utc)
    )
    out = _run(_service(db).aggregate_realtime_to_daily(1))
    assert "first run" in out["scope"]
    insert = next(s for s, _ in db.statements if "INSERT INTO garmin_daily_data" in s)
    assert "BETWEEN" not in insert and "cutoff" not in insert


# ── Nález B2: klidový tep NENÍ MIN(HR) (oprava 2026-08-27) ───────────────────

def _aggregate_sql(**kwargs) -> str:
    db = _FakeDb(watermark=None, max_created=datetime(2026, 8, 27, tzinfo=timezone.utc))
    _run(_service(db).aggregate_realtime_to_daily(1, **kwargs))
    return next(s for s, _ in db.statements if "INSERT INTO garmin_daily_data" in s)


def test_resting_heart_rate_is_never_min_of_heart_rate():
    """⛔ NÁLEZ B2. Denní minimum tepu není klidový tep — a widget v2 tu chybu
    zhoršoval: ~5× hustší tep = systematicky nižší minimum = sestupný trend
    v DOKTORSKÉM REPORTU, který na pacientovi neexistoval.

    Kdo sem `MIN(heart_rate)` vrátí, vrátí i ten falešný trend.
    """
    sql = _aggregate_sql()
    assert "MIN(heart_rate)" not in sql.replace(" ", "")
    assert "heart_rate)FILTER" not in sql.replace(" ", "")


def test_resting_heart_rate_comes_from_what_the_watch_reported():
    """Zdroj je Garminův vlastní klidový tep z `garmin_ciq_samples`
    (`UserProfile.averageRestingHeartRate`, sedmidenní průměr)."""
    sql = _aggregate_sql()
    assert "garmin_ciq_samples" in sql
    assert "metric = 'resting_heart_rate'" in sql


def test_a_day_without_resting_hr_still_gets_its_other_metrics():
    """Chybějící klidový tep nesmí shodit kroky, stres ani body battery
    celého dne.

    ⭐ 2026-08-27 (migrace 0078): z LEFT JOIN se stal **FULL OUTER JOIN**.
    Důvod je opačná varianta téhož problému — respirace a SpO₂ se do
    `garmin_realtime_readings` nezrcadlí (ta pro ně sloupec nemá), takže den,
    ve kterém přišly JEN ony, neměl v levé straně JOINu co potkat a
    z výsledku by vypadl. Obě strany se teď doplňují.
    """
    sql = _aggregate_sql()
    assert "FULL OUTER JOIN" in sql
    assert "COALESCE(r.d, c.d)" in sql
    assert "INNER JOIN" not in sql


def test_history_of_resting_hr_is_never_overwritten_by_null():
    """Dny do 27. 8. 2026 mají starou hodnotu MIN(HR). Reagregace je nesmí
    přepsat na NULL — jinak by z reportu zmizela celá historie."""
    sql = _aggregate_sql()
    assert (
        "resting_heart_rate = COALESCE(EXCLUDED.resting_heart_rate, "
        "garmin_daily_data.resting_heart_rate)"
    ) in sql


def test_resting_hr_subquery_respects_the_same_day_window():
    """Kdyby se okno na podpotaz nepropsalo, inkrementální běh by přepočítával
    klidový tep z CELÉ historie při každém tiku."""
    inc = _aggregate_sql()
    assert inc.count("BETWEEN :day_min AND :day_max") == 0  # první běh = plný
    windowed = _aggregate_sql(days=7)
    assert windowed.count("timestamp >= :cutoff") == 2, (
        "okno musí platit pro obě tabulky, ne jen pro garmin_realtime_readings"
    )


def test_explicit_days_window_still_works():
    """Zpětná kompatibilita — `?days=N` dál znamená „posledních N dní"."""
    db = _FakeDb(watermark=datetime(2026, 8, 1, tzinfo=timezone.utc))
    out = _run(_service(db).aggregate_realtime_to_daily(1, days=7))
    assert out["scope"] == "last 7d"
    insert = next(s for s, _ in db.statements if "INSERT INTO garmin_daily_data" in s)
    assert "timestamp >= :cutoff" in insert


# ── AUD8-029: neblokující klient + bounded backfill ──────────────────────────

def _awaited_to_thread_targets(func) -> set[str]:
    """Vytáhne názvy funkcí předaných do asyncio.to_thread v těle `func`."""
    tree = ast.parse(inspect.getsource(func).lstrip())
    found = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        target = node.func
        name = ""
        if isinstance(target, ast.Attribute):
            name = target.attr
        if name != "to_thread" or not node.args:
            continue
        arg = node.args[0]
        if isinstance(arg, ast.Attribute):
            found.add(arg.attr)
        elif isinstance(arg, ast.Name):
            found.add(arg.id)
    return found


def test_blocking_garmin_calls_run_off_the_event_loop():
    """garminconnect je synchronní HTTP klient — volání z async metody by
    zablokovalo celý backend včetně vyhodnocení CGM alarmů."""
    assert "login" in _awaited_to_thread_targets(gs.GarminService.connect)
    assert "_fetch_summary" in _awaited_to_thread_targets(
        gs.GarminService.fetch_today
    )
    assert "_fetch_summary" in _awaited_to_thread_targets(gs.GarminService.backfill)


def test_backfill_is_bounded_per_call():
    assert 0 < gs.MAX_BACKFILL_FETCH_PER_CALL <= 90
    src = inspect.getsource(gs.GarminService.backfill)
    assert "MAX_BACKFILL_FETCH_PER_CALL" in src
    assert "truncated = True" in src


def test_backfill_status_endpoint_exists_and_needs_no_garmin_call():
    from routers import garmin as garmin_router

    paths = {r.path for r in garmin_router.router.routes}
    assert "/garmin/backfill/status" in paths
    src = inspect.getsource(gs.GarminService.backfill_status)
    # Žádné volání Garmin API — musí fungovat i během rate-limitu.
    assert "_create_api_client" not in src and "_fetch_summary" not in src
