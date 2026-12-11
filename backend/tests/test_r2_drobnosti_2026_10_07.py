"""⭐ Přílepek R2 (7. 10. 2026) — drobnosti v reportu pro lékaře.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PRILEPEK-U2-DROBNOSTI-R2-2026-10-07.md``
(zdroj ``KONTROLA-ZAPIS-1.37.7.md`` oddíl 3 a 6). Každý oddíl = jeden bod
R2-x; každý test „dnes spadne → po opravě projde" (pojistky výslovně
označené). Bez DB (``rh._build_html``) nad modelovými daty sanity testu R-1.T.
"""
from __future__ import annotations

import html as _html
import re

import pytest

import routers.report_html as rh
from tests.test_r1_sanity_renderu_2026_10_06 import _data
from tests.test_report_en_p3b_2026_09_28 import _czech_hits


def _cislo_cs(x: float) -> str:
    """⭐ BE-4 (29. 10. 2026): český report — desetinná čárka (jen formát)."""
    return f"{x:.1f}".replace(".", ",")

NASTAVENI = [("vlastni_3_6", 3.6, 9.0), ("standard", 3.9, 10.0)]
LOCALES = ["cs", "en"]


# --- R2-a ---
# Srovnání s minulým reportem (M204, řádek „vs. predchozi obdobi"): rozdíl
# TIR / TBR / GMI je rozdíl dvou procent ⇒ „p. b." (EN „pp"), dnes „+2.3%".
# Hypa (bez jednotky) a TDD („U") beze změny; práh 0,5 i výpočet beze změny.

#: rozdíly proti předchozímu období (aktuální − předchozí)
_D_TIR, _D_TBR, _D_GMI, _D_HYPO, _D_TDD = 2.3, -1.2, 0.6, -3, 2.5


def _r2a_render(lo: float, hi: float, locale: str, *, d_tir: float = _D_TIR) -> str:
    data = _data(lo, hi, locale)
    adv = data.advanced
    data.advanced["prev_period_diff"] = {
        "available": True,
        "tir_pct": data.cgm.tir_percent - d_tir,
        "tbr1_pct": data.cgm.tbr1_percent - _D_TBR,
        "gmi_pct": data.cgm.gmi_percent - _D_GMI,
        "hypo_count": adv["hypo_count"] - _D_HYPO,
        "tdd": data.insulin.avg_tdd - _D_TDD,
        "tir_scale": {"low": lo, "high": hi, "kind": "personal"},
        "tbr1_definition": "lt_3_9_cumulative",
        "coverage_pct": 95.0,
        "period_from": "2026-09-08", "period_to": "2026-09-21",
    }
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _radek_srovnani(markup: str) -> str:
    """Viditelný text řádku srovnání s předchozím obdobím (M204)."""
    i = markup.find("border-left:3px solid #607D8B;font-size:11px;line-height:1.8")
    assert i != -1, "řádek srovnání s předchozím obdobím nenalezen"
    a = markup.rfind("<div", 0, i)
    b = markup.find("</div>", i)
    t = _html.unescape(re.sub(r"<[^>]+>", " ", markup[a:b]))
    return re.sub(r"\s+", " ", t).strip()


def _usek(radek: str, od: str, do: str | None) -> str:
    a = radek.find(od)
    assert a != -1, (od, radek)
    b = radek.find(do, a) if do else len(radek)
    assert b != -1, (do, radek)
    return radek[a:b]


_R2A_PARAMS = [pytest.param(lo, hi, loc, id=f"{n}-{loc}")
               for n, lo, hi in NASTAVENI for loc in LOCALES]


@pytest.mark.parametrize("lo,hi,locale", _R2A_PARAMS)
def test_r2a_tir_tbr_gmi_v_pb_ne_procenta_2026_10_07(lo, hi, locale):
    """Dnes spadne: „TIR … ⬆ +2.3%", „TBR … ⬇ -1.2%", „GMI ⬆ +0.6%"."""
    html = _r2a_render(lo, hi, locale)
    radek = _radek_srovnani(html)
    jednotka = "p. b." if locale == "cs" else "pp"
    carka = "," if locale == "cs" else "."
    tir = _usek(radek, "TIR", "TBR")
    tbr = _usek(radek, "TBR", "GMI")
    gmi = _usek(radek, "GMI", "Hypo")
    assert f"⬆ +2{carka}3 {jednotka}" in tir, radek
    assert f"⬇ -1{carka}2 {jednotka}" in tbr, radek
    assert f"⬆ +0{carka}6 {jednotka}" in gmi, radek
    # žádné „+x.x%" / „-x,x %" u rozdílů TIR / TBR / GMI
    for usek in (tir, tbr, gmi):
        assert not re.search(r"[+-]\d+[.,]\d\s*%", usek), (usek, radek)
    if locale == "en":
        assert "p. b." not in radek, radek
        assert _czech_hits(html[html.find("border-left:3px solid #607D8B;font-size:11px;line-height:1.8"):][:3000]) == []


@pytest.mark.parametrize("lo,hi,locale", _R2A_PARAMS)
def test_r2a_hypa_a_tdd_beze_zmeny_2026_10_07(lo, hi, locale):
    """Pojistka: hypa bez jednotky, TDD v U beze změny hodnoty. BE-4 (Z7 29. 10.): v češtině TDD s čárkou."""
    radek = _radek_srovnani(_r2a_render(lo, hi, locale))
    hypo = _usek(radek, "Hypo", "TDD")
    tdd = _usek(radek, "TDD", None)
    assert re.search(r"⬇ -3(?!\d)", hypo), radek
    assert "p. b." not in hypo and "pp" not in hypo and "%" not in hypo
    assert ("⬆ +2,5U" if locale == "cs" else "⬆ +2.5U") in tdd, radek
    assert "p. b." not in tdd and "pp" not in tdd


@pytest.mark.parametrize("lo,hi,locale", _R2A_PARAMS)
def test_r2a_prah_0_5_beze_zmeny_2026_10_07(lo, hi, locale):
    """Pojistka (dnes projde): |rozdíl TIR| < 0,5 ⇒ „beze zmeny", bez jednotky."""
    radek = _radek_srovnani(_r2a_render(lo, hi, locale, d_tir=0.4))
    tir = _usek(radek, "TIR", "TBR")
    assert ("beze změny" if locale == "cs" else "→") in tir, radek
    assert "p. b." not in tir and "pp" not in tir and "%" not in tir.split(")")[-1]


# --- R2-b ---
# Jednotka nocí ve „Zdrojích dat" (`({days}{unit})`) a ve štítku zdroje sekce
# (`_src_label`, „(zdroj: …, N noci)"). Dnes CZ „(14noci)" a EN „(14noci)" /
# „(source: …, 14 noci)". Po opravě CZ „(14 nocí)" / „(3 noci)" / „(1 noc)",
# EN „(14 nights)" / „(1 night)". Jednotky „d" a „x" beze změny (inv03,
# řádek jídel); pole unit="noci" v export_report beze změny (data).

import routers.export_report as er  # noqa: E402
from tests.test_r1_sanity_renderu_2026_10_06 import (  # noqa: E402
    _N_ANALYZY_R19, _POCITADLA_INV03, _fold, _txt)

#: tvar jednotky podle počtu nocí
_R2B_TVAR = {"cs": {1: "noc", 3: "noci", 14: "nocí"},
             "en": {1: "night", 3: "nights", 14: "nights"}}


def _r2b_render(lo: float, hi: float, locale: str, noci: int) -> str:
    data = _data(lo, hi, locale)
    data.advanced["data_sources_used"] = er._build_data_sources_used(
        has_garmin=True, oura_avail=True, oura_days=13, hr_days=0,
        stress_days=12, steps_days=11, sleep_nights=noci, bp_count=4,
        has_insulin=True, cgm_pct=95.0, meal_cnt=42, period_days=14,
        cgm_source="dexcom", wearable_overview=None)
    # ⛔ data beze změny: pole unit zůstává „noci"
    assert data.advanced["data_sources_used"]["sleep"]["unit"] == "noci"
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


_R2B_PARAMS = [pytest.param(lo, hi, loc, n, id=f"{nm}-{loc}-{n}")
               for nm, lo, hi in NASTAVENI for loc in LOCALES for n in (1, 3, 14)]


@pytest.mark.parametrize("lo,hi,locale,noci", _R2B_PARAMS)
def test_r2b_noci_s_mezerou_a_tvarem_podle_cisla_2026_10_07(lo, hi, locale, noci):
    """Dnes spadne: „Health Connect / sloučeno (14noci)", „(zdroj: …, 14 noci)"
    i v EN („(14noci)", „(source: …, 14 noci)")."""
    t = _txt(_r2b_render(lo, hi, locale, noci))
    tvar = _R2B_TVAR[locale][noci]
    slouceno = "sloučeno" if locale == "cs" else "merged"
    zdroj = "zdroj" if locale == "cs" else "source"
    # řádek „Zdroje dat" (spánek)
    assert f"/ {slouceno} ({noci} {tvar})" in t, re.findall(r"[^()]{0,40}\(\d+\s*\w*\)", t)
    # štítek zdroje sekce
    assert re.search(rf"\({zdroj}: [^()]*, {noci} {tvar}\)", t), \
        re.findall(rf"\({zdroj}: [^()]*\)", t)
    # žádné „\d+noci" bez mezery (CZ ani EN)
    assert not re.search(r"\d+no[cč]", _fold(t)), re.findall(r".{0,30}\d+no[cč].{0,10}", _fold(t))
    if locale == "en":
        # v EN žádná česká jednotka nocí za počtem
        assert not re.search(r"\d+\s*noc", _fold(t)), re.findall(r".{0,30}\d+\s*noc.{0,10}", _fold(t))


@pytest.mark.parametrize("lo,hi,locale", _R2A_PARAMS)
def test_r2b_jednotky_d_a_x_beze_zmeny_2026_10_07(lo, hi, locale):
    """Pojistka (dnes projde): „(Nd)" a „(Nx)" ve Zdrojích, „(zdroj: …, N dni)"
    u kroků — beze změny (sanity inv03, řádek jídel)."""
    html = _r2b_render(lo, hi, locale, 14)
    t = _txt(html)
    assert "Dexcom (13d)" in t and "Garmin (11d)" in t and "Oura Ring (13d)" in t, t[:3000]
    jidla = "Manuální zadání (42x)" if locale == "cs" else "Manual entry (42x)"
    assert jidla in t
    # řádek jídel přesně tak, jak ho čte inv03
    m = re.search(r"&#127860;[^<]*</span><span[^>]*>[^<(]*\((\d+)x\)", html)
    assert m and m.group(1) == "42"
    kroky = "(zdroj: Garmin, 11 dní)" if locale == "cs" else "(source: Garmin, 11 days)"
    assert kroky in t, re.findall(r"\((?:zdroj|source): [^()]*\)", t)


@pytest.mark.parametrize("lo,hi,locale", _R2A_PARAMS)
def test_r2b_inv03_pocitadlo_chyta_novy_tvar_2026_10_07(lo, hi, locale):
    """Regex invariantu 3 (sanity, DB) chytá „(N nocí)" / „(1 noc)" / „(N nights)"
    jako počítadlo zdroje — hlídá dál (bez DB nad stejným textem jako inv03)."""
    for noci in (1, 3, 14):
        t = _N_ANALYZY_R19.sub(" ", _fold(_txt(_r2b_render(lo, hi, locale, noci))))
        dny = [int(next(g for g in tup if g)) for tup in _POCITADLA_INV03.findall(t)]
        assert noci in dny, (noci, sorted(set(dny)))
        assert 13 in dny and 11 in dny  # „(13d)", „(11d)" dál
    for vzor, n in (("(14 noci)", 14), ("(1 noc)", 1), ("(3 nights)", 3),
                    ("(1 night)", 1), ("(13d)", 13)):
        assert [int(next(g for g in tup if g)) for tup in _POCITADLA_INV03.findall(vzor)] == [n]


# --- R2-c ---
# „Pearsonuv r" → „souvislost (r)" (EN „association (r)") podle pravidla R-1
# všude, kde se tiskne: metodika Oura (multimodální korelace), hluboký spánek ×
# ranní vzestup, stres (popis sekce i „Co bude zobrazeno"), spánek „Co bude
# zobrazeno", korelace stravovacího okna. Jen slovo — 95% interval u stravovacího
# okna zůstává v R-2 (⛔ teď nepřidávat). Staré klíče zůstávají do úklidu.

import locales.cs as _cs  # noqa: E402
import locales.en as _en  # noqa: E402


def _r2c_bohata(lo: float, hi: float, locale: str) -> str:
    """S Oura (korelace), ranním vzestupem × hlubokým spánkem a stresem z Garmin."""
    data = _data(lo, hi, locale)
    a = data.advanced
    a["oura"] = {"available": True, "days": 13, "daily": [],
                 "avg_sleep_score": 78, "avg_hrv": 42,
                 "correlations": [{"icon": "&#128153;", "label": "HRV", "r": 0.41, "n": 13,
                                   "ci_low": -0.18, "ci_high": 0.78, "sila": "zatim_nejiste"}]}
    a["dawn"] = {"dni": 8, "median": 0.6, "min": -0.2, "max": 1.5, "detected": True,
                 "konec_okna": {"probuzeni": 5, "jidlo_davka": 2, "limit": 1}}
    a["dawn_sleep_corr"] = {"has_enough_data": True, "r": -0.31, "n_pairs": 8,
                            "avg_dawn_rise": 0.6, "ci_low": -0.83, "ci_high": 0.5,
                            "sila": "zatim_nejiste"}
    a["stress_cgm"] = {"r": 0.22, "n": 12, "ci_low": -0.4, "ci_high": 0.7,
                       "sila": "zatim_nejiste", "interpretation": "",
                       "pairs": [{"date": f"2026-09-{i:02d}", "stress": 30 + i, "tir": 70 + i}
                                 for i in range(8, 20)]}
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _r2c_chuda(lo: float, hi: float, locale: str) -> str:
    """Bez spánku (3 noci) a bez stresu ⇒ bloky „Co bude zobrazeno"."""
    data = _data(lo, hi, locale)
    data.advanced["sleep_cgm"] = {"available": False}
    data.advanced["dq_sleep_nights"] = 3
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


#: místa, která se v daném renderu MUSÍ vykreslit (kotva sekce → nový text)
_R2C_MISTA = {
    ("bohata", "cs"): [
        ("Souvislost (r), zobrazeny všechny korelace s N≥7.", "metodika Oura"),
        ("Souvislost (r): hluboký spánek (%) proti rannímu vzestupu", "hluboký spánek"),
        ("a počítá souvislost (r) s 95% intervalem", "popis stresu"),
        ("noční glykemie Souvislost (r) = 0,05 (14 dní s daty)", "stravovací okno"),
    ],
    ("bohata", "en"): [
        ("Association (r), all correlations with N≥7 shown.", "metodika Oura"),
        ("Association (r): deep sleep (%) against the morning rise", "hluboký spánek"),
        ("calculates the association (r) with a 95% interval", "popis stresu"),
        ("overnight glucose Association (r) = 0.05 (14 days with data)", "stravovací okno"),
    ],
    ("chuda", "cs"): [
        ("Stres x Glykemie — souvislost (r) Garmin stress score vs CGM", "stres – co bude"),
        ("• Souvislost (r) (korelační koeficient)", "spánek – co bude"),
    ],
    ("chuda", "en"): [
        ("Stress x Glucose — association (r) of Garmin stress score vs CGM", "stres – co bude"),
        ("• Association (r) (correlation coefficient)", "spánek – co bude"),
    ],
}
_R2C_RENDER = {"bohata": _r2c_bohata, "chuda": _r2c_chuda}
_R2C_PARAMS = [pytest.param(lo, hi, loc, var, id=f"{n}-{loc}-{var}")
               for n, lo, hi in NASTAVENI for loc in LOCALES for var in ("bohata", "chuda")]


@pytest.mark.parametrize("lo,hi,locale,varianta", _R2C_PARAMS)
def test_r2c_report_bez_pearson_2026_10_07(lo, hi, locale, varianta):
    """Dnes spadne: „Pearsonuv r = 0.05", „Pearsonuv r: hluboky spanek",
    „pocita Pearsonuv r", „Pearsonuv r, zobrazeny…", „— Pearsonuv r korelace
    Garmin…", „• Pearsonuv r korelacni koeficient" (EN „Pearson r …")."""
    t = re.sub(r"\s+", " ", _txt(_R2C_RENDER[varianta](lo, hi, locale)))
    assert not re.search(r"(?i)pearson", t), \
        [t[max(0, m.start() - 50):m.start() + 50] for m in re.finditer(r"(?i)pearson", t)]
    # dotčené sekce se opravdu vykreslily a nesou nové slovo
    for text, misto in _R2C_MISTA[(varianta, locale)]:
        assert text in t, (misto, text)
    if locale == "en":
        assert "souvislost" not in _fold(t)


@pytest.mark.parametrize("lo,hi,locale", _R2A_PARAMS)
def test_r2c_stravovaci_okno_bez_noveho_intervalu_2026_10_07(lo, hi, locale):
    """Pojistka R-2 c (jen slovo „souvislost (r)") — 🟡 RUN8 B4 (R-1.4, 5. 11. 2026):
    95% interval, který R-2 nechalo na později, se u korelace stravovacího okna
    teď PŘIDÁVÁ hned za „(N dni s daty)" (golden
    ``test_b4_texty_reportu_golden_2026_11_05``)."""
    t = re.sub(r"\s+", " ", _txt(_r2c_bohata(lo, hi, locale)))
    kotva = "noční glykemie " if locale == "cs" else "overnight glucose "
    i = t.find(kotva)
    assert i != -1
    usek = t[i:i + 160]
    assert re.search(r"\(r\) = 0[.,]05 \(14 (dní s daty|days with data)\) — 95% interval "
                     r"-0[.,]49; \+0[.,]57", usek), usek


_R2C_KLICE = ["report.r2.korelace_kladna_zaporna", "report.r2.dsc_pozn",
              "report.r2.stres_souvislost_r", "report.r2.souvislost_r_koeficient",
              "report.r2.souvislost_r_rovna", "report.r2.stres_popis"]
_R2C_STARE = ["report.p3b.pearson_r", "report.p3b.pearson_r_2",
              "report.p3b.pearson_r_correlation_coefficient",
              "report.p3b.pearson_r_correlation_garmin_stress_score",
              "report.b25.dsc_pozn", "report.d8.korelace_kladna_zaporna",
              "report.p3b.under_stress_body_releases_cortisol_adrenaline"]


def test_r2c_nove_klice_cs_en_2026_10_07():
    """Dnes spadne (klíče neexistují). Nové fragmenty bez „Pearson", CZ ≠ EN,
    EN bez češtiny; staré klíče zůstávají (úklid až po 31. 10.)."""
    for k in _R2C_KLICE:
        assert k in _cs.REPORT_TEXTS and k in _en.REPORT_TEXTS, k
        c, e = _cs.REPORT_TEXTS[k], _en.REPORT_TEXTS[k]
        assert "Pearson" not in c and "Pearson" not in e, k
        assert "ouvislost (r)" in c and "ssociation (r)" in e, k
        assert c != e and _czech_hits(e) == [], k
    for k in _R2C_STARE:
        assert k in _cs.REPORT_TEXTS and k in _en.REPORT_TEXTS, k


# --- R2-d ---
# T-35 — rozhodnutí majitele 7. 10. 2026: report pro lékaře VYKÁ. Jen český
# text reportu (klíče report.* v cs.py, literály v report_html.py, text
# `export_report.interpretace_kroky_d32`): tvých → vašich, „v tvých datech" →
# „ve vašich datech", jsi → jste, aplikuješ → aplikujete, porovnej → porovnejte,
# sněz / zkontroluj / zopakuj → snězte / zkontrolujte / zopakujte, Tvůj → Váš,
# tvém / tvého → vašem / vašeho, tvoje → vaše, „tě to zajímá" → „vás to zajímá",
# nahlas → nahlaste. Význam, čísla a pořadí vět beze změny; EN beze změny
# (anglický katalog se nemění, mapování cs ↔ en drží stejný klíč).
# ⛔ Texty appky a kalkulačky (bolus.*, mobile/) — tam tykání zůstává.

#: tvary tykání, které v CZ textu reportu nesmí být (po _fold)
_R2D_TYKANI = re.compile(r"\b(tvych|tvym|tvuj|tveho|tvem|tvoje|tvoji|jsi|mas|aplikujes|"
                         r"porovnej|snez|zkontroluj|zopakuj)\b", re.I)
#: širší sada pro katalog / surové HTML (titulky tooltipů, popisky grafů)
_R2D_TYKANI_SIRSI = re.compile(r"\b(tvych|tvym|tvuj|tveho|tvem|tvoje|tvoji|tvou|tve|tva|jsi|mas|"
                               r"aplikujes|porovnej|snez|zkontroluj|zopakuj|nahlas|neupravuj|"
                               r"te to)\b", re.I)


def _r2d_bohata(lo: float, hi: float, locale: str) -> str:
    """Co nejvíc sekcí s oslovením: bazál s nočním hypem, GMI, kalkulátor,
    15-15, stravovací okno s cílem z profilu, spánek a kroky se silnou
    souvislostí (věta o směru), stres + Wellness, Oura (teplota, SpO2),
    tabulka jídel (tooltip horní meze), selhaná volitelná sekce, vzorce."""
    data = _data(lo, hi, locale)
    a = data.advanced
    a["oura"] = {"available": True, "days": 13, "daily": [],
                 "avg_sleep_score": 78, "avg_hrv": 42, "avg_temperature_deviation": 0.2,
                 "temperature_alerts": ["2026-09-25", "2026-09-27"],
                 "spo2_screening": {"classification": "low", "low_nights": 3,
                                    "critical_nights": 2, "total_nights": 13, "osa_flag": True},
                 "avg_spo2": 94.0,
                 "correlations": [{"icon": "&#128153;", "label": "HRV", "r": 0.41, "n": 13,
                                   "ci_low": -0.18, "ci_high": 0.78, "sila": "zatim_nejiste"}]}
    a["dawn"] = {"dni": 8, "median": 0.6, "min": -0.2, "max": 1.5, "detected": True,
                 "konec_okna": {"probuzeni": 5, "jidlo_davka": 2, "limit": 1}}
    a["stress_cgm"] = {"r": 0.22, "n": 12, "ci_low": -0.4, "ci_high": 0.7,
                       "sila": "zatim_nejiste", "interpretation": "",
                       "pairs": [{"date": f"2026-09-{i:02d}", "stress": 30 + i, "tir": 70 + i}
                                 for i in range(8, 20)]}
    a["wellness_scores"] = [{"date": f"2026-09-{i:02d}", "score": 60 + i} for i in range(8, 20)]
    a["sleep_cgm"]["r"] = -0.8          # interval mimo nulu ⇒ věta o směru
    a["activity_cgm"]["r"] = -0.8
    a["activity_cgm"]["interpretation"] = er.interpretace_kroky_d32(-0.8)
    a["meal_aggregates"] = [
        {"meal_name": "Pizza", "occurrence_count": 4, "avg_auc": 400.0, "median_auc": 390.0,
         "avg_peak": 13.0, "trend": "stable", "success_rate_pct": 50.0, "success_count": 2,
         "success_total": 4},
        {"meal_name": "Kase", "occurrence_count": 3, "avg_auc": 200.0, "median_auc": 190.0,
         "avg_peak": 9.0, "trend": "improving", "success_rate_pct": 66.7, "success_count": 2,
         "success_total": 3}]
    data.quality.degraded_sections = ["oura: RuntimeError"]
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


#: místa, která se MUSÍ vykreslit ve vykání (render sekci opravdu má)
_R2D_CZ_MISTA = [
    "Vzorce ve vasich datech",
    "V noci (00–06 h) jste pod 3,9 mmol/L 4,5 % casu",
    "inzulin aplikujete kolem 21:00",
    "odhad HbA1c z CGM; porovnejte s cilem HbA1c od lekare.",
    "Pravidlo 15-15: snezte 15 g rychlych sacharidu a za 15 min zkontrolujte glykemii; "
    "kdyz je porad pod 3,9, zopakujte.",
    "Navrh vychazi z historie vasich jidel.",
    "Vas nastaveny cil posledniho jidla (konec stravovaciho okna v profilu): 19:00.",
    "posledni jidlo po vasem nastavenem cili 19:00",
    "Posledni jidlo do vaseho nastaveneho cile 19:00",
    "Ve dnech s delsim spankem byva ranni glykemie ve vasich datech nizsi (souvislost, ne pricina).",
    "Ve dnech s více kroky bývá glykemie ve vašich datech nižší (souvislost, ne příčina)",
    "byva cas v rozmezi ve vasich datech jiny nez v ostatnich dnech",
    "(unava, stres, spatny spanek) muze byt glykemie ve vasich datech jina",
    "Ve dnech se zvysenou teplotou muze byt glykemie ve vasich datech jina",
    "pokud vas to zajima, probrat s lekarem.",
    "Prosim nahlaste to — jde o chybu aplikace, ne o vase data.",
]
#: tytéž věty v EN = dosavadní anglický překlad (pojistka: EN beze změny)
_R2D_EN_MISTA = [
    "Patterns in your data",
    "Glucose is below 3.9 mmol/L for 4.5% of the night (00:00–06:00)",
    "Long-acting (basal) insulin is administered around 21:00",
    "HbA1c estimate from CGM; compare with the HbA1c target set by the clinician.",
    "15-15 rule: eat 15 g of fast-acting carbohydrates and check glucose after 15 min; "
    "if it is still below 3.9, repeat.",
    "The suggestion is based on the history of your meals.",
    "Your set target for the last meal (end of the eating window in the profile): 19:00.",
    "last meal after your set target 19:00",
    "Last meal by your set target 19:00",
    "On days with longer sleep, morning glucose in your data tends to be lower "
    "(an association, not a cause).",
    "On days with more steps, glucose in your data tends to be lower (association, not cause)",
    "time in range in your data tends to differ on days with higher stress (Garmin)",
    "(fatigue, stress, poor sleep), glucose in your data may differ from other days",
    "On days with elevated temperature, glucose in your data may differ from other days",
    "if you are interested, discuss it with the clinician.",
    "it is an application error, not a problem with your data.",
]
_R2D_PARAMS = {loc: [pytest.param(lo, hi, id=f"{n}-{loc}") for n, lo, hi in NASTAVENI]
               for loc in LOCALES}


@pytest.mark.parametrize("lo,hi", _R2D_PARAMS["cs"])
def test_r2d_cz_report_vyka_2026_10_07(lo, hi):
    """Dnes spadne: „Vzorce v tvých datech", „jsi pod 3,9 … aplikuješ",
    „porovnej s cilem", „snez … zkontroluj … zopakuj", „historie tvych jidel",
    „Tvuj nastaveny cil", „v tvych datech" (spánek, kroky, stres, Wellness,
    Oura), „pokud te to zajima", „nahlas to … tvoje data" (28× ve vlastním
    pásmu, 27× ve standardním)."""
    html = _r2d_bohata(lo, hi, "cs")
    t = re.sub(r"\s+", " ", _fold(_txt(html)))
    hits = [t[max(0, m.start() - 50):m.end() + 20] for m in _R2D_TYKANI.finditer(t)]
    assert hits == [], hits
    for misto in _R2D_CZ_MISTA:
        assert _fold(misto) in t, misto
    if hi == 9.0:
        assert "Nad vasim cilem (>9,0)" in t  # BE-4: čárka v cs
    # i surové HTML (titulky tooltipů, popisky grafů, skripty) bez tykání
    raw = _fold(_html.unescape(html))
    assert not _R2D_TYKANI_SIRSI.search(raw), \
        [raw[max(0, m.start() - 50):m.end() + 20] for m in _R2D_TYKANI_SIRSI.finditer(raw)]
    assert f"(vase horni mez: <{_cislo_cs(hi)} mmol/L za 2h)" in raw  # BE-4: cs čárka


@pytest.mark.parametrize("lo,hi", _R2D_PARAMS["en"])
def test_r2d_en_beze_zmeny_a_bez_cestiny_2026_10_07(lo, hi):
    """Pojistka (dnes projde): EN render týchž dat má dotčené věty v dosavadním
    anglickém znění a žádnou češtinu (_czech_hits 0, ani nové české tvary)."""
    html = _r2d_bohata(lo, hi, "en")
    assert _czech_hits(html) == []
    t = re.sub(r"\s+", " ", _txt(html))
    for misto in _R2D_EN_MISTA:
        assert misto in t, misto
    if hi == 9.0:
        assert "Above your target (>9.0)" in t
    low = _fold(t).lower()
    for cz in ("vasich", "vasim", "vaseho", "vasem", "jste pod", "porovnejte", "snezte",
               "zkontrolujte", "zopakujte", "nahlaste", "aplikujete"):
        assert cz not in low, cz


#: klíče, jejichž český text R2-d převedl na vykání (EN hodnota beze změny)
_R2D_KLICE = [
    "report.sleep.delsi_nizsi_d6", "report.sleep.delsi_vyssi_d6",
    "report.pattern.basal_hypo.text", "report.warning.do_not_adjust",
    "report.p3b.patterns_your_data", "report.p3b.days_above_0_5_c_elevated",
    "report.p3b.following_optional_sections_ended_error_so",
    "report.p3b.statistics_from_automatic_bolus_calculator_phase",
    "report.p3b.correlation_between_sleep_duration_mean_morning",
    "report.p3b.physical_activity_increases_cellular_insulin_sen",
    "report.p3b.under_stress_body_releases_cortisol_adrenaline",
    "report.p3b.reduced_wellness_score_fatigue_stress_poor",
    "report.p3b.more_steps_lower_glucose_physical_activity",
    "report.p3b.more_steps_higher_glucose_may_compensation",
    "report.p3b.stress_hyperglycaemia_cortisol_adrenaline_raise",
    "report.b18.above_own_target", "report.b19.gmi_veta", "report.b206.pravidlo_15_15",
    "report.b25.spo2_noci", "report.b25.ew_cil", "report.b25.ew_po_cili",
    "report.b25.ew_dodrzeno", "report.b25.ew_tvuj_cil", "report.d3.pohyb_popis_dat",
    "report.d6.tooltip_horni_mez", "report.d6.tooltip_horni_mez_2",
    "report.d6.spanek_nizsi", "report.d6.spanek_vyssi", "report.d6.pravidlo_15_15",
    "report.d7.oura_teplota_souvislost", "report.d8.bazal_hypo_text",
    "report.r1.statistiky_kalkulatoru", "report.r2.stres_popis",
]


def test_r2d_katalog_report_vyka_2026_10_07():
    """Dnes spadne (33 klíčů s tykáním). Žádná česká hodnota klíče report.*
    (REPORT_TEXTS i MESSAGES) netyká; dotčené klíče existují v cs i en, EN je
    bez češtiny a jiná než CZ (mapování fragmentu drží)."""
    for cat in (_cs.REPORT_TEXTS, _cs.MESSAGES):
        spatne = {k: v for k, v in cat.items()
                  if k.startswith("report.") and _R2D_TYKANI_SIRSI.search(_fold(v))}
        assert spatne == {}, spatne
    for k in _R2D_KLICE:
        c = _cs.REPORT_TEXTS.get(k, _cs.MESSAGES.get(k))
        e = _en.REPORT_TEXTS.get(k, _en.MESSAGES.get(k))
        assert c and e, k
        assert c != e and _czech_hits(e) == [], k


def test_r2d_interpretace_kroky_vyka_a_ma_preklad_2026_10_07():
    """Dnes spadne: `interpretace_kroky_d32` vrací „v tvych datech". Text je
    fragment katalogu ⇒ EN render ho přeloží dosavadní anglickou větou."""
    from utils.i18n import localize_report_html
    nizsi, vyssi = er.interpretace_kroky_d32(-0.5), er.interpretace_kroky_d32(0.5)
    assert nizsi == ("Ve dnech s více kroky bývá glykemie ve vašich datech nižší "
                     "(souvislost, ne příčina)")
    assert vyssi == ("Ve dnech s více kroky bývá glykemie ve vašich datech vyšší "
                     "(souvislost, ne příčina)")
    assert er.interpretace_kroky_d32(0.1) == "Bez významné korelace"   # beze změny
    assert nizsi == _cs.REPORT_TEXTS["report.p3b.more_steps_lower_glucose_physical_activity"]
    assert vyssi == _cs.REPORT_TEXTS["report.p3b.more_steps_higher_glucose_may_compensation"]
    assert ("<b>On days with more steps, glucose in your data tends to be lower "
            "(association, not cause)</b>") in localize_report_html(f"<b>{nizsi}</b>", "en")
