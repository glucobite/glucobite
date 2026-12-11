"""D11 (majitel 20. 10. 2026 „(b) smazat") — kostra ``entitlements.py`` pryč,
pojistka ``SAFETY_NEVER_GATED`` zachovaná v neutrálním ``services/safety_gates.py``.

⭐ Dnes spadne (``services/safety_gates.py`` neexistuje, ``entitlements.py`` ano)
→ po opravě projde. Zachovává, co hlídal ``tests/test_entitlements.py``:
bezpečnostní funkce NELZE zamknout (``AssertionError``). Bez DB.
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

from services import safety_gates as G

BACKEND = Path(__file__).resolve().parents[1]

_OCEKAVANE = {
    "hypo_alarm", "hyper_alarm", "urgent_low_alarm", "signal_loss_alarm",
    "rapid_change_alarm", "model_c_warning", "basic_cgm", "bolus_calculator_safety",
}


def test_seznam_bezpecnostnich_funkci_beze_zmeny_2026_10_28():
    assert isinstance(G.SAFETY_NEVER_GATED, frozenset)
    assert G.SAFETY_NEVER_GATED == _OCEKAVANE


def test_bezpecnostni_funkci_nelze_zamknout_2026_10_28():
    for nazev in G.SAFETY_NEVER_GATED:
        assert G.je_bezpecnostni(nazev) is True
        with pytest.raises(AssertionError):
            G.over_ze_neni_bezpecnostni(nazev)


def test_komfortni_funkce_projde_2026_10_28():
    assert G.je_bezpecnostni("advanced_report") is False
    assert G.over_ze_neni_bezpecnostni("advanced_report") == "advanced_report"


def test_kostra_entitlements_smazana_2026_10_28():
    assert not (BACKEND / "services" / "entitlements.py").exists()


def test_nikdo_neimportuje_entitlements_2026_10_28():
    for p in BACKEND.rglob("*.py"):
        if any(x.startswith(".venv") or x in {"__pycache__", "node_modules"} for x in p.parts):
            continue
        try:
            strom = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        for n in ast.walk(strom):
            if isinstance(n, ast.ImportFrom):
                assert (n.module or "") != "services.entitlements", p
                if n.module == "services":
                    assert all(a.name != "entitlements" for a in n.names), p
            elif isinstance(n, ast.Import):
                assert all(a.name != "services.entitlements" for a in n.names), p
