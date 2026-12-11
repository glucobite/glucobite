"""⭐ U7-7 (15. 10. 2026) — dohled „Potraviny: co lidé nenajdou" (backend cesta).

`GET /api/internal/admin-dashboard/v1/foods/not-found?top=20`:
* stejná brána jako ostatní cesty dohledu (service key + `is_admin`),
  ⛔ ne `STATUS_API_KEY`;
* uvnitř jen `food_lookup_service.nenalezeno_prehled` (agregát bez uživatelů);
* obálka dohledu (`schema_version` …), `Cache-Control: no-store`;
* prázdná data ⇒ `ok` s prázdnými seznamy (⛔ bez poplachu);
  chyba čtení ⇒ `unknown` + `data: None` (dohled ukáže „nenačetlo se", DK11).

Proti kódu PŘED U7-7 (15. 10. 2026, `git archive HEAD backend`): padá 5 z 5
(cesta neexistuje ⇒ 404 / chybí `get_foods_not_found`). Bez DB: falešný
`get_current_user`, měření v dočasném souboru. Průchod přes skutečný login
(401 / 403 / admin projde) hlídá `test_multiuser_isolation.py::
test_supervision_is_closed_to_a_regular_user` — s DB ⇒ ověří G5.
    cd backend && .venv\\Scripts\\python.exe -m pytest --noconftest -q \
        tests/test_u7_dohled_potraviny_2026_10_15.py
"""
from __future__ import annotations

import os
from types import SimpleNamespace

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

from config import settings  # noqa: E402
from services import food_lookup_service as fls  # noqa: E402

URL = "/api/internal/admin-dashboard/v1/foods/not-found"
KLIC = "klic-dohledu-pro-test-u7"
EAN_A = "8594001234561"


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch, tmp_path):
    monkeypatch.setattr(fls, "_nenalezeno_cesta", lambda: tmp_path / "food_not_found.json")
    fls._nenalezeno_reset()
    monkeypatch.setattr(settings, "admin_dashboard_service_key", KLIC)
    monkeypatch.setattr(settings, "status_api_key", "status-klic-u7")
    yield
    fls._nenalezeno_reset()


def _app(admin: bool):
    from fastapi import FastAPI

    from routers import admin_dashboard
    from routers.auth import get_current_user

    app = FastAPI()
    app.include_router(admin_dashboard.router)
    app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(id=1, is_admin=admin)
    return app


def _klient(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_brana_klic_admin_ne_status_api_key_2026_10_15():
    async with _klient(_app(admin=True)) as c:
        assert (await c.get(URL)).status_code == 401
        # ⛔ STATUS_API_KEY sem nepatří
        assert (await c.get(URL, headers={"X-API-Key": "status-klic-u7"})).status_code == 401
        assert (await c.get(URL, headers={"X-Dashboard-Service-Key": "spatny"})).status_code == 401
    async with _klient(_app(admin=False)) as c:
        r = await c.get(URL, headers={"X-Dashboard-Service-Key": KLIC})
        assert r.status_code == 403


async def test_admin_dostane_obalku_s_top_2026_10_15():
    fls.zaznamenej_sken(EAN_A, "nenalezeno")
    fls.zaznamenej_sken(EAN_A, "off_neodpovedel")
    fls.zaznamenej_hledani("Knedlík Houskový", 0, "odpovedel")
    async with _klient(_app(admin=True)) as c:
        r = await c.get(URL, params={"top": 20}, headers={"X-Dashboard-Service-Key": KLIC})
    assert r.status_code == 200, r.text
    assert r.headers["cache-control"] == "no-store"
    telo = r.json()
    assert telo["schema_version"] == "admin-dashboard-api-v1"
    assert telo["state"] == "ok" and telo["freshness"] == "fresh"
    data = telo["data"]
    assert data["sken"][0]["ean"] == EAN_A and data["sken"][0]["pocet"] == 2
    assert data["sken"][0]["off_neodpovedel"] == 1
    assert data["hledani"][0]["dotaz"] == "knedlík houskový"
    # ⛔ žádný identifikátor osoby (klíče položek jen z povolené sady)
    povolene = {"ean", "dotaz", "pocet", "off_neodpovedel", "pocet_off_odpovedel",
                "prvni", "posledni"}
    for p in data["sken"] + data["hledani"]:
        assert set(p) <= povolene, p
    assert "@" not in r.text


async def test_prazdna_data_jsou_ok_bez_poplachu_2026_10_15():
    async with _klient(_app(admin=True)) as c:
        r = await c.get(URL, headers={"X-Dashboard-Service-Key": KLIC})
    telo = r.json()
    assert telo["state"] == "ok"
    assert telo["data"]["sken"] == [] and telo["data"]["hledani"] == []


async def test_chyba_cteni_je_unknown_ne_prazdno_2026_10_15(monkeypatch):
    def _spadne(top=50):
        raise RuntimeError("disk")

    monkeypatch.setattr(fls, "nenalezeno_prehled", _spadne)
    async with _klient(_app(admin=True)) as c:
        r = await c.get(URL, headers={"X-Dashboard-Service-Key": KLIC})
    assert r.status_code == 200
    telo = r.json()
    assert telo["state"] == "unknown" and telo["data"] is None


async def test_top_ma_meze_2026_10_15():
    async with _klient(_app(admin=True)) as c:
        h = {"X-Dashboard-Service-Key": KLIC}
        assert (await c.get(URL, params={"top": 0}, headers=h)).status_code == 422
        assert (await c.get(URL, params={"top": 101}, headers=h)).status_code == 422
