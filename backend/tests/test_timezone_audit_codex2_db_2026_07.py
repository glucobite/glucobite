"""AUDIT-CODEX-2 2026-07, cast D — DB-DEPENDENT testy (marker `db`).

⚠️  VYZADUJE realnou PostgreSQL test DB (stejny setup jako ostatni DB testy):

    docker compose -f docker/docker-compose.yml up -d db
    TEST_DATABASE_URL=postgresql+asyncpg://glucobite:PASSWORD@localhost:5432/glucobite_test \
        pytest tests/test_timezone_audit_codex2_db_2026_07.py -v

    Preskoceni: pytest -m "not db"

Pokryva:
- D1: POST /health-connect/heart-rate-batch — naive timestamp → 422; UTC `Z`
      i offset se ulozi jako UTC instant a report ho bucketuje do 08:00 Praha.
- D2: zaznam (CGM i davka) PRESNE na period_to (prazska pulnoc dneska) se do
      reportu NEZAPOCITA (half-open [period_from, period_to)).
"""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models.glucose_reading import GlucoseReading
from models.health_connect_hr_reading import HealthConnectHRReading
from models.insulin_dose import InsulinDose
from routers.export_report import REPORT_TZ, get_report_data_internal, to_local

pytestmark = pytest.mark.db

_HR_BATCH_URL = "/api/v1/health-connect/heart-rate-batch"


def _period_to_now_utc() -> datetime:
    """Stejny vypocet jako report: period_to = dnesni prazska pulnoc v UTC."""
    _today_local = datetime.now(REPORT_TZ).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return _today_local.astimezone(timezone.utc)


# ═════════════════════════════════════════════════════════════════════════════
# D1 — Health Connect HR batch endpoint
# ═════════════════════════════════════════════════════════════════════════════

async def test_d1_hr_batch_naive_timestamp_returns_422(client, auth_headers, test_user):
    """Naive timestamp (bez offsetu) → AwareDatetime odmitne → 422."""
    resp = await client.post(
        _HR_BATCH_URL, headers=auth_headers,
        json={"date": "2026-07-09",
              "points": [{"timestamp": "2026-07-09T06:00:00",
                          "heart_rate": 70, "source": "test"}]})
    assert resp.status_code == 422, resp.text


async def test_d1_hr_batch_utc_stored_and_buckets_to_0800_prague(
        client, auth_headers, test_user, db):
    """`2026-07-09T06:00:00Z` se ulozi a report ho bucketuje do 08:00 Praha (CEST)."""
    resp = await client.post(
        _HR_BATCH_URL, headers=auth_headers,
        json={"date": "2026-07-09",
              "points": [{"timestamp": "2026-07-09T06:00:00Z",
                          "heart_rate": 70, "source": "test"}]})
    assert resp.status_code == 200, resp.text
    assert resp.json()["saved"] == 1
    rows = (await db.execute(
        select(HealthConnectHRReading).where(
            HealthConnectHRReading.user_id == test_user.id))).scalars().all()
    assert len(rows) == 1
    lt = to_local(rows[0].timestamp)
    assert lt.strftime("%H:%M") == "08:00"
    assert lt.date().isoformat() == "2026-07-09"


async def test_d1_hr_batch_offset_normalized_to_utc(
        client, auth_headers, test_user, db):
    """Offset `+02:00` (08:00 lokal) se ulozi jako UTC instant 06:00Z."""
    resp = await client.post(
        _HR_BATCH_URL, headers=auth_headers,
        json={"date": "2026-07-09",
              "points": [{"timestamp": "2026-07-09T08:00:00+02:00",
                          "heart_rate": 72, "source": "test"}]})
    assert resp.status_code == 200, resp.text
    row = (await db.execute(
        select(HealthConnectHRReading).where(
            HealthConnectHRReading.user_id == test_user.id))).scalar_one()
    assert row.timestamp.astimezone(timezone.utc).isoformat() \
        == "2026-07-09T06:00:00+00:00"


# ═════════════════════════════════════════════════════════════════════════════
# D2 — report okno half-open: zaznam na period_to se nezapocita
# ═════════════════════════════════════════════════════════════════════════════

async def test_d2_cgm_and_dose_at_period_to_excluded_from_report(db, test_user):
    """5 CGM + 3 davky v obdobi (vcerejsi prazsky den) + 1 CGM a 1 davka PRESNE
    na period_to (prazska pulnoc dneska) → boundary se NEZAPOCITA."""
    period_to = _period_to_now_utc()

    # in-period: vcerejsi prazsky den 23:35-23:55
    for i in range(1, 6):
        db.add(GlucoseReading(
            user_id=test_user.id, value=6.0,
            timestamp=period_to - timedelta(minutes=5 * i),
            source="libre_api", is_calibration=False, is_deleted=False,
            idempotency_key=f"tz-d2-cgm-{i}"))
    for i in range(1, 4):
        db.add(InsulinDose(
            user_id=test_user.id, amount=5.0, insulin_type="rapid",
            insulin_name="NovoRapid",
            timestamp=period_to - timedelta(minutes=30 * i),
            source="manual", idempotency_key=f"tz-d2-ins-{i}",
            is_deleted=False, is_prime=False))

    # hranicni zaznamy PRESNE na period_to → musi byt vylouceny
    db.add(GlucoseReading(
        user_id=test_user.id, value=6.0, timestamp=period_to,
        source="libre_api", is_calibration=False, is_deleted=False,
        idempotency_key="tz-dva-cgm-boundary"))
    db.add(InsulinDose(
        user_id=test_user.id, amount=5.0, insulin_type="rapid",
        insulin_name="NovoRapid", timestamp=period_to,
        source="manual", idempotency_key="tz-dva-ins-boundary",
        is_deleted=False, is_prime=False))
    await db.flush()

    result = await get_report_data_internal(test_user.id, 14, db)
    # boundary CGM i davka VEN (5 a 3, ne 6 a 4)
    assert result.cgm.total_readings == 5
    assert result.insulin.total_rapid_doses == 3
