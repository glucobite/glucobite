"""⭐ D7-3 (6. 10. 2026) — hypo a léčba: barvy a slovní stupně bez zdroje pryč.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D6-A-D7-2026-10-05.md``
část B „### D7-3" (S5-34, S5-36, S5-86, S5-99, S5-117, S5-125, S5-134, zbytky
D6) a doplněk T-02 v ``PROMPT-D7-D8-REPORT-2026-10-06.md``:

* S5-34 — aktivní inzulin při začátku hypa: dřív > 2,0 U červeně tučně /
  > 1,0 oranžově / jinak zeleně ⇒ neutrálně;
* S5-36 — léčba hypa: dřív ✅ zeleně < 15 / < 45 min, ⚠ oranžově jinak ⇒
  jeden neutrální symbol a pozadí;
* S5-99 — kategorie souvislostí v tabulkách hyp a TAR (Stacking, Bez zapsane
  davky … červeně), rychlost poklesu, post-cvičení TAR ≥ 50 % červeně ⇒ neutrálně;
* S5-117 — „⚠️ Vynechan" a nárůst CGM červeně ⇒ neutrálně;
* S5-134 — noční okna: počet hypo epizod > 0 červeně / 0 zeleně, karty hyp
  u aktivit ⇒ neutrálně (minimum CGM pod 3,0 / 3,9 barvu drží);
* zbytek D6 — rebound v tabulce léčby „⚠ Ano" červeně / „✓ Ne" zeleně ⇒ „Ano / Ne";
* S5-86 / S5-125 — karty vzorců z heatmapy a TAR clustery bez „Vysoka /
  Stredni zavaznost" a bez „Spolehlivy / Pravdepodobny / Predbezny" ⇒ „N z 7
  dnu tydne"; „Davkovani v tomto casovem okne" ⇒ „Toto casove okno";
* T-02 — heatmapa rizika: žlutá = nad 10,0 ≥ 25 % (SEMAFOR_PRAHY_B207, L4-01)
  jen když buňka zná mezinárodní podíl; jinak žlutá není (dřív ≥ 10 % nad
  cílem pacienta).

Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
NEUTRALNI = "#455A64"
HODNOTICI = ("#C62828", "#E65100", "#F57F17", "#2E7D32")


def _blok(hypo_clusters: int = 0) -> dict:
    return {"tir_percent": 80.0, "tbr1_percent": 1.0, "tbr2_percent": 0.0,
            "tar1_percent": 19.0, "avg_cgm": 7.5, "reading_count": 500,
            "below_target_percent": 1.0, "min_cgm": 4.2,
            "hypo_clusters": hypo_clusters, "hypo_l2": 0, "max_hypo_duration_min": 20}


def _hypo(iob: float, delta: int, cause: str = "Stacking") -> dict:
    return {"start": "2026-09-10T03:00:00+00:00", "start_local": "05:00",
            "start_date_local": "10. 9.", "nadir": 3.2, "duration_min": 30,
            "fall_type": "rapid", "rate_of_fall": -0.15,
            "iob_pri_zacatku": iob, "iob_2h_before": 1.0,
            "has_rescue": True, "rescue_delta_min": delta, "rescue_amount": "3 kostky",
            "rescue_grams": 15.0, "root_cause": cause}


def _heatmapa(tar_na_200: int, tir_high: float = 10.0) -> dict:
    grid = [{"weekday": wd, "hour": h, "avg_cgm": 8.0, "sd_cgm": 1.0,
             "hypo_count": 0, "tar_count": tar_na_200, "count": 200}
            for wd in range(7) for h in range(24)]
    return {"grid": grid, "cgm_min": 8.0, "cgm_max": 8.0, "tir_high": tir_high,
            "cells_with_data": len(grid), "cells_total": len(grid)}


def _adv(*, heatmap=None, target_high: float = 10.0) -> dict:
    return {
        "user_profile": {"target_low": 3.9, "target_high": target_high},
        "tir_std_pct": 80.0,
        "night_stats": _blok(2), "day_stats": _blok(), "late_evening_stats": _blok(1),
        "hypo_count": 2, "hypo_level2": 0,
        "hypo_events": [_hypo(2.5, 60), _hypo(1.5, 30, "Velky bolus")],
        "tar_episodes": [{"start_date_local": "11. 9.", "start_local": "14:00",
                          "duration_min": 60, "peak": 12.0, "level": "TAR1",
                          "root_cause": "Bez zapsane davky"}],
        "missed_bolus": {"total_meals": 10, "missed_count": 1, "missed_pct": 10.0,
                         "events": [{"timestamp": "12. 9. 12:00", "meal_name": "Obed",
                                     "cgm_rise": 4.0}]},
        "rescue_section": {"count": 2, "time_of_day": {"noc": 1, "rano": 1},
                           "rebound_rate_pct": 50.0, "rebound_count": 1,
                           "rebound_evaluable": 2,
                           "events": [{"datetime_local": "10. 9. 05:05", "amount": 3,
                                       "unit_type": "kostky", "rebound": True},
                                      {"datetime_local": "11. 9. 05:05", "amount": 3,
                                       "unit_type": "kostky", "rebound": False}]},
        "activity_glucose": {"available": True, "count": 1, "hypo_during_count": 1,
                             "hypo_late_count": 1, "hypo_late_nocturnal_count": 1,
                             "during_evaluable_count": 1, "late_evaluable_count": 1,
                             "activities": [{"label": "Běh", "late_evaluable": True,
                                             "hypo_late": False, "delta": -1.0}]},
        "heatmap_data": heatmap if heatmap is not None else _heatmapa(0),
        "heatmap_patterns": [
            {"type": "hypo_cluster", "description": "Hypo cluster: Po, Ut v 3h (průměr 3.4 mmol/L)",
             "weekdays": ["Po", "Ut"], "hours": [3], "avg_cgm": 3.4, "severity": "high",
             "occurrence_count": 2, "total_possible": 7, "confidence": "low"},
            {"type": "stable_window", "description": "Nejstabilnější glykemie: 10-11h",
             "weekdays": ["Po"], "hours": [10], "avg_cgm": 6.0, "severity": "low",
             "occurrence_count": 6, "total_possible": 7, "confidence": "high"},
        ],
        "tar_clusters": [
            {"type": "tar_cluster", "description": "TAR cluster: Po, Ut, St v 19h (průměr 14.5 mmol/L)",
             "weekdays": ["Po", "Ut", "St"], "hours": [19], "avg_cgm": 14.5,
             "severity": "high", "occurrence_count": 5, "total_possible": 7,
             "confidence": "Spolehlivý", "tir_high": 10.0},
        ],
        "exercise_tar": {"available": True, "exercise_tar_count": 3, "exercise_day_count": 4,
                         "exercise_evaluable_days": 4, "exercise_tar_pct": 75.0,
                         "step_days_pct": 90.0, "tir_high": 10.0,
                         "tar_details": [{"date": "13. 9.", "window": "18-20",
                                          "triggers": ["HR", "relativni", "kroky"]}]},
    }


def _render(locale: str = "cs", **kw) -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.5,
            sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=_adv(**kw),
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _usek(html: str, zacatek: str, konec: str) -> str:
    i = html.index(zacatek)
    return html[i:html.index(konec, i)]


def _bez_hodnoticich(usek: str) -> None:
    for b in HODNOTICI:
        assert b not in usek, b


# ── S5-34 / S5-36 / S5-99 · tabulka hypo příhod ─────────────────────────────

def test_tabulka_hyp_aktivni_inzulin_lecba_kategorie_neutralne_2026_10_06():
    """Model: aktivní inzulin 2,5 U (dřív červeně tučně) a 1,5 U (oranžově),
    léčba +60 min (dřív ⚠ oranžově), Stacking (červeně), rychlý pokles (červeně)."""
    html = _render()
    tab = _usek(html, "<th>Aktivní inzulin při začátku hypa</th>", "</table>")
    radky = tab[tab.index("<tbody>"):]
    # nadir červeně zůstává (hypo) — z kontroly ho vyjmeme
    bez_nadiru = radky.replace('<td style="color:#C62828"><b>3,2</b></td>', "")  # BE-4: čárka v cs
    _bez_hodnoticich(bez_nadiru)
    assert f'<td style="color:{NEUTRALNI};font-weight:400">2,5 U' in radky
    assert f'<td style="color:{NEUTRALNI};font-weight:400">1,5 U' in radky
    assert "font-weight:700\">2.5 U" not in radky
    # léčba: jeden neutrální symbol a pozadí, minuty zůstávají
    assert "⚠" not in radky and "✅" not in radky
    assert radky.count('<td style="background:#ECEFF1;font-size:11px;white-space:nowrap">&#129657;') == 2
    assert "+60min" in radky and "#FFF3E0" not in radky and "#E8F5E9" not in radky
    # kategorie a pokles neutrálně, popisky zůstávají
    assert f'<td style="color:{NEUTRALNI};font-size:11px;font-weight:600">Vysoký aktivní inzulin + další dávka' in radky
    assert f'<td style="color:{NEUTRALNI}">Rychlý (-0,15/min)</td>' in radky


def test_tabulka_tar_kategorie_neutralne_2026_10_06():
    """Model: TAR epizoda „Bez zapsane davky" (dřív červeně)."""
    html = _render()
    tab = _usek(html, "<th>Peak (mmol/L)</th><th>Typ</th>", "</table>")
    assert f'<td style="color:{NEUTRALNI};font-size:11px;font-weight:600">Bez zapsané dávky' in tab
    assert '<td style="color:#C62828;font-size:11px;font-weight:600">Bez zapsané dávky' not in tab


def test_post_cviceni_tar_neutralne_2026_10_06():
    """Model: post-cvičení TAR 75 % (dřív ≥ 50 % červeně, karta oranžově)."""
    html = _render()
    # 🟡 D8-5 (6. 10. 2026, S5-39): koncová kotva „Mozna pricina" (věta smazána)
    # → „Rezim po aktivite"; kontrola barev karty beze změny.
    karta = _usek(html, "Post-cvičení hyperglykemie</div>", "Režim po aktivitě")
    assert "Možná příčina" not in html
    _bez_hodnoticich(karta)
    assert f'<b style="color:{NEUTRALNI}">3&times;</b>' in karta
    zac = html.rindex("<div", 0, html.index("Post-cvičení hyperglykemie</div>") - 60)
    assert "#FFF3E0" not in html[zac:html.index("Post-cvičení hyperglykemie</div>")]


# ── S5-117 · vynechané bolusy ────────────────────────────────────────────────

def test_vynechany_bolus_neutralne_bez_vystrahy_2026_10_06():
    html = _render()
    tab = _usek(html, "<th>Nárůst CGM</th><th>Status</th>", "</table>")
    assert f'<td style="color:{NEUTRALNI}">Vynechán</td>' in tab
    assert f'<td style="color:{NEUTRALNI}">+ 4,0 mmol/L</td>' in tab
    assert "&#9888;&#65039; Vynechán" not in tab
    assert "#C62828" not in tab


# ── S5-134 · noční okna a aktivity ───────────────────────────────────────────

def test_nocni_okna_pocet_hyp_neutralne_minimum_zustava_2026_10_06():
    """Model: noc 2 epizody, pozdní večer 1 (dřív červeně); minimum 4,2 zeleně zůstává."""
    html = _render()
    tab = _usek(html, "<th>Hypo epizody</th>", "</table>")
    assert f'<b style="color:{NEUTRALNI}">2&#215;</b>' in tab
    assert f'<b style="color:{NEUTRALNI}">1&#215;</b>' in tab
    assert '<b style="color:#C62828">2&#215;</b>' not in tab
    # minimum CGM (L4-01) barvu drží — beze změny
    assert '<b style="color:#2E7D32">4,2</b>' in tab


def test_karty_hyp_u_aktivit_neutralne_2026_10_06():
    """Model: 1 hypo během zátěže, 1 pozdní, 1 v noci (dřív červeně); „ne" dřív zeleně."""
    html = _render()
    karty = _usek(html, "Aktivit v období", "Datum / čas</th>")
    for nadpis in ("Hypo během zátěže", "Pozdní hypo", "Z toho v noci"):
        k = karty[karty.index(nadpis) - 200:karty.index(nadpis) + 300]
        assert "#C62828" not in k and "#2E7D32" not in k, nadpis
        assert f"color:{NEUTRALNI};margin:2px 0\">1&#215;" in k, nadpis
    assert f'<span style="color:{NEUTRALNI}">ne</span>' in html
    assert '<span style="color:#2E7D32">ne</span>' not in html


# ── zbytek D6 · rebound v tabulce léčby ─────────────────────────────────────

def test_rebound_v_tabulce_lecby_ano_ne_neutralne_2026_10_06():
    html = _render()
    tab = _usek(html, "<th>Rebound &gt;10 do 2h</th>", "</table>")
    assert "<td>Ano</td></tr>" in tab and "<td>Ne</td></tr>" in tab
    assert "&#9888; Ano" not in tab and "&#10003; Ne" not in tab
    _bez_hodnoticich(tab)


# ── S5-86 / S5-125 · vzorce z heatmapy a TAR clustery ───────────────────────

def test_karty_vzorcu_bez_zavaznosti_a_spolehlivosti_2026_10_06():
    """Model: hypo cluster high (dřív červeně „Vysoka zavaznost", „Predbezny
    vzorec"), stabilní okno (zeleně, „Spolehlivy vzorec")."""
    html = _render()
    sek = _usek(html, "Automaticky detekované vzorce", "Hyperglykemické vzorce (TAR clustering)")
    assert "zavaznost" not in sek
    for slovo in ("Spolehlivý", "Pravděpodobný", "Předběžný", "Nedostatečný",
                  "není dostatečný vzorek"):
        assert slovo not in sek, slovo
    assert "2 z 7 dnů týdne" in sek and "6 z 7 dnů týdne" in sek
    _bez_hodnoticich(sek)
    for b in ("#FFEBEE", "#E8F5E9", "&#128308;", "&#128994;"):
        assert b not in sek, b
    assert "Spolehlivost: Spolehlivý" not in html
    assert ("dní. Počet dnů týdne = v kolika dnech týdne (ze 7) se vzorec ve stejné "
            "hodině objevil; bez hodnocení spolehlivosti.") in html


def test_tar_cluster_popis_misto_stupne_2026_10_06():
    html = _render()
    sek = _usek(html, "Hyperglykemické vzorce (TAR clustering)", "Dny: Po, Ut, St")
    assert "průměr nad 13,9 mmol/L" in sek and "5 z 7 dnů týdne" in sek
    assert "Vysoká (TAR2" not in sek and "Spolehlivý vzorec" not in sek
    _bez_hodnoticich(sek)
    assert "#B71C1C" not in sek


def test_insight_hypo_vzorce_bez_davkovani_2026_10_06():
    html = _render()
    assert "Dávkování v tomto časovém okně probrat s lékařem." not in html
    assert "Hypo cluster: Po, Ut v 3h (průměr 3,4 mmol/L). Toto časové okno probrat s lékařem." in html


# ── T-02 · heatmapa rizika, žlutá TAR podle B20.7 ────────────────────────────

def _barvy_bunek(html: str) -> set[str]:
    i = html.index("Heatmapa glykemického rizika")
    tab = html[i:html.index("</table>", i)]
    return set(re.findall(r'background:(#[0-9A-Fa-f]{6});border-radius:3px;cursor:default', tab))


def _heatmapa_pata(html: str) -> str:
    i = html.index("Heatmapa glykemického rizika")
    j = html.index("</table>", i)
    return html[j:j + 3000]


def test_heatmapa_tar_20_procent_uz_neni_zluta_2026_10_06():
    """Model: nad 10,0 20 % (dřív žlutě od 10 %, teď pod cílem 25 % ⇒ zelená)."""
    html = _render(heatmap=_heatmapa(40))
    assert _barvy_bunek(html) == {"#66BB6A"}


def test_heatmapa_tar_30_procent_zluta_s_legendou_z_tabulky_2026_10_06():
    html = _render(heatmap=_heatmapa(60))
    assert _barvy_bunek(html) == {"#FFD54F"}
    pata = _heatmapa_pata(html)
    assert "TAR nad 10,0 &#8805;&#160;25 %</span>" in pata
    assert "(&#8805;10%)" not in pata
    assert re.search(r"Práh žluté = cíl času nad 10,0 z tabulky semaforu \(25 %\)<sup", pata)


def test_heatmapa_tabulka_b207_ridi_zlutou_2026_10_06(monkeypatch):
    """Změna tabulky se propíše do barvy i legendy (žádná kopie čísla 25)."""
    monkeypatch.setitem(er.SEMAFOR_PRAHY_B207, "nad_10_0", 35.0)
    html = _render(heatmap=_heatmapa(60))
    assert _barvy_bunek(html) == {"#66BB6A"}
    assert "TAR nad 10,0 &#8805;&#160;35 %</span>" in _heatmapa_pata(html)


def test_heatmapa_vlastni_mez_pacienta_bez_zlute_2026_10_06():
    """Model: mez heatmapy 12,0 (cíl pacienta), 60 % nad ní ⇒ dřív žlutá, teď
    žlutá není (buňka nezná podíl nad mezinárodní 10,0)."""
    html = _render(heatmap=_heatmapa(120, tir_high=12.0), target_high=12.0)
    assert "#FFD54F" not in _barvy_bunek(html)
    pata = _heatmapa_pata(html)
    assert "background:#FFD54F" not in pata
    assert "Žlutá (čas nad mezinárodním prahem) se nekreslí" in pata
    assert "Priorita barev" not in pata


def test_funkce_zluta_d73_2026_10_06():
    assert rh.heatmapa_rizika_zluta_d73(25.0, 10.0) is True
    assert rh.heatmapa_rizika_zluta_d73(24.9, 10.0) is False
    assert rh.heatmapa_rizika_zluta_d73(90.0, 12.0) is False
    assert rh.heatmapa_rizika_zluta_d73(None, 10.0) is False


# ── EN ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("hm,th", [(_heatmapa(60), 10.0), (_heatmapa(120, tir_high=12.0), 12.0)])
def test_anglicky_report_bez_cestiny_2026_10_06(hm, th):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(locale="en", heatmap=hm, target_high=th)
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "Vynechán" not in html and ">Missed</td>" in html
    assert "2 of 7 weekdays" in html
    assert "Discuss this time window with the clinician." in html
    assert "reliability not assessed." in html
    if th == 10.0:
        # 🟡 D8-9 (6. 10. 2026, T-30): EN desetinná tečka (dřív „10,0").
        assert "TAR above 10.0 &#8805;&#160;25 %" in html
        assert "TAR above 10,0" not in html
        assert "Yellow threshold = target for time above" in html
    else:
        assert "Yellow (time above the international threshold) is not drawn" in html
