"""⭐ D1-3 (3. 10. 2026, N3-B25-11) — kauzální věty → popis dat.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-D1-DENNI-BALIK.md`` oddíl
„### D1-3": u spánku a Wellness Score report tvrdil příčinu („Spánková
deprivace … způsobuje inzulinovou rezistenci", „Snížené Wellness Score …
zvyšuje inzulinovou rezistenci") s citací „Spiegel K. et al. Sleep 2005",
kterou audit neověřil a která v registru ``report_zdroje.ZDROJE`` není.

Nově popis dat („souvislost v tvých datech, ne příčina"); obecná věta o
literatuře bez citace (položka v registru chybí ⇒ ⛔ nedomýšlet).

Strážní test: kauzální fráze nikde v CZ ani EN reportu ani v katalogu locales.
Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from locales import cs as loc_cs
from locales import en as loc_en
from services import report_zdroje

UTC = timezone.utc

#: Kauzální fráze, které ⛔ nesmí být nikde (ASCII šablona i diakritika).
ZAKAZANE = (
    "způsobuje inzulinovou rezistenci", "způsobuje inzulinovou rezistenci",
    "zvyšuje inzulinovou rezistenci", "zvyšuje inzulinovou rezistenci",
    "causes insulin resistance", "increases insulin resistance",
    # 🟡 D2-5 (3. 10. 2026; změna existujícího testu): strážní seznam rozšířen
    # o fráze D2-5 (a–f) a anglické protějšky — zadání D2-5 „Strážní test z
    # D1-3 rozšířit"; (f) podle nového znění (stará věta o aktivitě zakázaná).
    "zvýšenou inzulinovou rezistenci", "zvýšená inzulinová rezistence",
    "zvyšují glykemii a inzulinovou rezistenci", "snižují citlivost buněk na inzulin",
    "signalizuje změnu inzulinové rezistence", "zvyšuje citlivost buněk na inzulin",
    "increased insulin resistance", "raise glucose and insulin resistance",
    "reduce cellular insulin sensitivity", "signals a change in insulin resistance",
    "increases cellular insulin sensitivity",
    # 🟡 D3-2 (4. 10. 2026; změna existujícího testu): strážní seznam rozšířen
    # o staré věty o pohybu (a–d) — zadání D3-2 „Strážní test z D1-3 / D2-5
    # rozšířit"; EN podle STARÝCH hodnot klíčů en.py (před D3-2).
    "24-72 hodin", "exercise window", "nižší glykem. při stejném dávkování",
    "zvyšuje citlivost svalovych buněk", "zlepsuje citlivost na inzulin",
    "kompenzace hypo", "aerobní zátěž zvyšuje citlivost",
    "24-72 hours", "increases muscle cell insulin sensitivity",
    "lower glucose with the same dosing", "improves insulin sensitivity",
    "compensation for hypo", "aerobic exercise increases insulin sensitivity",
)


def _render(locale: str, *, sleep: bool) -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0,
           "stress_cgm": {"r": 0.2, "n": 12, "pairs": [], "interpretation": ""},
           "wellness_scores": [{"date": "2026-09-20", "score": 60}]}
    if sleep:
        adv["sleep_cgm"] = {"available": True, "r": -0.4, "n": 10,
                            "interpretation": "", "avg_sleep": 7.0,
                            "pairs": [{"sleep": 6.0 + i / 10, "cgm": 7.0} for i in range(10)]}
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


@pytest.mark.parametrize("locale", ["cs", "en"])
@pytest.mark.parametrize("sleep", [True, False])
def test_strazni_zadna_kauzalni_veta_v_reportu_2026_10_03(locale, sleep):
    html = _render(locale, sleep=sleep).lower()
    for f in ZAKAZANE:
        assert f not in html, f
    # 🟡 D2-4: „Spiegel" smí být v oddílu „Zdroje" (L4-42, J Appl Physiol);
    # ⛔ dál stará chybná citace „Spiegel K. et al. … Sleep 2005".
    assert "spiegel k. et al" not in html and "sleep 2005" not in html


def test_strazni_katalog_locales_2026_10_03():
    for katalog in (loc_cs.REPORT_TEXTS, loc_en.REPORT_TEXTS):
        for klic, text in katalog.items():
            low = text.lower()
            for f in ZAKAZANE:
                assert f not in low, (klic, f)
            assert "spiegel" not in low, klic


def test_spanek_popis_dat_cs_2026_10_03():
    html = _render("cs", sleep=True)
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („ve vasich datech")
    assert "souvislost ve vašich datech, ne příčina" in html
    assert "tvych datech" not in html
    assert "ve dnech s kratším spánkem bývá ranní glykemie" in html
    assert "Spánková deprivace" not in html


def test_wellness_popis_dat_cs_2026_10_03():
    html = _render("cs", sleep=True)
    assert "Ve dnech s nižším Wellness Score (únava, stres, špatný spánek)" in html
    assert "Snizene Wellness Score" not in html


def test_spanek_bez_dat_popis_cs_2026_10_03():
    html = _render("cs", sleep=False)
    assert "Interpretace vlivu spánku na inzulinovou rezistenci" not in html


def test_anglicky_report_popis_dat_bez_cestiny_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en", sleep=True)
    assert "an association in your data, not a cause" in html
    assert "On days with a lower Wellness Score" in html
    assert _czech_hits(html) == []


def test_citace_spanku_v_registru_je_l4_42_2026_10_03():
    """🟡 D2-4 (dřív ``test_citace_spanku_v_registru_neni``): položka o spánku
    se do ZDROJE.md doplnila (L4-42, ověřil auditor 3. 10.) ⇒ v registru je,
    s DOI, a ⛔ bez chybného „Sleep 2005"."""
    z = report_zdroje.ZDROJE["L4-42"]
    assert "J Appl Physiol" in z and "doi:10.1152/japplphysiol.00660.2005" in z
    assert not any("sleep 2005" in v.lower() for v in report_zdroje.ZDROJE.values())
