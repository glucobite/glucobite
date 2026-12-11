"""Vydání 3. 10. 2026 — matice verzí: backend 1.37.0 · dohled 1.15.9 · APK
1.24.0+33 (noc 3. 10. 2026 + OPR-2 R2–R8 + OPR-3).

CO SE HLÍDÁ
-----------
* APK **1.24.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0.
* APK **1.23.1** a **1.23.0** ⇒ ⚠️ „starší vydání" s tím, co jim chybí (B27.2,
  B25.4, R7, C2, C3), že výpočet dávky / IOB / alarmy fungují, a doporučením 1.24.0.
* Backend **1.37.0** má řádek: bez migrace (schéma 0102), R2 a R3 mění dávku,
  `LATEST_APP_VERSION` → 1.24.0, skripty po nasazení jen `--dry-run`.
* Dohled **1.15.9**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def test_apk_1_24_0_je_aktualni_2026_10_03():
    # 🟡 V-1 (U2, APK 1.25.0, 7. 10. 2026): přesná čísla hlídá
    # `test_u2_matice_2026_10_07.py`; tady stav z doby vydání 1.24.0.
    assert tuple(int(x) for x in v.CURRENT_APP_VERSION.split(".")) >= (1, 24, 0)
    entry = APP_COMPATIBILITY["1.24.0"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "R2" in note and "R3" in note
    assert app_update_verdict("1.24.0+33", "1.24.0")["needs_update"] is False


def test_apk_1_23_x_starsi_vydani_rika_co_chybi_2026_10_03():
    for verze in ("1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        chybi = entry["prestava_fungovat"]
        assert chybi != "nic"
        for kus in ("B27.2", "B25.4", "R7", "C2", "C3", "alarmy fungují"):
            assert kus in chybi, (verze, kus)
        assert "**1.24.0**" in entry["note"], verze
        assert app_update_verdict(f"{verze}+31", "1.24.0")["verdict"] == "needs_update"


def test_backend_1_37_0_bez_migrace_2026_10_03():
    # 🟡 vydání D1 (backend 1.37.1 / dohled 1.15.10, 3. 10. 2026): přesná čísla
    # hlídá `test_d1_matice_2026_10_03.py`; tady stav z doby vydání 1.37.0.
    assert tuple(int(x) for x in v.BACKEND_VERSION_EXPECTED.split(".")) >= (1, 37, 0)
    entry = BACKEND_COMPATIBILITY["1.37.0"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "R2" in note and "R3" in note
    assert "1.24.0" in note and "--dry-run" in note


def test_dohled_1_15_9_2026_10_03():
    # 🟡 vydání D1 (backend 1.37.1 / dohled 1.15.10, 3. 10. 2026): přesná čísla
    # hlídá `test_d1_matice_2026_10_03.py`; tady stav z doby vydání 1.37.0.
    assert tuple(int(x) for x in v.DASHBOARD_VERSION.split(".")) >= (1, 15, 9)


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
