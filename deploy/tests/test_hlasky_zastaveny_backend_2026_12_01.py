"""VM hlasky pomocnika (1. 12. 2026, docs/navody/hlasky-pomocnika-2026-11-27/ZPRAVA.md, bod 3):

u ZASTAVENEHO backendu doctor pod CHYBA radil "rozbiha se? za minutu znovu" - backend se nerozbiha, stoji.
Ted rada odkaze na radek CHYBA (spust backend). Bezici / restartujici / nezjisteny stav => rada beze zmeny.
Maketa subprocess (zadny skutecny docker).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_hlasky", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc: int = 0, out: str = ""):
        self.returncode = rc
        self.stdout = out


@pytest.mark.parametrize("stav,bezi", [
    ({"glucobite": ("exited", "Exited (0)")}, False),
    ({"glucobite": ("created", "Created")}, False),
    ({"glucobite": ("running", "Up 1 minute (health: starting)")}, True),
    ({"glucobite": ("restarting", "Restarting (1)")}, True),
    ({"glucobite_db": ("running", "Up")}, True),
    (None, True),
])
def test_backend_bezi(stav, bezi):
    assert _cli().backend_bezi(stav) is bezi


def _neodpovida(monkeypatch, cli):
    monkeypatch.setattr(cli.subprocess, "run", lambda argv, **kw: _R(0, "ok\n") if "logs" in argv else _R(1))


def test_zastaveny_backend_rada_odkaze_na_chybu(tmp_path, monkeypatch, capsys):
    cli = _cli()
    _neodpovida(monkeypatch, cli)
    z = cli.Zprava()
    cli._backend_databaze(z, tmp_path, pokusu=1, backend_bezi=False)
    out = capsys.readouterr().out
    assert (z.chyby, z.pozor) == (0, 1)
    assert "spojeni backend -> databaze nezjisteno (kontejner glucobite nebezi)" in out
    assert "nejdriv spust backend podle radku CHYBA vyse" in out
    assert "rozbiha se?" not in out


def test_bezici_backend_rada_beze_zmeny(tmp_path, monkeypatch, capsys):
    cli = _cli()
    _neodpovida(monkeypatch, cli)
    z = cli.Zprava()
    cli._backend_databaze(z, tmp_path, pokusu=1)
    assert "rozbiha se? za minutu znovu" in capsys.readouterr().out


def test_spatne_heslo_ma_prednost_i_u_zastaveneho(tmp_path, monkeypatch, capsys):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run",
                        lambda argv, **kw: _R(0, "FATAL: password authentication failed\n") if "logs" in argv else _R(1))
    z = cli.Zprava()
    cli._backend_databaze(z, tmp_path, pokusu=1, backend_bezi=False)
    assert (z.chyby, z.pozor) == (1, 0)
    assert "heslo databaze v .env NESEDI" in capsys.readouterr().out


def test_doctor_predava_stav_kontejneru():
    zdroj = (_DEPLOY / "glucobite.py").read_text(encoding="utf-8")
    assert "stav = _kontejnery(z, koren)" in zdroj
    assert "_backend_databaze(z, koren, pokusu=1, backend_bezi=backend_bezi(stav))" in zdroj
