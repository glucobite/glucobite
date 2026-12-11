"""Vydání U6-F2 (13. 10. 2026 večer) — matice verzí: dohled 1.15.23 ·
APK 1.29.1+40 (oprava zobrazení karty dávky: tlačítko „Zobrazit / Skrýt
výpočet“ je vidět, řádek rozpisu u nuly „0.0“ místo „+-0.0“; větev
u6-f2-tlacitko-rozpisu-2026-10, commit 12adde1f). Backend beze změny
**1.38.1**; `LATEST_APP_VERSION` → 1.29.1 jen v repu (server ho začne
hlásit až s dalším nasazením backendu — vzor 1.27.0 / 1.26.0).

CO SE HLÍDÁ
-----------
* APK **1.29.1** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0 (texty karty ze serveru s vykáním ≥ 1.38.1);
  popisuje opravu tlačítka (`onPrimaryContainer`, kontrast ≥ 4,5 : 1)
  a „0.0“; výpočet dávky, IOB, alarmy beze změny.
* APK **1.29.0** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U6-F2), že
  výpočet dávky / IOB / alarmy fungují, a doporučením 1.29.1; původní popis
  U6 zůstal.
* APK **1.28.0** až **1.23.x** ⇒ ⚠️ starší s doporučením 1.29.1.
* Backend očekávaný beze změny **1.38.1**; dohled **1.15.23**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_29_1_je_aktualni_2026_10_13():
    # 🟡 V-1 U7 (APK 1.29.2, 15. 10. 2026): přesná čísla hlídá
    # `test_u7_matice_2026_10_15.py`; tady stav z doby vydání 1.29.1
    # (ne starší než, verdikt 1.29.1 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 29, 1)
    entry = APP_COMPATIBILITY["1.29.1"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "**≥ 1.38.1**" in note
    for kus in ("U6-F2", "Zobrazit / ", "Skrýt výpočet", "onPrimaryContainer",
                "≥ 4,5 : 1", "„0.0“", "„+-0.0“", "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.29.1+40", "1.29.1")["needs_update"] is False  # vůči 1.29.1


def test_apk_1_29_0_starsi_vydani_rika_co_chybi_2026_10_13():
    entry = APP_COMPATIBILITY["1.29.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U6-F2", "Zobrazit / Skrýt výpočet", "není vidět", "+-0.0",
                "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.29.1**" in note
    # Původní popis vydání 1.29.0 zůstal (U6).
    for kus in ("U6-1", "U6-5", "U6-6", "U6-7", "K-U5-1"):
        assert kus in note, kus
    assert app_update_verdict("1.29.0+39", "1.29.1")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_29_1_2026_10_13():
    for verze in ("1.28.0", "1.27.0", "1.26.0", "1.25.1", "1.25.0", "1.24.0",
                  "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.29.1**" in entry["note"], verze


def test_backend_beze_zmeny_1_38_1_2026_10_13():
    # U6-F2 je jen mobil ⇒ očekávaný backend zůstává 1.38.1 (řádek beze změny).
    # 🟡 V-1 U7 (backend 1.39.0): ne starší než; řádek 1.38.1 zůstal OK.
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 38, 1)
    assert BACKEND_COMPATIBILITY["1.38.1"]["verdict"] == v.VERDICT_OK


def test_dohled_1_15_23_2026_10_13():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 23)  # 🟡 V-1 U7: ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
