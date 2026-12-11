"""K1 severka: registrace — fail-closed flag, atomický tenant, neenumerace, login po registraci.

Běží proti test DB (conftest). Registrace je za flagem `enable_registration`
(v produkci OFF do K2 brány + K3 UI); testy si ho zapínají monkeypatchem.
Rate-limit bucket (in-process) se mezi testy čistí (jinak 6. volání = 429).
"""
import pytest
import pytest_asyncio
from sqlalchemy import select

from config import settings
from models.user import User
from models.user_profile import UserProfile

_PW = "SilneHeslo123!"


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    """Vyčisti in-process rate-limit bucket před každým testem."""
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


@pytest.mark.asyncio
async def test_register_disabled_returns_404(client, monkeypatch, _server_uz_ma_ucet):
    """Fail-closed: bez ENABLE_REGISTRATION i mimo studijní režim → 404
    (endpoint „neexistuje"). Pinujeme oba flagy — ambientní STUDY_MODE=true
    na produkčním kontejneru by jinak stočil registraci do invite-only větve
    (403 místo 404); test má být hermetický vůči produkčním flagům."""
    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "off@glucobite.local", "password": _PW},
    )
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_register_creates_isolated_tenant(client, db, monkeypatch, _server_uz_ma_ucet):
    """Happy path: User + Profile atomicky; izolovaný, ne-admin, self_signup, neověřený."""
    monkeypatch.setattr(settings, "enable_registration", True)
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "novy@glucobite.local", "password": _PW,
              "locale": "cs", "timezone": "Europe/Prague"},
    )
    assert r.status_code == 202, r.text

    u = (await db.execute(
        select(User).where(User.email == "novy@glucobite.local")
    )).scalar_one_or_none()
    assert u is not None
    assert u.is_admin is False
    assert u.is_active is True
    assert u.email_verified is False        # fáze 1 neblokuje
    assert u.created_via == "self_signup"
    assert u.username == f"user_{u.id}"      # server odvodil, uživatel nezadal

    p = (await db.execute(
        select(UserProfile).where(UserProfile.user_id == u.id)
    )).scalar_one_or_none()
    assert p is not None                     # explicitní profil (default thresholdy)
    assert p.timezone == "Europe/Prague"


@pytest.mark.asyncio
async def test_register_weak_password_422(client, monkeypatch):
    """Slabé heslo → 422 (jednotná password policy)."""
    monkeypatch.setattr(settings, "enable_registration", True)
    r = await client.post(
        "/api/v1/auth/register",
        json={"email": "weak@glucobite.local", "password": "short"},
    )
    assert r.status_code == 422


@pytest.mark.asyncio
async def test_register_no_enumeration(client, db, monkeypatch):
    """Existující e-mail → STEJNÁ 202 (žádný leak) a žádný druhý účet."""
    monkeypatch.setattr(settings, "enable_registration", True)
    r1 = await client.post(
        "/api/v1/auth/register",
        json={"email": "dup@glucobite.local", "password": _PW},
    )
    assert r1.status_code == 202
    r2 = await client.post(
        "/api/v1/auth/register",
        json={"email": "dup@glucobite.local", "password": _PW},
    )
    assert r2.status_code == 202             # neenumerující: stejná odpověď

    rows = (await db.execute(
        select(User).where(User.email == "dup@glucobite.local")
    )).scalars().all()
    assert len(rows) == 1                     # jen jeden účet


@pytest.mark.asyncio
async def test_registered_user_can_login(client, monkeypatch):
    """Po registraci se uživatel přihlásí svým heslem (auto-login schválně NENÍ)."""
    monkeypatch.setattr(settings, "enable_registration", True)
    email = "login_after@glucobite.local"
    r = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": _PW}
    )
    assert r.status_code == 202
    rl = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": _PW}
    )
    assert rl.status_code == 200
    assert "access_token" in rl.json()
