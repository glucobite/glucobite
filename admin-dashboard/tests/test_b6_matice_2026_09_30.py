"""B6 (30. 9. 2026) — matice verzí pro vydání backend 1.34.0 · dohled 1.15.4 ·
APK 1.20.0+28 · widget 1.28.1.

CO SE HLÍDÁ
-----------
* Widget **1.28.0** se 30. 9. přeložil, ale pozadí vyšlo 32 333 B (riziko
  Out Of Memory) ⇒ ⛔ nikdy nenasazen, nahrazen **1.28.1**. Řádek v matici
  zůstává (verze je v ``CHANGELOG-WIDGET.md`` a test „matice bez děr" ji chce),
  ⛔ ale nesmí svítit ✅ — kdyby ho hodinky přece hlásily, dohled má říct
  pravdu: ⛔ známá závada + „nahraj 1.28.1".
* 1.26.0 / 1.27.0 zůstávají ⛔ známá závada a posílají na **1.28.1**
  (⛔ ne na nevydanou 1.28.0).
* APK **1.19.0** po vydání 1.20.0 ⇒ ⚠️ „starší vydání" s poznámkou, co
  konkrétně chybí (brána G4c), a doporučením 1.20.0.
* Backend **1.34.0** má řádek a zmiňuje migraci 0095.
"""
from __future__ import annotations

import app.versions as v
from app.versions import (
    APP_COMPATIBILITY,
    BACKEND_COMPATIBILITY,
    WIDGET_COMPATIBILITY,
    app_update_verdict,
    widget_version_verdict,
)


def test_widget_1_28_0_nikdy_nenasazeny_neni_zeleny():
    entry = WIDGET_COMPATIBILITY["1.28.0"]
    assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE
    note = entry["note"]
    assert "nikdy nenasazeno" in note
    assert "1.28.1" in note
    result = widget_version_verdict("1.28.0", None)
    assert "✅" not in result["icon"]
    assert "závada" in result["label"]


def test_widget_1_28_1_je_cilova_verze():
    # 🟡 23. 10. 2026 (W-CIF → F9 dohled 1.17.3): 1.28.1 už NENÍ nejnovější
    # (→ 1.29.1, ⚠️ starší vydání — hlídá `test_f9_matice_2026_10_23.py`).
    # 🟡 23. 10. 2026 večer (W-CIF 2 → F9 dohled 1.17.4): aktuální je 1.30.0;
    # asserty níž platí beze změny (hlídají jen „ne-závadová“ a „≥ 1.28.1“).
    # Tady zůstává to, co z B6 platí dál: 1.28.1 je ⛔ ne-závadová (✅ nebo
    # ⚠️ starší) a aktuální widget není starší než 1.28.1.
    assert tuple(int(x) for x in v.CURRENT_WIDGET_VERSION.split(".")) >= (1, 28, 1)
    assert WIDGET_COMPATIBILITY["1.28.1"]["verdict"] in (v.VERDICT_OK, v.VERDICT_OLDER_OK)


def test_widget_1_26_a_1_27_posilaji_na_1_28_1():
    for verze in ("1.26.0", "1.27.0"):
        entry = WIDGET_COMPATIBILITY[verze]
        assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE, verze
        assert "Out Of Memory" in entry["note"], verze
        assert "Nahrajte 1.28.1" in entry["note"], verze
        # ⛔ nikdy „nahraj 1.28.0" — ta verze na hodinky nesmí
        assert "Nahrajte 1.28.0" not in entry["note"], verze


def test_zadna_poznamka_widgetu_neposila_na_nevydanou_1_28_0():
    for verze, entry in WIDGET_COMPATIBILITY.items():
        assert "Nahrajte 1.28.0" not in entry["note"], verze
        assert "oprava 1.28.0." not in entry["note"], verze


def test_apk_1_19_0_je_starsi_vydani_a_rika_co_chybi():
    entry = APP_COMPATIBILITY["1.19.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    # brána G4c: u OLDER_OK nesmí `prestava_fungovat` říkat „nic"
    assert entry.get("prestava_fungovat", "") != "nic"
    note = entry["note"]
    assert "pera" in note and "IOB" in note
    assert "1.20.0" in note


def test_apk_1_20_0_je_aktualni_a_1_19_0_potrebuje_novou():
    # 🟡 B7 (30. 9. 2026): 1.20.0 už NENÍ nejnovější (→ 1.21.0, ⚠️ starší
    # vydání — hlídá `test_b7_matice_2026_09_30.py`). Tady zůstává to, co
    # z B6 platí dál: řádek 1.20.0 existuje a proti ní 1.19.0 potřebuje novou.
    assert "1.20.0" in APP_COMPATIBILITY
    assert app_update_verdict("1.19.0+27", "1.20.0")["needs_update"] is True
    assert app_update_verdict("1.20.0+28", "1.20.0")["needs_update"] is False


def test_zadne_doporuceni_apk_neposila_na_1_19_0():
    for verze, entry in APP_COMPATIBILITY.items():
        assert "pošlete člověku APK **1.19.0**" not in entry["note"], verze


def test_backend_1_34_0_ma_radek_s_migraci_0095():
    # 🟡 B7: `BACKEND_VERSION_EXPECTED` je od B7 1.34.1 (hlídá
    # `test_versions_2026_09_02.py` proti changelogu) — řádek 1.34.0 zůstává.
    entry = BACKEND_COMPATIBILITY["1.34.0"]
    assert entry["verdict"] == v.VERDICT_OK
    assert "0095" in entry["note"]
    assert "1.20.0" in entry["note"]


def test_dohled_1_15_4():
    # 🟡 B7: dohled je od B7 1.15.5 — přesné číslo hlídá
    # `test_versions_2026_09_02.py` proti changelogu; tady jen „ne starší než B6".
    assert tuple(int(x) for x in v.DASHBOARD_VERSION.split(".")) >= (1, 15, 4)


# U12 / D2 A (18. 10. 2026): starší APK jsou od K-U11-1 „⛔ známá závada" ⇒
# „older_ok" se tu bere jako „ne lepší než older_ok" (older_ok NEBO known_issue).

# EOF buffer for OneDrive integrity.
# ..............................................
