"""Sestava 1.0.0 (VM 7. 12. 2026, faze A-1; majitel 7. 12. "pomocnik ano").

1. ``update`` po aktualizaci nabidne OBE opravy nginx (obraz i ``deploy/nginx.conf``), ne jen obraz.
2. ``update`` bez ``--dohled`` na serveru s dohledem: u terminalu se zepta (a/n), bez terminalu jen POZOR.
3. K51-3: kopie ``zalohy/pred-aktualizaci-*`` se nikdy neprepise; kdyz update nic noveho nestahne,
   kopie se nedela a navrat jmenuje zalohu z minule skutecne aktualizace.
"""
from __future__ import annotations

import importlib.util
import time
from pathlib import Path

import pytest

KOREN_REPA = Path(__file__).resolve().parents[2]


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_sestava", KOREN_REPA / "deploy" / "glucobite.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# --- 1. obe opravy nginx po update -------------------------------------------------------------

def test_po_aktualizaci_nabidne_i_nginx_conf(tmp_path, monkeypatch):
    cli = _cli()
    volano = []

    def obraz(z, koren):
        z.varuj("stary obraz nginx", "oprava")

    def adresa(z, koren):
        z.varuj("nginx.conf preklada staticky", "oprava")

    monkeypatch.setattr(cli, "_nginx_obraz", obraz)
    monkeypatch.setattr(cli, "_nginx_adresa_backendu", adresa)
    monkeypatch.setattr(cli, "oprav_nginx", lambda k, vstup=None: volano.append("obraz") or 0)
    monkeypatch.setattr(cli, "oprav_nginx_adresu", lambda k, vstup=None: volano.append("conf") or 0)
    cli._nginx_po_aktualizaci(tmp_path, interaktivni=True)
    assert volano == ["obraz", "conf"]


def test_po_aktualizaci_jen_conf_kdyz_obraz_v_poradku(tmp_path, monkeypatch):
    cli = _cli()
    volano = []
    monkeypatch.setattr(cli, "_nginx_obraz", lambda z, k: None)
    monkeypatch.setattr(cli, "_nginx_adresa_backendu", lambda z, k: z.varuj("conf", "oprava"))
    monkeypatch.setattr(cli, "oprav_nginx", lambda k, vstup=None: volano.append("obraz") or 0)
    monkeypatch.setattr(cli, "oprav_nginx_adresu", lambda k, vstup=None: volano.append("conf") or 0)
    cli._nginx_po_aktualizaci(tmp_path, interaktivni=True)
    assert volano == ["conf"]


def test_po_aktualizaci_bez_terminalu_nic_neopravuje(tmp_path, monkeypatch, capsys):
    cli = _cli()
    volano = []
    monkeypatch.setattr(cli, "_nginx_obraz", lambda z, k: z.varuj("obraz", "oprava"))
    monkeypatch.setattr(cli, "_nginx_adresa_backendu", lambda z, k: z.varuj("conf", "oprava"))
    monkeypatch.setattr(cli, "oprav_nginx", lambda k, vstup=None: volano.append("obraz") or 0)
    monkeypatch.setattr(cli, "oprav_nginx_adresu", lambda k, vstup=None: volano.append("conf") or 0)
    cli._nginx_po_aktualizaci(tmp_path, interaktivni=False)
    assert volano == []
    out = capsys.readouterr().out
    assert out.count("POZOR:") == 2


# --- 2. dohled ---------------------------------------------------------------------------------

def test_nabidka_dohledu_ano_ne_a_bez_terminalu(capsys):
    cli = _cli()
    assert cli._nabidni_dohled(vstup=lambda _: "a", interaktivni=True) is True
    assert cli._nabidni_dohled(vstup=lambda _: "n", interaktivni=True) is False
    assert cli._nabidni_dohled(vstup=lambda _: "a", interaktivni=False) is False
    out = capsys.readouterr().out
    assert "update --dohled" in out


def test_update_se_pta_na_dohled_jen_kdyz_neni_zadan():
    t = (KOREN_REPA / "deploy" / "glucobite.py").read_text(encoding="utf-8")
    telo = t[t.index("def update("):]
    telo = telo[: telo.index("\ndef ", 10)]
    assert "if not dohled and _ma_dohled(koren):" in telo
    assert 'prof = ["--profile", "dohled"]' in telo
    # nabidka je PRED zalohou a schovanim obrazu (krok 1, 2)
    assert telo.index("_nabidni_dohled(") < telo.index("backup(koren) != 0")


# --- 3. K51-3 zaloha se neprepise --------------------------------------------------------------

def _dnesni_zaloha(koren: Path, ted: float) -> Path:
    zal = koren / "zalohy"
    zal.mkdir(parents=True, exist_ok=True)
    den = time.strftime("%Y-%m-%d", time.localtime(ted))
    (zal / f"glucobite-{den}.dump").write_bytes(b"DB1")
    (zal / f"glucobite-data-{den}.tar.gz").write_bytes(b"DATA1")
    return zal


def test_druha_kopie_ve_stejne_minute_neprepise_prvni(tmp_path):
    cli = _cli()
    ted = time.mktime((2026, 12, 7, 15, 25, 3, 0, 0, -1))
    zal = _dnesni_zaloha(tmp_path, ted)
    prvni = cli.zaloha_pred_aktualizaci(tmp_path, ted)
    assert prvni == "zalohy/pred-aktualizaci-2026-12-07-1525.dump"
    (zal / "glucobite-2026-12-07.dump").write_bytes(b"DB2-po-aktualizaci")
    druha = cli.zaloha_pred_aktualizaci(tmp_path, ted + 30)
    assert druha == "zalohy/pred-aktualizaci-2026-12-07-152533.dump"
    assert (zal / "pred-aktualizaci-2026-12-07-1525.dump").read_bytes() == b"DB1"  # puvodni nedotcena
    treti = cli.zaloha_pred_aktualizaci(tmp_path, ted + 30)
    assert treti == "zalohy/pred-aktualizaci-2026-12-07-152533-2.dump"


def test_zaznam_zalohy_pro_navrat(tmp_path):
    cli = _cli()
    (tmp_path / "zalohy").mkdir()
    (tmp_path / "zalohy" / "pred-aktualizaci-2026-12-07-1525.dump").write_bytes(b"DB")
    assert cli._zaloha_pro_navrat(tmp_path, "zalohy/pred-aktualizaci-2026-12-07-1525.dump")
    assert cli._zaloha_pro_navrat(tmp_path) == "zalohy/pred-aktualizaci-2026-12-07-1525.dump"
    (tmp_path / "zalohy" / "pred-aktualizaci-2026-12-07-1525.dump").unlink()
    assert cli._zaloha_pro_navrat(tmp_path) is None  # smazana zaloha => nic neslibovat


def test_update_bez_noveho_kodu_kopii_nedela():
    t = (KOREN_REPA / "deploy" / "glucobite.py").read_text(encoding="utf-8")
    telo = t[t.index("def update("):]
    telo = telo[: telo.index("\ndef ", 10)]
    i_starsi = telo.index("starsi = ponechat_obraz_pro_navrat(koren, verze, puvodni)")
    i_kopie = telo.index("zaloha_pred = zaloha_pred_aktualizaci(koren)")
    i_navrat = telo.index("zaloha_pred = _zaloha_pro_navrat(koren)")
    assert telo.index("backup(koren) != 0") < i_starsi < i_navrat < i_kopie


@pytest.mark.parametrize("soubor", ["deploy/glucobite.py"])
def test_pomocnik_ascii(soubor):
    (KOREN_REPA / soubor).read_bytes().decode("ascii")


# --- 4. vypis bez terminalu v poradi (VM 7. 12., A-2-3) ----------------------------------------

def test_main_zapina_radkove_vypisovani():
    t = (KOREN_REPA / "deploy" / "glucobite.py").read_text(encoding="utf-8")
    telo = t[t.index("def main("):]
    assert telo.index("_vypis_po_radcich()") < telo.index("argparse.ArgumentParser(")
    assert "reconfigure(line_buffering=True)" in t
