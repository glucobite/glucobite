"""Pojistka „bezpečnost nikdy za zámkem" (D11, majitel 20. 10. 2026).

Dříve žila v ``services/entitlements.py`` (kostra placených funkcí K5). Majitel
rozhodl kostru **smazat** (D11 „(b) smazat"); etická linie se ale zachovává
tady, v neutrálním modulu bez vazby na monetizaci.

ETICKÁ LINIE (natvrdo): bezpečnostní / klinické funkce (hypo alarm, Model C
varování, základní CGM, bezpečnostní pojistky dávky) ⛔ NIKDY nesmí být za
zámkem — ani placeným, ani souhlasovým, ani feature-flagem. Kdo by v budoucnu
zaváděl jakékoli omezování funkcí, volá ``over_ze_neni_bezpecnostni`` —
na bezpečnostní klíč vyhodí ``AssertionError`` (chyba vývojáře, ne tiché omezení).

⛔ Modul nic negatuje a nic nepočítá (žádný vliv na dávku, IOB ani alarmy).
"""
from __future__ import annotations

#: Bezpečnostní / klinické funkce — ⛔ NIKDY za zámkem (etická linie).
SAFETY_NEVER_GATED: frozenset[str] = frozenset({
    "hypo_alarm",
    "hyper_alarm",
    "urgent_low_alarm",
    "signal_loss_alarm",
    "rapid_change_alarm",
    "model_c_warning",
    "basic_cgm",
    "bolus_calculator_safety",
})


def je_bezpecnostni(nazev: str) -> bool:
    """Je ``nazev`` bezpečnostní funkce, kterou nelze nikdy zamknout?"""
    return str(getattr(nazev, "value", nazev)) in SAFETY_NEVER_GATED


def over_ze_neni_bezpecnostni(nazev: str) -> str:
    """Vrátí klíč funkce; na bezpečnostní klíč vyhodí ``AssertionError``."""
    klic = str(getattr(nazev, "value", nazev))
    assert klic not in SAFETY_NEVER_GATED, (
        f"bezpečnostní funkce '{klic}' NESMÍ být za zámkem (etická linie, D11)"
    )
    return klic
