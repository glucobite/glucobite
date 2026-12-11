"""⭐ R-1.6 (6. 10. 2026) — interní žargon a reklama z lékařské zprávy pryč.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „### R-1.6" (nálezy DO-11, DO-12, N-6, N-7 v KONTROLA-ZAPIS-1.37.6):

* DO-11 — „Sprint 10 párování", „Fáze 1", „Confidence: …" (→ „jistota:
  vysoká / střední / nízká"), „Data z iob_timeline tabulky", „(převzato
  z dřívější verze)" (text z ``services/iob_parametry.py`` — ⛔ soubor beze
  změny, přeloženo v šabloně → „(zdroj: výchozí nastavení)");
* N-7 — validace 30min predikce pryč, vzorce IOB filtru / stackingu lidskou
  větou, „relativni" (kroky), „Garmin CIQ widget", „Data uložena v UTC",
  „Popis vpravo", interní označení pera netisknout;
* DO-12 — „GlucoBite App v1.0 | Report v2.0" → verze backendu
  (``build_info.BACKEND_VERSION``);
* N-6 — štítek „Unikátní" a věty „není dostupná v LibreView ani Dexcom
  Clarity" pryč.

„Dnes spadne → po opravě projde": puštěno proti HEAD šabloně (2d6cc377) ze
scratchpadu. ⛔ Výpočty, IOB model, prahy a barvy beze změny — test kontroluje
jen tištěné texty (prahy z dat se tisknou dál).
"""
from __future__ import annotations

import html as _html
import re
from datetime import datetime, timezone
from pathlib import Path

import pytest

from build_info import BACKEND_VERSION
from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from tests import test_r1_sanity_renderu_2026_10_06 as san
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc
LOCALES = ["cs", "en"]
_SRC = Path(rh.__file__)


def _render(advanced: dict, locale: str = "cs") -> str:
    now = datetime(2026, 10, 5, 22, 0, tzinfo=UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 80.0}
    for k, v in advanced.items():
        if k == "user_profile":
            adv["user_profile"] = {**adv["user_profile"], **v}
        else:
            adv[k] = v
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
                             below_target_percent=1.0, total_readings=4000,
                             avg_glucose=6.5, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0, avg_rapid_daily=32.0,
                                     avg_slow_daily=18.0),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _vse(markup: str) -> str:
    """Celé HTML (i atributy title) s rozbalenými entitami, bez diakritiky."""
    return san._fold(_html.unescape(markup))


# ═════════════════════════════════════════════════════════════════════════════
# (1) Modelový render R-1.T — zakázané řetězce (CZ i EN, 3 nastavení cíle)
# ═════════════════════════════════════════════════════════════════════════════

ZAKAZANE = [
    r"Sprint 10", r"Faze 1", r"Phase 1", r"Confidence:", r"iob_timeline",
    r"App v1\.0", r"Report v2\.0", r"LibreView", r"Dexcom Clarity",
    r'class="badge badge-unique"', r'class="unique-badge"',
    r"funkce nedostupne", r"features not available",
    r"dynamicky prah", r"dynamic threshold", r"prumern\. rapid TDD",
    r"Data ulozena v UTC", r"stored in UTC", r"CIQ widgetu", r"CIQ widget \(",
    r"Popis vpravo", r"description on the right",
]


@pytest.mark.parametrize("nastaveni", [n for n, _, _ in san.NASTAVENI])
@pytest.mark.parametrize("locale", LOCALES)
def test_model_bez_zargonu_a_reklamy_2026_10_06(nastaveni, locale):
    h = _vse(san._render(nastaveni, locale))
    nalezy = {v: h[max(0, m.start() - 60):m.end() + 40]
              for v in ZAKAZANE for m in [re.search(v, h, re.I)] if m}
    assert nalezy == {}, nalezy


@pytest.mark.parametrize("locale", LOCALES)
def test_verze_serveru_z_build_info_2026_10_06(locale):
    """DO-12: 4 místa (2 patičky souhrnu, patička reportu, „Generovano")."""
    h = san._render("standard", locale)
    slovo = "verze serveru" if locale == "cs" else "server version"
    assert h.count(f"GlucoBite ({slovo} {BACKEND_VERSION})") == 4, h.count(slovo)


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", "Jistota návrhu kalkulačky: vysoká&#160;8."),
    ("en", "Certainty of calculator suggestions: high&#160;8."),
])
def test_jistota_navrhu_lidsky_2026_10_06(locale, ocekavane):
    """DO-11: „Confidence: high: 8" → „Jistota navrhu kalkulacky: vysoka 8"."""
    assert ocekavane in san._render("standard", locale)


@pytest.mark.parametrize("locale", LOCALES)
def test_jistota_vsechny_stupne_poradi_a_neznamy_2026_10_06(locale):
    h = _render({"bolus_assistant": {
        "total_suggestions": 10, "confirmed": 5, "meals_evaluated": 0,
        "meals_successful": 0, "meal_success_rate_pct": None, "pizza_meal_count": 0,
        "confidence_breakdown": {"low": 1, "unknown": 2, "high": 3, "medium": 4,
                                 "zvlastni": 5}}}, locale)
    if locale == "cs":
        assert ("Jistota návrhu kalkulačky: vysoká&#160;3 | střední&#160;4 | nízká&#160;1 | "
                "neuvedená&#160;2 | zvlastni&#160;5.") in h
    else:
        assert ("Certainty of calculator suggestions: high&#160;3 | medium&#160;4 | low&#160;1 | "
                "not stated&#160;2 | zvlastni&#160;5.") in h
    assert "Confidence" not in h


@pytest.mark.parametrize("locale", LOCALES)
def test_stacking_definice_lidskou_vetou_2026_10_06(locale):
    """N-7: vzorec stackingu → věta; citace L2-23 za větou (D8-2) zůstává."""
    h = san._render("standard", locale)
    if locale == "cs":
        assert ("Stacking = nová dávka podaná, když z předchozích dávek ještě působilo víc než "
                "1,5 U aktivního inzulinu (práh = desetina průměrné denní dávky rychlého "
                "inzulinu, nejméně 1,5 U). Může vést k kumulativní hypoglykemii.<sup") in h
    else:
        assert ("Stacking = a new dose given while more than 1.5 U of active insulin from "
                "previous doses was still acting (threshold = one tenth of the mean daily "
                "rapid-insulin dose, at least 1.5 U). May lead to cumulative "
                "hypoglycaemia.<sup") in h


# ═════════════════════════════════════════════════════════════════════════════
# (2) Cílené rendery — místa, která modelový render nekreslí
# ═════════════════════════════════════════════════════════════════════════════

_IOB_HOD = [{"hour": h, "avg_iob": 1.0, "avg_cgm": 6.0} for h in range(24)]


@pytest.mark.parametrize("locale", LOCALES)
def test_oznaceni_pera_se_netiskne_2026_10_06(locale):
    """N-7: v popisu IOB modelu jen typ inzulinu, ⛔ název / sériové číslo pera."""
    jedno = _render({"user_profile": {"pen_subtypes": {"NovoPen6-SN-0042A7": "fiasp"}},
                     "avg_iob_hourly": _IOB_HOD}, locale)
    assert "SN-0042A7" not in jedno
    assert "Fiasp &#8212; DIA=" in jedno or "Fiasp — DIA=" in jedno
    vice = _render({"user_profile": {"pen_subtypes": {"Pero-A-77F1": "fiasp",
                                                      "Pero-B-90C2": "novorapid"}},
                    "avg_iob_hourly": _IOB_HOD}, locale)
    assert "77F1" not in vice and "90C2" not in vice
    assert "Fiasp: DIA=" in vice and "NovoRapid: DIA=" in vice


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", "(zdroj: výchozí nastavení)"), ("en", "(source: default settings)")])
def test_prevzato_z_drivejsi_verze_lidsky_2026_10_06(locale, ocekavane):
    """DO-11: zdroj „migrace" → „(zdroj: výchozí nastavení)"; text
    `services/iob_parametry.py` (API, appka) beze změny."""
    h = _render({"user_profile": {"iob_aktivni_inzulin": {
        "nazev": "Humalog", "dia_min": 270, "peak_min": 65, "zdroj": "migrace",
        "platne_od": "2026-10-02T00:00:00+00:00"}}, "avg_iob_hourly": _IOB_HOD}, locale)
    assert ocekavane in h
    assert "převzato" not in h and "carried over" not in h
    from services import iob_parametry  # ⛔ soubor beze změny
    assert "převzato z dřívější verze" in Path(iob_parametry.__file__).read_text(encoding="utf-8")


@pytest.mark.parametrize("locale", LOCALES)
def test_validace_predikce_netiskne_2026_10_06(locale):
    """N-7: „Zpetna validace 30min predikce … linearni model" z lékařské zprávy pryč."""
    prof = [{"date": "2026-10-0%d" % d, "prediction_accuracy": {
        "mean_error": 0.8, "within_1_pct": 70.0, "n_predictions": 40}} for d in range(1, 4)]
    h = _vse(_render({"daily_profiles": prof}, locale)).lower()
    for v in ("zpetna validace", "30min predikce", "validovanych predikci", "linearni model",
              "retrospective validation", "30-min prediction", "validated predictions",
              "linear model"):
        assert v not in h, v


@pytest.mark.parametrize("locale", LOCALES)
def test_iob_filtr_nalacno_lidskou_vetou_2026_10_06(locale):
    """N-7: „IOB filtr: … (max(0,5; TDD×3%))" → věta; práh z dat beze změny."""
    h = _render({"night_stats": {"fasting_stats": {
        "median_fasting_cgm": 6.1, "avg_fasting_cgm": 6.2, "cv_fasting": 10.0,
        "days_with_fasting_data": 10, "iob_threshold_used": 0.9}}}, locale)
    assert "IOB filtr" not in h and "IOB filter" not in h and "TDD&times;3" not in h
    if locale == "cs":
        assert ("&#8505; Bez měření, kdy byl aktivní inzulin &ge; <b>0,90 U</b> (práh = 3 % "
                "průměrné denní dávky inzulinu, nejméně 0,5 U).") in h
    else:
        assert ("&#8505; Excluding readings when active insulin was &ge; <b>0.90 U</b> "
                "(threshold = 3% of the mean total daily insulin dose, at least 0.5 U).") in h


@pytest.mark.parametrize("locale,ocekavane", [
    ("cs", "kroky nad 130 % průměru"), ("en", "steps above 130% of average")])
def test_stitek_relativni_kroky_lidsky_2026_10_06(locale, ocekavane):
    """N-7: štítek spouštěče „relativni" (vedle „kroky") → lidsky. Sekce vzorců
    se kreslí jen s heatmapou ≥ 50 buněk ⇒ modelová data R-1.T + detail dne."""
    data = san._model("standard", locale).model_copy(deep=True)
    data.advanced["exercise_tar"]["tar_details"] = [
        {"date": "2026-10-01", "window": "14-17", "triggers": ["kroky", "relativni"],
         "confidence": "standardni"}]
    h = rh._build_html(data, [], expires_str="e", remaining_str="r", snapshots=[],
                       locale=locale)
    assert "2026-10-01" in h  # řádek detailu se vykreslil
    assert ocekavane in h
    assert ">relativni<" not in h
    if locale == "en":
        assert _czech_hits(h) == []


def test_zdrojovy_text_sablony_bez_zargonu_2026_10_06():
    """Místa, která modelová data nekreslí (Body Battery, spánek bez dat …):
    v ŘETĚZCÍCH šablony (bez komentářů) nic z N-6 / DO-11 / DO-12."""
    radky = [r for r in _SRC.read_text(encoding="utf-8").splitlines()
             if not r.lstrip().startswith("#")]
    src = "\n".join(radky)
    # (docstringy smí zmínit „srovnat s LibreView/Clarity" — hledají se tištěné věty)
    for v in ("dostupna v LibreView", "nedostupne v LibreView", "neni v LibreView",
              "Dexcom Clarity", "Sprint 10", "(Faze 1)", "Confidence:",
              "iob_timeline tabulky", "hodnota z iob_timeline", "Zpetna validace",
              "GlucoBite App v1.0", "GlucoBite Report v2.0", "CIQ widgetu",
              "Data ulozena v UTC", "Popis vpravo", 'class="badge badge-unique"',
              '<span class="unique-badge">', "p\\u0159evzato z d"):
        assert v not in src, v


# ═════════════════════════════════════════════════════════════════════════════
# (3) Katalog — nové klíče cs ⇔ en, EN bez češtiny
# ═════════════════════════════════════════════════════════════════════════════

KLICE_R16 = [
    "report.r1.zdroj_vychozi_nastaveni", "report.r1.rapid_k_jidlu",
    "report.r1.stacking_def_a", "report.r1.stacking_def_b", "report.r1.stacking_def_c",
    "report.r1.iob_pri_zacatku_hypa", "report.r1.statistiky_kalkulatoru",
    "report.r1.jistota_navrhu", "report.r1.jistota_vysoka", "report.r1.jistota_stredni",
    "report.r1.jistota_nizka", "report.r1.jistota_neuvedena", "report.r1.kroky_nad_130",
    "report.r1.strana_1_verze", "report.r1.strana_2_verze", "report.r1.verze_serveru",
    "report.r1.generovano_verze", "report.r1.nutricni_data_castecne",
    "report.r1.casy_mistni", "report.r1.davky_k_jidlu", "report.r1.data_kroku_garmin",
    "report.r1.bez_mereni_iob", "report.r1.prah_3_procenta", "report.r1.popis_ve_sloupci",
]


def test_nove_klice_cs_en_2026_10_06():
    for k in KLICE_R16:
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k
        assert cs.REPORT_TEXTS[k] != en.REPORT_TEXTS[k], k
        for v in ("Sprint", "Faze", "Phase", "Confidence", "iob_timeline", "LibreView",
                  "Clarity", "CIQ", "UTC", "vpravo", "v1.0", "v2.0"):
            assert v not in cs.REPORT_TEXTS[k] and v not in en.REPORT_TEXTS[k], (k, v)
    # staré klíče zůstávají do úklidu po 31. 10.
    for k in ("report.p3b.only_rapid_insulin_assigned_meal_sprint", "report.b7.prevzato",
              "report.p3b.page_1_2_glucobite_app_v1",
              "report.p3b.analysis_not_available_libreview_dexcom_clarity"):
        assert k in cs.REPORT_TEXTS and k in en.REPORT_TEXTS, k


@pytest.mark.parametrize("nastaveni", [n for n, _, _ in san.NASTAVENI])
def test_en_bez_cestiny_2026_10_06(nastaveni):
    assert _czech_hits(san._render(nastaveni, "en")) == []
