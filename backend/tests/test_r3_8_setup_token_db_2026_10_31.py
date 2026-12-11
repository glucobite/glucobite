"""⭐ R3-8 (31. 10. 2026) — instalační kód prvního správce, DB varianta (Zkušebna).

Majitel 30. 10. 2026: *„bod 3 -> ok super udelat prosim!“*. Přes skutečný
``POST /api/v1/auth/register`` a PostgreSQL (transakční zámek jede doopravdy).
Dnes spadne (prázdný server založí správce bez kódu; ``setup_token_service``
neexistuje) → po opravě projde. Lokálně bez DB nepoběží — ověří Zkušebna.
"""
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select

from config import settings
from models.user import User
from services import household_invite_service as hi
from utils.security import hash_password

_PW = "SilneHeslo123!"


@pytest.fixture(autouse=True)
def _rezim(monkeypatch):
    from middleware import rate_limit
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    monkeypatch.setattr(settings, "first_admin_email", "")
    rate_limit._buckets.clear()
    st.zanikni()
    yield
    st.zanikni()
    rate_limit._buckets.clear()


def _email() -> str:
    return f"r38_{uuid.uuid4().hex[:10]}@glucobite.local"


@pytest_asyncio.fixture
async def prazdny_server(db, monkeypatch):
    """Prázdný server i v testovací DB s cizími účty (vzor VV-R1 B)."""
    puvodni = {r[0] for r in (await db.execute(select(User.id))).all()}

    async def _nejaky_novy(session):
        ids = {r[0] for r in (await session.execute(select(User.id))).all()}
        return bool(ids - puvodni)

    monkeypatch.setattr(hi, "_nejaky_uzivatel", _nejaky_novy)


async def _registruj(client, email, code=None):
    body = {"email": email, "password": _PW}
    if code is not None:
        body["invite_code"] = code
    return await client.post("/api/v1/auth/register", json=body)


async def _uzivatel(db, email):
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


@pytest.mark.asyncio
async def test_db_bez_tokenu_spravce_nevznikne_2026_10_31(client, db, prazdny_server):
    from services import setup_token_service as st

    kod = st.vytvor()
    email = _email()
    r = await _registruj(client, email)
    assert r.status_code == 403, r.text
    assert kod not in r.text
    assert await _uzivatel(db, email) is None
    spatny = await _registruj(client, email, "AAAA-BBBB-CCCC-DDDD")
    assert spatny.status_code == 403 and kod not in spatny.text
    assert await _uzivatel(db, email) is None


@pytest.mark.asyncio
async def test_db_bez_vygenerovaneho_tokenu_spravce_nevznikne_2026_10_31(
    client, db, prazdny_server,
):
    email = _email()
    r = await _registruj(client, email, "AAAA-BBBB-CCCC-DDDD")
    assert r.status_code == 403, r.text
    assert await _uzivatel(db, email) is None


@pytest.mark.asyncio
async def test_db_s_tokenem_vznikne_spravce_a_token_zanikne_2026_10_31(
    client, db, prazdny_server,
):
    from services import setup_token_service as st

    kod = st.vytvor()
    email = _email()
    r = await _registruj(client, email, kod)
    assert r.status_code == 202, r.text
    assert kod not in r.text  # ⛔ token nikdy do HTTP odpovědi
    u = await _uzivatel(db, email)
    assert u is not None and u.is_admin is True and u.created_via == "first_admin"
    assert st.je_aktivni() is False
    # týž kód podruhé: server už prázdný není ⇒ kód není pozvánka ⇒ 403, nikdo nový
    druhy = _email()
    r2 = await _registruj(client, druhy, kod)
    assert r2.status_code == 403, r2.text
    assert await _uzivatel(db, druhy) is None


@pytest.mark.asyncio
async def test_db_server_se_spravcem_registrace_jako_driv_2026_10_31(client, db):
    """U majitele beze změny: správce existuje ⇒ žádný kód, pozvánka domácnosti
    funguje jako dřív, bez kódu 404."""
    from services import setup_token_service as st

    spravce = User(email=_email(), username=f"r38_{uuid.uuid4().hex[:8]}",
                   hashed_password=hash_password(_PW), is_active=True, is_admin=True)
    db.add(spravce)
    await db.flush()
    _row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id, note="clen")
    await db.flush()

    bez = _email()
    r = await _registruj(client, bez)
    assert r.status_code == 404, r.text
    assert await _uzivatel(db, bez) is None

    clen = _email()
    r = await _registruj(client, clen, kod)
    assert r.status_code == 202, r.text
    u = await _uzivatel(db, clen)
    assert u is not None and u.is_admin is False
    assert st.je_aktivni() is False


@pytest.mark.asyncio
async def test_db_verejna_registrace_bez_tokenu_neni_spravce_2026_10_31(
    client, db, prazdny_server, monkeypatch,
):
    """Prázdný server + ENABLE_REGISTRATION=true: bez kódu jen běžný účet
    (dřív správce)."""
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "enable_registration", True)
    st.vytvor()
    email = _email()
    r = await _registruj(client, email)
    assert r.status_code == 202, r.text
    u = await _uzivatel(db, email)
    assert u is not None and u.is_admin is False and u.created_via != "first_admin"
