"""Vydání U12 (18. 10. 2026, opravy po zkušebně U11 — K-U11-1, B2, B3, B4,
Oura R5 B, texty U12-6) — matice verzí: dohled 1.16.5 · APK 1.32.0+46 ·
backend 1.41.0 (větev u12-opravy-zkusebna-2026-10).

CO SE HLÍDÁ
-----------
* APK **1.32.0** nejnovější, ✅, „nic“ (G4c), popisuje opravu smyčky služby
  na pozadí (K-U11-1), „Zapsat dávku ručně“, pravdivý pruh, Oura při otevření,
  beze změny výpočtu dávky.
* APK **1.31.2** ⇒ ⚠️ starší s tím, co chybí (U12), doporučení 1.32.0.
* APK **1.31.1** … **1.23.0** ⇒ ⚠️ starší, doporučení 1.32.0 (původní
  poznámky U9-F1 / U10 zůstaly).
* Backend očekávaný **1.41.0** (✅ řádek existuje); dohled **1.16.5**.

Proti kódu PŘED U12 (dohled 1.16.4) padají všechny — řádek 1.32.0 neexistuje,
1.31.2 je ✅, backend 1.40.1, dohled 1.16.4.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_32_0_je_aktualni_2026_10_18():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.32.0")
    entry = APP_COMPATIBILITY["1.32.0"]
    if v.CURRENT_APP_VERSION == "1.32.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("K-U11-1", "BackgroundCgmService", "Zapsat dávku ručně",
                "Na pero", "nic se neuloží samo", "sync-if-stale",
                "Databáze potravin je teď nedostupná", "≥ 1.36.0", "≥ 1.41.0",
                "beze změny", "baterie"):
        assert kus in note, kus
    assert app_update_verdict("1.32.0+46", "1.32.0")["needs_update"] is False


def test_apk_1_31_2_starsi_chybi_u12_2026_10_18():
    entry = APP_COMPATIBILITY["1.31.2"]
    # U12 / D2 A: ⛔ známá závada (K-U11-1), ne jen „starší".
    assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE
    chybi = entry["prestava_fungovat"]
    for kus in ("U12", "K-U11-1", "WorkManager", "Přijmout doporučení",
                "Zapsat dávku ručně", "Oura", "výpočet dávky a IOB fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.32.0**" in note
    assert "(U10)" in note  # původní popis zůstal
    assert app_update_verdict("1.31.2+45", "1.32.0")["verdict"] == "needs_update"


def test_apk_starsi_doporuceni_1_32_0_2026_10_18():
    for verze in ("1.31.1", "1.31.0", "1.30.0", "1.29.2", "1.29.1", "1.29.0",
                  "1.28.0", "1.27.0", "1.26.0", "1.25.1", "1.25.0", "1.24.0",
                  "1.23.1", "1.23.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE, verze  # D2 A
        assert "**1.32.0**" in entry["note"], verze
        assert "(U12)" in entry["note"], verze
        assert "**1.31.2**" in entry["note"], verze  # U10 zůstalo


_DUVOD_K_U11_1 = (
    "služba na pozadí neběží (K-U11-1) — alarmy na pozadí jen à ~15 min; "
    "aktualizujte na 1.32.0"
)


def test_d2_vsechna_starsi_a_omezena_apk_jsou_znama_zavada_2026_10_18():
    """U12 / D2 A (majitel 18. 10. 2026): každý řádek APK pod 1.32.0, který byl
    ⚠️ starší (older_ok) nebo už ⛔ známá závada, je ⛔ známá závada s důvodem
    K-U11-1. Dnes (před D2) padá: řádky jsou `older_ok` bez důvodu."""
    for verze, entry in APP_COMPATIBILITY.items():
        if _v(verze) >= _v("1.32.0") or entry["verdict"] == v.VERDICT_OK:
            continue
        assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE, verze
        assert _DUVOD_K_U11_1 in entry["note"], verze
    # Vlastní dřívější důvody závady zůstaly (např. AUD-02/03/04, AUD-03 zbytek).
    assert "AUD-03" in APP_COMPATIBILITY["1.3.0"]["note"]
    assert "opraveno až v APK 1.7.0" in APP_COMPATIBILITY["1.6.1"]["note"]
    # Dohled pro ně hlásí „potřebuje novou".
    assert app_update_verdict("1.31.2+45", "1.32.0")["needs_update"] is True


def test_backend_1_41_0_2026_10_18():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.41.0")
    entry = BACKEND_COMPATIBILITY["1.41.0"]
    assert entry["verdict"] == v.VERDICT_OK
    assert "sync-if-stale" in entry["note"]
    assert "source_unavailable" in entry["note"]
    # 1.40.1 zůstává ✅ (starší backend APK 1.32.0 nerozbije — 404 = ticho).
    assert BACKEND_COMPATIBILITY["1.40.1"]["verdict"] == v.VERDICT_OK


def test_dohled_1_16_5_2026_10_18():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.16.5")


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
