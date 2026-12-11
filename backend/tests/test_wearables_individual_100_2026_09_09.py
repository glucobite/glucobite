"""Wearables — INDIVIDUÁLNÍ 100 % + Vlna 0 server (2026-09-09, odpoledne).

⭐ ZADÁNÍ MAJITELE (doslova):
  „Musíme se řídit tím, co uživatel sbírá. Pokud sbírám Oura ring a Garmin
  data, tyhle dvě dohromady dají 100 %. Pokud hodinky na noc sundávám, tak tam
  bude nějaký úbytek dat a ten by se měl v hodnocení promítnout — individuálně
  u každého člověka. Sekce reportu: mám data → zobrazuju; nemám data → nechám
  nadpis a text, že daný uživatel je nesbírá."

⛔ PRAVIDLA, KTERÁ TESTY VYNUCUJÍ
  1. Wellness = jen ze zdrojů, které pacient MÁ; bez prstenu je jeho sestava
     „CGM" a skóre pro ni ÚPLNÉ (⛔ ne „2 z 5 složek").
  2. Kvalita dat = per zdroj, který má, 100 % = jeho NEJLEPŠÍ DEN v období;
     zdroj, který nemá, do ní nevstupuje; bez zdroje = None, ⛔ ne číslo.
  3. Sekce se NEMAŽOU: nadpis + „Tato data pacient nesbírá" ⇄ „Data za toto
     období chybí" — dva různé texty.
  4. U skóre vždy stojí, z čeho se počítalo, a že se nedá srovnávat mezi pacienty.
  5. Vlna 0 server: coverage / source-freshness / wearables.daily vrací zdroj
     JEN tomu, kdo ho má → mobilní „📡 data chybí" zmlkne bez APK. Garmin
     watchdog „spárováno, neteče".
  6. ⛔ Nic z toho nesahá na IOB / bolus / alarmy glykémie.

⚠️ Testy běží BEZ DB (``--noconftest``); ``report_html`` vyžaduje Python 3.12.

    DATABASE_URL=... JWT_SECRET_KEY=... python -m pytest \\
        tests/test_wearables_individual_100_2026_09_09.py -q --noconftest
"""
from __future__ import annotations

import asyncio
import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import proactive_alerts_service as pas
from services import wearable_source_registry as wsr
from tasks import wearables_sync as ws


@pytest.fixture(scope="session")
def setup_schema():
    yield


def _run(coro):
    return asyncio.run(coro)


# ═══════════════════════════════════════════════════════════════════════════
#  Falešná DB — routuje podle textu SQL
# ═══════════════════════════════════════════════════════════════════════════

class _Res:
    def __init__(self, scalar=None, rows=None):
        self._s, self._rows = scalar, rows or []

    def scalar(self):
        return self._s

    def scalar_one_or_none(self):
        return self._s

    def all(self):
        return list(self._rows)

    def fetchall(self):
        return list(self._rows)


class RoutingDb:
    """``rules`` = seznam (predikát nad SQL textem, výsledek). První shoda vyhrává."""

    def __init__(self, rules):
        self.rules = rules
        self.stmts: list[str] = []

    async def execute(self, stmt):
        sql = str(stmt)
        self.stmts.append(sql)
        for pred, res in self.rules:
            if pred(sql):
                return res() if callable(res) else res
        return _Res(None, [])


def _has(*words):
    def _p(sql: str) -> bool:
        low = sql.lower()
        return all(w.lower() in low for w in words)
    return _p


def _own(**connected):
    return {k: wsr.SourceOwnership(key=k, label=wsr.label_for(k), connected=v)
            for k, v in connected.items()}


def _overview(*, oura=None, garmin=None, hc=None, days=None):
    return wsr.build_overview(_own(oura=oura, garmin=garmin, health_connect=hc), days or {})


# ═══════════════════════════════════════════════════════════════════════════
#  1. Kvalita dat — 100 % = nejlepší den pacienta
# ═══════════════════════════════════════════════════════════════════════════

D0 = date(2026, 9, 1)


def test_quality_best_day_is_100_and_others_are_relative():
    """Hodinky 3 dny: 960, 640 (sundané na noc), 0 (nenošené) →
    best = 960 (100 %), 640 → 66,7 %, 0 → 0 % ⇒ průměr 55,6 %."""
    q = wsr.data_quality_from_volumes({D0: 960, D0 + timedelta(1): 640}, D0, D0 + timedelta(2))
    assert q["best_day"] == "2026-09-01" and q["best_day_volume"] == 960
    assert q["daily_pct"]["2026-09-01"] == 100.0
    assert q["daily_pct"]["2026-09-02"] == 66.7
    assert q["daily_pct"]["2026-09-03"] == 0.0
    assert q["quality_pct"] == 55.6
    assert q["days_with_data"] == 2 and q["days_total"] == 3


def test_quality_user_who_always_wears_16h_has_100_percent():
    """⭐ Klíč modelu: kdo nosí hodinky VŽDY 16 h, má normál 16 h → 100 %,
    ⛔ ne 67 % vůči 24 h."""
    vols = {D0 + timedelta(i): 960 for i in range(7)}
    q = wsr.data_quality_from_volumes(vols, D0, D0 + timedelta(6))
    assert q["quality_pct"] == 100.0


def test_quality_without_any_data_is_zero_not_none_and_has_no_best_day():
    q = wsr.data_quality_from_volumes({}, D0, D0 + timedelta(4))
    assert q["quality_pct"] == 0.0 and q["best_day"] is None
    assert q["days_with_data"] == 0 and q["days_total"] == 5


def test_build_data_quality_excludes_sources_patient_does_not_have():
    """Oura used 80 %, Garmin ⚪ nemá, HC ⚪ nemá → celkem 80 % (⛔ ne 27 %)."""
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 10})
    dq = wsr.build_data_quality(ov, {"oura": {"quality_pct": 80.0, "best_day": "2026-09-01",
                                              "best_day_volume": 280, "days_with_data": 10,
                                              "days_total": 14}})
    assert dq["overall_pct"] == 80.0
    assert [s["key"] for s in dq["sources"]] == ["oura"]
    assert dq["basis"] == ["Oura Ring"]
    assert "nelze ji srovnávat mezi pacienty" in dq["disclaimer"]
    assert "nejlepší den" in dq["disclaimer"]


def test_build_data_quality_two_sources_average_and_connected_no_data_is_zero():
    """Oura 80 % + Garmin připojený bez dat (0 %) → 40 %. Majitel: „tyhle dvě
    dohromady dají 100 %"."""
    ov = _overview(oura=True, garmin=True, hc=None, days={"oura": 10, "garmin": 0})
    dq = wsr.build_data_quality(ov, {"oura": {"quality_pct": 80.0}})
    by = {s["key"]: s for s in dq["sources"]}
    assert by["garmin"]["quality_pct"] == 0.0 and by["garmin"]["state"] == "connected_no_data"
    assert dq["overall_pct"] == 40.0
    assert by["garmin"]["volume_unit"] == "minutových vzorků"


def test_build_data_quality_without_any_source_is_none_not_a_number():
    """⛔ Bez jediného zdroje se NIKDY nedosazuje číslo."""
    dq = wsr.build_data_quality(_overview(oura=False, garmin=False, hc=None), {})
    assert dq["overall_pct"] is None and dq["sources"] == []


def test_build_report_data_quality_queries_group_by_local_day():
    """DB varianta: Oura used → dotaz na vzorky tepu per LOKÁLNÍ den
    (timezone + group by), výsledek ze skutečných řádků."""
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 3})
    db = RoutingDb([
        (_has("oura_heartrate", "group by"),
         _Res(rows=[(D0, 200), (D0 + timedelta(1), 100)])),
    ])
    pf = datetime(2026, 8, 31, 22, tzinfo=timezone.utc)   # 1. 9. 00:00 Praha
    pt = datetime(2026, 9, 3, 22, tzinfo=timezone.utc)    # 4. 9. 00:00 Praha → 1.–3. 9.
    dq = _run(wsr.build_report_data_quality(db, 7, pf, pt, ov, tz_name="Europe/Prague"))
    o = dq["sources"][0]
    assert o["best_day_volume"] == 200 and o["days_total"] == 3
    assert o["quality_pct"] == 50.0   # (100 + 50 + 0) / 3
    sql = "\n".join(db.stmts)
    assert "timezone(" in sql and "GROUP BY" in sql.upper()
    assert "garmin_realtime_readings" not in sql   # ⚪ Garmin nemá → nedotazuje se


# ═══════════════════════════════════════════════════════════════════════════
#  2. Wellness — sestava pacienta = jeho 100 %
# ═══════════════════════════════════════════════════════════════════════════

def _gw(**kw):
    base = dict(tir=70.0, period_days=14, hypo_events=[], oura_readiness=None,
                oura_sleep_score=None, oura_hrv_trend=None, cgm_readings=4000)
    base.update(kw)
    return er._calc_gbite_wellness(**base)


def test_wellness_without_oura_is_complete_for_cgm_setup():
    """⭐ Bez prstenu: sestava CGM (2 složky), skóre ÚPLNÉ, ⛔ nic nechybí."""
    w = _gw(oura_state="not_used")
    cf = w["computed_from"]
    assert w["score"] == 100
    assert w["partial"] is False and cf["complete_for_setup"] is True
    assert cf["expected"] == ["tir", "hypo_free"] and cf["n_expected"] == 2
    assert cf["not_collected"] == ["readiness", "sleep", "hrv_trend"]
    assert cf["missing_data"] == []
    assert cf["sources"] == ["CGM"] and cf["basis"] == "cgm"
    assert w["components"]["readiness"]["status"] == "not_collected"
    assert "recovery" not in w["interpretation"].lower()


def test_wellness_with_oura_connected_but_no_data_is_missing_data_not_not_collected():
    """⛔ Prsten má, data chybí → složky jsou V SESTAVĚ (n_expected 5), chybí
    data → `partial`. To je kvalita dat, ne „nesbírá"."""
    w = _gw(oura_state="connected_no_data")
    cf = w["computed_from"]
    assert cf["n_expected"] == 5 and cf["n_included"] == 2
    assert cf["missing_data"] == ["readiness", "sleep", "hrv_trend"]
    assert cf["not_collected"] == []
    assert w["partial"] is True and cf["basis"] == "cgm+oura"
    assert w["score"] == 100   # ⛔ ale žádná náhradní hodnota — jen z CGM


def test_wellness_with_oura_used_and_short_hrv_marks_only_trend_missing():
    w = _gw(oura_state="used", oura_readiness=50, oura_sleep_score=50, oura_hrv_trend=None)
    cf = w["computed_from"]
    assert cf["missing_data"] == ["hrv_trend"] and cf["n_expected"] == 5
    assert w["score"] == 79   # (30+20+10+7,5)/85 — jako včera, číslo se nemění


def test_wellness_full_setup_number_unchanged_and_recovery_interpreted():
    w = _gw(oura_state="used", oura_readiness=80, oura_sleep_score=70, oura_hrv_trend="stabilni")
    assert w["score"] == 88 and w["partial"] is False
    assert w["computed_from"]["complete_for_setup"] is True
    assert "recovery" in w["interpretation"].lower()


def test_wellness_same_cgm_scores_the_same_regardless_of_ring_ownership():
    """⭐ Skok po koupi prstenu = změna SESTAVY, ne zdraví. Stejná glykémie bez
    prstenu a s prstenem (bez dat) dá stejné číslo; liší se jen popis."""
    a = _gw(oura_state="not_used", tir=50.0)
    b = _gw(oura_state="connected_no_data", tir=50.0)
    assert a["score"] == b["score"]
    assert a["computed_from"]["basis"] != b["computed_from"]["basis"]


def test_wellness_never_substitutes_a_value_for_missing_ring():
    """🪤 Mutační kotva: TIR 70 % + 7 hypo dnů bez prstenu = (30 + 10) / 50 = 80.
    Kdyby se za prsten dosadilo 50/50/0,6 (stará chyba), vyšlo by
    (30 + 10 + 10 + 7,5 + 9) / 100 = 67 — ⛔ jiné číslo. (Dřívější kotva s TIR
    35 % byla slabá: náhrada 50 = poměr 0,5 = shoda náhodou.)"""
    hypos = [{"start_date_local": f"2026-09-{d:02d}"} for d in range(1, 8)]
    for st in ("not_used", "connected_no_data", None):
        assert _gw(oura_state=st, tir=70.0, hypo_events=hypos)["score"] == 80
    # a jen s readiness náhradou (50) by to bylo (30+10+10)/70 = 71
    assert _gw(oura_state="not_used", tir=70.0, hypo_events=hypos)["score"] != 71


# ═══════════════════════════════════════════════════════════════════════════
#  3. Sekce bez obsahu — dva texty
# ═══════════════════════════════════════════════════════════════════════════

def test_absence_two_distinct_texts():
    assert wsr.ABSENT_TEXT_NOT_COLLECTED != wsr.ABSENT_TEXT_NO_DATA
    ov_none = _overview(oura=False, garmin=False, hc=None)
    a = wsr.absence_for(("garmin",), ov_none)
    assert a["kind"] == "not_collected" and a["text"] == "Tato data pacient nesbírá"
    assert a["hint"] == ""
    ov_nd = _overview(oura=False, garmin=True, hc=None, days={"garmin": 0})
    b = wsr.absence_for(("garmin",), ov_nd)
    assert b["kind"] == "no_data" and b["text"] == "Data za toto období chybí"
    assert "widget GlucoBite" in b["hint"]
    # používá → sekce si rozhoduje sama; bez přehledu → staré chování
    assert wsr.absence_for(("garmin",), _overview(garmin=True, days={"garmin": 5})) is None
    assert wsr.absence_for(("garmin",), None) is None


def test_absence_mixed_sources_prefers_connected_no_data_over_not_collected():
    """Spánek měří Oura i Garmin; Ouru nemá, Garmin má bez dat → ⛔ „chybí"."""
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 0})
    a = wsr.absence_for(("oura", "garmin", "health_connect"), ov)
    assert a["kind"] == "no_data" and a["devices"] == ["hodinky Garmin"]


# ═══════════════════════════════════════════════════════════════════════════
#  4. HTML — co lékařka vidí
# ═══════════════════════════════════════════════════════════════════════════

def _render(advanced: dict) -> str:
    now = datetime.now(timezone.utc)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0}, "tir_std_pct": 80.0}
    adv.update(advanced)
    data = er.ReportDataResponse(
        period_days=14, period_from=now.isoformat(), period_to=now.isoformat(),
        generated_at=now.isoformat(),
        cgm=er.ReportCGMData(tir_percent=80.0, tbr1_percent=1.0, tar1_percent=19.0,
                             below_target_percent=1.0, total_readings=4000,
                             avg_glucose=6.5, sensor_active_percent=95.0),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(has_garmin_data=False),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def _dsu(ov):
    return er._build_data_sources_used(
        has_garmin=False, oura_avail=False, oura_days=0, hr_days=0, stress_days=0,
        steps_days=0, sleep_nights=0, bp_count=0, has_insulin=True, cgm_pct=90.0,
        meal_cnt=10, period_days=14, cgm_source="dexcom", wearable_overview=ov)


def _adv(ov, *, wellness=None, dq=None):
    return {
        "wearable_sources": ov,
        "data_sources_used": _dsu(ov),
        "gbite_wellness": wellness or _gw(oura_state=wsr.states_by_key(ov).get("oura")),
        "wearable_data_quality": dq,
        "wellness_scores": [{"date": "2026-09-01", "score": 57, "tir_pct": 80.0,
                             "is_red_flag": False, "max_points": 70, "has_wearable": False}],
        "stress_cgm": {"r": None, "n": 0, "interpretation": "nedostatek dat"},
    }


def test_html_no_wearables_keeps_headings_and_says_not_collected():
    """⛔ Sekce se nemažou: nadpisy Oura / Body Battery / Dech zůstávají a pod
    nimi je „Tato data pacient nesbírá" — ⛔ nikde „Data za toto období chybí"."""
    ov = _overview(oura=False, garmin=False, hc=None)
    m = _render(_adv(ov))
    # 🟡 D7-6 (6. 10. 2026, S5-43): nadpis „Body Battery x Riziko hypoglykemie"
    # → „Body Battery x hypoglykemie"; pojistka „nadpisy zůstávají" beze změny.
    for heading in ("Oura Ring &#8212; noční recovery", "Body Battery x hypoglykemie",
                    "Dech a saturace", "Doplňková analýza",
                    "Spánek x Ranní glykem.", "Fyzická aktivita x Glykemie"):
        assert heading in m, heading
    assert "Body Battery x Riziko hypoglykemie" not in m
    assert m.count("Tato data pacient nesbírá") >= 5
    assert "Data za toto období chybí" not in m
    assert "Noste Garmin" not in m
    # Wellness: sestava CGM, úplné, s disclaimerem
    assert "Skóre se u tohoto pacienta počítá z: CGM</b>" in m
    assert "z 5 složek" not in m
    assert "nelze srovnávat mezi pacienty" in m
    assert "Wellness: 100/100 (CGM)" in m
    # Kvalita dat bez zdroje = žádné číslo
    assert "Kvalita dat z nositelné elektroniky" not in m


def test_html_garmin_connected_without_data_says_data_missing_with_hint():
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 0})
    dq = wsr.build_data_quality(ov, {})
    m = _render(_adv(ov, dq=dq))
    assert "Data za toto období chybí" in m
    assert "zařízení je připojené (hodinky Garmin)" in m
    assert "widget GlucoBite" in m
    # Body Battery: ⛔ chybí (ne ⚪ nesbírá); Oura: ⚪ nesbírá
    # 🟡 D7-6 (6. 10. 2026, S5-43): kotva podle nového nadpisu (dřív „x Riziko hypoglykemie").
    assert "Body Battery x Riziko hypoglykemie" not in m
    bb = m[m.index("Body Battery x hypoglykemie"):][:900]
    assert "Data za toto období chybí" in bb and "nesbírá" not in bb
    oura = m[m.index("Oura Ring &#8212; noční recovery"):][:900]
    assert "Tato data pacient nesbírá" in oura
    # kvalita dat: připojený zdroj bez dat = 0 %
    assert "Kvalita dat z nositelné elektroniky: <span style=\"color:#C62828\">0&nbsp;%" in m


def test_html_oura_used_shows_setup_quality_and_best_day_disclaimer():
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 12})
    dq = wsr.build_data_quality(ov, {"oura": {"quality_pct": 83.3, "best_day": "2026-09-05",
                                              "best_day_volume": 288, "days_with_data": 12,
                                              "days_total": 14}})
    w = _gw(oura_state="used", oura_readiness=80, oura_sleep_score=70, oura_hrv_trend="stabilni")
    m = _render(_adv(ov, wellness=w, dq=dq))
    assert "Skóre se u tohoto pacienta počítá z: CGM + Oura Ring</b>" in m
    assert "Wellness: 88/100 (CGM + Oura Ring)" in m
    assert "Kvalita dat z nositelné elektroniky: <span style=\"color:#2E7D32\">83&nbsp;%" in m
    assert "100 % = nejlepší den pacienta" in m
    assert "288 vzorků tepu" in m
    assert "Kvalita dat wearables: 83%" in m   # lékařský souhrn
    assert "nelze ji srovnávat mezi pacienty" in m


def test_html_oura_used_but_hrv_short_says_data_missing_for_that_component():
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 12})
    w = _gw(oura_state="used", oura_readiness=80, oura_sleep_score=70, oura_hrv_trend=None)
    m = _render(_adv(ov, wellness=w))
    assert "data za toto období chybí (trend HRV potřebuje" in m
    assert "Složky HRV trend: data za toto období chybí" in m
    assert "4 z 5 složek" in m


def test_html_legacy_wellness_json_without_expected_still_renders():
    """Starší JSON (bez `expected`/`status`) → plná sestava, nic nespadne."""
    legacy = {"score": 88, "interpretation": "x", "components": {
        "tir": {"contribution": 30, "weight": 30}, "hypo_free": {"contribution": 20, "weight": 20},
        "readiness": {"contribution": 16, "weight": 20}, "sleep": {"contribution": 10, "weight": 15},
        "hrv_trend": {"contribution": 12, "weight": 15}}}
    m = _render({"gbite_wellness": legacy})
    assert "GlucoBite Wellness Score" in m
    assert "počítá z: CGM + Oura Ring" in m


def test_report_html_has_no_hardcoded_wearable_source_list():
    src = Path(rh.__file__).read_text(encoding="utf-8")
    assert '{"oura": "Oura", "garmin": "Garmin"' not in src
    assert '["oura", "garmin", "health_connect"]' not in src
    # texty pro chybějící obsah jdou z registru, ne opsané
    assert "ABSENT_TEXT_NO_DATA" in src and "ABSENT_TEXT_NOT_COLLECTED" in src


# ═══════════════════════════════════════════════════════════════════════════
#  5. Vlna 0 — coverage / freshness / wearables.daily řídí vlastnictví
# ═══════════════════════════════════════════════════════════════════════════

def test_is_configured_rule():
    assert wsr.is_configured(True, False) is True     # má, i bez dat
    assert wsr.is_configured(False, True) is False    # odpojil — data v DB nerozhodují
    assert wsr.is_configured(None, True) is True      # HC: rozhodují data
    assert wsr.is_configured(None, False) is False


@pytest.mark.parametrize("kw,expected", [
    (dict(configured=False, ever=True, coverage_pct=0, gap_days=40, since_days=None), (None, False)),
    (dict(configured=True, ever=True, coverage_pct=90, gap_days=1, since_days=100), ("ok", False)),
    (dict(configured=True, ever=True, coverage_pct=20, gap_days=1, since_days=100), ("gap", True)),
    (dict(configured=True, ever=True, coverage_pct=90, gap_days=5, since_days=100), ("gap", True)),
    (dict(configured=True, ever=False, coverage_pct=0, gap_days=None, since_days=10), ("never_arrived", True)),
    (dict(configured=True, ever=False, coverage_pct=0, gap_days=None, since_days=2), ("pending", False)),
    (dict(configured=True, ever=False, coverage_pct=0, gap_days=None, since_days=None), ("pending", False)),
])
def test_classify_coverage(kw, expected):
    assert pas.classify_coverage(no_attention=False, **kw) == expected


def test_classify_coverage_health_connect_never_needs_attention():
    assert pas.classify_coverage(configured=True, ever=True, coverage_pct=0, gap_days=30,
                                 since_days=None, no_attention=True) == ("gap", False)


def _coverage_db(*, oura_token=0, garmin_token=0, oura_last=None, garmin_last=None,
                 hc_last=None, oura_since=None, garmin_since=None):
    return RoutingDb([
        (_has("count", "oura_tokens"), _Res(oura_token)),
        (_has("count", "device_tokens"), _Res(garmin_token)),
        (_has("min(oura_tokens.created_at"), _Res(oura_since)),
        (_has("min(device_tokens.created_at"), _Res(garmin_since)),
        (_has("max(oura_daily_sleep.date"), _Res(oura_last)),
        (_has("max(garmin_daily_data.date"), _Res(garmin_last)),
        (_has("max(health_connect_daily.date"), _Res(hc_last)),
        (_has("oura_daily_sleep.date"), _Res(rows=[])),
        (_has("garmin_daily_data.date"), _Res(rows=[])),
        (_has("health_connect_daily.date"), _Res(rows=[])),
    ])


def test_coverage_disconnected_source_with_old_data_is_omitted_entirely():
    """🔴 Jádro rozboru (B-01): Oura odpojená (token pryč), data před 30 dny v
    DB → dřív `needs_attention=True` navždy ⇒ „📡 Oura: data chybí" každý den.
    Teď: řádek v odpovědi VŮBEC NENÍ ⇒ mobil mlčí, bez APK."""
    today = date.today()
    db = _coverage_db(oura_token=0, garmin_token=0, oura_last=today - timedelta(days=30))
    rows = _run(pas.compute_wearables_coverage(db, 7))
    assert rows == []


def test_coverage_connected_source_with_gap_still_alerts():
    today = date.today()
    db = _coverage_db(oura_token=1, oura_last=today - timedelta(days=30),
                      oura_since=datetime.now(timezone.utc) - timedelta(days=200))
    rows = {r["source"]: r for r in _run(pas.compute_wearables_coverage(db, 7))}
    assert set(rows) == {"oura"}
    assert rows["oura"]["needs_attention"] is True and rows["oura"]["state"] == "gap"
    assert rows["oura"]["configured"] is True


def test_coverage_connected_never_arrived_after_a_week_is_visible():
    """Dřív neviditelný stav: token 10 dní, nikdy nic → `never_arrived`."""
    db = _coverage_db(garmin_token=1, garmin_since=datetime.now(timezone.utc) - timedelta(days=10))
    rows = {r["source"]: r for r in _run(pas.compute_wearables_coverage(db, 7))}
    assert rows["garmin"]["state"] == "never_arrived" and rows["garmin"]["needs_attention"] is True
    # čerstvě spárováno → pending, ⛔ nehlásit
    db2 = _coverage_db(garmin_token=1, garmin_since=datetime.now(timezone.utc) - timedelta(days=1))
    rows2 = {r["source"]: r for r in _run(pas.compute_wearables_coverage(db2, 7))}
    assert rows2["garmin"]["state"] == "pending" and rows2["garmin"]["needs_attention"] is False


def test_coverage_health_connect_row_from_data_but_never_attention():
    today = date.today()
    db = _coverage_db(hc_last=today - timedelta(days=30))
    rows = {r["source"]: r for r in _run(pas.compute_wearables_coverage(db, 7))}
    assert set(rows) == {"health_connect"}
    assert rows["health_connect"]["ever"] is True
    assert rows["health_connect"]["needs_attention"] is False


def test_coverage_iterates_registry_not_a_local_list():
    src = Path(pas.__file__).read_text(encoding="utf-8")
    assert '("oura", "Oura", OuraDailySleep)' not in src
    assert "all_sources()" in src


class _User:
    id = 7


def _freshness_db(*, oura_token=0, garmin_token=0, garmin_last=None, oura_hr_last=None):
    return RoutingDb([
        (_has("count", "oura_tokens"), _Res(oura_token)),
        (_has("count", "device_tokens"), _Res(garmin_token)),
        (_has("min(oura_tokens.created_at"), _Res(None)),
        (_has("min(device_tokens.created_at"), _Res(None)),
        (_has("max(garmin_realtime_readings.timestamp"), _Res(garmin_last)),
        (_has("max(oura_heartrate.timestamp"), _Res(oura_hr_last)),
        (_has("max(oura_daily_sleep.bedtime_end"), _Res(None)),
        (_has("max(oura_daily_sleep.created_at"), _Res(None)),
        (_has("from oura_tokens"), _Res(None)),   # _oura_token_dead → žádný token
    ])


def test_source_freshness_omits_disconnected_garmin_with_stale_data():
    """🔴 B-03: Garmin odpojený (token revoked), poslední data před 3 dny →
    dřív `stale=True, ever=True` ⇒ „⚠️ Garmin: data nepřicházejí" à 6 h.
    Teď řádek není. Připojený Garmin se stejnými daty řádek MÁ a je stale."""
    from routers import statistics as st

    old = datetime.now(timezone.utc) - timedelta(days=3)
    resp = _run(st.get_source_freshness(current_user=_User(), db=_freshness_db(garmin_last=old)))
    assert [s.key for s in resp.sources] == []

    resp2 = _run(st.get_source_freshness(current_user=_User(),
                                         db=_freshness_db(garmin_token=1, garmin_last=old)))
    g = {s.key: s for s in resp2.sources}["garmin"]
    assert g.stale is True and g.ever is True and g.configured is True and g.state == "stale"
    assert g.expected_interval_min == 30 and g.kind == "realtime"


def test_source_freshness_connected_never_arrived_and_thresholds_from_registry():
    from routers import statistics as st

    resp = _run(st.get_source_freshness(current_user=_User(),
                                        db=_freshness_db(oura_token=1)))
    o = {s.key: s for s in resp.sources}["oura"]
    assert o.ever is False and o.stale is False and o.state == "never_arrived"
    assert o.expected_interval_min == 1440 and o.kind == "daily"
    # prahy nejsou v routeru
    src = Path(st.__file__).read_text(encoding="utf-8")
    assert '("garmin", "Garmin", GarminRealtimeReading' not in src


def test_wearables_daily_splits_missing_and_not_configured(monkeypatch):
    from routers import wearables as wr

    async def _no_data(db, uid, metric, f, t, user_prefs=None):
        return {}

    async def _ov(db, uid, pf, pt, tz_name="Europe/Prague"):
        return _overview(oura=True, garmin=False, hc=None, days={"oura": 0})

    monkeypatch.setattr(wr._wp, "resolve_daily", _no_data)
    monkeypatch.setattr(wr._wsr, "build_report_overview", _ov)
    db = RoutingDb([(_has("data_source_preferences"), _Res(None))])
    out = _run(wr.get_wearable_daily(days=7, metrics="hrv,stress,steps",
                                     current_user=_User(), db=db))
    assert "hrv" in out.missing               # ⛔ Ouru má, nic nedorazilo
    assert "stress" in out.not_configured     # ⚪ Garmin nemá
    assert "stress" not in out.missing
    assert "steps" in out.not_configured      # kroky = Garmin / HC, nemá ani jedno


def test_wearables_daily_falls_back_to_missing_when_overview_fails(monkeypatch):
    from routers import wearables as wr

    async def _no_data(db, uid, metric, f, t, user_prefs=None):
        return {}

    async def _boom(*a, **k):
        raise RuntimeError("db down")

    monkeypatch.setattr(wr._wp, "resolve_daily", _no_data)
    monkeypatch.setattr(wr._wsr, "build_report_overview", _boom)
    db = RoutingDb([(_has("data_source_preferences"), _Res(None))])
    out = _run(wr.get_wearable_daily(days=7, metrics="stress", current_user=_User(), db=db))
    assert out.missing == ["stress"] and out.not_configured == []


# ═══════════════════════════════════════════════════════════════════════════
#  6. Garmin watchdog „spárováno, ale neteče"
# ═══════════════════════════════════════════════════════════════════════════

NOW = datetime(2026, 9, 9, 12, 0, tzinfo=timezone.utc)


def test_classify_garmin_ingest():
    h = timedelta(hours=1)
    assert ws.classify_garmin_ingest(connected=False, last_data=None, since=None, now=NOW)[0] == "not_connected"
    assert ws.classify_garmin_ingest(connected=True, last_data=NOW - 5 * h, since=None, now=NOW)[0] == "ok"
    assert ws.classify_garmin_ingest(connected=True, last_data=NOW - 49 * h, since=None, now=NOW)[0] == "stale"
    assert ws.classify_garmin_ingest(connected=True, last_data=None, since=NOW - 49 * h, now=NOW)[0] == "never_arrived"
    assert ws.classify_garmin_ingest(connected=True, last_data=None, since=NOW - 3 * h, now=NOW)[0] == "pending"


def _watchdog_db(*, token=1, last_data=None, since=None, last_seen=None):
    return RoutingDb([
        (_has("count", "device_tokens"), _Res(token)),
        (_has("max(garmin_realtime_readings.timestamp"), _Res(last_data)),
        (_has("min(device_tokens.created_at"), _Res(since)),
        (_has("max(device_tokens.last_seen_at"), _Res(last_seen)),
    ])


def test_garmin_watchdog_logs_error_only_for_paired_watch_without_data(monkeypatch):
    calls: list[dict] = []
    monkeypatch.setattr(ws.logger, "error", lambda msg, **kw: calls.append({"msg": msg, **kw}))
    ws._last_garmin_stale_log.clear()

    # ⚪ nemá hodinky → ticho
    assert _run(ws._check_garmin_ingest_health(_watchdog_db(token=0), 1, NOW)) == "not_connected"
    assert calls == []
    # ✅ teče → ticho
    assert _run(ws._check_garmin_ingest_health(
        _watchdog_db(last_data=NOW - timedelta(hours=2)), 1, NOW)) == "ok"
    assert calls == []
    # ⛔ spárováno, 3 dny nic, hodinky se ale ozývají → ERROR + watch_pinging
    st = _run(ws._check_garmin_ingest_health(
        _watchdog_db(last_data=NOW - timedelta(days=3), last_seen=NOW - timedelta(hours=1)), 1, NOW))
    assert st == "stale" and len(calls) == 1
    assert calls[0]["msg"] == "wearables.garmin.ingest_stale"
    assert calls[0]["watch_pinging"] is True
    # throttle 12 h: druhý tik hned potom nekřičí
    _run(ws._check_garmin_ingest_health(
        _watchdog_db(last_data=NOW - timedelta(days=3)), 1, NOW + timedelta(hours=1)))
    assert len(calls) == 1
    # ⛔ nikdy nic, token 10 dní
    ws._last_garmin_stale_log.clear()
    st2 = _run(ws._check_garmin_ingest_health(
        _watchdog_db(since=NOW - timedelta(days=10)), 2, NOW))
    assert st2 == "never_arrived" and calls[-1]["user_id"] == 2


# ═══════════════════════════════════════════════════════════════════════════
#  7. ⛔ Hranice: nic z toho nesahá na IOB / bolus / alarmy
# ═══════════════════════════════════════════════════════════════════════════

def test_registry_is_not_imported_by_dosing_or_alarm_code():
    root = Path(wsr.__file__).resolve().parents[1]
    offenders = []
    for p in list((root / "services").glob("*.py")) + list((root / "routers").glob("*.py")):
        name = p.name.lower()
        if any(k in name for k in ("iob", "bolus", "insulin", "alarm", "cgm_source", "glucose")):
            if "wearable_source_registry" in p.read_text(encoding="utf-8"):
                offenders.append(p.name)
    assert offenders == []
    # ir_modifier žije jen v souborech reportu (ověřeno i letos)
    # 🪤 2026-09-21: dřív `root.rglob("*.py")` — to PROCHÁZÍ i `.venv` a
    # `.venv-py312-broken-*` (15 000+ souborů; filtr `".venv" not in str(p)`
    # je vyřadil až z výsledku, ne z procházení) → test běžel přes 100 s a
    # na pomalém disku se zdál viset. Skryté adresáře se přeskakují
    # pravidlem, stejně jako v test_souhlas_slibuje_jen_to_co_kod_dela.
    candidates = list(root.glob("*.py"))          # main.py, config.py, …
    for sub in sorted(root.iterdir()):
        if sub.is_dir() and not sub.name.startswith(".") and sub.name != "tests":
            candidates.extend(sub.rglob("*.py"))
    hits = [p.name for p in candidates
            if "tests" not in str(p)
            and re.search(r"\bir_modifier\b", p.read_text(encoding="utf-8", errors="ignore"))]
    assert set(hits) == {"export_report.py", "report_html.py"}
