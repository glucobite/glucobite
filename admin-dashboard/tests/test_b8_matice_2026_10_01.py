"""B8 (1. 10. 2026) — matice verzí pro vydání backend 1.35.0 · dohled 1.15.6 ·
APK 1.22.0+30 (opravy auditu B8 + potraviny OFF/BLS).

CO SE HLÍDÁ
-----------
* APK **1.22.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c)
  a říká, že funguje s backendem 1.34.x i 1.35.0.
* APK **1.21.0** po vydání 1.22.0 ⇒ ⚠️ „starší vydání" s poznámkou, co jí
  konkrétně chybí (ochrana při přepnutí účtu B8-CGM / B8-AUTH, štítek BLS),
  že výpočet dávky / IOB / alarmy fungují, a doporučením 1.22.0.
* Žádné doporučení už neposílá na 1.21.0.
* Backend **1.35.0** má řádek: bez migrace (schéma 0095), BLS jen ručním
  importem, `OFF_CONTACT`, endpoint nenalezených, `LATEST_APP_VERSION` → 1.22.0.
* Dohled **1.15.6**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def test_apk_1_22_0_je_aktualni():
    # 🟡 noc audit 2. 10. 2026: 1.22.0 už NENÍ nejnovější (→ 1.23.0, ⚠️ starší
    # vydání — hlídá `test_noc_audit_matice_2026_10_02.py`). Tady zůstává to,
    # co z B8 platí dál: řádek 1.22.0 existuje, říká, že je kompatibilní
    # s backendem 1.34.x i 1.35.0, a proti sobě samé novou nepotřebuje.
    entry = APP_COMPATIBILITY["1.22.0"]
    note = entry["note"]
    assert "1.34.x" in note and "1.35.0" in note
    assert "beze změny" in note
    assert "BLS" in note
    assert app_update_verdict("1.22.0+30", "1.22.0")["needs_update"] is False


def test_apk_1_21_0_je_starsi_vydani_a_rika_co_chybi():
    entry = APP_COMPATIBILITY["1.21.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    # brána G4c: u OLDER_OK nesmí `prestava_fungovat` říkat „nic"
    assert entry.get("prestava_fungovat", "") != "nic"
    assert "přepnutí účtu" in entry["prestava_fungovat"]
    note = entry["note"]
    assert "přepnutí účtu" in note
    assert "IOB" in note and "alarmy" in note
    # noc audit 2. 10. 2026: doporučení se posunulo na **1.23.0** (1.22.0
    # zůstává v historii).
    assert "**1.23.0**" in note and "1.22.0" in note
    assert app_update_verdict("1.21.0+29", "1.22.0")["verdict"] == "needs_update"


def test_zadne_doporuceni_apk_neposila_na_1_21_0():
    for verze, entry in APP_COMPATIBILITY.items():
        note = entry["note"].replace('"\n', "")
        assert "pošlete člověku APK **1.21.0**" not in note, verze


def test_backend_1_35_0_bez_migrace_s_bls():
    # 🟡 noc audit 2. 10. 2026: očekávaný backend je už 1.36.0
    # (test_noc_audit_matice); řádek 1.35.0 platí dál.
    entry = BACKEND_COMPATIBILITY["1.35.0"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "Bez migrace" in note and "0095" in note
    assert "BLS" in note and "import_bls" in note
    assert "OFF_CONTACT" in note
    assert "/api/v1/foods/ops/not-found" in note
    assert "kos_neoveren" in note
    assert "1.22.0" in note


def test_dohled_1_15_6():
    # 🟡 noc audit 2. 10. 2026: dohled je od vydání 1.23.0 už 1.15.7 — přesné
    # číslo hlídá `test_noc_audit_matice_2026_10_02.py`; tady jen „ne starší než B8".
    assert tuple(int(x) for x in v.DASHBOARD_VERSION.split(".")) >= (1, 15, 6)


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
