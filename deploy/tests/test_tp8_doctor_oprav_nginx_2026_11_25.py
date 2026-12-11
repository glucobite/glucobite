"""TP-8 (web 24. 11. 2026, 5. kolo "pacientu": Opus i Fable se zasekli na rucni uprave radku ``image:``
u nginx; majitel 25. 11. 2026 "udelej D"): ``doctor --oprav`` a nabidka v ``update`` prepisou po
potvrzeni JEN radek ``image:`` u nginx ve tve kopii compose podle vzoru, se zalohou, pak ``up -d nginx``.

Maketa subprocess (zadny skutecny docker / git).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]

STARY = ("name: glucobite\r\nservices:\r\n  nginx:\r\n    # komentar zustane\r\n"
         "    image: nginx:1.25-alpine   # muj radek\r\n    ports:\r\n      - \"8443:443\"\r\n")
VZOR = ("services:\n  nginx:\n    image: nginx:1.30.7-alpine@sha256:" + "a" * 64 + "\n")


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_tp8", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    returncode = 0
    stdout = ""
    stderr = ""


def _koren(tmp_path: Path, compose: str = STARY, vzor: str = VZOR) -> Path:
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "docker-compose.yml").write_bytes(compose.encode("utf-8"))
    (tmp_path / "deploy" / "docker-compose.example.yml").write_text(vzor, encoding="utf-8")
    return tmp_path


def _docker(monkeypatch, cli, rc: int = 0):
    volani: list[list[str]] = []

    def _run(argv, **kw):
        volani.append(list(argv))
        r = _R()
        r.returncode = rc
        return r

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    return volani


def test_potvrzeni_prepise_jen_jeden_radek_a_restartuje_nginx(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _docker(monkeypatch, cli)
    assert cli.oprav_nginx(koren, vstup=lambda _p: "a") == 0
    po = (koren / "deploy" / "docker-compose.yml").read_bytes().decode("utf-8")
    ocek = STARY.replace("nginx:1.25-alpine", "nginx:1.30.7-alpine@sha256:" + "a" * 64)
    assert po == ocek  # CRLF, komentar i zbytek radku beze zmeny
    zalohy = list((koren / "deploy").glob("docker-compose.yml.bak-*"))
    assert len(zalohy) == 1 and zalohy[0].read_bytes() == STARY.encode("utf-8")
    assert volani == [cli.COMPOSE + ["up", "-d", "nginx"]]
    out = capsys.readouterr().out
    assert "JEN tenhle jeden radek" in out and "nginx bezi s opravenym obrazem" in out


def test_odmitnuti_nic_nezmeni(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _docker(monkeypatch, cli)
    assert cli.oprav_nginx(koren, vstup=lambda _p: "n") == 3
    assert (koren / "deploy" / "docker-compose.yml").read_bytes() == STARY.encode("utf-8")
    assert not list((koren / "deploy").glob("*.bak-*")) and volani == []
    assert "Nic jsem nezmenil" in capsys.readouterr().out


def test_uz_opraveny_se_nepta(tmp_path, monkeypatch):
    koren = _koren(tmp_path, compose=VZOR)
    cli = _cli()
    _docker(monkeypatch, cli)
    assert cli.oprav_nginx(koren, vstup=lambda _p: pytest.fail("nemelo se ptat")) == 0


def test_stary_vzor_stop(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path, vzor="services:\n  nginx:\n    image: nginx:1.25-alpine\n")
    cli = _cli()
    _docker(monkeypatch, cli)
    assert cli.oprav_nginx(koren, vstup=lambda _p: pytest.fail("nemelo se ptat")) == 2
    assert (koren / "deploy" / "docker-compose.yml").read_bytes() == STARY.encode("utf-8")
    assert "STOP" in capsys.readouterr().out


def test_neuspesny_restart_rc_1_a_rada_navratu(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _docker(monkeypatch, cli, rc=1)
    assert cli.oprav_nginx(koren, vstup=lambda _p: "a") == 1
    out = capsys.readouterr().out
    assert "Vratit puvodni: cp deploy/docker-compose.yml.bak-" in out


def test_doctor_oprav_z_prikazove_radky(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _docker(monkeypatch, cli)
    monkeypatch.setattr("builtins.input", lambda _p: "a")
    cli.main(["--koren", str(koren), "doctor", "--oprav", "--bez-dockeru"])
    assert "nginx:1.30.7-alpine" in (koren / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")
    out = capsys.readouterr().out
    assert "je opraveny (NGINX2Root)" in out  # doctor po oprave uz nehlasi POZOR


def test_update_u_terminalu_nabidne_opravu(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _docker(monkeypatch, cli)
    cli._nginx_po_aktualizaci(koren, vstup=lambda _p: "a", interaktivni=True)
    assert "nginx:1.30.7-alpine" in (koren / "deploy" / "docker-compose.yml").read_text(encoding="utf-8")


def test_update_bez_terminalu_jen_pozor(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _docker(monkeypatch, cli)
    cli._nginx_po_aktualizaci(koren, vstup=lambda _p: pytest.fail("nemelo se ptat"), interaktivni=False)
    assert (koren / "deploy" / "docker-compose.yml").read_bytes() == STARY.encode("utf-8")
    assert "doctor --oprav" in capsys.readouterr().out
