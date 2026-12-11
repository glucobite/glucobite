"""⭐ R-1.8 (7. 10. 2026, DO-3) — oddělovač tisíců podle jazyka reportu.

Dnes (HEAD 0544c770) český report tiskne kroky s anglickou čárkou tisíců
(„kroky >7,500", „(10,186)", „Prumer kroku 30d: 7,836", „Prumerny pocet kroku
za den: 7,836") — v češtině se čárka čte jako desetinná. Po opravě jeden
helper ``rh._tisice_r18`` podle jazyka renderu (ContextVar z D8-9): CZ
mezera „7 500", EN beze změny „7,500". ⛔ Hodnoty, prahy a výpočty beze změny.

Render bez DB = modelová data sanity testu R-1.T (``exercise_tar`` s prahem
7500, relativním prahem 10186, průměrem 7836; ``activity_cgm`` 7836).
"""
from __future__ import annotations

import pytest

import routers.report_html as rh
from tests.test_r1_sanity_renderu_2026_10_06 import NASTAVENI, _render, _txt

_NASTAVENI = [n for n, _, _ in NASTAVENI]

#: (CZ, EN) — stejná čísla, jen oddělovač
_KROKY = [
    ("kroky >7 500", "7,500"),
    ("(10 186)", "(10,186)"),
    ("30d: 7 836", "7,836"),
    ("za den: 7 836 kroků", "7,836"),
]


# ── helper ───────────────────────────────────────────────────────────────────

def test_helper_cz_mezera_en_carka_2026_10_07():
    tok = rh._DESETINNA_CARKA_D89.set(True)
    try:
        # 1428 (28. 10. 2026): tisíce NEZLOMITELNOU mezerou (&#160;).
        assert rh._tisice_r18(7500) == "7&#160;500"
        assert rh._tisice_r18(10186) == "10&#160;186"
        assert rh._tisice_r18(1234567) == "1&#160;234&#160;567"
        assert rh._tisice_r18(999) == "999"
        assert rh._tisice_r18(7836.5) == "7&#160;836,5"  # desetinná čárka, ne „7 836.5"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
    tok = rh._DESETINNA_CARKA_D89.set(False)
    try:
        assert rh._tisice_r18(7500) == "7,500"
        assert rh._tisice_r18(10186) == "10,186"
        assert rh._tisice_r18(7836.5) == "7,836.5"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)


def test_helper_nemeni_hodnotu_2026_10_07():
    """Stejné číslice jako ``{x:,}`` — jen oddělovač (⛔ žádné zaokrouhlení)."""
    for x in (0, 7, 999, 1000, 7836, 10186, 123456789, 7836.25):
        tok = rh._DESETINNA_CARKA_D89.set(True)
        try:
            cz = rh._tisice_r18(x)
        finally:
            rh._DESETINNA_CARKA_D89.reset(tok)
        assert cz.replace("&#160;", "").replace(",", ".") == f"{x}", (x, cz)


# ── render ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("nastaveni", _NASTAVENI)
def test_cz_kroky_tisice_mezerou_2026_10_07(nastaveni):
    """Dnes padá („kroky >7,500" …), po opravě projde."""
    t = _txt(_render(nastaveni, "cs"))
    for cz, en in _KROKY:
        assert cz in t, (cz, t[t.find("kroky >") - 40:t.find("kroky >") + 200])
    for spatne in ("7,500", "10,186", "7,836"):
        assert spatne not in t, spatne


@pytest.mark.parametrize("nastaveni", _NASTAVENI)
def test_en_kroky_tisice_carkou_beze_zmeny_2026_10_07(nastaveni):
    """EN zůstává čárka („7,500"), žádná česká mezera v tisících."""
    t = _txt(_render(nastaveni, "en"))
    for _, en in _KROKY:
        assert en in t, en
    for spatne in ("7 500", "10 186", "7 836"):
        assert spatne not in t, spatne
