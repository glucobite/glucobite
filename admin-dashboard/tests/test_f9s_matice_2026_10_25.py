"""Vydání F9-S (25. 10. 2026, „přijímací schránka“) — matice verzí: dohled 1.17.5 ·
APK 1.36.0+50 · backend 1.47.0 (větev f9-schranka-2026-10).

⭐ Proti dohledu 1.17.4 padá: řádky APK 1.36.0 a backend 1.47.0 chybí, APK 1.35.0
je ✅, dohled 1.17.4.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_36_0_je_aktualni_2026_10_25():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.36.0")
    entry = APP_COMPATIBILITY["1.36.0"]
    if v.CURRENT_APP_VERSION == "1.36.0":
        assert entry["verdict"] == v.VERDICT_OK
        assert entry["prestava_fungovat"] == "nic"
    for kus in ("schránk", "NÁVRH", "VYPNUTO", "DK11", "< 1.47.0", "beze změny", "≥ 1.36.0"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.36.0+50", "1.36.0")["needs_update"] is False


def test_apk_1_35_0_starsi_chybi_schranka_2026_10_25():
    entry = APP_COMPATIBILITY["1.35.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.36.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("F9-S", "schránky", "výpočet dávky, IOB a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "**1.36.0**" in entry["note"]
    assert "Darování dat" in entry["note"]  # původní popis F9 zůstal
    assert app_update_verdict("1.35.0+49", "1.36.0")["verdict"] == "needs_update"


def test_backend_1_47_0_2026_10_25():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.47.0")
    entry = BACKEND_COMPATIBILITY["1.47.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("0106", "beze změny", "VYPNUTO", "DONATION_DROPBOX_URL",
                "donation_export_monitor", "1.36.0", "1.17.5"):
        assert kus in entry["note"], kus
    assert BACKEND_COMPATIBILITY["1.46.0"]["verdict"] == v.VERDICT_OK
    assert "1.47.0" in BACKEND_COMPATIBILITY["1.46.0"]["note"]


def test_dohled_1_17_5_2026_10_25():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.5")
