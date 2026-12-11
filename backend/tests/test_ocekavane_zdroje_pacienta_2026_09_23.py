"""👁️ Per-pacientské „očekávané zdroje" — tři stavy, kotva na DATUM DAT, souhlas (2026-09-23).

PROČ (backlog 🟡 Dohled)
------------------------
`/patients` neuměl říct, které zdroje se u konkrétního pacienta MAJÍ hlásit.
Nový blok `sources` (`services/patient_sources_service`) to říká per zdroj
(Oura / Garmin / Dexcom / Libre / Health Connect) — ✅ / 🔴 / ❔ (+ ⚪).

CO SE ZAMYKÁ
------------
1. čistá `classify_source`: čeká se + čerstvé ⇒ `ok`; čeká se + staré ⇒
   `stale`; čeká se + nikdy nic ⇒ `no_data`; nevíme + nic ⇒ ❔ `unknown`
   (⛔ ne `ok`); nevíme + nedávná data ⇒ rozhodnou data; nevíme + data
   starší 30 dní ⇒ ⚪ `not_expected`; nečeká se ⇒ ⚪;
2. ⛔ žádný float v bloku (síto dohledu by řez zahodil);
3. ⚖️ bez souhlasu `third_party_integrations` ⇒ `items=None`, ⛔ žádná sonda
   dat se ani nespustí; ❔ souhlas nezjištěn ⇒ totéž (fail-closed);
4. Garmin: kotva = NEJSTARŠÍ známá metrika (kroky ⛔ neschovají mrtvý tep)
   a `stale_metrics` jmenuje, co nechodí;
5. Health Connect bez hlášení telefonu a bez dat = ❔; kotva denního řádku
   je `date` (⛔ ne `created_at`);
6. záměr uživatele (`dont_use` / `pause`) přebije token ⇒ ⚪;
7. `collect_patient_ops` blok připojí ke KAŽDÉMU pacientovi a selhání bloku
   je ❔ `unknown`, ⛔ ne pád stránky; `state`/`reasons` pacienta se ⛔ nemění.

⚠️ Bez PostgreSQL: body 3–7 běží nad monkeypatchovanými sondami.
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from services import patient_sources_service as pss

NOW = datetime(2026, 9, 23, 12, 0, tzinfo=timezone.utc)


def _ago(**kw):
    return NOW - timedelta(**kw)


def _walk(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from _walk(v)
    elif isinstance(value, list):
        for v in value:
            yield from _walk(v)
    else:
        yield value


# ── 1) čistá klasifikace ───────────────────────────────────────────────────

def _c(key="oura", **kw):
    base = dict(key=key, now=NOW, expected=True, last_data_at=None, anchor="data", detection="token")
    base.update(kw)
    return pss.classify_source(**base)


def test_ceka_se_a_cerstve_je_ok():
    assert _c(last_data_at=_ago(hours=5))["state"] == "ok"
    assert _c(key="dexcom", last_data_at=_ago(minutes=4))["state"] == "ok"


def test_ceka_se_a_stare_je_stale():
    r = _c(last_data_at=_ago(hours=80))
    assert r["state"] == "stale" and r["age_seconds"] == 80 * 3600 and r["anchor"] == "data"
    assert _c(key="dexcom", last_data_at=_ago(minutes=45))["state"] == "stale"
    assert _c(key="garmin", last_data_at=_ago(hours=4))["state"] == "stale"


def test_ceka_se_a_nikdy_nic_je_no_data():
    r = _c(last_data_at=None)
    assert r["state"] == "no_data" and r["anchor"] is None and r["age_seconds"] is None


def test_nevime_a_nic_je_unknown_ne_ok():
    r = _c(expected=None, detection="none")
    assert r["state"] == "unknown"


def test_nevime_a_nedavna_data_rozhodnou_data():
    assert _c(expected=None, last_data_at=_ago(hours=5))["state"] == "ok"
    r = _c(expected=None, last_data_at=_ago(days=5))
    assert r["state"] == "stale" and r["detection"] == "data"


def test_nevime_a_stara_data_je_not_expected():
    r = _c(expected=None, last_data_at=_ago(days=40))
    assert r["state"] == "not_expected" and r["detection"] == "data_old"


def test_neceka_se_je_not_expected_i_s_cerstvymi_daty():
    assert _c(expected=False, last_data_at=_ago(minutes=1))["state"] == "not_expected"


def test_kotva_inserted_se_prenese():
    assert _c(last_data_at=_ago(hours=1), anchor="inserted")["anchor"] == "inserted"


# ── 2) žádný float ─────────────────────────────────────────────────────────

def test_v_bloku_neni_float():
    r = _c(last_data_at=NOW - timedelta(seconds=90.7))
    floats = [v for v in _walk(r) if isinstance(v, float)]
    assert floats == [], floats
    assert isinstance(r["age_seconds"], int)


# ── pomocná falešná DB ─────────────────────────────────────────────────────

class _Db:
    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def execute(self, stmt):  # pragma: no cover — sondy se patchují
        raise AssertionError("neočekávaný dotaz do DB: " + str(stmt))


def _patch_consent(monkeypatch, state):
    async def fake(db, user_id):
        return state
    monkeypatch.setattr(pss, "_consent_state", fake)


def _patch_intents(monkeypatch, intents):
    from services import wearable_source_registry as wsr

    async def fake(db, user_id):
        return dict(intents)
    monkeypatch.setattr(wsr, "user_source_intents", fake)


# ── 3) souhlas ─────────────────────────────────────────────────────────────

def test_bez_souhlasu_se_neposle_nic_a_sondy_se_nespusti(monkeypatch):
    _patch_consent(monkeypatch, "missing")
    called = []

    async def probe(*a, **k):
        called.append(1)
    monkeypatch.setattr(pss, "_probe_source", probe)

    block = asyncio.run(pss.collect_for_user(_Db(), 1, now=NOW))
    assert block == {"consent": "missing", "items": None, "not_expected": []}
    assert called == []


def test_neznamy_souhlas_je_fail_closed(monkeypatch):
    _patch_consent(monkeypatch, "unknown")
    block = asyncio.run(pss.collect_for_user(_Db(), 1, now=NOW))
    assert block["items"] is None and block["consent"] == "unknown"


def test_ucel_souhlasu_kryje_zdroje_tretich_stran():
    from models.consent_purpose import ConsentPurpose
    assert pss.CONSENT_PURPOSE == ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value


# ── 4–6) sondy per zdroj ───────────────────────────────────────────────────

def _run_probe(monkeypatch, key, *, hb=None, intent=None, **fakes):
    from services import garmin_metric_freshness as gmf
    from services import wearable_source_registry as wsr

    async def detect_oura(db, uid):
        return fakes.get("oura_connected")

    async def anchor_oura(db, uid):
        return fakes.get("oura_anchor", (None, None))

    async def detect_garmin(db, uid):
        return fakes.get("garmin_connected")

    async def last_by_metric(db, *, user_ids=None, now=None):
        return {m: fakes.get("garmin_metrics", {}).get(m) for m in gmf.METRIC_KIND}

    async def cgm_active(db, model, uid):
        return fakes.get("cgm_connection", False)

    async def cgm_last(db, uid, sources):
        return fakes.get("cgm_last")

    async def hc_anchor(db, uid):
        return fakes.get("hc_anchor", (None, None))

    class _Spec:
        def __init__(self, detect, anchor):
            self.detect_connected = detect
            self.freshness = type("F", (), {"anchor": staticmethod(anchor)})()

    specs = {"oura": _Spec(detect_oura, anchor_oura), "garmin": _Spec(detect_garmin, anchor_oura)}
    monkeypatch.setattr(wsr, "spec_for", lambda k: specs.get(k))
    monkeypatch.setattr(gmf, "last_by_metric", last_by_metric)
    monkeypatch.setattr(pss, "_cgm_connection_active", cgm_active)
    monkeypatch.setattr(pss, "_cgm_last", cgm_last)
    monkeypatch.setattr(pss, "_hc_anchor", hc_anchor)
    return asyncio.run(pss._probe_source(_Db(), key, 1, NOW, hb or {}, intent, wsr))


def test_garmin_kotva_je_nejstarsi_znama_metrika_a_jmenuje_co_nechodi(monkeypatch):
    r = _run_probe(monkeypatch, "garmin", garmin_connected=True,
                   garmin_metrics={"steps": _ago(minutes=2), "heart_rate": _ago(days=3)})
    assert r["state"] == "stale"
    assert r["age_seconds"] == 3 * 86400
    assert r["stale_metrics"] == ["heart_rate"]
    assert r["detection"] == "device_token"


def test_garmin_sparovano_bez_dat_je_no_data(monkeypatch):
    r = _run_probe(monkeypatch, "garmin", garmin_connected=True, garmin_metrics={})
    assert r["state"] == "no_data"


def test_oura_kotva_inserted_se_prizna(monkeypatch):
    r = _run_probe(monkeypatch, "oura", oura_connected=True,
                   oura_anchor=(_ago(hours=2), "inserted"))
    assert r["state"] == "ok" and r["anchor"] == "inserted"


def test_dexcom_z_hlaseni_telefonu(monkeypatch):
    r = _run_probe(monkeypatch, "dexcom", hb={"cgm_source": "dexcom_g7"},
                   cgm_last=_ago(minutes=3))
    assert r["state"] == "ok" and r["detection"] == "heartbeat"


def test_libre_bez_pripojeni_a_se_starymi_daty_je_not_expected(monkeypatch):
    r = _run_probe(monkeypatch, "libre", hb={"cgm_source": "dexcom_g7"},
                   cgm_last=_ago(days=60))
    assert r["state"] == "not_expected" and r["expected"] is None


def test_health_connect_bez_hlaseni_a_bez_dat_je_unknown(monkeypatch):
    r = _run_probe(monkeypatch, "health_connect")
    assert r["state"] == "unknown" and r["expected"] is None
    assert r["note"]


def test_health_connect_kotva_date(monkeypatch):
    r = _run_probe(monkeypatch, "health_connect", hb={"hc_permissions_granted": True},
                   hc_anchor=(_ago(hours=10), "date"))
    assert r["state"] == "ok" and r["anchor"] == "date" and r["detection"] == "heartbeat"


def test_hc_anchor_bere_den_dat_ne_created_at():
    """Denní řádek ⇒ kotva = konec toho dne (`date`), ⛔ ne `created_at`."""
    from datetime import date

    class _R:
        def __init__(self, v):
            self.v = v

        def scalar(self):
            return self.v

    class _HcDb:
        async def execute(self, stmt):
            sql = str(stmt)
            if "health_connect_hr_readings" in sql:
                return _R(None)
            return _R(date(2026, 9, 22))

    last, anchor = asyncio.run(pss._hc_anchor(_HcDb(), 1))
    assert anchor == "date"
    assert last == datetime(2026, 9, 23, tzinfo=timezone.utc)


def test_zamer_dont_use_prebije_token(monkeypatch):
    r = _run_probe(monkeypatch, "garmin", garmin_connected=True,
                   garmin_metrics={"steps": _ago(minutes=1)}, intent=False)
    assert r["state"] == "not_expected" and r["detection"] == "intent"


# ── 7) napojení na collect_patient_ops ─────────────────────────────────────

def test_selhani_sondy_jednoho_zdroje_je_unknown_jen_pro_nej(monkeypatch):
    _patch_consent(monkeypatch, "granted")
    _patch_intents(monkeypatch, {})

    async def probe(db, key, *a, **k):
        if key == "oura":
            raise RuntimeError("boom")
        return pss.classify_source(key=key, now=NOW, expected=False, last_data_at=None,
                                   anchor=None, detection="token")
    monkeypatch.setattr(pss, "_probe_source", probe)

    block = asyncio.run(pss.collect_for_user(_Db(), 1, now=NOW))
    by = {i["key"]: i for i in block["items"]}
    assert by["oura"]["state"] == "unknown" and by["oura"]["detection"] == "probe_failed"
    assert by["garmin"]["state"] == "not_expected"
    # ⭐ 27. 10. 2026 (SYAI-1): + `syai` na konci `SOURCE_KEYS`.
    assert block["not_expected"] == ["garmin", "dexcom", "libre", "health_connect", "syai"]
    assert [v for v in _walk(block) if isinstance(v, float)] == []


def test_evaluate_patient_stav_bloku_nemeni(monkeypatch):
    """Blok je inventář: `state` i `reasons` pacienta zůstávají beze změny."""
    from services.patient_ops_service import evaluate_patient

    before = evaluate_patient(now=NOW, label="P-000001", cgm_last_at=_ago(minutes=3),
                              night_timestamps=[], heartbeat=None)
    assert "sources" not in before  # čistá funkce blok nepřidává — přidává ho DB vrstva
    assert "heartbeat_never" in before["reasons"]
    # ⛔ Žádný důvod z bloku zdrojů (Oura/Garmin/HC) v nálezech pacienta.
    assert not any(k in r for r in before["reasons"] for k in ("oura", "garmin", "source"))


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
