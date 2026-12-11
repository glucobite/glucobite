"""VM kolo 4 (26. 11. 2026, 1c; docs/navody/kolo-4-prikazy-webu-2026-11-26/ZPRAVA-VM.md):
druhy ``deploy/glucobite.py update`` (git nic noveho neprinese) prepsal ``glucobite-glucobite:pred-aktualizaci``
soucasnou verzi => "navrat" by vratil tutez verzi, starsi obraz zustal jen jako <none>.

Oprava: pomocnik si do ``zalohy/pred-aktualizaci-obraz.txt`` zapise, z jake verze kodu je schovany obraz.
Pri dalsim behu, kdyz stazeni nic noveho neprinese a schovany obraz je ze STARSI verze, ho ponecha
a navrat vypise na tu starsi verzi. Kdykoli neco nejde zjistit => stare chovani (schovat).
Maketa subprocess (zadny skutecny docker / git).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

_DEPLOY = Path(__file__).resolve().parents[1]
STARY = "1111111aaaaaaa1111111aaaaaaa1111111aaaaa"
NOVY = "2222222bbbbbbb2222222bbbbbbb2222222bbbbb"


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_k4", _DEPLOY / "glucobite.py")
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


def _maketa(monkeypatch, cli, head=NOVY, upstream=NOVY, obraz_existuje=True):
    volani: list[list[str]] = []

    def _run(argv, **kw):
        volani.append(list(argv))
        if argv[:2] == ["git", "rev-parse"]:
            return _R(0, (upstream if "@{u}" in argv or any(a.endswith("^{commit}") for a in argv) else head) + "\n")
        if argv[:3] == ["docker", "image", "inspect"]:
            return _R(0 if obraz_existuje else 1)
        if "python" in argv:
            return _R(0, "1\n")
        return _R(0, "")

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return volani


def _tagy(volani):
    return [a for a in volani if a[:2] == ["docker", "tag"] and a[-1].endswith(":pred-aktualizaci")]


def test_prvni_update_schova_obraz_a_zapise_verzi(koren, monkeypatch):
    cli = _cli()
    volani = _maketa(monkeypatch, cli, head=STARY, upstream=NOVY)
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    assert len(_tagy(volani)) == 2  # backend i dohled
    assert (koren / "zalohy" / "pred-aktualizaci-obraz.txt").read_text(encoding="utf-8").strip() == STARY


def test_druhy_update_bez_noveho_kodu_obraz_neprepise(koren, monkeypatch, capsys):
    cli = _cli()
    (koren / "zalohy").mkdir()
    (koren / "zalohy" / "pred-aktualizaci-obraz.txt").write_text(STARY + "\n", encoding="utf-8")
    volani = _maketa(monkeypatch, cli, head=NOVY, upstream=NOVY)
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    out = capsys.readouterr().out
    assert _tagy(volani) == []
    assert "PONECHAVAM" in out
    assert f"git reset --keep {STARY}" in out  # navrat vede na STARSI verzi, ne na soucasnou
    assert (koren / "zalohy" / "pred-aktualizaci-obraz.txt").read_text(encoding="utf-8").strip() == STARY


def test_novy_kod_ke_stazeni_obraz_schova_normalne(koren, monkeypatch):
    cli = _cli()
    (koren / "zalohy").mkdir()
    (koren / "zalohy" / "pred-aktualizaci-obraz.txt").write_text(STARY + "\n", encoding="utf-8")
    novejsi = "3333333ccccccc3333333ccccccc3333333ccccc"
    volani = _maketa(monkeypatch, cli, head=NOVY, upstream=novejsi)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    assert len(_tagy(volani)) == 1
    assert (koren / "zalohy" / "pred-aktualizaci-obraz.txt").read_text(encoding="utf-8").strip() == NOVY


def test_schovany_obraz_chybi_schova_normalne(koren, monkeypatch):
    cli = _cli()
    (koren / "zalohy").mkdir()
    (koren / "zalohy" / "pred-aktualizaci-obraz.txt").write_text(STARY + "\n", encoding="utf-8")
    volani = _maketa(monkeypatch, cli, head=NOVY, upstream=NOVY, obraz_existuje=False)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    assert len(_tagy(volani)) == 1


def test_po_navratu_na_starou_verzi_dalsi_update_schova_normalne(koren, monkeypatch):
    # po `git reset --keep STARY` je soucasny kod = zapsany => obraz se schova jako obvykle
    cli = _cli()
    (koren / "zalohy").mkdir()
    (koren / "zalohy" / "pred-aktualizaci-obraz.txt").write_text(STARY + "\n", encoding="utf-8")
    volani = _maketa(monkeypatch, cli, head=STARY, upstream=NOVY)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    assert len(_tagy(volani)) == 1


def test_s_verzi_porovnava_znacku(koren, monkeypatch):
    cli = _cli()
    (koren / "zalohy").mkdir()
    (koren / "zalohy" / "pred-aktualizaci-obraz.txt").write_text(STARY + "\n", encoding="utf-8")
    volani = _maketa(monkeypatch, cli, head=NOVY, upstream=NOVY)
    assert cli.main(["--koren", str(koren), "update", "--verze", "sestava-1.0.0"]) == 0
    assert _tagy(volani) == []
    assert any("sestava-1.0.0^{commit}" in a for a in volani)


# ---------------------------------------------------------------- VM opravy kola 4 (26. 11. 2026, 1b)
# Prvni aktualizaci na tuhle verzi ridi STARY pomocnik => zaznam `pred-aktualizaci-obraz.txt` chybi.
# Druhy `update` (nic noveho) pak nesmi schovany STARSI obraz prepsat, kdyz je jiny nez soucasny.
ORIG = "0000000ddddddd0000000ddddddd0000000ddddd"


def _maketa_id(monkeypatch, cli, id_pred="sha256:stary", id_latest="sha256:novy", orig=ORIG, predek=True):
    volani: list[list[str]] = []

    def _run(argv, **kw):
        volani.append(list(argv))
        if argv[:3] == ["docker", "image", "inspect"]:
            obraz = argv[-1]
            ident = id_pred if obraz.endswith(":pred-aktualizaci") else id_latest
            return _R(1) if ident is None else _R(0, ident + "\n")
        if argv[:2] == ["git", "rev-parse"]:
            if "ORIG_HEAD^{commit}" in argv:
                return _R(0 if orig else 1, (orig or "") + "\n")
            return _R(0, NOVY + "\n")  # HEAD i @{u}: nic noveho
        if argv[:3] == ["git", "merge-base", "--is-ancestor"]:
            return _R(0 if predek else 1)
        if "python" in argv:
            return _R(0, "1\n")
        return _R(0, "")

    monkeypatch.setattr(cli.shutil, "which", lambda n: f"/usr/bin/{n}")
    monkeypatch.setattr(cli.subprocess, "run", _run)
    monkeypatch.setattr("time.sleep", lambda _s: None)
    return volani


def test_bez_zaznamu_jiny_obraz_ponecha_a_zapise_orig_head(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa_id(monkeypatch, cli)
    assert cli.main(["--koren", str(koren), "update", "--dohled"]) == 0
    out = capsys.readouterr().out
    assert _tagy(volani) == []
    assert "PONECHAVAM" in out
    assert f"git reset --keep {ORIG}" in out
    assert (koren / "zalohy" / "pred-aktualizaci-obraz.txt").read_text(encoding="utf-8").strip() == ORIG


def test_bez_zaznamu_bez_orig_head_ponecha_obraz_a_poradi_reflog(koren, monkeypatch, capsys):
    cli = _cli()
    volani = _maketa_id(monkeypatch, cli, orig=None)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    out = capsys.readouterr().out
    assert _tagy(volani) == []
    assert "git reflog" in out
    assert not (koren / "zalohy" / "pred-aktualizaci-obraz.txt").exists()


def test_bez_zaznamu_orig_head_neni_predek_neveri_mu(koren, monkeypatch, capsys):
    cli = _cli()
    _maketa_id(monkeypatch, cli, predek=False)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    assert "git reflog" in capsys.readouterr().out


def test_bez_zaznamu_stejny_obraz_schova_normalne(koren, monkeypatch):
    cli = _cli()
    volani = _maketa_id(monkeypatch, cli, id_pred="sha256:stejny", id_latest="sha256:stejny")
    assert cli.main(["--koren", str(koren), "update"]) == 0
    assert len(_tagy(volani)) == 1


def test_bez_zaznamu_obraz_pro_navrat_neni_schova_normalne(koren, monkeypatch):
    cli = _cli()
    volani = _maketa_id(monkeypatch, cli, id_pred=None)
    assert cli.main(["--koren", str(koren), "update"]) == 0
    assert len(_tagy(volani)) == 1
