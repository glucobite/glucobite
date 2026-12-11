"""T1-28 (tester 1, 29. 9. 2026): dohled ⛔ nesmí hlásit chybějící Libre jako ❔,
když pacient jako CGM používá Dexcom (a naopak).

CO SE STALO
-----------
U testera (Dexcom Share) bylo na `/patients` něco „nezelené". Řádek Libre:
bez serverového spojení, bez hlášení telefonu a bez dat ⇒ `expected=None`
⇒ ❔ `unknown` („nevíme, jestli se čeká"). Jenže víme: CGM toho člověka je
Dexcom a data z něj tečou. Druhé CGM se u něj nečeká.

CO SE ZAMYKÁ
------------
1. Dexcom se čeká (spojení / telefon / záměr / nedávná data) a Libre nemá
   detekci ani data ⇒ Libre ⚪ `not_expected`, `detection="other_cgm"`,
   poznámka „CGM = Dexcom". Totéž obráceně.
2. REGRESE: bez Dexcomu i Libre ⇒ oba pořád ❔ `unknown`.
3. ⛔ Nepřebíjí se nic, co něco VÍ: selhaná sonda (`probe_failed`), záměr
   uživatele (`intent`), data (`data`), spojení — zůstávají.
4. Druhé CGM, které pacient vypnul (`dont_use` ⇒ `expected=False`), ⛔ nic
   nevysvětluje ⇒ Libre zůstává ❔.
5. Alarmová cesta (`policy.CGM_INGEST_SOURCES`) se ⛔ nemění — tohle je jen
   inventář na `/patients`.

    GB_PGDATA=/tmp/pg_t1d bash scripts/dev-sandbox-postgres.sh tests/test_t1d_libre_u_dexcom_2026_09_29.py
"""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

from services import patient_sources_service as pss

NOW = datetime(2026, 9, 29, 21, 0, tzinfo=timezone.utc)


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
    """`collect_for_user` s podstrčenými sondami (souhlas udělen, bez záměrů)."""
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


# ── 1) jádro: Libre u Dexcom pacienta ───────────────────────────────────────

def test_libre_u_pacienta_s_dexcom_share_neni_nevime(monkeypatch):
    """⭐ T1-28: dnes ❔ `unknown` ⇒ po opravě ⚪ `not_expected`."""
    block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=True, last=_ago(minutes=4), detection="connection"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["dexcom"]["state"] == "ok"
    assert by["libre"]["state"] == "not_expected"
    assert by["libre"]["detection"] == "other_cgm"
    assert "Dexcom" in (by["libre"]["note"] or "")
    assert by["libre"]["expected"] is False
    assert "libre" in block["not_expected"]


def test_dexcom_u_pacienta_s_libre_neni_nevime(monkeypatch):
    """Naopak: Libre hlásí telefon ⇒ chybějící Dexcom ⛔ není ❔."""
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=None, detection="none"),
        "libre": _item("libre", expected=True, last=_ago(minutes=2), detection="heartbeat"),
    })
    assert by["dexcom"]["state"] == "not_expected"
    assert by["dexcom"]["detection"] == "other_cgm"
    assert "Libre" in (by["dexcom"]["note"] or "")


def test_dexcom_poznany_jen_z_nedavnych_dat_taky_staci(monkeypatch):
    """Telefonní Dexcom G7 bez hlášení telefonu: CGM se pozná z dat (≤ 30 dní)."""
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=None, last=_ago(minutes=5), detection="none"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["dexcom"]["detection"] == "data" and by["dexcom"]["state"] == "ok"
    assert by["libre"]["state"] == "not_expected"


def test_dexcom_stale_je_porad_videt_a_libre_nevysvetluje(monkeypatch):
    """🔴 Porucha Dexcomu zůstává 🔴 — mění se jen řádek druhého CGM."""
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=True, last=_ago(hours=3), detection="connection"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["dexcom"]["state"] == "stale"
    assert by["libre"]["state"] == "not_expected"


# ── 2) regrese: bez CGM zůstává „nevíme" ────────────────────────────────────

def test_bez_dexcomu_i_libre_zustava_nevime(monkeypatch):
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=None, detection="none"),
        "libre": _item("libre", expected=None, detection="none"),
    })
    assert by["dexcom"]["state"] == "unknown"
    assert by["libre"]["state"] == "unknown"
    assert by["libre"]["detection"] == "none"


# ── 3) nepřebíjí se nic, co něco ví ─────────────────────────────────────────

def test_selhana_sonda_libre_zustava_unknown(monkeypatch):
    _block, by = _collect(monkeypatch, {
        "dexcom": _item("dexcom", expected=True, last=_ago(minutes=4), detection="connection"),
        "libre": RuntimeError("boom"),
    })
    assert by["libre"]["state"] == "unknown"
    assert by["libre"]["detection"] == "probe_failed"


def test_libre_s_vlastnimi_daty_se_nemeni():
    items = [
        _item("dexcom", expected=True, last=_ago(minutes=4), detection="connection"),
        _item("libre", expected=None, last=_ago(minutes=3), detection="none"),
    ]
    out = {i["key"]: i for i in pss.apply_other_cgm(items)}
    assert out["libre"]["state"] == "ok" and out["libre"]["detection"] == "data"


def test_libre_se_zamerem_use_se_nemeni():
    """Záměr uživatele „používám Libre" (bez dat) = 🔴 `no_data`, ⛔ ne ⚪."""
    items = [
        _item("dexcom", expected=True, last=_ago(minutes=4), detection="connection"),
        _item("libre", expected=True, detection="intent"),
    ]
    out = {i["key"]: i for i in pss.apply_other_cgm(items)}
    assert out["libre"]["state"] == "no_data"


def test_vypnuty_dexcom_libre_nevysvetluje():
    """Dexcom `dont_use` ⇒ `expected=False` ⇒ ⛔ není to „CGM tohohle člověka"."""
    items = [
        _item("dexcom", expected=False, last=_ago(minutes=4), detection="intent"),
        _item("libre", expected=None, detection="none"),
    ]
    out = {i["key"]: i for i in pss.apply_other_cgm(items)}
    assert out["libre"]["state"] == "unknown"


def test_dexcom_jen_se_starymi_daty_libre_nevysvetluje():
    """Dexcom s daty staršími 30 dní je sám ⚪ ⇒ nic nevysvětluje."""
    items = [
        _item("dexcom", expected=None, last=_ago(days=60), detection="none"),
        _item("libre", expected=None, detection="none"),
    ]
    out = {i["key"]: i for i in pss.apply_other_cgm(items)}
    assert out["dexcom"]["state"] == "not_expected"
    assert out["libre"]["state"] == "unknown"


def test_ostatni_zdroje_se_nemeni():
    """Health Connect ❔ se Dexcomem ⛔ nevysvětluje — není to CGM."""
    items = [
        _item("dexcom", expected=True, last=_ago(minutes=4), detection="connection"),
        _item("health_connect", expected=None, detection="none"),
    ]
    out = {i["key"]: i for i in pss.apply_other_cgm(items)}
    assert out["health_connect"]["state"] == "unknown"


# ── 5) alarmová cesta se nemění ─────────────────────────────────────────────

def test_modul_na_alarmovou_cestu_nesaha():
    import inspect

    src = inspect.getsource(pss.apply_other_cgm)
    for forbidden in ("CGM_INGEST_SOURCES", "record_outcome", "task_registry"):
        assert forbidden not in src


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
