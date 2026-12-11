"""``GET /garmin-ciq/current`` — statistiky za 24 h na displeji hodinek.

CO SE TÍMHLE HLÍDÁ (a proč to vzniklo)
--------------------------------------
Widget má obrazovku „Statistiky", ale server je neposílal → psalo se
„nedostupne". Doplnění je snadné; **rozejít se s reportem pro lékaře je ještě
snazší** — a to je to nebezpečné. Kdyby hodinky ukázaly jiný TIR než dokument,
který jde doktorce, pacient přijde na kontrolu s číslem, které v kartě není.

⭐ NEJDŮLEŽITĚJŠÍ TESTY V TOMHLE SOUBORU:
  * **fantomová hodnota (`quality_flag`) se do statistik NEZAPOČÍTÁ** — senzor
    mimo tělo / po expiraci / ve warm-upu (`cgm_ingest_guard`),
  * **shoda s reportem** — tytéž prahy, tatáž funkce, tentýž filtr; jediná
    skutečná pojistka proti tomu, aby se čísla rozešla (nález **AUD8-004**:
    report měl TIR definovaný dvakrát a pokaždé jinak),
  * **málo dat → `null`, ne nula** — „0 % v cíli" je tvrzení, a to nepravdivé.

DB: in-memory **SQLite** (aiosqlite), PostgreSQL se nevyžaduje.

Spuštění (z adresáře backend/):
    pytest tests/test_garmin_current_stats_2026_08.py -q --noconftest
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

from models.base import Base  # noqa: E402
from models.glucose_reading import GlucoseReading  # noqa: E402
from routers import garmin_ciq  # noqa: E402
from services import cgm_ingest_guard as cgm_guard  # noqa: E402
from services import cgm_window_stats as cws  # noqa: E402
from services import glucose_stats as gs  # noqa: E402

NOW = datetime(2026, 8, 27, 12, 0, tzinfo=timezone.utc)
USER = 1

#: 20 čtení: 10× v cíli, 5× nízko, 5× vysoko → TIR 50 / TBR 25 / TAR 25.
#: Průměr = (10·7,0 + 5·3,0 + 5·12,0) / 20 = 7,25.
BASE_VALUES = [7.0] * 10 + [3.0] * 5 + [12.0] * 5


# ── override: tenhle modul nepotřebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest.fixture(autouse=True)
def _no_cache():
    """⚠️ Cache v `cgm_window_stats` je per proces — mezi testy MUSÍ pryč,
    jinak by druhý test dostal odpověď na data prvního."""
    cws.clear_cache()
    yield
    cws.clear_cache()


@pytest_asyncio.fixture
async def db():
    """Čerstvá in-memory SQLite session.

    ``user_profiles`` a ``user_app_settings`` se zakládají RUČNĚ: mají sloupce
    typu PostgreSQL ``JSONB``, který SQLite z ORM modelu vyrobit neumí. Čtení
    přes ORM funguje (JSONB dědí z JSON, deserializaci dělá dialekt) — a testy
    z nich čtou jen sloupce, které tu jsou.
    """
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


async def _insert(
    db,
    values,
    *,
    source: str = "libre3",
    quality_flag=None,
    is_calibration: bool = False,
    is_deleted: bool = False,
    first_minutes_ago: int = 120,
    step_min: int = 5,
    tag: str = "a",
) -> None:
    """Vloží řadu čtení končící `first_minutes_ago` minut před `NOW`."""
    for i, value in enumerate(values):
        db.add(
            GlucoseReading(
                user_id=USER,
                value=value,
                timestamp=NOW - timedelta(minutes=first_minutes_ago + i * step_min),
                source=source,
                is_calibration=is_calibration,
                is_deleted=is_deleted,
                quality_flag=quality_flag,
                idempotency_key=f"{tag}-{source}-{i}",
            )
        )
    await db.commit()


async def _stats(db, *, tir_low=3.9, tir_high=10.0, **kwargs):
    return await cws.compute_window_stats(
        db, USER, now=NOW, tir_low=tir_low, tir_high=tir_high,
        use_cache=False, **kwargs,
    )


# ═══════════════════════════════════════════════════════════════════════════
#  1. Šťastný případ
# ═══════════════════════════════════════════════════════════════════════════

async def test_happy_path_returns_all_five_numbers(db) -> None:
    """TIR, % nízko, % vysoko, průměr a počet měření za posuvných 24 h."""
    await _insert(db, BASE_VALUES)

    stats = await _stats(db)

    assert stats is not None
    assert stats.window_h == 24
    assert (stats.tir, stats.tbr, stats.tar) == (50.0, 25.0, 25.0)
    assert stats.avg == 7.25
    assert stats.count == 20
    assert (stats.tir_low, stats.tir_high) == (3.9, 10.0)


async def test_only_the_last_24_hours_count(db) -> None:
    """Okno je POSUVNÉ — starší čtení do procent nesmí."""
    await _insert(db, BASE_VALUES)                       # v okně
    await _insert(db, [20.0] * 40, first_minutes_ago=25 * 60, tag="old")

    stats = await _stats(db)

    assert stats.count == 20
    assert stats.tar == 25.0  # 40 hyperglykémií zpoza okna se nepřimíchalo


async def test_the_window_never_reaches_into_the_future(db) -> None:
    """Rozhozené hodiny zařízení nesmí do okna propašovat, co se nestalo."""
    await _insert(db, BASE_VALUES)
    # step_min=-5 → řada jde od NOW+60 min dál do budoucnosti.
    await _insert(db, [20.0] * 20, first_minutes_ago=-60, step_min=-5,
                  tag="future")

    stats = await _stats(db)

    assert stats.count == 20
    assert stats.tar == 25.0


# ═══════════════════════════════════════════════════════════════════════════
#  2. ⭐⭐ FILTR KVALITY — fantomové hodnoty se nepočítají
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("flag", sorted(cgm_guard.STATS_EXCLUDED_FLAGS))
async def test_phantom_readings_never_reach_the_statistics(db, flag) -> None:
    """⭐ NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    Senzor mimo tělo (`frozen`), po expiraci, ve warm-upu nebo neaktivní dává
    hodnoty, které se nikdy nestaly. Report je do TIR/GMI/CV nepočítá — a
    hodinky nesmí taky. Kdyby ano, ukázalo by zápěstí jiné číslo než dokument
    pro lékařku.
    """
    await _insert(db, BASE_VALUES)
    clean = await _stats(db)

    # Deset fantomových hyperglykémií — kdyby prošly, TAR by vyletěl.
    await _insert(db, [20.0] * 10, quality_flag=flag, tag="phantom")
    with_phantoms = await _stats(db)

    assert with_phantoms == clean, f"příznak {flag!r} se dostal do statistik"
    assert with_phantoms.count == 20


async def test_weak_flag_trend_unreliable_still_counts(db) -> None:
    """⚠️ `trend_unreliable` se ZÁMĚRNĚ nevylučuje — chybějící šipka není
    špatná hodnota. Report to má stejně (`STATS_EXCLUDED_FLAGS` ho neobsahuje);
    vyloučit ho by ubralo legitimní data hned po startu každé session."""
    await _insert(db, BASE_VALUES)
    await _insert(
        db, [7.0] * 10, quality_flag=cgm_guard.FLAG_TREND_UNRELIABLE, tag="weak",
    )

    stats = await _stats(db)

    assert stats.count == 30
    assert stats.tir == round(20 / 30 * 100, 1)  # 10 nízko/vysoko z 30


async def test_historic_rows_without_a_flag_pass(db) -> None:
    """`quality_flag IS NULL` = data z doby před guardem (migrace 0069).
    Zpětná ztráta dat je zakázaná."""
    await _insert(db, BASE_VALUES, quality_flag=None)
    assert (await _stats(db)).count == 20


async def test_the_quality_filter_is_literally_the_reports_one(db) -> None:
    """⛔ Regrese: žádná vlastní kopie podmínky nad `quality_flag`.

    Porovnává se ZKOMPILOVANÁ podmínka reportu (`export_report`) s tou, kterou
    staví modul hodinek. Kdyby si někdo napsal vlastní `notin_`, tenhle test
    spadne dřív, než se čísla rozejdou v ordinaci.
    """
    import inspect

    from routers import export_report

    assert str(export_report.cgm_quality_clause()) == str(
        cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag)
    )
    # A modul hodinek tu podmínku VOLÁ, nestaví si vlastní.
    source = inspect.getsource(cws)
    assert "cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag)" in source
    assert "STATS_EXCLUDED_FLAGS" not in source.replace(
        ":data:`STATS_EXCLUDED_FLAGS`", ""
    ), "vlastní práce s množinou příznaků místo sdílené podmínky"


# ═══════════════════════════════════════════════════════════════════════════
#  3. Ostatní filtry — shodné s reportem
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "kwargs",
    [
        {"source": "manual"},      # prst z glukometru není senzor
        {"source": "mock"},        # testovací data
        {"is_calibration": True},  # kalibrace není průběžné měření
        {"is_deleted": True},      # smazané uživatelem
    ],
)
async def test_non_sensor_rows_are_excluded(db, kwargs) -> None:
    """Tytéž čtyři výjimky, jaké má report (`CGM_SENSOR_ONLY`)."""
    await _insert(db, BASE_VALUES)
    await _insert(db, [20.0] * 20, tag="junk", **kwargs)

    stats = await _stats(db)

    assert stats.count == 20
    assert stats.tar == 25.0


async def test_two_sensors_are_never_mixed(db) -> None:
    """⛔ Libre (~1/min) a Dexcom (~1/5 min) slít nelze — hustší zdroj by TIR
    přetáhl k sobě. Arbitráž se sdílí s reportem (`_resolve_cgm_sources`)."""
    await _insert(db, BASE_VALUES, source="libre3", step_min=1, tag="libre")
    await _insert(db, [20.0] * 20, source="dexcom_g7", step_min=5, tag="dex")

    stats = await _stats(db)

    # Vybral se PRÁVĚ JEDEN zdroj — ne 40 čtení dohromady.
    assert stats.count == 20
    assert stats.tar in (25.0, 100.0)


# ═══════════════════════════════════════════════════════════════════════════
#  4. ⭐ Málo dat → null, NE nula
# ═══════════════════════════════════════════════════════════════════════════

async def test_not_enough_data_returns_none_not_zero(db) -> None:
    """⛔ Nula je tvrzení „byl jsi 0 % času v cíli" — u nového uživatele lež,
    a na displeji vypadá stejně jako katastrofa. Widget umí „nedostupne"."""
    await _insert(db, [7.0] * (cws.MIN_READINGS - 1))
    assert await _stats(db) is None


async def test_exactly_at_the_threshold_it_already_counts(db) -> None:
    await _insert(db, [7.0] * cws.MIN_READINGS)
    stats = await _stats(db)
    assert stats is not None and stats.tir == 100.0


async def test_no_data_at_all_returns_none(db) -> None:
    assert await _stats(db) is None


async def test_a_freshly_started_sensor_does_not_fake_a_number(db) -> None:
    """Po výměně senzoru může být v okně 200 čtení, ale z vítězného zdroje
    jen pár. I tehdy je poctivá odpověď `null`."""
    await _insert(db, [7.0] * 200, source="libre3", step_min=1, tag="old-sensor")
    await _insert(db, [7.0] * 3, source="dexcom_g7", tag="new-sensor")

    stats = await _stats(db, min_readings=50)
    # Vyhrát může jen zdroj, který má dost dat; jinak `null`.
    assert stats is None or stats.count >= 50


# ═══════════════════════════════════════════════════════════════════════════
#  5. ⭐ Prahy z NASTAVENÍ UŽIVATELE
# ═══════════════════════════════════════════════════════════════════════════

def test_targets_come_from_the_profile_exactly_like_the_report() -> None:
    """Tatáž větev jako `export_report.build_report_data` (~ř. 4943):
    `float(up.target_low) if up and up.target_low else 3.9`."""
    assert cws.resolve_targets(4.5, 9.0) == (4.5, 9.0)
    assert cws.resolve_targets(None, None) == (3.9, 10.0)
    # Nula jako cílová mez nedává smysl → propadne na výchozí (jako v reportu).
    assert cws.resolve_targets(0, 0) == (3.9, 10.0)


async def test_user_targets_change_the_bands(db) -> None:
    """Prahy se NEDRÁTUJÍ. Uživatel s cílem 4,5–9,0 musí dostat svoje pásma."""
    await _insert(db, BASE_VALUES)

    default = await _stats(db)
    narrow = await _stats(db, tir_low=4.5, tir_high=9.0)

    assert default.tir == 50.0
    # 7,0 pořád v cíli; 12,0 nad 9,0; 3,0 pod 3,9.
    assert narrow.tir == 50.0
    assert narrow.tir_high == 9.0
    # 5× 12,0 je nad OBĚMA prahy → TAR se nemění, ale kdyby byl práh 11,0…
    assert (await _stats(db, tir_high=11.0)).tar == 25.0


async def test_bands_need_not_sum_to_100_and_that_is_correct(db) -> None:
    """⚠️ `tbr` má FIXNÍ klinický práh 3,9 (ATTD 2019), `tir` začíná na prahu
    pacienta. U cíle 4,5–9,0 tedy hodnoty 3,9–4,5 nejsou ani v cíli, ani
    „nízko" — a v součtu chybí. Report se chová stejně.
    ⛔ Widget proto NESMÍ jedno pásmo dopočítávat z ostatních."""
    await _insert(db, [4.2] * 20)

    stats = await _stats(db, tir_low=4.5, tir_high=9.0)

    assert (stats.tir, stats.tbr, stats.tar) == (0.0, 0.0, 0.0)
    assert stats.sums_to_100 is False
    assert stats.count == 20  # data tam JSOU, jen nepatří do žádného pásma
    # ⭐ …ale ROZKLAD dle prahů pacienta dá 100 % i tady: 4,2 je pod cílem 4,5.
    assert stats.below == 100.0
    assert stats.bands_sum_to_100 is True


# ═══════════════════════════════════════════════════════════════════════════
#  5b. ⭐⭐ TROJICE NA DISPLEJI SE MUSÍ SEČÍST NA 100 %
#      (nález 2026-08-27: hodinky ukázaly 17 + 88 + 0 = 105 %)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "tir_low,tir_high",
    [
        (3.5, 10.0),   # ⭐ cíl POD klinickým prahem → dřív se pásma překrývala
        (3.9, 10.0),   # výchozí (ADA) — `below` musí být shodné s `tbr`
        (4.5, 9.0),    # cíl NAD klinickým prahem → dřív v součtu chyběla díra
    ],
)
async def test_display_bands_always_sum_to_100(db, tir_low, tir_high) -> None:
    """⛔ REGRESE na reálný nález: tři čísla pod popisky „pod cílem / v cíli /
    nad cílem" každý čte jako rozdělení celku — MUSÍ dát 100 %.

    Data schválně obsahují hodnoty ve všech kritických pásmech, hlavně mezi
    3,5 a 3,9 (tam vznikal překryv) a mezi 3,9 a 4,5 (tam vznikala díra).
    """
    values = [2.8, 3.2, 3.6, 3.7, 3.85, 4.0, 4.2, 4.4, 4.6,
              5.5, 6.6, 7.7, 8.8, 9.4, 9.9, 10.5, 11.0, 13.0, 14.5, 7.0]
    await _insert(db, values)

    stats = await _stats(db, tir_low=tir_low, tir_high=tir_high)

    assert stats.bands_sum_to_100 is True, (
        f"pod cílem {stats.below} + v cíli {stats.tir} + nad cílem {stats.tar} "
        f"= {stats.below + stats.tir + stats.tar}"
    )
    if abs(tir_low - 3.9) < 0.05:
        # U výchozího cíle je „pod cílem" a klinické TBR totéž číslo.
        assert stats.below == stats.tbr


async def test_the_reported_105_percent_case(db) -> None:
    """⭐ Přesně to, co bylo vidět na hodinkách 2026-08-27.

    Cíl 3,5–10,0. Hodnoty mezi 3,5 a 3,9 patřily zároveň do „v cíli" (práh
    pacienta) i do „nízko" (fixní 3,9) — a součet přelezl sto procent.
    """
    # 3× pod 3,5 | 2× v pásmu 3,5–3,9 (překryv) | 15× jasně v cíli
    values = [3.1, 3.2, 3.4] + [3.6, 3.8] + [6.0] * 15
    await _insert(db, values)

    stats = await _stats(db, tir_low=3.5, tir_high=10.0)

    # Stará trojice (klinické TBR + TIR + TAR) je pořád „přes sto" — a je to
    # tak správně, protože každé číslo měří něco jiného.
    assert stats.tbr == 25.0            # < 3,9
    assert stats.tir == 85.0            # 3,5–10,0
    assert stats.tar == 0.0
    assert stats.sums_to_100 is False   # 110 % — proto se takhle NEZOBRAZUJE

    # ⭐ Trojice, kterou widget kreslí do sloupců, sedí na 100 %.
    assert stats.below == 15.0          # < 3,5
    assert stats.bands_sum_to_100 is True


# ═══════════════════════════════════════════════════════════════════════════
#  6. ⭐⭐ SHODA S REPORTEM
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "tir_low,tir_high", [(3.9, 10.0), (4.5, 9.0), (3.9, 7.8), (4.0, 12.0)]
)
async def test_same_data_give_the_same_tir_as_the_report(
    db, tir_low, tir_high
) -> None:
    """⭐ Jediná skutečná pojistka proti rozejití.

    Vpravo je DOSLOVA to, co dělá `export_report.build_report_data`
    (ř. 5027–5031 a 5013–5014) — tatáž funkce, tytéž prahy, totéž zaokrouhlení.
    """
    values = BASE_VALUES + [3.5, 4.2, 8.1, 9.5, 13.0, 15.2, 6.6, 5.4]
    await _insert(db, values)

    stats = await _stats(db, tir_low=tir_low, tir_high=tir_high)

    bands = gs.glucose_band_percentages(values, tir_low=tir_low, tir_high=tir_high)
    avg, _sd, _cv = gs.mean_sd_cv(values)
    assert stats.tir == round(bands["tir"], 1)
    assert stats.tbr == round(bands["tbr1"], 1)
    assert stats.tar == round(bands["tar1"], 1)
    # ⭐ 2026-08-27: i pásmo „pod cílem" musí být totéž číslo, jaké report
    # tiskne do pruhu „Cas v rozmezich" (`ReportCGMData.below_target_percent`).
    assert stats.below == round(bands["below_target"], 1)
    assert stats.avg == round(avg, 2)
    assert stats.count == len(values)


def test_tir_is_never_defined_twice() -> None:
    """⛔ Regrese na AUD8-004: definice pásem smí být JEDNA — sdílená funkce.

    V modulu hodinek nesmí být vlastní nerovnost ani vlastní SQL agregace.
    """
    import inspect

    source = inspect.getsource(cws)
    assert "gs.glucose_band_percentages" in source
    assert "gs.mean_sd_cv" in source
    for forbidden in ("case(", "func.count", "func.avg", "3.9 <=", "<= 10.0"):
        assert forbidden not in source, f"vlastní definice pásem: {forbidden!r}"


def test_the_non_sensor_source_list_matches_the_report() -> None:
    """Report vylučuje `manual` a `mock` (`_load_cgm_sources`) — a hodinky taky."""
    import inspect

    from routers import export_report

    assert cws.NON_SENSOR_SOURCES == ("manual", "mock")
    assert 'notin_(("manual", "mock"))' in inspect.getsource(
        export_report._load_cgm_sources
    )


# ═══════════════════════════════════════════════════════════════════════════
#  7. Cache
# ═══════════════════════════════════════════════════════════════════════════

async def test_cache_is_keyed_by_the_targets(db) -> None:
    """⚠️ Změna cílového rozmezí nesmí čekat na vypršení TTL — jinak by
    hodinky ještě minutu barvily podle starých prahů."""
    await _insert(db, BASE_VALUES)

    wide = await cws.compute_window_stats(
        db, USER, now=NOW, tir_low=3.9, tir_high=10.0)
    narrow = await cws.compute_window_stats(
        db, USER, now=NOW, tir_low=3.9, tir_high=6.5)

    assert wide.tir_high == 10.0 and narrow.tir_high == 6.5
    # Při horní mezi 6,5 spadne i deset čtení o 7,0 nad cíl.
    assert narrow.tar == 75.0 > wide.tar


async def test_cache_returns_the_same_answer_within_ttl(db) -> None:
    """Chrání proti dvěma voláním těsně za sebou (background service + widget,
    retry po timeoutu BLE, druhé zařízení) — ne proti kadenci 5 min."""
    await _insert(db, BASE_VALUES)
    first = await cws.compute_window_stats(
        db, USER, now=NOW, tir_low=3.9, tir_high=10.0)

    # Data se změní, ale do TTL se to na výsledku neprojeví.
    await _insert(db, [20.0] * 20, tag="after")
    second = await cws.compute_window_stats(
        db, USER, now=NOW, tir_low=3.9, tir_high=10.0)
    assert second == first

    cws.clear_cache()
    third = await cws.compute_window_stats(
        db, USER, now=NOW, tir_low=3.9, tir_high=10.0)
    assert third.count == 40


def test_cache_ttl_cannot_hide_more_than_one_reading() -> None:
    """60 s < nejhustší kadence CGM (Libre ~1 čtení/min)."""
    assert cws.CACHE_TTL_S <= 60.0


# ═══════════════════════════════════════════════════════════════════════════
#  8. Endpoint /current — tvar odpovědi
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def _no_iob(monkeypatch):
    """IOB je v `/current` samostatná (těžká) větev — tenhle soubor testuje
    statistiky, ne inzulinový ledger. Nahrazuje se konstantou, aby SQLite
    nemusela mít celé schéma dávek."""
    from services import bolus_calculator_service as bcs

    async def _fake(_db, _user_id):
        return 1.5

    async def _fake_age(_db, _user_id, _now):
        return 600

    monkeypatch.setattr(bcs, "_compute_server_iob", _fake)
    monkeypatch.setattr(garmin_ciq, "_newest_dose_age_seconds", _fake_age)


async def _call_current(db, monkeypatch):
    """Zavolá endpoint s `now` zafixovaným na NOW (data testu jsou k němu)."""
    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(garmin_ciq, "datetime", _FixedDatetime)
    ctx = garmin_ciq.DeviceContext(
        user=type("U", (), {"id": USER})(), jti=None, token_device_id="ciq-1"
    )
    return await garmin_ciq.get_current(ctx=ctx, db=db)


@pytest.mark.usefixtures("_no_iob")
async def test_current_carries_thresholds_and_stats(db, monkeypatch) -> None:
    """Přesný tvar, který potřebuje widget."""
    await _insert(db, BASE_VALUES, first_minutes_ago=1, step_min=5)
    await db.execute(
        text(
            "INSERT INTO user_profiles (user_id, target_low, target_high,"
            " timezone, data_source_preferences)"
            " VALUES (:u, 4.5, 9.0, 'Europe/Prague', '{}')"
        ),
        {"u": USER},
    )
    await db.commit()

    resp = await _call_current(db, monkeypatch)

    assert resp.unit == "mmol/L"
    # ⭐ Prahy z PROFILU, ne z konstant.
    assert (resp.low_threshold, resp.high_threshold) == (4.5, 9.0)
    assert resp.stats is not None
    assert resp.stats.window_h == 24
    assert resp.stats.avg_window_h == 24
    assert resp.stats.count == 20
    assert resp.stats.avg == 7.2  # 7,25 zaokrouhleno na displej (1 des. místo)


@pytest.mark.usefixtures("_no_iob")
async def test_current_sends_thresholds_in_the_displayed_unit(
    db, monkeypatch
) -> None:
    """⚠️ Hodinky nic nepřepočítávají. Porovnat 3.9 s hodnotou v mg/dL by
    obarvilo úplně všechno."""
    await _insert(db, BASE_VALUES, first_minutes_ago=1)
    await db.execute(
        text("INSERT INTO user_app_settings (user_id, settings) VALUES (:u, :s)"),
        {"u": USER, "s": json.dumps({"glucose_unit": "mg/dL"})},
    )
    await db.commit()

    resp = await _call_current(db, monkeypatch)

    assert resp.unit == "mg/dL"
    assert (resp.low_threshold, resp.high_threshold) == (70.0, 180.0)
    # 7,25 × 18 = 130,5 → `round()` (bankéřské, stejné jako u `glucose`) = 130.
    assert resp.stats.avg == 130.0
    # Procenta zůstávají procenty — ta se nepřevádějí.
    assert resp.stats.tir == 50.0


@pytest.mark.usefixtures("_no_iob")
async def test_current_sends_null_stats_when_there_is_little_data(
    db, monkeypatch
) -> None:
    """⛔ `null`, ne nuly. Jedno čerstvé čtení stačí na glykémii, ne na TIR."""
    await _insert(db, [7.0], first_minutes_ago=1)

    resp = await _call_current(db, monkeypatch)

    assert resp.glucose == 7.0          # displej glykémie funguje
    assert resp.stats is None           # statistiky se nevymýšlejí
    assert resp.low_threshold == 3.9    # prahy platí i bez statistik


def test_json_keys_match_what_the_widget_already_reads() -> None:
    """⛔ Zámek na kontrakt v1.7.

    Widget (`GlucoBiteWidget/source/GlucoBiteCurrent.mc`, verze 1.2.0) čte
    `low_threshold`, `high_threshold` a ze `stats` klíče `tir`, `tar`, `tbr`,
    `window_h`, `avg`, `avg_window_h` — má je **zadrátované jako řetězce**.
    Přejmenování kteréhokoli z nich se na serveru nijak neprojeví a na
    hodinkách se tiše vrátí „nedostupne". Proto tenhle test.
    """
    # ⭐ v1.9 (2026-08-27): přibylo `below` — % pod cílem UŽIVATELE. Widget
    # z něj kreslí levý sloupec, protože `below + tir + tar` je rozdělení
    # celku; `tbr` (fixní 3,9) čte dál, ale ukazuje ho jako samostatný řádek.
    widget_reads = {"tir", "tar", "tbr", "below", "window_h", "avg",
                    "avg_window_h", "count"}
    stats_fields = set(garmin_ciq.CurrentStats.model_fields)
    assert widget_reads <= stats_fields
    assert stats_fields == widget_reads

    top = set(garmin_ciq.CurrentResponse.model_fields)
    assert {"low_threshold", "high_threshold", "stats"} <= top


def test_new_fields_are_optional_so_old_widgets_survive() -> None:
    """Server se nasazuje dřív než hodinky — starý widget nesmí spadnout.
    Všechna nová pole mají výchozí hodnotu (a Monkey C neznámé klíče ignoruje).
    """
    fields = garmin_ciq.CurrentResponse.model_fields
    for name in ("low_threshold", "high_threshold", "stats"):
        assert name in fields
        assert not fields[name].is_required(), f"{name} musí být volitelné"

    minimal = garmin_ciq.CurrentResponse(
        unit="mmol/L", trend="flat", trend_arrow="→",
        server_time=int(NOW.timestamp()), stale=False,
    )
    assert minimal.stats is None


def test_statistics_never_become_an_alarm_or_a_dose() -> None:
    """⛔ Hodinky jsou displej, ne budík — ani nová obrazovka to nemění."""
    import inspect

    source = inspect.getsource(cws)
    for forbidden in (
        "notification_service", "send_notification",
        "suggest_bolus", "calculate_bolus", "worst_case_per_source",
    ):
        assert forbidden not in source, f"do statistik se dostalo {forbidden!r}"
