"""Hypo-risk skóre (M153, id 11) jede podle PRIORITNÍHO senzoru — K2-1 / K3-1 / DK2.

ROZHODNUTÍ MAJITELE (ROZHODNUTI-FINAL.md):
  * K2-1: *„dal bych to tak, že si člověk prostě vybere senzor a ten má prioritu,
    druhý tam je ‚jen do počtu'"* — všechny alarmy (i hypo-risk skóre na serveru)
    přes STEJNÝ výběr senzoru jako obrazovka.
  * DK2: prioritní platí na všechno včetně alarmů; „mám data" = poslední bod
    ≤ 15 min. ⚠️ Vědomý důsledek: prioritní Dexcom 5,5 a Libre 3,2 ⇒ alarm
    GlucoBite **nepřijde** (hlavní alarmy zajišťuje aplikace senzoru, DK1).
  * K3-1: prioritní senzor bez dat 15 min ⇒ alarmy jedou podle druhého.

Dřív (do 25. 9. 2026) skóre bralo ``worst_case_per_source`` = nejnižší čerstvou
hodnotu napříč VŠEMI senzory („nepřekročitelné pravidlo #2", zrušeno K2-1).

Test jde přes skutečnou DB a skutečný ``calculate_risk_score`` (tentýž, který
volá ``tasks/risk_monitor.py`` i ``GET /statistics/hypo-risk``).
"""
from datetime import datetime, timedelta, timezone

from models.glucose_reading import GlucoseReading
from models.user_profile import UserProfile
from routers.statistics import calculate_risk_score

PREFER_DEXCOM = {"cgm": {"mode": "prefer", "preferred": "dexcom_share"}}


def _now() -> datetime:
    return datetime.now(timezone.utc)


_seq = {"n": 0}


def _reading(user_id: int, value: float, minutes_ago: float, source: str) -> GlucoseReading:
    _seq["n"] += 1
    return GlucoseReading(
        user_id=user_id,
        value=value,
        timestamp=_now() - timedelta(minutes=minutes_ago),
        source=source,
        idempotency_key=f"hr-{source[:6]}-{_seq['n']}-{int(minutes_ago * 60)}",
        is_calibration=False,
    )


async def _setup(db, user_id: int, prefs: dict, rows: list[GlucoseReading]) -> None:
    db.add(UserProfile(user_id=user_id, data_source_preferences=prefs))
    for r in rows:
        db.add(r)
    await db.flush()


async def test_prioritni_dexcom_cerstvy_skore_nebere_libre_3_2(db, test_user):
    """⭐ Modelová situace K3-1: preference Dexcom, Dexcom 5,5 čerstvý, Libre 3,2
    ⇒ hypo-risk bere 5,5 (ne 3,2)."""
    uid = test_user.id
    await _setup(db, uid, PREFER_DEXCOM, [
        # Dexcom: stabilně 5,5 (5min kadence)
        _reading(uid, 5.5, 1, "dexcom_share"),
        _reading(uid, 5.5, 6, "dexcom_share"),
        _reading(uid, 5.5, 11, "dexcom_share"),
        # Libre: 3,2 a klesá
        _reading(uid, 3.2, 0.5, "libre_api"),
        _reading(uid, 3.6, 3, "libre_api"),
        _reading(uid, 4.0, 6, "libre_api"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 5.5, (
        "K2-1: skóre jede podle prioritního senzoru; Libre 3,2 je „jen do počtu“"
    )
    assert risk.cgm_trend == "stable", "trend z řady PRIORITNÍHO senzoru"
    assert not any("CGM" in f for f in risk.contributing_factors)


async def test_prioritni_dexcom_20_min_stary_skore_bere_libre(db, test_user):
    """⭐ K3-1: prioritní Dexcom mlčí > 15 min ⇒ skóre jede podle Libre (3,2)."""
    uid = test_user.id
    await _setup(db, uid, PREFER_DEXCOM, [
        _reading(uid, 5.5, 20, "dexcom_share"),
        _reading(uid, 5.5, 25, "dexcom_share"),
        _reading(uid, 3.2, 0.5, "libre_api"),
        _reading(uid, 3.6, 3, "libre_api"),
        _reading(uid, 4.0, 6, "libre_api"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.2
    assert risk.cgm_trend in ("falling", "rapidly_falling")
    assert risk.score >= 35


async def test_prioritni_dexcom_16_min_stary_je_vypadek(db, test_user):
    """Hranice 15 min (DK2 „mám data" = ≤ 15 min): 16 min ⇒ už druhý senzor.
    (Dexcom 16 min je ještě v 20min okně dotazu — tady se rozhoduje priorita.)"""
    uid = test_user.id
    await _setup(db, uid, PREFER_DEXCOM, [
        _reading(uid, 5.5, 16, "dexcom_share"),
        _reading(uid, 3.2, 0.5, "libre_api"),
        _reading(uid, 3.4, 3, "libre_api"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.2


async def test_jen_jeden_senzor_plati_bez_ohledu_na_prioritu(db, test_user):
    """DK2: data jen z jednoho CGM ⇒ ten jeden, i když není prioritní."""
    uid = test_user.id
    await _setup(db, uid, PREFER_DEXCOM, [
        _reading(uid, 3.1, 1, "libre_api"),
        _reading(uid, 3.5, 4, "libre_api"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.1
    assert risk.score >= 35


async def test_prioritni_libre_hypo_se_hlasi(db, test_user):
    """Opačná preference: prioritní Libre 3,2, Dexcom 5,5 ⇒ skóre vidí 3,2."""
    uid = test_user.id
    await _setup(db, uid, {"cgm": {"mode": "prefer", "preferred": "libre_linkup"}}, [
        _reading(uid, 5.5, 1, "dexcom_share"),
        _reading(uid, 3.2, 2, "libre_api"),
        _reading(uid, 3.6, 5, "libre_api"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.2
