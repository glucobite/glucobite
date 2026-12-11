"""2026-08-31: kdyz kalkulacka NEVYDA davku, MUSI rict PROC a co doplnit.

PROC EXISTUJE
-------------
Pri pripravovani prvniho ciziho testera padla otazka: „spocita aplikace davku
NOVEMU uzivateli, kdyz si sam opise ICR/ISF od diabetolozky?" Odpoved z kodu je
ANO (viz `test_manual_icr_alone_is_enough_without_any_meal_history`) — podminka
je OR, ne AND. Jenze v opacnem pripade (nove ICR neni) dosla plna odpoved
`suggest_dose` na klienta BEZ klice `message`, takze mobil ukazal jen holé
„Nedostatek dat." a uzivatel se NEDOZVEDEL, ze staci vyplnit profil.

Tenhle modul hlida DVE veci:
  1. KONTRAKT PODMINEK (regrese): rucne zadane ICR samo o sobe staci; 3
     protokoly samy o sobe taky staci. Kdyby nekdo z toho udelal AND, spadne to.
  2. SROZUMITELNOST: kdyz davka nevznikne, odpoved nese `message` (lidsky text)
     i `missing_inputs` (strojovy seznam) — nikdy prazdno.

DAVKOVA MATEMATIKA SE TIMHLE NEMENI. Testy porovnavaji cisla proti golden sade
(6.4 U u ICR vetve) prave proto, aby bylo videt, ze pridani textu nic neposunulo.

    cd backend && python -m pytest tests/test_bolus_no_dose_explains_2026_08.py -q
"""
import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
from utils.i18n import translator

# Fake DB vrstva + tovarnicky sdilene s golden sadou — zamerne se NEduplikuji,
# aby se kontrakt poctu DB dotazu drzel na jednom miste.
from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    bez_vypocteneho_isf,  # noqa: F401 — V2c-B/K5-2: autouse, vypočtený ISF mimo FakeDb
    FakeResult,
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
    """No-op override — testy nepotrebuji realnou DB (stejne jako golden sada)."""
    yield


# ═════════════════════════════════════════════════════════════════════════════
# 1) KONTRAKT PODMINEK — ICR *NEBO* historie, ne obojí
# ═════════════════════════════════════════════════════════════════════════════

async def test_manual_icr_alone_is_enough_without_any_meal_history(monkeypatch):
    """RUCNE ZADANE ICR SAMO O SOBE STACI — 0 protokolu, presto davka.

    Klicova odpoved na otazku majitele. `len(protocols) < 3` shodi request jen
    tehdy, kdyz ZAROVEN nejsou sacharidy (`and not _has_carbs`, service r. ~1012)
    — s gramy sacharidu se pokracuje do ICR vetve.
    Cislo 6.4 U je totozne s golden testem ICR vetve → text nic neposunul.
    """
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[]),                    # ZADNA historie jidla
        FakeResult(fetchone=_profile_row(
            isf_manual=2.5, target_postmeal=6.5)),     # ISF rucne z profilu
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=_tdd_doses(40.0, 7)),   # TDD
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolu
        FakeResult(scalar=12.0),                       # ICR rucne z profilu
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=10.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=60.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 6.4          # shodne s golden sadou
    assert r["primary_source"] == "icr"
    assert r["midi_suggestion"] is None        # historie fakticky zadna
    assert r["icr_suggestion"]["icr_source"] == "manual"
    # Kdyz davka VZNIKNE, vysvetlujici pole mlci (klient se chova jako driv).
    assert r["message"] is None
    assert r["missing_inputs"] == []
    assert db.remaining == 0


async def test_meal_history_alone_is_enough_without_icr_or_carbs(monkeypatch):
    """A OPACNE: 3+ uspesne protokoly staci bez ICR i bez gramu sacharidu.

    Druha polovina „NEBO" — MIDI vetev je na profilu nezavisla.
    """
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[_proto(6.0)] * 5),     # 5 uspesnych protokolu
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cil 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolu
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] == 7.0          # 6.0 + korekce 1.0
    assert r["primary_source"] == "midi"
    assert r["message"] is None
    assert r["missing_inputs"] == []
    assert db.remaining == 0


# ═════════════════════════════════════════════════════════════════════════════
# 2) SROZUMITELNOST — bez davky NIKDY prazdno
# ═════════════════════════════════════════════════════════════════════════════

async def test_no_icr_and_no_history_explains_that_icr_is_missing(monkeypatch):
    """NOVY UZIVATEL: gramy zna, ICR ne, historii ne → davka nevznikne.

    REGRESE, kterou tenhle test hlida: plna odpoved drive klic `message` VUBEC
    nemela → mobil ukazal „Nedostatek dat." a uzivatel netusil, ze staci opsat
    ICR z profilu. Text musi ICR pojmenovat a poslat cloveka do profilu.
    """
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[]),                    # zadna historie jidla
        FakeResult(fetchone=None),                     # profil chybi → ISF None
        # V2c-B (K5-2, 25. 9. 2026): dotaz na `isf_estimates` z návrhu zmizel
        # (vypočtený ISF jen přes isf_service.odhad_isf, viz autouse fixture).
        FakeResult(scalars_all=[]),                    # TDD → None (rule 100)
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=[]),                    # TDD → None (guardraily)
        FakeResult(scalar=0),                          # G10 stacking
        FakeResult(scalars_all=[]),                    # historie protokolu
        FakeResult(scalar=None),                       # ICR z profilu: NENI
        FakeResult(scalars_all=[]),                    # TDD → None (rule 500)
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=60.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] is None
    assert r["primary_source"] == "none"
    # ⛔ jadro testu: uzivatel NESMI dostat prazdno
    assert r["message"] == _TR("bolus.no_dose.needs_icr", total=0)
    assert "ICR" in r["message"]
    assert "profil" in r["message"].lower()
    assert r["missing_inputs"] == ["icr", "isf", "meal_history"]
    assert "carbs" not in r["missing_inputs"]     # gramy uzivatel zadal
    assert db.remaining == 0


async def test_no_carbs_and_no_history_explains_what_to_fill_in(monkeypatch):
    """Bez gramu i bez historie: G7 vetev — hlaska rika, CIM se blok odemkne."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    db = FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[]),                    # < 3 protokolu (bucket)
        FakeResult(scalars_all=[]),                    # fallback pres buckety
        FakeResult(scalar=0),                          # count vsech protokolu
    ])
    r = await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=8.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )
    assert r["suggested_dose"] is None
    assert r["message"] == _TR("bolus.insufficient_history", total=0)
    assert "ICR" in r["message"]                  # rekne, cim to odemknout
    assert r["missing_inputs"] == ["carbs", "meal_history"]
    assert db.remaining == 0


def test_every_no_dose_locale_string_exists_in_cs_and_en():
    """Chybejici preklad by uzivateli vratil holy klic — fail-fast."""
    for key in ("bolus.no_dose.needs_icr", "bolus.no_dose.needs_carbs",
                "bolus.no_dose.generic", "bolus.insufficient_history"):
        for locale in ("cs", "en"):
            text = translator(locale)(key, total=0)
            assert text and not text.startswith("bolus."), (locale, key)
