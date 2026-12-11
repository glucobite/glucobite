"""Run po vlně (28. 10. 2026) — matice verzí: dohled 1.17.8 · backend 1.49.0 ·
APK 1.38.0+52 (větev run-po-vlne-2026-10). Widget 1.31.0 beze změny.

⭐ Proti dohledu 1.17.7 padá: řádky APK 1.38.0 a backend 1.49.0 chybí, APK
1.37.0 je ✅, dohled 1.17.7 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.37.0 by netvrdila, co jí chybí.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_38_0_je_aktualni_a_push_syai_chce_backend_1_49_0_2026_10_28():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.38.0")
    entry = APP_COMPATIBILITY["1.38.0"]
    if v.CURRENT_APP_VERSION == "1.38.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("Syai", "ZK-6", "cgm_syai", "≥ 1.49.0", "alarmy",
                "beze změny", "nesmažou"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.38.0+52", "1.38.0")["needs_update"] is False


def test_apk_1_37_0_starsi_chybi_run_po_vlne_2026_10_28():
    entry = APP_COMPATIBILITY["1.37.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.38.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("ZK-6", "Syai", "výpočet dávky, IOB a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "Tvůj server" in entry["note"]  # původní popis vlny zůstal
    assert app_update_verdict("1.37.0+51", "1.38.0")["verdict"] == "needs_update"


def test_backend_1_49_0_cgm_syai_bez_migrace_2026_10_28():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.49.0")
    entry = BACKEND_COMPATIBILITY["1.49.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "cgm_syai", "0106", "1.38.0", "1.17.8"):
        assert kus in entry["note"], kus
    # 1.48.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.49.0.
    assert BACKEND_COMPATIBILITY["1.48.0"]["verdict"] == v.VERDICT_OK
    assert "1.49.0" in BACKEND_COMPATIBILITY["1.48.0"]["note"]


def test_dohled_1_17_8_2026_10_28():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.8")
