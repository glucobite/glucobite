"""⭐ R-1.1 (6. 10. 2026) — DO-1 „z toho" větší než celek (P2).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.1". Karty Pozdní večer / Noc / Den a pruh „Čas v rozmezích"
psaly „Pod cílem A % · z toho pod 3,9: B %". „Z toho" platí jen tehdy, když
je pod 3,9 PODMNOŽINOU „pod cílem" — tj. dolní mez pacienta ≥ 3,9. Při dolní
mezi < 3,9 (model 3,6–9,0) je to naopak ⇒ B > A a věta lže.

Po opravě:
* dolní mez ≥ 3,9 (3,9–10,0, 4,4–8,0) ⇒ beze změny („z toho");
* dolní mez < 3,9 ⇒ samostatný údaj „pod 3,9 (mezinarodne): B %", v pruhu
  „samostatne klinicka hypo < 3,9 (TBR1)";
* čísla, barvy a výpočty beze změny (mění se jen popisek).

Dnes spadne: na HEAD (0565afaf) model 3,6–9,0 tiskne „z toho pod 3,9"
na všech třech kartách i v pruhu. Bez DB (``rh._build_html``).
"""
from __future__ import annotations

import re

import pytest

from locales import cs, en
from tests import test_r1_sanity_renderu_2026_10_06 as san
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

KLICE_R11 = ("report.r1.pod_3_9_mezinarodne", "report.r1.samostatne_klinicka_hypo")


def _text(nastaveni: str, locale: str) -> str:
    return san._fold(san._txt(san._render(nastaveni, locale)))


_SAMOSTATNE = {"cs": "pod 3,9 (mezinarodne):", "en": "below 3.9 (international):"}
_Z_TOHO = {"cs": "z toho pod 3,9:", "en": "of which below 3.9:"}
_PRUH_SAMOSTATNE = {"cs": "samostatne klinicka hypo", "en": "separately, clinical hypo"}
_PRUH_Z_TOHO = {"cs": "z toho klinicka hypo", "en": "of which clinical hypo"}


@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_1_dolni_mez_pod_3_9_bez_z_toho_2026_10_06(locale):
    """3,6–9,0: nikde „z toho … 3,9"; karty i pruh nesou samostatný údaj."""
    t = _text("vlastni_3_6", locale)
    assert san._dvojice_z_toho(san._render("vlastni_3_6", locale)) == []
    assert _Z_TOHO[locale] not in t
    assert _PRUH_Z_TOHO[locale] not in t
    # pozdní večer + noc + den
    assert t.count(_SAMOSTATNE[locale]) == 3, t.count(_SAMOSTATNE[locale])
    # pruh se v reportu tiskne na víc místech — stejně často jako dřív „z toho" (4,4–8,0)
    assert t.count(_PRUH_SAMOSTATNE[locale]) == _text("vlastni_4_4", locale).count(
        _PRUH_Z_TOHO[locale]) >= 1


@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_1_cisla_beze_zmeny_2026_10_06(locale):
    """Za novým popiskem stojí stejná čísla jako v datech (noc / den / večer),
    před ním „pod cílem" za mezí pacienta."""
    t = _text("vlastni_3_6", locale)
    adv = san._model("vlastni_3_6", locale).advanced
    # ⭐ BE-4 (29. 10. 2026): český report desetinná čárka, anglický tečka (jen formát).
    cisla = [float(x.replace(",", ".")) for x in re.findall(re.escape(_SAMOSTATNE[locale]) + r"\s*(\d+[.,]\d)%", t)]
    ocekavane = sorted(round(float(adv[k]["tbr1_percent"]), 1)
                       for k in ("late_evening_stats", "night_stats", "day_stats"))
    assert sorted(cisla) == ocekavane, (cisla, ocekavane)
    mez = "3,6" if locale == "cs" else "3.6"
    lbl = "Pod cilem" if locale == "cs" else "Below target"
    assert t.count(f"{lbl} (<{mez})") >= 3, t.count(f"{lbl} (<{mez})")  # 3 karty (+ pruh)
    tbr1 = san._model("vlastni_3_6", locale).cgm.tbr1_percent
    _tbr1_txt = f"{tbr1:.1f}%" if locale != "cs" else f"{tbr1:.1f}%".replace(".", ",")
    assert re.search(re.escape(_PRUH_SAMOSTATNE[locale]) + r"[^%]*?" + re.escape(_tbr1_txt), t)


@pytest.mark.parametrize("nastaveni", ["vlastni_4_4", "standard"])
@pytest.mark.parametrize("locale", san.LOCALES)
def test_r1_1_dolni_mez_od_3_9_beze_zmeny_2026_10_06(nastaveni, locale):
    """3,9–10,0 a 4,4–8,0: „z toho pod 3,9" zůstává, samostatný údaj ne."""
    t = _text(nastaveni, locale)
    assert t.count(_Z_TOHO[locale]) == 3
    assert _SAMOSTATNE[locale] not in t
    assert _PRUH_SAMOSTATNE[locale] not in t
    # pruh: u 4,4 „z toho klinicka hypo", u standardu žádná poznámka (tatáž hodnota)
    assert (_PRUH_Z_TOHO[locale] in t) == (nastaveni == "vlastni_4_4")


def test_r1_1_katalog_cs_en_2026_10_06():
    for k in KLICE_R11:
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k
        assert cs.REPORT_TEXTS[k] != en.REPORT_TEXTS[k], k
        assert "," not in en.REPORT_TEXTS[k].replace("separately,", ""), k


def test_r1_1_en_bez_cestiny_2026_10_06():
    assert _czech_hits(san._render("vlastni_3_6", "en")) == []
