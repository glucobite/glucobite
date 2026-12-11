"""Studijní režim (invite-only registrace) — akceptační/útočné testy.

Ověřuje: (1) veřejná registrace zůstává zavřená (404) když study_mode i
enable_registration OFF; (2) ve study_mode jde registrace JEN s platným
jednorázovým kódem (bez/špatný/použitý → 403); (3) admin-only tvorba kódů;
(4) config guard (study×public se vylučují, study bez consent_enforced legální);
(5) izolace mezi studijními účty. `consent_enforced` u studie zůstává OFF.
"""
import uuid

import pytest
import pytest_asyncio

from config import settings
from models.user import User
from utils.security import hash_password

_PW = "Zkr7Myqp2wLm"  # projde policy (min 8, bez blocklist slov)


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    from middleware import rate_limit
    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


@pytest_asyncio.fixture
async def _server_uz_ma_ucet(db):
    """⭐ VV-R1 B (28. 10. 2026): na PRÁZDNÉM serveru je první účet správce
    (rozhodnutí majitele). Tyhle testy ověřují registraci na serveru, kde už
    účet je (jako server majitele) ⇒ jeden existující účet předem."""
    from models.user import User as _User
    from utils.security import hash_password as _hp

    db.add(_User(
        email="existujici_ucet@glucobite.local", username="existujici_ucet",
        hashed_password=_hp("JineHeslo123!"), is_active=True, is_admin=True,
    ))
    await db.flush()


@pytest_asyncio.fixture
async def admin_user(db) -> User:
    u = User(
        email="study_admin@glucobite.local", username="study_admin",
        hashed_password=hash_password(_PW), is_active=True, is_admin=True,
    )
    db.add(u)
    await db.flush()
    return u


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _email() -> str:
    return f"p_{uuid.uuid4().hex[:10]}@study.local"


# ── config guard ─────────────────────────────────────────────────────────

def test_config_guard_study_public_mutually_exclusive():
    """study_mode × enable_registration se vylučují; study bez consent_enforced
    je legální (papírový souhlas); public bez consent dál raise (beze změny)."""
    from config import Settings
    with pytest.raises(Exception):
        Settings(environment="development", study_mode=True,
                 enable_registration=True, consent_enforced=True)
    # study bez consent_enforced = legální mezistav
    Settings(environment="development", study_mode=True, consent_enforced=False)
    # public bez consent = pořád zakázáno
    with pytest.raises(Exception):
        Settings(environment="development", enable_registration=True,
                 consent_enforced=False)


# ── fail-closed: obě cesty OFF ───────────────────────────────────────────

@pytest.mark.asyncio
async def test_register_404_when_all_off(client, monkeypatch, _server_uz_ma_ucet):
    """enable_registration=False + study_mode=False → /auth/register 404.
    Flagy pinujeme explicitně — produkční kontejner běží se STUDY_MODE=true,
    takže bez pinu by registrace spadla do invite-only větve (403)."""
    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": _email(), "password": _PW},
    )
    assert r.status_code == 404, r.text


# ── study_mode: invite-only ──────────────────────────────────────────────

@pytest.mark.asyncio
async def test_study_register_requires_valid_invite(client, monkeypatch, _server_uz_ma_ucet):
    """study_mode=True: bez kódu i se špatným kódem → 403 (žádný účet)."""
    monkeypatch.setattr(settings, "study_mode", True)
    no_code = await client.post(
        "/api/v1/auth/register", json={"email": _email(), "password": _PW},
    )
    assert no_code.status_code == 403, no_code.text
    bad = await client.post(
        "/api/v1/auth/register",
        json={"email": _email(), "password": _PW, "invite_code": "totalne-neplatny"},
    )
    assert bad.status_code == 403, bad.text


@pytest.mark.asyncio
async def test_study_register_with_valid_invite_single_use(client, db, monkeypatch):
    """Platný kód → registrace projde (202) + účet vznikne + kód se spálí
    (druhé použití → 403)."""
    from services.study_invite_service import create_invite
    from repositories.user_repo import UserRepository

    monkeypatch.setattr(settings, "study_mode", True)
    invite, code = await create_invite(db, created_by=None, note="P01")
    await db.flush()

    email = _email()
    ok = await client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": _PW, "invite_code": code},
    )
    assert ok.status_code == 202, ok.text
    # účet fakt vznikl
    created = await UserRepository(db).get_by_email(email)
    assert created is not None and created.is_admin is False
    assert created.created_via == "study_invite"
    # kód se spálil (jednorázový) → druhé použití 403
    reuse = await client.post(
        "/api/v1/auth/register",
        json={"email": _email(), "password": _PW, "invite_code": code},
    )
    assert reuse.status_code == 403, reuse.text


# ── admin správa kódů ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_study_invite_admin_only(client, admin_user, user_a_nonadmin, monkeypatch):
    """POST /auth/study/invite: admin OK, ne-admin 403, a 404 když study_mode OFF."""
    monkeypatch.setattr(settings, "study_mode", True)
    # ne-admin → 403
    hn = await _login(client, user_a_nonadmin.email)
    r_non = await client.post("/api/v1/auth/study/invite", headers=hn, json={"note": "x"})
    assert r_non.status_code == 403, r_non.text
    # admin → kód (plaintext jednou)
    ha = await _login(client, admin_user.email)
    r_ok = await client.post("/api/v1/auth/study/invite", headers=ha, json={"note": "P02"})
    assert r_ok.status_code == 200, r_ok.text
    assert r_ok.json().get("code")
    # study_mode OFF → 404 i pro admina
    monkeypatch.setattr(settings, "study_mode", False)
    r_off = await client.post("/api/v1/auth/study/invite", headers=ha, json={"note": "x"})
    assert r_off.status_code == 404, r_off.text


@pytest_asyncio.fixture
async def user_a_nonadmin(db) -> User:
    u = User(
        email="study_nonadmin@glucobite.local", username="study_nonadmin",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


# ── izolace mezi studijními účty ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_study_accounts_isolated(client, db, monkeypatch):
    """Dva studijní účty se navzájem nevidí (/me vrací vlastní identitu)."""
    from services.study_invite_service import create_invite

    monkeypatch.setattr(settings, "study_mode", True)
    e1, e2 = _email(), _email()
    for email in (e1, e2):
        _inv, code = await create_invite(db, created_by=None)
        await db.flush()
        r = await client.post(
            "/api/v1/auth/register",
            json={"email": email, "password": _PW, "invite_code": code},
        )
        assert r.status_code == 202, r.text

    h1 = await _login(client, e1)
    h2 = await _login(client, e2)
    me1 = await client.get("/api/v1/auth/me", headers=h1)
    me2 = await client.get("/api/v1/auth/me", headers=h2)
    assert me1.json()["email"] == e1
    assert me2.json()["email"] == e2
    assert me1.json()["id"] != me2.json()["id"]
