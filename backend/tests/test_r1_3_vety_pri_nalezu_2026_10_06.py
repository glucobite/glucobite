"""⭐ R-1.3 (6. 10. 2026) — věty jen při nálezu (DO-6, DO-7, pevné „probrat s lékařem").

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.3". Render bez DB nad modelovými daty sanity testu R-1.T
(``tests/test_r1_sanity_renderu_2026_10_06``), CZ i EN.

Na HEAD (R-1.2) padá: stravovací okno vždy „probrat s lekarem", víkend
„o 0.0%" + hypotéza „Velky rozdil muze naznacovat…", pevné „probrat
s lekarem" v popisech (rychlý inzulin, D8-4, pero, záchranné sacharidy bez dat).
⛔ Věty u skutečných nálezů (bloky dne, vzorce, box D8-6) zůstávají.
"""
from __future__ import annotations

import re

import pytest

import routers.report_html as rh
from tests import test_r1_sanity_renderu_2026_10_06 as s
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

LOCALES = ["cs", "en"]
_PROBRAT = re.compile(r"probrat s lekarem|s lekarem probrat|discuss[^.]{0,80}clinician", re.I)


def _render(locale: str, upravy=None, nastaveni: str = "standard") -> str:
    data = s._model(nastaveni, locale).model_copy(deep=True)
    if upravy:
        upravy(data.advanced)
    return rh._build_html(data, [], expires_str="e", remaining_str="r", snapshots=[],
                          locale=locale)


def _ew(markup: str) -> str:
    return s._fold(s._txt(s._podsekce(markup, 'id="ewChart"')))


def _ww(markup: str) -> str:
    return s._fold(s._txt(s._podsekce(markup, "&#128188;")))


# ─── DO-6: stravovací okno ──────────────────────────────────────────────────

@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_stravovaci_okno_bez_nalezu_bez_probrat_2026_10_06(locale):
    assert not _PROBRAT.search(_ew(_render(locale)))


@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_stravovaci_okno_box_d86_ma_probrat_2026_10_06(locale):
    def _u(adv):
        adv["eating_window"].update(late_eating_days=4, late_meal_night_hyper_pct_d86=75.0)
    usek = _ew(_render(locale, _u))
    vzor = ("Pozdni jidlo a nocni hyperglykemii probrat s lekarem" if locale == "cs"
            else "Discuss late meals and overnight hyperglycaemia with the clinician")
    assert vzor in usek, usek


@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_stravovaci_okno_souvislost_ma_probrat_2026_10_06(locale):
    # 🟡 RUN8 B4 (R-1.4, 5. 11. 2026): souvislost = 95% interval mimo nulu; r 0,55
    # při 14 dnech má interval +0,03 až +0,84 (zatím nejisté) ⇒ r 0,85 (+0,58; +0,95).
    def _u(adv):
        adv["eating_window"].update(night_cgm_correlation_r=0.85)
    assert _PROBRAT.search(_ew(_render(locale, _u)))


# ─── DO-7: pracovní dny × víkend ─────────────────────────────────────────────

@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_vikend_rozdil_pod_prahem_beze_zmeny_2026_10_06(locale):
    def _u(adv):
        adv["weekday_weekend"]["weekday_weekend_diff"] = {"tir_diff": 0.04, "cgm_diff": -0.03}
    usek = _ww(_render(locale, _u))
    if locale == "cs":
        assert "Vikendovy TIR je beze zmeny oproti pracovnim dnum." in usek, usek
        assert "Prumerna glykemie o vikendu beze zmeny." in usek, usek
        assert not re.search(r"\bo\s+0[.,]0", usek), usek
    else:
        assert "Weekend TIR is unchanged compared with weekdays." in usek, usek
        assert "Mean weekend glucose unchanged." in usek, usek
        assert _czech_hits(usek) == []
    assert not re.search(r"naznac|indicat|Velky rozdil|large difference", usek, re.I), usek


@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_vikend_rozdil_nad_prahem_v_pb_2026_10_06(locale):
    def _u(adv):
        adv["weekday_weekend"]["weekday_weekend_diff"] = {"tir_diff": -3.2, "cgm_diff": 0.6}
    usek = _ww(_render(locale, _u))
    if locale == "cs":
        assert "Vikendovy TIR je nizsi o 3,2 p. b. oproti pracovnim dnum." in usek, usek
        assert "Prumerna glykemie o vikendu vyssi o 0,6 mmol/L." in usek, usek
    else:
        assert "Weekend TIR is lower by 3.2 pp compared with weekdays." in usek, usek
        assert "Mean weekend glucose higher by 0.6 mmol/L." in usek, usek
        assert _czech_hits(usek) == []
    assert not re.search(r"naznac|indicat|Velky rozdil|large difference", usek, re.I), usek
    assert "3.2%" not in usek and "3,2%" not in usek


# ─── pevné „probrat s lékařem" bez vazby na data ─────────────────────────────

_PEVNE_CZ = [
    "Nacasovani vuci jidlu probrat s lekarem (zavisi na typu inzulinu)",  # popis rychlého
    "Pripadne rozdily probrat s lekarem",                                  # pero
    "Postup lecby hypa probrat s lekarem",                                 # rescue bez dat
    "Velky rozdil muze naznacovat",
]
_PEVNE_EN = [
    "Discuss timing relative to meals with the clinician (depends on the insulin type)",
    "Discuss any differences with the clinician",
    "Discuss the hypoglycaemia treatment approach with the clinician",
    "A large difference may indicate",
]


@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_pevne_vety_z_popisu_pryc_2026_10_06(locale):
    html = _render(locale)
    t = s._fold(s._txt(html))
    for veta in (_PEVNE_CZ if locale == "cs" else _PEVNE_EN):
        assert veta not in t, veta
    # D8-4: věta o prandiálním inzulinu bez pevného „probrat"
    prand = r"min pred jidlem" if locale == "cs" else r"min before the meal"
    assert re.search(prand, t), "sekce Bolus timing (D8-4) v modelu chybí"
    vzor = (prand + r"\s*\[\]\s*\.\s*(Nacasovani vuci jidlu probrat|Discuss timing relative to meals)")
    assert not re.search(vzor, t, re.I)
    # popisy zůstaly (jen bez věty)
    assert ("Bolusovy inzulin podavany k jidlu nebo jako korekce hyperglykemie." in t
            if locale == "cs" else
            "Bolus insulin given with meals or as a correction of hyperglycaemia." in t), t[:0]


@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_vety_u_nalezu_zustavaji_2026_10_06(locale):
    """⛔ nesahat na věty u skutečných nálezů — bloky dne nad cílem v modelu."""
    t = s._fold(s._txt(_render(locale)))
    vzor = ("Tuto cast dne probrat s lekarem" if locale == "cs"
            else "Discuss this part of the day with the clinician")
    assert vzor in t


@pytest.mark.parametrize("nastaveni", [n for n, _, _ in s.NASTAVENI])
@pytest.mark.parametrize("locale", LOCALES)
def test_r1_3_pocet_probrat_klesl_2026_10_06(locale, nastaveni):
    """Modelový render: HEAD (R-1.2) 17× CZ / 21× EN, po R-1.3 12× / 16×."""
    t = s._fold(s._txt(_render(locale, nastaveni=nastaveni)))
    assert len(_PROBRAT.findall(t)) <= (12 if locale == "cs" else 16)


def test_r1_3_en_bez_cestiny_2026_10_06():
    def _u(adv):
        adv["eating_window"].update(late_eating_days=4, late_meal_night_hyper_pct_d86=75.0)
        adv["weekday_weekend"]["weekday_weekend_diff"] = {"tir_diff": 3.2, "cgm_diff": -0.6}
    usek = _ww(_render("en", _u)) + " " + _ew(_render("en", _u))
    assert _czech_hits(usek) == []
