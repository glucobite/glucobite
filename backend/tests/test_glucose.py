"""Tests for glucose readings endpoints — M11."""

import uuid
from datetime import datetime, timezone

import pytest
from httpx import AsyncClient


# ── helpers ──────────────────────────────────────────────────────────────────

def _reading(value: float = 6.5, source: str = "mock", **kwargs):
    return {
        "value": value,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": source,
        "idempotency_key": kwargs.get("idempotency_key", str(uuid.uuid4())),
        "sensor_serial": kwargs.get("sensor_serial"),
        "raw_value": kwargs.get("raw_value"),
        "is_calibration": kwargs.get("is_calibration", False),
    }


# ── POST /glucose/readings/ ─────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_glucose_readings_batch(client: AsyncClient, auth_headers: dict):
    """POST with valid readings returns 201 with accepted_count."""
    resp = await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": [_reading(5.5), _reading(7.2)]},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["accepted_count"] == 2
    assert data["duplicate_count"] == 0
    assert data["rejected_items"] == []


@pytest.mark.asyncio
async def test_glucose_idempotency(client: AsyncClient, auth_headers: dict):
    """Duplicate idempotency_key is counted but not rejected."""
    key = str(uuid.uuid4())
    reading = _reading(6.0, idempotency_key=key)

    resp1 = await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": [reading]},
        headers=auth_headers,
    )
    assert resp1.status_code == 201
    assert resp1.json()["accepted_count"] == 1

    resp2 = await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": [reading]},
        headers=auth_headers,
    )
    assert resp2.status_code == 201
    assert resp2.json()["accepted_count"] == 0
    assert resp2.json()["duplicate_count"] == 1


@pytest.mark.asyncio
async def test_glucose_validation_out_of_range(client: AsyncClient, auth_headers: dict):
    """Value outside 0.5-40.0 mmol/L is rejected by Pydantic.

    ⭐ PA-P1 — vědomá změna podle rozhodnutí **O138 → B** (majitel „dle
    doporučení", 27. 9. 2026): vadná položka se odmítá PO POLOŽKÁCH
    (``rejected_items``, ``code=out_of_range``, ``permanent=true``), ⛔ ne 422
    na celou dávku. Mez 0,5–40 platí dál: hodnota se ⛔ NEULOŽÍ.
    """
    resp = await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": [_reading(value=50.0)]},
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 0
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (0, "out_of_range", True)
    ]
    listed = await client.get("/api/v1/glucose/readings/", headers=auth_headers)
    assert listed.json()["items"] == [], "hodnota mimo rozsah se nesmí uložit"


@pytest.mark.asyncio
async def test_glucose_empty_batch(client: AsyncClient, auth_headers: dict):
    """Empty readings array is rejected by Pydantic."""
    resp = await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": []},
        headers=auth_headers,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_glucose_requires_auth(client: AsyncClient):
    """Unauthenticated request returns 401/403."""
    resp = await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": [_reading()]},
    )
    assert resp.status_code in (401, 403)


# ── GET /glucose/readings/ ──────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_glucose_readings(client: AsyncClient, auth_headers: dict):
    """GET returns readings as items array with server_time."""
    # Create some readings first
    await client.post(
        "/api/v1/glucose/readings/",
        json={"readings": [_reading(8.1), _reading(4.5)]},
        headers=auth_headers,
    )

    resp = await client.get(
        "/api/v1/glucose/readings/",
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "server_time" in data
    assert len(data["items"]) >= 2


@pytest.mark.asyncio
async def test_list_glucose_readings_since(client: AsyncClient, auth_headers: dict):
    """GET with since= filters older readings."""
    resp = await client.get(
        "/api/v1/glucose/readings/",
        params={"since": "2099-01-01T00:00:00Z"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 0
