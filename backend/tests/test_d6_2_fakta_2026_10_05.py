"""⭐ D6-2 (5. 10. 2026, S5-65 / S5-52 / S5-129 / S5-76) — fakta v textu
reportu podle kódu a registru zdrojů.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-2":

a) GMI × lab HbA1c: verdikt „Dobrá shoda / GMI nadhodnocuje / podhodnocuje"
   s barvou, „Delta > 0,3 % může naznačovat … (glycation gap). Ref: Bergenstal
   2018" a „do ±0,3 % je běžná shoda" → jen rozdíl v procentních bodech
   a věta ze zdroje L4-04 (≥ 0,3 bodu 51 %, ≥ 0,5 bodu 28 %) s citací.
b) Nezaznamenaná jídla: text „> 3U" u střední / nízké / opožděné, kód od
   „> 5 U" ⇒ konstanta ``export_report.PHANTOM_MIN_DAVKA_U`` v detekci i textu;
   „Skutečný podíl … pravděpodobně X %, nikoliv Y %" → „Bez těchto N
   kandidátů by podíl korekčních bolusů byl X % (se všemi Y %)."
c) Tooltip „ADA 2024 cíl: < {horní mez pacienta}" → „tvoje horní mez".
d) SpO2 „SNÍŽENÁ — n/N nocí <95%" → „n z N nocí pod 95 %".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc


# ── data ─────────────────────────────────────────────────────────────────────

def _gmi_adv() -> dict:
    """GMI 7,0 % / lab HbA1c 7,4 % (rozdíl −0,4) — dřív „GMI podhodnocuje"."""
    return {
        "gmi_hba1c_delta": {
            "gmi_pct": 7.0, "lab_hba1c": 7.4, "delta": -0.4,
            "days_since_lab": 30, "interpretation": "GMI podhodnocuje HbA1c",
            "lab_date": "01.09.2026", "reliable": True,
        },
        "gmi_lab_hba1c": {
            "gmi_pct": 7.0, "gmi_mmolmol": 53.0, "lab_hba1c_pct": 7.4,
            "delta_pct": -0.4, "agreement": "gmi_lower", "lab_date": "01.09.2026",
            "lab_date_iso": "2026-09-01", "days_since_lab": 30, "stale": False,
            "source": "profile", "converted_from_mmolmol": False,
            "original_value": 7.4, "original_unit": "%",
        },
    }


def _phantom_adv(*, delayed: int = 1) -> dict:
    return {
        "basal_bolus": {"basal_ratio": 45.0, "bolus_ratio": 55.0, "status": "ok",
                        "meal_bolus_count": 30, "correction_bolus_count": 20,
                        "correction_ratio": 40.0, "correction_success_rate": 60.0},
        "phantom_meals": {"count": 3 + delayed, "high_confidence": 1,
                          "medium_confidence": 1, "low_confidence": 1,
                          "low_delayed_confidence": delayed, "boluses": []},
    }


def _meal_adv() -> dict:
    def _a(name, auc):
        return {"meal_name": name, "occurrence_count": 4, "avg_auc": auc,
                "median_auc": auc, "avg_peak": 11.0, "trend": "stable",
                "success_rate_pct": 50.0, "success_count": 2, "success_total": 4,
                "tar_rate_pct": 50.0, "tar_count": 2, "tar_total": 4,
                "tar_contribution_pct": 10.0}
    return {"meal_aggregates": [_a("Rohlik", 300.0), _a("Ryze", 250.0)]}


def _oura_adv() -> dict:
    daily = [{"date": f"2026-09-{d:02d}", "sleep_score": 80, "hrv": 40.0, "rhr": 50.0,
              "temp_dev": 0.1, "spo2": 94.0, "deep_pct": 20.0} for d in range(1, 8)]
    return {"oura": {"available": True, "days": 7, "avg_sleep_score": 80, "avg_hrv": 40.0,
                     "avg_rhr": 50.0, "avg_temperature_deviation": 0.1, "avg_spo2": 94.0,
                     "avg_readiness": 75, "temperature_alerts": [], "daily": daily,
                     "hrv_trend": None, "correlations": [],
                     "spo2_screening": {"avg": 94.0, "classification": "low",
                                        "low_nights": 3, "critical_nights": 0,
                                        "total_nights": 7, "osa_flag": False}}}


def _render(adv_extra: dict, *, locale: str = "cs", target_high: float = 10.0) -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": target_high},
           "tir_std_pct": 75.0}
    adv.update(adv_extra)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=2.0, tar1_percent=23.0,
            below_target_percent=2.0, total_readings=4000, avg_glucose=8.0,
            sd_glucose=2.5, cv_percent=31.0, sensor_active_percent=95.0,
            gmi_percent=7.0, gmi_mmolmol=53.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=40.0),
        quality=er.ReportDataQuality(days_with_data=14),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cislo_za(html: str, kotva: str) -> str | None:
    i = html.index(kotva) + len(kotva)
    m = re.match(r"<sup[^>]*>\[?(\d+)", html[i:])
    return m.group(1) if m else None


# ─── a) GMI × HbA1c ──────────────────────────────────────────────────────────

def test_gmi_hba1c_bez_verdiktu_2026_10_05():
    html = _render(_gmi_adv())
    for f in ("podhodnocuje", "nadhodnocuje", "Dobrá shoda", "Dobrá shoda",
              "glycation gap", "glykační mezera", "běžná shoda", "Bergenstal 2018, <i>"):
        assert f not in html, f
    assert "Rozdíl GMI &minus; HbA1c: <b>-0,4</b> procentního bodu" in html
    i = html.index("Rozdíl (GMI &minus; HbA1c)")
    karta = html[i:html.index("</div></div>", i)]
    assert "-0,4" in karta and "procentního bodu" in karta
    assert "#2563EB" not in karta and "#D97706" not in karta


def test_gmi_hba1c_veta_51_procent_s_citaci_l4_04_2026_10_05():
    html = _render(_gmi_adv())
    assert "51 %" in html and "28 %" in html
    n1 = _cislo_za(html, rh._GMI_HBA1C_STUDIE_D62)
    n2 = _cislo_za(html, rh._GMI_HBA1C_STUDIE_D62_CS)
    assert n1 is not None and n1 == n2
    assert "⟦CIT:" not in html
    # L4-04 = Bergenstal 2018 jen v oddílu Zdroje
    assert "Bergenstal" in html.split('id="zdroje"')[1]
    # věta „běžný jev" zůstává
    assert "Rozdíl GMI vs. HbA1c je běžný jev a sám o sobě nic nediagnostikuje" in html


# ─── b) nezaznamenaná jídla ──────────────────────────────────────────────────

def test_phantom_text_minimalni_davka_5_u_vsude_2026_10_05():
    html = _render(_phantom_adv())
    assert "&gt;3U" not in html
    i = html.index("&#128269; Detekováno")
    box = html[i:html.index("</div>", i)]
    assert box.count("&gt;5U") == 4
    for f in ("U + CGM +2,5 za 45 min před bolusem", "U + CGM +1,5 za 60 min před bolusem",
              "U + CGM +1,0 za 90 min před bolusem", "nárůst +1,5 za 90–180 min po bolusu"):
        assert f in box, f


def test_phantom_veta_o_podilu_korekci_2026_10_05():
    html = _render(_phantom_adv())
    assert "nikoliv" not in html and "Skutečný podíl" not in html
    # 20 korekcí − 4 kandidáti = 16 z 50 bolusů = 32 %; se všemi 40 %
    # 🟡 D7-7 (6. 10. 2026, K-D6-2): znění „Bez techto … (se vsemi Y %)" → „Kdyby
    # techto N kandidatu byly jidelni bolusy … (ted Y %)" (výpočet a čísla beze změny).
    assert "Bez těchto" not in html and "se všemi" not in html
    assert ("Kdyby těchto <b>4</b> kandidátů byly jídelní bolusy, podíl korekčních "
            "bolusů by byl <b>32%</b> (teď 40%).") in html


def test_phantom_konstanta_v_detekci_i_textu_2026_10_05(monkeypatch):
    assert er.PHANTOM_MIN_DAVKA_U == 5.0
    src = inspect.getsource(er._detect_phantom_meals)
    assert src.count("dose.amount > PHANTOM_MIN_DAVKA_U") == 4
    assert "> 5.0" not in src and "> 3.0" not in src
    monkeypatch.setattr(er, "PHANTOM_MIN_DAVKA_U", 6.0)
    assert _render(_phantom_adv()).count("&gt;6U") == 4


def _row(ts, v):
    return SimpleNamespace(timestamp=ts, value=v)


def _davka(ts, u):
    return SimpleNamespace(timestamp=ts, amount=u, meal_event_id=None)


@pytest.mark.parametrize("davka,ocekavano", [(5.0, 0), (5.1, 1), (3.5, 0)])
def test_phantom_detekce_beze_zmeny_prah_ostre_nad_5_2026_10_05(davka, ocekavano):
    """Výsledek detekce stejný jako před D6-2: střední úroveň (+2,0 za 60 min)
    se počítá jen ostře nad 5 U."""
    t0 = datetime(2026, 9, 1, 12, 0, tzinfo=UTC)
    rows = [_row(t0 + timedelta(minutes=m), 6.0 + max(0, m + 60) * 2.0 / 60 if m <= 0 else 8.0)
            for m in range(-120, 181, 5)]
    out = er._detect_phantom_meals([_davka(t0, davka)], rows, [])
    assert out["count"] == ocekavano


# ─── c) tooltip horní meze ───────────────────────────────────────────────────

def test_tooltip_horni_mez_pacienta_ne_ada_2026_10_05():
    html = _render(_meal_adv(), target_high=9.0)
    assert "ADA 2024 cíl" not in html
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („vase horni mez")
    assert "(vaše horní mez: &lt;9,0 mmol/L za 2h)" in html
    assert "Vaše horní mez: &lt;9,0 mmol&sol;L" in html
    assert "tvoje horní mez" not in html.lower()


# ─── d) SpO2 ─────────────────────────────────────────────────────────────────

def test_spo2_popis_bez_snizena_2026_10_05():
    html = _render(_oura_adv())
    assert "SNIZENA" not in html
    assert "3 z 7 nocí pod 95 %" in html


# ─── EN ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("extra", ["gmi", "phantom", "meal", "oura"])
def test_anglicky_report_bez_cestiny_d6_2_2026_10_05(extra):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    adv = {"gmi": _gmi_adv(), "phantom": _phantom_adv(), "meal": _meal_adv(),
           "oura": _oura_adv()}[extra]
    html = _render(adv, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "SNIZENA" not in html and "noci" not in html
    if extra == "gmi":
        assert "51 %" in html and "percentage points" in html
    if extra == "phantom":
        # 🟡 D7-7 (K-D6-2): „Without these" → „If these … were meal boluses".
        assert "Without these" not in html
        assert "If these <b>4</b> candidates were meal boluses" in html
    if extra == "meal":
        # (jiné „ADA 2024 target: CGM < 10,0" věty maže až D6-8)
        assert "(your upper limit: &lt;10.0" in html
        assert "Your upper limit: &lt;10.0 mmol&sol;L" in html
        assert "(ADA 2024 target: &lt;" not in html
        assert "ADA 2024 target: &lt;10.0 mmol&sol;L" not in html
    if extra == "oura":
        assert "3 of 7 nights below 95 %" in html
