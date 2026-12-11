"""⭐ D4-3 (5. 10. 2026, K-D3-2) — třetí varianta sekce kroků „Nedostatek dat kroku".

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D3-A-D4-2026-10-04.md``
oddíl „### D4-3": varianta pro 1–4 dny kroků (``_dq_steps_days > 0``, analýza
neproběhla) měla jen oranžový box s počtem dní — bez popisu dat a bez věty
o literatuře, kterou od D3-2 mají ostatní varianty. Nově pod boxem stejný blok
jako ve variantě bez dat: „Sekce popisuje, jestli ve dnech s vice kroky …"
+ ``_D32_POHYB_LITERATURA`` (citace L4-27). Jedna konstanta
``_D43_POHYB_BEZ_ANALYZY_HTML`` pro všechny varianty bez analýzy (⛔ kopie).

Model:
* 3 dny kroků — dnes jen box, nově box + popis dat + věta s číslem citace
  (stejné ``[n]`` jako u ostatních míst s L4-27);
* varianta bez dat kroků — text beze změny (stejná konstanta);
* EN bez češtiny.

Každý test „dnes spadne → po opravě projde" (kromě hlídače beze změny textu).
Bez DB (``--noconftest``).
"""
from __future__ import annotations

import re
from datetime import datetime, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import report_zdroje
from tests.test_report_no_false_reassurance_2026_08 import _dense_heatmap

UTC = timezone.utc
# 🟡 R2-d (7. 10. 2026, T-35): report pro lékaře vyká („ve vasich datech")
POPIS_CS = ("Sekce popisuje, jestli ve dnech s více kroky bývá glykemie ve vašich datech "
            "jiná než v ostatních dnech &#8212; souvislost ve vašich datech, ne příčina.")
VETA_CS = ("Literatura popisuje, že po fyzické zátěži bývá citlivost na inzulin vyšší "
           "a riziko hypoglykemie může trvat i hodiny po skončení.")
VETA_EN = ("The literature describes that insulin sensitivity tends to be higher after "
           "physical exercise and that the risk of hypoglycaemia can persist for hours "
           "after it ends.")
TAR_CS = "&#127939; Post-cvičení TAR"
TAR_EN = "&#127939; Post-exercise TAR"


def _render(locale: str, *, dni_kroku: int) -> str:
    now = datetime.now(UTC)
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0},
        "tir_std_pct": 80.0,
        # heatmapa ⇒ podsekce Post-cvičení TAR (jiné místo s citací L4-27)
        "heatmap_data": _dense_heatmap(),
        "activity_cgm": {"available": False, "n": dni_kroku},
        "dq_steps_days": dni_kroku,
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


def _cislo_za(html: str, kotva: str) -> str | None:
    i = html.index(kotva) + len(kotva)
    m = re.match(r"<sup[^>]*>\[?(\d+)", html[i:])
    return m.group(1) if m else None


def _sekce(html: str, nadpis: str) -> str:
    i = html.index(nadpis)
    j = html.find('<div class="sec">', i)
    return html[i:j if j != -1 else i + 6000]


def test_konstanta_jedna_pro_varianty_bez_analyzy_2026_10_05():
    assert rh._D43_POHYB_BEZ_ANALYZY_HTML == (
        '<div class="se">' + POPIS_CS + " " + VETA_CS
        + report_zdroje.cit("L4-27") + "</div>")


def test_nedostatek_dat_3_dny_box_popis_a_citace_2026_10_05():
    html = _render("cs", dni_kroku=3)
    sek = _sekce(html, "Fyzická aktivita x Glykemie")
    assert "Nedostatek dat kroků" in sek and "(3 dny z 14)" in sek
    assert POPIS_CS in sek
    assert VETA_CS in sek
    i = sek.index("Nedostatek dat kroků")
    assert sek.index(POPIS_CS) > i  # pod boxem
    assert sek.count(VETA_CS) == 1
    # stejné číslo citace jako jiné místo s L4-27 (nadpis Post-cvičení TAR)
    n = _cislo_za(html, VETA_CS)
    assert n and n == _cislo_za(html, TAR_CS)
    assert "⟦CIT:" not in html


def test_bez_dat_kroku_text_beze_zmeny_2026_10_05():
    html = _render("cs", dni_kroku=0)
    sek = _sekce(html, "Fyzická aktivita x Glykemie")
    assert "Nedostatek dat kroků" not in sek
    assert sek.count(POPIS_CS) == 1 and sek.count(VETA_CS) == 1
    assert _cislo_za(html, VETA_CS) == _cislo_za(html, TAR_CS)


@pytest.mark.parametrize("dni", [3, 0])
def test_anglicky_report_bez_cestiny_2026_10_05(dni):
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en", dni_kroku=dni)
    assert VETA_EN + "<sup" in html
    assert _cislo_za(html, VETA_EN) == _cislo_za(html, TAR_EN)
    assert _czech_hits(html) == []
