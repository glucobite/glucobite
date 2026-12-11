"""Vydání U4 (11. 10. 2026) — matice verzí: dohled 1.15.20 · APK 1.27.0+37
(vykání dokončeno mimo ARB, data podle jazyka, tlumená šedá v tmavém režimu;
U4-K prompt pro AI v importu katalogu; větev u4-vykani-katalog-2026-10).
Backend beze změny **1.37.9**; `LATEST_APP_VERSION` → 1.27.0 jen v repu
(server ho začne hlásit až s dalším nasazením backendu — vzor 1.23.1 / 1.26.0).

CO SE HLÍDÁ
-----------
* APK **1.27.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0; obsah U4 + U4-K (odhad, `odhad_ai`); výpočet
  dávky, IOB, alarmy a sync beze změny; jednorázové přenasazení připomínek.
* APK **1.26.0** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U4, U4-K), že
  výpočet dávky / IOB / alarmy fungují, a doporučením 1.27.0.
* APK **1.25.1**, **1.25.0**, **1.24.0** a **1.23.x** ⇒ ⚠️ starší
  s doporučením 1.27.0.
* Backend očekávaný beze změny **1.37.9**; dohled **1.15.20**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_27_0_je_aktualni_2026_10_11():
    # 🟡 V-1 (U5, APK 1.28.0, 11. 10. 2026): přesná čísla hlídá
    # `test_u5_matice_2026_10_12.py`; tady stav z doby vydání 1.27.0
    # (ne starší než, verdikt 1.27.0 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 27, 0)
    entry = APP_COMPATIBILITY["1.27.0"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend" in note and "≥ 1.36.0" in note
    for kus in ("U4", "U4-K", "Vykání", "(odhad)", "odhad_ai",
                "jednou přenasadí", "beze změny"):
        assert kus in note, kus
    # 🟡 V-1 (U5): verdikt proti tehdejší nejnovější 1.27.0 (ne proti
    # CURRENT_APP_VERSION) — beze změny.
    assert app_update_verdict("1.27.0+37", "1.27.0")["needs_update"] is False


def test_apk_1_26_0_starsi_vydani_rika_co_chybi_2026_10_11():
    entry = APP_COMPATIBILITY["1.26.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U4", "U4-K", "tyká", "alarmy fungují"):
        assert kus in chybi, kus
    assert "**1.27.0**" in entry["note"]
    # Původní popis vydání 1.26.0 zůstal (U3-1 až U3-5).
    for kus in ("U3-1", "U3-2", "U3-3", "U3-4", "U3-5"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.26.0+36", "1.27.0")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_27_0_2026_10_11():
    for verze in ("1.25.1", "1.25.0", "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.27.0**" in entry["note"], verze


def test_backend_beze_zmeny_1_37_9_2026_10_11():
    # U4 je jen mobil ⇒ očekávaný backend zůstává 1.37.9 (řádek matice beze změny).
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 37, 9)  # 🟡 V-1 (U5): ne starší než
    assert BACKEND_COMPATIBILITY["1.37.9"]["verdict"] == v.VERDICT_OK


def test_dohled_1_15_20_2026_10_11():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 20)  # 🟡 V-1 (U5): ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
