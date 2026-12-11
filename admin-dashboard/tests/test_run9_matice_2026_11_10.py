"""RUN9 + RUN9b + RUN9c + RUN9d (10. 11. 2026) — matice verzí: dohled 1.17.16 ·
backend 1.55.0 (⛔ bez migrace, schéma 0109; darování fail-closed, obnova hesla
správcem, P3 kontrola nové verze serveru; výpočet dávky beze změny) · APK
1.45.0+59 („Mám kód“, Nahlásit problém, proužek nové verze serveru, zkouška
alarmu nízké glykémie, světlý režim zbytek). Widget / ciferník beze změny.

⭐ Proti dohledu 1.17.15 padá: řádky APK 1.45.0 a backend 1.55.0 chybí, APK
1.44.0 je ✅, dohled 1.17.15 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.44.0 by netvrdila, co jí chybí (RUN9).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_45_0_je_aktualni_run9_2026_11_10():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.45.0")
    entry = APP_COMPATIBILITY["1.45.0"]
    if v.CURRENT_APP_VERSION == "1.45.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("Mám kód", "Nahlásit problém", "nové verze serveru",
                "report pro lékaře", "Vyzkoušet alarm nízké", "světlý režim",
                "beze změny", "≥ 1.50.0", "1.55.0"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.45.0+59", "1.45.0")["needs_update"] is False


def test_apk_1_44_0_starsi_chybi_run9_2026_11_10():
    entry = APP_COMPATIBILITY["1.44.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.45.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("Mám kód", "Nahlásit problém", "nové verze serveru",
                "report pro lékaře", "zkouška alarmu", "světlý režim",
                "výpočet dávky, IOB vzorec a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "Světlý režim" in entry["note"]  # původní popis RUN8 zůstal
    assert app_update_verdict("1.44.0+58", "1.45.0")["verdict"] == "needs_update"


def test_backend_1_55_0_bez_migrace_0109_2026_11_10():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.55.0")
    entry = BACKEND_COMPATIBILITY["1.55.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("fail-closed", "no_recipients", "hlavni", "reset_heslo.py",
                "P3", "UPDATE_CHECK_ENABLED", "/api/v1/app/server-update",
                "Výpočet dávky **beze změny**", "1.45.0", "Bez migrace",
                "0109", "Obsahuje vše z 1.54.2", "1.17.16"):
        assert kus in entry["note"], kus
    # 1.54.2 zůstává ✅ (starší funkční backend), jen s doplněním o 1.55.0.
    assert BACKEND_COMPATIBILITY["1.54.2"]["verdict"] == v.VERDICT_OK
    assert "1.55.0" in BACKEND_COMPATIBILITY["1.54.2"]["note"]


def test_dohled_1_17_16_2026_11_10():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.16")
