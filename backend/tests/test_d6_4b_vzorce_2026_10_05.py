"""⭐ D6-4b (5. 10. 2026) — vzorce v datech (``export_report._detect_patterns``)
bez tvrzení o příčině.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-4", část v ``routers/export_report.py``:

* S5-18: „Překorigování vede k hypo" / „N× korekce nejspíš skončila
  hypoglykemií (překorigování)…" → nadpis „Hypo po korekci", text „Po N
  korekcích bez jídla přišla do 3 h hypoglykémie. Korekce a jejich odstup
  probrat s lékařem." (3 h = ``KOREKCE_OKNO_DO``);
* S5-17: „Reaktivní dávkování (honění výkyvů)" / „Ve dnech s horší glykemií …
  nižší průměr to nepřináší — spíš víc výkyvů … Spíš popis stylu než problém."
  → neutrální nadpis, „Ve dnech s Wellness Score pod 60 byla průměrná denní
  dávka o X % vyšší než v ostatních dnech — souvislost, ne příčina."; u metody
  ``tdd_per_meal_auc`` (TDD ÷ součet AUC čistých jídel dne) ⛔ „denní dávka".

Prahy spuštění (≥ 3 hypa po korekci, ``ir_modifier`` ≥ 15) a data beze změny.
Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

import inspect
from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc

DNES = ("Překorigování", "překorigování", "nejspíš skončila", "Reaktivní dávkování",
        "honění", "horší glykemií", "nižší průměr to nepřináší", "víc výkyvů",
        "popis stylu než problém")


def _vzorce(*, over: int = 4, ir_mod: float | None = 22.0,
            ir_method: str | None = "tdd_per_meal_auc", corr_ratio: float = 10.0,
            locale: str = "cs") -> list[dict]:
    adv = {"basal_bolus": {"correction_overshoot_count": over,
                           "correction_ratio": corr_ratio},
           "ir_modifier_data": {"ir_modifier": ir_mod, "ir_method": ir_method}}
    if ir_method is None:
        adv["ir_modifier_data"].pop("ir_method")
    token = er._report_locale_var.set(locale)
    try:
        return er._detect_patterns(adv)
    finally:
        er._report_locale_var.reset(token)


def _karta(vzorce: list[dict], titulek: str) -> dict | None:
    return next((p for p in vzorce if p["title"] == titulek), None)


# ─── S5-18 ───────────────────────────────────────────────────────────────────

def test_hypo_po_korekci_popis_dat_2026_10_05():
    k = _karta(_vzorce(over=4), "Hypo po korekci")
    assert k is not None
    assert k["text"] == ("Po 4 korekcích bez jídla přišla do 3 h hypoglykémie. "
                         "Korekce a jejich odstup probrat s lékařem.")
    assert k["tone"] == "watch"
    assert not any(f in k["title"] + k["text"] for f in DNES)


def test_hypo_po_korekci_prah_a_okno_beze_zmeny_2026_10_05():
    assert _karta(_vzorce(over=2), "Hypo po korekci") is None
    assert _karta(_vzorce(over=3), "Hypo po korekci") is not None
    assert er.KOREKCE_OKNO_DO.total_seconds() == 3 * 3600
    src = inspect.getsource(er._detect_patterns)
    assert "if corr_over >= 3:" in src
    assert "report.pattern.overcorrection" not in src


# ─── S5-17 ───────────────────────────────────────────────────────────────────

def test_wellness_davka_metoda_tdd_fallback_denni_davka_2026_10_05():
    k = _karta(_vzorce(ir_method="tdd_fallback"), "Inzulin ve dnech s nižším Wellness Score")
    assert k is not None
    assert k["text"] == ("Ve dnech s Wellness Score pod 60 byla průměrná denní dávka o 22 % "
                         "vyšší než v ostatních dnech — souvislost, ne příčina.")
    assert not any(f in k["title"] + k["text"] for f in DNES)


@pytest.mark.parametrize("metoda", ["tdd_per_meal_auc", None])
def test_wellness_davka_metoda_auc_bez_denni_davky_2026_10_05(metoda):
    k = _karta(_vzorce(ir_method=metoda), "Inzulin ve dnech s nižším Wellness Score")
    assert k is not None
    assert "denní dávka" not in k["text"]
    assert "na jednotku plochy pod křivkou glykémie po jídlech (AUC)" in k["text"]
    assert "o 22 % víc inzulinu než v ostatních dnech — souvislost, ne příčina." in k["text"]
    assert not any(f in k["title"] + k["text"] for f in DNES)


def test_wellness_davka_prah_a_pripona_beze_zmeny_2026_10_05():
    assert _karta(_vzorce(ir_mod=14.9), "Inzulin ve dnech s nižším Wellness Score") is None
    assert _karta(_vzorce(ir_mod=None), "Inzulin ve dnech s nižším Wellness Score") is None
    k = _karta(_vzorce(ir_mod=15.0, corr_ratio=45.0), "Inzulin ve dnech s nižším Wellness Score")
    assert k["text"].endswith("souvislost, ne příčina. Podíl korekcí je 45 %.")
    src = inspect.getsource(er._detect_patterns)
    assert "ir_mod >= 15" in src and "report.pattern.reactive.text" not in src


# ─── report + EN ─────────────────────────────────────────────────────────────

def _render(patterns: list[dict], locale: str = "cs") -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.0,
            sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=14),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 80.0, "patterns": patterns},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_zadny_text_dnes_v_cz_reportu_d6_4b_2026_10_05():
    for metoda in ("tdd_per_meal_auc", "tdd_fallback"):
        html = _render(_vzorce(ir_method=metoda))
        assert "Hypo po korekci" in html
        assert "Inzulin ve dnech s nižším Wellness Score" in html
        assert [f for f in DNES if f in html] == []


def test_klice_d6_4b_v_obou_katalozich_2026_10_05():
    klice = ("report.pattern.hypo_po_korekci_d6.title", "report.pattern.hypo_po_korekci_d6.text",
             "report.pattern.wellness_davka_d6.title", "report.pattern.wellness_davka_d6.text_tdd",
             "report.pattern.wellness_davka_d6.text_auc")
    for k in klice:
        assert k in cs.MESSAGES and k in en.MESSAGES and cs.MESSAGES[k] != en.MESSAGES[k], k
    # ⭐ úklid katalogu (run6, 3. 11. 2026): nepoužívaný `overcorrection.*` pryč
    # (šablona ho nevolá — hlídá `assert "report.pattern.overcorrection" not in
    # src` výš); `reactive.text` se dál používá ⇒ zůstává.
    for k in ("report.pattern.overcorrection.title", "report.pattern.overcorrection.text"):
        assert k not in cs.MESSAGES and k not in en.MESSAGES, k
    assert "report.pattern.reactive.text" in cs.MESSAGES
    assert "report.pattern.reactive.text" in en.MESSAGES


@pytest.mark.parametrize("metoda", ["tdd_per_meal_auc", "tdd_fallback"])
def test_anglicky_report_bez_cestiny_d6_4b_2026_10_05(metoda):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    vz = _vzorce(ir_method=metoda, locale="en")
    html = _render(vz, locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Hypo after a correction" in html
    assert "After 4 corrections without a meal, hypoglycaemia followed within 3 h." in html
    assert "an association, not a cause" in html
    for stare in ("overcorrection", "chasing", "Reactive", "dosing style"):
        assert stare not in html, stare
    if metoda == "tdd_per_meal_auc":
        assert "daily dose" not in html.split("Insulin on days with a lower Wellness Score")[1][:600]
