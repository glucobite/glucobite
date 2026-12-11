"""Vydání U2-F1 (7. 10. 2026) — matice verzí: backend 1.37.9 · dohled 1.15.18
· APK 1.25.1+35 (opravy po instalaci 1.25.0: F1-1 až F1-6;
docs/audit-overeni-2026-10-02/OPRAVY-U2-F1.md).

CO SE HLÍDÁ
-----------
* APK **1.25.1** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0, důvod nenabídnutí plně až s ≥ 1.37.8,
  „Zmrzlina 404" (F1-2) až s ≥ 1.37.9; výpočet dávky beze změny.
* APK **1.25.0** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (F1-1, F1-6 vč. stropu
  aktivního inzulinu a léčené hypo, F1-3, F1-5), že výpočet dávky / IOB / alarmy
  fungují, a doporučením 1.25.1.
* APK **1.24.0** a **1.23.x** ⇒ ⚠️ starší s doporučením 1.25.1.
* Backend **1.37.9** má řádek: bez migrace (schéma 0102), výpočet dávky beze
  změny, F1-2, F1-4, cache `gb024-v25` beze změny, `LATEST_APP_VERSION` →
  1.25.1, měření dotazů 8 / 10, dohled 1.15.18.
* Dohled **1.15.18**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_25_1_je_aktualni_2026_10_07():
    # 🟡 V-1 (U3, APK 1.26.0, 8. 10. 2026): přesná čísla hlídá
    # `test_u3_matice_2026_10_08.py`; tady stav z doby vydání 1.25.1
    # (ne starší než, verdikt 1.25.1 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 25, 1)
    entry = APP_COMPATIBILITY["1.25.1"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend" in note and "≥ 1.36.0" in note
    assert "≥ 1.37.8" in note and "≥ 1.37.9" in note
    for kus in ("F1-1", "F1-2", "F1-3", "F1-5", "F1-6", "beze změny",
                "strop aktivního", "léčená hypoglykémie"):
        assert kus in note, kus
    assert app_update_verdict("1.25.1+35", "1.25.1")["needs_update"] is False


def test_apk_1_25_0_starsi_vydani_rika_co_chybi_2026_10_07():
    entry = APP_COMPATIBILITY["1.25.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("F1-1", "F1-3", "F1-5", "F1-6", "stropu aktivního inzulinu",
                "léčené hypoglykémie", "alarmy fungují"):
        assert kus in chybi, kus
    assert "**1.25.1**" in entry["note"]
    # Původní popis vydání 1.25.0 zůstal (U2-1 až U2-4).
    for kus in ("U2-1", "U2-2", "U2-3", "U2-4"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.25.0+34", "1.25.1")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_25_1_2026_10_07():
    for verze in ("1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.25.1**" in entry["note"], verze


def test_backend_1_37_9_u2_f1_2026_10_07():
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 9)  # 🟡 V-1 (U5): ne starší než
    entry = BACKEND_COMPATIBILITY["1.37.9"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "Výpočet dávky **beze změny**" in note
    for kus in ("F1-2", "F1-4", "Zmrzlina 404", "gb024-v25", "beze změny",
                "**1.25.1**", "dotazů 8 / 10", "1.15.18"):
        assert kus in note, kus


def test_dohled_1_15_18_2026_10_07():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 18)  # 🟡 V-1 (U3): ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
