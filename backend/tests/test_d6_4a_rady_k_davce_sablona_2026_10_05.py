"""⭐ D6-4a (5. 10. 2026) — rady k dávce a příčiny v šabloně → popis dat.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-4" (P1 soupisu), část v ``routers/report_html.py``:

* S5-06 rebound: verdikt „Vysoké / Střední / Nízké riziko rebound
  hyperglykémie" s barvou, věta o příčině, „Cíl: < 30 %", karta s barvou
  a „> 30 % naznačuje překorigování" → „Vzestup nad 10,0 mmol/L následoval
  po N z M hypo epizod (X %)." bez barvy;
* S5-08 PPG: „Průměrný peak > 10,0 naznačuje nedostatečný nebo opožděný
  bolus" pryč, barva peaku neutrální („Postprandiální cíl … ADA 2024" maže D6-8);
* S5-09 / S5-19: bez červené tučné dávky a bez barvy „U na porci" (tabulka
  i scatter) podle ``icr_quality`` (pole v datech zůstává);
* S5-10: výklad „pravděpodobně odráží stravovací vzorce" a „Noční glykémie
  jsou v normálu — sledujte trendy" pryč;
* S5-11 + S5-78: bloky B20.7 podle části dne — hypotézy a jmenování dávky
  pryč, popis dat + „Tuto část dne probrat s lékařem.";
* S5-13: „Možné příčiny: alkohol, nekvalitní matrace, apnoe." pryč;
* S5-14: „Bývá to časný znak infekce…" pryč;
* S5-31: „Vysoký podíl korekčních bolusů … může naznačovat neoptimální
  jídelní bolusy nebo bazální dávku" pryč;
* S5-63: „Největší přispěvatel k TAR … bolus a jeho načasování k tomuto
  jídlu probrat" → „Největší podíl na čase nad rozmezím: X (Y %)." + obecné
  „probrat s lékařem".

Každý test „dnes spadne → po opravě projde". Bez DB (render ``_build_html``).
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc

#: Texty „dnes" (CZ šablona, bez diakritiky).
DNES = (
    "riziko rebound hyperglykemie",
    "Rebound hyperglykemie vzniká překorektivním",
    "Cíl: &lt;30%",
    "naznačuje překorigování",
    "z něj je verdikt riziko",
    "Verdikt vpravo",
    "naznačuje nedostatečný nebo opozdelny bolus",
    "pravděpodobně odraz",
    "Noční glykemie jsou v normálu",
    "sledujte trendy",
    "Možné souvislosti",
    "Tail efekt snídaňového bolusu",
    "Tail efekt předchozího bolusu",
    "Prodloužené lačnění",
    "Probrat s lékařem ranní dávkování inzulinu",
    "Večerní dávkování a bazál probrat",
    "Obědový bolus a pohyb probrat",
    "Večerní dávkování a jídlo před spaním probrat",
    "Noční a večerní dávkování probrat",
    "Bolus ke snídani a bazál probrat",
    "Krátký postprandiální spike je fyziologický",
    "Obědový bolus a jeho načasování probrat",
    "se může přenést do noci",
    "Dávkování k večeři a korekce před spaním probrat",
    "nekvalitní matrace",
    "časný znak",
    "zvyšuje potřebu inzulinu",
    "může naznačovat neoptimální jídelní bolusy",
    "Největší přispěvatel k TAR",
    "bolus a jeho načasování k tomuto jídlu probrat",
)


def _hypo(label: str, tbr: float, tbr2: float) -> dict:
    d = {"label": label, "hours": "x", "n": 600, "pokryti_pct": 95.0,
         "tbr_pct": tbr, "tbr2_pct": tbr2, "hypo_count": 1, "senior": False}
    d.update(er.hypo_semafor_b207(tbr, tbr2, 95.0, senior=False, n=600))
    return d


def _hyper(label: str, tar: float, tar2: float) -> dict:
    d = {"label": label, "hours": "x", "n": 600, "pokryti_pct": 95.0,
         "tar1_pct": tar, "tar_std_pct": tar, "tar2_pct": tar2,
         "tar_episode_count": 1, "tir_high": 10.0}
    d.update(er.hyper_semafor_b207(tar, tar2, 95.0, n=600))
    return d


REBOUND = {"rebound_count": 1, "total_hypos": 4, "rebound_evaluable": 4,
           "rebound_unevaluable": 0, "rebound_rate_pct": 25.0, "threshold_mmol": 10.0,
           "window_min": 120, "patient_threshold_mmol": 7.8,
           "patient_threshold_is_intl": False, "rebound_count_patient": 3,
           "rebound_rate_patient_pct": 75.0}


def _adv_vse(*, basal_ratio: float = 25.0, night_tir: float = 97.0,
             fasting: float = 6.0, rebound_pct: float = 60.0,
             if_okno: bool = False) -> dict:
    """Data, která každou větu „dnes" spustila."""
    meal = {"meal_name": "Pizza", "auc_value": 650.0, "peak_value": 12.4,
            "peak_time_min": 60, "bolus_timing_min": 0, "bolus_u": 1.5,
            "effective_icr": 1.2, "icr_quality": "poor",
            "timestamp": "2026-09-20 18:00"}
    return {
        "modd": 2.0,
        "rebound_rate": dict(REBOUND, rebound_rate_pct=rebound_pct,
                             rebound_count=3 if rebound_pct > 50 else 1),
        "rescue_section": {"count": 3, "events": [], "time_of_day": {},
                           "rebound_rate_pct": rebound_pct, "rebound_count": 3,
                           "rebound_evaluable": 5},
        "ppg_stats": {"avg_peak_cgm": 11.6, "pct_meals_in_range_2h": 40.0,
                      "avg_time_to_peak_min": 55.0, "meal_count_analyzed": 6,
                      "pct_meals_above_10": 60.0},
        "meal_auc_ranking": [dict(meal), dict(meal, meal_name="Rizek", icr_quality="moderate",
                                                auc_value=300.0),
                             dict(meal, meal_name="Jogurt", icr_quality="good",
                                  auc_value=150.0)],
        "meal_aggregates": [
            {"meal_name": "Pizza", "avg_auc": 650.0, "median_auc": 600.0,
             "occurrence_count": 5, "tar_contribution_pct": 42.0, "tar_count": 4,
             "tar_total": 5, "tar_rate_pct": 80.0},
            {"meal_name": "Jogurt", "avg_auc": 150.0, "median_auc": 140.0,
             "occurrence_count": 4, "tar_contribution_pct": 5.0, "tar_count": 0,
             "tar_total": 4, "tar_rate_pct": 0.0}],
        "basal_bolus": {"basal_ratio": basal_ratio, "meal_bolus_count": 10,
                        "correction_bolus_count": 8, "correction_ratio": 44.0,
                        "correction_success_rate": 50.0},
        "night_stats": {"tir_percent": night_tir, "tbr1_percent": 0.5,
                        "reading_count": 500, "min_cgm": 4.2,
                        "fasting_stats": {"median_fasting_cgm": fasting,
                                          "days_with_fasting_data": 7}},
        "sleep_phases": {"has_enough_data": True, "nights_with_phases": 6,
                         "avg_deep_pct": 10.0, "avg_rem_pct": 22.0,
                         "avg_light_pct": 60.0},
        "breathing": {"available": True,
                      "respiration": {"resting_avg": 16.4, "elevated_vs_baseline": True,
                                      "baseline": 14.0, "recent_3d": 16.5, "days": 12}},
        "eating_window": {"days_with_data": 7, "avg_first_meal_hour": 8.5,
                          "avg_last_meal_hour": 15.0 if if_okno else 20.0,
                          "avg_window_hours": 6.5 if if_okno else 11.5},
        "hypo_risk_blocks": [_hypo("Noc", 2.0, 2.0), _hypo("Ráno", 6.0, 0.0),
                             _hypo("Odpoledne", 5.0, 0.0), _hypo("Večer", 5.0, 1.5),
                             _hypo("Pozdní večer", 5.0, 1.5)],
        "tar_risk_blocks": [_hyper("Noc", 30.0, 6.0), _hyper("Ráno", 26.0, 0.0),
                            _hyper("Odpoledne", 30.0, 1.0), _hyper("Večer", 30.0, 0.0),
                            _hyper("Pozdní večer", 40.0, 6.0)],
    }


def _render(adv: dict | None = None, locale: str = "cs") -> str:
    now = datetime.now(UTC)
    a = {"user_profile": {"target_low": 3.9, "target_high": 7.8},
         "tir_std_pct": 80.0}
    a.update(_adv_vse() if adv is None else adv)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.0,
            sd_glucose=2.0, cv_percent=30.0, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=14),
        advanced=a,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _bez_dnesnich(html: str) -> list[str]:
    return [f for f in DNES if f in html]


def _radek_reboundu(html: str) -> str:
    i = html.index("Post-hypo Rebound Rate</b>")
    return html[i:html.index("</td></tr>", html.index('<tr class="dr">', i))]


# ─── S5-06 rebound ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("pct,n", [(25.0, 1), (60.0, 3), (0.0, 0)])
def test_rebound_popis_dat_bez_verdiktu_a_barvy_2026_10_05(pct, n):
    adv = _adv_vse()
    adv["rebound_rate"] = dict(REBOUND, rebound_rate_pct=pct, rebound_count=n)
    radek = _radek_reboundu(_render(adv))
    assert "riziko" not in radek
    assert (f"Vzestup nad 10,0 mmol/L následoval po <b>{n}</b> z <b>4</b> "
            f"hypo epizod ({pct:.0f} %).") in radek
    for barva in ("#C62828", "#E65100", "#2E7D32"):
        assert barva not in radek, barva
    # popisek: bez věty o příčině a bez cíle, „Popis vpravo" místo „Verdikt"
    assert "překorektivním" not in radek and "Cíl: &lt;30%" not in radek
    # 🟡 R-1.6 (6. 10. 2026, N-7): „Popis vpravo" → „Popis ve sloupci Co meri"
    # (odkaz na rozvržení obrazovky pryč); věta i práh jinak beze změny.
    assert "Popis vpravo" not in radek
    assert "Popis ve sloupci Co měří je jen z hlavního čísla (mezinárodní práh 10,0)" in radek
    assert "(srovnatelně v čase i s literaturou)" in radek


def test_rebound_bez_hodnotitelnych_prihod_nedostatek_dat_2026_10_05():
    adv = _adv_vse()
    adv["rebound_rate"] = {"rebound_count": 0, "total_hypos": 2, "rebound_evaluable": 0,
                           "rebound_unevaluable": 2, "rebound_rate_pct": None}
    radek = _radek_reboundu(_render(adv))
    assert "Nedostatek dat" in radek and "Vzestup nad" not in radek


def test_rebound_karta_lecby_hypa_bez_barvy_a_prekorigovani_2026_10_05():
    for pct in (10.0, 40.0, 60.0):
        html = _render(_adv_vse(rebound_pct=pct))
        i = html.index("Rebound rate</div>")
        karta = html[html.rindex('<div style="background:#f8f9ff;border-radius:8px;padding:10px', 0, i):i + 300]
        assert "border-top:3px solid #455A64" in karta
        for barva in ("#C62828", "#F57F17", "#2E7D32"):
            assert barva not in karta, (pct, barva)
        assert "naznačuje překorigování" not in html
        assert "CGM před = poslední senzorové čtení max 20 min před podáním." in html


# ─── S5-08 PPG ───────────────────────────────────────────────────────────────

def test_ppg_bez_vykladu_o_bolusu_a_bez_barvy_peaku_2026_10_05():
    html = _render()
    assert "naznačuje nedostatečný" not in html
    i = html.index("Průměrný PPG peak")
    blok = html[html.rindex('<div style="font-size:28px', 0, i):i]
    assert "color:#1A237E" in blok
    assert "#C62828" not in blok and "#F57F17" not in blok and "#2E7D32" not in blok
    src = inspect.getsource(rh)
    assert "_ppg_peak_color = \"#2E7D32\" if" not in src


# ─── S5-09 / S5-19 ───────────────────────────────────────────────────────────

def test_davka_a_u_na_porci_bez_cervene_2026_10_05():
    html = _render()
    # řádky žebříčku jídel: dávka bez zvýraznění, „U na porci" neutrálně
    assert "color:#C62828;font-weight:600\">1.5" not in html
    assert '<td style="">1,5</td>' in html
    assert '<span style="color:#C62828">1.20</span>' not in html
    assert '<span style="color:#333">1,20</span>' in html
    for barva in ("#2E7D32", "#F57F17"):
        assert f'<span style="color:{barva}">1.20</span>' not in html
    # scatter: jedna neutrální barva, skupiny tvarem bodu
    i = html.index("const ma=")
    skript = html[i:html.index("})();", i)]
    for barva in ("#22c55e", "#f97316", "#ef4444"):
        assert barva not in skript, barva
    assert skript.count("backgroundColor:'#5C6BC0'") == 3
    # data pole `icr_quality` v exportu zůstává (úklid po 31. 10.)
    assert "icr_quality" in inspect.getsource(er)


# ─── S5-10 ───────────────────────────────────────────────────────────────────

def test_bazal_pravidla_bez_vykladu_2026_10_05():
    nizky = _render(_adv_vse(basal_ratio=25.0, night_tir=97.0, fasting=6.0))
    assert "pravděpodobně odraz" not in nizky and "stravovací vzorce" not in nizky
    # 🟡 D6-6 (5. 10. 2026, S5-12 / S5-10): pravidla podílu bazálu mají jedno
    # znění „Bazalni inzulin: X % celkove denni davky (ADA 2026 uvadi 30–50 %)"
    # + cit L1-18 + popis nočního profilu (dřív „…tvori pouze 25% TDD (typicke
    # rozmezi 30-50%). Vsak nocni glykemie je stabilni (… nocni TIR 97%).
    # Diskutujte s lekarem." a „…tvori 65% TDD (typicke rozmezi do 50%)…").
    assert ("Bazální inzulin: 25 % celkové denní dávky (ADA 2026 uvádí 30&#8211;50 %)" in nizky
            and ". Noční profil: nalačno 6,0 mmol/L, noční TIR 97%. Probrat s lékařem." in nizky)
    vysoky = _render(_adv_vse(basal_ratio=65.0, night_tir=90.0, fasting=6.0))
    assert "v normálu" not in vysoky and "sledujte trendy" not in vysoky
    assert ("Bazální inzulin: 65 % celkové denní dávky (ADA 2026 uvádí 30&#8211;50 %)" in vysoky
            and ". Noční profil: nalačno 6,0 mmol/L, noční TIR 90%. Probrat s lékařem." in vysoky)


# ─── S5-11 + S5-78 ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("if_okno", [False, True])
def test_bloky_casti_dne_bez_hypotez_a_davky_2026_10_05(if_okno):
    html = _render(_adv_vse(if_okno=if_okno))
    assert _bez_dnesnich(html) == []
    # 5 červených hypo bloků + 5 červených TAR bloků ⇒ 10× obecná věta
    assert html.count("Tuto část dne probrat s lékařem.") >= 10
    # Ráno: popis dat, která blok měl (průměrné první jídlo)
    assert "<b>Ráno: pod 3,9: 6,0 % (cíl &lt; 4 %)</b><br>Průměrné první jídlo dne: 08:30.<br>" in html
    # ⛔ jmenování dávky v textu bloků
    for blok in re.findall(r"<b>(?:Noc|Ráno|Odpoledne|Večer|Pozdní večer): [^<]*</b><br>(.*?)</div>", html):
        for slovo in ("bolus", "bazál", "dávkování", "korekce", "lačnění"):
            assert slovo not in blok.lower(), (slovo, blok)


def test_ranni_blok_bez_dat_okna_jen_obecna_veta_2026_10_05():
    adv = _adv_vse()
    adv["eating_window"] = {}
    html = _render(adv)
    assert "<b>Ráno: pod 3,9: 6,0 % (cíl &lt; 4 %)</b><br>Tuto část dne probrat s lékařem." in html
    assert "neznámý" not in html.split("<b>Ráno: pod 3,9")[1][:200]


# ─── S5-13, S5-14 ────────────────────────────────────────────────────────────

def test_spanek_a_dech_bez_pricin_2026_10_05():
    html = _render()
    assert "matrace" not in html and "Mo&#382;n&#233; p&#345;&#237;&#269;iny" not in html
    # 🟡 D6-8 (S5-13, S5-72): dřív zůstávalo „Deep spánek pod referencí AASM
    # (<13 %)." — D6-8 maže referenci AASM celou; procenta fází zůstávají.
    assert "AASM" not in html
    assert ">10.0%</div>" in html
    assert "infekce" not in html and "potřebu inzulinu" not in html
    assert ("&#9888; Klidová dechová frekvence je v posledních dnech vyšší než vlastní "
            "baseline pacienta. <b>Je to popis dat, ne diagnóza.</b>") in html


# ─── S5-31, S5-63 ────────────────────────────────────────────────────────────

def test_korekce_a_tar_jidlo_bez_rady_k_davce_2026_10_05():
    html = _render()
    assert "neoptimální" not in html
    assert "Největší přispěvatel" not in html and "k tomuto jídlu probrat" not in html
    assert ("&#9651; <b>Největší podíl na čase nad rozmezím:</b> <b>Pizza</b> (42 %). "
            '<span style="font-size:10px;color:#888">Probrat s lékařem.</span>') in html


# ─── souhrn + EN ─────────────────────────────────────────────────────────────

def test_zadny_text_dnes_v_cz_reportu_d6_4a_2026_10_05():
    for adv in (_adv_vse(), _adv_vse(basal_ratio=65.0, night_tir=90.0),
                _adv_vse(if_okno=True, rebound_pct=10.0)):
        html = _render(adv)
        assert _bez_dnesnich(html) == [], _bez_dnesnich(html)


def test_klice_d6_4a_v_obou_katalozich_2026_10_05():
    klice = [k for k in cs.REPORT_TEXTS if k.startswith("report.d6.") and k in {
        "report.d6.rebound_vzestup_nad", "report.d6.rebound_nasledoval_po",
        "report.d6.rebound_hypo_epizod", "report.d6.rebound_definice",
        "report.d6.rebound_hlavni_prah", "report.d6.rebound_popis_vpravo",
        "report.d6.rescue_cgm_pred", "report.d6.ppg_cil", "report.d6.bazal_diskutujte",
        "report.d6.bazal_do_50_nocni_profil", "report.d6.b207_probrat",
        "report.d6.b207_prvni_jidlo", "report.d6.deep_pod_aasm", "report.d6.dech_vyssi",
        "report.d6.tar_nejvetsi_podil", "report.d6.probrat_s_lekarem"}]
    assert len(klice) == 16
    for k in klice:
        assert k in en.REPORT_TEXTS and en.REPORT_TEXTS[k] != cs.REPORT_TEXTS[k], k


@pytest.mark.parametrize("varianta", ["vse", "bazal_vysoky", "if_okno"])
def test_anglicky_report_bez_cestiny_d6_4a_2026_10_05(varianta):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    adv = {"vse": _adv_vse(), "bazal_vysoky": _adv_vse(basal_ratio=65.0, night_tir=90.0),
           "if_okno": _adv_vse(if_okno=True)}[varianta]
    html = _render(adv, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Discuss this part of the day with the clinician." in html
    if varianta == "vse":
        # 🟡 D8-9 (6. 10. 2026, T-30): EN desetinná tečka (dřív „10,0").
        assert "A rise above 10.0 mmol/L followed <b>3</b> of <b>4</b> hypo episodes (60 %)." in html
        assert "A rise above 10,0 mmol/L" not in html
        assert "Largest share of time above range:" in html
        assert "Average first meal of the day:" in html
        for stare in ("overcorrection", "suggests an insufficient", "mattress",
                      "early sign of infection", "eating patterns", "suboptimal"):
            assert stare not in html, stare
    if varianta == "bazal_vysoky":
        # 🟡 D6-6 (S5-12): jedno znění podílu bazálu (dřív „typical range up to 50%")
        assert "% of the total daily dose (ADA 2026 gives 30&#8211;50 %)" in html
        assert ". Overnight profile:" in html
        assert "monitor trends" not in html
