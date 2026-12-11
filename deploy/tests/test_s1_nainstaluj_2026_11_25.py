"""S1 (majitel 25. 11. 2026: "udelejme to ted"; S4 "pres S1 ano"): ``deploy/glucobite.py nainstaluj`` = krok 5
navodu serveru jednim prikazem; na konci INSTALACNI KOD prvniho spravce (S4 - bez rucniho grep v logu).

Maketa subprocess (zadny skutecny docker); doctor nahrazen (vlastni testy ma jinde).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent
ADRESA = "glucobite.tail0000.ts.net"
KOD = "AB2C-DE3F-GH4J-KL5M"
LOG = ('glucobite-1  | {"event": "seed.first_admin_setup_token", "setup_kod": "ZZZZ-ZZZZ-ZZZZ-ZZZZ"}\n'
       f'glucobite-1  | {{"event": "seed.first_admin_setup_token", "setup_kod": "{KOD}"}}\n')


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_s1", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc=0, out=""):
        self.returncode, self.stdout, self.stderr = rc, out, ""


def _koren(tmp_path: Path) -> Path:
    (tmp_path / "deploy").mkdir()
    for f in (".env.example", "deploy/docker-compose.example.yml", "deploy/nginx.example.conf"):
        (tmp_path / f).write_bytes((_REPO / f).read_bytes())
    return tmp_path


def _maketa(monkeypatch, cli, log=LOG, selze=lambda a: False, bezi="glucobite\nglucobite_db\nnginx\n"):
    volani: list[list[str]] = []

    def _run(argv, **kw):
        volani.append(list(argv))
        if selze(argv):
            return _R(1)
        if "logs" in argv:
            return _R(0, log)
        if argv[-1:] == ["current"]:
            return _R(0, "0109 (head)\n")
        if "ps" in argv and "--services" in argv:
            return _R(0, bezi)
        if "python" in argv:
            return _R(0, "1\n")
        return _R(0, "")

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr(cli, "doctor", lambda koren, bez_dockeru=False: 0)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return volani


def _certy(tmp_path, jmeno="certy"):
    d = tmp_path / jmeno
    d.mkdir()
    for p in ("crt", "key"):
        (d / f"{ADRESA}.{p}").write_text("x", encoding="utf-8")
    return d


def _spust(cli, koren, *extra):
    return cli.main(["--koren", str(koren), "nainstaluj", "--admin-email", "ty@example.org", "--domena", ADRESA, *extra])


def test_cela_instalace_a_kod_na_konci(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    certy = _certy(tmp_path)
    assert _spust(cli, koren, "--cert-dir", str(certy)) == 0
    out = capsys.readouterr().out
    # .env vznikl, s GB_CERT_DIR; klice se nevypisuji
    env = cli.nacti_env(koren / ".env")
    assert env["GB_CERT_DIR"] == str(certy) and env["FIRST_ADMIN_EMAIL"] == "ty@example.org"
    assert env["DATA_ENCRYPTION_KEY"] not in out and env["CREDENTIALS_ENCRYPTION_KEY"] not in out
    assert "HNED ZAZALOHUJ .env" in out
    # nginx.conf jako sed z navodu
    nginx = (koren / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    assert "glucobite.example" not in nginx
    assert f"server_name {ADRESA};" in nginx and f"/etc/letsencrypt/{ADRESA}.crt" in nginx
    assert (koren / "deploy" / "docker-compose.yml").is_file()
    assert (koren / "data").is_dir() and (koren / "logs").is_dir()
    # poradi: build -> chown -> restart -> migrace -> current -> ps -> version-info -> logs
    klic = [" ".join(v) for v in volani]
    i_up = next(i for i, v in enumerate(klic) if v.endswith("up -d --build"))
    i_chown = next(i for i, v in enumerate(klic) if "--entrypoint chown" in v)
    i_mig = next(i for i, v in enumerate(klic) if v.endswith("alembic upgrade head"))
    i_log = next(i for i, v in enumerate(klic) if " logs --no-color" in v)
    assert i_up < i_chown < i_mig < i_log
    assert any(v.startswith("curl ") and f"--resolve {ADRESA}:443:127.0.0.1" in v for v in klic)
    # S4: posledni kod z logu
    assert f"INSTALACNI KOD PRVNIHO SPRAVCE:   {KOD}" in out and "ZZZZ-ZZZZ" not in out
    assert "HOTOVO" in out


def test_znovu_spusteni_nic_neprepise(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    assert _spust(cli, koren) == 0
    env1 = (koren / ".env").read_bytes()
    (koren / "deploy" / "nginx.conf").write_text("# moje\nserver_name " + ADRESA + ";\n", encoding="utf-8")
    capsys.readouterr()
    assert _spust(cli, koren) == 0
    assert (koren / ".env").read_bytes() == env1
    assert (koren / "deploy" / "nginx.conf").read_text(encoding="utf-8").startswith("# moje")
    out = capsys.readouterr().out
    assert ".env uz je - nic neprepisuji" in out and "HNED ZAZALOHUJ" not in out


def test_letsencrypt_bez_cert_dir(tmp_path, monkeypatch):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    assert _spust(cli, koren) == 0
    nginx = (koren / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    assert f"live/{ADRESA}/fullchain.pem" in nginx and "GB_CERT_DIR" not in cli.nacti_env(koren / ".env")


@pytest.mark.parametrize("domena", ["", "glucobite.example", "nas.example.org:8443"])
def test_spatna_adresa_stop_nic_nevznikne(tmp_path, monkeypatch, capsys, domena):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "nainstaluj", "--admin-email", "ty@example.org", "--domena", domena]) == 2
    assert not (koren / ".env").exists() and volani == []


def test_doctor_s_chybou_zastavi_pred_sestavenim(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    monkeypatch.setattr(cli, "doctor", lambda koren, bez_dockeru=False: 1)
    assert _spust(cli, koren) == 1
    assert not any("--build" in v for v in volani)
    assert "doctor nasel CHYBU" in capsys.readouterr().out


def test_jiny_gb_cert_dir_stop(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    c1, c2 = _certy(tmp_path), _certy(tmp_path, "jinde")
    assert _spust(cli, koren, "--cert-dir", str(c1)) == 0
    assert _spust(cli, koren, "--cert-dir", str(c2)) == 2
    assert f"uz je GB_CERT_DIR={c1}" in capsys.readouterr().out


def test_nebezi_nginx_stop_s_radou(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli, bezi="glucobite\nglucobite_db\n")
    assert _spust(cli, koren, "--cert-dir", str(_certy(tmp_path))) == 1
    out = capsys.readouterr().out
    assert "nebezi sluzby: nginx" in out and f"{ADRESA}.crt" in out


def test_bez_kodu_v_logu_rada(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli, log="nic\n")
    assert _spust(cli, koren) == 0
    assert "spravce uz existuje" in capsys.readouterr().out


def test_jen_ukaz_nic_nespusti(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nic se nemelo spustit"))
    assert _spust(cli, koren, "--jen-ukaz") == 0
    assert not (koren / ".env").exists() and "JEN UKAZKA" in capsys.readouterr().out


def test_kod_z_logu_parser():
    cli = _cli()
    assert cli.posledni_instalacni_kod("setup_kod=AAAA-BBBB-CCCC-DDDD x\nsetup_kod='EEEE-FFFF-GGGG-HHHH'") == "EEEE-FFFF-GGGG-HHHH"
    assert cli.posledni_instalacni_kod("nic") is None


# ------------------------------------------------------------------ opravy po VM 25. 11. 2026
def test_kod_jen_z_logu_po_restartu(tmp_path, monkeypatch):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert _spust(cli, koren) == 0
    klic = [" ".join(v) for v in volani]
    i_restart = next(i for i, v in enumerate(klic) if v.endswith("restart glucobite"))
    logy = [i for i, v in enumerate(volani) if "logs" in v]
    assert logy and all("--since" in volani[i] for i in logy)
    assert all(i > i_restart for i in logy)


def test_chybejici_certifikat_stop_pred_sestavenim(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    prazdna = tmp_path / "certy"
    prazdna.mkdir()
    assert _spust(cli, koren, "--cert-dir", str(prazdna)) == 2
    assert not any("--build" in v for v in volani)
    assert f"chybi {ADRESA}.crt a {ADRESA}.key" in capsys.readouterr().out


def test_glucobite_example_org_neni_zastupna(tmp_path, monkeypatch):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    assert cli.je_zastupna_domena("glucobite.example") and cli.je_zastupna_domena("glucobite.example:8443")
    assert not cli.je_zastupna_domena("glucobite.example.org")
    assert cli.main(["--koren", str(koren), "nainstaluj", "--admin-email", "ty@example.org",
                     "--domena", "glucobite.example.org"]) == 0


def test_https_vlastnorucni_certifikat_jina_hlaska(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    puvodni = cli.subprocess.run
    monkeypatch.setattr(cli.subprocess, "run",
                        lambda argv, **kw: _R(60) if argv[:1] == ["curl"] else puvodni(argv, **kw))
    assert _spust(cli, koren) == 0
    out = capsys.readouterr().out
    assert "HTTPS bezi, ale certifikatu tenhle server neveri" in out and "telefon se nepripoji" not in out


def test_off_contact_tip(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    assert _spust(cli, koren) == 0
    assert "OFF_CONTACT" in capsys.readouterr().out


# ------------------------------------------------------------------ web 14. kolo (25. 11. 2026)
def test_14_vyzva_k_zaloze_env_i_po_stopu_certifikatu(tmp_path, monkeypatch, capsys):
    """4.1: .env vznikl, pak STOP (chybi certifikat) => vyzva HNED ZAZALOHUJ uz byla vypsana."""
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    prazdna = tmp_path / "certy"
    prazdna.mkdir()
    assert _spust(cli, koren, "--cert-dir", str(prazdna)) == 2
    out = capsys.readouterr().out
    assert (koren / ".env").exists()
    assert out.index("HNED ZAZALOHUJ .env") < out.index("STOP: v ")


def test_14_dalsi_beh_pripomene_zalohu_env(tmp_path, monkeypatch, capsys):
    koren = _koren(tmp_path)
    cli = _cli()
    _maketa(monkeypatch, cli)
    prazdna = tmp_path / "certy"
    prazdna.mkdir()
    _spust(cli, koren, "--cert-dir", str(prazdna))
    capsys.readouterr()
    _spust(cli, koren, "--cert-dir", str(prazdna))
    out = capsys.readouterr().out
    assert "Pripominka: .env musi byt zazalohovany MIMO server" in out


def test_14_bez_removeprefix_python_38():
    """4.2: install / nainstaluj bez str.removeprefix (Python 3.9) - Synology DSM ma 3.8."""
    t = (_DEPLOY / "glucobite.py").read_text(encoding="ascii")
    assert ".removeprefix(" not in t
    cli = _cli()
    assert cli._bez_schematu(" https://glucobite.tail0000.ts.net/ ") == "glucobite.tail0000.ts.net"
    assert cli._bez_schematu("http://a.b") == "a.b"
    assert cli._bez_schematu("a.b") == "a.b"
