"""AUDIT-FIX 2026-07 (kap. 4.1): SAVEPOINT per polozka v glucose batchi.

Pred opravou: repo.create() dela flush(); IntegrityError JEDNE polozky
otravil session (PendingRollbackError) → vsechny nasledujici polozky
batche i finalni commit() tise selhaly = ztrata CGM dat z hlavni cesty
prijmu z mobilu. Po oprave (begin_nested v GlucoseService.create_batch)
se rollback omezi jen na vadnou polozku.

VYZADUJE testovaci PostgreSQL (fixtures db + test_user z conftest.py) —
overuje realne SAVEPOINT chovani, ne mock.
"""
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, select

from models.glucose_reading import GlucoseReading
from schemas.glucose import GlucoseReadingItem
from services.glucose_service import GlucoseService


def _item(value: float, ts: datetime, key: str) -> GlucoseReadingItem:
    return GlucoseReadingItem(
        value=value, timestamp=ts, source="libre_api", idempotency_key=key
    )


async def test_batch_with_one_invalid_item_keeps_the_rest(db, test_user):
    """Batch [validni, vadna, validni] → vadna polozka rejected (index 1),
    OBE validni projdou a commit je ulozi — session neni otravena."""
    service = GlucoseService(db)
    base = datetime(2026, 7, 1, 12, 0, tzinfo=timezone.utc)

    ok1 = _item(5.5, base, "sp-ok-1")
    # model_construct obchazi Pydantic validaci (ge=0.5, le=40) → hodnota 99.0
    # dorazi az na DB CheckConstraint ck_glucose_value_range → IntegrityError
    # pri flush() — stejny typ selhani jako konflikt unique constraintu
    # pri soubeznem zapisu.
    bad = GlucoseReadingItem.model_construct(
        value=99.0,
        timestamp=base + timedelta(minutes=5),
        source="libre_api",
        sensor_serial=None,
        raw_value=None,
        is_calibration=False,
        idempotency_key="sp-bad-2",
    )
    ok2 = _item(6.1, base + timedelta(minutes=10), "sp-ok-3")

    accepted, duplicates, rejected = await service.create_batch(
        [ok1, bad, ok2], test_user.id
    )

    # odpoved: 2 prijate, 1 odmitnuta s indexem
    assert accepted == 2
    assert duplicates == 0
    assert len(rejected) == 1
    assert rejected[0].index == 1
    assert rejected[0].reason  # duvod vyplnen

    # validni radky jsou commitnute (session prezila IntegrityError)
    valid_cnt = (await db.execute(
        select(func.count(GlucoseReading.id)).where(
            GlucoseReading.user_id == test_user.id,
            GlucoseReading.idempotency_key.in_(["sp-ok-1", "sp-ok-3"]),
        ))).scalar()
    assert valid_cnt == 2

    # vadny radek v DB neni (rollback jen jeho SAVEPOINTu)
    bad_cnt = (await db.execute(
        select(func.count(GlucoseReading.id)).where(
            GlucoseReading.user_id == test_user.id,
            GlucoseReading.idempotency_key == "sp-bad-2",
        ))).scalar()
    assert bad_cnt == 0


async def test_batch_duplicates_still_detected(db, test_user):
    """Idempotence pres begin_nested funguje dal: stejny klic v dalsim
    batchi → duplicate, ne novy radek ani rejected."""
    service = GlucoseService(db)
    base = datetime(2026, 7, 1, 13, 0, tzinfo=timezone.utc)

    a1, d1, r1 = await service.create_batch(
        [_item(5.0, base, "sp-dup-1")], test_user.id)
    assert (a1, d1, r1) == (1, 0, [])

    a2, d2, r2 = await service.create_batch(
        [_item(5.0, base, "sp-dup-1"), _item(6.0, base + timedelta(minutes=5), "sp-new-2")],
        test_user.id)
    assert a2 == 1
    assert d2 == 1
    assert r2 == []

    total = (await db.execute(
        select(func.count(GlucoseReading.id)).where(
            GlucoseReading.user_id == test_user.id,
            GlucoseReading.idempotency_key.in_(["sp-dup-1", "sp-new-2"]),
        ))).scalar()
    assert total == 2
