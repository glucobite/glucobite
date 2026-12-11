"""⭐ U7-2 (15. 10. 2026) — `/auth/logout` s PROŠLÝM access tokenem.

Dřív: `Depends(get_current_user)` ⇒ s prošlým (nebo žádným) access tokenem
odpověď 401 a refresh token v DB **dál platil** (až 30 dní). Mobil
(`auth_repository_impl.dart::logout`) chybu spolkne a smaže jen data
v telefonu — server o odhlášení nevěděl.

Rozhodnutí majitele 15. 10. 2026: ano, zneplatnit refresh token z cookie /
těla, i když access token vypršel. Bezpečně:
* odhlášení ⛔ nesmí odhlásit nikoho jiného (cizí token se nerevokuje);
* chybějící / neznámý refresh token ⇒ i tak 200 a smazaná cookie
  (idempotentní);
* platný access token ⇒ dnešní chování (revoke + audit `auth.logout`).

Proti kódu PŘED U7-2 (ověřeno 15. 10. 2026 přes `git archive HEAD backend`
do scratchpadu): padá **7 z 7** — router vracel 401 bez access tokenu / s
prošlým, neznal tělo, služba revokovala i cizí token a auditovala `None`.
`test_router_platny_access_jako_dnes` padá předtím jen proto, že starý router
ověřoval access token mimo službu (`Depends(get_current_user)` → DB); po
opravě hlídá, že platný access se chová jako dřív. Po opravě 7 / 7.

Bez DB (falešná služba / falešné repozitáře). Skutečný průchod přes DB
(login → prošlý access → logout → `/auth/refresh` 401) je v
`test_u7_logout_db_2026_10_15.py` — ten ověří až G5 (potřebuje test DB).
    cd backend && .venv\\Scripts\\python.exe -m pytest --noconftest -q \
        tests/test_u7_logout_prosly_token_2026_10_15.py
"""
from __future__ import annotations

import os
from types import SimpleNamespace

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

from services.auth_service import AuthService  # noqa: E402

PROSLY = "prosly.access.token"
PLATNY = "platny.access.token"


# ═══════════════════════════════════════════════════════════════════════════
# Router (falešná služba)
# ═══════════════════════════════════════════════════════════════════════════

class _FalesnaSluzba:
    def __init__(self):
        self.odhlaseni: list = []

    async def get_current_user_from_token(self, token, allow_device_token=False):
        if token == PLATNY:
            return SimpleNamespace(id=7)
        raise HTTPException(status_code=401, detail="token_invalid")

    async def logout(self, refresh_token, user_id):
        self.odhlaseni.append((refresh_token, user_id))


@pytest.fixture
def _app():
    from fastapi import FastAPI

    from routers import auth

    sluzba = _FalesnaSluzba()
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")
    app.dependency_overrides[auth._get_auth_service] = lambda: sluzba
    app.state.sluzba = sluzba
    return app


def _klient(app, cookie: str | None = None):
    cookies = {"refresh_token": cookie} if cookie else None
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                             base_url="http://t", cookies=cookies)


def _smazana_cookie(r) -> bool:
    return any(h.startswith("refresh_token=") and "Max-Age=0" in h
               for h in r.headers.get_list("set-cookie"))


async def test_router_prosly_access_zneplatni_refresh_2026_10_15(_app):
    """⭐⭐ Dnes 401 a refresh token dál platí. Po opravě 200 + revoke."""
    async with _klient(_app, cookie="rt-123") as c:
        r = await c.post("/api/v1/auth/logout",
                         headers={"Authorization": f"Bearer {PROSLY}"})
    assert r.status_code == 200, r.text
    assert _app.state.sluzba.odhlaseni == [("rt-123", None)]
    assert _smazana_cookie(r)


async def test_router_bez_ceho_koli_je_200_idempotentni_2026_10_15(_app):
    """Bez access i bez refresh tokenu ⇒ 200 a smazaná cookie (nic k revoke)."""
    async with _klient(_app) as c:
        r = await c.post("/api/v1/auth/logout")
    assert r.status_code == 200, r.text
    assert _app.state.sluzba.odhlaseni == []
    assert _smazana_cookie(r)


async def test_router_refresh_z_tela_kdyz_neni_cookie_2026_10_15(_app):
    async with _klient(_app) as c:
        r = await c.post("/api/v1/auth/logout", json={"refresh_token": "rt-z-tela"})
    assert r.status_code == 200, r.text
    assert _app.state.sluzba.odhlaseni == [("rt-z-tela", None)]


async def test_router_platny_access_jako_dnes_2026_10_15(_app):
    """Pojistka dnešního chování: platný access ⇒ logout(token, user.id), 200."""
    async with _klient(_app, cookie="rt-123") as c:
        r = await c.post("/api/v1/auth/logout",
                         headers={"Authorization": f"Bearer {PLATNY}"})
    assert r.status_code == 200
    assert _app.state.sluzba.odhlaseni == [("rt-123", 7)]


# ═══════════════════════════════════════════════════════════════════════════
# Služba (falešné repozitáře)
# ═══════════════════════════════════════════════════════════════════════════

class _Repo:
    def __init__(self, tokeny: dict):
        self.tokeny = tokeny

    async def get_by_token(self, token):
        return self.tokeny.get(token)

    async def revoke(self, token):
        rt = self.tokeny.get(token)
        if rt:
            rt.is_revoked = True


class _Audit:
    def __init__(self):
        self.zaznamy: list = []

    async def create(self, **kw):
        self.zaznamy.append(kw)


class _DB:
    def __init__(self):
        self.commitu = 0

    async def flush(self):
        pass

    async def commit(self):
        self.commitu += 1


def _sluzba(tokeny: dict):
    s = AuthService.__new__(AuthService)
    s.db = _DB()
    s.token_repo = _Repo(tokeny)
    s.audit_repo = _Audit()
    return s


async def test_sluzba_bez_access_revokuje_a_audituje_vlastnika_2026_10_15():
    rt = SimpleNamespace(user_id=42, is_revoked=False)
    s = _sluzba({"rt-42": rt})
    await s.logout("rt-42", None)
    assert rt.is_revoked is True
    assert s.audit_repo.zaznamy == [{"action": "auth.logout", "user_id": 42}]
    assert s.db.commitu == 1


async def test_sluzba_cizi_token_nerevokuje_nikoho_jineho_2026_10_15():
    """⛔ Odhlášení nesmí odhlásit nikoho jiného: přihlášený 7 pošle token 42."""
    rt = SimpleNamespace(user_id=42, is_revoked=False)
    s = _sluzba({"rt-42": rt})
    await s.logout("rt-42", 7)
    assert rt.is_revoked is False
    assert s.audit_repo.zaznamy == [] and s.db.commitu == 0


async def test_sluzba_neznamy_token_bez_access_nic_2026_10_15():
    s = _sluzba({})
    await s.logout("neznamy", None)
    assert s.audit_repo.zaznamy == [] and s.db.commitu == 0
