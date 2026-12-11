"""Vydání W-CIF (23. 10. 2026, ciferník GlucoBite Face) — matice verzí: dohled
1.17.2 · backend 1.44.0 (`series` + `delta` v `/garmin-ciq/current`).

CO SE HLÍDÁ
-----------
* Backend očekávaný **1.44.0** (✅ řádek existuje, popisuje ciferník a vypínač,
  výpočet dávky beze změny; 1.43.0 zůstává ✅); dohled **1.17.2**.

Proti kódu PŘED W-CIF (dohled 1.17.1) padají — řádek backend 1.44.0
neexistuje a dohled je 1.17.1.

🔢 23. 10. 2026 (spojení s F9, majitel „ano precislovat a spojit“): na větvi F9
je očekávaný backend **1.45.0** a dohled **1.17.3** ⇒ 1.44.0 už NENÍ aktuální
(``BACKEND_VERSION_EXPECTED``); test to netvrdí — hlídá ``>=`` a že řádek
1.44.0 zůstává ✅ s popisem ciferníku. Vědomě doplněno jen to, že řádek 1.44.0
odkazuje na novější 1.45.0 (co mu chybí: darování dat).

🔢 23. 10. 2026 večer (druhé přečíslování F9 — souběžný W-CIF 2 vydal a nasadil
backend 1.45.0): F9 je backend **1.46.0** / dohled **1.17.4**. Vědomě upraveno:
řádek 1.44.0 musí zmínit novější 1.45.0 (W-CIF 2, co mu chybí: čas od bolusu)
a „1.44.0“ musí stát v poznámce **očekávaného** (nejnovějšího) backendu
(dřív natvrdo 1.45.0 — řádek 1.45.0 z ``main`` je W-CIF 2 a 1.44.0 nezmiňuje).
"""
from __future__ import annotations

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_backend_1_44_0_cifernik_2026_10_23():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.44.0")
    entry = BACKEND_COMPATIBILITY["1.44.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "series", "delta", "GARMIN_CIFERNIK_DATA", "1.17.2"):
        assert kus in entry["note"], kus
    assert BACKEND_COMPATIBILITY["1.43.0"]["verdict"] == v.VERDICT_OK
    # 23. 10. 2026: od F9 není 1.44.0 nejnovější ⇒ řádek říká, že je novější 1.45.0.
    if _v(v.BACKEND_VERSION_EXPECTED) > _v("1.44.0"):
        assert "1.45.0" in entry["note"]
        # 23. 10. 2026 večer: nejnovější backend (F9 1.46.0) obsahuje i W-CIF.
        assert "1.44.0" in BACKEND_COMPATIBILITY[v.BACKEND_VERSION_EXPECTED]["note"]


def test_dohled_1_17_2_2026_10_23():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.2")
