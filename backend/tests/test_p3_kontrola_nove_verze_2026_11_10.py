"""📣 P3 RUN9b (10. 11. 2026) — kontrola nové verze serveru na veřejném GitHubu.

🗣️ Majitel 10. 11. 2026: *„pokud to bude nakukovat na github to mi dava smysl
-> github je verejne repo -> to klidne at kouka to je super napad! to chceme"*.

CO SE HLÍDÁ (⛔ skutečná síť — paměťový transport ``httpx.MockTransport``)
  A. jen jeden GET na pevnou adresu API, obecný User-Agent bez verze, žádné jiné
     hlavičky s daty instalace;
  B. 404 / 403 limit / síť / nečitelné ⇒ tichý stav ``unavailable``, nevyhazuje;
  C. nejvýš 1× za 24 h (i po neúspěchu); vypnuto ⇒ ani jeden požadavek;
  D. repo jen ``vlastnik/repo`` (⛔ vlastní host / cesta);
  E. porovnání: semver × semver, vlak × vlak; různé schéma ⇒ ``None``;
  F. ⛔ ve veřejném ``/version-info`` nic o nové verzi; ``/app/server-update``
     jen za přihlášením; ``/system`` dohledu má ``backend.update_check``;
  G. testovací prostředí samo nikdy nesahá na síť.

    cd backend && python -m pytest tests/test_p3_kontrola_nove_verze_2026_11_10.py -q
"""
from __future__ import annotations

import asyncio
import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

from build_info import BACKEND_VERSION  # noqa: E402
from config import settings  # noqa: E402
from services import update_check_service as ucs  # noqa: E402

_PuvodniKlient = httpx.AsyncClient


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch):
    ucs._reset_for_tests()
    monkeypatch.setattr(settings, "update_check_enabled", True)
    monkeypatch.setattr(settings, "update_check_repo", "glucobite/glucobite")
    yield
    ucs._reset_for_tests()


def _podvrhni(monkeypatch, obsluha):
    """Každý ``httpx.AsyncClient`` v kontrole dostane paměťový transport."""
    prijato: list[httpx.Request] = []

    def _zaznamenej(request: httpx.Request) -> httpx.Response:
        prijato.append(request)
        return obsluha(request)

    class _Klient(_PuvodniKlient):
        def __init__(self, *a, **kw):
            kw["transport"] = httpx.MockTransport(_zaznamenej)
            super().__init__(*a, **kw)

    monkeypatch.setattr(httpx, "AsyncClient", _Klient)
    return prijato


def _vydani(tag="sestava-9.9.9", **navic):
    # 🚆 7. 12. 2026 (Sestava 1.0.0): RELEASE_TAG = "sestava-1.0.0" ⇒ novější vydání = vyšší sestava
    # (dřív s prázdným RELEASE_TAG se porovnávalo `v1.99.0` × BACKEND_VERSION).
    data = {
        "tag_name": tag,
        "html_url": f"https://github.com/glucobite/glucobite/releases/tag/{tag}",
        "draft": False,
        "prerelease": False,
    }
    data.update(navic)
    return lambda request: httpx.Response(200, json=data)


# ── A ────────────────────────────────────────────────────────────────────
async def test_a_jeden_get_na_pevnou_adresu_s_obecnym_ua(monkeypatch):
    prijato = _podvrhni(monkeypatch, _vydani())
    await ucs.refresh_now()
    assert len(prijato) == 1
    r = prijato[0]
    assert r.method == "GET"
    assert str(r.url) == "https://api.github.com/repos/glucobite/glucobite/releases/latest"
    ua = r.headers["user-agent"]
    assert ua == "GlucoBite-update-check"
    assert BACKEND_VERSION not in ua and not any(c.isdigit() for c in ua)
    assert "authorization" not in r.headers
    assert r.content == b""
    s = ucs.get_state(trigger=False)
    assert s["status"] == "ok"
    assert s["latest_release"] == "sestava-9.9.9"
    assert s["newer_available"] is True
    assert s["release_url"].startswith("https://github.com/glucobite/glucobite/")


async def test_a_cizi_odkaz_vydani_se_neprevezme(monkeypatch):
    _podvrhni(monkeypatch, _vydani(html_url="https://zle.example/x"))
    await ucs.refresh_now()
    s = ucs.get_state(trigger=False)
    assert s["status"] == "ok" and s["release_url"] is None


# ── B ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("odpoved", [
    lambda r: httpx.Response(404, json={"message": "Not Found"}),
    lambda r: httpx.Response(403, json={"message": "API rate limit exceeded"}),
    lambda r: httpx.Response(200, text="<html>"),
    lambda r: httpx.Response(200, json={"tag_name": "nightly"}),
    lambda r: httpx.Response(200, json={"tag_name": "v9.9.9", "prerelease": True}),
])
async def test_b_neuspech_je_ticho(monkeypatch, odpoved):
    _podvrhni(monkeypatch, odpoved)
    await ucs.refresh_now()
    s = ucs.get_state(trigger=False)
    assert s["status"] == "unavailable"
    assert s["latest_release"] is None and s["newer_available"] is None


async def test_b_sitova_chyba_je_ticho(monkeypatch):
    def _spadni(request):
        raise httpx.ConnectError("offline", request=request)

    _podvrhni(monkeypatch, _spadni)
    await ucs.refresh_now()
    assert ucs.get_state(trigger=False)["status"] == "unavailable"


# ── C ────────────────────────────────────────────────────────────────────
async def test_c_nejvys_jednou_za_den(monkeypatch):
    prijato = _podvrhni(monkeypatch, lambda r: httpx.Response(404))
    for _ in range(3):
        ucs.maybe_refresh(i_v_testech=True)
        if ucs._task is not None:
            await ucs._task
    assert len(prijato) == 1
    # po 24 h znovu
    monkeypatch.setattr(ucs, "_last_attempt", ucs._last_attempt - ucs.INTERVAL - 1)
    ucs.maybe_refresh(i_v_testech=True)
    await ucs._task
    assert len(prijato) == 2


async def test_c_vypnuto_nic_neposle(monkeypatch):
    prijato = _podvrhni(monkeypatch, _vydani())
    monkeypatch.setattr(settings, "update_check_enabled", False)
    ucs.maybe_refresh(i_v_testech=True)
    await asyncio.sleep(0)
    assert prijato == []
    s = ucs.get_state()
    assert s["enabled"] is False and s["status"] == "disabled"


# ── D ────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("repo", [
    "zle.example/x/../y", "https://zle.example/a", "a/b/c", "", "a b/c", "../etc",
])
async def test_d_repo_jen_vlastnik_lomeno_repo(monkeypatch, repo):
    prijato = _podvrhni(monkeypatch, _vydani())
    monkeypatch.setattr(settings, "update_check_repo", repo)
    await ucs.refresh_now()
    assert prijato == []
    assert ucs.get_state(trigger=False)["status"] == "invalid_repo"


# ── E ────────────────────────────────────────────────────────────────────
def test_e_porovnani():
    assert ucs.newer_available("v1.55.1", "1.55.0") is True
    assert ucs.newer_available("v1.55.0", "1.55.0") is False
    assert ucs.newer_available("v1.9.0", "1.55.0") is False
    assert ucs.newer_available("v2027.02.1", "v2027.01.3") is True
    # vlak × semver backendu ⇒ nelze porovnat (⛔ falešné „vyšla nová")
    assert ucs.newer_available("v2027.01.1", "1.55.0") is None
    assert ucs.newer_available("nesmysl", "1.55.0") is None


# ── E2 · VS-1 (20. 11. 2026): tag sestavy `sestava-X.Y.Z` ──────────────────
def test_e2_sestava_tag_projde_parserem():
    assert ucs.parse_tag("sestava-1.0.0") == (1, 0, 0)
    assert ucs.parse_tag("sestava-1.10.2") == (1, 10, 2)
    for zle in ("sestava-1.0", "Sestava-1.0.0", "sestava-v1.0.0", "sestava-1.0.0-rc1"):
        assert ucs.parse_tag(zle) is None


def test_e2_sestava_proti_sestave_semver():
    assert ucs.newer_available("sestava-1.0.1", "sestava-1.0.0") is True
    assert ucs.newer_available("sestava-1.10.0", "sestava-1.9.0") is True
    assert ucs.newer_available("sestava-2.0.0", "sestava-1.99.99") is True
    assert ucs.newer_available("sestava-1.0.0", "sestava-1.0.0") is False
    assert ucs.newer_available("sestava-1.0.0", "sestava-1.1.0") is False


def test_e2_sestava_nikdy_s_backend_version():
    # prázdný RELEASE_TAG ⇒ own = BACKEND_VERSION ⇒ sestava „nelze porovnat"
    assert ucs.newer_available("sestava-2.0.0", "1.56.3") is None
    assert ucs.newer_available("sestava-1.0.0", "1.0.0") is None
    # ani opačně, ani s vlakem
    assert ucs.newer_available("v1.57.0", "sestava-1.0.0") is None
    assert ucs.newer_available("v2027.01.1", "sestava-1.0.0") is None
    # nečitelný vlastní tag ⇒ nelze porovnat
    assert ucs.newer_available("sestava-1.0.1", "sestava-1.0") is None
    assert ucs.newer_available("sestava-1.0.1", "nesmysl") is None


def test_e2_own_release_prazdny_tag_sestava_nelze_porovnat(monkeypatch):
    monkeypatch.setattr(ucs, "RELEASE_TAG", "")
    assert ucs.newer_available("sestava-9.9.9") is None
    monkeypatch.setattr(ucs, "RELEASE_TAG", "sestava-1.0.0")
    assert ucs.newer_available("sestava-1.0.1") is True
    assert ucs.newer_available("sestava-1.0.0") is False
    monkeypatch.setattr(ucs, "RELEASE_TAG", "sestava-x")
    assert ucs.newer_available("sestava-1.0.1") is None


async def test_e2_release_sestava_neni_nelze_overit(monkeypatch):
    """`_fetch_latest` dřív tag sestavy zahodil (`reason=tag_format`)."""
    _podvrhni(monkeypatch, _vydani(tag="sestava-1.0.0"))
    await ucs.refresh_now()
    s = ucs.get_state(trigger=False)
    assert s["status"] == "ok" and s["latest_release"] == "sestava-1.0.0"


# ── G ────────────────────────────────────────────────────────────────────
async def test_g_testovaci_prostredi_samo_na_sit_nesaha(monkeypatch):
    prijato = _podvrhni(monkeypatch, _vydani())
    monkeypatch.setattr(settings, "environment", "test")
    ucs.get_state()
    ucs.maybe_refresh()
    await asyncio.sleep(0)
    assert prijato == [] and ucs._task is None


# ── F ────────────────────────────────────────────────────────────────────
async def test_f_verejne_version_info_nic_neprozradi():
    from routers.version_info import version_info

    body = await version_info()
    for klic in ("update_check", "latest_release", "newer_available", "server_update"):
        assert klic not in body


async def test_f_server_update_jen_za_prihlasenim(client, auth_headers, monkeypatch):
    r = await client.get("/api/v1/app/server-update")
    assert r.status_code == 401
    monkeypatch.setitem(ucs._state, "status", "ok")
    monkeypatch.setitem(ucs._state, "latest_release", "sestava-9.9.9")
    r = await client.get("/api/v1/app/server-update", headers=auth_headers)
    assert r.status_code == 200
    data = r.json()
    assert data["enabled"] is True
    assert data["latest_release"] == "sestava-9.9.9"
    assert data["newer_available"] is True
    assert set(data) == {"enabled", "status", "latest_release", "release_url", "newer_available"}


async def test_f_system_dohledu_ma_update_check(monkeypatch):
    from services import admin_dashboard_service as ads

    async def _db_state(db):
        return "ok", 1

    async def _mig_state(db):
        return "ok", {}

    async def _ingest(db):
        return []

    async def _storage():
        return "ok", {}

    monkeypatch.setattr(ads, "_database_state", _db_state)
    monkeypatch.setattr(ads, "_migrations_state", _mig_state)
    monkeypatch.setattr(ads, "_ingest_freshness", _ingest)
    monkeypatch.setattr(ads, "_storage_state", _storage)
    monkeypatch.setattr(ads, "_scheduler_summary", lambda snap: ("ok", {}, []))
    env = await ads.get_system(None)
    uc = env["data"]["backend"]["update_check"]
    assert uc["enabled"] is True and uc["status"] == "unknown"
    assert env["state"] != "critical"


# ── 🚆 Sestava 1.0.0 (7. 12. 2026): skutečný RELEASE_TAG v build_info ─────────────────────
def test_sestava_release_tag_v_build_info():
    """Server Sestavy 1.0.0 hlásí jen novější sestavu; stejná / starší / tag jiného tvaru ⇒ nic."""
    assert ucs.RELEASE_TAG == "sestava-1.0.0"
    assert ucs.newer_available("sestava-1.0.1", ucs.RELEASE_TAG) is True
    assert ucs.newer_available("sestava-1.0.0", ucs.RELEASE_TAG) is False
    assert ucs.newer_available("v1.99.0", ucs.RELEASE_TAG) is None
