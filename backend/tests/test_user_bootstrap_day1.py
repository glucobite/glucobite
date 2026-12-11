"""„Den 1": nový účet musí dostat kategorie jídel, ale ŽÁDNÁ jídla.

Kontext: do 2026-08 vznikl při registraci jen User + UserProfile. Mobil umí na
`/meal-categories` jen GET, takže uživatel bez kategorií je nemá jak vytvořit —
filtry kategorií zůstaly navždy prázdné. Kategorie jsou jen štítek (bez
sacharidů), takže je bezpečné je předvyplnit.

⛔ Jídla se neseedují — `carbs_grams` vstupuje do výpočtu bolusu a vymyšlené
číslo je u DM1 nebezpečné.
"""
import pytest
from sqlalchemy import select

from config import settings
from models.meal import Meal
from models.meal_category import MealCategory
from models.user import User
from services.user_bootstrap_service import (
    DEFAULT_MEAL_CATEGORIES,
    ensure_default_meal_categories,
)

_PW = "SilneHeslo123!"


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    from middleware import rate_limit

    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


async def _register(client, email: str) -> None:
    r = await client.post(
        "/api/v1/auth/register", json={"email": email, "password": _PW}
    )
    assert r.status_code == 202, r.text


async def _user_by_email(db, email: str) -> User:
    return (
        await db.execute(select(User).where(User.email == email))
    ).scalar_one()


@pytest.mark.asyncio
async def test_new_user_gets_default_meal_categories(client, db, monkeypatch):
    """Registrace → uživatel má kompletní sadu defaultních kategorií."""
    monkeypatch.setattr(settings, "enable_registration", True)
    email = "day1_cats@glucobite.local"
    await _register(client, email)

    user = await _user_by_email(db, email)
    cats = (
        await db.execute(
            select(MealCategory).where(MealCategory.user_id == user.id)
        )
    ).scalars().all()

    assert len(cats) == len(DEFAULT_MEAL_CATEGORIES)
    names = {c.name for c in cats}
    assert "Snídaně" in names
    assert "Oběd" in names
    assert "Večeře" in names
    assert all(c.is_active for c in cats)


@pytest.mark.asyncio
async def test_new_user_gets_no_seeded_meals(client, db, monkeypatch):
    """⛔ Katalog jídel zůstává prázdný — sacharidy se nesmí vymýšlet."""
    monkeypatch.setattr(settings, "enable_registration", True)
    email = "day1_nomeals@glucobite.local"
    await _register(client, email)

    user = await _user_by_email(db, email)
    meals = (
        await db.execute(select(Meal).where(Meal.user_id == user.id))
    ).scalars().all()
    assert meals == []


@pytest.mark.asyncio
async def test_categories_are_tenant_isolated(client, db, monkeypatch):
    """Dva noví uživatelé = dvě oddělené sady, žádné sdílení."""
    monkeypatch.setattr(settings, "enable_registration", True)
    await _register(client, "day1_a@glucobite.local")
    await _register(client, "day1_b@glucobite.local")

    a = await _user_by_email(db, "day1_a@glucobite.local")
    b = await _user_by_email(db, "day1_b@glucobite.local")
    assert a.id != b.id

    ids_a = {
        c.id
        for c in (
            await db.execute(
                select(MealCategory).where(MealCategory.user_id == a.id)
            )
        ).scalars().all()
    }
    ids_b = {
        c.id
        for c in (
            await db.execute(
                select(MealCategory).where(MealCategory.user_id == b.id)
            )
        ).scalars().all()
    }
    assert ids_a and ids_b
    assert ids_a.isdisjoint(ids_b)


@pytest.mark.asyncio
async def test_get_meal_categories_backfills_old_account(
    client, db, auth_headers, test_user
):
    """Účet z doby PŘED opravou: první GET /meal-categories mu je doplní."""
    from sqlalchemy import delete

    await db.execute(
        delete(MealCategory).where(MealCategory.user_id == test_user.id)
    )
    await db.commit()

    r = await client.get("/api/v1/meal-categories/", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert len(r.json()) == len(DEFAULT_MEAL_CATEGORIES)


@pytest.mark.asyncio
async def test_backfill_is_idempotent(db, test_user):
    """Druhé volání už nic nepřidá (ani po soft-delete všech kategorií)."""
    first = await ensure_default_meal_categories(db, test_user.id)
    second = await ensure_default_meal_categories(db, test_user.id)
    assert second == 0
    assert first >= 0


@pytest.mark.asyncio
async def test_backfill_respects_user_deleting_all_categories(
    db, client, auth_headers, test_user
):
    """Kdo si všechny kategorie sám smaže (soft delete), nedostane je zpět."""
    from sqlalchemy import delete, update

    await db.execute(
        delete(MealCategory).where(MealCategory.user_id == test_user.id)
    )
    await db.commit()
    await ensure_default_meal_categories(db, test_user.id)

    await db.execute(
        update(MealCategory)
        .where(MealCategory.user_id == test_user.id)
        .values(is_active=False)
    )
    await db.commit()

    r = await client.get("/api/v1/meal-categories/", headers=auth_headers)
    assert r.status_code == 200
    assert r.json() == []  # respektujeme uživatelovo rozhodnutí
