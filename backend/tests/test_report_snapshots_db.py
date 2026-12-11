"""M320 (Uloha 5.2): report snapshoty — DB-DEPENDENT testy (marker `db`).

⚠️  VYZADUJE realnou PostgreSQL test DB (INSERT ... ON CONFLICT + JSONB
    — nelze na SQLite). Stejny setup jako ostatni DB testy:

    docker compose -f docker/docker-compose.yml up -d db
    TEST_DATABASE_URL=postgresql+asyncpg://glucobite:PASSWORD@localhost:5432/glucobite_test \
        pytest tests/test_report_snapshots_db.py -v

    Preskoceni DB testu: pytest -m "not db"

Testuje:
- UPSERT _save_report_snapshot: 2x tyz den + obdobi → 1 radek (metrics
  prepsany), jine period_days → novy radek, bez CGM dat → nic,
- endpoint GET /api/v1/statistics/metric-trend (aliasy, razeni, 400).
"""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from models.report_snapshot import ReportSnapshot
from routers.export_report import _save_report_snapshot
from utils.field_crypto import decrypt_json  # D-02: metrics je sifrovany JSONB

pytestmark = pytest.mark.db


# ── helpery ──────────────────────────────────────────────────────────────────
def _fake_cgm(tir=68.2, total_readings=4000):
    return SimpleNamespace(
        tir_percent=tir, titr_percent=41.0, tbr1_percent=2.1, tbr2_percent=0.4,
        tar1_percent=24.3, tar2_percent=5.0, gmi_percent=6.9, cv_percent=34.5,
        avg_glucose=8.12, gri=32.4, sensor_active_percent=96.0,
        total_readings=total_readings,
    )


def _fake_insulin(avg_tdd=38.5):
    return SimpleNamespace(avg_tdd=avg_tdd)


async def _rows_for(db, user_id: int):
    res = await db.execute(
        select(ReportSnapshot).where(ReportSnapshot.user_id == user_id)
        .order_by(ReportSnapshot.generated_at, ReportSnapshot.period_days))
    return res.scalars().all()


# ═════════════════════════════════════════════════════════════════════════════
# UPSERT logika
# ═════════════════════════════════════════════════════════════════════════════

async def test_upsert_same_day_same_period_no_duplicate(db, test_user):
    """2x generovani tyz den + stejne obdobi → 1 radek, metrics prepsany."""
    await _save_report_snapshot(db, test_user.id, 14, _fake_cgm(tir=62.0),
                                _fake_insulin(), {"adrr": 21.7})
    await _save_report_snapshot(db, test_user.id, 14, _fake_cgm(tir=68.5),
                                _fake_insulin(), {"adrr": 19.2})
    rows = await _rows_for(db, test_user.id)
    assert len(rows) == 1
    assert rows[0].period_days == 14
    # ⚠️ 2026-08-28: sloupec `metrics` je od D-02 at-rest SIFROVANY
    # ({"_enc": token}), takze se cte pres decrypt_json — presne tak, jak ho
    # cte i endpoint /statistics/metric-trend. Test sahal na surovy JSONB
    # a padal na KeyError('tir_pct'). ⛔ Sifrovani zustava, opravuje se test.
    _m = decrypt_json(rows[0].metrics)
    assert _m["tir_pct"] == 68.5    # druhy zapis vyhral
    assert _m["adrr"] == 19.2


async def test_upsert_different_period_days_separate_rows(db, test_user):
    """Stejny den, jine obdobi (14 vs 30 dni) → 2 samostatne radky."""
    await _save_report_snapshot(db, test_user.id, 14, _fake_cgm(), _fake_insulin(), {})
    await _save_report_snapshot(db, test_user.id, 30, _fake_cgm(), _fake_insulin(), {})
    rows = await _rows_for(db, test_user.id)
    assert len(rows) == 2
    assert sorted(r.period_days for r in rows) == [14, 30]


async def test_no_snapshot_without_cgm_data(db, test_user):
    """total_readings < 2 → snapshot se neuklada (jen nuly nema smysl)."""
    await _save_report_snapshot(db, test_user.id, 14,
                                _fake_cgm(total_readings=0), _fake_insulin(), {})
    rows = await _rows_for(db, test_user.id)
    assert rows == []


# ═════════════════════════════════════════════════════════════════════════════
# GET /api/v1/statistics/metric-trend
# ═════════════════════════════════════════════════════════════════════════════

async def test_metric_trend_endpoint(db, client, test_user, auth_headers):
    d_old = date.today() - timedelta(days=40)
    d_new = date.today() - timedelta(days=10)
    db.add_all([
        ReportSnapshot(user_id=test_user.id, generated_at=d_old, period_days=14,
                       metrics={"tir_pct": 62.0, "gmi_pct": 7.2}),
        ReportSnapshot(user_id=test_user.id, generated_at=d_new, period_days=14,
                       metrics={"tir_pct": 68.5}),   # gmi chybi — preskoci se
        ReportSnapshot(user_id=test_user.id, generated_at=d_new, period_days=30,
                       metrics={"tir_pct": 55.0}),   # jine obdobi — mimo filtr
    ])
    await db.flush()

    resp = await client.get(
        "/api/v1/statistics/metric-trend?metric=tir&months=12&period_days=14",
        headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["metric"] == "tir_pct"           # alias tir → tir_pct
    assert body["period_days"] == 14
    assert [p["value"] for p in body["points"]] == [62.0, 68.5]  # vzestupne dle data
    assert body["points"][0]["date"] == str(d_old)

    # metrika chybejici v jednom snapshotu → jen 1 bod
    resp_gmi = await client.get(
        "/api/v1/statistics/metric-trend?metric=gmi&period_days=14",
        headers=auth_headers)
    assert resp_gmi.status_code == 200
    assert [p["value"] for p in resp_gmi.json()["points"]] == [7.2]


async def test_metric_trend_unknown_metric_400(client, auth_headers):
    resp = await client.get(
        "/api/v1/statistics/metric-trend?metric=nesmysl", headers=auth_headers)
    assert resp.status_code == 400
