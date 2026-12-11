"""Run4 (30. 10. 2026) — matice verzí: dohled 1.17.11 · backend 1.52.0
(bez migrace, schéma 0107, jen `LATEST_APP_VERSION` + K-DST-1 testy) ·
APK 1.41.0+55 (větev run4-ns1-kdst1-2026-10). Widget 1.31.0 beze změny.

⭐ Proti dohledu 1.17.10 padá: řádky APK 1.41.0 a backend 1.52.0 chybí, APK
1.40.0 je ✅, dohled 1.17.10 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.40.0 by netvrdila, co jí chybí (NS-1).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_41_0_je_aktualni_ns_1_beze_zmeny_vypoctu_2026_10_30():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.41.0")
    entry = APP_COMPATIBILITY["1.41.0"]
    if v.CURRENT_APP_VERSION == "1.41.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("NS-1", "odelej vsecko", "SingleChildScrollView",
                "beze změny", "≥ 1.50.0"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.41.0+55", "1.41.0")["needs_update"] is False


def test_apk_1_40_0_starsi_chybi_ns_1_2026_10_30():
    entry = APP_COMPATIBILITY["1.40.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.41.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("NS-1", "mezery", "přeskakuje",
                "výpočet dávky, IOB vzorec a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "K-RUN-1" in entry["note"]  # původní popis run3 zůstal
    assert app_update_verdict("1.40.0+54", "1.41.0")["verdict"] == "needs_update"


def test_backend_1_52_0_bez_migrace_bez_env_2026_10_30():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.52.0")
    entry = BACKEND_COMPATIBILITY["1.52.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "K-DST-1", "Bez migrace", "0107", "1.41.0",
                "1.17.11", "`.env`"):
        assert kus in entry["note"], kus
    # 1.51.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.52.0.
    assert BACKEND_COMPATIBILITY["1.51.0"]["verdict"] == v.VERDICT_OK
    assert "1.52.0" in BACKEND_COMPATIBILITY["1.51.0"]["note"]


def test_dohled_1_17_11_2026_10_30():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.11")
