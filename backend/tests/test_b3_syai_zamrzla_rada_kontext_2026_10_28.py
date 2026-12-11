"""⭐ B-3 (28. 10. 2026) — guard „zamrzlá řada" i pro Syai (příjem z telefonu).

Majitel 28. 10. 2026: *„ohledne tech 90 minut a zamrzle rady -> jednoznacne
dodelat i na syai"*. Schválená změna VSTUPU: označené body vypadnou z ISF
z korekcí a z hodnocení protokolu jídla, stejně jako dnes u Dexcom / LLU.

Dnes spadne (``phone_ingest_guards`` / ``evaluate_with_context`` /
``server_poller`` neexistují, telefonní dávka Syai se neoznačí nikdy — telefon
posílá po pár bodech a 90 min se v jedné dávce nesejde) → po opravě projde.

Čisté jednotkové testy (žádná DB) — běží i s ``--noconftest``.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

from services import cgm_ingest_guard as guard

NOW = datetime(2026, 10, 28, 12, 0, tzinfo=timezone.utc)


@dataclass
class R:
    value: float
    timestamp: datetime
    raw_value: Optional[int] = None


def _rada(n: int, value: float, *, konec: datetime = NOW, krok_min: int = 5) -> list[R]:
    start = konec - timedelta(minutes=(n - 1) * krok_min)
    return [R(value=value, timestamp=start + timedelta(minutes=i * krok_min)) for i in range(n)]


def test_syai_je_telefonni_zdroj_dexcom_libre_ne_2026_10_28():
    ids = {g.id for g in guard.phone_ingest_guards()}
    assert "syai" in ids
    # ⛔ Dexcom / Libre beze změny — guard pouští jejich serverový poller.
    assert "dexcom_share" not in ids
    assert "libre_linkup" not in ids


def test_novy_zdroj_bez_polleru_dostane_kontrolu_automaticky_2026_10_28():
    novy = guard.CgmSourceGuard(
        id="test_vyrobce_b3", label="Test", source_values=("test_b3_app",),
        frozen_span_minutes=90, frozen_min_points=8,
    )
    guard.register_guard(novy, replace=True)
    try:
        assert novy in guard.phone_ingest_guards()
    finally:
        guard._REGISTRY.pop("test_vyrobce_b3", None)


def test_zamrzla_rada_syai_90_min_s_kontextem_oznacena_2026_10_28():
    syai = guard.get_guard_by_id("syai")
    vse = _rada(20, 7.4)            # 95 min stejné hodnoty
    kontext, davka = vse[:18], vse[18:]   # telefon poslal jen 2 nové body
    # Bez kontextu (dnešní chování) se nic neoznačí — tohle B-3 opravuje.
    assert guard.evaluate(syai, davka).flagged == 0
    flags = guard.evaluate_with_context(syai, davka, kontext, now=NOW)
    assert flags == [guard.FLAG_FROZEN, guard.FLAG_FROZEN]
    assert len(flags) == len(davka)  # příznaky JEN pro nové položky


def test_zamrzla_hypo_rada_se_neoznaci_nikdy_2026_10_28():
    syai = guard.get_guard_by_id("syai")
    vse = _rada(20, 3.2)
    flags = guard.evaluate_with_context(syai, vse[18:], vse[:18], now=NOW)
    assert flags == [None, None]


def test_normalni_rada_nic_neoznaci_2026_10_28():
    syai = guard.get_guard_by_id("syai")
    vse = [
        R(value=6.0 + 0.1 * (i % 7), timestamp=NOW - timedelta(minutes=5 * (19 - i)))
        for i in range(20)
    ]
    flags = guard.evaluate_with_context(syai, vse[18:], vse[:18], now=NOW)
    assert flags == [None, None]


def test_kratka_rada_pod_90_min_neoznaci_2026_10_28():
    syai = guard.get_guard_by_id("syai")
    vse = _rada(12, 8.1)  # 55 min
    flags = guard.evaluate_with_context(syai, vse[10:], vse[:10], now=NOW)
    assert flags == [None, None]


def test_kontext_se_nevraci_a_nic_se_nezahazuje_2026_10_28():
    syai = guard.get_guard_by_id("syai")
    vse = _rada(30, 9.0)
    davka = vse[25:]
    flags = guard.evaluate_with_context(syai, davka, vse[:25], now=NOW)
    assert len(flags) == len(davka)
    assert guard.POLICY_DROP_SUSPECT is False
