"""Vydání U2 + R2 (7. 10. 2026) — matice verzí: backend 1.37.8 · dohled 1.15.17
· APK 1.25.0+34 (balík U2: U2-1 až U2-4; přílepek R2: R2-a až R2-d).

CO SE HLÍDÁ
-----------
* APK **1.25.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0, důvod nenabídnutí plně až s backendem ≥ 1.37.8.
* APK **1.24.0** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U2-1 až U2-4), že
  výpočet dávky / IOB / alarmy fungují, a doporučením 1.25.0.
* Backend **1.37.8** má řádek: bez migrace (schéma 0102), výpočet dávky beze
  změny, aditivní pole `historie_nabidka` (U2-1), report R2, cache
  `gb024-v25`, `LATEST_APP_VERSION` → 1.25.0, dohled 1.15.17.
* Dohled **1.15.17**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_25_0_je_aktualni_2026_10_07():
    # 🟡 V-1 (U2-F1, APK 1.25.1, 7. 10. 2026): přesná čísla hlídá
    # `test_u2_f1_matice_2026_10_07.py`; tady stav z doby vydání 1.25.0
    # (ne starší než, verdikt 1.25.0 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 25, 0)
    entry = APP_COMPATIBILITY["1.25.0"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "≥ 1.37.8" in note
    for kus in ("U2-1", "U2-2", "U2-3", "U2-4", "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.25.0+34", "1.25.0")["needs_update"] is False


def test_apk_1_24_0_starsi_vydani_rika_co_chybi_2026_10_07():
    entry = APP_COMPATIBILITY["1.24.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U2-1", "U2-2", "U2-3", "U2-4", "alarmy fungují"):
        assert kus in chybi, kus
    assert "**1.25.0**" in entry["note"]
    assert app_update_verdict("1.24.0+33", "1.25.0")["verdict"] == "needs_update"


def test_apk_1_23_x_doporuceni_1_25_0_2026_10_07():
    for verze in ("1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.25.0**" in entry["note"], verze


def test_backend_1_37_8_u2_r2_2026_10_07():
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 8)  # 🟡 V-1 (U2-F1): ne starší než
    entry = BACKEND_COMPATIBILITY["1.37.8"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "Výpočet dávky **beze změny**" in note
    assert "historie_nabidka" in note and "U2-1" in note
    for kus in ("R2-a", "R2-b", "R2-c", "R2-d"):
        assert kus in note, kus
    assert "gb024-v25" in note and "1.25.0" in note
    assert "1.15.17" in note


def test_dohled_1_15_17_2026_10_07():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 17)  # 🟡 V-1 (U2-F1): ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
