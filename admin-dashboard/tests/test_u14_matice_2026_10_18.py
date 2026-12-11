"""Vydání U14 (18. 10. 2026 večer, zbytky ze zkušebny — rozhodnutí majitele
E1–E7) — matice verzí: dohled 1.17.0 · APK 1.33.0+47 · backend 1.42.0
(větev u14-zbytky-zkusebny-2026-10).

CO SE HLÍDÁ
-----------
* APK **1.33.0** nejnovější, ✅, „nic“ (G4c), popisuje vykání, texty alarmů,
  opakování nízké à 15 min, dotaz na dvojí zápis dávky; výpočet dávky beze změny.
* APK **1.32.0** ⇒ ⚠️ starší (``older_ok``, ⛔ ne známá závada — K-U11-1 je tu
  opravená) s tím, co chybí (U14), doporučení 1.33.0.
* VŠECHNA APK pod 1.32.0 ⇒ ⛔ známá závada K-U11-1 **a** doporučení 1.33.0 —
  ⭐ včetně řádků 1.12.0 … 1.9.0, které do U14 svítily ✅ (nekonzistence D2
  z KONTROLA-U12).
* Backend očekávaný **1.42.0** (✅ řádek existuje); dohled **1.17.0**.

Proti kódu PŘED U14 (dohled 1.16.5) padají všechny — řádek 1.33.0 neexistuje,
1.32.0 je ✅, 1.12.0 … 1.9.0 jsou ✅, backend 1.41.0, dohled 1.16.5.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_33_0_je_aktualni_2026_10_18():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.33.0")
    entry = APP_COMPATIBILITY["1.33.0"]
    if v.CURRENT_APP_VERSION == "1.33.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    note = entry["note"]
    for kus in ("U14", "vykají", "Texty alarmů", "15 min", "Je to tatáž dávka",
                "nic se nesloučí samo", "HbA1c", "kontrast", "beze změny", "≥ 1.36.0"):
        assert kus in note, kus
    assert app_update_verdict("1.33.0+47", "1.33.0")["needs_update"] is False


def test_apk_1_32_0_starsi_chybi_u14_2026_10_18():
    entry = APP_COMPATIBILITY["1.32.0"]
    # K-U11-1 je v 1.32.0 opravená ⇒ ⚠️ jen starší, ⛔ ne známá závada.
    # („ne lepší než starší" — pozdější vydání smí verdikt jen zpřísnit.)
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.33.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK
        assert "Známá závada" not in entry["note"]
    chybi = entry["prestava_fungovat"]
    for kus in ("U14", "vykání v notifikacích", "texty alarmů", "à 15 min",
                "Je to tatáž dávka", "HbA1c", "kontakt ze serveru", "kontrast",
                "výpočet dávky, IOB a alarmy fungují"):
        assert kus in chybi, kus
    note = entry["note"]
    assert "**1.33.0**" in note
    assert "K-U11-1" in note  # původní popis U12 zůstal
    assert app_update_verdict("1.32.0+46", "1.33.0")["verdict"] == "needs_update"


_DUVOD_K_U11_1 = (
    "služba na pozadí neběží (K-U11-1) — alarmy na pozadí jen à ~15 min; "
    "aktualizujte na 1.32.0"
)


def test_d2_radky_1_12_0_az_1_9_0_jsou_znama_zavada_2026_10_18():
    """Nekonzistence D2 (KONTROLA-U12): K-U11-1 platí i pro staré ✅ řádky."""
    for verze in ("1.12.0", "1.11.0", "1.10.0", "1.9.1", "1.9.0"):
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE, verze
        assert _DUVOD_K_U11_1 in entry["note"], verze
        assert app_update_verdict(f"{verze}+1", "1.33.0")["needs_update"] is True, verze
    # Původní poznámky zůstaly.
    assert "hc_permissions_granted" in APP_COMPATIBILITY["1.12.0"]["note"]
    assert "Nula kroků" in APP_COMPATIBILITY["1.9.0"]["note"]


def test_vsechna_apk_pod_1_32_0_znama_zavada_a_doporuceni_1_33_0_2026_10_18():
    pod = [k for k in APP_COMPATIBILITY if _v(k) < _v("1.32.0")]
    assert len(pod) == 45  # 40 z U12 / D2 A + 5 řádků 1.12.0 … 1.9.0
    for verze in pod:
        entry = APP_COMPATIBILITY[verze]
        assert entry["verdict"] == v.VERDICT_KNOWN_ISSUE, verze
        assert _DUVOD_K_U11_1 in entry["note"], verze
        assert "doporučeno APK **1.33.0**" in entry["note"], verze
    # ⭐ Starší ✅ řádek v matici už ⛔ není (jen nejnovější).
    ok = [k for k, e in APP_COMPATIBILITY.items() if e["verdict"] == v.VERDICT_OK]
    assert ok and all(_v(k) >= _v("1.33.0") for k in ok), ok


def test_backend_1_42_0_2026_10_18():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.42.0")
    entry = BACKEND_COMPATIBILITY["1.42.0"]
    assert entry["verdict"] == v.VERDICT_OK
    assert "1.33.0" in entry["note"]
    assert "beze změny" in entry["note"]
    # 1.41.0 zůstává ✅.
    assert BACKEND_COMPATIBILITY["1.41.0"]["verdict"] == v.VERDICT_OK


def test_dohled_1_17_0_2026_10_18():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.0")


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
