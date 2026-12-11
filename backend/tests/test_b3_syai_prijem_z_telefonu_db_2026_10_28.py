"""⭐ B-3 (28. 10. 2026) — příjem Syai z telefonu: guard nad kontextem 90 min z DB.

Majitel 28. 10. 2026: *„ohledne tech 90 minut a zamrzle rady -> jednoznacne
dodelat i na syai"*.

Dnes spadne (telefonní dávka Syai se neoznačí nikdy — kontext z DB se
nenačítá) → po opravě projde. Dexcom / LLU z telefonu beze změny (guard
pouští jejich serverový poller). ⛔ Nic se neodmítá — jen příznak.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models.glucose_reading import GlucoseReading
from services import cgm_ingest_guard as cgm_guard
from services.glucose_service import GlucoseService


def _polozka(value: float, ts: datetime, source: str = "syai_app") -> dict:
    return {
        "value": value,
        "timestamp": ts.isoformat(),
        "source": source,
        "idempotency_key": str(uuid.uuid4()),
    }


async def _uloz_kontext(db, user_id: int, value: float, n: int, konec: datetime,
                        source: str = "syai_app") -> None:
    for i in range(n):
        db.add(GlucoseReading(
            user_id=user_id,
            value=value,
            timestamp=konec - timedelta(minutes=5 * (n - i)),
            source=source,
            # Z7 (29. 10.): sloupec String(36) — PostgreSQL delku hlida, SQLite ne.
            idempotency_key=f"b3-{uuid.uuid4().hex[:30]}",
        ))
    await db.flush()


async def _priznaky(db, user_id: int, klice: list[str]) -> list:
    rows = (await db.execute(
        select(GlucoseReading.idempotency_key, GlucoseReading.quality_flag)
        .where(GlucoseReading.user_id == user_id,
               GlucoseReading.idempotency_key.in_(klice))
    )).all()
    podle = {r.idempotency_key: r.quality_flag for r in rows}
    return [podle.get(k, "CHYBI") for k in klice]


@pytest.mark.asyncio
async def test_syai_zamrzla_rada_z_telefonu_oznacena_2026_10_28(db, test_user):
    ted = datetime.now(timezone.utc) - timedelta(minutes=1)
    await _uloz_kontext(db, test_user.id, 7.4, 18, ted - timedelta(minutes=5))
    nove = [_polozka(7.4, ted - timedelta(minutes=5)), _polozka(7.4, ted)]
    accepted, _, rejected = await GlucoseService(db).prijmi_z_mobilu(nove, test_user.id)
    assert accepted == 2 and rejected == []  # ⛔ nic se neodmítá
    assert await _priznaky(db, test_user.id, [p["idempotency_key"] for p in nove]) == [
        cgm_guard.FLAG_FROZEN, cgm_guard.FLAG_FROZEN,
    ]


@pytest.mark.asyncio
async def test_syai_zamrzla_hypo_z_telefonu_neoznacena_2026_10_28(db, test_user):
    ted = datetime.now(timezone.utc) - timedelta(minutes=1)
    await _uloz_kontext(db, test_user.id, 3.3, 18, ted - timedelta(minutes=5))
    nove = [_polozka(3.3, ted - timedelta(minutes=5)), _polozka(3.3, ted)]
    accepted, _, _ = await GlucoseService(db).prijmi_z_mobilu(nove, test_user.id)
    assert accepted == 2
    assert await _priznaky(db, test_user.id, [p["idempotency_key"] for p in nove]) == [
        None, None,
    ]


@pytest.mark.asyncio
async def test_syai_normalni_rada_bez_priznaku_2026_10_28(db, test_user):
    ted = datetime.now(timezone.utc) - timedelta(minutes=1)
    for i in range(18):
        db.add(GlucoseReading(
            user_id=test_user.id, value=6.0 + 0.2 * (i % 5),
            timestamp=ted - timedelta(minutes=5 * (19 - i)),
            source="syai_app", idempotency_key=f"b3ok-{uuid.uuid4().hex[:30]}",  # Z7: String(36)
        ))
    await db.flush()
    nove = [_polozka(6.8, ted - timedelta(minutes=5)), _polozka(7.0, ted)]
    await GlucoseService(db).prijmi_z_mobilu(nove, test_user.id)
    assert await _priznaky(db, test_user.id, [p["idempotency_key"] for p in nove]) == [
        None, None,
    ]


@pytest.mark.asyncio
async def test_dexcom_z_telefonu_beze_zmeny_2026_10_28(db, test_user):
    """Dexcom (i Libre) guard pouští serverový poller ⇒ telefon nic neoznačí."""
    ted = datetime.now(timezone.utc) - timedelta(minutes=1)
    await _uloz_kontext(db, test_user.id, 7.4, 18, ted - timedelta(minutes=5),
                        source="dexcom_share")
    nove = [_polozka(7.4, ted - timedelta(minutes=5), "dexcom_share"),
            _polozka(7.4, ted, "dexcom_share")]
    await GlucoseService(db).prijmi_z_mobilu(nove, test_user.id)
    assert await _priznaky(db, test_user.id, [p["idempotency_key"] for p in nove]) == [
        None, None,
    ]


@pytest.mark.asyncio
async def test_syai_kontext_jineho_zdroje_se_nemicha_2026_10_28(db, test_user):
    """Zamrzlý Dexcom v DB neoznačí čerstvé body Syai (kontext jen téhož zdroje)."""
    ted = datetime.now(timezone.utc) - timedelta(minutes=1)
    await _uloz_kontext(db, test_user.id, 7.4, 18, ted - timedelta(minutes=5),
                        source="dexcom_share")
    nove = [_polozka(7.4, ted - timedelta(minutes=5)), _polozka(7.4, ted)]
    await GlucoseService(db).prijmi_z_mobilu(nove, test_user.id)
    assert await _priznaky(db, test_user.id, [p["idempotency_key"] for p in nove]) == [
        None, None,
    ]
