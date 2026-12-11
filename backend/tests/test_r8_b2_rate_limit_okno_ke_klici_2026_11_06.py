"""R8-B2 (KONTROLA-RUN8, 6. 11. 2026): úklid rate-limitu podle okna KLÍČE, ne podle globálního maxima.

Dřív: jediný endpoint s oknem 3 600 s (K6-7 opětovné ověření) zvedl globální ``_max_window_seen``
⇒ všechny klíče (okno 60 / 900 s) se v paměti držely až 3 600 s a strop ``_MAX_BUCKETS`` se při
záplavě naplnil dřív. Teď má každý klíč své okno; čítač s dlouhým oknem se dál neresetuje dřív.
Dnes spadne (krátké klíče přežijí úklid) → po opravě projde. Bez DB.
"""
from __future__ import annotations

import pytest

from middleware import rate_limit as rl


@pytest.fixture
def cisty(monkeypatch):
    monkeypatch.setattr(rl, "_ENABLED", True)
    monkeypatch.setattr(rl, "_buckets", {})
    if hasattr(rl, "_okno_klice"):
        monkeypatch.setattr(rl, "_okno_klice", {})
    monkeypatch.setattr(rl, "_last_purge", 0.0)
    cas = {"t": 1_000_000.0}
    monkeypatch.setattr(rl.time, "time", lambda: cas["t"])
    return cas


def test_r8_b2_kratka_okna_se_uklidi_i_po_hodinovem_okne_2026_11_06(cisty):
    rl._check("overeni:uzivatel", 3, 3600)
    rl._check("login:ip", 10, 900)
    rl._check("api:ip", 100, 60)
    cisty["t"] += 1000  # 1 000 s: za 60 i 900 s, uvnitř 3 600 s
    with rl._lock:
        rl._purge_stale(cisty["t"])
    assert "overeni:uzivatel" in rl._buckets, "hodinový čítač se nesmí resetovat dřív"
    assert "login:ip" not in rl._buckets
    assert "api:ip" not in rl._buckets


def test_r8_b2_hodinovy_citac_se_neresetuje_drive_2026_11_06(cisty):
    for _ in range(3):
        rl._check("overeni:uzivatel", 3, 3600)
    cisty["t"] += 1800
    with rl._lock:
        rl._purge_stale(cisty["t"])
    with pytest.raises(rl.HTTPException) as e:
        rl._check("overeni:uzivatel", 3, 3600)
    assert e.value.status_code == 429


def test_r8_b2_po_uklidu_nezustane_okno_bez_klice_2026_11_06(cisty):
    rl._check("api:ip", 100, 60)
    cisty["t"] += 61
    with rl._lock:
        rl._purge_stale(cisty["t"])
    assert rl._buckets == {}
    assert getattr(rl, "_okno_klice", {}) == {}
