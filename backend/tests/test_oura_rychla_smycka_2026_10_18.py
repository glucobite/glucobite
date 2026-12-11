"""U12 / R5 A (majitel 18. 10. 2026, „R5 - A + B"): Oura každých 30 minut.

Podklad: ``docs/NAVRH-OURA-SYNC-2026-10-18.md`` (varianta A).

Dřív (backend ≤ 1.40.x): smyčka ``wearables_sync`` tikala à 6 h s oknem
7 dní a ``sync_oura_data`` měl pevný 1h cooldown automatu ⇒ data z Oury
čekala až 6 h, dokud uživatel neťukl „Synchronizovat".

Teď: JEDNA smyčka à 30 min; každý 12. tik (i první po startu) je PLNÝ
(Oura 7 dní + Garmin + kontrola souhlasu), ostatní jsou RYCHLÉ (jen Oura,
2 dny, ⛔ bez kontroly souhlasu). Cooldown automatu je parametr (20 min).

„Dnes padá" (HEAD 40c352e2): A–E spadnou (interval 6 h, vždy 7 dní,
pevný 1h cooldown bez parametru, chybí ``sync_oura_fast``); F a G jsou
pojistky (projdou i dnes, chrání do budoucna).

Bez DB (falešná session) — jde pustit i lokálně:
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \\
        tests/test_oura_rychla_smycka_2026_10_18.py
"""
from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pathlib  # noqa: E402
from contextlib import asynccontextmanager  # noqa: E402
from datetime import datetime, timedelta, timezone  # noqa: E402
from types import SimpleNamespace  # noqa: E402

import pytest  # noqa: E402

import database  # noqa: E402
from services import oura_sync_service as oss  # noqa: E402
from tasks import wearables_sync as ws  # noqa: E402

_BACKEND = pathlib.Path(__file__).resolve().parents[1]


# ═══════════════════════════════════════════════════════════════════════════
# Falešná DB
# ═══════════════════════════════════════════════════════════════════════════

class _Vysledek:
    def __init__(self, radky=(), tokeny=(), skalar=None):
        self._radky = list(radky)
        self._tokeny = list(tokeny)
        self._skalar = skalar

    def fetchall(self):
        return list(self._radky)

    def scalars(self):
        return self

    def all(self):
        return list(self._tokeny)

    def scalar(self):
        return self._skalar


class _Session:
    def __init__(self, vysledek: _Vysledek):
        self._v = vysledek

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, *a, **k):
        return self._v

    async def commit(self):
        pass

    async def rollback(self):
        pass


def _tovarna(vysledek: _Vysledek):
    return lambda: _Session(vysledek)


def _token(user_id: int, *, expires_in: timedelta) -> SimpleNamespace:
    return SimpleNamespace(user_id=user_id,
                           expires_at=datetime.now(timezone.utc) + expires_in)


@pytest.fixture(autouse=True)
def _cisty_stav():
    oss._last_sync_ts.clear()
    for d in (ws._last_oura_rows, ws._last_oura_watermark, ws._last_oura_stale_log):
        d.clear()
    yield
    oss._last_sync_ts.clear()


# ═══════════════════════════════════════════════════════════════════════════
# A. Smyčka tiká nejpozději po 30 min; každý 12. tik plný
# ═══════════════════════════════════════════════════════════════════════════

async def test_oura_se_stahuje_nejpozdeji_po_30_minutach_2026_10_18(monkeypatch):
    """13 tiků smyčky: spánky ≤ 30 min; plný tik 1. a 13., mezi nimi 11 rychlých."""
    tiky: list[str] = []
    spanky: list[float] = []
    pocet = {"n": 0}

    def _stopping():
        return pocet["n"] >= 13

    async def _sleep(sec):
        spanky.append(sec)
        pocet["n"] += 1

    @asynccontextmanager
    async def _lock(_name):
        yield True

    async def _plny():
        tiky.append("plny")
        return 1

    async def _rychly():
        tiky.append("rychly")
        return 1

    monkeypatch.setattr(ws, "scheduler_stopping", _stopping)
    monkeypatch.setattr(ws, "scheduler_sleep", _sleep)
    monkeypatch.setattr(ws, "scheduler_lock", _lock)
    monkeypatch.setattr(ws, "sync_all_wearables", _plny)
    monkeypatch.setattr(ws, "sync_oura_fast", _rychly, raising=False)

    await ws.schedule_wearables_sync()

    assert ws.CHECK_INTERVAL_SEC <= 30 * 60
    assert spanky and all(s <= 30 * 60 for s in spanky), spanky
    assert tiky == ["plny"] + ["rychly"] * 11 + ["plny"], tiky


def test_plny_tik_zustava_a_6_hodin_2026_10_18():
    """Plný tik (Garmin, souhlas, 7 dní) dál à 6 h — ⛔ ne častěji."""
    assert ws.FULL_TICK_EVERY * ws.CHECK_INTERVAL_SEC == 6 * 60 * 60
    assert ws.je_plny_tik(0) and ws.je_plny_tik(12) and ws.je_plny_tik(24)
    assert not any(ws.je_plny_tik(i) for i in range(1, 12))


# ═══════════════════════════════════════════════════════════════════════════
# B. Rychlý tik = 2 dny, plný = 7 dní; oba s cooldownem 20 min, ⛔ force
# ═══════════════════════════════════════════════════════════════════════════

async def test_oura_rychly_tik_bere_kratke_okno_dva_dny_2026_10_18(monkeypatch):
    volani: list[dict] = []

    async def _sync(db, user_id, days_back=3, force=False, cooldown_sec=3600):
        volani.append({"user_id": user_id, "days_back": days_back,
                       "force": force, "cooldown_sec": cooldown_sec})
        return {"status": "completed", "sleep": 1, "readiness": 1,
                "heartrate": 1, "spo2": 0, "latest_measurement_at": None}

    monkeypatch.setattr(oss, "sync_oura_data", _sync)
    tokeny = [
        _token(1, expires_in=timedelta(hours=1)),        # živý ⇒ sync
        _token(2, expires_in=-timedelta(hours=7)),       # mrtvé spojení ⇒ jen plný tik
    ]
    monkeypatch.setattr(database, "AsyncSessionLocal", _tovarna(_Vysledek(tokeny=tokeny)))

    n = await ws.sync_oura_fast()

    assert n == 1
    assert volani == [{"user_id": 1, "days_back": 2, "force": False,
                       "cooldown_sec": oss.OURA_AUTO_COOLDOWN_SEC}]

    # Plný tik jednoho uživatele: 7 dní (Garmin nahrazený — tady nás nezajímá).
    volani.clear()
    from services import garmin_service

    class _Garmin:
        def __init__(self, *a, **k):
            pass

        async def aggregate_realtime_to_daily(self, user_id):
            return {"days_written": 0}

    monkeypatch.setattr(garmin_service, "GarminService", _Garmin)

    async def _garmin_watchdog(*a, **k):
        return "not_connected"

    monkeypatch.setattr(ws, "_check_garmin_ingest_health", _garmin_watchdog)
    await ws._sync_user_wearables(1)
    assert volani == [{"user_id": 1, "days_back": 7, "force": False,
                       "cooldown_sec": oss.OURA_AUTO_COOLDOWN_SEC}]


# ═══════════════════════════════════════════════════════════════════════════
# C. Cooldown je parametr; 20 min nebrání tiku po 30 min
# ═══════════════════════════════════════════════════════════════════════════

async def _sync_bez_tokenu(monkeypatch, *, pred: timedelta, **kw) -> dict:
    """`sync_oura_data` s posledním syncem před `pred`; bez tokenu ⇒ když
    cooldown nezabere, vrátí `not_connected` (⛔ žádné volání Oury)."""

    async def _zadny_token(db, user_id):
        return None

    monkeypatch.setattr(oss, "get_valid_token", _zadny_token)
    oss._last_sync_ts[7] = datetime.now(timezone.utc) - pred
    return await oss.sync_oura_data(_Session(_Vysledek(skalar=None)), 7, **kw)


async def test_oura_cooldown_nebrani_tiku_po_30_minutach_2026_10_18(monkeypatch):
    res = await _sync_bez_tokenu(monkeypatch, pred=timedelta(minutes=30),
                                 days_back=2, cooldown_sec=oss.OURA_AUTO_COOLDOWN_SEC)
    assert res.get("status") != "skipped", res
    assert oss.OURA_AUTO_COOLDOWN_SEC < ws.CHECK_INTERVAL_SEC


async def test_oura_cooldown_dal_brzdi_tesne_po_syncu_2026_10_18(monkeypatch):
    """Pojistka: 10 min po syncu automat nestahuje (20min cooldown platí)."""
    res = await _sync_bez_tokenu(monkeypatch, pred=timedelta(minutes=10),
                                 days_back=2, cooldown_sec=oss.OURA_AUTO_COOLDOWN_SEC)
    assert res["status"] == "skipped"
    assert res["reason"] == "cooldown (20 min)"


async def test_oura_vychozi_cooldown_beze_zmeny_2026_10_18(monkeypatch):
    """Pojistka: kdo parametr nepředá, má dál 1 h a stejný `reason`."""
    res = await _sync_bez_tokenu(monkeypatch, pred=timedelta(minutes=30), days_back=3)
    assert res == {"status": "skipped", "reason": "cooldown (1h)"}


async def test_oura_rucni_sync_cooldown_obchazi_2026_10_18(monkeypatch):
    """Pojistka: `force=True` (tlačítko, sync-if-stale) cooldown nevidí."""
    res = await _sync_bez_tokenu(monkeypatch, pred=timedelta(minutes=1),
                                 days_back=3, force=True)
    assert res["status"] == "error" and res["reason"] == "not_connected"


# ═══════════════════════════════════════════════════════════════════════════
# D. Kontrola souhlasu jen v plném tiku
# ═══════════════════════════════════════════════════════════════════════════

async def test_kontrola_souhlasu_jen_v_plnem_tiku_2026_10_18(monkeypatch):
    import utils.consent_pro_ulohy as cpu

    souhlas: list[tuple] = []

    async def _nahlas(db, user_id, uloha):
        souhlas.append((user_id, uloha))

    async def _nic(*a, **k):
        return {}

    monkeypatch.setattr(cpu, "zkontroluj_a_nahlas", _nahlas)
    monkeypatch.setattr(ws, "_sync_user_wearables", _nic)
    monkeypatch.setattr(ws, "_sync_user_oura", _nic)
    monkeypatch.setattr(database, "AsyncSessionLocal", _tovarna(_Vysledek(
        radky=[(1,), (2,)],
        tokeny=[_token(1, expires_in=timedelta(hours=1))],
    )))

    await ws.sync_oura_fast()
    assert souhlas == [], "rychlý tik à 30 min ⛔ nesmí volat zkontroluj_a_nahlas"

    await ws.sync_all_wearables()
    assert souhlas == [(1, "wearables_sync"), (2, "wearables_sync")]


# ═══════════════════════════════════════════════════════════════════════════
# E. Watchdog: rychlejší tik ⛔ nepřidá ERROR navíc
# ═══════════════════════════════════════════════════════════════════════════

def _pocet_erroru(monkeypatch, krok: timedelta, hodin: int) -> int:
    for d in (ws._last_oura_rows, ws._last_oura_watermark, ws._last_oura_stale_log):
        d.clear()
    chyby: list = []
    monkeypatch.setattr(ws.logger, "error", lambda ev, **kw: chyby.append(ev))
    t0 = datetime(2026, 10, 18, 6, 0, tzinfo=timezone.utc)
    wm = (t0 - timedelta(hours=1)).isoformat()  # měření stojí (prsten mlčí)
    t = t0
    while t <= t0 + timedelta(hours=hodin):
        ws._check_oura_ingest_health(1, {"status": "completed", "sleep": 2,
                                         "latest_measurement_at": wm}, t)
        t += krok
    return len(chyby)


def test_watchdog_oura_nespami_pri_tiku_30_minut_2026_10_18(monkeypatch):
    """72 h bez nového měření: à 30 min přesně tolik ERRORů jako à 6 h (3)."""
    po_6h = _pocet_erroru(monkeypatch, timedelta(hours=6), 72)
    po_30 = _pocet_erroru(monkeypatch, timedelta(minutes=30), 72)
    assert po_6h == 3
    assert po_30 == po_6h


def test_watchdog_oura_do_48_hodin_mlci_2026_10_18(monkeypatch):
    assert _pocet_erroru(monkeypatch, timedelta(minutes=30), 47) == 0


# ═══════════════════════════════════════════════════════════════════════════
# F. Pojistky: ⛔ dávka ani alarmy
# ═══════════════════════════════════════════════════════════════════════════

def test_oura_smycka_neimportuje_davku_ani_alarmy_2026_10_18():
    for soubor in ("tasks/wearables_sync.py", "services/oura_sync_service.py"):
        src = (_BACKEND / soubor).read_text(encoding="utf-8")
        for zakazane in ("bolus_calculator_service", "risk_monitor", "hypo_alarm",
                         "iob_parametry"):
            assert zakazane not in src, f"{soubor} odkazuje na {zakazane}"


def test_oura_smycka_dal_preruzitelna_2026_10_18():
    """Pojistka AUD8-035: interval přes `scheduler_sleep`, ne holý sleep."""
    src = (_BACKEND / "tasks" / "wearables_sync.py").read_text(encoding="utf-8")
    assert "await scheduler_sleep(CHECK_INTERVAL_SEC)" in src
    assert "await asyncio.sleep(CHECK_INTERVAL_SEC)" not in src
    assert "while not scheduler_stopping():" in src
