"""⌚ Čerstvost Garminu PER METRIKA — kroky ⛔ nesmí schovat mrtvý tep (2026-09-23).

PROČ (backlog `GB-CIQ-FRESH`)
-----------------------------
`admin_dashboard_service._ingest_freshness` měřil Garmin jako
`MAX(garmin_realtime_readings.timestamp)`. Widget v2 razítkuje kroky časem
`now`, tep / stres / Body Battery časem měření ⇒ nejnovější řádek byl VŽDY
z kroků ⇒ ✅ i s tepem mrtvým tři dny (27. 8. 2026).

⭐⭐ *Zelená, která měří něco jiného, než co tvrdí, je horší než červená.*

CO SE ZAMYKÁ (čisté funkce `services/garmin_metric_freshness` + sonda):
1. seznam metrik = `routers.garmin_ciq.BATCH_METRICS` (⛔ dva seznamy by se
   rozešly — „metrika, která se zapisuje, ale nikde není vidět");
2. kroky před 2 min + tep 3 dny ⇒ řádek ⏳ `stale` (regrese 27. 8.);
3. ❔ `unknown_metric` = nikdo neposlal: ⛔ není `ok`, ⛔ není `stale`,
   do stavu řádku ⛔ nevstupuje; když nikdo neposlal NIC ⇒ `not_instrumented`;
4. SpO₂ má denní prahy (noční měření), ⛔ ne 90/180 min;
5. `age_seconds` řádku = nejnovější známá metrika (kontext „kdy naposledy
   cokoli přiteklo"), stav ale z nejhorší;
6. sonda `_ingest_freshness` posílá v řádku `garmin` aditivní `metrics[]`
   a při `configured=False` je řádek ⚪ `not_configured` (jako dřív);
7. DB vrstva `last_by_metric` slévá `garmin_ciq_samples` (per metrika)
   i legacy sloupce `garmin_realtime_readings` (widget v1) — bere maximum.

⚠️ Bez PostgreSQL: DB vrstva se ověřuje nad falešnou session, která vrací
odpovědi podle textu dotazu. Skutečný plán dotazů (zpětný sken indexu) tím
⛔ ověřený není — to je věc měření na serveru.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest

from services import garmin_metric_freshness as gmf

NOW = datetime(2026, 8, 27, 12, 0, tzinfo=timezone.utc)


def _ago(**kw):
    return NOW - timedelta(**kw)


# ── 1) jediný seznam metrik ────────────────────────────────────────────────

def test_seznam_metrik_je_totozny_s_batch_metrics():
    from routers.garmin_ciq import BATCH_METRICS
    assert set(gmf.METRIC_KIND) == set(BATCH_METRICS), (
        "metrika přibyla v routeru, ale dohled o ní neví (nebo naopak)"
    )
    assert set(gmf.LEGACY_COLUMNS) <= set(gmf.METRIC_KIND)
    from routers.garmin_ciq import REALTIME_COLUMNS
    assert set(gmf.LEGACY_COLUMNS.values()) == set(REALTIME_COLUMNS)


# ── 2) regrese 27. 8. ──────────────────────────────────────────────────────

def test_kroky_pred_2_min_a_tep_3_dny_je_stale():
    rows = gmf.metric_rows({"steps": _ago(minutes=2), "heart_rate": _ago(days=3),
                            "stress": _ago(days=3), "body_battery": _ago(minutes=5)}, NOW)
    by = {r["key"]: r for r in rows}
    assert by["steps"]["state"] == "ok"
    assert by["heart_rate"]["state"] == "stale"
    state, fresh, age, last = gmf.row_state(rows)
    assert state == "stale" and fresh == "stale"
    assert gmf.stale_metric_keys(rows) == ("heart_rate", "stress")
    # 5) věk řádku = nejnovější známá (kroky), ⛔ stav z ní ale není
    assert age == 120.0
    assert last == _ago(minutes=2).isoformat()


def test_vsechno_tece_je_ok():
    rows = gmf.metric_rows({m: _ago(minutes=3) for m in gmf.METRIC_KIND}, NOW)
    assert gmf.row_state(rows)[0] == "ok"
    assert gmf.stale_metric_keys(rows) == ()


def test_stari_mezi_prahy_je_degraded():
    rows = gmf.metric_rows({"heart_rate": _ago(minutes=120), "steps": _ago(minutes=1)}, NOW)
    assert {r["key"]: r["state"] for r in rows}["heart_rate"] == "degraded"
    assert gmf.row_state(rows)[0] == "degraded"


# ── 3) ❔ unknown_metric ───────────────────────────────────────────────────

def test_unknown_metric_neni_ok_ani_stale_a_nebarvi_radek():
    rows = gmf.metric_rows({"steps": _ago(minutes=1), "heart_rate": _ago(minutes=1)}, NOW)
    by = {r["key"]: r for r in rows}
    assert by["spo2"]["state"] == gmf.STATE_UNKNOWN_METRIC
    assert by["spo2"]["age_seconds"] is None and by["spo2"]["last_ingest_at"] is None
    assert by["spo2"]["freshness"] == "unknown"
    # ⛔ Neznalost ⛔ nebarví: řádek je ok, i když 9 metrik nikdo neposlal.
    assert gmf.row_state(rows)[0] == "ok"
    # ⭐ Ale řádek za ni EXISTUJE (naměřená nepřítomnost, ⛔ ne vynechání).
    assert len(rows) == len(gmf.METRIC_KIND)


def test_nikdo_neposlal_nic_je_not_instrumented():
    rows = gmf.metric_rows({}, NOW)
    assert all(r["state"] == gmf.STATE_UNKNOWN_METRIC for r in rows)
    assert gmf.row_state(rows) == ("not_instrumented", "unknown", None, None)


def test_unknown_metric_ma_jinou_hodnotu_nez_ostatni_stavy():
    assert gmf.STATE_UNKNOWN_METRIC not in {"ok", "degraded", "stale", "unknown",
                                            "not_instrumented", "not_configured"}


# ── 4) SpO₂ = denní kadence ────────────────────────────────────────────────

def test_spo2_ma_denni_prahy():
    assert gmf.METRIC_KIND["spo2"] == "daily"
    assert gmf.classify_metric(20 * 3600, "daily") == ("fresh", "ok")
    assert gmf.classify_metric(20 * 3600, "realtime") == ("stale", "stale")
    assert gmf.classify_metric(80 * 3600, "daily") == ("stale", "stale")


def test_denni_pocitadla_widgetu_maji_realtime_kadenci():
    """Kroky/kalorie/patra… posílá widget každý cyklus s razítkem `now`."""
    for m in ("steps", "calories", "floors", "distance", "active_minutes",
              "respiration", "resting_heart_rate"):
        assert gmf.METRIC_KIND[m] == "realtime"


# ── 7) DB vrstva nad falešnou session ──────────────────────────────────────

class _Result:
    def __init__(self, scalar=None, rows=()):
        self._scalar, self._rows = scalar, list(rows)

    def scalar(self):
        return self._scalar

    def all(self):
        return self._rows


class _FakeDb:
    """Odpovídá podle textu SQL: tokeny → dvojice, vzorky per metrika, legacy sloupce."""

    def __init__(self, *, tokens, samples, legacy):
        self.tokens, self.samples, self.legacy = tokens, samples, legacy
        self.sql: list[str] = []

    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def execute(self, stmt):
        sql = str(stmt.compile(compile_kwargs={"literal_binds": True}))
        self.sql.append(sql)
        if "device_tokens" in sql:
            return _Result(rows=self.tokens)
        if "garmin_ciq_samples" in sql and "DISTINCT" in sql.upper():
            return _Result(rows=[])
        if "garmin_ciq_samples" in sql:
            for (uid, dev, metric), ts in self.samples.items():
                if f"metric = '{metric}'" in sql and f"device_id = '{dev}'" in sql \
                        and f"user_id = {uid}" in sql:
                    return _Result(scalar=ts)
            return _Result(scalar=None)
        if "garmin_realtime_readings" in sql:
            for column, ts in self.legacy.items():
                if f"{column} IS NOT NULL" in sql:
                    return _Result(scalar=ts)
            return _Result(scalar=None)
        raise AssertionError(sql)


def test_last_by_metric_sleva_ciq_samples_i_legacy_sloupce():
    db = _FakeDb(
        tokens=[(1, "dev-A")],
        samples={(1, "dev-A", "steps"): _ago(minutes=2),
                 (1, "dev-A", "heart_rate"): _ago(days=3),
                 (1, "dev-A", "spo2"): _ago(hours=10)},
        legacy={"heart_rate": _ago(days=1), "stress": _ago(days=2)},
    )
    out = asyncio.run(gmf.last_by_metric(db, now=NOW))
    assert out["steps"] == _ago(minutes=2)
    # legacy sloupec je novější než vzorek ⇒ bere se maximum
    assert out["heart_rate"] == _ago(days=1)
    assert out["stress"] == _ago(days=2)          # jen legacy (widget v1)
    assert out["spo2"] == _ago(hours=10)           # jen ciq_samples
    assert out["calories"] is None                 # nikdo neposlal
    # ⭐ Dotaz per metrika má rovnost na všech třech prefixových sloupcích
    # (zpětný sken indexu), ⛔ žádný GROUP BY přes celou tabulku.
    assert not any("GROUP BY" in q for q in db.sql if "garmin_ciq_samples" in q)
    assert any("device_id = 'legacy'" in s for s in db.sql)


def test_last_by_metric_bez_uzivatelu_vrati_same_none():
    db = _FakeDb(tokens=[], samples={}, legacy={})
    out = asyncio.run(gmf.last_by_metric(db, user_ids=[], now=NOW))
    assert out == {m: None for m in gmf.METRIC_KIND}
    assert db.sql == []


# ── 6) sonda `_ingest_freshness` ──────────────────────────────────────────

class _ProbeDb:
    """Falešná session pro `_ingest_freshness`: cokoli jiného než Garmin ⇒ None."""

    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def execute(self, stmt):
        return _Result(scalar=None, rows=[])


def _run_probe(monkeypatch, *, by_metric, configured):
    from services import admin_dashboard_service as ads

    async def fake_last(db, *, user_ids=None, now=None):
        return {m: by_metric.get(m) for m in gmf.METRIC_KIND}

    async def fake_configured(db):
        return {"garmin": configured}

    monkeypatch.setattr(gmf, "last_by_metric", fake_last)
    monkeypatch.setattr(ads, "_wearable_configured", fake_configured)
    monkeypatch.setattr(ads, "_utcnow", lambda: NOW)
    rows = asyncio.run(ads._ingest_freshness(_ProbeDb()))
    return {r["key"]: r for r in rows}


def test_sonda_garmin_je_stale_kdyz_tep_umrel_a_kroky_tecou(monkeypatch):
    rows = _run_probe(monkeypatch, configured=True,
                      by_metric={"steps": _ago(minutes=2), "heart_rate": _ago(days=3)})
    g = rows["garmin"]
    assert g["state"] == "stale" and g["freshness"] == "stale"
    assert g["age_seconds"] == 120.0                      # kdy naposledy cokoli
    assert isinstance(g["metrics"], list) and len(g["metrics"]) == len(gmf.METRIC_KIND)
    assert {m["key"]: m["state"] for m in g["metrics"]}["heart_rate"] == "stale"
    assert {m["key"]: m["state"] for m in g["metrics"]}["spo2"] == gmf.STATE_UNKNOWN_METRIC
    # ostatní zdroje se sondou nezměnily
    # ⭐ 27. 10. 2026 (SYAI-1): + řádek `syai` (třetí CGM zdroj).
    assert set(rows) == {"dexcom", "libre", "garmin", "oura", "health_connect", "syai"}
    assert "metrics" not in rows["oura"]


def test_sonda_garmin_nikdo_nema_je_not_configured(monkeypatch):
    rows = _run_probe(monkeypatch, configured=False,
                      by_metric={"steps": _ago(days=40)})
    assert rows["garmin"]["state"] == "not_configured"
    assert rows["garmin"]["freshness"] == "unknown"
    assert rows["garmin"]["configured"] is False


def test_sonda_garmin_nic_nedodal_je_not_instrumented(monkeypatch):
    rows = _run_probe(monkeypatch, configured=True, by_metric={})
    assert rows["garmin"]["state"] == "not_instrumented"
    assert rows["garmin"]["age_seconds"] is None


def test_sonda_garmin_selhani_je_unknown(monkeypatch):
    from services import admin_dashboard_service as ads

    async def boom(db, *, user_ids=None, now=None):
        raise RuntimeError("db down")

    async def fake_configured(db):
        return {"garmin": True}

    monkeypatch.setattr(gmf, "last_by_metric", boom)
    monkeypatch.setattr(ads, "_wearable_configured", fake_configured)
    rows = {r["key"]: r for r in asyncio.run(ads._ingest_freshness(_ProbeDb()))}
    assert rows["garmin"]["state"] == "unknown"


@pytest.mark.parametrize("age", [0, 1, 89 * 60])
def test_cerstve_je_ok(age):
    assert gmf.classify_metric(age, "realtime") == ("fresh", "ok")


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
