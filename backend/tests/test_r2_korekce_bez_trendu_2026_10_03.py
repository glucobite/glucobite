"""⭐ 🔒 R2 (OPR-2, NOC-B10-03, B14 na `/korekce`, 3. 10. 2026; potvrzeno
majitelem 2. 10. — MĚNÍ ČÍSLO DÁVKY, směr dolů, jen stránka Korekce).

Podmínka B14 BEZ trendu: `round(korekce + iob_adj, 1) ≤ 0` ⇒ „0 U — aktivní
inzulin pokryje". Trend se uplatní jen v kladné dávce.

Dnes spadne (modelová situace zadání): CGM 7,0, cíl 5,8, ISF 1, IOB 1,5,
roste (+0,5 U) ⇒ dnes 1,2 − 1,5 + 0,5 = 0,2 U → po změně 0 U.
Pojistka: kladná korekce dál s trendem (CGM 8,0, IOB 1,5, roste ⇒ 1,2 U).
`/suggest` (golden) se tímto nemění. Bez DB.
"""
from __future__ import annotations

from services import bolus_calculator_service as bcs
from utils.i18n import translator

from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    bez_vypocteneho_isf,  # noqa: F401 — autouse, vypočtený ISF mimo FakeDb
    _fresh_cgm_ts,
    _profile_row,
    _server_iob,
    _tdd_doses,
)

_TR = translator("cs")


def _db():
    return FakeDb([
        FakeResult(scalar=0),                                     # mixed
        FakeResult(fetchone=_profile_row(isf_manual=1.0, target_postmeal=5.8)),
        FakeResult(scalars_all=_tdd_doses(40.0, 14)),             # TDD
        FakeResult(scalar=0),                                     # G10
    ])


async def _korekce(db, cgm, iob, trend="rising", rate=0.08):
    return await bcs.korekce_dose(
        db, 1, current_cgm=cgm, current_iob=iob,
        current_trend=trend, current_trend_rate=rate,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        client_unsynced_iob=None,
    )


async def test_iob_pokryje_korekci_trend_ji_neobnovi_2026_10_03(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    r = await _korekce(_db(), cgm=7.0, iob=1.5)
    b = r["breakdown"]
    assert b["correction"] == 1.2 and b["iob_adjustment"] == -1.5
    assert b["trend_adjustment"] == 0.5
    assert b["vypocet"] == 0.2                  # výpočet beze změny
    assert r["stav"] == "nula"                  # dnes "davka"
    assert r["suggested_dose"] == 0.0           # dnes 0,2 U
    assert r["vysvetleni"] == _TR("korekce.nula.iob_pokryva", iob=1.5)
    assert r["eat_carbs_instead"] is False


async def test_kladna_korekce_dal_s_trendem_2026_10_03(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    r = await _korekce(_db(), cgm=8.0, iob=1.5)
    assert r["stav"] == "davka"
    assert r["suggested_dose"] == 1.2           # 2,2 − 1,5 + 0,5
