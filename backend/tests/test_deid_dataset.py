"""K7 — de-id dataset skeleton: consent brána + de-identifikace (útočné/negativní).

Ověřuje: (a) v datasetu jsou JEN účty s model_training granted (odmítající NE),
(b) žádné přímé identifikátory (user_id / e-mail / jméno) ve výstupu,
(c) subject_id = deterministický pseudonym ≠ user_id,
(d) dávky is_prime (průtok pera) + is_deleted se NEdostanou do datasetu.
"""
import json
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio

from models.user import User
from utils.security import hash_password

_PW = "DeidTest123!"


@pytest_asyncio.fixture
async def user_a(db) -> User:
    u = User(
        email="deid_a@glucobite.local", username="deid_subj_a",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def user_b(db) -> User:
    u = User(
        email="deid_b@glucobite.local", username="deid_subj_b",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _grant_training(db, user_id: int) -> None:
    from services.consent_service import ConsentService
    await ConsentService(db).grant(user_id, "model_training", source="test")


def _cgm(uid: int, **kw):
    from models.glucose_reading import GlucoseReading
    d = dict(
        user_id=uid, value=6.1, timestamp=datetime.now(timezone.utc),
        source="libre2", idempotency_key=str(uuid.uuid4()),
    )
    d.update(kw)
    return GlucoseReading(**d)


def _dose(uid: int, **kw):
    from models.insulin_dose import InsulinDose
    d = dict(
        user_id=uid, amount=5.0, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=datetime.now(timezone.utc), source="manual",
        idempotency_key=str(uuid.uuid4()),  # NOT NULL — unikátní per dávka
    )
    d.update(kw)
    return InsulinDose(**d)


@pytest.mark.asyncio
async def test_deid_only_consented_subjects(db, user_a, user_b):
    """A udělí model_training (+ CGM), B ne (má CGM) → dataset má JEN A."""
    from services.deid_dataset import build_deid_dataset, pseudonymous_subject_id
    await _grant_training(db, user_a.id)
    db.add(_cgm(user_a.id))
    db.add(_cgm(user_b.id))
    await db.flush()
    data = await build_deid_dataset(db)
    ids = {s["subject_id"] for s in data["subjects"]}
    assert pseudonymous_subject_id(user_a.id) in ids        # souhlas → JE
    assert pseudonymous_subject_id(user_b.id) not in ids     # bez souhlasu → NENÍ
    assert len(data["subjects"]) == 1


@pytest.mark.asyncio
async def test_deid_no_direct_identifiers(db, user_a):
    """Výstup neobsahuje přímé identifikátory (e-mail, jméno, klíč user_id)."""
    from services.deid_dataset import build_deid_dataset
    await _grant_training(db, user_a.id)
    db.add(_cgm(user_a.id))
    await db.flush()
    data = await build_deid_dataset(db)
    blob = json.dumps(data, ensure_ascii=False)
    assert user_a.email not in blob
    assert user_a.username not in blob
    assert '"user_id"' not in blob


@pytest.mark.asyncio
async def test_deid_subject_id_deterministic_pseudonym(db, user_a):
    """subject_id = deterministický HMAC pseudonym (stabilní, ≠ user_id)."""
    from services.deid_dataset import pseudonymous_subject_id
    sid1 = pseudonymous_subject_id(user_a.id)
    sid2 = pseudonymous_subject_id(user_a.id)
    assert sid1 == sid2                       # stabilní per uživatel
    assert sid1.startswith("gb-")
    assert sid1 != str(user_a.id)             # není to user_id
    assert len(sid1) == 3 + 16                # "gb-" + 16 hex znaků


@pytest.mark.asyncio
async def test_deid_excludes_prime_and_deleted_doses(db, user_a):
    """is_prime (průtok pera) + is_deleted dávky se do datasetu NEdostanou."""
    from services.deid_dataset import build_deid_dataset
    await _grant_training(db, user_a.id)
    db.add(_dose(user_a.id))                     # platná terapeutická dávka
    db.add(_dose(user_a.id, is_prime=True))      # průtok pera → ven
    db.add(_dose(user_a.id, is_deleted=True))    # smazaná → ven
    await db.flush()
    data = await build_deid_dataset(db)
    assert len(data["subjects"][0]["insulin"]) == 1   # jen platná dávka
