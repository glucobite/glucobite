"""Vydání U3 (8. 10. 2026) — matice verzí: dohled 1.15.19 · APK 1.26.0+36
(mobilní drobnosti U3-1 až U3-5; větev u3-mobil-drobnosti-2026-10).
Backend beze změny **1.37.9** (nasazený 8. 10.); `LATEST_APP_VERSION` → 1.26.0
jen v repu (server ho začne hlásit až s dalším nasazením backendu — vzor 1.23.1).

CO SE HLÍDÁ
-----------
* APK **1.26.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0; obsah U3-1 až U3-5; výpočet dávky, IOB, alarmy
  a sync beze změny.
* APK **1.25.1** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U3-1 až U3-5), že
  výpočet dávky / IOB / alarmy fungují, a doporučením 1.26.0.
* APK **1.25.0**, **1.24.0** a **1.23.x** ⇒ ⚠️ starší s doporučením 1.26.0.
* Backend očekávaný beze změny **1.37.9**; dohled **1.15.19**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_26_0_je_aktualni_2026_10_08():
    # 🟡 V-1 (U4, APK 1.27.0, 11. 10. 2026): přesná čísla hlídá
    # `test_u4_matice_2026_10_11.py`; tady stav z doby vydání 1.26.0
    # (ne starší než, verdikt 1.26.0 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 26, 0)
    entry = APP_COMPATIBILITY["1.26.0"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend" in note and "≥ 1.36.0" in note
    for kus in ("U3-1", "U3-2", "U3-3", "U3-4", "U3-5", "Ruční glykémie v Deníku",
                "vyká", "beze změny", "Jan / Novák"):
        assert kus in note, kus
    assert app_update_verdict("1.26.0+36", "1.26.0")["needs_update"] is False


def test_apk_1_25_1_starsi_vydani_rika_co_chybi_2026_10_08():
    entry = APP_COMPATIBILITY["1.25.1"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U3-1", "U3-2", "U3-3", "U3-4", "U3-5", "Deníku",
                "alarmy fungují"):
        assert kus in chybi, kus
    assert "**1.26.0**" in entry["note"]
    # Původní popis vydání 1.25.1 zůstal (F1-1 až F1-6).
    for kus in ("F1-1", "F1-2", "F1-3", "F1-5", "F1-6"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.25.1+35", "1.26.0")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_26_0_2026_10_08():
    for verze in ("1.25.0", "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.26.0**" in entry["note"], verze


def test_backend_beze_zmeny_1_37_9_2026_10_08():
    # U3 je jen mobil ⇒ očekávaný backend zůstává 1.37.9 (řádek matice beze změny).
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 9)  # 🟡 V-1 (U5): ne starší než
    assert BACKEND_COMPATIBILITY["1.37.9"]["verdict"] == v.VERDICT_OK


def test_dohled_1_15_19_2026_10_08():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 19)  # 🟡 V-1 (U4): ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
