"""⭐ B20.1 (M-106, 2. 10. 2026): jedna funkce epizod podle Battelino 2023, tab. 4.

Modelové situace z runbooku (B20.1). Dnes spadne (stará `detect_hypo_events`
počítala délku první → poslední čtení, končila prvním čtením ≥ 3,9 a úroveň 2
brala z jediného čtení) → po opravě projde.

Testy NEVYŽADUJÍ PostgreSQL (čisté funkce).
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers.export_report import detect_hypo_events
from services import cgm_epizody


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotřebují DB."""
    yield


T0 = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)


def _r(minuta: float, hodnota: float) -> SimpleNamespace:
    return SimpleNamespace(timestamp=T0 + timedelta(minutes=minuta), value=hodnota)


def _rada(od_min: int, hodnoty: list, krok: int = 5) -> list:
    return [_r(od_min + krok * i, v) for i, v in enumerate(hodnoty)]


def test_epizoda_dexcom_tri_cteni_je_15_min_2026_09_30():
    """Dexcom 3,7 / 3,6 / 3,7 v 0, 5, 10 min, pak 4,2 ⇒ 1 epizoda 15 min
    (dřív 0 epizod — „trvala" 10 min)."""
    rows = (_rada(-30, [6.0] * 6) + _rada(0, [3.7, 3.6, 3.7])
            + _rada(15, [4.2, 4.6, 5.0, 5.4, 5.8]))
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 1
    assert eps[0]["trvani_min"] == 15.0
    assert eps[0]["uroven"] == 1
    assert eps[0]["konec_pozorovan"] is True
    rep = detect_hypo_events(rows)
    assert len(rep) == 1 and rep[0]["duration_min"] == 15


def test_sumove_3_9_neukonci_epizodu_2026_09_30():
    """Libre po minutě 40 min pod 3,9, uvnitř 2× šumové 3,9 ⇒ 1 epizoda 40 min
    (dřív kousky pod 15 min ⇒ 0 epizod)."""
    hodnoty = [3.6] * 40
    hodnoty[20] = 3.9   # šum až po potvrzeném začátku (15 min souvisle)
    hodnoty[30] = 3.9
    rows = (_rada(-20, [6.0] * 20, krok=1) + _rada(0, hodnoty, krok=1)
            + _rada(40, [5.0] * 20, krok=1))
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 1
    assert eps[0]["trvani_min"] == 40.0
    assert len(detect_hypo_events(rows)) == 1


def test_uroven2_jen_po_15_min_pod_3_0_2026_09_30():
    """Epizoda 3,4–3,8 s jedním čtením 2,9 ⇒ úroveň 1; 20 min souvisle pod 3,0
    ⇒ úroveň 2 + samostatná událost pod 3,0 (B18.3)."""
    jedno = (_rada(-30, [6.0] * 6) + _rada(0, [3.8, 3.4, 2.9, 3.5, 3.6, 3.8])
             + _rada(30, [5.0] * 5))
    eps = cgm_epizody.epizody_hypo(jedno)
    assert len(eps) == 1 and eps[0]["uroven"] == 1
    assert eps[0]["nejnizsi"] == 2.9
    assert cgm_epizody.epizody_hypo_uroven2(jedno) == []
    assert detect_hypo_events(jedno)[0]["level"] == 1

    dvacet = (_rada(-30, [6.0] * 6) + _rada(0, [3.5, 2.9, 2.8, 2.7, 2.8, 3.5])
              + _rada(30, [5.0] * 5))
    eps2 = cgm_epizody.epizody_hypo(dvacet)
    assert len(eps2) == 1 and eps2[0]["uroven"] == 2
    l2 = cgm_epizody.epizody_hypo_uroven2(dvacet)
    assert len(l2) == 1 and l2[0]["trvani_min"] == 20.0


def test_vypadek_dat_konec_nepozorovan_2026_09_30():
    """25 min pod 3,9 (čtení 0–20 min), pak 40 min bez dat ⇒ jedna epizoda,
    „konec nepozorován", délka jen pozorovaná část (bez 40 min mezery)."""
    rows = (_rada(-30, [6.0] * 6) + _rada(0, [3.6] * 5)
            + _rada(60, [5.0] * 5))
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 1
    assert eps[0]["konec_pozorovan"] is False
    # 🟡 R5 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    # čtení před mezerou zastupuje do mezery jen ½ odstupu na druhé straně
    # (2,5 min), ⛔ ne 7,5 ⇒ 4 × 5 + (2,5 + 2,5) = 25 min = model runbooku.
    # (Dřív 30,0: B21.1 dávala 7,5 min do mezery.)
    assert eps[0]["trvani_min"] == 25.0
    rep = detect_hypo_events(rows)
    assert rep[0]["konec_pozorovan"] is False


def test_vypadek_nespojuje_dve_epizody_2026_10_02():
    """Dvě hypa oddělená výpadkem 30 min se NESPOJÍ do jednoho."""
    rows = (_rada(-30, [6.0] * 6) + _rada(0, [3.6] * 4)
            + _rada(45, [3.6] * 4) + _rada(65, [5.5] * 5))
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 2
    assert eps[0]["konec_pozorovan"] is False
    assert eps[1]["konec_pozorovan"] is True


def test_libre_historie_15_min_jedno_cteni_je_15_min_2026_09_30():
    """Libre historie po 15 min: jedno čtení pod 3,9 zastupuje 15 min ⇒ epizoda."""
    rows = _rada(-45, [6.0, 5.5, 4.8], krok=15) + [_r(0, 3.5)] + _rada(15, [4.5, 5.0, 5.5], krok=15)
    eps = cgm_epizody.epizody_hypo(rows)
    assert len(eps) == 1
    assert eps[0]["trvani_min"] == 15.0
    assert eps[0]["konec_pozorovan"] is True


def test_hyper_uroven1_a_2_podle_10_0_a_13_9_2026_09_30():
    """Hyper úroveň 1 nad 10,0 / úroveň 2 nad 13,9 (≥ 15 min); 8,5 mmol/l
    40 min mezinárodně epizoda není."""
    rows = (_rada(-30, [7.0] * 6) + _rada(0, [10.5] * 6)            # 30 min > 10
            + _rada(30, [7.0] * 6) + _rada(60, [14.5] * 5)          # 25 min > 13,9
            + _rada(85, [7.0] * 6) + _rada(115, [8.5] * 8)          # 40 min 8,5
            + _rada(155, [7.0] * 4))
    eps = cgm_epizody.epizody_hyper(rows)
    assert [e["uroven"] for e in eps] == [1, 2]
    assert all(not e["prodlouzena"] for e in eps)
    # doplněk „nad tvým cílem" (horní mez 7,8) — stejná funkce, jiný práh
    nad_cilem = cgm_epizody.epizody_hyper(rows, hranice=7.8)
    assert len(nad_cilem) == 3


def test_prodlouzene_hyper_90_ze_120_a_hypo_nad_120_2026_10_02():
    rows = _rada(-30, [7.0] * 6) + _rada(0, [15.0] * 19) + _rada(95, [7.0] * 6)
    eps = cgm_epizody.epizody_hyper(rows)
    assert len(eps) == 1 and eps[0]["prodlouzena"] is True  # 95 min ≥ 90
    kratke = _rada(-30, [7.0] * 6) + _rada(0, [15.0] * 16) + _rada(80, [7.0] * 6)
    assert cgm_epizody.epizody_hyper(kratke)[0]["prodlouzena"] is False  # 80 min
    hypo = _rada(-30, [6.0] * 6) + _rada(0, [3.5] * 26) + _rada(130, [6.0] * 6)
    assert cgm_epizody.epizody_hypo(hypo)[0]["prodlouzena"] is True  # 130 min


def test_report_a_kvalita_alarmu_pocitaji_stejne_epizody_2026_09_30():
    """Report (`detect_hypo_events`) a jediná funkce `cgm_epizody` dávají TYTÉŽ
    epizody (počet, začátek, délka, úroveň). Měsíční kvalita alarmů (B16.5)
    v serveru zatím není — až vznikne, musí volat `cgm_epizody`."""
    rows = (_rada(-30, [6.0] * 6) + _rada(0, [3.7, 3.6, 3.7]) + _rada(15, [5.0] * 6)
            + _rada(60, [3.5, 2.9, 2.8, 2.7, 2.8, 3.5]) + _rada(90, [5.0] * 6))
    eps = cgm_epizody.epizody_hypo(rows)
    rep = detect_hypo_events(rows)
    assert len(eps) == len(rep) == 2
    for e, r in zip(eps, rep):
        assert r["start"] == e["zacatek"].isoformat()
        assert r["duration_min"] == round(e["trvani_min"])
        assert r["level"] == e["uroven"]


def test_neserazena_cteni_a_prazdny_vstup_2026_10_02():
    rows = _rada(-30, [6.0] * 6) + _rada(0, [3.7, 3.6, 3.7]) + _rada(15, [5.0] * 4)
    assert len(cgm_epizody.epizody_hypo(list(reversed(rows)))) == 1
    assert cgm_epizody.epizody_hypo([]) == []
    assert cgm_epizody.epizody_hyper([]) == []


# ═════════════════════════════════════════════════════════════════════════════
# B20.4 (M-109) — „hypo za týden měření", bez vymyšleného cíle
# ═════════════════════════════════════════════════════════════════════════════

def test_hypo_za_tyden_mereni_deli_zmerenym_casem_2026_10_02():
    """14 dní, senzor měřil polovinu času, 2 hypa ⇒ dřív „1,0/týden ✓ splňuje
    cíl"; nově 2,0 za týden měření (pokrytí 50 %) — orientační, bez cíle."""
    from routers.export_report import hypo_frekvence_za_tyden_mereni
    f = hypo_frekvence_za_tyden_mereni(2, 0, 14, 50.0)
    assert f["rate_per_week"] == 2.0
    assert f["orientacni"] is True
    assert "rate_target" not in f and "l2_rate_target" not in f
    # 100 % pokrytí ⇒ totéž číslo jako dřív (jen bez cíle)
    plne = hypo_frekvence_za_tyden_mereni(2, 1, 14, 100.0)
    assert plne["rate_per_week"] == 1.0 and plne["l2_rate_per_week"] == 0.5
    assert plne["orientacni"] is False
    # nic nezměřeno ⇒ neznámé, ⛔ ne 0 (DK11)
    assert hypo_frekvence_za_tyden_mereni(0, 0, 14, 0.0)["rate_per_week"] is None


def _report_s_hypy(locale: str) -> str:
    from routers import export_report as er
    import routers.report_html as rh
    rows = (_rada(-30, [6.0] * 6) + _rada(0, [3.7, 3.6, 3.7]) + _rada(15, [5.0] * 6)
            + _rada(60, [3.5, 2.9, 2.8, 2.7, 2.8, 3.5]) + _rada(90, [5.0] * 6))
    ev = er.detect_hypo_events(rows)
    er._add_recovery_times(ev, rows)
    adv = {
        "user_profile": {"target_low": 3.9, "target_high": 10.0},
        "tir_std_pct": 75.0,
        "hypo_events": ev, "hypo_count": len(ev),
        "hypo_nocturnal": 0, "hypo_level2": 1,
        "hypo_stats": er.hypo_frekvence_za_tyden_mereni(2, 1, 14, 50.0),
    }
    data = er.ReportDataResponse(
        period_days=14, period_from=T0.isoformat(), period_to=T0.isoformat(),
        generated_at=T0.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=3.0, tar1_percent=22.0,
            below_target_percent=3.0, total_readings=2016, avg_glucose=8.0,
            sd_glucose=2.5, cv_percent=31.0, sensor_active_percent=50.0,
            gmi_percent=6.8, gmi_mmolmol=51.0, titr_percent=48.0),
        insulin=er.ReportInsulinData(isf_estimates=[]),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def test_report_frekvence_bez_cile_ada_2026_10_02():
    h = _report_s_hypy("cs")
    assert "2,0 za týden měření (pokrytí senzorem 50 %) &#8212; orientační" in h
    assert "cíl ADA 2026" not in h
    assert "&lt;1/tyden" not in h and "&lt;0,1/tyden" not in h
    assert "Frekvence hypoglykemií:</strong>" not in h
    en = _report_s_hypy("en")
    assert "per week of sensor wear (sensor coverage 50 %) &#8212; indicative" in en
    assert "za týden měření" not in en and "pokrytí senzorem" not in en
