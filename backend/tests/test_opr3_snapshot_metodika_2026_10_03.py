"""⭐ OPR-3 N3-REP-1 (3. 10. 2026; NOC-REP-10): tabulka „Trend metrik mezi
reporty" — šipka jen mezi snapshoty se STEJNOU metodikou výpočtu procent,
TDD bez hodnocení.

Od backendu 1.36.0 (2. 10. 2026, B21.1) se procenta počítají z ČASU se
senzorem, dřív z POČTU čtení ⇒ šipka přes tuto změnu by lékaři ukázala
„zlepšení / zhoršení", které je jen jiný výpočet.

Dnes spadne:
  * snímek 1. 10. TIR mezinárodní 70,0 × 4. 10. 75,0 ⇒ dnes zelená „↑+5.0"
    → nově „— (jina metodika)" bez delty;
  * snímek 2. 10. bez klíče `metodika` ⇒ dnes šipka k sousedům → nově žádná;
  * snímek s klíčem `metodika` přebije datum;
  * TDD 38 → 42 ⇒ dnes červená → nově šedá;
  * payload nese `metodika = 2`.
Pojistka: 3. 10. × 4. 10. ⇒ šipka zůstává. Anglicky bez češtiny. Bez DB.
"""
from __future__ import annotations

from datetime import date
from types import SimpleNamespace

from routers import export_report as er
from routers import report_html as rh
from utils.i18n import localize_report_html


def _snap(d: date, metrics: dict, period_days: int = 30):
    return SimpleNamespace(generated_at=d, metrics=metrics, period_days=period_days)


def _radky(html: str) -> list[str]:
    return html.split("<tr>")[2:]  # [0] před tabulkou, [1] hlavička


def test_model_1_10_a_4_10_jina_metodika_2026_10_03():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 10, 1), {"tir_std_pct": 70.0}),
        _snap(date(2026, 10, 4), {"tir_std_pct": 75.0}),
    ])
    druhy = _radky(html)[1]
    assert "— (jiná metodika)" in druhy
    assert "+5.0" not in druhy


def test_3_10_a_4_10_sipka_zustava_2026_10_03():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 10, 3), {"tir_std_pct": 70.0}),
        _snap(date(2026, 10, 4), {"tir_std_pct": 75.0}),
    ])
    druhy = _radky(html)[1]
    assert "+5,0" in druhy and "jiná metodika" not in druhy


def test_snimek_2_10_bez_metodiky_bez_sipky_2026_10_03():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 10, 1), {"tir_std_pct": 70.0, "gmi_pct": 7.0}),
        _snap(date(2026, 10, 2), {"tir_std_pct": 72.0, "gmi_pct": 7.2}),
        _snap(date(2026, 10, 3), {"tir_std_pct": 75.0, "gmi_pct": 7.4}),
    ])
    r = _radky(html)
    for radek in r[1:]:
        assert "+2.0" not in radek and "+3.0" not in radek
        assert "jiná metodika" in radek


def test_klic_metodika_prebije_datum_2026_10_03():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 10, 2), {"tir_std_pct": 70.0, "metodika": 2}),
        _snap(date(2026, 10, 4), {"tir_std_pct": 75.0, "metodika": 2}),
    ])
    assert "+5,0" in _radky(html)[1]


def test_tdd_seda_sipka_bez_hodnoceni_2026_10_03():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 10, 3), {"tdd": 38.0}),
        _snap(date(2026, 10, 4), {"tdd": 42.0}),
    ])
    druhy = _radky(html)[1]
    assert "+4,0" in druhy
    assert "#C62828" not in druhy


def test_anglicky_bez_cestiny_2026_10_03():
    html = rh._build_snapshot_trend_section([
        _snap(date(2026, 10, 1), {"tir_std_pct": 70.0}),
        _snap(date(2026, 10, 4), {"tir_std_pct": 75.0}),
    ])
    out = localize_report_html(html, "en")
    for cz in ("jiná metodika", "pocitaji", "snimky", "bez hodnocení"):
        assert cz not in out, cz
    assert "different method" in out


def test_payload_nese_metodiku_2026_10_03():
    cgm = SimpleNamespace(
        tir_percent=70.0, titr_percent=40.0, tbr1_percent=2.0, tbr2_percent=0.3,
        tar1_percent=20.0, tar2_percent=5.0, gmi_percent=6.9, cv_percent=33.0,
        avg_glucose=8.0, gri=30.0, sensor_active_percent=95.0,
    )
    m = er.snapshot_metrics_payload(cgm, SimpleNamespace(avg_tdd=40.0), {})
    assert m["metodika"] == 2 == er.SNAPSHOT_METODIKA
