"""Vydání U8 (16. 10. 2026) — matice verzí: dohled 1.16.1 · APK 1.30.0+42
(„+ → Jídlo bez katalogu“, „+ → 🤖 Jídlo s AI“, nejdřív katalog, shoda
s katalogem; větev u8-ai-jidlo-2026-10). Backend beze změny **1.39.0**;
`LATEST_APP_VERSION` → 1.30.0 jen v repu. Výpočet dávky, IOB, alarmy, sync
a schéma lokální databáze beze změny.

CO SE HLÍDÁ
-----------
* APK **1.30.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0, štítek AI u uložení do katalogu až s ≥ 1.38.0;
  popisuje U8-0 … U8-3.
* APK **1.29.2** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U8), že výpočet
  dávky / IOB / alarmy fungují, a doporučením 1.30.0; popis U7 zůstal.
* APK **1.29.1** zmiňuje u skenu oba kódy 503 (`off_rate_limited`
  i `off_unavailable`, U7-1b).
* APK **1.29.1** až **1.23.x** ⇒ ⚠️ starší s doporučením 1.30.0.
* Backend očekávaný beze změny **1.39.0**; dohled **1.16.1**.

Proti kódu PŘED U8 padají všechny kromě backendu (řádek 1.30.0 neexistuje).

⭐ 16. 10. 2026 odpoledne (U9, dohled 1.16.2 · APK 1.31.0 · backend 1.40.0):
přesná čísla přepnuta na „ne starší než“; 1.30.0 se nevydalo ⇒ ⚠️ starší
(`test_u9_matice_2026_10_16.py`), popis U8 v poznámce zůstává.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_30_0_je_aktualni_2026_10_16():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.30.0")
    entry = APP_COMPATIBILITY["1.30.0"]
    if v.CURRENT_APP_VERSION == "1.30.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "**≥ 1.38.0**" in note
    for kus in ("U8-0", "U8-1", "U8-2", "U8-3", "Jídlo bez katalogu",
                "Jídlo s AI", "odhad AI, potvrzeno vámi", "source=ai",
                "bez diakritiky", "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.30.0+42", "1.30.0")["needs_update"] is False


def test_apk_1_29_2_starsi_vydani_rika_co_chybi_2026_10_16():
    entry = APP_COMPATIBILITY["1.29.2"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U8", "Jídlo bez katalogu", "Jídlo s AI", "diakritiky",
                "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "Od vydání 1.30.0" in note
    assert "**1.30.0**" in note
    for kus in ("U7", "off_rate_limited", "off_unavailable", "PA-4"):
        assert kus in note, kus  # původní popis zůstal + oba kódy 503
    assert app_update_verdict("1.29.2+41", "1.30.0")["verdict"] == "needs_update"


def test_apk_1_29_1_zminuje_off_unavailable_2026_10_16():
    chybi = APP_COMPATIBILITY["1.29.1"]["prestava_fungovat"]
    assert "off_rate_limited" in chybi
    assert "off_unavailable" in chybi


def test_apk_starsi_doporuceni_1_30_0_2026_10_16():
    for verze in ("1.29.1", "1.29.0", "1.28.0", "1.27.0", "1.26.0", "1.25.1",
                  "1.25.0", "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.30.0**" in entry["note"], verze
        assert "(U8)" in entry["note"], verze


def test_backend_beze_zmeny_1_39_0_2026_10_16():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.39.0")
    assert BACKEND_COMPATIBILITY["1.39.0"]["verdict"] == v.VERDICT_OK


def test_dohled_1_16_1_2026_10_16():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.16.1")


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
