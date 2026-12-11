"""⭐ R4 (OPR-2, NOC-B8-01, B8.4, 3. 10. 2026): osobní maximum druhé (pizza)
dávky = největší SKUTEČNĚ PODANÁ druhá dávka (surové U, bez přepočtu na
porci); porovnává se s přepočteným návrhem.

Dnes spadne: dávky 8 / 10 / 9 U (vždy 1 porce), teď 2 porce ⇒ 18 U ⇒ dnes
bez upozornění (max přepočtené na porci × 2 = 20 U) → po opravě
`scaled_above_usual_max`, max 10 U. Číslo dávky (18 U) beze změny.
Pojistka: stejná porce ⇒ průměr ≤ max ⇒ bez upozornění. Bez DB.
"""
from __future__ import annotations

from services import meal_protocol_service as mps


def _norm(doses, portions, mult):
    return mps._normalize_second_dose(
        second_doses=doses, second_dose_portions=portions,
        catalog_portion_value=1.0, portion_multiplier=mult)


def test_dve_porce_nad_dosavadnim_maximem_2026_10_03():
    r = _norm([8.0, 10.0, 9.0], [1.0, 1.0, 1.0], 2.0)
    assert r["avg_second_dose"] == 18.0           # číslo beze změny
    assert r["second_dose_usual_max"] == 10.0     # dnes 20,0
    assert r["second_dose_above_usual_max"] is True
    assert r["second_dose_basis"] == "scaled_above_usual_max"


def test_stejna_porce_bez_upozorneni_2026_10_03():
    r = _norm([8.0, 10.0, 9.0], [1.0, 1.0, 1.0], 1.0)
    assert r["avg_second_dose"] == 9.0
    assert r["second_dose_usual_max"] == 10.0
    assert r["second_dose_above_usual_max"] is False
    assert r["second_dose_basis"] == "scaled_to_portion"
