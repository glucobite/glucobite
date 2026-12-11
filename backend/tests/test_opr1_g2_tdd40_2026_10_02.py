"""OPR-1 body 5 a 7 (kontrola noční větve 2. 10. 2026) — jen TEXTY, dávka beze změny.

* Bod 5 (NOC-B2-01, B2.1): dokud v řetězu zasahuje strop aktivního inzulinu
  (G2), věta úpravy G4 neukáže mezivýsledek před stropem („3.0 U → 2.4 U").
  Jen důvod a popisek „−20 %". Bez G2 beze změny.
* Bod 7 (NOC-B2-02, B2 / O1 „dvojí kontrola"): upozornění 40 % TDD i u
  VEDLEJŠÍ záložky (`icr_suggestion` / `midi_suggestion.tdd40_warning`),
  stejnou logikou jako hlavní návrh. Pole jen když upozornění platí.

DNES SPADNE → PO OPRAVĚ PROJDE (kód HEAD e93cb870):
  * test_g4_a_g2_veta_bez_mezivysledku_2026_10_02 (dnes „3.0 U → 2.4 U"),
  * test_g4_a_g2_veta_en_bez_mezivysledku_2026_10_02,
  * test_vedlejsi_zalozka_gramy_25u_upozorneni_40_2026_10_02 (dnes 25 U bez
    upozornění),
  * test_upozorneni_zalozky_cista_funkce_2026_10_02 (funkce není).
Kontroly (projdou i dnes): G4 bez G2 dál s čísly; záložka pod 40 % bez pole.

    cd backend && python -m pytest tests/test_opr1_g2_tdd40_2026_10_02.py -q
"""
import pytest

import services.meal_protocol_service as mps
from services import bolus_calculator_service as bcs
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


# ═════════════════════════════════════════════════════════════════════════════
# Bod 5 — G4 + G2: věta úpravy bez mezivýsledku před stropem
# ═════════════════════════════════════════════════════════════════════════════

def _g4_g2(locale: str):
    """CGM 4,3, výpočet 3,0, IOB 7, TDD 20: G4 3,0 → 2,4; G2 (8 − 7) → 1,0."""
    limits: list[dict] = []
    out = bcs._apply_shared_guardrails(
        3.0, relative_cap=None, cap_label="x", current_cgm=4.3,
        current_iob=7.0, tdd=20.0, guardrails=[], warnings=[],
        locale=locale, limits=limits,
    )
    payload, warning = bcs._build_dose_limited(
        limits, original=3.0, final=out, locale=locale)
    return out, limits, payload, warning


def test_g4_a_g2_veta_bez_mezivysledku_2026_10_02():
    out, limits, payload, warning = _g4_g2("cs")
    # ⛔ Dávka beze změny.
    assert out == 1.0
    assert [e["guardrail"] for e in limits] == [
        "G4_low_glucose_warning", "G2_kombiob_limit"]
    # Dnes: „🔻 SNÍŽIL JSEM TI DÁVKU: 3.0 U → 2.4 U (o 0.6 U míň) …"
    assert "2,4" not in warning, warning
    assert "3,0" not in warning, warning
    assert "→" not in warning
    # Úprava je pořád vidět: důvod + „−20 %" + navazující strop.
    # 🟡 U6-6 (13. 10. 2026): vykání + bez rodu — dřív „SNÍŽIL JSEM TI DÁVKU".
    assert "DÁVKA SNÍŽENA" in warning
    assert "−20 %" in warning
    assert "4,5 mmol/L" in warning
    assert "na 1,0 U" in warning  # věta stropu (B2.1) beze změny
    # Payload (čísla pro tlačítko a auditní stopu) beze změny.
    assert payload["original_dose"] == 3.0 and payload["final_dose"] == 1.0
    assert payload["severity"] == "critical" and payload["adjusted"] is True
    assert limits[0]["from_u"] == 3.0 and limits[0]["to_u"] == 2.4


def test_g4_a_g2_veta_en_bez_mezivysledku_2026_10_02():
    out, _limits, _payload, warning = _g4_g2("en")
    assert out == 1.0
    assert "2.4" not in warning and "3.0" not in warning, warning
    assert "I REDUCED YOUR DOSE" in warning and "−20%" in warning


def test_kontrola_g4_bez_g2_cisla_zustavaji_2026_10_02():
    """Kontrola: bez G2 věta G4 beze změny („10.0 U → 8.0 U")."""
    limits: list[dict] = []
    out = bcs._apply_shared_guardrails(
        10.0, relative_cap=None, cap_label="x", current_cgm=4.0,
        current_iob=0.0, tdd=None, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    _payload, warning = bcs._build_dose_limited(
        limits, original=10.0, final=out, locale="cs")
    assert out == 8.0
    assert warning == _TR(
        "bolus.dose_adjusted.v1", original=10.0, final=8.0, delta=2.0,
        reasons=_TR("bolus.adjust_reason.G4_low_glucose_warning"),
    )


# ═════════════════════════════════════════════════════════════════════════════
# Bod 7 — upozornění 40 % TDD u vedlejší záložky
# ═════════════════════════════════════════════════════════════════════════════

def test_upozorneni_zalozky_cista_funkce_2026_10_02():
    f = bcs._upozorneni_tdd40_zalozky
    w = [{"guardrail": "G_tdd40_warning", "kind": "warning",
          "from_u": 25.0, "to_u": 25.0, "limit_u": 16.0}]
    assert f(w, 25.0, _TR) == _TR("bolus.tdd40_warning", dose=25.0, limit=16.0)
    assert f(w, 16.0, _TR) is None      # na hranici ne (jako hlavní návrh)
    assert f([], 25.0, _TR) is None      # bez záznamu (TDD neznámý / pod)
    assert f(w, None, _TR) is None


def _db_historie_a_gramy():
    """Historie 5× 8 U (hlavní „Z historie"), sacharidy + ICR 10, TDD 40."""
    return FakeDb([
        FakeResult(scalar=0),                          # mixed insulin
        FakeResult(scalars_all=[_proto(8.0)] * 5),     # historie 8 U
        FakeResult(fetchone=_profile_row()),           # ISF 2.0, cíl 6.0
        FakeResult(scalar=0),                          # matched IOB probe
        FakeResult(scalars_all=_tdd_doses(40.0, 14)),  # TDD 40
        FakeResult(scalar=0),                          # G10
        FakeResult(scalars_all=[]),                    # historie protokolů
        FakeResult(scalar=10.0),                       # ICR ručně
    ])


async def _navrh(db, carbs: float):
    return await bcs.suggest_dose(
        db=db, user_id=1, meal_id=10, portions=1.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=carbs,
        current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
    )


async def test_vedlejsi_zalozka_gramy_25u_upozorneni_40_2026_10_02(monkeypatch):
    """TDD 40, hlavní „Z historie" 8 U, záložka „Z gramů" 250 g / ICR 10 =
    25 U. Dnes: 25 U bez upozornění → po opravě upozornění 40 % (16.0 U)."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    r = await _navrh(_db_historie_a_gramy(), carbs=250.0)
    # ⛔ Dávky beze změny.
    assert r["primary_source"] == "midi"
    assert r["suggested_dose"] == 8.0
    assert r["midi_suggestion"]["dose"] == 8.0
    assert r["icr_suggestion"]["dose"] == 25.0
    ocekavany = _TR("bolus.tdd40_warning", dose=25.0, limit=16.0)
    assert r["icr_suggestion"]["tdd40_warning"] == ocekavany
    assert "víc než 40 %" in ocekavany and "(16,0 U)" in ocekavany
    # Hlavní návrh 8 U pod hranicí ⇒ hlavní box / kód beze změny.
    assert r["dose_limited"]["warned"] is False
    assert "G_tdd40_warning" not in r["breakdown"]["guardrails_applied"]
    assert ocekavany not in r["warnings"]
    assert "tdd40_warning" not in r["midi_suggestion"]


async def test_kontrola_zalozka_pod_40_bez_pole_2026_10_02(monkeypatch):
    """Kontrola: 100 g / ICR 10 = 10 U < 16 U ⇒ pole se nepřidá."""
    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))
    r = await _navrh(_db_historie_a_gramy(), carbs=100.0)
    assert r["suggested_dose"] == 8.0
    assert r["icr_suggestion"]["dose"] == 10.0
    assert "tdd40_warning" not in r["icr_suggestion"]
    assert "tdd40_warning" not in r["midi_suggestion"]
