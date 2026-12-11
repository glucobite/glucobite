"""⭐ N10 dotažení (run5, 31. 10. 2026) — desetinná ČÁRKA i v českých textech
karty dávky (``bolus.*``), stejně jako ``korekce.*`` v ``b8523e44``.

🗣️ Majitel 31. 10. 2026 na otázku „Desetinná čárka i na kartě dávky (4,0 U
místo 4.0 U) — v golden testech by se změnil jen zápis textu, čísla ne“ +
„potvrzení F9“: *„ano oboje ano“*.

Dnes spadne (cs „max 4.0 U“, „CGM < 3.9“, „o 0.5 U“) → po opravě projde.
⛔ Mění se JEN zápis čísla v českém textu — dávka, stropy, záznamy ``limits``
ani ``guardrails`` (strojová čísla) se nemění; angličtina zůstává s tečkou.
"""
from __future__ import annotations

from services import bolus_calculator_service as bcs
from utils.i18n import translator


def test_cs_text_karty_davky_ma_desetinnou_carku_2026_10_31():
    cs = translator("cs")
    t = cs("bolus.relative_cap", cap=4.0, label="2× průměr")
    assert "max 4,0 U" in t and "4.0" not in t
    t = cs("bolus.dose_limited.v1", original=12.5, final=4.0, labels="x")
    assert "z 12,5 U na 4,0 U" in t and "12.5" not in t
    assert "1,50×" in cs("bolus.portion_basis.v1", amount=1.5, unit="porce",
                         multiplier=1.5, catalog=1.0)
    # pevná čísla přímo v české šabloně
    assert "CGM < 3,9 mmol/L" in cs("bolus.hypo_block.v1")
    assert "o 0,5 U" in cs("bolus.falling_dose")


def test_en_text_karty_davky_zustava_s_teckou_2026_10_31():
    en = translator("en")
    assert "4.0 U" in en("bolus.relative_cap", cap=4.0, label="2x average")
    assert "3.9" in en("bolus.hypo_block.v1")
    assert "0.5 U" in en("bolus.falling_dose")
    assert "," not in en("bolus.relative_cap", cap=4.0, label="x")


def test_cs_cela_cisla_a_text_beze_zmeny_2026_10_31():
    cs = translator("cs")
    # int bez formátu ⇒ beze změny; text (už naformátovaný) beze změny
    assert "(5 výskytů" in cs("bolus.insufficient_history", total=5)
    assert cs("bolus.na_pero.davka", dose="4,5") == "Na pero: 4,5 U"
    assert "~15 g" in cs("bolus.eat_carbs_reason", iob=2.0, carbs=15)


def test_cisla_davky_stejna_v_cs_i_en_2026_10_31():
    """Strojová čísla (dávka, ``limits``, ``guardrails``) se jazykem nemění."""
    vysledky = {}
    for locale in ("cs", "en"):
        g, w, limits = [], [], []
        dose = bcs._apply_shared_guardrails(
            10.0, relative_cap=4.0, cap_label="x", current_cgm=6.0,
            current_iob=0.0, tdd=None, guardrails=g, warnings=w,
            locale=locale, limits=limits)
        vysledky[locale] = (dose, g, limits, w)
    cs_v, en_v = vysledky["cs"], vysledky["en"]
    assert cs_v[0] == en_v[0] == 4.0
    assert cs_v[1] == en_v[1]
    assert cs_v[2] == en_v[2]
    assert any("4,0 U" in x for x in cs_v[3])
    assert any("4.0 U" in x for x in en_v[3])
