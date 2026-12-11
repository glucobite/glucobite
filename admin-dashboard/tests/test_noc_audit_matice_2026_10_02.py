"""Noc audit (2. 10. 2026) — matice verzí pro vydání backend 1.36.0 · dohled
1.15.7 · APK 1.23.0+31 (noční medicínský audit 1.–2. 10. 2026 + OPR-1 +
Z-1/Z-5/Z-3).

CO SE HLÍDÁ
-----------
* APK **1.23.0** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  říká, že vyžaduje backend ≥ 1.36.0, a že výpočet dávky je u stávajících
  uživatelů beze změny kromě schválených stropů B2.
* APK **1.22.0** po vydání 1.23.0 ⇒ ⚠️ „starší vydání" s tím, co jí
  konkrétně chybí (Korekce, upozornění při korekci, nastavení IOB, „Na pero",
  Z-1 / Z-5, nadpis „Dávku jsem upravil" u upozornění 40 % TDD), že výpočet
  dávky / IOB / alarmy fungují, a doporučením 1.23.0.
* Žádné doporučení už neposílá na 1.22.0.
* Backend **1.36.0** má řádek: migrace 0096–0102 (schéma 0102) se zálohou,
  `LATEST_APP_VERSION` → 1.23.0, skripty po nasazení jen `--dry-run`.
* Dohled **1.15.7**.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def test_apk_1_23_0_je_aktualni_2026_10_02():
    # 🟡 2. 10. 2026 večer: nejnovější je od vydání 1.23.1 (UX) — přesné
    # číslo hlídá `test_ux_korekce_matice_2026_10_02.py`; 1.23.0 zůstává ✅.
    assert tuple(int(x) for x in v.CURRENT_APP_VERSION.split(".")) >= (1, 23, 0)
    entry = APP_COMPATIBILITY["1.23.0"]
    # 🟡 vydání 1.24.0 / backend 1.37.0 (3. 10. 2026): přesná čísla hlídá
    # `test_noc_3_10_matice_2026_10_03.py`; tady stav z doby vydání 1.23.x.
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "1.36.0" in note and "Vyžaduje backend" in note
    assert "30 U" in note and "40 % TDD" in note
    assert "Korekce" in note and "Na pero" in note
    assert "beze změny" in note
    assert app_update_verdict("1.23.0+31", "1.23.0")["needs_update"] is False


def test_apk_1_22_0_je_starsi_vydani_a_rika_co_chybi_2026_10_02():
    entry = APP_COMPATIBILITY["1.22.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    # brána G4c: u OLDER_OK nesmí `prestava_fungovat` říkat „nic"
    assert entry.get("prestava_fungovat", "") != "nic"
    assert "Korekce" in entry["prestava_fungovat"]
    note = entry["note"]
    assert "Dávku jsem upravil" in note and "B2-6" in note
    assert "Na pero" in note and "Korekce" in note
    assert "Z-1" in note and "Z-5" in note
    assert "IOB" in note and "alarmy" in note
    assert "**1.23.0**" in note
    assert app_update_verdict("1.22.0+30", "1.23.0")["verdict"] == "needs_update"


def test_zadne_doporuceni_apk_neposila_na_1_22_0_2026_10_02():
    for verze, entry in APP_COMPATIBILITY.items():
        note = entry["note"].replace('"\n', "")
        assert "pošlete člověku APK **1.22.0**" not in note, verze


def test_backend_1_36_0_migrace_0102_2026_10_02():
    # 🟡 vydání 1.24.0 / backend 1.37.0 (3. 10. 2026): přesná čísla hlídá
    # `test_noc_3_10_matice_2026_10_03.py`; tady stav z doby vydání 1.23.x.
    assert tuple(int(x) for x in v.BACKEND_VERSION_EXPECTED.split(".")) >= (1, 36, 0)
    entry = BACKEND_COMPATIBILITY["1.36.0"]
    assert entry["verdict"] == v.VERDICT_OK
    note = entry["note"]
    assert "0096–0102" in note and "0102" in note
    assert "zálohou" in note
    assert "1.23.0" in note
    assert "--dry-run" in note
    assert "prestavba_rozpadu_historie" in note
    assert "prepocet_nabehu_inzulinu" in note


def test_dohled_1_15_7_2026_10_02():
    # 🟡 2. 10. 2026 večer: od vydání 1.23.1 je dohled 1.15.8 — přesné číslo
    # hlídá `test_ux_korekce_matice_2026_10_02.py`; tady „ne starší než 1.15.7".
    assert tuple(int(x) for x in v.DASHBOARD_VERSION.split(".")) >= (1, 15, 7)


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
