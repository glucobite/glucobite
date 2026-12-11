"""UX 2. 10. 2026 večer — matice verzí pro vydání dohled 1.15.8 · APK
1.23.1+32 (tlačítko Korekce v kartě IOB a pod „+", křížek a vypínač rad ke
korekci; přání majitele po instalaci 1.23.0).

CO SE HLÍDÁ
-----------
* APK **1.23.1** je nejnovější, ✅, výslovně „nic nepřestává fungovat" (G4c),
  vyžaduje backend ≥ 1.36.0 a výpočet dávky / IOB / alarmy beze změny.
* APK **1.23.0** zůstává ✅ (1.23.1 mění jen rozložení Přehledu).
* Dohled **1.15.8**, backend se nemění (1.36.0).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, app_update_verdict


def test_apk_1_23_1_je_aktualni_2026_10_02():
    # 🟡 vydání 1.24.0 / backend 1.37.0 (3. 10. 2026): přesná čísla hlídá
    # `test_noc_3_10_matice_2026_10_03.py`; tady stav z doby vydání 1.23.x.
    assert tuple(int(x) for x in v.CURRENT_APP_VERSION.split(".")) >= (1, 23, 1)
    entry = APP_COMPATIBILITY["1.23.1"]
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    note = entry["note"]
    assert "1.36.0" in note and "Vyžaduje backend" in note
    assert "Korekce" in note and "křížek" in note
    assert "beze změny" in note
    assert app_update_verdict("1.23.1+32", "1.23.1")["needs_update"] is False


def test_apk_1_23_0_zustava_ok_2026_10_02():
    entry = APP_COMPATIBILITY["1.23.0"]
    # 🟡 vydání 1.24.0 / backend 1.37.0 (3. 10. 2026): přesná čísla hlídá
    # `test_noc_3_10_matice_2026_10_03.py`; tady stav z doby vydání 1.23.x.
    assert entry["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)


def test_dohled_1_15_8_backend_beze_zmeny_2026_10_02():
    # 🟡 vydání 1.24.0 / backend 1.37.0 (3. 10. 2026): přesná čísla hlídá
    # `test_noc_3_10_matice_2026_10_03.py`; tady stav z doby vydání 1.23.x.
    assert tuple(int(x) for x in v.DASHBOARD_VERSION.split(".")) >= (1, 15, 8)
    assert tuple(int(x) for x in v.BACKEND_VERSION_EXPECTED.split(".")) >= (1, 36, 0)


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
