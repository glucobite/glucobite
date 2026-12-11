"""⭐ D6-8 (5. 10. 2026, rozhodnutí 4) — doporučení a cíle bez zdroje v registru
se z reportu mažou; zůstává popis dat.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-8":

- S5-40 kroky „Doporuceno: >=7 500 kroku/den pro diabetiky."
- S5-42 spánek „Doporuceno: 7-9 hodin."; S5-70 „(ideal 7–9 h)" v boxu Co zlepšit
- S5-13 / S5-72 fáze spánku: reference AASM, ✓ / ⚠, věta o REM
- S5-08 „Postprandialni cil: … (ADA 2024)" (a stejný cíl v popisu sekce PPG)
- S5-67 cíl HbA1c (ADA 2025); S5-114 kategorie BMI a „WHO"
- S5-68 TK: cíl 130/80 (ADA 2025), „klicove pro prevenci…", ACC/AHA kategorie,
  „Doporuceni: merit…" (pole ``classification`` a ``_classify_bp`` zůstávají)
- S5-44 / S5-103 čáry v grafech „Cil SYS 130", „Cil DIA 80", „Cil <7%",
  „Nadvaha 25" (čára „+0.5°C" u Oury zůstává do D7)
- S5-28 cíl SD (1/3 průměru, × 0,33); S5-29 „Doporuceno: >=85 %" — zůstává
  „Pod 70 % snizuje spolehlivost metrik" + ``cit("L4-01")``

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import glucose_stats as gs

UTC = timezone.utc

_SMAZANE = (
    # S5-40
    "Doporučeno: >=7 500 kroků", "pro diabetiky",
    # S5-42, S5-70
    "Doporučeno: 7-9 hodin", "ideál 7&#8211;9 h",
    # S5-13, S5-72
    # 🟡 D8-8 (6. 10. 2026, rozhodnutí 7): dřív celé „AASM" — D8-8 vrací větu
    # „AASM doporucuje dospelym 7 a vice hodin spanku" + cit("LX5-04")
    # ⇒ hlídají se jen staré tvary (reference fází spánku).
    "ref. AASM", "referenc&#237; AASM", "AASM 2023", "ref 13&#8211;23%", "ref 20&#8211;25%", "ref 47&#8211;60%",
    "ref 7&#8211;9h", "pam&#283;&#357;ov&#233; konsolidace",
    # S5-08
    "Postprandiální cíl:", "Cíl ADA 2024",
    # S5-67
    "cíl DM1: &lt;7,0", "HbA1c cíl dle ADA",
    # S5-68
    "&lt;130/80", "klíčové pro prevenci", "ACC/AHA", "Doporučení: měřit",
    "Hypertenze st.", "<th>Klasifikace</th>",
    # S5-114
    # 🟡 D8-8 (rozhodnutí 6 A): dřív celé „(WHO)" — D8-8 vrací „nadvaha (WHO)"
    # s cit("LX5-03") jen při ≥ 25 ⇒ hlídá se starý tvar (title + „Normalni").
    "Nadváha (WHO)", "Normální (WHO)", "BMI kategorie dle WHO", "dle WHO", "(Nadváha)", "Nadváha", ">Nadváha &#8212;",
    "Obezita", "Podváha",
    # S5-44, S5-103
    "Cíl SYS 130", "Cíl DIA 80", "Cíl <7%", "Nadváha 25",
    # S5-28, S5-29
    "1/3 průměru", "průměr x 0,33", "Doporučeno: >=85%",
)
_CIT = r'<sup class="cit"[^>]*>\[?\d+'


def _blok() -> dict:
    return {"tir_percent": 80.0, "tbr1_percent": 0.5, "tbr2_percent": 0.0,
            "tar1_percent": 19.5, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": 0.5, "min_cgm": 3.5}


def _bp() -> dict:
    rd = [{"date": f"2026-09-{d:02d}T08:00:00", "systolic": 150 + d % 3,
           "diastolic": 95, "pulse": 70, "classification": "stage2"}
          for d in range(1, 9)]
    return {"available": True, "count": len(rd), "avg_systolic": 151.0,
            "avg_diastolic": 95.0, "avg_pulse": 70.0, "max_systolic": 152,
            "min_systolic": 150, "classification": "stage2", "trend": "stable",
            "trend_delta_systolic": 1.0, "readings": rd}


def _trend(values: list[float]) -> dict:
    return {"available": True, "count": len(values), "latest": values[-1],
            "trend": "rising",
            "readings": [{"date": f"2026-09-{i + 1:02d}T08:00:00", "value": v}
                         for i, v in enumerate(values)]}


def _render(locale: str = "cs") -> str:
    now = datetime.now(UTC)
    tir = 80.0
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0,
                         "weight_kg": 90.0, "height_cm": 180.0},
        "night_stats": _blok(), "day_stats": _blok(), "late_evening_stats": _blok(),
        "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": [],
        "tir_std_pct": tir,
        # S5-40 kroky
        "activity_cgm": {"available": True, "r": -0.35, "n": 12, "interpretation": "",
                         "avg_steps": 6200,
                         "pairs": [{"steps": 5000 + i * 200, "cgm": 7.5} for i in range(12)]},
        # S5-42 spánek
        "sleep_cgm": {"available": True, "r": -0.1, "n": 10, "nights_with_data": 10,
                      "avg_sleep": 6.4, "interpretation": "",
                      "pairs": [{"date": f"2026-09-{d:02d}", "sleep_hours": 6.4,
                                 "morning_cgm": 7.0} for d in range(1, 11)]},
        # S5-13, S5-72 fáze (deep i REM pod dřívější „referencí")
        "sleep_phases": {"has_enough_data": True, "nights_with_phases": 6,
                         "avg_deep_pct": 10.0, "avg_rem_pct": 18.0,
                         "avg_light_pct": 62.0, "avg_sleep_hours": 6.4},
        # S5-08 PPG
        "ppg_stats": {"avg_peak_cgm": 9.6, "pct_meals_in_range_2h": 60.0,
                      "avg_time_to_peak_min": 55.0, "meal_count_analyzed": 6,
                      "pct_meals_above_10": 40.0},
        # S5-68, S5-67, S5-114
        "blood_pressure": _bp(),
        "hba1c_trend": _trend([7.4, 7.6, 7.8]),
        "weight_trend": _trend([88.0, 89.0, 90.0]),
        "bmi_trend": _trend([27.2, 27.5, 27.8]),
        # S5-70: Wellness se slabým spánkem ⇒ box „Co zlepsit"
        "gbite_wellness": {
            "score": 55, "interpretation": "Průměrný — sledujte trendy",
            "components": {
                "tir": {"contribution": 28, "included": True, "status": "included"},
                "hypo_free": {"contribution": 18, "included": True, "status": "included",
                              "days": 13, "total": 14, "measured_days": 14},
                "sleep": {"value": 40, "contribution": 6, "included": True,
                          "status": "included"},
            },
            "computed_from": {"n_included": 3, "n_total": 3, "weight_total": 65,
                              "expected": ["tir", "hypo_free", "sleep"],
                              "sources": ["CGM", "Oura Ring"]},
        },
    }
    cgm = er.ReportCGMData(
        tir_percent=tir, tbr1_percent=0.5, tbr2_percent=0.0, tar1_percent=19.5,
        below_target_percent=0.5, total_readings=4000, avg_glucose=7.0,
        sd_glucose=2.4, sensor_active_percent=80.0, gmi_percent=6.8, gri=25.0)
    cgm.gri_zone = gs.gri_zone(25.0)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(), cgm=cgm,
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(), advanced=adv)
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


@pytest.fixture(scope="module")
def html_cs() -> str:
    return _render()


def test_render_obsahuje_vsechny_sekce_d6_8_2026_10_05(html_cs):
    """Stráž, že render opravdu vykreslil sekce, které bod mění."""
    for sekce in ("Fyzická aktivita x Glykemie", "Průměrná délka spánku: 6,4h za noc.",
                  "Slo&#382;en&#237; sp&#225;nku (6", "Postprandiální glykemie (PPG)",
                  "Krevní tlak (8 měření)", "Poslední HbA1c", "Poslední BMI",
                  # 🟡 D8-5 (6. 10. 2026, S5-70 / S5-71): box „Co zlepsit" → „Nejslabsi
                  # slozky skore" (jen jména složek, bez rad); stráž renderu zůstává.
                  "Nejslabší složky skóre", "Aktivita senzoru"):
        assert sekce in html_cs, sekce
    assert "Co zlepšit" not in html_cs


@pytest.mark.parametrize("text", _SMAZANE)
def test_smazany_text_neni_v_cz_reportu_2026_10_05(html_cs, text):
    assert text not in html_cs, text


def test_kroky_spanek_popis_dat_zustava_2026_10_05(html_cs):
    # 🟡 R-1.8 (7. 10. 2026, DO-3): CZ tisíce mezerou — dřív „6,200" (čárka
    # se v češtině čte jako desetinná), teď „6 200"; popis dat zůstává.
    # 1428 (28. 10. 2026): tisíce nezlomitelnou mezerou `&#160;` (nerozdělí se na konci řádku).
    assert "Průměrný počet kroků za den: 6&#160;200 kroků.</span>" in html_cs
    assert "Průměrný počet kroků za den: 6,200 kroků." not in html_cs
    assert "Průměrná délka spánku: 6,4h za noc.</small>" in html_cs
    # 🟡 D8-5 (6. 10. 2026, S5-70): rada „spankova hygiena … tma a chlad
    # v loznici" (D6-8 ji jen zkrátil) smazána celá — box ukazuje jen jména
    # nejslabších složek. Popis dat (kroky, délka spánku) výš zůstává.
    assert "dostatečná délka, tma a chlad v ložnici" not in html_cs
    assert "spánková hygiena" not in html_cs
    assert "<li style=\"margin:4px 0\"><b>Spánek</b></li>" in html_cs


def test_faze_spanku_jen_procenta_bez_znacek_2026_10_05(html_cs):
    i = html_cs.index("Slo&#382;en&#237; sp&#225;nku (6")
    blok = html_cs[i:html_cs.index("Pr&#367;m. d&#233;lka", i) + 40]
    for pct in (">10.0%<", ">18.0%<", ">62.0%<", ">6.4h<"):
        assert pct in blok, pct
    assert "&#10003;" not in blok and "&#9888;" not in blok
    assert "pod referenc" not in blok


def test_tk_hodnoty_a_trend_zustavaji_bez_kategorie_2026_10_05(html_cs):
    i = html_cs.index("Krevní tlak (8 měření)")
    blok = html_cs[i:html_cs.index("</table>", i)]
    assert ">151/95<" in blok and "mmHg</div>" in blok
    assert "<th>Datum</th><th>TK (mmHg)</th><th>Puls</th></tr>" in blok
    assert "Stabilní" in blok
    # pole v datech a klasifikace v export_report zůstávají
    assert callable(er._classify_bp)


def test_bmi_jen_cislo_2026_10_05(html_cs):
    # 🟡 D8-8 (6. 10. 2026, rozhodnutí 6 A): dřív `"BMI&nbsp;27.8</span>" in html_cs`
    # — BMI 27,8 (≥ 25) teď nese „— nadvaha (WHO)" + cit("LX5-03"), bez barvy.
    assert "BMI&nbsp;27,8&nbsp;&#8212; nadváha (WHO)<sup" in html_cs  # hlavička (90 kg / 180 cm)
    assert "BMI&nbsp;27.8&nbsp;(Nad" not in html_cs                  # starý tvar AUDIT-FIX
    i = html_cs.index("Poslední BMI")
    karta = html_cs[i:html_cs.index("</div></div>", i)]
    assert ">27,8<" in karta
    assert "Nadváha" not in karta


def test_grafy_bez_cilovych_car_oura_zustava_2026_10_05():
    import inspect
    src = inspect.getsource(rh)
    # D8-8 (6. 10. 2026) vrací čáry JINÝMI popisky s citovaným zdrojem
    # (tkSysD88 / tkDiaD88 / hba1cCilD88 / bmiWhoD88, neutrálně) — hlídá je
    # test_d8_8_cile_kategorie_2026_10_06.py; staré popisky dál ne.
    for cara in ("Cíl SYS 130", "Cíl DIA 80", "content:'Cíl <7%'", "Nadváha 25",
                 "sysTarget", "diaTarget", "who25"):
        assert cara not in src, cara
    # 🟡 D7-6 (6. 10. 2026, S5-75): čára „+0.5°C" u Oury D7-6 odstranil
    # (dřív `in src` — „Oura až v D7") ⇒ záporná kontrola.
    assert "content:'+0.5°C'" not in src


def test_pokryti_senzoru_70_s_citaci_bez_85_2026_10_05(html_cs):
    assert re.search(r"Pod 70% snižuje spolehlivost metrik" + _CIT, html_cs)
    assert re.search(r"Pod 70% berte metriky s rezervou" + _CIT, html_cs)
    assert "85%" not in html_cs.split("Aktivita senzoru")[1][:600]


def test_sd_definice_zustava_bez_cile_2026_10_05(html_cs):
    assert "<b>SD</b> = směrodatná odchylka glykemie" in html_cs
    assert "Průměrná vzdálenost hodnot od průměru.</td>" in html_cs


def test_anglicky_report_bez_cestiny_d6_8_2026_10_05():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en")
    assert _czech_hits(html) == []
    # nové / zkrácené fragmenty D6-8 jsou přeložené
    for en_txt in ("Mean number of steps per day: 6,200 steps.", "6.4h per night.",
                   # 🟡 D8-5 (S5-70): dřív „<b>Sleep</b> is low. Sleep hygiene helps:".
                   "Weakest score components",
                   "Postprandial peak = highest CGM value within 2h after the meal. Analysis of",
                   "HbA1c is a long-term indicator of glycaemic control; BMI",
                   "Source: manual records in the app.",
                   "Overview of blood pressure readings for the reporting period.",
                   "<b>SD</b> = standard deviation of glucose",
                   "Mean distance of values from the mean.",
                   "Below 70% reduces the reliability of metrics<sup",
                   "readings. Below 70%, interpret metrics with caution<sup"):
        assert en_txt in html, en_txt
    for cz in ("kroků.", "h za noc", "je nízký", "Průměrná vzdálenost",
               "Historický přehled", "Zdroj: ruční", "Přehled měření krevního",
               "směrodatná odchylka", "s aktivním CGM", "berte metriky"):
        assert cz not in html, cz
    assert "Sleep hygiene" not in html  # 🟡 D8-5 (S5-70)
    # Zbylá „ADA 2024 / 2025" mimo řádky D6-8 (TIR cíl, pediatrie, úspěšnost
    # jídel …) tu záměrně nehlídáme — nejsou předmětem D6-8.
    # 🟡 D8-8 (6. 10. 2026): dřív i "AASM", "130/80", "(WHO)" — D8-8 je vrací
    # s citací (LX5-04, LX5-02, LX5-03); hlídají se staré tvary.
    for en_txt in ("Recommended: 7-9", "7,500 steps", "7 500", "AASM reference", "ACC/AHA",
                   "&lt;130/80 mmHg (ADA", "Overweight (WHO)", "Overweight", "Obesity", "Underweight",
                   "Postprandial target", ">=85%", "1/3 of the mean", "0.33"):
        assert en_txt not in html, en_txt
