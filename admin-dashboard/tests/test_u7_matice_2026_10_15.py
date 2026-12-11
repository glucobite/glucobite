"""Vydání U7 (15. 10. 2026) — matice verzí: backend 1.39.0 · dohled 1.16.0 ·
APK 1.29.2+41 (provozní opravy; větev u7-provozni-opravy-2026-10). Schéma
**0103** (U7-9: migrace 0103 — jen 2 nullable sloupce shadow tabulky, 90% interval
Modelu A); výpočet dávky, IOB, alarmy a sync beze změny.

CO SE HLÍDÁ
-----------
* APK **1.29.2** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0, věta o přetížené databázi výrobků až s ≥ 1.39.0;
  popisuje U7-1 (503 `off_rate_limited` + Zadat ručně) a PA-4.
* APK **1.29.1** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U7), že výpočet
  dávky / IOB / alarmy fungují, a doporučením 1.29.2; popis U6-F2 zůstal.
* APK **1.29.0** až **1.23.x** ⇒ ⚠️ starší s doporučením 1.29.2.
* Backend očekávaný **1.39.0** (✅ řádek s U7, migrace 0103, cache
  `gb024-v25`, `LATEST_APP_VERSION` 1.29.2); dohled **1.16.0**.

Proti kódu PŘED U7 padá všech 5 (řádky 1.29.2 / 1.39.0 neexistují).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_29_2_je_aktualni_2026_10_15():
    # 🟡 V-1 U8 (APK 1.30.0, 16. 10. 2026): přesná čísla hlídá
    # `test_u8_matice_2026_10_16.py`; tady stav z doby vydání 1.29.2
    # (ne starší než, verdikt 1.29.2 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 29, 2)
    entry = APP_COMPATIBILITY["1.29.2"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    assert entry["prestava_fungovat"] != ""
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "**≥ 1.39.0**" in note
    for kus in ("U7", "off_rate_limited", "Zadat ručně", "PA-4", "stejnou zásobu",
                "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.29.2+41", "1.29.2")["needs_update"] is False  # vůči 1.29.2


def test_apk_1_29_1_starsi_vydani_rika_co_chybi_2026_10_15():
    entry = APP_COMPATIBILITY["1.29.1"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U7", "503", "Bez spojení", "přetížená", "PA-4", "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.29.2**" in note
    assert "U6-F2" in note  # původní popis zůstal
    assert app_update_verdict("1.29.1+40", "1.29.2")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_29_2_2026_10_15():
    for verze in ("1.29.0", "1.28.0", "1.27.0", "1.26.0", "1.25.1", "1.25.0",
                  "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.29.2**" in entry["note"], verze


def test_backend_1_39_0_u7_2026_10_15():
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 39, 0)  # 🟡 V-1 U8: ne starší než
    entry = BACKEND_COMPATIBILITY["1.39.0"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    # U7-9 (15. 10. 2026): s migrací 0103 (jen 2 nullable sloupce shadow).
    assert "0103" in note and "migrace 0103" in note and "BEZ migrace" not in note
    assert "interval_90_low" in note and "nullable" in note
    for kus in ("off_rate_limited", "503", "/auth/logout", "kos_neoveren",
                "foods/", "gb024-v25", "**1.29.2**", "1.16.0"):
        assert kus in note, kus
    assert BACKEND_COMPATIBILITY["1.38.1"]["verdict"] == v.VERDICT_OK


def test_dohled_1_16_0_2026_10_15():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 16, 0)  # 🟡 V-1 U8: ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
