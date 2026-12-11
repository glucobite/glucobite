"""📣 RUN9c (10. 11. 2026) — proužek „vyšla nová verze serveru" vidí VŠICHNI.

🗣️ Majitel 10. 11. 2026 doslova: *„2 vsem - co kdyz spravce je rodic ktery to moc
neotvira - jen at to vidi vsichni, stejne nebude moc lidi kteri budou poizivat
vice uzivatelu v domacnosti"*.

``GET /api/v1/app/server-update`` (P3, RUN9b) je za přihlášením
(``get_current_user``) a ⛔ NESMÍ se omezit jen na správce domácnosti
(``is_admin``): člen domácnosti dostane stejnou odpověď jako správce.
Bez přihlášení dál 401 (⛔ veřejné ``/version-info`` nic neprozradí).

    cd backend && python -m pytest tests/test_run9c_server_update_vsichni_2026_11_10.py -q
"""
from __future__ import annotations

import inspect

import pytest
import pytest_asyncio

from models.user import User
from services import update_check_service as ucs
from utils.security import hash_password

_PW = "SilneHeslo123!"


@pytest.fixture(autouse=True)
def _stav(monkeypatch):
    from middleware import rate_limit

    ucs._reset_for_tests()
    rate_limit._buckets.clear()
    monkeypatch.setitem(ucs._state, "status", "ok")
    # 🚆 Sestava 1.0.0 (7. 12. 2026, KONTROLA-SESTAVA V14-1): RELEASE_TAG = "sestava-1.0.0" ⇒ novější vydání
    # musí být vyšší sestava (dřív `v1.99.0` × prázdný RELEASE_TAG ⇒ porovnání s BACKEND_VERSION).
    monkeypatch.setitem(ucs._state, "latest_release", "sestava-9.9.9")
    yield
    ucs._reset_for_tests()
    rate_limit._buckets.clear()


async def _ucet(db, jmeno: str, admin: bool) -> User:
    u = User(
        email=f"{jmeno}@glucobite.local", username=jmeno,
        hashed_password=hash_password(_PW), is_active=True, is_admin=admin,
    )
    db.add(u)
    await db.flush()
    return u


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest_asyncio.fixture
async def spravce(db) -> User:
    return await _ucet(db, "run9c_spravce", True)


@pytest_asyncio.fixture
async def clen(db) -> User:
    return await _ucet(db, "run9c_clen", False)


async def test_clen_domacnosti_vidi_totez_co_spravce(client, spravce, clen):
    r_s = await client.get("/api/v1/app/server-update",
                           headers=await _login(client, spravce.email))
    r_c = await client.get("/api/v1/app/server-update",
                           headers=await _login(client, clen.email))
    assert r_s.status_code == 200 and r_c.status_code == 200
    assert r_c.json() == r_s.json()
    assert r_c.json()["newer_available"] is True
    assert r_c.json()["latest_release"] == "sestava-9.9.9"


async def test_bez_prihlaseni_dal_401(client):
    r = await client.get("/api/v1/app/server-update")
    assert r.status_code == 401


def test_endpoint_nevyzaduje_spravce():
    """⛔ Žádná kontrola ``is_admin`` / role správce v endpointu."""
    from routers import server_update

    zdroj = inspect.getsource(server_update.server_update)
    assert "is_admin" not in zdroj
    assert "get_current_admin" not in zdroj and "require_admin" not in zdroj
