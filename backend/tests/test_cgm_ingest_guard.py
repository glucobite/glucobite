"""Guard kvality CGM při ingestu — `services/cgm_ingest_guard.py` (2026-08-05).

Čisté jednotkové testy: žádná DB, žádná síť, žádný conftest. Běží i příkazem
z runbooku (`pytest ... --noconftest`).

Co se tady hlídá (a proč):
  A) podezřelá hodnota se OZNAČÍ (a uloží — guard nemá cestu, jak ji zahodit),
  B) ⛔ HYPO hodnota projde VŽDY neoznačená, i když je zjevně podezřelá,
  C) přidání nového CGM zdroje NEVYŽADUJE zásah do jádra,
  D) Libre sémantika se přenosem do sdílené vrstvy nezměnila.
"""
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

import pytest

from services import cgm_ingest_guard as guard

NOW = datetime(2026, 8, 5, 12, 0, tzinfo=timezone.utc)


@dataclass
class R:
    """Minimální „reading" — guard čte jen value/timestamp/raw_value."""

    value: float
    timestamp: datetime
    raw_value: Optional[int] = None


def _series(n: int, *, value: float, step_min: int = 5, raw: Optional[int] = None,
            start: datetime = NOW - timedelta(hours=4)) -> list[R]:
    return [
        R(value=value, timestamp=start + timedelta(minutes=i * step_min), raw_value=raw)
        for i in range(n)
    ]


# ── A) Podezřelá hodnota se uloží a označí ──────────────────────────────────

def test_libre_bez_senzoru_oznaci_od_prvniho_neni_ale_nic_nezahodi():
    """⚠️ VĚDOMĚ UPRAVENO V4-20 — rozhodnutí majitele **O112 → B** (26. 9. 2026,
    PRUBEH „🔌 V4 — otázky"): „senzor není" značí jen měření OD okamžiku, kdy
    ho server POPRVÉ uviděl (`SensorState.absent_since`), ⛔ ne zpětně celou
    historii z /graph (dřív tu stálo „označí VŠE"). Bez známého okamžiku platí
    „od teď". Podstata testu (nic se nezahazuje) beze změny."""
    g = guard.get_guard_by_id("libre_linkup")
    items = _series(6, value=8.0, step_min=15, raw=144)
    state = guard.libre_sensor_state({}, NOW)  # žádný objekt `sensor`
    assert state.present is False

    # Okamžik neznámý ⇒ „od teď" ⇒ starší měření se ⛔ zpětně neoznačí.
    res = guard.evaluate(g, items, sensor_state=state, now=NOW)
    assert len(res.flags) == len(items)  # NIC se nezahazuje
    assert res.flagged == 0

    # Server „není" poprvé uviděl u 3. měření ⇒ označí se 3.–6.
    from dataclasses import replace
    since = items[2].timestamp
    res = guard.evaluate(g, items, sensor_state=replace(state, absent_since=since),
                         now=NOW)
    assert len(res.flags) == len(items)  # NIC se nezahazuje
    assert res.flags == [None, None] + [guard.FLAG_SENSOR_INACTIVE] * 4
    assert res.flagged == 4


def test_libre_po_expiraci_oznaci_sensor_expired():
    g = guard.get_guard_by_id("libre_linkup")
    activated = NOW - timedelta(days=20)  # životnost 15 dní → dávno po konci
    conn = {"sensor": {"sn": "ABC", "a": int(activated.timestamp())}}
    state = guard.libre_sensor_state(conn, NOW)

    assert state.present is True and state.expired is True
    res = guard.evaluate(g, _series(6, value=8.0, step_min=15, raw=144),
                         sensor_state=state, now=NOW)
    assert set(res.flags) == {guard.FLAG_SENSOR_EXPIRED}


def test_warmup_se_oznaci_platny_senzor_ne():
    g = guard.get_guard_by_id("libre_linkup")
    activated = NOW - timedelta(minutes=30)  # warm-up = 60 min
    conn = {"sensor": {"sn": "ABC", "a": int(activated.timestamp())}}
    state = guard.libre_sensor_state(conn, NOW)

    ve_warmupu = R(value=9.0, timestamp=activated + timedelta(minutes=10), raw_value=162)
    po_warmupu = R(value=9.0, timestamp=activated + timedelta(minutes=90), raw_value=162)
    res = guard.evaluate(g, [ve_warmupu, po_warmupu], sensor_state=state, now=NOW)

    assert res.flags[0] == guard.FLAG_WARMUP
    assert res.flags[1] is None


def test_zamrzla_rada_se_oznaci_kratka_plocha_glykemie_ne():
    g = guard.get_guard_by_id("dexcom_share")  # 5min kadence, práh 90 min / 8 bodů

    zamrzle = _series(24, value=7.2, step_min=5, raw=130)  # 115 min identických
    res = guard.evaluate(g, zamrzle, now=NOW)
    assert set(res.flags) == {guard.FLAG_FROZEN}

    # Půl hodiny plochá glykémie je normální → NEoznačovat.
    ploche = _series(7, value=7.2, step_min=5, raw=130)
    assert set(guard.evaluate(g, ploche, now=NOW).flags) == {None}


def test_dexcom_trend_notcomputable_se_oznaci_jako_slaby_signal():
    g = guard.get_guard_by_id("dexcom_share")
    items = [
        R(value=8.1, timestamp=NOW - timedelta(minutes=10), raw_value=146),
        R(value=9.4, timestamp=NOW - timedelta(minutes=5), raw_value=169),
    ]
    extras = [{"trend": "NotComputable"}, {"trend": "Flat"}]

    res = guard.evaluate(g, items, extras=extras, now=NOW)
    assert res.flags == [guard.FLAG_TREND_UNRELIABLE, None]
    # …ale ze statistik se NEvylučuje (chybějící šipka ≠ špatná hodnota).
    assert guard.FLAG_TREND_UNRELIABLE not in guard.STATS_EXCLUDED_FLAGS


def test_dexcom_share_o_senzoru_nic_nevi_a_bez_signalu_nic_neoznaci():
    """Share API nedává stav senzoru → bez heuristického nálezu = čistá data."""
    g = guard.get_guard_by_id("dexcom_share")
    assert g.provider_reports_sensor_state is False

    items = [
        R(value=6.0 + i * 0.3, timestamp=NOW - timedelta(minutes=5 * (10 - i)),
          raw_value=108 + i * 5)
        for i in range(10)
    ]
    assert set(guard.evaluate(g, items, now=NOW).flags) == {None}


# ── B) ⛔ HYPO PROJDE VŽDY ───────────────────────────────────────────────────

@pytest.mark.parametrize("hypo", [3.9, 3.2, 2.1, 4.0])
def test_hypo_hodnota_se_neoznaci_ani_pri_neaktivnim_senzoru(hypo):
    """Nejdůležitější test v souboru: čistota dat NIKDY nesmí přebít alarm."""
    g = guard.get_guard_by_id("libre_linkup")
    state = guard.libre_sensor_state({}, NOW)  # senzor podle Abbotta NENÍ

    item = R(value=hypo, timestamp=NOW - timedelta(minutes=1), raw_value=int(hypo * 18))
    res = guard.evaluate(g, [item], sensor_state=state, now=NOW)

    assert res.flags == [None]
    assert res.flagged == 0


def test_hypo_prebije_i_zamrzlou_radu():
    g = guard.get_guard_by_id("dexcom_share")
    items = _series(24, value=3.4, step_min=5, raw=61)  # zamrzlá řada V HYPO
    res = guard.evaluate(g, items, now=NOW)
    assert set(res.flags) == {None}


def test_guard_nikdy_nezahazuje_data():
    """Struktura, ne heuristika: výstup má vždy délku vstupu → nic se neztratí."""
    assert guard.POLICY_DROP_SUSPECT is False
    g = guard.get_guard_by_id("libre_linkup")
    state = guard.libre_sensor_state({}, NOW)
    for n in (0, 1, 5, 50):
        items = _series(n, value=12.0, step_min=15, raw=216)
        assert len(guard.evaluate(g, items, sensor_state=state, now=NOW).flags) == n


# ── C) Nový zdroj = jeden záznam, žádný zásah do jádra ──────────────────────

def test_pridani_noveho_zdroje_nevyzaduje_zasah_do_jadra():
    """Registrace adaptéru „zvenku" musí stačit — jádro (`evaluate`) se nemění."""
    novy = guard.CgmSourceGuard(
        id="test_nightscout",
        label="Nightscout",
        source_values=("nightscout_test",),
        provider_reports_sensor_state=True,
        warmup_minutes=120,
        frozen_span_minutes=60,
        frozen_min_points=5,
    )
    guard.register_guard(novy, replace=True)
    try:
        assert guard.get_guard_for_source("nightscout_test") is novy

        # Stejné jádro, jiná konfigurace → jiný práh warm-upu, bez jediné
        # změny v `evaluate()`.
        state = guard.SensorState(
            known=True, present=True, activated_at=NOW - timedelta(minutes=30)
        )
        item = R(value=11.0, timestamp=NOW - timedelta(minutes=5), raw_value=198)
        assert guard.evaluate(novy, [item], sensor_state=state, now=NOW).flags == [
            guard.FLAG_WARMUP
        ]

        # A hypo pojistka platí i pro nově přidaný zdroj — automaticky.
        hypo = R(value=3.1, timestamp=NOW - timedelta(minutes=5), raw_value=56)
        assert guard.evaluate(novy, [hypo], sensor_state=state, now=NOW).flags == [None]
    finally:
        guard._REGISTRY.pop("test_nightscout", None)


def test_registr_pokryva_oba_dnesni_zdroje():
    ids = {g.id for g in guard.known_guards()}
    assert {"libre_linkup", "dexcom_share"} <= ids
    assert guard.get_guard_for_source("libre_api").id == "libre_linkup"
    assert guard.get_guard_for_source("dexcom_share").id == "dexcom_share"
    assert guard.get_guard_for_source("manual") is None  # ruční zápis guard neřeší


def test_neznamy_stav_senzoru_nic_neoznaci():
    """„Nevím" NIKDY neznamená „označ" (fail-open směr)."""
    g = guard.get_guard_by_id("libre_linkup")
    items = _series(4, value=8.0, step_min=15, raw=144)
    res = guard.evaluate(g, items, sensor_state=guard.SensorState.unknown(), now=NOW)
    assert set(res.flags) == {None}


# ── D) Libre: sémantika po přenosu do sdílené vrstvy beze změny ─────────────

def test_libre_senzor_bez_pole_a_je_povazovan_za_platny():
    """Přítomný senzor bez času aktivace → nelze ověřit expiraci → NEoznačovat."""
    state = guard.libre_sensor_state({"sensor": {"sn": "XYZ"}}, NOW)
    assert state.present is True
    assert state.expired is None
    assert state.serial == "XYZ"

    g = guard.get_guard_by_id("libre_linkup")
    items = _series(4, value=8.0, step_min=15, raw=144)
    assert set(guard.evaluate(g, items, sensor_state=state, now=NOW).flags) == {None}


def test_libre_poller_wrapper_vraci_stejnou_semantiku_jako_driv():
    """`_sensor_active` (používá scripts/seed_libre_connection.py) musí dál platit."""
    from services.libre_link_up_poller import LibreLinkUpPoller

    aktivni = {"sensor": {"sn": "A", "a": int((NOW - timedelta(days=3)).timestamp())}}
    expirovany = {"sensor": {"sn": "B", "a": int((NOW - timedelta(days=30)).timestamp())}}

    assert LibreLinkUpPoller._sensor_active(aktivni, NOW)[0] is True
    assert LibreLinkUpPoller._sensor_active(expirovany, NOW)[0] is False
    assert LibreLinkUpPoller._sensor_active({}, NOW)[0] is False
    assert LibreLinkUpPoller._sensor_active(aktivni, NOW)[1]["serial"] == "A"


def test_stats_exclusion_clause_pousti_null_i_slaby_priznak():
    """Historické řádky (NULL) a `trend_unreliable` musí projít do statistik."""
    from models.glucose_reading import GlucoseReading

    sql = str(
        guard.stats_exclusion_clause(GlucoseReading.quality_flag).compile(
            compile_kwargs={"literal_binds": True}
        )
    )
    assert "IS NULL" in sql
    for flag in guard.STATS_EXCLUDED_FLAGS:
        assert flag in sql
    assert guard.FLAG_TREND_UNRELIABLE not in sql
