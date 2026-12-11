"""Vlna V3-B (realizace auditu 2026-09-23) — TEXTY a VYKRESLENÍ reportu pro lékaře.

⭐ Každý test tady „DNES SPADNE → PO OPRAVĚ PROJDE" (DK7, METODIKA): ověřeno
puštěním proti původnímu ``routers/report_html.py`` (před V3-B) — viz záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V3-B.md``.

Nálezy: R03 (Wellness „nevyhodnoceno" + denní karta), R05 (rescue bez
„nejlepší/optimální"), R07 (burnout pryč), R08 (AGP z období reportu),
R09 (srovnání jen souměřitelných čísel), R10 (Q18 B2: TIR 70 % i nad 65),
R11 (BVI popisně), R12 (bez „kompenzovatelné"), R13 (síla + směr korelace),
R14/R16/R19/R20 (rozhodnutí sekce 5: popis dat + „probrat s lékařem"),
R15 (název pera escapován), R17/R18 (úspěšnost vyhodnocených jídel, None ⇒
„zatím nevyhodnoceno"), R21 (skutečný počet léčeb), R22 (standardní cíl =
obě meze oboustranně), C11 („≥ N min (konec mimo data)"), V2a-3 (přijato ×
podáno), V2b-11 (``<`` v JSON ve ``<script>``), V2c-7 (ISF = odhad, se kterým
počítá návrh).

⛔ AUDIT-FIX 2026-06 kap. 2.5: report nedává terapeutické rady — popis dat +
„probrat s lékařem". Testy tvrdí PŘÍTOMNOST neutrální věty i NEPŘÍTOMNOST rady.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import insert

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.isf_estimate import ISFKorekce
from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc


# ─── pomocníci ───────────────────────────────────────────────────────────────

def _render(*, advanced: dict | None = None, tir: float = 80.0, tbr1: float = 1.0,
            tar1: float = 19.0, sensor_active: float = 95.0,
            total_readings: int = 4000, period_days: int = 14,
            isf_estimates: list | None = None) -> str:
    """Plný render ``_build_html`` (vzor z test_report_no_false_reassurance_2026_08)."""
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": tir}
    adv.update(advanced or {})
    data = er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=tar1,
            below_target_percent=tbr1, total_readings=total_readings,
            avg_glucose=6.5, sensor_active_percent=sensor_active,
        ),
        insulin=er.ReportInsulinData(isf_estimates=isf_estimates or []),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def _tar_ep(cause: str, i: int) -> dict:
    ts = datetime(2026, 9, 1, 12, 0, tzinfo=UTC) + timedelta(days=i)
    return {"start": ts.isoformat(), "end": (ts + timedelta(minutes=60)).isoformat(),
            "start_local": "14:00", "start_date_local": f"0{i + 1}.09.", "duration_min": 60,
            "peak": 14.0, "level": "TAR1", "nocturnal": False, "root_cause": cause}


def _hypo_ev(*, ongoing: bool | None, dur: int = 20) -> dict:
    ev = {"start": "2026-09-10T21:40:00+00:00", "start_local": "23:40",
          "start_date_local": "10.09.", "duration_min": dur, "nadir": 3.2, "level": 1,
          "nocturnal": True, "recovery_time_min": None, "root_cause": "Nezjistena"}
    if ongoing is not None:
        ev["ongoing_at_data_end"] = ongoing
    return ev


# ═════════════════════════════════════════════════════════════════════════════
# R16 / R19 / R14 / R20 — rozhodnutí sekce 5 (AUDIT-FIX 2026-06 kap. 2.5)
# ═════════════════════════════════════════════════════════════════════════════

def test_r16_podprumerna_davka_bez_smeru_zmeny_icr():
    """4 TAR epizody s příčinou „podprůměrná dávka" ⇒ ⛔ „navýšení ICR" (ICR je g/U:
    vyšší ICR = MENŠÍ dávka, rada šla opačným směrem)."""
    # 🟡 B20.5 (3. 10. 2026; změna existujícího testu k potvrzení): kategorie
    # „Nedostatecna davka (podprumer)" už nevzniká (verdikt bez ohledu na porci) —
    # nově „Mensi davka nez obvykle" (jen po přepočtu na 10 g sacharidů).
    html = _render(advanced={"tar_episodes": [_tar_ep("Mensi davka nez obvykle", i)
                                              for i in range(4)]})
    assert "navyseni ICR" not in html
    assert "poměr sacharidy/inzulin (g/U)" in html


def test_r19_rebound_bez_neopakovat():
    """4 epizody reboundu ⇒ ⛔ „neopakovat"; ⭐ „kontrola za 15 min, opakovat při
    trvající nízké hodnotě" (pravidlo 15-15)."""
    # 🟡 B20.5 (3. 10. 2026; změna existujícího testu k potvrzení): „Rebound po
    # hypoglykemii" → souvislost „Po hypu" (hypo epizoda B20.1 do 3 h před).
    html = _render(advanced={"tar_episodes": [_tar_ep("Po hypu", i)
                                              for i in range(4)]})
    assert "neopakovat" not in html
    assert "kontrola za 15 min" in html
    assert "opakovat při trvající nízké hodnotě" in html


def test_r14_ranni_tbr_bez_procentni_rady_o_bolusu():
    """Ranní TBR 12,5 %, IF (první jídlo 12:00) ⇒ ⛔ „sniž ranní bolusy o 10–20 %"."""
    html = _render(advanced={
        "user_profile": {"target_low": 3.9, "target_high": 10.0,
                         "eating_window_start": 12, "eating_window_end": 20},
        "hypo_risk_blocks": [{"label": "Ráno", "hours": "06-12", "tbr_pct": 12.5,
                              "n": 600, "risk": "high", "hypo_count": 4}],
    })
    assert "snížení rannich bolusu" not in html
    assert "10\u201320 %" not in html
    # \ud83d\udfe1 D6-4 (5. 10. 2026, S5-11): blok u\u017e nejmenuje d\u00e1vku (\u201eProbrat s lekarem
    # ranni davkovani inzulinu\u2026") \u2014 obecn\u00e9 \u201eTuto cast dne probrat s lekarem."
    assert "Probrat s lékařem ranní dávkování" not in html
    assert "Tuto část dne probrat s lékařem." in html


def _r20_adv(fasting: float, night_tbr: float | None) -> dict:
    night = {"tir_percent": 80.0, "reading_count": 800,
             "fasting_stats": {"median_fasting_cgm": fasting, "fasting_stability": "stable",
                               "days_with_fasting_data": 10}}
    if night_tbr is not None:
        night["tbr1_percent"] = night_tbr
    return {"basal_bolus": {"basal_ratio": 20.0, "bolus_ratio": 80.0},
            "night_stats": night}


def test_r20_nocni_3_2_zadny_bazal_adekvatni():
    """Fasting 3,2, bazál 20 % TDD ⇒ ⛔ žádné „bazál adekvátní" (ani v souhrnu pro lékaře)."""
    html = _render(advanced=_r20_adv(3.2, 12.0))
    assert "adekvatni" not in html


def test_r20_fasting_v_norme_ale_nocni_hypo_zadny_bazal_adekvatni():
    """Fasting 5,5, ale noční TBR 8 % ⇒ ⛔ nic zeleného o bazálu; ⭐ noční hypo zmíněná."""
    html = _render(advanced=_r20_adv(5.5, 8.0))
    assert "adekvatni" not in html
    assert "noční hypoglykemie probrat s lékařem" in html


def test_r20_fasting_v_norme_a_noc_bez_hypo_neutralni_popis():
    """Fasting 5,5 a noční TBR 1 % ⇒ popis dat, ⛔ stále bez „adekvátní"."""
    html = _render(advanced=_r20_adv(5.5, 1.0))
    assert "adekvatni" not in html
    # 🟡 D6-6 (5. 10. 2026, S5-05): sekce nalačno je popis dat bez jmenování
    # dávky — dřív „Popis dat — davkovani bazalu probrat s lekarem", teď
    # „Nocni TBR X %. Popis dat — probrat s lekarem." (R20: nic zeleného).
    assert "dávkování bazálu probrat s lékařem" not in html
    assert "Noční TBR 1,0 %. Popis dat &#8212; probrat s lékařem." in html
    assert "&#10003; Ranní glykemie nalačno" not in html


# ═════════════════════════════════════════════════════════════════════════════
# R15 — název pera escapován; V2b-11 — `<` v JSON ve <script>
# ═════════════════════════════════════════════════════════════════════════════

def test_r15_nazev_pera_je_escapovan():
    bad = "<img src=x onerror=alert(1)>"
    html = _render(advanced={"user_profile": {
        "target_low": 3.9, "target_high": 10.0,
        "pen_subtypes": {bad: "fiasp", "Pero <script>x</script>": "novorapid"}},
        "avg_iob_hourly": [{"hour": h, "avg_iob": 1.0, "avg_cgm": 6.0} for h in range(24)]})
    assert bad not in html
    assert "<script>x</script>" not in html
    # 🟡 R-1.6 (6. 10. 2026, N-7): označení pera (název / sériové číslo z appky)
    # se do lékařské zprávy netiskne VŮBEC ⇒ dřív „escapovaný název je v HTML",
    # teď „není tam ani escapovaný"; typ inzulinu v popisu IOB zůstává.
    assert "&lt;img src=x onerror=alert(1)&gt;" not in html
    assert "Pero &lt;script&gt;" not in html
    assert "Fiasp: DIA=" in html and "NovoRapid: DIA=" in html


def test_v2b11_nazev_jidla_neukonci_script():
    bad = "</script><img src=x onerror=alert(2)>"
    meal_auc = [{"meal_name": bad, "auc_value": 100 + i, "peak_value": 9.0,
                 "bolus_u": 2.0, "icr_quality": "good"} for i in range(3)]
    html = _render(advanced={"meal_auc_ranking": meal_auc})
    assert bad not in html
    assert "\\u003c/script>\\u003cimg" in html


# ═════════════════════════════════════════════════════════════════════════════
# R17 / R18 / V2a-3 — Inzulinový asistent
# ═════════════════════════════════════════════════════════════════════════════

def test_r17_nevyhodnoceno_report_se_vykresli_sede():
    """success_rate_pct None ⇒ report se vykreslí (dřív TypeError v f"{None:.0f}")."""
    html = _render(advanced={"bolus_assistant": {
        "total_suggestions": 1, "confirmed": 0, "success_rate_pct": None,
        "meal_success_rate_pct": None, "meals_evaluated": 0, "meals_successful": 0,
        "meals_not_assessable": 2, "protocols_evaluated": 0, "protocols_successful": 0,
        "confidence_breakdown": {}}})
    assert "zatím nevyhodnoceno" in html
    assert "Úspěšnost vyhodnocených jídel v období" in html


def test_r18_nazev_bez_vazby_na_asistenta():
    """R18 / FIX4: číslo zůstává, název „úspěšnost vyhodnocených jídel v období",
    ⛔ ne „po dávce navržené asistentem"."""
    html = _render(advanced={"bolus_assistant": {
        "total_suggestions": 5, "confirmed": 4, "success_rate_pct": 66.7,
        "meal_success_rate_pct": 66.7, "meals_evaluated": 3, "meals_successful": 2,
        "meals_not_assessable": 2, "protocols_evaluated": 3, "protocols_successful": 2,
        "confidence_breakdown": {"high": 5}}})
    assert "navržen\xe9 asistentem" not in html
    assert "Úspěšnost vyhodnocených jídel v období" in html
    assert "67%" in html
    assert "nen&#237; v&#225;z&#225;no na n&#225;vrhy asistenta" in html


def test_v2a3_prijato_vs_podano_a_nevime():
    html = _render(advanced={"bolus_assistant": {
        "total_suggestions": 3, "confirmed": 3, "success_rate_pct": None,
        "confidence_breakdown": {},
        "observed_count": 1, "observed_missing_count": 2, "observed_differs_count": 1,
        "avg_observed_delta": 2.0,
        "observed_items": [{"created_at": "2026-09-20T12:00:00+00:00", "accepted": 6.0,
                            "observed": 8.0, "delta": 2.0,
                            "text": "přijato 6 U, podáno 8 U (+2 U)"}]}})
    assert "přijato 6 U, podáno 8 U (+2 U)" in html
    assert "+2,0 U" in html
    assert "U <b>2</b> přijatých návrhů nevíme, co bylo skutečně podáno" in html


# ═════════════════════════════════════════════════════════════════════════════
# R07 — „riziko burnoutu" pryč; R05 — rescue bez optima; R21 — počet léčeb
# ═════════════════════════════════════════════════════════════════════════════

def test_r07_bez_burnoutu_a_bez_prazdneho_cerveneho_boxu():
    html = _render(advanced={"engagement_stats": {
        "avg_recorded_pen_doses_per_day": 4.2, "days_with_recorded_pen_dose": 12,
        "days_without_recorded_pen_dose": 2, "avg_nfc_scans_per_day": 4.2,
        "days_with_zero_nfc": 2, "burnout_risk": None, "avg_cgm_coverage_pct": 95,
        "avg_meal_logs_per_day": 3.0, "days_with_zero_meals": 0,
        "engagement_trend": "stable"}})
    assert "burnout" not in html.lower()
    assert "dny se zaznamenanou dávkou z pera" in html
    assert "NFC scany/den" not in html
    assert "Dny se zaznamenanou dávkou z pera: <b>12</b> z 14" in html


def test_r05_bez_nejlepsiho_zotaveni_a_optimalni_davky():
    scatter = [{"amount": a, "unit_type": "kostky", "grams": None,
                "recovery_from_rescue_min": r, "nadir": 3.2}
               for a, r in ((1.0, 20), (2.0, 25), (3.0, 25))]
    html = _render(advanced={"hypo_count": 1, "hypo_events": [_hypo_ev(ongoing=False)],
                             "rescue_efficacy": {
        "scatter": scatter, "count": 3, "has_sufficient_data": True, "x_unit": "ks",
        "optimal_amount": None, "optimal_unit": None, "optimal_grams": None,
        "optimal_recovery": None, "excluded_after_recovery": 2,
        "recovery_basis": "rescue_to_recovery",
        "bucket_avgs": {"1 ks": 20, "2-3 ks": 25}}})
    assert "Nejlep\u0161\xed zotaven\xed" not in html
    assert "Optim\xe1ln\xed d\xe1vka" not in html
    assert "2 l\xe9\u010db podan\xfdch a\u017e po zotaven\xed" in html
    assert "1 ks: 20 min | 2-3 ks: 25 min" in html


def test_r21_leceno_5_z_5_bez_srovnavaci_skupiny():
    """5 hypo, 5 léčeb, chybí skupina bez léčby ⇒ „5/5", ⛔ ne natvrdo „0/5"."""
    html = _render(advanced={
        "hypo_count": 5,
        "rescue_stats": {"total_rescue_events": 5, "paired_with_hypo": 5,
                         "avg_recovery_with_rescue_min": 18.0,
                         "avg_recovery_without_rescue_min": None}})
    assert "Léčba hypo: 0/5" not in html
    assert "Léčba hypo: 5/5 příhod zaznamenáno" in html
    assert "chybí srovnávací skupina" in html


# ═════════════════════════════════════════════════════════════════════════════
# R10 — Q18 B2; R22 — standardní cíl oboustranně; R09 — souměřitelnost
# ═════════════════════════════════════════════════════════════════════════════

def test_r10_senior_tir_60_zvyraznen_bez_upraveno_pro_vek():
    """Věk 70, TIR 60 % (starší data nesou tir_goal 50) ⇒ řádek TIR zvýrazněn,
    cíl ≥ 70 %, bez „cíle upraveny pro věk" / „TIR ≥50 %"; TBR < 1 % zůstává."""
    html = _render(tir=60.0, advanced={"user_profile": {
        "target_low": 3.9, "target_high": 10.0, "age": 70, "tir_goal": 50,
        "tbr_goal": "<1%", "age_group": "senior"}})
    # 🟡 O-1.1 (6. 10. 2026, K-D78-1): zvýraznění žlutě `tgtmiss` (dřív oranžové `class="hl"`).
    assert '<tr class="tgtmiss"><td>TIR (3,9–10,0)</td>' in html
    assert '<tr class="hl"><td>TIR (' not in html
    assert "<td>>= 70%</td>" in html
    assert "upraveny pro v&#283;k" not in html
    assert "TIR &ge;50%" not in html
    assert "\u226550%" not in html
    assert "TBR &lt;1%" in html


def test_r22_cil_3_9_az_13_neni_standardni():
    note = rh.build_tir_scale_note(tir_patient=100.0, tir_low=3.9, tir_high=13.0,
                                   tir_std=50.0, cgm_readings=4)
    assert "obě čísla jsou proto stejná" not in note
    html = _render(tir=100.0, advanced={"user_profile": {"target_low": 3.9, "target_high": 13.0},
                                        "tir_std_pct": 50.0})
    assert "3,9–13,0 · Cíl: ≥ 70%" not in html
    assert "3,9–13,0 · vlastní cíl" in html


def test_r22_standardni_cil_beze_zmeny():
    note = rh.build_tir_scale_note(tir_patient=80.0, tir_low=3.9, tir_high=10.0,
                                   tir_std=80.0, cgm_readings=4)
    assert "obě čísla jsou proto stejná" in note
    assert rh.is_standard_tir_range(3.9, 10.0) is True
    assert rh.is_standard_tir_range(3.9, 13.0) is False
    assert rh.is_standard_tir_range(3.5, 10.0) is False


def test_r09_stara_data_bez_meritka_se_neodecitaji():
    """Předchozí období bez `tir_scale` (starší výpočet 3,9–10,0, TBR 3,0–3,9) a cíl
    pacienta 3,8–7,8 ⇒ ⛔ žádná šipka u TIR/TBR, „jiné měřítko"."""
    html = _render(tir=60.0, tbr1=4.0, advanced={
        "user_profile": {"target_low": 3.8, "target_high": 7.8},
        "prev_period_diff": {"available": True, "tir_pct": 80.0, "tbr1_pct": 1.0,
                             "gmi_pct": 6.5, "hypo_count": 1, "tdd": 40.0,
                             "period_from": "2026-08-01", "period_to": "2026-08-15"}})
    assert "jiné měřítko, nelze srovnat" in html
    assert "&#11015; -20.0%" not in html


def test_r09_souměritelna_data_beze_zmeny_s_meritkem():
    """Stejná data v obou obdobích v mezích 3,8–7,8 ⇒ „→ beze změny" + měřítko u TIR."""
    html = _render(tir=60.0, tbr1=4.0, advanced={
        "user_profile": {"target_low": 3.8, "target_high": 7.8},
        "prev_period_diff": {"available": True, "tir_pct": 60.0, "tbr1_pct": 4.0,
                             "gmi_pct": 6.5, "hypo_count": 1, "tdd": 40.0,
                             "tir_scale": {"low": 3.8, "high": 7.8, "kind": "personal"},
                             "tbr1_definition": "lt_3_9_cumulative",
                             "period_from": "2026-08-01", "period_to": "2026-08-15"}})
    assert "TIR (3,8&#8211;7,8) <span style='color:#888'>&#8594; beze změny</span>" in html
    assert "jiné měřítko" not in html


# ═════════════════════════════════════════════════════════════════════════════
# R11 / R12 / R13 — popis místo hodnocení
# ═════════════════════════════════════════════════════════════════════════════

def test_r11_bvi_bez_improvizovane_a_kalibrace_icr():
    meal_auc = [{"meal_name": "Kase", "auc_value": 100, "peak_value": 8.0, "bolus_u": b,
                 "portion_value": b} for b in (1.0, 2.0, 4.0)]
    html = _render(advanced={"meal_auc_ranking": meal_auc})
    assert "improvizovane" not in html
    assert "kalibraci ICR" not in html
    assert "konzistentní bolus strategii" not in html
    # 🟡 D8-5 (6. 10. 2026, rozhodnutí 8): hypotéza „Rozptyl davek muze byt dan
    # velikosti porce…" smazána; co BVI nezohledňuje, říká dál patička sekce.
    assert "může být dán velikostí porce" not in html
    assert "nezohledňuje velikost porce, sacharidy, aktivní inzulin" in html


def test_c13_srovnani_jidel_rika_prah_pokryti():
    """C13 (V3-A filtruje, V3-B říká): do srovnání jídel jen okna s pokrytím ≥ 70 %."""
    meal_auc = [{"meal_name": "Kase", "auc_value": 100, "peak_value": 8.0}]
    html = _render(advanced={"meal_auc_ranking": meal_auc})
    assert "senzor pokryl z &#8805;&#160;70&#160;% času" in html


def test_r12_zadne_kompenzovatelne():
    meal_auc = ([{"meal_name": "A", "auc_value": 900, "insulin_per_portion": 1.0}] * 3
                + [{"meal_name": "B", "auc_value": 10, "insulin_per_portion": 5.0}] * 3)
    html = _render(advanced={"meal_auc_ranking": meal_auc})
    assert "kompenzovateln" not in html
    assert "Nejméně inzulinu na porci" in html


def test_r13_oura_korelace_bez_statisticky_vyznamna():
    html = _render(advanced={"oura": {"available": True, "days": 10, "correlations": [
        {"icon": "x", "label": "Spánek", "r": 0.4, "n": 7}]}})
    assert "Statisticky vyznamna" not in html
    # 🟡 B25.2 (3. 10. 2026; změna existujícího testu k potvrzení): síla jen
    # podle 95% intervalu — r 0,4 z 7 nocí má interval přes nulu ⇒ „zatím
    # nejisté" (dřív „slabá" jen podle |r|). Dřív: "(kladna, slaba)".
    assert "(kladná, zatím nejisté" in html


def test_r13_zaporne_r_nepise_vyssi_nocni_glykemii():
    html = _render(advanced={"eating_window": {
        "night_cgm_correlation_r": -0.4, "night_cgm_correlation_n": 7,
        "days_with_data": 7, "avg_first_meal_hour": 8.0, "avg_last_meal_hour": 19.0,
        "avg_window_hours": 11.0}})
    assert "vyšší noční glykemii" not in html
    assert "Statisticky vyznamna korelace" not in html
    # 🟡 RUN8 B4 (R-1.4, 5. 11. 2026): r −0,4 při 7 dnech má 95% interval přes
    # nulu ⇒ „zatím nejisté", ⛔ věta o směru. Směr se tiskne až u intervalu mimo nulu.
    assert "Zatím nejisté &#8212; 95% interval prochází nulou" in html
    assert "Záporná souvislost" not in html
    html2 = _render(advanced={"eating_window": {
        "night_cgm_correlation_r": -0.8, "night_cgm_correlation_n": 30,
        "days_with_data": 30, "avg_first_meal_hour": 8.0, "avg_last_meal_hour": 19.0,
        "avg_window_hours": 11.0}})
    assert "vyšší noční glykemii" not in html2
    assert "Záporná souvislost (střední)" in html2  # síla podle intervalu (−0,90; −0,62)


def test_r13_popis_sily():
    # pásma podle CLINICAL-CALCULATIONS §17.1
    assert rh.correlation_strength_label(0.05) == "velmi slabá"
    assert rh.correlation_strength_label(-0.3) == "velmi slabá"
    assert rh.correlation_strength_label(0.4) == "slabá"
    assert rh.correlation_strength_label(-0.6) == "střední"
    assert rh.correlation_strength_label(0.8) == "silná"
    assert rh.correlation_direction_label(-0.4) == "záporná"


# ═════════════════════════════════════════════════════════════════════════════
# R03 — Wellness „nevyhodnoceno"; denní karta „neúplná data"
# ═════════════════════════════════════════════════════════════════════════════

def test_r03_wellness_nevyhodnoceno_se_ukaze_sede_s_duvodem():
    html = _render(advanced={"gbite_wellness": {
        "score": 0, "unavailable": True, "unavailable_reason": "low_coverage",
        "coverage": {"coverage_pct": 40.0, "min_coverage_pct": 70.0, "measured_days": 3,
                     "min_measured_days": 5, "period_days": 7},
        "components": {"tir": {"contribution": 30}}}}, period_days=7)
    assert "GlucoBite Wellness Score: nevyhodnoceno" in html
    assert "senzor pokryl 40 % období" in html
    assert "změřeno 3 z 7 dnů (potřeba &#8805; 5)" in html
    assert "Wellness: nevyhodnoceno" in html


def test_r03_denni_karta_neuplna_data_misto_bez_hypo():
    html = _render(advanced={})
    assert "neúplná data &#8212; hypo nelze vyloučit" in html


# ═════════════════════════════════════════════════════════════════════════════
# C11 — hypo do konce dat
# ═════════════════════════════════════════════════════════════════════════════

def test_c11_hypo_do_konce_dat_ma_dolni_mez():
    html = _render(advanced={"hypo_count": 1,
                             "hypo_events": [_hypo_ev(ongoing=True, dur=20)]})
    assert "&#8805;&#160;20&#160;min (konec mimo data)" in html


def test_c11_uzavrena_epizoda_beze_zmeny():
    assert rh.hypo_duration_label(_hypo_ev(ongoing=False, dur=25)) == "25m"
    assert rh.hypo_duration_label(_hypo_ev(ongoing=None, dur=25)) == "25m"


# ═════════════════════════════════════════════════════════════════════════════
# V2c-7 — ISF v reportu = odhad, se kterým počítá návrh
# ═════════════════════════════════════════════════════════════════════════════

def _isf_odhad_dict() -> dict:
    def u(isf, n, minimum, rz=None):
        return {"isf": isf, "pocet_korekci": n, "min_korekci": minimum,
                "pouzitelny": n >= minimum, "rozsah": rz}
    return {"k_okamziku": "2026-09-26T22:00:00+00:00", "okno_dni": 90,
            "min_blok": 5, "min_den": 10,
            "bloky": [{"blok": "noc", "od": 0, "do": 6, **u(None, 0, 5)},
                      {"blok": "rano", "od": 6, "do": 12, **u(1.2, 3, 5, [1.0, 1.4])},
                      {"blok": "odpoledne", "od": 12, "do": 18, **u(None, 0, 5)},
                      {"blok": "vecer", "od": 18, "do": 24, **u(1.7, 22, 5, [1.1, 2.4])}],
            "den": u(1.6, 25, 10, [1.0, 2.4])}


def test_v2c7_isf_sekce_z_odhadu_ne_ze_snimku():
    """Snímek (starý výpočet) říká večer 3,00 ze 40 „vzorků"; odhad pro návrh má
    večer medián 1,70 z 22 různých korekcí ⇒ lékař musí vidět 1,70 / 22."""
    html = _render(
        advanced={"isf_odhad": _isf_odhad_dict()},
        isf_estimates=[{"time_block": "vecer", "isf_value": 3.0, "confidence": "high",
                        "samples": 40}])
    assert "stejná data a stejná pravidla, ze kterých počítá návrh dávky" in html
    assert "<tr><td>Večer (18-24h)</td><td>1,70</td>" in html
    assert "<td>22</td>" in html
    assert "ne &#8212; málo korekcí (3 z 5)" in html
    assert "<b>Celý den</b>" in html
    # 🟡 B24.3 (3. 10. 2026; změna existujícího testu k potvrzení): dřív
    # „starý snímek jen jako historie" (sbalená tabulka snímků). Nově report
    # snímky nečte vůbec — `insulin.isf_estimates` plní build z `isf_service`;
    # hodnota 3,00 ze snímku se nesmí objevit nikde.
    assert "Historie: starší denní snímky ISF" not in html
    assert "3.00" not in html and "3,00" not in html


async def test_v2c7_artefakt_nese_odhad_isf(db, test_user, monkeypatch):
    """Skutečný builder (`_build_report_artifact`) předá rendereru odhad z
    `isf_korekce` (medián, počet RŮZNÝCH korekcí) ⇒ TÝŽ jako `odhad_isf`."""
    from services import isf_service
    now = datetime.now(UTC)
    for i, isf in enumerate((1.0, 1.5, 2.0, 2.5, 3.0)):
        kdy = now - timedelta(days=5, hours=i)
        d = InsulinDose(user_id=test_user.id, amount=2.0, insulin_type="rapid",
                        insulin_name="NovoRapid", timestamp=kdy, source="novopen6",
                        idempotency_key=f"v3b-isf-{i}")
        db.add(d)
        await db.flush()
        db.add(ISFKorekce(user_id=test_user.id, insulin_dose_id=d.id, dose_timestamp=kdy,
                          time_block="vecer", isf_value=isf, cgm_drop=isf * 2.0,
                          insulin_acted=2.0, dose_amount=2.0, baseline_cgm=11.0,
                          end_cgm=11.0 - isf * 2.0, cgm_coverage=1.0,
                          cgm_source="dexcom_share"))
    await db.flush()
    captured: dict = {}

    def _fake_build_html(data, agp, **kw):
        captured["data"] = data
        captured["agp"] = agp
        return "ok"

    monkeypatch.setattr(rh, "_build_html", _fake_build_html)
    rt = SimpleNamespace(user_id=test_user.id, period_days=7, excluded_sources=None)
    assert await rh._build_report_artifact(rt, "cs", db) == "ok"
    od = captured["data"].advanced.get("isf_odhad")
    assert od is not None
    vecer = {b["blok"]: b for b in od["bloky"]}["vecer"]
    ref = await isf_service.odhad_isf(
        db, test_user.id, k_okamziku=datetime.fromisoformat(captured["data"].period_to))
    assert vecer["isf"] == ref.bloky["vecer"].isf == 2.0
    assert vecer["pocet_korekci"] == 5
    assert vecer["pouzitelny"] is True
    assert od["den"]["pocet_korekci"] == 5
    assert od["den"]["pouzitelny"] is False


# ═════════════════════════════════════════════════════════════════════════════
# R08 — AGP v reportu z období reportu (přepnutí volání, kontrakt V3-A)
# ═════════════════════════════════════════════════════════════════════════════

def _period(days: int):
    today = datetime.now(er.REPORT_TZ).replace(hour=0, minute=0, second=0, microsecond=0)
    return er.prague_period_start(today, days), today.astimezone(UTC)


async def _add_cgm(db, user_id: int, start, end, value: float, key: str):
    rows, ts, i = [], start, 0
    while ts < end:
        rows.append(dict(user_id=user_id, value=value, timestamp=ts, source="dexcom_share",
                         is_calibration=False, is_deleted=False,
                         idempotency_key=f"v3b-{key}-{i}"))
        ts += timedelta(minutes=5)
        i += 1
    if rows:
        await db.execute(insert(GlucoseReading), rows)
    await db.flush()
    return len(rows)


@pytest.fixture
def _cisty_kontext_cgm():
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)
    er._report_tz_var.set(er.REPORT_TZ)
    yield
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)


async def test_r08_agp_v_reportu_neobsahuje_dnesek(db, test_user, monkeypatch, _cisty_kontext_cgm):
    """Report 7 dní: v období 6,0, dnešek (rozběhnutý den) 15,0 ⇒ AGP v reportu
    ⛔ nesmí obsahovat 15,0 (dřív okno `teď − 8 dní` bez horní meze)."""
    pf, pt = _period(7)
    await _add_cgm(db, test_user.id, pf, pt, 6.0, "in")
    now = datetime.now(UTC)
    if now - pt < timedelta(minutes=10):   # těsně po půlnoci: dnešek přidat i tak
        now = pt + timedelta(minutes=30)
    await _add_cgm(db, test_user.id, pt, now, 15.0, "today")
    captured: dict = {}

    def _fake_build_html(data, agp, **kw):
        captured["data"] = data
        captured["agp"] = agp
        return "ok"

    monkeypatch.setattr(rh, "_build_html", _fake_build_html)
    rt = SimpleNamespace(user_id=test_user.id, period_days=7, excluded_sources=None)
    assert await rh._build_report_artifact(rt, "cs", db) == "ok"
    agp = captured["agp"]
    assert agp
    assert max(p["p95"] for p in agp) == 6.0
