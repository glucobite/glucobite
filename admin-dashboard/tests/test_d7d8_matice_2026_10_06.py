"""Vydání D7 + D8 (6. 10. 2026) — matice verzí: backend 1.37.6 · dohled 1.15.15
(APK beze změny 1.24.0).

CO SE HLÍDÁ
-----------
* Backend **1.37.6** má řádek: bez migrace (schéma 0102), výpočet dávky beze
  změny, report D7 + D8, cache `gb024-v23`, `LATEST_APP_VERSION` 1.24.0.
* Dohled **1.15.15**; nejnovější APK dál **1.24.0**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_backend_1_37_6_d7d8_2026_10_06():
    # 🟡 V-1 (R-1, 7. 10. 2026): přesné „teď" je v
    # test_r1_matice_2026_10_07.py; tady jen řádek 1.37.6 a „ne starší než".
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 6)
    entry = BACKEND_COMPATIBILITY["1.37.6"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "beze změny" in note
    assert "gb024-v23" in note and "1.24.0" in note
    assert "1.15.15" in note


def test_dohled_1_15_15_apk_beze_zmeny_2026_10_06():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 15)  # 🟡 V-1 (R-1): ne starší než
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 24, 0)  # 🟡 V-1 (U2): ne starší než


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
