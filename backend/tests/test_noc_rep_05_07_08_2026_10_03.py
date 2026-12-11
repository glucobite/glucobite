"""⭐ NOC-REP-05 / NOC-REP-07 / NOC-REP-08 (3. 10. 2026) — nálezy z kontroly
noční větve (``docs/audit-overeni-2026-10-02/VYSLEDKY.md``).

„DNES SPADNE → PO OPRAVĚ PROJDE" (modelové situace):

* **NOC-REP-05** (dodělávka B19.1): 7 dní s ≥ 70 % dat ⇒ karta GMI „—", ale
  o řádek níž „GMI 6,8 % vs HbA1c 7,4 % — GMI podhodnocuje", sekce 🧪 s GMI
  a rozdílem, šipka „vs predchozi mesic", srovnání s předchozím obdobím,
  měsíční trend (od 100 čtení) a snapshot GMI dál ukazovaly. Po opravě nikde
  GMI ani verdikt — jedna brána ``gs.gmi_stav`` (B19.1).
* **NOC-REP-07** (dodělávka B20.4): 14 dní, pokrytí 5 % (16,8 h), 1 hypo ⇒
  dřív „10,0 za tyden mereni". Nově pod 72 h měření nebo 20 % pokrytí
  „— (malo dat …)" s důvodem. EN report desetinnou tečkou (dřív „2,0").
* **NOC-REP-08**: rozdíl TK 5,4 mmHg se vypsal „+5 mmHg" vedle definice
  „> 5 mmHg" ⇒ nově „+5,4 mmHg".

Bez DB (čisté funkce + ``_build_html``).
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402

from locales import cs, en  # noqa: E402
from routers import export_report as er  # noqa: E402
import routers.report_html as rh  # noqa: E402
from tests.test_report_en_p3b_2026_09_28 import _czech_hits  # noqa: E402

UTC = timezone.utc
_BACKEND = Path(__file__).resolve().parents[1]


# ── helpery ──────────────────────────────────────────────────────────────────
def _gmi_adv() -> dict:
    """Model NOC-REP-05: GMI 6,8 %, lab HbA1c 7,4 % (rozdíl −0,6), minulý
    měsíc GMI 7,5 %, předchozí období GMI 7,5 %, 12měsíční trend se 2 měsíci."""
    return {
        "gmi_hba1c_delta": {
            "gmi_pct": 6.8, "lab_hba1c": 7.4, "delta": -0.6,
            "days_since_lab": 30, "interpretation": "GMI podhodnocuje HbA1c",
            "lab_date": "01.09.2026", "reliable": True,
        },
        "gmi_lab_hba1c": {
            "gmi_pct": 6.8, "gmi_mmolmol": 51.0, "lab_hba1c_pct": 7.4,
            "delta_pct": -0.6, "agreement": "gmi_lower", "lab_date": "01.09.2026",
            "lab_date_iso": "2026-09-01", "days_since_lab": 30, "stale": False,
            "source": "profile", "converted_from_mmolmol": False,
            "original_value": 7.4, "original_unit": "%",
        },
        "trend": {
            "monthly": [
                {"month": "2026-08", "month_label": "8/26", "has_data": True,
                 "low_coverage": False, "coverage_pct": 90.0, "missing_hours": 0,
                 "tir": 70.0, "tbr": 2.0, "gmi": 7.5, "cv": 33.0,
                 "avg_glucose": 8.9, "tdd": 40.0, "readings": 8000, "hypo_count": 1},
                {"month": "2026-09", "month_label": "9/26", "has_data": True,
                 "low_coverage": False, "coverage_pct": 90.0, "missing_hours": 0,
                 "tir": 72.0, "tbr": 2.0, "gmi": 6.8, "cv": 31.0,
                 "avg_glucose": 8.0, "tdd": 40.0, "readings": 8000, "hypo_count": 1},
            ],
            "has_historical": True,
            "tir_scale": {"low": 3.9, "high": 10.0, "kind": "international"},
        },
        "prev_period_diff": {
            "available": True, "period_from": "2026-09-01", "period_to": "2026-09-08",
            "tir_scale": {"low": 3.9, "high": 10.0, "kind": "international"},
            "tbr1_definition": "lt_3_9_cumulative", "coverage_pct": 95.0,
            "missing_hours": 0, "tir_pct": 70.0, "tbr1_pct": 3.0, "tbr2_pct": 0.5,
            "gmi_pct": 7.5, "cv_pct": 33.0, "avg_cgm": 8.2, "tdd": 40.0,
            "hypo_count": 1,
        },
    }


def _data(*, days_with_data=None, adv_extra: dict | None = None,
          sensor: float = 95.0, period_days: int = 7):
    now = datetime.now(UTC)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": 75.0}
    adv.update(adv_extra or {})
    return er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=75.0, tbr1_percent=3.0, tar1_percent=22.0,
            below_target_percent=3.0, total_readings=2000, avg_glucose=8.0,
            sd_glucose=2.5, cv_percent=31.0, sensor_active_percent=sensor,
            gmi_percent=6.8, gmi_mmolmol=51.0, titr_percent=48.0),
        insulin=er.ReportInsulinData(isf_estimates=[], avg_tdd=40.0),
        quality=er.ReportDataQuality(days_with_data=days_with_data),
        advanced=adv,
    )


def _render(data, locale: str = "cs") -> str:
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale=locale)


def _cgm_tabulka(h: str) -> str:
    i = h.index("CGM Statistiky")
    return h[i:h.index("</tbody></table>", i)]


def _klicova_karta(h: str, nazev: str) -> str:
    i = h.index(f'<div class="ml">{nazev}</div>')
    return h[i:h.index('<div class="mc', i)]


def _sekce_lab(h: str) -> str:
    i = h.index("&#129514; GMI (odhad z CGM)")
    return h[i:h.index('<div class="sec">', i)]


# ═════════════════════════════════════════════════════════════════════════════
# NOC-REP-05 — brána „GMI až od 10 dní" všude
# ═════════════════════════════════════════════════════════════════════════════

def test_noc_rep_05_gmi_vs_lab_7_dni_bez_verdiktu_2026_10_03():
    """Dnes spadne: 7 dní ⇒ karta „—", ale v tabulce „GMI 6.8% vs. HbA1c
    7.4%" s verdiktem „GMI podhodnocuje HbA1c"."""
    h = _render(_data(days_with_data=7, adv_extra=_gmi_adv()))
    t = _cgm_tabulka(h)
    assert "<td>GMI (odh. HbA1c)</td><td>&#8212;</td>" in t
    assert "GMI&nbsp;6.8%" not in t
    assert "GMI podhodnocuje" not in h and "GMI nadhodnocuje" not in h
    assert ("Srovnání s laboratorním HbA1c se neukazuje &#8212; GMI se nepočítá "
            "(méně než 10 dní s &#8805;70&#160;% dat).") in t


def test_noc_rep_05_gmi_vs_lab_14_dni_beze_zmeny_2026_10_03():
    """Kontrola: s dostatkem dat (14 dní) srovnání i verdikt zůstávají."""
    h = _render(_data(days_with_data=14, adv_extra=_gmi_adv()))
    t = _cgm_tabulka(h)
    assert "GMI&nbsp;6,8%&nbsp;vs.&nbsp;HbA1c&nbsp;7,4%" in t
    # 🟡 D6-2 (5. 10. 2026, S5-65): verdikt „GMI podhodnocuje HbA1c" se už
    # netiskne (bez zdroje) — srovnání zůstává jako rozdíl v procentních bodech.
    assert "GMI podhodnocuje HbA1c" not in h
    assert "Rozdíl GMI &minus; HbA1c: <b>-0,6</b> procentního bodu" in t
    assert "Srovnání s laboratorním HbA1c se neukazuje" not in h


def test_noc_rep_05_sekce_lab_bez_gmi_a_rozdilu_2026_10_03():
    """Dnes spadne: sekce 🧪 ukazovala „6.8%", rozdíl „-0.6%" a verdikt."""
    h = _render(_data(days_with_data=7, adv_extra=_gmi_adv()))
    s = _sekce_lab(h)
    assert "6.8%" not in s and "-0.6%" not in s
    assert "Rozdíl (GMI" not in s and "podhodnocuje" not in s
    assert "Laboratorní HbA1c" in s and "7,4%" in s and "Odběr: 01.09.2026" in s
    assert "GMI se nepočítá" in s
    # 14 dní ⇒ sekce s GMI i rozdílem jako dřív
    s14 = _sekce_lab(_render(_data(days_with_data=14, adv_extra=_gmi_adv())))
    assert "6,8%" in s14 and "Rozdíl (GMI &minus; HbA1c)" in s14


def test_noc_rep_05_sipka_vs_predchozi_mesic_2026_10_03():
    """Dnes spadne: karta GMI „—", ale pod ní „↓ -0.7 % vs predchozi mesic"."""
    k7 = _klicova_karta(_render(_data(days_with_data=7, adv_extra=_gmi_adv())),
                        "GMI (odh. HbA1c)")
    assert "vs předchozí kalendářní měsíc" not in k7  # 🟡 R-1.2 (text základu)
    assert "vs předchozí měsíc" not in k7
    k14 = _klicova_karta(_render(_data(days_with_data=14, adv_extra=_gmi_adv())),
                         "GMI (odh. HbA1c)")
    # 🟡 R-1.2 (6. 10. 2026, DO-15): dřív „vs predchozi mesic", teď pojmenovaný
    # základ „vs predchozi kalendarni mesic"; pojistka NOC-REP-05 beze změny.
    assert "↓ -0,7" in k14 and "vs předchozí kalendářní měsíc" in k14
    assert "vs předchozí měsíc" not in k14
    # minulý měsíc pod 10 dní (export_report dá gmi None) ⇒ ani při 14 dnech
    adv = _gmi_adv()
    adv["trend"]["monthly"][0]["gmi"] = None
    k = _klicova_karta(_render(_data(days_with_data=14, adv_extra=adv)),
                       "GMI (odh. HbA1c)")
    assert "vs předchozí kalendářní měsíc" not in k  # 🟡 R-1.2 (text základu)
    assert "vs předchozí měsíc" not in k


def test_noc_rep_05_srovnani_s_predchozim_obdobim_2026_10_03():
    """Dnes spadne: „GMI ⬇ -0.7%" ve srovnání s předchozím obdobím i při 7 dnech."""
    h = _render(_data(days_with_data=7, adv_extra=_gmi_adv()))
    assert "GMI &#8212; (méně než 10 dní dat)" in h
    assert "&#11015; -0.7%" not in h
    h14 = _render(_data(days_with_data=14, adv_extra=_gmi_adv()))
    # 🟡 D7-2 (6. 10. 2026, S5-26): šipka jen směr, neutrálně (dřív zelená =
    # „lepší" — u GMI se směr hodnotit nedá); pojistka NOC-REP-05 beze změny.
    # 🟡 R2-a (7. 10. 2026): rozdíl GMI (procenta) v p. b. s CZ čárkou, ne „%"
    # (dřív „-0.7%"); šipka, barva a pojistka NOC-REP-05 beze změny.
    assert 'GMI <span style="color:#455A64;font-weight:600">&#11015; -0,7 p. b.</span>' in h14
    assert 'GMI <span style="color:#455A64;font-weight:600">&#11015; -0.7%</span>' not in h14
    assert 'GMI <span style="color:#2E7D32;font-weight:600">' not in h14
    # předchozí období pod 10 dní ⇒ `gmi_pct` None ⇒ „—"
    adv = _gmi_adv()
    adv["prev_period_diff"]["gmi_pct"] = None
    assert "GMI &#8212; (méně než 10 dní dat)" in _render(
        _data(days_with_data=14, adv_extra=adv))


def test_noc_rep_05_mesicni_trend_none_je_pomlcka_2026_10_03():
    """Měsíc pod 10 dní s daty ⇒ v tabulce trendu „—", ⛔ „None%"."""
    adv = _gmi_adv()
    adv["trend"]["monthly"][1]["gmi"] = None
    h = _render(_data(days_with_data=14, adv_extra=adv))
    assert "None%" not in h
    assert '<td style="color:#333">&#8212;</td>' in h
    assert '<td style="color:#333">7,5%</td>' in h


def test_noc_rep_05_mesicni_trend_a_predchozi_obdobi_branou_v_kodu_2026_10_03():
    """Strážní test zdrojáku (DB funkce): měsíční trend i předchozí období
    berou GMI přes jednu bránu `gs.gmi_stav` z dní s ≥ 70 % dat.
    Dnes spadne: stačilo 100 čtení (~8 h) / 70 % pokrytí 7denního okna."""
    src = (_BACKEND / "routers" / "export_report.py").read_text(encoding="utf-8")
    assert '_gmi_m = round(gmi_val, 1) if gs.gmi_stav(_dny_m) != "malo_dat" else None' in src
    assert '"gmi": _gmi_m' in src
    assert '"gmi": round(gmi_val, 1)' not in src
    assert 'if gs.gmi_stav(_dny_prev) != "malo_dat"' in src


def _fake_cgm():
    return SimpleNamespace(
        tir_percent=70.0, titr_percent=41.0, tbr1_percent=2.1, tbr2_percent=0.4,
        tar1_percent=24.3, tar2_percent=5.0, gmi_percent=6.8, cv_percent=34.5,
        avg_glucose=8.12, gri=32.4, sensor_active_percent=96.0, total_readings=4000)


def test_noc_rep_05_snapshot_bez_gmi_pod_10_dni_2026_10_03():
    """Dnes spadne: snapshot uložil GMI i ze 7 dní ⇒ „Trend metrik mezi
    reporty" ho ukázal, i když report sám GMI skryl."""
    ins = SimpleNamespace(avg_tdd=40.0)
    assert "gmi_pct" not in er.snapshot_metrics_payload(_fake_cgm(), ins, {}, days_with_data=7)
    assert er.snapshot_metrics_payload(_fake_cgm(), ins, {}, days_with_data=10)["gmi_pct"] == 6.8
    # neznámý počet dní (starší volání) ⇒ beze změny
    assert er.snapshot_metrics_payload(_fake_cgm(), ins, {})["gmi_pct"] == 6.8
    src = (_BACKEND / "routers" / "export_report.py").read_text(encoding="utf-8")
    assert "days_with_data=_dny_s_daty_rd)  # NOC-REP-05" in src
    assert 'days_with_data=getattr(data.quality, "days_with_data", None))  # NOC-REP-05' in src


def test_noc_rep_05_en_bez_cestiny_2026_10_03():
    for dny in (7, 14):
        h = _render(_data(days_with_data=dny, adv_extra=_gmi_adv()), "en")
        assert _czech_hits(h) == [], _czech_hits(h)
    h = _render(_data(days_with_data=7, adv_extra=_gmi_adv()), "en")
    assert "Comparison with laboratory HbA1c is not shown" in h
    assert "(fewer than 10 days of data)" in h


# ═════════════════════════════════════════════════════════════════════════════
# NOC-REP-07 — frekvence hyp: minimum dat, EN desetinná tečka
# ═════════════════════════════════════════════════════════════════════════════

def test_noc_rep_07_pokryti_5_procent_malo_dat_2026_10_03():
    """Dnes spadne: 14 dní × 5 % = 16,8 h měření, 1 hypo ⇒ „10,0 za týden"."""
    f = er.hypo_frekvence_za_tyden_mereni(1, 0, 14, 5.0)
    assert f["rate_per_week"] is None and f["l2_rate_per_week"] is None
    assert f["malo_dat"] is True
    assert f["measured_hours"] == pytest.approx(16.8)


def test_noc_rep_07_hranice_minim_2026_10_03():
    assert er.HYPO_FREKVENCE_MIN_HODIN == 72.0
    assert er.HYPO_FREKVENCE_MIN_POKRYTI_PCT == 20.0
    # přesně 72 h a 100 % ⇒ počítá se
    assert er.hypo_frekvence_za_tyden_mereni(1, 0, 3, 100.0)["rate_per_week"] == pytest.approx(2.3)
    # 14 dní × 19,9 % (66,9 h) ⇒ málo dat; 14 dní × 22 % (73,9 h) ⇒ číslo
    assert er.hypo_frekvence_za_tyden_mereni(1, 0, 14, 19.9)["malo_dat"] is True
    ok = er.hypo_frekvence_za_tyden_mereni(1, 0, 14, 22.0)
    assert ok["malo_dat"] is False and ok["rate_per_week"] == pytest.approx(2.3)
    assert ok["orientacni"] is True
    # 90 dní × 15 % (324 h) ⇒ hodin dost, ale pokrytí pod 20 % ⇒ málo dat
    assert er.hypo_frekvence_za_tyden_mereni(3, 0, 90, 15.0)["malo_dat"] is True
    # 2 dny × 100 % (48 h) ⇒ málo dat
    assert er.hypo_frekvence_za_tyden_mereni(1, 0, 2, 100.0)["malo_dat"] is True


def _hypo_report(stats: dict, locale: str = "cs", sensor: float = 5.0) -> str:
    adv = {"hypo_events": [], "hypo_count": 1, "hypo_nocturnal": 0,
           "hypo_level2": 0, "hypo_stats": stats}
    return _render(_data(days_with_data=0, adv_extra=adv, sensor=sensor,
                         period_days=14), locale)


def test_noc_rep_07_report_malo_dat_s_duvodem_2026_10_03():
    h = _hypo_report(er.hypo_frekvence_za_tyden_mereni(1, 0, 14, 5.0))
    assert "10,0 za týden měření" not in h
    assert ("&#8212; za týden měření (málo dat: frekvence se uvádí od 72 h měření "
            "a 20 % pokrytí; senzor měřil 16,8 h, pokrytí senzorem 5 %)") in h


def test_noc_rep_07_stara_data_bez_klice_malo_dat_2026_10_03():
    """Data z cache před opravou (bez `malo_dat`, s číslem 10,0) ⇒ šablona
    dopočítá minimum z `measured_weeks` tou samou funkcí."""
    stary = {"report_weeks": 2.0, "measured_weeks": 0.1, "coverage_pct": 5.0,
             "orientacni": True, "rate_per_week": 10.0, "l2_rate_per_week": 0.0}
    h = _hypo_report(stary)
    assert "10,0 za týden měření" not in h
    assert "(málo dat: frekvence se uvádí od 72 h měření" in h


def test_noc_rep_07_en_desetinna_tecka_2026_10_03():
    """Dnes spadne: EN „2,0 per week of sensor wear"."""
    h = _hypo_report(er.hypo_frekvence_za_tyden_mereni(2, 1, 14, 50.0), "en", 50.0)
    assert "2.0 per week of sensor wear (sensor coverage 50 %)" in h
    assert "2,0 per week" not in h
    cz = _hypo_report(er.hypo_frekvence_za_tyden_mereni(2, 1, 14, 50.0), "cs", 50.0)
    assert "2,0 za týden měření (pokrytí senzorem 50 %) &#8212; orientační" in cz


def test_noc_rep_07_en_malo_dat_bez_cestiny_2026_10_03():
    h = _hypo_report(er.hypo_frekvence_za_tyden_mereni(1, 0, 14, 5.0), "en")
    assert ("(too little data: the rate is shown from 72 h of sensor wear and 20 % "
            "coverage; the sensor measured 16.8 h, sensor coverage 5 %)") in h
    assert _czech_hits(h) == [], _czech_hits(h)


def test_noc_rep_07_katalog_sedi_s_minimy_2026_10_03():
    """Fragment katalogu nese čísla minim ⇒ změna konstant bez locales spadne."""
    frag = cs.REPORT_TEXTS["report.rep.hf_malo_dat"]
    assert f"{er.HYPO_FREKVENCE_MIN_HODIN:.0f} h měření" in frag
    assert f"{er.HYPO_FREKVENCE_MIN_POKRYTI_PCT:.0f} % pokrytí" in frag
    assert frag in _hypo_report(er.hypo_frekvence_za_tyden_mereni(1, 0, 14, 5.0))
    k_cs = {k for k in cs.REPORT_TEXTS if k.startswith("report.rep.")}
    k_en = {k for k in en.REPORT_TEXTS if k.startswith("report.rep.")}
    assert k_cs and k_cs == k_en


# ═════════════════════════════════════════════════════════════════════════════
# NOC-REP-08 — rozdíl TK nesmí odporovat definici „> 5 mmHg"
# ═════════════════════════════════════════════════════════════════════════════

def _bp_rows(first: list, second: list):
    start = datetime(2026, 9, 1, 8, tzinfo=UTC)
    vals = first + second
    return [SimpleNamespace(timestamp=start + timedelta(days=i), systolic=v,
                            diastolic=78, pulse=70) for i, v in enumerate(vals)]


def test_noc_rep_08_tk_5_4_mmhg_jedno_desetinne_misto_2026_10_03():
    """Dnes spadne: rozdíl 5,4 mmHg ⇒ „Stoupa (+5 mmHg)" vedle „&gt; 5 mmHg"."""
    bp = er.blood_pressure_summary(_bp_rows([125] * 5, [130, 130, 131, 131, 130]))
    assert bp["trend"] == "rising" and bp["trend_delta_systolic"] == 5.4
    h = _render(_data(days_with_data=14, adv_extra={"blood_pressure": bp}))
    assert "Stoupá (+5,4 mmHg)" in h
    assert "(+5 mmHg)" not in h
    en_h = _render(_data(days_with_data=14, adv_extra={"blood_pressure": bp}), "en")
    assert "(+5.4 mmHg)" in en_h and "+5,4" not in en_h


def test_noc_rep_08_tk_delta_text_2026_10_03():
    assert rh._bp_delta_txt(10.0, "rising") == "+10"          # celé číslo beze změny
    assert rh._bp_delta_txt(-5.4, "falling") == "-5,4"
    assert rh._bp_delta_txt(-5.4, "falling", "en") == "-5.4"
    # zaokrouhlená delta 5,0 u trendu (skutečně 5,01–5,04) ⇒ ⛔ „+5"
    assert rh._bp_delta_txt(5.0, "rising") == "+&gt;5"
