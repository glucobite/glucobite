"""⭐ D3-2 (4. 10. 2026, K-D2-3) — věty o pohybu → popis dat + jedna věta s citací.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D2-A-D3-2026-10-04.md``
oddíl „### D3-2": sekce kroků tvrdila „Fyzická aktivita zvyšuje citlivost
svalových buněk na inzulin — efekt trvá 24–72 hodin (exercise window) … nižší
glykémie při stejném dávkování. Ref: Riddell MC, et al. …" (čísla z plného
textu konsenzu NEOVĚŘENA — paywall). Nově popis dat („souvislost v tvých
datech, ne příčina") + jedna obecná věta o literatuře s citací z registru
``L4-27`` (Riddell 2017, doi:10.1016/S2213-8587(17)30014-1) — v sekci kroků
s daty i bez dat a v pravidle „Noční hypoglykémie po fyzické zátěži".
Pole ``interpretation`` u r kroky × glykémie = popis souvislosti.

Model:
* report se sekcí kroků s daty — dnes „24-72 hodin … Ref: Riddell", nově
  popis dat + věta o literatuře s číslem citace a v „Zdrojích" Riddell s DOI;
* sekce bez dat má tutéž citaci; pravidlo noční hypo po zátěži taky;
* r = −0,5 ⇒ „Ve dnech s vice kroky byva glykemie v tvych datech nizsi
  (souvislost, ne pricina)"; EN bez češtiny.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import report_zdroje

UTC = timezone.utc
DOI = "10.1016/S2213-8587(17)30014-1"
VETA_CS = ("Literatura popisuje, že po fyzické zátěži bývá citlivost na inzulin vyšší "
           "a riziko hypoglykemie může trvat i hodiny po skončení.")
VETA_EN = ("The literature describes that insulin sensitivity tends to be higher after "
           "physical exercise and that the risk of hypoglycaemia can persist for hours "
           "after it ends.")
# 🟡 R2-d (7. 10. 2026, T-35): report pro lékaře vyká („ve vasich datech")
NIZSI_CS = "Ve dnech s více kroky bývá glykemie ve vašich datech nižší (souvislost, ne příčina)"


def _render(locale: str, *, kroky: bool, pravidlo: bool = False, r: float = -0.5) -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0}
    if kroky:
        adv["activity_cgm"] = {
            "available": True, "r": r, "n": 10, "avg_steps": 8000,
            "pairs": [{"date": f"2026-09-{10 + i}", "steps": 6000 + i * 500,
                       "avg_cgm": 8.0 - i * 0.1} for i in range(10)],
            "interpretation": er.interpretace_kroky_d32(r),
        }
    if pravidlo:
        adv["activity_glucose"] = {
            "available": True, "count": 2, "post_min": 360, "late_from_min": 240,
            "late_min": 720, "hypo_threshold": 3.9, "low_confidence_count": 0,
            "hypo_during_count": 0, "hypo_after_count": 0, "hypo_late_count": 1,
            "hypo_late_nocturnal_count": 1, "late_evaluable_count": 2,
            "by_load": {"aerobic": {"label": "aerobní", "n": 2, "hypo_during": 0,
                                    "hypo_after": 0, "hypo_late": 1}},
            "activities": [],
        }
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
            below_target_percent=1.0, total_readings=4000,
            avg_glucose=6.5, sensor_active_percent=95.0,
        ),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cislo_citace(html: str, veta: str) -> str:
    """Číslo horního indexu hned za větou (``…skonceni.<sup …>[n]</sup>``)."""
    i = html.index(veta) + len(veta)
    m = re.match(r"<sup[^>]*>\[?(\d+)", html[i:])
    assert m, html[i:i + 120]
    return m.group(1)


def _sekce_kroku(html: str) -> str:
    i = html.index("Fyzická aktivita x Glykemie")
    return html[i:i + 6000]


def test_registr_l4_27_riddell_2017_2026_10_04():
    z = report_zdroje.ZDROJE["L4-27"]
    assert "Riddell MC" in z and "Lancet Diabetes Endocrinol. 2017" in z
    assert "doi:" + DOI in z


def test_veta_o_literature_ma_citaci_l4_27_2026_10_04():
    assert rh._D32_POHYB_LITERATURA == VETA_CS + report_zdroje.cit("L4-27")


def test_sekce_kroku_s_daty_popis_dat_a_citace_cs_2026_10_04():
    html = _render("cs", kroky=True)
    sek = _sekce_kroku(html)
    # 🟡 R2-d (7. 10. 2026, T-35): vykání
    assert "souvislost ve vašich datech, ne příčina" in sek
    assert "tvych" not in sek
    assert VETA_CS in sek
    assert _cislo_citace(html, VETA_CS)
    assert DOI in html and "Riddell MC, Gallen IW" in html  # oddíl „Zdroje"
    for f in ("24-72", "24–72", "exercise window", "Ref: Riddell",
              "zvyšuje citlivost svalovych buněk", "při stejném dávkování"):
        assert f not in html, f
    assert "⟦CIT:" not in html


def test_sekce_kroku_bez_dat_ma_tutez_citaci_2026_10_04():
    html = _render("cs", kroky=False)
    sek = _sekce_kroku(html)
    assert VETA_CS in sek
    assert _cislo_citace(html, VETA_CS)
    assert DOI in html


def test_pravidlo_nocni_hypo_po_zatezi_nese_citaci_2026_10_04():
    html = _render("cs", kroky=True, pravidlo=True)
    frag = ("(literatura popisuje vyšší citlivost na inzulin ještě hodiny po "
            "aerobní zátěži")
    assert frag in html
    # tatáž citace (stejné číslo) jako u věty v sekci kroků
    assert _cislo_citace(html, frag) == _cislo_citace(html, VETA_CS)
    assert "aerobní zátěž zvyšuje citlivost" not in html


@pytest.mark.parametrize("r,ocekavano", [
    (-0.5, NIZSI_CS),
    (0.5, "Ve dnech s více kroky bývá glykemie ve vašich datech vyšší (souvislost, ne příčina)"),  # 🟡 R2-d
    (0.1, "Bez významné korelace"),
])
def test_interpretace_r_popis_souvislosti_2026_10_04(r, ocekavano):
    assert er.interpretace_kroky_d32(r) == ocekavano


def test_r_minus_0_5_v_reportu_2026_10_04():
    # 🟡 R-1.4 (6. 10. 2026, DO-5): r = −0,5 při n = 10 má 95% interval přes
    # nulu ⇒ dřív věta „…nizsi", teď „zatim nejiste" bez směru; směr se
    # ověřuje na r = −0,9 (interval mimo nulu).
    html = _render("cs", kroky=True, r=-0.5)
    assert NIZSI_CS not in html
    assert "n = 10 dní s daty &#8212; zatím nejisté</b>" in html
    assert "zlepsuje citlivost na inzulin" not in html
    assert NIZSI_CS in _render("cs", kroky=True, r=-0.9)


def test_anglicky_report_bez_cestiny_s_citaci_2026_10_04():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    # 🟡 R-1.4: dřív r = −0,5 (n = 10, interval přes nulu) ⇒ věta „lower";
    # teď směr jen mimo nulu ⇒ r = −0,9.
    html = _render("en", kroky=True, pravidlo=True, r=-0.9)
    assert VETA_EN + "<sup" in html
    assert "On days with more steps, glucose in your data tends to be lower" in html
    assert ("the literature describes higher insulin sensitivity for hours after "
            "aerobic exercise<sup") in html
    assert DOI in html
    assert _czech_hits(html) == []
    html_bez = _render("en", kroky=False)
    assert VETA_EN + "<sup" in html_bez
    assert _czech_hits(html_bez) == []
