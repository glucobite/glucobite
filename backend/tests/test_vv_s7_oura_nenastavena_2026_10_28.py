"""VV-S7 (28. 10. 2026) — Oura nenastavená na serveru ⇒ srozumitelná chyba (DK11).

⭐ Dnes spadne (``/oura/login`` s prázdným ``OURA_CLIENT_ID`` pošle uživatele na
Ouru s prázdným ``client_id``; ``oura_auth_service.je_nakonfigurovana`` ani
``oura_not_configured`` neexistují) → po opravě projde.
⛔ Odpojení (cesta ven) a ``/status`` se nezamykají. Konzistence s modulem
``oura`` ve ``/version-info``. Bez DB (endpointy se volají přímo).
"""
from __future__ import annotations

from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from config import settings
from routers import oura
from routers import version_info
from services import oura_auth_service

UZIVATEL = SimpleNamespace(id=1)


def _nastav(monkeypatch, client_id: str, secret: str) -> None:
    monkeypatch.setattr(settings, "oura_client_id", client_id)
    monkeypatch.setattr(settings, "oura_client_secret", secret)


class _DB:
    """Session bez Oura tokenu."""

    async def execute(self, *a, **kw):
        return SimpleNamespace(scalar=lambda: None)

    async def rollback(self):
        return None


class _DBsTokenem(_DB):
    async def execute(self, *a, **kw):
        return SimpleNamespace(scalar=lambda: 123)


@pytest.mark.parametrize("cid, sec, cekam", [
    ("", "", False), ("id", "", False), ("", "tajne", False), ("id", "tajne", True),
])
def test_konfigurace_sedi_s_version_info_2026_10_28(monkeypatch, cid, sec, cekam):
    _nastav(monkeypatch, cid, sec)
    assert oura_auth_service.je_nakonfigurovana() is cekam
    assert version_info.server_modules()["oura"] is cekam


def test_zamek_konfigurace_vraci_503_s_duvodem_2026_10_28(monkeypatch):
    _nastav(monkeypatch, "", "")
    with pytest.raises(HTTPException) as e:
        oura._vyzaduj_konfiguraci()
    assert e.value.status_code == 503
    assert e.value.detail["reason_code"] == "oura_not_configured"
    assert "OURA_CLIENT_ID" in e.value.detail["message"]
    _nastav(monkeypatch, "id", "tajne")
    assert oura._vyzaduj_konfiguraci() is None


def test_login_routy_maji_zamek_konfigurace_2026_10_28():
    routy = {r.path: r for r in oura.router.routes}
    for cesta in ("/oura/login", "/oura/login-url"):
        deps = [d.dependency for d in routy[cesta].dependencies]
        assert oura._vyzaduj_konfiguraci in deps, cesta
    for cesta in ("/oura/disconnect", "/oura/status", "/oura/callback"):
        deps = [d.dependency for d in routy[cesta].dependencies]
        assert oura._vyzaduj_konfiguraci not in deps, f"{cesta} se nezamyká"


async def test_sync_a_full_bez_konfigurace_503_2026_10_28(monkeypatch):
    _nastav(monkeypatch, "", "")

    async def _nesmi(*a, **k):
        raise AssertionError("bez konfigurace se Oura nevolá")

    monkeypatch.setattr(oura, "sync_oura_data", _nesmi)
    for volani in (oura.oura_sync(db=_DB(), current_user=UZIVATEL),
                   oura.oura_sync_full(days=90, db=_DB(), current_user=UZIVATEL)):
        with pytest.raises(HTTPException) as e:
            await volani
        assert e.value.status_code == 503
        assert e.value.detail["reason_code"] == "oura_not_configured"


async def test_callback_bez_konfigurace_vysvetli_a_nespotrebuje_state_2026_10_28(monkeypatch):
    _nastav(monkeypatch, "", "")
    spotrebovano = []

    async def _pop(db, state):
        spotrebovano.append(state)
        return 1

    monkeypatch.setattr(oura, "_pop_state_user_id", _pop)
    r = await oura.oura_callback(code="x", state="s", db=_DB())
    assert r.status_code == 503
    assert "OURA_CLIENT_ID" in r.body.decode("utf-8")
    assert spotrebovano == []


async def test_status_rika_configured_2026_10_28(monkeypatch):
    _nastav(monkeypatch, "", "")
    out = await oura.oura_status(db=_DB(), current_user=UZIVATEL)
    assert out == {"connected": False, "configured": False,
                   "reason_code": "oura_not_configured"}
    _nastav(monkeypatch, "id", "tajne")
    out = await oura.oura_status(db=_DB(), current_user=UZIVATEL)
    assert out == {"connected": False, "configured": True}


async def test_disconnect_funguje_i_bez_konfigurace_2026_10_28(monkeypatch):
    _nastav(monkeypatch, "", "")
    volano = []

    async def _disc(db, uid):
        volano.append(uid)

    monkeypatch.setattr(oura_auth_service, "disconnect", _disc)
    await oura.oura_disconnect(db=_DB(), current_user=UZIVATEL)
    assert volano == [1]


async def test_sync_if_stale_bez_konfigurace_200_s_duvodem_2026_10_28(monkeypatch):
    _nastav(monkeypatch, "", "")

    async def _nesmi(*a, **k):
        raise AssertionError("bez konfigurace se Oura nevolá")

    monkeypatch.setattr(oura, "sync_oura_data", _nesmi)
    out = await oura.oura_sync_if_stale(db=_DBsTokenem(), current_user=UZIVATEL)
    assert out == {"status": "error", "reason": "oura_not_configured"}
    # Bez tokenu beze změny (žádný šum pro self-host bez Oury).
    out = await oura.oura_sync_if_stale(db=_DB(), current_user=UZIVATEL)
    assert out == {"status": "not_connected"}
