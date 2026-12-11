"""
Tests for Garmin Connect integration endpoints.

Tests use mocked Garmin API — no real Garmin credentials needed.
"""
import os
from unittest.mock import MagicMock, patch

import pytest
from cryptography.fernet import Fernet
from garminconnect import GarminConnectAuthenticationError
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from models.garmin_connection import GarminConnection
from models.user import User

# Set a test Fernet key before importing app
_TEST_FERNET_KEY = Fernet.generate_key().decode()
os.environ.setdefault("GARMIN_ENCRYPTION_KEY", _TEST_FERNET_KEY)


@pytest.mark.asyncio
async def test_garmin_status_not_connected(
    client: AsyncClient, auth_headers: dict
):
    """GET /garmin/status returns connected=false when no Garmin connection."""
    resp = await client.get("/api/v1/garmin/status", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is False
    assert data["last_sync"] is None
    assert data["garmin_email"] is None


@pytest.mark.asyncio
async def test_garmin_connect_success(
    client: AsyncClient, auth_headers: dict, db: AsyncSession
):
    """POST /garmin/connect with mocked Garmin login succeeds."""
    mock_garth = MagicMock()
    mock_garth.dumps.return_value = '{"test": "session_data"}'

    mock_api = MagicMock()
    mock_api.login = MagicMock(return_value=None)  # login succeeds
    mock_api.garth = mock_garth

    with patch(
        "services.garmin_service.GarminService._create_api_client",
        return_value=mock_api,
    ):
        resp = await client.post(
            "/api/v1/garmin/connect",
            json={"email": "garmin-test@example.com", "password": "garmin123"},
            headers=auth_headers,
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is True
    assert "successfully" in data["message"].lower()


@pytest.mark.asyncio
async def test_garmin_connect_bad_credentials(
    client: AsyncClient, auth_headers: dict
):
    """POST /garmin/connect se ŠPATNÝM HESLEM vrací 401 BAD_CREDENTIALS.

    ⚠️ 2026-08-28: test čekal 400 a obecné „failed" — to byl kontrakt PŘED
    M111+, který chybové stavy rozlišil (401 špatné heslo / 503 rate-limit /
    502 Garmin nedostupný). Test navíc mockoval `login` obyčejnou `Exception`,
    což je podle `garmin_service` právě ta NEROZLIŠENÁ větev → 502. Testoval
    tedy něco jiného, než co měl v názvu. Teď se mockuje ta výjimka, kterou
    garminconnect u špatných údajů opravdu vyhodí.
    """
    mock_api = MagicMock()
    mock_api.login = MagicMock(
        side_effect=GarminConnectAuthenticationError("Invalid credentials"))

    with patch(
        "services.garmin_service.GarminService._create_api_client",
        return_value=mock_api,
    ):
        resp = await client.post(
            "/api/v1/garmin/connect",
            json={"email": "garmin-bad@example.com", "password": "wrong"},
            headers=auth_headers,
        )

    assert resp.status_code == 401
    # ⚠️ globální handler v `main.py` přebaluje HTTPException na
    # {"error": ..., "status_code": ...} — proto `error`, ne `detail`.
    assert resp.json()["error"] == "BAD_CREDENTIALS"


@pytest.mark.asyncio
async def test_garmin_connect_unknown_error_is_502(
    client: AsyncClient, auth_headers: dict
):
    """Neznámá chyba při loginu = 502 GARMIN_UNAVAILABLE, ⛔ ne 401.

    Rozlišení je podstatné pro uživatele: 401 znamená „přepiš heslo",
    502 znamená „Garmin má výpadek, zkus to později". Slévat to dohromady
    znamená posílat lidi měnit správné heslo.
    """
    mock_api = MagicMock()
    mock_api.login = MagicMock(side_effect=Exception("nejaka jina chyba"))

    with patch(
        "services.garmin_service.GarminService._create_api_client",
        return_value=mock_api,
    ):
        resp = await client.post(
            "/api/v1/garmin/connect",
            json={"email": "garmin-bad@example.com", "password": "wrong"},
            headers=auth_headers,
        )

    assert resp.status_code == 502
    assert resp.json()["error"] == "GARMIN_UNAVAILABLE"


@pytest.mark.asyncio
async def test_garmin_disconnect(
    client: AsyncClient, auth_headers: dict, db: AsyncSession, test_user: User
):
    """DELETE /garmin/disconnect deactivates connection."""
    # First, create a connection directly in DB
    fernet = Fernet(_TEST_FERNET_KEY.encode())
    conn = GarminConnection(
        user_id=test_user.id,
        garmin_email="garmin-test@example.com",
        garmin_token_json=fernet.encrypt(b'{"garth_session": "data"}').decode(),
        is_active=True,
    )
    db.add(conn)
    await db.flush()

    resp = await client.delete("/api/v1/garmin/disconnect", headers=auth_headers)
    assert resp.status_code == 204


@pytest.mark.asyncio
async def test_garmin_status_connected(
    client: AsyncClient, auth_headers: dict, db: AsyncSession, test_user: User
):
    """GET /garmin/status returns connected=true after connection is created."""
    fernet = Fernet(_TEST_FERNET_KEY.encode())
    conn = GarminConnection(
        user_id=test_user.id,
        garmin_email="garmin-test@example.com",
        garmin_token_json=fernet.encrypt(b'{"garth_session": "data"}').decode(),
        is_active=True,
    )
    db.add(conn)
    await db.flush()

    resp = await client.get("/api/v1/garmin/status", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["connected"] is True
    assert data["garmin_email"] == "garmin-test@example.com"


@pytest.mark.asyncio
async def test_garmin_today_not_connected(
    client: AsyncClient, auth_headers: dict
):
    """GET /garmin/today returns 404 when not connected."""
    resp = await client.get("/api/v1/garmin/today", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_garmin_sync_not_connected(
    client: AsyncClient, auth_headers: dict
):
    """POST /garmin/sync returns 404 when not connected."""
    resp = await client.post("/api/v1/garmin/sync", headers=auth_headers)
    assert resp.status_code == 404
