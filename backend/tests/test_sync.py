"""Tests for sync endpoints — M11."""

import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient



def _glucose(value=6.5, **kw):
    return {
        "value": value,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": kw.get("source", "mock"),
        "idempotency_key": kw.get("idempotency_key", str(uuid.uuid4())),
        "sensor_serial": None,
        "raw_value": None,
        "is_calibration": False,
    }


def _insulin(amount=3.0, **kw):
    return {
        "amount": amount,
        "insulin_type": "rapid",
        "insulin_name": "NovoRapid",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": kw.get("source", "mock"),
        "idempotency_key": kw.get("idempotency_key", str(uuid.uuid4())),
        "pen_serial": None,
        "note": None,
    }


def _meal_event(**kw):
    return {
        "meal_name_override": kw.get("meal_name_override", "Sync Test Meal"),
        "idempotency_key": kw.get("idempotency_key", str(uuid.uuid4())),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "portion_value": kw.get("portion_value", 1.0),
        "portion_unit": kw.get("portion_unit", "porce"),
        "source": "mobile",
    }


# ── POST /sync/push/ ────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_sync_push_all_entities(client: AsyncClient, auth_headers: dict):
    """Push meal events, glucose, and insulin in single request."""
    resp = await client.post(
        "/api/v1/sync/push/",
        json={
            "meal_events": [_meal_event()],
            "glucose_readings": [_glucose(), _glucose()],
            "insulin_doses": [_insulin()],
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["meal_events"]["accepted"] == 1
    assert data["glucose_readings"]["accepted"] == 2
    assert data["insulin_doses"]["accepted"] == 1
    assert "server_time" in data


@pytest.mark.asyncio
async def test_sync_push_empty(client: AsyncClient, auth_headers: dict):
    """Empty push is valid — all counts zero."""
    resp = await client.post(
        "/api/v1/sync/push/",
        json={"meal_events": [], "glucose_readings": [], "insulin_doses": []},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["meal_events"]["accepted"] == 0
    assert data["glucose_readings"]["accepted"] == 0
    assert data["insulin_doses"]["accepted"] == 0


@pytest.mark.asyncio
async def test_sync_push_idempotency(client: AsyncClient, auth_headers: dict):
    """Duplicate idempotency keys are counted as duplicates."""
    gkey = str(uuid.uuid4())
    reading = _glucose(idempotency_key=gkey)

    resp1 = await client.post(
        "/api/v1/sync/push/",
        json={"glucose_readings": [reading]},
        headers=auth_headers,
    )
    assert resp1.json()["glucose_readings"]["accepted"] == 1

    resp2 = await client.post(
        "/api/v1/sync/push/",
        json={"glucose_readings": [reading]},
        headers=auth_headers,
    )
    assert resp2.json()["glucose_readings"]["duplicates"] == 1
    assert resp2.json()["glucose_readings"]["accepted"] == 0


@pytest.mark.asyncio
async def test_sync_push_requires_auth(client: AsyncClient):
    resp = await client.post(
        "/api/v1/sync/push/",
        json={"meal_events": [], "glucose_readings": [], "insulin_doses": []},
    )
    assert resp.status_code in (401, 403)


@pytest.mark.asyncio
async def test_sync_push_meal_event_with_name_override(
    client: AsyncClient, auth_headers: dict
):
    """Meal event with meal_name_override (no meal_id) is accepted."""
    resp = await client.post(
        "/api/v1/sync/push/",
        json={
            "meal_events": [_meal_event(meal_name_override="Banana")],
        },
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert resp.json()["meal_events"]["accepted"] == 1


# ── GET /sync/pull/ ──────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_sync_pull(client: AsyncClient, auth_headers: dict):
    """Pull returns all entity types."""
    # Push something first
    await client.post(
        "/api/v1/sync/push/",
        json={
            "meal_events": [_meal_event()],
            "glucose_readings": [_glucose()],
            "insulin_doses": [_insulin()],
        },
        headers=auth_headers,
    )

    resp = await client.get(
        "/api/v1/sync/pull/",
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "meal_events" in data
    assert "glucose_readings" in data
    assert "insulin_doses" in data
    assert "server_time" in data
    assert len(data["meal_events"]) >= 1
    assert len(data["glucose_readings"]) >= 1
    assert len(data["insulin_doses"]) >= 1


@pytest.mark.asyncio
async def test_sync_pull_since_future(client: AsyncClient, auth_headers: dict):
    """Pull with future since= returns empty lists."""
    resp = await client.get(
        "/api/v1/sync/pull/",
        params={"since": "2099-01-01T00:00:00Z"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["meal_events"]) == 0
    assert len(data["glucose_readings"]) == 0
    assert len(data["insulin_doses"]) == 0


@pytest.mark.asyncio
async def test_sync_pull_requires_auth(client: AsyncClient):
    resp = await client.get("/api/v1/sync/pull/")
    assert resp.status_code in (401, 403)
