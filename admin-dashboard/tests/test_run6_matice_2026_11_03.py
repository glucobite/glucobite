"""Run6 (3. 11. 2026) — matice verzí: dohled 1.17.13 · backend 1.54.0
(bez migrace, schéma 0107; ⭐ K-Z133-1 TDD jen ze 14 uzavřených dnů —
schválená změna vstupu dávky, golden beze změny) · APK 1.43.0+57 (větev
run6-2026-11; R1-C Dexcom přímo v telefonu). Widget / ciferník beze změny.

⭐ Proti dohledu 1.17.12 padá: řádky APK 1.43.0 a backend 1.54.0 chybí, APK
1.42.0 je ✅, dohled 1.17.12 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.42.0 by netvrdila, co jí chybí (run6).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_43_0_je_aktualni_dexcom_v_telefonu_2026_11_03():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.43.0")
    entry = APP_COMPATIBILITY["1.43.0"]
    if v.CURRENT_APP_VERSION == "1.43.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("R1-C", "K9", "N-4", "R3-9", "K-F9D-1",
                "beze změny", "≥ 1.50.0", "1.54.0"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.43.0+57", "1.43.0")["needs_update"] is False


def test_apk_1_42_0_starsi_chybi_run6_2026_11_03():
    entry = APP_COMPATIBILITY["1.42.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.43.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("Dexcom", "K9", "N-4",
                "výpočet dávky, IOB vzorec a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "ZXing" in entry["note"]  # původní popis run5 zůstal
    assert app_update_verdict("1.42.0+56", "1.43.0")["verdict"] == "needs_update"


def test_backend_1_54_0_tdd_uzavrene_dny_bez_migrace_2026_11_03():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.54.0")
    entry = BACKEND_COMPATIBILITY["1.54.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("K-Z133-1", "schválená změna vstupu dávky", "uzavřených dnů",
                "golden beze změny", "Bez migrace", "0107", "1.43.0",
                "1.17.13", "`.env`", "DONATION_CONTROLLER_",
                "PERSONAL_EXPORT_USER_IDS"):
        assert kus in entry["note"], kus
    # 1.53.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.54.0.
    assert BACKEND_COMPATIBILITY["1.53.0"]["verdict"] == v.VERDICT_OK
    assert "1.54.0" in BACKEND_COMPATIBILITY["1.53.0"]["note"]


def test_dohled_1_17_13_2026_11_03():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.13")
