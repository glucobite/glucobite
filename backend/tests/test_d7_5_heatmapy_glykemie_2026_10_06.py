"""⭐ D7-5 (6. 10. 2026) — heatmapy glykémie: pásma jen podle L4-01, SD bez hodnocení.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D6-A-D7-2026-10-05.md``
část B „### D7-5" (S5-45, S5-58, S5-106) a T-03 v ``OTAZKY-D7-D8.md``:

* heatmapa PRŮMĚRU — dřív 6 pásem (pod mezí / 3.9–5.5 / 5.5–7.8 / 7.8–mez /
  mez–13.9 / nad 13.9); 5,5 a 7,8 nemají zdroj ⇒ jen pásma L4-01 (pod 3,9 /
  3,9–10,0 / 10,0–13,9 / nad 13,9), barvy pásem zůstávají, legenda + cit L4-01;
* heatmapa SD — dřív zelená → červená a legenda „SD<0.5 stabilni … SD>2.0
  vysoka" ⇒ jedna neutrální škála světlá → tmavá, legenda jen čísla;
* věta „cervene okno = nestabilni glykemie … vysoka SD odhaluje rizikove
  vzorce" ⇒ „tmavsi bunka = vetsi rozptyl hodnot v danem okne".

Heatmapa RIZIKA (D6-1 / D7-3) se tu netestuje. Každý test „dnes spadne →
po opravě projde". Bez DB.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc


def _grid() -> list[dict]:
    """168 buněk; průměry 3,5 / 6,0 / 7,0 / 9,0 / 12,0 / 15,0 a SD 0,3–2,5 —
    dřív tím vznikla všechna pásma 5,5 / 7,8 i „stabilni / vysoka"."""
    avgs = (3.5, 6.0, 7.0, 9.0, 12.0, 15.0)
    sds = (0.3, 0.7, 1.2, 1.7, 2.5)
    return [{"weekday": wd, "hour": h, "avg_cgm": avgs[(wd * 24 + h) % 6],
             "sd_cgm": sds[(wd * 24 + h) % 5], "hypo_count": 0, "tar_count": 0,
             "count": 30}
            for wd in range(7) for h in range(24)]


def _render(locale: str = "cs", target_high: float = 10.0) -> str:
    now = datetime.now(UTC)
    grid = _grid()
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=2.0, tar1_percent=23.0,
            below_target_percent=2.0, total_readings=4000, avg_glucose=8.0,
            sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced={
            "user_profile": {"target_low": 3.9, "target_high": target_high},
            "tir_std_pct": 75.0,
            "heatmap_data": {"grid": grid, "tir_high": target_high,
                             "cells_with_data": len(grid), "cells_total": len(grid)},
        },
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _legenda(html: str, el_id: str) -> str:
    i = html.index(f'<div id="{el_id}"')
    return html[i:html.index("</div>", i)]


def _skript(html: str) -> str:
    i = html.index("const hmRaw=")
    return html[i:html.index("hmBuild('avg');", i)]


def _popis_sd(html: str) -> str:
    i = html.index('<p id="hmDescSd"')
    return html[i:html.index("</p>", i)]


# ── S5-106 · heatmapa průměru ────────────────────────────────────────────────

def test_legenda_prumeru_jen_pasma_l4_01_s_citaci_2026_10_06():
    html = _render()
    leg = _legenda(html, "hmLegendAvg")
    for stare in ("5.5", "7.8", "5,5", "7,8", "#86efac", "#fbbf24"):
        assert stare not in leg, stare
    assert "&lt;3,9 hypo</span>" in leg
    assert "3,9&#8211;10,0</span>" in leg
    assert "10,0&#8211;13,9</span>" in leg
    assert "&gt;13,9</span>" in leg
    assert "bez dat</span>" in leg
    # cit L4-01 → očíslovaná značka
    assert re.search(r'mmol/L<sup class="cit"[^>]*>\[\d+\]</sup></span>', leg)
    # 4 pásma + „bez dat" = 5 čtverečků
    assert leg.count("width:12px;height:12px") == 5


def test_barvy_bunek_prumeru_jen_ctyri_pasma_2026_10_06():
    js = _skript(_render())
    i = js.index("function hmColorAvg")
    fn = js[i:js.index("function hmColorSd", i)]
    assert "5.5" not in fn and "7.8" not in fn
    assert "#86efac" not in fn and "#fbbf24" not in fn
    assert 'if(v<3.9)return"#dc2626";if(v<=10.0)return"#22c55e";' in fn
    assert 'if(v<=13.9)return"#f97316";return"#ef4444";' in fn


def test_pasma_prumeru_mezinarodni_i_pri_vlastnim_cili_2026_10_06():
    """Model: cíl pacienta 3,9–12,0 — dřív legenda „7.8–12.0 / 12.0–13.9";
    pásma L4-01 jsou mezinárodní (citace se týká jen jich)."""
    html = _render(target_high=12.0)
    leg = _legenda(html, "hmLegendAvg")
    assert "12.0" not in leg and "12,0" not in leg
    assert "3,9&#8211;10,0</span>" in leg


def test_funkce_barvy_prumeru_2026_10_06():
    f = rh.hm_prumer_barva_d75
    assert f(None) == "#e5e7eb"
    assert f(3.8) == "#dc2626"
    assert f(3.9) == f(6.0) == f(9.0) == f(10.0) == "#22c55e"
    assert f(10.1) == f(13.9) == "#f97316"
    assert f(14.0) == "#ef4444"


# ── S5-58 / S5-45 · heatmapa SD ──────────────────────────────────────────────

def test_legenda_sd_bez_hodnoceni_neutralni_skala_2026_10_06():
    html = _render()
    leg = _legenda(html, "hmLegendSd")
    assert "stabilni" not in leg and "vysoka" not in leg
    for barva in ("#22c55e", "#86efac", "#fbbf24", "#f97316", "#ef4444"):
        assert barva not in leg, barva
    for barva in rh.HM_SD_BARVY_D75:
        assert barva in leg, barva
    assert "SD &lt;0,5</span>" in leg and "SD &#8805;2,0</span>" in leg


def test_barvy_bunek_sd_neutralni_2026_10_06():
    js = _skript(_render())
    i = js.index("function hmColorSd")
    fn = js[i:js.index("function hmBuild", i)]
    for barva in ("#22c55e", "#86efac", "#fbbf24", "#f97316", "#ef4444"):
        assert barva not in fn, barva
    assert 'if(v<0.5)return"#ECEFF1";' in fn and 'return"#37474F";' in fn
    # tlačítko SD neutrálně (dřív oranžově #E65100)
    assert "#E65100" not in js


def test_veta_o_rizikovych_vzorcich_pryc_2026_10_06():
    html = _render()
    popis = _popis_sd(html)
    assert "rizikové vzorce" not in html
    assert "červené okno" not in html
    assert "Barevná variabilita" not in popis
    assert "tmavší buňka = větší rozptyl hodnot v daném okně" in popis
    for barva in ("#fff8e1", "#FF9800", "&#9888;"):
        assert barva not in popis, barva


# ── EN ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("th", [10.0, 12.0])
def test_anglicky_report_bez_cestiny_2026_10_06(th):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(locale="en", target_high=th)
    assert _czech_hits(html) == [], _czech_hits(html)
    popis = _popis_sd(html)
    assert "darker cell = larger spread of values in that window" in popis
    assert "risky patterns" not in html
    leg = _legenda(html, "hmLegendSd")
    assert "stable" not in leg and "high" not in leg
    assert "no data</span>" in _legenda(html, "hmLegendAvg")
