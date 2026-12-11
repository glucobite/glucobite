"""Run5 (31. 10. 2026) — matice verzí: dohled 1.17.12 · backend 1.53.0
(bez migrace, schéma 0107; R3-8, pásmo pacienta TZ-N1/N2 — schválený vstup
dávky, golden beze změny) · APK 1.42.0+56 (větev run5-open-2026-10).
Widget beze změny.

⭐ Proti dohledu 1.17.11 padá: řádky APK 1.42.0 a backend 1.53.0 chybí, APK
1.41.0 je ✅, dohled 1.17.11 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.41.0 by netvrdila, co jí chybí (run5).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_42_0_je_aktualni_beze_zmeny_vypoctu_2026_10_31():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.42.0")
    entry = APP_COMPATIBILITY["1.42.0"]
    if v.CURRENT_APP_VERSION == "1.42.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("ZXing", "RUN4-TZ", "RUN5-NAL", "N10", "K-R5-3",
                "beze změny", "≥ 1.50.0"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.42.0+56", "1.42.0")["needs_update"] is False


def test_apk_1_41_0_starsi_chybi_run5_2026_10_31():
    entry = APP_COMPATIBILITY["1.41.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.42.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("ZXing", "pásma", "N4",
                "výpočet dávky, IOB vzorec a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "NS-1" in entry["note"]  # původní popis run4 zůstal
    assert app_update_verdict("1.41.0+55", "1.42.0")["verdict"] == "needs_update"


def test_backend_1_53_0_bez_migrace_bez_env_2026_10_31():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.53.0")
    entry = BACKEND_COMPATIBILITY["1.53.0"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("KROMĚ schváleného vstupu TZ-N1 / ", "golden beze změny",
                "R3-8", "Bez migrace", "0107", "1.42.0", "1.17.12", "`.env`"):
        assert kus in entry["note"], kus
    # 1.52.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.53.0.
    assert BACKEND_COMPATIBILITY["1.52.0"]["verdict"] == v.VERDICT_OK
    assert "1.53.0" in BACKEND_COMPATIBILITY["1.52.0"]["note"]


def test_dohled_1_17_12_2026_10_31():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.12")
