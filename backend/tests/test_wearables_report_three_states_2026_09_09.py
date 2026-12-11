"""Wearables v reportu — TŘI STAVY, ne dva (2026-09-09).

⭐ PROČ TENHLE MODUL EXISTUJE
----------------------------
Rozbor ``docs/ROZBOR-WEARABLES-TRI-STAVY-2026-09-09.md``: chybějící náramek se
v reportu pro lékařku tvářil jako porucha. Nejhorší nález: Wellness skóre
dosazovalo za neexistující prsten Oura náhradní čísla (50/50/0,6) a kreslilo
je jako naměřené sloupce — **26,5 bodu ze 100 z prstenu, který pacient
nemusí vlastnit**. K tomu 5 červených „Není k dispozici" a 8× „Noste Garmin".

⛔ PRAVIDLA, KTERÁ TESTY VYNUCUJÍ
  1. ⛔ Za chybějící zdroj se NIKDY nedosazuje náhradní hodnota — složka se
     vynechá a report řekne, z kolika složek se počítalo.
  2. ⚪ Zdroj, který pacient nepoužívá, se v reportu NEKRESLÍ červeně a
     nevyzývá se k jeho nošení. ⛔ „Má, ale neteče" se odliší od „nemá".
  3. ⭐ Jeden registr zdrojů (``services/wearable_source_registry``) — přidání
     wearable = jeden záznam, žádný jiný seznam v kódu.

⚠️ Testy běží BEZ DB (``--noconftest``); detekce se ověřuje nad falešnou
session, která zachytává SQL. ⚠️ ``report_html`` vyžaduje Python 3.12.

    DATABASE_URL=... JWT_SECRET_KEY=... python -m pytest \\
        tests/test_wearables_report_three_states_2026_09_09.py -q --noconftest
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from routers import export_report as er
import routers.report_html as rh
from services import wearable_source_priority as wsp
from services import wearable_source_registry as wsr


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ────────
@pytest.fixture(scope="session")
def setup_schema():
    yield


def _run(coro):
    return asyncio.run(coro)


# ═══════════════════════════════════════════════════════════════════════════
#  Pomůcky
# ═══════════════════════════════════════════════════════════════════════════

class _Scalar:
    def __init__(self, value):
        self._v = value

    def scalar(self):
        return self._v


class CountingFakeDb:
    """Vrací count podle tabulky v SQL; zaznamenává statementy."""

    def __init__(self, counts: dict[str, int] | None = None, *, raise_for: str | None = None):
        self.counts = counts or {}
        self.stmts: list = []
        self.raise_for = raise_for

    async def execute(self, stmt):
        sql = str(stmt)
        self.stmts.append(sql)
        if self.raise_for and self.raise_for in sql:
            raise RuntimeError("simulovaná chyba DB")
        for table, n in self.counts.items():
            if table in sql:
                return _Scalar(n)
        return _Scalar(0)


def _own(**connected) -> dict[str, wsr.SourceOwnership]:
    return {k: wsr.SourceOwnership(key=k, label=wsr.label_for(k), connected=v)
            for k, v in connected.items()}


def _overview(*, oura=None, garmin=None, hc=None, days: dict | None = None) -> dict:
    return wsr.build_overview(_own(oura=oura, garmin=garmin, health_connect=hc), days or {})


def _render(*, advanced: dict | None = None, sensor_active: float = 95.0,
            total_readings: int = 4000, tir: float = 80.0, tbr1: float = 1.0,
            tar1: float = 19.0, below: float = 1.0, period_days: int = 14,
            has_garmin_data: bool = False) -> str:
    """Plný render ``_build_html`` (stejný vzor jako test_report_no_false_reassurance)."""
    now = datetime.now(timezone.utc)
    adv = {"user_profile": {"target_low": 3.9, "target_high": 10.0},
           "tir_std_pct": tir}
    adv.update(advanced or {})
    data = er.ReportDataResponse(
        period_days=period_days, period_from=now.isoformat(),
        period_to=now.isoformat(), generated_at=now.isoformat(),
        cgm=er.ReportCGMData(
            tir_percent=tir, tbr1_percent=tbr1, tar1_percent=tar1,
            below_target_percent=below, total_readings=total_readings,
            avg_glucose=6.5, sensor_active_percent=sensor_active,
        ),
        insulin=er.ReportInsulinData(),
        quality=er.ReportDataQuality(has_garmin_data=has_garmin_data),
        advanced=adv,
    )
    return rh._build_html(data, [], expires_str="e", remaining_str="r",
                          snapshots=[], locale="cs")


def _wellness_no_oura() -> dict:
    return er._calc_gbite_wellness(
        tir=70.0, period_days=14, hypo_events=[], oura_readiness=None,
        oura_sleep_score=None, oura_hrv_trend=None, cgm_readings=4000)


# ═══════════════════════════════════════════════════════════════════════════
#  1. Registr zdrojů — jedno místo, detekce, rozšiřitelnost
# ═══════════════════════════════════════════════════════════════════════════

def test_registry_and_priority_registry_agree_on_source_keys():
    """⛔ Dva registry (zdroje × metriky) se nesmí rozejít — každý zdroj
    z priorit metrik musí existovat v registru zdrojů a naopak."""
    prio_sources = {s.source for srcs in wsp.metric_registry().values() for s in srcs}
    assert prio_sources == set(wsr.source_keys())
    # a SOURCE_LABELS v prioritách je jen zrcadlo registru
    assert wsp.SOURCE_LABELS == {s.key: s.label for s in wsr.all_sources()}


def test_metrics_for_source_are_derived_not_duplicated():
    assert "hrv" in wsr.metrics_for("oura")
    assert "stress" in wsr.metrics_for("garmin")
    assert "steps" in wsr.metrics_for("health_connect")
    assert "hrv" not in wsr.metrics_for("garmin")


def test_detect_oura_reads_oura_tokens_table():
    db = CountingFakeDb({"oura_tokens": 1})
    assert _run(wsr.spec_for("oura").detect_connected(db, 7)) is True
    assert any("oura_tokens" in s for s in db.stmts)
    assert _run(wsr.spec_for("oura").detect_connected(CountingFakeDb({"oura_tokens": 0}), 7)) is False


def test_detect_garmin_requires_active_garmin_ciq_device_token():
    """Garmin = aktivní device token (⛔ ne mrtvá server-login cesta)."""
    db = CountingFakeDb({"device_tokens": 1})
    assert _run(wsr.spec_for("garmin").detect_connected(db, 7)) is True
    sql = next(s for s in db.stmts if "device_tokens" in s)
    assert "revoked_at IS NULL" in sql
    assert "device_type" in sql
    assert "garmin_connections" not in sql


def test_health_connect_has_no_positive_detection_yet():
    """⛔ HC: nevíme → None (rozhodne se z dat), ⛔ ne False („nemá")."""
    assert _run(wsr.spec_for("health_connect").detect_connected(CountingFakeDb(), 7)) is None


def test_user_wearable_sources_is_fail_safe():
    """Chyba dotazu u jednoho zdroje nesmí shodit report — connected=None."""
    db = CountingFakeDb({"oura_tokens": 1}, raise_for="device_tokens")
    own = _run(wsr.user_wearable_sources(db, 7))
    assert own["oura"].connected is True
    assert own["garmin"].connected is None
    assert own["health_connect"].connected is None


def test_build_report_overview_queries_compile_and_route_per_source():
    """DB varianta: všechny dotazy registru (detekce + dny dat) se musí
    zkompilovat a sahat na správné tabulky; Oura připojená s daty = used."""
    db = CountingFakeDb({"oura_tokens": 1, "oura_daily_sleep": 9,
                         "device_tokens": 0, "garmin_realtime_readings": 0})
    pf = datetime(2026, 8, 25, 22, tzinfo=timezone.utc)
    pt = datetime(2026, 9, 8, 22, tzinfo=timezone.utc)
    ov = _run(wsr.build_report_overview(db, 7, pf, pt, tz_name="Europe/Prague"))
    st = wsr.states_by_key(ov)
    assert st == {"oura": "used", "garmin": "not_used", "health_connect": "not_used"}
    joined = "\n".join(db.stmts)
    for table in ("oura_tokens", "device_tokens", "oura_daily_sleep", "oura_daily_readiness",
                  "garmin_realtime_readings", "garmin_daily_data",
                  "health_connect_daily", "health_connect_hr_readings"):
        assert table in joined, table
    assert "timezone(" in joined  # lokální den, ne UTC


def test_adding_a_wearable_is_one_registry_entry(monkeypatch):
    """⭐⭐ ROZŠIŘITELNOST: nový zdroj = jeden záznam; přehled, věta pro
    lékařku i seznam „co v reportu není" ho zahrnou bez další změny."""
    async def _detect(db, uid):
        return True

    async def _days(db, uid, f, t, tz):
        return 0

    whoop = wsr.WearableSourceSpec(
        key="whoop", label="WHOOP", device_noun="náramek WHOOP",
        detect_connected=_detect, count_data_days=_days,
        report_absent_items=("zátěž (strain)",),
        report_absent_note="Pacient nepoužívá náramek WHOOP.",
        reconnect_hint="Náramek WHOOP je připojený, ale neposlal data.",
        detection_note="test")
    new_registry = wsr.REGISTRY + (whoop,)
    monkeypatch.setattr(wsr, "REGISTRY", new_registry)
    monkeypatch.setattr(wsr, "_BY_KEY", {s.key: s for s in new_registry})

    own = _run(wsr.user_wearable_sources(CountingFakeDb(), 1))
    assert own["whoop"].connected is True
    ov = wsr.build_overview(own, {"whoop": 0})
    w = next(s for s in ov["sources"] if s["key"] == "whoop")
    assert w["state"] == wsr.PRESENCE_CONNECTED_NO_DATA
    assert w["reconnect_hint"] == whoop.reconnect_hint
    assert "náramek WHOOP" in ov["summary"]
    assert "zátěž (strain)" in ov["absent_items"]


# ═══════════════════════════════════════════════════════════════════════════
#  2. Tři stavy
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("connected,days,expected", [
    (True, 5, wsr.PRESENCE_USED),
    (None, 5, wsr.PRESENCE_USED),
    (False, 5, wsr.PRESENCE_USED),      # data v období jsou skutečná měření
    (True, 0, wsr.PRESENCE_CONNECTED_NO_DATA),
    (False, 0, wsr.PRESENCE_NOT_USED),
    (None, 0, wsr.PRESENCE_NOT_USED),   # nevíme + nic → mlčet
])
def test_classify_presence(connected, days, expected):
    assert wsr.classify_presence(connected, days) == expected


def test_overview_without_any_wearable_is_quiet_and_lists_what_is_absent():
    ov = _overview(oura=False, garmin=False, hc=None)
    assert ov["any_wearable"] is False
    assert ov["used"] == [] and ov["connected_no_data"] == []
    assert set(ov["not_used"]) == set(wsr.source_keys())
    assert "nepoužívá žádnou nositelnou elektroniku" in ov["summary"]
    assert "HRV (variabilita tepu)" in ov["absent_items"]
    assert "Body Battery" in ov["absent_items"]
    # ⚪ nepoužívá → žádná rada k připojení
    assert all(s["reconnect_hint"] is None for s in ov["sources"])


def test_overview_connected_without_data_is_flagged_with_hint():
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 0})
    o = next(s for s in ov["sources"] if s["key"] == "oura")
    assert o["state"] == wsr.PRESENCE_CONNECTED_NO_DATA
    assert o["reconnect_hint"]
    assert "Připojeno, ale bez dat" in ov["summary"]


def test_metric_has_source_follows_priority_registry():
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 10})
    assert wsr.metric_has_source("hrv", ov) is True
    assert wsr.metric_has_source("stress", ov) is False      # jen Garmin
    assert wsr.metric_has_source("sleep_duration", ov) is True
    assert wsr.metric_has_source("hrv", None) is None        # bez přehledu = staré chování


def test_row_availability_three_states():
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 0})
    assert wsr.row_availability(3, ("garmin",), ov) is True
    assert wsr.row_availability(0, ("garmin",), ov) is False      # ⛔ má, neteče
    assert wsr.row_availability(0, ("oura",), ov) is None         # ⚪ nemá
    assert wsr.row_availability(0, ("oura",), None) is False      # bez přehledu = dřív


# ═══════════════════════════════════════════════════════════════════════════
#  3. ⛔⛔ Wellness skóre — konec fantomové Oury
# ═══════════════════════════════════════════════════════════════════════════

def test_wellness_without_oura_has_no_phantom_points():
    """Dřív: TIR 30 + hypo 20 + 10 + 7,5 + 9 = 76 „z prstenu". Teď: skóre jen
    ze 2 složek (50 → 100), prsten se nedosazuje.
    ⭐ 2026-09-09 (model majitele): bez přehledu zdrojů (`oura_state=None`)
    jsou složky prstenu `unknown` — netvrdíme „nesbírá" ani „chybí"."""
    w = _wellness_no_oura()
    assert w["score"] == 100
    assert w["partial"] is True          # unknown → poctivě „neúplné"
    cf = w["computed_from"]
    assert cf["included"] == ["tir", "hypo_free"]
    assert cf["excluded"] == ["readiness", "sleep", "hrv_trend"]
    assert cf["weight_total"] == 50 and cf["n_included"] == 2 and cf["n_total"] == 5
    assert cf["unknown"] == ["readiness", "sleep", "hrv_trend"]
    assert cf["not_collected"] == [] and cf["missing_data"] == []
    for k in ("readiness", "sleep", "hrv_trend"):
        assert w["components"][k]["contribution"] is None
        assert w["components"][k]["included"] is False
    assert "recovery" not in w["interpretation"].lower()


def test_wellness_with_full_oura_formula_unchanged():
    """Pozitivní detekce: s plnou sestavou se číslo NEMĚNÍ."""
    w = er._calc_gbite_wellness(
        tir=70.0, period_days=14, hypo_events=[], oura_readiness=80,
        oura_sleep_score=70, oura_hrv_trend="stabilni", cgm_readings=4000)
    # 30 + 20 + 16 + 10.5 + 12 = 88.5 → round → 88 (jako dřív)
    assert w["score"] == 88
    assert w["partial"] is False
    assert w["computed_from"]["n_included"] == 5
    assert w["components"]["readiness"]["contribution"] == 16


def test_wellness_with_oura_but_short_hrv_series_excludes_trend():
    """Oura připojená, ale < 5 dnů HRV → trend None → dřív 9 bodů „neutrálně",
    teď se složka vynechá (85 → 100)."""
    w = er._calc_gbite_wellness(
        tir=70.0, period_days=14, hypo_events=[], oura_readiness=50,
        oura_sleep_score=50, oura_hrv_trend=None, cgm_readings=4000)
    # (30 + 20 + 10 + 7.5) / 85 * 100 = 79.4 → 79
    assert w["score"] == 79
    assert w["computed_from"]["excluded"] == ["hrv_trend"]
    assert w["computed_from"]["weight_total"] == 85


def test_wellness_unknown_hrv_trend_label_is_not_scored():
    w = er._calc_gbite_wellness(
        tir=70.0, period_days=14, hypo_events=[], oura_readiness=80,
        oura_sleep_score=70, oura_hrv_trend="nedostatek dat", cgm_readings=4000)
    assert "hrv_trend" in w["computed_from"]["excluded"]


def test_wellness_partial_score_scales_like_a_ratio():
    """Špatná glykémie bez prstenu musí vyjít špatně — ⛔ přeškálování nesmí
    přilepšovat: TIR 35 % (0,5) + 7 dnů s hypo (0,5) → 50."""
    hypos = [{"start_date_local": f"2026-09-{d:02d}"} for d in range(1, 8)]
    w = er._calc_gbite_wellness(
        tir=35.0, period_days=14, hypo_events=hypos, oura_readiness=None,
        oura_sleep_score=None, oura_hrv_trend=None, cgm_readings=4000)
    assert w["score"] == 50


# ═══════════════════════════════════════════════════════════════════════════
#  4. Denní Wellness — konec fantomového Garminu
# ═══════════════════════════════════════════════════════════════════════════

class _CgmRow:
    __slots__ = ("value", "timestamp")

    def __init__(self, value, timestamp):
        self.value, self.timestamp = value, timestamp


class _GarminRow:
    __slots__ = ("body_battery", "stress", "timestamp")

    def __init__(self, bb, st, ts):
        self.body_battery, self.stress, self.timestamp = bb, st, ts


class _RowsResult:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return list(self._rows)


class RoutingFakeDb:
    def __init__(self, cgm_rows, garmin_rows=None):
        self._cgm, self._garmin = list(cgm_rows), list(garmin_rows or [])

    async def execute(self, stmt):
        s = str(stmt)
        if "glucose_readings" in s:
            return _RowsResult(self._cgm)
        if "garmin_realtime_readings" in s:
            return _RowsResult(self._garmin)
        raise AssertionError(s[:100])


def _daily_period():
    to_local = datetime(2026, 7, 16, tzinfo=er.REPORT_TZ)
    return er.prague_period_start(to_local, 1), to_local.astimezone(timezone.utc)


def _daily_rows():
    # ⭐ N3 / CL-NEW-04 (28. 9. 2026): den se vyhodnotí jen při pokrytí CGM
    # ≥ 70 % ⇒ stejný poměr 8 : 2 (TIR 80 %, hypo 20 %) na celém dni
    # (224 + 56 měření po 5 min od pražské půlnoci). Čísla skóre beze změny.
    day = datetime(2026, 7, 15, 10, tzinfo=timezone.utc)
    pulnoc = datetime(2026, 7, 15, tzinfo=er.REPORT_TZ)
    rows = [_CgmRow(5.0, pulnoc + timedelta(minutes=5 * i)) for i in range(224)]
    rows += [_CgmRow(3.5, pulnoc + timedelta(minutes=5 * (224 + i))) for i in range(56)]
    return day, rows


def test_daily_wellness_without_garmin_is_rescaled_not_padded():
    """Dřív: 40 + 0 + 10 (BB náhrada) + 5 (stres náhrada) = 55.
    Teď: (40 + 0) / 70 × 100 = 57, a den říká, z čeho se počítal."""
    pf, pt = _daily_period()
    _day, rows = _daily_rows()
    scores = _run(er.calc_wellness_scores(1, RoutingFakeDb(rows), pf, pt))
    assert scores[0]["score"] == 57
    assert scores[0]["max_points"] == 70
    assert scores[0]["has_wearable"] is False


def test_daily_wellness_with_garmin_formula_unchanged():
    pf, pt = _daily_period()
    day, rows = _daily_rows()
    garmin = [_GarminRow(80, 20, day), _GarminRow(60, 40, day)]
    scores = _run(er.calc_wellness_scores(1, RoutingFakeDb(rows, garmin), pf, pt))
    assert scores[0]["score"] == 61          # jako v test_wellness_prague
    assert scores[0]["max_points"] == 100
    assert scores[0]["has_wearable"] is True


# ═══════════════════════════════════════════════════════════════════════════
#  5. Tabulka „Zdroje dat" — třístavové řádky
# ═══════════════════════════════════════════════════════════════════════════

def _dsu(overview):
    return er._build_data_sources_used(
        has_garmin=False, oura_avail=False, oura_days=0, hr_days=0,
        stress_days=0, steps_days=0, sleep_nights=0, bp_count=0,
        has_insulin=True, cgm_pct=90.0, meal_cnt=10, period_days=14,
        cgm_source="dexcom", wearable_overview=overview)


def test_data_sources_rows_without_any_wearable_are_none_not_false():
    d = _dsu(_overview(oura=False, garmin=False, hc=None))
    for k in ("sleep", "heart_rate", "stress", "body_battery", "steps",
              "oura_hrv", "oura_temperature", "oura_spo2"):
        assert d[k]["available"] is None, k
    # ne-wearable řádky zůstávají dvoustavové
    assert d["insulin"]["available"] is True
    assert d["blood_pressure"]["available"] is False


def test_data_sources_rows_connected_without_data_are_false():
    d = _dsu(_overview(oura=False, garmin=True, hc=None, days={"garmin": 0}))
    assert d["stress"]["available"] is False       # ⛔ má Garmin, data chybí
    assert d["oura_hrv"]["available"] is None      # ⚪ Ouru nemá


def test_data_sources_rows_without_overview_keep_old_behaviour():
    d = _dsu(None)
    assert d["stress"]["available"] is False
    assert d["oura_hrv"]["available"] is False


# ═══════════════════════════════════════════════════════════════════════════
#  6. HTML — co lékařka vidí
# ═══════════════════════════════════════════════════════════════════════════

def _adv_no_wearables() -> dict:
    ov = _overview(oura=False, garmin=False, hc=None)
    return {
        "gbite_wellness": _wellness_no_oura(),
        "wearable_sources": ov,
        "data_sources_used": _dsu(ov),
        "wellness_scores": [{"date": "2026-09-01", "score": 57, "tir_pct": 80.0,
                             "is_red_flag": False, "max_points": 70,
                             "has_wearable": False}],
        "stress_cgm": {"r": None, "n": 0, "interpretation": "nedostatek dat"},
    }


def test_html_without_wearables_has_no_red_rows_and_no_wear_garmin_calls():
    markup = _render(advanced=_adv_no_wearables())
    assert "Není k dispozici" not in markup
    assert "Noste Garmin" not in markup
    assert "Aktivujte Health Connect" not in markup
    assert "povolte sync přes Health Connect" not in markup
    # sekce na začátku říká, co pacient používá
    assert "Zdroje dat v tomto reportu" in markup
    assert "nepoužívá žádnou nositelnou elektroniku" in markup
    assert "Co v reportu proto není" in markup
    # ⭐ 2026-09-09 (zadání majitele): sekce se NEMAŽE — nadpis zůstává a pod
    # ním „Tato data pacient nesbírá" (⛔ ne „data chybí", to je jiný stav).
    # 🟡 D7-6 (6. 10. 2026, S5-43): nadpis „Body Battery x Riziko hypoglykemie"
    # → „Body Battery x hypoglykemie" (rozhodnutí 2); pojistka „sekce se nemaže" beze změny.
    assert "Body Battery x hypoglykemie" in markup
    assert "Body Battery x Riziko hypoglykemie" not in markup
    assert "Tato data pacient nesbírá" in markup
    assert "Žádné Body Battery data" not in markup
    # ⚪ řádky tabulky pro metriky bez zdroje se VYNECHAJÍ (ne „data chybi")
    assert "&#128267; Body Battery</span>" not in markup
    assert "&#128156; HRV</span>" not in markup
    assert "&#128560; Stres</span>" not in markup
    assert "&#128225; CGM</span>" in markup          # ne-wearable řádky zůstávají
    # odznaky kvality pro metriky bez zdroje zmizely, náhradní šedá věta je tam
    assert "Nositelná elektronika: nepoužívá" in markup
    # patička nelže o zdrojích
    assert "Garmin CIQ, Health Connect" not in markup


def test_html_wellness_box_says_how_many_components_and_draws_no_phantom_bars():
    """⭐ 2026-09-09 (model majitele): bez prstenu je sestava „CGM" a skóre je
    pro ni ÚPLNÉ — ⛔ žádné „2 z 5 složek". Box vždy říká, z čeho se počítalo,
    a že se nedá srovnávat mezi pacienty."""
    adv = _adv_no_wearables()
    adv["gbite_wellness"] = er._calc_gbite_wellness(
        tir=70.0, period_days=14, hypo_events=[], oura_readiness=None,
        oura_sleep_score=None, oura_hrv_trend=None, cgm_readings=4000,
        oura_state="not_used")
    markup = _render(advanced=adv)
    assert "GlucoBite Wellness Score" in markup
    assert "Skóre je spocitano z" not in markup
    assert "z 5 složek" not in markup
    assert "Skóre se u tohoto pacienta počítá z: CGM</b>" in markup
    assert "nelze srovnávat mezi pacienty" in markup
    assert "tato data pacient nesbírá (nepoužívá prsten Oura)" in markup
    assert "nehodnoceno" in markup
    assert "neutralni nahrada" not in markup
    # vynechaná složka: „—/20", ne sloupec „10/20"
    assert "&#8212;/20</span>" in markup
    assert ">10/20</span>" not in markup


def test_html_garmin_connected_without_data_gets_reconnect_hint():
    ov = _overview(oura=False, garmin=True, hc=None, days={"garmin": 0})
    adv = _adv_no_wearables()
    adv["wearable_sources"] = ov
    adv["data_sources_used"] = _dsu(ov)
    markup = _render(advanced=adv)
    assert "nedorazila žádná data" in markup
    assert "widget GlucoBite" in markup          # rada z registru
    assert "Noste Garmin hodinky pravidelně" not in markup or "widget GlucoBite" in markup


def test_html_with_oura_used_scores_full_and_keeps_bars():
    ov = _overview(oura=True, garmin=False, hc=None, days={"oura": 12})
    adv = _adv_no_wearables()
    adv["wearable_sources"] = ov
    adv["gbite_wellness"] = er._calc_gbite_wellness(
        tir=70.0, period_days=14, hypo_events=[], oura_readiness=80,
        oura_sleep_score=70, oura_hrv_trend="stabilni", cgm_readings=4000)
    markup = _render(advanced=adv)
    assert "Skóre je spocitano z" not in markup
    assert ">16/20</span>" in markup
    assert "prsten Oura</b> &#8212; používá &#8212; 12 dní s daty" in markup


def test_html_without_overview_still_renders_legacy_texts():
    """Zpětná kompatibilita: starý JSON bez přehledu → šablona se chová jako dřív."""
    adv = {"gbite_wellness": _wellness_no_oura()}
    markup = _render(advanced=adv)
    assert "GlucoBite Wellness Score" in markup
    # bez přehledu netvrdíme „nesbírá" ani „chybí" — jen „nehodnoceno"
    assert "nehodnoceno (bez dat z prstenu)" in markup
    assert "pacient nesbírá" not in markup
    assert "Skóre se u tohoto pacienta počítá z: CGM</b>" in markup


def test_registry_module_forbids_hardcoded_source_lists_in_report_html():
    """🪤 Pojistka proti rozdrobení: šablona nesmí znovu dostat vlastní seznam
    zdrojů wearables."""
    from pathlib import Path
    src = Path(rh.__file__).read_text(encoding="utf-8")
    assert '["oura", "garmin", "health_connect"]' not in src
    assert '("oura", "garmin", "health_connect")' not in src
