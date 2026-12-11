"""⭐ D7-2 (6. 10. 2026, rozhodnutí majitele 1) — čas v rozmezí a trendy.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D6-A-D7-2026-10-05.md``
část B „### D7-2" (S5-25, S5-26, S5-56, S5-57, S5-130) a doplněk v
``PROMPT-D7-D8-REPORT-2026-10-06.md``:

* S5-25 — jeden práh 70 % (L4-01): „Splnuje cil ≥ 70 %" zeleně / „Nesplnuje
  cil ≥ 70 %" žlutě (#F9A825, rodina hlavičky). Dřív třetí stupeň „⚠ Pod
  cilem" oranžově 50–70 a „✗ Nesplnuje cil" červeně < 50 (50 % má v L4-01
  oporu jen pro seniory a vysoce rizikové). Exec KPI, karta TIR, lékařský
  souhrn (štítek i denní čtverečky), karty Noc / Den / Pozdní večer, JS grafy
  a denní karty (červené záhlaví jen u těžkého hypa, dřív i TIR < 50).
* S5-26 — šipky „vs predchozi mesic" a „vs. predchozi obdobi" jen směr,
  neutrálně (dřív zelená = „lepší" i u TDD a GMI).
* S5-56 — šipky mezi snapshoty neutrálně, bez věty „zelena = zlepseni,
  cervena = zhorseni"; barvy TIR ≥ 70 / CV ≤ 36 s citací L4-01 / L4-08.
* S5-57 — pracovní dny × víkend: barva rozdílu pryč, TIR podle 70 %.
* S5-130 — tabulka 12 měsíců: počet hyp bez barvy, TIR pod 70 žlutě.

Modely: TIR 60 % a 45 % (dřív oranžová / červená), měsíc s 1 hypem (dřív
červená), šipky TDD ↓ a GMI ↓ (dřív zelená), CV ↑ (dřív červená). Každý test
„dnes spadne → po opravě projde". Bez DB.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
ZLUTA = "#F9A825"
ZELENA = "#2E7D32"
CERVENA_ORANZOVA = ("#C62828", "#F57F17", "#FB8C00", "#E65100")


def _mesic(label: str, tir: float, hypo: int, gmi: float = 7.0, cv: float = 33.0,
           tdd: float = 50.0) -> dict:
    return {"has_data": True, "month_label": label, "tir": tir, "gmi": gmi, "cv": cv,
            "avg_glucose": 8.0, "tdd": tdd, "hypo_count": hypo, "low_coverage": False,
            "coverage_pct": 95.0}


def _blok(tir: float) -> dict:
    return {"tir_percent": tir, "tbr1_percent": 1.0, "tbr2_percent": 0.0,
            "tar1_percent": 99.0 - tir, "avg_cgm": 8.0, "reading_count": 500,
            "below_target_percent": 1.0, "min_cgm": 4.2}


def _adv(tir: float) -> dict:
    return {
        "user_profile": {"target_low": 3.9, "target_high": 10.0, "weight_kg": 70},
        "tir_std_pct": tir,
        "night_stats": _blok(tir), "day_stats": _blok(tir),
        "late_evening_stats": _blok(tir),
        "trend": {
            "has_historical": True,
            "tir_scale": {"low": 3.9, "high": 10.0},
            # předchozí měsíc: TIR 50, GMI 7,4, CV 30, TDD 60; aktuální report
            # TIR podle modelu, GMI 7,0, CV 33, TDD 50 ⇒ šipky TDD ↓ a GMI ↓
            # (dřív zeleně), CV ↑ (dřív červeně)
            "monthly": [
                _mesic("2026-07", 45.0, 1),
                _mesic("2026-08", 50.0, 0, gmi=7.4, cv=30.0, tdd=60.0),
                _mesic("2026-09", tir, 3),
            ],
        },
        "prev_period_diff": {
            "available": True, "period_from": "2026-09-01", "period_to": "2026-09-14",
            "coverage_pct": 95.0, "tir_pct": tir + 10.0, "tbr1_pct": 3.0,
            "gmi_pct": 7.4, "hypo_count": 1, "tdd": 60.0,
            "tir_scale": {"low": 3.9, "high": 10.0},
            "tbr1_definition": "lt_3_9_cumulative",
        },
        "weekday_weekend": {
            "weekday_stats": {"day_count": 10, "tir_percent": 60.0, "avg_cgm": 8.0,
                              "cv_percent": 30.0, "avg_tdd": 50.0},
            "weekend_stats": {"day_count": 4, "tir_percent": 45.0, "avg_cgm": 9.0,
                              "cv_percent": 35.0, "avg_tdd": 52.0},
            "weekday_weekend_diff": {"tir_diff": -15.0, "cgm_diff": 1.0},
        },
    }


def _daily_tir() -> list[dict]:
    return [{"date": f"2026-09-{d:02d}", "tir_percent": t, "low_coverage": False}
            for d, t in ((10, 80.0), (11, 60.0), (12, 45.0))]


def _render(tir: float, locale: str = "cs", snapshots: list | None = None) -> str:
    now = datetime.now(UTC)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=1.0, tar1_percent=99.0 - tir,
            below_target_percent=1.0, total_readings=4000, avg_glucose=8.0,
            sd_glucose=2.4, cv_percent=33.0, sensor_active_percent=95.0,
            gmi_percent=7.0, gmi_mmolmol=53.0, daily_tir=_daily_tir()),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=50.0,
                                     avg_rapid_daily=35.0, avg_slow_daily=15.0),
        quality=er.ReportDataQuality(period_days=14),
        advanced=_adv(tir),
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=snapshots or [], locale=locale)


def _usek(html: str, zacatek: str, konec: str) -> str:
    i = html.index(zacatek)
    return html[i:html.index(konec, i)]


# ── S5-25 · jeden práh 70 % ──────────────────────────────────────────────────

def test_tir_60_nesplnuje_zlute_bez_cervene_2026_10_06():
    """Model: TIR 60 % ⇒ „Nesplnuje cil ≥ 70 %" žlutě; dřív „⚠ Pod cilem" oranžově."""
    html = _render(60.0)
    assert "&#10007; Nesplňuje cíl &#8805;&#160;70 %" in html          # exec KPI
    assert ">Nesplňuje cíl &#8805;&#160;70 %</div>" in html              # karta TIR
    assert '<div class="mc yellow"><div class="ml">Čas v rozmezí (TIR)</div>' in html
    assert ".mc.yellow .mv{color:#F9A825}" in html
    # exec KPI karta TIR: žlutá, ani červená, ani oranžová
    kpi = _usek(html, 'text-transform:uppercase;letter-spacing:.5px">TIR</div>', "</div></div>")
    assert f"color:{ZLUTA}" in kpi
    for b in CERVENA_ORANZOVA:
        assert b not in kpi, b
    # lékařský souhrn: štítek místo „POD CILEM", žlutě
    souhrn = _usek(html, 'text-transform:uppercase">TIR</div>', "</div></div>")
    assert f'color:{ZLUTA};font-weight:700">Nesplňuje cíl &#8805;&#160;70 %' in souhrn
    # starý třetí stupeň a „POD CILEM" už nejsou
    assert "&#9888; Pod cílem" not in html
    assert ">POD CÍLEM<" not in html
    # (TBR karta „✓ Splnuje cil" pro čas pod 3,9 je jiná věc a zůstává)
    assert ">Splňuje cíl</div>" not in html and ">Pod cílem</div>" not in html


def test_tir_45_stejny_text_a_barva_jako_60_2026_10_06():
    """Model: TIR 45 % ⇒ stejný štítek a barva jako 60 % (žádný třetí stupeň)."""
    def _kpi(t):
        html = _render(t)
        k = _usek(html, 'text-transform:uppercase;letter-spacing:.5px">TIR</div>', "</div></div>")
        return html, k.replace(f"{t:.1f}%".replace(".", ","), "X")  # BE-4: čárka v cs
    h45, k45 = _kpi(45.0)
    _h60, k60 = _kpi(60.0)
    assert k45 == k60
    assert "&#10007; Nesplňuje cíl" in k45
    assert "#C62828" not in k45
    assert "&#10007; Nesplňuje cíl</div>" not in h45   # dřív < 50 červeně bez prahu


def test_tir_80_splnuje_zelene_2026_10_06():
    html = _render(80.0)
    kpi = _usek(html, 'text-transform:uppercase;letter-spacing:.5px">TIR</div>', "</div></div>")
    assert f"color:{ZELENA}" in kpi and "&#10003; Splňuje cíl &#8805;&#160;70 %" in kpi
    assert '<div class="mc green"><div class="ml">Čas v rozmezí (TIR)</div>' in html


@pytest.mark.parametrize("tir", [60.0, 45.0])
def test_karty_noc_den_vecer_zlute_2026_10_06(tir):
    html = _render(tir)
    karty = re.findall(r'font-size:28px;font-weight:800;color:(#[0-9A-Fa-f]{6})">'
                       + re.escape(f"{tir:.1f}%".replace(".", ",")), html)  # BE-4: čárka v cs
    assert len(karty) == 3, karty                 # Noc, Den, Pozdni vecer
    assert set(karty) == {ZLUTA}


def test_denni_ctverecky_a_legenda_souhrnu_bez_50_2026_10_06():
    html = _render(60.0)
    ctv = _usek(html, "TIR den po dni", "</div></div></div>")
    assert "background:#FB8C00" not in ctv and "background:#C62828" not in ctv
    assert ctv.count(f"background:{ZLUTA};border-radius:3px") == 2   # 60 % a 45 %
    assert "50–70%" not in html and "50&#8211;70%" not in html
    assert f"background:{ZLUTA};border-radius:1px;vertical-align:middle\"></span> &lt;70%" in html


def test_js_grafy_a_denni_karty_jeden_prah_2026_10_06():
    html = _render(60.0)
    # denní TIR graf a 12 měsíců: žádný stupeň 50 / 85
    assert "x.tir_percent>=50" not in html and "x.tir>=50" not in html
    assert "x.tir>=85" not in html
    assert "x.tir_percent>=70?'rgba(56,142,60,.8)':'rgba(249,168,37,.8)'" in html
    # denní karta: červené záhlaví jen u těžkého hypa (dřív i TIR < 50)
    assert "const rf=d.has_severe_hypo&&!d.low_coverage;" in html
    assert "d.tir_percent<50" not in html
    assert "d.tir_percent>=50" not in html
    # legenda denních karet (sekce „Jak cist denni kartu" se kreslí jen s denními
    # profily ⇒ kontrola ve zdroji šablony + překlad fragmentů níž)
    src = open(rh.__file__, encoding="utf-8").read()
    assert "oranžová 50-70%" not in src
    assert ("Barevný pruh = TIR vizuálně: zelená = cíl &#8805;&#160;{TIR_CIL_PCT_D72} % "
            "splněn, žlutá = nesplněn") in src


# ── S5-26 · šipky vs předchozí měsíc / období ────────────────────────────────

def test_sipky_vs_predchozi_mesic_neutralne_2026_10_06():
    html = _render(80.0)
    # 🟡 R-1.2 (6. 10. 2026, DO-15): základ srovnání pojmenovaný — dřív
    # „vs predchozi mesic", teď „vs predchozi kalendarni mesic" (pojistka D7-2 beze změny).
    assert " vs předchozí měsíc</div>" not in html
    sipky = re.findall(r'color:(#[0-9A-Fa-f]{3,6});margin-top:3px">([^<]*) vs předchozí kalendářní měsíc', html)
    assert len(sipky) == 4, sipky                  # TIR, GMI, CV, TDD
    # ↑ / ↓ neutrálně #455A64, „→" (beze změny) šedě #666 jako dřív
    assert {b for b, _ in sipky} <= {"#455A64", "#666"}
    assert "#455A64" in {b for b, _ in sipky}
    texty = [t for _, t in sipky]
    assert any(t.startswith("↓") for t in texty) and any(t.startswith("↑") for t in texty)


def test_srovnani_predchoziho_obdobi_neutralne_2026_10_06():
    html = _render(60.0)
    box = _usek(html, "vs. předchozí období (", "</div>")
    for b in ("#2E7D32", "#C62828"):
        assert b not in box, b
    assert "#455A64" in box and "&#11015;" in box
    zac = html.rindex("<div", 0, html.index("vs. předchozí období ("))
    obal = html[zac:html.index("vs. předchozí období (")]
    assert "#ECEFF1" in obal and "#f1f8e9" not in obal


# ── S5-56 · šipky mezi snapshoty ─────────────────────────────────────────────

def _snapshoty() -> list:
    def s(d, tir_std, cv, gri):
        return SimpleNamespace(generated_at=d, period_days=14, metrics={
            "tir_pct": tir_std, "tir_std_pct": tir_std, "cv_pct": cv, "gri": gri,
            "gmi_pct": 7.0, "mean_glucose": 8.0, "tdd": 50.0, "sensor_active_pct": 95.0,
            "target_low": 3.9, "target_high": 10.0, "metodika": 2})
    return [s(date(2026, 10, 3), 72.0, 34.0, 30.0),
            s(date(2026, 10, 5), 60.0, 38.0, 40.0)]


def test_sipky_snapshotu_neutralne_tir_pod_70_zlute_2026_10_06():
    sek = rh._build_snapshot_trend_section(_snapshoty())
    # TIR ↓ −12, CV ↑ +4, GRI ↑ +10 — dřív červené šipky
    assert '<span style="color:#C62828;font-size:9px' not in sek
    assert '<span style="color:#2E7D32;font-size:9px' not in sek
    assert sek.count('<span style="color:#666;font-size:9px;font-weight:600">') >= 3
    assert "zelená = zlepšení" not in sek and "červená = zhoršení" not in sek
    assert "Šipka = směr změny vs. předchozí snapshot, bez hodnocení (šedá)." in sek
    assert f'<td style="color:{ZLUTA};font-weight:600">60,0' in sek  # BE-4 Z7: čárka
    assert '<td style="color:#C62828;font-weight:600">60,0' not in sek
    assert f'<td style="color:{ZELENA};font-weight:600">72,0' in sek


def test_legenda_snapshotu_s_citaci_v_reportu_2026_10_06():
    html = _render(60.0, snapshots=_snapshoty())
    sek = _usek(html, "Trend metrik mezi reporty", "</table>")
    assert re.search(r"Prahy barev: TIR &#8805;&#160;70 %<sup class=\"cit\"[^>]*>\[\d+\]</sup>"
                     r" \(pod tím žlutě\), CV &#8804;&#160;36 %<sup class=\"cit\"", sek), sek[:900]


# ── S5-57 · pracovní dny × víkend ────────────────────────────────────────────

def test_pracovni_dny_vikend_bez_barvy_rozdilu_2026_10_06():
    html = _render(60.0)
    # 🟡 R-1.3 (6. 10. 2026): kotva věty „Vikendovy TIR je o" → „… je nizsi o"
    # (rozdíl v p. b.); kontrola barev rámečku beze změny.
    i = html.index("Víkendový TIR je nižší o")
    ramecek = html[html.rindex("<div", 0, i):i]
    assert "background:#ECEFF1;border-left:4px solid #607D8B" in ramecek
    for b in ("#FFEBEE", "#C62828", "#FFF3E0", "#F57F17", "#E8F5E9", "#2E7D32"):
        assert b not in ramecek, b
    # TIR 60 / 45 % ⇒ obě žlutě (dřív oranžová / červená)
    assert f'color:{ZLUTA}">60,0% <span' in html
    assert f'color:{ZLUTA}">45,0% <span' in html


# ── S5-130 · tabulka 12 měsíců ───────────────────────────────────────────────

def test_tabulka_12_mesicu_hypo_bez_barvy_tir_zlute_2026_10_06():
    html = _render(60.0)
    tab = _usek(html, "Dlouhodobý trend", "</table>")
    radek_cervenec = _usek(tab, "<td>2026-07", "</tr>")    # TIR 45, 1 hypo
    assert '<td style="color:#333">1</td>' in radek_cervenec
    assert f'<td style="color:{ZLUTA};font-weight:600">45,0%</td>' in radek_cervenec
    assert "#C62828" not in tab                              # CV všude ≤ 36
    radek_srpen = _usek(tab, "<td>2026-08", "</tr>")        # 0 hyp ⇒ ani zelená
    assert '<td style="color:#333">0</td>' in radek_srpen


# ── EN ────────────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("tir", [60.0, 45.0])
def test_anglicky_report_bez_cestiny_2026_10_06(tir):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(tir, locale="en", snapshots=_snapshoty())
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "&#10007; Does not meet target &#8805;&#160;70 %" in html
    assert ">Does not meet target &#8805;&#160;70 %</div>" in html
    assert "Below target</div>" not in html
    assert "Arrow = direction of change vs. previous snapshot, not assessed (grey)." in html
    assert "Colour thresholds: TIR &#8805;&#160;70 %" in html
    from utils.i18n import localize_report_html
    pruh = localize_report_html(
        "<head></head>Barevný pruh = TIR vizuálně: zelená = cíl &#8805;&#160;70 % splněn, žlutá = nesplněn<br>",
        "en")
    assert "Colour bar = TIR visually: green = target &#8805;&#160;70 % met, yellow = not met" in pruh
    assert "green = improvement" not in html
