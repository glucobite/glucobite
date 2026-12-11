"""VM kolo 4 (26. 11. 2026, 6b; docs/navody/kolo-4-prikazy-webu-2026-11-26/ZPRAVA-VM.md):

1. nginx prekladal ``glucobite`` jen pri startu => po znovuvytvoreni DB + backendu 502 pro vsechny.
   Vzor i nginx majitele => resolver Dockeru + promenna; doctor hlasi starou kopii, ``--oprav`` ji opravi.
2. ``psql`` v kontejneru DB heslo neoveri => doctor overuje pres backend (``/api/health/live``).
Maketa subprocess (zadny skutecny docker).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent

STARA = """worker_processes auto;
events { worker_connections 1024; }

http {
    include mime.types;
    server {
        location /api/ {
            proxy_pass http://glucobite:8765;
        }
        location = /api/v1/auth/verify-email {
            proxy_pass http://glucobite:8765;
        }
        # proxy_pass http://glucobite:8765;
    }
}
"""


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_k4n", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc: int = 0, out: str = ""):
        self.returncode = rc
        self.stdout = out


_NGINX_MAJITELE = _REPO / "nginx" / "nginx.conf"


@pytest.mark.parametrize("soubor", [
    _DEPLOY / "nginx.example.conf",
    # verejny klon: nginx/nginx.conf neni v exportu (generalka Sestavy 1.0.0, 8. 12. 2026)
    pytest.param(_NGINX_MAJITELE, marks=pytest.mark.skipif(
        not _NGINX_MAJITELE.is_file(), reason="verejny klon: nginx/nginx.conf neni v exportu")),
])
def test_vzor_i_nginx_majitele_prekladaji_prubezne(soubor):
    cli = _cli()
    t = soubor.read_text(encoding="utf-8")
    assert cli.nginx_backend_staticky(t) == 0
    assert "resolver 127.0.0.11" in t
    assert "map $host $gb_backend" in t
    assert t.count("proxy_pass http://$gb_backend;") >= 4
    assert t.count("resolver ") == 1  # nginx: dvojity resolver v http = chyba


def test_prevod_stare_kopie():
    cli = _cli()
    assert cli.nginx_backend_staticky(STARA) == 2  # komentar se nepocita
    novy = cli.nginx_na_dynamicky(STARA)
    assert cli.nginx_backend_staticky(novy) == 0
    assert novy.count("proxy_pass http://$gb_backend;") == 2
    assert "# proxy_pass http://glucobite:8765;" in novy  # komentar beze zmeny
    assert novy.index("resolver 127.0.0.11") < novy.index("include mime.types")
    assert cli.nginx_na_dynamicky(novy) is None  # podruhe neni co menit


def test_existujici_resolver_se_nezdvoji():
    cli = _cli()
    s_resolverem = STARA.replace("    include mime.types;\n",
                                 "    include mime.types;\n    resolver 127.0.0.11 valid=10s ipv6=off;\n")
    novy = cli.nginx_na_dynamicky(s_resolverem)
    assert novy.count("resolver ") == 1
    assert "map $host $gb_backend" in novy


def test_bez_bloku_http_nic_nemeni():
    cli = _cli()
    assert cli.nginx_na_dynamicky("server { location / { proxy_pass http://glucobite:8765; } }\n") is None


def _koren(tmp_path: Path, nginx: str) -> Path:
    (tmp_path / "deploy").mkdir()
    (tmp_path / "deploy" / "nginx.conf").write_text(nginx, encoding="utf-8")
    return tmp_path


def _maketa(monkeypatch, cli, nginx_t_rc=0):
    volani: list[list[str]] = []

    def _run(argv, **kw):
        volani.append(list(argv))
        if argv[-2:] == ["nginx", "-t"]:
            return _R(nginx_t_rc)
        return _R(0)

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    return volani


def test_oprav_po_potvrzeni_zaloha_test_restart(tmp_path, monkeypatch):
    cli = _cli()
    koren = _koren(tmp_path, STARA)
    volani = _maketa(monkeypatch, cli)
    assert cli.oprav_nginx_adresu(koren, vstup=lambda _p: "a") == 0
    assert cli.nginx_backend_staticky((koren / "deploy" / "nginx.conf").read_text(encoding="utf-8")) == 0
    assert list((koren / "deploy").glob("nginx.conf.bak-*"))
    i_test = next(i for i, a in enumerate(volani) if a[-2:] == ["nginx", "-t"])
    i_restart = next(i for i, a in enumerate(volani) if a[-2:] == ["restart", "nginx"])
    assert i_test < i_restart


def test_oprav_nginx_t_selze_vrati_puvodni(tmp_path, monkeypatch):
    cli = _cli()
    koren = _koren(tmp_path, STARA)
    volani = _maketa(monkeypatch, cli, nginx_t_rc=1)
    assert cli.oprav_nginx_adresu(koren, vstup=lambda _p: "a") == 2
    assert (koren / "deploy" / "nginx.conf").read_text(encoding="utf-8") == STARA
    assert not any(a[-2:] == ["restart", "nginx"] for a in volani)


def test_oprav_odmitnuto_nic_nemeni(tmp_path, monkeypatch):
    cli = _cli()
    koren = _koren(tmp_path, STARA)
    volani = _maketa(monkeypatch, cli)
    assert cli.oprav_nginx_adresu(koren, vstup=lambda _p: "n") == 3
    assert (koren / "deploy" / "nginx.conf").read_text(encoding="utf-8") == STARA
    assert volani == []


def test_doctor_hlasi_starou_kopii(tmp_path):
    cli = _cli()
    z = cli.Zprava()
    cli._nginx_adresa_backendu(z, _koren(tmp_path, STARA))
    assert z.pozor == 1


@pytest.mark.parametrize("vystup,chyby,pozor", [("200", 0, 0), ("503", 1, 0), ("", 0, 1)])
def test_doctor_db_pres_backend(tmp_path, monkeypatch, vystup, chyby, pozor):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kw: _R(0, vystup + "\n"))
    z = cli.Zprava()
    cli._backend_databaze(z, tmp_path, pokusu=1)
    assert (z.chyby, z.pozor) == (chyby, pozor)


def test_update_po_up_restartuje_nginx_jen_u_stare_kopie(tmp_path, monkeypatch):
    cli = _cli()
    koren = _koren(tmp_path, STARA)
    volani = _maketa(monkeypatch, cli)
    cli._nginx_po_up(koren)
    assert any(a[-2:] == ["restart", "nginx"] for a in volani)
    volani.clear()
    (koren / "deploy" / "nginx.conf").write_text(cli.nginx_na_dynamicky(STARA), encoding="utf-8")
    cli._nginx_po_up(koren)
    assert volani == []


# ---------------------------------------------------------------- VM opravy kola 4 (26. 11. 2026, 3b / 2b / 3c)
def test_spatne_heslo_pozna_z_logu(tmp_path, monkeypatch):
    cli = _cli()

    def _run(argv, **kw):
        if "logs" in argv:
            return _R(0, '{"error": "password authentication failed for user \\"glucobite\\""}\n')
        return _R(1, "")  # backend neodpovida (restartuje se)

    monkeypatch.setattr(cli.subprocess, "run", _run)
    z = cli.Zprava()
    cli._backend_databaze(z, tmp_path, pokusu=1)
    assert (z.chyby, z.pozor) == (1, 0)


def test_neodpovida_bez_hesla_v_logu_jen_pozor(tmp_path, monkeypatch):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kw: _R(0, "ok\n") if "logs" in argv else _R(1))
    z = cli.Zprava()
    cli._backend_databaze(z, tmp_path, pokusu=1)
    assert (z.chyby, z.pozor) == (0, 1)


def test_oprav_vypise_vysledek_nginx_t(tmp_path, monkeypatch, capsys):
    cli = _cli()
    koren = _koren(tmp_path, STARA)
    _maketa(monkeypatch, cli)
    assert cli.oprav_nginx_adresu(koren, vstup=lambda _p: "a") == 0
    assert "OK nginx -t: konfigurace v poradku" in capsys.readouterr().out


@pytest.mark.parametrize("stav,cekane", [("exited", "je zastaveny - spust"), ("restarting", "pada ve smycce")])
def test_rada_podle_stavu_kontejneru(stav, cekane, capsys):
    cli = _cli()
    z = cli.Zprava()
    cli.vyhodnot_kontejnery(z, {"glucobite": (stav, "Exited (0)"), "glucobite_db": ("running", "Up"),
                                "nginx": ("running", "Up")})
    out = capsys.readouterr().out
    assert cekane in out
