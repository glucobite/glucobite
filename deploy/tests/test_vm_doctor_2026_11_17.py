"""VM 16. 11. 2026 (BACKLOG "Nalezy z auditu serveru ve VM" body 1 a 6) - doctor kontroluje vic.

  * cesta, kde ma byt soubor, je SLOZKA (Docker ji vyrobil, nginx pada "Is a directory") => CHYBA;
  * prazdny DATA_ENCRYPTION_KEY => POZOR s vysvetlenim, z ceho se pseudonymy berou (bez hodnot);
  * volne misto na disku, platnost TLS certifikatu, bezici kontejnery.
Jen standardni knihovna + pytest (bezi i ve verejnem exportu).
"""
from __future__ import annotations

import importlib.util
import re
import shutil
import time
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_vm", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    cli = _cli()
    assert cli.main(["--koren", str(tmp_path), "install", "--admin-email", "spravce@example.org",
                     "--domena", "server.example.org"]) == 0
    dep = tmp_path / "deploy"
    (dep / "nginx" / "public").mkdir(parents=True)
    (dep / "docker-compose.yml").write_text("name: glucobite\n", encoding="utf-8")
    (dep / "nginx.conf").write_text("server_name server.example.org;\n", encoding="utf-8")
    for f in ("nginx/security_headers.conf", "nginx/public/reset-password.html"):
        (dep / f).write_text("x", encoding="utf-8")
    return tmp_path


def _doctor(cli, koren: Path, capsys) -> tuple[int, str]:
    kod = cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    return kod, capsys.readouterr().out


def _set_env(koren: Path, klic: str, hodnota: str) -> None:
    p = koren / ".env"
    p.write_text(re.sub(rf"^{klic}=.*$", f"{klic}={hodnota}", p.read_text(encoding="utf-8"), flags=re.M),
                 encoding="utf-8")


# --- slozka misto souboru -----------------------------------------------------------------

@pytest.mark.parametrize("jmeno", ["nginx/security_headers.conf", "nginx/public/reset-password.html"])
def test_slozka_misto_souboru_je_chyba_s_navodem(koren, capsys, jmeno):
    cil = koren / "deploy" / jmeno
    cil.unlink()
    cil.mkdir()
    kod, out = _doctor(_cli(), koren, capsys)
    assert kod == 1
    assert f"deploy/{jmeno} je SLOZKA misto souboru" in out
    assert "Is a directory" in out and "rmdir" in out
    assert f"chybi deploy/{jmeno}" not in out
    assert out.count(f"deploy/{jmeno} je SLOZKA") == 1  # ne dvakrat (pevny seznam + compose)


def test_slozka_v_compose_bind_mountu_je_chyba(koren, capsys):
    """Soukrome repo: compose mountuje ../nginx/security_headers.conf, ktery neexistoval."""
    (koren / "nginx" / "security_headers.conf").mkdir(parents=True)
    (koren / "deploy" / "docker-compose.yml").write_text(
        "name: glucobite\nservices:\n  nginx:\n    volumes:\n"
        "      - ../nginx/security_headers.conf:/etc/nginx/security_headers.conf:ro\n"
        "      - ./nginx/public:/etc/nginx/public:ro\n"
        "      # - ../nginx/x.conf:/etc/nginx/x.conf:ro\n", encoding="utf-8")
    kod, out = _doctor(_cli(), koren, capsys)
    assert kod == 1
    assert "nginx/security_headers.conf je SLOZKA, ale compose ji pripojuje na soubor" in out
    assert "nginx/public je SLOZKA" not in out  # slozka na slozku je v poradku


def test_nginx_conf_jako_slozka(koren, capsys):
    p = koren / "deploy" / "nginx.conf"
    p.unlink()
    p.mkdir()
    kod, out = _doctor(_cli(), koren, capsys)
    assert kod == 1 and "deploy/nginx.conf je SLOZKA misto souboru" in out


# --- DATA_ENCRYPTION_KEY ------------------------------------------------------------------

def test_data_klic_nastaveny_ok_bez_hodnoty(koren, capsys):
    cli = _cli()
    kod, out = _doctor(cli, koren, capsys)
    assert kod == 0, out
    assert "OK     DATA_ENCRYPTION_KEY je nastaveny" in out
    env = cli.nacti_env(koren / ".env")
    for k in ("DATA_ENCRYPTION_KEY", "CREDENTIALS_ENCRYPTION_KEY", "JWT_SECRET_KEY"):
        assert env[k] not in out


def test_prazdny_data_klic_je_pozor_a_rekne_nahradu(koren, capsys):
    cli = _cli()
    env = cli.nacti_env(koren / ".env")
    _set_env(koren, "DATA_ENCRYPTION_KEY", "")
    kod, out = _doctor(cli, koren, capsys)
    assert kod == 0, out  # POZOR, ne CHYBA - server bezi
    assert "POZOR  DATA_ENCRYPTION_KEY je prazdne (pouziva se misto nej CREDENTIALS_ENCRYPTION_KEY: nastaveno)" in out
    assert "pseudonymy" in out
    assert env["CREDENTIALS_ENCRYPTION_KEY"] not in out and env["JWT_SECRET_KEY"] not in out


def test_prazdny_data_i_cred_klic_varuje_pred_jwt(koren, capsys):
    cli = _cli()
    _set_env(koren, "DATA_ENCRYPTION_KEY", "")
    _set_env(koren, "CREDENTIALS_ENCRYPTION_KEY", "")
    _, out = _doctor(cli, koren, capsys)
    assert "DATA_ENCRYPTION_KEY je prazdne a CREDENTIALS_ENCRYPTION_KEY taky" in out
    assert "JWT_SECRET_KEY" in out


# --- disk ---------------------------------------------------------------------------------

def test_verdikt_disku():
    cli = _cli()
    gb = cli.GB
    assert cli.verdikt_disku(int(0.5 * gb), 100 * gb) == "chyba"
    assert cli.verdikt_disku(3 * gb, 100 * gb) == "pozor"
    assert cli.verdikt_disku(8 * gb, 200 * gb) == "pozor"  # pod 10 %
    assert cli.verdikt_disku(50 * gb, 100 * gb) == "ok"


def test_doctor_vypise_volne_misto(koren, capsys):
    _, out = _doctor(_cli(), koren, capsys)
    assert "volne misto pro repo" in out


def test_plny_disk_je_chyba(koren, capsys, monkeypatch):
    cli = _cli()
    monkeypatch.setattr(cli.shutil, "disk_usage",
                        lambda _p: shutil._ntuple_diskusage(100 * cli.GB, 99.8 * cli.GB, int(0.2 * cli.GB)))
    kod, out = _doctor(cli, koren, capsys)
    assert kod == 1 and "CHYBA  volne misto" in out


# --- TLS certifikat -----------------------------------------------------------------------

def test_cesty_certifikatu_bez_komentaru_a_klice():
    cli = _cli()
    text = ("# ssl_certificate /etc/letsencrypt/live/stare/fullchain.pem;\n"
            "ssl_certificate     /etc/letsencrypt/live/server.example.org/fullchain.pem;\n"
            "ssl_certificate_key /etc/letsencrypt/live/server.example.org/privkey.pem;\n")
    assert cli.cesty_certifikatu(text) == ["/etc/letsencrypt/live/server.example.org/fullchain.pem"]


@pytest.mark.parametrize("dny, slovo", [(-1, "CHYBA"), (5, "POZOR"), (60, "OK")])
def test_cert_vysledek(capsys, dny, slovo):
    cli = _cli()
    z = cli.Zprava()
    ted = time.time()
    cli._cert_vysledek(z, "x", ted + dny * 86400 + 3600, ted=ted)
    assert capsys.readouterr().out.startswith(slovo)


def _cert_pem(tmp_path: Path, dni: int) -> Path:
    crypto = pytest.importorskip("cryptography")  # noqa: F841 - jen vyroba testovaciho certifikatu
    from datetime import datetime, timedelta, timezone
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    klic = ec.generate_private_key(ec.SECP256R1())
    jmeno = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "server.example.org")])
    ted = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(jmeno).issuer_name(jmeno)
            .public_key(klic.public_key()).serial_number(1)
            .not_valid_before(ted - timedelta(days=1)).not_valid_after(ted + timedelta(days=dni))
            .sign(klic, hashes.SHA256()))
    cesta = tmp_path / "le" / "live" / "server.example.org" / "fullchain.pem"
    cesta.parent.mkdir(parents=True)
    cesta.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cesta


@pytest.mark.parametrize("dni, slovo", [(90, "OK     TLS certifikat"), (10, "POZOR  TLS certifikat")])
def test_doctor_precte_platnost_certifikatu_z_gb_cert_dir(koren, capsys, monkeypatch, tmp_path, dni, slovo):
    cesta = _cert_pem(tmp_path, dni)
    monkeypatch.setenv("GB_CERT_DIR", str(tmp_path / "le"))
    (koren / "deploy" / "nginx.conf").write_text(
        "server_name server.example.org;\n"
        "ssl_certificate /etc/letsencrypt/live/server.example.org/fullchain.pem;\n"
        "ssl_certificate_key /etc/letsencrypt/live/server.example.org/privkey.pem;\n", encoding="utf-8")
    _, out = _doctor(_cli(), koren, capsys)
    assert slovo in out, out
    assert str(cesta) in out
    assert "privkey" not in out


def test_neznama_platnost_certifikatu_je_pozor_s_prikazem(koren, capsys, monkeypatch, tmp_path):
    cli = _cli()
    monkeypatch.setenv("GB_CERT_DIR", str(tmp_path / "neni"))
    monkeypatch.setattr(cli, "konec_platnosti_z_portu", lambda *a, **k: None)
    (koren / "deploy" / "nginx.conf").write_text(
        "server_name server.example.org;\n"
        "ssl_certificate /etc/letsencrypt/live/server.example.org/fullchain.pem;\n", encoding="utf-8")
    kod, out = _doctor(cli, koren, capsys)
    assert kod == 0
    assert "POZOR  platnost TLS certifikatu" in out and "openssl x509 -enddate" in out


# --- kontejnery ---------------------------------------------------------------------------

def test_stav_kontejneru_a_vyhodnoceni(capsys):
    cli = _cli()
    stav = cli.stav_kontejneru(
        "glucobite\trunning\tUp 2 hours (healthy)\n"
        "glucobite_db\trunning\tUp 2 hours (healthy)\n"
        "nginx\trestarting\tRestarting (1) 5 seconds ago\n"
        "dohled\trunning\tUp 1 hour (unhealthy)\n")
    z = cli.Zprava()
    cli.vyhodnot_kontejnery(z, stav)
    out = capsys.readouterr().out
    assert "OK     kontejner glucobite bezi" in out
    assert "CHYBA  kontejner nginx NEBEZI (stav restarting" in out and "Is a directory" in out
    assert "CHYBA  kontejner dohled bezi, ale je NEZDRAVY" in out
    assert z.chyby == 2


def test_chybejici_kontejner_je_jen_pozor(capsys):
    cli = _cli()
    z = cli.Zprava()
    cli.vyhodnot_kontejnery(z, {})
    assert z.chyby == 0 and z.pozor == 3


def test_projekt_compose_z_name(koren):
    cli = _cli()
    assert cli._projekt_compose(koren) == "glucobite"
