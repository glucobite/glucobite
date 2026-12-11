"""Tests for insulin doses endpoints — M11."""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient


def _dose(amount: float = 4.0, **kwargs):
    return {
        "amount": amount,
        "insulin_type": kwargs.get("insulin_type", "rapid"),
        "insulin_name": kwargs.get("insulin_name", "NovoRapid"),
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "source": kwargs.get("source", "mock"),
        "idempotency_key": kwargs.get("idempotency_key", str(uuid.uuid4())),
        "pen_serial": kwargs.get("pen_serial"),
        "note": kwargs.get("note"),
    }


# ── POST /insulin/doses/ ────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_insulin_doses_batch(client: AsyncClient, auth_headers: dict):
    resp = await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": [_dose(3.0), _dose(5.5)]},
        headers=auth_headers,
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["accepted_count"] == 2
    assert data["duplicate_count"] == 0


@pytest.mark.asyncio
async def test_insulin_idempotency(client: AsyncClient, auth_headers: dict):
    key = str(uuid.uuid4())
    dose = _dose(idempotency_key=key)

    resp1 = await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": [dose]},
        headers=auth_headers,
    )
    assert resp1.json()["accepted_count"] == 1

    resp2 = await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": [dose]},
        headers=auth_headers,
    )
    assert resp2.json()["accepted_count"] == 0
    assert resp2.json()["duplicate_count"] == 1


@pytest.mark.asyncio
async def test_insulin_validation_out_of_range(client: AsyncClient, auth_headers: dict):
    """⭐ PA-P1 — vědomá změna podle rozhodnutí **O48** (V2a-7, odmítat po
    položkách, ne 422 na celý request). Mez 0,1–300 U platí dál: dávka se
    ⛔ NEULOŽÍ, jen se odmítne sama (``out_of_range``, trvale)."""
    resp = await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": [_dose(amount=500.0)]},
        headers=auth_headers,
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 0
    assert [(r["index"], r["code"], r["permanent"]) for r in data["rejected_items"]] == [
        (0, "out_of_range", True)
    ]
    listed = await client.get("/api/v1/insulin/doses/", headers=auth_headers)
    assert listed.json()["items"] == [], "dávka mimo rozsah se nesmí uložit"


@pytest.mark.asyncio
async def test_insulin_empty_batch(client: AsyncClient, auth_headers: dict):
    resp = await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": []},
        headers=auth_headers,
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_insulin_accepts_one_minute_clock_skew(
    client: AsyncClient, auth_headers: dict
):
    dose = _dose()
    dose["timestamp"] = (datetime.now(timezone.utc) + timedelta(minutes=1)).isoformat()
    resp = await client.post(
        "/api/v1/insulin/doses/", json={"doses": [dose]}, headers=auth_headers
    )
    assert resp.status_code == 201
    assert resp.json()["accepted_count"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("future_delta", [timedelta(hours=1), timedelta(days=1)])
async def test_insulin_rejects_unsafe_future_timestamp(
    client: AsyncClient, auth_headers: dict, future_delta: timedelta
):
    """GB-002: dávka z budoucnosti se ⛔ NEULOŽÍ (vypadla by z IOB).

    ⭐ PA-P1 — vědomá změna podle rozhodnutí **O48**: odmítá se PO POLOŽKÁCH
    (``code=future_timestamp``) místo 422 na celý request; pojistka GB-002
    (nic z budoucnosti v DB) drží beze změny.
    """
    dose = _dose()
    dose["timestamp"] = (datetime.now(timezone.utc) + future_delta).isoformat()
    resp = await client.post(
        "/api/v1/insulin/doses/", json={"doses": [dose]}, headers=auth_headers
    )
    assert resp.status_code == 201, resp.text
    data = resp.json()
    assert data["accepted_count"] == 0
    assert [(r["index"], r["code"]) for r in data["rejected_items"]] == [
        (0, "future_timestamp")
    ]
    listed = await client.get("/api/v1/insulin/doses/", headers=auth_headers)
    assert listed.json()["items"] == [], "GB-002: dávka z budoucnosti se nesmí uložit"


@pytest.mark.asyncio
async def test_insulin_requires_auth(client: AsyncClient):
    resp = await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": [_dose()]},
    )
    assert resp.status_code in (401, 403)


# ── GET /insulin/doses/ ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_insulin_doses(client: AsyncClient, auth_headers: dict):
    await client.post(
        "/api/v1/insulin/doses/",
        json={"doses": [_dose(2.0)]},
        headers=auth_headers,
    )
    resp = await client.get(
        "/api/v1/insulin/doses/",
        headers=auth_headers,
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "server_time" in data


@pytest.mark.asyncio
async def test_list_insulin_doses_since(client: AsyncClient, auth_headers: dict):
    resp = await client.get(
        "/api/v1/insulin/doses/",
        params={"since": "2099-01-01T00:00:00Z"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    assert len(resp.json()["items"]) == 0
