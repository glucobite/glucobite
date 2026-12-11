"""AUD8-043 (2026-07-31, P2): smazané jídlo nesmí nechat carb snapshot v ML exportu.

`MealEventRepository.invalidate_derived_for_meal` (soft-delete jídla) dřív nuloval
BULK UPDATE jen `insulin_doses.meal_event_id`. Odvozený point-in-time snapshot
sacharidů (`meal_carbs_snapshot` / `_at`, migrace 0056) na dávce zůstal — a de-id
export pro trénink modelů (`services/deid_dataset._insulin_rows`) ho čte NEZÁVISLE
na jídle. Smazané jídlo tedy dál dodávalo své sacharidy do trénovacích dat.

Test jede DELETE → EXPORT nad reálným schématem (in-memory SQLite + aiosqlite),
takže ověřuje skutečný stav řádků, ne jen zavolání helperu.

Bez PostgreSQL:
    python -m pytest tests/test_meal_delete_carb_snapshot_2026_07.py -q --noconftest
"""
import asyncio
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import CheckConstraint, ForeignKeyConstraint, MetaData
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.ext.compiler import compiles

from models.insulin_dose import InsulinDose
from models.meal import Meal
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.meal_response import MealResponse
from models.missed_bolus_event import MissedBolusEvent
from repositories.meal_event_repo import MealEventRepository
from services.deid_dataset import _insulin_rows


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


@compiles(JSONB, "sqlite")
def _jsonb_on_sqlite(type_, compiler, **kw):  # pragma: no cover - jen DDL v testu
    """meal_protocols.actions je JSONB (PG). Pro DDL v SQLite mapuj na JSON."""
    return "JSON"


_DDL_META = MetaData()


def _portable(table):
    """Kopie tabulky pro SQLite DDL: bez PG-only CHECK výrazů (char_length, `~`)
    a bez FK na tabulky, které se v tomto testu nezakládají (users, kategorie).

    Kopíruje se JEN definice pro CREATE TABLE — ORM třídy dál mapují na původní
    tabulku, takže INSERT/SELECT v testu jedou přes stejné SQL jako v produkci.
    Vypuštěné CHECKy jsou vstupní validace hodnot, ne předmět tohoto testu.
    """
    t = table.to_metadata(_DDL_META)
    for c in [c for c in t.constraints
              if isinstance(c, (CheckConstraint, ForeignKeyConstraint))]:
        t.constraints.discard(c)
    for col in t.columns:
        col.foreign_keys = set()
    return t


_TABLES = [
    _portable(Meal.__table__),
    _portable(MealEvent.__table__),
    _portable(InsulinDose.__table__),
    _portable(MealResponse.__table__),
    _portable(MissedBolusEvent.__table__),
    _portable(MealProtocol.__table__),
]

UID = 1
NOW = datetime(2026, 7, 20, 8, 0, tzinfo=timezone.utc)


async def _seed(session: AsyncSession) -> tuple[int, int]:
    """Katalogové jídlo (30 g sacharidů / 100 g) + zalogované jídlo + dávka
    navázaná přes kanonický helper (tj. VČETNĚ carb snapshotu)."""
    from services.dose_enrichment import set_dose_meal_link

    meal = Meal(user_id=UID, key="musli", name="Musli", name_normalized="musli",
                carbs_grams=30.0,
                default_portion_value=100.0, default_portion_unit="g")
    session.add(meal)
    await session.flush()

    event = MealEvent(user_id=UID, meal_id=meal.id, meal_name_snapshot="Musli",
                      idempotency_key="ev-1", timestamp=NOW,
                      portion_value=100.0, portion_unit="g", source="manual")
    session.add(event)
    await session.flush()

    # is_prime/is_deleted explicitně: v SQLite se server_default nedoplní do už
    # načteného objektu a de-id export filtruje `.is_(False)` (NULL by nesedělo).
    dose = InsulinDose(user_id=UID, amount=4.0, insulin_type="rapid",
                       insulin_name="Fiasp", timestamp=NOW + timedelta(minutes=2),
                       source="manual", idempotency_key="d-1",
                       is_prime=False, is_deleted=False)
    session.add(dose)
    await session.flush()

    await set_dose_meal_link(session, dose, event)
    await session.flush()
    return event.id, dose.id


def _run(coro):
    return asyncio.run(coro)


async def _scenario():
    engine = create_async_engine("sqlite+aiosqlite://")
    async with engine.begin() as conn:
        for t in _TABLES:
            await conn.run_sync(t.create)
    maker = async_sessionmaker(engine, expire_on_commit=False, autoflush=False)
    async with maker() as session:
        event_id, dose_id = await _seed(session)

        # předpoklad testu: snapshot se vůbec zapsal (jinak by test nic neměřil)
        dose = await session.get(InsulinDose, dose_id)
        assert dose.meal_carbs_snapshot == 30.0
        before = await _insulin_rows(session, UID)
        assert before[0]["carbs"] == 30.0

        # DELETE (soft) — přesně to, co dělá MealEventService.delete
        repo = MealEventRepository(session)
        ev = await session.get(MealEvent, event_id)
        await repo.soft_delete(ev)
        await repo.invalidate_derived_for_meal(UID, event_id)
        await session.commit()

        after = await _insulin_rows(session, UID)
        session.expire_all()
        dose = await session.get(InsulinDose, dose_id)
        return after, dose


def test_soft_delete_clears_carb_snapshot_from_ml_export():
    after, dose = _run(_scenario())

    # 1) EXPORT: dávka tam pořád patří (je to reálná terapie), ale bez sacharidů
    #    smazaného jídla — jinak by je model trénoval na datech, která uživatel smazal.
    assert len(after) == 1
    assert after[0]["amount"] == 4.0
    assert after[0]["carbs"] is None, "carb snapshot smazaného jídla zůstal v ML exportu"

    # 2) STAV ŘÁDKU: FK i celý snapshot (hodnota + čas) jsou vynulované.
    assert dose.meal_event_id is None
    assert dose.meal_carbs_snapshot is None
    assert dose.meal_carbs_snapshot_at is None
