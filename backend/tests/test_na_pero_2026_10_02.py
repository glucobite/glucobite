"""⭐ B6 (medicínský audit 2026-10, M-014): karta dávky „Na pero".

„Dnes spadne → po opravě projde": modul ``services.na_pero``, pole
``na_pero`` v ``/suggest``, ``SuggestRequest.pen_step_u``, sloupce
``bolus_suggestions.pen_dose_u`` / ``user_pen_configs.dose_step_u`` ani
migrace 0099 před B6 neexistovaly.

🔒 Návrh dávky se NEMĚNÍ ani o setinu (NOC-OTAZKY A13): „Na pero" je jen
ZOBRAZENÍ vedle přesného čísla. Golden testy běží beze změny.
"""
from __future__ import annotations

import asyncio
import copy
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from services import na_pero as np_
from tests.test_bolus_golden import (  # noqa: F401 — fixtures + FakeDb
    FakeDb,
    FakeResult,
    _fresh_cgm_ts,
    _no_pizza,
    _profile_row,
    _server_iob,
    bez_vypocteneho_isf,
    setup_schema,
)


# ── 6 případů z runbooku B6 („Testy") ───────────────────────────────────────

def test_runbook_5_2_na_5_2026_10_02():
    r = np_.na_pero(5.2, 1.0, cgm=8.0, trend="stable", iob=0.0, isf=1.0)
    assert (r["stav"], r["davka_u"], r["dolu"]) == ("davka", 5.0, False)
    assert r["text"] == "Na pero: 5 U"
    assert r["poznamka"] is None


def test_runbook_5_6_na_6_2026_10_02():
    r = np_.na_pero(5.6, 1.0, cgm=8.0, trend="stable", iob=0.0, isf=1.0)
    assert (r["davka_u"], r["dolu"]) == (6.0, False)


def test_runbook_5_6_pri_cgm_5_8_dolu_na_5_2026_10_02():
    r = np_.na_pero(5.6, 1.0, cgm=5.8, trend="stable", iob=0.0, isf=1.0)
    assert (r["davka_u"], r["dolu"], r["duvody"]) == (5.0, True, ["cgm_pod_6"])
    assert r["poznamka"] == "zaokrouhleno dolů — glykémie pod 6,0"


def test_runbook_0_4_na_0_2026_10_02():
    r = np_.na_pero(0.4, 1.0, cgm=8.0)
    assert (r["stav"], r["davka_u"]) == ("nula", 0.0)
    assert r["text"] == "Na pero: 0 U — další inzulin není potřeba."


def test_runbook_0_7_mene_nez_1_u_2026_10_02():
    r = np_.na_pero(0.7, 1.0, cgm=8.0)
    assert r["stav"] == "mene_nez_krok"
    assert r["davka_u"] is None          # číslo na pero se vědomě neukazuje
    assert r["text"].startswith("Méně než 1 U")
    assert "pero dá nejméně 1 U" in r["text"]
    assert "klidně 0" in r["text"]


def test_runbook_krok_0_5_z_5_3_na_5_5_2026_10_02():
    r = np_.na_pero(5.3, 0.5, cgm=8.0)
    assert r["davka_u"] == 5.5
    assert r["text"] == "Na pero: 5,5 U"
    assert r["krok_u"] == 0.5


# ── další hranice ───────────────────────────────────────────────────────────

def test_polovina_nahoru_a_presny_nasobek_2026_10_02():
    assert np_.na_pero(5.5, 1.0, cgm=8.0)["davka_u"] == 6.0   # ⛔ ne bankéřsky 6/4
    assert np_.na_pero(4.5, 1.0, cgm=8.0)["davka_u"] == 5.0
    assert np_.na_pero(1.0, 1.0, cgm=8.0)["davka_u"] == 1.0
    assert np_.na_pero(0.5, 1.0, cgm=8.0)["stav"] == "mene_nez_krok"
    assert np_.na_pero(0.99, 1.0, cgm=8.0)["stav"] == "mene_nez_krok"
    # krok 0,5: 0,5 už je krok ⇒ normální zaokrouhlení
    assert np_.na_pero(0.5, 0.5, cgm=8.0)["davka_u"] == 0.5
    assert np_.na_pero(0.7, 0.5, cgm=8.0)["davka_u"] == 0.5
    assert np_.na_pero(0.49, 0.5, cgm=8.0)["stav"] == "nula"


def test_dolu_klesa_trendem_i_rychlosti_2026_10_02():
    for trend in ("falling", "fallingFast", "falling_fast"):
        r = np_.na_pero(5.6, 1.0, cgm=8.0, trend=trend)
        assert (r["davka_u"], r["duvody"]) == (5.0, ["klesa"]), trend
    r = np_.na_pero(5.6, 1.0, cgm=8.0, trend="stable", rychlost=-0.04)
    assert r["davka_u"] == 5.0
    assert r["poznamka"] == "zaokrouhleno dolů — glykémie klesá"
    # −0,03 přesně ⇒ ne (podmínka je „< −0,03")
    assert np_.na_pero(5.6, 1.0, cgm=8.0, rychlost=-0.03)["davka_u"] == 6.0


def test_dolu_aktivni_inzulin_krat_isf_nad_3_2026_10_02():
    # 1,5 U × ISF 2,0 = 3,0 ⇒ NE (podmínka je „> 3")
    assert np_.na_pero(5.6, 1.0, cgm=8.0, iob=1.5, isf=2.0)["davka_u"] == 6.0
    r = np_.na_pero(5.6, 1.0, cgm=8.0, iob=1.6, isf=2.0)
    assert (r["davka_u"], r["duvody"]) == (5.0, ["aktivni_inzulin"])
    # chybějící ISF / IOB ⇒ podmínka neplatí (nevíme ⇒ nejbližší)
    assert np_.na_pero(5.6, 1.0, cgm=8.0, iob=4.0, isf=None)["davka_u"] == 6.0


def test_vice_duvodu_a_dolu_bez_zmeny_cisla_2026_10_02():
    r = np_.na_pero(5.6, 1.0, cgm=5.0, trend="falling", iob=2.0, isf=2.0)
    assert r["duvody"] == ["cgm_pod_6", "klesa", "aktivni_inzulin"]
    assert r["poznamka"] == ("zaokrouhleno dolů — glykémie pod 6,0, glykémie "
                             "klesá, ještě hodně působí aktivní inzulin")
    # přesný násobek ⇒ důvody se zjistí, ale „zaokrouhleno dolů" se nepíše
    r2 = np_.na_pero(5.0, 1.0, cgm=5.0)
    assert (r2["davka_u"], r2["dolu"], r2["poznamka"]) == (5.0, False, None)


def test_neplatny_vstup_bez_radku_2026_10_02():
    for x in (None, float("nan"), float("inf"), -0.1, "5"):
        assert np_.na_pero(x, 1.0) is None
    # neplatný krok ⇒ výchozí 1,0
    assert np_.na_pero(5.3, None)["krok_u"] == 1.0
    assert np_.na_pero(5.3, 0)["krok_u"] == 1.0
    assert np_.na_pero(5.3, float("nan"))["krok_u"] == 1.0


def test_anglicke_texty_2026_10_02():
    r = np_.na_pero(5.3, 0.5, cgm=5.5, locale="en")
    assert r["text"] == "On the pen: 5 U"
    assert r["poznamka"] == "rounded down — glucose below 6.0"
    assert np_.na_pero(0.7, 1.0, locale="en")["text"].startswith("Less than 1 U")


# ── pole pro /suggest: návrh se ⛔ nemění ───────────────────────────────────

def _navrh(**kw):
    n = {
        "suggestion_id": 42, "suggested_dose": 5.6, "primary_source": "midi",
        "midi_suggestion": {"dose": 5.6, "confidence": "high"},
        "icr_suggestion": {"dose": 4.3, "icr": 10.0},
        "breakdown": {"iob_total": 0.0, "isf": 1.0, "correction": 1.0},
        "iob_strop": None,
    }
    n.update(kw)
    return n


def test_pole_pro_navrh_nemeni_navrh_2026_10_02():
    navrh = _navrh()
    puvodni = json.dumps(navrh, sort_keys=True)
    p = np_.na_pero_pro_navrh(navrh, krok=None, cgm=8.0, trend="stable",
                              rychlost=0.0, locale="cs")
    assert json.dumps(navrh, sort_keys=True) == puvodni
    assert navrh["suggested_dose"] == 5.6
    assert p["krok_u"] == 1.0 and p["krok_z_pozadavku"] is False
    assert p["navrh"]["davka_u"] == 6.0
    assert p["z_historie"]["davka_u"] == 6.0
    assert p["z_gramu"]["davka_u"] == 4.0
    assert np_.pen_dose_u_k_ulozeni(p) == 6.0


def test_pole_pro_navrh_kdy_se_neukaze_2026_10_02():
    kw = dict(krok=1.0, cgm=8.0, trend="stable", rychlost=0.0, locale="cs")
    assert np_.na_pero_pro_navrh(_navrh(eat_carbs_instead=True), **kw) is None
    assert np_.na_pero_pro_navrh(_navrh(iob_authority_uncertain=True), **kw) is None
    # „0 U na stropu" (O30 A) ⇒ hlavní řádek ne, záložky ano
    p = np_.na_pero_pro_navrh(
        _navrh(suggested_dose=0.0, iob_strop={"na_strope": True}), **kw)
    assert p["navrh"] is None and np_.pen_dose_u_k_ulozeni(p) is None
    assert p["z_gramu"]["davka_u"] == 4.0
    # „méně než krok" ⇒ do DB nic (NULL, ⛔ ne tichá 0)
    p2 = np_.na_pero_pro_navrh(_navrh(suggested_dose=0.7), **kw)
    assert p2["navrh"]["stav"] == "mene_nez_krok"
    assert np_.pen_dose_u_k_ulozeni(p2) is None
    assert np_.pen_dose_u_k_ulozeni(None) is None


# ── golden #1 přes suggest_dose: číslo bit po bitu stejné ──────────────────

def _midi_db():
    proto = [SimpleNamespace(actions=[{"type": "bolus", "amount": 6.0,
                                       "linked_to": "this_meal"}])] * 5
    return FakeDb([
        FakeResult(scalar=0),                       # mixed insulin
        FakeResult(scalars_all=proto),              # protokoly
        FakeResult(fetchone=_profile_row()),        # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                       # matched IOB probe
        FakeResult(scalars_all=[]),                 # TDD
        FakeResult(scalar=0),                       # G10
        FakeResult(scalars_all=[]),                 # historie
    ])


async def test_na_pero_nemeni_suggested_dose_golden_2026_10_02(monkeypatch):
    """Golden #1 (5,5 U, IOB 1,5 × ISF 2,0 = 3,0 ⇒ ne dolů): na pero 6 U
    (krok 1) / 5,5 U (krok 0,5); odpověď návrhu beze změny."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    db = _midi_db()
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    pred = copy.deepcopy(r)
    p1 = np_.na_pero_pro_navrh(r, krok=1.0, cgm=8.0, trend="stable",
                               rychlost=0.0, locale="cs")
    p05 = np_.na_pero_pro_navrh(r, krok=0.5, cgm=8.0, trend="stable",
                                rychlost=0.0, locale="cs")
    assert r == pred
    assert r["suggested_dose"] == 5.5
    assert db.added[0].suggested_dose == 5.5
    assert p1["navrh"]["davka_u"] == 6.0
    assert p05["navrh"]["davka_u"] == 5.5
    # stejný návrh při klesající glykémii ⇒ na pero dolů, návrh pořád 5,5
    p_dolu = np_.na_pero_pro_navrh(r, krok=1.0, cgm=8.0, trend="falling",
                                   rychlost=-0.05, locale="cs")
    assert p_dolu["navrh"]["davka_u"] == 5.0
    assert r == pred


# ── router /suggest: pole + uložení pen_dose_u, návrh beze změny ───────────

class _Res:
    def __init__(self, v=None):
        self._v = v

    def scalar_one_or_none(self):
        return self._v

    def fetchone(self):
        return None


class _RouterDb:
    def __init__(self):
        self.dotazy = []
        self.commity = 0

    async def execute(self, q):
        self.dotazy.append(q)
        return _Res(None)

    async def commit(self):
        self.commity += 1

    async def rollback(self):
        pass


def test_router_prida_na_pero_a_ulozi_pen_dose_2026_10_02(monkeypatch):
    from routers import bolus_calculator as rb

    vraceno = _navrh(suggested_dose=5.3)
    vraceno["midi_suggestion"] = {"dose": 5.3}
    otisk = json.dumps(vraceno, sort_keys=True)

    async def _fake_suggest(**kw):
        return copy.deepcopy(vraceno)

    async def _fake_upoz(*a, **k):
        return []

    monkeypatch.setattr(rb.bolus_calculator_service, "suggest_dose", _fake_suggest)
    monkeypatch.setattr(rb.upozorneni_korekce, "upozorneni_pro_navrh", _fake_upoz)
    db = _RouterDb()
    body = rb.SuggestRequest(meal_id=0, current_cgm=8.0, pen_step_u=0.5)
    out = asyncio.run(rb.suggest(
        body=body, request=SimpleNamespace(headers={}), db=db,
        current_user=SimpleNamespace(id=7)))
    assert out["suggested_dose"] == 5.3                    # 🔒 beze změny
    assert out["na_pero"]["krok_u"] == 0.5
    assert out["na_pero"]["navrh"]["davka_u"] == 5.5
    # UPDATE bolus_suggestions SET pen_dose_u … jen pro svůj návrh a uživatele
    upd = [q for q in db.dotazy if "UPDATE bolus_suggestions" in str(q)]
    assert len(upd) == 1
    c = upd[0].compile()
    assert "pen_dose_u" in str(c)
    assert 5.5 in c.params.values() and 42 in c.params.values()
    assert 7 in c.params.values()
    # návrh (bez nových polí) se ani o setinu nezměnil
    # 🟡 U2-1 C (7. 10. 2026): router přidává i nové informativní pole
    # `historie_nabidka` (jen počty, po návrhu) ⇒ odebere se stejně jako
    # ostatní nová pole; záporná kontrola: pole tam opravdu je, bez meal_id
    # nečte DB a zbytek odpovědi musí dál sedět bajt po bajtu.
    assert out["historie_nabidka"]["meal_id_chybi"] is True
    # 🟡 U12 / K-U12-1 (18. 10. 2026): router 1.41.0 přidává i aditivní
    # `meal_not_found` (K-U11-2, R2 B; jídlo nalezeno / meal_id 0 ⇒ False)
    # ⇒ odebere se stejně jako ostatní nová pole, zbytek dál bajt po bajtu.
    assert out["meal_not_found"] is False
    for k in ("na_pero", "upozorneni_korekce", "generated_at", "expires_at",
              "historie_nabidka", "meal_not_found"):
        out.pop(k)
    assert json.dumps(out, sort_keys=True) == otisk


def test_router_chyba_na_pero_nesmi_shodit_navrh_2026_10_02(monkeypatch):
    from routers import bolus_calculator as rb

    async def _fake_suggest(**kw):
        return _navrh()

    async def _fake_upoz(*a, **k):
        return []

    def _boom(*a, **k):
        raise RuntimeError("na pero selhalo")

    monkeypatch.setattr(rb.bolus_calculator_service, "suggest_dose", _fake_suggest)
    monkeypatch.setattr(rb.upozorneni_korekce, "upozorneni_pro_navrh", _fake_upoz)
    monkeypatch.setattr(rb.na_pero, "na_pero_pro_navrh", _boom)
    db = _RouterDb()
    out = asyncio.run(rb.suggest(
        body=rb.SuggestRequest(meal_id=0, current_cgm=8.0), request=SimpleNamespace(headers={}),
        db=db, current_user=SimpleNamespace(id=7)))
    assert out["suggested_dose"] == 5.6
    assert out["na_pero"] is None
    assert not [q for q in db.dotazy if "UPDATE" in str(q)]


def test_suggest_request_pen_step_2026_10_02():
    from pydantic import ValidationError

    from routers.bolus_calculator import SuggestRequest

    assert SuggestRequest(meal_id=1, current_cgm=8.0).pen_step_u is None
    assert SuggestRequest(meal_id=1, current_cgm=8.0, pen_step_u=0.5).pen_step_u == 0.5
    for spatne in (0, -1, 10, float("nan")):
        with pytest.raises(ValidationError):
            SuggestRequest(meal_id=1, current_cgm=8.0, pen_step_u=spatne)


# ── model + migrace ────────────────────────────────────────────────────────

def test_sloupce_a_migrace_0099_2026_10_02():
    from models.bolus_suggestion import BolusSuggestion
    from models.user_pen_config import UserPenConfig

    assert BolusSuggestion.__table__.columns["pen_dose_u"].nullable is True
    assert UserPenConfig.__table__.columns["dose_step_u"].nullable is True
    cesta = (Path(__file__).resolve().parents[1] / "migrations" / "versions"
             / "0099_na_pero.py")
    spec = importlib.util.spec_from_file_location("m0099", cesta)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0099", "0098")
    assert {(t, s) for t, s, *_ in m._SLOUPCE} == {
        ("bolus_suggestions", "pen_dose_u"), ("user_pen_configs", "dose_step_u")}


def test_zaloha_per_stary_klient_krok_neprepise_2026_10_02():
    from routers.pen_configs import PenConfigIn

    stary = PenConfigIn(pen_id="X1")
    assert "dose_step_u" not in stary.model_fields_set
    novy = PenConfigIn(pen_id="X1", dose_step_u=0.5)
    assert "dose_step_u" in novy.model_fields_set and novy.dose_step_u == 0.5
