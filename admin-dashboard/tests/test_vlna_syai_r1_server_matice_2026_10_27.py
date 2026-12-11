"""Velká vlna „Syai + R1 + Tvůj server“ (27. 10. 2026) — matice verzí: dohled 1.17.7 ·
backend 1.48.0 · APK 1.37.0+51 · widget 1.31.0 (větev vlna-syai-r1-server-2026-10).

⭐ Proti dohledu 1.17.6 padá: řádky APK 1.37.0, backend 1.48.0 a widget 1.31.0
chybí, APK 1.36.0 je ✅, dohled 1.17.6 ⇒ dohled by u nového backendu, APK
i hodinek svítil ❔ (falešný poplach) a 1.36.0 by netvrdila, co jí chybí.
"""
from __future__ import annotations

import app.versions as v
from app.versions import (
    APP_COMPATIBILITY,
    BACKEND_COMPATIBILITY,
    WIDGET_COMPATIBILITY,
    app_update_verdict,
)


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_37_0_je_aktualni_a_chce_backend_1_48_0_2026_10_27():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.37.0")
    entry = APP_COMPATIBILITY["1.37.0"]
    if v.CURRENT_APP_VERSION == "1.37.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("Syai", "Tvůj server", "R1", "≥ 1.48.0", "syai_app",
                "server dřív než APK", "beze změny"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.37.0+51", "1.37.0")["needs_update"] is False


def test_apk_1_36_0_starsi_chybi_vlna_2026_10_27():
    entry = APP_COMPATIBILITY["1.36.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.37.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("Syai", "R1", "výpočet dávky, IOB a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "Přijímací schránka" in entry["note"]  # původní popis F9-S zůstal
    assert app_update_verdict("1.36.0+50", "1.37.0")["verdict"] == "needs_update"


def test_backend_1_48_0_syai_a_moduly_bez_migrace_2026_10_27():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.48.0")
    entry = BACKEND_COMPATIBILITY["1.48.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "syai_app", "version-info", "modules",
                "0106", "1.37.0", "1.17.7"):
        assert kus in entry["note"], kus
    # 1.47.1 zůstává ✅ (starší funkční backend), jen s doplněním o 1.48.0.
    assert BACKEND_COMPATIBILITY["1.47.1"]["verdict"] == v.VERDICT_OK
    assert "1.48.0" in BACKEND_COMPATIBILITY["1.47.1"]["note"]


def test_widget_1_31_0_a_1_30_1_zustava_2026_10_27():
    assert _v(v.CURRENT_WIDGET_VERSION) >= _v("1.31.0")
    entry = WIDGET_COMPATIBILITY["1.31.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("glucobite.config.json", "#18", "vívoactive 6", "1.30.1"):
        assert kus in entry["note"], kus
    assert "✅" in v.widget_version_verdict("1.31.0", None)["icon"]
    # 1.30.1 má adresu natvrdo = dnešní server majitele ⇒ zůstává ✅.
    assert WIDGET_COMPATIBILITY["1.30.1"]["verdict"] == v.VERDICT_OK
    assert "✅" in v.widget_version_verdict("1.30.1", None)["icon"]


def test_dohled_1_17_7_2026_10_27():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.7")
