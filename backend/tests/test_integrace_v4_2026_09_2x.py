"""V4-H — backend integrace: Oura, Garmin, zdroje pacienta, kategorie, CGM guard (2026-09-26).

Každý test tu popisuje SPRÁVNÉ chování; na kódu před V4-H spadl
(záznam: docs/audit-realizace-2026-09-25/vlny/zaznamy/V4-H.md).

  INT02  skóre spánku z /daily_sleep (⛔ ne readiness); historii ⛔ nepřepisovat
  INT03  denní endpointy Oury stránkují (next_token), smyčka tokenu = partial
  INT09  Garmin 429 se nepolyká; prázdný den se neuloží; prázdný řádek se dožene
  INT13  watchdog Oury se řídí časem MĚŘENÍ, ⛔ ne přepsanými řádky
  INT10  ranní predikce jen z dnešní/včerejší noci; chybějící = neznámo
  GAP01  Health Connect: novější z tepu a denních dat
  GAP02  Garmin v dohledu: prahy per metrika (SpO₂ denní)
  GAP03  kategorie: znovu-vytvoření smazané ⇒ 409 s návodem, ⛔ 500
  GAP04  CGM guard: konec senzoru ⛔ neoznačí zpětně dřívější měření

Většina testů je čistá (fake klient / fake DB); GAP03 jde přes API + Postgres.
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional
from zoneinfo import ZoneInfo

import pytest

from models.oura_daily_sleep import OuraDailySleep
from services import cgm_ingest_guard as guard
from services import oura_sync_service as oss

UTC = timezone.utc


# ═══════════════════════════════════════════════════════════════════════════
# Fake Oura HTTP + DB
# ═══════════════════════════════════════════════════════════════════════════

class _Resp:
    def __init__(self, status_code: int, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


class _FakeOuraClient:
    """Stránky per endpoint: ``pages[endpoint] = [body1, body2, ...]``.

    Stránka N se vrací, když ``next_token`` v parametrech = ``"t{N}"``.
    """

    def __init__(self, pages: dict, *, loop_endpoint: Optional[str] = None):
        self.pages = pages
        self.loop_endpoint = loop_endpoint
        self.calls: list[tuple[str, dict]] = []

    async def get(self, url, params=None, headers=None):
        endpoint = url.rsplit("/", 1)[-1]
        params = dict(params or {})
        self.calls.append((endpoint, params))
        if endpoint == self.loop_endpoint:
            # Rozbitý token: vrací pořád tentýž next_token.
            return _Resp(200, {"data": [], "next_token": "stejny"})
        bodies = self.pages.get(endpoint, [{"data": [], "next_token": None}])
        token = params.get("next_token")
        idx = 0 if not token else int(str(token)[1:])
        return _Resp(200, bodies[idx])

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Scalar:
    def __init__(self, value):
        self._v = value

    def scalar(self):
        return self._v


class _FakeDb:
    """SELECT OuraDailySleep → ``sleep_rows[date]``; cokoli jiného → None."""

    def __init__(self, sleep_rows: Optional[dict] = None):
        self.sleep_rows = sleep_rows or {}
        self.added: list = []

    async def execute(self, stmt):
        sql = str(stmt)
        if "FROM oura_daily_sleep" in sql and "max(" not in sql:
            params = stmt.compile().params
            day = next((v for v in params.values() if isinstance(v, date)), None)
            return _Scalar(self.sleep_rows.get(day))
        return _Scalar(None)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        return None


def _run_oura_sync(monkeypatch, client, db, *, days_back=3):
    async def _token(db_, uid):
        return "tok"

    async def _tz(db_, uid):
        return ZoneInfo("Europe/Prague")

    monkeypatch.setattr(oss, "get_valid_token", _token)
    monkeypatch.setattr(oss, "resolve_user_timezone", _tz)
    monkeypatch.setattr(oss.httpx, "AsyncClient", lambda **kw: client)
    oss._last_sync_ts.clear()
    return asyncio.run(oss.sync_oura_data(db, 1, days_back=days_back, force=True))


def _sleep_item(day: str, *, readiness_score=83, total=25000, **extra):
    item = {
        "id": f"s-{day}", "day": day, "type": "long_sleep",
        "total_sleep_duration": total,
        "readiness": {"score": readiness_score, "temperature_deviation": 0.1},
        "average_hrv": 40,
    }
    item.update(extra)
    return item


# ═══════════════════════════════════════════════════════════════════════════
# INT02 — skóre spánku z /daily_sleep, ⛔ ne z readiness
# ═══════════════════════════════════════════════════════════════════════════

def test_int02_skore_spanku_je_z_daily_sleep_ne_z_readiness(monkeypatch):
    """Oura: připravenost 83, skóre spánku 71 ⇒ uloží se 71."""
    client = _FakeOuraClient({
        "sleep": [{"data": [_sleep_item("2026-09-25", readiness_score=83)], "next_token": None}],
        "daily_sleep": [{"data": [{"id": "d1", "day": "2026-09-25", "score": 71}],
                         "next_token": None}],
    })
    db = _FakeDb()
    res = _run_oura_sync(monkeypatch, client, db)

    rows = [o for o in db.added if isinstance(o, OuraDailySleep)]
    assert len(rows) == 1
    assert rows[0].score == 71, "skóre spánku nesmí být připravenost (83)"
    assert res["status"] == "completed"


def test_int02_bez_daily_sleep_je_skore_nezname_ne_pripravenost(monkeypatch):
    """/daily_sleep nic nevrátí ⇒ score None (neznámo), ⛔ ne 83 z readiness."""
    client = _FakeOuraClient({
        "sleep": [{"data": [_sleep_item("2026-09-25", readiness_score=83)], "next_token": None}],
    })
    db = _FakeDb()
    _run_oura_sync(monkeypatch, client, db)
    rows = [o for o in db.added if isinstance(o, OuraDailySleep)]
    assert rows[0].score is None


def test_int02_historicky_radek_s_pripravenosti_se_neprepisuje(monkeypatch):
    """⛔ JEN DOPŘEDU: řádek, kde je v `score` ještě připravenost (zapsal ho
    starý kód), zůstane beze změny — rozhodnutí o historii chybí."""
    stary = OuraDailySleep(user_id=1, date=date(2026, 9, 20), score=83,
                           total_sleep_seconds=25000,
                           raw_json=_sleep_item("2026-09-20", readiness_score=83))
    client = _FakeOuraClient({
        "sleep": [{"data": [_sleep_item("2026-09-20", readiness_score=83)], "next_token": None}],
        "daily_sleep": [{"data": [{"day": "2026-09-20", "score": 71}], "next_token": None}],
    })
    db = _FakeDb({date(2026, 9, 20): stary})
    _run_oura_sync(monkeypatch, client, db)
    assert stary.score == 83


def test_int02_novy_radek_se_skore_spanku_se_aktualizuje(monkeypatch):
    """Řádek zapsaný už novým kódem (score ≠ připravenost) se běžně aktualizuje."""
    novy = OuraDailySleep(user_id=1, date=date(2026, 9, 25), score=70,
                          total_sleep_seconds=25000,
                          raw_json=_sleep_item("2026-09-25", readiness_score=83))
    client = _FakeOuraClient({
        "sleep": [{"data": [_sleep_item("2026-09-25", readiness_score=83)], "next_token": None}],
        "daily_sleep": [{"data": [{"day": "2026-09-25", "score": 74}], "next_token": None}],
    })
    db = _FakeDb({date(2026, 9, 25): novy})
    _run_oura_sync(monkeypatch, client, db)
    assert novy.score == 74


# ═══════════════════════════════════════════════════════════════════════════
# INT03 — stránkování denních endpointů
# ═══════════════════════════════════════════════════════════════════════════

def test_int03_denni_endpointy_stahnou_vsechny_stranky(monkeypatch):
    client = _FakeOuraClient({
        "sleep": [
            {"data": [_sleep_item("2026-09-01")], "next_token": "t1"},
            {"data": [_sleep_item("2026-09-02")], "next_token": None},
        ],
        "daily_readiness": [
            {"data": [{"id": "r1", "day": "2026-09-01", "score": 80}], "next_token": "t1"},
            {"data": [{"id": "r2", "day": "2026-09-02", "score": 81}], "next_token": None},
        ],
    })
    db = _FakeDb()
    res = _run_oura_sync(monkeypatch, client, db, days_back=90)

    assert res["sleep"] == 2
    assert res["readiness"] == 2
    assert res["status"] == "completed"
    tokens = [p.get("next_token") for e, p in client.calls if e == "daily_readiness"]
    assert tokens == [None, "t1"]


def test_int03_smycka_tokenu_je_partial_ne_completed(monkeypatch):
    client = _FakeOuraClient({}, loop_endpoint="daily_readiness")
    db = _FakeDb()
    res = _run_oura_sync(monkeypatch, client, db)
    assert res["status"] == "partial"
    assert "readiness" in res["errors"]
    # Smyčka se zastaví hned na druhém stejném tokenu (⛔ 50 volání naprázdno).
    assert sum(1 for e, _ in client.calls if e == "daily_readiness") <= 3


def test_int03_sync_vraci_cas_posledniho_mereni(monkeypatch):
    """INT13 kontrakt: návrat syncu nese `latest_measurement_at` (i None)."""
    db = _FakeDb()
    res = _run_oura_sync(monkeypatch, _FakeOuraClient({}), db)
    assert "latest_measurement_at" in res


# ═══════════════════════════════════════════════════════════════════════════
# INT13 — watchdog Oury podle času měření
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def ws_log(monkeypatch):
    from tasks import wearables_sync as ws

    for name in ("_last_oura_rows", "_last_oura_stale_log", "_last_oura_watermark"):
        if hasattr(ws, name):
            getattr(ws, name).clear()
    errors: list = []
    monkeypatch.setattr(ws.logger, "error", lambda ev, **kw: errors.append((ev, kw)))
    yield ws, errors
    for name in ("_last_oura_rows", "_last_oura_stale_log", "_last_oura_watermark"):
        if hasattr(ws, name):
            getattr(ws, name).clear()


def test_int13_prepisovani_stareho_dne_neodsouva_ingest_stale(ws_log):
    """13 tiků à 6 h, pokaždé „zapsáno 7 řádků", ale poslední měření je pořád
    totéž ⇒ po 48 h musí přijít `wearables.oura.ingest_stale`."""
    ws, errors = ws_log
    t0 = datetime(2026, 9, 1, 6, 0, tzinfo=UTC)
    same = "2026-09-01T05:30:00+00:00"
    first_alarm_tick = None
    for i in range(13):
        ws._check_oura_ingest_health(1, {
            "status": "completed", "sleep": 7, "readiness": 7, "heartrate": 0,
            "spo2": 7, "latest_measurement_at": same,
        }, t0 + timedelta(hours=6 * i))
        if errors and first_alarm_tick is None:
            first_alarm_tick = i
    assert first_alarm_tick == 8, "poplach má přijít po 48 h (8. tik à 6 h)"
    assert {e for e, _ in errors} == {"wearables.oura.ingest_stale"}


def test_int13_nove_mereni_hodiny_resetuje(ws_log):
    ws, errors = ws_log
    t0 = datetime(2026, 9, 1, 6, 0, tzinfo=UTC)
    for i in range(13):
        latest = (t0 + timedelta(hours=6 * i) - timedelta(hours=1)).isoformat()
        ws._check_oura_ingest_health(1, {
            "status": "completed", "sleep": 7, "latest_measurement_at": latest,
        }, t0 + timedelta(hours=6 * i))
    assert errors == []


# ═══════════════════════════════════════════════════════════════════════════
# INT09 — Garmin 429 se nepolyká
# ═══════════════════════════════════════════════════════════════════════════

class _Api:
    """Fake garminconnect klient: ``behavior(name)`` vrátí hodnotu nebo hodí."""

    def __init__(self, behavior):
        self._b = behavior

    def __getattr__(self, name):
        if name.startswith("get_"):
            def _call(*a, **kw):
                return self._b(name)
            return _call
        raise AttributeError(name)


class _ExistingRows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


def _garmin_service(monkeypatch, api, *, existing_rows=()):
    from cryptography.fernet import Fernet

    from services import garmin_service as gs

    class _Db:
        async def execute(self, stmt):
            return _ExistingRows(list(existing_rows))

        async def commit(self):
            return None

    svc = gs.GarminService(_Db(), Fernet.generate_key().decode())
    conn = SimpleNamespace(is_active=True, rate_limited_until=None,
                           garmin_token_json="x", steps=1234)
    upserts: list = []
    rate_limits: list = []

    async def _get_conn(uid):
        return conn

    async def _upsert(uid, day, summary):
        upserts.append((day, summary))

    async def _set_rl(uid, hours=24):
        rate_limits.append(hours)

    async def _tz(db, uid):
        return ZoneInfo("Europe/Prague")

    async def _nosleep(_s):
        return None

    monkeypatch.setattr(svc, "_get_connection", _get_conn)
    monkeypatch.setattr(svc, "_decrypt_token", lambda enc: {})
    monkeypatch.setattr(svc, "_create_api_client", lambda *a, **kw: api)
    monkeypatch.setattr(svc, "_restore_session", lambda a, t: None)
    monkeypatch.setattr(svc, "_upsert_daily", _upsert)
    monkeypatch.setattr(svc, "_set_rate_limit", _set_rl)
    monkeypatch.setattr(gs, "resolve_user_timezone", _tz)
    monkeypatch.setattr(gs.asyncio, "sleep", _nosleep)
    return svc, conn, upserts, rate_limits


def test_int09_429_u_vsech_volani_zastavi_backfill_a_nic_neulozi(monkeypatch):
    from garminconnect import GarminConnectTooManyRequestsError

    def _b(name):
        raise GarminConnectTooManyRequestsError("429 Too Many Requests")

    svc, _conn, upserts, rate_limits = _garmin_service(monkeypatch, _Api(_b))
    res = asyncio.run(svc.backfill(1, days=5))
    assert res["rate_limited"] is True
    assert res["fetched"] == 0
    assert upserts == [], "prázdné dny se nesmí uložit jako stažené"
    assert rate_limits == [24]


def test_int09_vsechny_metriky_selhaly_den_se_neulozi(monkeypatch):
    def _b(name):
        raise RuntimeError("garmin 500")

    svc, _conn, upserts, _rl = _garmin_service(monkeypatch, _Api(_b))
    res = asyncio.run(svc.backfill(1, days=3))
    assert upserts == []
    assert res["fetched"] == 0
    assert res.get("failed_days") == 3


def test_int09_cast_metrik_prosla_den_se_ulozi(monkeypatch):
    def _b(name):
        if name == "get_steps_data":
            return {"totalSteps": 4000, "dailyStepGoal": 8000}
        raise RuntimeError("garmin 500")

    svc, _conn, upserts, _rl = _garmin_service(monkeypatch, _Api(_b))
    asyncio.run(svc.backfill(1, days=2))
    assert len(upserts) == 2
    assert all(s.steps == 4000 for _d, s in upserts)


def test_int09_prazdny_existujici_radek_se_dozene(monkeypatch):
    """Den, který má v DB jen prázdný řádek (zapsaný dřív během 429), se znovu
    stáhne; den s daty (i z CIQ) se ⛔ nepřepisuje."""
    from utils.time_utils import today_prague

    today = today_prague(ZoneInfo("Europe/Prague"))
    empty_day = today - timedelta(days=1)
    full_day = today - timedelta(days=2)
    # (date, metrika1, metrika2, …) — fake DB vrací tytéž řádky na jakýkoli SELECT.
    rows = [
        (empty_day, None, None, None, None),
        (full_day, 5000, None, None, None),
    ]

    def _b(name):
        if name == "get_steps_data":
            return {"totalSteps": 4000}
        return None

    svc, _conn, upserts, _rl = _garmin_service(monkeypatch, _Api(_b), existing_rows=rows)
    res = asyncio.run(svc.backfill(1, days=2))
    assert [d for d, _s in upserts] == [empty_day]
    assert res["skipped"] == 1


def test_int09_fetch_today_pri_429_neprepise_snapshot(monkeypatch):
    from garminconnect import GarminConnectTooManyRequestsError

    def _b(name):
        raise GarminConnectTooManyRequestsError("429")

    svc, conn, _u, rate_limits = _garmin_service(monkeypatch, _Api(_b))
    with pytest.raises(ValueError, match="RATE_LIMITED"):
        asyncio.run(svc.fetch_today(1))
    assert conn.steps == 1234
    assert rate_limits == [24]


# ═══════════════════════════════════════════════════════════════════════════
# INT10 — ranní predikce jen z čerstvé noci
# ═══════════════════════════════════════════════════════════════════════════

class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._rows[0] if self._rows else None


class _StrainDb:
    def __init__(self, sleep_rows, readiness_rows=()):
        self.sleep_rows = sleep_rows
        self.readiness_rows = list(readiness_rows)

    async def execute(self, stmt):
        sql = str(stmt)
        if "oura_daily_readiness" in sql:
            params = stmt.compile().params
            day = next((v for v in params.values() if isinstance(v, date)), None)
            rows = [r for r in self.readiness_rows if day is None or r.date == day]
            rows.sort(key=lambda r: r.date, reverse=True)
            return _Rows(rows)
        return _Rows(sorted(self.sleep_rows, key=lambda r: r.date, reverse=True))


def _night(d, *, hrv=45.0, rhr=55.0, temp=0.0, score=80):
    return SimpleNamespace(date=d, average_hrv=hrv, average_heart_rate=rhr,
                           temperature_deviation=temp, score=score)


def _strain(monkeypatch, db):
    from services import morning_strain_service as mss

    async def _tz(db_, uid):
        return ZoneInfo("Europe/Prague")

    monkeypatch.setattr(mss, "resolve_user_timezone", _tz)
    return asyncio.run(mss.calculate_morning_strain(db, 1))


def _today():
    from utils.time_utils import today_prague
    return today_prague(ZoneInfo("Europe/Prague"))


def test_int10_data_jen_z_predevcirka_a_starsi_nejsou_dostupna(monkeypatch):
    t = _today()
    db = _StrainDb([_night(t - timedelta(days=d)) for d in (2, 6, 7, 8)])
    res = _strain(monkeypatch, db)
    assert res is not None and res["available"] is False
    assert res["reason"] == "no_recent_night"


def test_int10_vcerejsi_noc_je_dostupna(monkeypatch):
    t = _today()
    db = _StrainDb([_night(t - timedelta(days=d)) for d in (1, 2, 3, 4)])
    res = _strain(monkeypatch, db)
    assert res["available"] is True
    assert res["date"] == (t - timedelta(days=1)).isoformat()


def test_int10_chybejici_teplota_je_neznamo_ne_nula(monkeypatch):
    # ⚠️ VĚDOMĚ UPRAVENO V4-20 — rozhodnutí majitele **O110 → C** (26. 9. 2026):
    # chybí-li víc než jedna složka, predikce se neukáže. Dřív tu chyběla
    # i připravenost (2 složky) ⇒ nově `available:false`. Aby test dál hlídal
    # „chybějící teplota = null, ne 0", má noc připravenost (chybí jen teplota).
    # Případ „2 chybějící" hlídá test_v4_20_rozhodnuti_2026_09_26.py.
    t = _today()
    rows = [_night(t, temp=None)] + [_night(t - timedelta(days=d)) for d in (1, 2, 3)]
    res = _strain(monkeypatch, _StrainDb(rows, [SimpleNamespace(date=t, score=85)]))
    assert res["components"]["temperature"]["value"] is None
    assert "temperature" in res["unknown_components"]


def test_int10_pripravenost_jen_z_teze_noci(monkeypatch):
    """Readiness z předminulého týdne se ⛔ nesmí použít pro dnešní ráno."""
    t = _today()
    rows = [_night(t - timedelta(days=d)) for d in (0, 1, 2, 3)]
    stara = SimpleNamespace(date=t - timedelta(days=5), score=20)
    res = _strain(monkeypatch, _StrainDb(rows, [stara]))
    assert res["components"]["readiness"]["value"] is None
    assert "readiness" in res["unknown_components"]


# ═══════════════════════════════════════════════════════════════════════════
# GAP01 — Health Connect kotva
# ═══════════════════════════════════════════════════════════════════════════

class _HcDb:
    def __init__(self, hr, day):
        self.hr, self.day = hr, day

    async def execute(self, stmt):
        sql = str(stmt)
        if "health_connect_hr_readings" in sql:
            return _Scalar(self.hr)
        return _Scalar(self.day)


def test_gap01_stary_tep_neschova_cerstva_denni_data():
    """Tep 3 dny starý, spánek/kroky za včerejšek dorazily ⇒ kotva = konec
    včerejška (anchor "date"), ⛔ ne 3 dny starý tep."""
    from services import patient_sources_service as pss

    now = datetime.now(UTC)
    yesterday = (now - timedelta(days=1)).date()
    db = _HcDb(hr=now - timedelta(days=3), day=yesterday)
    last, anchor = asyncio.run(pss._hc_anchor(db, 1))
    assert anchor == "date"
    assert last == datetime(now.year, now.month, now.day, tzinfo=UTC)


def test_gap01_cerstvy_tep_vyhraje_nad_starym_dnem():
    from services import patient_sources_service as pss

    now = datetime.now(UTC)
    db = _HcDb(hr=now - timedelta(minutes=5), day=(now - timedelta(days=6)).date())
    last, anchor = asyncio.run(pss._hc_anchor(db, 1))
    assert anchor == "data" and last == now - timedelta(minutes=5)


def test_gap01_dnesni_den_neni_v_budoucnu():
    from services import patient_sources_service as pss

    now = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
    last, _a = asyncio.run(pss._hc_anchor(_HcDb(hr=None, day=date(2026, 9, 26)), 1, now=now))
    assert last <= now


# ═══════════════════════════════════════════════════════════════════════════
# GAP02 — Garmin v dohledu: prahy per metrika
# ═══════════════════════════════════════════════════════════════════════════

def _garmin_probe(monkeypatch, metrics, now):
    from services import garmin_metric_freshness as gmf
    from services import patient_sources_service as pss
    from services import wearable_source_registry as wsr

    async def detect(db, uid):
        return True

    async def last_by_metric(db, *, user_ids=None, now=None):
        return {m: metrics.get(m) for m in gmf.METRIC_KIND}

    spec = SimpleNamespace(detect_connected=detect,
                           freshness=SimpleNamespace(anchor=None))
    monkeypatch.setattr(wsr, "spec_for", lambda k: spec)
    monkeypatch.setattr(gmf, "last_by_metric", last_by_metric)
    return asyncio.run(pss._probe_source(object(), "garmin", 1, now, {}, None, wsr))


def test_gap02_nocni_spo2_a_cerstvy_tep_je_ok(monkeypatch):
    now = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
    r = _garmin_probe(monkeypatch, {
        "spo2": now - timedelta(hours=12),
        "heart_rate": now - timedelta(minutes=3),
    }, now)
    assert r["state"] == "ok"
    assert r["stale_metrics"] == []


def test_gap02_tep_4h_a_cerstve_kroky_je_stale(monkeypatch):
    """⭐ Ochrana zůstává: čerstvé kroky ⛔ neschovají mrtvý tep."""
    now = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
    r = _garmin_probe(monkeypatch, {
        "heart_rate": now - timedelta(hours=4),
        "steps": now - timedelta(minutes=1),
    }, now)
    assert r["state"] == "stale"
    assert r["stale_metrics"] == ["heart_rate"]
    assert r["age_seconds"] == 4 * 3600


def test_gap02_spo2_starsi_nez_72h_je_stale(monkeypatch):
    now = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)
    r = _garmin_probe(monkeypatch, {
        "spo2": now - timedelta(hours=80),
        "heart_rate": now - timedelta(minutes=3),
    }, now)
    assert r["state"] == "stale"
    assert r["stale_metrics"] == ["spo2"]


# ═══════════════════════════════════════════════════════════════════════════
# GAP03 — kategorie jídla: znovu-vytvoření smazané
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_gap03_znovu_vytvoreni_smazane_kategorie_je_409_s_navodem(client, auth_headers):
    r = await client.post("/api/v1/meal-categories/", headers=auth_headers,
                          json={"name": "Svačina V4H"})
    assert r.status_code == 201, r.text
    cat_id = r.json()["id"]
    d = await client.delete(f"/api/v1/meal-categories/{cat_id}", headers=auth_headers)
    assert d.status_code == 204

    again = await client.post("/api/v1/meal-categories/", headers=auth_headers,
                              json={"name": "svačina v4h"})
    assert again.status_code == 409, again.text
    body = again.json()
    assert body["error"] == "category_inactive_restore_required"
    assert body["category_id"] == cat_id
    assert body["restore_fields"] == {"is_active": True}

    restore = await client.put(f"/api/v1/meal-categories/{cat_id}", headers=auth_headers,
                               json={"is_active": True})
    assert restore.status_code == 200, restore.text
    assert restore.json()["is_active"] is True
    names = [c["name"] for c in (await client.get("/api/v1/meal-categories/",
                                                  headers=auth_headers)).json()]
    assert "Svačina V4H" in names


# ═══════════════════════════════════════════════════════════════════════════
# GAP04 — konec senzoru ⛔ neoznačí zpětně dřívější měření
# ═══════════════════════════════════════════════════════════════════════════

class _R:
    def __init__(self, value, ts, raw=None):
        self.value, self.timestamp, self.raw_value = value, ts, raw


_NOW = datetime(2026, 9, 26, 12, 0, tzinfo=UTC)


def test_gap04_mereni_pred_expiraci_se_neoznaci():
    """Libre senzor skončil před hodinou; /graph nese 12 h historie ⇒ body
    PŘED koncem životnosti jsou platná měření, ⛔ bez `sensor_expired`."""
    g = guard.get_guard_by_id("libre_linkup")
    expires = _NOW - timedelta(hours=1)
    state = guard.SensorState(known=True, present=True, expired=True,
                              activated_at=expires - timedelta(days=15),
                              expires_at=expires)
    items = [
        _R(8.0, expires - timedelta(hours=3), 144),
        _R(8.4, expires - timedelta(hours=2), 151),
        _R(8.9, expires - timedelta(minutes=30), 160),
        _R(9.1, expires + timedelta(minutes=10), 164),
    ]
    res = guard.evaluate(g, items, sensor_state=state, now=_NOW)
    assert res.flags == [None, None, None, guard.FLAG_SENSOR_EXPIRED]
    assert len(res.flags) == len(items)


def test_gap04_mereni_pred_aktivaci_noveho_senzoru_neni_warmup():
    g = guard.get_guard_by_id("libre_linkup")
    activated = _NOW - timedelta(minutes=30)
    state = guard.SensorState(known=True, present=True, expired=False,
                              activated_at=activated,
                              expires_at=activated + timedelta(days=15))
    items = [
        _R(7.0, activated - timedelta(hours=2), 126),   # starý senzor
        _R(7.2, activated + timedelta(minutes=10), 130),  # warm-up nového
    ]
    res = guard.evaluate(g, items, sensor_state=state, now=_NOW)
    assert res.flags == [None, guard.FLAG_WARMUP]


def test_gap04_prosly_bez_znameho_konce_zustava_plosny():
    """Když `expires_at` neznáme, zůstává dosavadní plošný příznak (bez změny)."""
    g = guard.get_guard_by_id("libre_linkup")
    state = guard.SensorState(known=True, present=True, expired=True)
    items = [_R(8.0, _NOW - timedelta(hours=h), 144) for h in (3, 2, 1)]
    res = guard.evaluate(g, items, sensor_state=state, now=_NOW)
    assert res.flags == [guard.FLAG_SENSOR_EXPIRED] * 3


def test_gap04_hypo_se_neoznaci_nikdy():
    g = guard.get_guard_by_id("libre_linkup")
    expires = _NOW - timedelta(hours=1)
    state = guard.SensorState(known=True, present=True, expired=True,
                              activated_at=expires - timedelta(days=15),
                              expires_at=expires)
    res = guard.evaluate(g, [_R(3.2, expires + timedelta(minutes=5), 58)],
                         sensor_state=state, now=_NOW)
    assert res.flags == [None]
