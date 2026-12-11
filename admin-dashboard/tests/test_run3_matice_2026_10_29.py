"""Run3 (29. 10. 2026) — matice verzí: dohled 1.17.10 · backend 1.51.0
(bez migrace, schéma 0107) · APK 1.40.0+54 (větev run3-sdileni-2026-10).
Widget 1.31.0 beze změny.

⭐ Proti dohledu 1.17.9 padá: řádky APK 1.40.0 a backend 1.51.0 chybí, APK
1.39.0 je ✅, dohled 1.17.9 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.39.0 by netvrdila, co jí chybí.
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_40_0_je_aktualni_k_run_1_beze_zmeny_vypoctu_2026_10_29():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.40.0")
    entry = APP_COMPATIBILITY["1.40.0"]
    if v.CURRENT_APP_VERSION == "1.40.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("K-RUN-1", "za me ano", "NS-1", "R2-13", "R2-14", "VV-S7",
                "beze změny", "≥ 1.50.0"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.40.0+54", "1.40.0")["needs_update"] is False


def test_apk_1_39_0_starsi_chybi_run3_2026_10_29():
    entry = APP_COMPATIBILITY["1.39.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.40.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("K-RUN-1", "NS-1", "R2-13", "R2-14", "VV-S7",
                "výpočet dávky, IOB vzorec a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "Pozvánky domácnosti" in entry["note"]  # původní popis run2b zůstal
    assert app_update_verdict("1.39.0+53", "1.40.0")["verdict"] == "needs_update"


def test_backend_1_51_0_bez_migrace_env_pred_nasazenim_2026_10_29():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.51.0")
    entry = BACKEND_COMPATIBILITY["1.51.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "R2-2", "R2-3", "VV-S3", "VV-S4", "R2-10",
                "Bez migrace", "0107", "1.40.0", "1.17.10", "`.env`"):
        assert kus in entry["note"], kus
    # 1.50.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.51.0.
    assert BACKEND_COMPATIBILITY["1.50.0"]["verdict"] == v.VERDICT_OK
    assert "1.51.0" in BACKEND_COMPATIBILITY["1.50.0"]["note"]


def test_dohled_1_17_10_2026_10_29():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.10")
