"""⭐ D1-2 (3. 10. 2026, N3-B20.8-1, N3-B20.7-1, B18-2) — banner a barvy „pod 3,0".

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D1-DENNI-BALIK.md`` oddíl
„### D1-2", rozhodnutí majitele 3. 10. 2026:

* banner „Hypoglykémie — primární nález" ZŮSTÁVÁ spouštěn každou událostí
  pod 3,0; v textu „Epizody < 3,0" → „Události pod 3,0 (≥ 15 min)";
* barvy PROCENT pod 3,9 / pod 3,0 (karty Noc / Den / Pozdní večer, KPI
  dlaždice TBR2) z jediné tabulky ``export_report.SEMAFOR_PRAHY_B207``:
  červeně ≥ 1 % pod 3,0, ≥ 4 % pod 3,9 (65+ ≥ 1 %), jinak bez varovné barvy,
  ⛔ žádná oranžová;
* POČTY událostí („Noční L2", insight „Závažné hypoglykémie") dál červeně od 1.

Model: noc pod 3,0 = 0,4 % času, 1 událost pod 3,0 ⇒ dnes 0,4 % červeně
a KPI oranžově, nově 0,4 % bez varovné barvy, banner a „Noční L2: 1" červeně.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc


def _blok(tbr1: float, tbr2: float) -> dict:
    return {"tir_percent": 90.0, "tbr1_percent": tbr1, "tbr2_percent": tbr2,
            "tar1_percent": 10.0 - tbr1, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": tbr1, "min_cgm": 2.9}


def _udalost() -> dict:
    return {"start": "2026-09-20T02:00:00+00:00", "start_local": "04:00",
            "start_date_local": "20.09", "end": "2026-09-20T02:20:00+00:00",
            "duration_min": 20, "nadir": 2.8, "level": 2, "hour": 4,
            "nocturnal": True, "pozdni_vecer": False, "pres_pulnoc": False,
            "konec_pozorovan": True, "ongoing_at_data_end": False,
            "prodlouzena": False}


def _render(*, noc=(2.0, 0.4), den=(1.0, 0.0), vecer=(1.0, 0.0),
            tbr1=1.5, tbr2=0.4, l2=1, age_group=None, locale="cs") -> str:
    now = datetime.now(UTC)
    up = {"target_low": 3.9, "target_high": 10.0}
    if age_group:
        up["age_group"] = age_group
    adv = {"user_profile": up, "tir_std_pct": 90.0,
           "night_stats": _blok(*noc), "day_stats": _blok(*den),
           "late_evening_stats": _blok(*vecer),
           "hypo_level2": l2, "hypo_count": l2,
           "hypo_events_l2": [_udalost() for _ in range(l2)]}
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=90.0, tbr1_percent=tbr1, tbr2_percent=tbr2,
            tar1_percent=10.0 - tbr1, below_target_percent=tbr1,
            total_readings=4000, avg_glucose=7.0, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _pod30(html: str, hodnota: str) -> list[str]:
    """Barvy všech „pod 3,0: <span style=color:X>hodnota%" na kartách."""
    return re.findall(r'pod 3,0: <span style="color:(#[0-9A-Fa-f]{3,6});font-weight:\d+">'
                      + re.escape(hodnota) + '%</span>', html)


def _kpi_tbr2(html: str) -> str:
    i = html.index('text-transform:uppercase">TBR2</div>')
    return html[i - 200:i + 400]


# ─── jeden zdroj prahů ───────────────────────────────────────────────────────

def test_prahy_z_semafor_prahy_b207_2026_10_03():
    f = rh.procento_pod_prahem_cervene_b207
    assert f("pod_3_0", 0.4) is False and f("pod_3_0", 1.0) is True
    assert f("pod_3_9", 3.9) is False and f("pod_3_9", 4.0) is True
    assert f("pod_3_9", 1.0, senior=True) is True
    assert f("pod_3_9", 0.9, senior=True) is False
    assert f("pod_3_0", None) is False  # DK11: neznámé ≠ nález
    # prahy se čtou z tabulky B20.7, ne natvrdo
    assert er.SEMAFOR_PRAHY_B207["pod_3_0"] == 1.0


# ─── model D1-2 ──────────────────────────────────────────────────────────────

def test_model_noc_0_4_procenta_bez_varovne_barvy_2026_10_03():
    html = _render()
    # karta Noc: 0,4 % pod 3,0 bez červené (dřív červeně od > 0)
    assert _pod30(html, "0,4") == ["#333"]
    # KPI dlaždice TBR2: bez oranžové (dřív #F57F17 od > 0)
    kpi = _kpi_tbr2(html)
    assert "#F57F17" not in kpi and "#C62828" not in kpi
    assert "V normě" in kpi


def test_model_banner_a_nocni_l2_dal_cervene_2026_10_03():
    html = _render()
    assert "Hypoglykemie — primární nález tohoto reportu" in html
    assert "Události pod 3,0 (&#8805;&#160;15 min): <b>1&times;</b>" in html
    assert "Epizody &lt;3,0:" not in html and "epizody &lt;3,0:" not in html
    assert "události pod 3,0 (&#8805;&#160;15 min): 1&times;" in html  # pruh pro lékaře
    assert 'Noční L2: <b style="color:#C62828">1</b>' in html
    assert "<strong>Závažné hypoglykemie:</strong> 1x pod 3,0 mmol/L" in html


def test_karty_cervene_od_prahu_2026_10_03():
    html = _render(noc=(4.5, 1.2), den=(4.0, 1.0), vecer=(3.0, 0.9),
                   tbr1=4.2, tbr2=1.1)
    assert _pod30(html, "1,2") == ["#C62828"]   # noc ≥ 1 %
    assert _pod30(html, "1,0") == ["#C62828"]   # den přesně 1 %
    assert _pod30(html, "0,9") == ["#333"]      # večer pod prahem
    assert 'pod 3,9: <span style="color:#C62828;font-weight:700">4,0%</span>' in html
    assert 'pod 3,9: <span style="color:#333;font-weight:400">3,0%</span>' in html
    kpi = _kpi_tbr2(html)
    assert "#C62828" in kpi and "Zvýšeno!" in kpi and "#F57F17" not in kpi


def test_senior_pod_3_9_cervene_od_1_procenta_2026_10_03():
    """65+: cíl pod 3,9 < 1 % (Q18, B19.5) — dřív karta červeně až od 4 %."""
    html = _render(noc=(1.5, 0.0), age_group="senior")
    assert 'pod 3,9: <span style="color:#C62828;font-weight:700">1,5%</span>' in html
    html_dosp = _render(noc=(1.5, 0.0))
    assert 'pod 3,9: <span style="color:#333;font-weight:400">1,5%</span>' in html_dosp


def test_banner_bez_udalosti_a_nizke_tbr_neni_2026_10_03():
    html = _render(noc=(1.0, 0.0), tbr1=1.0, tbr2=0.0, l2=0)
    assert "Hypoglykemie — primární nález tohoto reportu" not in html


def test_anglicky_banner_d1_2_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(locale="en")
    assert "Events below 3.0 (&#8805;&#160;15 min): <b>1&times;</b>" in html
    assert "| events below 3.0 (&#8805;&#160;15 min): 1&times;" in html
    assert "Události pod 3,0" not in html and "události pod 3,0" not in html
    assert _czech_hits(html) == []
