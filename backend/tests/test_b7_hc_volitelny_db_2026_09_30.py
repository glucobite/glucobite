"""🩺 B7 (30. 9. 2026) — Health Connect volitelný: zapojení přes DB.

Čistá pravidla hlídá ``test_b7_hc_volitelny_2026_09_30.py`` (bez DB). Tady se
měří, že ``collect_patient_ops`` opravdu pošle do ``evaluate_patient``
rozhodnutí z bloku ``sources`` — tep ``hc_permissions_granted=False`` u dvou
pacientů, jeden HC nikdy nepoužil (tester), druhý ho používá.

⚠️ ``collect_for_user`` se podstrčí (souhlas / záměr / kotva HC mají vlastní
testy v ``test_ocekavane_zdroje_pacienta_2026_09_23.py``); měří se zapojení.

    GB_PGDATA=/tmp/pg_b7 bash scripts/dev-sandbox-postgres.sh backend/tests/test_b7_hc_volitelny_db_2026_09_30.py
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

NOW = datetime(2026, 9, 30, 10, 0, tzinfo=timezone.utc)


def _cteni(uid, ts):
    from models.glucose_reading import GlucoseReading

    return GlucoseReading(user_id=uid, value=6.0, timestamp=ts, source="dexcom_share",
                          idempotency_key=str(uuid.uuid4()))


def _tep(uid, device):
    from models.device_monitor_heartbeat import DeviceMonitorHeartbeat

    return DeviceMonitorHeartbeat(
        user_id=uid, device_id=device, received_at=NOW - timedelta(minutes=5),
        app_version="1.20.0+28", monitoring_enabled=True, fgs_running=True,
        consecutive_failures=0, watchdog_armed_for=NOW + timedelta(minutes=40),
        perm_notifications=True, perm_battery_unrestricted=True, perm_exact_alarms=True,
        perm_dnd_policy=True, dnd_bypass_active=True, alarm_low_enabled=True,
        hc_permissions_granted=False, cgm_source="dexcom_share", cgm_source_connected=True,
    )


@pytest.mark.asyncio
async def test_collect_hc_nalez_jen_u_pacienta_ktery_hc_pouziva(db, monkeypatch):
    from config import settings
    from models.user import User
    from services import patient_sources_service as pss
    from services.patient_ops_service import collect_patient_ops, pseudonym

    tester = User(email="b7-tester@example.test", username="b7tester",
                  hashed_password="x", is_active=True)
    uzivatel_hc = User(email="b7-hc@example.test", username="b7hc",
                       hashed_password="x", is_active=True)
    db.add_all([tester, uzivatel_hc])
    await db.flush()
    for u in (tester, uzivatel_hc):
        t = NOW - timedelta(hours=14)
        while t <= NOW - timedelta(minutes=3):
            db.add(_cteni(u.id, t))
            t += timedelta(minutes=5)
        db.add(_tep(u.id, f"b7-{u.id}"))
    await db.flush()

    async def _podstrceny_blok(_db, user_id, *, now, heartbeat=None):
        if user_id == uzivatel_hc.id:
            # data z HC před 3 dny, tep „nemá oprávnění" ⇒ nejspíš odebráno
            last = now - timedelta(days=3)
            item = pss.classify_source(key="health_connect", now=now, expected=False,
                                       last_data_at=last, anchor="data", detection="heartbeat")
        else:
            # tester: HC nikdy nepoužil — žádná data, žádný záměr
            item = pss.classify_source(key="health_connect", now=now, expected=False,
                                       last_data_at=None, anchor=None, detection="heartbeat")
        return {"consent": "granted", "items": [item], "not_expected": []}

    monkeypatch.setattr(pss, "collect_for_user", _podstrceny_blok)

    out = await collect_patient_ops(db, now=NOW)
    salt = getattr(settings, "patient_ops_pseudonym_salt", "") or ""
    by = {p["label"]: p for p in out["patients"]}
    p_tester = by[pseudonym(tester.id, salt)]
    p_hc = by[pseudonym(uzivatel_hc.id, salt)]

    # 🔴 Na kódu před B7: tester `degraded` + `hc_permissions_missing`.
    assert "hc_permissions_missing" not in p_tester["reasons"], p_tester["reasons"]
    assert p_tester["state"] == "ok", (p_tester["state"], p_tester["reasons"])
    assert p_tester["permissions"]["hc_permissions_granted"] is False  # informace zůstává
    assert p_tester["sources"]["items"][0]["key"] == "health_connect"  # blok beze změny

    assert "hc_permissions_missing" in p_hc["reasons"], p_hc["reasons"]
    assert p_hc["state"] == "degraded"


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
