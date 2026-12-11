"""B7 (30. 9. 2026) — matice verzí pro vydání backend 1.34.1 · dohled 1.15.5 ·
APK 1.21.0+29 (drobnosti podle testera č. 1).

CO SE HLÍDÁ
-----------
* APK **1.21.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c)
  a říká, že je plně kompatibilní s backendem 1.34.x.
* APK **1.20.0** po vydání 1.21.0 ⇒ ⚠️ „starší vydání" s poznámkou, co jí
  konkrétně chybí (jen drobnosti zobrazení — prostřik pera nejde skrýt…),
  že výpočet dávky / IOB / alarmy fungují, a doporučením 1.21.0.
* Backend **1.34.1** má řádek: bez migrace (schéma 0095), Health Connect
  volitelný, `LATEST_APP_VERSION` → 1.21.0.
* Dohled **1.15.5**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def test_apk_1_21_0_je_aktualni():
    # 🟡 B8 (1. 10. 2026): 1.21.0 už NENÍ nejnovější (→ 1.22.0, ⚠️ starší
    # vydání — hlídá `test_b8_matice_2026_10_01.py`). Tady zůstává to, co
    # z B7 platí dál: řádek 1.21.0 existuje, říká, že je kompatibilní
    # s backendem 1.34.x, a proti sobě samé novou nepotřebuje.
    entry = APP_COMPATIBILITY["1.21.0"]
    assert "1.34" in entry["note"] and "beze změny" in entry["note"]
    assert app_update_verdict("1.21.0+29", "1.21.0")["needs_update"] is False


def test_apk_1_20_0_je_starsi_vydani_a_rika_co_chybi():
    entry = APP_COMPATIBILITY["1.20.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    # brána G4c: u OLDER_OK nesmí `prestava_fungovat` říkat „nic"
    assert entry.get("prestava_fungovat", "") != "nic"
    note = entry["note"]
    assert "prostřik" in note and "zobrazení" in note
    assert "IOB" in note and "alarmy" in note
    # B8: doporučení se posunulo na **1.22.0** (1.21.0 zůstává v historii).
    # 🟡 noc audit 2. 10. 2026: posun dál na **1.23.0** (1.22.0 v historii).
    assert "**1.23.0**" in note and "1.21.0" in note and "1.22.0" in note
    assert app_update_verdict("1.20.0+28", "1.21.0")["verdict"] == "needs_update"


def test_zadne_doporuceni_apk_neposila_na_1_20_0():
    for verze, entry in APP_COMPATIBILITY.items():
        assert "pošlete člověku APK **1.20.0**" not in entry["note"], verze


def test_backend_1_34_1_bez_migrace():
    # B8: očekávaný backend je už 1.35.0 (test_b8_matice); řádek 1.34.1 platí dál.
    entry = BACKEND_COMPATIBILITY["1.34.1"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "Bez migrace" in note and "0095" in note
    assert "Health Connect" in note
    assert "1.21.0" in note


def test_dohled_1_15_5():
    # 🟡 B8: dohled je od B8 1.15.6 — přesné číslo hlídá
    # `test_versions_2026_09_02.py` proti changelogu; tady jen „ne starší než B7".
    assert tuple(int(x) for x in v.DASHBOARD_VERSION.split(".")) >= (1, 15, 5)


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
