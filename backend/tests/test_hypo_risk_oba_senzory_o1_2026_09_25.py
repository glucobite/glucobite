"""O1 → c (25. 9. 2026): priorita NENASTAVENÁ + dva čerstvé senzory ⇒ hypo-risk
vidí NEJHORŠÍ (nejnižší) čerstvou hodnotu, jako před V1.

ROZHODNUTÍ MAJITELE (doslova *„jednoznačně C"*):
  * když appka vidí dva (nebo víc) známé senzory s čerstvými daty (≤ 15 min)
    a priorita NENÍ nastavená ⇒ alarmuje z obou (nic se neztiší, DK5) a zeptá
    se, který je prioritní,
  * na backendu pro hypo-risk: priorita nenastavená + ≥ 2 čerstvé zdroje ⇒
    minimum z čerstvých zdrojů. S NASTAVENOU prioritou beze změny (K2-1/DK2,
    testy ``test_hypo_risk_priorita_2026_09_25.py``).

Proč: po V1 (K2-1) bral režim „nejnovější" jen nejnovější bod ⇒ se dvěma
senzory prakticky jen Libre ⇒ hypo viditelná jen na Dexcomu se do skóre
nedostala. To bylo ztišení MIMO schválenou výjimku DK2 (ta mluví o prioritním).

DB testy jdou přes skutečný ``calculate_risk_score`` (tentýž, který volá
``tasks/risk_monitor.py`` i ``GET /statistics/hypo-risk``).
"""
from datetime import datetime, timedelta, timezone

from models.glucose_reading import GlucoseReading
from models.user_profile import UserProfile
from routers.statistics import calculate_risk_score
from services import cgm_source_priority as csp

PREFER_DEXCOM = {"cgm": {"mode": "prefer", "preferred": "dexcom_share"}}
LATEST = {"cgm": {"mode": "latest"}}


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
        idempotency_key=f"o1-{source[:6]}-{_seq['n']}-{int(minutes_ago * 60)}",
        is_calibration=False,
    )


async def _setup(db, user_id: int, prefs, rows: list[GlucoseReading]) -> None:
    if prefs is not None:
        db.add(UserProfile(user_id=user_id, data_source_preferences=prefs))
    for r in rows:
        db.add(r)
    await db.flush()


def _libre_55_dexcom_32(uid: int) -> list[GlucoseReading]:
    """Modelová noc: Libre 5,5 (čerstvý, à 1 min), Dexcom 3,2 a klesá (à 5 min)."""
    return [
        _reading(uid, 5.5, 0.5, "libre_api"),
        _reading(uid, 5.5, 2, "libre_api"),
        _reading(uid, 5.5, 4, "libre_api"),
        _reading(uid, 3.2, 3, "dexcom_share"),
        _reading(uid, 3.8, 8, "dexcom_share"),
        _reading(uid, 4.4, 13, "dexcom_share"),
    ]


# ─── DB: skutečný calculate_risk_score ──────────────────────────────────────

async def test_priorita_nenastavena_libre_5_5_dexcom_3_2_skore_bere_3_2(db, test_user):
    """⭐ O1 → c: profil BEZ preference (výchozí), Libre 5,5 + Dexcom 3,2 čerstvé
    ⇒ hypo-risk bere 3,2 (nejhorší z čerstvých), trend z řady Dexcomu."""
    uid = test_user.id
    await _setup(db, uid, None, _libre_55_dexcom_32(uid))

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.2, (
        "O1 → c: bez nastavené priority se hypo z Dexcomu NESMÍ ztratit "
        "za novějším Libre 5,5"
    )
    assert risk.cgm_trend in ("falling", "rapidly_falling"), "trend z řady Dexcomu"
    assert risk.score >= 35


async def test_vyslovne_latest_se_chova_stejne(db, test_user):
    """Uložené ``{"mode": "latest"}`` = priorita nenastavená ⇒ také 3,2."""
    uid = test_user.id
    await _setup(db, uid, LATEST, _libre_55_dexcom_32(uid))

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 3.2


async def test_s_prioritou_dexcom_beze_zmeny(db, test_user):
    """K2-1 beze změny: priorita Dexcom, Dexcom 5,5 čerstvý + Libre 3,2 ⇒ 5,5."""
    uid = test_user.id
    await _setup(db, uid, PREFER_DEXCOM, [
        _reading(uid, 5.5, 1, "dexcom_share"),
        _reading(uid, 5.5, 6, "dexcom_share"),
        _reading(uid, 3.2, 0.5, "libre_api"),
        _reading(uid, 3.6, 3, "libre_api"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 5.5


async def test_priorita_nenastavena_jen_jeden_cerstvy(db, test_user):
    """DK2 bod 3: čerstvý je jen jeden senzor (Dexcom 3,2 je 18 min starý)
    ⇒ ten jeden (Libre 5,5), beze změny."""
    uid = test_user.id
    await _setup(db, uid, None, [
        _reading(uid, 5.5, 0.5, "libre_api"),
        _reading(uid, 5.6, 2, "libre_api"),
        _reading(uid, 3.2, 18, "dexcom_share"),
    ])

    risk = await calculate_risk_score(db, uid)

    assert risk.cgm_value == 5.5


# ─── Čistá funkce select_for_alarm ─────────────────────────────────────────

NOW = datetime(2026, 9, 25, 3, 0, tzinfo=timezone.utc)


class _Row:
    def __init__(self, source: str, value: float, minutes_ago: float):
        self.source = source
        self.value = value
        self.timestamp = NOW - timedelta(minutes=minutes_ago)


def test_select_for_alarm_bez_priority_dva_cerstve_vraci_minimum():
    rows = [_Row("libre_api", 5.0, 1), _Row("dexcom_share", 3.2, 4)]
    chosen = csp.select_for_alarm(rows, None, now=NOW)
    assert chosen is not None
    assert chosen.value == 3.2
    assert chosen.source_id == "dexcom_share"


def test_select_for_alarm_bez_priority_generator_se_nevycerpa():
    """Vstup smí být jednorázový iterátor (volající posílají i generátory)."""
    rows = (r for r in [_Row("libre_api", 5.0, 1), _Row("dexcom_share", 3.2, 4)])
    chosen = csp.select_for_alarm(rows, csp.DEFAULT_PREFERENCE, now=NOW)
    assert chosen is not None and chosen.value == 3.2


def test_select_for_alarm_bez_priority_stary_druhy_nerozhoduje():
    rows = [_Row("libre_api", 5.0, 1), _Row("dexcom_share", 3.2, 16)]
    chosen = csp.select_for_alarm(rows, None, now=NOW)
    assert chosen is not None and chosen.value == 5.0


def test_select_for_alarm_s_prioritou_beze_zmeny():
    pref = csp.CgmSourcePreference(mode=csp.MODE_PREFER, preferred="dexcom_share")
    rows = [_Row("libre_api", 3.2, 0), _Row("dexcom_share", 5.5, 1)]
    assert csp.select_for_alarm(rows, pref, now=NOW).value == 5.5
