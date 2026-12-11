"""N8 / N9 (run7, 4. 11. 2026) - pomocnik deploy/glucobite.py a vzor compose.

Modelova situace: cizi clovek si postavi server podle deploy/README.md.
  * Kdyby install vypsal klic na obrazovku, skonci v historii terminalu / screenshotu.
  * Kdyby install podruhe prepsal .env, nove sifrovaci klice => vsechna zasifrovana
    data (prihlaseni k senzorum, dokumenty) by byla necitelna.
  * Kdyby doctor jen rekl "chyba" bez duvodu, clovek nevi, co delat (DK11).
  * N9: compose mountoval ../nginx/... - v cistem klonu neexistuje, Docker vyrobil
    prazdnou slozku a nginx padal ve smycce.

dnes spadne (deploy/glucobite.py neexistuje, compose ma ../nginx/) -> po oprave projde.
Bezi ve vyvojovem repu i ve verejnem exportu (jen standardni knihovna + pytest).
"""
from __future__ import annotations

import base64
import importlib.util
import re
import shutil
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    return tmp_path


def _install(cli, koren: Path, capsys) -> tuple[int, str]:
    kod = cli.main(["--koren", str(koren), "install", "--admin-email", "spravce@example.org",
                    "--domena", "server.example.org"])
    return kod, capsys.readouterr().out


def test_install_vyrobi_env_bez_zastupnych_hodnot_2026_11_04(koren, capsys):
    cli = _cli()
    kod, _ = _install(cli, koren, capsys)
    assert kod == 0
    env = cli.nacti_env(koren / ".env")
    assert not [k for k, v in env.items() if "CHANGE_ME" in v]
    heslo = re.search(r"://[^:]+:([^@]*)@", env["DATABASE_URL"]).group(1)
    assert heslo == env["DB_PASSWORD"] and len(heslo) >= 32
    for k in ("CREDENTIALS_ENCRYPTION_KEY", "DATA_ENCRYPTION_KEY"):
        assert len(base64.urlsafe_b64decode(env[k])) == 32, k
    assert env["ADMIN_PASSWORD"] == ""
    assert env["FIRST_ADMIN_EMAIL"] == "spravce@example.org"
    assert env["PUBLIC_BASE_URL"] == "https://server.example.org"
    assert len(env["JWT_SECRET_KEY"]) >= 64


def test_install_nikdy_nevypise_tajemstvi_2026_11_04(koren, capsys):
    cli = _cli()
    _, out = _install(cli, koren, capsys)
    env = cli.nacti_env(koren / ".env")
    for k in ("DB_PASSWORD", "JWT_SECRET_KEY", "STATUS_API_KEY", "ADMIN_DASHBOARD_SERVICE_KEY",
              "CREDENTIALS_ENCRYPTION_KEY", "DATA_ENCRYPTION_KEY"):
        assert env[k] and env[k] not in out, f"{k} je na obrazovce"


def test_install_nikdy_neprepise_existujici_env_2026_11_04(koren, capsys):
    cli = _cli()
    _install(cli, koren, capsys)
    pred = (koren / ".env").read_bytes()
    kod, out = _install(cli, koren, capsys)
    assert kod == 2 and "STOP" in out and "sifrovaci" in out
    assert (koren / ".env").read_bytes() == pred


@pytest.mark.parametrize("domena", ["", "glucobite.example", "https://glucobite.example/"])
def test_install_odmitne_zastupnou_domenu_2026_11_04(koren, capsys, domena):
    kod = _cli().main(["--koren", str(koren), "install", "--admin-email", "a@example.org", "--domena", domena])
    assert kod == 2 and not (koren / ".env").exists()


def test_doctor_na_prazdnem_stroji_rekne_proc_2026_11_04(tmp_path, capsys):
    kod = _cli().main(["--koren", str(tmp_path), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert kod == 1
    bloky = [b for b in out.split("\n") if b.startswith("CHYBA")]
    assert bloky, out
    # kazda CHYBA ma hned pod sebou radek "proc:"
    radky = out.splitlines()
    for i, r in enumerate(radky):
        if r.startswith("CHYBA"):
            assert radky[i + 1].strip().startswith("proc:"), r


def test_doctor_po_instalaci_bez_chyb_a_bez_hodnot_2026_11_04(koren, capsys):
    cli = _cli()
    _install(cli, koren, capsys)
    dep = koren / "deploy"
    (dep / "nginx" / "public").mkdir(parents=True)
    (dep / "docker-compose.yml").write_text("x", encoding="utf-8")
    (dep / "nginx.conf").write_text("server_name server.example.org;", encoding="utf-8")
    for f in ("nginx/security_headers.conf", "nginx/public/reset-password.html"):
        (dep / f).write_text("x", encoding="utf-8")
    kod = cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert kod == 0, out
    env = cli.nacti_env(koren / ".env")
    for k in ("DB_PASSWORD", "JWT_SECRET_KEY", "CREDENTIALS_ENCRYPTION_KEY"):
        assert env[k] not in out


def test_doctor_pozna_nesouhlas_hesla_databaze_2026_11_04(koren, capsys):
    cli = _cli()
    _install(cli, koren, capsys)
    p = koren / ".env"
    p.write_text(re.sub(r"^DB_PASSWORD=.*$", "DB_PASSWORD=" + "a" * 32, p.read_text(encoding="utf-8"), flags=re.M),
                 encoding="utf-8")
    cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert "DATABASE_URL se neshoduje" in out and "a" * 32 not in out


def test_dohled_klic_zapise_bez_vypisu_a_neprepise_2026_11_04(koren, capsys, monkeypatch):
    cli = _cli()
    # R8-A1: na Linuxu bez roota by test volal skutecne `sudo chown` - chown je tu jen napodobeny
    monkeypatch.setattr(cli, "_chown", lambda *a, **k: None)
    _install(cli, koren, capsys)
    assert cli.main(["--koren", str(koren), "dohled-klic"]) == 0
    out = capsys.readouterr().out
    klic = cli.nacti_env(koren / ".env")["ADMIN_DASHBOARD_SERVICE_KEY"]
    assert (koren / "deploy" / "dohled-secrets" / "service-key").read_text(encoding="utf-8").strip() == klic
    assert klic not in out
    assert cli.main(["--koren", str(koren), "dohled-klic"]) == 2


@pytest.mark.parametrize("cislo", [22, 30])  # EINVAL (rootless / LXC), EROFS
def test_r8_a1_dohled_klic_chown_oserror_bez_tracebacku_2026_11_06(koren, capsys, monkeypatch, cislo):
    """R8-A1: os.chown umi i EINVAL / EROFS (ne jen PermissionError) => dřív traceback po zapisu klice."""
    cli = _cli()
    _install(cli, koren, capsys)

    def _chown(*a, **k):
        raise OSError(cislo, "napodobena chyba chown")

    monkeypatch.setattr(cli, "_chown", _chown)
    monkeypatch.setattr(cli, "JE_POSIX", True)
    monkeypatch.setattr(cli, "_skupina_hostitele", lambda koren: 1000)
    monkeypatch.setattr(cli.shutil, "which", lambda prog: (_ for _ in ()).throw(AssertionError("sudo nevolat")))
    kod = cli.main(["--koren", str(koren), "dohled-klic"])
    out = capsys.readouterr().out
    assert kod == 3, out
    assert "POZOR" in out and "sudo chown 10001" in out
    klic = cli.nacti_env(koren / ".env")["ADMIN_DASHBOARD_SERVICE_KEY"]
    assert klic not in out


# --- vzor compose (N9) --------------------------------------------------------
def _compose() -> str:
    return (_DEPLOY / "docker-compose.example.yml").read_text(encoding="utf-8")


def test_compose_nemountuje_cesty_mimo_verejny_strom_2026_11_04():
    t = _compose()
    mounty = re.findall(r"^\s*-\s*(\S+?):/", t, flags=re.M)
    assert not [m for m in mounty if m.startswith("../nginx")], "v cistem klonu neexistuje - nginx padal (N9)"
    for zdroj in re.findall(r"^\s*-\s*\./(nginx/[^:]+):", t, flags=re.M):
        verejne = _DEPLOY / zdroj
        vyvojove = _REPO / zdroj  # ve vyvojovem repu lezi v nginx/ (export je premapuje do deploy/nginx/)
        assert verejne.exists() or vyvojove.exists(), zdroj


def test_compose_dohled_jen_profil_a_jen_loopback_2026_11_04():
    t = _compose()
    blok = t.split("\n  dohled:", 1)[1].split("\nvolumes:", 1)[0]
    assert "profiles: [dohled]" in blok
    assert '"127.0.0.1:8876:8876"' in blok
    assert "read_only: true" in blok and "cap_drop: [ALL]" in blok


def test_assetlinks_vzor_je_platny_json_se_zastupnym_otiskem_2026_11_04():
    import json
    data = json.loads((_DEPLOY / "assetlinks.json.template").read_text(encoding="utf-8"))
    otisky = data[0]["target"]["sha256_cert_fingerprints"]
    assert otisky and all("CHANGE_ME" in o for o in otisky)
    # RUN9-APP-ID varianta D: vzor nesmi nabizet ID autora; ID = app.glucobite.k + 12 hex otisku
    assert data[0]["target"]["package_name"] != "com.glucobite.mobile"
    assert data[0]["target"]["package_name"].startswith("app.glucobite.k")
