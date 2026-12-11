"""W-CIF 2 (23. 10. 2026) — „čas od posledního píchnutí" + zarovnaný Dexcom sync.

CO SE TÍMHLE HLÍDÁ
------------------
1. ``/garmin-ciq/current`` → ``last_bolus_ago_s`` = stáří poslední dávky
   **rychlého** inzulinu (majitel: „jen rychlý (bolus)"), ⛔ priming, ⛔ smazané,
   ⛔ dlouhodobý; žádná dávka ⇒ ``null`` (⛔ 0). Selhání ⛔ nesmí vzít glykémii.
2. ``tasks.dexcom_sync.next_sleep_seconds`` — tik se časuje na příchod další
   hodnoty (poslední čtení + 5 min + 45 s), mešká-li ⇒ za 1 min, dlouho nic
   (> 15 min) nebo nic ⇒ klidných 5 min. Vždy v ``[60, 300]``.

Dnes spadne → po opravě projde: před W-CIF 2 pole ani funkce neexistovaly.

DB: in-memory SQLite. Spuštění (z backend/):
    pytest tests/test_wcif2_bolus_a_zarovnani_2026_10_23.py -q --noconftest
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine  # noqa: E402

from routers import garmin_ciq  # noqa: E402
from tasks import dexcom_sync as ds  # noqa: E402

NOW = datetime(2026, 10, 23, 20, 0, tzinfo=timezone.utc)
USER = 1


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — vlastní SQLite."""
    yield


# ═══════════════════════════════════════════════════════════════════════════
#  1. Poslední bolus
# ═══════════════════════════════════════════════════════════════════════════

@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        # ⚠️ Jen sloupce, které dotaz čte (ORM model má typy PostgreSQL).
        await conn.exec_driver_sql(
            "CREATE TABLE insulin_doses ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT, user_id INTEGER NOT NULL,"
            " timestamp TIMESTAMP NOT NULL, insulin_type TEXT NOT NULL,"
            " is_prime BOOLEAN NOT NULL DEFAULT 0, is_deleted BOOLEAN NOT NULL DEFAULT 0)"
        )
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


async def _davka(db, min_ago: int, typ: str, *, prime: bool = False, deleted: bool = False) -> None:
    await db.execute(
        text("INSERT INTO insulin_doses (user_id, timestamp, insulin_type, is_prime, is_deleted)"
             " VALUES (:u, :t, :ty, :p, :d)"),
        {"u": USER, "t": (NOW - timedelta(minutes=min_ago)).replace(tzinfo=None),
         "ty": typ, "p": prime, "d": deleted},
    )
    await db.commit()


async def test_posledni_bolus_jen_rychly_inzulin_2026_10_23(db) -> None:
    await _davka(db, 30, "long")          # dlouhodobý novější ⇒ ⛔ nepočítá se
    await _davka(db, 10, "rapid", prime=True)   # plnění pera ⇒ ⛔
    await _davka(db, 5, "rapid", deleted=True)  # smazaná ⇒ ⛔
    await _davka(db, 135, "rapid")        # ⭐ tohle je poslední bolus

    age = await garmin_ciq._newest_dose_age_seconds(db, USER, NOW, insulin_type="rapid")

    assert age == 135 * 60


async def test_bez_bolusu_je_null_nikdy_nula_2026_10_23(db) -> None:
    await _davka(db, 20, "long")

    age = await garmin_ciq._newest_dose_age_seconds(db, USER, NOW, insulin_type="rapid")

    assert age is None


async def test_bez_parametru_beze_zmeny_vsechny_typy_2026_10_23(db) -> None:
    """Vstup IOB (`iob_measured_ago_s`) dál bere všechny typy."""
    await _davka(db, 30, "long")
    await _davka(db, 135, "rapid")

    assert await garmin_ciq._newest_dose_age_seconds(db, USER, NOW) == 30 * 60


def test_odpoved_ma_pole_last_bolus_ago_s_volitelne_2026_10_23() -> None:
    f = garmin_ciq.CurrentResponse.model_fields["last_bolus_ago_s"]
    assert not f.is_required()
    minimal = garmin_ciq.CurrentResponse(
        unit="mmol/L", trend="flat", trend_arrow="→",
        server_time=int(NOW.timestamp()), stale=False,
    )
    assert minimal.last_bolus_ago_s is None


# ═══════════════════════════════════════════════════════════════════════════
#  2. Zarovnaný Dexcom sync
# ═══════════════════════════════════════════════════════════════════════════

def _pred(sec: int) -> datetime:
    return NOW - timedelta(seconds=sec)


def test_ceka_na_prichod_dalsi_hodnoty_2026_10_23() -> None:
    """Čtení před 2 min ⇒ další za 5 min + 45 s ⇒ spát 3 min 45 s."""
    assert ds.next_sleep_seconds([_pred(120)], NOW) == 300 + 45 - 120


def test_meskajici_hodnota_zkusi_za_minutu_2026_10_23() -> None:
    assert ds.next_sleep_seconds([_pred(330)], NOW) == 60


def test_dlouho_nic_klidnych_5_min_2026_10_23() -> None:
    """Senzor vypadl (> 15 min) ⇒ ⛔ bombardovat Dexcom à 1 min."""
    assert ds.next_sleep_seconds([_pred(20 * 60)], NOW) == 300


def test_bez_dat_klidnych_5_min_2026_10_23() -> None:
    assert ds.next_sleep_seconds([], NOW) == 300


def test_cerstve_cteni_nikdy_vic_nez_5_min_2026_10_23() -> None:
    assert ds.next_sleep_seconds([_pred(0)], NOW) == 300


def test_vic_uzivatelu_bere_nejblizsi_2026_10_23() -> None:
    assert ds.next_sleep_seconds([_pred(30), _pred(240)], NOW) == 300 + 45 - 240


def test_cas_z_budoucnosti_se_ignoruje_2026_10_23() -> None:
    assert ds.next_sleep_seconds([NOW + timedelta(minutes=3)], NOW) == 300


def test_naivni_cas_z_db_je_utc_2026_10_23() -> None:
    naive = (NOW - timedelta(seconds=120)).replace(tzinfo=None)
    assert ds.next_sleep_seconds([naive], NOW) == 300 + 45 - 120
