"""⭐ BE-4 dotažení (Zkušebna Z7, 29. 10. 2026) — český report ještě měl tečku.

Z7 našla na skutečném renderu zkušebny (data, která syntetický render
``test_report_cs_bez_desetinne_tecky_2026_10_29`` nemá):
  * tabulka „Trend metrik mezi reporty“: hodnoty buněk „71.4“, „8.68“ (šipka
    vedle už „↑+12,8“);
  * AGP v dokumentaci: „Medián: 7.7 mmol/L | IQR: 6.7–8.8“;
  * srovnání období: „TDD ⬇ -3.1U“.
Dnes spadne → po opravě projde. Jen FORMÁT: hodnota a zaokrouhlení beze změny,
anglický report dál s tečkou.
"""
from __future__ import annotations

import inspect
from datetime import date
from types import SimpleNamespace

from routers import report_html as rh


def _snap(d: date, metrics: dict, period_days: int = 30):
    return SimpleNamespace(generated_at=d, metrics=metrics, period_days=period_days)


_SNAPY = [
    _snap(date(2026, 10, 3), {"tir_std_pct": 58.6, "gmi_pct": 7.1, "cv_pct": 33.5,
                              "mean_glucose": 8.68, "tdd": 39.9, "sensor_active_pct": 84.2}),
    _snap(date(2026, 10, 4), {"tir_std_pct": 71.4, "gmi_pct": 6.7, "cv_pct": 27.7,
                              "mean_glucose": 7.85, "tdd": 38.3, "sensor_active_pct": 92.0}),
]


def _tabulka(html: str) -> str:
    return html[html.index("<tbody>"):]


def test_trend_metrik_cesky_carka_2026_10_29():
    tok = rh._DESETINNA_CARKA_D89.set(True)
    try:
        t = _tabulka(rh._build_snapshot_trend_section(_SNAPY))
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
    for cislo in ("71,4", "8,68", "7,85", "33,5", "39,9", "27,7"):
        assert cislo in t, cislo
    for cislo in ("71.4", "8.68", "7.85", "33.5", "39.9", "27.7"):
        assert cislo not in t, cislo


def test_trend_metrik_anglicky_dal_tecka_2026_10_29():
    tok = rh._DESETINNA_CARKA_D89.set(False)
    try:
        t = _tabulka(rh._build_snapshot_trend_section(_SNAPY))
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
    assert "71.4" in t and "8.68" in t and "71,4" not in t


def test_agp_a_tdd_cesky_carka_ve_zdroji_2026_10_29():
    """AGP medián / IQR a TDD ve srovnání období jdou přes převod čárky."""
    zdroj = inspect.getsource(rh)
    assert "Medi\\xe1n: {_med_avg}" not in zdroj
    assert "Medi\\xe1n: {_cislo_cz_raw_be4(_med_avg)}" in zdroj
    assert "IQR: {_cislo_cz_raw_be4(_p25_avg)}\\u2013{_cislo_cz_raw_be4(_p75_avg)}" in zdroj
    i = zdroj.index('_pd_tdd, _ = _diff_delta(')
    assert "cz_cislo=True" in zdroj[i:i + 200]


def test_raw_be4_hodnota_beze_zmeny_2026_10_29():
    tok = rh._DESETINNA_CARKA_D89.set(True)
    try:
        assert rh._cislo_cz_raw_be4(7.7) == "7,7"
        assert rh._cislo_cz_raw_be4(0) == "0"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
    tok = rh._DESETINNA_CARKA_D89.set(False)
    try:
        assert rh._cislo_cz_raw_be4(7.7) == "7.7"
    finally:
        rh._DESETINNA_CARKA_D89.reset(tok)
