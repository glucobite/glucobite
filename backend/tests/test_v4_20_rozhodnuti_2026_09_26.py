"""V4-20 — provedení schválených rozhodnutí V4 (backend část, 26. 9. 2026).

🗣️ Majitel 26. 9.: *„jj otazky V4 dle tvych doporuceni"* ⇒ všechny podle doporučení
(`docs/audit-realizace-2026-09-25/PRUBEH.md` → „🔌 V4 — otázky").

  O110 → C  ranní predikce (Oura) se ⛔ NEUKÁŽE, když chybí víc než jedna složka
            (server vrátí `available:false` + `reason`; jedna chybějící = jako dřív
            + „Chybí: …").
  O111 → C  stará „skóre spánku", ve kterých je ve skutečnosti připravenost:
            ⭐ nejdřív přidávající migrace 0093 (záložní sloupec
            `oura_daily_sleep.score_legacy_readiness`), pak jednorázový skript
            `scripts/oprava_oura_skore_spanku.py` (nanečisto → --zaloha → --ostre).
  O112 → B  Libre „senzor není" ⇒ `sensor_inactive` jen OD PRVNÍHO „není"
            (sloupec `libre_connections.sensor_absent_since`, táž migrace 0093),
            ⛔ ne zpětně celých ~12 h z `/graph`. ⭐ Hypo se nikdy neoznačí.

Každý test popisuje SPRÁVNÉ chování; na kódu před V4-20 spadl
(záznam: docs/audit-realizace-2026-09-25/vlny/zaznamy/V4-20.md).
"""
from __future__ import annotations

import asyncio
import importlib.util
import json
import pathlib
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from typing import Optional
from zoneinfo import ZoneInfo

import pytest
import sqlalchemy as sa

from models.libre_connection import LibreConnection
from models.oura_daily_sleep import OuraDailySleep
from services import cgm_ingest_guard as guard
from services import libre_link_up_poller as llu
from services import oura_sync_service as oss

UTC = timezone.utc
_MIGRACE = (pathlib.Path(__file__).resolve().parents[1] / "migrations" / "versions"
            / "0093_o111_o112_zaloha_skore_a_senzor_neni.py")


# ═════════════════════════════════════════════════════════════════════════════
# O110 → C — ranní predikce s víc než jednou chybějící složkou se neukáže
# ═════════════════════════════════════════════════════════════════════════════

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
    """SELECT oura_daily_readiness → řádky téhož dne; jinak spánek (nejnovější první)."""

    def __init__(self, sleep_rows, readiness_rows=()):
        self.sleep_rows = sleep_rows
        self.readiness_rows = list(readiness_rows)

    async def execute(self, stmt):
        sql = str(stmt)
        if "oura_daily_readiness" in sql:
            params = stmt.compile().params
            day = next((v for v in params.values() if isinstance(v, date)), None)
            return _Rows([r for r in self.readiness_rows if day is None or r.date == day])
        return _Rows(sorted(self.sleep_rows, key=lambda r: r.date, reverse=True))


def _night(d, *, hrv=45.0, rhr=55.0, temp=0.1, score=80):
    return SimpleNamespace(date=d, average_hrv=hrv, average_heart_rate=rhr,
                           temperature_deviation=temp, score=score)


def _today():
    from utils.time_utils import today_prague
    return today_prague(ZoneInfo("Europe/Prague"))


def _strain(monkeypatch, db):
    from services import morning_strain_service as mss

    async def _tz(db_, uid):
        return ZoneInfo("Europe/Prague")

    monkeypatch.setattr(mss, "resolve_user_timezone", _tz)
    return asyncio.run(mss.calculate_morning_strain(db, 1))


def test_o110_dve_chybejici_slozky_predikce_neni(monkeypatch):
    """⭐ Modelová situace O110: prsten v noci neměřil teplotu a připravenost
    ještě není ⇒ dřív „25/100 — nízké riziko" + „Chybí: teplota, připravenost".
    Po O110 C: skóre ⛔ není (available:false), důvod a chybějící složky ano."""
    t = _today()
    rows = [_night(t, temp=None)] + [_night(t - timedelta(days=d)) for d in (1, 2, 3)]
    res = _strain(monkeypatch, _StrainDb(rows))  # žádná připravenost
    assert res["available"] is False
    assert res["reason"] == "too_many_unknown_components"
    assert sorted(res["unknown_components"]) == ["readiness", "temperature"]
    assert res["date"] == t.isoformat()
    # ⛔ Žádné číslo, které by šlo omylem ukázat (stará APK čte jen `available`).
    assert "score" not in res and "risk_level" not in res


def test_o110_jedna_chybejici_slozka_predikce_zustava(monkeypatch):
    """O110: „jinak A" — jedna chybějící složka ⇒ skóre jako dřív + „Chybí: …"."""
    t = _today()
    rows = [_night(t, temp=None)] + [_night(t - timedelta(days=d)) for d in (1, 2, 3)]
    rd = [SimpleNamespace(date=t, score=85)]
    res = _strain(monkeypatch, _StrainDb(rows, rd))
    assert res["available"] is True
    assert res["unknown_components"] == ["temperature"]
    assert isinstance(res["score"], int)


def test_o110_tri_chybejici_slozky_predikce_neni(monkeypatch):
    t = _today()
    rows = ([_night(t, temp=None, score=None)]
            + [_night(t - timedelta(days=d)) for d in (1, 2, 3)])
    res = _strain(monkeypatch, _StrainDb(rows))
    assert res["available"] is False
    assert sorted(res["unknown_components"]) == ["readiness", "sleep", "temperature"]


def test_o110_router_propusti_duvod_beze_zmeny():
    """Router `/oura/morning-strain` výsledek služby jen předá (⛔ nepřepíše
    `available:false` na `insufficient_data`)."""
    import inspect

    from routers import oura as oura_router
    src = inspect.getsource(oura_router.oura_morning_strain)
    assert "return result" in src


# ═════════════════════════════════════════════════════════════════════════════
# Migrace 0093 — jen přidává (O111 záloha + O112 čas prvního „není")
# ═════════════════════════════════════════════════════════════════════════════

def _migrace():
    if not _MIGRACE.exists():
        pytest.fail(f"Chybí migrace {_MIGRACE.name} (⛔ test se nesmí přeskočit).")
    spec = importlib.util.spec_from_file_location("mig0093", _MIGRACE)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migrace_0093_navazuje_na_0092_a_je_jedina_hlava():
    m = _migrace()
    assert (m.revision, m.down_revision) == ("0093", "0092")
    # Jediná hlava: nikdo jiný na 0092 nenavazuje.
    verze = _MIGRACE.parent
    navazuje = [p.name for p in verze.glob("*.py")
                if 'down_revision = "0092"' in p.read_text(encoding="utf-8")]
    assert navazuje == [_MIGRACE.name]


def test_modely_znaji_nove_sloupce():
    assert "score_legacy_readiness" in OuraDailySleep.__table__.c
    assert OuraDailySleep.__table__.c.score_legacy_readiness.nullable
    assert "sensor_absent_since" in LibreConnection.__table__.c
    assert LibreConnection.__table__.c.sensor_absent_since.nullable


async def test_migrace_0093_upgrade_downgrade_idempotentni(db, test_user):
    """Skutečná PostgreSQL v transakci testu (DDL se na konci vrátí).
    Sloupce existují z modelu ⇒ downgrade ×2 → upgrade ×2; řádky přežijí."""
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    m = _migrace()
    db.add(OuraDailySleep(user_id=test_user.id, date=date(2026, 9, 20), score=83,
                          raw_json={"readiness": {"score": 83}}))
    await db.flush()
    conn = await db.connection()

    def _beh(sync_conn, kroky):
        ctx = MigrationContext.configure(sync_conn)
        with Operations.context(ctx):
            for k in kroky:
                getattr(m, k)()

    def _sloupce(sync_conn):
        insp = sa.inspect(sync_conn)
        return ({c["name"] for c in insp.get_columns("oura_daily_sleep")},
                {c["name"] for c in insp.get_columns("libre_connections")})

    await conn.run_sync(_beh, ["downgrade", "downgrade"])
    oura, libre = await conn.run_sync(_sloupce)
    assert "score_legacy_readiness" not in oura and "sensor_absent_since" not in libre
    await conn.run_sync(_beh, ["upgrade", "upgrade"])
    oura, libre = await conn.run_sync(_sloupce)
    assert "score_legacy_readiness" in oura and "sensor_absent_since" in libre
    zbylo = (await db.execute(sa.text(
        "SELECT score, score_legacy_readiness FROM oura_daily_sleep WHERE user_id = :u"),
        {"u": test_user.id})).one()
    assert (zbylo.score, zbylo.score_legacy_readiness) == (83, None)  # ⛔ žádný backfill


# ═════════════════════════════════════════════════════════════════════════════
# O111 → C — oprava starých skóre spánku (záloha → přepis), skript pro B2
# ═════════════════════════════════════════════════════════════════════════════

def _skript():
    p = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "oprava_oura_skore_spanku.py"
    if not p.exists():
        pytest.fail("Chybí scripts/oprava_oura_skore_spanku.py (O111 C).")
    from scripts import oprava_oura_skore_spanku as s
    return s


D_SPATNA_NOC = date(2026, 9, 20)   # spánek 58, připravenost 83 (modelová situace O111)
D_NOVY = date(2026, 9, 21)         # nový kód: skóre spánku 74, připravenost 80
D_BEZ_DAILY = date(2026, 9, 22)    # starý zápis 90 = připravenost, /daily_sleep nic
D_SHODA = date(2026, 9, 23)        # starý zápis 77 = připravenost = i spánek 77


async def _seed_oura(db, uid):
    for d, score, rd in ((D_SPATNA_NOC, 83, 83), (D_NOVY, 74, 80),
                         (D_BEZ_DAILY, 90, 90), (D_SHODA, 77, 77)):
        db.add(OuraDailySleep(user_id=uid, date=d, score=score,
                              raw_json={"day": d.isoformat(),
                                        "readiness": {"score": rd}}))
    await db.flush()


def _fetch_ok(scores: dict):
    calls = []

    async def fetch(session, user_id, start, end):
        calls.append((user_id, start, end))
        return dict(scores), None
    fetch.calls = calls
    return fetch


async def _stav(db, uid):
    rows = (await db.execute(sa.text(
        "SELECT date, score, score_legacy_readiness FROM oura_daily_sleep "
        "WHERE user_id = :u ORDER BY date"), {"u": uid})).fetchall()
    return {r.date: (r.score, r.score_legacy_readiness) for r in rows}


async def test_o111_nanecisto_nic_nemeni_ale_vse_vypise(db, test_user, tmp_path):
    s = _skript()
    await _seed_oura(db, test_user.id)
    pred = await _stav(db, test_user.id)
    fetch = _fetch_ok({D_SPATNA_NOC: 58, D_SHODA: 77, D_NOVY: 74})
    v = await s.proved(db, rezim="nanecisto", zaloha_dir=str(tmp_path), fetch=fetch)
    assert await _stav(db, test_user.id) == pred
    assert v["zaloha"] is None and not list(tmp_path.iterdir())
    by_day = {z["date"]: z for z in v["zmeny"]}
    # Řádek nového kódu (74 ≠ připravenost 80) ⛔ není kandidát.
    assert D_NOVY not in by_day
    assert (by_day[D_SPATNA_NOC]["stara"], by_day[D_SPATNA_NOC]["nova"],
            by_day[D_SPATNA_NOC]["stav"]) == (83, 58, "prepsat")
    # ⛔ Nikdy potichu: „neznámo" je v seznamu výslovně.
    assert (by_day[D_BEZ_DAILY]["nova"], by_day[D_BEZ_DAILY]["stav"]) == (None, "nezname")
    assert by_day[D_SHODA]["stav"] == "shoda"


async def test_o111_zaloha_jen_zapise_json(db, test_user, tmp_path):
    s = _skript()
    await _seed_oura(db, test_user.id)
    pred = await _stav(db, test_user.id)
    v = await s.proved(db, rezim="zaloha", zaloha_dir=str(tmp_path),
                       fetch=_fetch_ok({D_SPATNA_NOC: 58, D_SHODA: 77}))
    assert await _stav(db, test_user.id) == pred
    obsah = json.loads(pathlib.Path(v["zaloha"]).read_text(encoding="utf-8"))
    zalozene = {r["date"]: r["score"] for r in obsah["oura_daily_sleep"]}
    assert zalozene[D_SPATNA_NOC.isoformat()] == 83
    assert zalozene[D_BEZ_DAILY.isoformat()] == 90


async def test_o111_ostre_zalohuje_a_prepise_idempotentne(db, test_user, tmp_path):
    """⭐ Modelová situace O111: 20. 9. „spánek 83" (= připravenost) ⇒ 58,
    staré číslo 83 zůstane v záložním sloupci. Den bez /daily_sleep ⇒ NULL
    (neznámo) se zálohou 90. Druhý běh už nic nenajde."""
    s = _skript()
    await _seed_oura(db, test_user.id)
    v = await s.proved(db, rezim="ostre", zaloha_dir=str(tmp_path),
                       fetch=_fetch_ok({D_SPATNA_NOC: 58, D_SHODA: 77}))
    assert v["zaloha"] and pathlib.Path(v["zaloha"]).exists()
    st = await _stav(db, test_user.id)
    assert st[D_SPATNA_NOC] == (58, 83)
    assert st[D_BEZ_DAILY] == (None, 90)
    assert st[D_SHODA] == (77, 77)          # číslo stejné, jen označeno „zpracováno"
    assert st[D_NOVY] == (74, None)         # ⛔ nový správný řádek nedotčen
    v2 = await s.proved(db, rezim="ostre", zaloha_dir=str(tmp_path),
                        fetch=_fetch_ok({D_SPATNA_NOC: 58}))
    assert v2["kandidatu"] == 0 and v2["zmeneno"] == 0
    assert await _stav(db, test_user.id) == st


async def test_o111_chyba_oury_nic_neprepise(db, test_user, tmp_path):
    """⛔ Nikdy potichu: když /daily_sleep selže, NIC se nepřepíše ani na NULL
    — uživatel je v seznamu „nelze ověřit"."""
    s = _skript()
    await _seed_oura(db, test_user.id)
    pred = await _stav(db, test_user.id)

    async def fetch(session, user_id, start, end):
        return {D_SPATNA_NOC: 58}, "http_500"

    v = await s.proved(db, rezim="ostre", zaloha_dir=str(tmp_path), fetch=fetch)
    assert await _stav(db, test_user.id) == pred
    assert v["zmeneno"] == 0
    assert [n["user_id"] for n in v["nelze_overit"]] == [test_user.id]


def test_o111_sync_po_oprave_radek_uz_nezamyka():
    """Po skriptu (záloha vyplněná) už řádek NENÍ „historická připravenost",
    i když se skóre spánku náhodou rovná připravenosti ⇒ sync ho smí
    aktualizovat."""
    rec = SimpleNamespace(score=77, score_legacy_readiness=77,
                          raw_json={"readiness": {"score": 77}})
    assert oss._is_legacy_readiness_score(rec) is False
    stary = SimpleNamespace(score=83, score_legacy_readiness=None,
                            raw_json={"readiness": {"score": 83}})
    assert oss._is_legacy_readiness_score(stary) is True


# ═════════════════════════════════════════════════════════════════════════════
# O112 → B — „senzor není" jen od prvního „není", ⛔ ne zpětně 12 h
# ═════════════════════════════════════════════════════════════════════════════

NOW = datetime(2026, 9, 26, 18, 5, tzinfo=UTC)


@dataclass
class R:
    value: float
    timestamp: datetime
    raw_value: Optional[int] = None


def _graf_12h(value=7.2, step_min=15, start=None):
    """Modelová situace O112: /graph 6:00–18:00, průměr 7,2 (reálná měření)."""
    start = start or NOW.replace(hour=6, minute=0)
    n = int((NOW - start).total_seconds() // (step_min * 60)) + 1
    return [R(value=value + (0.1 if i % 2 else 0.0),
              timestamp=start + timedelta(minutes=i * step_min),
              raw_value=130 + (i % 2)) for i in range(n)]


def test_o112_senzor_neni_poprve_ted_zpetne_nic_neoznaci():
    """⭐ Dnes spadne: 12 h reálných měření z /graph se označí všechna ⇒ čas
    v cíli za den jen z noci a rána."""
    g = guard.get_guard_by_id("libre_linkup")
    items = _graf_12h()
    state = guard.SensorState(known=True, present=False, absent_since=NOW)
    res = guard.evaluate(g, items, sensor_state=state, now=NOW)
    assert len(res.flags) == len(items)
    assert all(f is None for f in res.flags[:-1])


def test_o112_oznaci_se_jen_mereni_od_prvniho_neni():
    g = guard.get_guard_by_id("libre_linkup")
    items = _graf_12h()
    since = NOW - timedelta(hours=1)
    state = guard.SensorState(known=True, present=False, absent_since=since)
    res = guard.evaluate(g, items, sensor_state=state, now=NOW)
    for it, f in zip(items, res.flags):
        assert (f == guard.FLAG_SENSOR_INACTIVE) == (it.timestamp >= since)


def test_o112_bez_znameho_okamziku_se_zpetne_neoznacuje():
    """Když volající okamžik nezná, platí „od teď" (⛔ nikdy ne zpětně)."""
    g = guard.get_guard_by_id("libre_linkup")
    state = guard.libre_sensor_state({}, NOW)
    res = guard.evaluate(g, _graf_12h(), sensor_state=state, now=NOW)
    assert guard.FLAG_SENSOR_INACTIVE not in res.flags


def test_o112_hypo_po_prvnim_neni_se_nikdy_neoznaci():
    """⭐ Fail-open V4-H zůstává: hypo hodnota se neoznačí ani po „není"."""
    g = guard.get_guard_by_id("libre_linkup")
    since = NOW - timedelta(hours=1)
    items = [R(3.2, NOW - timedelta(minutes=30), 58), R(8.0, NOW - timedelta(minutes=15), 144)]
    state = guard.SensorState(known=True, present=False, absent_since=since)
    res = guard.evaluate(g, items, sensor_state=state, now=NOW)
    assert res.flags == [None, guard.FLAG_SENSOR_INACTIVE]


# ── poller: čas prvního „není" se zapamatuje, drží a po návratu senzoru smaže ──

class _FakeConn:
    def __init__(self):
        self.user_id = 1
        self.is_active = True
        self.enc_email = "e"
        self.enc_password = "p"
        self.region = "api-eu.libreview.io"
        self.patient_id = "patient-1"
        self.sensor_serial = None
        self.sensor_activated_at = None
        self.sensor_expires_at = None
        self.sensor_absent_since = None
        self.last_sync_at = None


class _FakeDb:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        return None


class _FakeGlucoseService:
    calls: list = []

    def __init__(self, db):
        pass

    async def create_batch(self, items, user_id, quality_flags=None):
        _FakeGlucoseService.calls.append(list(quality_flags or []))
        return len(items), 0, []


def _poller(monkeypatch, conn, *, sensor, items, graph_exc=None):
    poller = llu.LibreLinkUpPoller(_FakeDb(), "0" * 43 + "=")

    async def _get_connection(uid):
        return conn

    async def _user_tz(uid):
        return ZoneInfo("Europe/Prague")

    async def _login(client, email, password, host, redirects=0):
        return llu._LluSession(token="t", account_id="a", host=host, patient_id=None,
                               expires_at=datetime.now(UTC).timestamp() + 3600)

    async def _get_connections(client, sess, email):
        payload = {"patientId": "patient-1"}
        if sensor is not None:
            payload["sensor"] = sensor
        return payload

    async def _get_graph(client, sess, patient_id, email):
        if graph_exc is not None:
            raise graph_exc
        return {}

    monkeypatch.setattr(poller, "_get_connection", _get_connection)
    monkeypatch.setattr(poller, "_user_tz", _user_tz)
    monkeypatch.setattr(poller, "_decrypt", lambda enc: "x")
    monkeypatch.setattr(poller, "_login", _login)
    monkeypatch.setattr(poller, "_get_connections", _get_connections)
    monkeypatch.setattr(poller, "_get_graph", _get_graph)
    monkeypatch.setattr(poller, "_graph_to_items", lambda *a, **k: list(items))
    monkeypatch.setattr(llu, "GlucoseService", _FakeGlucoseService)
    llu._auth_cache.clear()
    return poller


def test_o112_poller_zapamatuje_prvni_neni_a_drzi_ho(monkeypatch):
    """⭐ Dnes spadne: poller čas prvního „není" nikde nedrží ⇒ každý tik
    označí celou 12h historii z /graph."""
    conn = _FakeConn()
    now = datetime.now(UTC)
    stare = [R(7.2, now - timedelta(hours=h), 130) for h in (6, 3, 1)]
    _FakeGlucoseService.calls = []

    p = _poller(monkeypatch, conn, sensor=None, items=stare)
    res = asyncio.run(p.sync_from_db(1))
    assert res["status"] == "ok"
    prvni = conn.sensor_absent_since
    assert prvni is not None and abs((prvni - now).total_seconds()) < 60
    assert _FakeGlucoseService.calls[-1] == [None, None, None]

    # Další tik o 5 min později: čas prvního „není" se ⛔ neposouvá.
    p2 = _poller(monkeypatch, conn, sensor=None,
                 items=stare + [R(7.3, prvni + timedelta(minutes=1), 131)])
    asyncio.run(p2.sync_from_db(1))
    assert conn.sensor_absent_since == prvni
    assert _FakeGlucoseService.calls[-1] == [None, None, None, guard.FLAG_SENSOR_INACTIVE]


def test_o112_poller_neni_a_graph_4xx_cas_se_presto_ulozi(monkeypatch):
    """Abbott bez senzoru často odmítne /graph 4xx (rollback). Čas prvního
    „není" se musí uložit i tak (commit před /graph)."""
    conn = _FakeConn()
    p = _poller(monkeypatch, conn, sensor=None, items=[],
                graph_exc=llu._LluError("graph_http_400", stage="graph", status=400))
    res = asyncio.run(p.sync_from_db(1))
    assert res["status"] == "no_sensor_no_graph"
    assert conn.sensor_absent_since is not None
    assert p.db.commits >= 1


def test_o112_poller_senzor_zpet_cas_se_smaze(monkeypatch):
    conn = _FakeConn()
    conn.sensor_absent_since = datetime.now(UTC) - timedelta(days=1)
    akt = int((datetime.now(UTC) - timedelta(days=1)).timestamp())
    _FakeGlucoseService.calls = []
    p = _poller(monkeypatch, conn, sensor={"sn": "SN-2", "a": akt},
                items=[R(7.2, datetime.now(UTC) - timedelta(minutes=5), 130)])
    asyncio.run(p.sync_from_db(1))
    assert conn.sensor_absent_since is None
    assert _FakeGlucoseService.calls[-1] == [None]
