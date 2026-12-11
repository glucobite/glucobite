"""Health Connect — deduplikace a idempotence ingestu (AUD8-042).

PROC EXISTUJE
-------------
Health Connect je agregator: cte data ze VSECH pripojenych aplikaci naraz
(hodinky, telefon, Samsung Health, Fitbit...). Kdyz meri dva zdroje totez,
prijde tataz fyzicka aktivita dvakrat. Audit #8 to nasel jako AUD8-042.

Tahle sada hlida SERVEROVOU cast (mobilni agregace je v
``mobile/lib/core/services/health_connect_service.dart``):

  A  Dedup tepove krivky — tataz minuta = jeden radek, ale JEN tataz minuta
  B  Determinismus — stejny import dvakrat da bitove tentyz vysledek
  C  Ztrata neni ticha — kolize (jina hodnota na tutez minutu) se pocita a hlasi
  D  Schema odpovida produkci — unique klice v modelu = unique klice v DB
  E  Idempotence denniho souhrnu — N-krat poslany tyz den = jeden radek

⚠️ Nejdulezitejsi vlastnost, kterou tahle sada hlida, je NEGATIVNI:
   dedup nesmi zahodit nic, co ma jiny cas. Dve mereni sekundu od sebe jsou
   dve mereni. Data krmi model — pri pochybnosti radeji zaznam nechat.

Testy NEVYZADUJI PostgreSQL (DB vrstva je mockovana, SQL se jen kompiluje).

    cd backend && python -m pytest tests/test_health_connect_dedup_aud8_042.py -q
"""
import asyncio
import os
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

from sqlalchemy.dialects import postgresql  # noqa: E402

import routers.health_connect as hc  # noqa: E402
from models.health_connect_daily import HealthConnectDaily  # noqa: E402
from models.health_connect_hr_reading import HealthConnectHRReading  # noqa: E402
from schemas.health_connect import (  # noqa: E402
    HealthConnectDailyCreate,
    HRBatchCreate,
    HRPoint,
)
from utils.health_connect_dedup import dedup_hr_points  # noqa: E402

T0 = datetime(2026, 8, 4, 10, 0, 0, tzinfo=timezone.utc)


def _p(minute_offset, hr, source="", second=0):
    return HRPoint(
        timestamp=T0 + timedelta(minutes=minute_offset, seconds=second),
        heart_rate=hr,
        source=source,
    )


# ── Fake DB — zachyti statement, nic nespousti ───────────────────────────────


class _FakeResult:
    def __init__(self, count):
        self._count = count

    def fetchall(self):
        # ON CONFLICT DO NOTHING ... RETURNING vraci jen SKUTECNE vlozene radky.
        # Nas fake predstira "vsechno bylo nove" → saved = pocet radku v INSERTu.
        return [(i,) for i in range(self._count)]


class FakeDB:
    def __init__(self):
        self.statements = []
        self.commits = 0

    async def execute(self, stmt):
        self.statements.append(stmt)
        return _FakeResult(_inserted_row_count(stmt))

    async def commit(self):
        self.commits += 1


def _compiled(stmt):
    return stmt.compile(dialect=postgresql.dialect())


def _inserted_row_count(stmt):
    params = _compiled(stmt).params
    multi = [k for k in params if re.fullmatch(r"heart_rate_m\d+", k)]
    if multi:
        return len(multi)
    return 1 if "heart_rate" in params else 0


def _call(coro):
    return asyncio.run(coro)


USER = SimpleNamespace(id=7)


# ─────────────────────────────────────────────────────────────────────────────
# A — dedup tepove krivky
# ─────────────────────────────────────────────────────────────────────────────


def test_ruzne_casy_se_NIKDY_neslucuji():
    """Klicova pojistka: dedup smi resit jen KOLIZI CASU, nic jineho.

    Dva body sekundu od sebe (i se stejnou hodnotou a stejnym zdrojem) jsou dve
    mereni. Kdyby je dedup slucoval, tise bychom modelu ubirali data.
    """
    points = [_p(0, 70), _p(0, 70, second=1), _p(0, 70, second=2), _p(1, 70)]
    rows, stats = dedup_hr_points(points)
    assert stats.kept == 4
    assert stats.exact_duplicates == 0 and stats.conflicts == 0
    assert [r.timestamp for r in rows] == sorted(r.timestamp for r in rows)


def test_uplna_duplicita_se_zahodi_a_spocita():
    points = [_p(0, 70, "Watch"), _p(0, 70, "Watch"), _p(1, 71, "Watch")]
    rows, stats = dedup_hr_points(points)
    assert stats.total == 3
    assert stats.kept == 2
    assert stats.exact_duplicates == 1
    assert stats.conflicts == 0  # tataz hodnota → zadna ztrata informace


def test_kolize_dvou_zdroju_vyhrava_hlavni_zarizeni():
    """Hodinky meri souvisle, telefon jen obcas → vyhrava hodinkova rada.

    NE "prvni v poli" (to bylo zavisle na poradi, ktere poslal mobil).
    """
    points = [
        _p(0, 99, "Phone"),  # zamerne PRVNI v poli
        _p(0, 60, "Watch"),
        _p(1, 61, "Watch"),
        _p(2, 62, "Watch"),
    ]
    rows, stats = dedup_hr_points(points)
    assert stats.conflicts == 1
    assert stats.kept == 3
    assert rows[0].heart_rate == 60
    assert rows[0].source == "Watch"


def test_vysledek_nezavisi_na_poradi_bodu_v_davce():
    """B — determinismus: dva stejne importy = tentyz vysledek."""
    points = [
        _p(0, 99, "Phone"),
        _p(0, 60, "Watch"),
        _p(1, 61, "Watch"),
        _p(1, 98, "Phone"),
        _p(2, 62, "Watch"),
    ]
    baseline, base_stats = dedup_hr_points(points)
    for rotation in range(1, len(points)):
        shuffled = points[rotation:] + points[:rotation]
        rows, stats = dedup_hr_points(shuffled)
        assert [(r.timestamp, r.heart_rate, r.source) for r in rows] == [
            (r.timestamp, r.heart_rate, r.source) for r in baseline
        ]
        assert stats == base_stats


def test_tentyz_okamzik_v_jinem_offsetu_je_duplicita():
    """Tataz minuta poslana jako +02:00 a jako UTC je JEDEN okamzik.

    Bez normalizace na UTC pred porovnanim by dedup selhal presne v situaci,
    kterou ma resit (dva zdroje, kazdy s vlastnim tvarem casu).
    """
    prague = timezone(timedelta(hours=2))
    points = [
        HRPoint(timestamp=T0, heart_rate=70, source="Watch"),
        HRPoint(timestamp=T0.astimezone(prague), heart_rate=70, source="Phone"),
    ]
    rows, stats = dedup_hr_points(points)
    assert stats.kept == 1
    assert stats.exact_duplicates == 1
    assert rows[0].timestamp.utcoffset() == timedelta(0)


def test_naivni_cas_neprojde():
    """Naivni datum by se muselo "domyslet" → posun dat o offset. Radeji chyba."""
    naive = SimpleNamespace(
        timestamp=datetime(2026, 8, 4, 10, 0, 0), heart_rate=70, source="Watch"
    )
    with pytest.raises(ValueError):
        dedup_hr_points([naive])


def test_prazdny_zdroj_se_uklada_jako_none():
    rows, _ = dedup_hr_points([_p(0, 70, ""), _p(1, 71, "   ")])
    assert [r.source for r in rows] == [None, None]


def test_body_bez_zdroje_se_dedupuji_taky():
    rows, stats = dedup_hr_points([_p(0, 70), _p(0, 70), _p(0, 88)])
    assert stats.kept == 1
    assert stats.exact_duplicates == 1
    assert stats.conflicts == 1


def test_prazdna_davka():
    rows, stats = dedup_hr_points([])
    assert rows == []
    assert stats.as_dict() == {
        "total": 0,
        "kept": 0,
        "exact_duplicates": 0,
        "conflicts": 0,
    }


# ─────────────────────────────────────────────────────────────────────────────
# C — ztrata neni ticha (endpoint)
# ─────────────────────────────────────────────────────────────────────────────


def test_hr_batch_vlozi_jen_dedupovane_radky():
    db = FakeDB()
    points = [_p(0, 99, "Phone"), _p(0, 60, "Watch"), _p(1, 61, "Watch")]
    out = _call(
        hc.save_hr_batch(
            HRBatchCreate(date="2026-08-04", points=points), current_user=USER, db=db
        )
    )
    assert out["saved"] == 2
    assert out["skipped"] == 1
    assert out["in_batch_conflicts"] == 1  # ztrata JE videt v odpovedi
    assert out["in_batch_duplicates"] == 0

    params = _compiled(db.statements[-1]).params
    assert sorted(v for k, v in params.items() if k.startswith("heart_rate")) == [60, 61]
    assert db.commits == 1


def test_hr_batch_ma_on_conflict_do_nothing_tj_je_idempotentni_i_proti_DB():
    db = FakeDB()
    _call(
        hc.save_hr_batch(
            HRBatchCreate(date="2026-08-04", points=[_p(0, 70, "Watch")]),
            current_user=USER,
            db=db,
        )
    )
    sql = str(_compiled(db.statements[-1])).lower()
    assert "on conflict (user_id, timestamp) do nothing" in sql
    # RETURNING → saved pocita jen SKUTECNE vlozene radky, ne pokusy
    assert "returning" in sql


def test_hr_batch_prazdny_nesaha_na_db():
    db = FakeDB()
    out = _call(
        hc.save_hr_batch(
            HRBatchCreate(date="2026-08-04", points=[]), current_user=USER, db=db
        )
    )
    assert out["saved"] == 0
    assert db.statements == []
    assert db.commits == 0


# ─────────────────────────────────────────────────────────────────────────────
# D — schema modelu odpovida produkcni DB
# ─────────────────────────────────────────────────────────────────────────────


def _unique_keys(model):
    return {
        tuple(sorted(c.name for c in con.columns))
        for con in model.__table__.constraints
        if con.__class__.__name__ == "UniqueConstraint"
    }


def test_denni_souhrn_ma_unique_user_date():
    """Migrace 0007 ten constraint ma; model ho dlouho nemel.

    Dusledek byl, ze testovaci schema (create_all) bylo VOLNEJSI nez produkcni
    a duplicitni denni radek by v testech prosel.
    """
    assert ("date", "user_id") in _unique_keys(HealthConnectDaily)


def test_hr_unique_klic_je_user_timestamp_a_NEobsahuje_source():
    """Zamerne rozhodnuti, ne opomenuti — chrani report i model.

    ``export_report`` cte pocet radku jako minuty ("15 radku > 150 bpm = 15 min
    v zone 4/5"). Kdyby byl ``source`` soucasti klice, tataz minuta od hodinek
    i telefonu by se pocitala dvakrat a prah by padal pri polovicni zatezi.
    Navic ``source`` je nullable a NULL != NULL v unique indexu → dedup by
    u bodu bez metadat prestal fungovat uplne.
    """
    keys = _unique_keys(HealthConnectHRReading)
    assert ("timestamp", "user_id") in keys
    assert not any("source" in key for key in keys)


# ─────────────────────────────────────────────────────────────────────────────
# E — idempotence denniho souhrnu
# ─────────────────────────────────────────────────────────────────────────────


def test_denni_souhrn_je_upsert_ne_select_pak_insert():
    """Dva isolaty (popredi + background) sync-uji soucasne → nesmi vzniknout
    ani duplicita, ani 500 z unique constraintu."""
    db = FakeDB()
    payload = HealthConnectDailyCreate(date="2026-08-04", steps=8000)
    _call(hc.save_daily(payload, current_user=USER, db=db))

    assert len(db.statements) == 1, "zadny predchozi SELECT — jeden atomicky zapis"
    sql = str(_compiled(db.statements[-1])).lower()
    assert "insert into health_connect_daily" in sql
    assert "on conflict (user_id, date) do update" in sql


def test_denni_souhrn_neprepise_starou_hodnotu_prazdnou():
    """Klient posila null u metriky, kterou zrovna neumi zmerit (napr. kroky,
    kdyz je preferovany Garmin CIQ). To NESMI vymazat drive ulozenou hodnotu."""
    db = FakeDB()
    payload = HealthConnectDailyCreate(date="2026-08-04", steps=None, calories=500)
    _call(hc.save_daily(payload, current_user=USER, db=db))
    sql = str(_compiled(db.statements[-1])).lower()
    assert "steps = coalesce(excluded.steps, health_connect_daily.steps)" in sql
    assert "calories = coalesce(excluded.calories, health_connect_daily.calories)" in sql


def test_denni_souhrn_opakovany_import_je_bitove_stejny():
    db = FakeDB()
    payload = HealthConnectDailyCreate(
        date="2026-08-04", steps=8000, avg_heart_rate=62, data_sources="Watch,Phone"
    )
    _call(hc.save_daily(payload, current_user=USER, db=db))
    _call(hc.save_daily(payload, current_user=USER, db=db))

    first, second = (_compiled(s) for s in db.statements)
    assert str(first) == str(second)

    def _stable(compiled):
        # `updated_at` (v INSERT i v SET klauzuli) je cas zapisu — ten se lisit
        # SMI. Vsechno ostatni, tj. samotna data, musi byt identicke.
        return {
            k: v for k, v in compiled.params.items() if not isinstance(v, datetime)
        }

    assert _stable(first) == _stable(second)
    assert first.params["date"] == second.params["date"]


def test_denni_souhrn_pise_vzdy_pod_id_prihlaseneho_uzivatele():
    """Multi-user (severka): den se nesmi ulozit cizimu uctu."""
    db = FakeDB()
    _call(
        hc.save_daily(
            HealthConnectDailyCreate(date="2026-08-04", steps=1),
            current_user=SimpleNamespace(id=42),
            db=db,
        )
    )
    assert _compiled(db.statements[-1]).params["user_id"] == 42
