"""⭐ R6 (OPR-2, NOC-B30.2-01, 3. 10. 2026): zdroj nastavení `migrace` se
u odhadu doby náběhu (B30.2) bere jako RUČNÍ nastavení.

Dnes spadne: uživatel se zdrojem `migrace` ⇒ `rucni_nastaveni = false`
→ po opravě `true` (hodnoty z doby před B7 si zvolil sám, ⛔ nejsou šablona).
Šablona `vychozi_v1` a `sablona` zůstávají „ne ruční". Bez DB.
"""
from __future__ import annotations

from services import iob_nabeh as nab


def test_migrace_je_rucni_nastaveni_2026_10_03():
    assert "migrace" in nab.RUCNI_ZDROJE


def test_sablony_nejsou_rucni_2026_10_03():
    assert "vychozi_v1" not in nab.RUCNI_ZDROJE
    assert "sablona" not in nab.RUCNI_ZDROJE
    assert {"uzivatel", "spravce"} <= nab.RUCNI_ZDROJE
