"""R8-D2 (KONTROLA-RUN8, rozhodnutí majitele 6. 11. 2026 „Mazat se smazáním účtu“).

Auditní záznamy ruční glykémie z B11 (``glucose.manual_updated`` / ``_deleted``) nesou
hodnotu a čas glykémie, IP a user-agent. Dřív je smazání účtu jen odpojilo (SET NULL).
Teď je ``hard_delete`` smaže — ⛔ ale jen tyto dvě akce a jen u mazaného uživatele:

* cizí účet: jeho ``glucose.manual_*`` zůstane beze změny,
* jiný audit mazaného účtu (např. ``auth.login``) zůstane jako dřív (user_id → NULL),
* ``account.deleted`` (stopa výmazu) zůstane.

„Dnes spadne": před opravou ``glucose.manual_*`` smazaného účtu v DB zůstaly (user_id NULL).
"""
from __future__ import annotations

import pytest
from sqlalchemy import select

from models.audit_log import AuditLog
from models.user import User
from utils.security import hash_password


async def _user(db, jmeno: str) -> User:
    u = User(
        email=f"{jmeno}@glucobite.local",
        username=jmeno,
        hashed_password=hash_password("R8D2Audit123!"),
        is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


async def _audit(db, uid: int, akce: str, *, hodnota: float | None = None) -> int:
    a = AuditLog(
        user_id=uid,
        action=akce,
        entity_type="glucose_reading" if akce.startswith("glucose.") else "user",
        entity_id=1,
        old_value={"value": hodnota, "timestamp": "2026-11-06T08:00:00+00:00"} if hodnota else None,
        new_value={"is_deleted": True} if akce.endswith("_deleted") else None,
        ip_address="192.0.2.10",
        user_agent="r8-d2-test",
    )
    db.add(a)
    await db.flush()
    return a.id


@pytest.fixture
def denik(monkeypatch, tmp_path):
    from services import erasure_ledger

    cesta = tmp_path / "erasure_ledger.jsonl"
    monkeypatch.setattr(erasure_ledger, "cesta_deniku", lambda: cesta)
    return cesta


@pytest.mark.asyncio
async def test_r8_d2_smazani_uctu_smaze_audit_rucni_glykemie_jen_toho_uctu(db, denik):
    from services.data_subject_service import DataSubjectService

    a = await _user(db, "r8d2_mazany")
    b = await _user(db, "r8d2_cizi")
    a_upr = await _audit(db, a.id, "glucose.manual_updated", hodnota=3.1)
    a_sma = await _audit(db, a.id, "glucose.manual_deleted", hodnota=2.9)
    a_login = await _audit(db, a.id, "auth.login")
    b_sma = await _audit(db, b.id, "glucose.manual_deleted", hodnota=4.2)
    b_upr = await _audit(db, b.id, "glucose.manual_updated", hodnota=5.0)
    uid_a = a.id

    await DataSubjectService(db).hard_delete(a)

    zbyle = {r.id: r for r in (await db.execute(select(AuditLog))).scalars().all()}
    # mazaný účet: audit ruční glykémie pryč
    assert a_upr not in zbyle
    assert a_sma not in zbyle
    # mazaný účet: jiný audit zůstal (jen odpojený, jako dřív)
    assert a_login in zbyle
    assert zbyle[a_login].user_id is None
    # stopa výmazu zůstala
    stopa = [r for r in zbyle.values() if r.action == "account.deleted" and r.entity_id == uid_a]
    assert len(stopa) == 1
    # cizí účet: beze změny
    assert b_sma in zbyle and zbyle[b_sma].user_id == b.id
    assert b_upr in zbyle and zbyle[b_upr].user_id == b.id


def test_r8_d2_mazane_akce_jsou_jen_rucni_glykemie():
    from services.data_subject_service import AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU
    from models.audit_log import AUDIT_ACTIONS

    assert set(AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU) == {"glucose.manual_updated", "glucose.manual_deleted"}
    assert set(AUDIT_AKCE_MAZANE_SE_SMAZANIM_UCTU) <= set(AUDIT_ACTIONS)
