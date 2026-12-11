"""RUN8 + Den D (5. 11. 2026) — matice verzí: dohled 1.17.15 · backend 1.54.2
(⚠️ migrace 0109, down_revision 0107; strážce slabých tajemství RUN7-ROT;
výpočet dávky beze změny) · APK 1.44.0+58 (světlý režim, ruční glykémie
upravit / smazat). ⏭️ 1.54.1 / 1.17.14 přeskočeno (R8-E2). Widget / ciferník
beze změny.

⭐ Proti dohledu 1.17.13 padá: řádky APK 1.44.0 a backend 1.54.2 chybí, APK
1.43.0 je ✅, dohled 1.17.13 ⇒ dohled by u nového backendu i APK svítil ❔
(falešný poplach) a 1.43.0 by netvrdila, co jí chybí (RUN8).
"""
from __future__ import annotations

import app.versions as v
from app.versions import APP_COMPATIBILITY, BACKEND_COMPATIBILITY, app_update_verdict


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_apk_1_44_0_je_aktualni_svetly_rezim_2026_11_05():
    assert _v(v.CURRENT_APP_VERSION) >= _v("1.44.0")
    entry = APP_COMPATIBILITY["1.44.0"]
    if v.CURRENT_APP_VERSION == "1.44.0":
        assert entry["verdict"] == v.VERDICT_OK
    for kus in ("Světlý režim", "upravit / smazat", "1 den", "QR",
                "beze změny", "≥ 1.50.0", "1.54.2"):
        assert kus in entry["note"], kus
    assert app_update_verdict("1.44.0+58", "1.44.0")["needs_update"] is False


def test_apk_1_43_0_starsi_chybi_run8_2026_11_05():
    entry = APP_COMPATIBILITY["1.43.0"]
    assert entry["verdict"] in (v.VERDICT_OLDER_OK, v.VERDICT_KNOWN_ISSUE)
    if v.CURRENT_APP_VERSION == "1.44.0":
        assert entry["verdict"] == v.VERDICT_OLDER_OK  # ⛔ ne známá závada
        assert "Známá závada" not in entry["note"]
    for kus in ("světlý režim", "ruční glykémie", "1 den",
                "výpočet dávky, IOB vzorec a alarmy fungují"):
        assert kus in entry["prestava_fungovat"], kus
    assert "R1-C" in entry["note"]  # původní popis run6 zůstal
    assert app_update_verdict("1.43.0+57", "1.44.0")["verdict"] == "needs_update"


def test_backend_1_54_2_migrace_0109_straz_tajemstvi_2026_11_05():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.54.2")
    entry = BACKEND_COMPATIBILITY["1.54.2"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("RUN7-ROT", "DB_PASSWORD", "ADMIN_DASHBOARD_SERVICE_KEY",
                "0109", "0107 → 0109", "Výpočet dávky **beze změny**",
                "1.44.0", "1.17.15", "PROVOZ-VYMENA-PRISTUPOVYCH-KLICU"):
        assert kus in entry["note"], kus
    # 1.54.1 přeskočeno (R8-E2) ⇒ v matici není.
    assert "1.54.1" not in BACKEND_COMPATIBILITY
    # 1.54.0 zůstává ✅ (starší funkční backend), jen s doplněním o 1.54.2.
    assert BACKEND_COMPATIBILITY["1.54.0"]["verdict"] == v.VERDICT_OK
    assert "1.54.2" in BACKEND_COMPATIBILITY["1.54.0"]["note"]


def test_dohled_1_17_15_2026_11_05():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.15")
