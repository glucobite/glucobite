"""REFACTOR 2026-06: Zachranna sit unit testu pro sdileny modul
services/glucose_stats.py (cisté klinicke vypocty CGM statistik).

Vsechna ocekavani jsou RUCNE SPOCITANA (viz komentare u testu) — testy
fixuji chovani PRED extrakci z routers/export_report.py +
routers/statistics.py, aby refaktor nemohl zmenit cisla v reportu.

Testy NEVYZADUJI PostgreSQL — setup_schema fixture z conftest.py je
prepsana no-op verzi (stejny vzor jako tests/test_audit_fixes_2026_06.py).

Pokryva:
  - GMI (Bergenstal 2018) + konverze mmol/L <-> mg/dL a % <-> mmol/mol
  - TIR / TBR1 / TBR2 / TAR1 / TAR2 / TITR vc. hranicnich hodnot
    (3.0 / 3.9 / 10.0 / 13.9)
  - mean / SD (vyberova, n-1) / CV
  - GRI (Klonoff 2022) — slozky vzorce, cap 100, zony
  - LBGI / HBGI (Kovatchev) — OPRAVENY jmenovatel = celkove N
  - CONGA(n) (McDonnell 2005)
  - AGP percentily (linearni interpolace, 5min sloty, median/IQR/10-90)
  - TDD agregace (utils/insulin_types.py): lokalni Prague datum,
    invariant avg <= max(denni)
"""
import math
import statistics as pystats
from datetime import date, datetime, timezone
from types import SimpleNamespace

import pytest

from services import glucose_stats as gs
from utils.insulin_types import avg_tdd_from_daily, daily_tdd_local


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


# ═════════════════════════════════════════════════════════════════════════════
# Konverze jednotek
# ═════════════════════════════════════════════════════════════════════════════

def test_mmol_mgdl_roundtrip():
    # 5.5 mmol/L * 18.0 = 99.0 mg/dL (jedna konstanta, majitel 27. 10. 2026)
    assert gs.mmol_to_mgdl(5.5) == pytest.approx(99.0, abs=1e-6)
    assert gs.mgdl_to_mmol(99.0) == pytest.approx(5.5, abs=1e-9)
    # roundtrip
    assert gs.mgdl_to_mmol(gs.mmol_to_mgdl(7.3)) == pytest.approx(7.3, abs=1e-12)


# ═════════════════════════════════════════════════════════════════════════════
# GMI (Bergenstal 2018): GMI(%) = 3.31 + 0.02392 × mean(mg/dL)
# ═════════════════════════════════════════════════════════════════════════════

def test_gmi_from_mean_7_mmol():
    """mean 7.0 mmol/L = 126.0 mg/dL (jedna konstanta 18.0, majitel 27. 10. 2026)
    → GMI = 3.31 + 0.02392×126 = 6.32392 %."""
    assert gs.gmi_percent(7.0) == pytest.approx(6.32392, abs=1e-4)
    # zaokrouhleni jako v reportu (1 des. misto)
    assert round(gs.gmi_percent(7.0), 1) == 6.3


def test_gmi_from_126_mgdl_exact():
    """Referencni hodnota ze zadani: 126 mg/dL → 3.31 + 0.02392×126 = 6.32392."""
    mean_mmol = gs.mgdl_to_mmol(126.0)
    assert gs.gmi_percent(mean_mmol) == pytest.approx(6.32392, abs=1e-5)


def test_gmi_percent_to_mmolmol():
    """IFCC konverze: (GMI% − 2.15) × 10.929.
    (6.32392 − 2.15) × 10.929 = 4.17392 × 10.929 = 45.61677 mmol/mol."""
    gmi = gs.gmi_percent(7.0)
    assert gs.gmi_percent_to_mmolmol(gmi) == pytest.approx(45.61677, abs=1e-3)
    # cesta reportu: nejdriv zaokrouhlene GMI na 1 dp (6.3) → 45.355 → round 0 = 45
    assert round(gs.gmi_percent_to_mmolmol(6.3), 0) == 45


# ═════════════════════════════════════════════════════════════════════════════
# TIR / TBR / TAR pasma (ATTD 2019) — vc. hranic 3.0 / 3.9 / 10.0 / 13.9
# ═════════════════════════════════════════════════════════════════════════════

# 10 hodnot, kazda 10 % → rucne:
#   <3.0 (TBR2):       2.9                          → 10 %
#   <3.9 (TBR1 kumul): 2.9, 3.0                     → 20 %  (3.0 NENI TBR2!)
#   3.9–10.0 (TIR):    3.9, 5.0, 6.0, 7.8, 10.0     → 50 %  (3.9 a 10.0 V pasmu)
#   >10.0 (TAR1):      10.1, 13.9, 14.0             → 30 %  (13.9 jeste TAR1)
#   >13.9 (TAR2):      14.0                          → 10 %
#   3.9–7.8 (TITR):    3.9, 5.0, 6.0, 7.8           → 40 %
BAND_VALUES = [2.9, 3.0, 3.9, 5.0, 6.0, 7.8, 10.0, 10.1, 13.9, 14.0]


def test_band_percentages_hand_computed():
    b = gs.glucose_band_percentages(BAND_VALUES)
    assert b["tbr2"] == pytest.approx(10.0)
    assert b["tbr1"] == pytest.approx(20.0)
    assert b["tir"] == pytest.approx(50.0)
    assert b["tar1"] == pytest.approx(30.0)
    assert b["tar2"] == pytest.approx(10.0)
    assert b["titr"] == pytest.approx(40.0)


def test_band_boundaries():
    """Hranicni hodnoty: 3.9 a 10.0 patri do TIR, 3.0 do TBR1 (ne TBR2),
    13.9 do TAR1 (ne TAR2)."""
    assert gs.glucose_band_percentages([3.9])["tir"] == pytest.approx(100.0)
    assert gs.glucose_band_percentages([3.9])["tbr1"] == pytest.approx(0.0)
    assert gs.glucose_band_percentages([10.0])["tir"] == pytest.approx(100.0)
    assert gs.glucose_band_percentages([10.0])["tar1"] == pytest.approx(0.0)
    assert gs.glucose_band_percentages([3.0])["tbr1"] == pytest.approx(100.0)
    assert gs.glucose_band_percentages([3.0])["tbr2"] == pytest.approx(0.0)
    assert gs.glucose_band_percentages([13.9])["tar1"] == pytest.approx(100.0)
    assert gs.glucose_band_percentages([13.9])["tar2"] == pytest.approx(0.0)


def test_bands_sum_to_100():
    """TBR1 + TIR + TAR1 = 100 % — ale POUZE u vychoziho cile (tir_low 3,9)."""
    b = gs.glucose_band_percentages(BAND_VALUES)
    assert b["tbr1"] + b["tir"] + b["tar1"] == pytest.approx(100.0)
    # Pri vychozim cili je "pod cilem" totez cislo jako klinicke TBR1.
    assert b["below_target"] == pytest.approx(b["tbr1"])


# ── 2026-08-27: rozklad dle prahu PACIENTA (below_target) ────────────────────
#
# NALEZ: hodinky ukazaly "17 % nizko / 88 % v cili / 0 % vysoko" = 105 %.
# Nebyla to chyba vypoctu — TBR1 ma FIXNI prah 3,9, TIR zacina na prahu
# pacienta, a ten mel cil zacinajici pod 3,9. Tri cisla vedle sebe ale kazdy
# cte jako rozdeleni celku. Od te doby je na rozdeleni celku `below_target`.

@pytest.mark.parametrize("tir_low,tir_high", [
    (3.0, 10.0), (3.5, 10.0), (3.9, 10.0), (4.0, 8.0), (4.5, 9.0), (5.0, 7.8),
])
def test_below_target_makes_a_real_partition(tir_low, tir_high):
    """below_target + TIR + TAR1 = presne 100 % pro JAKEKOLI meze pacienta."""
    b = gs.glucose_band_percentages(BAND_VALUES, tir_low=tir_low, tir_high=tir_high)
    assert b["below_target"] + b["tir"] + b["tar1"] == pytest.approx(100.0)


def test_below_target_vs_clinical_tbr_when_target_starts_under_39():
    """Cil 3,5–10,0: hodnoty 3,5–3,9 jsou V CILI, ale zaroven klinicky nizke.

    Presne tady vznikal soucet nad 100 % — a proto se obe cisla NESMI
    zobrazit v jedne trojici.
    """
    vals = [3.1, 3.6, 3.8, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0, 12.0]
    b = gs.glucose_band_percentages(vals, tir_low=3.5, tir_high=10.0)
    assert b["tbr1"] == pytest.approx(30.0)          # < 3,9 (klinicky)
    assert b["below_target"] == pytest.approx(10.0)  # < 3,5 (cil pacienta)
    assert b["tir"] == pytest.approx(80.0)
    assert b["tar1"] == pytest.approx(10.0)
    # stara trojice: 120 %  /  nova trojice: 100 %
    assert b["tbr1"] + b["tir"] + b["tar1"] == pytest.approx(120.0)
    assert b["below_target"] + b["tir"] + b["tar1"] == pytest.approx(100.0)


def test_below_target_vs_clinical_tbr_when_target_starts_above_39():
    """Cil 4,5–9,0: hodnoty 3,9–4,5 nejsou ani v cili, ani klinicky nizke —
    ve stare trojici v souctu CHYBELY (dira), v rozkladu uz ne."""
    vals = [3.5, 4.2, 4.2, 6.0, 6.0, 6.0, 6.0, 6.0, 6.0, 12.0]
    b = gs.glucose_band_percentages(vals, tir_low=4.5, tir_high=9.0)
    assert b["tbr1"] == pytest.approx(10.0)          # < 3,9
    assert b["below_target"] == pytest.approx(30.0)  # < 4,5
    assert b["tbr1"] + b["tir"] + b["tar1"] == pytest.approx(80.0)
    assert b["below_target"] + b["tir"] + b["tar1"] == pytest.approx(100.0)


def test_band_custom_target_range():
    """M217: TIR/TAR1 respektuji pacientske meze, TBR/TAR2/TITR zustavaji fixni."""
    b = gs.glucose_band_percentages(BAND_VALUES, tir_low=4.0, tir_high=8.0)
    # TIR 4.0–8.0: 5.0, 6.0, 7.8 → 30 %; TAR1 >8.0: 10.0, 10.1, 13.9, 14.0 → 40 %
    assert b["tir"] == pytest.approx(30.0)
    assert b["tar1"] == pytest.approx(40.0)
    # fixni pasma se nemeni
    assert b["tbr1"] == pytest.approx(20.0)
    assert b["tar2"] == pytest.approx(10.0)


def test_bands_empty_input():
    b = gs.glucose_band_percentages([])
    assert all(v == 0.0 for v in b.values())


# ═════════════════════════════════════════════════════════════════════════════
# mean / SD / CV
# ═════════════════════════════════════════════════════════════════════════════

def test_mean_sd_cv_hand_computed():
    """[4, 6, 8]: mean = 6.0; vyberova SD (n-1) = sqrt(((−2)²+0²+2²)/2)
    = sqrt(4) = 2.0; CV = 2/6×100 = 33.3333 %."""
    mean, sd, cv = gs.mean_sd_cv([4.0, 6.0, 8.0])
    assert mean == pytest.approx(6.0)
    assert sd == pytest.approx(2.0)
    assert cv == pytest.approx(33.33333, abs=1e-4)


def test_mean_sd_cv_single_value_and_empty():
    mean, sd, cv = gs.mean_sd_cv([5.0])
    assert (mean, sd, cv) == (5.0, 0.0, 0.0)
    assert gs.mean_sd_cv([]) == (0.0, 0.0, 0.0)


def test_mean_sd_cv_matches_stdlib_sample_sd():
    """SD musi byt vyberova (statistics.stdev, n-1) — stejne jako hlavni
    report (export_report.get_report_data) a /statistics/cgm-stats."""
    vals = [5.1, 6.7, 4.2, 9.9, 12.3, 3.4, 7.7]
    _, sd, _ = gs.mean_sd_cv(vals)
    assert sd == pytest.approx(pystats.stdev(vals), abs=1e-12)


# ═════════════════════════════════════════════════════════════════════════════
# GRI (Klonoff 2022): 3.0×VLow + 2.4×Low + 1.6×VHigh + 0.8×High, cap 100
# ═════════════════════════════════════════════════════════════════════════════

def test_gri_components_hand_computed():
    """tbr1=20, tbr2=10, tar1=30, tar2=10:
    VLow=10, Low=20−10=10, VHigh=10, High=30−10=20
    GRI = 3.0×10 + 2.4×10 + 1.6×10 + 0.8×20 = 30+24+16+16 = 86.0"""
    gri = gs.glycemia_risk_index(tbr1_pct=20.0, tbr2_pct=10.0,
                                 tar1_pct=30.0, tar2_pct=10.0)
    assert gri == pytest.approx(86.0)


def test_gri_zero_and_cap():
    assert gs.glycemia_risk_index(0, 0, 0, 0) == 0.0
    # vlow=40 → 3.0×40 = 120 → cap na 100
    assert gs.glycemia_risk_index(tbr1_pct=40.0, tbr2_pct=40.0,
                                  tar1_pct=0.0, tar2_pct=0.0) == 100.0


def test_gri_hypo_weighted_more_than_hyper():
    """Klonoff: hypo slozka vazena vic nez hyper (3.0/2.4 vs 1.6/0.8)."""
    hypo = gs.glycemia_risk_index(tbr1_pct=10.0, tbr2_pct=0.0,
                                  tar1_pct=0.0, tar2_pct=0.0)   # 2.4×10 = 24
    hyper = gs.glycemia_risk_index(tbr1_pct=0.0, tbr2_pct=0.0,
                                   tar1_pct=10.0, tar2_pct=0.0)  # 0.8×10 = 8
    assert hypo == pytest.approx(24.0)
    assert hyper == pytest.approx(8.0)
    assert hypo > hyper


def test_gri_zones():
    assert gs.gri_zone(0.0) == "green"
    assert gs.gri_zone(20.0) == "green"      # hranice vcetne
    assert gs.gri_zone(20.1) == "yellow"
    assert gs.gri_zone(40.0) == "yellow"
    assert gs.gri_zone(40.1) == "orange"
    assert gs.gri_zone(60.0) == "orange"
    assert gs.gri_zone(60.1) == "red"
    assert gs.gri_zone(80.0) == "red"
    assert gs.gri_zone(80.1) == "dark_red"
    assert gs.gri_zone(100.0) == "dark_red"


# ═════════════════════════════════════════════════════════════════════════════
# LBGI / HBGI (Kovatchev 1998) — KRITICKE: jmenovatel = CELKOVE N
# ═════════════════════════════════════════════════════════════════════════════

def _kovatchev_r(bg_mmol: float) -> tuple:
    """Referencni vypocet rizika jednoho cteni (mirror vzorce z literatury):
    f = 1.509 × (ln(BG_mg)^1.084 − 5.381); r = 10 × f². Vraci (f, r)."""
    bg_mg = bg_mmol * 18.0  # jedna konstanta (majitel 27. 10. 2026)
    f = 1.509 * ((math.log(bg_mg) ** 1.084) - 5.381)
    return f, 10 * (f ** 2)


def test_lbgi_divides_by_total_n_not_low_count():
    """AUDIT-FIX 2026-06 2.3: 1 nizke cteni (2.0 mmol/L) + 9 vysokych (10.0).
    LBGI = rl(2.0) / 10 (celkove N), NE rl(2.0) / 1 (pocet nizkych).
    rl(2.0) ≈ 44 → opravene LBGI ≈ 4.4; stara chybna verze by dala ≈ 44."""
    values = [2.0] + [10.0] * 9
    lbgi, hbgi = gs.calculate_lbgi_hbgi(values)

    f_low, r_low = _kovatchev_r(2.0)
    f_high, r_high = _kovatchev_r(10.0)
    assert f_low < 0 and f_high > 0  # sanity: 2.0 je low, 10.0 high

    assert lbgi == pytest.approx(round(r_low / 10, 2), abs=1e-9)
    # regrese: stary bug (deleni poctem nizkych) by dal ~10× vic
    assert lbgi < 10.0
    assert lbgi * 10 == pytest.approx(r_low, abs=0.05)


def test_hbgi_divides_by_total_n():
    """Symetricky: 1 vysoke cteni (20.0) + 9 nizko-normalnich (5.0).
    HBGI = rh(20.0) / 10."""
    values = [20.0] + [5.0] * 9
    lbgi, hbgi = gs.calculate_lbgi_hbgi(values)
    _, r_high = _kovatchev_r(20.0)
    assert hbgi == pytest.approx(round(r_high / 10, 2), abs=1e-9)


def test_calculate_lbgi_hbgi_returns_two_tuple_without_adrr():
    """AUDIT-FIX 2026-07 (kap. 3): ADRR z navratu ODSTRANENO — `LBGI + HBGI`
    NENI ADRR (Kovatchev 2006 pocita prumer dennich max LR + max HR).
    Spravne ADRR ma vlastni funkci gs.adrr() — testy v tests/test_adrr.py."""
    values = [2.0, 20.0] + [6.0] * 8
    result = gs.calculate_lbgi_hbgi(values)
    assert len(result) == 2


def test_lbgi_hbgi_empty_and_invalid():
    assert gs.calculate_lbgi_hbgi([]) == (0.0, 0.0)
    # nevalidni (<= 0 mg/dL) cteni se preskakuji → zadne deleni nulou
    assert gs.calculate_lbgi_hbgi([0.0, -1.0]) == (0.0, 0.0)


# ═════════════════════════════════════════════════════════════════════════════
# CONGA(n) (McDonnell 2005)
# ═════════════════════════════════════════════════════════════════════════════

def _hourly_rows(values):
    base = datetime(2026, 6, 1, 0, 0, tzinfo=timezone.utc)
    return [SimpleNamespace(timestamp=base.replace(hour=i), value=v)
            for i, v in enumerate(values)]


def test_conga1_alternating_values():
    """13 hodinovych cteni stridave 5/7 → 12 rozdilu G(t)−G(t−60min)
    stridave +2/−2 → CONGA(1) = vyberova SD([2,−2]×6) = sqrt(48/11) ≈ 2.089."""
    rows = _hourly_rows([5.0, 7.0] * 6 + [5.0])  # 13 hodnot
    res = gs.conga(rows, 1)
    expected = round(pystats.stdev([2.0, -2.0] * 6), 3)  # 2.089
    assert res["n_pairs"] == 12
    assert res["conga_value"] == pytest.approx(expected, abs=1e-9)
    assert res["conga_value"] == pytest.approx(2.089, abs=0.001)


def test_conga_constant_signal_is_zero():
    rows = _hourly_rows([6.0] * 13)
    res = gs.conga(rows, 1)
    assert res["conga_value"] == pytest.approx(0.0)


def test_conga_insufficient_pairs_returns_none():
    """< 10 paru → conga_value None (stejne jako puvodni _calc_conga)."""
    rows = _hourly_rows([5.0, 7.0, 5.0, 7.0, 5.0])  # jen 4 pary
    res = gs.conga(rows, 1)
    assert res["conga_value"] is None
    assert res["n_pairs"] == 4


# ═════════════════════════════════════════════════════════════════════════════
# AGP percentily (medián, IQR 25–75, okraje) — 5min sloty
# ═════════════════════════════════════════════════════════════════════════════

def test_percentile_linear_hand_computed():
    """Linearni interpolace na idx = p/100 × (n−1):
    [1,2,3,4] p50 → idx 1.5 → 2.5; [1..10] p10 → idx 0.9 → 1.9; p90 → 9.1."""
    assert gs.percentile_linear([1.0, 2.0, 3.0, 4.0], 50) == pytest.approx(2.5)
    ten = [float(i) for i in range(1, 11)]
    assert gs.percentile_linear(ten, 10) == pytest.approx(1.9)
    assert gs.percentile_linear(ten, 90) == pytest.approx(9.1)
    assert gs.percentile_linear(ten, 0) == pytest.approx(1.0)
    assert gs.percentile_linear(ten, 100) == pytest.approx(10.0)


def _agp_rows():
    """5 cteni v bloku 0 (00:00–00:04, hodnoty 4–8) + 1 osamocene cteni
    v bloku 12 (01:00) — to se musi preskocit (min 2 cteni na blok)."""
    rows = [SimpleNamespace(timestamp=datetime(2026, 6, 1, 0, m, tzinfo=timezone.utc),
                            value=float(4 + m)) for m in range(5)]
    rows.append(SimpleNamespace(
        timestamp=datetime(2026, 6, 1, 1, 0, tzinfo=timezone.utc), value=9.9))
    return rows


def test_agp_percentiles_hand_computed():
    """Blok 0: sorted [4,5,6,7,8], n=5:
    p5: idx 0.2 → 4.2 | p25: idx 1.0 → 5.0 | p50 (median): 6.0 |
    p75: idx 3.0 → 7.0 | p95: idx 3.8 → 7.8. Blok 12 (1 cteni) vynechan."""
    pts = gs.agp_percentiles(_agp_rows())
    assert len(pts) == 1
    p = pts[0]
    assert p["hour_minute"] == 0.0
    assert p["p5"] == pytest.approx(4.2)
    assert p["p25"] == pytest.approx(5.0)
    assert p["p50"] == pytest.approx(6.0)
    assert p["p75"] == pytest.approx(7.0)
    assert p["p95"] == pytest.approx(7.8)


def test_agp_percentiles_custom_10_90():
    """Parametrizace 10/90 percentilu (zadani AGP: median, IQR, 10/90):
    blok 0 [4..8]: p10 idx 0.4 → 4.4; p90 idx 3.6 → 7.6."""
    pts = gs.agp_percentiles(_agp_rows(), percentiles=(10, 25, 50, 75, 90))
    p = pts[0]
    assert p["p10"] == pytest.approx(4.4)
    assert p["p90"] == pytest.approx(7.6)
    assert p["p50"] == pytest.approx(6.0)


def test_agp_percentiles_empty():
    assert gs.agp_percentiles([]) == []


# ═════════════════════════════════════════════════════════════════════════════
# TDD agregace (utils/insulin_types.py — AUDIT-FIX 2026-06 2.3/2.4)
# ═════════════════════════════════════════════════════════════════════════════

def _dose(ts_utc: datetime, amount: float, ins_type: str):
    return SimpleNamespace(timestamp=ts_utc, amount=amount, insulin_type=ins_type)


def test_daily_tdd_groups_by_prague_local_date():
    """Davka 23:30 LOKALNIHO (Prague, CEST=UTC+2) casu padne do spravneho dne:
    - 2026-06-09 21:30 UTC = 23:30 9. 6. Prague → den 9. 6.
    - 2026-06-09 22:30 UTC = 00:30 10. 6. Prague → den 10. 6.
      (UTC seskupeni by ji CHYBNE dalo do 9. 6. — puvodni bug 2.4)"""
    doses = [
        _dose(datetime(2026, 6, 9, 21, 30, tzinfo=timezone.utc), 5.0, "rapid"),
        _dose(datetime(2026, 6, 9, 22, 30, tzinfo=timezone.utc), 4.0, "rapid"),
        _dose(datetime(2026, 6, 10, 6, 0, tzinfo=timezone.utc), 20.0, "long"),
    ]
    daily = daily_tdd_local(doses)
    assert daily == {date(2026, 6, 9): 5.0, date(2026, 6, 10): 24.0}


def test_daily_tdd_includes_mixed_but_excludes_unknown_types():
    """GB-003: mixed se do TDD pocita cely; nezname texty stale ne."""
    doses = [
        _dose(datetime(2026, 6, 9, 10, 0, tzinfo=timezone.utc), 5.0, "rapid"),
        _dose(datetime(2026, 6, 9, 11, 0, tzinfo=timezone.utc), 99.0, "mixed"),
        _dose(datetime(2026, 6, 9, 12, 0, tzinfo=timezone.utc), 50.0, "nesmysl"),
    ]
    daily = daily_tdd_local(doses)
    assert daily == {date(2026, 6, 9): 104.0}


def test_avg_tdd_leq_max_daily_invariant():
    """Invariant z auditu 2.4: prumer NEMUZE prekrocit max denni hodnotu
    (oprava bugu 'prumer 29,6 U/den > max den 25,3 U')."""
    doses = [
        _dose(datetime(2026, 6, 8, 8, 0, tzinfo=timezone.utc), 30.0, "rapid"),
        _dose(datetime(2026, 6, 9, 8, 0, tzinfo=timezone.utc), 20.0, "rapid"),
        _dose(datetime(2026, 6, 10, 8, 0, tzinfo=timezone.utc), 10.0, "rapid"),
    ]
    daily = daily_tdd_local(doses)
    avg = avg_tdd_from_daily(daily)
    assert avg == pytest.approx(20.0)
    assert avg <= max(daily.values())


def test_avg_tdd_empty():
    assert avg_tdd_from_daily({}) == 0.0
