"""S3 (majitel 25. 11. 2026: "S3 s navratem ano"): ``deploy/glucobite.py ssh-jen-klicem``.

Bezpecnost: bez klice v authorized_keys STOP; jen vlastni soubor v sshd_config.d; sshd -t; pojistka systemd-run
(sama vrati za 5 min) PRED reloadem; potvrzeni z druheho okna; jinak navrat. Maketa sudo (nic skutecneho).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
KLIC = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGx4dnJ0c3VwZXJ0YWpueWtsaWNwcm90ZXN0eQ gb@pc\n"
HLAVNI = "Include /etc/ssh/sshd_config.d/*.conf\nPort 22\n"


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_s3", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc=0, out="", err=""):
        self.returncode, self.stdout, self.stderr = rc, out, err


class _Server:
    """Maketa: sshd -T vraci passwordauthentication podle toho, jestli drop-in existuje."""

    def __init__(self, hesla_po_zmene="no", sshd_t_rc=0, prepise_jiny=False):
        self.dropin = False
        self.volani: list[list[str]] = []
        self.hesla_po_zmene = hesla_po_zmene
        self.sshd_t_rc = sshd_t_rc
        self.prepise_jiny = prepise_jiny

    def run(self, argv, **kw):
        self.volani.append(list(argv))
        a = argv[1:] if argv[:1] == ["sudo"] else argv
        if a[:2] == ["sshd", "-T"]:
            pa = "yes" if (not self.dropin or self.prepise_jiny) else self.hesla_po_zmene
            return _R(0, f"port 22\npasswordauthentication {pa}\nkbdinteractiveauthentication no\n")
        if a[:2] == ["sshd", "-t"]:
            return _R(self.sshd_t_rc, "", "chyba" if self.sshd_t_rc else "")
        if a[:1] == ["cat"]:
            return _R(0, HLAVNI)
        if a[:1] == ["tee"]:
            self.dropin = True
            assert "PasswordAuthentication no" in kw.get("input", "")
            return _R(0, kw.get("input", ""))
        if a[:2] == ["rm", "-f"]:
            self.dropin = False
        return _R(0)


def _priprav(monkeypatch, tmp_path, cli, server, klic=KLIC):
    (tmp_path / ".ssh").mkdir()
    (tmp_path / ".ssh" / "authorized_keys").write_text(klic, encoding="utf-8")
    monkeypatch.setattr(cli, "JE_POSIX", True)
    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", server.run)


def _poradi(server, *hledane):
    txt = [" ".join(v) for v in server.volani]
    return [next(i for i, v in enumerate(txt) if h in v) for h in hledane]


def test_potvrzeno_hotovo_pojistka_pred_reloadem_a_zrusena(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server()
    _priprav(monkeypatch, tmp_path, cli, s)
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: "a", domov=tmp_path, dropin="/x/05.conf") == 0
    i_tee, i_t, i_poj, i_rel = _poradi(s, "tee /x/05.conf", "sshd -t", "systemd-run", "sudo systemctl reload")
    assert i_tee < i_t < i_poj < i_rel  # pojistka je nastavena PRED reloadem
    posledni = " ".join(s.volani[-1])
    assert "systemctl stop glucobite-ssh-navrat.timer" in posledni and s.dropin
    out = capsys.readouterr().out
    assert "HOTOVO: SSH prijima jen klice" in out and "--vratit" in out


@pytest.mark.parametrize("odpoved", ["n", "", "nevim"])
def test_nepotvrzeno_vrati(tmp_path, monkeypatch, capsys, odpoved):
    cli, s = _cli(), _Server()
    _priprav(monkeypatch, tmp_path, cli, s)
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: odpoved, domov=tmp_path, dropin="/x/05.conf") == 3
    assert not s.dropin and "VRACENO" in capsys.readouterr().out


def test_bez_klice_stop_nic_nezmeni(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server()
    _priprav(monkeypatch, tmp_path, cli, s, klic="# zadny klic\n\n")
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: pytest.fail("nemelo se ptat"), domov=tmp_path) == 2
    assert s.volani == [] and "neni zadny klic" in capsys.readouterr().out


def test_uz_vypnuto_nic_nedela(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server()
    s.dropin = True  # sshd -T uz hlasi passwordauthentication no
    _priprav(monkeypatch, tmp_path, cli, s)
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: pytest.fail("nemelo se ptat"), domov=tmp_path) == 0
    assert not any("tee" in v for v in s.volani)
    assert "neni co menit" in capsys.readouterr().out


def test_spatne_nastaveni_sshd_t_smaze_soubor(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server(sshd_t_rc=1)
    _priprav(monkeypatch, tmp_path, cli, s)
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: pytest.fail("nemelo se ptat"), domov=tmp_path) == 2
    assert not s.dropin and not any("systemctl reload" in " ".join(v) for v in s.volani)


def test_jiny_soubor_prebiji_vrati_a_stop(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server(prepise_jiny=True)
    _priprav(monkeypatch, tmp_path, cli, s)
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: pytest.fail("nemelo se ptat"), domov=tmp_path) == 2
    assert not s.dropin and "prebiji" in capsys.readouterr().out


def test_bez_include_stop(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server()
    _priprav(monkeypatch, tmp_path, cli, s)
    orig = s.run
    monkeypatch.setattr(cli.subprocess, "run",
                        lambda argv, **kw: _R(0, "Port 22\n") if argv[1:2] == ["cat"] else orig(argv, **kw))
    assert cli.ssh_jen_klicem(tmp_path, vstup=lambda _p: pytest.fail("nemelo se ptat"), domov=tmp_path) == 2
    assert not s.dropin and "Include" in capsys.readouterr().out


def test_vratit(tmp_path, monkeypatch, capsys):
    cli, s = _cli(), _Server()
    s.dropin = True
    _priprav(monkeypatch, tmp_path, cli, s)
    assert cli.main(["--koren", str(tmp_path), "ssh-jen-klicem", "--vratit"]) == 0
    assert not s.dropin and "vraceno" in capsys.readouterr().out


def test_jen_ukaz_a_pocet_klicu(capsys):
    cli = _cli()
    assert cli.ssh_jen_klicem(Path("."), jen_ukaz=True) == 0
    assert "JEN UKAZKA" in capsys.readouterr().out
    assert cli.pocet_klicu(KLIC + "# komentar\n\n" + 'from="10.0.0.1" ' + KLIC) == 2
    assert cli.pocet_klicu("ssh-rsa kratke\n") == 0
