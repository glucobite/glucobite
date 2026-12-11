"""K7-27 (KONTROLA-RUN7, Den D, 5. 11. 2026): migrace 0101 nesla jméno majitele (T7 + T8).

``SABLONA_V1_SCHVALIL`` v ``0101_iob_parametry.py`` obsahovalo celé jméno ⇒ i staging export STOP.
Majitel 4. 11. 2026: *„Neutralizovat“* ⇒ text „autor projektu“. Hodnoty šablony beze změny;
už aplikovaná migrace se znovu nespouští ⇒ produkční DB zůstává, jak je.

dnes spadne (jméno v konstantě) → po opravě projde. Bez databáze (jen import souboru migrace).
"""
from __future__ import annotations

import importlib.util
from pathlib import Path

from tests import _otisky_majitele as om

_MIGRACE = Path(__file__).resolve().parents[1] / "migrations" / "versions" / "0101_iob_parametry.py"


def _m():
    spec = importlib.util.spec_from_file_location("m0101_k727", _MIGRACE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_schvalil_bez_jmena_2026_11_05():
    m = _m()
    assert m.SABLONA_V1_SCHVALIL == "autor projektu, kolo 8, 29. 9. 2026"
    assert len(m.SABLONA_V1_SCHVALIL) <= 100  # approved_by VARCHAR(100)
    nalezene = om.najdi(_MIGRACE.read_text(encoding="utf-8"),
                        {om.JMENO, om.PRIJMENI, om.PROVOZNI_UZIVATEL})
    assert not nalezene, om.popis(nalezene)


def test_hodnoty_sablony_beze_zmeny_2026_11_05():
    from services import iob_parametry as ip
    m = _m()
    assert {k: {"dia": d, "peak": p} for k, (d, p) in m.SABLONA_V1.items()} == ip.SABLONA_V1
    assert (m.revision, m.down_revision) == ("0101", "0100")
