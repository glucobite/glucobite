"""``/garmin-ciq/current`` — řada 3 h + delta pro ciferník GlucoBite Face (W-CIF).

CO SE TÍMHLE HLÍDÁ (a proč to vzniklo)
--------------------------------------
Ciferník GlucoBite Face (widget 1.29.0, complication „GB DATA") kreslí graf
posledních 3 h a deltu. Data mu dává jen server, přes widget. Pravidla
(návrh ``garmin-widget/docs/NAVRH-CIFERNIK-C2-2026-10-23.md``, majitel 23. 10.):

  * **vypínač** ``settings.garmin_cifernik_data`` — výchozí VYPNUTO (O3),
  * řada = **jen vybraný zdroj** (⛔ míchání senzorů), 36 oken po 5 min,
  * **mezera = ``null``**, ⛔ nikdy 0, ⛔ nic se nedopočítává, nic z budoucnosti,
  * delta = proti měření téhož zdroje ~5 min staršímu (± 2 min), jinak ``null``,
  * stejná jednotka jako ``glucose`` (mg/dL ×18),
  * selhání řady ⛔ nesmí připravit hodinky o glykémii.

Testy jsou psané „dnes spadne → po opravě projde": před W-CIF odpověď pole
``delta`` ani ``series`` neměla a vypínač neexistoval.

DB: in-memory **SQLite** (aiosqlite), PostgreSQL se nevyžaduje.

Spuštění (z adresáře backend/):
    pytest tests/test_garmin_cifernik_data_2026_10_23.py -q --noconftest
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    async_sessionmaker,
    create_async_engine,
)

from config import settings  # noqa: E402
from models.base import Base  # noqa: E402
from models.glucose_reading import GlucoseReading  # noqa: E402
from routers import garmin_ciq  # noqa: E402
from services import cgm_window_stats as cws  # noqa: E402

#: 12:02:30 UTC ⇒ poslední 5min okno začíná 12:00:00, první 09:05:00.
NOW = datetime(2026, 10, 23, 12, 2, 30, tzinfo=timezone.utc)
USER = 1
SLOT_LAST = int(datetime(2026, 10, 23, 12, 0, tzinfo=timezone.utc).timestamp())
SLOT_FIRST = SLOT_LAST - 35 * 300


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch):
    """Cache statistik pryč a IOB nahrazené konstantou (SQLite nemá schéma dávek)."""
    from services import bolus_calculator_service as bcs

    async def _iob(_db, _user_id):
        return 1.5

    async def _age(_db, _user_id, _now):
        return 600

    monkeypatch.setattr(bcs, "_compute_server_iob", _iob)
    monkeypatch.setattr(garmin_ciq, "_newest_dose_age_seconds", _age)
    cws.clear_cache()
    yield
    cws.clear_cache()


@pytest.fixture
def zapnuto(monkeypatch):
    monkeypatch.setattr(settings, "garmin_cifernik_data", True)


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all, tables=[GlucoseReading.__table__]
        )
        await conn.exec_driver_sql(
            "CREATE TABLE user_profiles ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_id INTEGER NOT NULL,"
            " target_low REAL, target_high REAL,"
            " timezone TEXT,"
            " data_source_preferences TEXT DEFAULT '{}')"
        )
        await conn.exec_driver_sql(
            "CREATE TABLE user_app_settings ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_id INTEGER NOT NULL,"
            " settings TEXT NOT NULL DEFAULT '{}',"
            " created_at TIMESTAMP, updated_at TIMESTAMP)"
        )
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


async def _vloz(db, body, *, source: str = "dexcom_share", tag: str = "a") -> None:
    """``body`` = [(minut před NOW, mmol/L), …]."""
    for i, (min_ago, value) in enumerate(body):
        db.add(
            GlucoseReading(
                user_id=USER,
                value=value,
                timestamp=NOW - timedelta(minutes=min_ago),
                source=source,
                is_calibration=False,
                is_deleted=False,
                quality_flag=None,
                idempotency_key=f"{tag}-{source}-{i}",
            )
        )
    await db.commit()


def _rada_po_5_min(od_min: float, pocet: int, start: float = 6.0, krok: float = 0.1):
    """Měření à 5 min, nejnovější ``od_min`` minut před NOW."""
    return [(od_min + 5 * k, round(start + krok * (pocet - 1 - k), 1)) for k in range(pocet)]


# ═══════════════════════════════════════════════════════════════════════════
#  1. Vypínač
# ═══════════════════════════════════════════════════════════════════════════

async def test_vychozi_vypinac_je_zapnuty_od_1_44_0_2026_10_23() -> None:
    """Majitel O3: řada se zapíná až s widgetem 1.29.0 na hodinkách — ten tam je
    (23. 10. 2026) ⇒ od backendu 1.44.0 výchozí ZAPNUTO; vypnout jde přes .env."""
    assert settings.garmin_cifernik_data is True


async def test_vypnuto_neposila_radu_ani_deltu_2026_10_23(db, monkeypatch) -> None:
    monkeypatch.setattr(settings, "garmin_cifernik_data", False)
    await _vloz(db, _rada_po_5_min(1, 36))

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp is not None and resp.glucose is not None
    assert resp.delta is None
    assert resp.series is None


# ═══════════════════════════════════════════════════════════════════════════
#  2. Řada
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.usefixtures("zapnuto")
async def test_rada_ma_36_oken_po_5_min_zarovnanych_2026_10_23(db) -> None:
    await _vloz(db, _rada_po_5_min(1, 36))

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    s = resp.series
    assert s is not None
    assert (s.start, s.step_s, len(s.values)) == (SLOT_FIRST, 300, 36)
    # Nejnovější měření (před 1 min = 12:01:30) je v posledním okně a je to
    # TÁŽ hodnota jako hlavní číslo.
    assert s.values[-1] == resp.glucose


@pytest.mark.usefixtures("zapnuto")
async def test_mezera_je_null_nikdy_nula_2026_10_23(db) -> None:
    """⛔ DK11: chybějící ≠ 0. Výpadek 30 min uprostřed = 6 oken `None`."""
    body = [b for b in _rada_po_5_min(1, 36) if not (60 <= b[0] < 90)]
    await _vloz(db, body)

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    values = resp.series.values
    assert values.count(None) == 6
    assert 0 not in values and 0.0 not in values


@pytest.mark.usefixtures("zapnuto")
async def test_rada_nemicha_zdroje_2026_10_23(db) -> None:
    """Dva senzory najednou: v řadě jen ten, ze kterého je hlavní číslo."""
    await _vloz(db, _rada_po_5_min(1, 36, start=6.0), source="dexcom_share")
    await _vloz(db, _rada_po_5_min(3, 36, start=15.0), source="libre_linkup", tag="b")

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    vals = [v for v in resp.series.values if v is not None]
    hlavni_je_vysoke = resp.glucose >= 15.0
    assert all((v >= 15.0) == hlavni_je_vysoke for v in vals)


@pytest.mark.usefixtures("zapnuto")
async def test_rada_nebere_nic_z_budoucnosti_ani_starsi_3_h_2026_10_23(db) -> None:
    await _vloz(db, _rada_po_5_min(1, 36))
    await _vloz(db, [(-10, 20.0), (200, 20.0)], tag="mimo")

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert 20.0 not in resp.series.values


@pytest.mark.usefixtures("zapnuto")
async def test_rada_v_mg_dl_jako_glukoza_2026_10_23(db) -> None:
    await _vloz(db, _rada_po_5_min(1, 36))
    await db.execute(
        text("INSERT INTO user_app_settings (user_id, settings) VALUES (:u, :s)"),
        {"u": USER, "s": json.dumps({"glucose_unit": "mg/dL"})},
    )
    await db.commit()

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp.unit == "mg/dL"
    assert resp.series.values[-1] == resp.glucose
    assert all(v is None or float(v).is_integer() for v in resp.series.values)


# ═══════════════════════════════════════════════════════════════════════════
#  3. Delta
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.usefixtures("zapnuto")
async def test_delta_proti_mereni_pred_5_min_2026_10_23(db) -> None:
    await _vloz(db, [(1, 7.4), (6, 7.1), (11, 6.9)])

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp.glucose == 7.4
    assert resp.delta == 0.3


@pytest.mark.usefixtures("zapnuto")
async def test_delta_klesajici_je_zaporna_2026_10_23(db) -> None:
    await _vloz(db, [(1, 6.0), (6, 6.8)])

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp.delta == -0.8


@pytest.mark.usefixtures("zapnuto")
async def test_delta_bez_mereni_pred_5_min_je_null_2026_10_23(db) -> None:
    """Předchozí měření je 15 min staré (mimo 5 ± 2 min) ⇒ ⛔ žádný odhad."""
    await _vloz(db, [(1, 7.4), (16, 6.0)])

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp.glucose == 7.4
    assert resp.delta is None


@pytest.mark.usefixtures("zapnuto")
async def test_delta_v_mg_dl_2026_10_23(db) -> None:
    await _vloz(db, [(1, 7.4), (6, 7.1)])
    await db.execute(
        text("INSERT INTO user_app_settings (user_id, settings) VALUES (:u, :s)"),
        {"u": USER, "s": json.dumps({"glucose_unit": "mg/dL"})},
    )
    await db.commit()

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp.delta == 5.0  # 0,3 × 18 = 5,4 → 5


# ═══════════════════════════════════════════════════════════════════════════
#  4. Bezpečí: glykémie má přednost
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.usefixtures("zapnuto")
async def test_selhani_rady_neshodi_glykemii_2026_10_23(db, monkeypatch) -> None:
    def _boom(*_a, **_k):
        raise RuntimeError("rada spadla")

    monkeypatch.setattr(garmin_ciq, "_series_for_watch", _boom)
    await _vloz(db, [(1, 7.4), (6, 7.1)])

    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp.glucose == 7.4
    assert (resp.delta, resp.series) == (None, None)


@pytest.mark.usefixtures("zapnuto")
async def test_bez_dat_zustava_204_2026_10_23(db) -> None:
    """Žádná CGM data ⇒ `None` (endpoint 204) i se zapnutým vypínačem."""
    resp = await garmin_ciq.build_current_payload(db, USER, now=NOW)

    assert resp is None
