"""⭐ D8-6 (6. 10. 2026) — prahy zjištění (rozhodnutí majitele 4, T-28).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-6": číslo ze zdroje, kde je (noční hyperglykémie po pozdním
jídle 9,0 → 10,0, L4-01); jinak práh BEZE ZMĚNY + štítek „pravidlo GlucoBite"
(`report.d8.pravidlo_gb`, `prah_gb_d86`), pryč „typicky".

Modelová situace (OTAZKY-D7-D8, otázka 4): po pozdní večeři je noční glykémie
9,5 ⇒ dřív „noční hyperglykémie", teď ne; 10,5 ⇒ ano.

Každý test „dnes spadne → po opravě projde" (kromě pojistek „práh beze
změny", které procházejí i před). Bez DB (``--noconftest``).
"""
from __future__ import annotations

import inspect
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from tests.test_d8_2_citace_2026_10_06 import _cituje
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc
_BACKEND = Path(__file__).resolve().parents[1]
_REPO = _BACKEND.parent

STITEK = "&#8212; pravidlo GlucoBite)"


def _render(extra: dict, locale: str = "cs", *, period_days: int = 14) -> str:
    """Report s minimem dat + ``extra`` (spouštěč jednoho zjištění)."""
    now = datetime.now(UTC)
    a = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
         "tir_std_pct": 80.0}
    a.update(extra)
    data = er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.0,
            sd_glucose=2.0, cv_percent=30.0, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=period_days),
        advanced=a,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


# ── zjištění v souhrnu a pravidla (S5-105, S5-21, S5-22) ─────────────────────

BOLUS_TIMING = {"bolus_timing": {"avg_min": 12, "count": 10, "buckets": {}}}
OZNACENE = {"red_flag_count": 4,
            "red_flag_days": ["2026-09-01", "2026-09-02", "2026-09-03", "2026-09-04"]}
VYNECHANE = {"missed_bolus": {"total_meals": 20, "missed_count": 4,
                              "missed_pct": 20.0, "events": []}}
SPIKE = {"ppg_stats": {"avg_peak_cgm": 11.0, "pct_meals_in_range_2h": 60.0,
                       "avg_time_to_peak_min": 50.0, "meal_count_analyzed": 6,
                       "pct_meals_above_10": 40.0}}


def test_bolus_timing_stitek_v_souhrnu_i_pravidle_2026_10_06():
    html = _render(BOLUS_TIMING)
    stitek = " (práh zjištění &gt;&#160;+5 min &#8212; pravidlo GlucoBite)"
    assert ("průměr +12 min po jídle. Načasování bolusu vůči jídlu probrat s lékařem."
            + stitek) in html
    assert ("Průměrný bolus podán +12 min po jídle. Načasování bolusu vůči jídlu probrat "
            "s lékařem." + stitek) in html


def test_bolus_timing_prah_beze_zmeny_2026_10_06():
    """Pojistka: +5 min se nespustí (práh > 5 beze změny)."""
    html = _render({"bolus_timing": {"avg_min": 5, "count": 10, "buckets": {}}})
    assert "Bolus timing:</strong> průměr" not in html
    assert "Průměrný bolus podán" not in html


def test_oznacene_dny_stitek_a_prah_beze_zmeny_2026_10_06():
    html = _render(OZNACENE)
    assert ("2026-09-04). (práh zjištění &gt;&#160;3 &#8212; pravidlo GlucoBite)"
            in html)
    tri = _render(dict(OZNACENE, red_flag_count=3))
    assert "Označené dny (interní ukazatel):</strong>" not in tri


def test_vynechane_bolusy_stitek_a_prah_beze_zmeny_2026_10_06():
    html = _render(VYNECHANE)
    assert ("Zkontrolujte návyk skenování pera pred/po jídle. (práh zjištění "
            "&gt;&#160;15 % &#8212; pravidlo GlucoBite)") in html
    pod = _render({"missed_bolus": dict(VYNECHANE["missed_bolus"], missed_pct=15.0)})
    assert "Vynechané bolusy:</strong>" not in pod


def test_spike_stitek_a_prah_beze_zmeny_2026_10_06():
    html = _render(SPIKE)
    assert ("40% jídel s CGM > 10,0 za 2h. Načasování bolusu vůči jídlu probrat s lékařem. "
            "(práh zjištění &gt;&#160;30 % &#8212; pravidlo GlucoBite)") in html
    pod = _render({"ppg_stats": dict(SPIKE["ppg_stats"], pct_meals_above_10=30.0)})
    assert "Postprandiální spike:</strong>" not in pod


def test_prahy_z_konstant_2026_10_06(monkeypatch):
    monkeypatch.setattr(rh, "BOLUS_TIMING_PRAH_MIN_D86", 15)
    html = _render(BOLUS_TIMING)
    assert "Průměrný bolus podán" not in html  # 12 už není nad prahem
    monkeypatch.setattr(rh, "BOLUS_TIMING_PRAH_MIN_D86", 10)
    assert "(práh zjištění &gt;&#160;+10 min " in _render(BOLUS_TIMING)


# ── večerní bolus → hypo (S5-127, M249) ──────────────────────────────────────

def _occ(den: str, b: str, h: str) -> dict:
    return {"date": den, "bolus_time": b, "bolus_amount": 2.0, "hypo_time": h,
            "hypo_nadir": 3.3, "minut_od_davky": 150, "okno": "pozdni_vecer",
            "pres_pulnoc": False, "limit_parovani_min": 300}


VECERNI = {
    "night_stats": {"post_late_bolus_hypo": 2, "tir_percent": 90.0, "reading_count": 500,
                    "min_cgm": 3.3},
    "night_bolus_hypo_pattern": {
        "pattern_count": 3, "warning": True,
        "occurrences": [_occ("2026-09-20", "20:10", "22:40"),
                        _occ("2026-09-22", "20:00", "22:30"),
                        _occ("2026-09-25", "21:00", "23:30")],
        "limit_parovani_min_od": 300, "limit_parovani_min_do": 300,
        "limit_zdroj": "nastavení"},
}


def test_vecerni_bolus_bez_sipky_se_stitkem_2026_10_06():
    html = _render(VECERNI)
    assert "&#8594;hypo" not in html
    # ⭐ R2-11 (29. 10. 2026): český report — desetinná čárka i u dávky („2,0U")
    assert "09-20 bolus 2,0U 20:10, hypo 22:40 (150 min, okno: pozdní večer)" in html
    assert ("(150 min, okno: pozdní večer) (souvislost, ne příčina). Probrat s lékařem. "
            "(práh zjištění &#8805;&#160;2&times; &#8212; pravidlo GlucoBite)") in html
    assert ("Noční hypoglykemie 2&times; předcházelo podání bolusu 1-3h před spaním. "
            "Probrat s lékařem. (práh zjištění &#8805;&#160;2&times; &#8212; pravidlo "
            "GlucoBite)") in html


def test_vecerni_bolus_prah_beze_zmeny_2026_10_06():
    """Pojistka: 1× ⇒ pravidlo „1–3 h před spaním" se neukáže (> 1 beze změny)."""
    adv = {"night_stats": dict(VECERNI["night_stats"], post_late_bolus_hypo=1)}
    assert "předcházelo podání bolusu 1-3h před spaním" not in _render(adv)


# ── pozdní jídlo → noční hyperglykémie (S5-50: 9,0 → 10,0) ──────────────────

def _ew(pct_d86, *, stary=75.0) -> dict:
    ew = {"days_with_data": 7, "avg_first_meal_hour": 8.0, "avg_last_meal_hour": 20.5,
          "avg_window_hours": 12.5, "late_eating_days": 4,
          "late_meal_night_hyper_pct": stary}
    if pct_d86 is not None:
        ew["late_meal_night_hyper_pct_d86"] = pct_d86
    return {"eating_window": ew}


def test_pozdni_jidlo_prah_10_s_citaci_2026_10_06():
    html = _render(_ew(60.0))
    i = html.index("pozdní jídlo</b> (po 19:00). V <b>60%</b>")
    box = html[i:html.index("</div>", i)]
    assert "těchto nocí následovala noční hyperglykemie (průměr nocí nad 10,0 mmol/L<sup" in box
    assert _cituje(html, "(průměr nocí nad 10,0 mmol/L", "L4-01")
    # 🟡 RUN8 B4 (R-1.3, 5. 11. 2026): „Casovani vecere probrat s lekarem." z boxu
    # pryč — pod boxem zůstává jedna obecná věta (dřív dvě podobné).
    assert " nebo maximum nad 11,0 mmol/L). (práh zjištění" in box
    assert "Časování večeře probrat" not in box
    assert ("(práh zjištění &gt;&#160;50 % nocí; maximum a čas pozdního jídla "
            "&#8212; pravidlo GlucoBite)") in box
    assert "9,0" not in box


def test_pozdni_jidlo_9_5_uz_neni_hyper_2026_10_06():
    """Model: noci s průměrem 9,5 ⇒ staré pole 75 % (box dřív), nové 40 % ⇒ bez boxu."""
    html = _render(_ew(40.0, stary=75.0))
    assert "pozdní jídlo</b> (po 19:00)" not in html
    assert "CGM &gt;9,0" not in html


def test_pozdni_jidlo_bez_noveho_pole_bez_boxu_2026_10_06():
    """Cache před D8-6 (jen staré pole s 9,0) ⇒ box se nekreslí (⛔ starý práh)."""
    html = _render(_ew(None, stary=75.0))
    assert "pozdní jídlo</b> (po 19:00)" not in html


def _noc(local_day: datetime, hodnoty: list) -> list:
    """CGM hodnoty v noci 22:00–04:00 (Praha, CEST = UTC+2) po ``local_day``."""
    start = local_day.replace(hour=23) - timedelta(hours=2)  # 23:00 lokálně
    return [SimpleNamespace(timestamp=start + timedelta(minutes=30 * i), value=v)
            for i, v in enumerate(hodnoty)]


@pytest.mark.parametrize("noc, stary, novy", [
    ([9.5, 9.5, 9.5, 9.5], 100.0, 0.0),        # model 9,5: dřív ano, teď ne
    ([10.5, 10.5, 10.5, 10.5], 100.0, 100.0),  # 10,5: ano
    ([9.5, 9.5, 9.5, 11.5], 100.0, 100.0),     # maximum > 11,0 (pravidlo GlucoBite)
    ([8.0, 8.0, 8.0, 8.0], 0.0, 0.0),
])
def test_eating_window_nove_pole_10_stare_beze_zmeny_2026_10_06(noc, stary, novy):
    den = datetime(2026, 9, 20, tzinfo=UTC)
    jidlo = den.replace(hour=18, minute=30)  # 20:30 lokálně ⇒ pozdní jídlo
    res = er._calc_eating_window([jidlo], _noc(den, noc))
    assert res["late_meal_night_hyper_pct"] == stary   # staré pole (9,0) beze změny
    assert res["late_meal_night_hyper_pct_d86"] == novy


def test_konstanty_pozdniho_jidla_2026_10_06():
    assert er.NOCNI_HYPER_PRUMER_D86 == er.STD_TIR_HIGH == rh.STD_TIR_HIGH == 10.0
    assert er.NOCNI_HYPER_MAX_D86 == rh.POZDNI_JIDLO_MAX_D86 == 11.0


# ── kvalita jídelních dat (S5-102 / T-28) ────────────────────────────────────

#: Agregáty jídel (banner kvality se kreslí v sekci „Jídla — historický přehled").
JIDLA = {"meal_aggregates": [
    {"meal_name": "Pizza", "avg_auc": 650.0, "median_auc": 600.0, "occurrence_count": 5,
     "tar_contribution_pct": 42.0, "tar_count": 4, "tar_total": 5, "tar_rate_pct": 80.0},
    {"meal_name": "Jogurt", "avg_auc": 150.0, "median_auc": 140.0, "occurrence_count": 4,
     "tar_contribution_pct": 5.0, "tar_count": 0, "tar_total": 4, "tar_rate_pct": 0.0}]}

@pytest.mark.parametrize("uroven", ["critical", "low", "acceptable"])
def test_kvalita_jidel_prah_glucobite_2026_10_06(uroven):
    html = _render(dict(JIDLA, meal_quality={"quality_level": uroven, "meal_quality_low": True}))
    assert "(práh GlucoBite: &gt;80% dní se záznamem).</div>" in html
    assert "cíl: &gt;80% dní" not in html


# ── laboratoř (S5-115) ───────────────────────────────────────────────────────

def test_laborator_stary_zaznam_stitek_2026_10_06():
    html = _render({
        "gmi_lab_hba1c": {"lab_hba1c_pct": 7.4, "gmi_pct": 7.0, "gmi_mmolmol": 53,
                          "delta_pct": -0.4, "lab_date": "2026-03-01", "stale": True},
        "gmi_hba1c_delta": {"reliable": False, "gmi_pct": 7.0, "lab_hba1c": 7.4,
                            "delta": -0.4, "lab_date": "2026-03-01", "days_since_lab": 200},
    })
    assert ("je pouze orientační. (&gt;&#160;120 dní &#8212; pravidlo GlucoBite)</div>"
            in html)
    assert ("(200&nbsp;dn&#237;) &#8212; star&#253; z&#225;znam (&gt;&#160;120 dní "
            "&#8212; pravidlo GlucoBite); k diskusi s l&#233;ka&#345;em") in html
    assert "(&gt;4&nbsp;m&#283;s&#237;ce)" not in html


def test_laborator_prah_je_kopie_export_report_2026_10_06():
    src = inspect.getsource(er)
    assert f'"stale": _days_lab_lb > {rh.LAB_STARY_DNI_D86}' in src
    assert f'"reliable": _days_since_lab_rd <= {rh.LAB_STARY_DNI_D86}' in src


# ── stravovací okno IF (S5-116) ──────────────────────────────────────────────

def test_stravovaci_okno_if_stitek_2026_10_06():
    html = _render({"eating_window": {
        "days_with_data": 7, "avg_first_meal_hour": 9.0, "avg_last_meal_hour": 15.5,
        "avg_window_hours": 6.5, "late_eating_days": 0}})
    assert ("Krátké stravovací okno (&lt;&#160;10 h &#8212; pravidlo GlucoBite) "
            "odpovídající vzorci přerušovaného půstu (IF).") in html
    assert ("krátké stravovací okno odpovídá IF vzorci (&lt;&#160;10 h &#8212; "
            "pravidlo GlucoBite).</div>") in html
    assert "(&lt;10h)" not in html


# ── označené dny — legenda Wellness (S5-21) ──────────────────────────────────

def test_legenda_oznacenych_dni_stitek_2026_10_06():
    from tests import test_d7_6_interni_skore_nositelna_2026_10_06 as d76
    html = d76._render()
    # 🟡 R-1.7 (6. 10. 2026, DO-16): Body Battery (škála 0–100) bez „%" —
    # dřív „BB &lt;25%".
    assert ("(interní ukazatel: TIR &lt;50% nebo BB &lt;25 nebo výrazná hypo; "
            "pravidlo GlucoBite).<br>") in html or (
        "(interní ukazatel: TIR &lt;50% nebo výrazná hypo; pravidlo GlucoBite).<br>" in html)
    assert "nebo výrazná hypo).<br>" not in html
    assert "BB &lt;25%" not in html


def test_legenda_oznacenych_dni_obe_varianty_ve_zdroji_2026_10_06():
    src = inspect.getsource(rh._build_html)
    # 🟡 R-1.7 (DO-16): varianta s BB končí „{OZNACENY_DEN_BB_D86} nebo …"
    # (bez „%") ⇒ počítá se společný konec obou variant.
    assert src.count(" nebo výrazná hypo; {PRAVIDLO_GB_D8}).<br>") == 2
    assert src.count("% nebo výrazná hypo; {PRAVIDLO_GB_D8}).<br>") == 1
    assert "{OZNACENY_DEN_BB_D86}%" not in src
    assert "TIR &lt;50%" not in src


# ── karty vzorců z dat (S5-84 ranní vzestup, S5-85 noční hypo, „typicky") ────

def _vzorce(adv: dict, locale: str = "cs") -> list[dict]:
    token = er._report_locale_var.set(locale)
    try:
        return er._detect_patterns(adv)
    finally:
        er._report_locale_var.reset(token)


ADV_VZORCE = {
    "dawn": {"detected": True, "median": 2.1, "dni": 5},
    "hypo_count": 5, "hypo_nocturnal": 3,
    "basal_nocturnal": {"has_basal": True, "noc_tbr": 6.0, "med_hour": 21,
                        "units_per_day": 14, "spread_h": 1},
}


def _karta(vzorce, zacatek: str) -> dict:
    return next(p for p in vzorce if p["title"].startswith(zacatek))


def test_ranni_vzestup_stitek_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Ranní vzestup")
    assert k["text"].endswith(
        "Ranní vzestup probrat s lékařem. Práh zjištění: medián vzestupu nad 1,5 mmol/L "
        "aspoň ze 3 dní (pravidlo GlucoBite).")


def test_nocni_hypo_stitek_a_prah_beze_zmeny_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Hypoglykémie v noci")
    assert k["text"].endswith(
        "Práh zjištění: aspoň 40 % hypoglykémií v noci, aspoň 2 noční a 3 celkem "
        "(pravidlo GlucoBite).")
    # pojistka: 1 z 3 (33 %) se nespustí
    assert not [p for p in _vzorce(dict(ADV_VZORCE, hypo_count=3, hypo_nocturnal=1))
                if p["title"].startswith("Hypoglykémie v noci")]


def test_bazal_bez_typicky_2026_10_06():
    k = _karta(_vzorce(ADV_VZORCE), "Bazál a noční")
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („aplikujete")
    assert "inzulín aplikujete kolem 21:00, průměrně" in k["text"]
    assert "aplikuješ" not in k["text"]
    assert "typicky" not in k["text"]


def test_vzorce_anglicky_2026_10_06():
    v = _vzorce(ADV_VZORCE, "en")
    texty = " ".join(p["title"] + " " + p["text"] for p in v)
    assert _czech_hits(texty) == [], _czech_hits(texty)
    assert ("Finding threshold: median rise above 1.5 mmol/L from at least 3 days "
            "(GlucoBite rule).") in texty
    assert ("Finding threshold: at least 40% of hypoglycaemias overnight, at least 2 "
            "overnight and 3 in total (GlucoBite rule).") in texty
    assert "usually administered" not in texty


# ── anglický report a katalog ────────────────────────────────────────────────

VSE = {**BOLUS_TIMING, **VYNECHANE, **VECERNI, **_ew(60.0), **JIDLA,
       "meal_quality": {"quality_level": "critical", "meal_quality_low": True},
       "gmi_hba1c_delta": {"reliable": False, "gmi_pct": 7.0, "lab_hba1c": 7.4,
                           "delta": -0.4, "lab_date": "2026-03-01", "days_since_lab": 200}}


def test_anglicky_report_bez_cestiny_2026_10_06():
    html = _render(VSE, "en")
    assert _czech_hits(html) == [], _czech_hits(html)
    for en_txt in ("(finding threshold &gt;&#160;+5 min &#8212; GlucoBite rule)",
                   "(finding threshold &gt;&#160;15 % &#8212; GlucoBite rule)",
                   "(finding threshold &#8805;&#160;2&times; &#8212; GlucoBite rule)",
                   # 🟡 D8-9 (6. 10. 2026, T-30): EN desetinná tečka (dřív „10,0" / „11,0").
                   "of these nights were followed by overnight hyperglycaemia (night mean above 10.0 mmol/L",
                   " or maximum above 11.0 mmol/L). (finding threshold",  # 🟡 RUN8 B4 (R-1.3)
                   "of nights; the maximum and the late-meal time &#8212; GlucoBite rule)",
                   "(GlucoBite threshold: &gt;80% of days with records).",
                   "&#8212; old record (&gt;&#160;120 days &#8212; GlucoBite rule); for discussion",
                   "(context, not cause). Discuss with the clinician. (finding threshold"):
        assert en_txt in html, en_txt
    for stare in ("&#8594;hypo", "CGM &gt;9.0", "target: &gt;80%", "&gt;4&nbsp;months",
                  "above 10,0 mmol/L", "above 11,0 mmol/L"):  # 🟡 D8-9
        assert stare not in html, stare


def test_anglicky_stravovaci_okno_a_legenda_2026_10_06():
    html = _render({"eating_window": {
        "days_with_data": 7, "avg_first_meal_hour": 9.0, "avg_last_meal_hour": 15.5,
        "avg_window_hours": 6.5, "late_eating_days": 0}}, "en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert ("Short eating window (&lt;&#160;10 h &#8212; GlucoBite rule) consistent with an "
            "intermittent fasting (IF) pattern.") in html
    from tests import test_d7_6_interni_skore_nositelna_2026_10_06 as d76
    html2 = d76._render("en")
    assert _czech_hits(html2) == [], _czech_hits(html2)
    assert "or marked hypo; GlucoBite rule).<br>" in html2


NOVE_KLICE_REPORT = (
    "report.d8.prah_zjisteni", "report.d8.pozdni_noci_prumer_nad",
    "report.d8.nebo_maximum_nad", "report.d8.pozdni_prah_noci", "report.d8.dq_kriticka",
    "report.d8.dq_nizka", "report.d8.dq_prijatelna", "report.d8.lab_stary_zaznam",
    "report.d8.lab_k_diskusi", "report.d8.ew_kratke_okno", "report.d8.ew_if_analyza",
    "report.d8.ew_if_karta", "report.d8.wl_sloupce_tir", "report.d8.wl_nebo_bb",
    "report.d8.wl_nebo_vyrazna_hypo", "report.d8.wl_popis_s_bb_slozky",
)


def test_nove_klice_cs_en_2026_10_06():
    for k in NOVE_KLICE_REPORT:
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k
    for k in ("report.d8.dawn_prah", "report.d8.nocni_hypo_prah"):
        assert k in cs.MESSAGES and k in en.MESSAGES, k
    assert cs.REPORT_TEXTS["report.d8.prah_zjisteni"] == rh.PRAH_ZJISTENI_D86
    assert cs.REPORT_TEXTS["report.d8.pravidlo_gb"] == rh.PRAVIDLO_GB_D8
    # staré klíče zůstávají (úklid po 31. 10.)
    for k in ("report.p3b.these_nights_were_followed_overnight_hyperglycae",
              "report.p3b.days_records_midi_tar_rate_bolus", "report.b25.ew_if",
              "report.p3b.days_old_record_4_months_discussion", "report.d7.wl_popis_s_bb"):
        assert k in cs.REPORT_TEXTS, k


# ── pojistka: nové pole a prahy nečte zmrazené měření, dávka ani mobil ───────

@pytest.mark.parametrize("soubor", [
    "backend/services/historie_rozpad.py",
    "backend/services/meal_protocol_service.py",
    "backend/services/meal_protocol_rebuild.py",
    "backend/services/bolus_calculator_service.py",
    "backend/services/iob_service.py",
])
def test_zmrazene_a_davka_necte_prahy_d86_2026_10_06(soubor):
    src = (_REPO / soubor).read_text(encoding="utf-8")
    for jmeno in ("late_meal_night_hyper", "eating_window", "NOCNI_HYPER_",
                  "NOCNI_HYPO_MIN", "_D86"):
        assert jmeno not in src, (soubor, jmeno)


def test_mobil_necte_pole_reportu_2026_10_06():
    hity = []
    for p in (_REPO / "mobile" / "lib").rglob("*.dart"):
        t = p.read_text(encoding="utf-8", errors="ignore")
        if "late_meal_night_hyper" in t or "night_bolus_hypo_pattern" in t:
            hity.append(str(p))
    assert hity == []
