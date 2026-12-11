"""K7-36 (RUN8, 5. 11. 2026): doctor nesmi hlasit CHYBU kvuli zastupne domene v KOMENTARI nginx.conf.

Modelova situace (zkouska na Raspberry Pi 3 B+, 4. 11. 2026): clovek prepsal vsechny
``glucobite.example`` v deploy/nginx.conf na svou domenu, jak rika README krok 3. Na radku 6
vzoru ale zustal komentar ``# Co si prepis (hledej "glucobite.example"):`` => doctor hlasil
CHYBA a clovek nevedel, co je spatne. Po oprave se komentare (``#`` az do konce radku) nepocitaji;
zastupna domena ve skutecne direktive je dal CHYBA a doctor rekne cislo radku.

dnes spadne -> po oprave projde.
"""
from __future__ import annotations

import importlib.util
import shutil
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_k7_36", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    dep = tmp_path / "deploy"
    (dep / "nginx" / "public").mkdir(parents=True)
    (dep / "docker-compose.yml").write_text("x", encoding="utf-8")
    for f in ("nginx/security_headers.conf", "nginx/public/reset-password.html"):
        (dep / f).write_text("x", encoding="utf-8")
    return tmp_path


def _doctor(cli, koren: Path, capsys, nginx: str) -> tuple[int, str]:
    (koren / "deploy" / "nginx.conf").write_text(nginx, encoding="utf-8")
    kod = cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    return kod, capsys.readouterr().out


def _priprav(cli, koren: Path, capsys) -> None:
    assert cli.main(["--koren", str(koren), "install", "--admin-email", "spravce@example.org",
                     "--domena", "server.example.org"]) == 0
    capsys.readouterr()


def test_vzor_s_prepsanou_domenou_bez_chyby_2026_11_05(koren, capsys):
    """Presne postup README krok 3: v kopii vzoru se prepisou jen direktivy, komentar zustane."""
    cli = _cli()
    _priprav(cli, koren, capsys)
    radky = []
    for r in (_DEPLOY / "nginx.example.conf").read_text(encoding="utf-8").splitlines():
        if not r.lstrip().startswith("#"):
            r = r.replace("glucobite.example", "server.example.org")
        radky.append(r)
    text = "\n".join(radky) + "\n"
    assert "glucobite.example" in text  # komentar ze vzoru zustal (jako na Pi)
    kod, out = _doctor(cli, koren, capsys, text)
    assert "zastupna domena" not in out, out
    assert "OK     deploy/nginx.conf ma tvou domenu" in out
    assert kod == 0, out


def test_komentar_za_direktivou_se_nepocita_2026_11_05(koren, capsys):
    cli = _cli()
    _priprav(cli, koren, capsys)
    kod, out = _doctor(cli, koren, capsys, "server_name server.example.org;  # drive glucobite.example\n")
    assert "zastupna domena" not in out and kod == 0, out


@pytest.mark.parametrize("text,radek", [
    ("# hlavicka\nserver_name glucobite.example;\n", 2),
    ("server_name a.org;\n  ssl_certificate /etc/letsencrypt/live/glucobite.example/fullchain.pem;\n", 2),
])
def test_zastupna_domena_v_direktive_je_dal_chyba_s_radkem_2026_11_05(koren, capsys, text, radek):
    cli = _cli()
    _priprav(cli, koren, capsys)
    kod, out = _doctor(cli, koren, capsys, text)
    assert kod == 1
    assert "CHYBA  v deploy/nginx.conf zustala zastupna domena glucobite.example" in out
    assert f"radek {radek}" in out


def test_mriz_v_uvozovkach_neni_komentar_2026_11_05(koren, capsys):
    cli = _cli()
    _priprav(cli, koren, capsys)
    kod, out = _doctor(cli, koren, capsys, 'add_header X-A "a#b";\nserver_name glucobite.example;\n')
    assert kod == 1 and "radek 2" in out
