"""Run2b (29. 10. 2026) — matice verzí: dohled 1.17.9 · backend 1.50.0
(migrace 0107 `household_invites`) · APK 1.39.0+53 (větev
run2b-registrace-domacnost-2026-10). Widget 1.31.0 beze změny.

⭐ Proti dohledu 1.17.8 padá: řádky APK 1.39.0 a backend 1.50.0 chybí, APK
1.38.0 je ✅, dohled 1.17.8 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.38.0 by netvrdila, co jí chybí.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_39_0_je_aktualni_a_pozvanky_chteji_backend_1_50_0_2026_10_29():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.39.0")
    entry = APP_COMPATIBILITY["1.39.0"]
    if v.CURRENT_APP_VERSION == "1.39.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("Pozvánky domácnosti", "household_invites", "≥ 1.50.0",
                "glucobite://register", "R-1", "MD-1", "beze změny",
                "registrace funguje jako dřív"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.39.0+53", "1.39.0")["needs_update"] is False


def test_apk_1_38_0_starsi_chybi_run2b_2026_10_29():
    entry = APP_COMPATIBILITY["1.38.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.39.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("VV-R1 B", "R-1", "MD-1", "výpočet dávky, IOB a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "ZK-6" in entry["note"]  # původní popis runu po vlně zůstal
    assert app_update_verdict("1.38.0+52", "1.39.0")["verdict"] == "needs_update"


def test_backend_1_50_0_pozvanky_migrace_0107_2026_10_29():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.50.0")
    entry = BACKEND_COMPATIBILITY["1.50.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "household_invites", "0107", "B-3", "VV-S5",
                "1.39.0", "1.17.9", "Obsahuje vše z 1.49.0"):
        assert kus in entry["note"], kus
    # 1.49.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.50.0.
    assert BACKEND_COMPATIBILITY["1.49.0"]["verdict"] == v.VERDICT_OK
    assert "1.50.0" in BACKEND_COMPATIBILITY["1.49.0"]["note"]


def test_dohled_1_17_9_2026_10_29():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.9")
