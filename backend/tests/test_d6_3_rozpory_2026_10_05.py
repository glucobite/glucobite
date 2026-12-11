"""⭐ D6-3 (5. 10. 2026, S5-04 / S5-27 / S5-81 / S5-98) — věty v rozporu
s dřívějším rozhodnutím.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-3":

* S5-04: „… CV x % (cíl ≤ 36 %). Nestabilní glykémie zvyšuje kardiovaskulární
  riziko." (B19.2 to jinde smazal) → 2. věta pryč, zbytek + ``cit("L4-08", "L4-02")``;
* S5-27: „Trend je nejdůležitější informace … klesající GMI jsou cílem léčby"
  (B19.1: GMI bez cíle) → pryč (2 místa);
* S5-81: „Více spánku = nižší / vyšší ranní glykem." (D1-3: popis) →
  „Ve dnech s delším spánkem bývá ranní glykémie v tvých datech nižší / vyšší
  (souvislost, ne příčina)." — prahy |r| > 0,3 beze změny;
* S5-98: „Vliv (zaznamenané) léčby na dobu zotavení", „Rescue Carbs — efektivita
  léčby", „… analýzu efektivity léčby" → popis bez „vlivu" a „efektivity".

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import inspect
import re
from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh
from tests.test_d2_3_zotaveni_bez_hodnoceni_2026_10_03 import _render as _render_zotaveni
from utils.i18n import translator

UTC = timezone.utc

DNES = (
    "Nestabilní glykemie zvyšuje kardiovaskulární riziko",
    "Trend je nejdůležitější informace",
    "klesající GMI jsou cílem léčby",
    "Více spánku = ",
    "Vliv zaznamene léčby na dobu zotavení",
    "Vliv léčby na dobu zotavení",
    "Rescue Carbs — efektivita léčby",
    "efektivity léčby",
)


def _render(*, cv: float = 42.0, r: float = -0.5, locale: str = "cs",
            interp_locale: str | None = None) -> str:
    now = datetime.now(UTC)
    interp = translator(interp_locale or locale)(
        "report.sleep.delsi_nizsi_d6" if r < -0.3 else
        "report.correlation.none" if abs(r) <= 0.3 else "report.sleep.delsi_vyssi_d6")
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0,
           "sleep_cgm": {"available": True, "r": r, "n": 10, "nights_with_data": 10,
                         "avg_sleep": 7.1, "interpretation": interp,
                         "pairs": [{"date": f"2026-09-{d:02d}", "sleep_hours": 7.0,
                                    "morning_cgm": 7.0} for d in range(1, 11)]}}
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000, avg_glucose=7.0,
            sd_glucose=2.9, cv_percent=cv, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cislo_za(html: str, kotva: str) -> str | None:
    i = html.index(kotva) + len(kotva)
    m = re.match(r"<sup[^>]*>\[?([\d,]+)", html[i:])
    return m.group(1) if m else None


def _bez_dnesnich(html: str) -> list[str]:
    return [f for f in DNES if f in html]


# ─── S5-04 ───────────────────────────────────────────────────────────────────

def test_cv_bez_kardiovaskularniho_rizika_s_citaci_2026_10_05():
    html = _render(cv=42.0)
    assert "kardiovaskulární riziko" not in html
    kotva = "<strong>Vysoká variabilita:</strong> CV 42,0% (cíl ≤36%)"  # 1432: desetinná čárka
    assert kotva in html
    cisla = _cislo_za(html, kotva)
    assert cisla is not None and "," in cisla  # dvě citace L4-08 + L4-02
    assert "⟦CIT:" not in html


# ─── S5-27 ───────────────────────────────────────────────────────────────────

def test_trend_bez_vety_o_cili_lecby_2026_10_05():
    html = _render()
    assert "Trend je nejdůležitější" not in html and "cílem léčby" not in html
    assert "Graf zobrazuje vývoj TIR, GMI a CV za posledních 12 měsíců.</div>" in html
    src = inspect.getsource(rh)
    assert "'<strong>Trend je nejdůležitější" not in src


# ─── S5-81 ───────────────────────────────────────────────────────────────────

# 🟡 R-1.4 (6. 10. 2026, DO-4): věta o směru jen mimo nulu 95% intervalu.
# Dřív r = ∓0,5 (n = 10) ⇒ věta „…nizsi / vyssi" podle znaménka a r = 0,2 ⇒
# „Bez vyznamne korelace"; teď interval přes nulu ⇒ „zatim nejiste" bez směru,
# směr ověřen na r = ∓0,9 (interval mimo nulu).
# 🟡 R2-d (7. 10. 2026, T-35): report pro lékaře vyká („ve vasich datech")
_SPANEK_NIZSI = "Ve dnech s delším spánkem bývá ranní glykemie ve vašich datech nižší (souvislost, ne příčina)."
_SPANEK_VYSSI = "Ve dnech s delším spánkem bývá ranní glykemie ve vašich datech vyšší (souvislost, ne příčina)."


@pytest.mark.parametrize("r,ocekavano", [
    (-0.9, _SPANEK_NIZSI),
    (0.9, _SPANEK_VYSSI),
    (-0.5, None),
    (0.5, None),
    (0.2, None),
])
def test_spanek_popis_souvislosti_2026_10_05(r, ocekavano):
    html = _render(r=r)
    if ocekavano is None:
        assert _SPANEK_NIZSI not in html and _SPANEK_VYSSI not in html
        assert "<b>Bez významné korelace</b>" not in html
        assert "n = 10 nocí s daty &#8212; zatím nejisté</b>" in html
    else:
        assert f"<b>{ocekavano}</b>" in html
    assert "Více spánku" not in html


def test_spanek_export_cte_nove_klice_prahy_beze_zmeny_2026_10_05():
    src = inspect.getsource(er.calc_sleep_cgm_corr)
    assert '_tr("report.sleep.delsi_nizsi_d6") if r < -0.3' in src
    assert 'if abs(r) <= 0.3' in src
    assert "report.sleep.more_lower" not in src and "report.sleep.more_higher" not in src
    # text ASCII (jako zbytek payloadu)
    for k in ("report.sleep.delsi_nizsi_d6", "report.sleep.delsi_vyssi_d6"):
        # ⭐ 20. 11. 2026 (1.56.3): česká zpráva s diakritikou ⇒ ASCII už jen EN
        assert en.MESSAGES[k].isascii()
        assert "ne příčina" in cs.MESSAGES[k] and "not a cause" in en.MESSAGES[k]


# ─── S5-98 ───────────────────────────────────────────────────────────────────

@pytest.mark.parametrize("r05", [True, False])
def test_zotaveni_bez_vlivu_a_efektivity_2026_10_05(r05):
    html = _render_zotaveni(r05=r05)
    assert _bez_dnesnich(html) == []
    assert "efektivit" not in html.lower()
    assert html.count("&#9889; Doba zotavení se zapsanou léčbou a bez ní") == 2
    if r05:
        assert "Záchranné sacharidy — zapsaná léčba a doba zotavení" in html
    else:
        assert "Nedostatek dat pro porovnání doby zotavení." in html


# ─── souhrn + EN ─────────────────────────────────────────────────────────────

def test_zadny_text_dnes_v_cz_reportu_2026_10_05():
    for html in (_render(), _render(r=0.5), _render_zotaveni(r05=True),
                 _render_zotaveni(r05=False)):
        assert _bez_dnesnich(html) == []


@pytest.mark.parametrize("varianta", ["cv_spanek", "spanek_cz_payload", "r05", "bez_r05"])
def test_anglicky_report_bez_cestiny_d6_3_2026_10_05(varianta):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    if varianta == "cv_spanek":
        # 🟡 R-1.4: dřív r = −0,5 (n = 10) ⇒ věta o směru; teď interval přes
        # nulu ⇒ bez směru („still uncertain"), směr ověřen na r = −0,9.
        assert "(an association, not a cause)" not in _render(locale="en")
        assert "still uncertain" in _render(locale="en")
        html = _render(locale="en", r=-0.9)
        assert "(an association, not a cause)" in html
        assert "(target ≤36%)" in html and "cardiovascular" not in html.lower()
    elif varianta == "spanek_cz_payload":
        # starší / český payload v EN renderu přeloží katalog report.d6.spanek_*
        # 🟡 R-1.4: r = 0,5 (n = 10) ⇒ interval přes nulu ⇒ dřív věta „higher",
        # teď bez směru; směr (CZ fragment → EN katalog) ověřen na r = 0,9.
        assert ("tends to be higher (an association, not a cause)"
                not in _render(locale="en", interp_locale="cs", r=0.5))
        html = _render(locale="en", interp_locale="cs", r=0.9)
        assert "tends to be higher (an association, not a cause)" in html
    elif varianta == "r05":
        html = _render_zotaveni(r05=True, locale="en")
        assert "Rescue carbs — recorded treatment and recovery time" in html
        assert "Recovery time with and without recorded treatment" in html
    else:
        html = _render_zotaveni(r05=False, locale="en")
        assert "Not enough data to compare recovery times." in html
    assert _czech_hits(html) == [], _czech_hits(html)
    assert "effectiveness" not in html.lower()
