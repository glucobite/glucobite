"""#17 (26. 10. 2026, oprava falešného rollbacku Model A shadow) — matice verzí:
dohled 1.17.6 · backend 1.47.1 · widget 1.30.1 (větev model-a-rollback-abstain-2026-10).

⭐ Proti dohledu 1.17.5 padá: řádky backend 1.47.1 a widget 1.30.1 chybí ⇒
dohled by u nového backendu i u hodinek s 1.30.1 svítil ❔ (falešný poplach).
"""
from __future__ import annotations

import app.versions as v
from app.versions import BACKEND_COMPATIBILITY, WIDGET_COMPATIBILITY


def _v(text: str) -> tuple[int, ...]:
    return tuple(int(x) for x in text.split("."))


def test_backend_1_47_1_jen_pojistka_shadow_2026_10_26():
    assert _v(v.BACKEND_VERSION_EXPECTED) >= _v("1.47.1")
    entry = BACKEND_COMPATIBILITY["1.47.1"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("beze změny", "Model A shadow", "prediction_interval_too_wide",
                "model_abstain_rate", "50 %", "M4", "1.17.6"):
        assert kus in entry["note"], kus
    # 1.47.0 zůstává ✅ (starší funkční backend, jen bez opravy pojistky).
    assert BACKEND_COMPATIBILITY["1.47.0"]["verdict"] == v.VERDICT_OK
    assert "1.47.1" in BACKEND_COMPATIBILITY["1.47.0"]["note"]


def test_widget_1_30_1_je_aktualni_2026_10_26():
    assert _v(v.CURRENT_WIDGET_VERSION) >= _v("1.30.1")
    entry = WIDGET_COMPATIBILITY["1.30.1"]
    assert entry["verdict"] == v.VERDICT_OK
    for kus in ("vívoactive 6", "1.30.0", "GB DATA", "1.45.0"):
        assert kus in entry["note"], kus
    assert "✅" in v.widget_version_verdict("1.30.1", None)["icon"]
    # 1.30.0 je funkčně totéž ⇒ zůstává ✅.
    assert WIDGET_COMPATIBILITY["1.30.0"]["verdict"] == v.VERDICT_OK


def test_dohled_1_17_6_2026_10_26():
    assert _v(v.DASHBOARD_VERSION) >= _v("1.17.6")
