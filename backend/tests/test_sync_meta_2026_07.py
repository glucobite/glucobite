"""AUDIT-FIX 2026-07 (kap. 4.1):
  (a) server_time v /meal-events/since je UTC-aware (drive naivni lokalni
      cas serveru → riziko driftu sync kurzoru pri DST),
  (b) /api/health (neautentizovany readiness) nevraci `environment` ani
      text DB/integracni vyjimky — jen statusy (info-disclosure).

VYZADUJE testovaci PostgreSQL (client/auth_headers fixtures z conftest.py).
"""
from datetime import datetime, timedelta

import pytest


@pytest.fixture(autouse=True)
def _always_fresh_pool(fresh_engine_pool):
    """🪤 ``/api/health/live`` si sahá přímo na aplikační ``database.engine``
    (``main.liveness`` → ``engine.connect()``), ⛔ ne na testovací session.

    Ten engine má **pool**, ale pytest-asyncio dává každému testu vlastní event
    loop ⇒ v celé sadě si liveness vypůjčil spojení narozené ve smyčce nějakého
    dřívějšího testu a vrátil **503**
    (``asyncio.locks.Lock … is bound to a different event loop``).
    ⚠️ Samotný soubor přitom procházel — klasická „flaky", která je ve
    skutečnosti deterministická podle pořadí.

    ⭐ Vysvětlení i léčba jsou u fixture ``fresh_engine_pool``
    v ``tests/conftest.py``.
    ⚠️ ⛔ Na aplikaci to nic nevypovídá: v provozu je jedna smyčka na celý
    proces. Kdyby ale ``/api/health/live`` vrátilo 503 v provozu, ⭐ spustí to
    **automatický rollback deploye** — proto ten test existuje.
    """


# ═════════════════════════════════════════════════════════════════════════════
# 2.2 — server_time UTC-aware
# ═════════════════════════════════════════════════════════════════════════════

async def test_meal_events_since_server_time_is_utc_aware(client, auth_headers):
    resp = await client.get(
        "/api/v1/meal-events/since",
        params={"timestamp": "2020-01-01T00:00:00+00:00"},
        headers=auth_headers,
    )
    assert resp.status_code == 200
    st = resp.json()["server_time"]
    parsed = datetime.fromisoformat(st)
    assert parsed.tzinfo is not None, f"server_time bez offsetu: {st}"
    assert parsed.utcoffset() == timedelta(0), f"server_time neni UTC: {st}"


# ═════════════════════════════════════════════════════════════════════════════
# 2.3 — /api/health bez info-disclosure
# ═════════════════════════════════════════════════════════════════════════════

async def test_api_health_does_not_leak_environment(client):
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "environment" not in body


async def test_api_health_checks_contain_only_status(client):
    """Kazdy check smi obsahovat JEN klic `status` (zadny `detail`,
    `http_status` ani text vyjimky)."""
    resp = await client.get("/api/health")
    assert resp.status_code == 200
    body = resp.json()
    assert "checks" in body
    for name, chk in body["checks"].items():
        assert set(chk.keys()) == {"status"}, (
            f"check '{name}' vraci vic nez status: {chk}"
        )


async def test_api_health_liveness_still_works(client):
    """Deploy rollback proba /api/health/live zustava funkcni."""
    resp = await client.get("/api/health/live")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
