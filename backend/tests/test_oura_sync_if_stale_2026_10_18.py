"""U12 / R5 B (majitel 18. 10. 2026, „R5 - A + B"): ``POST /api/v1/oura/sync-if-stale``.

Mobil endpoint volá při otevření / návratu do aplikace. Kontrakt (mobil
proti němu kóduje, ⛔ neměnit):
  * bez těla, přihlášení jako ``/oura/sync``;
  * Oura nepřipojená ⇒ 200 ``{"status": "not_connected"}``;
  * poslední doběhlý sync < 20 min ⇒ 200 ``{"status": "fresh", "last_sync_at": iso}``
    (⛔ žádné volání Oury);
  * jinak ``sync_oura_data(db, user_id, days_back=2, force=True)`` a stejný
    JSON jako ``/oura/sync`` (včetně ``status``);
  * chyba ⇒ 200 ``{"status": "error", "reason": …}``, ⛔ nikdy 500.

„Dnes padá" (HEAD 40c352e2): endpoint neexistuje ⇒ všechny testy spadnou
(``AttributeError`` / chybějící routa).

Bez DB (falešná session) — jde pustit i lokálně:
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \\
        tests/test_oura_sync_if_stale_2026_10_18.py
"""
from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

from datetime import datetime, timedelta, timezone  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402

from routers import oura as oura_router  # noqa: E402
from services import oura_sync_service as oss  # noqa: E402

UZIVATEL = SimpleNamespace(id=42)


class _Vysledek:
    def __init__(self, skalar):
        self._s = skalar

    def scalar(self):
        return self._s


class _DB:
    def __init__(self, ma_token: bool):
        self._ma_token = ma_token
        self.rollbacky = 0

    async def execute(self, *a, **k):
        return _Vysledek(7 if self._ma_token else None)

    async def rollback(self):
        self.rollbacky += 1


@pytest.fixture(autouse=True)
def _oura_nastavena(monkeypatch):
    """VV-S7 (28. 10. 2026): tyhle testy předpokládají server s nastavenou
    Ourou (bez ní `/sync-if-stale` s tokenem vrátí `oura_not_configured`,
    hlídá ``tests/test_vv_s7_oura_nenastavena_2026_10_28.py``)."""
    from config import settings

    monkeypatch.setattr(settings, "oura_client_id", "test-client-id")
    monkeypatch.setattr(settings, "oura_client_secret", "test-client-secret")


@pytest.fixture(autouse=True)
def _cisty_stav():
    oss._last_sync_ts.clear()
    yield
    oss._last_sync_ts.clear()


@pytest.fixture
def volani(monkeypatch):
    zaznam: list[dict] = []

    async def _sync(db, user_id, days_back=3, force=False, **kw):
        zaznam.append({"user_id": user_id, "days_back": days_back, "force": force})
        return {"status": "completed", "sleep": 1, "readiness": 1, "heartrate": 12,
                "spo2": 1, "latest_measurement_at": "2026-10-18T06:00:00+00:00"}

    monkeypatch.setattr(oura_router, "sync_oura_data", _sync)
    return zaznam


async def _zavolej(db):
    return await oura_router.oura_sync_if_stale(db=db, current_user=UZIVATEL)


async def test_sync_if_stale_bez_oury_not_connected_2026_10_18(volani):
    out = await _zavolej(_DB(ma_token=False))
    assert out == {"status": "not_connected"}
    assert volani == []


async def test_sync_if_stale_cerstva_data_neztahuje_2026_10_18(volani):
    kdy = datetime.now(timezone.utc) - timedelta(minutes=5)
    oss._last_sync_ts[UZIVATEL.id] = kdy
    out = await _zavolej(_DB(ma_token=True))
    assert out == {"status": "fresh", "last_sync_at": kdy.isoformat()}
    assert volani == [], "čerstvá data ⇒ ⛔ žádné volání Oury"


async def test_sync_if_stale_stara_data_stahne_dva_dny_force_2026_10_18(volani):
    oss._last_sync_ts[UZIVATEL.id] = datetime.now(timezone.utc) - timedelta(minutes=25)
    out = await _zavolej(_DB(ma_token=True))
    assert volani == [{"user_id": UZIVATEL.id, "days_back": 2, "force": True}]
    # Stejný JSON jako /oura/sync (včetně status).
    assert out["status"] == "completed" and out["heartrate"] == 12


async def test_sync_if_stale_bez_predchoziho_syncu_stahne_2026_10_18(volani):
    """Po restartu serveru (paměť prázdná) ⇒ stáhne."""
    out = await _zavolej(_DB(ma_token=True))
    assert len(volani) == 1 and out["status"] == "completed"


async def test_sync_if_stale_chyba_je_200_s_duvodem_2026_10_18(monkeypatch):
    async def _spadne(*a, **k):
        raise RuntimeError("oura dole")

    monkeypatch.setattr(oura_router, "sync_oura_data", _spadne)
    db = _DB(ma_token=True)
    out = await _zavolej(db)
    assert out == {"status": "error", "reason": "RuntimeError"}
    assert db.rollbacky == 1


async def test_sync_if_stale_chyba_tokenu_projde_beze_zmeny_2026_10_18(monkeypatch):
    """Výsledek `sync_oura_data` (i `error` / `token_invalid`) jde ven beze změny."""
    async def _token_invalid(*a, **k):
        return {"status": "error", "reason": "token_invalid",
                "message": "Platnost připojení k Oura vypršela"}

    monkeypatch.setattr(oura_router, "sync_oura_data", _token_invalid)
    out = await _zavolej(_DB(ma_token=True))
    assert out["status"] == "error" and out["reason"] == "token_invalid"


def test_sync_if_stale_routa_post_bez_tela_se_zamkem_jako_sync_2026_10_18():
    routy = {(r.path, tuple(sorted(r.methods))): r for r in oura_router.router.routes}
    r = routy.get(("/oura/sync-if-stale", ("POST",)))
    assert r is not None, "chybí POST /oura/sync-if-stale"
    sync = routy[("/oura/sync", ("POST",))]
    assert [d.dependency for d in r.dependencies] == [d.dependency for d in sync.dependencies]
    assert r.body_field is None, "endpoint je bez těla"
    assert oura_router.SYNC_IF_STALE_FRESH_SEC == 20 * 60
