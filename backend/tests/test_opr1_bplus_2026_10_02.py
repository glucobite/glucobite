"""⭐ OPR-1 body 4, 10, 11, 12 (kontrola noční větve 2. 10. 2026) — B+ NANEČISTO.

Zadání: ``docs/audit-overeni-2026-10-02/PROMPT-OPRAVY-PRO-AGENTA.md`` (Zadání
OPR-1), nálezy NOC-B30-01 … NOC-B30-04 v ``VYSLEDKY.md``. Runbook B30.1.

* bod 4 (NOC-B30-01): B+ se spočítá a uloží i u VÝZVY K JÍDLU (situace 4
  runbooku), odpověď výzvy zůstane bit po bitu stejná; NULL jen hypo blok G3.
* bod 10 (NOC-B30-02): dávky k PRÁVĚ počítanému jídlu = ``IOB_korekce``.
* bod 11 (NOC-B30-03): B+ nikdy neodečte víc než dnešní ``−round(IOB, 1)``.
* bod 12 (NOC-B30-04): snímek návrhu s 0 U ⇒ podíl jídla 0 (B+) a dopočet (B3).

„Dnes spadne → po opravě projde": na HEAD e93cb870 ukládá výzva k jídlu
``davka_bplus`` NULL, druhý výpočet E1 dá B+ 4,0, ``bplus_iob_adj`` odečte
o 0,1 víc a snímek 0 U dá podíl 1,0. ⛔ Návrh dávky se nemění ani o setinu.
Čísla jsou modelová (runbook B30.1: ISF 1,0, cíl 5,8), ne doporučení dávky.
"""
from __future__ import annotations

import random
from datetime import datetime, timezone
from types import SimpleNamespace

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


class _FakeDbSeSavepointem(FakeDb):
    def begin_nested(self):
        return _Nested()


def _snimek(suggested, korekce=0.0, trend=0.0, iob_adj=0.0, meal_id=None):
    return {"suggested_dose": suggested, "correction_dose": korekce,
            "trend_adjustment": trend, "iob_adjustment": iob_adj,
            "meal_id": meal_id}


def _atribuce(zbytek, sid=42, meal_event_id=None):
    async def _fake(db, user_id):
        bcs._BPLUS_DAVKY.set([{
            "zbytek_u": zbytek, "bolus_suggestion_id": sid,
            "pizza_label": None, "meal_event_id": meal_event_id,
        }])
        return zbytek, [{"dose_amount_u": 6.0, "remaining_u": zbytek,
                         "timestamp": "2026-10-02T12:00:00+00:00",
                         "minutes_ago": 120}]
    return _fake


async def _vypnuto(*a, **k):
    return None


# ═════════════════════════════════════════════════════════════════════════════
# Bod 4 — B+ i ve výzvě k jídlu (NOC-B30-01)
# Situace 4 runbooku: oběd 6 U podle návrhu ve 12:00 (z oběda 2,7 U),
# svačina 2,0 U, CGM 5,0, cíl 5,8, ISF 1 ⇒ dnes −1,5 ⇒ výzva k jídlu; B+ 1,2.
# ═════════════════════════════════════════════════════════════════════════════

def _midi_vyzva_db(*, s_bplus: bool):
    vysledky = [
        FakeResult(scalar=0),                               # mixed insulin
        FakeResult(scalars_all=[_proto(2.0)] * 5),          # svačina 2,0 U × 5
        FakeResult(fetchone=_profile_row(isf_manual=1.0, target_postmeal=5.8)),
        FakeResult(scalars_all=[]),                         # TDD → None
        FakeResult(scalar=0),                               # G10
    ]
    db = _FakeDbSeSavepointem(vysledky)
    if s_bplus:
        db._results.append(_Rows([SimpleNamespace(id=42, **_snimek(6.0))]))
    return db


async def _suggest_vyzva(db, *, cgm=5.0, carbs=None):
    return await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=cgm, current_iob=2.7,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=carbs,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )


async def test_opr1_bod4_vyzva_k_jidlu_midi_uklada_bplus_2026_10_02(monkeypatch):
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.7))
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _atribuce(2.7))

    db = _midi_vyzva_db(s_bplus=True)
    r = await _suggest_vyzva(db)
    with monkeypatch.context() as m:
        m.setattr(bcs, "_bplus_nanecisto", _vypnuto)
        db_bez = _midi_vyzva_db(s_bplus=False)
        r_bez = await _suggest_vyzva(db_bez)

    # odpověď výzvy bit po bitu stejná jako bez B+ (gramy, texty, 0 U)
    assert r["eat_carbs_instead"] is True and r["suggested_dose"] == 0
    assert r == r_bez
    s = db.added[0]
    assert s.suggested_dose == 0 and "M279_eat_carbs" in s.guardrails_triggered
    # dnes NULL → po opravě 1,2 a IOB z oběda 2,7
    assert (s.davka_bplus, s.iob_jidlo_pouzity, s.iob_korekce_pouzity) == (
        1.2, 2.7, 0.0)
    assert (s.isf_used, s.target_used) == (1.0, 5.8)
    assert db.remaining == 0 and db_bez.remaining == 0


def _icr_vyzva_db(*, s_bplus: bool):
    vysledky = [
        FakeResult(scalar=0),                               # mixed insulin
        FakeResult(scalars_all=[]),                         # bez MIDI historie
        FakeResult(fetchone=_profile_row(isf_manual=1.0, target_postmeal=5.8)),
        FakeResult(scalars_all=[]),                         # TDD → None
        FakeResult(scalar=0),                               # G10
        FakeResult(scalars_all=[]),                         # historie protokolů
        FakeResult(scalar=10.0),                            # ICR 10
    ]
    db = _FakeDbSeSavepointem(vysledky)
    if s_bplus:
        db._results.append(_Rows([SimpleNamespace(id=42, **_snimek(6.0))]))
    return db


async def test_opr1_bod4_vyzva_k_jidlu_icr_uklada_bplus_2026_10_02(monkeypatch):
    """Totéž přes „Z gramů": svačina 20 g / ICR 10 = 2,0 U."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.7))
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _atribuce(2.7))

    db = _icr_vyzva_db(s_bplus=True)
    r = await _suggest_vyzva(db, carbs=20.0)
    with monkeypatch.context() as m:
        m.setattr(bcs, "_bplus_nanecisto", _vypnuto)
        db_bez = _icr_vyzva_db(s_bplus=False)
        r_bez = await _suggest_vyzva(db_bez, carbs=20.0)

    assert r["eat_carbs_instead"] is True and r["suggested_dose"] == 0
    assert r == r_bez
    s = db.added[0]
    assert (s.davka_bplus, s.iob_jidlo_pouzity, s.iob_korekce_pouzity) == (
        1.2, 2.7, 0.0)
    assert db.remaining == 0 and db_bez.remaining == 0


async def test_opr1_bod4_hypo_blok_g3_zustava_null_2026_10_02(monkeypatch):
    """CGM 3,5 (G3) ⇒ B+ NULL i po opravě, bez jediného dotazu do DB."""
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _atribuce(2.7))
    db = FakeDb([])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=3.5, current_iob=2.7,
        current_trend="stable", current_trend_rate=0.0,
    )
    assert r["suggested_dose"] == 0
    s = db.added[0]
    assert s.davka_bplus is None
    assert s.iob_jidlo_pouzity is None and s.iob_korekce_pouzity is None


def test_opr1_bod4_jeden_vyber_zakladu_a_stropu_2026_10_02():
    """Výběr základu / stropu = stejné hodnoty jako dnešní dávka."""
    f = bcs._bplus_zaklad_a_strop
    assert f("midi", icr_dose=None, meal_dose=4.0, avg_first_dose=2.0,
             portion_multiplier=2.0) == (4.0, 8.0)
    assert f("icr", icr_dose=2.5, meal_dose=0.0, avg_first_dose=0.0,
             portion_multiplier=None) == (2.5, 5.0)
    # chybějící vstupy ⇒ B+ se nepočítá (NULL)
    assert f("midi", icr_dose=None, meal_dose=0.0, avg_first_dose=0.0,
             portion_multiplier=None) == (None, None)
    assert f("icr", icr_dose=None, meal_dose=0.0, avg_first_dose=0.0,
             portion_multiplier=1.0) == (None, None)
    assert f("none", icr_dose=2.0, meal_dose=2.0, avg_first_dose=2.0,
             portion_multiplier=1.0) == (None, None)


# ═════════════════════════════════════════════════════════════════════════════
# Bod 10 — dávky k PRÁVĚ počítanému jídlu = IOB_korekce (NOC-B30-02)
# E1: návrh 4 U podán v 18:00, v 18:20 znovu /suggest pro E1 (zbývá 2,6 U),
# CGM 5,8 = cíl ⇒ dnes B+ 4,0 (celá dávka znovu) → po opravě 1,4 (= návrh).
# ═════════════════════════════════════════════════════════════════════════════

class _DbE1:
    """Savepoint + dotaz na snímky + (s klíčem) dotaz na id záznamu jídla."""

    def __init__(self, snimky: dict, event_id=None):
        self._snimky = snimky
        self._event_id = event_id
        self.dotazy: list[str] = []

    def begin_nested(self):
        return _Nested()

    async def execute(self, stmt, *a, **k):
        sql = str(stmt)
        self.dotazy.append(sql)
        if "meal_events" in sql:
            return FakeResult(scalar_one_or_none=self._event_id)
        return _Rows([SimpleNamespace(id=i, **s) for i, s in self._snimky.items()])


async def _bplus_e1(db, *, davky, meal_id=10, klic=None):
    return await bcs._bplus_nanecisto(
        db, 1, davky=davky, matched_iob=2.6, current_iob=2.6, korekce=0.0,
        zaklad=4.0, trend_adj=0.0, relative_cap=8.0, current_cgm=5.8,
        tdd=None, locale="cs", meal_id=meal_id, meal_event_klic=klic,
    )


_E1 = [{"zbytek_u": 2.6, "bolus_suggestion_id": 7, "pizza_label": None,
        "meal_event_id": 100}]


async def test_opr1_bod10_druhy_vypocet_stejneho_jidla_2026_10_02():
    # nový klient: klíč záznamu E1 ⇒ dávka k E1 = korekce
    db = _DbE1({7: _snimek(4.0, meal_id=10)}, event_id=100)
    r = await _bplus_e1(db, davky=_E1, klic="e1-uuid")
    assert (r["davka"], r["iob_jidlo"], r["iob_korekce"]) == (1.4, 0.0, 2.6)
    assert any("meal_events" in q for q in db.dotazy)
    # starý klient bez klíče: návrh byl pro STEJNÉ jídlo (meal_id 10) ⇒ korekce
    db2 = _DbE1({7: _snimek(4.0, meal_id=10)})
    r2 = await _bplus_e1(db2, davky=_E1)
    assert r2["davka"] == 1.4 and r2["iob_jidlo"] == 0.0
    assert not any("meal_events" in q for q in db2.dotazy)


async def test_opr1_bod10_jine_jidlo_zustava_iob_jidlo_2026_10_02():
    """Dávka k JINÉMU záznamu jídla (oběd E0) zůstává IOB_jidlo jako dřív."""
    db = _DbE1({7: _snimek(4.0, meal_id=10)}, event_id=200)   # počítáme E1=200
    r = await _bplus_e1(db, davky=_E1, klic="e1-uuid")
    assert (r["davka"], r["iob_jidlo"]) == (4.0, 2.6)
    # bez klíče a s jiným jídlem z katalogu ⇒ taky IOB_jidlo
    db2 = _DbE1({7: _snimek(4.0, meal_id=11)})
    assert (await _bplus_e1(db2, davky=_E1))["davka"] == 4.0
    # záznam E1 na serveru není (klíč nesedí) ⇒ žádná dávka k němu
    db3 = _DbE1({7: _snimek(4.0, meal_id=10)}, event_id=None)
    assert (await _bplus_e1(db3, davky=_E1, klic="e1-uuid"))["davka"] == 4.0


async def test_opr1_bod10_suggest_navrh_beze_zmeny_2026_10_02(monkeypatch):
    """/suggest pro E1 v 18:20: návrh 1,4 U beze změny, B+ 1,4 (dnes 4,0)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.6))
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail",
                        _atribuce(2.6, sid=7, meal_event_id=100))

    def _db(s_bplus: bool):
        db = _FakeDbSeSavepointem([
            FakeResult(scalar=0),
            FakeResult(scalars_all=[_proto(4.0)] * 5),
            FakeResult(fetchone=_profile_row(isf_manual=1.0, target_postmeal=5.8)),
            FakeResult(scalars_all=[]),                     # TDD → None
            FakeResult(scalar=0),                           # G10
            FakeResult(scalars_all=[]),                     # historie
        ])
        if s_bplus:
            db._results.append(_Rows([SimpleNamespace(id=7, **_snimek(4.0, meal_id=10))]))
            db._results.append(FakeResult(scalar_one_or_none=100))   # E1
        return db

    async def _suggest(db):
        return await bcs.suggest_dose(
            db=db, user_id=1, meal_id=10, portions=1.0,
            current_cgm=5.8, current_iob=2.6,
            current_trend="stable", current_trend_rate=0.0,
            current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
            meal_event_local_uuid="e1-uuid",
        )

    db = _db(True)
    r = await _suggest(db)
    with monkeypatch.context() as m:
        m.setattr(bcs, "_bplus_nanecisto", _vypnuto)
        db_bez = _db(False)
        r_bez = await _suggest(db_bez)
    assert r == r_bez and r["suggested_dose"] == 1.4
    s = db.added[0]
    assert (s.davka_bplus, s.iob_jidlo_pouzity, s.iob_korekce_pouzity) == (
        1.4, 0.0, 2.6)
    assert db.remaining == 0 and db_bez.remaining == 0


# ═════════════════════════════════════════════════════════════════════════════
# Bod 11 — B+ nikdy neodečte víc než dnes (NOC-B30-03), vzor dukazy t2/t3
# ═════════════════════════════════════════════════════════════════════════════

def test_opr1_bod11_bplus_nikdy_mene_nez_dnes_50000_2026_10_02():
    rng = random.Random(3)
    n = spatne = 0
    # vzor t3.py: korekce pokryje vše (dnes 19 z 50 000 o 0,1 U níž)
    for i in range(1, 1001):
        iob = i / 100
        for _ in range(50):
            ij = rng.uniform(0, iob)
            n += 1
            if -hr.bplus_iob_adj(iob, ij, 12.0) > round(iob, 1) + 1e-9:
                spatne += 1
    assert n == 50_000
    assert spatne == 0
    # vzor t2.py: náhodná korekce i IOB
    rng2 = random.Random(1)
    for _ in range(50_000):
        iob = round(rng2.uniform(0, 10), 2)
        ij = rng2.uniform(0, iob)
        kor = round(rng2.uniform(-5, 8), 1)
        assert -hr.bplus_iob_adj(iob, ij, kor) <= round(iob, 1) + 1e-9
    # bez IOB_jidlo dál PŘESNĚ dnešek
    assert hr.bplus_iob_adj(2.65, 0.0, 1.0) == -round(2.65, 1)


# ═════════════════════════════════════════════════════════════════════════════
# Bod 12 — snímek návrhu s 0 U = „bez návrhu" (NOC-B30-04)
# ═════════════════════════════════════════════════════════════════════════════

# Snímek výzvy k jídlu ze situace 4: 0 U, korekce −0,8, IOB −2,7.
_VYZVA = _snimek(0, korekce=-0.8, iob_adj=-2.7)


def test_opr1_bod12_snimek_0u_podil_jidla_0_2026_10_02():
    assert hr.podil_jidla_ze_snimku(_VYZVA) == 0.0                 # dnes 1,0
    assert hr.podil_jidla_ze_snimku(_snimek(0.0, korekce=0.5)) == 0.0
    # dávka po výzvě k jídlu ⇒ celá IOB_korekce
    assert hr.iob_jidlo_z_davek(
        [{"zbytek_u": 3.0, "bolus_suggestion_id": 1}], {1: _VYZVA}) == 0.0
    # kladný návrh beze změny
    assert hr.podil_jidla_ze_snimku(_snimek(3.0, korekce=-0.5)) == 1.0


def test_opr1_bod12_rozpad_b3_po_nulovem_navrhu_je_dopocet_2026_10_02():
    snimek = SimpleNamespace(suggested_dose=0, correction_dose=-0.8,
                             trend_adjustment=0.0, iob_adjustment=-2.7,
                             isf_used=1.0, target_used=5.8)
    r = hr.rozpad_davky(davka=2.0, snimek=snimek)
    assert r["split_source"] != hr.ZDROJ_NAVRH                    # dnes „navrh"
    assert r["split_source"] == hr.ZDROJ_DOPOCET_BEZ_CGM
    # snímek bez pole suggested_dose (starší testy / data) ⇒ jako dřív
    stary = SimpleNamespace(correction_dose=1.2, trend_adjustment=0.0,
                            iob_adjustment=0.0, isf_used=1.0, target_used=5.8)
    assert hr.rozpad_davky(davka=5.0, snimek=stary)["split_source"] == "navrh"


class _Res:
    def __init__(self, obj):
        self._obj = obj

    def scalars(self):
        return SimpleNamespace(first=lambda: self._obj)


class _DbSnimek:
    def __init__(self, snimek):
        self._snimek = snimek

    async def execute(self, *a, **k):
        return _Res(self._snimek)


async def test_opr1_bod12_rozpad_pro_protokol_po_vyzve_2026_10_02(monkeypatch):
    """Dávka 2 U navázaná na výzvu k jídlu ⇒ dopočet z CGM (ne snímek)."""
    async def _korekce(db, user_id, *, locale=None, now=None, current_cgm=None):
        return 5.8, 1.0, None, "manual", {}
    monkeypatch.setattr(bcs, "_vyber_korekce", _korekce)
    ts = datetime(2026, 10, 2, 14, 0, tzinfo=timezone.utc)
    davka = SimpleNamespace(amount=2.0, bolus_suggestion_id=11, timestamp=ts)
    snimek = SimpleNamespace(suggested_dose=0, correction_dose=-0.8,
                             trend_adjustment=0.0, iob_adjustment=-2.7,
                             isf_used=1.0, target_used=5.8)
    r = await mps.rozpad_pro_protokol(
        _DbSnimek(snimek), 1, prvni_davka=davka, cgm_before=5.0,
        iob_before=2.7, cgm_trend="stable", cgm_trend_rate=0.0)
    assert r["split_source"] == hr.ZDROJ_DOPOCET                  # dnes „navrh"
