"""⭐ B30.1 fáze 1 (medicínský audit 2026-10; O3, DK12, M-015): B+ NANEČISTO.

Pravidlo B+ (runbook B30.1): inzulin z jídla smí zmenšit jen korekci,
nepřiřazený inzulin = korekce, B+ nikdy méně než dnes. Ve fázi 1 se B+ jen
spočítá a uloží do ``bolus_suggestions.davka_bplus`` (+ ``iob_jidlo_pouzity``,
``iob_korekce_pouzity``). ⛔ Návrh dávky se NESMÍ změnit ani o setinu (O15:
do výpočtu až po dotazu 10, lékařce a novém souhlasu majitele).

„Dnes spadne → po opravě projde": před B30.1 neexistovaly funkce
``historie_rozpad.bplus_iob_adj`` / ``bcs._bplus_nanecisto`` ani sloupec
``davka_bplus`` ⇒ testy padaly na ImportError / AttributeError.
Bez DB (FakeDb ze zlaté sady + čisté funkce). Čísla jsou modelová (runbook
B30.1: ISF 1,0, ICR 10, cíl 5,8, svačina 20 g = 2,0 U), ne doporučení dávky.
"""
from __future__ import annotations

import random
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from services import historie_rozpad as hr
from tests.test_bolus_golden import (  # noqa: F401 — fixtures + FakeDb
    FakeDb,
    FakeResult,
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _proto,
    _server_iob,
    bez_vypocteneho_isf,
    setup_schema,
)


# ── pomocné ─────────────────────────────────────────────────────────────────

class _Nested:
    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False


class _Rows:
    def __init__(self, rows):
        self._rows = rows

    def all(self):
        return list(self._rows)


class _SnimkyDb:
    """Jen pro `_bplus_nanecisto`: savepoint + jeden dotaz na snímky návrhů."""

    def __init__(self, snimky: dict):
        self._snimky = snimky
        self.dotazu = 0

    def begin_nested(self):
        return _Nested()

    async def execute(self, *a, **k):
        self.dotazu += 1
        return _Rows([SimpleNamespace(id=i, **s) for i, s in self._snimky.items()])


class _FakeDbSeSavepointem(FakeDb):
    """FakeDb zlaté sady + `begin_nested` (dotaz B+ běží v savepointu)."""

    def begin_nested(self):
        return _Nested()


def _snimek(suggested, korekce=0.0, trend=0.0, iob_adj=0.0):
    return {"suggested_dose": suggested, "correction_dose": korekce,
            "trend_adjustment": trend, "iob_adjustment": iob_adj}


async def _bplus(db, *, davky, iob, cgm, zaklad=2.0, cil=5.8, isf=1.0,
                 trend=0.0, tdd=None, matched=None):
    korekce = round((cgm - cil) / isf, 1)
    return await bcs._bplus_nanecisto(
        db, 1, davky=davky,
        matched_iob=iob if matched is None else matched,
        current_iob=iob, korekce=korekce, zaklad=zaklad, trend_adj=trend,
        relative_cap=round(zaklad * 2.0, 1), current_cgm=cgm, tdd=tdd,
        locale="cs",
    )


# ── modelové situace 1–4 (runbook B30.1) ────────────────────────────────────

async def test_bplus_modelove_situace_1_az_4_2026_10_02():
    obed = [{"zbytek_u": 2.7, "bolus_suggestion_id": 7, "pizza_label": None}]
    db = _SnimkyDb({7: _snimek(6.0)})          # oběd 6 U, celý na jídlo
    # 1: CGM 7,0 — dnes 0,5 U, B+ 2,0 U
    dnes = await _bplus(db, davky=[], iob=2.7, cgm=7.0)
    bp = await _bplus(db, davky=obed, iob=2.7, cgm=7.0)
    assert (dnes["davka"], bp["davka"]) == (0.5, 2.0)
    assert (bp["iob_jidlo"], bp["iob_korekce"]) == (2.7, 0.0)
    # 2: korekce 3 U bez návrhu (z korekce 2,3 U) — beze změny 0,9 U
    korekce = [{"zbytek_u": 2.3, "bolus_suggestion_id": None, "pizza_label": None}]
    dnes2 = await _bplus(db, davky=[], iob=2.3, cgm=7.0)
    bp2 = await _bplus(db, davky=korekce, iob=2.3, cgm=7.0)
    assert dnes2["davka"] == bp2["davka"] == 0.9
    assert bp2["iob_jidlo"] == 0.0
    # 3: jako 1, CGM 9,0 — beze změny 2,5 U
    assert (await _bplus(db, davky=[], iob=2.7, cgm=9.0))["davka"] == 2.5
    assert (await _bplus(db, davky=obed, iob=2.7, cgm=9.0))["davka"] == 2.5
    # 4: jako 1, CGM 5,0 — dnes 0 U (−1,5), B+ 1,2 U (⚠️ O15, jen nanečisto)
    assert (await _bplus(db, davky=[], iob=2.7, cgm=5.0))["davka"] == 0.0
    assert (await _bplus(db, davky=obed, iob=2.7, cgm=5.0))["davka"] == 1.2


def test_bplus_bez_iob_jidla_rovno_dnesku_2026_10_02():
    rng = random.Random(20261002)
    for _ in range(2000):
        iob = round(rng.uniform(0, 12), 2)
        korekce = round(rng.uniform(-4, 6), 1)
        assert hr.bplus_iob_adj(iob, 0.0, korekce) == -round(iob, 1)


async def test_bplus_nikdy_mene_nez_dnes_2026_10_02():
    rng = random.Random(7)
    for _ in range(600):
        iob = round(rng.uniform(0.0, 8.0), 2)
        zbytek = round(rng.uniform(0.0, iob), 2)
        sug = round(rng.uniform(1, 12), 1)
        kor_navrhu = round(rng.uniform(-1, 4), 1)
        db = _SnimkyDb({5: _snimek(sug, korekce=kor_navrhu)})
        davky = [{"zbytek_u": zbytek, "bolus_suggestion_id": 5, "pizza_label": None}]
        kw = dict(iob=iob, cgm=round(rng.uniform(3.9, 16), 1),
                  zaklad=round(rng.uniform(0.5, 12), 1),
                  trend=rng.choice([-0.5, 0.0, 0.5]),
                  tdd=rng.choice([None, 25.0, 40.0, 60.0]))
        dnes = await _bplus(db, davky=[], **kw)
        bp = await _bplus(db, davky=davky, **kw)
        assert bp["davka"] >= dnes["davka"] - 1e-9
        # navíc nejvýš IOB_jidlo (+ zaokrouhlení na 0,1)
        assert bp["davka"] - dnes["davka"] <= bp["iob_jidlo"] + 0.1 + 1e-9


def test_bplus_neprirazena_davka_je_korekce_2026_10_02():
    snimky = {1: _snimek(5.0, korekce=1.0, iob_adj=-1.0),   # jídlo 5,0, korekce 1,0
              2: _snimek(4.0)}
    # ruční dávka bez návrhu ⇒ 0 (korekce)
    assert hr.iob_jidlo_z_davek(
        [{"zbytek_u": 3.0, "bolus_suggestion_id": None}], snimky) == 0.0
    # druhá pizza dávka (pizza_label „ano") ⇒ korekce, i když má návrh
    assert hr.iob_jidlo_z_davek(
        [{"zbytek_u": 3.0, "bolus_suggestion_id": 2, "pizza_label": "ano"}],
        snimky) == 0.0
    # kombinovaná dávka: k jídlu jen podíl 5 ÷ (5 + 1)
    v = hr.iob_jidlo_z_davek(
        [{"zbytek_u": 3.0, "bolus_suggestion_id": 1}], snimky)
    assert v == pytest.approx(3.0 * 5.0 / 6.0)
    # návrh, který v DB není (jiný uživatel / smazaný) ⇒ korekce
    assert hr.iob_jidlo_z_davek(
        [{"zbytek_u": 3.0, "bolus_suggestion_id": 99}], snimky) == 0.0
    # záporná korekce návrhu se do jmenovatele nepočítá ⇒ celé na jídlo
    assert hr.podil_jidla_ze_snimku(_snimek(3.0, korekce=-0.5)) == 1.0
    # nesmysl / nula ⇒ 0 (fail-safe = korekce)
    assert hr.podil_jidla_ze_snimku(_snimek(0.0)) == 0.0
    assert hr.podil_jidla_ze_snimku({}) == 0.0


async def test_bplus_neznamy_rozpad_iob_je_none_2026_10_02():
    """Inzulin k jídlu působí, ale zbytky dávek neznáme ⇒ None (ne „dnes")."""
    db = _SnimkyDb({})
    assert await _bplus(db, davky=None, iob=2.0, cgm=7.0, matched=1.5) is None
    # nic k jídlu nepůsobí ⇒ B+ = dnes, bez dotazu do DB
    r = await _bplus(db, davky=None, iob=2.0, cgm=7.0, matched=0.0)
    assert r["iob_jidlo"] == 0.0 and db.dotazu == 0


# ── suggest_dose: návrh bit po bitu stejný ─────────────────────────────────

def _midi_db(*, s_bplus_dotazem: bool):
    vysledky = [
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[_proto(6.0)] * 5),     # 5 úspěšných protokolů
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cíl 6.0
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolů
    ]
    db = _FakeDbSeSavepointem(vysledky)
    if s_bplus_dotazem:
        db._results.append(_Rows([SimpleNamespace(id=42, **_snimek(6.0))]))
    return db


def _atribuce(matched=1.5, sid=42):
    async def _fake(db, user_id):
        bcs._BPLUS_DAVKY.set([
            {"zbytek_u": matched, "bolus_suggestion_id": sid, "pizza_label": None},
        ])
        return matched, [{"dose_amount_u": 6.0, "remaining_u": matched,
                          "timestamp": "2026-10-02T10:00:00+00:00",
                          "minutes_ago": 120}]
    return _fake


async def _suggest(db):
    return await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )


async def test_bplus_nanecisto_nemeni_navrh_2026_10_02(monkeypatch):
    """Golden #1 (5,5 U) s aktivním inzulinem z oběda: návrh i celá odpověď
    jsou s výpočtem B+ i bez něj STEJNÉ; B+ se jen uloží (6,5 U)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _atribuce())

    db_s = _midi_db(s_bplus_dotazem=True)
    r_s = await _suggest(db_s)

    async def _vypnuto(*a, **k):
        return None
    with monkeypatch.context() as m:
        m.setattr(bcs, "_bplus_nanecisto", _vypnuto)
        db_bez = _midi_db(s_bplus_dotazem=False)
        r_bez = await _suggest(db_bez)

    assert r_s == r_bez                       # celá odpověď bit po bitu
    assert r_s["suggested_dose"] == 5.5
    assert r_s["breakdown"]["iob_adjustment"] == -1.5
    s, b = db_s.added[0], db_bez.added[0]
    assert s.suggested_dose == b.suggested_dose == 5.5
    assert s.iob_adjustment == b.iob_adjustment == -1.5
    # B+: korekce 1,0 smí zmenšit jen IOB z jídla ⇒ 6,0 + 1,0 − 1,0 = 6,0
    assert (s.davka_bplus, s.iob_jidlo_pouzity, s.iob_korekce_pouzity) == (
        6.0, 1.5, 0.0)
    assert b.davka_bplus is None
    assert db_s.remaining == 0 and db_bez.remaining == 0


async def test_bplus_golden_bez_inzulinu_k_jidlu_je_dnesni_davka_2026_10_02(
        monkeypatch):
    """Zlatý návrh #1 beze změny FakeDb (sonda vrací 0): B+ = dnešní dávka,
    žádný dotaz navíc."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = FakeDb([
        FakeResult(scalar=0), FakeResult(scalars_all=[_proto(6.0)] * 5),
        FakeResult(fetchone=_profile_row()), FakeResult(scalar=0),
        FakeResult(scalars_all=[]), FakeResult(scalar=0),
        FakeResult(scalars_all=[]),
    ])
    r = await _suggest(db)
    s = db.added[0]
    assert r["suggested_dose"] == s.suggested_dose == s.davka_bplus == 5.5
    assert (s.iob_jidlo_pouzity, s.iob_korekce_pouzity) == (0.0, 1.5)
    assert (s.isf_used, s.target_used) == (2.0, 6.0)   # B3
    assert db.remaining == 0


async def test_bplus_chyba_nesmi_shodit_navrh_2026_10_02(monkeypatch):
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _atribuce())

    def _boom(*a, **k):
        raise RuntimeError("B+ selhal")
    monkeypatch.setattr(hr, "bplus_iob_adj", _boom)
    db = _midi_db(s_bplus_dotazem=True)
    r = await _suggest(db)
    assert r["suggested_dose"] == 5.5
    assert db.added[0].suggested_dose == 5.5
    assert db.added[0].davka_bplus is None


async def test_bplus_hypo_blok_null_2026_10_02(monkeypatch):
    """A11: v hypo bloku se B+ nepočítá (NULL)."""
    db = FakeDb([])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=3.5, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
    )
    assert r["suggested_dose"] == 0
    s = db.added[0]
    assert s.davka_bplus is None and s.iob_jidlo_pouzity is None
    assert s.isf_used is None and s.midi_avg_new is None


def test_bplus_model_ma_sloupce_2026_10_02():
    from models.bolus_suggestion import BolusSuggestion

    for c in ("davka_bplus", "iob_jidlo_pouzity", "iob_korekce_pouzity"):
        assert BolusSuggestion.__table__.c[c].nullable is True
