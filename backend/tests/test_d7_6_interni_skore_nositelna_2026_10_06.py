"""⭐ D7-6 (6. 10. 2026) — interní skóre a nositelná elektronika: číslo +
štítek „interní ukazatel", bez hodnoticích barev.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D6-A-D7-2026-10-05.md``
část B „### D7-6" a doplněk v ``PROMPT-D7-D8-REPORT-2026-10-06.md`` (rozhodnutí
majitele 2, T-04, T-05):

* S5-15 — Wellness Score: barva boxu, čísla a pruhů podle 80 / 60 / 40 ⇒ neutrálně;
* S5-21 — „Red Flag dny", červené sloupce ⇒ „Oznacene dny (interni ukazatel)",
  sloupce neutrálně (tmavší = označený den);
* S5-74 — Strain: „Vysoke / Zvysene / Mirne / Nizke riziko", „Dny s vysokym
  rizikem", barvy a čára „Zvysene riziko" ⇒ „Prumerne skore X" + štítek,
  „Dny se skore ≥ 50";
* S5-75 — Oura: HRV červeně / zeleně, karta teploty červená / zelená,
  „⚠ Teplotni anomalie" červeně, čára „+0.5°C" ⇒ neutrálně, popis dnů;
* S5-76 — SpO2 (Oura i „Dech a saturace") < 93 / < 95 ⇒ neutrálně;
* S5-43 — Body Battery: „× Riziko hypoglykemie", „Riziko (BB<40)", „Nizky BB?"
  „⚠ Ano" červeně, barva podílu ⇒ „× hypoglykemie", „BB < 40", neutrálně;
* S5-41 / S5-73 — r kroků a r spánku ⇒ neutrálně;
* S5-38 — změna glykémie během aktivity ⇒ neutrálně;
* S5-69 / T-04 — laboratoř: barva jen podle rozmezí z laboratoře;
* S5-119 — rozpor dvou CGM ⇒ neutrálně;
* S5-93 / T-05 — zóny GRI bez barvy (zóna A–E zůstává);
* zbytek D6 — karta TK podle kategorie ⇒ neutrálně.

Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services.report_zdroje import INTERNI_STITEK
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc
HODNOTICI = ("#C62828", "#E65100", "#F57F17", "#2E7D32", "#B71C1C", "#EF6C00",
             "#4CAF50", "#FF9800", "#1565C0", "#FFEBEE", "#E8F5E9", "#FFF3E0",
             "#E3F2FD", "#7B1A1A")


def _adv(**zmeny) -> dict:
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0},
        "tir_std_pct": 80.0,
        # S5-15: skóre 85 (dřív zeleně) — pruhy + box
        "gbite_wellness": {
            "score": 85, "components": {
                "tir": {"contribution": 28, "included": True},
                "hypo_free": {"contribution": 18, "included": True, "days": 9,
                              "measured_days": 10, "total": 14},
            },
            "computed_from": {"n_included": 2, "n_total": 2, "weight_total": 50,
                              "expected": ["tir", "hypo_free"], "sources": ["CGM"]},
        },
        # S5-21: 4 označené dny (dřív „Red Flag dny" červeně + insight)
        "wellness_scores": [
            {"date": f"2026-09-0{i}", "score": s, "tir_pct": t, "is_red_flag": rf,
             "max_points": 70, "has_wearable": False, "coverage_pct": 95.0}
            for i, (s, t, rf) in enumerate([(40, 45.0, True), (45, 48.0, True), (42, 46.0, True),
                                            (44, 49.0, True), (90, 90.0, False)], start=1)
        ],
        "red_flag_count": 4,
        "red_flag_days": ["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"],
        "stress_cgm": {"r": 0.2, "n": 10, "interpretation": "x", "pairs": []},
        # S5-74: průměr 80 (dřív „Vysoke riziko" červeně)
        "morning_strain": {"available": True, "avg_score": 80, "high_risk_days": 3,
                           "total_days": 6, "days_with_unknown_components": 1,
                           "daily": [{"date": f"2026-09-0{i}", "score": 80} for i in range(1, 7)]},
        # S5-75 / S5-76: HRV klesá, teplota +0,6, SpO2 92 (critical)
        "oura": {"available": True, "days": 8, "avg_sleep_score": 70, "avg_hrv": 40,
                 "avg_rhr": 55, "avg_temperature_deviation": 0.6, "avg_spo2": 92.0,
                 "avg_readiness": 70,
                 "temperature_alerts": ["2026-09-02", "2026-09-03"],
                 "hrv_trend": {"trend": "klesajici", "cv_7d": 12},
                 "spo2_screening": {"classification": "critical", "low_nights": 3,
                                    "critical_nights": 2, "total_nights": 8},
                 "daily": [{"date": f"2026-09-0{i}", "hrv": 40, "temp_dev": 0.6}
                           for i in range(1, 9)]},
        "breathing": {"available": True, "spo2": {"avg": 92.0, "days": 5, "measurements": 40,
                                                  "lowest": 88.0, "sources": {"garmin": 5}}},
        # S5-43: 60 % hyp po nízké BB (dřív červeně), řádek „⚠ Ano" červeně
        "bb_hypo": {"available": True, "low_bb_hypo_pct": 60.0, "total_hypos_with_bb": 5,
                    "low_bb_count": 3,
                    "bb_before_hypo": [{"hypo_time": "09-01 03:00", "hypo_nadir": 3.2,
                                        "bb_before": 30.0, "low_bb": True},
                                       {"hypo_time": "09-02 15:00", "hypo_nadir": 3.5,
                                        "bb_before": 70.0, "low_bb": False}]},
        # S5-41: r kroků −0,5 (dřív zeleně)
        "activity_cgm": {"available": True, "r": -0.5, "n": 12, "interpretation": "x",
                         "avg_steps": 8000, "pairs": []},
        # S5-73: r spánku 0,5 (dřív červeně)
        "sleep_cgm": {"available": True, "r": 0.5, "n": 10, "interpretation": "x",
                      "avg_sleep": 7.0, "pairs": []},
        # S5-69 / T-04: jeden marker mimo rozmezí laboratoře, jeden mimo výchozí
        "labs_latest": {"markers": [
            {"code": "ldl", "label": "LDL", "value": 4.2, "unit": "mmol/L", "decimals": 2,
             "ref_low": None, "ref_high": 3.0, "ref_source": "lab", "flag": "high",
             "date": "01.09.2026"},
            {"code": "tg", "label": "TG", "value": 2.5, "unit": "mmol/L", "decimals": 2,
             "ref_low": None, "ref_high": 1.7, "ref_source": "catalog", "flag": "high",
             "date": "01.09.2026"},
        ]},
        # S5-119: rozpor 15 % (dřív červeně)
        "cgm_source_comparison": {"available": True, "sources": [], "pairs": [{
            "a": {"label": "Dexcom"}, "b": {"label": "Libre"}, "mean_diff": 0.3,
            "sd_diff": 0.8, "median_abs_diff": 0.5, "p90_abs_diff": 1.4,
            "discordant_pct": 15.0, "discordant": 30, "threshold_floor_mmol": 1.7,
            "threshold_relative_pct": 15, "n_pairs": 200, "analyzed_hours": 50,
            "hypo_disagreement": 2, "hypo_disagreement_pct": 1.0, "rel_diff_pct": 8.0,
            "pair_window_s": 300, "median_pair_gap_s": 60}]},
        # zbytek D6: TK stage 2 (dřív červeně)
        "blood_pressure": {"available": True, "count": 5, "avg_systolic": 165,
                           "avg_diastolic": 100, "classification": "stage2",
                           "trend": "stable", "readings": []},
    }
    adv.update(zmeny)
    return adv


def _render(locale: str = "cs", gri_zone: str = "red", **zmeny) -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.5,
            sensor_active_percent=95.0, gri=65.0, gri_zone=gri_zone),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=_adv(**zmeny),
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


@pytest.fixture(scope="module")
def html_cs() -> str:
    return _render("cs")


@pytest.fixture(scope="module")
def html_en() -> str:
    return _render("en")


def _usek(html: str, zacatek: str, konec: str) -> str:
    i = html.index(zacatek)
    return html[i:html.index(konec, i + len(zacatek))]


def _bez_hodnoticich(usek: str) -> None:
    for b in HODNOTICI:
        assert b not in usek, b


# ── S5-15 · Wellness Score ───────────────────────────────────────────────────

def test_wellness_skore_85_bez_zelene_se_stitkem_2026_10_06(html_cs):
    box = _usek(html_cs, "GlucoBite Wellness Score", "Co je GlucoBite Wellness Score?")
    assert ">85<" in box
    assert INTERNI_STITEK in box
    _bez_hodnoticich(box)
    assert rh.NEUTRALNI_RAMECEK_D73 in box


def test_wellness_skore_30_stejna_barva_jako_85_2026_10_06():
    """Žádný stupeň: skóre 30 (dřív červeně) vypadá barevně stejně jako 85."""
    gw = _adv()["gbite_wellness"] | {"score": 30}
    box = _usek(_render("cs", gbite_wellness=gw), "GlucoBite Wellness Score",
                "Co je GlucoBite Wellness Score?")
    _bez_hodnoticich(box)


# ── S5-21 · označené dny (dřív „Red Flag") ───────────────────────────────────

def test_oznacene_dny_misto_red_flag_2026_10_06(html_cs):
    assert "Red Flag" not in html_cs
    assert "dnů se skóre &lt;50" not in html_cs
    assert "Označené dny (interní ukazatel):</strong> 4 (" in html_cs
    radek = _usek(html_cs, "Průměrné score:", "</div>")
    assert "Označené dny (interní ukazatel):" in radek
    assert "#C62828" not in radek
    assert "Tmavší sloupce = označené dny" in html_cs
    assert "Červené sloupce" not in html_cs


def test_wellness_graf_bez_cervene_zelene_oranzove_2026_10_06():
    src = inspect.getsource(rh)
    i = src.index("// M150i: Wellness")
    js = src[i:src.index("// M150m", i)]
    for stara in ("rgba(46,125,50,.8)", "rgba(245,127,23,.8)", "rgba(198,40,40,.8)",
                  "rgba(198,40,40,.6)", "x.score>=70", "x.score>=50"):
        assert stara not in js, stara
    assert "WL_SLOUPEC_OZNACENY_D76" in js


def test_nevyhodnoceny_den_s_hypem_bez_red_flag_2026_10_06():
    ws = [{"date": "2026-09-05", "score": None, "tir_pct": 40.0, "is_red_flag": True,
           "max_points": 70, "has_wearable": False, "coverage_pct": 20.0,
           "severe_hypo_in_data": True}]
    html = _render("cs", wellness_scores=ws, red_flag_count=1,
                   red_flag_days=["2026-09-05"])
    assert "počítá se mezi označené dny (interní ukazatel)" in html
    assert "vede se jako Red Flag" not in html


# ── S5-74 · Ranní Strain Score ───────────────────────────────────────────────

def test_strain_bez_rizika_a_barev_se_stitkem_2026_10_06(html_cs):
    box = _usek(html_cs, "Ranní Metabolic Strain Score", "Váhové skóre")
    assert INTERNI_STITEK in box
    assert "Průměrné skóre 80" in box
    assert f"Dny se skóre &#8805;&#160;{rh.STRAIN_PRAH_D76}: <b>3</b> z 6" in box
    for stare in ("riziko", "Vysoké", "Zvýšené", "rizikem"):
        assert stare not in box, stare
    _bez_hodnoticich(box)
    assert "bez rizika" not in html_cs
    assert "nepočítá jako nulová zátěž" in html_cs


def test_strain_graf_bez_zvysene_riziko_2026_10_06():
    src = inspect.getsource(rh)
    i = src.index("// M299: Morning Strain Score bar chart")
    js = src[i:src.index("// M296", i)]
    assert "Zvýšené riziko" not in js
    assert "d.score>=75" not in js and "rgba(198,40,40" not in js


# ── S5-75 / S5-76 · Oura a saturace ──────────────────────────────────────────

def test_oura_hrv_teplota_spo2_neutralne_2026_10_06(html_cs):
    # do boxu Strain (jeho oranžová poznámka o neúplných datech = kvalita dat)
    sek = _usek(html_cs, "Oura Ring &#8212; noční recovery (", "Ranní Metabolic Strain Score")
    assert f'color:{rh.NEUTRALNI_TEXT_D73}">40 ms' in sek          # HRV klesá
    assert "Teplotní anomálie" not in sek
    assert "anomal" not in sek.lower()
    assert "Dny s odchylkou teploty nad +0,5&#176;C:</b> 2 (2026-09-02, 2026-09-03)" in sek
    assert 'class="mc red"' not in sek and 'class="mc green"' not in sek
    _bez_hodnoticich(sek)


def test_oura_graf_bez_cary_0_5_2026_10_06():
    src = inspect.getsource(rh)
    i = src.index("// M286: Oura HRV + temperature trend chart")
    js = src[i:src.index("// M299", i)]
    assert "+0.5°C" not in js and "tempWarn" not in js


def test_dech_a_saturace_spo2_92_neutralne_2026_10_06(html_cs):
    sek = _usek(html_cs, "Dech a saturace</div>", "Zdroj:")
    assert "92,0%" in sek
    _bez_hodnoticich(sek)


# ── S5-43 · Body Battery × hypoglykémie ──────────────────────────────────────

def test_body_battery_bez_rizika_a_barev_2026_10_06(html_cs):
    assert "Riziko hypoglykemie {EB}" not in inspect.getsource(rh)
    assert "Body Battery x Riziko hypoglykemie" not in html_cs
    sek = _usek(html_cs, "Body Battery x hypoglykemie", "</table>")
    assert INTERNI_STITEK in sek
    assert "Nízký BB?" not in sek and "<th>BB &lt; 40?</th>" in sek
    assert "&#9888;&#65039; Ano" not in sek and "&#10003; Ne" not in sek
    assert "<td>Ano</td>" in sek and "<td>Ne</td>" in sek
    # nadir hypa zůstává červeně (hypo, L4-01); jinak nic hodnoticího
    sek_bez_nadiru = sek.replace('<td style="color:#C62828;font-weight:600">3,2</td>', "") \
                        .replace('<td style="color:#C62828;font-weight:600">3,5</td>', "")
    _bez_hodnoticich(sek_bez_nadiru)


def test_body_battery_graf_bez_riziko_2026_10_06():
    src = inspect.getsource(rh)
    i = src.index("// M150o: BB Timeline")
    js = src[i:src.index("// M286", i)]
    assert "Riziko" not in js and "#C62828" not in js


# ── S5-41 / S5-73 / S5-38 · korelace a aktivity ──────────────────────────────

def test_r_kroku_a_spanku_neutralne_2026_10_06(html_cs):
    # 1423 (28. 10. 2026): dlaždice r s desetinnou čárkou (jen zobrazení).
    assert f'color:{rh.NEUTRALNI_TEXT_D73}">r = -0,500' in html_cs
    assert f'color:{rh.NEUTRALNI_TEXT_D73}">r = 0,500' in html_cs
    assert '#2E7D32">r = ' not in html_cs and '#C62828">r = ' not in html_cs


def test_zmena_glykemie_behem_aktivity_neutralne_2026_10_06():
    from tests.test_garmin_activities_2026_08 import _render_activity_section, _rendered_activity
    html = _render_activity_section({
        "available": True, "count": 2, "post_min": 360, "late_from_min": 240,
        "late_min": 720, "hypo_threshold": 3.9, "low_confidence_count": 0,
        "hypo_during_count": 0, "hypo_after_count": 0, "hypo_late_count": 0,
        "activities": [_rendered_activity(delta=2.5, hypo_late=False),
                       _rendered_activity(id=2, delta=-2.5, hypo_late=False)],
    })
    assert '#455A64;font-weight:700">+2,5' in html
    assert '#455A64;font-weight:700">-2,5' in html
    assert '#C62828;font-weight:700">+2.5' not in html
    assert '#2E7D32;font-weight:700">-2.5' not in html


# ── S5-69 / T-04 · laboratoř ─────────────────────────────────────────────────

def test_laborator_barva_jen_podle_rozmezi_z_laboratore_2026_10_06(html_cs):
    sek = _usek(html_cs, "Laboratorní výsledky", "</table>")
    assert '<span style="color:#C62828;font-weight:700">4.20&nbsp;mmol/L&nbsp;&#8593;</span>' in sek
    assert '#C62828;font-weight:700">2.50' not in sek
    assert "2.50&nbsp;mmol/L</td>" in sek
    assert "laboratoř rozmezí neuvedla" in sek
    assert "je použito výchozí rozmezí aplikace" not in html_cs
    assert "Zvýrazněny jsou jen hodnoty mimo rozmezí, které uvedla laboratoř." in html_cs


@pytest.mark.parametrize("src", ["catalog", None])
def test_lab_bunka_bez_rozmezi_laboratore_bez_barvy_2026_10_06(src):
    assert rh.lab_hodnota_bunka_d76("2.5", "&nbsp;", "mmol/L", "high", src) == "2.5&nbsp;mmol/L"
    assert "#C62828" in rh.lab_hodnota_bunka_d76("2.5", "&nbsp;", "mmol/L", "low", "lab")


# ── S5-119 · dva CGM ─────────────────────────────────────────────────────────

def test_rozpor_dvou_cgm_neutralne_2026_10_06(html_cs):
    sek = _usek(html_cs, "Porovnání dvou CGM senzorů", "Jak se to počítá")
    assert "15,0 %" in sek
    _bez_hodnoticich(sek)


# ── S5-93 / T-05 · zóny GRI ──────────────────────────────────────────────────

@pytest.mark.parametrize("zona", ["green", "red", "dark_red"])
def test_gri_zona_bez_barvy_2026_10_06(zona):
    html = _render("cs", gri_zone=zona)
    radek = _usek(html, "GRI = 3,0", "</tr>")
    assert "zóna " in radek
    _bez_hodnoticich(radek)
    i = html.index("GRI (Glycemia Risk Index)")
    _bez_hodnoticich(html[i:i + 300])
    assert '<tr class="dr w"><td colspan="3">GRI = 3,0' not in html


# ── zbytek D6 · TK ───────────────────────────────────────────────────────────

def test_tk_stage2_bez_cervene_2026_10_06(html_cs):
    karta = _usek(html_cs, "Průměrný TK", "mmHg</div>")
    assert "165/100" in karta
    _bez_hodnoticich(karta)
    i = html_cs.index("Průměrný TK")
    _bez_hodnoticich(html_cs[i - 120:i])


# ── EN bez češtiny ───────────────────────────────────────────────────────────

def test_en_bez_cestiny_2026_10_06(html_en):
    assert _czech_hits(html_en) == []
    for nove in ("Flagged days (internal indicator):", "Mean score 80",
                 "Days with a temperature deviation above +", "Body Battery versus hypoglycaemia",
                 "the laboratory did not state a range"):
        assert nove in html_en, nove
    assert "Red Flag" not in html_en
