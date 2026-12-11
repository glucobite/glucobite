"""Vydání U15 (19. 10. 2026, „rizika a drobnosti“) — matice verzí: dohled
1.17.1 · APK 1.34.0+48 · backend 1.43.0 (větev u15-rizika-drobnosti-2026-10).

CO SE HLÍDÁ
-----------
* APK **1.34.0** nejnovější, ✅, „nic“ (G4c), popisuje K-U10-1, čárku
  v notifikacích, tlačítka bez rodu; výpočet dávky beze změny.
* APK **1.33.0** ⇒ ⚠️ starší (``older_ok``, ⛔ ne známá závada) s tím, co
  chybí (U15), doporučení 1.34.0; původní popis U14 zůstal.
* Backend očekávaný **1.43.0** (✅ řádek existuje, 1.42.0 zůstává ✅);
  dohled **1.17.1**.

Proti kódu PŘED U15 (dohled 1.17.0) padají všechny — řádek 1.34.0 ani
backend 1.43.0 neexistují, 1.33.0 je ✅, dohled 1.17.0.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_34_0_je_aktualni_2026_10_19():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.34.0")
    entry = APP_COMPATIBILITY["1.34.0"]
    if v.CURRENT_APP_VERSION == "1.34.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("K-U10-1", "Hypo", "K-U14-2", "U3", "beze změny", "≥ 1.36.0"):
        assert kus in note, kus
    assert app_update_verdict("1.34.0+48", "1.34.0")["needs_update"] is False


def test_apk_1_33_0_starsi_chybi_u15_2026_10_19():
    entry = APP_COMPATIBILITY["1.33.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.34.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK
        assert "Známá závada" not in entry["note"]
    chybi = entry["prestava_fungovat"]
    for kus in ("U15", "K-U10-1", "čárky", "rodové",
                "výpočet dávky, IOB a alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.34.0**" in note
    assert "Je to tatáž dávka" in note  # původní popis U14 zůstal
    assert app_update_verdict("1.33.0+47", "1.34.0")["verdict"] == "needs_update"


def test_backend_1_43_0_2026_10_19():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.43.0")
    entry = BACKEND_COMPATIBILITY["1.43.0"]
    assert entry["verdict"] == v.VERDICT_OK
    assert "1.34.0" in entry["note"]
    assert "beze změny" in entry["note"]
    assert BACKEND_COMPATIBILITY["1.42.0"]["verdict"] == v.VERDICT_OK


def test_dohled_1_17_1_2026_10_19():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.1")
