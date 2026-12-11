"""VM 24. 11. 2026 (docs/navody/apk-sestaveni/vm-zkousky/PRO-AGENTA-navrat-dohledu-a-nas-2026-11-24.md,
Navrhy 4 a 5) - dve drobnosti ``deploy/glucobite.py update``:

5. ``update`` NEMENI uzivatelovu kopii deploy/docker-compose.yml => na stavajicich instalacich zustane
   stary nginx (NGINX2Root). Po uspesne aktualizaci (i v ``--jen-ukaz``) stejna kontrola jako v doctoru
   (``_nginx_obraz``) a vyrazny POZOR s radou; soubor se NEprepisuje, rc zustava 0.
4. ``docker tag glucobite-dohled:latest ...`` bez zachyceni vystupu ukazal pri chybejicim obrazu syrove
   ``Error response from daemon`` => vystup zachytit, uzivatel vidi jen srozumitelny POZOR.

Dnes spadne -> po oprave projde. Maketa subprocess (zadny skutecny docker / git); maketa pise do stderr
jako skutecny docker, kdyz volajici vystup NEzachytava.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]

STARY = "services:\n  nginx:\n    image: nginx:1.25-alpine\n    ports:\n      - \"443:443\"\n"
NOVY = "services:\n  nginx:\n    image: nginx:1.30.7-alpine\n    ports:\n      - \"443:443\"\n"


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_update_nginx", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc: int = 0, out: str = ""):
        self.returncode = rc
        self.stdout = out
        self.stderr = ""


def _koren(tmp_path: Path, compose: str) -> Path:
    (tmp_path / ".env").write_text("VYMYSLENE=1\n", encoding="utf-8")
    (tmp_path / "deploy" / "stehovani").mkdir(parents=True)
    (tmp_path / "deploy" / "docker-compose.yml").write_text(compose, encoding="utf-8")
    (tmp_path / "deploy" / "stehovani" / "zaloha.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    return tmp_path


def _maketa(monkeypatch, cli, selze=lambda argv: False):
    volani: list[list[str]] = []

    def _stdout(argv):
        if argv[:2] == ["git", "rev-parse"]:
            return "abc123def4567890\n"
        if "python" in argv:
            return "1\n"
        return ""

    def _run(argv, **kw):
        volani.append(list(argv))
        if selze(argv):
            if not kw.get("capture_output"):  # skutecny docker pise chybu primo do terminalu
                sys.stderr.write("Error response from daemon: No such image: " + argv[2] + "\n")
            return _R(1)
        return _R(0, _stdout(argv))

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return volani


# ------------------------------------------------------------------ navrh 5: stary nginx po update
def test_update_se_starym_nginx_vypise_pozor_a_rc_0_2026_11_24(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path, STARY)
    cli = _cli()
    _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    out = capsys.readouterr().out
    assert "Aktualizace hotova" in out
    konec = out[out.index("JAK SE VRATIT"):]  # POZOR az na konci, za postupem navratu
    assert "POZOR: deploy/docker-compose.yml ma stary obraz nginx:1.25-alpine" in konec
    assert "NGINX2Root" in konec and "deploy/docker-compose.example.yml" in konec
    assert "up -d nginx" in konec
    # soubor uzivatele se NEprepisuje
    assert (koren / "deploy" / "docker-compose.yml").read_text(encoding="utf-8") == STARY


def test_update_s_novym_nginx_nic_navic_2026_11_24(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path, NOVY)
    cli = _cli()
    _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    out = capsys.readouterr().out
    assert "Aktualizace hotova" in out
    # Zkouska Pi 24. 11. 2026: update ted na konci pousti doctor, ktery u noveho nginx napise
    # "OK obraz nginx ... je opraveny (NGINX2Root)" => hlida se jen, ze NENI zadne varovani.
    assert "stary obraz nginx" not in out and "!!!!" not in out
    assert "je opraveny (NGINX2Root)" in out


def test_jen_ukaz_se_starym_nginx_upozorni_2026_11_24(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path, STARY)
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "update", "--jen-ukaz"]) == 0
    assert "POZOR: deploy/docker-compose.yml ma stary obraz nginx:1.25-alpine" in capsys.readouterr().out


def test_selhany_update_rc_nemeni_2026_11_24(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path, STARY)
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: a[-1:] == ["build"])
    assert cli.main(["--koren", str(koren), "update"]) == 1


# ------------------------------------------------------------------ navrh 4: zadne syrove chyby dockeru
def test_chybejici_obraz_dohledu_bez_error_response_2026_11_24(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path, NOVY)
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: a[:3] == ["docker", "tag", "glucobite-dohled:latest"])
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    cap = capsys.readouterr()
    assert "Error response" not in cap.out + cap.err
    assert "POZOR: obraz glucobite-dohled:latest nejde schovat" in cap.out
    assert "dohled zustane na nove verzi" in cap.out
