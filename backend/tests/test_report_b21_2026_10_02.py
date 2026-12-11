"""⭐ B21 (2. 10. 2026, runbook B21, M-105, M-110, M-111, M-116, M-117, M-138):
report — vážení časem, pokrytí senzorem, kolik dat stačí, AGP, nejistota
procent, bez MAGE.

Každý test „dnes spadne → po opravě projde" (modelové situace z runbooku):
  * B21.1 model A: den 16 h Libre po 1 min bez hypa + noc 8 h jen historie po
    15 min, z toho 2 h pod 3,9 ⇒ počtem 0,8 %, časem 8,3 %.
  * B21.1 model B: 76 dní Libre + 14 dní Dexcom ⇒ váha Dexcom úseku 3,6 % ×
    časem 15,6 %. Dexcom po 5 min ⇒ čísla beze změny.
  * B21.2 noc 8 h z 15min historie + den po 1 min ⇒ pokrytí 100 % + „z toho
    33 % času jen z řídkých dat"; den s daty = ≥ 70 % dne; jeden banner.
  * B21.3 jediná noc s hypem 03:00–03:40 ⇒ žádný vzorec (1 noc < 3).
  * B21.4 AGP < 10 dní se nekreslí, 10–13 „orientační", slot jen ze 7 dní,
    sloty 15 min, /agp-data s horní mezí.
  * B21.5 Libre i Dexcom 14 dní ⇒ stejné „± 5,1 bodu" (ne Wilson z čtení).
  * B21.6 MAGE ani „✓ Validováno" nikde.
Bez DB (čisté funkce + `_build_html` + SQLite harness pro /agp-data).
"""
from __future__ import annotations

import asyncio
import inspect
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from locales import cs, en
from routers import export_report as er
from routers import statistics as st
import routers.report_html as rh
from services import glucose_stats as gs
from tests.test_report_en_p3b_2026_09_28 import _czech_hits

UTC = timezone.utc
T0 = datetime(2026, 7, 1, 0, 0, tzinfo=UTC)


def _rada(start: datetime, minut: int, krok: int, hodnota: float) -> list:
    """(čas, hodnota) po ``krok`` minutách v [start, start + minut)."""
    return [(start + timedelta(minutes=m), hodnota) for m in range(0, minut, krok)]


def _model_a() -> list:
    """Den 16 h Libre po 1 min (6,0) + noc 8 h po 15 min, z toho 2 h pod 3,9.

    Historie má čtení uprostřed 15min úseků (00:07:30, 00:22:30 …), aby
    8 nízkých čtení zastupovalo přesně 2 h (00:00–02:00)."""
    pul = timedelta(minutes=7, seconds=30)
    noc = (_rada(T0 + pul, 120, 15, 3.5)
           + _rada(T0 + timedelta(hours=2) + pul, 360, 15, 6.0))
    den = _rada(T0 + timedelta(hours=8), 16 * 60, 1, 6.0)
    return noc + den


# ═════════════════════════════════════════════════════════════════════════════
# B21.1 — vážení časem
# ═════════════════════════════════════════════════════════════════════════════

def test_vahy_casem_stejny_interval_da_dnesni_cisla_2026_10_02():
    """Dexcom po 5 min, 14 dní ⇒ procenta, průměr i SD shodné s vážením počtem
    na 0,1 (okno = celé období, jako report)."""
    hodnoty = [3.5, 4.2, 6.0, 7.8, 9.5, 11.0, 14.5, 5.5, 8.0, 2.9]
    rada = [(T0 + timedelta(minutes=5 * i), hodnoty[i % len(hodnoty)])
            for i in range(14 * 288)]
    casy = [t for t, _v in rada]
    vals = [v for _t, v in rada]
    w = gs.vahy_casem(casy, okno=(T0, T0 + timedelta(days=14)))
    b_pocet = gs.glucose_band_percentages(vals, tir_low=3.8, tir_high=7.8)
    b_cas = gs.glucose_band_percentages(vals, tir_low=3.8, tir_high=7.8, vahy=w)
    for k in b_pocet:
        assert round(b_cas[k], 1) == round(b_pocet[k], 1), k
    m0, sd0, cv0 = gs.mean_sd_cv(vals)
    m1, sd1, cv1 = gs.mean_sd_cv(vals, vahy=w)
    assert round(m1, 1) == round(m0, 1)
    assert round(sd1, 1) == round(sd0, 1)
    assert round(cv1, 1) == round(cv0, 1)


def test_sd_vazena_pri_stejnych_vahach_je_presne_vyberova_2026_10_02():
    vals = [4.0, 6.0, 8.0, 5.5, 12.0]
    m, sd, cv = gs.mean_sd_cv(vals, vahy=[5.0] * 5)
    assert (m, sd, cv) == pytest.approx(gs.mean_sd_cv(vals), rel=1e-12)


def test_vahy_casem_libre_den_a_ridka_noc_2026_10_02():
    """Model A: dnes (počtem) 0,8 % pod 3,9, nově (časem) 8,3 %."""
    rada = _model_a()
    vals = [v for _t, v in rada]
    w = gs.vahy_casem([t for t, _v in rada], okno=(T0, T0 + timedelta(days=1)))
    assert round(gs.glucose_band_percentages(vals)["tbr1"], 1) == 0.8
    assert round(gs.glucose_band_percentages(vals, vahy=w)["tbr1"], 1) == 8.3


def test_vahy_casem_mezera_nad_15_min_je_chybejici_data_2026_10_02():
    """Dvě čtení hodinu od sebe zastupují 2 × 15 min — zbylých 30 min chybí."""
    casy = [T0, T0 + timedelta(hours=1)]
    assert gs.vahy_casem(casy) == [15.0, 15.0]
    # sousedi po 10 min ⇒ 5 min na každou stranu
    assert gs.vahy_casem([T0, T0 + timedelta(minutes=10)]) == [12.5, 12.5]
    pokryto, _r = gs.pokryti_casem(casy, okno=(T0, T0 + timedelta(hours=1)))
    assert pokryto == pytest.approx(15.0)  # 0 + 7,5 a 7,5 + 0 (oříznuto oknem)


def test_vahy_casem_duplicitni_cas_se_pocita_jednou_2026_10_02():
    w = gs.vahy_casem([T0 + timedelta(minutes=5), T0, T0 + timedelta(minutes=5)])
    # pořadí vstupu zachováno; volné hrany 7,5 min + polovina odstupu 2,5 min;
    # duplicitní čas má váhu 0
    assert w == [10.0, 10.0, 0.0]
    b = gs.glucose_band_percentages([3.0, 6.0, 3.0], vahy=w)
    assert b["tbr1"] == pytest.approx(50.0)  # dřív (počtem) 66,7 %


def test_vahy_casem_dva_senzory_se_nescitaji_2026_10_02():
    """Model B: 76 dní Libre (1 min) + 14 dní Dexcom (5 min) PO SOBĚ (po výběru
    jednoho senzoru na úsek) ⇒ váha Dexcom úseku počtem 3,6 %, časem 15,6 %.
    A report počítá váhy z `cgm_rows` až po `CGM_SENSOR_ONLY` (segmenty)."""
    libre = [T0 + timedelta(minutes=m) for m in range(0, 76 * 1440, 1)]
    t_dex = T0 + timedelta(days=76)
    dex = [t_dex + timedelta(minutes=m) for m in range(0, 14 * 1440, 5)]
    vals = [6.0] * len(libre) + [3.5] * len(dex)
    w = gs.vahy_casem(libre + dex, okno=(T0, T0 + timedelta(days=90)))
    assert round(gs.glucose_band_percentages(vals)["tbr1"], 1) == 3.6
    assert round(gs.glucose_band_percentages(vals, vahy=w)["tbr1"], 1) == 15.6
    src = inspect.getsource(er._build_report_data_core)
    i_sel = src.index("*CGM_SENSOR_ONLY)")
    i_w = src.index("_vahy_rd = gs.vahy_casem([row.timestamp for row in cgm_rows]")
    assert i_sel < i_w, "váhy se musí počítat až z čtení po výběru senzoru"


def test_cgm_stats_vazi_casem_jako_report_2026_10_02(monkeypatch):
    """/statistics/cgm-stats nad modelem A ⇒ 8,3 % pod 3,9 (dřív 0,8 %)."""
    rows = [SimpleNamespace(timestamp=t, value=v) for t, v in _model_a()]
    konec = rows[-1].timestamp + timedelta(minutes=1)

    class _Dt(datetime):
        @classmethod
        def now(cls, tz=None):
            return konec

    async def _targets(db, uid):
        return 3.9, 10.0

    async def _radky(db, uid, since, until, days):
        return rows, []

    monkeypatch.setattr(st, "datetime", _Dt)
    monkeypatch.setattr(st, "_resolve_user_targets", _targets)
    monkeypatch.setattr(st, "_cgm_radky_pro_statistiky", _radky)
    r = asyncio.run(st.get_cgm_stats(days=1, current_user=SimpleNamespace(id=1), db=None))
    assert r.tbr1_percent == 8.3


def test_bloky_noc_den_vazene_casem_2026_10_02():
    """Blok Noc 22–06 Praha nad modelem A (UTC 00:00 = 02:00 Praha v létě):
    22:00–02:00 minutové Libre (4 h, 6,0) + 02:00–06:00 15min historie (4 h,
    z toho 2 h pod 3,9) ⇒ časem 25 %, počtem jen 8 / 256 = 3,1 %."""
    rows = [SimpleNamespace(timestamp=t, value=v) for t, v in _model_a()]
    noc = er._calc_block_stats(rows, 22, 6)
    assert noc["tbr1_percent"] == pytest.approx(25.0, abs=0.5)
    den = er._calc_block_stats(rows, 6, 22)
    # den 06:00–22:00 Praha: 4 h historie po 15 min (6,0) + Libre 1 min ⇒ 0 %
    assert den["tbr1_percent"] == 0.0


# ═════════════════════════════════════════════════════════════════════════════
# B21.2 — pokrytí časem, den s daty, jeden banner
# ═════════════════════════════════════════════════════════════════════════════

def test_pokryti_ridka_noc_je_pokryta_a_hlasi_ridka_data_2026_10_02():
    """Model: noc 8 h jen z 15min historie, den po 1 min ⇒ dřív noc 6,7 %,
    celý den 68,9 %; nově 100 % + „z toho 33 % času jen z řídkých dat"."""
    casy = [t for t, _v in _model_a()]
    cov = er._calculate_cgm_coverage(casy, 1, window=(T0, T0 + timedelta(days=1)))
    assert cov["coverage_pct"] == pytest.approx(100.0, abs=0.6)
    assert cov["sparse_pct"] == pytest.approx(33.3, abs=0.6)


def test_den_s_daty_70_procent_2026_10_02():
    """3 dny: plný (Dexcom 24 h), 75 % dne, 60 % dne ⇒ 2 dny s daty."""
    tz = er.REPORT_TZ
    d0 = datetime(2026, 7, 1, tzinfo=tz)
    ts = [d0 + timedelta(minutes=m) for m in range(0, 1440, 5)]
    ts += [d0 + timedelta(days=1, minutes=m) for m in range(0, int(1440 * 0.75), 5)]
    ts += [d0 + timedelta(days=2, minutes=m) for m in range(0, int(1440 * 0.60), 5)]
    ts = [t.astimezone(UTC) for t in ts]
    od = d0.astimezone(UTC)
    do = (d0 + timedelta(days=3)).astimezone(UTC)
    assert er._dny_s_daty(ts, od, do) == 2


def _data(*, days_with_data=14, coverage=95.0, sparse=None, period_days=14,
          adv_extra=None, valid_days=14):
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 70.0}
    adv.update(adv_extra or {})
    return er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=70.0, tbr1_percent=4.0, tbr2_percent=0.5, tar1_percent=26.0,
            tar2_percent=3.0, below_target_percent=4.0, total_readings=4032,
            avg_glucose=7.5, sensor_active_percent=coverage, gmi_percent=6.6,
            sparse_time_percent=sparse),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(period_days=period_days, valid_days=valid_days,
                                     days_with_data=days_with_data),
        advanced=adv,
    )


def _render(data, agp=None, locale="cs") -> str:
    return rh._build_html(data, agp or [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


_BANNER = "Mezinárodní doporučení: aspoň 14 dní s &#8805;&#160;70&#160;% dat; při 80&#8211;100&#160;% dat stačí 10 dní"


def test_banner_14_dni_jednotny_2026_10_02():
    # 14 dní s daty ⇒ žádný banner
    assert _BANNER not in _render(_data(days_with_data=14))
    # 12 dní při 85 % pokrytí ⇒ stačí (10 dní při 80–100 %)
    assert _BANNER not in _render(_data(days_with_data=12, coverage=85.0))
    # 12 dní při 75 % ⇒ banner s počtem dní
    h = _render(_data(days_with_data=12, coverage=75.0))
    assert _BANNER in h and "12 dní s &#8805;70&#160;% dat" in h
    # 7denní období: jen JEDEN banner (dřívější oranžový „alespon 10 dni" pryč)
    h7 = _render(_data(days_with_data=7, period_days=7, valid_days=7))
    assert h7.count(_BANNER) == 1
    assert "doporučujeme alespoň 10 dní dat" not in h7
    assert "(doporučeno >= 14)" not in h7


def test_ridka_data_v_reportu_2026_10_02():
    h = _render(_data(sparse=33.3))
    assert "Z toho čas jen z řídkých dat (čtení po 10 a více min): 33 %" in h
    assert "jen z řídkých dat" not in _render(_data(sparse=0.0))


# ═════════════════════════════════════════════════════════════════════════════
# B21.3 — kolik dat stačí na „vzorec"
# ═════════════════════════════════════════════════════════════════════════════

def _dny_dexcom(n_dni: int, hypo_noci: int) -> list:
    """``n_dni`` dní Dexcom po 5 min (6,0); v prvních ``hypo_noci`` nocích
    hypo 03:00–03:40 místního času (3,2)."""
    tz = er.REPORT_TZ
    out = []
    for d in range(n_dni):
        zac = datetime(2026, 7, 1, tzinfo=tz) + timedelta(days=d)
        for m in range(0, 1440, 5):
            t = zac + timedelta(minutes=m)
            v = 3.2 if d < hypo_noci and t.hour == 3 and t.minute < 40 else 6.0
            out.append(SimpleNamespace(timestamp=t.astimezone(UTC), value=v))
    return out


def test_vzorec_az_ze_3_ruznych_dni_2026_10_02():
    """Jediná noc s hypem 03:00–03:40 ⇒ dřív „ostré hypo okno 3:00", nově
    žádný vzorec; ve 3 různých nocích už ano."""
    assert er._hypo_hours_from_cgm(_dny_dexcom(14, 1), er.to_local, 14) == []
    assert er._hypo_hours_from_cgm(_dny_dexcom(14, 2), er.to_local, 14) == []
    hh = er._hypo_hours_from_cgm(_dny_dexcom(14, 3), er.to_local, 14)
    assert [h for h, _p in hh] == [3]


def test_vzorec_potrebuje_pokryti_hodiny_v_polovine_dni_2026_10_02():
    """3 noci s hypem, ale období 14 dní má data jen ze 3 dní ⇒ hodina 3:00
    pokrytá jen ve 3 ze 14 dní (< polovina) ⇒ žádný vzorec."""
    assert er._hypo_hours_from_cgm(_dny_dexcom(3, 3), er.to_local, 14) == []


def test_bazal_nocni_cas_pod_3_9_az_ze_3_noci_2026_10_02():
    davky = [SimpleNamespace(timestamp=datetime(2026, 7, 1, 20, tzinfo=UTC) + timedelta(days=i),
                             amount=10.0) for i in range(10)]
    dve_noci = er._basal_nocturnal_insight(davky, _dny_dexcom(2, 2), er.to_local)
    assert dve_noci["noc_tbr"] is None and dve_noci["noc_noci_s_daty"] == 2
    tri_noci = er._basal_nocturnal_insight(davky, _dny_dexcom(3, 3), er.to_local)
    assert tri_noci["noc_tbr"] == pytest.approx(40 / 360 * 100, abs=0.2)


def test_konstanty_vzorcu_na_jednom_miste_2026_10_02():
    assert er.VZOREC_MIN_RUZNYCH_DNI == 3
    assert er.VZOREC_MIN_POKRYTI_HODINY_PCT == 70.0
    assert er.VZOREC_PODIL_DNI_S_POKRYTIM == 0.5
    assert er.NOC_MIN_NOCI_S_DATY == 3


# ═════════════════════════════════════════════════════════════════════════════
# B21.4 — AGP
# ═════════════════════════════════════════════════════════════════════════════

def _agp_rows(n_dni: int) -> list:
    return _dny_dexcom(n_dni, 0)


def test_agp_slot_min_7_dni_2026_10_02():
    rows6 = _agp_rows(6)
    okno6 = (rows6[0].timestamp, rows6[-1].timestamp + timedelta(minutes=5))
    assert er._agp_body(rows6, okno6, s_mezerami=True) == []
    rows7 = _agp_rows(7)
    okno7 = (rows7[0].timestamp, rows7[-1].timestamp + timedelta(minutes=5))
    body = er._agp_body(rows7, okno7, s_mezerami=True)
    assert len(body) == 96  # sloty 15 min
    assert all(b["p50"] == 6.0 for b in body)
    # 7. den jen do poledne ⇒ odpolední sloty mají jen 6 dní ⇒ mezera (None)
    rows_pul = rows6 + [r for r in _agp_rows(7)[6 * 288:] if er.to_local(r.timestamp).hour < 12]
    body2 = er._agp_body(rows_pul, okno7, s_mezerami=True)
    assert body2[0]["p50"] == 6.0
    assert body2[-1]["p50"] is None
    api = er._agp_body(rows_pul, okno7, s_mezerami=False)
    assert len(api) == 48 and all(b["p50"] is not None for b in api)


def test_percentil_vazeny_pri_stejnych_vahach_jako_linearni_2026_10_02():
    vals = [5.0, 3.1, 8.4, 6.6, 12.0, 4.4, 7.7]
    for p in (5, 25, 50, 75, 95):
        assert gs.percentile_vazeny(vals, [5.0] * len(vals), p) == pytest.approx(
            gs.percentile_linear(vals, p))
    assert gs.percentile_vazeny([], [], 50) is None
    assert gs.percentile_vazeny([4.0, 9.0], [0.0, 5.0], 50) == 9.0  # váha 0 se nepočítá


def test_agp_pod_10_dni_se_nekresli_2026_10_02():
    agp = [{"hour_minute": i * 0.25, "p5": 4.0, "p25": 5.0, "p50": 6.0, "p75": 7.0,
            "p95": 9.0} for i in range(96)]
    h = _render(_data(days_with_data=9, coverage=95.0), agp=agp)
    assert '<canvas id="agp">' not in h
    assert "AGP se kreslí od 10 dní dat" in h
    h12 = _render(_data(days_with_data=12, coverage=95.0), agp=agp)
    assert '<canvas id="agp">' in h12 and "orientační (10&#8211;13 dní dat)" in h12
    h14 = _render(_data(days_with_data=14), agp=agp)
    assert '<canvas id="agp">' in h14 and "orientační (10&#8211;13 dní dat)" not in h14


def test_agp_s_mezerou_se_vykresli_2026_10_02():
    """Slot `None` (méně než 7 dní) nesmí shodit mini AGP v lékařském souhrnu."""
    agp = [{"hour_minute": i * 0.25, "p5": 4.0, "p25": 5.0, "p50": 6.0, "p75": 7.0,
            "p95": 9.0} if i < 48 else {"hour_minute": i * 0.25, "p5": None, "p25": None,
                                        "p50": None, "p75": None, "p95": None}
           for i in range(96)]
    h = _render(_data(days_with_data=14), agp=agp)
    assert '<canvas id="agp">' in h


def test_agp_api_ma_horni_mez_2026_10_02(monkeypatch):
    """/agp-data: čtení „z budoucnosti" (chybný čas) do percentilů nevstoupí."""
    from tests import test_agp_cgm_sources_2026_07 as h

    async def _tz(_db, _uid):
        return er.REPORT_TZ

    monkeypatch.setattr(er, "resolve_user_timezone", _tz)
    er._cgm_primary_var.set(None)
    er._cgm_segments_var.set(None)
    try:
        now = datetime.now(UTC)
        rows = h._series("dexcom_g7", 6.0, now - timedelta(days=14), now)
        rows += h._series("dexcom_g7", 25.0, now + timedelta(hours=1), now + timedelta(days=8))
        db = h._make_db(rows)
        points = asyncio.run(er.get_agp_data(days=14, current_user=h._User(), db=db))
        assert points and {p.p95 for p in points} == {6.0}
        assert all(r.timestamp <= now + timedelta(seconds=5) for r in db.calls[-1][1])
        # sloty 15 min
        assert {round(p.hour_minute * 60) % 15 for p in points} == {0}
    finally:
        er._cgm_primary_var.set(None)
        er._cgm_segments_var.set(None)


# ═════════════════════════════════════════════════════════════════════════════
# B21.5 — nejistota procent podle dní
# ═════════════════════════════════════════════════════════════════════════════

def test_nejistota_podle_dni_ne_cteni_2026_10_02():
    """Libre (20 000 čtení) i Dexcom (4 032) za 14 dní ⇒ stejné ± 5,1 bodu."""
    assert gs.nejistota_tir_body(14) == 5.1
    libre = _data(days_with_data=14)
    libre.cgm.total_readings = 20160
    dexcom = _data(days_with_data=14)
    for h in (_render(libre), _render(dexcom)):
        assert "Jak přesná jsou procenta času?" in h
        assert "<b>&#177;&#160;5,1 procentních bodů</b>" in h
        assert "méně než 5,1 bodů" in h
        assert "U času pod 3,9 (kolem 5&#160;%) je to za 14 dní zhruba &#177;&#160;2 body." in h
        assert "Hodnoty jsou orientační z modelové studie" in h


def test_nejistota_mezi_radky_bere_horsi_2026_10_02():
    assert [gs.nejistota_tir_body(n) for n in (7, 13, 14, 20, 29, 30, 59, 60, 89, 90, 365)] == [
        7.2, 7.2, 5.1, 5.1, 5.1, 3.5, 3.5, 2.5, 2.5, 2.0, 2.0]
    assert gs.nejistota_tir_body(6) is None
    h = _render(_data(days_with_data=5))
    assert "méně než 7 dní, od kterých zdroj přesnost uvádí" in h


def test_report_bez_wilsona_2026_10_02():
    h = _render(_data(days_with_data=14, adv_extra={
        "tir_confidence": {"ci_width_pct": 5.0, "n_readings": 100,
                           "tir_ci_low": 60.0, "tir_ci_high": 80.0}}))
    assert "Wilson" not in h
    assert "spolehlivý odhad TIR" not in h
    assert "[60.0–80.0%]" not in h
    assert not hasattr(er, "_compute_tir_confidence")


# ═════════════════════════════════════════════════════════════════════════════
# B21.6 — MAGE a „✓ Validováno" pryč
# ═════════════════════════════════════════════════════════════════════════════

def test_report_bez_mage_a_bez_validovano_2026_10_02():
    adv = {"mage": 0.0, "modd": 1.2, "lbgi": 1.0, "hbgi": 3.0}
    for loc in ("cs", "en"):
        h = _render(_data(adv_extra=adv), locale=loc)
        assert "MAGE" not in h and "Mean Amplitude" not in h
        # B19 (2. 10. 2026): oddíl „Zdroje" (B19.7) cituje název článku GRI
        # „… Validated by Clinician Ratings" [L4-06] ⇒ „Validated" se hlídá
        # jen v textu reportu PŘED oddílem Zdroje.
        _h = h.split('id="zdroje"')[0]
        assert "Validov" not in _h and "Validated" not in _h
        assert "Pokročilé CGM metriky" in h or "Advanced CGM metrics" in h
    assert not hasattr(er, "calculate_mage")
    for cat in (cs.REPORT_TEXTS, en.REPORT_TEXTS):
        assert not any("MAGE" in v for v in cat.values())


# ═════════════════════════════════════════════════════════════════════════════
# Angličtina (B36)
# ═════════════════════════════════════════════════════════════════════════════

def test_b21_en_render_bez_cestiny_2026_10_02():
    agp = [{"hour_minute": i * 0.25, "p5": 4.0, "p25": 5.0, "p50": 6.0, "p75": 7.0,
            "p95": 9.0} for i in range(96)]
    for d in (_data(days_with_data=12, coverage=75.0, sparse=33.0),
              _data(days_with_data=5, coverage=60.0),
              _data(days_with_data=9)):
        h = _render(d, agp=agp, locale="en")
        assert _czech_hits(h) == [], _czech_hits(h)
    h = _render(_data(days_with_data=14), locale="en")
    assert "How precise are the time percentages?" in h
    assert "&#177;&#160;5.1 percentage points" in h


def test_b21_klice_cs_en_2026_10_02():
    k_cs = {k for k in cs.REPORT_TEXTS if k.startswith("report.b21.")}
    k_en = {k for k in en.REPORT_TEXTS if k.startswith("report.b21.")}
    assert k_cs and k_cs == k_en


def test_cache_reportu_v14_2026_10_02():
    # B19 (2. 10. 2026): další změna textů reportu ⇒ v15 (B35 dovolil zvýšit).
    assert rh._REPORT_CACHE_SCHEMA_VERSION == "gb024-v27"  # diakritika 20. 11. 2026: v25 → v26; V3-2 / V3-5 24. 11.: v27
