"""⭐ run3 (29. 10. 2026) — DB testy pro Zkušebnu (PostgreSQL, conftest ``client`` / ``db``).

Lokálně bez DB nepoběží — ověří Zkušebna. Každý „dnes spadne → po opravě projde":
  • R2-2  pozvaný člen domácnosti začne s ``email_verified=False`` (dřív True
          natvrdo); odkaz z e-mailu ho ověří; ⛔ přihlášení na ověření nečeká;
  • R2-3  ``FIRST_ADMIN_EMAIL``: na prázdném serveru jiný e-mail ⇒ 403, žádný účet;
  • R2-5  smazání účtu člena vynuluje ``used_by_user_id`` / ``note`` v pozvánce,
          pozvánka zůstane „použitá";
  • Z7-4  STUDY_MODE + registrace bez kódu ⇒ 403 s vlastní větou;
  • VV-S3 ``/status/last-meal`` bez ``STATUS_USER_ID`` ⇒ ``reason``.
"""
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select

from config import settings
from models.household_invite import HouseholdInvite
from models.user import User
from services import household_invite_service as hi
from utils.security import hash_password

_PW = "SilneHeslo123!"


@pytest.fixture(autouse=True)
def _rezim(monkeypatch):
    from middleware import rate_limit

    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    monkeypatch.setattr(settings, "first_admin_email", "")
    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


def _email() -> str:
    return f"run3_{uuid.uuid4().hex[:10]}@glucobite.local"


@pytest_asyncio.fixture
async def spravce(db) -> User:
    u = User(email=_email(), username=f"sp_{uuid.uuid4().hex[:8]}",
             hashed_password=hash_password(_PW), is_active=True, is_admin=True)
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def prazdny_server(db, monkeypatch):
    puvodni = {r[0] for r in (await db.execute(select(User.id))).all()}

    async def _nejaky_novy(session):
        ids = {r[0] for r in (await session.execute(select(User.id))).all()}
        return bool(ids - puvodni)

    monkeypatch.setattr(hi, "_nejaky_uzivatel", _nejaky_novy)
    # ⭐ R3-8 (31. 10. 2026): první správce jen s instalačním kódem z logu.
    from services import setup_token_service as st

    kod = st.vytvor()
    yield kod
    st.zanikni()


async def _registruj(client, email, code=None):
    body = {"email": email, "password": _PW}
    if code is not None:
        body["invite_code"] = code
    return await client.post("/api/v1/auth/register", json=body)


async def _uzivatel(db, email):
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


@pytest.mark.asyncio
async def test_r2_2_pozvany_neovereny_a_odkaz_overi_2026_10_29(client, db, spravce):
    from services import email_verification_service as ev

    _row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id, note="clen")
    await db.flush()
    email = _email()
    assert (await _registruj(client, email, kod)).status_code == 202
    u = await _uzivatel(db, email)
    assert u is not None and u.email_verified is False
    # ⛔ přihlášení na ověření nečeká
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, r.text
    me = await client.get("/api/v1/auth/me",
                          headers={"Authorization": f"Bearer {r.json()['access_token']}"})
    assert me.status_code == 200 and me.json()["email_verified"] is False
    spatne = await client.get("/api/v1/auth/verify-email", params={"token": "1.2.3"})
    assert spatne.status_code == 400
    # ⭐ K-RUN3-1 (RUN8 B3 a, 5. 11. 2026): GET jen ukáže tlačítko, ověří POST
    dobre = await client.get("/api/v1/auth/verify-email",
                             params={"token": ev.vytvor_token(u.id, email)})
    assert dobre.status_code == 200
    await db.refresh(u)
    assert u.email_verified is False
    potvrzeno = await client.post("/api/v1/auth/verify-email",
                                  params={"token": ev.vytvor_token(u.id, email)})
    assert potvrzeno.status_code == 200
    await db.refresh(u)
    assert u.email_verified is True


@pytest.mark.asyncio
async def test_r2_3_first_admin_email_jiny_odmitnut_2026_10_29(client, db, prazdny_server,
                                                             monkeypatch):
    vyhrazeny = _email()
    monkeypatch.setattr(settings, "first_admin_email", vyhrazeny.upper())
    cizi = _email()
    r = await _registruj(client, cizi, prazdny_server)  # správný kód, cizí e-mail
    assert r.status_code == 403, r.text
    assert vyhrazeny not in r.text
    assert await _uzivatel(db, cizi) is None
    ok = await _registruj(client, vyhrazeny, prazdny_server)
    assert ok.status_code == 202, ok.text
    u = await _uzivatel(db, vyhrazeny)
    assert u is not None and u.is_admin is True and u.created_via == "first_admin"


@pytest.mark.asyncio
async def test_r2_5_smazani_clena_vynuluje_pozvanku_2026_10_29(client, db, spravce):
    from services.data_subject_service import DataSubjectService

    row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id, note="Jana")
    await db.flush()
    email = _email()
    assert (await _registruj(client, email, kod)).status_code == 202
    clen = await _uzivatel(db, email)
    await db.refresh(row)
    assert row.used_by_user_id == clen.id
    await DataSubjectService(db).hard_delete(clen)
    await db.refresh(row)
    assert row.used_by_user_id is None and row.note is None
    assert row.used_at is not None
    assert hi.stav_pozvanky(row) == hi.STAV_POUZITA
    assert (await _registruj(client, _email(), kod)).status_code == 403  # ⛔ neožije
    assert (await db.execute(select(HouseholdInvite).where(
        HouseholdInvite.id == row.id))).scalar_one_or_none() is not None


@pytest.mark.asyncio
async def test_z7_4_study_bez_kodu_vlastni_veta_2026_10_29(client, db, spravce, monkeypatch):
    from services.auth_service import ZPRAVA_BEZ_KODU

    monkeypatch.setattr(settings, "study_mode", True)
    r = await _registruj(client, _email())
    assert r.status_code == 403, r.text
    assert ZPRAVA_BEZ_KODU in r.text and "Neplatný nebo použitý" not in r.text


@pytest.mark.asyncio
async def test_vv_s3_last_meal_bez_uctu_rekne_proc_2026_10_29(client, monkeypatch):
    monkeypatch.setattr(settings, "status_api_key", "run3-zkusebni-klic")
    monkeypatch.setattr(settings, "status_user_id", None)
    r = await client.get("/api/v1/status/last-meal", headers={"X-API-Key": "run3-zkusebni-klic"})
    assert r.status_code == 200, r.text
    assert r.json() == {"last_meal": None, "reason": "status_user_not_configured"}
