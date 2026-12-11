"""⭐ B3 (medicínský audit 2026-10, M-003 + M-004): rozpad dávky v historii
jídel a nový základ „Z historie" NANEČISTO.

„Z historie" bere průměr CELÝCH prvních dávek ⇒ dvojí korekce (M-003)
a dvojí odečet aktivního inzulinu (M-004). B3 u protokolu ukládá rozpad
(jídlo / korekce / IOB / trend) a u návrhu nový základ ``midi_avg_new``
(medián části „jídlo"). ⛔ Návrh dávky se NEMĚNÍ (B4 až po souhlasu).

„Dnes spadne → po opravě projde": modul ``services.historie_rozpad``,
sloupce ``meal_part_u`` / ``midi_avg_new`` ani migrace 0098 před B3
neexistovaly. Bez DB (FakeDb ze zlaté sady + čisté funkce); ``build_protocol``
s rozpadem nad skutečnou DB poběží až na serveru (stávající testy
``test_prestavba_historie_2026_09_2x.py`` a spol.). Čísla jsou modelová.
"""
from __future__ import annotations

import importlib.util
import statistics as st
from datetime import datetime, timezone
from pathlib import Path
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
    _server_iob,
    bez_vypocteneho_isf,
    setup_schema,
)


# ── rozpad_davky ────────────────────────────────────────────────────────────

def test_rozpad_iob_pripad_m004_2026_10_02():
    """Den 2: CGM 5,0, IOB 1,0, dávka 2,5 (ISF 1,0, cíl 5,5) ⇒ jídlo 4,0."""
    r = hr.rozpad_davky(davka=2.5, cgm_before=5.0, iob_before=1.0,
                        isf=1.0, cil=5.5)
    assert r["meal_part_u"] == 4.0
    assert r["correction_part_u"] == -0.5
    assert r["iob_part_u"] == 1.0
    assert r["split_source"] == "dopocet"
    assert (r["split_isf"], r["split_target"]) == (1.0, 5.5)


def test_rozpad_zaokrouhleni_pera_jde_do_jidla_2026_10_02():
    """Návrh 5,2 (korekce 1,2), píchnuto 5 U ⇒ jídlo 3,8."""
    snimek = SimpleNamespace(correction_dose=1.2, trend_adjustment=0.0,
                             iob_adjustment=0.0, isf_used=1.0, target_used=5.8)
    r = hr.rozpad_davky(davka=5.0, snimek=snimek)
    assert r["meal_part_u"] == 3.8
    assert r["split_source"] == "navrh"
    # IOB ze snímku: iob_adjustment −1,0 ⇒ uloží se kladně 1,0 a jídlo +1,0
    snimek.iob_adjustment = -1.0
    assert hr.rozpad_davky(davka=5.0, snimek=snimek)["iob_part_u"] == 1.0
    assert hr.rozpad_davky(davka=5.0, snimek=snimek)["meal_part_u"] == 4.8


def test_rozpad_chybejici_cgm_a_isf_2026_10_02():
    r = hr.rozpad_davky(davka=4.0, cgm_before=None, iob_before=None,
                        isf=1.0, cil=5.8)
    assert r["split_source"] == "dopocet_bez_cgm"
    assert (r["meal_part_u"], r["correction_part_u"], r["iob_part_u"]) == (
        4.0, 0.0, 0.0)
    r2 = hr.rozpad_davky(davka=4.0, cgm_before=9.0, isf=None, cil=5.8)
    assert r2["split_source"] == "dopocet_bez_isf"
    assert r2["meal_part_u"] == 4.0
    assert len("dopocet_bez_cgm") <= 16 and len("dopocet_bez_isf") <= 16


def test_rozpad_trend_jako_kalkulacka_2026_10_02():
    assert hr.trend_jako_kalkulacka("falling", -0.06) == -0.5
    assert hr.trend_jako_kalkulacka("falling", -0.04) == 0.0
    assert hr.trend_jako_kalkulacka("rising", 0.06) == 0.5
    assert hr.trend_jako_kalkulacka("stable", 0.2) == 0.0
    assert hr.trend_jako_kalkulacka("rising", None) == 0.0
    r = hr.rozpad_davky(davka=5.0, cgm_before=5.8, cgm_trend="rising",
                        cgm_trend_rate=0.08, isf=1.0, cil=5.8)
    assert (r["trend_part_u"], r["meal_part_u"]) == (0.5, 4.5)


def _posloupnost(zaklad_z_rozpadu: bool):
    """`podklady/vypocty/diskuse_m003_sekvence.py` (8 dní): jídlo potřebuje
    4,0 U, ISF 1,0, cíl 5,8; uživatel píchne přesně návrh. Vrací (celé
    dávky, protokoly s rozpadem)."""
    need, isf, cil = 4.0, 1.0, 5.8
    hist = [4.0, 4.0, 4.0]
    protokoly = [SimpleNamespace(actions=[{"type": "bolus", "amount": 4.0,
                                           "linked_to": "this_meal"}],
                                 meal_part_u=4.0) for _ in range(3)]
    for start in [7.3, 5.8, 7.8, 5.0, 6.8, 5.8, 7.5, 5.8]:
        zaklad = (hr.novy_zaklad_nanecisto(protokoly, None)["zaklad_u"]
                  if zaklad_z_rozpadu else st.mean(hist[-30:]))
        kor = round((start - cil) / isf, 1)
        navrh = round(zaklad + kor, 1)
        spravne = round(need + kor, 1)
        konec = round(cil - (navrh - spravne) * isf, 1)
        if start <= 7.8 and konec >= 4.5:
            hist.append(navrh)
            r = hr.rozpad_davky(davka=navrh, cgm_before=start, isf=isf, cil=cil)
            protokoly.append(SimpleNamespace(
                actions=[{"type": "bolus", "amount": navrh,
                          "linked_to": "this_meal"}],
                meal_part_u=r["meal_part_u"]))
    return hist, protokoly


def test_rozpad_modelova_posloupnost_8_dni_2026_10_02():
    """Dnes (průměr celých dávek) se základ nafoukne na 4,89 U. Nanečisto
    (dávky pořád podle dnešního průměru) dá medián části „jídlo" 4,4 U —
    korekce z historie už v něm není, zbývá jen „sněhová koule" z dávek,
    které dnešní nafouknutý základ už obsahovaly. Kdyby návrh počítal
    z nového základu (B4, 🟡 po souhlasu), zůstane v cíli 4,0 U."""
    hist, protokoly = _posloupnost(zaklad_z_rozpadu=False)
    assert round(st.mean(hist), 2) == 4.89                 # dnes: nafouknuto
    novy = hr.novy_zaklad_nanecisto(protokoly, None)
    assert novy["zaklad_u"] == 4.4 and novy["vyrazeno"] == 0
    _hist_b4, protokoly_b4 = _posloupnost(zaklad_z_rozpadu=True)
    assert hr.novy_zaklad_nanecisto(protokoly_b4, None)["zaklad_u"] == 4.0


# ── novy_zaklad_nanecisto ──────────────────────────────────────────────────

def _p(cast, porce=None):
    akce = [{"type": "bolus", "amount": 9.9, "linked_to": "this_meal"}]
    if porce is not None:
        akce.append({"type": "meal", "portions": porce})
    return SimpleNamespace(actions=akce, meal_part_u=cast)


def test_novy_zaklad_vyrazeni_a_porce_2026_10_02():
    # medián všech částí [−1, 4, 4, 5, 40] = 4 ⇒ vyřadit −1 (≤ 0) a 40 (> 12)
    r = hr.novy_zaklad_nanecisto([_p(-1.0), _p(4.0), _p(4.0), _p(5.0), _p(40.0)], None)
    assert (r["zaklad_u"], r["pocet"], r["vyrazeno"]) == (4.0, 3, 2)
    # přepočet na katalogovou porci: 6 U při 300 g, katalog 150 g ⇒ 3 U
    r2 = hr.novy_zaklad_nanecisto([_p(6.0, 300), _p(3.0, 150)], 150)
    assert r2["zaklad_u"] == 3.0
    # bez rozpadu (přestavba neběžela) ⇒ None + počet
    r3 = hr.novy_zaklad_nanecisto([_p(None), _p(None)], None)
    assert r3 is None
    r4 = hr.novy_zaklad_nanecisto([_p(None), _p(2.0)], None)
    assert (r4["zaklad_u"], r4["bez_rozpadu"]) == (2.0, 1)
    # protokoly zlaté sady (SimpleNamespace bez pole) ⇒ None, žádná chyba
    assert hr.novy_zaklad_nanecisto([SimpleNamespace(actions=[])], None) is None


# ── suggest_dose: návrh bit po bitu stejný ─────────────────────────────────

def _midi_db(protokoly):
    return FakeDb([
        FakeResult(scalar=0),                       # mixed insulin
        FakeResult(scalars_all=protokoly),          # protokoly
        FakeResult(fetchone=_profile_row()),        # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                       # matched IOB probe
        FakeResult(scalars_all=[]),                 # TDD
        FakeResult(scalar=0),                       # G10
        FakeResult(scalars_all=[]),                 # historie
    ])


def _proto_s_rozpadem(amount, cast):
    return SimpleNamespace(
        actions=[{"type": "bolus", "amount": amount, "linked_to": "this_meal"}],
        meal_part_u=cast)


async def _suggest(db, portions=1.0):
    return await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=portions,
        current_cgm=8.0, current_iob=1.5,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )


async def test_b3_nanecisto_nemeni_navrh_2026_10_02(monkeypatch):
    """Golden #1 (5,5 U): s rozpadem v protokolech i bez něj je návrh
    i celá odpověď stejná — liší se JEN informační `historie_novy_zaklad`."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))
    stare = [SimpleNamespace(actions=[{"type": "bolus", "amount": 6.0,
                                       "linked_to": "this_meal"}])] * 5
    nove = [_proto_s_rozpadem(6.0, c) for c in (5.0, 5.0, 5.5, 4.5, 5.0)]
    db_a, db_b = _midi_db(stare), _midi_db(nove)
    r_a, r_b = await _suggest(db_a), await _suggest(db_b)
    assert r_a["breakdown"].pop("historie_novy_zaklad") is None
    nz = r_b["breakdown"].pop("historie_novy_zaklad")
    assert r_a == r_b
    assert r_b["suggested_dose"] == 5.5 and r_b["midi_avg"] == 6.0
    assert nz == {"zaklad_u": 5.0, "pocet": 5, "vyrazeno": 0, "bez_rozpadu": 0,
                  "davka_jidlo_u": 5.0, "nanecisto": True}
    assert db_a.added[0].suggested_dose == db_b.added[0].suggested_dose == 5.5
    assert db_a.added[0].midi_avg_new is None
    assert db_b.added[0].midi_avg_new == 5.0
    assert db_b.added[0].midi_avg == db_a.added[0].midi_avg
    assert db_a.remaining == 0 and db_b.remaining == 0


async def test_b3_chyba_noveho_zakladu_nesmi_shodit_navrh_2026_10_02(monkeypatch):
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(1.5))

    def _boom(*a, **k):
        raise RuntimeError("rozpad selhal")
    monkeypatch.setattr(hr, "novy_zaklad_nanecisto", _boom)
    db = _midi_db([_proto_s_rozpadem(6.0, 5.0)] * 5)
    r = await _suggest(db)
    assert r["suggested_dose"] == 5.5
    assert r["breakdown"]["historie_novy_zaklad"] is None
    assert db.added[0].midi_avg_new is None


# ── rozpad_pro_protokol (A navázaný návrh / B dopočet) ─────────────────────

class _Res:
    def __init__(self, obj):
        self._obj = obj

    def scalars(self):
        return SimpleNamespace(first=lambda: self._obj)


class _DbSnimek:
    def __init__(self, snimek):
        self._snimek = snimek
        self.dotazu = 0

    async def execute(self, *a, **k):
        self.dotazu += 1
        return _Res(self._snimek)


async def test_rozpad_pro_protokol_navrh_a_dopocet_2026_10_02(monkeypatch):
    ts = datetime(2026, 10, 1, 7, 0, tzinfo=timezone.utc)
    davka = SimpleNamespace(amount=5.0, bolus_suggestion_id=11, timestamp=ts)
    snimek = SimpleNamespace(correction_dose=1.2, trend_adjustment=0.0,
                             iob_adjustment=0.0, isf_used=1.0, target_used=5.8)
    r = await mps.rozpad_pro_protokol(
        _DbSnimek(snimek), 1, prvni_davka=davka, cgm_before=7.0,
        iob_before=0.0, cgm_trend=None, cgm_trend_rate=None)
    assert (r["split_source"], r["meal_part_u"]) == ("navrh", 3.8)

    volano = {}

    async def _korekce(db, user_id, *, locale=None, now=None, current_cgm=None):
        volano["now"] = now
        return 5.5, 1.0, None, "manual", {}
    monkeypatch.setattr(bcs, "_vyber_korekce", _korekce)
    rucni = SimpleNamespace(amount=2.5, bolus_suggestion_id=None, timestamp=ts)
    r2 = await mps.rozpad_pro_protokol(
        _DbSnimek(None), 1, prvni_davka=rucni, cgm_before=5.0,
        iob_before=1.0, cgm_trend="stable", cgm_trend_rate=0.0)
    assert (r2["split_source"], r2["meal_part_u"]) == ("dopocet", 4.0)
    assert volano["now"] == ts                  # ISF k času DÁVKY

    assert await mps.rozpad_pro_protokol(
        _DbSnimek(None), 1, prvni_davka=None, cgm_before=5.0,
        iob_before=None, cgm_trend=None, cgm_trend_rate=None) is None


def test_nastav_rozpad_none_vycisti_pole_2026_10_02():
    p = SimpleNamespace(**{k: 1.0 for k in mps.ROZPAD_SLOUPCE})
    mps.nastav_rozpad(p, None)
    assert all(getattr(p, k) is None for k in mps.ROZPAD_SLOUPCE)


# ── migrace, model, skript ─────────────────────────────────────────────────

def test_b3_migrace_0098_navazuje_na_0097_a_je_aditivni_2026_10_02():
    p = (Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0098_rozpad_davky_jidla.py")
    spec = importlib.util.spec_from_file_location("m0098", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    assert (m.revision, m.down_revision) == ("0098", "0097")
    sloupce = {(t, c) for t, c, _typ, _k in m._SLOUPCE}
    for c in ("isf_used", "target_used", "midi_avg_new", "davka_bplus",
              "iob_jidlo_pouzity", "iob_korekce_pouzity", "kdy_pichnout_kod",
              "kdy_pichnout_min", "kontext_aktivity"):
        assert ("bolus_suggestions", c) in sloupce
    for c in mps.ROZPAD_SLOUPCE + ("prvni_davka_offset_min", "kontext_aktivity"):
        assert ("meal_protocols", c) in sloupce
    src = p.read_text(encoding="utf-8")
    assert "nullable=True" in src and src.count("drop_column") == 1
    assert "server_default" not in src


def test_b3_model_ma_sloupce_2026_10_02():
    from models.bolus_suggestion import BolusSuggestion
    from models.meal_protocol import MealProtocol

    for c in ("isf_used", "target_used", "midi_avg_new"):
        assert BolusSuggestion.__table__.c[c].nullable is True
    for c in mps.ROZPAD_SLOUPCE:
        assert MealProtocol.__table__.c[c].nullable is True
    assert MealProtocol.__table__.c.split_source.type.length == 16


def test_b3_skript_vychozi_nanecisto_a_souhrn_2026_10_02():
    from scripts import prestavba_rozpadu_historie as sk

    assert sk.main(["--apply", "--dry-run"]) == 2      # vylučují se, bez DB
    s = sk.souhrn_jidla([_proto_s_rozpadem(6.0, 5.0), _proto_s_rozpadem(5.0, 4.0),
                         _proto_s_rozpadem(7.0, 6.0)], None)
    assert s == {"pocet": 3, "prumer_dnes": 6.0, "novy_median": 5.0,
                 "vyrazeno": 0, "bez_rozpadu": 0}


@pytest.mark.parametrize("bez", [None, "x"])
def test_rozpad_davka_chybi_vyhodi_2026_10_02(bez):
    with pytest.raises(ValueError):
        hr.rozpad_davky(davka=bez)
