# -*- coding: utf-8 -*-
"""⭐ Dohled nad úlohami a ops pacienta — „nic nezmizí potichu“ (V1-G2, 25. 9. 2026).

SECOPS15 — ``proactive_alerts_monitor`` a ``recalc_monitor`` polykaly chybu
každého pacienta a na konci tiku VŽDY hlásily ``record_success`` ⇒ dohled
ukazoval zelenou smyčku, která týden nic neudělala. Po opravě: kterékoli
selhání v tiku ⇒ po doběhnutí VŠECH pacientů ``record_error`` (⛔ nikdo
nepřijde o svůj běh kvůli cizí chybě). ``_scheduler_summary({})`` (prázdný
snapshot) ⇒ ❔ ``unknown``, ⛔ ne ``ok``.

SECOPS09 — ``patient_ops_service.collect_patient_ops`` četl „poslední CGM“
ze VŠECH řádků (ruční glukometr, kalibrace, smazané, budoucnost) ⇒ ruční
měření před 2 min schovalo 4 h mrtvý senzor v noci. Po opravě filtry jako
``repositories/glucose_reading_repo.list_recent_for_arbitration``.
"""
from __future__ import annotations

import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest

import database
from services import admin_dashboard_service as ads
from tasks import proactive_alerts_monitor as pam
from tasks import recalc_monitor as rcm
from tasks import task_registry as reg


# ── pomůcky: jeden tik smyčky bez DB ─────────────────────────────────────────

class _Vysledek:
    def __init__(self, rows):
        self._rows = rows

    def fetchall(self):
        return self._rows


class _FalesnaDb:
    """Vrací seznam aktivních uživatelů (1, 2, 3) — víc smyčka nepotřebuje."""

    async def execute(self, *a, **kw):
        return _Vysledek([(1,), (2,), (3,)])


class _Ctx:
    async def __aenter__(self):
        return _FalesnaDb()

    async def __aexit__(self, *exc):
        return False


@asynccontextmanager
async def _zamek(*a, **kw):
    yield True


def _jeden_tik(monkeypatch, modul):
    """Smyčka proběhne PRÁVĚ jednou (pak signál vypínání)."""
    stav = {"n": 0}

    def _stop():
        stav["n"] += 1
        return stav["n"] > 1

    async def _spanek(_s):
        return None

    monkeypatch.setattr(modul, "scheduler_stopping", _stop)
    monkeypatch.setattr(modul, "scheduler_sleep", _spanek)
    monkeypatch.setattr(modul, "scheduler_lock", _zamek)
    monkeypatch.setattr(database, "AsyncSessionLocal", lambda: _Ctx())


@pytest.fixture(autouse=True)
def _registr():
    reg.reset_for_tests()
    yield
    reg.reset_for_tests()


def _uloha(nazev):
    return reg.snapshot()["tasks"][nazev]


def _polozka(nazev):
    _, _, items = ads._scheduler_summary(reg.snapshot())
    return next(i for i in items if i["name"] == nazev)


# ═══════════════════════════════════════════════════════════════════════════
# SECOPS15 — proactive_alerts_monitor
# ═══════════════════════════════════════════════════════════════════════════

async def test_secops15_proactive_selhani_vsech_je_videt(monkeypatch):
    _jeden_tik(monkeypatch, pam)

    async def _vybuch(uid):
        raise RuntimeError("simulovaná chyba pacienta")

    monkeypatch.setattr(pam, "_evaluate_user", _vybuch)

    await pam.schedule_proactive_alerts_monitor()

    t = _uloha(reg.TASK_PROACTIVE)
    assert t["consecutive_failures"] >= 1, "selhání všech pacientů ⇒ smyčka hlásí úspěch"
    assert t["success_count"] == 0
    assert _polozka(reg.TASK_PROACTIVE)["state"] != ads.STATE_OK


async def test_secops15_proactive_jeden_vadny_neukradne_beh_ostatnim(monkeypatch):
    """Chyba u pacienta 2 ⇒ pacienti 1 a 3 PŘESTO proběhnou; tik je ale chybový."""
    _jeden_tik(monkeypatch, pam)
    probehli = []

    async def _hodnoceni(uid):
        probehli.append(uid)
        if uid == 2:
            raise RuntimeError("jen pacient 2")
        return 1

    monkeypatch.setattr(pam, "_evaluate_user", _hodnoceni)

    await pam.schedule_proactive_alerts_monitor()

    assert probehli == [1, 2, 3]
    assert _uloha(reg.TASK_PROACTIVE)["consecutive_failures"] == 1


async def test_secops15_proactive_bez_chyby_je_uspech(monkeypatch):
    _jeden_tik(monkeypatch, pam)

    async def _ok(uid):
        return 1

    monkeypatch.setattr(pam, "_evaluate_user", _ok)

    await pam.schedule_proactive_alerts_monitor()

    t = _uloha(reg.TASK_PROACTIVE)
    assert t["consecutive_failures"] == 0 and t["success_count"] == 1
    assert t["processed_count"] == 3


# ═══════════════════════════════════════════════════════════════════════════
# SECOPS15 — recalc_monitor
# ═══════════════════════════════════════════════════════════════════════════

def _recalc_sluzby(monkeypatch, *, meal_ok: bool, isf_ok: bool, iob_ok: bool = True):
    import services.isf_service as isf
    import services.meal_auc_service as mas
    import services.recalc_invalidation as ri
    import utils.db_locks as locks

    async def _meal(db, uid):
        if not meal_ok:
            raise RuntimeError("meal boom")
        return 1, 0

    async def _isf(db=None, user_id=None):
        if not isf_ok:
            raise RuntimeError("isf boom")
        return 1

    monkeypatch.setattr(mas, "run_full_historical", _meal)
    monkeypatch.setattr(isf, "calculate_isf_from_corrections", _isf)
    monkeypatch.setattr(locks, "user_recalc_lock", _zamek)
    monkeypatch.setattr(rcm, "_last_run", {})

    # ⭐ Q13 A (V2a-A3, C21): _recalc_user nově dělá i pravidelnou kontrolu IOB
    # za 24 h (reconcile_iob_recent). Test podvrhuje falešnou DB ⇒ skutečný
    # přepočet by na ní spadl a započetl se do `failed` (SECOPS15 — správně).
    # Proto ji podvrhneme stejně jako meal/ISF; výsledek řídí `iob_ok`.
    async def _iob(uid):
        return "done" if iob_ok else "error"

    monkeypatch.setattr(ri, "reconcile_iob_recent", _iob)


async def test_secops15_recalc_polknuta_chyba_je_videt(monkeypatch):
    _jeden_tik(monkeypatch, rcm)
    _recalc_sluzby(monkeypatch, meal_ok=False, isf_ok=True)

    await rcm.schedule_recalc_monitor()

    t = _uloha(reg.TASK_RECALC)
    assert t["consecutive_failures"] >= 1, "přepočet selhal u všech ⇒ smyčka hlásí úspěch"
    assert _polozka(reg.TASK_RECALC)["state"] != ads.STATE_OK
    # ⛔ „naposledy přepočteno“ se nesmí posunout, když přepočet selhal
    assert rcm._last_run == {}


async def test_secops15_recalc_isf_selze_meal_i_tak_probehne(monkeypatch):
    """Nezávislost zůstává: ISF chyba ⛔ nezastaví meal (a naopak)."""
    _jeden_tik(monkeypatch, rcm)
    _recalc_sluzby(monkeypatch, meal_ok=True, isf_ok=False)

    await rcm.schedule_recalc_monitor()

    assert _uloha(reg.TASK_RECALC)["consecutive_failures"] == 1


async def test_secops15_recalc_bez_chyby_je_uspech(monkeypatch):
    _jeden_tik(monkeypatch, rcm)
    _recalc_sluzby(monkeypatch, meal_ok=True, isf_ok=True)

    await rcm.schedule_recalc_monitor()

    t = _uloha(reg.TASK_RECALC)
    assert t["consecutive_failures"] == 0 and t["success_count"] == 1
    assert set(rcm._last_run) == {1, 2, 3}


async def test_secops15_recalc_chyba_iob_kontroly_je_videt(monkeypatch):
    """Q13 A + SECOPS15: selže-li pravidelná kontrola IOB, přepočet ⛔ nehlásí úspěch."""
    _jeden_tik(monkeypatch, rcm)
    _recalc_sluzby(monkeypatch, meal_ok=True, isf_ok=True, iob_ok=False)

    await rcm.schedule_recalc_monitor()

    assert _uloha(reg.TASK_RECALC)["consecutive_failures"] >= 1
    assert rcm._last_run == {}


# ═══════════════════════════════════════════════════════════════════════════
# SECOPS15 — _scheduler_summary: prázdno ⛔ není „ok“
# ═══════════════════════════════════════════════════════════════════════════

def test_secops15_prazdny_snapshot_je_nevime():
    state, _counts, items = ads._scheduler_summary({})
    assert state == ads.STATE_UNKNOWN, state
    assert items == []


def test_secops15_snapshot_bez_all_ok_je_nevime():
    state, _c, _i = ads._scheduler_summary({"tasks": {}})
    assert state == ads.STATE_UNKNOWN


def test_secops15_zdravy_snapshot_zustava_ok():
    for nazev in reg.EXPECTED_TASKS:
        reg.record_tick(nazev, interval_sec=600)
        reg.record_success(nazev, processed=0)
    state, _c, _i = ads._scheduler_summary(reg.snapshot())
    assert state == ads.STATE_OK


# ═══════════════════════════════════════════════════════════════════════════
# SECOPS09 — patient ops: stáří CGM jen ze senzoru
# ═══════════════════════════════════════════════════════════════════════════

# 01:00 UTC = 03:00 v Praze (letní čas) ⇒ noc
NOC = datetime(2026, 9, 25, 1, 0, tzinfo=timezone.utc)


def _cteni(uid, ts, value=6.0, source="dexcom_share", **kw):
    from models.glucose_reading import GlucoseReading

    return GlucoseReading(user_id=uid, value=value, timestamp=ts, source=source,
                          idempotency_key=str(uuid.uuid4()), **kw)


async def test_secops09_rucni_mereni_neschova_mrtvy_senzor(db):
    from models.user import User
    from services.patient_ops_service import collect_patient_ops, pseudonym
    from config import settings

    a = User(email="secops09-a@example.test", username="secops09a",
             hashed_password="x", is_active=True)
    b = User(email="secops09-b@example.test", username="secops09b",
             hashed_password="x", is_active=True)
    db.add_all([a, b])
    await db.flush()

    # A: senzor naposledy před 4 h; potom jen „šum“, který ⛔ není senzor
    db.add(_cteni(a.id, NOC - timedelta(hours=4)))
    db.add(_cteni(a.id, NOC - timedelta(minutes=2), source="manual"))
    db.add(_cteni(a.id, NOC - timedelta(minutes=3), is_calibration=True))
    db.add(_cteni(a.id, NOC - timedelta(minutes=4), is_deleted=True))
    db.add(_cteni(a.id, NOC + timedelta(hours=1)))  # budoucnost (hodiny telefonu)
    # B: zdravý — senzor každých 5 min celou noc
    t = NOC - timedelta(hours=5)
    while t <= NOC - timedelta(minutes=3):
        db.add(_cteni(b.id, t))
        t += timedelta(minutes=5)
    await db.flush()

    out = await collect_patient_ops(db, now=NOC)
    salt = getattr(settings, "patient_ops_pseudonym_salt", "") or ""
    by = {p["label"]: p for p in out["patients"]}
    pa, pb = by[pseudonym(a.id, salt)], by[pseudonym(b.id, salt)]

    assert pa["cgm"]["age_seconds"] is not None
    assert abs(pa["cgm"]["age_seconds"] - 4 * 3600) < 60, pa["cgm"]
    assert pa["state"] == "critical"
    assert "cgm_gap_night_now" in pa["reasons"], pa["reasons"]
    # noční okno se taky nesmí „zaplnit“ ručním/kalibračním/budoucím bodem
    assert pa["cgm"]["night_max_gap_seconds"] >= 3.9 * 3600

    assert not any(r.startswith("cgm_gap") for r in pb["reasons"]), pb["reasons"]
    assert pb["cgm"]["age_seconds"] < 10 * 60
