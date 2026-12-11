"""Web 15. kolo (25. 11. 2026): update uklada zalohu pred aktualizaci pod vlastnim jmenem.

Nocni zaloha.sh (stejna slozka zalohy/, jmeno jen podle data, mv -f) by jinak tentyz den prepsala zalohu z doby
PRED aktualizaci zalohou uz prevedene databaze; rotace (glucobite-*.dump, 14 dni) by ji smazala.
"""
from __future__ import annotations

import fnmatch
import importlib.util
import time
from pathlib import Path

_DEPLOY = Path(__file__).resolve().parents[1]


def _cli():
    spec = importlib.util.spec_from_file_location("glucobite_cli_15", _DEPLOY / "glucobite.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_kopie_pod_vlastnim_jmenem(tmp_path, capsys):
    cli = _cli()
    ted = time.mktime((2026, 11, 25, 1, 5, 0, 0, 0, -1))
    zal = tmp_path / "zalohy"
    zal.mkdir()
    (zal / "glucobite-2026-11-25.dump").write_bytes(b"DB")
    (zal / "glucobite-data-2026-11-25.tar.gz").write_bytes(b"DATA")
    assert cli.zaloha_pred_aktualizaci(tmp_path, ted) == "zalohy/pred-aktualizaci-2026-11-25-0105.dump"
    assert (zal / "pred-aktualizaci-2026-11-25-0105.dump").read_bytes() == b"DB"
    assert (zal / "pred-aktualizaci-data-2026-11-25-0105.tar.gz").read_bytes() == b"DATA"
    # nocni zaloha tentyz den prepise jen glucobite-<datum>, kopie zustane
    (zal / "glucobite-2026-11-25.dump").write_bytes(b"PO-MIGRACI")
    assert (zal / "pred-aktualizaci-2026-11-25-0105.dump").read_bytes() == b"DB"


def test_rotace_zaloha_sh_kopii_nesmaze():
    sh = (_DEPLOY / "stehovani" / "zaloha.sh").read_text(encoding="utf-8")
    assert "-name 'glucobite-*.dump'" in sh and "-name 'glucobite-data-*.tar.gz'" in sh
    for jmeno in ("pred-aktualizaci-2026-11-25-0105.dump", "pred-aktualizaci-data-2026-11-25-0105.tar.gz"):
        assert not fnmatch.fnmatch(jmeno, "glucobite-*.dump")
        assert not fnmatch.fnmatch(jmeno, "glucobite-data-*.tar.gz")


def test_bez_dnesni_zalohy_jen_pozor(tmp_path, capsys):
    cli = _cli()
    (tmp_path / "zalohy").mkdir()
    assert cli.zaloha_pred_aktualizaci(tmp_path) is None
    assert "POZOR" in capsys.readouterr().out


def test_update_vola_kopii_a_navrat_ji_jmenuje():
    t = (_DEPLOY / "glucobite.py").read_text(encoding="ascii")
    i = t.index("def update(")
    telo = t[i:t.index("\ndef ", i + 10)]
    assert telo.index("backup(koren) != 0") < telo.index("zaloha_pred = zaloha_pred_aktualizaci(koren)")
    assert telo.count("zaloha_pred)") >= 6  # vsechna volani _navrat po zaloze
    assert "Zaloha z doby PRED aktualizaci" in t
