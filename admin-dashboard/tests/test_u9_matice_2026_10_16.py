"""Vydání U9 (16. 10. 2026, incident přihlášení) — matice verzí: dohled 1.16.2 ·
backend 1.40.0 · APK 1.31.0+43 (větev u9-prihlaseni-prodluzovani-2026-10).

CO SE HLÍDÁ
-----------
* Backend **1.40.0** očekávaný, ✅, bez migrace (schéma 0103), popisuje
  klouzavou platnost (strop 365 dní, bez rotace) a `refresh_expires_at`.
* APK **1.31.0** nejnovější, ✅, „nic“ (G4c), popisuje žlutý pruh,
  červený pruh → přihlášení, notifikaci z pozadí; obsahuje U8.
* APK **1.30.0** (postaveno 16. 10. 12:08, ⛔ nevydáno — jako 1.27.0)
  ⇒ ⚠️ starší s tím, co chybí, a doporučením 1.31.0.
* APK **1.29.2** … **1.23.x** ⇒ ⚠️ starší s doporučením 1.31.0.
* Dohled **1.16.2**.

Proti kódu PŘED U9 padají všechny (řádky 1.31.0 / 1.40.0 neexistují,
dohled 1.16.1).

⭐ 16. 10. 2026 večer (U9-F1, dohled 1.16.3 · APK 1.31.1 · backend 1.40.1):
přesná čísla přepnuta na „ne starší než“; 1.31.0 je teď ⚠️ starší
(`test_u9_f1_matice_2026_10_16.py`), popis U9 v poznámce zůstává.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_backend_1_40_0_klouzava_platnost_2026_10_16():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.40.0")
    entry = BACKEND_COMPATIBILITY["1.40.0"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    for kus in ("0103", "bez migrace", "365 dní", "bez rotace",
                "refresh_expires_at", "1.31.0", "1.16.2", "beze změny"):
        assert kus in note, kus


def test_apk_1_31_0_je_aktualni_2026_10_16():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.31.0")
    entry = APP_COMPATIBILITY["1.31.0"]
    if v.CURRENT_APP_VERSION == "1.31.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("U9", "vyprší za X dní", "14 dní", "přihlášení",
                "odhlášeno od serveru", "⛔ ne ", "U8", "≥ 1.40.0",
                "≥ 1.36.0", "beze změny"):
        assert kus in note, kus
    assert app_update_verdict("1.31.0+43", "1.31.0")["needs_update"] is False


def test_apk_1_30_0_nevydano_starsi_2026_10_16():
    entry = APP_COMPATIBILITY["1.30.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    chybi = entry["prestava_fungovat"]
    for kus in ("nikdy nevydáno", "U9", "senzoru", "alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "808BB736A3ADF4FD" in note
    assert "**1.31.0**" in note
    assert "U8-0" in note  # původní popis zůstal
    assert app_update_verdict("1.30.0+42", "1.31.0")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_31_0_2026_10_16():
    for verze in ("1.29.2", "1.29.1", "1.29.0", "1.28.0", "1.27.0", "1.26.0",
                  "1.25.1", "1.25.0", "1.24.0", "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE), verze
        assert "**1.31.0**" in entry["note"], verze
        assert "(U9)" in entry["note"], verze


def test_dohled_1_16_2_2026_10_16():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.16.2")


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
