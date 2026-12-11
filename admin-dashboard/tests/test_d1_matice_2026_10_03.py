"""Vydání D1 (3. 10. 2026) — matice verzí: backend 1.37.1 · dohled 1.15.10
(APK beze změny 1.24.0).

CO SE HLÍDÁ
-----------
* Backend **1.37.1** má řádek: bez migrace (schéma 0102), výpočet dávky beze
  změny, report D1, `metric-trend` metodika, `LATEST_APP_VERSION` 1.24.0.
* Dohled **1.15.10**; nejnovější APK dál **1.24.0**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_backend_1_37_1_d1_2026_10_03():
    # 🟡 D2 (4. 10. 2026, schválil majitel): přesné „teď" je v
    # test_d2_matice_2026_10_04.py; tady jen řádek 1.37.1 a „ne starší než".
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 1)
    entry = BACKEND_COMPATIBILITY["1.37.1"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "beze změny" in note
    assert "metodika" in note and "1.24.0" in note


def test_dohled_1_15_10_apk_beze_zmeny_2026_10_03():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 10)  # 🟡 D2: ne starší než
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 24, 0)  # 🟡 V-1 (U2): ne starší než


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
