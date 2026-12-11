"""M320 (Uloha 5.2): report snapshoty — cista logika BEZ DB.

Testy NEVYZADUJI PostgreSQL (no-op setup_schema override):
- snapshot_metrics_payload (export_report): co se uklada do JSONB,
  vynechani None / sentinelu (adrr==0.0, tdd<=0),
- _snap_arrow + _build_snapshot_trend_section (report_html): sipky
  vyvoje a skryti sekce pri <2 snapshotech.

DB-dependent cast (UPSERT + endpoint /statistics/metric-trend) je
v tests/test_report_snapshots_db.py (marker `db`).
"""
from datetime import date
from types import SimpleNamespace

import pytest

from routers.export_report import snapshot_metrics_payload
from routers.report_html import _build_snapshot_trend_section, _snap_arrow


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


# ── helpery ──────────────────────────────────────────────────────────────────
def _fake_cgm(**over):
    base = dict(
        tir_percent=68.2, titr_percent=41.0, tbr1_percent=2.1, tbr2_percent=0.4,
        tar1_percent=24.3, tar2_percent=5.0, gmi_percent=6.9, cv_percent=34.5,
        avg_glucose=8.12, gri=32.4, sensor_active_percent=96.0, total_readings=4000,
    )
    base.update(over)
    return SimpleNamespace(**base)


def _fake_insulin(avg_tdd=38.5):
    return SimpleNamespace(avg_tdd=avg_tdd)


def _snap(d: date, metrics: dict, period_days: int = 14):
    return SimpleNamespace(generated_at=d, metrics=metrics, period_days=period_days)


# ═════════════════════════════════════════════════════════════════════════════
# snapshot_metrics_payload
# ═════════════════════════════════════════════════════════════════════════════

def test_payload_all_metrics_present():
    advanced = {"adrr": 21.7, "user_profile": {"tdd_per_kg": 0.55}}
    m = snapshot_metrics_payload(_fake_cgm(), _fake_insulin(), advanced)
    assert m == {
        "tir_pct": 68.2, "titr_pct": 41.0, "tbr1_pct": 2.1, "tbr2_pct": 0.4,
        "tar1_pct": 24.3, "tar2_pct": 5.0, "gmi_pct": 6.9, "cv_pct": 34.5,
        "mean_glucose": 8.12, "gri": 32.4, "adrr": 21.7,
        "tdd": 38.5, "tdd_per_kg": 0.55, "sensor_active_pct": 96.0,
        "metodika": 2,  # OPR-3 N3-REP-1
    }


def test_payload_adrr_zero_sentinel_omitted():
    """get_report_data_internal uklada advanced['adrr']=0.0 kdyz gs.adrr
    vrati None (nespocitano) — sentinel se do snapshotu NESMI dostat."""
    m = snapshot_metrics_payload(_fake_cgm(), _fake_insulin(), {"adrr": 0.0})
    assert "adrr" not in m


def test_payload_missing_optional_metrics_omitted():
    """Zadny profil (tdd_per_kg), zadny inzulin (tdd=0), zadne advanced —
    chybejici metriky se vynechavaji, CGM metriky zustavaji."""
    m = snapshot_metrics_payload(_fake_cgm(), _fake_insulin(avg_tdd=0), {})
    assert "tdd" not in m
    assert "tdd_per_kg" not in m
    assert "adrr" not in m
    assert m["tir_pct"] == 68.2
    assert m["sensor_active_pct"] == 96.0


def test_payload_advanced_none_safe():
    m = snapshot_metrics_payload(_fake_cgm(), _fake_insulin(), None)
    assert m["tir_pct"] == 68.2
    assert "adrr" not in m


# ═════════════════════════════════════════════════════════════════════════════
# _snap_arrow
# ═════════════════════════════════════════════════════════════════════════════

def test_arrow_no_previous_empty():
    assert _snap_arrow(70.0, None, True) == ""
    assert _snap_arrow(None, 70.0, True) == ""


def test_arrow_below_threshold_right_arrow():
    html = _snap_arrow(70.2, 70.0, True, threshold=0.5)
    assert "&#8594;" in html            # →
    assert "&#8593;" not in html


def test_arrow_improvement_green():
    # TIR vyssi = lepsi → zelena sipka nahoru
    html = _snap_arrow(72.0, 68.0, higher_is_better=True)
    assert "&#8593;" in html            # ↑
    assert "#2E7D32" in html
    assert "+4,0" in html
    # GMI nizsi = lepsi → pokles je zeleny (sipka dolu)
    html2 = _snap_arrow(6.8, 7.2, higher_is_better=False, threshold=0.1)
    assert "&#8595;" in html2           # ↓
    assert "#2E7D32" in html2


def test_arrow_worsening_red():
    html = _snap_arrow(60.0, 68.0, higher_is_better=True)
    assert "&#8595;" in html            # ↓
    assert "#C62828" in html


# ═════════════════════════════════════════════════════════════════════════════
# _build_snapshot_trend_section
# ═════════════════════════════════════════════════════════════════════════════

def test_section_hidden_below_two_snapshots():
    assert _build_snapshot_trend_section([]) == ""
    one = [_snap(date(2026, 6, 1), {"tir_pct": 65.0})]
    assert _build_snapshot_trend_section(one) == ""


def test_section_two_snapshots_table_and_arrow():
    snaps = [
        _snap(date(2026, 6, 1), {"tir_pct": 62.0, "gmi_pct": 7.2, "cv_pct": 38.0,
                                 "mean_glucose": 8.9, "gri": 40.0, "tdd": 40.0,
                                 "sensor_active_pct": 95.0}),
        _snap(date(2026, 7, 1), {"tir_pct": 68.5, "gmi_pct": 7.0, "cv_pct": 35.0,
                                 "mean_glucose": 8.4, "gri": 33.0, "tdd": 38.0,
                                 "sensor_active_pct": 97.0}),
    ]
    html = _build_snapshot_trend_section(snaps)
    assert html != ""
    assert "Trend metrik mezi reporty" in html
    assert "01.06.2026" in html and "01.07.2026" in html
    assert "62,0" in html and "68,5" in html  # BE-4 Z7: čárka
    # B31.3 (2. 10. 2026, M-154): `tir_pct` je TIR za cilem PACIENTA ⇒ bez
    # barvy a bez zelene sipky. Tyhle snapshoty nemaji ulozene meze cile
    # (starsi nez B31.3) ⇒ misto sipky „—"; chybi i `tir_std_pct` ⇒
    # mezinarodni sloupec „nelze hodnotit" (⛔ nikdy zelene).
    # (Drive: zelena sipka nahoru +6.5 — to byl ten nalez.)
    assert "+6,5" not in html
    assert "nelze hodnotit" in html
    assert "#C62828;font-weight:600\">62,0" not in html
    # prvni radek nema srovnani, druhy ma — prave 2 radky tabulky
    assert html.count("<tr><td>") == 2
    assert "(období 14 dní, posledních 2 snapshotu)" in html


def test_section_missing_metric_dash():
    snaps = [
        _snap(date(2026, 6, 1), {"tir_pct": 62.0}),
        _snap(date(2026, 7, 1), {"tir_pct": 68.5}),
    ]
    html = _build_snapshot_trend_section(snaps)
    assert "—" in html                  # chybejici GMI/CV/TDD... jako pomlcka
    assert "68,5" in html
