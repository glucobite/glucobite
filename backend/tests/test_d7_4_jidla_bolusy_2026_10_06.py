"""⭐ D7-4 (6. 10. 2026) — jídla a bolusy: barvy a slovní stupně bez zdroje pryč.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D6-A-D7-2026-10-05.md``
část B „### D7-4" (S5-51, S5-53, S5-54, S5-59, S5-60, S5-61, S5-62, S5-64,
K-D6-5) a doplněk T-07 v ``PROMPT-D7-D8-REPORT-2026-10-06.md``:

* S5-51 / S5-61 — AUC v agregátech i ve fingerprintu: dřív > 500 červeně /
  > 200 oranžově / jinak zeleně, legenda „vysoka / dobra odezva" ⇒ bez barvy,
  pásma jen popis; trend „↓ zlepseni / ↑ zhorseni" (zeleně / červeně) ⇒
  „↓ AUC klesa / ↑ AUC roste" bez barvy; pryč „Klesajici AUC = lepsi kompenzace";
* S5-62 — úspěšnost jídla (≥ 80 / ≥ 60) a TAR rate (> 50 / ≥ 20), celková
  úspěšnost ⇒ bez barvy; box „Nejvetsi podil na case nad rozmezim" neutrálně;
* S5-53 — mapa jídel: „Dobra kompenzace / Stredni / Spatna", „Mapa rizika",
  „vlevo dole = bezpecna, vpravo nahore = rizikova" ⇒ pásma AUC, bez hodnocení;
* S5-54 — úspěšnost vyhodnocených jídel (asistent) ≥ 70 / ≥ 50 ⇒ neutrálně;
* S5-59 — podíl korekčních bolusů (> 30 / > 15) a úspěšnost korekcí (≥ 70) ⇒ neutrálně;
* S5-60 — vynechané bolusy (≤ 10 / ≤ 25 / > 25) ⇒ neutrálně;
* S5-64 — BVI: ≥ 50 % oranžově „Velky rozptyl…" / zeleně „Mensi rozptyl" ⇒
  „Rozptyl davek u stejneho nazvu jidla: X %" bez barvy;
* K-D6-5 — PPG „Jidel v cili za 2h (<10,0)" s barvou > 70 / ≥ 50 ⇒
  „Jidel pod 10,0 za 2 h" bez barvy;
* T-07 — fingerprint: načasování bolusu (< −5 min zeleně, > +15 min červeně) ⇒ neutrálně.

Každý test „dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
NEUTRALNI = "#455A64"
HODNOTICI = ("#C62828", "#E65100", "#F57F17", "#2E7D32", "#B71C1C", "#BF360C",
             "#FFF3E0", "#E8F5E9", "#FFEBEE")


def _fp(name: str, auc: float, bt: int, bolus: float, peak: float) -> dict:
    kval = "good" if auc < 200 else "moderate" if auc <= 500 else "poor"
    return {"meal_name": name, "auc_value": auc, "peak_value": peak,
            "peak_time_min": 60, "bolus_timing_min": bt, "bolus_u": bolus,
            "effective_icr": 1.0, "insulin_per_portion": 1.0, "icr_quality": kval,
            "timestamp": "10. 9. 12:00", "doses_text": f"{bolus} U"}


def _adv(**zmeny) -> dict:
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0},
        "tir_std_pct": 80.0,
        # S5-59: korekce 44 % (dřív červeně), úspěšnost korekcí 50 % (oranžově)
        "basal_bolus": {"basal_ratio": 45.0, "bolus_ratio": 55.0, "meal_bolus_count": 10,
                        "correction_bolus_count": 8, "correction_ratio": 44.4,
                        "correction_success_rate": 50.0},
        # S5-60: 30 % vynechaných (dřív červeně)
        "missed_bolus": {"total_meals": 10, "missed_count": 3, "missed_pct": 30.0, "events": []},
        # S5-61 / S5-62: AUC 650 a zlepšení (dřív zeleně „zlepseni"), AUC 150 a
        # zhoršení (červeně), úspěšnost 40 % (červeně), TAR rate 60 % (červeně)
        "meal_aggregates": [
            {"meal_name": "Pizza", "occurrence_count": 5, "avg_auc": 650.0, "median_auc": 600.0,
             "avg_peak": 13.0, "trend": "improving", "success_rate_pct": 40.0,
             "success_count": 2, "success_total": 5, "tar_rate_pct": 60.0, "tar_count": 3,
             "tar_total": 5, "tar_contribution_pct": 75.0},
            {"meal_name": "Kase", "occurrence_count": 4, "avg_auc": 150.0, "median_auc": 140.0,
             "avg_peak": 8.0, "trend": "worsening", "success_rate_pct": 100.0,
             "success_count": 4, "success_total": 4, "tar_rate_pct": 25.0, "tar_count": 1,
             "tar_total": 4, "tar_contribution_pct": 25.0},
        ],
        # fingerprint: AUC 650 (dřív červeně), bolus +20 min (červeně), −10 min (zeleně);
        # BVI Pizza 2 / 4 / 8 U (CV 65 % ⇒ dřív oranžově „Velky rozptyl")
        "meal_auc_ranking": [
            _fp("Pizza", 650.0, 20, 2.0, 13.0),
            _fp("Pizza", 300.0, 0, 4.0, 9.5),
            _fp("Pizza", 150.0, -10, 8.0, 8.0),
            _fp("Kase", 120.0, -10, 3.0, 7.5),
        ],
        # K-D6-5: 40 % jídel pod 10,0 (dřív červeně „v cili")
        "ppg_stats": {"avg_peak_cgm": 11.0, "pct_meals_in_range_2h": 40.0,
                      "avg_time_to_peak_min": 70.0, "meal_count_analyzed": 5,
                      "pct_meals_above_10": 60.0},
        # S5-54: úspěšnost 40 % (dřív červeně, karta `red`)
        "bolus_assistant": {"total_suggestions": 5, "confirmed": 4, "meals_evaluated": 10,
                            "meals_successful": 4, "meal_success_rate_pct": 40.0},
    }
    adv.update(zmeny)
    return adv


def _render(locale: str = "cs", **zmeny) -> str:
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
        advanced=_adv(**zmeny),
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _usek(html: str, zacatek: str, konec: str) -> str:
    i = html.index(zacatek)
    return html[i:html.index(konec, i)]


def _bez_hodnoticich(usek: str) -> None:
    for b in HODNOTICI:
        assert b not in usek, b


# ── S5-51 / S5-61 / S5-62 · agregáty jídel (90 dní) ─────────────────────────

def test_agregaty_auc_trend_uspesnost_tar_rate_bez_barvy_2026_10_06():
    html = _render()
    tab = _usek(html, "<th>Jídlo</th><th style=\"text-align:center\">Počet</th>", "</table>")
    radky = tab[tab.index("<tbody>"):]
    _bez_hodnoticich(radky)
    assert f'<span style="color:{NEUTRALNI}">&#8595; AUC klesá</span>' in radky
    assert f'<span style="color:{NEUTRALNI}">&#8593; AUC roste</span>' in radky
    for stare in ("zlepšení", "zhoršení", "lepší kompenzace", "horší kompenzace"):
        assert stare not in radky, stare
    assert f'color:{NEUTRALNI};font-weight:600">650 / 600' in radky
    assert f'<span style="color:{NEUTRALNI};font-weight:700">2/5 (40%)</span>' in radky
    assert f'color:{NEUTRALNI};font-weight:700" title=' in radky
    # záhlaví: tooltip TAR rate bez barev
    hlav = tab[:tab.index("<tbody>")]
    assert "zelená" not in hlav and "oranžová" not in hlav and "červená" not in hlav


def test_agregaty_popis_a_legenda_bez_hodnoceni_2026_10_06():
    html = _render()
    sek = _usek(html, "Jídla — historický přehled (90 dní)", "Jídelní fingerprint")
    assert "Klesající AUC = lepší kompenzace" not in sek
    assert "Trend = směr změny AUC v čase, bez hodnocení." in sek
    assert "vysoká odezva" not in sek and "= dobrá" not in sek
    assert ("AUC avg/medián: pásma &lt;200 / 200&#8211;500 / &gt;500 = jen popis velikosti "
            "odezvy, bez hodnocení.") in sek
    assert "&#8805;&#160;70&#160;% času se senzorem." in sek
    # celková úspěšnost a box největšího podílu na TAR neutrálně
    celk = _usek(sek, "Celková úspěšnost kompenzace jídel", "</div>")
    assert f'<b style="color:{NEUTRALNI}">' in celk
    box = sek[sek.rindex("<div", 0, sek.index("Největší podíl na čase nad rozmezím")):]
    box = box[:box.index("</div>")]
    _bez_hodnoticich(box)
    assert "#ECEFF1" in box and "#607D8B" in box


def test_auc_pasma_z_konstanty_2026_10_06(monkeypatch):
    """Čísla pásem jen z ``AUC_PASMA_D74`` (žádná kopie 200 / 500 v textu)."""
    monkeypatch.setattr(rh, "AUC_PASMA_D74", (250, 600))
    html = _render()
    assert "pásma &lt;250 / 250&#8211;600 / &gt;600" in html
    assert "label:'AUC < 250'" in html and "label:'AUC 250-600'" in html


# ── S5-51 / T-07 · jídelní fingerprint ───────────────────────────────────────

def test_fingerprint_auc_nacasovani_tar_bez_barvy_2026_10_06():
    html = _render()
    tab = _usek(html, "<th>Jídlo</th><th>AUC</th>", "</table>")
    radky = tab[tab.index("<tbody>"):]
    _bez_hodnoticich(radky)
    assert f'<td style="font-weight:600;color:{NEUTRALNI}">650</td>' in radky
    assert f'<td style="color:{NEUTRALNI}">+20m</td>' in radky
    assert f'<td style="color:{NEUTRALNI}">-10m</td>' in radky
    assert f'<span style="color:{NEUTRALNI};font-weight:700" title="Peak 13,0' in radky
    pata = html[html.index("</table>", html.index("<th>Jídlo</th><th>AUC</th>")):]
    pata = pata[:pata.index("</p>")]
    assert "výrazná odezva" not in pata and "(červeně)" not in pata
    assert "AUC: pásma &lt;200 / 200&#8211;500 / &gt;500 = jen popis velikosti odezvy" in pata


# ── S5-53 · mapa jídel ────────────────────────────────────────────────────────

def test_mapa_jidel_bez_hodnoceni_2026_10_06():
    html = _render()
    for stare in ("Mapa rizika jídel", "bezpečná", "riziková", "'Dobrá kompenzace'",
                  "'Střední'", "'Špatná'"):
        assert stare not in html, stare
    assert "Mapa jídel — AUC vs. Peak glykemie" in html
    assert ("Každý bod = jedno jídlo; tvar bodu = pásmo AUC (&lt;200 / 200&#8211;500 / "
            "&gt;500), popis bez hodnocení.") in html
    for stitek in ("AUC < 200", "AUC 200-500", "AUC > 500"):
        assert f"label:'{stitek}'" in html and f"q==='{stitek}'" in html


# ── S5-54 · inzulínový asistent ───────────────────────────────────────────────

def test_asistent_uspesnost_neutralne_2026_10_06():
    html = _render()
    sek = _usek(html, "Inzulinový asistent — statistiky", "</div></div></div>")
    assert '<div class="mc neutral"><div class="ml">Úspěšnost vyhodnocených jídel v období</div>' in sek
    assert f'<div class="mv" style="color:{NEUTRALNI}">40%</div>' in sek
    assert 'class="mc red"' not in sek
    assert ".mc.neutral{border-left-color:#607D8B}" in html
    # neznámá úspěšnost dál šedě (DK11)
    html2 = _render(bolus_assistant={"total_suggestions": 5, "confirmed": 1,
                                     "meals_evaluated": 0, "meal_success_rate_pct": None})
    assert '<div class="mv" style="color:#9E9E9E">&#8212;</div>' in html2


# ── S5-59 / S5-60 · korekce a vynechané bolusy ───────────────────────────────

def test_korekce_a_vynechane_bolusy_neutralne_2026_10_06():
    html = _render()
    kor = _usek(html, "Korekční vs. jídelní bolusy", "Korekční bolus = rapid")
    assert f'<div style="font-size:24px;font-weight:700;color:{NEUTRALNI}">8</div>' in kor
    assert f'<div style="font-size:24px;font-weight:700;color:{NEUTRALNI}">50%</div>' in kor
    for b in ("#C62828\">8<", "#F57F17\">8<", "#F57F17\">50%"):
        assert b not in kor
    vyn = _usek(html, "<div class=\"st\" style=\"margin-top:16px\">Vynechané bolusy</div>", "jídel bez bolusu")
    _bez_hodnoticich(vyn)
    assert f'<span style="font-weight:700;color:{NEUTRALNI}">3</span>' in vyn
    assert "border-left:4px solid #607D8B" in vyn


# ── S5-64 · BVI ───────────────────────────────────────────────────────────────

def test_bvi_jeden_popis_bez_barvy_2026_10_06():
    html = _render()
    sek = _usek(html, "Bolus Variability Index (BVI)", "Bolus Variability Index je experimentální")
    _bez_hodnoticich(sek)
    assert "Velký rozptyl" not in sek and "Menší rozptyl" not in sek
    assert "&#9888;" not in sek and "⚠" not in sek and "✓" not in sek
    assert "Rozptyl dávek u stejného názvu jídla: 65 %" in sek
    # 🟡 D8-5 (6. 10. 2026, rozhodnutí 8): hypotéza „Rozptyl davek muze byt
    # dan velikosti porce…" smazána (obecný výklad bez zdroje); dřív `in sek`.
    assert "Rozptyl dávek může být dán" not in sek


def test_bvi_maly_rozptyl_stejny_styl_2026_10_06():
    """Model: CV 10 % (dřív zeleně ✓ „Mensi rozptyl davek.")."""
    ranking = [_fp("Kase", 120.0, -10, b, 7.5) for b in (4.0, 4.4, 3.6)]
    html = _render(meal_auc_ranking=ranking)
    sek = _usek(html, "Bolus Variability Index (BVI)", "Bolus Variability Index je experimentální")
    _bez_hodnoticich(sek)
    assert "Menší rozptyl" not in sek
    assert "Rozptyl dávek u stejného názvu jídla: 10 %" in sek


# ── K-D6-5 · PPG ──────────────────────────────────────────────────────────────

def test_ppg_jidel_pod_10_bez_barvy_2026_10_06():
    html = _render()
    sek = _usek(html, "Postprandiální glykemie (PPG)</div>", "Data z 5 čistých jídel")
    assert "v cíli za 2h" not in sek and "Jídel v cíli" not in sek
    assert "Jídel pod&#160;10,0&#160;za 2 h" in sek
    assert f'color:{NEUTRALNI}">40%</div>' in sek
    _bez_hodnoticich(sek)


@pytest.mark.parametrize("pct", [40.0, 60.0, 90.0])
def test_ppg_barva_nezavisi_na_podilu_2026_10_06(pct):
    html = _render(ppg_stats={"avg_peak_cgm": 9.0, "pct_meals_in_range_2h": pct,
                              "avg_time_to_peak_min": 60.0, "meal_count_analyzed": 5,
                              "pct_meals_above_10": 100 - pct})
    assert f'color:{NEUTRALNI}">{pct:.0f}%</div>' in html


# ── EN ────────────────────────────────────────────────────────────────────────

def test_anglicky_report_bez_cestiny_2026_10_06():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    for novy in ("AUC falling", "AUC rising", "Trend = direction of the AUC change over time, not assessed.",
                 "AUC avg/median: bands", "AUC: bands", "Meal map — AUC versus peak glucose",
                 "Each point = one meal; point shape = AUC band (",
                 "Dose spread for the same meal name: 65 %",
                 # 🟡 D8-9 (6. 10. 2026, T-30): EN desetinná tečka (dřív „10,0").
                 "Meals below&#160;10.0&#160;within 2 h",
                 "% of the time covered by the sensor enter the AUC"):
        assert novy in html, novy
    for stare in ("&#8595; improvement", "&#8593; worsening", "Good compensation",
                  "'Poor'", "= safe", "= risky",
                  "Meal risk map", "in range at 2h", "Large spread", "Smaller spread",
                  "marked response", "high response",
                  "Meals below&#160;10,0",  # 🟡 D8-9: desetinná čárka v EN pryč
                  # 🟡 D8-5: hypotéza BVI smazána (dřív v seznamu „novy")
                  "The dose spread may be due to portion size"):
        assert stare not in html, stare
