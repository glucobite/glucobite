"""Vydání U5 (11. 10. 2026) — matice verzí: backend 1.38.0 · dohled 1.15.21 ·
APK 1.28.0+38 (AI asistent katalogu přes „Sign in with ChatGPT"; větev
u5-ai-asistent-2026-10). Backend U5-1: `POST /meals/import?source=ai`,
`PUT /meals/{id}` se `source: 'manual'` (potvrzení člověkem, audit
`meal.ai_confirmed`); ⛔ bez migrace (schéma 0102), cache reportu beze změny.

CO SE HLÍDÁ
-----------
* APK **1.28.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0, původ AI a potvrzení až s ≥ 1.38.0 (se starším
  se návrh uloží jako import); výpočet dávky, IOB, alarmy beze změny; štítek
  jen u jídla samotného (U5-8 zrušen).
* APK **1.27.0** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U5), že výpočet
  dávky / IOB / alarmy fungují, a doporučením 1.28.0.
* APK **1.26.0** až **1.23.x** ⇒ ⚠️ starší s doporučením 1.28.0.
* Backend očekávaný **1.38.0** (✅ řádek s U5-1, bez migrace, cache
  `gb024-v25`, `LATEST_APP_VERSION` 1.28.0); dohled **1.15.21**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_28_0_je_aktualni_2026_10_12():
    # 🟡 V-1 (U6, APK 1.29.0, 13. 10. 2026): přesná čísla hlídá
    # `test_u6_matice_2026_10_13.py`; tady stav z doby vydání 1.28.0
    # (ne starší než, verdikt 1.28.0 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 28, 0)
    entry = APP_COMPATIBILITY["1.28.0"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "**≥ 1.38.0**" in note
    for kus in ("U5", "Sign in with ChatGPT", "Zeptat se ChatGPT",
                "jen do náhledu importu", "50 dotazů / 24 h",
                "Potvrdit hodnoty", "U5-8 zrušen", "beze změny",
                "source=ai", "uloží jako běžný import"):
        assert kus in note, kus
    # 🟡 V-1 (U6): verdikt proti tehdejší nejnovější 1.28.0 (ne proti
    # CURRENT_APP_VERSION) — beze změny.
    assert app_update_verdict("1.28.0+38", "1.28.0")["needs_update"] is False


def test_apk_1_27_0_starsi_vydani_rika_co_chybi_2026_10_12():
    entry = APP_COMPATIBILITY["1.27.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U5", "Sign in with ChatGPT", "Potvrdit hodnoty",
                "alarmy fungují"):
        assert kus in chybi, kus
    assert "**1.28.0**" in entry["note"]
    # Původní popis vydání 1.27.0 zůstal (U4, U4-K).
    for kus in ("U4", "U4-K", "odhad_ai"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.27.0+37", "1.28.0")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_28_0_2026_10_12():
    for verze in ("1.26.0", "1.25.1", "1.25.0", "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.28.0**" in entry["note"], verze


def test_backend_1_38_0_u5_1_2026_10_12():
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 38, 0)  # 🟡 V-1 (U6): ne starší než
    entry = BACKEND_COMPATIBILITY["1.38.0"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "Výpočet dávky **beze změny**" in note
    for kus in ("U5-1", "source=ai", "meal.ai_confirmed", "gb024-v25",
                "**1.28.0**", "1.15.21"):
        assert kus in note, kus
    # Předchozí řádek zůstal (dohled pozná i starší backend).
    assert BACKEND_COMPATIBILITY["1.37.9"]["verdict"] == v.VERDICT_OK


def test_dohled_1_15_21_2026_10_12():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 21)  # 🟡 V-1 (U6): ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
