"""⭐ R2-11 (29. 10. 2026) — český report: zbytky desetinné tečky mimo viditelný text sanity testu.

Dnes spadne → po opravě projde:
  • večerní bolus → hypo („bolus 4.0U 21:00") — v cs „4,0U";
  • tooltip heatmapy (``avg 5.6 mmol/L``) — v cs „5,6" (náhled se dnes nevkládá, hlídá se zdroj);
  • tooltip účinnosti léčby hypa (gramy, nadir) — v cs „12,5 g", „nadir 3,1";
  • JS denních karet (Ø glykémie, TIR, „Bolus 4.0U", popisky os) — čísla do
    viditelného textu přes ``nc()`` podle jazyka; data / CSS šířky dál s tečkou.
Jen FORMÁT — hodnoty beze změny; EN report dál s tečkou.
"""
from __future__ import annotations

import pytest

from tests import test_r2_drobnosti_2026_10_07 as r2

rh = r2.rh


def _render(locale: str) -> str:
    data = r2._data(3.9, 10.0, locale)
    a = data.advanced
    a["night_bolus_hypo_pattern"] = {
        "pattern_count": 5, "warning": True,
        "occurrences": [{"date": "2026-09-20", "bolus_amount": 4.0, "bolus_time": "21:00",
                         "hypo_time": "02:10", "minut_od_davky": 310, "okno": "noc"}],
    }
    a["rescue_efficacy"] = {
        "has_sufficient_data": True, "count": 3, "x_unit": "g", "x_max": 30.0, "y_max": 60,
        "scatter": [{"amount": 2.5, "unit_type": "kostky", "grams": 12.5, "x": 12.5,
                     "recovery_from_rescue_min": 20, "nadir": 3.1}] * 3,
    }
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


@pytest.fixture(scope="module")
def html_cs() -> str:
    return _render("cs")


@pytest.fixture(scope="module")
def html_en() -> str:
    return _render("en")


def test_vecerni_bolus_carka_v_cestine_2026_10_29(html_cs, html_en):
    assert "bolus 4,0U 21:00" in html_cs
    assert "bolus 4.0U" not in html_cs
    assert "bolus 4.0U 21:00" in html_en


def test_tooltip_heatmapy_carka_v_cestine_2026_10_29():
    """⚠️ Serverový náhled heatmapy (``_hm_html``) se dnes do reportu NEVKLÁDÁ
    (mrtvý kód, viz komentář „nepoužívaný" v report_html.py) ⇒ render ho
    neukáže; hlídá se aspoň zdroj, ať se tečka nevrátí, až se náhled zapojí."""
    from pathlib import Path

    src = Path(rh.__file__).read_text(encoding="utf-8")
    assert "avg {_cislo_cz_raw_be4(avg)} mmol/L (N={cnt})" in src
    assert "avg {avg} mmol/L (N={cnt})" not in src


def test_tooltip_ucinnosti_lecby_carka_v_cestine_2026_10_29(html_cs, html_en):
    assert "(~12,5 g)" in html_cs and "nadir 3,1 mmol/L" in html_cs
    assert "(~12.5 g)" not in html_cs and "nadir 3.1 mmol/L" not in html_cs
    assert "(~12.5 g)" in html_en and "nadir 3.1 mmol/L" in html_en


def test_js_denni_karty_cisla_podle_jazyka_2026_10_29(html_cs, html_en):
    cs_nc = "const nc=v=>v==null?'':String(v).replace('.',',');"
    en_nc = "const nc=v=>v==null?'':String(v);"
    assert cs_nc in html_cs and en_nc not in html_cs
    assert en_nc in html_en and cs_nc not in html_en
    for h in (html_cs, html_en):
        # viditelný text přes nc(); ⛔ CSS šířka pruhu TIR zůstává číslem s tečkou
        assert "Ø <strong>${nc(d.avg_glucose)}</strong>" in h
        assert "Bolus ${nc(d.m249_warning.bolus_amount)}U" in h
        assert "content:nc(dp.amount)+'U'" in h
        assert "callback:v=>v.toFixed(1)}" not in h
        assert "width:${d.tir_percent}%" in h


def test_tooltip_tir_den_po_dni_carka_v_cestine_2026_10_30():
    """Zkušebna Z9: tooltip „TIR den po dni“ měl v češtině „TIR 87.0%“ (14×).
    Dnes spadne → po opravě projde (hlídá zdroj; hodnota beze změny)."""
    from pathlib import Path

    src = Path(rh.__file__).read_text(encoding="utf-8")
    assert 'title="{_dd_label}: TIR {_cislo_cz_raw_be4(_tp)}%"' in src
    assert 'title="{_dd_label}: TIR {_tp}%"' not in src
