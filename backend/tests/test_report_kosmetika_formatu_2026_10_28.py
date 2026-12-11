"""Report pro lékaře — kosmetika FORMÁTU (28. 10. 2026): 1420, 1423, 1428, 1431, 1432.

⭐ Dnes spadne → po opravě projde. ⛔ Čísla, prahy ani výpočty se nemění —
jen jak se číslo / štítek / nadpis vytiskne:

* **1431** štítek spouštěče „kroky" → „kroky nad 7 500" (práh z dat, jako
  vedlejší „kroky nad 130 % prumeru");
* **1428** ``_tisice_r18`` v češtině tisíce nezlomitelnou mezerou ``&#160;``;
* **1423** dlaždice r (stres, spánek, kroky) desetinnou čárkou (``_carka_d89``);
* **1432** popisky pruhu „Pod cilem (<3,9)" / „Nad cilem (>10,0)" / „V cili",
  poznámky TIR / nízká glykémie a zjištění CV desetinnou čárkou;
* **1420** nadpis „Unikatni GlucoBite analyza" → věcný „Doplnkova analyza".

EN beze změny (tečka, „7,500"). Render bez DB = modelová data R-1.T.
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from tests import test_r1_sanity_renderu_2026_10_06 as san

UTC = timezone.utc
_SRC = inspect.getsource(rh)


def _render_detail(locale: str) -> str:
    data = san._model("standard", locale).model_copy(deep=True)
    data.advanced["exercise_tar"]["tar_details"] = [
        {"date": "2026-10-01", "window": "14-17", "triggers": ["kroky", "relativni"],
         "confidence": "standardni"}]
    return rh._build_html(data, [], expires_str="e", remaining_str="r", snapshots=[],
                          locale=locale)


# ── 1428 · nezlomitelná mezera v tisících ────────────────────────────────────

def test_1428_tisice_nezlomitelnou_mezerou_2026_10_28():
    tok = rh._DESETINNA_CARKA_D89.set(True)
    try:
        assert rh._tisice_r18(7500) == "7&#160;500"
        assert rh._tisice_r18(999) == "999"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
    tok = rh._DESETINNA_CARKA_D89.set(False)
    try:
        assert rh._tisice_r18(7500) == "7,500"   # EN beze změny
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)


# ── 1431 · štítek „kroky" s prahem ───────────────────────────────────────────

def test_1431_stitek_kroky_s_prahem_cs_2026_10_28():
    h = _render_detail("cs")
    assert "2026-10-01" in h
    assert "kroky nad 7&#160;500</span>" in h
    assert ">kroky</span>" not in h
    assert "kroky nad 130 % průměru" in h   # vedlejší štítek beze změny


def test_1431_stitek_kroky_s_prahem_en_2026_10_28():
    h = _render_detail("en")
    assert "steps above 7,500</span>" in h
    assert "kroky nad" not in h


def test_1431_katalog_cs_en_2026_10_28():
    assert cs.REPORT_TEXTS["report.r1.kroky_nad_prah"] == "kroky nad "
    assert en.REPORT_TEXTS["report.r1.kroky_nad_prah"] == "steps above "


# ── 1423 · dlaždice r desetinnou čárkou ──────────────────────────────────────

@pytest.mark.parametrize("radek", [
    '_stress_r_txt = _carka_d89(f"{stress_r:.2f}")',
    '_act_r_txt = _carka_d89(f"{act_r:.3f}")',
    '_fmt_sleep_r_3f = _carka_d89(f"{sleep_r:.3f}")',
])
def test_1423_dlazdice_r_pres_carku_2026_10_28(radek):
    assert radek in _SRC, radek


def test_1423_carka_jen_v_cestine_2026_10_28():
    tok = rh._DESETINNA_CARKA_D89.set(True)
    try:
        assert rh._carka_d89(f"{-0.5:.3f}") == "-0,500"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
    tok = rh._DESETINNA_CARKA_D89.set(False)
    try:
        assert rh._carka_d89(f"{-0.5:.3f}") == "-0.500"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)


# ── 1432 · popisky pásem, poznámky TIR a CV desetinnou čárkou ────────────────

def test_1432_popisky_pasem_cs_carkou_2026_10_28():
    h = san._render("vlastni_3_6", "cs")
    assert "Pod cílem (&lt;3,6)" in h
    assert "Nad cílem (&gt;9,0)" in h
    assert re.search(r"Pod cílem \(&lt;\d+\.\d\)", h) is None
    assert re.search(r"Nad cílem \(&gt;\d+\.\d\)", h) is None
    assert re.search(r"V cíli \d+\.\d(&#8211;|–)", h) is None


def test_1432_poznamky_a_cv_v_sablone_2026_10_28():
    for staré in ('f"TIR {tir:.1f}% — splňuje cíl', 'f"TIR {tir:.1f}% — pod cílem"',
                  "{_tir_eval:.1f}% — splňuje cíl", "{_tir_eval:.1f}% — pod cílem",
                  'f"Nízká glykem. {tbr1:.1f}%', "CV {data.cgm.cv_percent:.1f}% (cíl"):
        assert staré not in _SRC, staré


def _render_poznamky(locale: str, *, tir: float, tbr1: float, cv: float) -> str:
    now = datetime(2026, 10, 5, 22, 0, tzinfo=UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=100.0 - tir - tbr1,
            below_target_percent=tbr1, total_readings=4000, avg_glucose=7.5,
            cv_percent=cv, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": tir},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r", snapshots=[],
                          locale=locale)


def test_1432_poznamky_cs_carkou_en_teckou_2026_10_28():
    h = _render_poznamky("cs", tir=60.5, tbr1=6.5, cv=42.5)
    assert "TIR 60,5% — pod cílem" in h
    assert "Nízká glykem. 6,5% — nad cílem" in h
    assert "CV 42,5% (cíl ≤36%)" in h
    h_en = _render_poznamky("en", tir=60.5, tbr1=6.5, cv=42.5)
    assert "TIR 60.5%" in h_en
    assert "60,5" not in h_en


# ── 1420 · věcný nadpis místo „Unikatni GlucoBite analyza" ───────────────────

def test_1420_vecny_nadpis_2026_10_28():
    radky = [r for r in _SRC.splitlines() if not r.lstrip().startswith("#")]
    kod = "\n".join(radky)
    assert "Unikátní GlucoBite analýza" not in kod
    assert kod.count("Doplňková analýza {EB}") == 3
    assert cs.REPORT_TEXTS["report.p3b.unique_glucobite_analysis"] == "Doplňková analýza"
    assert en.REPORT_TEXTS["report.p3b.unique_glucobite_analysis"] == "Supplementary analysis"
