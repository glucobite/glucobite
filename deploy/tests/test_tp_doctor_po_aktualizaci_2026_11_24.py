"""Zkouska Tailscale + Raspberry Pi (24. 11. 2026): po ``update`` se ``doctor`` pusti VZDY sam.

Na Pi aktualizace 1.56.2 -> 1.56.5 skoncila "Aktualizace hotova" a stary nginx (NGINX2Root) ukazal az rucne
spusteny doctor. Majitel: "preventivne doctor poustet vzdy - to nemuze byt na skodu". Doctor jen cte; jeho
vysledek hotovou aktualizaci neshodi (navratovy kod update zustava 0), a kdyz doctor spadne, update rekne,
at ho clovek pusti rucne.

dnes spadne (doctor se po update nespousti) -> po oprave projde. Maketa subprocess, zadny docker / git.
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_tp", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc: int = 0, out: str = ""):
        self.returncode = rc
        self.stdout = out


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    (tmp_path / ".env").write_text("VYMYSLENE=1\n", encoding="utf-8")
    (tmp_path / "deploy" / "stehovani").mkdir(parents=True)
    (tmp_path / "deploy" / "docker-compose.yml").write_text(
        "services:\n  nginx:\n    image: nginx:1.25-alpine\n", encoding="utf-8")
    (tmp_path / "deploy" / "stehovani" / "zaloha.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    return tmp_path


def _maketa(monkeypatch, cli):
    def _run(argv, **kw):
        if argv[:2] == ["git", "rev-parse"]:
            return _R(0, "abc123def4567890\n")
        return _R(0, "1\n" if "python" in argv else "")

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)


def test_update_na_konci_pusti_doctor_2026_11_24(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli)
    zavolano = []
    puvodni = cli.doctor
    monkeypatch.setattr(cli, "doctor", lambda k, *a, **kw: (zavolano.append(k), puvodni(k, *a, **kw))[1])
    assert cli.main(["--koren", str(koren), "update", "--verze", "v2027.01.1"]) == 0
    out = capsys.readouterr().out
    assert zavolano == [koren]
    assert "Kontrola po aktualizaci" in out and "GlucoBite doctor" in out
    assert out.index("Aktualizace hotova") < out.index("GlucoBite doctor")
    # stary nginx z teto zkousky doctor nahlasi (a pak jeste vyrazne POZOR na konci)
    assert "NGINX2Root" in out


def test_s5_update_rekne_znacku_vydani_2026_11_24(koren, monkeypatch, capsys):
    """S5 (web 24. 11. 2026): znacky vydani = sestava-X.Y.Z; update na konci rekne, na ktere server bezi."""
    cli = _cli()

    def _run(argv, **kw):
        if argv[:2] == ["git", "rev-parse"]:
            return _R(0, "abc123def4567890\n")
        if argv[:2] == ["git", "describe"]:
            return _R(0, "sestava-1.56.5\n")
        return _R(0, "1\n" if "python" in argv else "")

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    assert cli.main(["--koren", str(koren), "update", "--verze", "sestava-1.56.5"]) == 0
    out = capsys.readouterr().out
    assert "Server ted bezi na: sestava-1.56.5" in out
    assert cli.main(["--koren", str(koren), "update", "--verze", "spatna verze!"]) == 2
    assert "napr. sestava-1.0.0" in capsys.readouterr().out
    assert "v2027" not in (_DEPLOY / "glucobite.py").read_text(encoding="utf-8")


def test_spadly_doctor_neshodi_hotovou_aktualizaci_2026_11_24(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli)

    def _bum(*_a, **_k):
        raise RuntimeError("vymyslena chyba")

    monkeypatch.setattr(cli, "doctor", _bum)
    assert cli.main(["--koren", str(koren), "update", "--verze", "v2027.01.1"]) == 0
    out = capsys.readouterr().out
    assert "doctor se nepovedlo spustit (RuntimeError)" in out
    assert "python3 deploy/glucobite.py doctor" in out
