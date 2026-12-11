"""Web 14. kolo 3.2 (25. 11. 2026): deaktivovany ucet pri prihlaseni.

* spravne heslo + is_active=False => 403 "account_deactivated" (appka rekne "napiste spravci");
* SPATNE heslo + is_active=False => porad 401 "invalid_credentials" (bez hesla se o uctu nic neprozradi).
"""
import pytest
from httpx import AsyncClient

from models.user import User


@pytest.mark.asyncio
async def test_deaktivovany_spravne_heslo_403(client: AsyncClient, test_user: User, db):
    test_user.is_active = False
    await db.flush()
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "test@glucobite.local", "password": "TestPassword123!"},
    )
    assert resp.status_code == 403
    assert resp.json()["error"] == "account_deactivated"  # main.py prebaluje detail do "error"
    assert "access_token" not in resp.json()


@pytest.mark.asyncio
async def test_deaktivovany_spatne_heslo_porad_401(client: AsyncClient, test_user: User, db):
    test_user.is_active = False
    await db.flush()
    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": "test@glucobite.local", "password": "WrongPass!"},
    )
    assert resp.status_code == 401
    assert resp.json()["error"] == "invalid_credentials"
