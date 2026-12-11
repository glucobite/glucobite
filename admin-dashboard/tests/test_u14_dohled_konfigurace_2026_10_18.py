# VEREJNA NAHRADA (GENERALKA-1, 19. 11. 2026) - v exportu misto soukromeho originalu.
# Vypusteny jen kontroly provozniho admin-dashboard/deploy/redeploy.sh nebo soukromych docs
# (ve verejnem repu nejsou). Puvod: tools/export/nahrady-core.toml.
"""U14 / F8 + F9 (18. 10. 2026, nálezy zkušebny U11) — dohled z konfigurace.

F8: adresa backendu, povolené hosty / Origin, veřejná adresa dohledu a cesta
ke klíčům byly natvrdo. ⭐ Teď env proměnné, ⛔ ale s DNEŠNÍMI hodnotami jako
výchozími ⇒ produkce bez změny `.env` beze změny.

F9: přehled tvrdil věci platné jen pro produkci majitele („Rozhodnutí
o soukromí potvrzeno pro 2 skutečné pacienty — majitel 29. 9.", patička
„IP allowlist: aktivní · LAN + VPN") i na čistém self-hostu. ⭐ Teď jen
z konfigurace (produkce ji dostává v `deploy/redeploy.sh`), jinak ❔
„nenastaveno".

Proti kódu PŘED U14 padají: `DASHBOARD_*` env se ignorují (F8), patička
a nápověda karty tvrdí produkci i bez konfigurace (F9), `provoz_context`
neexistuje.
"""
from __future__ import annotations

from pathlib import Path
import re

import pytest
from fastapi.testclient import TestClient

from app import config as cfg
from app.config import DashboardSettings
from app.main import create_app


_ENV = (
    "DASHBOARD_BACKEND_ORIGIN",
    "DASHBOARD_ALLOWED_HOSTS",
    "DASHBOARD_ALLOWED_ORIGINS",
    "DASHBOARD_PUBLIC_URL",
    "DASHBOARD_SECRET_DIR",
    "DASHBOARD_PRIVACY_REVIEW_CONFIRMED",
    "DASHBOARD_IP_ALLOWLIST",
)
_REDEPLOY = Path(__file__).resolve().parent.parent / "deploy" / "redeploy.sh"


@pytest.fixture
def bez_env(monkeypatch):
    for name in _ENV:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


# ── F8: výchozí hodnoty = dnešek ────────────────────────────────────────────

def test_f8_vychozi_hodnoty_jsou_dnesni_2026_10_18(bez_env):
    """⭐ VV-D1 (29. 10. 2026): výchozí hodnoty jsou NEUTRÁLNÍ (⛔ LAN IP ani
    uživatel stroje majitele); produkce je dostává v env z `redeploy.sh`."""
    s = DashboardSettings()
    assert s.backend_origin == "http://glucobite:8765"
    assert s.allowed_hosts == ("localhost", "127.0.0.1")
    assert s.allowed_origins == ("https://localhost:9443",)
    assert s.public_dashboard_url == "https://localhost:9443"
    assert cfg._env_secret_dir() == Path("/run/secrets/glucobite-dashboard")
    assert cfg.SECRET_DIR == Path("/run/secrets/glucobite-dashboard")


def test_f8_env_prepise_hodnoty_2026_10_18(bez_env):
    bez_env.setenv("DASHBOARD_BACKEND_ORIGIN", "http://backend.local:9000")
    bez_env.setenv("DASHBOARD_ALLOWED_HOSTS", " dohled.example.test , 10.0.0.5 ,")
    bez_env.setenv("DASHBOARD_ALLOWED_ORIGINS", "https://dohled.example.test,https://10.0.0.5:9443")
    bez_env.setenv("DASHBOARD_PUBLIC_URL", "https://dohled.example.test")
    bez_env.setenv("DASHBOARD_SECRET_DIR", "/run/secrets/dohled")
    s = DashboardSettings()
    assert s.backend_origin == "http://backend.local:9000"
    assert s.allowed_hosts == ("dohled.example.test", "10.0.0.5")
    assert s.allowed_origins == ("https://dohled.example.test", "https://10.0.0.5:9443")
    assert s.public_dashboard_url == "https://dohled.example.test"
    assert cfg._env_secret_dir() == Path("/run/secrets/dohled")


@pytest.mark.parametrize("prazdne", ["", "   "])
def test_f8_prazdne_env_neni_prazdna_allowlist_2026_10_18(bez_env, prazdne):
    """⛔ Prázdná hodnota ⇒ výchozí, ⛔ ne prázdná allowlist (zavřela by dohled)."""
    for name in ("DASHBOARD_BACKEND_ORIGIN", "DASHBOARD_ALLOWED_HOSTS",
                 "DASHBOARD_ALLOWED_ORIGINS", "DASHBOARD_PUBLIC_URL", "DASHBOARD_SECRET_DIR"):
        bez_env.setenv(name, prazdne)
    s = DashboardSettings()
    assert s.backend_origin == cfg.DEFAULT_BACKEND_ORIGIN
    assert s.allowed_hosts == cfg.DEFAULT_ALLOWED_HOSTS
    assert s.allowed_origins == cfg.DEFAULT_ALLOWED_ORIGINS
    assert s.public_dashboard_url == cfg.DEFAULT_PUBLIC_DASHBOARD_URL
    assert cfg._env_secret_dir() == Path(cfg.DEFAULT_SECRET_DIR)


def test_f8_seznam_jen_z_carek_je_vychozi_2026_10_18(bez_env):
    bez_env.setenv("DASHBOARD_ALLOWED_HOSTS", " , ,")
    bez_env.setenv("DASHBOARD_ALLOWED_ORIGINS", ",")
    s = DashboardSettings()
    assert s.allowed_hosts == cfg.DEFAULT_ALLOWED_HOSTS
    assert s.allowed_origins == cfg.DEFAULT_ALLOWED_ORIGINS


def test_f8_origin_z_env_opravdu_plati_2026_10_18(bez_env, fake_api):
    """Povolený Origin z env pustí POST /login, dnešní produkční Origin už ne."""
    bez_env.setenv("DASHBOARD_ALLOWED_HOSTS", "testserver")
    bez_env.setenv("DASHBOARD_ALLOWED_ORIGINS", "https://dohled.example.test")
    with TestClient(create_app(api_client=fake_api, settings=DashboardSettings()),
                    base_url="https://testserver") as client:
        page = client.get("/login")
        assert page.status_code == 200
        token = re.search(r'name="login_csrf_token" value="([^"]+)"', page.text).group(1)
        data = {"email": "admin@example.test", "password": "fixture-only", "login_csrf_token": token}
        cizi = client.post("/login", data=data, headers={"Origin": "https://192.0.2.10:9443"},
                           follow_redirects=False)
        assert cizi.status_code == 403
        povoleny = client.post("/login", data=data, headers={"Origin": "https://dohled.example.test"},
                               follow_redirects=False)
        assert povoleny.status_code == 303


# ── F9: tvrzení jen z konfigurace ──────────────────────────────────────────

def test_f9_bez_konfigurace_nic_netvrdi_2026_10_18(bez_env):
    ctx = DashboardSettings().provoz_context()
    assert ctx == {"ip_allowlist_label": None, "privacy_review_confirmed": False}


def test_f9_konfigurace_produkce_2026_10_18(bez_env):
    bez_env.setenv("DASHBOARD_PRIVACY_REVIEW_CONFIRMED", "true")
    bez_env.setenv("DASHBOARD_IP_ALLOWLIST", "lan_vpn")
    ctx = DashboardSettings().provoz_context()
    assert ctx == {"ip_allowlist_label": "aktivní · LAN + VPN", "privacy_review_confirmed": True}
    bez_env.setenv("DASHBOARD_IP_ALLOWLIST", "jen VPN")
    assert DashboardSettings().provoz_context()["ip_allowlist_label"] == "jen VPN"


def _prihlasit(settings, fake_api):
    client = TestClient(create_app(api_client=fake_api, settings=settings),
                        base_url="https://testserver")
    client.__enter__()
    page = client.get("/login")
    token = re.search(r'name="login_csrf_token" value="([^"]+)"', page.text).group(1)
    response = client.post(
        "/login",
        data={"email": "admin@example.test", "password": "fixture-only", "login_csrf_token": token},
        headers={"Origin": "https://testserver"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return client


@pytest.fixture
def selfhost_client(bez_env, fake_api):
    """Čistý self-host: jen host / Origin testu, ⛔ žádná tvrzení produkce."""
    client = _prihlasit(DashboardSettings(allowed_hosts=("testserver",),
                                          allowed_origins=("https://testserver",)), fake_api)
    yield client
    client.__exit__(None, None, None)


def _privacy(fake_api, **zmena):
    data = fake_api.responses["/overview"]["data"]
    data["privacy"].update(zmena)
    # Karta „Skutečných pacientů" (s nápovědou) je jen v sekci Uživatelé.
    data["accounts"] = {"total": 2, "active": 2}


def test_f9_selfhost_paticka_nenastaveno_2026_10_18(selfhost_client):
    text = selfhost_client.get("/").text
    assert "IP allowlist: ❔ nenastaveno" in text
    assert "aktivní · LAN + VPN" not in text


def test_f9_selfhost_soukromi_nenastaveno_2026_10_18(selfhost_client, fake_api):
    _privacy(fake_api, review="not_required", real_patients=2)
    text = selfhost_client.get("/").text
    assert "Rozhodnutí o soukromí potvrzeno" not in text
    assert "bylo rozhodnutí potvrzeno" not in text  # RUN9c: dřív „majitel rozhodnutí potvrdil"
    assert "29. 9. 2026" not in text
    assert "Potvrzení rozhodnutí o soukromí: nenastaveno" in text
    assert "Potvrzení rozhodnutí o soukromí pro víc pacientů: nenastaveno." in text


def test_f9_selfhost_cerveny_pruh_zustava_2026_10_18(selfhost_client, fake_api):
    """🔴 Pojistka „zvážit znovu" se konfigurací ⛔ nikdy nevypíná."""
    _privacy(fake_api, review="required", real_patients=3)
    text = selfhost_client.get("/").text
    assert 'role="alert" aria-label="Rozhodnutí o soukromí je nutné zvážit znovu"' in text
    assert "Přibyl další skutečný pacient — rozhodnutí o soukromí se musí zvážit ZNOVU" in text
    assert "nad potvrzené rozhodnutí" not in text
    assert "29. 9. 2026" not in text


def test_f9_produkce_vidi_totez_co_driv_2026_10_18(admin_client, fake_api):
    """Sdílený klient = konfigurace produkce (jako `redeploy.sh`)."""
    _privacy(fake_api, review="not_required", real_patients=2)
    text = admin_client.get("/").text
    assert "IP allowlist: aktivní · LAN + VPN" in text
    assert "Rozhodnutí o soukromí potvrzeno" in text
    # RUN9c (DOH-02): text bez „majitel" — dřív „29. 9. 2026 majitel rozhodnutí potvrdil…"
    assert "29. 9. 2026 bylo rozhodnutí potvrzeno pro 2 skutečné pacienty" in text
    assert "pruh se vrátí u 3. pacienta" in text
    assert "nenastaveno" not in text


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
