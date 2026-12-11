"""VM 20. 11. 2026 (docs/navody/apk-sestaveni/vm-zkousky/PRO-AGENTA-navrat-a-neoverene-2026-11-20.md) -
tri chyby navratu po ``deploy/glucobite.py update``:

1. ``update --jen-ukaz`` nevypsal postup navratu (jen pri chybe) => vypsat ho i v ukazce a po uspechu;
2. navrat ``git checkout <hash>`` nechal odpojeny HEAD => dalsi ``update`` STOP s matouci hlaskou o
   ``update --verze`` => navrat pres ``git reset --keep <hash>`` (overeno ve VM, bod 1f) a srozumitelnejsi STOP;
3. navrat nevratil dohled (zustal na nove verzi) => s ``--dohled`` schovat i ``glucobite-dohled:latest``
   jako ``pred-aktualizaci`` a v navratu ho vratit.

Porad plati: nic se samo nevraci, zadna automaticka obnova databaze (vedome clovek), zadne
``alembic downgrade`` ani ``restore.sh``, nikdy ``down -v`` / ``prune``.
Dnes spadne -> po oprave projde. Maketa subprocess (zadny skutecny docker / git).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_navrat", _DEPLOY / "glucobite.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _R:
    def __init__(self, rc: int = 0, out: str = ""):
        self.returncode = rc
        self.stdout = out


@pytest.fixture()
def koren(tmp_path: Path) -> Path:
    (tmp_path / ".env").write_text("VYMYSLENE=1\n", encoding="utf-8")
    (tmp_path / "deploy" / "stehovani").mkdir(parents=True)
    (tmp_path / "deploy" / "docker-compose.yml").write_text("services: {}\n", encoding="utf-8")
    (tmp_path / "deploy" / "stehovani" / "zaloha.sh").write_text("#!/usr/bin/env bash\n", encoding="utf-8")
    return tmp_path


def _maketa(monkeypatch, cli, selze=lambda argv: False):
    volani: list[list[str]] = []

    def _stdout(argv):
        if argv[:2] == ["git", "rev-parse"]:
            return "abc123def4567890\n"
        if "python" in argv:
            return "1\n"
        return ""

    def _run(argv, **kw):
        volani.append(list(argv))
        return _R(1 if selze(argv) else 0, _stdout(argv))

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return volani


_NIKDY = ("down", "prune", "-v", "downgrade", "restore.sh")


def _nic_nebezpecneho(volani):
    for a in volani:
        for k in _NIKDY:
            assert k not in a, (k, a)


# ------------------------------------------------------------------ 1) postup navratu i bez chyby
def test_jen_ukaz_vypise_postup_navratu_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "update", "--dohled", "--jen-ukaz"]) == 0
    out = capsys.readouterr().out
    assert "JAK SE VRATIT" in out
    assert "git reset --keep <soucasna-verze>" in out
    assert "docker tag glucobite-glucobite:pred-aktualizaci glucobite-glucobite:latest" in out
    assert "docker tag glucobite-dohled:pred-aktualizaci glucobite-dohled:latest" in out
    assert "--profile dohled up -d --no-build" in out
    assert "ZALOHU databaze" in out  # navrat databaze = vedome obnova zalohy clovekem


def test_uspesna_aktualizace_vypise_postup_navratu_s_hashem_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    out = capsys.readouterr().out
    assert "Aktualizace hotova" in out
    assert "JAK SE VRATIT" in out and "git reset --keep abc123def4567890" in out
    # jen vypise - sam nic nevraci
    assert not any(a[:2] == ["git", "reset"] for a in volani)
    assert ["docker", "tag", "glucobite-glucobite:pred-aktualizaci", "glucobite-glucobite:latest"] not in volani
    _nic_nebezpecneho(volani)


# ------------------------------------------------------------------ 2) navrat nenecha odpojeny HEAD
def test_navrat_pres_reset_keep_ne_checkout_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: a[-1:] == ["build"])
    assert cli.main(["--koren", str(koren), "update"]) == 1
    out = capsys.readouterr().out
    assert "git reset --keep abc123def4567890" in out
    assert "git checkout abc123def4567890" not in out
    assert "dalsi aktualizace pak zase normalne" in out


def test_stop_odpojeny_head_zminuje_navrat_a_git_checkout_main_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, selze=lambda a: a[:2] == ["git", "symbolic-ref"])
    assert cli.main(["--koren", str(koren), "update"]) == 2
    assert volani == [["git", "status", "--porcelain", "--untracked-files=no"],
                      ["git", "symbolic-ref", "-q", "HEAD"]]
    out = capsys.readouterr().out
    assert "navratu" in out and "git checkout main" in out
    assert "po minule 'update --verze'" not in out  # stara matouci hlaska
    assert "update --verze <znacka>" in out and "Nic jsem nezmenil" in out


# ------------------------------------------------------------------ 3) dohled se vraci taky
def test_update_dohled_schova_i_obraz_dohledu_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    zal_b = ["docker", "tag", "glucobite-glucobite:latest", "glucobite-glucobite:pred-aktualizaci"]
    zal_d = ["docker", "tag", "glucobite-dohled:latest", "glucobite-dohled:pred-aktualizaci"]
    assert zal_b in volani and zal_d in volani
    assert volani.index(zal_d) < volani.index(["git", "pull", "--ff-only"])  # pred novym kodem
    out = capsys.readouterr().out
    assert "docker tag glucobite-dohled:pred-aktualizaci glucobite-dohled:latest" in out
    assert "docker image rm glucobite-glucobite:pred-aktualizaci glucobite-dohled:pred-aktualizaci" in out
    _nic_nebezpecneho(volani)


def test_navrat_po_chybe_vrati_i_dohled_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: "python" in a)
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 1
    out = capsys.readouterr().out
    assert "docker tag glucobite-dohled:pred-aktualizaci glucobite-dohled:latest" in out


def test_bez_dohledu_se_obraz_dohledu_neresi_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    # Sestava 1.0.0 (VM 7. 12. 2026): smi se jen ZEPTAT, jestli obraz dohledu existuje (image inspect);
    # bez --dohled a bez terminalu se dohled neschovava, nestavi ani nespousti.
    dotcene = [a for a in volani if "glucobite-dohled:latest" in " ".join(a)]
    assert all(a[:3] == ["docker", "image", "inspect"] for a in dotcene)
    assert not any("--profile" in a and "dohled" in a for a in volani)
    out = capsys.readouterr().out
    assert "docker tag glucobite-dohled" not in out


def test_obraz_dohledu_chybi_jen_upozorni_a_pokracuje_2026_11_20(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: a[:3] == ["docker", "tag", "glucobite-dohled:latest"])
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    out = capsys.readouterr().out
    assert "POZOR: obraz glucobite-dohled:latest nejde schovat" in out and "Aktualizace hotova" in out
    assert "docker tag glucobite-dohled:pred-aktualizaci" not in out  # neexistujici obraz neradit
    assert "dohled zustane na nove verzi" in out
