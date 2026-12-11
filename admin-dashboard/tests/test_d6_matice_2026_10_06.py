"""Vydání D6 (6. 10. 2026) — matice verzí: backend 1.37.5 · dohled 1.15.14
(APK beze změny 1.24.0).

CO SE HLÍDÁ
-----------
* Backend **1.37.5** má řádek: bez migrace (schéma 0102), výpočet dávky beze
  změny, report D6, `LATEST_APP_VERSION` 1.24.0.
* Dohled **1.15.14**; nejnovější APK dál **1.24.0**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_backend_1_37_5_d6_2026_10_06():
    # 🟡 V-1 (D7 + D8, 6. 10. 2026): přesné „teď" je v
    # test_d7d8_matice_2026_10_06.py; tady jen řádek 1.37.5 a „ne starší než".
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 5)
    entry = BACKEND_COMPATIBILITY["1.37.5"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "beze změny" in note
    assert "gb024-v22" in note and "1.24.0" in note


def test_dohled_1_15_14_apk_beze_zmeny_2026_10_06():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 14)  # 🟡 V-1: ne starší než
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 24, 0)  # 🟡 V-1 (U2): ne starší než


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
