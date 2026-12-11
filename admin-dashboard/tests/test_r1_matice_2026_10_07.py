"""Vydání R-1 (7. 10. 2026) — matice verzí: backend 1.37.7 · dohled 1.15.16
(APK beze změny 1.24.0).

CO SE HLÍDÁ
-----------
* Backend **1.37.7** má řádek: bez migrace (schéma 0102), výpočet dávky beze
  změny, report R-1 (texty po druhých očích), cache `gb024-v24`,
  `LATEST_APP_VERSION` 1.24.0.
* Dohled **1.15.16**; nejnovější APK dál **1.24.0**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_backend_1_37_7_r1_2026_10_07():
    # 🟡 V-1 (U2 + R2, 7. 10. 2026): přesné „teď" je v
    # test_u2_matice_2026_10_07.py; tady jen řádek 1.37.7 a „ne starší než".
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 7)
    entry = BACKEND_COMPATIBILITY["1.37.7"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "beze změny" in note
    assert "R-1" in note
    assert "gb024-v24" in note and "1.24.0" in note
    assert "1.15.16" in note


def test_dohled_1_15_16_apk_beze_zmeny_2026_10_07():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 16)  # 🟡 V-1 (U2): ne starší než
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 24, 0)  # 🟡 V-1 (U2): ne starší než


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
