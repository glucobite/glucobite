"""⭐ 🔒 R3 (OPR-2, NOC-B2-03, hranice A1, 3. 10. 2026; potvrzeno majitelem
2. 10. — MĚNÍ ČÍSLO DÁVKY, směr nahoru, jen u zbytku IOB pod 0,05 U).

Strop aktivního inzulinu (G2) zasahuje jen při `round(current_iob, 1) > 0`.
Dnes spadne (modelová situace zadání): IOB 0,03, výpočet 18 U, TDD 40 ⇒
dnes 16,0 U (G2, text „aktivní inzulin 0,0 U") → po změně 18,0 U +
upozornění 40 % TDD (16,0 U).
Pojistka: IOB 0,05 (zaokrouhleno 0,1) ⇒ G2 dál zasahuje. Bez DB.
"""
from __future__ import annotations

from services import bolus_calculator_service as bcs


def _g(iob):
    limits: list = []
    out = bcs._apply_shared_guardrails(
        18.0, relative_cap=None, cap_label="", current_cgm=8.0,
        current_iob=iob, tdd=40.0, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    return out, [e["guardrail"] for e in limits]


def test_zbytek_iob_pod_0_05_nespusti_g2_2026_10_03():
    out, kody = _g(0.03)
    assert out == 18.0                         # dnes 16,0 (G2)
    assert "G2_kombiob_limit" not in kody
    assert "G_tdd40_warning" in kody           # oranžové upozornění 40 %


def test_iob_0_05_dal_spusti_g2_2026_10_03():
    out, kody = _g(0.05)
    assert "G2_kombiob_limit" in kody
    assert out == 15.9                         # 16,0 − 0,05 → zaokrouhleno
