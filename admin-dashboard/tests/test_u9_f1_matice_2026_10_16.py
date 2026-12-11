"""Vydání U9-F1 (16. 10. 2026 večer) — matice verzí: dohled 1.16.3 ·
backend 1.40.1 · APK 1.31.1+44 (větev u9-f1-drobnosti-2026-10).

CO SE HLÍDÁ
-----------
* Backend **1.40.1** očekávaný, ✅, bez migrace (schéma 0103), popisuje
  best-effort posun platnosti (K-U9-3); 1.40.0 dál ✅.
* APK **1.31.1** nejnovější, ✅, „nic“ (G4c), popisuje pravdivý text o ChatGPT
  (názvy z katalogu, K-U8-2) a zrcadlo refresh cookie (K-U9-2).
* APK **1.31.0** ⇒ ⚠️ starší s tím, co jí chybí (text o katalogu, cookie)
  a doporučením 1.31.1.
* APK **1.30.0** … **1.23.x** ⇒ ⚠️ starší s doporučením 1.31.1.
* Dohled **1.16.3**.

⭐ 16. 10. 2026 noc (U10, dohled 1.16.4 · APK 1.31.2): přesná čísla přepnuta
na „ne starší než“; 1.31.1 je teď ⚠️ starší (`test_u10_matice_2026_10_16.py`).

Proti kódu PŘED U9-F1 (746ac739) padají všechny (řádky 1.31.1 / 1.40.1
neexistují, dohled 1.16.2).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_backend_1_40_1_best_effort_2026_10_16():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.40.1")
    entry = BACKEND_COMPATIBILITY["1.40.1"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    for kus in ("0103", "bez migrace", "best-effort", "200", "1.31.1",
                "1.16.3", "beze změny", "⛔ bez tokenu"):
        assert kus in note, kus
    assert BACKEND_COMPATIBILITY["1.40.0"]["verdict"] == v.VERDICT_OK


def test_apk_1_31_1_je_aktualni_2026_10_16():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.31.1")
    entry = APP_COMPATIBILITY["1.31.1"]
    if v.CURRENT_APP_VERSION == "1.31.1":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("U9-F1", "názvy jídel z katalogu", "ChatGPT", "zrcadlo",
                "≥ 1.36.0", "≥ 1.40.0", "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.31.1+44", "1.31.1")["needs_update"] is False


def test_apk_1_31_0_starsi_co_chybi_2026_10_16():
    entry = APP_COMPATIBILITY["1.31.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    for kus in ("U9-F1", "ChatGPT", "názvy jídel z katalogu", "cookie",
                "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.31.1**" in note
    assert "vyprší za X dní" in note  # původní popis U9 zůstal
    assert app_update_verdict("1.31.0+43", "1.31.1")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_31_1_2026_10_16():
    for verze in ("1.30.0", "1.29.2", "1.29.1", "1.29.0", "1.28.0", "1.27.0",
                  "1.26.0", "1.25.1", "1.25.0", "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.31.1**" in entry["note"], verze
        assert "(U9-F1)" in entry["note"], verze


def test_dohled_1_16_3_2026_10_16():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.16.3")


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
