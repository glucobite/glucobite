"""
Meal event tests — creation, idempotency, timestamp validation, soft delete, duplicate.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from models.meal import Meal


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _past_iso(minutes: int = 15) -> str:
    return (datetime.now(timezone.utc) - timedelta(minutes=minutes)).isoformat()


def _future_iso(minutes: int = 10) -> str:
    return (datetime.now(timezone.utc) + timedelta(minutes=minutes)).isoformat()


def _old_iso(days: int = 8) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()


def _payload(meal_id: int, **overrides) -> dict:
    base = {
        "meal_id": meal_id,
        "portion_value": 1.0,
        "portion_unit": "porce",
        "timestamp": _past_iso(10),
        "idempotency_key": str(uuid.uuid4()),
    }
    base.update(overrides)
    return base


# ── create ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_event(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    resp = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id),
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["meal_id"] == test_meal.id
    assert data["portion_value"] == 1.0
    assert "id" in data
    assert "idempotency_key" in data


@pytest.mark.asyncio
async def test_create_event_with_name_override(
    client: AsyncClient, auth_headers: dict
):
    """meal_name_override is valid substitute for meal_id."""
    resp = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json={
            "meal_name_override": "Improvizované jídlo",
            "portion_value": 1.0,
            "portion_unit": "porce",
            "timestamp": _past_iso(5),
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert resp.status_code == 201


# ── idempotency ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_idempotency_same_key_returns_existing(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """
    Posting the same idempotency_key twice MUST return the same event.
    The second request must not create a duplicate row.
    """
    key = str(uuid.uuid4())
    payload = _payload(test_meal.id, idempotency_key=key)

    resp1 = await client.post(
        "/api/v1/meal-events/", headers=auth_headers, json=payload
    )
    assert resp1.status_code == 201
    event_id = resp1.json()["id"]

    resp2 = await client.post(
        "/api/v1/meal-events/", headers=auth_headers, json=payload
    )
    assert resp2.status_code in (200, 201)
    assert resp2.json()["id"] == event_id, (
        "Second request with same idempotency_key must return the original event, not a new one"
    )


# ── timestamp validation ──────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_event_future_more_than_5min(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """Timestamp > now+5min must be rejected with 422."""
    resp = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id, timestamp=_future_iso(10)),
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_event_backdating_is_allowed_but_absurd_past_is_not(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """Zpětné datování MUSÍ projít; sanity limit je ~10 let (_MAX_PAST_DAYS).

    ⚠️ 2026-08-28: tenhle test dřív tvrdil „starší než 7 dní → 422". Limit se
    ale v 7/2026 změnil ze 7 na 3660 dní (7denní strop TRVALE blokoval sync
    starších meal_events uvízlých ve frontě) a test se neupravil — byl tedy
    natrvalo červený a maskoval by skutečnou regresi. Teď testuje PLATNÝ
    kontrakt: backdatování ano, nesmysl ne.
    """
    from schemas.meal_event import _MAX_PAST_DAYS

    ok = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id, timestamp=_old_iso(8)),
    )
    assert ok.status_code == 201, ok.text

    absurd = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id, timestamp=_old_iso(_MAX_PAST_DAYS + 10)),
    )
    assert absurd.status_code == 422


@pytest.mark.asyncio
async def test_create_event_boundary_5min_future_ok(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    """Timestamp exactly at now+4min should be accepted (within 5min window)."""
    from datetime import timedelta
    ts = (datetime.now(timezone.utc) + timedelta(minutes=4)).isoformat()
    resp = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id, timestamp=ts),
    )
    assert resp.status_code == 201


# ── validation ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_event_invalid_meal_id(
    client: AsyncClient, auth_headers: dict
):
    """Non-existent meal_id must return 404."""
    resp = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(999999),
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_create_event_neither_meal_nor_override(
    client: AsyncClient, auth_headers: dict
):
    """Neither meal_id nor meal_name_override provided — must be rejected."""
    resp = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json={
            "portion_value": 1.0,
            "portion_unit": "porce",
            "timestamp": _past_iso(5),
            "idempotency_key": str(uuid.uuid4()),
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_create_event_unauthenticated(
    client: AsyncClient, test_meal: Meal
):
    resp = await client.post(
        "/api/v1/meal-events/",
        json=_payload(test_meal.id),
    )
    assert resp.status_code == 401


# ── list ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_events_paginated(client: AsyncClient, auth_headers: dict):
    resp = await client.get("/api/v1/meal-events/", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data
    assert "pages" in data


# ── soft delete ───────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_soft_delete_event(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    create = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id),
    )
    assert create.status_code == 201
    event_id = create.json()["id"]

    delete = await client.delete(
        f"/api/v1/meal-events/{event_id}", headers=auth_headers
    )
    assert delete.status_code == 204

    get = await client.get(
        f"/api/v1/meal-events/{event_id}", headers=auth_headers
    )
    assert get.status_code == 404


@pytest.mark.asyncio
async def test_delete_event_not_found(client: AsyncClient, auth_headers: dict):
    resp = await client.delete("/api/v1/meal-events/999999", headers=auth_headers)
    assert resp.status_code == 404


# ── duplicate ─────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_duplicate_event(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    create = await client.post(
        "/api/v1/meal-events/",
        headers=auth_headers,
        json=_payload(test_meal.id),
    )
    assert create.status_code == 201
    original = create.json()

    dup = await client.post(
        f"/api/v1/meal-events/{original['id']}/duplicate",
        headers=auth_headers,
    )
    assert dup.status_code == 201
    dup_data = dup.json()

    # Duplicate must be a NEW event with a different id and key
    assert dup_data["id"] != original["id"]
    assert dup_data["idempotency_key"] != original["idempotency_key"]
    # But same meal
    assert dup_data["meal_id"] == original["meal_id"]
