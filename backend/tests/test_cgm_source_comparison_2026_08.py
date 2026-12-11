"""D4 (2026-08): porovnání dvou CGM zdrojů, které běžely současně.

Co se hlídá:
  * sekce se NEZOBRAZÍ, když běžel jen jeden senzor (nebo když se dva senzory
    jen vystřídaly a nepřekrývaly se),
  * párování je „nejbližší soused, kotva = řidší zdroj", žádné měření se
    nepoužije dvakrát (jinak by jeden odchýlený bod vstoupil do statistiky 5×),
  * práh „rozpor" se PŘEBÍRÁ z `services/cgm_source_priority.py` a nemá vlastní
    definici — v projektu smí být jen jedna,
  * počítá se jen ze senzorových hodnot, které prošly kontrolou kvality
    (manual/mock se do porovnání nedostanou).

Bez PostgreSQL:
    python -m pytest tests/test_cgm_source_comparison_2026_08.py -q --noconftest
"""
import inspect
import os
from datetime import datetime, timedelta, timezone

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from services import cgm_source_comparison as csc  # noqa: E402
from services import cgm_source_priority as csp  # noqa: E402


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


T0 = datetime(2026, 8, 20, 6, 0, tzinfo=timezone.utc)

# ID zdroju se berou z REGISTRU (cgm_ingest_guard), ne natvrdo — jinak by test
# lhal ve chvili, kdy se registr prejmenuje nebo pribude dalsi CGM.
LIBRE = csc.csp.source_id_for_reading("libre_api")
DEXCOM = csc.csp.source_id_for_reading("dexcom_share")


class _Row:
    """Minimum, co compare_rows od řádku potřebuje (jako Row z SQLAlchemy)."""

    __slots__ = ("timestamp", "value", "source")

    def __init__(self, ts, value, source):
        self.timestamp = ts
        self.value = value
        self.source = source


def _stream(source, *, minutes_step, hours, value_fn, start=T0):
    """Vyrobí pravidelný proud čtení jednoho zdroje."""
    out = []
    n = int(hours * 60 / minutes_step)
    for i in range(n):
        ts = start + timedelta(minutes=i * minutes_step)
        out.append(_Row(ts, value_fn(i), source))
    return out


def _libre(hours=8, offset=0.0, start=T0):
    # Libre ~1/min, hladký sinus kolem 7 mmol/L (bez sinusu by se nedal odlišit
    # posun senzorů od posunu v čase).
    return _stream("libre_api", minutes_step=1, hours=hours, start=start,
                   value_fn=lambda i: 7.0 + offset + 0.5 * ((i % 120) / 120.0))


def _dexcom(hours=8, offset=0.0, start=T0):
    # Dexcom ~1/5 min, stejná křivka posunutá o `offset`.
    return _stream("dexcom_share", minutes_step=5, hours=hours, start=start,
                   value_fn=lambda i: 7.0 + offset + 0.5 * (((i * 5) % 120) / 120.0))


# ── 1) Sekce se nezobrazí, když nejsou dva souběžné zdroje ──────────────────

def test_jediny_zdroj_sekci_nezobrazi():
    out = csc.compare_rows(_libre())
    assert out["available"] is False
    assert out["reason"] == "single_source"


def test_manual_a_mock_nejsou_senzory():
    """Ruční glukometr ani mock nesmí vyrobit „druhý zdroj"."""
    rows = _libre(hours=4)
    rows += [_Row(T0 + timedelta(minutes=i * 30), 6.5, "manual") for i in range(8)]
    rows += [_Row(T0 + timedelta(minutes=i * 5), 6.5, "mock") for i in range(48)]
    out = csc.compare_rows(rows)
    assert out["available"] is False
    assert out["reason"] == "single_source"
    assert [s["source_id"] for s in out["sources"]] == [LIBRE]


def test_prechod_bez_soubehu_nevyrobi_porovnani():
    """Libre skončí, Dexcom teprve začne → není co porovnávat."""
    rows = _libre(hours=6) + _dexcom(hours=6, start=T0 + timedelta(hours=7))
    out = csc.compare_rows(rows)
    assert out["available"] is False
    assert out["reason"] == "not_enough_pairs"


# ── 2) Souběh: základní statistika ──────────────────────────────────────────

def test_soubeh_dvou_senzoru_spocita_bias_a_rozptyl():
    """Dexcom čte systematicky o 1,0 mmol/L níž → bias +1,0 ve prospěch Libre."""
    out = csc.compare_rows(_libre(hours=8) + _dexcom(hours=8, offset=-1.0))
    assert out["available"] is True
    pair = out["pairs"][0]
    assert pair["a"]["source_id"] == LIBRE
    assert pair["b"]["source_id"] == DEXCOM
    # Kladné = zdroj A (Libre) čte výš.
    assert pair["mean_diff"] == pytest.approx(1.0, abs=0.1)
    # Posun je konstantní → rozptyl kolem něj musí být zanedbatelný.
    assert pair["sd_diff"] < 0.15
    # 1,0 mmol/L je POD podlahou 1,7 → to není rozpor, to je běžný provoz.
    assert pair["discordant"] == 0


def test_pokryti_per_zdroj():
    out = csc.compare_rows(_libre(hours=8) + _dexcom(hours=8))
    by_id = {s["source_id"]: s for s in out["sources"]}
    assert by_id[LIBRE]["readings"] == 8 * 60
    assert by_id[DEXCOM]["readings"] == 8 * 12
    # Kadence odvozená z dat, ne hádaná.
    assert by_id[LIBRE]["readings_per_day"] == pytest.approx(1440, rel=0.02)
    assert by_id[DEXCOM]["readings_per_day"] == pytest.approx(288, rel=0.02)


def test_pocet_dvojic_odpovida_ridsimu_zdroji():
    """Kotva je řidší zdroj → dvojic je ~tolik, kolik má bodů Dexcom.

    Kdyby se kotvilo na hustším Libre, vyšlo by ~2 900 dvojic (každý bod
    Dexcomu použitý 5×) a statistika by byla falešně „jistá".
    """
    out = csc.compare_rows(_libre(hours=8) + _dexcom(hours=8))
    pair = out["pairs"][0]
    assert pair["anchor_source_id"] == DEXCOM
    assert pair["dense_source_id"] == LIBRE
    assert pair["n_pairs"] <= 8 * 12
    assert pair["n_pairs"] >= 8 * 12 - 2


def test_zadny_bod_hustsiho_zdroje_dvakrat():
    anchors = [(T0 + timedelta(minutes=5 * i), 7.0) for i in range(20)]
    dense = [(T0 + timedelta(minutes=5 * i, seconds=10), 7.0) for i in range(20)]
    matched = csc._pair_nearest(anchors, dense)
    partners = [m[3] for m in matched]  # delta_t
    assert len(matched) == 20
    assert all(p <= csc.PAIR_WINDOW.total_seconds() for p in partners)


def test_dvojice_mimo_okno_se_neparuji():
    """Libre s 15min mezerou → část kotev partnera v okně ±2,5 min nenajde."""
    anchors = [(T0 + timedelta(minutes=5 * i), 7.0) for i in range(60)]
    dense = [(T0 + timedelta(minutes=15 * i), 7.0) for i in range(20)]
    matched = csc._pair_nearest(anchors, dense)
    assert 0 < len(matched) < len(anchors)
    assert all(m[3] <= csc.PAIR_WINDOW.total_seconds() for m in matched)


# ── 3) Práh „rozpor" — jediná definice v projektu ────────────────────────────

def test_prah_je_prevzaty_z_cgm_source_priority():
    """Kdyby někdo změnil podlahu v cgm_source_priority, změní se i tady."""
    assert csc.discordance_threshold(5.0) == max(
        csp.DISCREPANCY_FLOOR_MMOL, csp.DISCREPANCY_RELATIVE * 5.0)
    # Podlaha platí u nízkých hodnot...
    assert csc.discordance_threshold(4.0) == csp.DISCREPANCY_FLOOR_MMOL
    # ...a nad ~11,3 mmol/L přebírá vedení relativní část.
    assert csc.discordance_threshold(16.0) == pytest.approx(2.4)


def test_modul_nema_vlastni_cislo_prahu():
    """Ochrana proti tomu, aby se 1.7 / 0.15 zkopírovalo do tohohle souboru."""
    src = inspect.getsource(csc)
    body = src.split('"""', 2)[-1]  # bez docstringu modulu
    assert "1.7" not in body
    assert "0.15" not in body


def test_rozpor_se_pocita_podle_prahu():
    """Rozdíl 2,5 mmol/L je nad podlahou 1,7 → 100 % dvojic je v rozporu."""
    out = csc.compare_rows(_libre(hours=6) + _dexcom(hours=6, offset=-2.5))
    pair = out["pairs"][0]
    assert pair["discordant"] == pair["n_pairs"]
    assert pair["discordant_pct"] == 100.0
    assert pair["mean_diff"] == pytest.approx(2.5, abs=0.1)


def test_bezny_rozdil_neni_rozpor():
    """0,5–1,5 mmol/L je NORMÁLNÍ provoz dvou CGM (viz cgm_source_priority)."""
    for offset in (-0.5, -1.0, -1.5):
        out = csc.compare_rows(_libre(hours=6) + _dexcom(hours=6, offset=offset))
        assert out["pairs"][0]["discordant_pct"] == 0.0, offset


def test_neshoda_v_hypoglykemii():
    """Jeden zdroj pod 3,9, druhý nad → to je ten klinicky důležitý případ."""
    libre = _stream("libre_api", minutes_step=1, hours=4, value_fn=lambda i: 4.2)
    dexcom = _stream("dexcom_share", minutes_step=5, hours=4, value_fn=lambda i: 3.5)
    pair = csc.compare_rows(libre + dexcom)["pairs"][0]
    assert pair["hypo_disagreement"] == pair["n_pairs"]
    assert pair["hypo_disagreement_pct"] == 100.0
    # 0,7 mmol/L je pod podlahou → NENÍ to „rozpor", ale hypo neshoda ano.
    assert pair["discordant"] == 0


# ── 4) Filtr kvality = stejný jako ve zbytku reportu ─────────────────────────

def test_filtr_kvality_deleguje_na_stejny_zdroj_pravdy():
    """`_base_filters` musí používat cgm_ingest_guard.stats_exclusion_clause —
    tedy DOSLOVA to, na co deleguje export_report.cgm_quality_clause()."""
    src = inspect.getsource(csc._base_filters)
    assert "stats_exclusion_clause" in src
    assert "is_calibration" in src
    assert "is_deleted" in src


def test_zdrojovy_predikat_se_zamerne_nepouziva():
    """Segmentový filtr CGM_SENSOR_ONLY by druhý zdroj z dotazu vyhodil úplně.

    Kontroluje se to tím, že si modul routery vůbec neimportuje (a nemůže si
    tedy segmentový filtr přitáhnout ani omylem — což zároveň drží pryč
    cyklický import services → routers → services).
    """
    src = inspect.getsource(csc)
    assert "from routers" not in src
    assert "import routers" not in src
    # Ve filtru nesmí být žádné omezení na JEDEN konkrétní zdroj.
    filters = inspect.getsource(csc._base_filters)
    assert "GlucoseReading.source ==" not in filters


def test_seznam_senzorovych_zdroju_z_registru():
    values = csc.sensor_source_values()
    assert "libre_api" in values and "dexcom_share" in values
    assert "manual" not in values and "mock" not in values


# ── 5) Odolnost ──────────────────────────────────────────────────────────────

def test_rozbita_data_nespadnou():
    rows = [
        _Row(None, 5.0, "libre_api"),
        _Row(T0, None, "libre_api"),
        _Row(T0, 5.0, None),
        _Row(T0, "nesmysl", "dexcom_share"),
    ]
    out = csc.compare_rows(rows)
    assert out["available"] is False


def test_naivni_razitko_se_bere_jako_utc():
    naive = datetime(2026, 8, 20, 6, 0)
    rows = [_Row(naive + timedelta(minutes=i), 7.0, "libre_api") for i in range(60)]
    rows += [_Row(naive + timedelta(minutes=5 * i), 7.0, "dexcom_share")
             for i in range(12)]
    out = csc.compare_rows(rows)
    assert out["available"] is False  # málo dvojic, ale hlavně: nespadlo to


# ── 6) DB vrstva (in-memory SQLite — bez PostgreSQL) ─────────────────────────
#
# ⚠️ SQLITE KVIRK: `server_default="false"` vyrobí v SQLite DEFAULT 'false'
# (řetězec), takže `is_calibration == False` by nic nenašlo. Na PostgreSQL
# (jediné produkční prostředí) je sloupec skutečný boolean a problém neexistuje.
# Proto se v těchhle testech oba příznaky nastavují explicitně.

async def _sqlite_session():
    from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine

    from models.base import Base
    from models.glucose_reading import GlucoseReading
    from models.user import User

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[User.__table__, GlucoseReading.__table__])
    session = AsyncSession(engine)
    session.add(User(id=1, email="a@b.c", username="x", hashed_password="h"))
    await session.flush()
    return session, engine


async def _close(session, engine):
    await session.close()
    await engine.dispose()


async def _insert(session, rows):
    import uuid

    from models.glucose_reading import GlucoseReading

    session.add_all([
        GlucoseReading(
            user_id=1, value=r.value, timestamp=r.timestamp, source=r.source,
            idempotency_key=str(uuid.uuid4()),
            is_calibration=False, is_deleted=False,   # viz SQLITE KVIRK výše
        )
        for r in rows
    ])
    await session.commit()


WINDOW = (T0 - timedelta(days=1), T0 + timedelta(days=2))


@pytest.mark.asyncio
async def test_db_soubeh_vrati_porovnani():
    session, engine = await _sqlite_session()
    await _insert(session, _libre(hours=12) + _dexcom(hours=12, offset=-1.0))
    try:
        out = await csc.build_cgm_source_comparison(session, 1, *WINDOW)
        assert out["available"] is True
        assert {s["source_id"] for s in out["sources"]} == {LIBRE, DEXCOM}
        assert out["pairs"][0]["mean_diff"] == pytest.approx(1.0, abs=0.1)
    finally:
        await _close(session, engine)


@pytest.mark.asyncio
async def test_db_jediny_zdroj_skonci_na_agregacnim_dotazu():
    """U uživatele s jedním senzorem se nesmí přenést ani jeden řádek."""
    session, engine = await _sqlite_session()
    await _insert(session, _libre(hours=12))
    try:
        out = await csc.build_cgm_source_comparison(session, 1, *WINDOW)
        assert out == {"available": False, "reason": "single_source"}
    finally:
        await _close(session, engine)


@pytest.mark.asyncio
async def test_db_prechod_mezi_senzory_neni_soubeh():
    """Libre skončí, Dexcom začne o den později → sekce se nezobrazí."""
    session, engine = await _sqlite_session()
    await _insert(session, _libre(hours=10)
                  + _dexcom(hours=10, start=T0 + timedelta(days=1)))
    try:
        out = await csc.build_cgm_source_comparison(session, 1, *WINDOW)
        assert out == {"available": False, "reason": "no_overlap"}
    finally:
        await _close(session, engine)


@pytest.mark.asyncio
async def test_db_soft_delete_a_kalibrace_se_nepocitaji():
    """Smazané a kalibrační hodnoty do porovnání zdrojů nepatří."""
    import uuid

    from models.glucose_reading import GlucoseReading

    session, engine = await _sqlite_session()
    await _insert(session, _libre(hours=12) + _dexcom(hours=12))
    session.add_all([
        GlucoseReading(user_id=1, value=30.0, timestamp=T0 + timedelta(minutes=3),
                       source="dexcom_share", idempotency_key=str(uuid.uuid4()),
                       is_calibration=False, is_deleted=True),
        GlucoseReading(user_id=1, value=30.0, timestamp=T0 + timedelta(minutes=4),
                       source="dexcom_share", idempotency_key=str(uuid.uuid4()),
                       is_calibration=True, is_deleted=False),
    ])
    await session.commit()
    try:
        out = await csc.build_cgm_source_comparison(session, 1, *WINDOW)
        # 30 mmol/L by jinak vystřelilo max_abs_diff do nebe.
        assert out["pairs"][0]["max_abs_diff"] < 1.0
    finally:
        await _close(session, engine)
