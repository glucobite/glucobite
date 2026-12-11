"""Vydání U10 (16. 10. 2026 noc, vlastní pořadí a skrývání dlaždic pod „+“) —
matice verzí: dohled 1.16.4 · APK 1.31.2+45 · backend beze změny 1.40.1
(větev u10-poradi-plus-v2-2026-10; WIP e806adbf → cherry-pick d08dc26e).

CO SE HLÍDÁ
-----------
* APK **1.31.2** nejnovější, ✅, „nic“ (G4c), popisuje režim úprav,
  Hypo nejde skrýt, Obnovit výchozí, beze změny výpočtu dávky.
* APK **1.31.1** ⇒ ⚠️ starší s tím, co chybí (jen U10), doporučení 1.31.2.
* APK **1.31.0** … **1.23.0** ⇒ ⚠️ starší, doporučení 1.31.2 (původní
  poznámky zůstaly).
* Backend očekávaný beze změny **1.40.1**; dohled **1.16.4**.

Proti kódu PŘED U10 (main 03c66f02) padají všechny kromě backendu (řádek
1.31.2 neexistuje, 1.31.1 je ✅, dohled 1.16.3).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_31_2_je_aktualni_2026_10_16():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.31.2")
    entry = APP_COMPATIBILITY["1.31.2"]
    if v.CURRENT_APP_VERSION == "1.31.2":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("U10", "podržení", "Hypo (rychlá pomoc) nejde skrýt",
                "Obnovit výchozí", "omezit animace", "Skryté dlaždice: N",
                "≥ 1.36.0", "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.31.2+45", "1.31.2")["needs_update"] is False


def test_apk_1_31_1_starsi_chybi_jen_u10_2026_10_16():
    entry = APP_COMPATIBILITY["1.31.1"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    for kus in ("U10", "„+“", "chybí jen vlastní pořadí dlaždic pod",
                "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.31.2**" in note
    assert "(U9-F1, K-U8-2)" in note  # původní popis zůstal
    assert app_update_verdict("1.31.1+44", "1.31.2")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_31_2_2026_10_16():
    for verze in ("1.31.0", "1.30.0", "1.29.2", "1.29.1", "1.29.0", "1.28.0",
                  "1.27.0", "1.26.0", "1.25.1", "1.25.0", "1.24.0", "1.23.1",
                  "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.31.2**" in entry["note"], verze
        assert "(U10)" in entry["note"], verze
        assert "**1.31.1**" in entry["note"], verze  # U9-F1 zůstalo


def test_backend_beze_zmeny_1_40_1_2026_10_16():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.40.1")
    assert BACKEND_COMPATIBILITY["1.40.1"]["verdict"] == v.VERDICT_OK


def test_dohled_1_16_4_2026_10_16():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.16.4")


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
