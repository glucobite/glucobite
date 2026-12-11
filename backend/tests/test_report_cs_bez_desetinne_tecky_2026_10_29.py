"""⭐ BE-4 (29. 10. 2026) — český report: ve VIDITELNÉM textu žádné desetinné číslo s tečkou.

Dnes spadne (TIR / TBR / CGM tabulka, banner, bazál, GMI, LBGI… s tečkou vedle
čárky: „<3,9 … 6.0 %“) → po převodu na ``_cislo_cz_d73`` projde. Jen FORMÁT:
hodnoty a zaokrouhlení beze změny (anglický report dál tečka — hlídá druhý test).

Render se syntetickými daty z ``test_r1_sanity_renderu_2026_10_06`` (3 nastavení
cíle). Viditelný text = bez ``<script>`` / ``<style>`` / tagů (stejně jako sanity).
Výjimky jen explicitním seznamem ``_POVOLENE`` (verze, kalendářní data…).
"""
from __future__ import annotations

import re

import pytest

from tests import test_r1_sanity_renderu_2026_10_06 as san

#: ⛔ Rozšiřovat jen vědomě — každá položka = důvod, proč tečka v češtině smí zůstat.
_POVOLENE = (
    re.compile(r"\b\d{1,2}\.\s?\d{1,2}\.(?:\s?\d{2,4})?"),   # kalendářní datum „28. 10. 2026“, „01.10.“
    re.compile(r"\bv?\d+\.\d+\.\d+(?:[+\-]\w+)?"),           # číslo verze „1.50.0“, „1.39.0+53“
    re.compile(r"\b\d+\.\s"),                                # řadová číslovka / konec věty „3. “
    re.compile(r"\b\d{2}\.\d{2}(?=\s+\d{1,2}:\d{2})"),       # den.měsíc před časem „24.09 23:00“
    re.compile(r"\bdoi:\S+"),                                # DOI v citaci
)

#: Seznam literatury = citace cizích prací (názvy článků „… 3.0 mmol/L“) — ⛔ nepřekládá se.
_ZDROJE = "Zdroje — literatura"

_TECKA = re.compile(r"\d\.\d")


def _zbytky(text: str) -> list[str]:
    if _ZDROJE in text:
        text = text[:text.index(_ZDROJE)]
    for vzor in _POVOLENE:
        text = vzor.sub(" ", text)
    return [text[max(0, m.start() - 40):m.end() + 20] for m in _TECKA.finditer(text)]


@pytest.mark.parametrize("nastaveni", [n for n, _, _ in san.NASTAVENI])
def test_cesky_report_bez_desetinne_tecky_2026_10_29(nastaveni):
    text = san._txt(san._render(nastaveni, "cs"))
    zbytky = _zbytky(text)
    assert zbytky == [], f"{len(zbytky)}× desetinná tečka v českém reportu: {zbytky[:15]}"


@pytest.mark.parametrize("lo,hi", [(3.6, 9.0), (3.9, 10.0)])
def test_bohaty_cesky_report_bez_desetinne_tecky_2026_10_29(lo, hi):
    """Bohatá syntetická data (Oura, Garmin, jídla, vzorce…) z R2-d."""
    from tests import test_r2_drobnosti_2026_10_07 as r2

    zbytky = _zbytky(san._txt(r2._r2d_bohata(lo, hi, "cs")))
    assert zbytky == [], f"{len(zbytky)}× desetinná tečka v českém reportu: {zbytky[:15]}"


def test_anglicky_report_dal_s_teckou_2026_10_29():
    text = san._txt(san._render("standard", "en"))
    assert _TECKA.search(text), "anglický report má mít desetinnou tečku"


# ⭐ R2-12 (29. 10. 2026): test výše ověří jen, že tečka v EN EXISTUJE — únik
# desetinné ČÁRKY do anglického reportu by nezachytil. Čárka mezi číslicemi
# v EN je OK jen jako oddělovač tisíců („7,836" = přesně 3 číslice za ní).
_CARKA_EN = re.compile(r"\d,(?!\d{3}(?!\d))\d")


def _zbytky_en(text: str) -> list[str]:
    return [text[max(0, m.start() - 40):m.end() + 20] for m in _CARKA_EN.finditer(text)]


@pytest.mark.parametrize("nastaveni", [n for n, _, _ in san.NASTAVENI])
def test_anglicky_report_bez_desetinne_carky_2026_10_29(nastaveni):
    zbytky = _zbytky_en(san._txt(san._render(nastaveni, "en")))
    assert zbytky == [], f"{len(zbytky)}× desetinná čárka v anglickém reportu: {zbytky[:15]}"


@pytest.mark.parametrize("lo,hi", [(3.6, 9.0), (3.9, 10.0)])
def test_bohaty_anglicky_report_bez_desetinne_carky_2026_10_29(lo, hi):
    from tests import test_r2_drobnosti_2026_10_07 as r2

    zbytky = _zbytky_en(san._txt(r2._r2d_bohata(lo, hi, "en")))
    assert zbytky == [], f"{len(zbytky)}× desetinná čárka v anglickém reportu: {zbytky[:15]}"


def test_carka_en_vzor_tisice_ok_desetinna_chyba_2026_10_29():
    """Sám vzor: „7,836" (tisíce) projde, „3,9" / „12,50" je chyba."""
    assert not _CARKA_EN.search("Total 7,836 readings, 12,345,678")
    assert _CARKA_EN.search("avg 3,9 mmol/L")
    assert _CARKA_EN.search("dose 12,50 U")
