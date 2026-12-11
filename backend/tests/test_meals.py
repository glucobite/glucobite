"""
Meal CRUD tests — create, read, update, delete, search, favorites, recent.
"""
import pytest
from httpx import AsyncClient

from models.meal import Meal
from models.meal_category import MealCategory


@pytest.mark.asyncio
async def test_create_meal(
    client: AsyncClient, auth_headers: dict, test_category: MealCategory
):
    resp = await client.post(
        "/api/v1/meals/",
        headers=auth_headers,
        json={
            "key": "nova_pizza",
            "name": "Nová Pizza",
            "category_id": test_category.id,
            "default_portion_unit": "porce",
            "default_portion_value": 1.0,
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["key"] == "nova_pizza"
    assert data["name"] == "Nová Pizza"
    assert data["category_id"] == test_category.id


@pytest.mark.asyncio
async def test_create_meal_duplicate_key(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    resp = await client.post(
        "/api/v1/meals/",
        headers=auth_headers,
        json={
            "key": test_meal.key,
            "name": "Duplicate Name",
            "default_portion_unit": "porce",
            "default_portion_value": 1.0,
        },
    )
    assert resp.status_code == 409


@pytest.mark.asyncio
async def test_create_meal_invalid_key_format(
    client: AsyncClient, auth_headers: dict
):
    """Key with uppercase or spaces must be rejected at schema level."""
    resp = await client.post(
        "/api/v1/meals/",
        headers=auth_headers,
        json={
            "key": "Invalid Key!",
            "name": "Test",
            "default_portion_unit": "porce",
            "default_portion_value": 1.0,
        },
    )
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_get_meal(client: AsyncClient, auth_headers: dict, test_meal: Meal):
    resp = await client.get(f"/api/v1/meals/{test_meal.id}", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == test_meal.id
    assert data["name"] == test_meal.name


@pytest.mark.asyncio
async def test_get_meal_not_found(client: AsyncClient, auth_headers: dict):
    resp = await client.get("/api/v1/meals/999999", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_get_meal_unauthenticated(client: AsyncClient, test_meal: Meal):
    resp = await client.get(f"/api/v1/meals/{test_meal.id}")
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_update_meal_name(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    resp = await client.put(
        f"/api/v1/meals/{test_meal.id}",
        headers=auth_headers,
        json={"name": "Updated Pizza"},
    )
    assert resp.status_code == 200
    assert resp.json()["name"] == "Updated Pizza"


@pytest.mark.asyncio
async def test_update_meal_not_found(client: AsyncClient, auth_headers: dict):
    resp = await client.put(
        "/api/v1/meals/999999",
        headers=auth_headers,
        json={"name": "Ghost"},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_meal(client: AsyncClient, auth_headers: dict, test_meal: Meal):
    resp = await client.delete(
        f"/api/v1/meals/{test_meal.id}", headers=auth_headers
    )
    assert resp.status_code == 204

    get_resp = await client.get(
        f"/api/v1/meals/{test_meal.id}", headers=auth_headers
    )
    assert get_resp.status_code == 404


@pytest.mark.asyncio
async def test_delete_meal_not_found(client: AsyncClient, auth_headers: dict):
    resp = await client.delete("/api/v1/meals/999999", headers=auth_headers)
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_search_meal_found(
    client: AsyncClient, auth_headers: dict, test_meal: Meal
):
    resp = await client.get(
        "/api/v1/meals/search?q=pizza", headers=auth_headers
    )
    assert resp.status_code == 200
    results = resp.json()
    items = results if isinstance(results, list) else results.get("items", [])
    ids = [m["id"] for m in items]
    assert test_meal.id in ids


@pytest.mark.asyncio
async def test_search_too_short(client: AsyncClient, auth_headers: dict):
    """Single character query must be rejected (min_length=2)."""
    resp = await client.get("/api/v1/meals/search?q=p", headers=auth_headers)
    assert resp.status_code == 422


@pytest.mark.asyncio
async def test_search_no_results(client: AsyncClient, auth_headers: dict):
    resp = await client.get(
        "/api/v1/meals/search?q=xyzunknownfood123", headers=auth_headers
    )
    assert resp.status_code == 200
    results = resp.json()
    items = results if isinstance(results, list) else results.get("items", [])
    assert items == []


@pytest.mark.asyncio
async def test_list_meals(client: AsyncClient, auth_headers: dict, test_meal: Meal):
    resp = await client.get("/api/v1/meals/", headers=auth_headers)
    assert resp.status_code == 200
    data = resp.json()
    assert "items" in data
    assert "total" in data
    assert data["total"] >= 1


@pytest.mark.asyncio
async def test_favorites(client: AsyncClient, auth_headers: dict):
    resp = await client.get("/api/v1/meals/favorites", headers=auth_headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)


@pytest.mark.asyncio
async def test_recent(client: AsyncClient, auth_headers: dict):
    resp = await client.get("/api/v1/meals/recent", headers=auth_headers)
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
