"""🖥️ F0 skupina D / R3-15 (3. 11. 2026) — stránka Systém bez cesty a uživatele majitele.

⭐ Majitel 3. 11. 2026: D „ano" — musí to být obecné pro každého, kdo si server
provozuje sám: návody na stránce Systém (kde na serveru leží potvrzenky, komu
patří soubor) berou cestu projektu a provozního uživatele z konfigurace
(`DASHBOARD_SERVER_PROJECT_DIR`, `DASHBOARD_SERVER_OPS_USER`), **výchozí =
dnešní hodnota** ⇒ u majitele beze změny stránky.

Dnes spadne (šablona má cestu projektu a uživatele natvrdo, konfigurace
neexistuje) → po opravě projde. ⛔ Hodnoty v testu nejsou (otisky, F0 A).
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

import _otisky_majitele as om
from app import config as cfg
from app.config import DashboardSettings

_SABLONA = Path(__file__).resolve().parent.parent / "app" / "templates" / "system.html"


@pytest.fixture
def bez_env(monkeypatch):
    for name in ("DASHBOARD_SERVER_PROJECT_DIR", "DASHBOARD_SERVER_OPS_USER"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_d_sablona_systemu_nema_cestu_ani_uzivatele_natvrdo_2026_11_03():
    text = _SABLONA.read_text(encoding="utf-8")
    nalezene = om.najdi(text, {om.PROJEKT_NA_SERVERU, om.PROVOZNI_UZIVATEL})
    assert not nalezene, om.popis(nalezene)
    # všech 5 míst (R3-15: ř. 415, 469, 523, 562, 608) jde přes konfiguraci
    assert text.count("{{ server_ops.data_dir }}/") == 4
    assert text.count("{{ server_ops.ops_user }}") == 3


def test_d_vychozi_konfigurace_je_dnesni_text_2026_11_03(bez_env):
    s = DashboardSettings()
    assert s.server_project_dir == cfg.DEFAULT_SERVER_PROJECT_DIR
    assert s.server_ops_user == cfg.DEFAULT_SERVER_OPS_USER
    ctx = s.server_ops_context()
    assert ctx == {
        "project_dir": cfg.DEFAULT_SERVER_PROJECT_DIR,
        "data_dir": cfg.DEFAULT_SERVER_PROJECT_DIR + "/data",
        "ops_user": cfg.DEFAULT_SERVER_OPS_USER,
    }
    # ⭐ Den D (5. 11. 2026, majitel 4. 11. „Ano, kód + test, krok na serveru až před
    # nasazením“): výchozí už ⛔ NEJSOU hodnoty majitele (ty jdou do dashboard.env) —
    # dřívější pokyn 3. 11. „výchozí = dnešní text“ tím vědomě nahrazen.
    nalezene = om.najdi(f"{cfg.DEFAULT_SERVER_PROJECT_DIR} {cfg.DEFAULT_SERVER_OPS_USER}",
                        {om.PROJEKT_NA_SERVERU, om.PROVOZNI_UZIVATEL})
    assert not nalezene, om.popis(nalezene)


def test_d_jina_konfigurace_bez_udaju_majitele_2026_11_03(bez_env):
    bez_env.setenv("DASHBOARD_SERVER_PROJECT_DIR", "/srv/glucobite/")
    bez_env.setenv("DASHBOARD_SERVER_OPS_USER", "provoz")
    ctx = DashboardSettings().server_ops_context()
    assert ctx == {"project_dir": "/srv/glucobite", "data_dir": "/srv/glucobite/data",
                   "ops_user": "provoz"}
    bez_env.setenv("DASHBOARD_SERVER_PROJECT_DIR", "   ")
    assert DashboardSettings().server_project_dir == cfg.DEFAULT_SERVER_PROJECT_DIR


def _render_poznamek(ctx: dict) -> str:
    """Vykreslí jen 5 dotčených poznámek šablony (jinak by stránka chtěla celý backend)."""
    from jinja2 import Environment

    text = _SABLONA.read_text(encoding="utf-8")
    radky = [r for r in text.splitlines() if "server_ops." in r]
    assert len(radky) == 5
    holy = "\n".join(re.sub(r"\{%.*?%\}", "", r) for r in radky)
    return Environment(autoescape=True).from_string(holy).render(
        server_ops=ctx, nas={}, srv={}, crt={}, clr={}, tg={})


def test_d_vykresleni_vychozi_a_cizi_konfigurace_2026_11_03(bez_env):
    vychozi = _render_poznamek(DashboardSettings().server_ops_context())
    assert f"{cfg.DEFAULT_SERVER_PROJECT_DIR}/data/server_backup_status.json" in vychozi
    assert f"sudo chown {cfg.DEFAULT_SERVER_OPS_USER}:{cfg.DEFAULT_SERVER_OPS_USER}" in vychozi
    bez_env.setenv("DASHBOARD_SERVER_PROJECT_DIR", "/srv/glucobite")
    bez_env.setenv("DASHBOARD_SERVER_OPS_USER", "provoz")
    cizi = _render_poznamek(DashboardSettings().server_ops_context())
    assert "/srv/glucobite/data/test_gate_status.json" in cizi
    assert "sudo chown provoz:provoz" in cizi
    nalezene = om.najdi(cizi, {om.PROJEKT_NA_SERVERU, om.PROVOZNI_UZIVATEL})
    assert not nalezene, om.popis(nalezene)


def test_d_stranka_system_preda_konfiguraci_sablone_2026_11_03():
    main = (Path(__file__).resolve().parent.parent / "app" / "main.py").read_text(encoding="utf-8")
    assert '"server_ops": config.server_ops_context(),' in main
