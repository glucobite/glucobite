"""Report pro lékařku NESMÍ tvrdit nic, co data nepodporují (2026-08-27).

⭐ PROČ TENHLE MODUL EXISTUJE
----------------------------
Dne 27. 8. 2026 se v reportu našly tři nezávislé případy jedné a téže vady:
report **zeleně potvrdil nález, který se nikdy nehodnotil**.

  * ``_detect_exercise_tar`` vracelo natvrdo ``available=True`` →
    „✓ Zadna post-cviceni hyperglykemie detekovana (0 aktivnich dni)",
  * pásma TIR se překrývala → tři čísla, která dala 105 %,
  * ``resting_heart_rate`` = ``MIN(heart_rate)`` → sestupný trend, který
    na pacientovi neexistoval.

Tenhle modul hlídá, že se to **neopakuje jinde**. Kontroluje se vždycky
totéž: *smí tenhle zelený text vzniknout nad nulou dat?*

⛔ PRAVIDLO, KTERÉ TESTY VYNUCUJÍ
  ZELENÁ A FAJFKA (``&#10003;``) JSOU VYHRAZENÉ **POTVRZENÝM** NÁLEZŮM.
  „Nezměřili jsme" se kreslí ŠEDĚ a slovem „nelze hodnotit".

⚠️ Testy běží BEZ DB (``--noconftest``); DB se nikde nedotýkají.

Spuštění (⚠️ sandbox má Python 3.10, report_html potřebuje 3.12):

    DATABASE_URL=... JWT_SECRET_KEY=... \\
    /tmp/gb312/bin/python -m pytest \\
        tests/test_report_no_false_reassurance_2026_08.py -q --noconftest
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from routers import export_report as er
import routers.report_html as rh


# ═══════════════════════════════════════════════════════════════════════════
#  Pomůcky
# ═══════════════════════════════════════════════════════════════════════════

def _row(ts: datetime, value: float):
    """Minimální náhrada za ``GlucoseReading`` pro čisté výpočty."""
    return SimpleNamespace(timestamp=ts, value=value)


def _cgm_series(*, days: int, per_day: int, value: float = 6.0,
                hours=range(0, 24)) -> list:
    """Rovnoměrná CGM řada v UTC (report ji přepočte do pražského času)."""
    base = datetime(2026, 8, 1, tzinfo=timezone.utc)
    out = []
    for d in range(days):
        for i in range(per_day):
            h = list(hours)[i % len(list(hours))]
            out.append(_row(base + timedelta(days=d, hours=h,
                                             minutes=(i * 5) % 60), value))
    return sorted(out, key=lambda r: r.timestamp)


def _render(*, advanced: dict | None = None, sensor_active: float = 95.0,
            total_readings: int = 4000, tir: float = 80.0,
            tbr1: float = 1.0, tar1: float = 19.0,
            below: float = 1.0, period_days: int = 14) -> str:
    """Plný render ``_build_html`` — musí projít pro JAKÝKOLI vstup."""
    now = datetime.now(timezone.utc)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": tir}
    adv.update(advanced or {})
    data = er.ReportDataResponse(
        period_days=period_days,
        period_from=now.isoformat(),
        period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=tar1,
            below_target_percent=below, total_readings=total_readings,
            avg_glucose=6.5, sensor_active_percent=sensor_active,
        ),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def _source(module) -> str:
    return Path(module.__file__).read_text(encoding="utf-8")


# ═══════════════════════════════════════════════════════════════════════════
#  1. Semafory podle denní doby — zelená nad nulou CGM čtení
# ═══════════════════════════════════════════════════════════════════════════

def test_hypo_risk_block_without_readings_is_not_low_risk():
    """⛔ Blok bez jediného čtení nesmí být „low" (= zelený semafor).

    Původní kód počítal ``tbr_pct = 0.0`` a spadl do větve ``else: "low"``,
    takže report napsal „✓ Nocni profil v norme." nad nulou dat — a zrovna
    u NOCI, kde senzor vypadává nejčastěji.
    """
    blocks = er._calc_hypo_risk_blocks([], days=14)
    # 🟡 B20.2 (3. 10. 2026; změna existujícího testu k potvrzení): dřív 4 bloky
    # (Noc 22–06 + 3); nově 5 z `denni_okna.BLOKY_DNE` — Noc 00–06 a zvlášť
    # Pozdni vecer 22–24 (jedna definice noci, runbook B20.2).
    assert len(blocks) == 5
    for blk in blocks:
        assert blk["risk"] == "nodata", blk
        assert blk["n"] == 0


def test_tar_risk_block_without_readings_is_not_low_risk():
    """Symetricky pro hyperglykemické semafory."""
    for blk in er._calc_tar_risk_blocks([], tir_high=10.0):
        assert blk["risk"] == "nodata"
        assert blk["n"] == 0


def test_risk_block_just_below_the_threshold_is_still_nodata():
    """Práh je počet čtení, ne „aspoň něco"."""
    n = er.RISK_BLOCK_MIN_READINGS - 1
    rows = [_row(datetime(2026, 8, 1, 14, i, tzinfo=timezone.utc), 6.0)
            for i in range(n)]
    blocks = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}
    assert blocks["Odpoledne"]["risk"] == "nodata"
    assert blocks["Odpoledne"]["n"] == n


def test_risk_block_with_enough_readings_is_evaluated_again():
    """⛔ Pojistka opačným směrem: normální pacient nesmí přijít o semafory.

    ⚠️ 11:00 UTC = 13:00 pražského letního času → celé okno padne do bloku
    „Odpoledne" (12–18).
    """
    # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení): „málo dat"
    # = čas se senzorem < 70 % času bloku za období (dřív < 12 čtení). Dřív
    # 30 čtení od 13:00 (2,5 h z 6 h bloku = 42 %) ⇒ teď celých 6 h bloku
    # 12:00–17:55 (10:00 UTC = 12:00 pražského letního času).
    rows = [_row(datetime(2026, 8, 1, 10, 0, tzinfo=timezone.utc)
                 + timedelta(minutes=5 * i), 6.0) for i in range(72)]
    blocks = {b["label"]: b for b in er._calc_hypo_risk_blocks(rows, days=1)}
    assert blocks["Odpoledne"]["risk"] == "low"
    assert blocks["Odpoledne"]["n"] == 72


def test_report_does_not_claim_night_profile_is_normal_without_data():
    """⭐ Nejdůležitější test modulu: přesně ta věta, která uklidňovala."""
    markup = _render(advanced={
        "hypo_risk_blocks": er._calc_hypo_risk_blocks([], days=14),
        "tar_risk_blocks": er._calc_tar_risk_blocks([], tir_high=10.0),
    })
    assert "Noční profil v normě" not in markup
    assert "Ranní profil přijatelný" not in markup
    assert "Odpolední profil v normě" not in markup
    assert "Večerní profil v normě" not in markup
    assert "Nelze hodnotit" in markup
    # ⛔ A ani „TBR 0,0 %" — to je číslo, které se čte jako naměřený výsledek.
    assert "TBR 0.0%" not in markup


def test_report_renders_traffic_lights_when_data_exist():
    """Regrese: se skutečnými daty semafory nezmizely."""
    # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení): bloky se
    # hodnotí od 70 % ČASU bloku ⇒ souvislá 5min řada (dřív `_cgm_series` se
    # 48 čteními/den ≈ 50 % času) a text „Noc: v cili (…)" s čísly místo
    # „Nocni profil v norme".
    base = datetime(2026, 8, 1, tzinfo=timezone.utc)
    rows = [_row(base + timedelta(minutes=5 * k), 6.0) for k in range(3 * 288)]
    markup = _render(advanced={
        "hypo_risk_blocks": er._calc_hypo_risk_blocks(rows, days=3),
        "tar_risk_blocks": er._calc_tar_risk_blocks(rows, tir_high=10.0, days=3),
    })
    assert "Noc: v cíli (pod 3,9: 0,0 %, pod 3,0: 0,0 %)" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  2. Post-cvičební TAR — aktivní dny, ve kterých CGM neměřilo
# ═══════════════════════════════════════════════════════════════════════════

def _exercise_tar(pairs, cgm_rows):
    return asyncio.run(er._detect_exercise_tar(
        pairs, cgm_rows, tir_high=10.0, days=14, db=None))


def test_active_days_without_cgm_are_not_evaluable():
    """⛔ Druhá vrstva ranní opravy: kroky jsou, CGM v okně ne.

    ``exercise_day_count`` počítal aktivní dny podle KROKOMĚRU. Den, ve
    kterém CGM po aktivitě neměřilo, se tedy dostal do jmenovatele, ale TAR
    v něm nikdy vzniknout nemohl → „✓ Zadna post-cviceni hyperglykemie
    detekovana (5 aktivnich dni hodnoceno)".
    """
    pairs = [{"date": f"2026-08-0{d}", "steps": 12000} for d in range(1, 6)]
    out = _exercise_tar(pairs, [])          # ⛔ ani jedno CGM čtení
    assert out["available"] is True
    assert out["exercise_day_count"] == 5
    assert out["exercise_evaluable_days"] == 0
    assert out["exercise_tar_count"] == 0


def test_active_day_with_cgm_in_the_window_is_evaluable():
    pairs = [{"date": "2026-08-03", "steps": 12000}]
    # 16:00 pražského času = 14:00 UTC (letní čas) → padne do okna 14–22 h.
    rows = [_row(datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc), 6.0)]
    out = _exercise_tar(pairs, rows)
    assert out["exercise_evaluable_days"] == 1
    assert out["exercise_tar_count"] == 0


#: ⚠️ Celá podsekce post-cvičebního TAR i detektor vzorců se vykreslují jen
#: tehdy, když má heatmapa >= 50 obsazených buněk (`hm_filled`). Testy proto
#: heatmapu dodávají zvlášť — jinak by se ověřovala jen prázdná stránka.
def _dense_heatmap() -> dict:
    return er._calc_heatmap(_cgm_series(days=14, per_day=24 * 3), tir_high=10.0)


def _sparse_but_shown_heatmap() -> dict:
    """⭐ Reálný případ řídkého Libre: buňky JSOU, ale skoro žádná nemá ≥3.

    ``hm_filled`` (>0 měření) je nad 50 → sekce se vykreslí,
    ``cells_with_data`` (>=3 měření) je 0 → detektor nemá na čem běžet.
    """
    base = datetime(2026, 8, 1, tzinfo=timezone.utc)
    rows = []
    for i in range(60):
        ts = base + timedelta(hours=i)
        rows += [_row(ts, 6.0), _row(ts + timedelta(minutes=5), 6.1)]
    hm = er._calc_heatmap(rows, tir_high=10.0)
    assert hm["cells_with_data"] == 0
    assert sum(1 for c in hm["grid"] if c["count"] > 0) >= 50
    return hm


def test_report_does_not_greenlight_exercise_tar_without_cgm():
    """⭐ Zelená fajfka se nesmí objevit nad nulou hodnotitelných dnů."""
    pairs = [{"date": f"2026-08-0{d}", "steps": 12000} for d in range(1, 6)]
    markup = _render(advanced={"exercise_tar": _exercise_tar(pairs, []),
                               "heatmap_data": _dense_heatmap()})
    assert "Žádná post-cvičení hyperglykemie detekována" not in markup
    assert "neměřilo CGM" in markup


def test_report_still_greenlights_exercise_tar_when_measured():
    """Regrese opačným směrem — potvrzený negativní nález zůstává zelený."""
    pairs = [{"date": "2026-08-03", "steps": 12000}]
    rows = [_row(datetime(2026, 8, 3, 14, 0, tzinfo=timezone.utc)
                 + timedelta(minutes=5 * i), 6.0) for i in range(12)]
    markup = _render(advanced={"exercise_tar": _exercise_tar(pairs, rows),
                               "heatmap_data": _dense_heatmap()})
    assert "Žádná post-cvičení hyperglykemie detekována" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  3. Detektor vzorců — prázdný výsledek ≠ negativní nález
# ═══════════════════════════════════════════════════════════════════════════

def test_heatmap_reports_how_many_cells_were_evaluable():
    hm = er._calc_heatmap(_cgm_series(days=2, per_day=6), tir_high=10.0)
    assert "cells_with_data" in hm and "cells_total" in hm
    assert hm["cells_total"] == 168
    assert hm["cells_with_data"] <= 168


def test_patterns_section_does_not_go_green_over_an_empty_grid():
    """⛔ „✓ Zadne vyznamne opakovane vzorce" nad mřížkou bez dat.

    ``_calc_heatmap_patterns`` uvažuje jen buňky s ≥3 měřeními. Když jich
    je málo, vrátí prázdný seznam — a to není negativní nález, ale
    informace, že detektor neměl na čem běžet.
    """
    markup = _render(advanced={"heatmap_data": _sparse_but_shown_heatmap(),
                               "heatmap_patterns": [], "tar_clusters": []})
    assert "Žádné významné opakované vzorce nebyly detekovány" not in markup
    assert "Žádné opakující se vzorce hyperglykemie detekovány" not in markup
    assert "nebylo kde" in markup


def test_patterns_section_stays_green_with_a_full_grid():
    hm = _dense_heatmap()
    assert hm["cells_with_data"] >= 24
    markup = _render(advanced={"heatmap_data": hm, "heatmap_patterns": [],
                               "tar_clusters": []})
    assert "Žádné významné opakované vzorce nebyly detekovány" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  4. Sport — „0 hypo během zátěže" vs. „během zátěže se neměřilo"
# ═══════════════════════════════════════════════════════════════════════════

def _activity_item(*, during: int, after: int, late: int) -> dict:
    """Položka aktivity s daným počtem CGM bodů v jednotlivých oknech."""
    from services import activity_glucose_service as ags
    minp = ags.MIN_HYPO_POINTS
    return {
        "load": "aerobic", "hypo_during": False, "hypo_after": False,
        "hypo_late": False, "hypo_late_nocturnal": False,
        "low_confidence": during < ags.LOW_CONFIDENCE_POINTS,
        "late_evaluable": late >= minp,
        "during_evaluable": during >= minp,
        "after_evaluable": after >= minp,
        "rescue_n": 0,
    }


def test_summary_counts_evaluable_activities_per_window():
    from services import activity_glucose_service as ags

    items = [_activity_item(during=0, after=0, late=0) for _ in range(3)]
    out = ags._summarize(items)
    assert out["during_evaluable_count"] == 0
    assert out["after_evaluable_count"] == 0
    assert out["late_evaluable_count"] == 0
    assert out["hypo_during_count"] == 0     # ⚠️ nula, ale nezměřená


def test_sport_cards_are_grey_when_nothing_was_measured():
    """⛔ Karta „Hypo behem zateze: 0×" svítila ZELENĚ i bez jediného
    CGM bodu uvnitř aktivity. U sportu je ztráta senzoru běžná."""
    from services import activity_glucose_service as ags

    items = [_activity_item(during=0, after=0, late=0) for _ in range(3)]
    ag = {"available": True, "count": 3, "activities": [],
          "pre_min": ags.PRE_MIN, "post_min": ags.POST_MIN,
          "late_from_min": ags.LATE_FROM_MIN, "late_min": ags.LATE_MIN,
          "hypo_threshold": 3.9, "watch_active": True, **ags._summarize(items)}
    markup = _render(advanced={"activity_glucose": ag})
    assert "CGM neměřilo ani u 1 z 3 aktivit" in markup
    assert "v poznim okně neměřilo CGM" in markup
    # ⛔ zelená nula tam být nesmí
    assert "#2E7D32\">0&#215;" not in markup


def test_sport_cards_show_the_zero_when_it_was_measured():
    from services import activity_glucose_service as ags

    items = [_activity_item(during=20, after=20, late=20) for _ in range(3)]
    ag = {"available": True, "count": 3, "activities": [],
          "pre_min": ags.PRE_MIN, "post_min": ags.POST_MIN,
          "late_from_min": ags.LATE_FROM_MIN, "late_min": ags.LATE_MIN,
          "hypo_threshold": 3.9, "watch_active": True, **ags._summarize(items)}
    markup = _render(advanced={"activity_glucose": ag})
    assert "z 3 hodnotitelných aktivit" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  5. Body Battery × hypo — závěr z jedné příhody a chybějící base rate
# ═══════════════════════════════════════════════════════════════════════════

def test_no_conclusion_about_body_battery_from_a_single_hypo():
    bb = {"available": True, "low_bb_hypo_pct": 0.0,
          "total_hypos_with_bb": 1, "low_bb_count": 0,
          "bb_before_hypo": [{"hypo_time": "03:12", "hypo_nadir": 3.4,
                              "bb_before": 61.0, "low_bb": False}]}
    markup = _render(advanced={"bb_hypo": bb})
    assert "nepredikuje hypo příhody" not in markup
    assert "Závěr nelze udělat" in markup


def test_report_never_suggests_lowering_the_insulin_dose_from_body_battery():
    """⛔ Report není zdravotnický prostředek a NESMÍ navrhovat dávku.

    Text „Zvazte preventivni opatreni (nizsi davka inzulinu…)" se do
    reportu dostal u statistiky bez základní míry. Ostatní sekce mají
    neutrální formulace od AUDIT-FIX 2026-06 v2 — tahle je dorovnává.
    """
    assert "nizsi davka inzulinu" not in _source(rh)


def test_body_battery_conclusion_needs_enough_events():
    bb = {"available": True, "low_bb_hypo_pct": 60.0,
          "total_hypos_with_bb": 10, "low_bb_count": 6, "bb_before_hypo": []}
    markup = _render(advanced={"bb_hypo": bb})
    assert "Pozorování, ne predikce" in markup
    assert "základní mírou" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  6. Klidová dechová frekvence — baseline se nesmí porovnávat sama se sebou
# ═══════════════════════════════════════════════════════════════════════════

class _FakePoint:
    def __init__(self, value, source="garmin"):
        self.value = value
        self.source = source


def _breathing(resp_min_values: list[float]) -> dict | None:
    """Zavolá ``_calc_breathing_block`` s podstrčeným resolverem."""
    from datetime import date as _date

    real = er._wear_prio.resolve_daily

    async def _fake(db, user_id, metric, frm, to, user_prefs=None):
        if metric == "respiration_min":
            return {_date(2026, 8, 1) + timedelta(days=i): _FakePoint(v)
                    for i, v in enumerate(resp_min_values)}
        return {}

    er._wear_prio.resolve_daily = _fake
    try:
        return asyncio.run(er._calc_breathing_block(
            1, None, _date(2026, 8, 1), _date(2026, 8, 20)))
    finally:
        er._wear_prio.resolve_daily = real


def test_breath_baseline_never_contains_the_days_it_is_compared_with():
    """⛔ Při ≤6 dnech byla baseline průměr VŠECH hodnot včetně posledních tří.

    Rozdíl ``recent − baseline`` se tím systematicky smrskl a skutečný
    vzestup o 3 dechy/min vyšel jako 1,2 → práh 2,0 se nepřekročil a časný
    signál infekce TICHE zmizel právě u pacienta s málo daty.
    """
    out = _breathing([12.0, 12.0, 15.0, 15.0, 15.0])   # 5 dnů = baseline 2 dny
    assert out is not None
    rsp = out["respiration"]
    # Baseline by potřebovala ≥3 dny mimo poslední tři → nevíme.
    assert rsp["elevated_vs_baseline"] is None
    assert rsp["baseline"] is None
    assert rsp["baseline_days"] == 2


def test_breath_elevation_is_detected_once_the_baseline_is_clean():
    out = _breathing([12.0, 12.0, 12.0, 12.0, 15.0, 15.0, 15.0])
    rsp = out["respiration"]
    assert rsp["baseline_days"] == 4
    assert rsp["baseline"] == 12.0
    assert rsp["recent_3d"] == 15.0
    assert rsp["elevated_vs_baseline"] is True


def test_breath_unknown_is_not_rendered_as_fine():
    """⭐ „Nedá se rozhodnout" je jiná informace než „je to v pořádku"."""
    out = _breathing([12.0, 12.0, 15.0, 15.0, 15.0])
    markup = _render(advanced={"breathing": out})
    assert "Porovnání s vlastní baseline zatím nelze udělat" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  7. Pokrytí senzoru — fajfka „splňuje cíl" nad pár procenty času
# ═══════════════════════════════════════════════════════════════════════════

def test_kpi_checkmarks_disappear_under_low_sensor_coverage():
    """⛔ TIR 80 % z 8 % pokrytí není „✓ Splnuje cil".

    Konsenzus ATTD/Battelino 2019 chce ≥70 % pokrytí ze 14 dnů, aby se TIR
    směl interpretovat. Číslo v reportu zůstává, klinické tvrzení mizí.
    """
    markup = _render(sensor_active=8.0, total_readings=90,
                     tir=80.0, tbr1=0.0, tar1=20.0, below=0.0)
    assert "Splňuje cíl" not in markup
    assert "nehodnotitelné (pokrytí 8%)" in markup


def test_kpi_checkmarks_stay_for_a_normal_report():
    markup = _render(sensor_active=95.0, tir=80.0)
    assert "&#10003; Splňuje cíl" in markup


def test_zero_hypo_events_under_low_coverage_says_cannot_rule_out():
    """⛔ „0 hypoglykemii" a „hypoglykemie se neměřily" se nesmí splést."""
    markup = _render(sensor_active=8.0, total_readings=90, tbr1=0.0)
    assert "nelze vyloučit" in markup


def test_zero_hypo_events_with_good_coverage_is_still_a_positive_result():
    """⭐ Nula hypoglykémií je nejlepší možný výsledek — nesmíme ho zamlžit."""
    markup = _render(sensor_active=95.0, tbr1=0.0)
    assert "Žádné hypoglykemické příhody v tomto období" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  8. Stres × glykémie — „nepřítomnost vztahu" není zjištění
# ═══════════════════════════════════════════════════════════════════════════

def test_absence_of_correlation_is_not_sold_as_a_positive_finding():
    """⛔ „To je pozitivni zjisteni" u |r| < 0,3.

    Nepřítomnost LINEÁRNÍHO vztahu v okně ±7,5 min není důkaz nepřítomnosti
    vztahu — a `n` nejsou nezávislá pozorování (sousední vzorky spolu
    souvisí). Od 27. 8. 2026 navíc chodí stres ~3× hustěji, takže `n`
    vzroste, aniž by přibyla informace.
    """
    assert "To je pozitivni zjištění" not in _source(rh)
    markup = _render(advanced={"stress_cgm": {
        "r": 0.05, "n": 1200, "interpretation": "Bez korelace",
        "pairs": [{"stress": 30, "cgm": 6.0}] * 10}})
    assert "To NEznamená, že vztah není" in markup
    assert "nejsou nezávislá pozorování" in markup


# ═══════════════════════════════════════════════════════════════════════════
#  9. Rebound — „nízké riziko" z jedné hypoglykémie
# ═══════════════════════════════════════════════════════════════════════════

#: ⚠️ Tabulka „Pokrocile CGM metriky" (a v ní řádek rebound) se vykresluje
#: jen při ``modd > 0 or lbgi > 0 or hbgi > 0``. B21 (2. 10. 2026): MAGE
#: z reportu odstraněno (B21.6) ⇒ tabulku tu zapíná ``modd``.
def _rebound_adv(total: int, pct: float) -> dict:
    return {"modd": 2.0,
            "rebound_rate": {"rebound_count": 0, "total_hypos": total,
                             "rebound_rate_pct": pct}}


def test_rebound_rate_needs_enough_events_before_calling_it_low_risk():
    markup = _render(advanced=_rebound_adv(1, 0.0))
    assert "Nízké riziko rebound hyperglykemie" not in markup
    # 🟡 D6-4 (5. 10. 2026, S5-06): verdikt zrušen úplně ⇒ místo „Prilis malo
    # prihod pro zaver" popis dat, ze kterého je počet příhod vidět.
    assert "následoval po <b>0</b> z <b>1</b> hypo epizod (0 %)." in markup


def test_rebound_rate_is_reported_when_there_are_enough_events():
    markup = _render(advanced=_rebound_adv(8, 0.0))
    # 🟡 D6-4 (5. 10. 2026, S5-06): číslo se dál ukazuje, ale bez verdiktu
    # („Nizke riziko…" → popis dat).
    assert "Nízké riziko rebound hyperglykemie" not in markup
    assert "následoval po <b>0</b> z <b>8</b> hypo epizod (0 %)." in markup


# ═══════════════════════════════════════════════════════════════════════════
# 10. ⭐ RENDER CELÉHO REPORTU — čtyři profily uživatele
# ═══════════════════════════════════════════════════════════════════════════
#
# ⛔ Žádná varianta nesmí spadnout ANI ukázat falešně uklidňující tvrzení.
# Věty níž jsou přesně ty, které se nesmí objevit nad chybějícími daty.

_FORBIDDEN_WHEN_BLIND = (
    "Noční profil v normě",
    "Ranní profil přijatelný",
    "Odpolední profil v normě",
    "Večerní profil v normě",
    "Žádná post-cvičení hyperglykemie detekována",
    "Žádné významné opakované vzorce nebyly detekovány",
    "Žádné opakující se vzorce hyperglykemie detekovány",
    "nepredikuje hypo příhody",
    "Splňuje cíl",
    "Nízké riziko rebound hyperglykemie",
)


def _blind_advanced() -> dict:
    """Uživatel bez wearables, bez aktivit, s pár CGM čteními."""
    rows = _cgm_series(days=1, per_day=4)
    pairs = [{"date": "2026-08-03", "steps": 12000}]
    return {
        "hypo_risk_blocks": er._calc_hypo_risk_blocks(rows, days=14),
        "tar_risk_blocks": er._calc_tar_risk_blocks(rows, tir_high=10.0),
        # ⭐ Heatmapa se vykreslí (hm_filled >= 50), ale nemá co hodnotit —
        # přesně situace řídkého Libre, kvůli které se sekce zelenala.
        "heatmap_data": _sparse_but_shown_heatmap(),
        "heatmap_patterns": [],
        "tar_clusters": [],
        "exercise_tar": _exercise_tar(pairs, []),
        "activity_glucose": {"available": False, "count": 0,
                             "watch_active": False},
        "bb_hypo": {"available": False, "reason": "Žádné hypo příhody v období",
                    "data_gap": False, "bb_before_hypo": [],
                    "low_bb_hypo_pct": 0},
        "breathing": None,
        "rebound_rate": {"rebound_count": 0, "total_hypos": 1,
                         "rebound_rate_pct": 0.0},
    }


def test_render_user_without_wearables_and_without_activities():
    markup = _render(advanced={"activity_glucose": {"available": False,
                                                    "count": 0,
                                                    "watch_active": False},
                               "breathing": None, "bb_hypo": None})
    assert "<html" in markup.lower()


def test_render_user_with_watch_but_no_activities_gets_one_honest_line():
    """⭐ Pozitivní detekce: hodinky posílaly, ale aktivita nedorazila."""
    markup = _render(advanced={"activity_glucose": {
        "available": False, "count": 0, "watch_active": True}})
    assert "nedorazila žádná dokončená aktivita" in markup


def test_render_user_with_almost_no_cgm_shows_nothing_reassuring():
    """⭐⛔ Nejcennější test: „slepý" report nesmí nikoho uklidnit."""
    markup = _render(advanced=_blind_advanced(),
                     sensor_active=3.0, total_readings=4,
                     tir=100.0, tbr1=0.0, tar1=0.0, below=0.0)
    assert "<html" in markup.lower()
    for phrase in _FORBIDDEN_WHEN_BLIND:
        assert phrase not in markup, f"falesne uklidnujici tvrzení: {phrase}"


def test_render_full_data_user_keeps_all_the_findings():
    """Regrese opačným směrem — opravy nesmí ubrat nic pacientovi s daty."""
    rows = _cgm_series(days=14, per_day=24 * 3)
    _husta = [_row(datetime(2026, 8, 1, tzinfo=timezone.utc) + timedelta(minutes=5 * k), 6.0)
              for k in range(14 * 288)]
    pairs = [{"date": f"2026-08-{d:02d}", "steps": 12000} for d in range(1, 8)]
    markup = _render(
        advanced={
            # 🟡 B20.7 (3. 10. 2026; změna existujícího testu k potvrzení):
            # semafory z hustě měřené řady (≥ 70 % času bloku), viz níž.
            "hypo_risk_blocks": er._calc_hypo_risk_blocks(_husta, days=14),
            "tar_risk_blocks": er._calc_tar_risk_blocks(_husta, tir_high=10.0, days=14),
            "heatmap_data": er._calc_heatmap(rows, tir_high=10.0),
            "heatmap_patterns": [],
            "tar_clusters": [],
            "exercise_tar": _exercise_tar(pairs, rows),
            "rebound_rate": {"rebound_count": 1, "total_hypos": 8,
                             "rebound_rate_pct": 12.5},
        },
        sensor_active=96.0, total_readings=4000)
    assert "&#10003; Splňuje cíl" in markup
    assert "Noc: v cíli (pod 3,9: 0,0 %, pod 3,0: 0,0 %)" in markup  # 🟡 B20.7
    assert "Žádné významné opakované vzorce nebyly detekovány" in markup


@pytest.mark.parametrize("coverage", [0.0, 3.0, 49.9, 50.0, 100.0])
def test_render_never_crashes_across_the_coverage_range(coverage):
    """Práh pokrytí nesmí kdekoli vyhodit výjimku ani prázdný dokument."""
    markup = _render(advanced=_blind_advanced(), sensor_active=coverage)
    assert len(markup) > 5000


# ═══════════════════════════════════════════════════════════════════════════
# 11. ⭐ NOVÉ: noční hypoglykémie po zátěži jako signál k diskusi
# ═══════════════════════════════════════════════════════════════════════════

def _ag_with_late_nocturnal(*, nocturnal: int, evaluable: int) -> dict:
    return {"available": True, "count": 6, "activities": [],
            "hypo_late_count": max(nocturnal, 1), "hypo_late_nocturnal_count": nocturnal,
            "late_evaluable_count": evaluable, "during_evaluable_count": evaluable,
            "after_evaluable_count": evaluable, "low_confidence_count": 0,
            "hypo_during_count": 0, "hypo_after_count": 0, "rescue_count": 0,
            "by_load": {"aerobic": {"label": "Aerobní", "n": 4, "hypo_during": 0,
                                    "hypo_after": 0, "hypo_late": nocturnal}},
            "hypo_threshold": 3.9, "pre_min": 15, "post_min": 360,
            "late_from_min": 240, "late_min": 720, "watch_active": True}


def test_nocturnal_hypo_after_exercise_becomes_a_high_priority_signal():
    """⭐ Nejnebezpečnější jev u sportujícího DM1 patří mezi signály, ne jen
    do tabulky. Mění rozhodování: režim v tréninkové dny (Riddell 2017)."""
    markup = _render(advanced={
        "activity_glucose": _ag_with_late_nocturnal(nocturnal=3, evaluable=6)})
    assert "Noční hypoglykemie po fyzické zátěži" in markup
    assert "Vysoká priorita" in markup
    # ⛔ Žádná konkrétní dávka.
    assert "snizte bazál" not in markup.lower()


def test_the_new_rule_stays_silent_when_nothing_was_evaluable():
    """⛔ Mlčení pravidel se čte jako „nic k řešení" — nesmí vzniknout
    z chybějících dat, jen z naměřené nuly."""
    markup = _render(advanced={
        "activity_glucose": _ag_with_late_nocturnal(nocturnal=2, evaluable=0)})
    assert "Noční hypoglykemie po fyzické zátěži" not in markup


# ═══════════════════════════════════════════════════════════════════════════
# 12. HR trigger aktivního dne nesmí záviset na hustotě vzorkování
# ═══════════════════════════════════════════════════════════════════════════

def test_hr_active_day_requires_elapsed_time_not_just_sample_count():
    """⛔ ČERSTVÝ VÝSKYT TŘÍDY CHYB „MIN(HR)".

    Podmínka byla ``count(*) >= 15`` s komentářem „each HR reading ≈ 1 min".
    Widget v2 posílá od 27. 8. 2026 tep ~3× hustěji, Health Connect umí
    i 1×/30 s → „15 minut v zóně 4/5" by nastalo po 5–7 minutách a běžný den
    by se označil jako tréninkový. Kód proto musí požadovat i ROZPĚTÍ času.
    """
    src = _source(er)
    assert "func.min(_HCHR.timestamp)" in src
    assert "_span_min >= 15.0" in src


# ═══════════════════════════════════════════════════════════════════════════
# 13. Report nesmí spadnout na prázdném Wellness Score
# ═══════════════════════════════════════════════════════════════════════════

def test_stress_data_without_wellness_scores_does_not_crash_the_report():
    """🔴 Pád celého reportu: sekce se vykreslila při `stress_r is not None`,
    ale průměr Wellness Score se počítal bezpodmínečně přes `pystats.mean`
    nad PRÁZDNÝM seznamem → StatisticsError. Uživatel se stresem z hodinek
    a bez CGM tím shodil celý dokument."""
    markup = _render(advanced={
        "stress_cgm": {"r": 0.05, "n": 40, "interpretation": "Bez korelace",
                       "pairs": [{"stress": 30, "cgm": 6.0}] * 10},
        "wellness_scores": []})
    assert "Průměrné score: <b>&#8212;</b>" in markup


# ═══════════════════════════════════════════════════════════════════════════
# 14. Strukturální pojistky nad zdrojovým kódem
# ═══════════════════════════════════════════════════════════════════════════

def test_risk_blocks_carry_the_reading_count_out():
    """⛔ Bez ``n`` se report nikdy nedozví, že blok nemá data."""
    src = _source(er)
    assert "RISK_BLOCK_MIN_READINGS" in src
    assert '"nodata"' in src


def test_traffic_light_config_knows_the_grey_state():
    """Bez toho by ``_hrb_risk_cfg[blk["risk"]]`` shodilo render KeyError."""
    src = _source(rh)
    assert src.count('"nodata": ("&#9898;"') == 2


# ═══════════════════════════════════════════════════════════════════════════
# 15. GRI a Wellness Score nad nulou dat (2026-08-28)
# ═══════════════════════════════════════════════════════════════════════════

def test_gri_zone_is_not_green_when_the_sensor_barely_ran():
    """⛔ GRI = 0 nad nulou čtení spadne do zóny „green" → report psal
    „GRI: Vyborna" u pacienta, kde senzor neměřil.

    Oprava „fajfka nad nedostatečným pokrytím" z 27. 8. GRI vynechala. Číslo
    zůstává, zelená nálepka ne (stejný `_kpi_thin` práh jako TIR/GMI/CV/TITR).
    """
    markup = _render(sensor_active=2.0, total_readings=30, tir=0.0,
                     tbr1=0.0, tar1=0.0, below=0.0)
    assert "Výborná" not in markup, "zelená nalepka GRI nad nulou dat"
    assert "nehodnotitelné (pokrytí 2%)" in markup


def test_gri_zone_label_survives_good_coverage():
    """Pozitivní detekce: při plném pokrytí musí nálepka zůstat normální."""
    markup = _render(sensor_active=96.0, total_readings=4000, tir=80.0,
                     tbr1=0.0, tar1=20.0, below=0.0)
    # 🟡 D6-5 (5. 10. 2026, S5-93): slovní zóna „Vyborna" → „zona A" (GRI L4-06).
    assert ">zóna A<sup" in markup


def test_wellness_score_is_unavailable_without_any_cgm_reading():
    """⛔ Skóre má náhradní hodnotu u KAŽDÉ složky, takže nad prázdným
    obdobím vycházelo 62/100 „Dobrý" a „Bez hypo: 14 ze 14 dnů".

    To druhé je přímá nepravda: 14 dnů bez hypoglykémie u někoho, kdo
    14 dnů neměřil. Bez CGM čtení se skóre nepočítá.
    """
    empty = er._calc_gbite_wellness(
        tir=0.0, period_days=14, hypo_events=[],
        oura_readiness=None, oura_sleep_score=None, oura_hrv_trend=None,
        cgm_readings=0)
    assert empty["score"] == 0
    assert empty["unavailable"] is True
    assert empty["components"]["hypo_free"]["days"] is None

    # ...a šablona takový box vůbec nevykreslí (gate `_gw_score > 0`)
    markup = _render(sensor_active=0.0, total_readings=0, tir=0.0,
                     tbr1=0.0, tar1=0.0, below=0.0,
                     advanced={"gbite_wellness": empty})
    assert "GlucoBite Wellness Score" not in markup


def test_wellness_score_still_computed_when_cgm_data_exists():
    """Pozitivní detekce: s daty se skóre počítá dál a beze změny."""
    ok = er._calc_gbite_wellness(
        tir=75.0, period_days=14, hypo_events=[],
        oura_readiness=None, oura_sleep_score=None, oura_hrv_trend=None,
        cgm_readings=4000)
    assert ok["score"] > 0
    assert "unavailable" not in ok
    assert ok["components"]["hypo_free"]["days"] == 14
