"""Vydání W-CIF 2 (23. 10. 2026 večer) — matice verzí: dohled 1.17.3 ·
backend 1.45.0 (`last_bolus_ago_s` + zarovnaný Dexcom sync).

Proti kódu PŘED W-CIF 2 (dohled 1.17.2) padají — řádek backend 1.45.0
neexistuje a dohled je 1.17.2.

🔢 23. 10. 2026 večer (spojení s F9, majitel „ano precislovat a spojit“): na větvi
F9 je očekávaný backend **1.46.0** a dohled **1.17.4** ⇒ 1.45.0 už NENÍ aktuální;
test hlídá ``>=`` a že řádek 1.45.0 zůstává ✅ s popisem W-CIF 2. Vědomě doplněno
jen to, že řádek 1.45.0 odkazuje na novější 1.46.0 (co mu chybí: darování dat).

🔗 VR-1 (5. 11. 2026, KONTROLA vydání 1.54.2, varianta (a)): poznámka nejnovějšího
backendu nemusí 1.45.0 jmenovat přímo — test jde po řetězu „Obsahuje vše z X“ až
k řádku, který 1.45.0 zmiňuje (další bump ho nezlomí). ``app/`` beze změny.
"""
from __future__ import annotations

import re

import pytest

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_backend_1_45_0_bolus_a_dexcom_2026_10_23():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.45.0")
    entry = BACKEND_COMPATIBILITY["1.45.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "last_bolus_ago_s", "priming", "Dexcom", "1.17.3"):
        assert kus in entry["note"], kus
    assert BACKEND_COMPATIBILITY["1.44.0"]["verdict"] == v.VERDICT_OK
    # 23. 10. 2026 večer: od F9 není 1.45.0 nejnovější ⇒ řádek říká, že je novější 1.46.0.
    if _v(v.BACKEND_VERSION_EXPECTED) > _v("1.45.0"):
        assert "1.46.0" in entry["note"]
        # VR-1 (5. 11. 2026): nejnovější poznámka 1.45.0 přímo zmiňovat nemusí —
        # stačí, když řetěz „Obsahuje vše z X“ k řádku s 1.45.0 vede.
        _retez_k_1_45_0(BACKEND_COMPATIBILITY, v.BACKEND_VERSION_EXPECTED)


_OBSAHUJE = re.compile(r"Obsahuje\s+vše\s+z\s+(\d+\.\d+\.\d+)")


def _retez_k_1_45_0(compat: dict, start: str) -> list[str]:
    """Jde od ``start`` po „Obsahuje vše z X“ až k řádku, jehož poznámka
    zmiňuje 1.45.0. Každý krok musí vést na STARŠÍ existující řádek s ✅;
    přerušený řetěz ⇒ AssertionError."""
    cesta = [start]
    verze = start
    while "1.45.0" not in compat[verze]["note"]:
        m = _OBSAHUJE.search(compat[verze]["note"])
        assert m, f"{verze}: poznámka nemá „Obsahuje vše z X“ (cesta {cesta})"
        dalsi = m.group(1)
        assert dalsi in compat, f"{verze} → {dalsi}: řádek v matici chybí"
        assert _v(dalsi) < _v(verze), f"{verze} → {dalsi}: řetěz nejde ke starší verzi"
        assert compat[dalsi]["verdict"] == v.VERDICT_OK, f"{dalsi}: není ✅"
        verze = dalsi
        cesta.append(verze)
    return cesta


def test_retez_obsahuje_vse_z_vede_k_1_45_0_vr1_2026_11_05():
    cesta = _retez_k_1_45_0(BACKEND_COMPATIBILITY, v.BACKEND_VERSION_EXPECTED)
    assert cesta[0] == v.BACKEND_VERSION_EXPECTED
    assert "1.45.0" in BACKEND_COMPATIBILITY[cesta[-1]]["note"]


def test_retez_prerusen_spadne_mutace_vr1_2026_11_05():
    """Mutace: řetěz přerušený ⇒ test MUSÍ spadnout."""
    ok = v.VERDICT_OK
    zaklad = {
        "1.45.0": {"verdict": ok, "note": "W-CIF 2"},
        "1.46.0": {"verdict": ok, "note": "data z 1.45.0"},
        "1.47.0": {"verdict": ok, "note": "Obsahuje vše z 1.46.0 (F9)."},
        "1.48.0": {"verdict": ok, "note": "Obsahuje vše z 1.47.0 (F9-S)."},
    }
    assert _retez_k_1_45_0(zaklad, "1.48.0") == ["1.48.0", "1.47.0", "1.46.0"]
    mutace = {
        "chybí věta": {"1.47.0": {"verdict": ok, "note": "jen opravy"}},
        "neexistující řádek": {"1.47.0": {"verdict": ok, "note": "Obsahuje vše z 1.46.9."}},
        "smyčka / novější": {"1.47.0": {"verdict": ok, "note": "Obsahuje vše z 1.48.0."}},
        "článek není ✅": {"1.46.0": {"verdict": "x", "note": "data z 1.45.0"}},
    }
    for nazev, zmena in mutace.items():
        compat = {**zaklad, **zmena}
        with pytest.raises(AssertionError):
            _retez_k_1_45_0(compat, "1.48.0")
    # skutečná matice s přerušeným řetězem u nejnovějšího backendu ⇒ spadne
    rozbita = dict(BACKEND_COMPATIBILITY)
    rozbita[v.BACKEND_VERSION_EXPECTED] = {
        **BACKEND_COMPATIBILITY[v.BACKEND_VERSION_EXPECTED],
        "note": "bez odkazu na předchozí verzi",
    }
    with pytest.raises(AssertionError):
        _retez_k_1_45_0(rozbita, v.BACKEND_VERSION_EXPECTED)


def test_dohled_1_17_3_2026_10_23():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.3")
