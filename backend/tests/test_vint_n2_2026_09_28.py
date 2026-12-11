"""N2 — backend integrace: VINT-03, VINT-06, VINT-04, VINT-02 (2026-09-28).

Každá oprava = test „dnes spadne → po opravě projde" + stráže (chování, které
se změnit nesmí). Podklad: ``docs/audit-realizace-2026-09-25/overeni-nezavisle/
C-integrace.md``; rozhodnutí majitele 28. 9. (PLAN.md § 2b); záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/N2.md``.

  VINT-03  Garmin backfill: strop 60 počítá POKUSY (🗣️ „pokusy, ne úspěchy")
  VINT-06  Garmin backfill_status: pokrytý den = aspoň 1 ne-null metrika
  VINT-04  Oura: zámek „starý formát" jen pro řádky založené před 1.31.0
           (Q-C3 A); ⛔ `_is_legacy_readiness_score` (skript O111) beze změny
  VINT-02  hypo-risk: starší CGM (16–20 min) jen z prioritního/vybraného
           senzoru, trend ⛔ neslepuje dva senzory, + `cgm_age_min` (Q-C2 B);
           ⭐ DK5: hodnota a notifikace id 11 z prioritního senzoru zůstávají.

VINT-03/04 a mřížka DK5 jsou čisté (fake klient / fake DB); VINT-06 a
VINT-02 přes skutečný Postgres (sandbox).
"""
from __future__ import annotations

import asyncio
import itertools
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional
from zoneinfo import ZoneInfo

from models.oura_daily_sleep import OuraDailySleep
from services import oura_sync_service as oss

UTC = timezone.utc


# ═══════════════════════════════════════════════════════════════════════════
# VINT-03 — Garmin backfill: strop podle pokusů
# ═══════════════════════════════════════════════════════════════════════════

class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return self._rows


def _garmin(monkeypatch, fetch, *, existing_rows=()):
    """GarminService s fake DB/klientem; ``fetch(day_str)`` nahrazuje
    ``_fetch_summary`` (vrátí souhrn nebo hodí). Vrací (svc, attempts, upserts)."""
    from cryptography.fernet import Fernet

    from services import garmin_service as gs

    class _Db:
        async def execute(self, stmt):
            return _Rows(list(existing_rows))

        async def commit(self):
            return None

    svc = gs.GarminService(_Db(), Fernet.generate_key().decode())
    conn = SimpleNamespace(is_active=True, rate_limited_until=None,
                           garmin_token_json="x")
    attempts: list = []
    upserts: list = []

    async def _get_conn(uid):
        return conn

    async def _upsert(uid, day, summary):
        upserts.append(day)

    async def _set_rl(uid, hours=24):
        return None

    async def _tz(db, uid):
        return ZoneInfo("Europe/Prague")

    async def _nosleep(_s):
        return None

    def _fetch(api, d1, d2):
        attempts.append(d1)
        return fetch(d1)

    monkeypatch.setattr(svc, "_get_connection", _get_conn)
    monkeypatch.setattr(svc, "_decrypt_token", lambda enc: {})
    monkeypatch.setattr(svc, "_create_api_client", lambda *a, **kw: object())
    monkeypatch.setattr(svc, "_restore_session", lambda a, t: None)
    monkeypatch.setattr(svc, "_upsert_daily", _upsert)
    monkeypatch.setattr(svc, "_set_rate_limit", _set_rl)
    monkeypatch.setattr(svc, "_fetch_summary", _fetch)
    monkeypatch.setattr(gs, "resolve_user_timezone", _tz)
    monkeypatch.setattr(gs.asyncio, "sleep", _nosleep)
    return svc, attempts, upserts


def _summary(*, failed: int = 0, steps: Optional[int] = 5000):
    s = SimpleNamespace(steps=steps)
    s._failed_metrics = failed
    return s


def test_vint03_limit_plati_i_pro_neuspesne_dny(monkeypatch):
    """Garmin 5xx u všech 7 metrik každý den: dřív 90 pokusů (~630 volání),
    teď strop 60 pokusů a ``truncated``."""
    from services import garmin_service as gs

    svc, attempts, upserts = _garmin(
        monkeypatch, lambda d: _summary(failed=gs.FETCH_SUMMARY_CALLS, steps=None))
    res = asyncio.run(svc.backfill(1, days=90))
    assert len(attempts) == gs.MAX_BACKFILL_FETCH_PER_CALL == 60, len(attempts)
    assert res["truncated"] is True
    assert res["attempts"] == 60
    assert res["fetched"] == 0 and upserts == []
    assert res["failed_days"] == 60


def test_vint03_limit_plati_i_pri_vyjimce_dne(monkeypatch):
    """Obecná výjimka z `_fetch_summary` (den se přeskočí `continue`) se do
    stropu taky počítá."""
    def _boom(d):
        raise RuntimeError("garmin 502")

    svc, attempts, _ups = _garmin(monkeypatch, _boom)
    res = asyncio.run(svc.backfill(1, days=90))
    assert len(attempts) == 60, len(attempts)
    assert res["truncated"] is True and res["fetched"] == 0


def test_vint03_straz_uspesne_dny_beze_zmeny(monkeypatch):
    """Stráž: úspěšná cesta jako dřív — 90 dobrých dní ⇒ 60 stažených, zbytek
    dožene další volání."""
    svc, attempts, upserts = _garmin(monkeypatch, lambda d: _summary())
    res = asyncio.run(svc.backfill(1, days=90))
    assert res["fetched"] == 60 and len(upserts) == 60 and len(attempts) == 60
    assert res["truncated"] is True
    # Klíče odpovědi: dosavadní zůstávají, `attempts` je aditivní.
    for k in ("fetched", "skipped", "rate_limited", "days_requested", "truncated",
              "failed_days", "auth_failed", "max_fetch_per_call"):
        assert k in res


def test_vint03_straz_preskocene_dny_se_do_stropu_nepocitaji(monkeypatch):
    """Stráž (AUD8-029 resumable): dny s daty se přeskočí zdarma — 40 hotových
    + 50 chybějících ⇒ stáhne se všech 50, bez `truncated`."""
    from utils.time_utils import today_prague

    today = today_prague(ZoneInfo("Europe/Prague"))
    rows = [(today - timedelta(days=i), 1000) for i in range(1, 41)]
    svc, attempts, _ups = _garmin(monkeypatch, lambda d: _summary(), existing_rows=rows)
    res = asyncio.run(svc.backfill(1, days=90))
    assert res["skipped"] == 40
    assert res["fetched"] == 50 and len(attempts) == 50
    assert res["truncated"] is False


def test_vint03_straz_429_dal_zastavi_hned(monkeypatch):
    from garminconnect import GarminConnectTooManyRequestsError

    def _b(d):
        raise GarminConnectTooManyRequestsError("429")

    svc, attempts, _ups = _garmin(monkeypatch, _b)
    res = asyncio.run(svc.backfill(1, days=90))
    assert len(attempts) == 1 and res["rate_limited"] is True


# ═══════════════════════════════════════════════════════════════════════════
# VINT-06 — backfill_status počítá jen dny s aspoň jednou metrikou (Postgres)
# ═══════════════════════════════════════════════════════════════════════════

async def _status(db, uid, rows: list[dict], days: int = 10) -> dict:
    from cryptography.fernet import Fernet

    from models.garmin_daily_data import GarminDailyData
    from services.garmin_service import GarminService
    from utils.time_utils import today_prague

    today = today_prague(ZoneInfo("Europe/Prague"))
    for r in rows:
        r = dict(r)
        ago = r.pop("ago")
        db.add(GarminDailyData(user_id=uid, date=today - timedelta(days=ago), **r))
    await db.flush()
    svc = GarminService(db, Fernet.generate_key().decode())
    return await svc.backfill_status(uid, days=days), today


async def test_vint06_prazdny_den_neni_pokryty(db, test_user):
    """3 prázdné řádky (zapsané během 429) + 1 s kroky ⇒ pokrytý 1 den, ne 4."""
    st, today = await _status(db, test_user.id, [
        {"ago": 1}, {"ago": 2}, {"ago": 5},
        {"ago": 3, "steps": 4000},
    ])
    assert st["days_covered"] == 1, st
    assert st["days_missing"] == 9
    assert st["oldest_day"] == st["newest_day"] == (today - timedelta(days=3)).isoformat()


async def test_vint06_namerena_nula_je_pokryty_den_prazdny_ne(db, test_user):
    """Doktrína „naměřená 0 ≠ chybějící": 0 kroků je údaj ⇒ den je pokrytý.
    Den jen se spánkem (bez kroků) je taky pokrytý."""
    st, _today = await _status(db, test_user.id, [
        {"ago": 1, "steps": 0},
        {"ago": 2, "sleep_score": 71},
        {"ago": 4},
    ])
    assert st["days_covered"] == 2, st
    assert st["days_missing"] == 8


# ═══════════════════════════════════════════════════════════════════════════
# VINT-04 — Oura: zámek jen pro řádky založené před nasazením 1.31.0
# ═══════════════════════════════════════════════════════════════════════════

class _Resp:
    def __init__(self, body):
        self.status_code = 200
        self._body = body

    def json(self):
        return self._body


class _FakeOura:
    def __init__(self, pages: dict):
        self.pages = pages

    async def get(self, url, params=None, headers=None):
        endpoint = url.rsplit("/", 1)[-1]
        return _Resp(self.pages.get(endpoint, {"data": [], "next_token": None}))

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Scalar:
    def __init__(self, v):
        self._v = v

    def scalar(self):
        return self._v


class _OuraDb:
    def __init__(self, rows: dict):
        self.rows = rows
        self.added: list = []

    async def execute(self, stmt):
        sql = str(stmt)
        if "FROM oura_daily_sleep" in sql and "max(" not in sql:
            params = stmt.compile().params
            day = next((v for v in params.values() if isinstance(v, date)), None)
            return _Scalar(self.rows.get(day))
        return _Scalar(None)

    def add(self, obj):
        self.added.append(obj)

    async def commit(self):
        return None


def _sleep_item(day: str, readiness: int = 83) -> dict:
    return {"id": f"s-{day}", "day": day, "type": "long_sleep",
            "total_sleep_duration": 25000,
            "readiness": {"score": readiness, "temperature_deviation": 0.1}}


def _oura_sync(monkeypatch, rec: OuraDailySleep, daily_score: int) -> None:
    day = rec.date.isoformat()
    client = _FakeOura({
        "sleep": {"data": [_sleep_item(day)], "next_token": None},
        "daily_sleep": {"data": [{"day": day, "score": daily_score}], "next_token": None},
    })

    async def _token(db_, uid):
        return "tok"

    async def _tz(db_, uid):
        return ZoneInfo("Europe/Prague")

    monkeypatch.setattr(oss, "get_valid_token", _token)
    monkeypatch.setattr(oss, "resolve_user_timezone", _tz)
    monkeypatch.setattr(oss.httpx, "AsyncClient", lambda **kw: client)
    oss._last_sync_ts.clear()
    asyncio.run(oss.sync_oura_data(_OuraDb({rec.date: rec}), 1, days_back=3, force=True))


def _row(day: date, created_at: Optional[datetime], score: int = 83) -> OuraDailySleep:
    rec = OuraDailySleep(user_id=1, date=day, score=score, total_sleep_seconds=25000,
                         raw_json=_sleep_item(day.isoformat(), 83))
    rec.created_at = created_at
    return rec


def test_vint04_novy_radek_83_83_se_smi_aktualizovat(monkeypatch):
    """Řádek založený novým kódem (po 1.31.0), pravé skóre spánku náhodou =
    připravenost 83 ⇒ pozdější oprava od Oury (58) se PŘIJME. Dřív zůstalo 83."""
    rec = _row(date(2026, 9, 28), datetime(2026, 9, 28, 6, 0, tzinfo=UTC))
    _oura_sync(monkeypatch, rec, 58)
    assert rec.score == 58


def test_vint04_straz_historicky_radek_zustava_zamceny(monkeypatch):
    """Stráž: řádek založený PŘED nasazením 1.31.0 se shodou s připraveností
    (bez zálohy O111) sync dál ⛔ nepřepisuje."""
    rec = _row(date(2026, 9, 20), datetime(2026, 9, 20, 7, 0, tzinfo=UTC))
    _oura_sync(monkeypatch, rec, 58)
    assert rec.score == 83


def test_vint04_straz_bez_created_at_puvodni_chovani(monkeypatch):
    rec = _row(date(2026, 9, 21), None)
    _oura_sync(monkeypatch, rec, 58)
    assert rec.score == 83


def test_vint04_hranice_nasazeni_1_31_0():
    """Cutover = konec nasazení 1.31.0 (EVIDENCE: 2026-09-27 20:37 CEST = 18:37 UTC)."""
    assert oss._LEGACY_SCORE_CUTOVER == datetime(2026, 9, 27, 18, 37, tzinfo=UTC)
    tesne_pred = _row(date(2026, 9, 27), datetime(2026, 9, 27, 18, 36, 59, tzinfo=UTC))
    presne = _row(date(2026, 9, 27), datetime(2026, 9, 27, 18, 37, tzinfo=UTC))
    naivni_po = _row(date(2026, 9, 28), datetime(2026, 9, 28, 1, 0))  # naivní = UTC
    assert oss._sync_zamkne_skore(tesne_pred) is True
    assert oss._sync_zamkne_skore(presne) is False
    assert oss._sync_zamkne_skore(naivni_po) is False


def test_vint04_nova_funkce_jen_pro_sync_o111_beze_zmeny():
    """⛔ `_is_legacy_readiness_score` (sdílí ji skript O111) se NEZMĚNILA:
    nový řádek 83/83 pro ni pořád JE shoda — rozhoduje až `_sync_zamkne_skore`."""
    rec = _row(date(2026, 9, 28), datetime(2026, 9, 28, 6, 0, tzinfo=UTC))
    assert oss._is_legacy_readiness_score(rec) is True
    assert oss._sync_zamkne_skore(rec) is False
    # Starý řádek zpracovaný skriptem O111 (záloha vyplněná) ⇒ nezamčený.
    old =_row(date(2026, 9, 20), datetime(2026, 9, 20, tzinfo=UTC))
    old.score_legacy_readiness = 83
    assert oss._sync_zamkne_skore(old) is False


# ═══════════════════════════════════════════════════════════════════════════
# VINT-02 — hypo-risk: starší CGM jen z prioritního/vybraného senzoru
# ═══════════════════════════════════════════════════════════════════════════

PREFER_DEXCOM = {"cgm": {"mode": "prefer", "preferred": "dexcom_share"}}
_seq = {"n": 0}


def _gr(uid: int, value: float, minutes_ago: float, source: str):
    from models.glucose_reading import GlucoseReading

    _seq["n"] += 1
    return GlucoseReading(
        user_id=uid, value=value,
        timestamp=datetime.now(UTC) - timedelta(minutes=minutes_ago),
        source=source, is_calibration=False,
        idempotency_key=f"n2-{source[:6]}-{_seq['n']}-{int(minutes_ago * 60)}",
    )


async def _risk(db, uid: int, prefs: Optional[dict], rows: list, *, iob: Optional[float] = None):
    from models.iob_timeline import IOBTimeline
    from models.user_profile import UserProfile
    from routers.statistics import calculate_risk_score

    if prefs is not None:
        db.add(UserProfile(user_id=uid, data_source_preferences=prefs))
    for r in rows:
        db.add(r)
    if iob is not None:
        db.add(IOBTimeline(user_id=uid, iob_value=iob,
                           timestamp=datetime.now(UTC) - timedelta(minutes=1)))
    await db.flush()
    return await calculate_risk_score(db, uid)


async def test_vint02_stary_prioritni_dexcom_trend_neslepuje_libre(db, test_user):
    """⭐ Audit: prioritní Dexcom 3,2 (16 min) + Libre 9,0 (18 min). Dřív trend
    slepený z obou („3,2 proti 9 = rychle klesá"). Teď: hodnota 3,2 zůstává
    (DK5), trend jen z Dexcomu (1 bod ⇒ neznámý), + stáří dat."""
    uid = test_user.id
    risk = await _risk(db, uid, PREFER_DEXCOM, [
        _gr(uid, 3.2, 16, "dexcom_share"),
        _gr(uid, 9.0, 18, "libre_api"),
    ])
    assert risk.cgm_value == 3.2, "DK5: hodnota z prioritního senzoru zůstává"
    assert risk.cgm_trend is None, "trend ⛔ ze dvou senzorů"
    assert risk.score >= 35 and "CGM 3.2 (nizka)" in risk.contributing_factors
    assert risk.cgm_age_min is not None and 15.5 <= risk.cgm_age_min <= 17.0


async def test_vint02_dva_stare_senzory_bez_priority_nemichaji_trend(db, test_user):
    """Bez nastavené priority: vybraný (nejnovější) Libre 4,4 (16 min),
    Dexcom 8,0 (17, 19 min). Dřív „4,4 a klesá" (+40) jen díky Dexcomu v řadě."""
    uid = test_user.id
    risk = await _risk(db, uid, None, [
        _gr(uid, 4.4, 16, "libre_api"),
        _gr(uid, 8.0, 17, "dexcom_share"),
        _gr(uid, 8.0, 19, "dexcom_share"),
    ])
    assert risk.cgm_value == 4.4
    assert risk.cgm_trend is None
    assert not any("klesa" in f for f in risk.contributing_factors)


async def test_vint02_dk5_stary_prioritni_klesa_id11_vznika_dal(db, test_user):
    """⭐ DK5 stráž (audit: skóre 90): jen prioritní Dexcom 3,2 (16 min) a
    4,5 (20 min), IOB 3 ⇒ „CGM 3,2 a klesá" + IOB ⇒ skóre ≥ 70 ⇒ notifikace
    id 11 vzniká DÁL (Q-C2 B: nic neubrat)."""
    uid = test_user.id
    risk = await _risk(db, uid, PREFER_DEXCOM, [
        _gr(uid, 3.2, 16, "dexcom_share"),
        _gr(uid, 4.5, 19.5, "dexcom_share"),
    ], iob=3.0)
    assert risk.cgm_value == 3.2
    assert risk.cgm_trend == "rapidly_falling"
    assert "CGM 3.2 a klesa" in risk.contributing_factors
    assert risk.score >= 70, "id 11 (mobil: skóre ≥ 70) musí vzniknout dál"


async def test_vint02_dk5_druhy_senzor_v_rade_prioritnimu_nevadi(db, test_user):
    """DK5: prioritní Dexcom 3,2 (16) a 3,9 (19) klesá; mezi nimi Libre 9 (17).
    Trend z Dexcomu (klesá) ⇒ +40 zůstává."""
    uid = test_user.id
    risk = await _risk(db, uid, PREFER_DEXCOM, [
        _gr(uid, 3.2, 16, "dexcom_share"),
        _gr(uid, 9.0, 17, "libre_api"),
        _gr(uid, 3.9, 19, "dexcom_share"),
    ], iob=3.0)
    assert risk.cgm_value == 3.2
    assert risk.cgm_trend in ("falling", "rapidly_falling")
    assert risk.score >= 70


async def test_vint02_straz_rucni_zadani_bez_senzoru_zustava(db, test_user):
    """Stráž: jen ruční zadání (žádný senzor) ⇒ jako dřív (3,5 a trend z řady)."""
    uid = test_user.id
    risk = await _risk(db, uid, None, [
        _gr(uid, 3.5, 2, "manual"),
        _gr(uid, 4.6, 12, "manual"),
    ])
    assert risk.cgm_value == 3.5
    assert risk.cgm_trend in ("falling", "rapidly_falling")


async def test_vint02_straz_cerstvy_fallback_libre_plati(db, test_user):
    """Stráž (K3-1): prioritní Dexcom mlčí 18 min, Libre 3,2 čerstvý ⇒ Libre."""
    uid = test_user.id
    risk = await _risk(db, uid, PREFER_DEXCOM, [
        _gr(uid, 5.5, 18, "dexcom_share"),
        _gr(uid, 3.2, 1, "libre_api"),
        _gr(uid, 3.6, 4, "libre_api"),
    ])
    assert risk.cgm_value == 3.2
    assert risk.cgm_trend in ("falling", "rapidly_falling")


async def test_vint02_stari_dat_ve_vystupu(db, test_user):
    """Q-C2 B: „stáří dat" = `cgm_age_min` (minuty od měření `cgm_value`)."""
    uid = test_user.id
    fresh = await _risk(db, uid, PREFER_DEXCOM, [
        _gr(uid, 6.0, 1, "dexcom_share"), _gr(uid, 6.1, 6, "dexcom_share"),
    ])
    assert fresh.cgm_age_min is not None and 0.5 <= fresh.cgm_age_min <= 2.0


async def test_vint02_stari_dat_stary_senzor(db, test_user):
    uid = test_user.id
    stale = await _risk(db, uid, PREFER_DEXCOM, [
        _gr(uid, 3.2, 16, "dexcom_share"), _gr(uid, 4.5, 19.5, "dexcom_share"),
    ])
    assert stale.cgm_age_min is not None and 15.5 <= stale.cgm_age_min <= 17.0


async def test_vint02_stari_dat_bez_cgm_je_none(db, test_user):
    risk = await _risk(db, test_user.id, None, [])
    assert risk.cgm_value is None and risk.cgm_age_min is None


async def test_vint02_stari_dat_rucni_zadani(db, test_user):
    uid = test_user.id
    risk = await _risk(db, uid, None, [_gr(uid, 3.5, 2, "manual")])
    assert risk.cgm_age_min is not None and 1.5 <= risk.cgm_age_min <= 3.0


def test_vint02_kontrakt_odpovedi_jen_pridava():
    """Kontrakt: dosavadní pole beze změny (mobil čte `score`, `iob_value`;
    `tasks/risk_monitor.py` `score` + `contributing_factors`), `cgm_age_min`
    je aditivní a volitelné."""
    from routers.statistics import HypoRiskScoreResponse

    fields = HypoRiskScoreResponse.model_fields
    for k in ("score", "risk_level", "cgm_value", "cgm_trend", "iob_value",
              "body_battery", "stress", "contributing_factors", "timestamp"):
        assert k in fields
    assert "cgm_age_min" in fields
    assert fields["cgm_age_min"].is_required() is False


# ── DK5 mřížka: hodnota nikdy jiná než dřív; výsledek čistě z prioritního
#    senzoru nikdy horší než dřív (fake DB, bez Postgresu) ────────────────────

class _Res:
    def __init__(self, rows=(), scalar=None):
        self._rows, self._scalar = list(rows), scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class _RiskDb:
    def __init__(self, rows, prefs):
        self.rows, self.prefs = rows, prefs

    async def execute(self, stmt):
        sql = str(stmt)
        if "FROM glucose_readings" in sql:
            return _Res(sorted(self.rows, key=lambda r: r.timestamp, reverse=True)[:60])
        if "user_profiles" in sql:
            return _Res(scalar=self.prefs)
        return _Res()


def _legacy_cgm_part(rows, prefs, now):
    """Snímek logiky PŘED VINT-02 (HEAD 791bd0c7, statistics.py 839–886):
    vrací (cgm_value, trend, body_za_CGM, řada_jen_z_jednoho_senzoru)."""
    from services import cgm_source_priority as csp

    recent = sorted(rows, key=lambda r: r.timestamp, reverse=True)[:60]
    pref = csp.parse_preference(prefs)
    chosen = csp.select_for_alarm(recent, pref, now=now)
    if chosen is not None:
        value = chosen.value
        series = [r for r in recent if csp.source_id_for_reading(r.source) == chosen.source_id]
    else:
        value = recent[0].value if recent else None
        series = recent[:4]
    trend = None
    if len(series) >= 2:
        delta = series[0].value - series[-1].value
        mins = (series[0].timestamp - series[-1].timestamp).total_seconds() / 60
        rate = delta / mins if mins > 0 else 0
        trend = ("rapidly_falling" if rate < -0.2 else "falling" if rate < -0.1
                 else "rising" if rate > 0.1 else "stable")
    pts = 0
    if value is not None:
        if value < 4.5 and trend in ("falling", "rapidly_falling"):
            pts = 40
        elif value < 4.0:
            pts = 35
        elif value < 5.0 and trend == "rapidly_falling":
            pts = 25
    sids = {csp.source_id_for_reading(r.source) for r in series} - {None}
    return value, trend, pts, len(sids) <= 1


def _grid():
    ages = (16, 17.5, 19.5)
    vals = (3.2, 4.4, 9.0)
    prefs_opts = (None, PREFER_DEXCOM,
                  {"cgm": {"mode": "prefer", "preferred": "libre_linkup"}})
    for prefs in prefs_opts:
        for dex in itertools.chain([()], itertools.combinations(ages, 1),
                                   itertools.combinations(ages, 2)):
            for lib in itertools.chain([()], itertools.combinations(ages, 1)):
                if not dex and not lib:
                    continue
                if set(dex) & set(lib):
                    continue
                for dv, lv in itertools.product(vals, vals):
                    yield prefs, dex, lib, dv, lv


def test_vint02_dk5_mrizka_nic_neubira():
    """⭐ DK5 pro všechny kombinace stavu 16–20 min (Dexcom 0–2 body, Libre
    0–1 bod, tři preference, tři úrovně glykémie; Dexcom ve dvojici klesá):
      1. `cgm_value` je VŽDY stejná jako před opravou (nic se neubírá);
      2. kde dřív řada byla jen z jednoho senzoru (výsledek čistě z
         prioritního/vybraného senzoru), jsou body za CGM ⛔ stejné.
    Jediný rozdíl smí být tam, kde dřívější trend slepil dva senzory
    (to hlídají testy `…trend_neslepuje…` / `…nemichaji_trend` výš).
    Stráž: projde na kódu před opravou i po ní."""
    from routers.statistics import calculate_risk_score

    checked = 0
    for prefs, dex, lib, dv, lv in _grid():
        now = datetime.now(UTC)
        rows = []
        for i, a in enumerate(sorted(dex)):
            # dvojice Dexcomu: novější bod nižší ⇒ klesá
            rows.append(SimpleNamespace(value=dv + 0.8 * i, source="dexcom_share",
                                        timestamp=now - timedelta(minutes=a)))
        for a in lib:
            rows.append(SimpleNamespace(value=lv, source="libre_api",
                                        timestamp=now - timedelta(minutes=a)))
        old_v, _old_t, old_pts, single = _legacy_cgm_part(rows, prefs, now)
        new = asyncio.run(calculate_risk_score(_RiskDb(rows, prefs), 1))
        new_pts = new.score  # bez IOB/Garmin = jen body za CGM
        assert new.cgm_value == old_v, (prefs, dex, lib, dv, lv)
        if single:
            assert new_pts == old_pts, (prefs, dex, lib, dv, lv, old_pts, new_pts)
        checked += 1
    assert checked > 100
