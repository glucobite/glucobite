"""OPR-1 (2. 10. 2026) — opravy reportu před nasazením, body 3 a 8.

Zadání: ``docs/audit-overeni-2026-10-02/PROMPT-OPRAVY-PRO-AGENTA.md`` (OPR-1),
nálezy ``VYSLEDKY.md`` NOC-REP-01 a NOC-REP-06. Dnes spadne → po opravě projde.

* **Bod 3 (NOC-REP-01):** výpadek dat v epizodách hypo / hyper je odstup
  **> 16 min** (kontrakt v2, ``docs/M0-LIBRE-GAP-SENSITIVITY-v2.md``: historie
  Libre po 15 min má přirozený rozptyl odstupů, p99 15,13 min). Dřív > 15 min
  ⇒ jedno hypo z historie Libre se rozpadlo na několik epizod.
* **Bod 8 (NOC-REP-06):** věta u TIR v tabulce CGM statistik odpovídá zdroji
  [L4-01]: „+10 % TIR ≈ −0,5 % HbA1c" (dřív „Každých 5 % zlepšení = ~0,5 %
  pokles GMI").

Testy NEVYŽADUJÍ PostgreSQL (čisté funkce + render HTML bez DB).
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from locales import cs, en
from services import cgm_epizody


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


T0 = datetime(2026, 9, 1, 0, 0, tzinfo=timezone.utc)


def _r(minuta: float, hodnota: float) -> SimpleNamespace:
    return SimpleNamespace(timestamp=T0 + timedelta(minutes=minuta), value=hodnota)


# ═════════════════════════════════════════════════════════════════════════════
# Bod 3 — výpadek dat > 16 min (NOC-REP-01)
# ═════════════════════════════════════════════════════════════════════════════

def test_libre_historie_po_16_min_je_jedna_epizoda_2026_10_02():
    """5 čtení 3,5 po 16 min, pak 5,0 ⇒ dnes 5 epizod po 15 min → po opravě
    1 epizoda 75 min (každé čtení zastupuje 2 × 7,5 min, B21.1)."""
    rows = ([_r(i * 16, 3.5) for i in range(5)]
            + [_r(64 + i * 16, 5.0) for i in range(1, 6)])
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 1
    assert eps[0]["trvani_min"] == 75.0
    assert eps[0]["konec_pozorovan"] is True


def test_libre_historie_15_min_plus_minus_30_s_je_jedna_epizoda_2026_10_02():
    """Odstupy 15 min ± 30 s (15:30 / 14:30 střídavě) ⇒ dnes 3 epizody → po
    opravě 1."""
    rows = ([_r(i * 15 + (0.5 if i % 2 else 0.0), 3.5) for i in range(5)]
            + [_r(60 + i * 15, 5.0) for i in range(1, 6)])
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 1
    assert eps[0]["konec_pozorovan"] is True


def test_odstup_16_min_1_s_dal_deli_2026_10_02():
    """Hranice: odstup 16 min 1 s = výpadek ⇒ epizoda končí („konec
    nepozorován") a za mezerou začíná nová."""
    mezera = 16 + 1 / 60
    rows = ([_r(-30 + 5 * i, 6.0) for i in range(6)]
            + [_r(5 * i, 3.6) for i in range(4)]                  # 0–15 min
            + [_r(15 + mezera + 5 * i, 3.6) for i in range(4)]    # po mezeře
            + [_r(15 + mezera + 20 + 5 * i, 5.5) for i in range(5)])
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 2
    assert eps[0]["konec_pozorovan"] is False
    assert eps[1]["konec_pozorovan"] is True


def test_konstanty_opr1_bod3_2026_10_02():
    assert cgm_epizody.VYPADEK_MIN == 16.0
    assert cgm_epizody.MIN_TRVANI_MIN == 15.0   # beze změny


# ═════════════════════════════════════════════════════════════════════════════
# Bod 8 — věta u TIR podle zdroje [L4-01] (NOC-REP-06)
# ═════════════════════════════════════════════════════════════════════════════

_KLIC = "report.p3b.time_target_range_every_5_improvement"


def test_veta_tir_v_katalogu_cs_en_2026_10_02():
    assert "+10 % TIR ≈ −0,5 % HbA1c" in cs.REPORT_TEXTS[_KLIC]
    assert "pokles GMI" not in cs.REPORT_TEXTS[_KLIC]
    assert "+10% TIR ≈ −0.5% HbA1c" in en.REPORT_TEXTS[_KLIC]
    assert "decrease in GMI" not in en.REPORT_TEXTS[_KLIC]


def _report(locale: str) -> str:
    from routers import export_report as er
    import routers.report_html as rh
    data = er.ReportDataResponse(
        period_days=14, period_from=T0.isoformat(), period_to=T0.isoformat(),
        generated_at=T0.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=3.0, tar1_percent=22.0,
            below_target_percent=3.0, total_readings=4032, avg_glucose=8.0,
            sd_glucose=2.5, cv_percent=31.0, sensor_active_percent=100.0,
            gmi_percent=6.8, gmi_mmolmol=51.0, titr_percent=48.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced={"user_profile": {"target_low": 3.9, "target_high": 10.0},
                  "tir_std_pct": 75.0},
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_veta_tir_v_reportu_cs_en_2026_10_02():
    h = _report("cs")
    assert "+10 % TIR ≈ −0,5 % HbA1c" in h
    # (Dlaždice TIR má dál „Kazdych 5% zlepseni prokazatelne snizuje riziko
    #  komplikaci" — to zdroj [L4-01] říká, proto se nehlídá.)
    assert "Kazdych 5% zlepseni = ~0,5% pokles GMI" not in h
    assert "pokles GMI" not in h
    e = _report("en")
    assert "+10% TIR ≈ −0.5% HbA1c" in e
    assert "decrease in GMI" not in e and "pokles GMI" not in e
