"""⭐ D8-7 (6. 10. 2026) — karta podílu bazálu (rozhodnutí majitele 3, varianta A).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-7": karta „Bazalni inzulin: X % celkove denni davky (ADA 2026
uvadi 30–50 %) [n]" + štítek prahů spuštění GlucoBite (< 30 % / > 60 %);
box a poznámka M232 (< 25 %) stejný štítek. Prahy, priority a M185 / M196
BEZE ZMĚNY; poznámka M232 dál hned za kartou bazálu.

Modelová situace (OTAZKY-D7-D8, otázka 3): pacient na perech, bazál 55 %
⇒ žádná karta; 25 % a 65 % ⇒ karta se štítkem „pravidlo GlucoBite".

Každý test „dnes spadne → po opravě projde" (kromě pojistek „práh / priorita
beze změny", které procházejí i před). Bez DB (``--noconftest``).
"""
from __future__ import annotations

from pathlib import Path

import pytest

import routers.report_html as rh
from tests.test_d6_6_inzulin_bazal_nalacno_2026_10_05 import (
    _adv, _bazal_veta, _m232_karta_a_poznamka, _render)
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

STITEK_KARTA = " (práh zjištění &lt;&#160;30 % / &gt;&#160;60 % &#8212; pravidlo GlucoBite)"
STITEK_ZJISTENI = " (práh zjištění &lt;&#160;30 % &#8212; pravidlo GlucoBite)"
STITEK_M232 = " (práh zjištění &lt;&#160;25 % &#8212; pravidlo GlucoBite)"


def _karta(html: str, x: int) -> str:
    """Text karty pravidla bazálu (od věty po „Probrat s lekarem.")."""
    i = html.index(_bazal_veta(x) + "<sup")
    j = html.index("Probrat s lékařem.", i)
    return html[i:j + len("Probrat s lékařem.")]


def test_bazal_55_zadna_karta_2026_10_06():
    html = _render(_adv(basal=55.0))
    assert "Noční profil:" not in html
    assert "práh zjištění &lt;&#160;30 %" not in html


@pytest.mark.parametrize("basal", [25.0, 65.0])
def test_karta_bazalu_se_stitkem_pravidlo_gb_2026_10_06(basal):
    html = _render(_adv(basal=basal))
    karta = _karta(html, int(basal))
    # věta ADA 30–50 % s citací L1-18, pak štítek prahů GlucoBite, pak noční profil
    assert ('</sup>' + STITEK_KARTA + ". Noční profil: nalačno 6,0 mmol/L, "
            "noční TIR 97%. Probrat s lékařem.") in karta
    # karta v lékařském souhrnu i v plném reportu (stejný text z _arules)
    assert html.count(STITEK_KARTA) >= 2


def test_zjisteni_pod_30_se_stitkem_2026_10_06():
    html = _render(_adv(basal=25.0))
    assert ("&#8505; <strong>Bazální inzulin:</strong> 25 % celkové denní dávky")  in html
    assert ("</sup>" + STITEK_ZJISTENI + ". Probrat s lékařem.") in html


@pytest.mark.parametrize("basal,karta", [(30.0, False), (29.9, True), (60.0, False),
                                         (60.1, True), (50.0, False)])
def test_prahy_spusteni_beze_zmeny_2026_10_06(basal, karta):
    """Pojistka: < 30 % a > 60 % beze změny."""
    html = _render(_adv(basal=basal))
    assert ("Noční profil:" in html) is karta
    assert (STITEK_KARTA in html) is karta


@pytest.mark.parametrize("basal,night_tir,fasting,priorita", [
    (65.0, 97.0, 6.0, "Střední priorita"),   # M196 dobrý noční profil
    (65.0, 70.0, 6.0, "Vysoká priorita"),    # M196 noční TIR < 80
    (25.0, 97.0, 6.0, "Střední priorita"),   # M185 downgrade (nalačno OK, TIR > 95)
    (25.0, 90.0, 6.0, "Vysoká priorita"),    # M185 bez downgrade
])
def test_priority_m185_m196_beze_zmeny_2026_10_06(basal, night_tir, fasting, priorita):
    html = _render(_adv(basal=basal, night_tir=night_tir, fasting=fasting))
    assert (f'<b style="color:#37474F">{priorita}</b><br>' + _bazal_veta(int(basal))) in html


def test_m232_box_a_poznamka_se_stitkem_hned_za_kartou_2026_10_06():
    html = _render(_adv(basal=20.0, fasting=6.0, night_tir=90.0))
    karta, za = _m232_karta_a_poznamka(html)
    assert STITEK_KARTA in karta
    poznamka = za[:za.index("</div>") + 6]
    assert poznamka.startswith('<div style="margin-top:-4px;')
    assert ("Popis dat &#8212; probrat s lékařem." + STITEK_M232 + "</div>") in poznamka
    i = html.index("<b>Klinický kontext:</b>")
    box = html[i:html.index("</div>", i) + 6]
    assert ("Popis dat &#8212; probrat s lékařem." + STITEK_M232 + "</div>") in box


def test_m232_prah_25_beze_zmeny_2026_10_06():
    html = _render(_adv(basal=25.0, fasting=6.0, night_tir=90.0))
    assert "<b>Klinický kontext:</b>" not in html
    assert STITEK_M232 not in html
    assert STITEK_KARTA in html  # karta < 30 % ano


def test_prahy_z_konstant_2026_10_06(monkeypatch):
    monkeypatch.setattr(rh, "BAZAL_KARTA_NAD_PCT_D87", 70)
    html = _render(_adv(basal=65.0))
    assert "Noční profil:" not in html
    html = _render(_adv(basal=75.0))
    assert "(práh zjištění &lt;&#160;30 % / &gt;&#160;70 % &#8212; pravidlo GlucoBite)" in html


def test_prahy_nejsou_natvrdo_a_maji_puvodni_hodnoty_2026_10_06():
    src = Path(rh.__file__).read_text(encoding="utf-8")
    for natvrdo in ("bb_basal_r < 30:", "bb_basal_r > 60:", "bb_basal_r < 25 and"):
        assert natvrdo not in src, natvrdo
    assert (rh.BAZAL_KARTA_POD_PCT_D87, rh.BAZAL_KARTA_NAD_PCT_D87,
            rh.BAZAL_M232_POD_PCT_D87) == (30, 60, 25)


@pytest.mark.parametrize("basal", [20.0, 65.0])
def test_anglicky_bez_cestiny_se_stitkem_2026_10_06(basal):
    html = _render(_adv(basal=basal, fasting=6.0, night_tir=90.0), locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert ("(finding threshold &lt;&#160;30 % / &gt;&#160;60 % &#8212; GlucoBite rule)"
            in html)
    if basal < 25:
        assert "(finding threshold &lt;&#160;25 % &#8212; GlucoBite rule)" in html
    assert "pravidlo GlucoBite" not in html and "práh zjištění" not in html
