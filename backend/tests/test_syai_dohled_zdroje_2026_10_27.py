"""SYAI-1 (27. 10. 2026) — Syai v dohledu: per-pacientské „očekávané zdroje"
(``services/patient_sources_service``) a platformní sondy toku dat
(``services/admin_dashboard_service``).

CO SE ZAMYKÁ
------------
1. ``syai`` je v inventáři zdrojů pacienta (řádek na `/patients`).
2. ⭐ ``_OTHER_CGM`` byla DVOJICE natvrdo (Dexcom ↔ Libre) ⇒ zobecněno na
   „kterékoli jiné CGM": pacient jen se Syai ⇒ Dexcom i Libre ⚪ „nečeká se"
   (⛔ ❔ „nevíme"); pacient s Dexcomem ⇒ Syai ⚪.
3. ⛔ Nepřebíjí se nic, co něco VÍ (selhaná sonda, záměr, data) — beze změny.
4. Sonda Syai se ⛔ neptá na tabulku připojení (Syai zapisuje jen telefon),
   „čeká se" pozná z tepu telefonu (``cgm_source == 'syai_app'``) nebo z dat.
5. 🔴 Falešný poplach dohledu: Syai, který zatím NIKDO nemá, ⛔ nesmí být ❔
   ``unknown`` na kartě ``/system/ingest-health`` (barvil by platformu) — je
   ⚪ ``not_configured``. Platformní sonda bez dat ⇒ ``not_instrumented``.
6. Alarmová cesta se tím ⛔ nemění (inventář / dohled, ⛔ provoz).
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest

from services import admin_dashboard_service as ads
from services import patient_sources_service as pss

NOW = datetime(2026, 10, 27, 3, 0, tzinfo=timezone.utc)


def _ago(**kw):
    return NOW - timedelta(**kw)


class _Db:
    @asynccontextmanager
    async def begin_nested(self):
        yield

    async def execute(self, stmt):  # pragma: no cover — sondy se patchují
        raise AssertionError("neočekávaný dotaz do DB: " + str(stmt))


def _item(key, *, expected, last=None, detection):
    return pss.classify_source(
        key=key, now=NOW, expected=expected, last_data_at=last,
        anchor="data" if last else None, detection=detection,
    )


def _collect(monkeypatch, items_by_key):
    from services import wearable_source_registry as wsr

    async def consent(db, uid):
        return "granted"

    async def intents(db, uid):
        return {}

    async def probe(db, key, *a, **k):
        item = items_by_key.get(key)
        if isinstance(item, Exception):
            raise item
        if item is None:
            return _item(key, expected=False, detection="token")
        return dict(item)

    monkeypatch.setattr(pss, "_consent_state", consent)
    monkeypatch.setattr(wsr, "user_source_intents", intents)
    monkeypatch.setattr(pss, "_probe_source", probe)
    block = asyncio.run(pss.collect_for_user(_Db(), 1, now=NOW))
    return block, {i["key"]: i for i in block["items"]}


# ── 1) inventář ─────────────────────────────────────────────────────────────

def test_syai_je_v_inventari_zdroju_pacienta_2026_10_27():
    assert "syai" in pss.SOURCE_KEYS
    assert pss.STALE_AFTER["syai"] == pss.THRESH_CGM[1]
    # Dosavadní pořadí beze změny (Syai až na konci).
    assert pss.SOURCE_KEYS[:5] == ("oura", "garmin", "dexcom", "libre", "health_connect")


# ── 2) jiné CGM — zobecnění dvojice ─────────────────────────────────────────

def test_pacient_jen_se_syai_dexcom_a_libre_necekaji_2026_10_27(monkeypatch):
    """🔴 Dnes: Dexcom i Libre ❔ (dvojice natvrdo Syai nezná). 🟢 Po opravě ⚪."""
    block, by = _collect(monkeypatch, {
        "syai": _item("syai", expected=True, last=_ago(minutes=4), detection="heartbeat"),
        "dexcom": _item("dexcom", expected=None, detection="none"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["syai"]["state"] == "ok"
    for key in ("dexcom", "libre"):
        assert by[key]["state"] == "not_expected", key
        assert by[key]["detection"] == "other_cgm"
        assert "Syai" in by[key]["note"]
        assert key in block["not_expected"]


def test_pacient_s_dexcomem_syai_se_neceka_2026_10_27(monkeypatch):
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=True, last=_ago(minutes=3), detection="connection"),
        "libre": _item("libre", expected=None, detection="none"),
        "syai": _item("syai", expected=None, detection="none"),
    })
    assert by["syai"]["state"] == "not_expected"
    assert by["syai"]["note"] == "CGM = Dexcom (Syai se nečeká)"
    # regrese T1-28: věta u Libre beze změny
    assert by["libre"]["note"] == "CGM = Dexcom (Libre se nečeká)"


def test_dve_pouzivana_cgm_poznamka_vyjmenuje_obe_2026_10_27(monkeypatch):
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=True, last=_ago(minutes=3), detection="connection"),
        "syai": _item("syai", expected=True, last=_ago(minutes=2), detection="heartbeat"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["libre"]["note"] == "CGM = Dexcom + Syai (Libre se nečeká)"
    assert by["dexcom"]["state"] == "ok" and by["syai"]["state"] == "ok"


def test_bez_jakehokoli_cgm_vsechna_nevime_2026_10_27(monkeypatch):
    """Regrese: bez pozitivního faktu o jakémkoli CGM ⇒ ❔ zůstává (⛔ dohad)."""
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=None, detection="none"),
        "libre": _item("libre", expected=None, detection="none"),
        "syai": _item("syai", expected=None, detection="none"),
    })
    for key in ("dexcom", "libre", "syai"):
        assert by[key]["state"] == "unknown", key


def test_selhana_sonda_syai_nevysvetluje_nic_2026_10_27(monkeypatch):
    _block, by = _collect(monkeypatch, {
        "syai": RuntimeError("boom"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["syai"]["detection"] == "probe_failed"
    assert by["libre"]["state"] == "unknown"


# ── 4) sonda Syai — bez tabulky připojení ───────────────────────────────────

class _Result:
    def __init__(self, scalar):
        self._scalar = scalar

    def scalar(self):
        return self._scalar


class _JedenDotazDb:
    """Sonda Syai smí udělat JEN jeden dotaz (max timestamp `syai_app`)."""

    def __init__(self, last):
        self.last = last
        self.dotazy = []

    async def execute(self, stmt):
        self.dotazy.append(str(stmt))
        return _Result(self.last)


async def _probe_syai(db, hb):
    from services import wearable_source_registry as wsr
    return await pss._probe_source(db, "syai", 1, NOW, hb, None, wsr)


def test_sonda_syai_bez_tabulky_pripojeni_ceka_se_podle_tepu_2026_10_27():
    db = _JedenDotazDb(_ago(minutes=4))
    item = asyncio.run(_probe_syai(db, {"cgm_source": "syai_app"}))
    assert len(db.dotazy) == 1
    assert "glucose_readings" in db.dotazy[0]
    assert "connection" not in db.dotazy[0].lower()
    assert item["expected"] is True and item["detection"] == "heartbeat"
    assert item["state"] == "ok"


def test_sonda_syai_tep_jineho_zdroje_nerika_nic_2026_10_27():
    db = _JedenDotazDb(None)
    item = asyncio.run(_probe_syai(db, {"cgm_source": "dexcom_share"}))
    assert item["expected"] is None and item["state"] == "unknown"


def test_sonda_syai_tep_hlasi_ale_data_nechodi_je_stale_2026_10_27():
    db = _JedenDotazDb(_ago(hours=2))
    item = asyncio.run(_probe_syai(db, {"cgm_source": "syai_app"}))
    assert item["state"] == "stale"


# ── 5) platformní sondy dohledu ─────────────────────────────────────────────

class _Rows:
    def __init__(self, rows=None, scalar=None):
        self._rows = rows if rows is not None else []
        self._scalar = scalar

    def scalars(self):
        return self

    def all(self):
        return self._rows

    def scalar(self):
        return self._scalar


class _PodleZdrojeDb:
    """Odpověď podle toho, na co se dotaz ptá (⛔ podle pořadí)."""

    def __init__(self, *, active_ids, syai_rows, syai_last=None):
        self.active_ids = active_ids
        self.syai_rows = syai_rows
        self.syai_last = syai_last

    async def execute(self, stmt, *_a, **_k):
        sql = str(stmt)
        if "glucose_readings" in sql:
            params = stmt.compile().params
            hodnoty = [v for v in params.values()]
            plosne = []
            for v in hodnoty:
                plosne.extend(v if isinstance(v, (list, tuple)) else [v])
            if "syai_app" in plosne:
                if "GROUP BY" in sql.upper():
                    return _Rows(rows=self.syai_rows)
                return _Rows(scalar=self.syai_last)
            return _Rows(rows=[], scalar=None)
        if "users" in sql and "is_active" in sql:
            return _Rows(rows=list(self.active_ids))
        return _Rows(rows=[], scalar=None)

    def begin_nested(self):
        @asynccontextmanager
        async def _cm():
            yield

        return _cm()


@pytest.fixture
def _registr_wearables_odpovi(monkeypatch):
    from services import wearable_source_registry as wsr

    async def _owners(db, ids, isolate=None):
        return {"oura": set(), "garmin": set()}

    monkeypatch.setattr(wsr, "platform_connected_users", _owners)


def _sources(envelope):
    return {s["source_key"]: s for s in envelope["data"]["sources"]}


async def test_karta_ingest_health_syai_nikdo_nema_neni_nevime_2026_10_27(_registr_wearables_odpovi):
    """🔴 Bez úpravy by Syai bez dat byl ❔ `unknown` (odznak ⇒ žlutá platforma,
    falešný poplach po nasazení). 🟢 ⚪ `not_configured`, ⛔ nebarví."""
    db = _PodleZdrojeDb(active_ids=[1, 2], syai_rows=[])
    syai = _sources(await ads.get_ingest_health(db))["syai"]
    assert syai["state"] == ads.STATE_NOT_CONFIGURED
    assert syai["pipeline_state"] == ads.STATE_NOT_CONFIGURED
    assert syai["connected_users"] == 0


async def test_karta_ingest_health_syai_s_daty_je_agregat_2026_10_27(_registr_wearables_odpovi):
    db = _PodleZdrojeDb(
        active_ids=[1, 2],
        syai_rows=[(1, datetime.now(timezone.utc) - timedelta(minutes=3))],
    )
    syai = _sources(await ads.get_ingest_health(db))["syai"]
    assert syai["state"] == ads.STATE_OK
    assert syai["connected_users"] == 1
    assert syai["fresh_users"] == 1
    assert syai["pipeline_state"] == "ok"


async def test_karta_ingest_health_syai_mlci_je_stale_2026_10_27(_registr_wearables_odpovi):
    """⛔ ⚪ nesmí schovat skutečnou poruchu: data byla, teď nechodí ⇒ stale."""
    db = _PodleZdrojeDb(
        active_ids=[1],
        syai_rows=[(1, datetime.now(timezone.utc) - timedelta(hours=5))],
    )
    syai = _sources(await ads.get_ingest_health(db))["syai"]
    assert syai["pipeline_state"] == "stale"


async def test_platformni_sonda_syai_bez_dat_not_instrumented_2026_10_27(_registr_wearables_odpovi):
    db = _PodleZdrojeDb(active_ids=[1], syai_rows=[], syai_last=None)
    rows = {r["key"]: r for r in await ads._ingest_freshness(db)}
    assert rows["syai"]["state"] == "not_instrumented"
    assert rows["syai"]["kind"] == "realtime"


async def test_platformni_sonda_syai_cerstva_data_ok_2026_10_27(_registr_wearables_odpovi):
    db = _PodleZdrojeDb(active_ids=[1], syai_rows=[],
                        syai_last=datetime.now(timezone.utc) - timedelta(minutes=2))
    rows = {r["key"]: r for r in await ads._ingest_freshness(db)}
    assert rows["syai"]["state"] == "ok"


def test_dexcom_a_libre_na_karte_beze_zmeny_jmenovatel_z_dat_2026_10_27():
    """Regrese: výjimka „jen telefon" platí JEN pro Syai."""
    assert ads._CGM_PHONE_ONLY_KEYS == frozenset({"syai"})
    assert ads._CGM_SYAI_SOURCES == ("syai_app",)
