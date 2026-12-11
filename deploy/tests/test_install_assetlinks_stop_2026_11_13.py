"""FIND-D3-2651 (13. 11. 2026) - ``install --otisk-apk``: STOP z assetlinks => nenulovy kod.

Drive ``install`` volal ``assetlinks(...)`` a jeho navratovy kod zahodil: pri neplatnem otisku
nebo pri existujicim assetlinks.json s jinym obsahem (bez CHANGE_ME) vypsal STOP, ale skoncil 0
a .env uz byl zapsany. Ted se obe situace overi PRED zapisem .env (nic napul) a install vrati 2;
kdyby assetlinks presto selhal az po zapisu .env, install rekne, co je zapsano, a vrati jeho kod.

Jen tmp adresare (nikdy skutecny .env). Jen standardni knihovna + pytest.
"""
from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent
_OTISK_HEX = "0123456789abcdef" * 4
_JINY_OTISK = "fedcba9876543210" * 4
_ARGS = ["install", "--admin-email", "spravce@example.org", "--domena", "server.example.org"]


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_find_d3_2651", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    return tmp_path


def _al_cesta(koren: Path) -> Path:
    return koren / "deploy" / "nginx" / "public" / "assetlinks.json"


@pytest.mark.parametrize("spatny", ["AB:CD", _OTISK_HEX[:-1], "zz" * 32])
def test_neplatny_otisk_stop_a_zadny_env_2026_11_13(koren, capsys, spatny):
    assert _cli().main(["--koren", str(koren), *_ARGS, "--otisk-apk", spatny]) == 2
    out = capsys.readouterr().out
    assert "STOP: --otisk-apk" in out
    assert not (koren / ".env").exists()
    assert not _al_cesta(koren).exists()
    assert "OK: .env vytvoren" not in out


def test_existujici_jiny_assetlinks_stop_a_zadny_env_2026_11_13(koren, capsys):
    cli = _cli()
    al = _al_cesta(koren)
    al.parent.mkdir(parents=True)
    puvodni = cli.sestav_assetlinks(_JINY_OTISK)
    al.write_text(puvodni, encoding="utf-8", newline="\n")
    assert cli.main(["--koren", str(koren), *_ARGS, "--otisk-apk", _OTISK_HEX]) == 2
    out = capsys.readouterr().out
    assert "uz existuje s jinym obsahem" in out
    assert not (koren / ".env").exists()
    assert al.read_text(encoding="utf-8") == puvodni


def test_existujici_stejny_nebo_vzor_projde_2026_11_13(koren, capsys, tmp_path):
    cli = _cli()
    al = _al_cesta(koren)
    al.parent.mkdir(parents=True)
    al.write_text(cli.sestav_assetlinks(_OTISK_HEX), encoding="utf-8", newline="\n")
    assert cli.main(["--koren", str(koren), *_ARGS, "--otisk-apk", _OTISK_HEX]) == 0
    assert (koren / ".env").is_file()
    # vzor s CHANGE_ME se prepise bez --prepsat
    k2 = tmp_path / "k2"
    k2.mkdir()
    shutil.copy(_REPO / ".env.example", k2 / ".env.example")
    al2 = _al_cesta(k2)
    al2.parent.mkdir(parents=True)
    al2.write_text('[{"target": {"package_name": "CHANGE_ME"}}]\n', encoding="utf-8")
    assert cli.main(["--koren", str(k2), *_ARGS, "--otisk-apk", _OTISK_HEX]) == 0
    assert (k2 / ".env").is_file()
    assert "CHANGE_ME" not in al2.read_text(encoding="utf-8")


def test_selhani_assetlinks_po_zapisu_env_neni_nula_2026_11_13(koren, capsys, monkeypatch):
    """Pojistka: kdyby assetlinks selhal az po zapisu .env, install nesmi skoncit 0."""
    cli = _cli()
    monkeypatch.setattr(cli, "assetlinks", lambda *a, **k: 2)
    assert cli.main(["--koren", str(koren), *_ARGS, "--otisk-apk", _OTISK_HEX]) == 2
    out = capsys.readouterr().out
    assert (koren / ".env").is_file()
    assert ".env UZ JE ZAPSAN" in out and "assetlinks.json ZAPSAN NENI" in out
    assert "Dalsi krok" not in out
