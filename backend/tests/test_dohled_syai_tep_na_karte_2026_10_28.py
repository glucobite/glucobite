"""B-8 (KONTROLA-VLNA-SYAI-R1-SERVER, 28. 10. 2026): karta
``/system/ingest-health`` počítá uživatele Syai i podle TEPU telefonu.

PROČ
----
Syai zapisuje jen telefon ⇒ server nemá tabulku připojení a „kdo ho má" se
bralo JEN z dat za 90 dní. Telefon, který Syai má (tep hlásí
``cgm_source == 'syai_app'``), ale data už neposílá, tak z karty SÁM ZMIZEL
— porucha se překlopila do ⚪ „nikdo ho nemá" (stejná past jako D-04 u
wearables). Teď: jmenovatel = data ∪ tep ⇒ ``stale``.

🔴 Dnes spadne: uživatel jen s tepem ⇒ ``not_configured`` / 0 připojených.
⛔ Ven jdou dál jen agregáty (žádný ``user_id``), alarmová cesta se nemění.
"""
from __future__ import annotations

from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest

from services import admin_dashboard_service as ads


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


def _parametry(stmt) -> list:
    plosne = []
    for v in stmt.compile().params.values():
        plosne.extend(v if isinstance(v, (list, tuple)) else [v])
    return plosne


class _TepDb:
    """Odpověď podle toho, na co se dotaz ptá (⛔ podle pořadí)."""

    def __init__(self, *, active_ids, syai_rows, tep_ids, tep_selze=False):
        self.active_ids = active_ids
        self.syai_rows = syai_rows
        self.tep_ids = tep_ids
        self.tep_selze = tep_selze
        self.tep_dotazy = []

    async def execute(self, stmt, *_a, **_k):
        sql = str(stmt)
        if "device_monitor_heartbeats" in sql:
            self.tep_dotazy.append(_parametry(stmt))
            if self.tep_selze:
                raise RuntimeError("tabulka tepu nedostupná")
            if "syai_app" in _parametry(stmt):
                return _Rows(rows=list(self.tep_ids))
            return _Rows(rows=[])
        if "glucose_readings" in sql:
            if "syai_app" in _parametry(stmt):
                return _Rows(rows=self.syai_rows)
            return _Rows(rows=[])
        if "users" in sql and "is_active" in sql:
            return _Rows(rows=list(self.active_ids))
        return _Rows(rows=[])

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


async def _syai(db):
    env = await ads.get_ingest_health(db)
    return {s["source_key"]: s for s in env["data"]["sources"]}["syai"]


async def test_syai_jen_s_tepem_bez_dat_je_porucha_ne_nikdo_2026_10_28(_registr_wearables_odpovi):
    """🔴 Dnes ⚪ `not_configured` (porucha zmizela). 🟢 1 připojený, `stale`."""
    db = _TepDb(active_ids=[1, 2], syai_rows=[], tep_ids=[1])
    syai = await _syai(db)
    assert syai["state"] != ads.STATE_NOT_CONFIGURED
    assert syai["connected_users"] == 1
    assert syai["pipeline_state"] == "stale"
    # dotaz na tep se ptá jen na `syai_app` a jen za okno 90 dní
    assert any("syai_app" in p for p in db.tep_dotazy)


async def test_syai_tep_a_data_se_nesecitaji_dvakrat_2026_10_28(_registr_wearables_odpovi):
    cerstve = datetime.now(timezone.utc) - timedelta(minutes=3)
    db = _TepDb(active_ids=[1, 2], syai_rows=[(1, cerstve)], tep_ids=[1, 2])
    syai = await _syai(db)
    assert syai["connected_users"] == 2
    assert syai["fresh_users"] == 1


async def test_syai_bez_tepu_i_dat_zustava_nikdo_nema_2026_10_28(_registr_wearables_odpovi):
    """Regrese SYAI-1: nikdo Syai nemá ⇒ ⚪ `not_configured` (⛔ ❔)."""
    db = _TepDb(active_ids=[1], syai_rows=[], tep_ids=[])
    syai = await _syai(db)
    assert syai["state"] == ads.STATE_NOT_CONFIGURED
    assert syai["connected_users"] == 0


async def test_selhani_dotazu_na_tep_kartu_neshodi_2026_10_28(_registr_wearables_odpovi):
    """⛔ Selhání tepu ⇒ jmenovatel jen z dat jako dřív (⛔ ❔ celé karty)."""
    cerstve = datetime.now(timezone.utc) - timedelta(minutes=3)
    db = _TepDb(active_ids=[1], syai_rows=[(1, cerstve)], tep_ids=[], tep_selze=True)
    syai = await _syai(db)
    assert syai["connected_users"] == 1
    assert syai["pipeline_state"] == "ok"


async def test_tep_se_cte_jen_pro_zdroje_jen_telefon_2026_10_28(_registr_wearables_odpovi):
    """Dexcom / Libre mají tabulku připojení ⇒ tep se pro ně ⛔ nečte."""
    db = _TepDb(active_ids=[1], syai_rows=[], tep_ids=[])
    await ads.get_ingest_health(db)
    assert len(db.tep_dotazy) == 1
    assert set(ads._PHONE_ONLY_HEARTBEAT_SOURCES) == set(ads._CGM_PHONE_ONLY_KEYS)
