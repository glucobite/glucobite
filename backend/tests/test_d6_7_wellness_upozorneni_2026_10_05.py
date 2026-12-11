"""⭐ D6-7 (5. 10. 2026, S5-15 / S5-48, rozhodnutí 5) — slovní verdikt Wellness
Score a věta o zdravotnickém prostředku.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-7":

a) Slovní verdikt Wellness Score („Vyborny / Dobry / Prumerny / Nizky —
   zvazte konzultaci s lekarem", pole ``interpretation`` z
   ``export_report._calc_gbite_wellness``) se v reportu NEZOBRAZUJE. Zůstává
   číslo a štítek ``INTERNI_STITEK``. Výpočet skóre i pole ``interpretation``
   beze změny (šablona ho jen nečte). Barvy pruhů až v D7.
b) Z upozornění „POUZE ORIENTACNI SIGNALY" (box Doporučení pro diskusi a
   lékařský souhrn) se maže JEN věta „GlucoBite neni zdravotnicky
   prostredek." Zbytek upozornění zůstává.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import glucose_stats as gs

UTC = timezone.utc

_VERDIKTY = {
    85: "Výborný — kompenzace i recovery na dobré úrovni",
    65: "Dobrý — prostor pro zlepšení",
    45: "Průměrný — sledujte trendy",
    30: "Nízký — zvažte konzultaci s lékařem",
}


def _blok() -> dict:
    return {"tir_percent": 80.0, "tbr1_percent": 0.5, "tbr2_percent": 0.0,
            "tar1_percent": 19.5, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": 0.5, "min_cgm": 3.5}


def _wellness(score: int) -> dict:
    return {
        "score": score,
        "interpretation": _VERDIKTY[score],
        "components": {
            "tir": {"contribution": 20, "included": True, "status": "included"},
            "hypo_free": {"contribution": 15, "included": True, "status": "included",
                          "days": 12, "total": 14, "measured_days": 14},
        },
        "computed_from": {"n_included": 2, "n_total": 2, "weight_total": 50,
                          "expected": ["tir", "hypo_free"], "sources": ["CGM"]},
    }


def _render(*, score: int | None = 30, tbr1: float = 0.5,
            locale: str = "cs") -> str:
    now = datetime.now(UTC)
    tir = 80.0
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "night_stats": _blok(), "day_stats": _blok(),
           "late_evening_stats": _blok(),
           "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": [],
           "tir_std_pct": tir}
    if score is not None:
        adv["gbite_wellness"] = _wellness(score)
    cgm = er.ReportCGMData(
        tir_percent=tir, tbr1_percent=tbr1, tbr2_percent=0.0,
        tar1_percent=max(0.0, 100.0 - tir - tbr1), below_target_percent=tbr1,
        total_readings=4000, avg_glucose=7.0, sensor_active_percent=95.0,
        gmi_percent=6.8, gri=25.0)
    cgm.gri_zone = gs.gri_zone(25.0)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(), cgm=cgm,
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(), advanced=adv)
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


# ─── a) Wellness Score bez slovního verdiktu ─────────────────────────────────

@pytest.mark.parametrize("score", sorted(_VERDIKTY))
def test_wellness_bez_slovniho_verdiktu_2026_10_05(score):
    """Dnes: pod pruhy kurzívou „Nizky — zvazte konzultaci s lekarem" atd."""
    html = _render(score=score)
    assert _VERDIKTY[score] not in html
    for slovo in ("Výborný —", "Dobrý —", "Průměrný —", "Nízký —",
                  "zvažte konzultaci", "sledujte trendy", "prostor pro zlepšení"):
        assert slovo not in html, slovo


def test_wellness_cislo_a_interni_stitek_zustavaji_2026_10_05():
    html = _render(score=65)
    i = html.index("GlucoBite Wellness Score")
    box = html[i:i + 3000]
    assert rh.INTERNI_STITEK in box
    assert '>65<span style="font-size:14px;color:#888">/100</span>' in box


def test_wellness_vypocet_a_pole_interpretation_beze_zmeny_2026_10_05():
    """Pole ``interpretation`` v datech zůstává (šablona ho jen nečte)."""
    import inspect
    src = inspect.getsource(er._calc_gbite_wellness)
    assert '"interpretation": interp' in src
    assert '"Nízký — zvažte konzultaci s lékařem"' in src
    assert '_gw.get("interpretation"' not in inspect.getsource(rh)


# ─── b) upozornění bez věty o zdravotnickém prostředku ───────────────────────

def test_upozorneni_bez_vety_o_zdravotnickem_prostredku_bez_pravidel_2026_10_05():
    html = _render(score=None)
    assert "není zdravotnický prostředek" not in html
    assert ("Nejedná se o lékařská doporučení. Všechny úpravy léčby konzultujte "
            "s endokrinologem.</span>") in html
    assert ("nenahrazují klinicky úsudek. Všechny úpravy léčby konzultujte "
            "s endokrinologem.</div>") in html
    assert html.count("POUZE ORIENTAČNÍ SIGNÁLY") >= 2


def test_upozorneni_bez_vety_o_zdravotnickem_prostredku_s_pravidly_2026_10_05():
    """TBR 6 % spustí pravidla ⇒ větev s kartami pravidel."""
    html = _render(score=None, tbr1=6.0)
    assert "Vysoká priorita" in html or "Střední priorita" in html
    assert "není zdravotnický prostředek" not in html
    assert ("Nejedná se o lékařská doporučení. Všechny úpravy léčby konzultujte "
            "s endokrinologem.</span>") in html


def test_katalog_novych_klicu_d6_7_2026_10_05():
    from locales import cs, en
    for k in ("report.d6.nejde_o_lekarska_doporuceni",
              "report.d6.nenahrazuji_klinicky_usudek"):
        assert "zdravotnick" not in cs.REPORT_TEXTS[k]
        assert "medical device" not in en.REPORT_TEXTS[k]
    # staré klíče zůstávají do úklidu
    assert "report.not_medical_device.v1" in cs.REPORT_TEXTS
    assert "report.p3b.they_do_not_replace_clinical_judgement" in en.REPORT_TEXTS


# ─── EN ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("score,tbr1", [(30, 0.5), (85, 6.0), (None, 0.5)])
def test_anglicky_report_bez_cestiny_d6_7_2026_10_05(score, tbr1):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(score=score, tbr1=tbr1, locale="en")
    assert _czech_hits(html) == []
    assert "not a medical device" not in html
    assert "není zdravotnický" not in html
    assert "These are not medical recommendations." in html
    assert "they do not replace clinical judgement" in html
    for slovo in ("Výborný", "Nízký", "zvazte", "Excellent —", "Low —"):
        assert slovo not in html, slovo
