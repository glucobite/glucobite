"""🩺 B7 (30. 9. 2026, schváleno majitelem) — Health Connect je VOLITELNÝ.

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Dohled dával testerovi *„Vidět, neřešit hned"* **jen** kvůli
``hc_permissions_missing``: appka nemá oprávnění k Health Connectu. Tester ale
Health Connect **nikdy nepoužíval** — je volitelný stejně jako Oura a Garmin.
⇒ Stav, který je špatně od prvního dne, se člověk naučí ignorovat.

NOVÉ PRAVIDLO
-------------
Nález (``hc_permissions_missing`` → ``degraded``, ``hc_permissions_unknown``
→ ``unknown``) vzniká ⛔ JEN když se Health Connect u pacienta **očekává**:

* záměr uživatele (``user_data_sources``) = „používat", nebo
* z Health Connectu přišla data za posledních 30 dní (= oprávnění bylo
  a nejspíš se odebralo).

Jinak ⛔ žádný nález ani stav — jen informace v bloku ``permissions``.

⭐ „Očekává se" má JEDNU definici: ``patient_sources_service.
health_connect_expected`` (záměr přebíjí data, hranice 30 dní je táž
``data_within_expected_window``, kterou používá ``classify_source``).
Dohled ji bere z hotového bloku ``sources`` ⇒ ⛔ žádný nový dotaz do DB.

Statické (bez DB):
    cd backend && python -m pytest --noconftest -q tests/test_b7_hc_volitelny_2026_09_30.py
"""
from __future__ import annotations

import inspect
import os
from datetime import datetime, timedelta, timezone

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402

from services import patient_ops_service as ops  # noqa: E402
from services import patient_sources_service as pss  # noqa: E402
from services.patient_ops_service import Thresholds, evaluate_patient  # noqa: E402

NOW = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)
TH = Thresholds()
HC_REASONS = {"hc_permissions_missing", "hc_permissions_unknown"}


def _hb(**overrides) -> dict:
    """Zdravý tep z APK ≥ 1.12.0 (pole HC posílat umí)."""
    base = {
        "received_at": NOW - timedelta(minutes=5),
        "monitoring_enabled": True,
        "fgs_running": True,
        "last_reading_source": "dexcom_share",
        "consecutive_failures": 0,
        "watchdog_armed_for": NOW + timedelta(minutes=40),
        "perm_notifications": True,
        "perm_battery_unrestricted": True,
        "perm_exact_alarms": True,
        "perm_dnd_policy": True,
        "dnd_bypass_active": True,
        "alarm_low_enabled": True,
        "hc_permissions_granted": True,
        "app_version": "1.20.0+28",
        "cgm_source": "dexcom_share",
        "cgm_source_connected": True,
    }
    base.update(overrides)
    return base


def _series(end: datetime, *, minutes_back: int, step_min: int = 5) -> list[datetime]:
    return [end - timedelta(minutes=o) for o in range(0, minutes_back + 1, step_min)]


def _eval(granted, **kw) -> dict:
    return evaluate_patient(
        now=NOW,
        label="P-b7",
        cgm_last_at=NOW - timedelta(minutes=4),
        night_timestamps=_series(NOW, minutes_back=12 * 60),
        heartbeat=_hb(hc_permissions_granted=granted),
        thresholds=TH,
        **kw,
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1) evaluate_patient — nález jen když se HC očekává
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("hc_expected", [False, None])
def test_tester_bez_health_connectu_nesviti(hc_expected):
    """🗣️ Přesně případ testera: oprávnění nemá, HC nikdy nepoužíval.

    🔴 Na kódu před B7 tenhle test padá (``evaluate_patient`` parametr
    ``hc_expected`` nezná a nález ``hc_permissions_missing`` přidal vždy)."""
    v = _eval(False, hc_expected=hc_expected)
    assert not HC_REASONS & set(v["reasons"]), v["reasons"]
    assert v["state"] == "ok", v
    # ⭐ Informace v kartě zůstává (šedě, bez stavu).
    assert v["permissions"]["hc_permissions_granted"] is False


def test_bez_parametru_je_to_nevime_a_nesviti():
    """Přímé volání bez ``hc_expected`` (⛔ nevíme, jestli se HC čeká) ⇒ ⛔ nález."""
    v = evaluate_patient(
        now=NOW, label="P-b7", cgm_last_at=NOW - timedelta(minutes=4),
        night_timestamps=_series(NOW, minutes_back=12 * 60),
        heartbeat=_hb(hc_permissions_granted=False), thresholds=TH,
    )
    assert "hc_permissions_missing" not in v["reasons"]
    assert v["state"] == "ok"


def test_ocekavany_hc_bez_opravneni_je_degraded():
    """Používá HC (záměr / data) a oprávnění chybí ⇒ ⚠️ vidět, budit ne."""
    v = _eval(False, hc_expected=True)
    assert "hc_permissions_missing" in v["reasons"]
    assert v["state"] == "degraded"


def test_ocekavany_hc_nevime_je_unknown_neocekavany_mlci():
    assert "hc_permissions_unknown" in _eval(None, hc_expected=True)["reasons"]
    assert _eval(None, hc_expected=True)["state"] == "unknown"
    for hc_expected in (False, None):
        v = _eval(None, hc_expected=hc_expected)
        assert not HC_REASONS & set(v["reasons"]) and v["state"] == "ok"


def test_opravneni_ma_nikdy_nic():
    for hc_expected in (True, False, None):
        v = _eval(True, hc_expected=hc_expected)
        assert not HC_REASONS & set(v["reasons"]) and v["state"] == "ok"


def test_alarmova_cesta_beze_zmeny():
    """⛔ HC nikdy nezvedne ``critical`` a nesmaže alarmové nálezy."""
    v = evaluate_patient(
        now=NOW, label="P-b7", cgm_last_at=NOW - timedelta(minutes=4),
        night_timestamps=_series(NOW, minutes_back=12 * 60),
        heartbeat=_hb(hc_permissions_granted=False, perm_notifications=False),
        thresholds=TH, hc_expected=False,
    )
    assert "notifications_denied" in v["reasons"] and v["state"] == "critical"
    assert _eval(False, hc_expected=True)["state"] != "critical"


# ═══════════════════════════════════════════════════════════════════════════
# 2) JEDNA definice „očekává se" — health_connect_expected
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize(
    "intent, last, expected",
    [
        (True, None, True),                            # „používat" bez dat
        (False, NOW - timedelta(days=1), False),       # „nepoužívat" přebíjí data
        (None, NOW - timedelta(days=10), True),        # data 10 dní ⇒ čeká se
        (None, NOW - timedelta(days=30), True),        # hranice 30 dní včetně
        (None, NOW - timedelta(days=30, seconds=1), False),
        (None, NOW - timedelta(days=40), False),
        (None, None, False),                           # nikdy nic ⇒ nečeká se
    ],
)
def test_health_connect_expected(intent, last, expected):
    assert pss.health_connect_expected(intent_override=intent, last_data_at=last, now=NOW) is expected


def test_hranice_je_stejna_jako_v_inventari_zdroju():
    """⛔ Dvě definice „nedávných dat" = dvě pravdy. ``classify_source`` bez
    detekce řekne ⚪ nečeká se PRÁVĚ tehdy, když HC „neočekává" dohled."""
    for days in (0, 1, 29, 30, 31, 45, 365):
        last = NOW - timedelta(days=days)
        item = pss.classify_source(key="health_connect", now=NOW, expected=None,
                                   last_data_at=last, anchor="data", detection="none")
        recent = pss.data_within_expected_window(last, NOW)
        assert (item["state"] != pss.STATE_NOT_EXPECTED) is recent, days
        assert pss.health_connect_expected(intent_override=None, last_data_at=last, now=NOW) is recent


def _blok(item: dict | None, consent="granted") -> dict:
    if consent != "granted":
        return pss.block_without_consent(consent)
    return {"consent": consent, "items": [] if item is None else [item], "not_expected": []}


def _hc_item(*, expected, detection, last):
    return pss.classify_source(key="health_connect", now=NOW, expected=expected,
                               last_data_at=last, anchor="data" if last else None,
                               detection=detection)


def test_z_bloku_sources_bez_dotazu_do_db():
    # tester: tep říká „nemá oprávnění" (inventář ⇒ ⚪), žádná data, žádný záměr
    assert pss.health_connect_expected_from_sources(
        _blok(_hc_item(expected=False, detection="heartbeat", last=None)), now=NOW) is False
    # ⭐ oprávnění odebrané: tep „nemá", ale data před 3 dny ⇒ ČEKÁ SE
    assert pss.health_connect_expected_from_sources(
        _blok(_hc_item(expected=False, detection="heartbeat", last=NOW - timedelta(days=3))),
        now=NOW) is True
    # záměr „používat" bez dat ⇒ čeká se
    assert pss.health_connect_expected_from_sources(
        _blok(_hc_item(expected=True, detection="intent", last=None)), now=NOW) is True
    # záměr „nepoužívat" i s čerstvými daty ⇒ nečeká se
    assert pss.health_connect_expected_from_sources(
        _blok(_hc_item(expected=False, detection="intent", last=NOW - timedelta(hours=2))),
        now=NOW) is False


@pytest.mark.parametrize("block", [
    None,
    {},
    pss.block_without_consent("missing"),
    pss.block_without_consent("unknown"),
    {"consent": "granted", "items": [], "not_expected": []},
    {"consent": "granted", "items": [{"key": "health_connect", "detection": "probe_failed",
                                      "expected": None, "state": "unknown", "last_data_at": None}]},
])
def test_z_bloku_nevime_je_none(block):
    """❔ Bez souhlasu / selhaná sonda / chybí řádek ⇒ ``None`` (⛔ nález)."""
    assert pss.health_connect_expected_from_sources(block, now=NOW) is None


# ═══════════════════════════════════════════════════════════════════════════
# 3) ZAPOJENÍ v collect_patient_ops (⛔ N+1, ⛔ druhá definice)
# ═══════════════════════════════════════════════════════════════════════════


def test_collect_predava_hc_expected_ze_sources():
    zdroj = inspect.getsource(ops.collect_patient_ops)
    assert "hc_expected=_pss.health_connect_expected_from_sources(sources" in zdroj
    # blok `sources` se počítá PŘED evaluate_patient (jinak by nebylo z čeho)
    assert zdroj.index("collect_for_user(") < zdroj.index("evaluate_patient(")
    # ⛔ žádná druhá definice „očekává se" v dohledu pacienta
    assert "EXPECTED_WITHIN" not in inspect.getsource(ops)
    assert "user_source_intents" not in inspect.getsource(ops)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
