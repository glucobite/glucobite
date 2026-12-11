"""O3 A (majitel 29. 9. 2026): 4 volitelné Garmin sloty na dashboardu mobilu —
`GET /garmin-ciq/latest` musí vracet VŠECH 11 metrik, které widget posílá.

PROČ
----
Tester chce na dashboardu vybrat 4 hodnoty z hodinek (T1-06). Backend přijímá
11 metrik (`BATCH_METRICS`), ale `/latest` vracel jen 4 zrcadlené do
`garmin_realtime_readings` (tep, Body Battery, stres, kroky). Klidový tep,
kalorie, patra, aktivní minuty, dech, SpO₂ a vzdálenost leží jen
v `garmin_ciq_samples` a appka se k nim neměla jak dostat.

KONTRAKT: `docs/tester1/KONTRAKT-GARMIN-METRIKY.md` (podle něj staví mobil T2-A).

CO SE ZAMYKÁ
------------
1. Nový blok `dashboard_metrics` má VŽDY všech 11 klíčů (pevný seznam).
2. ⛔ Chybějící hodnota = `null`, ⛔ NE 0. Naměřená 0 (patra) = 0, ⛔ ne `null`.
3. Každá metrika má SVŮJ čas měření + stáří v sekundách + jednotku + druh.
4. Nejnovější vzorek napříč zařízeními; cizí uživatel ⛔ neprosákne; vzorek
   starší než okno (48 h) = `null`.
5. ⭐ Starý tvar beze změny: ploché klíče i blok `metrics` jsou přesně jako
   dřív (kontrakt pro vydanou APK 1.19).

    GB_PGDATA=/tmp/pg_t1d bash scripts/dev-sandbox-postgres.sh tests/test_t1d_garmin_latest_dashboard_metrics_2026_09_29.py
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from models.base import Base  # noqa: E402
from models.garmin_ciq_sample import GarminCiqSample  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402
from routers import garmin_ciq  # noqa: E402

EXPECTED_KEYS = {
    "heart_rate", "body_battery", "stress", "steps", "resting_heart_rate",
    "calories", "floors", "active_minutes", "respiration", "spo2", "distance",
}
LEGACY_TOP_KEYS = {"timestamp", "heart_rate", "body_battery", "stress", "steps", "source", "metrics"}


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul si veze vlastní SQLite (vzor test_garmin_widget_v2)."""
    yield


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[GarminCiqSample.__table__, GarminRealtimeReading.__table__],
        )
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


class _User:
    def __init__(self, user_id: int = 1):
        self.id = user_id


def _ago(**delta) -> datetime:
    # ⚠️ Skutečný čas: `/latest` počítá okno proti `datetime.now()`.
    return datetime.now(timezone.utc) - timedelta(**delta)


def _rt(ts, user_id=1, **values):
    return GarminRealtimeReading(user_id=user_id, timestamp=ts, source="garmin_ciq", **values)


def _s(metric, ts, value, *, user_id=1, device="dev-a"):
    return GarminCiqSample(user_id=user_id, device_id=device, metric=metric, timestamp=ts, value=value)


async def _latest(db, user_id: int = 1):
    return await garmin_ciq.get_latest_ciq(current_user=_User(user_id), db=db)


def _iso_dt(s: str) -> datetime:
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ── 1–2) pevný seznam klíčů, null ≠ 0 ────────────────────────────────────────

async def test_vsech_11_klicu_vzdy_a_chybejici_je_null_ne_nula(db):
    db.add(_rt(_ago(minutes=3), heart_rate=71))
    await db.commit()

    out = await _latest(db)
    dm = out["dashboard_metrics"]
    assert set(dm) == EXPECTED_KEYS
    assert dm["heart_rate"]["value"] == 71
    for key in EXPECTED_KEYS - {"heart_rate"}:
        assert dm[key]["value"] is None, f"{key}: chybějící hodnota musí být null, ⛔ ne 0"
        assert dm[key]["measured_at"] is None
        assert dm[key]["age_seconds"] is None
        assert dm[key]["unit"]  # jednotka je vždy (i u null)
        assert dm[key]["kind"] in {"sample", "day_total", "avg_7d"}


async def test_namerena_nula_zustava_nula(db):
    """⛔ Naměřená 0 ≠ chybějící: 0 pater je údaj, `null` je „nevíme"."""
    db.add(_rt(_ago(minutes=3), heart_rate=71))
    db.add(_s("floors", _ago(minutes=1), 0.0))
    db.add(_s("active_minutes", _ago(minutes=1), 0.0))
    await db.commit()

    dm = (await _latest(db))["dashboard_metrics"]
    assert dm["floors"]["value"] == 0 and dm["floors"]["measured_at"] is not None
    assert dm["active_minutes"]["value"] == 0


# ── 3) čas, stáří, jednotky, typy ───────────────────────────────────────────

async def test_nove_metriky_ze_vzorku_s_vlastnim_casem(db):
    db.add_all([
        _rt(_ago(minutes=2), heart_rate=64, steps=8123),
        _rt(_ago(minutes=30), body_battery=55),
        _rt(_ago(minutes=12), stress=22),
        _s("resting_heart_rate", _ago(hours=5), 52.0),
        _s("calories", _ago(minutes=2), 1834.0),
        _s("floors", _ago(minutes=2), 7.0),
        _s("active_minutes", _ago(minutes=2), 42.0),
        _s("respiration", _ago(minutes=2), 14.5),
        _s("spo2", _ago(hours=9), 96.0),
        _s("distance", _ago(minutes=2), 6120.0),
    ])
    await db.commit()

    out = await _latest(db)
    dm = out["dashboard_metrics"]
    assert dm["resting_heart_rate"]["value"] == 52
    assert dm["calories"]["value"] == 1834
    assert dm["floors"]["value"] == 7
    assert dm["active_minutes"]["value"] == 42
    assert dm["respiration"]["value"] == 14.5
    assert dm["spo2"]["value"] == 96
    assert dm["distance"]["value"] == 6120
    # 4 původní metriky se čtou z téže tabulky jako staré klíče
    assert (dm["heart_rate"]["value"], dm["body_battery"]["value"],
            dm["stress"]["value"], dm["steps"]["value"]) == (64, 55, 22, 8123)

    # celá čísla jsou int (⛔ 52.0), dech smí mít desetinu
    for key in EXPECTED_KEYS - {"respiration"}:
        v = dm[key]["value"]
        assert isinstance(v, int) and not isinstance(v, bool), key
    # jednotky a druhy
    assert dm["distance"]["unit"] == "m"
    assert dm["calories"]["unit"] == "kcal"
    assert dm["spo2"]["unit"] == "%"
    assert dm["resting_heart_rate"]["kind"] == "avg_7d"
    assert dm["steps"]["kind"] == "day_total"
    assert dm["heart_rate"]["kind"] == "sample"

    # čas KAŽDÉ metriky zvlášť + stáří
    assert _iso_dt(dm["spo2"]["measured_at"]) < _iso_dt(dm["calories"]["measured_at"])
    assert 9 * 3600 - 120 <= dm["spo2"]["age_seconds"] <= 9 * 3600 + 120
    assert 30 * 60 - 120 <= dm["body_battery"]["age_seconds"] <= 30 * 60 + 120
    assert isinstance(dm["spo2"]["age_seconds"], int)
    assert _iso_dt(out["dashboard_metrics_as_of"])  # čas serveru, ke kterému je stáří


async def test_nejnovejsi_vzorek_napric_zarizenimi(db):
    db.add(_rt(_ago(minutes=2), heart_rate=64))
    db.add_all([
        _s("calories", _ago(minutes=40), 900.0, device="stare-hodinky"),
        _s("calories", _ago(minutes=3), 1200.0, device="nove-hodinky"),
    ])
    await db.commit()
    assert (await _latest(db))["dashboard_metrics"]["calories"]["value"] == 1200


async def test_cizi_uzivatel_neprosakne(db):
    db.add(_rt(_ago(minutes=2), heart_rate=64))
    db.add(_s("calories", _ago(minutes=1), 5555.0, user_id=2))
    await db.commit()
    assert (await _latest(db))["dashboard_metrics"]["calories"]["value"] is None


async def test_vzorek_mimo_okno_je_null(db):
    db.add(_rt(_ago(minutes=2), heart_rate=64))
    db.add(_s("spo2", _ago(hours=60), 97.0))
    await db.commit()
    assert (await _latest(db))["dashboard_metrics"]["spo2"]["value"] is None


async def test_dech_z_budoucnosti_ma_stari_nula_ne_zaporne(db):
    """Hodinky mají vlastní hodiny (tolerance 10 min dopředu) ⇒ stáří ≥ 0."""
    db.add(_rt(_ago(minutes=2), heart_rate=64))
    db.add(_s("respiration", _ago(minutes=-5), 15.0))
    await db.commit()
    assert (await _latest(db))["dashboard_metrics"]["respiration"]["age_seconds"] == 0


# ── 5) starý tvar beze změny ─────────────────────────────────────────────────

async def test_stary_tvar_beze_zmeny(db):
    """⭐ Vydaná APK čte ploché klíče a `metrics` — ty se ⛔ nesmí změnit."""
    db.add_all([
        _rt(_ago(minutes=20), heart_rate=64),
        _rt(_ago(minutes=1), steps=8123),
        _s("calories", _ago(minutes=1), 1834.0),
        _s("resting_heart_rate", _ago(hours=5), 52.0),
    ])
    await db.commit()

    out = await _latest(db)
    assert set(out) == LEGACY_TOP_KEYS | {"dashboard_metrics", "dashboard_metrics_as_of"}
    # `metrics` = jen 4 historické metriky, které mají data (jako dřív)
    assert set(out["metrics"]) == {"heart_rate", "steps"}
    assert set(out["metrics"]["heart_rate"]) == {"value", "timestamp"}
    assert out["steps"] == 8123
    assert out["heart_rate"] == 64  # 20 min < 60 min okno plochých klíčů
    assert out["stress"] is None and out["body_battery"] is None


async def test_spici_uzivatel_ma_blok_taky(db):
    """Fallback „poslední známý řádek" (hodinky nenosil) — blok nesmí chybět."""
    old = _ago(days=6)
    db.add(_rt(old, heart_rate=70, steps=4000))
    await db.commit()

    out = await _latest(db)
    assert out["heart_rate"] == 70  # starý tvar beze změny
    dm = out["dashboard_metrics"]
    assert set(dm) == EXPECTED_KEYS
    assert dm["heart_rate"]["value"] == 70 and dm["steps"]["value"] == 4000
    assert dm["heart_rate"]["age_seconds"] >= 6 * 86400 - 60
    assert dm["calories"]["value"] is None


def test_seznam_metrik_odpovida_tomu_co_server_prijima():
    """Metrika přijatá v `/batch`, ale neviditelná v `/latest` = tichá ztráta."""
    assert set(garmin_ciq.DASHBOARD_METRICS) == set(garmin_ciq.BATCH_METRICS) == EXPECTED_KEYS


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
