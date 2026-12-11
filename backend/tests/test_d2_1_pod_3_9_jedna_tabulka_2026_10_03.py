"""⭐ D2-1 (3. 10. 2026, K-D1-1) — čas pod 3,9: všude JEDNA tabulka.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D1-A-D2-2026-10-03.md``
oddíl „### D2-1": cíl pod 3,9 = ``export_report.SEMAFOR_PRAHY_B207``
(``pod_3_9`` 4 %, od 65 let ``pod_3_9_65`` 1 %; 65+ podle
``age_group == "senior"``, pediatrie beze změny). Všechna místa reportu
(KPI TBR1, souhrn, banner, pruh, insight, poznámka, pravidlo „TBR má
prioritu") porovnávají ``tbr1 >= cíl``. ⛔ Oranžová.

Modely:
* 65+, 2,5 %: dnes oranžově „OK", „Cil &lt;4%", „✓ Splňuje cíl", bez banneru
  a insightu → nově červeně „ZVYSENO", „Cil &lt;1 % (od 65 let)", „✗ Nad
  cílem", banner i insight;
* dospělý 2,5 %: dnes oranžově → nově zeleně „OK", bez banneru;
* dospělý přesně 4,0 %: dnes bez banneru (``> 4.0``) → nově banner;
* dospělý 5 %: dnes bez pravidla (``> 6``) → nově pravidlo „TBR má prioritu".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

from datetime import datetime, timezone

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc

_BANNER = "Hypoglykemie — primární nález tohoto reportu"
_INSIGHT = "<strong>Nízká glykemie:</strong>"
_PRAVIDLO = "TBR má prioritu nad TIR"


def _blok(tbr1: float) -> dict:
    return {"tir_percent": 90.0, "tbr1_percent": tbr1, "tbr2_percent": 0.0,
            "tar1_percent": 10.0 - tbr1, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": tbr1, "min_cgm": 3.5}


def _render(tbr1: float, *, age_group=None, locale="cs") -> str:
    now = datetime.now(UTC)
    up = {"target_low": 3.9, "target_high": 10.0}
    if age_group:
        up["age_group"] = age_group
    adv = {"user_profile": up, "tir_std_pct": 90.0,
           "night_stats": _blok(0.5), "day_stats": _blok(0.5),
           "late_evening_stats": _blok(0.5),
           "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": []}
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=90.0, tbr1_percent=tbr1, tbr2_percent=0.0,
            tar1_percent=10.0 - tbr1, below_target_percent=tbr1,
            total_readings=4000, avg_glucose=7.0, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _exec_tbr(html: str) -> str:
    """Dlaždice TBR v Executive Summary (``_tbr1_exec_status``)."""
    i = html.index('letter-spacing:.5px">TBR</div>')
    return html[i:i + 500]


def _kpi_tbr1(html: str) -> str:
    i = html.index('text-transform:uppercase">TBR1</div>')
    return html[i - 200:i + 420]


# ─── jeden zdroj ─────────────────────────────────────────────────────────────

def test_cil_z_tabulky_b207_2026_10_03(monkeypatch):
    assert rh.cil_pod_3_9_d21() == er.SEMAFOR_PRAHY_B207["pod_3_9"] == 4.0
    assert rh.cil_pod_3_9_d21(senior=True) == er.SEMAFOR_PRAHY_B207["pod_3_9_65"] == 1.0
    assert rh.cil_pod_3_9_text_d21() == "cíl &lt;4 %"
    assert rh.cil_pod_3_9_text_d21(senior=True, velke=True) == "Cíl &lt;1 % (od 65 let)"
    assert rh.cil_pod_3_9_text_d21(senior=True, v_zavorce=True) == "cíl &lt;1 %, od 65 let"
    # změna tabulky se propíše (žádná vlastní kopie čísla)
    monkeypatch.setitem(er.SEMAFOR_PRAHY_B207, "pod_3_9_65", 2.0)
    assert rh.cil_pod_3_9_d21(senior=True) == 2.0
    assert rh.cil_pod_3_9_text_d21(senior=True) == "cíl &lt;2 % (od 65 let)"


# ─── modely D2-1 ─────────────────────────────────────────────────────────────

def test_model_senior_2_5_procenta_2026_10_03():
    html = _render(2.5, age_group="senior")
    kpi = _kpi_tbr1(html)
    assert "#C62828" in kpi and "ZVÝŠENO" in kpi
    assert "#F57F17" not in kpi
    assert "Cíl &lt;1 % (od 65 let)" in kpi
    ex = _exec_tbr(html)
    assert "&#10007; Nad cílem" in ex and "Splňuje cíl" not in ex
    assert "#C62828" in ex and "Cíl &lt;1 % (od 65 let)" in ex
    assert _BANNER in html
    assert "času &lt;3,9 mmol/L (cíl &lt;1 %, od 65 let)" in html
    assert "TBR 2,5% (cíl &lt;1 %, od 65 let) | události pod 3,0" in html
    assert _INSIGHT in html
    assert _PRAVIDLO in html
    assert "Nízká glykem. 2,5% — nad cílem (cíl &lt;1 %, od 65 let)" in html  # 1432: desetinná čárka
    assert "(cíl &lt;4%)" not in html and "Cíl &lt;4%" not in html


def test_model_dospely_2_5_procenta_zelene_2026_10_03():
    html = _render(2.5)
    kpi = _kpi_tbr1(html)
    assert "#2E7D32" in kpi and ">OK<" in kpi
    assert "#F57F17" not in kpi and "#C62828" not in kpi
    assert "Cíl &lt;4 %" in kpi
    assert _BANNER not in html and _INSIGHT not in html and _PRAVIDLO not in html
    ex = _exec_tbr(html)
    assert "&#10003; Splňuje cíl" in ex and "Cíl &lt;4 %" in ex and "#2E7D32" in ex


def test_model_dospely_presne_4_procenta_banner_2026_10_03():
    html = _render(4.0)
    assert _BANNER in html
    assert "času &lt;3,9 mmol/L (cíl &lt;4 %)" in html
    kpi = _kpi_tbr1(html)
    assert "#C62828" in kpi and "ZVÝŠENO" in kpi
    assert _INSIGHT in html
    html_pod = _render(3.9)
    assert _BANNER not in html_pod and _INSIGHT not in html_pod


def test_model_dospely_5_procent_pravidlo_tbr_priorita_2026_10_03():
    html = _render(5.0)
    assert "Čas pod 3,9 mmol/L je 5,0% (cíl &lt;4 %). TBR má prioritu nad TIR" in html
    assert _PRAVIDLO not in _render(3.9)


def test_pediatrie_beze_zmeny_2026_10_03():
    html = _render(2.5, age_group="pediatrie")
    assert _BANNER not in html
    # 🟡 D6-9: dřív "ADA 2025 pediatrie (...)" — ruční ADA 2025 → cit(L4-01).
    assert "Pediatrie (&lt;18 let): TIR ≥70%, TBR &lt;4%<sup" in html
    assert _BANNER in _render(4.0, age_group="pediatrie")


def test_tbr_goal_v_datech_z_tabulky_2026_10_03():
    """Text ``user_profile.tbr_goal`` (export_report) — hodnoty beze změny,
    zdroj tabulka (kontrola zdrojového textu: žádné natvrdo „<1%"/„<4%")."""
    import inspect
    src = inspect.getsource(er)
    assert '"<1%", "senior"' not in src and '"<4%", "dospělí"' not in src
    assert f'<{er.SEMAFOR_PRAHY_B207["pod_3_9_65"]:g}%' == "<1%"


def test_anglicky_report_bez_cestiny_d2_1_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    for tbr1, ag in ((2.5, "senior"), (5.0, None), (2.5, None)):
        html = _render(tbr1, age_group=ag, locale="en")
        assert _czech_hits(html) == [], (tbr1, ag)
    html = _render(2.5, age_group="senior", locale="en")
    assert "Target &lt;1 % (age 65+)" in html
    assert "of time &lt;3.9 mmol/L (target &lt;1 %, age 65+)" in html
    assert "TBR takes priority over TIR" in html
    assert "od 65 let" not in html and "cíl &lt;" not in html
