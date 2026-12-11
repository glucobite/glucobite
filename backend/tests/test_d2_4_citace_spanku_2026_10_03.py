"""⭐ D2-4 (3. 10. 2026, 🧭 4 z KONTROLA-D1) — citace ke spánku do registru.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D1-A-D2-2026-10-03.md``
oddíl „### D2-4": věta „Literatura popisuje souvislost krátkého spánku s nižší
citlivostí na inzulin." dostane citaci z registru — Spiegel K et al. Sleep loss:
a novel risk factor for insulin resistance and Type 2 diabetes. J Appl Physiol.
2005;99(5). doi:10.1152/japplphysiol.00660.2005 (klíč ``L4-42``).

Dnes spadne: věta je bez citace (D1-3) ⇒ v reportu DOI není.
Po opravě: CZ i EN report se sekcí spánku (s daty i bez dat) má citaci s DOI
v oddílu „Zdroje", nikde „Sleep 2005"; anglická věta je přeložená.
Bez DB (``--noconftest``).
"""
from __future__ import annotations

import pytest

import routers.report_html as rh
from services import report_zdroje
from tests.test_d1_3_kauzalni_vety_2026_10_03 import _render

DOI = "10.1152/japplphysiol.00660.2005"


def test_veta_o_literature_ma_citaci_l4_42_2026_10_03():
    assert rh._D13_SPANEK_POPIS.endswith(report_zdroje.cit("L4-42"))


@pytest.mark.parametrize("locale", ["cs", "en"])
@pytest.mark.parametrize("sleep", [True, False])
def test_report_se_spankem_ma_doi_a_ne_sleep_2005_2026_10_03(locale, sleep):
    html = _render(locale, sleep=sleep)
    assert DOI in html
    assert "J Appl Physiol" in html
    assert "sleep 2005" not in html.lower()
    assert "⟦CIT:" not in html  # značka očíslovaná, ne surová


def test_anglicka_veta_prelozena_s_citaci_2026_10_03():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render("en", sleep=True)
    assert ("The literature describes an association between short sleep and "
            "lower insulin sensitivity.<sup") in html
    assert _czech_hits(html) == []
