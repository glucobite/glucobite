"""
Export endpoint tests — JSON, CSV, feature flag, date range validation.
"""
import csv
import io
import uuid
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest
from httpx import AsyncClient

from models.meal import Meal


def _past_iso(minutes: int = 30) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def _iso_days_ago(days: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def _export_params(from_dt: str, to_dt: str, fmt: str = "json") -> dict:
    """Build export query params dict (avoids + URL-encoding issues)."""
    return {"format": fmt, "from": from_dt, "to": to_dt}


async def _create_event(client, auth_headers, meal_id, minutes_ago: int = 30):
    """Helper: create a meal event and return response."""
    return await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json={
            "meal_id": meal_id,
            "portion_value": 1.0,
            "portion_unit": "porce",
            "timestamp": _past_iso(minutes_ago),
            "idempotency_key": str(uuid.uuid4()),
        },
    )


# ── unauthenticated ───────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_export_unauthenticated(client: AsyncClient):
    params = _export_params(_iso_days_ago(7), datetime.now(timezone.utc).isoformat())
    resp = await client.get("/api/v1/export/meal-events", params=params)
    assert resp.status_code == 401


# ── feature flag ─────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_export_disabled_returns_403(
    client: AsyncClient, auth_headers: dict
):
    """When enable_export=False the endpoint must return 403."""
    params = _export_params(_iso_days_ago(7), datetime.now(timezone.utc).isoformat())
    with patch("routers.export.settings") as mock_settings:
        mock_settings.enable_export = False
        resp = await client.get(
            "/api/v1/export/meal-events",
            headers=auth_headers,
            params=params,
        )
    assert resp.status_code == 403


# ── date range validation ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_export_from_after_to_returns_400(
    client: AsyncClient, auth_headers: dict
):
    # from > to
    params = _export_params(
        datetime.now(timezone.utc).isoformat(),
        _iso_days_ago(7),
    )
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_export_range_over_90_days_returns_400(
    client: AsyncClient, auth_headers: dict
):
    params = _export_params(_iso_days_ago(91), datetime.now(timezone.utc).isoformat())
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 400


# ── JSON export ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_export_json_empty(client: AsyncClient, auth_headers: dict):
    """Export with no events returns an empty JSON array."""
    params = _export_params(_iso_days_ago(1), datetime.now(timezone.utc).isoformat())
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("application/json")
    data = resp.json()
    assert isinstance(data, list)


@pytest.mark.asyncio
async def test_export_json_with_events(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """Export returns created events in JSON format with expected fields."""
    create = await _create_event(client, auth_headers, test_meal.id, minutes_ago=15)
    assert create.status_code == 201

    params = _export_params(_iso_days_ago(1), datetime.now(timezone.utc).isoformat())
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    row = data[0]
    assert "id" in row
    assert "timestamp" in row
    assert "meal_name" in row
    assert "portion_value" in row
    assert "portion_unit" in row


@pytest.mark.asyncio
async def test_export_json_content_disposition(
    client: AsyncClient, auth_headers: dict
):
    """Response must have Content-Disposition: attachment; filename=..."""
    params = _export_params(_iso_days_ago(1), datetime.now(timezone.utc).isoformat())
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 200
    assert "attachment" in resp.headers.get("content-disposition", "")
    assert ".json" in resp.headers.get("content-disposition", "")


# ── CSV export ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_export_csv_with_events(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """CSV export returns valid CSV with header row and data rows."""
    create = await _create_event(client, auth_headers, test_meal.id, minutes_ago=20)
    assert create.status_code == 201

    params = _export_params(
        _iso_days_ago(1), datetime.now(timezone.utc).isoformat(), fmt="csv"
    )
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")

    # Parse CSV
    reader = csv.DictReader(io.StringIO(resp.text))
    rows = list(reader)
    assert len(rows) >= 1
    assert "id" in rows[0]
    assert "timestamp" in rows[0]
    assert "meal_name" in rows[0]


@pytest.mark.asyncio
async def test_export_csv_content_disposition(
    client: AsyncClient, auth_headers: dict
):
    params = _export_params(
        _iso_days_ago(1), datetime.now(timezone.utc).isoformat(), fmt="csv"
    )
    resp = await client.get(
        "/api/v1/export/meal-events", headers=auth_headers, params=params
    )
    assert resp.status_code == 200
    assert ".csv" in resp.headers.get("content-disposition", "")
