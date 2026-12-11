"""⭐ D4-4 (5. 10. 2026, K-D3-3) — „Dospělí (18–65 let)" → „(18–64 let)".

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D3-A-D4-2026-10-04.md``
oddíl „### D4-4": poznámka „Cíle dle ADA 2025 pro dospělé (18–65 let)"
(ukáže se jen bez data narození) psala 65, ale od D3-1 je senior už od
65 let VČETNĚ ⇒ dospělí jsou 18–64. Nově čísla z konstant
``export_report.VEK_DOSPELY_OD`` a ``VEK_SENIOR_OD - 1`` (jeden zdroj),
fragmenty katalogu kolem čísel ⇒ EN „(18–64 years)".

Model:
* profil bez data narození ⇒ „(18–64 let)" / EN „(18–64 years)";
* monkeypatch ``VEK_SENIOR_OD = 70`` ⇒ „(18–69 let)" (jeden zdroj);
* profil s věkem ⇒ poznámka není (beze změny);
* EN bez češtiny.

Každý test „dnes spadne → po opravě projde" (kromě hlídače beze změny).
Bez DB (``--noconftest``).
"""
from __future__ import annotations

from datetime import datetime, timezone

import pytest

from locales import cs, en
from routers import export_report as er
import routers.report_html as rh

UTC = timezone.utc
# 🟡 D6-9 (5. 10. 2026): ruční „ADA 2025" z poznámky pryč (grep D6-9) —
# dřív "C&#237;le dle ADA 2025 pro dosp&#283;l&#233; (" / "Targets according to ADA 2025 for adults (".
CS_UVOD = "C&#237;le pro dosp&#283;l&#233; ("
EN_UVOD = "Targets for adults ("


def _render(locale: str, *, vek=None) -> str:
    now = datetime.now(UTC)
    profil = {"target_low": 3.9, "target_high": 10.0, "age_group": "dospeli"}
    if vek is not None:
        profil["age"] = vek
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
        advanced={"user_profile": profil, "tir_std_pct": 80.0},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_bez_data_narozeni_18_az_64_cs_2026_10_05():
    # 🟡 R-1.7 (6. 10. 2026, N-4): pokyn „Zadejte datum narození…" → popis
    # chybějícího údaje; hranice 18–64 (předmět testu) beze změny.
    html = _render("cs")
    assert CS_UVOD + "18&#8211;64 let). Datum narozen&#237; v profilu chyb&#237;" in html
    assert "Zadejte datum narozen" not in html
    assert "18&#8211;65" not in html


def test_bez_data_narozeni_18_az_64_en_bez_cestiny_2026_10_05():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en")
    # 🟡 R-1.7 (N-4): dřív „Enter the date of birth in the profile for age adjustment."
    assert (EN_UVOD + "18&#8211;64 years). Date of birth is missing in the profile "
            "&#8212; targets without age adjustment.") in html
    assert "Enter the date of birth" not in html
    assert "18&#8211;65" not in html
    assert _czech_hits(html) == []


@pytest.mark.parametrize("locale,ocekavano", [
    ("cs", CS_UVOD + "18&#8211;69 let)."),
    ("en", EN_UVOD + "18&#8211;69 years)."),
])
def test_hranice_senior_z_konstanty_2026_10_05(monkeypatch, locale, ocekavano):
    monkeypatch.setattr(er, "VEK_SENIOR_OD", 70)
    assert ocekavano in _render(locale)


def test_s_vekem_poznamka_neni_2026_10_05():
    html = _render("cs", vek=40)
    assert CS_UVOD not in html


@pytest.mark.parametrize("katalog", [cs.REPORT_TEXTS, en.REPORT_TEXTS],
                         ids=["cs", "en"])
def test_katalog_bez_cisel_vekoveho_rozpeti_2026_10_05(katalog):
    """Čísla stojí v šabloně mimo fragmenty ⇒ v katalogu „18–65" ani „18–64" není
    (jinak by EN nepřeložila jinou hranici)."""
    spatne = [k for k, v in katalog.items()
              if "18&#8211;65" in v or "18&#8211;64" in v]
    assert spatne == []
