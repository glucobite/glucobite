"""🔴 U9 (16. 10. 2026) — klouzavá platnost refresh tokenu, přes DB.

⚠️ Potřebuje test DB (fixtury `client`, `test_user`, `db` z
`conftest.py`) ⇒ ověří až G5 na serveru. Logika bez DB:
`test_u9_klouzava_platnost_refresh_2026_10_16.py`.

Dnes (před U9): `/auth/refresh` platnost NEposouvá ⇒ `expires_at` zůstane
na `login + 30 dní` a odpověď nemá `refresh_expires_at`.
Po opravě: `expires_at` = `teď + 30 dní` (strop 365 dní od přihlášení),
hodnota tokenu stejná, odhlášení dál revokuje.
"""
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select

from models.refresh_token import RefreshToken
from models.user import User


async def _login(client: AsyncClient):
    r = await client.post(
        "/api/v1/auth/login",
        json={"email": "test@glucobite.local", "password": "TestPassword123!"},
    )
    assert r.status_code == 200, r.text
    return r


@pytest.mark.asyncio
async def test_refresh_posune_expires_at_v_db_2026_10_16(
    client: AsyncClient, test_user: User, db
):
    login = await _login(client)
    assert "refresh_expires_at" in login.json()
    rt = (
        await db.execute(
            select(RefreshToken).where(RefreshToken.user_id == test_user.id)
        )
    ).scalars().first()
    # Napodob incident: token „přihlášený před 29 dny", zbývá 1 hodina.
    ted = datetime.now(timezone.utc)
    rt.created_at = ted - timedelta(days=29)
    rt.expires_at = ted + timedelta(hours=1)
    await db.commit()

    r = await client.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    await db.refresh(rt)
    vyprsi = rt.expires_at if rt.expires_at.tzinfo else rt.expires_at.replace(
        tzinfo=timezone.utc
    )
    assert vyprsi > ted + timedelta(days=29), "platnost se neposunula"
    assert datetime.fromisoformat(r.json()["refresh_expires_at"]) == vyprsi

    # Druhá obnova TÝMŽ tokenem projde (žádná rotace).
    r2 = await client.post("/api/v1/auth/refresh")
    assert r2.status_code == 200, r2.text


@pytest.mark.asyncio
async def test_odhlaseni_dal_revokuje_2026_10_16(client: AsyncClient, test_user: User):
    login = await _login(client)
    token = login.json()["access_token"]
    rt = login.cookies.get("refresh_token")
    out = await client.post(
        "/api/v1/auth/logout", headers={"Authorization": f"Bearer {token}"}
    )
    assert out.status_code == 200
    client.cookies.set("refresh_token", rt)
    znovu = await client.post("/api/v1/auth/refresh")
    assert znovu.status_code == 401
