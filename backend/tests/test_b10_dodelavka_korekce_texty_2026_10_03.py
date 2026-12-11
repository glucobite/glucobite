"""⭐ B10 dodělávka (noc 3. 10. 2026; NOC-B10-04, NOC-B10-05): texty stránky
Korekce ve stavu 0 U. ⛔ Číslo dávky beze změny (0 U zůstává 0 U).

Dnes spadne:
  * NOC-B10-04: CGM 7,0, cíl 5,8, ISF 1, IOB 0, rychle klesá (G9 / trend
    −1,5 U) ⇒ 0 U se popsalo „Aktivní inzulin (0.0 U) už korekci pokryje"
    → nově „Glykémie klesá — s poklesem vychází korekce na 0 U…".
  * NOC-B10-05: IOB 10 U (> 20 % TDD 40), CGM 7,0 ⇒ 0 U bez varování G5
    → nově varování „vysoký aktivní inzulin" i ve stavu 0 U.
Pojistka: IOB pokryje korekci ⇒ dál „Aktivní inzulin (X U) už korekci pokryje".
Bez DB.
"""
from __future__ import annotations

from services import bolus_calculator_service as bcs
from utils.i18n import translator

from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    bez_vypocteneho_isf,  # noqa: F401 — autouse
    _fresh_cgm_ts,
    _profile_row,
    _server_iob,
    _tdd_doses,
)

_TR = translator("cs")


def _db():
    return FakeDb([
        FakeResult(scalar=0),
        FakeResult(fetchone=_profile_row(isf_manual=1.0, target_postmeal=5.8)),
        FakeResult(scalars_all=_tdd_doses(40.0, 14)),
        FakeResult(scalar=0),
    ])


async def _korekce(cgm, iob, trend="stable", rate=0.0):
    return await bcs.korekce_dose(
        _db(), 1, current_cgm=cgm, current_iob=iob,
        current_trend=trend, current_trend_rate=rate,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        client_unsynced_iob=None,
    )


async def test_nula_kvuli_poklesu_neni_iob_2026_10_03(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    r = await _korekce(7.0, 0.0, trend="falling_fast", rate=-0.2)
    assert r["suggested_dose"] == 0.0
    assert r["stav"] == "nula"
    assert r["breakdown"]["vypocet"] <= 0
    assert r["vysvetleni"] == _TR("korekce.nula.pokles")


async def test_nula_s_vysokym_iob_ma_varovani_g5_2026_10_03(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(10.0))
    r = await _korekce(7.0, 10.0)
    assert r["suggested_dose"] == 0.0
    assert "G5_high_iob_warning" in r["breakdown"]["guardrails_applied"]
    assert _TR("bolus.high_iob") in r["warnings"]


async def test_iob_pokryje_text_beze_zmeny_2026_10_03(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.0))
    r = await _korekce(7.0, 2.0)
    assert r["vysvetleni"] == _TR("korekce.nula.iob_pokryva", iob=2.0)
