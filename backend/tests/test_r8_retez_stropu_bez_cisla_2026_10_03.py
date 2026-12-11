"""⭐ R8 (OPR-2, K1 z kontroly OPR-1, 3. 10. 2026): při řetězu stropů G1 + G2
neukazovat číslo před stropy.

Modelová situace zadání: výpočet 50 U, strop k jídlu (G1) 30 U, strop
aktivního inzulinu (IOB 5, TDD 40) ⇒ výsledek 11,0 U.
Dnes spadne:
  * věta `dose_limited` „sražena z 50.0 U na 11.0 U" → „omezena na 11.0 U"
    bez 50 i 30,
  * `warnings` s „Dávka omezena na max 30.0 U" → G1 bez čísla.
Pojistky: dávka 11,0 U beze změny; samotný G1 (bez G2) dál s číslem „z X U";
samotný G2 beze změny (B2.1). Bez DB.
"""
from __future__ import annotations

from services import bolus_calculator_service as bcs


def _retez(current_iob=5.0, cap=30.0):
    limits: list = []
    warnings: list = []
    out = bcs._apply_shared_guardrails(
        50.0, relative_cap=cap, cap_label="2× průměr", current_cgm=8.0,
        current_iob=current_iob, tdd=40.0, guardrails=[], warnings=warnings,
        locale="cs", limits=limits,
    )
    payload, text = bcs._build_dose_limited(
        limits, original=50.0, final=out, locale="cs")
    return out, warnings, payload, text


def test_g1_g2_veta_bez_cisla_pred_stropy_2026_10_03():
    out, _w, payload, text = _retez()
    assert out == 11.0                       # dávka beze změny
    assert "11,0 U" in text
    assert "50,0" not in text and "30,0" not in text
    assert payload["original_dose"] == 50.0  # payload beze změny (tlačítko)


def test_g1_g2_warnings_bez_max_cisla_2026_10_03():
    _out, warnings, _p, _t = _retez()
    assert not any("max 30,0" in w for w in warnings)
    assert any("strop velikosti dávky" in w for w in warnings)


def test_samotny_g1_dal_s_cislem_2026_10_03():
    # IOB 0 ⇒ G2 nezasáhne (A1) ⇒ věta „sražena z 50.0 U na 30.0 U"
    out, warnings, _p, text = _retez(current_iob=0.0)
    assert out == 30.0
    assert "50,0 U" in text and "30,0 U" in text
    assert any("max 30,0" in w for w in warnings)
