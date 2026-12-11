"""⭐ R-1.4 (6. 10. 2026) — korelace jedním pravidlem 95% intervalu (DO-4, DO-5).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.4". Render bez DB nad modelovými daty sanity testu R-1.T
(``tests/test_r1_sanity_renderu_2026_10_06``), CZ i EN.

Na HEAD (R-1.3) padá: spánek × ranní glykémie bral větu o SMĚRU podle
znaménka r (r = −0,45, n = 15 ⇒ „…byva ranni glykemie… nizsi", přestože 95%
interval prochází nulou), kroky × glykémie „Bez vyznamne korelace" bez
intervalu, popisky „Pearsonuv r" a v EN „15 noci" (čeština).
Interval a síla = ``export_report.interval_korelace`` / ``sila_korelace``
(⛔ ``export_report`` beze změny, výpočet r ani prahy se nemění).
"""
from __future__ import annotations

import pytest

import routers.report_html as rh
from routers import export_report as er
from tests import test_r1_sanity_renderu_2026_10_06 as s
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

LOCALES = ["cs", "en"]

# 🟡 R2-d (7. 10. 2026, T-35): report pro lékaře vyká („ve vasich datech")
_SMER_SPANEK = {
    "cs": ("Ve dnech s delším spánkem bývá ranní glykemie ve vašich datech nižší",
           "Ve dnech s delším spánkem bývá ranní glykemie ve vašich datech vyšší"),
    "en": ("On days with longer sleep, morning glucose in your data tends to be lower",
           "On days with longer sleep, morning glucose in your data tends to be higher"),
}
_SMER_KROKY = {
    "cs": ("Ve dnech s více kroky bývá glykemie ve vašich datech nižší",
           "Ve dnech s více kroky bývá glykemie ve vašich datech vyšší"),
    "en": ("On days with more steps, glucose in your data tends to be lower",
           "On days with more steps, glucose in your data tends to be higher"),
}
_NEJISTE = {"cs": "zatím nejisté", "en": "still uncertain"}
_SOUVISLOST = {"cs": "souvislost (r)", "en": "association (r)"}
_SILA = {"cs": {"slaba": "slabá", "stredni": "střední", "silna": "silná"},
         "en": {"slaba": "weak", "stredni": "moderate", "silna": "strong"}}


def _render(locale: str, *, spanek=None, kroky=None) -> str:
    data = s._model("standard", locale).model_copy(deep=True)
    if spanek is not None:
        data.advanced["sleep_cgm"].update(r=spanek[0], n=spanek[1], nights_with_data=spanek[1])
    if kroky is not None:
        data.advanced["activity_cgm"].update(r=kroky[0], n=kroky[1])
    return rh._build_html(data, [], expires_str="e", remaining_str="r", snapshots=[],
                          locale=locale)


def _spanek(html: str) -> str:
    return s._txt(s._sekce(html, 'id="sleepChart"'))


def _kroky(html: str) -> str:
    return s._txt(s._sekce(html, 'id="activityChart"'))


def _cislo(x: float, locale: str) -> str:
    t = f"{x:+.2f}"
    return t.replace(".", ",") if locale == "cs" else t


# ─── pomocná funkce = tytéž funkce export_report ─────────────────────────────

@pytest.mark.parametrize("r,n", [(-0.45, 15), (0.12, 14), (-0.9, 15), (0.8, 30), (0.0, 10)])
def test_interval_a_sila_z_export_report_2026_10_06(r, n):
    k = rh.korelace_z_r_n_r14(r, n)
    lo, hi = er.interval_korelace(r, n)
    assert (k["ci_low"], k["ci_high"]) == (lo, hi)
    assert k["sila"] == er.sila_korelace(lo, hi)


def test_bez_r_vraci_none_a_n_do_3_bez_intervalu_2026_10_06():
    assert rh.korelace_z_r_n_r14(None, 15) is None
    k = rh.korelace_z_r_n_r14(-0.9, 3)
    assert k["ci_low"] is None and k["sila"] == "zatim_nejiste"


# ─── DO-4 spánek × ranní glykémie ────────────────────────────────────────────

@pytest.mark.parametrize("locale", LOCALES)
def test_spanek_nejiste_bez_vety_o_smeru_2026_10_06(locale):
    """r = −0,45, n = 15 ⇒ interval −0,78; +0,08 přes nulu ⇒ jen „zatím nejisté".
    Dnes (HEAD) spadne: věta „…nizsi" podle znaménka r."""
    t = _spanek(_render(locale))
    for veta in _SMER_SPANEK[locale]:
        assert veta not in t
    lo, hi = er.interval_korelace(-0.45, 15)
    assert (f"{_SOUVISLOST[locale]} {_cislo(-0.45, locale)} (95% interval "
            f"{_cislo(lo, locale)}; {_cislo(hi, locale)}), n = 15") in t
    assert _NEJISTE[locale] in t


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("r,i", [(-0.9, 0), (0.9, 1)])
def test_spanek_jiste_sila_a_smer_2026_10_06(locale, r, i):
    k = rh.korelace_z_r_n_r14(r, 15)
    assert k["sila"] != "zatim_nejiste"
    t = _spanek(_render(locale, spanek=(r, 15)))
    assert _SMER_SPANEK[locale][i] in t
    assert _SMER_SPANEK[locale][1 - i] not in t
    assert f"— {_SILA[locale][k['sila']]}" in t
    assert _NEJISTE[locale] not in t


@pytest.mark.parametrize("locale", LOCALES)
def test_spanek_popisek_souvislost_r_a_en_bez_noci_2026_10_06(locale):
    """Dnes (HEAD) spadne: „15 noci" v EN (nález R-1.T) a bez „souvislost (r)"."""
    html = _render(locale)
    t = _spanek(html)
    assert f"{_SOUVISLOST[locale]}, 15 " in t
    assert "Pearson" not in t
    if locale == "en":
        assert "noci" not in t
        assert "15 nights with data" in t
        assert _czech_hits(html) == []


# ─── DO-5 kroky × glykémie ───────────────────────────────────────────────────

@pytest.mark.parametrize("locale", LOCALES)
def test_kroky_nejiste_misto_bez_vyznamne_korelace_2026_10_06(locale):
    """r = +0,12, n = 14 ⇒ dnes (HEAD) „Bez vyznamne korelace" bez intervalu."""
    t = _kroky(_render(locale))
    assert "Bez významné korelace" not in t and "No meaningful correlation" not in t
    lo, hi = er.interval_korelace(0.12, 14)
    assert (f"{_SOUVISLOST[locale]} {_cislo(0.12, locale)} (95% interval "
            f"{_cislo(lo, locale)}; {_cislo(hi, locale)}), n = 14") in t
    assert _NEJISTE[locale] in t
    for veta in _SMER_KROKY[locale]:
        assert veta not in t
    assert "Pearson" not in t
    assert f"{_SOUVISLOST[locale]}, 14 " in t


@pytest.mark.parametrize("locale", LOCALES)
@pytest.mark.parametrize("r,n,i", [(-0.5, 10, None), (-0.8, 30, 0), (0.8, 30, 1)])
def test_kroky_smer_jen_mimo_nulu_2026_10_06(locale, r, n, i):
    """r = −0,5, n = 10 (dřív věta „…nizsi" podle |r| > 0,3) ⇒ interval přes nulu
    ⇒ bez směru; r = ±0,8, n = 30 ⇒ směr + síla."""
    k = rh.korelace_z_r_n_r14(r, n)
    t = _kroky(_render(locale, kroky=(r, n)))
    if i is None:
        assert k["sila"] == "zatim_nejiste"
        assert all(v not in t for v in _SMER_KROKY[locale])
        assert _NEJISTE[locale] in t
    else:
        assert k["sila"] != "zatim_nejiste"
        assert _SMER_KROKY[locale][i] in t and _SMER_KROKY[locale][1 - i] not in t
        assert f"— {_SILA[locale][k['sila']]}" in t


@pytest.mark.parametrize("locale", LOCALES)
def test_en_bez_cestiny_a_carek_ve_vsech_variantach_2026_10_06(locale):
    from tests.test_d8_9_en_tecka_cache_2026_10_06 import _carky
    for sp, kr in [((-0.45, 15), (0.12, 14)), ((-0.9, 15), (0.8, 30))]:
        html = _render(locale, spanek=sp, kroky=kr)
        if locale == "en":
            assert _czech_hits(html) == []
            assert _carky(html) == []


# ─── klíče ───────────────────────────────────────────────────────────────────

def test_klice_r1_4_cs_en_2026_10_06():
    from locales import cs, en
    assert cs.REPORT_TEXTS["report.r1.souvislost_r"] == "souvislost (r)"
    assert en.REPORT_TEXTS["report.r1.souvislost_r"] == "association (r)"
    # věty o směru / jednotky / síla = existující fragmenty (EN překlad)
    for k in ("report.d6.spanek_nizsi", "report.d6.spanek_vyssi",
              "report.p3b.more_steps_lower_glucose_physical_activity",
              "report.p3b.more_steps_higher_glucose_may_compensation",
              "report.p3b.nights_data", "report.p3b.days_data", "report.b25.zatim_nejiste"):
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k
