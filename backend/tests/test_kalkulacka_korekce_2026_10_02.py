"""B10 (medicínský audit 2026-10, kolo 10 „O9 ano") — kalkulačka korekce bez
jídla (tlačítko „Korekce", ``POST /bolus-calculator/korekce``).

ROZHODNUTÍ MAJITELE (NOC-OTAZKY, odpovědi 1. 10. 2026 — vše podle doporučení)
-------------------------------------------------------------------------------
* A3: korekční část vytažena z ``suggest_dose`` do sdílené čisté funkce
  ``korekcni_cast`` — golden testy prošly BIT PO BITU bez úpravy testu.
* A4: platí G_cgm_stale („nevím"), G_iob_unsynced, G_mixed_insulin, G3, G4,
  G2 jen při IOB > 0 + B2.1, G5, G9, G10, G_abs 30 U, upozornění 40 % TDD.
* B14: korekce − IOB ≤ 0 nebo CGM není nad cílem ⇒ „0 U — další inzulin
  není potřeba", ⛔ bez výzvy k sacharidům (ta jen u G3).
* B15: uloží se ``BolusSuggestion`` s ``meal_id`` NULL a ``druh='korekce'``
  (migrace 0100), potvrzení přes stávající ``/confirm``.

Modelová situace runbooku: korekční cíl 5,8, ISF 1,0, aktivní inzulin 1,5 U,
CGM 8,0 ⇒ 8,0 − 5,8 = 2,2 − 1,5 = **0,7 U** ⇒ na pero „méně než 1 U".

DNES SPADNE → PO OPRAVĚ PROJDE (na kódu před B10): všechny testy níž —
``korekce_dose``, ``korekcni_cast``, endpoint, sloupec ``druh`` ani migrace
0100 neexistují.

    cd backend && python -m pytest tests/test_kalkulacka_korekce_2026_10_02.py -q
"""
import asyncio
import importlib.util
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from services import na_pero as np_
from utils.i18n import translator

from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    bez_vypocteneho_isf,  # noqa: F401 — autouse, vypočtený ISF mimo FakeDb
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _proto,
    _server_iob,
    _tdd_doses,
)

_TR = translator("cs")


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy nepotřebují reálnou DB (jako golden sada)."""
    yield


def _profil(*, isf=1.0, cil=5.8):
    return _profile_row(isf_manual=isf, target_postmeal=cil)


def _korekce_db(*, isf=1.0, cil=5.8, tdd_den=None, recent=0):
    """Pořadí dotazů `korekce_dose`: mixed, profil (ISF/cíl), TDD, G10."""
    return FakeDb([
        FakeResult(scalar=0),                                    # mixed insulin
        FakeResult(fetchone=_profil(isf=isf, cil=cil)),          # ISF + cíl
        FakeResult(scalars_all=(
            _tdd_doses(tdd_den, 14) if tdd_den else [])),       # TDD
        FakeResult(scalar=recent),                               # G10
    ])


async def _korekce(db, *, cgm=8.0, iob=1.5, trend="stable", rate=0.0,
                   ts="fresh", fresh=True, unsynced=None):
    return await bcs.korekce_dose(
        db, 1,
        current_cgm=cgm, current_iob=iob,
        current_trend=trend, current_trend_rate=rate,
        current_cgm_timestamp=_fresh_cgm_ts() if ts == "fresh" else ts,
        cgm_fresh=fresh, client_unsynced_iob=unsynced,
    )


# ═════════════════════════════════════════════════════════════════════════════
# Modelová situace runbooku (0,7 U)
# ═════════════════════════════════════════════════════════════════════════════

async def test_modelova_situace_runbooku_07u_2026_10_02(monkeypatch):
    """Cíl 5,8, ISF 1,0, IOB 1,5 U, CGM 8,0 ⇒ 2,2 − 1,5 = 0,7 U."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = _korekce_db(tdd_den=40.0)
    r = await _korekce(db)
    assert r["druh"] == "korekce"
    assert r["stav"] == "davka"
    assert r["suggested_dose"] == 0.7
    b = r["breakdown"]
    assert b["correction"] == 2.2
    assert b["iob_adjustment"] == -1.5
    assert b["trend_adjustment"] == 0.0
    assert b["vypocet"] == 0.7
    assert b["target_cgm"] == 5.8 and b["isf"] == 1.0
    assert b["iob_total"] == 1.5 and b["iob_source"] == "server"
    assert r["eat_carbs_instead"] is False
    assert r["no_more_insulin_needed"] is False
    assert r["dose_limited"]["changed"] is False
    assert r["iob_strop"] is None
    assert _TR("bolus.disclaimer.v1") in r["warnings"]
    # Uloženo jako korekce bez jídla (B15) — potvrditelné přes /confirm.
    s = db.added[0]
    assert s.druh == "korekce" and s.meal_id is None
    assert s.suggested_dose == 0.7 and s.correction_dose == 2.2
    assert s.iob_adjustment == -1.5 and s.current_iob == 1.5
    assert s.isf_used == 1.0 and s.target_used == 5.8
    assert r["suggestion_id"] == 999
    assert db.remaining == 0
    # Na pero (B6, krok 1 U): „méně než 1 U" — číslo se neukáže.
    np = np_.na_pero_pro_navrh(r, krok=1.0, cgm=8.0, trend="stable",
                               rychlost=0.0, locale="cs")
    assert np["navrh"]["stav"] == "mene_nez_krok"
    assert np["navrh"]["davka_u"] is None
    assert "Méně než 1 U" in np["navrh"]["text"]
    assert np["z_historie"] is None and np["z_gramu"] is None


# ═════════════════════════════════════════════════════════════════════════════
# Test shody: korekční část `/suggest` == kalkulačka korekce (A3, AUD8-048)
# ═════════════════════════════════════════════════════════════════════════════

_SCENARE = [
    # (cgm, iob, trend, rychlost)
    (8.0, 1.5, "stable", 0.0),          # modelová situace
    (12.0, 0.0, "falling", -0.06),      # G9 škálování + trend −0,5
    (10.0, 0.5, "falling", -0.1),       # rychlý pokles (falling_fast text)
    (9.0, 0.0, "rising", 0.07),         # trend +0,5
    (11.3, 0.7, "fallingFast", -0.02),  # klesá, škálování bez −0,5
    (7.0, 2.0, "stable", 0.0),          # IOB > korekce
    (5.0, 0.0, "stable", 0.0),          # pod cílem (záporná korekce)
    (14.7, 3.3, "rising", 0.01),        # rising pod prahem
]


@pytest.mark.parametrize("cgm,iob,trend,rate", _SCENARE)
async def test_shoda_korekcni_casti_suggest_a_kalkulacky_2026_10_02(
        monkeypatch, cgm, iob, trend, rate):
    """Stejné vstupy ⇒ korekce, odečet IOB, trend i G9 hlášky totožné.

    Návrh k jídlu: MIDI 6,0 U (5 podání), bez TDD (žádný G2 / 40 %)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(iob))
    db_s = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[_proto(6.0)] * 5),     # 5 protokolů
        FakeResult(fetchone=_profil()),                # ISF 1,0, cíl 5,8
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolů
    ])
    rs = await bcs.suggest_dose(
        db=db_s, user_id=1, meal_id=10, portions=1.0,
        current_cgm=cgm, current_iob=iob,
        current_trend=trend, current_trend_rate=rate,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    db_k = _korekce_db()
    rk = await _korekce(db_k, cgm=cgm, iob=iob, trend=trend, rate=rate)

    bs, bk = rs["breakdown"], rk["breakdown"]
    assert bk["correction"] == bs["correction"]
    assert bk["iob_adjustment"] == bs["iob_adjustment"]
    assert bk["trend_adjustment"] == bs["trend_adjustment"]
    assert bk["target_cgm"] == bs["target_cgm"]
    assert bk["isf"] == bs["isf"]
    # G9 kódy i hlášky totožné (stejné pořadí).
    g9 = [g for g in bs["guardrails_applied"] if g.startswith("G9")]
    assert [g for g in bk["guardrails_applied"] if g.startswith("G9")] == g9
    # Hlášky korekční části (G9) = to, co vyrobí samotná `korekcni_cast`;
    # musí být v obou odpovědích ve stejném pořadí.
    g_ref, w_ref = [], []
    bcs.korekcni_cast(
        current_cgm=cgm, target_cgm=bs["target_cgm"], isf_value=bs["isf"],
        current_iob=iob, current_trend=trend, current_trend_rate=rate,
        cgm_stale=False, iob_authority_uncertain=False,
        guardrails=g_ref, warnings=w_ref, tr=_TR)
    assert g_ref == g9
    assert [w for w in rs["warnings"] if w in w_ref] == w_ref
    assert [w for w in rk["warnings"] if w in w_ref] == w_ref
    # Dávka k jídlu = jídlo + korekční část (žádná pojistka tu nezasáhla).
    assert rs["midi_suggestion"]["dose"] == round(
        bs["meal_dose"] + bk["vypocet"], 1)
    assert db_s.remaining == 0 and db_k.remaining == 0


def test_korekcni_cast_je_cista_funkce_2026_10_02():
    """Sdílená funkce bez DB: modelová situace + G9 škálování."""
    g, w = [], []
    kc = bcs.korekcni_cast(
        current_cgm=8.0, target_cgm=5.8, isf_value=1.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0, cgm_stale=False,
        iob_authority_uncertain=False, guardrails=g, warnings=w, tr=_TR)
    assert kc == {"correction": 2.2, "correction_bez_g9": 2.2,
                  "iob_adj": -1.5, "trend_adj": 0.0,
                  "predicted_cgm_30": None}
    assert g == [] and w == []
    # Pokles: 12,0 − 0,06·30 = 10,2 ⇒ (10,2 − 5,8)/1 = 4,4 < 6,2; trend −0,5.
    g, w = [], []
    kc = bcs.korekcni_cast(
        current_cgm=12.0, target_cgm=5.8, isf_value=1.0, current_iob=0.0,
        current_trend="falling", current_trend_rate=-0.06, cgm_stale=False,
        iob_authority_uncertain=False, guardrails=g, warnings=w, tr=_TR)
    assert kc["correction_bez_g9"] == 6.2
    assert kc["correction"] == 4.4
    assert kc["trend_adj"] == -0.5
    assert g == ["G9_falling_correction_scaled", "G9_falling_trend"]
    # Stará CGM ⇒ korekce 0; nejistý IOB ⇒ kladná korekce 0 (jako dřív).
    for kw in ({"cgm_stale": True, "iob_authority_uncertain": False},
               {"cgm_stale": False, "iob_authority_uncertain": True}):
        kc = bcs.korekcni_cast(
            current_cgm=9.0, target_cgm=5.8, isf_value=1.0, current_iob=0.0,
            current_trend="stable", current_trend_rate=0.0,
            guardrails=[], warnings=[], tr=_TR, **kw)
        assert kc["correction"] == 0.0


# ═════════════════════════════════════════════════════════════════════════════
# B14 — „0 U — další inzulin není potřeba", bez výzvy k jídlu
# ═════════════════════════════════════════════════════════════════════════════

async def test_iob_pokryje_korekci_0u_bez_vyzvy_k_jidlu_2026_10_02(monkeypatch):
    """CGM 7,0, IOB 2,0 ⇒ 1,2 − 2,0 = −0,8 ⇒ 0 U (u jídla by to byla výzva)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.0))
    db = _korekce_db(tdd_den=40.0)
    r = await _korekce(db, cgm=7.0, iob=2.0)
    assert r["stav"] == "nula"
    assert r["suggested_dose"] == 0.0
    assert r["no_more_insulin_needed"] is True
    assert r["eat_carbs_instead"] is False
    assert "recommended_carbs_g" not in r
    assert r["reason"] == _TR("bolus.zero_dose_reason")
    assert r["vysvetleni"] == _TR("korekce.nula.iob_pokryva", iob=2.0)
    assert r["breakdown"]["vypocet"] == -0.8
    assert "M279_eat_carbs" not in r["breakdown"]["guardrails_applied"]
    assert db.added[0].suggested_dose == 0.0
    assert db.remaining == 0


async def test_cgm_pod_cilem_0u_i_kdyz_roste_2026_10_02(monkeypatch):
    """CGM 5,7 pod cílem 5,8 a roste (+0,5 U trend) ⇒ pořád 0 U (B14)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _korekce_db()
    r = await _korekce(db, cgm=5.7, iob=0.0, trend="rising", rate=0.08)
    assert r["breakdown"]["vypocet"] == 0.4   # −0,1 + 0,5
    assert r["stav"] == "nula" and r["suggested_dose"] == 0.0
    assert r["vysvetleni"] == _TR("korekce.nula.pod_cilem", cgm=5.7, cil=5.8)
    assert r["eat_carbs_instead"] is False
    np = np_.na_pero_pro_navrh(r, krok=1.0, cgm=5.7, trend="rising",
                               rychlost=0.08, locale="cs")
    assert np["navrh"]["stav"] == "nula"


async def test_hypo_blok_0u_a_osetrit_hypo_2026_10_02():
    """G3: CGM 3,6 ⇒ 0 U + ošetři hypo (jediná výzva k sacharidům)."""
    db = FakeDb([])  # hypo blok nečte nic
    r = await _korekce(db, cgm=3.6, iob=0.0)
    assert r["stav"] == "hypo"
    assert r["suggested_dose"] == 0
    assert r["eat_carbs_instead"] is True and r["recommended_carbs_g"] == 15
    assert r["breakdown"]["guardrails_applied"] == ["G3_hypo_block"]
    assert db.added[0].druh == "korekce" and db.added[0].meal_id is None
    assert np_.na_pero_pro_navrh(r, krok=1.0, cgm=3.6, trend="stable",
                                 rychlost=0.0, locale="cs") is None


# ═════════════════════════════════════════════════════════════════════════════
# DK11 — „nevím" bez čísla (A4)
# ═════════════════════════════════════════════════════════════════════════════

async def test_stara_cgm_nevim_bez_cisla_2026_10_02():
    db = FakeDb([FakeResult(scalar=0)])  # jen mixed insulin
    stara = datetime.now(timezone.utc) - timedelta(minutes=25)
    r = await _korekce(db, ts=stara, fresh=None)
    assert r["stav"] == "nevim_cgm"
    assert r["suggested_dose"] is None
    assert r["cgm_stale"] is True
    assert r["message"] == _TR("korekce.nevim_cgm")
    assert "G_cgm_stale" in r["breakdown"]["guardrails_applied"]
    assert db.added == [] and db.remaining == 0


async def test_nejisty_aktivni_inzulin_nevim_2026_10_02(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.5))
    db = FakeDb([FakeResult(scalar=0)])
    r = await _korekce(db, cgm=10.0, iob=0.5, unsynced=2.0)
    assert r["stav"] == "nevim_iob"
    assert r["suggested_dose"] is None
    assert r["iob_authority_uncertain"] is True
    assert "G_iob_unsynced" in r["breakdown"]["guardrails_applied"]
    assert r["message"] == _TR("korekce.nevim_iob")
    assert db.added == [] and db.remaining == 0
    assert np_.na_pero_pro_navrh(r, krok=1.0, cgm=10.0, trend="stable",
                                 rychlost=0.0, locale="cs") is None


async def test_smesny_inzulin_bez_navrhu_2026_10_02():
    db = FakeDb([FakeResult(scalar=1)])
    r = await _korekce(db)
    assert r["stav"] == "smesny_inzulin"
    assert r["suggested_dose"] is None
    assert "G_mixed_insulin_unsupported" in r["breakdown"]["guardrails_applied"]
    assert db.added == []


async def test_chybi_isf_nevim_2026_10_02(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                                 # mixed
        FakeResult(fetchone=_profile_row(isf_manual=None,
                                         target_postmeal=5.8)),
        FakeResult(scalars_all=[]),                           # TDD pro 100/TDD
    ])
    r = await _korekce(db, cgm=10.0, iob=0.0)
    assert r["stav"] == "nevim_isf"
    assert r["suggested_dose"] is None
    assert r["missing_inputs"] == ["isf"]
    assert db.added == [] and db.remaining == 0


# ═════════════════════════════════════════════════════════════════════════════
# Pojistky (A4): G2 + B2.1, G_abs 30 U, 40 % TDD, G4, G10
# ═════════════════════════════════════════════════════════════════════════════

async def test_g2_strop_aktivniho_inzulinu_2026_10_02(monkeypatch):
    """TDD 40 ⇒ strop 16 U; IOB 6, CGM 25 ⇒ 19,2 − 6 = 13,2 ⇒ G2 10,0 U."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(6.0))
    db = _korekce_db(tdd_den=40.0)
    r = await _korekce(db, cgm=25.0, iob=6.0)
    assert r["stav"] == "davka"
    assert r["suggested_dose"] == 10.0
    assert "G2_kombiob_limit" in r["breakdown"]["guardrails_applied"]
    assert r["iob_strop"]["davka_bez_stropu"] == 13.2
    assert r["iob_strop"]["na_strope"] is False
    assert r["warnings"][0] == r["iob_strop"]["text"]
    assert r["dose_limited"]["limited"] is True


async def test_g2_na_strope_0u_2026_10_02(monkeypatch):
    """IOB 16,5 > 16 ⇒ 0 U „na stropu", ne „není potřeba" a ne výzva k jídlu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(16.5))
    db = _korekce_db(tdd_den=40.0)
    r = await _korekce(db, cgm=30.0, iob=16.5)
    assert r["stav"] == "na_strope"
    assert r["suggested_dose"] == 0.0
    assert r["no_more_insulin_needed"] is False
    assert r["eat_carbs_instead"] is False
    assert r["iob_strop"]["na_strope"] is True
    assert "G5_high_iob_warning" in r["breakdown"]["guardrails_applied"]


async def test_tvrdy_strop_30u_2026_10_02(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _korekce_db(isf=0.5)
    r = await _korekce(db, cgm=25.0, iob=0.0)
    assert r["breakdown"]["vypocet"] == 38.4
    assert r["suggested_dose"] == 30.0
    assert "G_abs_cap" in r["breakdown"]["guardrails_applied"]
    assert _TR("bolus.tdd40_unknown") in r["warnings"]


async def test_upozorneni_40_procent_tdd_2026_10_02(monkeypatch):
    """TDD 20 ⇒ 8 U; CGM 15, IOB 0 ⇒ 9,2 U + upozornění, dávka beze změny."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _korekce_db(tdd_den=20.0)
    r = await _korekce(db, cgm=15.0, iob=0.0)
    assert r["suggested_dose"] == 9.2
    assert r["dose_limited"]["warned"] is True
    assert "G_tdd40_warning" in r["breakdown"]["guardrails_applied"]
    assert r["warnings"][0] == _TR("bolus.tdd40_warning", dose=9.2, limit=8.0)


async def test_g4_nizka_glykemie_x08_2026_10_02(monkeypatch):
    """Cíl 4,0, CGM 4,4, ISF 0,2 ⇒ 2,0 U × 0,8 = 1,6 U (G4)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _korekce_db(isf=0.2, cil=4.0)
    r = await _korekce(db, cgm=4.4, iob=0.0)
    assert r["breakdown"]["vypocet"] == 2.0
    assert r["suggested_dose"] == 1.6
    assert r["dose_limited"]["adjusted"] is True
    assert "G4_low_glucose_warning" in r["breakdown"]["guardrails_applied"]


async def test_g10_stacking_2026_10_02(monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = _korekce_db(recent=2)
    r = await _korekce(db, cgm=9.0, iob=0.0)
    assert "G10_stacking_alert" in r["breakdown"]["guardrails_applied"]
    assert _TR("bolus.stacking") in r["warnings"]


# ═════════════════════════════════════════════════════════════════════════════
# Router: upozornění B9 + na pero B6
# ═════════════════════════════════════════════════════════════════════════════

def test_router_korekce_upozorneni_b9_a_na_pero_2026_10_02(monkeypatch):
    """Model: oběd před 2 h ⇒ N1, IOB 1,5 ⇒ N3; 0,7 U ⇒ „méně než 1 U"."""
    from routers import bolus_calculator as rb

    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    obed = datetime.now(timezone.utc) - timedelta(hours=2)
    db = FakeDb([
        FakeResult(scalar_one_or_none=None),                  # profil (locale)
        FakeResult(scalar=0),                                 # mixed
        FakeResult(fetchone=_profil()),                       # ISF + cíl
        FakeResult(scalars_all=_tdd_doses(40.0, 14)),         # TDD
        FakeResult(scalar=0),                                 # G10
        FakeResult(scalar_one_or_none=obed),                  # poslední jídlo
    ])
    body = rb.KorekceRequest(
        current_cgm=8.0, current_iob=1.5,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True, pen_step_u=1.0)
    out = asyncio.run(rb.korekce(
        body=body, request=SimpleNamespace(headers={}), db=db,
        current_user=SimpleNamespace(id=7)))
    assert out["suggested_dose"] == 0.7
    assert [u["kod"] for u in out["upozorneni_korekce"]] == ["N1", "N3"]
    assert out["na_pero"]["navrh"]["stav"] == "mene_nez_krok"
    assert "generated_at" in out and "expires_at" in out
    assert db.remaining == 0   # žádný UPDATE pen_dose_u („méně než krok")


def test_korekce_request_validace_2026_10_02():
    from pydantic import ValidationError

    from routers.bolus_calculator import KorekceRequest

    r = KorekceRequest(current_cgm=8.0)
    assert r.current_iob == 0.0 and r.current_trend == "stable"
    assert r.pen_step_u is None
    for spatne in ({"current_cgm": float("nan")}, {"current_cgm": 0.5},
                   {"current_cgm": 8.0, "current_iob": -1},
                   {"current_cgm": 8.0, "pen_step_u": 0}):
        with pytest.raises(ValidationError):
            KorekceRequest(**spatne)


# ═════════════════════════════════════════════════════════════════════════════
# Model, migrace, texty
# ═════════════════════════════════════════════════════════════════════════════

def test_sloupec_druh_a_migrace_0100_2026_10_02():
    from models.bolus_suggestion import BolusSuggestion

    col = BolusSuggestion.__table__.c.druh
    assert col.nullable is True
    assert "jidlo" in str(col.server_default.arg)
    assert bcs.DRUH_JIDLO == "jidlo" and bcs.DRUH_KOREKCE == "korekce"
    cesta = (Path(__file__).resolve().parents[1] / "migrations" / "versions"
             / "0100_druh_navrhu_korekce.py")
    spec = importlib.util.spec_from_file_location("m0100", cesta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0100", "0099")
    zdroj = cesta.read_text(encoding="utf-8")
    assert "drop_column" in zdroj.split("def downgrade")[1]
    assert "drop_column" not in zdroj.split("def downgrade")[0]


def test_texty_b10_cs_en_2026_10_02():
    en = translator("en")
    for klic in ("korekce.nevim_cgm", "korekce.nevim_iob", "korekce.nevim_isf"):
        assert _TR(klic).startswith("❔ Nevím")
        assert en(klic).startswith("❔ I don't know")
    # N10 (run5, 31. 10. 2026): česky desetinná ČÁRKA (dřív „5.7" = nález N10).
    assert "5,7" in _TR("korekce.nula.pod_cilem", cgm=5.7, cil=5.8)
    assert "2.0 U" in en("korekce.nula.iob_pokryva", iob=2.0)
