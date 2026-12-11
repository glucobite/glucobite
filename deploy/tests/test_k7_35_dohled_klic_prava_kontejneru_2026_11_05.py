"""K7-35 (RUN8, 5. 11. 2026): klic dohledu musi umet precist kontejner dohledu (UID 10001).

Modelova situace (zkouska na Raspberry Pi 3 B+, 4. 11. 2026, bezny Linux uzivatel):
``python3 deploy/glucobite.py dohled-klic`` zapsal ``service-key`` s pravy 600 pro uzivatele
hostitele. Kontejner dohledu bezi jako UID 10001 (admin-dashboard/Dockerfile ``USER 10001``)
=> soubor neprecte => ``/ready`` = not_ready, dohled je slepy. Pomohlo az rucne
``sudo chown 10001:$(id -g)`` + ``chmod 640``. A ``doctor`` pak padal na PermissionError,
kdyz soubor patril jinemu uzivateli.

Po oprave:
  * dohled-klic nastavi 640 a vlastnika 10001:<skupina uzivatele> (jako root primo, jinak pres sudo);
    kdyz to nejde, NEhlasi OK, ale vypise presne prikazy (kod 3) - nic potichu (DK11);
  * doctor na nectitelnem souboru nespadne (POZOR + proc) a pozna, ze ho kontejner neprecte (CHYBA);
  * rozbal.sh obnovi secrety dohledu tak, aby je kontejner precetl (slozka 755, soubory 10001 / 640);
  * README-dohled.md popisuje prava (ne "chmod 600").
Testy bezi i na Windows: Linuxove chovani (chown, stat) se simuluje.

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
    spec = importlib.util.spec_from_file_location("glucobite_cli_k7_35", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    shutil.copy(_REPO / ".env.example", tmp_path / ".env.example")
    return tmp_path


def _instaluj(cli, koren: Path, capsys) -> str:
    assert cli.main(["--koren", str(koren), "install", "--admin-email", "spravce@example.org",
                     "--domena", "server.example.org"]) == 0
    capsys.readouterr()
    return cli.nacti_env(koren / ".env")["ADMIN_DASHBOARD_SERVICE_KEY"]


@pytest.mark.parametrize("uid,gid,mode,cekam", [
    (1000, 1000, 0o600, False),   # stav ze zkousky na Pi: jen hostitel
    (10001, 1000, 0o640, True),   # oprava: vlastnik = kontejner, skupina = hostitel
    (10001, 1000, 0o040, False),  # vlastnik bez prava cteni
    (1000, 10001, 0o640, True),   # skupina kontejneru
    (1000, 1000, 0o644, True),    # cist muze kazdy (funguje, ale zbytecne siroke)
])
def test_kontejner_precte_2026_11_05(uid, gid, mode, cekam):
    assert _cli()._kontejner_precte(uid, gid, mode) is cekam


def _linux(cli, monkeypatch, *, chown_chyba: bool, sudo: str | None, sudo_rc: int = 0):
    volani: dict[str, list] = {"chown": [], "sudo": []}

    def chown(p, u, g):
        volani["chown"].append((str(p), u, g))
        if chown_chyba:
            raise PermissionError(1, "Operation not permitted")

    def run(args, **kw):
        volani["sudo"].append(list(args))

        class R:
            returncode = sudo_rc
        return R()

    monkeypatch.setattr(cli, "JE_POSIX", True)
    monkeypatch.setattr(cli, "_chown", chown)
    monkeypatch.setattr(cli, "_skupina_hostitele", lambda koren: 1000)
    monkeypatch.setattr(cli.shutil, "which", lambda jmeno: sudo if jmeno == "sudo" else None)
    monkeypatch.setattr(cli.subprocess, "run", run)
    return volani


def test_dohled_klic_jako_root_nastavi_vlastnika_10001_2026_11_05(koren, capsys, monkeypatch):
    cli = _cli()
    klic = _instaluj(cli, koren, capsys)
    volani = _linux(cli, monkeypatch, chown_chyba=False, sudo=None)
    assert cli.main(["--koren", str(koren), "dohled-klic"]) == 0
    out = capsys.readouterr().out
    cil = koren / "deploy" / "dohled-secrets" / "service-key"
    assert volani["chown"] == [(str(cil), 10001, 1000)]
    assert volani["sudo"] == []
    assert "10001" in out and "640" in out and klic not in out


def test_dohled_klic_bez_roota_pouzije_sudo_2026_11_05(koren, capsys, monkeypatch):
    cli = _cli()
    klic = _instaluj(cli, koren, capsys)
    volani = _linux(cli, monkeypatch, chown_chyba=True, sudo="/usr/bin/sudo")
    assert cli.main(["--koren", str(koren), "dohled-klic"]) == 0
    out = capsys.readouterr().out
    cil = koren / "deploy" / "dohled-secrets" / "service-key"
    assert volani["sudo"] == [["sudo", "chown", "10001:1000", str(cil)]]
    assert "sudo" in out and klic not in out


@pytest.mark.parametrize("sudo,rc", [(None, 0), ("/usr/bin/sudo", 1)])
def test_dohled_klic_kdyz_to_nejde_nehlasi_ok_2026_11_05(koren, capsys, monkeypatch, sudo, rc):
    cli = _cli()
    klic = _instaluj(cli, koren, capsys)
    _linux(cli, monkeypatch, chown_chyba=True, sudo=sudo, sudo_rc=rc)
    assert cli.main(["--koren", str(koren), "dohled-klic"]) == 3
    out = capsys.readouterr().out
    assert "POZOR" in out
    assert "sudo chown 10001:$(id -g) deploy/dohled-secrets/service-key" in out
    assert "chmod 640" in out
    assert klic not in out


def test_doctor_nespadne_na_permission_error_2026_11_05(koren, capsys, monkeypatch):
    cli = _cli()
    _instaluj(cli, koren, capsys)
    sk = koren / "deploy" / "dohled-secrets" / "service-key"
    sk.parent.mkdir(parents=True)
    sk.write_text("x\n", encoding="utf-8")
    puvodni = cli.Path.read_text

    def read_text(self, *a, **kw):
        if self.name == "service-key":
            raise PermissionError(13, "Permission denied")
        return puvodni(self, *a, **kw)

    monkeypatch.setattr(cli.Path, "read_text", read_text)
    kod = cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert kod in (0, 1)
    radky = out.splitlines()
    i = next(i for i, r in enumerate(radky) if "service-key" in r and r.startswith("POZOR"))
    assert radky[i + 1].strip().startswith("proc:")


def test_doctor_pozna_ze_kontejner_klic_neprecte_2026_11_05(koren, capsys, monkeypatch):
    cli = _cli()
    _instaluj(cli, koren, capsys)
    sk = koren / "deploy" / "dohled-secrets" / "service-key"
    sk.parent.mkdir(parents=True)
    sk.write_text(cli.nacti_env(koren / ".env")["ADMIN_DASHBOARD_SERVICE_KEY"] + "\n", encoding="utf-8")
    monkeypatch.setattr(cli, "JE_POSIX", True)
    prava = {"service-key": (1000, 1000, 0o600), "dohled-secrets": (1000, 1000, 0o755)}
    monkeypatch.setattr(cli, "_vlastnik_a_prava", lambda p: prava.get(Path(p).name, (1000, 1000, 0o600)))
    cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert "CHYBA  kontejner dohledu (UID 10001) neprecte deploy/dohled-secrets/service-key" in out
    assert "chown 10001:$(id -g)" in out

    prava["service-key"] = (10001, 1000, 0o640)
    cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert "neprecte deploy/dohled-secrets/service-key" not in out
    assert "OK     deploy/dohled-secrets/service-key" in out

    prava["dohled-secrets"] = (1000, 1000, 0o700)
    cli.main(["--koren", str(koren), "doctor", "--bez-dockeru"])
    out = capsys.readouterr().out
    assert "CHYBA  kontejner dohledu (UID 10001) neprecte deploy/dohled-secrets/service-key" in out


def test_rozbal_obnovi_secrety_citelne_pro_kontejner_2026_11_05():
    t = (_DEPLOY / "stehovani" / "rozbal.sh").read_text(encoding="utf-8")
    blok = t.split('if [ -f "$B/dohled.tar" ]; then', 1)[1].split("\nfi\n", 1)[0]
    assert 'chmod 700 "$GB_DASHBOARD_DIR"' not in blok, "kontejner (UID 10001) by do slozky nevlezl"
    assert 'chmod 755 "$GB_DASHBOARD_DIR"' in blok
    assert "10001" in blok and "640" in blok
    assert "varuj" in blok  # kdyz se prava nastavit nepodari => POZOR, ne potichu


def test_readme_dohled_popisuje_prava_pro_kontejner_2026_11_05():
    t = (_DEPLOY / "README-dohled.md").read_text(encoding="utf-8")
    assert "`chmod 600`" not in t
    assert "chown 10001:$(id -g) deploy/dohled-secrets/service-key" in t
    assert "chmod 640 deploy/dohled-secrets/service-key" in t
    assert "10001" in t
