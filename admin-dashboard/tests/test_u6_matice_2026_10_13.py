"""Vydání U6 (13. 10. 2026) — matice verzí: backend 1.38.1 · dohled 1.15.22 ·
APK 1.29.0+39 (opravy po testu U5 + fotky pro asistenta + texty karty dávky;
větev u6-asistent-foto-texty-2026-10). Backend U6-6: texty karty dávky
(`locales/cs.py`, 45 klíčů `bolus.*`) vykají a mají diakritiku; ⛔ bez
migrace (schéma 0102), výpočet dávky beze změny, cache reportu beze změny.

CO SE HLÍDÁ
-----------
* APK **1.29.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0, texty karty dávky ze serveru s vykáním až
  s ≥ 1.38.1; popisuje fotky (JPEG / PNG / WEBP / GIF přímo, ostatní
  převedené na PNG — U6-8; do 1,5 MB, jen v paměti, jeden dotaz),
  limit 300 / 24 h, opravu K-U5-1; výpočet dávky, IOB, alarmy beze změny.
* APK **1.28.0** ⇒ ⚠️ „starší vydání" s tím, co jí chybí (U6 vč. K-U5-1),
  že výpočet dávky / IOB / alarmy fungují, a doporučením 1.29.0.
  ⭐ Poznámka 1.28.0 už netvrdí „AI vidí jen název potraviny a porci"
  (nepravda — instrukce 1.28.0 zmiňovaly diabetes, K-U5-1).
* APK **1.27.0** až **1.23.x** ⇒ ⚠️ starší s doporučením 1.29.0.
* Backend očekávaný **1.38.1** (✅ řádek s U6-6, bez migrace, cache
  `gb024-v25`, `LATEST_APP_VERSION` 1.29.0); dohled **1.15.22**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _verze(t: str) -> tuple[int, ...]:
    return tuple(int(x) for x in t.split("."))


def test_apk_1_29_0_je_aktualni_2026_10_13():
    # 🟡 V-1 U6-F2 (APK 1.29.1, 13. 10. 2026 večer): přesná čísla hlídá
    # `test_u6_f2_matice_2026_10_13.py`; tady stav z doby vydání 1.29.0
    # (ne starší než, verdikt 1.29.0 OK nebo starší vydání).
    assert _verze(v.CURRENT_APP_VERSION) >= (1, 29, 0)
    entry = APP_COMPATIBILITY["1.29.0"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "Vyžaduje backend ≥ 1.36.0" in note
    assert "**≥ 1.38.1**" in note
    for kus in ("U6", "300 dotazů / 24 h", "K-U5-1", "bez diagnózy",
                "1,5 MB", "jen v paměti", "jen v jednom dotazu",
                "fotku, kterou sám přiloží", "Zobrazit / Skrýt",
                "beze změny", "staré texty serveru"):
        assert kus in note, kus
    assert app_update_verdict("1.29.0+39", "1.29.0")["needs_update"] is False


def test_apk_1_28_0_starsi_vydani_rika_co_chybi_2026_10_13():
    entry = APP_COMPATIBILITY["1.28.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    assert chybi != "nic"
    for kus in ("U6", "K-U5-1", "diabetes", "fotku", "50 dotazů / 24 h",
                "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.29.0**" in note
    # ⭐ Nepravdivá věta z vydání 1.28.0 je pryč (K-U5-1).
    assert "AI vidí jen název potraviny a porci" not in note
    assert "K-U5-1" in note
    # Původní popis vydání 1.28.0 zůstal (U5).
    for kus in ("U5", "Sign in with ChatGPT", "source=ai"):
        assert kus in note, kus
    assert app_update_verdict("1.28.0+38", "1.29.0")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_29_0_2026_10_13():
    for verze in ("1.27.0", "1.26.0", "1.25.1", "1.25.0", "1.24.0",
                  "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.29.0**" in entry["note"], verze


def test_backend_1_38_1_u6_6_2026_10_13():
    # 🟡 V-1 U7 (backend 1.39.0, 15. 10. 2026): ne starší než.
    assert _verze(v.BACKEND_VERSION_EXPECTED) >= (1, 38, 1)
    entry = BACKEND_COMPATIBILITY["1.38.1"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0102" in note and "BEZ migrace" in note
    assert "Výpočet dávky **beze změny**" in note
    for kus in ("U6-6", "bolus.*", "gb024-v25", "**1.29.0**", "1.15.22"):
        assert kus in note, kus
    # Předchozí řádek zůstal (dohled pozná i starší backend).
    assert BACKEND_COMPATIBILITY["1.38.0"]["verdict"] == v.VERDICT_OK


def test_dohled_1_15_22_2026_10_13():
    assert _verze(v.DASHBOARD_VERSION) >= (1, 15, 22)  # 🟡 V-1 U6-F2: ne starší než


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
