"""
Meal category endpoint tests — CRUD: list, create, update, delete.
"""
import pytest
from httpx import AsyncClient

from models.meal_category import MealCategory
from models.user import User


# ── list ──────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_list_categories_provisions_defaults(
    client: AsyncClient, auth_headers: dict
):
    """„Den 1" (2026-08-31): účet bez jediné kategorie je dostane doplněné.

    Dřív tu byla asercí `== []`. Jenže mobil na `/meal-categories` umí jen GET,
    takže prázdný seznam znamenal navždy mrtvé filtry kategorií. Doplnění je
    idempotentní a respektuje uživatele, který si všechny kategorie smaže
    (viz tests/test_user_bootstrap_day1.py).
    """
    resp = await client.get("/api/v1/meal-categories/", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 6
    assert "Snídaně" in [c["name"] for c in data]


@pytest.mark.asyncio
async def test_list_categories_with_data(
    client: AsyncClient, auth_headers: dict, test_category: MealCategory
):
    resp = await client.get("/api/v1/meal-categories/", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) >= 1
    ids = [c["id"] for c in data]
    assert test_category.id in ids


@pytest.mark.asyncio
async def test_list_categories_unauthenticated(client: AsyncClient):
    resp = await client.get("/api/v1/meal-categories/")
    assert resp.status_code == 401


# ── create ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_create_category(client: AsyncClient, auth_headers: dict):
    resp = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": "Nová Kategorie", "color": "#10b981", "icon": "🥗", "sort_order": 5},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["name"] == "Nová Kategorie"
    assert data["color"] == "#10b981"
    assert data["icon"] == "🥗"
    assert "id" in data


@pytest.mark.asyncio
async def test_create_category_minimal(client: AsyncClient, auth_headers: dict):
    """Only name is required; color/icon/sort_order are optional."""
    resp = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": "Minimální"},
    )
    assert resp.status_code == 201
    assert resp.json()["name"] == "Minimální"


@pytest.mark.asyncio
async def test_create_category_duplicate_name(
    client: AsyncClient, auth_headers: dict, test_category: MealCategory
):
    """Same name (case-insensitive, diacritics-normalised) must return 409."""
    resp = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": test_category.name},
    )
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_category_xss_name_sanitized(
    client: AsyncClient, auth_headers: dict
):
    """XSS tags in the name must be stripped by bleach."""
    resp = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": "<b>Snídaně</b>"},
    )
    assert resp.status_code == 201
    assert "<b>" not in resp.json()["name"]
    assert "Snídaně" in resp.json()["name"]


@pytest.mark.asyncio
async def test_create_category_unauthenticated(client: AsyncClient):
    resp = await client.post(
        "/api/v1/meal-categories/",
        json={"name": "Ghost"},
    )
    assert resp.status_code == 401


# ── update ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_update_category_name(
    client: AsyncClient, auth_headers: dict, test_category: MealCategory
):
    resp = await client.put(
        f"/api/v1/meal-categories/{test_category.id}",
        headers=auth_headers,
        json={"name": "Přejmenovaná"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Přejmenovaná"


@pytest.mark.asyncio
async def test_update_category_color(
    client: AsyncClient, auth_headers: dict, test_category: MealCategory
):
    resp = await client.put(
        f"/api/v1/meal-categories/{test_category.id}",
        headers=auth_headers,
        json={"color": "#6d28d9"},
    )
    assert resp.status_code == 200
    assert resp.json()["color"] == "#6d28d9"


@pytest.mark.asyncio
async def test_update_category_not_found(client: AsyncClient, auth_headers: dict):
    resp = await client.put(
        "/api/v1/meal-categories/999999",
        headers=auth_headers,
        json={"name": "Ghost"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_update_category_duplicate_name(
    client: AsyncClient, auth_headers: dict, test_user: User
):
    """Renaming category to another category's name must return 409."""
    # Create two categories, then try to rename cat2 to cat1's name
    r1 = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": "Snídaně Test"},
    )
    r2 = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": "Oběd Test"},
    )
    assert r1.status_code == 201
    assert r2.status_code == 201

    resp = await client.put(
        f"/api/v1/meal-categories/{r2.json()['id']}",
        headers=auth_headers,
        json={"name": "Snídaně Test"},  # same as cat1
    )
    assert resp.status_code == 409


# ── delete ────────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_delete_category(
    client: AsyncClient, auth_headers: dict
):
    """Soft delete — category disappears from list after deletion."""
    create = await client.post(
        "/api/v1/meal-categories/",
        headers=auth_headers,
        json={"name": "Dočasná Kategorie"},
    )
    assert create.status_code == 201
    cat_id = create.json()["id"]

    delete = await client.delete(
        f"/api/v1/meal-categories/{cat_id}", headers=auth_headers
    )
    assert delete.status_code == 204

    # Must no longer appear in list
    list_resp = await client.get("/api/v1/meal-categories/", headers=auth_headers)
    ids = [c["id"] for c in list_resp.json()]
    assert cat_id not in ids


@pytest.mark.asyncio
async def test_delete_category_not_found(client: AsyncClient, auth_headers: dict):
    resp = await client.delete("/api/v1/meal-categories/999999", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_category_unauthenticated(
    client: AsyncClient, test_category: MealCategory
):
    resp = await client.delete(f"/api/v1/meal-categories/{test_category.id}")
    assert resp.status_code == 401
