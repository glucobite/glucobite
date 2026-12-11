"""Vydání F9 (23. 10. 2026, „darování dat“) — matice verzí: dohled 1.17.4 ·
APK 1.35.0+49 · backend 1.46.0 (větev f9-darovani-dat-2026-10).

🔢 23. 10. 2026: přečíslováno z backend 1.44.0 / dohled 1.17.2 na 1.45.0 / 1.17.3 —
1.44.0 / 1.17.2 je souběžný W-CIF (ciferník) na ``main``; majitel „ano precislovat
a spojit“. Řádek backend 1.44.0 (W-CIF) hlídá ``test_wcif_matice_2026_10_23.py``.
🔢 23. 10. 2026 večer: PODRUHÉ přečíslováno na 1.46.0 / 1.17.4 — souběžný W-CIF 2
na ``main`` mezitím vydal a nasadil backend 1.45.0 / dohled 1.17.3 (+ widget 1.30.0).
Řádek backend 1.45.0 (W-CIF 2) hlídá ``test_wcif2_matice_2026_10_23.py``. Vědomě
upraveno: čísla F9 1.45.0 → 1.46.0, 1.17.3 → 1.17.4 a widget 1.29.1 → 1.30.0
(aktuální widget je od W-CIF 2 1.30.0; 1.29.1 i 1.29.0 jsou ⚠️ starší). Podstata
testů (co se hlídá) beze změny.

CO SE HLÍDÁ
-----------
* APK **1.35.0** nejnovější, ✅, „nic“ (G4c), popisuje darování dat, výchozí
  vypnuto (DK11), starší server; výpočet dávky beze změny.
* APK **1.34.0** ⇒ ⚠️ starší (``older_ok``, ⛔ ne známá závada) s tím, co
  chybí (F9), doporučení 1.35.0; původní popis U15 zůstal.
* Backend očekávaný **1.46.0** (✅ řádek, schéma 0105, obsahuje i W-CIF a W-CIF 2;
  1.45.0, 1.44.0 a 1.43.0 zůstávají ✅); dohled **1.17.4**.
* Widget **1.30.0** aktuální ✅; 1.29.1 / 1.29.0 / 1.28.1 ⚠️ starší;
  1.26.0–1.28.0 ⛔ známá závada (OOM) beze změny.

Proti kódu PŘED F9 (dohled 1.17.3 W-CIF 2) padají — řádek 1.35.0 ani backend
1.46.0 neexistují, 1.34.0 je ✅, dohled 1.17.3, widget 1.28.1 bez řádku 1.30.0.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_35_0_je_aktualni_2026_10_23():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.35.0")
    entry = APP_COMPATIBILITY["1.35.0"]
    if v.CURRENT_APP_VERSION == "1.35.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("Darování dat", "VYPNUTO", "DK11", "< 1.46.0", "beze změny", "≥ 1.36.0"):
        assert kus in note, kus
    assert app_update_verdict("1.35.0+49", "1.35.0")["needs_update"] is False


def test_apk_1_34_0_starsi_chybi_f9_2026_10_23():
    entry = APP_COMPATIBILITY["1.34.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.35.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK
        assert "Známá závada" not in entry["note"]
    chybi = entry["prestava_fungovat"]
    for kus in ("F9", "darování dat", "výpočet dávky, IOB a alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.35.0**" in note
    assert "K-U10-1" in note  # původní popis U15 zůstal
    assert app_update_verdict("1.34.0+48", "1.35.0")["verdict"] == "needs_update"


def test_backend_1_46_0_2026_10_23():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.46.0")
    entry = BACKEND_COMPATIBILITY["1.46.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("1.35.0", "beze změny", "0105", "VYPNUTO", "donation_export_monitor",
                "GARMIN_CIFERNIK_DATA", "last_bolus_ago_s", "1.17.4"):
        assert kus in entry["note"], kus
    # W-CIF 2 1.45.0, W-CIF 1.44.0 a U15 1.43.0 zůstávají ✅ (konvence matice backendu).
    assert BACKEND_COMPATIBILITY["1.45.0"]["verdict"] == v.VERDICT_OK
    assert "1.46.0" in BACKEND_COMPATIBILITY["1.45.0"]["note"]
    assert BACKEND_COMPATIBILITY["1.44.0"]["verdict"] == v.VERDICT_OK
    assert "1.46.0" in BACKEND_COMPATIBILITY["1.44.0"]["note"]
    assert BACKEND_COMPATIBILITY["1.43.0"]["verdict"] == v.VERDICT_OK


def test_dohled_1_17_4_2026_10_23():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.4")


# ⌚ Matice widgetu (převzato z W-CIF / W-CIF 2, majitel 23. 10. varianta „a").
# Proti dohledu 1.17.3 z main padají: CURRENT_WIDGET_VERSION byla 1.28.1,
# řádky 1.29.0 / 1.29.1 / 1.30.0 chyběly a 1.28.1 byla ✅.
# 🔢 23. 10. 2026 večer: aktuální widget 1.29.1 → 1.30.0 (W54, nahrán u majitele).


def test_widget_1_30_0_je_aktualni_2026_10_23():
    assert _v(v.CURRENT_WIDGET_VERSION) >= _v("1.30.0")
    entry = v.WIDGET_COMPATIBILITY["1.30.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("bolus", "GB DATA", "GlucoBite Face", "1.45.0", "29 816 B"):
        assert kus in entry["note"], kus


def test_widget_1_29_1_starsi_chybi_bolus_2026_10_23():
    entry = v.WIDGET_COMPATIBILITY["1.29.1"]
    assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
    for kus in ("GB DATA", "GlucoBite Face", "_data()", "29 638 B", "bolus", "**1.30.0**"):
        assert kus in entry["note"], kus


def test_widget_1_29_0_starsi_chybi_pojistky_2026_10_23():
    entry = v.WIDGET_COMPATIBILITY["1.29.0"]
    assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
    note = entry["note"]
    for kus in ("pojistky complication", "_data()", "10.0", "bolus", "**1.30.0**"):
        assert kus in note, kus
    r = v.widget_version_verdict("1.29.0", None)
    assert "✅" not in r["icon"]


def test_widget_1_28_1_starsi_chybi_gb_data_2026_10_23():
    entry = v.WIDGET_COMPATIBILITY["1.28.1"]
    assert entry["verdict"] == v.VERDICT_OLDER_OK
    note = entry["note"]
    for kus in ("GB DATA", "GlucoBite Face", "**1.30.0**"):
        assert kus in note, kus


def test_widget_oom_verdikty_1_26_a_1_27_beze_zmeny_2026_10_23():
    for verze in ("1.26.0", "1.27.0", "1.28.0"):
        assert v.WIDGET_COMPATIBILITY[verze]["verdict"] == v.VERDICT_KNOWN_ISSUE, verze
