"""AUDIT-FIX 2026-07 (kap. 2): gap-guard v detect_hypo_events.

Vypadek senzoru (mezera > HYPO_GAP_MAX_MIN = 25 min mezi po sobe jdoucimi
podprahovymi ctenimi) NESMI slucovat dve hypo epizody do jedne falesne
dlouhe. Akceptacni scenar ze zadani: 3.7 v 01:00 + vypadek + 3.8 ve 03:30
→ dve (nebo zadna dle delky), NE jedna 150minutova.

Testy NEVYZADUJI PostgreSQL (no-op setup_schema, ciste funkce).
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from routers.export_report import HYPO_GAP_MAX_MIN, detect_hypo_events


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _r(ts: datetime, value: float) -> SimpleNamespace:
    return SimpleNamespace(timestamp=ts, value=value)


def _t(hh: int, mm: int) -> datetime:
    return datetime(2026, 7, 15, hh, mm, tzinfo=timezone.utc)


def test_gap_guard_constant():
    assert HYPO_GAP_MAX_MIN == 25


def test_sensor_gap_does_not_merge_into_150min_episode():
    """Akceptace ze zadani: 3.7 v 01:00 + vypadek + 3.8 ve 03:30 → obe
    "epizody" jsou jednotlive body (delka 0 < 15 min) → ZADNA epizoda.
    Pred opravou: jedna falesna epizoda ~150 min."""
    rows = [
        _r(_t(0, 50), 5.5),    # pre-hypo kontext
        _r(_t(1, 0), 3.7),     # zacatek "hypo"
        # ... vypadek senzoru 150 min ...
        _r(_t(3, 30), 3.8),    # dalsi podprahove cteni po vypadku
        _r(_t(3, 35), 5.0),    # recovery
    ]
    events = detect_hypo_events(rows)
    assert events == []
    assert not any(e["duration_min"] >= 100 for e in events)


def test_sensor_gap_splits_into_two_short_episodes():
    """Dva souvisle 15min behy oddelene vypadkem → DVE epizody po 15 min,
    NE jedna pres 2,5 hodiny."""
    rows = (
        [_r(_t(1, 0) + timedelta(minutes=5 * i), v)
         for i, v in enumerate([3.7, 3.6, 3.7, 3.8])]      # 01:00-01:15
        + [_r(_t(3, 30) + timedelta(minutes=5 * i), v)
           for i, v in enumerate([3.8, 3.7, 3.6, 3.7])]    # 03:30-03:45
        + [_r(_t(3, 50), 5.0)]                             # recovery
    )
    events = detect_hypo_events(rows)
    assert len(events) == 2
    # B20.1 (2. 10. 2026): trvání z ČASU (váhy B21.1) — první čtení řady a
    # čtení před výpadkem zastupují na volné straně 7,5 min ⇒ 30 a 25 min
    # (dřív první → poslední čtení = 15 a 15). Podstata testu (výpadek
    # nespojí dvě hypa do jednoho 2,5h) platí dál.
    # 🟡 R5 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    # strana DO výpadku zastupuje jen ½ odstupu na druhé straně (2,5 min),
    # ⛔ ne 7,5 ⇒ 7,5 + 2,5 + 5 + 5 + 5 = 25 a 5 + 5 + 5 + 5 = 20 min
    # (dřív 30 a 25). Podstata testu platí dál.
    assert events[0]["duration_min"] == 25
    assert events[1]["duration_min"] == 20
    assert events[0]["konec_pozorovan"] is False
    assert all(e["duration_min"] < 60 for e in events)
    # nadiry patri kazdemu behu zvlast
    assert events[0]["nadir"] == 3.6
    assert events[1]["nadir"] == 3.6


def test_continuous_15min_episode_still_detected():
    """Souvisla epizoda 4×5 min = 15 min se detekuje dal (prah zachovan)."""
    rows = [_r(_t(1, 0) + timedelta(minutes=5 * i), 3.7) for i in range(4)]
    rows.append(_r(_t(1, 20), 5.0))    # recovery
    events = detect_hypo_events(rows)
    assert len(events) == 1
    # B20.1: první čtení řady zastupuje i 7,5 min před sebou (váhy B21.1)
    # ⇒ 7,5 + 2,5 + 3 × 5 = 25 min (dřív první → poslední čtení = 15).
    assert events[0]["duration_min"] == 25
    assert events[0]["nadir"] == 3.7
    assert events[0]["level"] == 1


def test_mezera_20min_je_vypadek_a_casti_pod_15min_nejsou_epizoda():
    """OPR-3 K-N4 (3. 10. 2026; dřív `test_gap_at_or_below_25min_does_not_split`):
    od OPR-1 je výpadek dat mezera > 16 min (`VYPADEK_MIN`), mezera 20 min
    proto epizodu rozdělí a obě části mají méně než 15 min ⇒ žádná epizoda.
    (Historie: B20.1 výpadek > 15 min; ještě dřív tolerance 25 min ⇒
    1 epizoda 25 min; R5 strana do výpadku ½ typického odstupu.)"""
    rows = [
        _r(_t(1, 0), 3.7),
        _r(_t(1, 20), 3.6),    # mezera 20 min — v toleranci
        _r(_t(1, 25), 3.7),
        _r(_t(1, 30), 5.0),    # recovery
    ]
    events = detect_hypo_events(rows)
    # 🟡 R5 (OPR-2, 3. 10. 2026; změna existujícího testu k potvrzení):
    # dřív 2 epizody (osamocené čtení 01:00 před 20min mezerou zastupovalo
    # 15 min). Nově strana do výpadku = ½ typického odstupu (2,5 min) ⇒
    # 01:00 zastupuje 10 min a úsek 01:20–01:25 jen 10 min ⇒ ⛔ ani jedna
    # část nemá 15 min pozorovaných dat pod 3,9 ⇒ 0 epizod. Podstata testu
    # (mezera 20 min přes epizodu ⛔ nespojí) platí dál.
    assert events == []


def test_level2_episode_after_gap_split():
    """Level 2 (nadir < 3.0) se vyhodnocuje per rozdelena epizoda."""
    rows = (
        [_r(_t(1, 0) + timedelta(minutes=5 * i), 3.5) for i in range(4)]   # level 1
        + [_r(_t(3, 0) + timedelta(minutes=5 * i), 2.8) for i in range(4)]  # level 2
        + [_r(_t(3, 20), 5.0)]
    )
    events = detect_hypo_events(rows)
    assert len(events) == 2
    assert events[0]["level"] == 1
    assert events[1]["level"] == 2
