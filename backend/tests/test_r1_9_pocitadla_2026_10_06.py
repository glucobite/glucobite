"""⭐ R-1.9 (7. 10. 2026, N-2 / DO-2) — počítadla jen UZAVŘENÝCH dnů období.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-R-1-TEXTY-REPORTU-2026-10-06.md``
oddíl „R-1.9": ve 14denní zprávě s daty i z dneška stálo „prsten Oura
(15 dní s daty)", „Oura Ring (15d)", „Spánek (14 uzav. dní) 107 %", „Jídla (45x)".

Tady (bez DB, ``--noconftest``) se hlídají ZOBRAZENÉ počty, které jdou ověřit
bez databáze:
  * ``export_report._r19_uzavrene_dny_z_daily`` — řádky Oury ve „Zdrojích",
  * ``export_report._r19_uzavrene_dny_zdroju`` — „N dní s daty" u wearables
    (aditivní ``days_closed_r19`` + věta ``summary``; ``days`` / ``state`` =
    vstup Wellness / kompletnosti ⛔ beze změny),
  * šablona: řádek wearables a odznak „Oura Ring (Nd)" berou uzavřené dny.
Spánek (``_sleep_nights``) a jídla (``_meal_cnt_zobrazeny_r19``) jsou dotazy
uvnitř jádra reportu ⇒ hlídá je DB vrstva sanity testu (invarianty 2 a 3).

Každý test „dnes spadne → po opravě projde" (na HEAD 4fea4157 funkce
neexistují / šablona tiskne 15).
"""
from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from routers import export_report as er
from services import wearable_source_registry as wsr
from tests import test_wearables_report_three_states_2026_09_09 as w3


@pytest.fixture(scope="session")
def setup_schema():
    yield


_TZ = "Europe/Prague"
_DNES = date(2026, 10, 7)


def _okno():
    """14denní okno jako v jádru: [lokální půlnoc před 14 dny, dnešní půlnoc)."""
    tz = ZoneInfo(_TZ)
    pt_local = datetime(_DNES.year, _DNES.month, _DNES.day, tzinfo=tz)
    pf_local = datetime.combine(_DNES - timedelta(days=14), datetime.min.time(), tzinfo=tz)
    return pf_local.astimezone(timezone.utc), pt_local.astimezone(timezone.utc)


# ── 1. Oura ve „Zdrojích" — z denních položek jen data < dnešek ──────────────

def test_r19_oura_daily_jen_uzavrene_dny_2026_10_07():
    daily = [{"date": (_DNES - timedelta(days=i)).isoformat()} for i in range(15)]  # 15 vč. dneška
    assert er._r19_uzavrene_dny_z_daily(daily, _DNES, 15) == 14


def test_r19_oura_daily_chybejici_seznam_necha_dosavadni_2026_10_07():
    # DK11: nic nezmizí potichu — bez seznamu zůstává dosavadní číslo
    assert er._r19_uzavrene_dny_z_daily(None, _DNES, 9) == 9
    assert er._r19_uzavrene_dny_z_daily([{"date": "nesmysl"}], _DNES, 9) == 9
    # nikdy víc než dosavadní
    assert er._r19_uzavrene_dny_z_daily(
        [{"date": "2026-10-01"}, {"date": "2026-10-02"}], _DNES, 1) == 1


# ── 2. Registr: horní mez `period_to` = dnešek včetně (proto počítadlo zvlášť) ─

def test_r19_registr_local_dates_bere_dnesek_a_minus_mikrosekunda_vcera_2026_10_07():
    pf, pt = _okno()
    assert wsr._local_dates(pf, pt, _TZ)[1] == _DNES            # dnešek včetně (důvod N-2)
    assert wsr._local_dates(pf, pt - timedelta(microseconds=1), _TZ)[1] == _DNES - timedelta(days=1)


class _FakeSpec:
    """`count_data_days` jako registr: dny z `dny` s datem ≤ lokální datum period_to."""

    def __init__(self, dny, *, chyba=False):
        self.dny, self.chyba, self.volani = dny, chyba, []

    async def count_data_days(self, db, user_id, period_from, period_to, tz_name):
        self.volani.append(period_to)
        if self.chyba:
            raise RuntimeError("simulovaná chyba DB")
        d_from, d_to = wsr._local_dates(period_from, period_to, tz_name)
        return sum(1 for d in self.dny if d_from <= d <= d_to)


class _Db:
    async def rollback(self):
        return None


def _prehled(days: dict, excluded=None):
    return wsr.build_overview(w3._own(oura=True, garmin=True, health_connect=None),
                              days, excluded=excluded)


def _patch_specs(monkeypatch, specs: dict):
    monkeypatch.setattr(wsr, "spec_for", lambda key: specs.get(key))


def test_r19_dny_zdroju_uzavrene_v_summary_a_radku_2026_10_07(monkeypatch):
    pf, pt = _okno()
    dny15 = [_DNES - timedelta(days=i) for i in range(15)]      # 15 dat vč. dneška
    _patch_specs(monkeypatch, {"oura": _FakeSpec(dny15), "garmin": _FakeSpec(dny15)})
    ov = _prehled({"oura": 15, "garmin": 15})
    assert "(15 dní s daty)" in ov["summary"]                     # dnešní stav (N-2)
    stavy = {s["key"]: (s["state"], s["days"]) for s in ov["sources"]}

    asyncio.run(er._r19_uzavrene_dny_zdroju(_Db(), 1, pf, pt, ov, _TZ))

    assert "(15 dní s daty)" not in ov["summary"]
    assert ov["summary"].count("(14 dní s daty)") == 2
    by = {s["key"]: s for s in ov["sources"]}
    assert by["oura"]["days_closed_r19"] == 14
    assert by["garmin"]["days_closed_r19"] == 14
    # ⛔ vstup analýzy beze změny: days + state
    assert {s["key"]: (s["state"], s["days"]) for s in ov["sources"]} == stavy


def test_r19_dny_zdroju_chyba_a_vynechany_zdroj_necha_dosavadni_2026_10_07(monkeypatch):
    pf, pt = _okno()
    dny15 = [_DNES - timedelta(days=i) for i in range(15)]
    vynechany = _FakeSpec(dny15)
    _patch_specs(monkeypatch, {"oura": _FakeSpec(dny15, chyba=True), "garmin": vynechany})
    ov = _prehled({"oura": 15}, excluded={"garmin": 15})

    asyncio.run(er._r19_uzavrene_dny_zdroju(_Db(), 1, pf, pt, ov, _TZ))

    by = {s["key"]: s for s in ov["sources"]}
    assert by["oura"]["days_closed_r19"] == 15        # chyba ⇒ dosavadní (fail-safe)
    assert by["garmin"]["days_closed_r19"] == 15      # vynechaný ⇒ dosavadní (tabulky skryté)
    assert vynechany.volani == []                     # vynechaný se nepočítá znovu


def test_r19_dny_zdroju_bez_prehledu_nic_nedela_2026_10_07():
    pf, pt = _okno()
    asyncio.run(er._r19_uzavrene_dny_zdroju(_Db(), 1, pf, pt, None, _TZ))
    ov = {"sources": [], "summary": "x"}
    asyncio.run(er._r19_uzavrene_dny_zdroju(_Db(), 1, pf, pt, ov, _TZ))
    assert ov["summary"] == "x"


# ── 3. Šablona: zobrazený počet = uzavřené dny ───────────────────────────────

def _adv_oura(dny_vc_dneska: int, uzavrene: int | None) -> dict:
    ov = w3._overview(oura=True, garmin=False, hc=None, days={"oura": dny_vc_dneska})
    if uzavrene is not None:
        for s in ov["sources"]:
            if s["key"] == "oura":
                s["days_closed_r19"] = uzavrene
    adv = w3._adv_no_wearables()
    adv["wearable_sources"] = ov
    adv["data_sources_used"] = er._build_data_sources_used(
        has_garmin=False, oura_avail=True,
        oura_days=uzavrene if uzavrene is not None else dny_vc_dneska,
        hr_days=0, stress_days=0, steps_days=0, sleep_nights=0, bp_count=0,
        has_insulin=True, cgm_pct=90.0, meal_cnt=42, period_days=14,
        cgm_source="dexcom", wearable_overview=ov)
    adv["oura"] = {"available": True, "days": dny_vc_dneska, "daily": []}
    return adv


def test_r19_sablona_radek_wearables_a_odznak_oury_2026_10_07():
    adv = _adv_oura(15, 14)
    markup = w3._render(advanced=adv)
    assert "používá &#8212; 14 dní s daty" in markup
    assert "používá &#8212; 15 dní s daty" not in markup
    assert "Oura Ring (14d)" in markup
    assert "Oura Ring (15d)" not in markup


def test_r19_sablona_stara_data_bez_pole_beze_zmeny_2026_10_07():
    # zpětná kompatibilita: přehled bez `days_closed_r19` ⇒ `days` jako dřív
    markup = w3._render(advanced=_adv_oura(12, None))
    assert "používá &#8212; 12 dní s daty" in markup
    assert "Oura Ring (12d)" in markup
