"""⭐ D6-1 (5. 10. 2026, S5-02 / S5-03 / S5-88) — banner hypa a heatmapa rizika.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-1":

a) Banner „Hypoglykemie — primarni nalez": věta o TIR psala „TIR X % je nad
   cilem" VŽDY (i při TIR pod cílem). Nově hodnotí jen mezinárodní TIR
   (``_tir_eval``, 3,9–10,0): ≥ 70 ⇒ „splnuje cil", < 70 ⇒ „cil ≥ 70 %",
   neznámý ⇒ jen věta o přednosti času pod cílem. Ruční „(ADA/ATTD)" →
   ``cit("L4-01")``; totéž u pravidla „TBR ma prioritu nad TIR".
b) Heatmapa rizika v souhrnu pro lékaře: natvrdo „> 5 %" červeně a „2–5 %"
   oranžově + „Konzistentni se semafory". Nově červená = pod 3,9 v buňce
   ≥ cíl z ``SEMAFOR_PRAHY_B207`` (4 %, od 65 let 1 %), oranžová pryč.

Modely:
* TIR 62 % + TBR 5 % ⇒ banner bez „je nad cilem" i bez „splnuje";
* TIR 80 % + TBR 5 % ⇒ „splnuje cil";
* 70 let, buňka 1,5 % ⇒ červená; dospělý 3 % ⇒ ani červená, ani oranžová;
  dospělý 4,5 % ⇒ červená; „Konzistentni se semafory" v reportu není.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc

_BANNER = "Hypoglykemie — primární nález tohoto reportu"
_PRAVIDLO_KOTVA = "TBR má prioritu nad TIR"
_CERVENA = "#EF5350"
_ORANZOVA = "#FFA726"


def _blok(tbr1: float) -> dict:
    return {"tir_percent": 80.0, "tbr1_percent": tbr1, "tbr2_percent": 0.0,
            "tar1_percent": 20.0 - tbr1, "avg_cgm": 7.0, "reading_count": 500,
            "below_target_percent": tbr1, "min_cgm": 3.5}


def _heatmapa(hypo_na_200: int) -> dict:
    """Celá mřížka 7×24, každá hodina 200 měření, ``hypo_na_200`` pod 3,9
    ⇒ každý blok heatmapy má podíl pod 3,9 = hypo_na_200 / 2 %."""
    grid = [{"weekday": wd, "hour": h, "avg_cgm": 7.0, "sd_cgm": 1.0,
             "hypo_count": hypo_na_200, "tar_count": 0, "count": 200}
            for wd in range(7) for h in range(24)]
    return {"grid": grid, "cgm_min": 7.0, "cgm_max": 7.0, "tir_high": 10.0,
            "cells_with_data": len(grid), "cells_total": len(grid)}


def _render(*, tir: float = 80.0, tbr1: float = 5.0, tir_std=None,
            target_high: float = 10.0, age_group=None, heatmap=None,
            locale: str = "cs") -> str:
    now = datetime.now(UTC)
    up = {"target_low": 3.9, "target_high": target_high}
    if age_group:
        up["age_group"] = age_group
    adv = {"user_profile": up,
           "night_stats": _blok(0.5), "day_stats": _blok(0.5),
           "late_evening_stats": _blok(0.5),
           "hypo_level2": 0, "hypo_count": 0, "hypo_events_l2": []}
    if tir_std is not None:
        adv["tir_std_pct"] = tir_std
    if heatmap is not None:
        adv["heatmap_data"] = heatmap
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tbr2_percent=0.0,
            tar1_percent=100.0 - tir - tbr1, below_target_percent=tbr1,
            total_readings=4000, avg_glucose=7.0, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _banner(html: str) -> str:
    i = html.index(_BANNER)
    return html[i:html.index("</div></div>", i) + 12]


def _heatmapa_html(html: str, nadpis: str = "Heatmapa glykemického rizika") -> str:
    i = html.index(nadpis)
    return html[i:html.index("</div>", html.index("</table>", i) + 8) + 6000]


def _barvy_bunek(hm_html: str) -> set[str]:
    tabulka = hm_html[:hm_html.index("</table>")]
    return set(re.findall(r'background:(#[0-9A-Fa-f]{6});border-radius:3px;cursor:default', tabulka))


# ─── a) banner ───────────────────────────────────────────────────────────────

def test_banner_tir_pod_cilem_nepise_nad_cilem_2026_10_05():
    html = _render(tir=62.0, tbr1=5.0, tir_std=62.0)
    b = _banner(html)
    assert "je nad cílem" not in b
    assert "splnuje" not in b
    assert "TIR 62,0% (3,9&#8211;10,0), cíl &#8805;&#160;70 %. Čas pod cílem má přednost před TIR" in b


def test_banner_tir_nad_cilem_splnuje_2026_10_05():
    html = _render(tir=80.0, tbr1=5.0, tir_std=80.0)
    b = _banner(html)
    assert "splňuje cíl" in b
    assert "TIR 80,0% (3,9&#8211;10,0) splňuje cíl &#8805;&#160;70 %" in b
    assert "je nad cílem" not in b


def test_banner_bez_rucni_zkratky_s_citaci_l4_01_2026_10_05():
    for tir in (62.0, 80.0):
        b = _banner(_render(tir=tir, tbr1=5.0, tir_std=tir))
        assert "(ADA/ATTD)" not in b
        assert re.search(r"přednost před TIR<sup[^>]*>\[?\d+", b), tir
    assert "⟦CIT:" not in _render(tir=62.0, tbr1=5.0, tir_std=62.0)


def test_banner_hodnoti_mezinarodni_tir_ne_tir_pacienta_2026_10_05():
    """Vlastní cíl 3,9–13,0: TIR pacienta 90 %, mezinárodní 60 % ⇒ „cil ≥ 70 %",
    ne „splnuje"; bez mezinárodního TIR ⇒ jen věta o přednosti."""
    b = _banner(_render(tir=90.0, tbr1=5.0, tir_std=60.0, target_high=13.0))
    assert "TIR 60,0% (3,9&#8211;10,0), cíl" in b and "splnuje" not in b
    b = _banner(_render(tir=90.0, tbr1=5.0, target_high=13.0))
    assert "&#8505; Čas pod cílem má přednost před TIR<sup" in b
    assert "TIR 90" not in b and "splnuje" not in b


def test_pravidlo_tbr_priorita_s_citaci_l4_01_2026_10_05():
    html = _render(tir=80.0, tbr1=5.0, tir_std=80.0)
    i = html.index(_PRAVIDLO_KOTVA) + len(_PRAVIDLO_KOTVA)
    assert re.match(r"<sup[^>]*>\[?\d+", html[i:])
    assert "vzorec nízkých hodnot probrat s lékařem." in html[i:i + 400]


# ─── b) heatmapa rizika ──────────────────────────────────────────────────────

def test_heatmapa_senior_1_5_procenta_cervena_2026_10_05():
    hm = _heatmapa_html(_render(tbr1=1.5, tir_std=80.0, age_group="senior",
                                heatmap=_heatmapa(3)))
    assert _barvy_bunek(hm) == {_CERVENA}


def test_heatmapa_dospely_3_procenta_ani_cervena_ani_oranzova_2026_10_05():
    hm = _heatmapa_html(_render(tbr1=3.0, tir_std=80.0, heatmap=_heatmapa(6)))
    barvy = _barvy_bunek(hm)
    assert _CERVENA not in barvy and _ORANZOVA not in barvy
    assert _ORANZOVA not in hm  # ani v legendě


def test_heatmapa_dospely_4_5_procenta_cervena_2026_10_05():
    hm = _heatmapa_html(_render(tbr1=4.5, tir_std=80.0, heatmap=_heatmapa(9)))
    assert _barvy_bunek(hm) == {_CERVENA}


def test_heatmapa_legenda_a_poznamka_z_tabulky_2026_10_05(monkeypatch):
    html = _render(tbr1=3.0, tir_std=80.0, heatmap=_heatmapa(6))
    assert "Konzistentní se semafory" not in html
    hm = _heatmapa_html(html)
    assert "Pod 3,9 &#8805;&#160;4 %</span>" in hm
    assert "TBR &gt;5%" not in hm and "TBR 2&#8211;5%" not in hm
    assert ("Práh červené = cíl času pod 3,9 z tabulky semaforu (4 %, od 65 let 1 %).") in hm
    hm65 = _heatmapa_html(_render(tbr1=3.0, tir_std=80.0, age_group="senior",
                                  heatmap=_heatmapa(6)))
    assert "Pod 3,9 &#8805;&#160;1 % (od 65 let)</span>" in hm65
    # změna tabulky se propíše do barvy, legendy i poznámky (žádná kopie čísla)
    monkeypatch.setitem(er.SEMAFOR_PRAHY_B207, "pod_3_9", 5.0)
    hm5 = _heatmapa_html(_render(tbr1=4.5, tir_std=80.0, heatmap=_heatmapa(9)))
    assert _CERVENA not in _barvy_bunek(hm5)
    assert "Pod 3,9 &#8805;&#160;5 %</span>" in hm5
    assert "semaforu (5 %, od 65 let 1 %)." in hm5


# ─── EN ──────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tir,tir_std,th,ag", [
    (62.0, 62.0, 10.0, None), (80.0, 80.0, 10.0, "senior"), (90.0, None, 13.0, None)])
def test_anglicky_report_bez_cestiny_d6_1_2026_10_05(tir, tir_std, th, ag):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(tir=tir, tbr1=5.0, tir_std=tir_std, target_high=th,
                   age_group=ag, heatmap=_heatmapa(6), locale="en")
    assert _czech_hits(html) == []
    assert "takes precedence over TIR" in html
    assert "TBR takes priority over TIR" in html
    assert "Red threshold = time-below-3.9 target" in html
    assert "(ADA/ATTD)" not in html and "Consistent with the traffic lights" not in html
