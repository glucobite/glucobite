"""⭐ VV-D1–D3 (29. 10. 2026, GlucoBite Open) — dohled bez adres serveru majitele v kódu.

Dnes spadne → po opravě projde:
  • D1 výchozí hosty / Origin / veřejná adresa / cesta ke klíčům obsahují LAN IP
    a uživatele stroje majitele;
  • D2 návod ``openssl`` u certifikátu a nápověda karty mají doménu majitele
    natvrdo;
  • D3 návod ``curl`` na stránce Studie míří na doménu majitele.
Teď: neutrální výchozí, jméno serveru z potvrzenky / ``DASHBOARD_PUBLIC_SERVER_HOST``,
bez hodnoty zástupný text („nenastaveno"). Produkce dostává hodnoty v env
z ``deploy/redeploy.sh`` (soubor ``dashboard.env`` vedle secretů).
"""
from __future__ import annotations

from pathlib import Path

import pytest

import _otisky_majitele as om
from app import backup_status as bs
from app import config as cfg
from app.config import DashboardSettings

_APP = Path(__file__).resolve().parent.parent / "app"
# G-2 (19. 11. 2026): test_d1_redeploy_preda_adresy_z_konfigurace_2026_10_29 -> test_vv_d_dohled_bez_adres_majitele_soukrome_2026_11_19.py
# (čte soukromý deploy/redeploy.sh, veřejný export ho nenese).
#: ⛔ Tohle se v kódu dohledu nesmí objevit (adresy konkrétního serveru).
#: ⭐ F0 A (majitel 3. 11. 2026): jen osolené OTISKY (LAN IP, doména, název
#: stroje majitele) — ⛔ hodnoty v testu (`_otisky_majitele.py`).
_ZAKAZANE = frozenset({om.LAN_IP, om.DOMENA, om.STROJ})


@pytest.fixture
def bez_env(monkeypatch):
    for name in ("DASHBOARD_ALLOWED_HOSTS", "DASHBOARD_ALLOWED_ORIGINS", "DASHBOARD_PUBLIC_URL",
                 "DASHBOARD_SECRET_DIR", "DASHBOARD_PUBLIC_SERVER_HOST"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_d1_app_bez_adres_majitele_2026_10_29():
    nalezy = []
    for soubor in sorted(_APP.rglob("*")):
        if soubor.suffix not in {".py", ".html", ".js", ".css"}:
            continue
        text = soubor.read_text(encoding="utf-8")
        nalezene = om.najdi(text, _ZAKAZANE)
        if nalezene:
            nalezy.append(f"{soubor.name}: {om.popis(nalezene)}")
    assert not nalezy, nalezy


def test_d1_vychozi_hodnoty_neutralni_2026_10_29(bez_env):
    s = DashboardSettings()
    assert s.allowed_hosts == ("localhost", "127.0.0.1")
    assert s.allowed_origins == ("https://localhost:9443",)
    assert s.public_dashboard_url == "https://localhost:9443"
    assert s.public_server_host == ""
    assert cfg.DEFAULT_SECRET_DIR == "/run/secrets/glucobite-dashboard"


@pytest.mark.parametrize("prefix", ["", "https://", "http://"])
def test_d2_host_z_konfigurace_2026_10_29(bez_env, prefix):
    bez_env.setenv("DASHBOARD_PUBLIC_SERVER_HOST", f"{prefix}server.example.test/")
    assert cfg.verejny_host_serveru() == "server.example.test"
    assert DashboardSettings().public_server_host == "server.example.test"


def test_d2_navod_openssl_podle_potvrzenky_konfigurace_nebo_nenastaveno_2026_10_29(bez_env):
    z_potvrzenky = bs._cert_labelled({"reason": "verify_failed", "host": "cert.example.test"})
    assert "cert.example.test:443" in z_potvrzenky["reason_label"]
    bez_env.setenv("DASHBOARD_PUBLIC_SERVER_HOST", "cfg.example.test")
    z_konfigurace = bs._cert_labelled({"reason": "expiring_soon_stale"})
    assert "openssl s_client -connect cfg.example.test:443" in z_konfigurace["reason_label"]
    bez_env.delenv("DASHBOARD_PUBLIC_SERVER_HOST")
    nic = bs._cert_labelled({"reason": "verify_failed"})
    assert cfg.ZASTUPNA_ADRESA_SERVERU in nic["reason_label"]
    assert "{host}" not in nic["reason_label"]


def test_d3_studie_curl_z_konfigurace_2026_10_29(admin_client):
    stranka = admin_client.get("/study")
    assert stranka.status_code == 200
    assert not om.najdi(stranka.text, {om.DOMENA})
    assert "https://ADRESA-SERVERU-NENASTAVENA/api/v1/auth/login" in stranka.text
