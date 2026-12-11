"""⭐ D8-8 (6. 10. 2026) — vrácené cíle a kategorie (rozhodnutí majitele 5–7).

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D7-D8-REPORT-2026-10-06.md``
oddíl „#### D8-8"; zdroje 1:1 ``ZDROJE-DOPLNEK-D8.md`` (LX5-01 až LX5-04)
a L4-21. D6-8 tyto texty smazal (ruční „ADA 2024/2025" bez zdroje) — teď se
vracejí JEN s citací a JEN v podobě, kterou dovoluje zdroj:

- HbA1c: „cil < 7 % pro mnoho dospelych (ADA)" + LX5-01, čára „< 7 % (ADA)";
  od 65 let „zdravi seniori < 7,0–7,5 %, slozitejsi zdravotni stav < 8,0 %
  (ADA 2026)" + L4-21, čára 7,5;
- PPG: kapilární cíl ADA 1–2 h po začátku jídla < 10,0 jako přibližné
  srovnání + LX5-01 (⛔ „cil" u CGM karty);
- TK: cíl < 130/80 PŘI LÉČBĚ + LX5-02, čáry 130 / 80 „cil ADA pri lecbe";
  ⛔ kategorie TK, ⛔ obarvení;
- BMI: podváha / nadváha / obezita (WHO) jen < 18,5 / ≥ 25 / ≥ 30 + LX5-03,
  18,5–< 25 bez štítku, bez barvy; čára 25 „nadvaha (WHO)";
- spánek: „AASM doporucuje dospelym 7 a vice hodin spanku" + LX5-04.

Modelové situace (OTAZKY-D7-D8, otázky 5–7): HbA1c 7,4 % u 40letého;
70 let ⇒ L4-21; TK 135/85; BMI 26 a 22; spánek 6,2 h.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import html as _html
import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import glucose_stats as gs
from services.report_zdroje import ZDROJE
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc
_CIT = r'<sup class="cit"[^>]*>\[(\d+)\]</sup>'


def _blok() -> dict:
    return {"tir_percent": 80.0, "tbr1_percent": 0.5, "tbr2_percent": 0.0,
            "tar1_percent": 19.5, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": 0.5, "min_cgm": 3.5}


def _bp(sys_: int, dia: int) -> dict:
    rd = [{"date": f"2026-09-{d:02d}T08:00:00", "systolic": sys_, "diastolic": dia,
           "pulse": 70, "classification": "stage1"} for d in range(1, 9)]
    return {"available": True, "count": len(rd), "avg_systolic": float(sys_),
            "avg_diastolic": float(dia), "avg_pulse": 70.0, "max_systolic": sys_,
            "min_systolic": sys_, "classification": "stage1", "trend": "stable",
            "trend_delta_systolic": 0.0, "readings": rd}


def _trend(values: list[float]) -> dict:
    return {"available": True, "count": len(values), "latest": values[-1],
            "trend": "stable",
            "readings": [{"date": f"2026-09-{i + 1:02d}T08:00:00", "value": v}
                         for i, v in enumerate(values)]}


def _render(*, hba1c: float = 7.4, age_group: str = "dospeli", bmi: float = 26.0,
            bp: tuple[int, int] = (135, 85), locale: str = "cs") -> str:
    now = datetime.now(UTC)
    vyska = 180.0
    vaha = round(bmi * (vyska / 100) ** 2, 1)
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0, "age_group": age_group,
                         "weight_kg": vaha, "height_cm": vyska},
        "night_stats": _blok(), "day_stats": _blok(), "late_evening_stats": _blok(),
        "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": [],
        "tir_std_pct": 80.0,
        "sleep_cgm": {"available": True, "r": -0.1, "n": 10, "nights_with_data": 10,
                      "avg_sleep": 6.2, "interpretation": "",
                      "pairs": [{"date": f"2026-09-{d:02d}", "sleep_hours": 6.2,
                                 "morning_cgm": 7.0} for d in range(1, 11)]},
        "ppg_stats": {"avg_peak_cgm": 9.6, "pct_meals_in_range_2h": 60.0,
                      "avg_time_to_peak_min": 55.0, "meal_count_analyzed": 6,
                      "pct_meals_above_10": 40.0},
        "blood_pressure": _bp(*bp),
        "hba1c_trend": _trend([hba1c + 0.2, hba1c]),
        "weight_trend": _trend([vaha, vaha]),
        "bmi_trend": _trend([bmi, bmi]),
    }
    cgm = er.ReportCGMData(
        tir_percent=80.0, tbr1_percent=0.5, tbr2_percent=0.0, tar1_percent=19.5,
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


def _cit_klic(html: str, za_textem: str) -> str:
    """Číslo citace hned za textem."""
    m = re.search(re.escape(za_textem) + _CIT, html)
    assert m, za_textem
    return m.group(1)


def _cit_odkazuje(html: str, za_textem: str, klic: str) -> None:
    """Citace hned za textem má v oddílu „Zdroje" položku s bibliografií ``klic``."""
    cislo = _cit_klic(html, za_textem)
    polozka = f"<b>[{cislo}]</b> " + _html.escape(ZDROJE[klic], quote=False)
    assert polozka in html, (klic, cislo)


@pytest.fixture(scope="module")
def html_40() -> str:
    return _render()


# ── HbA1c ─────────────────────────────────────────────────────────────

def test_hba1c_7_4_dospely_veta_s_citaci_lx5_01_2026_10_06(html_40):
    veta = "HbA1c: cíl &lt;&#160;7&#160;% pro mnoho dospělých (ADA)"
    assert veta in html_40
    _cit_odkazuje(html_40, veta, "LX5-01")
    assert "zdraví senioři" not in html_40
    # ⛔ starý tvar D6-8
    assert "cíl DM1: &lt;7,0" not in html_40 and "ADA 2025" not in html_40


def test_hba1c_graf_cara_7_neutralne_2026_10_06(html_40):
    i = html_40.index("getElementById('hba1cTrendChart')")
    js = html_40[i:html_40.index("})();", i)]
    assert "hba1cCilD88:{type:'line',yMin:7.0,yMax:7.0" in js
    assert "content:'< 7 % (ADA)'" in js
    assert "backgroundColor:'#607D8B'" in js
    assert "#C62828" not in js and "Cíl <7%" not in js


def test_hba1c_70_let_l4_21_misto_7_2026_10_06():
    html = _render(age_group="senior")
    veta = ("HbA1c (65+): zdraví senioři &lt;&#160;7,0&#8211;7,5&#160;%, složitější "
            "zdravotní stav &lt;&#160;8,0&#160;% (ADA 2026)")
    assert veta in html
    _cit_odkazuje(html, veta, "L4-21")
    assert "pro mnoho dospělých" not in html
    i = html.index("getElementById('hba1cTrendChart')")
    js = html[i:html.index("})();", i)]
    assert "yMin:7.5,yMax:7.5" in js and "content:'< 7,5 % (ADA 2026, 65+)'" in js


# ── PPG ───────────────────────────────────────────────────────────────

def test_ppg_kapilarni_ada_jako_srovnani_2026_10_06(html_40):
    veta = ("ADA uvádí pro kapilární glykemii 1&#8211;2 h po začátku jídla &lt;&#160;"
            "10,0&#160;mmol/L; CGM hodnota je přibližně srovnání")
    assert veta in html_40
    _cit_odkazuje(html_40, veta, "LX5-01")
    # CGM karta bez slova „cil" zůstává
    assert "Jídel pod&#160;10,0&#160;za 2 h" in html_40
    assert "Postprandiální cíl:" not in html_40 and "Cíl ADA 2024" not in html_40


# ── TK ────────────────────────────────────────────────────────────────

def test_tk_135_85_cil_pri_lecbe_bez_kategorie_a_cervene_2026_10_06(html_40):
    veta = ("Cíl TK při léčbě hypertenze u diabetu: &lt;&#160;130/80&#160;mmHg, "
            "pokud ho lze bezpečně dosáhnout (ADA 2026)")
    assert veta in html_40
    _cit_odkazuje(html_40, veta, "LX5-02")
    i = html_40.index("Krevní tlak (8 měření)")
    blok = html_40[i:html_40.index("</table>", i)]
    assert ">135/85<" in blok
    for kat in ("Hypertenze", "Zvýšený", "Normální", "stage1", "ACC/AHA", "Klasifikace"):
        assert kat not in blok, kat
    assert "#C62828" not in blok and "#E65100" not in blok


def test_tk_graf_cary_130_80_neutralne_2026_10_06(html_40):
    i = html_40.index("getElementById('bpTrendChart')")
    js = html_40[i:html_40.index("})();", i)]
    assert "tkSysD88:{type:'line',yMin:130,yMax:130" in js
    assert "tkDiaD88:{type:'line',yMin:80,yMax:80" in js
    assert "content:'130 cíl ADA při léčbě'" in js and "content:'80 cíl ADA při léčbě'" in js
    ann = js[js.index("annotation:"):]
    assert "#C62828" not in ann and "#1565C0" not in ann
    assert "Cíl SYS 130" not in js and "Cíl DIA 80" not in js


# ── BMI ───────────────────────────────────────────────────────────────

def test_bmi_26_nadvaha_who_hlavicka_karta_s_citaci_2026_10_06(html_40):
    assert re.search(r"<span>BMI&nbsp;26,0&nbsp;&#8212; nadváha \(WHO\)" + _CIT + "</span>",
                     html_40)
    _cit_odkazuje(html_40, "BMI&nbsp;26,0&nbsp;&#8212; nadváha (WHO)", "LX5-03")
    i = html_40.index("Poslední BMI")
    karta = html_40[i:html_40.index("</div></div>", i)]
    assert re.search(r'<div class="ms">nadváha \(WHO\)' + _CIT + " &#8212; ", karta)
    assert "color:" not in karta.split('class="ms"')[1][:40]


def test_bmi_graf_cara_25_nadvaha_who_2026_10_06(html_40):
    i = html_40.index("getElementById('bmiTrendChart')")
    js = html_40[i:html_40.index("})();", i)]
    assert "bmiWhoD88:{type:'line',yMin:25,yMax:25" in js
    assert "content:'25 nadváha (WHO)'" in js
    assert "#E65100" not in js and "Nadváha 25" not in js


def test_bmi_22_bez_stitku_2026_10_06():
    html = _render(bmi=22.0)
    assert "<span>BMI&nbsp;22,0</span>" in html
    i = html.index("Poslední BMI")
    karta = html[i:html.index("</div></div>", i)]
    assert "(WHO)" not in karta
    for kat in ("podváha (WHO)", "nadváha (WHO)</", "obezita (WHO)"):
        assert kat not in html.split("getElementById('bmiTrendChart')")[0], kat


@pytest.mark.parametrize("bmi,stitek", [(18.4, "podváha (WHO)"), (18.5, ""),
                                        (24.9, ""), (25.0, "nadváha (WHO)"),
                                        (29.9, "nadváha (WHO)"), (30.0, "obezita (WHO)"),
                                        (None, ""), ("x", "")])
def test_bmi_hranice_who_2026_10_06(bmi, stitek):
    assert rh._bmi_kategorie_d88(bmi) == stitek


# ── Spánek ────────────────────────────────────────────────────────────

def test_spanek_veta_aasm_7_a_vice_hodin_2026_10_06(html_40):
    veta = "AASM doporučuje dospělým 7 a více hodin spánku"
    assert veta in html_40
    _cit_odkazuje(html_40, veta, "LX5-04")
    assert "Průměrná délka spánku: 6,2h za noc.</small>" in html_40
    # ⛔ nevracet: 7–9 h, fáze spánku „ref. AASM", kroky 7 500
    for stare in ("Doporučeno: 7-9 hodin", "ideál 7&#8211;9 h", "ref. AASM",
                  "referenc&#237; AASM", "7 500 kroků"):
        assert stare not in html_40, stare


# ── Konstanty a EN ────────────────────────────────────────────────────

def test_cisla_z_konstant_2026_10_06(monkeypatch):
    monkeypatch.setattr(rh, "TK_CIL_LECBA_SYS_D88", 131)
    monkeypatch.setattr(rh, "SPANEK_AASM_H_D88", 8)
    assert "&lt;&#160;131/80&#160;mmHg" in rh.tk_cil_veta_d88()
    assert "dospělým 8 a více hodin" in rh.spanek_aasm_veta_d88()
    assert (rh.HBA1C_CIL_DOSPELI_PCT_D88, rh.HBA1C_CIL_SENIORI_PCT_D88,
            rh.HBA1C_CIL_SENIORI_SLOZITE_PCT_D88, rh.PPG_KAPILARNI_ADA_MMOL_D88,
            rh.BMI_PODVAHA_POD_D88, rh.BMI_NADVAHA_OD_D88, rh.BMI_OBEZITA_OD_D88) == (
        7, (7.0, 7.5), 8.0, 10.0, 18.5, 25.0, 30.0)


def test_klice_katalogu_cs_en_2026_10_06():
    from locales import cs, en
    d88 = [k for k in cs.REPORT_TEXTS if k.startswith("report.d8.cil_")
           or k.startswith("report.d8.bmi_") or k.startswith("report.d8.spanek_")]
    assert len(d88) == 15
    for k in d88:
        assert k in en.REPORT_TEXTS, k
        assert en.REPORT_TEXTS[k] != cs.REPORT_TEXTS[k], k


@pytest.mark.parametrize("age_group", ["dospeli", "senior"])
def test_anglicky_report_bez_cestiny_2026_10_06(age_group):
    html = _render(age_group=age_group, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    for en_txt in ("&#160;mmHg, if it can be safely achieved (ADA 2026)",
                   "BP goal when treating hypertension in diabetes: &lt;&#160;130/80",
                   "&#8212; overweight (WHO)<sup", "content:'25 overweight (WHO)'",
                   "content:'130 ADA treatment goal'",
                   "For capillary glucose, the ADA states 1&#8211;2 h after the start of a meal",
                   "the CGM value is an approximate comparison<sup",
                   "The AASM recommends adults get 7 or more hours of sleep<sup"):
        assert en_txt in html, en_txt
    if age_group == "senior":
        assert "HbA1c (65+): healthy older adults &lt;&#160;" in html
        # 🟡 D8-9: EN desetinná tečka (dřív „8,0").
        assert "&#160;%, more complex health status &lt;&#160;8.0&#160;% (ADA 2026)" in html
        assert "healthy older adults &lt;&#160;7.0&#8211;7.5&#160;%" in html
        assert "8,0&#160;%" not in html and "7,0&#8211;7,5" not in html
    else:
        assert "HbA1c: goal &lt;&#160;7&#160;% for many adults (ADA)<sup" in html
    for cz in ("pro mnoho dospělých", "při léčbě", "nadvaha", "doporučuje dospělým",
               "kapilarni", "přibližně srovnání", "zdraví senioři"):
        assert cz not in html, cz
