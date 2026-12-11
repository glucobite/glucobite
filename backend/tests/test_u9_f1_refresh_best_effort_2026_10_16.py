"""U9-F1-3 (K-U9-3, 16. 10. 2026) — posun platnosti při obnově je best-effort.

Modelová situace: databáze jde číst, ale ne zapisovat (plný disk, zámek).
Od U9 (backend 1.40.0) `/auth/refresh` posouvá `expires_at` a commituje.
`commit()` bez `try` ⇒ výjimka ⇒ `/auth/refresh` **500** ⇒ ten cyklus
pozadí telefonu nemá access token (⛔ nikoho to neodhlásí, ale zbytečně).

Oprava: zápis v try/except — při chybě `rollback`, varování
`auth.refresh_platnost_neposunuta` (user_id, ⛔ token), vrátit access token
a STAROU platnost (cookie `max_age` podle staré). Po rollbacku se ⛔ nesahá
na atributy ORM objektů (async lazy load ⇒ MissingGreenlet) — tady to hlídá
„otrávený" token / uživatel, které po rollbacku na čtení vyhodí.

⛔ Beze změny: bez rotace, strop 365, „nikdy nezkrátí", 401 pro neplatný
token (hlídá `test_u9_klouzava_platnost_refresh_2026_10_16.py`).

Dnes (na 746ac739) padá: commit vyhodí ⇒ výjimka ze služby / 500 z routeru.

    cd backend && .venv\\Scripts\\python.exe -m pytest --noconftest -q \
        tests/test_u9_f1_refresh_best_effort_2026_10_16.py
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from services import auth_service as auth_service_mod  # noqa: E402
from services.auth_service import AuthService  # noqa: E402

UTC = timezone.utc


class _ChybaZapisu(Exception):
    """Napodobenina chyby DB při zápisu (např. plný disk)."""


class _Stav:
    rollbacknuto = False


class _OtravenyOrm:
    """ORM objekt: po rollbacku vyhodí při čtení atributu (jako async lazy
    load mimo greenlet ⇒ MissingGreenlet)."""

    def __init__(self, stav: _Stav, **hodnoty):
        object.__setattr__(self, "_stav", stav)
        object.__setattr__(self, "_hodnoty", dict(hodnoty))

    def __getattr__(self, jmeno):
        stav = object.__getattribute__(self, "_stav")
        if stav.rollbacknuto:
            raise AssertionError(f"čtení `{jmeno}` po rollbacku (MissingGreenlet)")
        hodnoty = object.__getattribute__(self, "_hodnoty")
        if jmeno in hodnoty:
            return hodnoty[jmeno]
        raise AttributeError(jmeno)

    def __setattr__(self, jmeno, hodnota):
        object.__getattribute__(self, "_hodnoty")[jmeno] = hodnota


class _PadajiciDb:
    def __init__(self, stav: _Stav, *, commit_vyhodi=True, rollback_vyhodi=False):
        self.stav = stav
        self.commit_vyhodi = commit_vyhodi
        self.rollback_vyhodi = rollback_vyhodi
        self.commity = 0
        self.rollbacky = 0

    async def commit(self):
        self.commity += 1
        if self.commit_vyhodi:
            raise _ChybaZapisu("disk plny")

    async def rollback(self):
        self.rollbacky += 1
        self.stav.rollbacknuto = True
        if self.rollback_vyhodi:
            raise _ChybaZapisu("rollback taky nejde")

    async def flush(self):
        pass


class _TokenRepo:
    def __init__(self, rt):
        self.rt = rt

    async def get_valid(self, token):
        if token != "tajny-refresh":
            return None
        return self.rt


class _UserRepo:
    def __init__(self, user):
        self.user = user

    async def get_by_id(self, _id):
        return self.user


def _sluzba(*, commit_vyhodi=True, rollback_vyhodi=False):
    stav = _Stav()
    ted = datetime.now(UTC)
    puvodni = ted + timedelta(hours=2)
    rt = _OtravenyOrm(
        stav,
        user_id=1,
        created_at=ted - timedelta(days=30),
        expires_at=puvodni,
        is_revoked=False,
    )
    user = _OtravenyOrm(stav, id=1, is_active=True)
    db = _PadajiciDb(stav, commit_vyhodi=commit_vyhodi, rollback_vyhodi=rollback_vyhodi)
    s = AuthService(db)
    s.token_repo = _TokenRepo(rt)
    s.user_repo = _UserRepo(user)
    return s, db, puvodni


class _Log:
    def __init__(self):
        self.varovani = []
        self.info = []

    def warning(self, udalost, **kw):
        self.varovani.append((udalost, kw))

    def info_(self, udalost, **kw):
        self.info.append((udalost, kw))


@pytest.fixture
def log(monkeypatch):
    zaznam = _Log()

    class _L:
        def warning(self, udalost, **kw):
            zaznam.warning(udalost, **kw)

        def info(self, udalost, **kw):
            zaznam.info_(udalost, **kw)

        def __getattr__(self, _jmeno):
            return lambda *a, **k: None

    monkeypatch.setattr(auth_service_mod, "logger", _L())
    return zaznam


# ═══════════════════════════════════════════════════════════════════════════
# Služba
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_commit_vyhodi_vrati_token_a_puvodni_platnost_2026_10_16(log):
    s, db, puvodni = _sluzba()
    access, vyprsi = await s.refresh("tajny-refresh")
    assert access, "access token se vydá i bez posunu platnosti"
    assert vyprsi == puvodni, "vrací STAROU platnost"
    assert db.commity == 1
    assert db.rollbacky == 1, "po chybě zápisu rollback"
    udalosti = [u for u, _ in log.varovani]
    assert udalosti == ["auth.refresh_platnost_neposunuta"]
    kw = log.varovani[0][1]
    assert kw.get("user_id") == 1
    assert "tajny-refresh" not in repr(kw), "⛔ token do logu"
    # běžný záznam obnovy: neposunuto, stará platnost
    (u, info), = log.info
    assert u == "auth.token_refreshed"
    assert info["refresh_platnost_posunuta"] is False
    assert "tajny-refresh" not in repr(log.info)


@pytest.mark.asyncio
async def test_i_rollback_vyhodi_zadna_vyjimka_ven_2026_10_16(log):
    s, db, puvodni = _sluzba(rollback_vyhodi=True)
    access, vyprsi = await s.refresh("tajny-refresh")
    assert access and vyprsi == puvodni
    assert db.rollbacky == 1


@pytest.mark.asyncio
async def test_bezna_cesta_beze_zmeny_posune_a_commitne_2026_10_16(log):
    s, db, puvodni = _sluzba(commit_vyhodi=False)
    _, vyprsi = await s.refresh("tajny-refresh")
    assert vyprsi > puvodni + timedelta(days=29)
    assert db.commity == 1 and db.rollbacky == 0
    assert log.varovani == []


@pytest.mark.asyncio
async def test_neplatny_token_dal_401_2026_10_16(log):
    s, db, _ = _sluzba()
    with pytest.raises(HTTPException) as e:
        await s.refresh("cizi")
    assert e.value.status_code == 401
    assert db.commity == 0


# ═══════════════════════════════════════════════════════════════════════════
# Router — 200 místo 500, cookie podle staré platnosti
# ═══════════════════════════════════════════════════════════════════════════

def _max_age(set_cookie: str) -> int:
    for cast in set_cookie.split(";"):
        k, _, v = cast.strip().partition("=")
        if k.lower() == "max-age":
            return int(v)
    raise AssertionError(f"cookie bez Max-Age: {set_cookie}")


@pytest.mark.asyncio
async def test_router_commit_vyhodi_200_cookie_podle_stare_platnosti_2026_10_16(log):
    from fastapi import FastAPI

    from middleware import rate_limit
    from routers import auth

    s, db, puvodni = _sluzba()
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")
    app.dependency_overrides[auth._get_auth_service] = lambda: s
    app.dependency_overrides[rate_limit.refresh_rate_limit] = lambda: None
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    ) as c:
        c.cookies.set("refresh_token", "tajny-refresh")
        r = await c.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["access_token"]
    assert datetime.fromisoformat(body["refresh_expires_at"]) == puvodni
    sc = r.headers.get("set-cookie", "")
    assert "refresh_token=tajny-refresh" in sc, "⛔ hodnota cookie se nemění"
    zbyva = int((puvodni - datetime.now(UTC)).total_seconds())
    assert abs(_max_age(sc) - zbyva) < 60, "max_age podle STARÉ platnosti"
    assert db.rollbacky == 1
