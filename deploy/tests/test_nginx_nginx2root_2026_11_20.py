"""NGINX2Root (20. 11. 2026, majitel schvalil): nginx 1.25 ma kritickou chybu HTTP/2 (CVE-2026-123007,
vzdalene spusteni kodu) a dalsi. Opraveno v nginx 1.30.7 (stable) a 1.31.9 (mainline).

  * vzor deploy/docker-compose.example.yml ma nginx >= 1.30.7 PRIPNUTY digestem (``@sha256:<64 hex>``);
  * deploy/README.md uvadi minimum 1.30.7 a jak vymenit obraz ve VLASTNI kopii compose
    (deploy/docker-compose.yml je v .gitignore => `git pull` ji neaktualizuje);
  * doctor upozorni na stary obraz nginx v tvoji kopii compose.
Na starem vzoru (nginx:1.25-alpine) testy padaji. Jen standardni knihovna + pytest (bezi i ve verejnem exportu).
"""
from __future__ import annotations

import importlib.util
import re
import shutil
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent
_VZOR = _DEPLOY / "docker-compose.example.yml"
_OBRAZ_RE = re.compile(r"^\s*image:\s*nginx:(\d+)\.(\d+)\.(\d+)-alpine@sha256:([0-9a-f]{64})\s*$", re.M)


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_nginx2root", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _opraveno(verze: tuple[int, int, int]) -> bool:
    """Nezavisle na glucobite.py: 1.30.x od .7, 1.31.x od .9, vetve od 1.32 vys."""
    if verze[:2] == (1, 30):
        return verze[2] >= 7
    if verze[:2] == (1, 31):
        return verze[2] >= 9
    return verze[:2] >= (1, 32)


def test_vzor_compose_ma_opraveny_nginx_pripnuty_digestem_2026_11_20():
    text = _VZOR.read_text(encoding="utf-8")
    nalezy = _OBRAZ_RE.findall(text)
    assert len(nalezy) == 1, "u nginx ma byt presne 1 radek 'image: nginx:X.Y.Z-alpine@sha256:<64 hex>'"
    verze = tuple(int(c) for c in nalezy[0][:3])
    assert _opraveno(verze), f"nginx {verze} je pred opravou NGINX2Root (minimum 1.30.7 / 1.31.9)"
    assert not re.search(r"nginx:1\.25", text), "ve vzoru zustal nginx 1.25"


def test_strazce_padne_na_starem_obrazu_2026_11_20():
    # mutace: stary vzor (1.25 bez digestu) i opraveny tag bez digestu strazce nepusti
    assert not _OBRAZ_RE.findall("    image: nginx:1.25-alpine\n")
    assert not _OBRAZ_RE.findall("    image: nginx:1.30.7-alpine\n")
    for stara in ((1, 25, 5), (1, 30, 6), (1, 31, 8), (1, 29, 99)):
        assert not _opraveno(stara)
    for nova in ((1, 30, 7), (1, 31, 9), (1, 32, 0)):
        assert _opraveno(nova)


def test_readme_uvadi_minimum_a_vymenu_obrazu_2026_11_20():
    text = (_DEPLOY / "README.md").read_text(encoding="utf-8")
    assert "1.30.7" in text and "NGINX2Root" in text
    assert "up -d nginx" in text, "README ma rict, jak spustit nginx s novym obrazem"


def test_exportovane_navody_nemaji_nginx_1_25_2026_11_20():
    for p in sorted((_REPO / "docs" / "self-host").glob("NAVOD-*.md")):
        assert "nginx:1.25" not in p.read_text(encoding="utf-8"), p.name


@pytest.mark.parametrize("obraz, zranitelny", [
    ("nginx:1.25-alpine", True),
    ("nginx:1.25.5-alpine", True),
    ("nginx:1.27-alpine", True),
    ("nginx:1.30.6-alpine", True),
    ("nginx:1.31.8", True),
    ("docker.io/library/nginx:1.29.0-alpine", True),
    ("nginx:1.30.7-alpine@sha256:" + "a" * 64, False),
    ("nginx:1.31.9-alpine", False),
    ("nginx:1.32.0", False),
])
def test_doctor_verze_obrazu_2026_11_20(obraz, zranitelny):
    cli = _cli()
    nalez = cli.nginx_obraz_verze(f"services:\n  nginx:\n    image: {obraz}\n")
    assert nalez is not None and nalez[0] == obraz
    assert cli.nginx_zranitelny(nalez[1]) is zranitelny


def test_doctor_ignoruje_komentar_a_neznamy_tag_2026_11_20():
    cli = _cli()
    assert cli.nginx_obraz_verze("    # image: nginx:1.25-alpine\n") is None
    assert cli.nginx_obraz_verze("    image: nginx:alpine\n") is None
    assert cli.nginx_obraz_verze("    image: postgres:15-alpine\n") is None


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    cli = _cli()
    assert cli.main(["--koren", str(tmp_path), "install", "--admin-email", "spravce@example.org",
                     "--domena", "server.example.org"]) == 0
    dep = tmp_path / "deploy"
    (dep / "nginx" / "public").mkdir(parents=True)
    (dep / "nginx.conf").write_text("server_name server.example.org;\n", encoding="utf-8")
    for f in ("nginx/security_headers.conf", "nginx/public/reset-password.html"):
        (dep / f).write_text("x", encoding="utf-8")
    return tmp_path


def _doctor(koren: Path, capsys) -> str:
    _cli().main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    return capsys.readouterr().out


def test_doctor_upozorni_na_stary_nginx_v_kopii_compose_2026_11_20(koren, capsys):
    (koren / "deploy" / "docker-compose.yml").write_text(
        "name: glucobite\nservices:\n  nginx:\n    image: nginx:1.25-alpine\n", encoding="utf-8")
    out = _doctor(koren, capsys)
    assert "stary obraz nginx:1.25-alpine" in out and "NGINX2Root" in out and "1.30.7" in out


def test_doctor_kopie_ze_vzoru_je_ok_2026_11_20(koren, capsys):
    shutil.copy(_VZOR, koren / "deploy" / "docker-compose.yml")
    out = _doctor(koren, capsys)
    assert "stary obraz" not in out
    assert "je opraveny (NGINX2Root)" in out
