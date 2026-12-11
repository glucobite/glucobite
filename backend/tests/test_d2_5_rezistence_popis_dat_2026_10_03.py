"""⭐ D2-5 (3. 10. 2026, K-D1-6 / ❔ D1-3) — další věty o inzulinové
rezistenci → popis dat.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D1-A-D2-2026-10-03.md``
oddíl „### D2-5" (a–f): teplota, seznam možných příčin TAR (jen závorka pryč,
„viróza / nemoc" zůstává), stres, „stresová hyperglykémie", trend TDD,
aktivita. Nově popis dat bez tvrzení o příčině („souvislost v tvých datech,
ne příčina"). Obecná věta o literatuře jen s citací z registru — pro tyto věty
v registru ``report_zdroje.ZDROJE`` položka není ⇒ věty o mechanismu pryč
(❔ citace chybí, zapsáno v OPRAVY-D2), ⛔ nedomýšlet bibliografii.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from locales import cs as loc_cs
from locales import en as loc_en
from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc

#: Staré fráze (a–f) a jejich anglické protějšky — ⛔ nikde.
ZAKAZANE_D25 = (
    "zvýšenou inzulinovou rezistenci", "zvýšenou inzulinovou rezistenci",
    "zvýšená inzulinová rezistence", "zvýšená inzulinová rezistence",
    "zvyšují glykemii a inzulinovou rezistenci", "zvyšují glykémii a inzulinovou rezistenci",
    "snižují citlivost buněk na inzulin", "snižují citlivost buněk na inzulin",
    "signalizuje změnu inzulinové rezistence", "signalizuje změnu inzulinové rezistence",
    "zvyšuje citlivost buněk na inzulin", "zvyšuje citlivost buněk na inzulin",
    "increased insulin resistance", "raise glucose and insulin resistance",
    "reduce cellular insulin sensitivity", "signals a change in insulin resistance",
    "increases cellular insulin sensitivity",
)


def _render(locale: str = "cs") -> str:
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 80.0,
           "oura": {"available": True, "days": 5, "temperature_alerts": ["15.09"]},
           "stress_cgm": {"r": 0.2, "n": 12, "pairs": [], "interpretation": ""},
           "tar_episodes": [{"start_local": "14:00", "start_date_local": "15.09.",
                             "duration_min": 40, "peak": 11.0, "level": "TAR1",
                             "nocturnal": False, "root_cause": "Nezjistena"}]}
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
def test_strazni_fraze_a_f_v_reportu_2026_10_03(locale):
    html = _render(locale).lower()
    for f in ZAKAZANE_D25:
        assert f not in html, f


def test_strazni_fraze_a_f_v_katalogu_2026_10_03():
    for katalog in (loc_cs.REPORT_TEXTS, loc_en.REPORT_TEXTS):
        for klic, text in katalog.items():
            for f in ZAKAZANE_D25:
                assert f not in text.lower(), (klic, f)


def test_popis_dat_cs_2026_10_03():
    html = _render("cs")
    # (a) teplota
    # 🟡 R2-d (7. 10. 2026, T-35): report vyká („ve vasich datech")
    assert ("Ve dnech se zvýšenou teplotou může být glykemie ve vašich datech jiná "
            "než v ostatních dnech &#8212; souvislost ve vašich datech, ne příčina.") in html
    assert "tvych datech" not in html
    # (b) 🟡 D8-5 (6. 10. 2026, S5-46, rozhodnutí 8): celý box „Dalsi mozne
    # priciny hyperglykemie … viroza/nemoc, menstruacni cyklus, leky" smazán
    # (obecný výklad bez zdroje); dřív `in html`. Závorka D2-5 se nevrací.
    assert "viroza/nemoc, menstruační cyklus, léky (kortikosteroidy)" not in html
    assert "Další možné příčiny" not in html
    # (c) stres
    assert "Graf popisuje, jestli ve dnech s vyšším stresem (Garmin)" in html
    assert "kortizol a adrenalin — hormony" not in html
    # (e) TDD
    assert "Trend popisuje změnu celkové denní dávky v čase, ne její příčinu." in html
    # (f) aktivita (sekce bez dat kroků)
    assert "Sekce popisuje, jestli ve dnech s více kroky bývá glykemie" in html
    # ⛔ název složky se nemění
    assert "Insulin Resistance Modifier" in loc_cs.REPORT_TEXTS["report.n3.wellness_unscored_why"]


def test_stresova_hyperglykemie_katalog_2026_10_03():
    """(d) jen v katalogu (šablona fragment nepoužívá — viz OPRAVY-D2 ❔)."""
    k = "report.p3b.stress_hyperglycaemia_cortisol_adrenaline_raise"
    assert "ne příčina" in loc_cs.REPORT_TEXTS[k]
    assert "not a cause" in loc_en.REPORT_TEXTS[k]


def test_anglicky_report_d2_5_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en")
    assert _czech_hits(html) == []
    assert "On days with elevated temperature, glucose in your data may differ" in html
    assert "viral illness, menstrual cycle" not in html  # 🟡 D8-5 (S5-46)
    assert "The trend describes the change in total daily dose over time, not its cause." in html
    assert "This section describes whether glucose in your data tends to differ on days with more steps" in html
    assert "The chart describes whether time in range in your data tends to differ" in html
