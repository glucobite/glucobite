"""P2 (RUN9b, 10. 11. 2026) - deploy/glucobite.py ``backup`` a ``update`` pro verejne rozlozeni instalace.

* ``backup`` = jen obal nad ``deploy/stehovani/zaloha.sh`` (jedina implementace zalohy: databaze + data/,
  kontrola citelnosti, prava 600) - spusti ho z korene repa s GB_ROOT; chyba zalohy = chyba prikazu.
* ``update`` = zpusob A z docs/self-host/NAVOD-SESTAVENI-NA-PC.md: zaloha -> obraz ``pred-aktualizaci``
  -> git (tag nebo pull --ff-only) -> build -> up -d -> alembic upgrade head -> version-info. Pred
  zalohou nic nemeni, pri chybe nic samo nevraci (navrat databaze = vedome obnova zalohy), jen vypise
  presny postup navratu. Nikdy ``down -v`` ani ``prune``.

dnes spadne (prikazy neexistuji) -> po oprave projde. Jen standardni knihovna + pytest, maketa
subprocess (zadny skutecny docker / git).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
_REPO = _DEPLOY.parent


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_p2", _DEPLOY / "glucobite.py")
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


def _maketa(monkeypatch, cli, selze=lambda argv: False, stdout=lambda argv: ""):
    volani: list[tuple[list[str], dict]] = []

    def _run(argv, **kw):
        volani.append((list(argv), kw))
        return _R(1 if selze(argv) else 0, stdout(argv))

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return volani


def _je(argv, *kusy):
    return all(k in argv for k in kusy)


# ------------------------------------------------------------------ backup
def test_backup_vola_zaloha_sh_z_korene_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "backup", "--cil", "/mnt/usb/glucobite", "--dny", "7"]) == 0
    assert len(volani) == 1
    argv, kw = volani[0]
    assert argv == ["bash", "deploy/stehovani/zaloha.sh", "--cil", "/mnt/usb/glucobite", "--dny", "7"]
    assert kw["cwd"] == str(koren) and kw["env"]["GB_ROOT"] == str(koren)
    # vystup zalohy jde rovnou do terminalu (radek OK / STOP ze zaloha.sh)
    assert "capture_output" not in kw and "stdout" not in kw
    out = capsys.readouterr().out
    assert "OK: zaloha hotova" in out and ".env se NEzalohuje" in out


def test_backup_vychozi_cil_a_dny_2026_11_10(koren, monkeypatch):
    cli = _cli()
    volani = _maketa(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "backup"]) == 0
    assert volani[0][0] == ["bash", "deploy/stehovani/zaloha.sh", "--dny", "14"]


def test_backup_chyba_zalohy_neni_ok_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: True)
    assert cli.main(["--koren", str(koren), "backup"]) == 1
    out = capsys.readouterr().out
    assert "CHYBA" in out and "OK: zaloha hotova" not in out


@pytest.mark.parametrize("chybi", [".env", "deploy/docker-compose.yml", "deploy/stehovani/zaloha.sh"])
def test_backup_bez_instalace_nic_nespusti_2026_11_10(koren, monkeypatch, capsys, chybi):
    cli = _cli()
    (koren / chybi).unlink()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "backup"]) == 2
    assert f"STOP: chybi {chybi}" in capsys.readouterr().out


def test_backup_spatne_dny_2026_11_10(koren, monkeypatch):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "backup", "--dny", "0"]) == 2


# ------------------------------------------------------------------ update
def test_update_jen_ukaz_nic_nespusti_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "update", "--verze", "v2027.01.1", "--jen-ukaz"]) == 0
    out = capsys.readouterr().out
    for kus in ("1. zaloha", "2. obraz stranou", "git checkout v2027.01.1", "build", "up -d",
                "alembic upgrade head", "7. kontrola"):
        assert kus in out, kus


def _uspech(argv):
    if argv[:2] == ["git", "rev-parse"]:
        return "abc123def4567890\n"
    if "python" in argv:
        return "1\n"
    return ""


def test_update_poradi_kroku_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, stdout=_uspech)
    assert cli.main(["--koren", str(koren), "update", "--verze", "v2027.01.1"]) == 0
    # VM opravy kola 4 (26. 11. 2026): pomocnik se pred schovanim obrazu jen PTA na jeho ID (`image inspect`,
    # jen cteni) - poradi kroku, ktere neco meni, je beze zmeny.
    argv = [a for a, _ in volani if a[:3] != ["docker", "image", "inspect"]]
    poradi = [
        ["git", "status", "--porcelain", "--untracked-files=no"],
        ["git", "rev-parse", "HEAD"],
        ["bash", "deploy/stehovani/zaloha.sh", "--dny", "14"],
        ["docker", "tag", "glucobite-glucobite:latest", "glucobite-glucobite:pred-aktualizaci"],
        ["git", "fetch", "--tags"],
        ["git", "checkout", "v2027.01.1"],
        cli.COMPOSE + ["build"],
        cli.COMPOSE + ["up", "-d"],
        cli.COMPOSE + ["exec", "-T", "glucobite", "alembic", "upgrade", "head"],
    ]
    assert argv[:len(poradi)] == poradi
    assert _je(argv[len(poradi)], "exec", "-T", "glucobite", "python")
    assert "/api/v1/version-info" in argv[len(poradi)][-1]
    for a in argv:  # nikdy nic, co maze data
        assert "-v" not in a and "prune" not in a and "down" not in a
    out = capsys.readouterr().out
    assert "abc123def456" in out and "Aktualizace hotova" in out


def test_update_bez_verze_pull_ff_only_a_dohled_2026_11_10(koren, monkeypatch):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, stdout=_uspech)
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    argv = [a for a, _ in volani]
    assert ["git", "pull", "--ff-only"] in argv
    assert cli.COMPOSE + ["--profile", "dohled", "build"] in argv
    assert cli.COMPOSE + ["--profile", "dohled", "up", "-d"] in argv


def test_update_bez_verze_na_znacce_stop_pred_zalohou_2026_11_13(koren, monkeypatch, capsys):
    """RUN10 / ZK-2: odpojeny HEAD (po `update --verze`) + update bez --verze
    => STOP hned v kroku 0 s radou `--verze`, ⛔ zaloha ani git pull. Dnes
    spadne (STOP az v kroku 3 po zaloze) -> po oprave projde."""
    cli = _cli()
    volani = _maketa(monkeypatch, cli, selze=lambda a: a[:2] == ["git", "symbolic-ref"])
    assert cli.main(["--koren", str(koren), "update"]) == 2
    argv = [a for a, _ in volani]
    assert argv == [["git", "status", "--porcelain", "--untracked-files=no"],
                    ["git", "symbolic-ref", "-q", "HEAD"]]
    out = capsys.readouterr().out
    assert "update --verze <znacka>" in out and "Nic jsem nezmenil" in out


def test_update_zmeneny_repo_stop_pred_zalohou_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, stdout=lambda a: " M backend/main.py\n" if "status" in a else "")
    assert cli.main(["--koren", str(koren), "update", "--verze", "v1"]) == 2
    assert [a for a, _ in volani] == [["git", "status", "--porcelain", "--untracked-files=no"]]
    assert "Nic jsem nezmenil" in capsys.readouterr().out


def test_update_bez_zalohy_dal_nejde_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, selze=lambda a: "zaloha.sh" in " ".join(a), stdout=_uspech)
    assert cli.main(["--koren", str(koren), "update", "--verze", "v1"]) == 1
    argv = [a for a, _ in volani]
    assert not any(a[:2] in (["docker", "tag"], ["git", "fetch"], ["git", "checkout"]) for a in argv)
    assert "bez platne zalohy neaktualizuji" in capsys.readouterr().out


def test_update_selhany_build_rekne_jak_zpet_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, selze=lambda a: a[-1:] == ["build"], stdout=_uspech)
    assert cli.main(["--koren", str(koren), "update", "--verze", "v1"]) == 1
    argv = [a for a, _ in volani]
    assert cli.COMPOSE + ["up", "-d"] not in argv
    out = capsys.readouterr().out
    assert "JAK SE VRATIT" in out and "git reset --keep abc123def4567890" in out
    assert "docker tag glucobite-glucobite:pred-aktualizaci glucobite-glucobite:latest" in out
    assert "NAVOD-SESTAVENI-NA-PC.md" in out and "lukas@glucobite.app" in out


def test_update_neodpovida_po_startu_navrat_vc_databaze_2026_11_10(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa(monkeypatch, cli, selze=lambda a: "python" in a, stdout=_uspech)
    assert cli.main(["--koren", str(koren), "update", "--verze", "v1"]) == 1
    out = capsys.readouterr().out
    assert "neodpovida" in out and "ZALOHU databaze" in out


@pytest.mark.parametrize("verze", ["; rm -rf /", "-f", "v1 v2"])
def test_update_spatna_verze_stop_2026_11_10(koren, monkeypatch, verze):
    cli = _cli()

    monkeypatch.setattr(cli.subprocess, "run", lambda *a, **k: pytest.fail("nemelo se nic spustit"))
    assert cli.main(["--koren", str(koren), "update", f"--verze={verze}"]) == 2


def test_navody_znaji_backup_a_update_2026_11_10():
    readme = (_DEPLOY / "README.md").read_text(encoding="utf-8")
    assert "python3 deploy/glucobite.py backup" in readme and "python3 deploy/glucobite.py update" in readme
    navod = _REPO / "docs" / "self-host" / "NAVOD-SESTAVENI-NA-PC.md"
    if navod.is_file():
        t = navod.read_text(encoding="utf-8")
        assert "python3 deploy/glucobite.py update --verze" in t
        assert "**příkaz pro aktualizaci nemá**" not in t
