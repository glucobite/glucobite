"""⭐ U7-2 (15. 10. 2026) — `/auth/logout` s prošlým access tokenem, přes DB.

Potřebuje test DB (fixtury `client`, `test_user` z `conftest.py`) ⇒ ověří
až G5 na serveru (lokálně celá sada s DB nejde). Logika bez DB:
`test_u7_logout_prosly_token_2026_10_15.py`.

Dnes (před U7-2): logout s prošlým access tokenem = 401 a následný
`/auth/refresh` se STEJNOU cookie = 200 (refresh token dál platí).
Po opravě: logout 200 a `/auth/refresh` 401.
"""
import pytest
from httpx import AsyncClient

from config import settings
from models.user import User
from utils.security import create_access_token


@pytest.mark.asyncio
async def test_logout_prosly_access_zneplatni_refresh_v_db_2026_10_15(
    client: AsyncClient, test_user: User
):
    login = await client.post(
        "/api/v1/auth/login",
        json={"email": "test@glucobite.local", "password": "TestPassword123!"},
    )
    assert login.status_code == 200
    prosly = create_access_token(
        subject=str(test_user.id),
        secret_key=settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
        expires_minutes=-5,
    )

    resp = await client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {prosly}"}
    )
    assert resp.status_code == 200, resp.text

    # Cookie mohla být smazaná odpovědí ⇒ pošleme původní refresh token ručně.
    rt = login.cookies.get("refresh_token")
    assert rt
    client.cookies.set("refresh_token", rt)
    znovu = await client.post("/api/v1/auth/refresh")
    assert znovu.status_code == 401, "refresh token po odhlášení ⛔ nesmí platit"


@pytest.mark.asyncio
async def test_logout_bez_tokenu_je_200_2026_10_15(client: AsyncClient):
    resp = await client.post("/api/v1/auth/logout")
    assert resp.status_code == 200, resp.text
