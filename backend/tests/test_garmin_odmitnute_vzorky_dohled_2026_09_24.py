"""⌚ Co server ODMÍTL z hodinek, musí dohled vidět (2026-09-24, `GB-CIQ-REJECTED`).

PROČ
----
`POST /garmin-ciq/batch` neznámou metriku (a vadné vzorky) tiše zahodí —
správně, jeden vzorek ⛔ nesmí shodit dávku. Ale rozpad `rejected` šel jen
zpátky do hodinek (ignorují ho) a do logu jako SOUČET. Novější widget mohl
posílat něco, co server nezná, a ⛔ nikdo by se to nedozvěděl.

⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*

CO SE ZAMYKÁ (`services/garmin_ciq_reject_stats` + router + sonda):
1. ❔ před první dávkou je stav `unknown` — ⛔ ne `ok` (nic jsme neviděli);
2. ✅ dávka bez zahození ⇒ `ok`; 🔴 dávka se zahozením ⇒ `rejecting`
   + `by_reason` říká KOLIK a ČEHO, u `unknown_metric` i JMÉNA metrik;
3. 🪤 `activity_dup_in_batch` (dedup, ⛔ ne ztráta) je vidět, ale ⛔ nebarví;
4. strop na počet jmen neznámých metrik (paměť procesu ⛔ nesmí růst
   s náhodnými klíči) a ořez délky jména (jde na obrazovku);
5. router: dávka s neznámou metrikou počítadlo naplní i jménem, a selhání
   počítadla ⛔ neshodí dávku (hodinky by ji opakovaly donekonečna);
6. sonda `_ingest_freshness` posílá v řádku `garmin` aditivní `rejected`
   a ⛔ nemění tím stav řádku (alarmová cesta se ⛔ nedotýká).

⚠️ Bez PostgreSQL: endpoint `receive_batch` běží nad in-memory SQLite
(fixtury z `test_garmin_widget_v2_2026_08`, tj. skutečná cesta kódu, ⛔ ne
mock); sonda nad falešnou session (jako `test_garmin_cerstvost_per_metriku_
2026_09_23`).

    cd backend && pytest tests/test_garmin_odmitnute_vzorky_dohled_2026_09_24.py
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timedelta, timezone

import pytest

from services import garmin_ciq_reject_stats as rs
# 🪤 Fixtury pro skutečný endpoint nad SQLite (vč. override `setup_schema`,
# bez kterého by conftest sahal na PostgreSQL).
from tests.test_garmin_widget_v2_2026_08 import (  # noqa: F401
    NOW as W2_NOW,
    _post_batch,
    _sqlite_dialect,
    db,
    setup_schema,
)

NOW = datetime(2026, 9, 24, 8, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def _cisty_stav():
    rs.reset(NOW)
    yield
    rs.reset()


# ── 1) ❔ před první dávkou ────────────────────────────────────────────────

def test_pred_prvni_davkou_je_unknown_ne_ok():
    s = rs.snapshot(NOW)
    assert s["state"] == rs.STATE_UNKNOWN
    assert s["batches"] == 0 and s["total"] == 0
    assert s["since"] == NOW.isoformat()
    assert s["last_batch_at"] is None and s["last_rejected_at"] is None


def test_tri_stavy_maji_ruzne_hodnoty():
    assert len({rs.STATE_OK, rs.STATE_REJECTING, rs.STATE_UNKNOWN}) == 3


# ── 2) ✅ / 🔴 ──────────────────────────────────────────────────────────────

def test_davka_bez_zahozeni_je_ok():
    rs.record({}, now=NOW)
    s = rs.snapshot(NOW)
    assert s["state"] == rs.STATE_OK
    assert s["batches"] == 1 and s["total"] == 0
    assert s["last_batch_at"] == NOW.isoformat()
    assert s["last_rejected_at"] is None


def test_zahozeni_je_rejecting_a_rika_kolik_a_ceho():
    rs.record({}, now=NOW)
    t2 = NOW + timedelta(minutes=1)
    rs.record({"unknown_metric": 3, "out_of_range": 1},
              unknown_metrics={"hrv": 2, "vo2max": 1}, now=t2)
    rs.record({"unknown_metric": 2}, unknown_metrics={"hrv": 2},
              now=NOW + timedelta(minutes=2))
    s = rs.snapshot(NOW + timedelta(minutes=3))
    assert s["state"] == rs.STATE_REJECTING
    assert s["batches"] == 3
    assert s["total"] == 6
    assert s["by_reason"] == {"out_of_range": 1, "unknown_metric": 5}
    # ⭐ jména — bez nich by dohled řekl „něco se odmítá", ale ne co
    assert s["unknown_metrics"] == {"hrv": 4, "vo2max": 1}
    assert list(s["unknown_metrics"]) == ["hrv", "vo2max"]   # nejčastější první
    assert s["last_rejected_at"] == (NOW + timedelta(minutes=2)).isoformat()


def test_nesmyslne_pocty_se_ignoruji():
    rs.record({"malformed": 0, "stale_sample": -2, "future_sample": "x"}, now=NOW)
    s = rs.snapshot(NOW)
    assert s["state"] == rs.STATE_OK and s["by_reason"] == {}


# ── 3) 🪤 dedup není ztráta ────────────────────────────────────────────────

def test_dup_in_batch_je_videt_ale_nebarvi():
    rs.record({"activity_dup_in_batch": 2}, now=NOW)
    s = rs.snapshot(NOW)
    assert s["by_reason"] == {"activity_dup_in_batch": 2}
    assert s["total"] == 0
    assert s["state"] == rs.STATE_OK
    assert s["last_rejected_at"] is None


def test_informativni_duvody_jsou_jen_dedup():
    # Kdyby sem někdo přidal skutečnou ztrátu, dohled by ji přestal barvit.
    assert rs.INFORMATIONAL_REASONS == {"activity_dup_in_batch"}


# ── 4) strop a ořez ────────────────────────────────────────────────────────

def test_strop_na_jmena_neznamych_metrik():
    rs.record({"unknown_metric": rs.MAX_UNKNOWN_NAMES + 10},
              unknown_metrics={f"m{i}": 1 for i in range(rs.MAX_UNKNOWN_NAMES + 10)},
              now=NOW)
    s = rs.snapshot(NOW)
    assert len(s["unknown_metrics"]) == rs.MAX_UNKNOWN_NAMES + 1
    assert s["unknown_metrics"]["_other"] == 10
    # známé jméno se přičítá dál i po naplnění stropu
    rs.record({"unknown_metric": 1}, unknown_metrics={"m0": 1}, now=NOW)
    assert rs.snapshot(NOW)["unknown_metrics"]["m0"] == 2


def test_jmeno_se_orizne_a_nestringy_prezije():
    rs.record({"unknown_metric": 2}, unknown_metrics={"x" * 200: 1, 42: 1}, now=NOW)
    names = list(rs.snapshot(NOW)["unknown_metrics"])
    assert all(len(n) <= rs.MAX_NAME_LEN for n in names)
    assert "42" in names


# ── 5) router ──────────────────────────────────────────────────────────────

def test_parse_batch_metrics_a_record_daji_jmeno_nezname_metriky():
    """Stejný výpočet jmen jako v routeru (`m not in BATCH_METRICS`)."""
    from routers import garmin_ciq
    metrics = {
        "heart_rate": [[NOW.timestamp() - 60, 72]],
        "hrv": [[NOW.timestamp() - 60, 40], [NOW.timestamp() - 120, 41]],
        "steps": 12,   # vadný tvar — malformed, ⛔ ne unknown
    }
    parsed, _d, rejected = garmin_ciq.parse_batch_metrics(
        metrics, oldest_allowed=NOW - timedelta(hours=48),
        newest_allowed=NOW + timedelta(minutes=5),
    )
    assert parsed and rejected == {"unknown_metric": 2, "malformed": 1}
    unknown = {m: len(v) for m, v in metrics.items()
               if isinstance(v, (list, tuple)) and m not in garmin_ciq.BATCH_METRICS}
    assert unknown == {"hrv": 2}
    rs.record(rejected, unknown_metrics=unknown, now=NOW)
    s = rs.snapshot(NOW)
    assert s["state"] == rs.STATE_REJECTING
    assert s["unknown_metrics"] == {"hrv": 2}
    assert s["by_reason"] == {"malformed": 1, "unknown_metric": 2}


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_endpoint_naplni_pocitadlo_i_jmenem_nezname_metriky(db):  # noqa: F811
    """Skutečné `receive_batch` nad SQLite (fixtury vypůjčené z
    `test_garmin_widget_v2_2026_08`): hodinky pošlou tep + neznámé `hrv`."""
    base = int(W2_NOW.timestamp())
    result = await _post_batch(db, {
        "heart_rate": [[base, 72]],
        "hrv": [[base, 40], [base + 60, 41]],
    })
    assert result.accepted == 1 and result.rejected == {"unknown_metric": 2}
    s = rs.snapshot()
    assert s["state"] == rs.STATE_REJECTING
    assert s["batches"] == 1
    assert s["by_reason"] == {"unknown_metric": 2}
    assert s["unknown_metrics"] == {"hrv": 2}


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_endpoint_bez_zahozeni_je_ok(db):  # noqa: F811
    base = int(W2_NOW.timestamp())
    await _post_batch(db, {"heart_rate": [[base, 72]]})
    assert rs.snapshot()["state"] == rs.STATE_OK


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_pad_pocitadla_neshodi_davku(db, monkeypatch):  # noqa: F811
    """Hodinky by neúspěšnou dávku opakovaly donekonečna — počítadlo je
    dohled, ⛔ ne brána."""
    def boom(*a, **kw):
        raise RuntimeError("x")
    from routers import garmin_ciq
    monkeypatch.setattr(garmin_ciq._reject_stats, "record", boom)
    base = int(W2_NOW.timestamp())
    result = await _post_batch(db, {"heart_rate": [[base, 72]]})
    assert result.accepted == 1


# ── 6) sonda `_ingest_freshness` ──────────────────────────────────────────

class _Result:
    def __init__(self, scalar=None, rows=None):
        self._scalar, self._rows = scalar, rows or []

    def scalar(self):
        return self._scalar

    def all(self):
        return self._rows


class _ProbeDb:
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def execute(self, stmt):
        return _Result()


def _run_probe(monkeypatch, *, by_metric, configured=True):
    from services import admin_dashboard_service as ads
    from services import garmin_metric_freshness as gmf

    async def fake_last(_db, *, user_ids=None, now=None):
        return {m: by_metric.get(m) for m in gmf.METRIC_KIND}

    async def fake_configured(_db):
        return {"garmin": configured}

    monkeypatch.setattr(gmf, "last_by_metric", fake_last)
    monkeypatch.setattr(ads, "_wearable_configured", fake_configured)
    monkeypatch.setattr(ads, "_utcnow", lambda: NOW)
    rows = asyncio.run(ads._ingest_freshness(_ProbeDb()))
    return {r["key"]: r for r in rows}


def test_sonda_posila_rejected_a_nemeni_stav_radku(monkeypatch):
    rs.record({"unknown_metric": 4}, unknown_metrics={"hrv": 4}, now=NOW)
    rows = _run_probe(monkeypatch, by_metric={m: NOW - timedelta(minutes=2)
                                              for m in ("steps", "heart_rate")})
    g = rows["garmin"]
    assert g["state"] == "ok", "🔴 odmítání ⛔ nesmí barvit řádek (alarmová cesta)"
    assert g["rejected"]["state"] == rs.STATE_REJECTING
    assert g["rejected"]["unknown_metrics"] == {"hrv": 4}
    assert g["rejected"]["total"] == 4
    assert "rejected" not in rows["oura"]


def test_sonda_pred_prvni_davkou_rika_nevime(monkeypatch):
    rows = _run_probe(monkeypatch, by_metric={"steps": NOW - timedelta(minutes=2)})
    assert rows["garmin"]["rejected"]["state"] == rs.STATE_UNKNOWN


def test_sonda_prezije_pad_pocitadla(monkeypatch):
    def boom(now=None):
        raise RuntimeError("x")
    monkeypatch.setattr(rs, "snapshot", boom)
    rows = _run_probe(monkeypatch, by_metric={"steps": NOW - timedelta(minutes=2)})
    assert rows["garmin"]["state"] == "ok"
    assert rows["garmin"]["rejected"] is None


def test_snapshot_je_json_serializovatelny():
    import json
    rs.record({"unknown_metric": 1}, unknown_metrics={"hrv": 1}, now=NOW)
    json.dumps(rs.snapshot(NOW))
