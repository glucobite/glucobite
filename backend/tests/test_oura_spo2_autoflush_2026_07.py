"""AUD8-026 (2026-07-31, P2): Oura SpO2 se tiše nezapsalo (autoflush=False).

`_sync_spo2` zapisuje SpO2 na řádek spánku téhož dne, který ale typicky vytvořil
`_sync_sleep` ve STEJNÉM běhu. Session má `autoflush=False` (database.py:22-27),
takže SELECT v `_sync_spo2` pending řádky NEVIDĚL → `rec` = None → SpO2 se
nezapsalo, `count` zůstal 0, žádná chyba → status `completed` (tichý fail).

Test simuluje přesně tuhle session sémantiku: `execute(SELECT)` vrací POUZE to,
co je „v DB" — nikdy objekty přidané přes `add()`.

Bez PostgreSQL:
    python -m pytest tests/test_oura_spo2_autoflush_2026_07.py -q --noconftest
"""
import asyncio
from datetime import date, timedelta

import pytest

from models.oura_daily_sleep import OuraDailySleep
from services import oura_sync_service as oss


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


class _Result:
    def __init__(self, rows):
        self._rows = rows

    def scalar(self):
        return self._rows[0] if self._rows else None

    def scalar_one_or_none(self):
        # TZ-PACIENT (2026-09-22): `sync_oura_data` nově zjišťuje zónu PACIENTA
        # (`utils.time_utils.resolve_user_timezone`), a ta se ptá DB přes
        # `scalar_one_or_none()`. Atrapa to musí umět, jinak testy SpO2 padají
        # na chybějící metodě místo na tom, co opravdu hlídají.
        # Prázdný výsledek = profil bez zóny → fail-safe Europe/Prague, tedy
        # přesně to okno, se kterým tyhle testy počítaly i dřív.
        return self._rows[0] if self._rows else None

    def scalars(self):
        return self

    def all(self):
        return list(self._rows)

    def fetchall(self):
        return list(self._rows)


class FakeSession:
    """Session s autoflush=False: SELECT vidí JEN „committed" řádky (`stored`),
    nikdy objekty přidané přes add() v tomhle běhu."""

    def __init__(self, stored=None):
        self.stored = list(stored or [])
        self.added = []
        self.commits = 0

    async def execute(self, _stmt):
        return _Result([])  # v DB nic není — vše vzniklo teprve teď

    def add(self, obj):
        self.added.append(obj)

    async def flush(self):
        pass

    async def commit(self):
        self.commits += 1


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class FakeClient:
    """Minimální náhrada httpx.AsyncClient — routuje podle koncovky URL."""

    def __init__(self, routes, *_a, **_kw):
        self.routes = routes

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_exc):
        return False

    async def get(self, url, params=None, headers=None):
        for suffix, payload in self.routes.items():
            if url.endswith(suffix):
                return FakeResponse(payload)
        return FakeResponse({"data": []})


DAY = date(2026, 7, 20)


def _routes(spo2_day=DAY):
    return {
        "/sleep": {"data": [{
            "id": "s1", "day": DAY.isoformat(), "type": "long_sleep",
            "total_sleep_duration": 25200, "deep_sleep_duration": 5000,
            "rem_sleep_duration": 6000, "light_sleep_duration": 14200,
            "awake_time": 900, "bedtime_start": "2026-07-19T23:00:00+02:00",
            "bedtime_end": "2026-07-20T06:30:00+02:00",
            "average_heart_rate": 55.0, "lowest_heart_rate": 48,
            "average_hrv": 60.0, "readiness": {"score": 80},
        }]},
        "/daily_readiness": {"data": []},
        "/heartrate": {"data": []},
        "/daily_spo2": {"data": [
            {"day": spo2_day.isoformat(), "spo2_percentage": {"average": 96.5}}
        ]},
    }


def _patch(monkeypatch, routes):
    async def _token(_db, _uid):
        return "tok"

    monkeypatch.setattr(oss, "get_valid_token", _token)
    monkeypatch.setattr(oss.httpx, "AsyncClient",
                        lambda *a, **kw: FakeClient(routes))
    # TZ-PACIENT (2026-09-22): `today_prague` se nově volá se zónou PACIENTA
    # (`today_prague(tz)`), ne bez argumentu. Atrapa musí mít stejnou signaturu,
    # jinak testy padají na TypeError místo na tom, co hlídají (SpO2 → spánek).
    # Den vrací pevný, takže okno syncu zůstává deterministické jako dřív.
    monkeypatch.setattr(oss, "today_prague", lambda _tz=None: DAY)
    oss._last_sync_ts.clear()


def _run(coro):
    return asyncio.run(coro)


def test_spo2_lands_on_sleep_record_created_in_same_run(monkeypatch):
    """Řádek spánku vzniká TEĎ (pending) — SpO2 ho musí najít i tak."""
    _patch(monkeypatch, _routes())
    db = FakeSession()

    out = _run(oss.sync_oura_data(db, user_id=1, days_back=1, force=True))

    sleep_rows = [o for o in db.added if isinstance(o, OuraDailySleep)]
    assert len(sleep_rows) == 1
    assert sleep_rows[0].spo2_average == 96.5, "SpO2 se tiše nezapsalo (AUD8-026)"
    assert out["spo2"] == 1
    assert out["status"] == "completed"


def test_spo2_without_sleep_record_is_counted_not_silent(monkeypatch):
    """Den bez spánkového záznamu: nic se nezapíše, ale nesmí to zmizet potichu."""
    _patch(monkeypatch, _routes(spo2_day=DAY - timedelta(days=5)))
    db = FakeSession()
    warnings = []
    monkeypatch.setattr(oss.logger, "warning",
                        lambda ev, **kw: warnings.append((ev, kw)))

    out = _run(oss.sync_oura_data(db, user_id=1, days_back=1, force=True))

    assert out["spo2"] == 0
    assert any(w[0] == "oura.spo2_skipped_no_sleep_record" for w in warnings)


def test_spo2_falls_back_to_db_for_days_not_synced_now(monkeypatch):
    """Dny mimo tenhle běh musí dál chodit přes SELECT (fallback beze změny)."""
    _patch(monkeypatch, _routes())
    old_day = DAY - timedelta(days=3)
    existing = OuraDailySleep(user_id=1, date=old_day)

    class DbWithRow(FakeSession):
        async def execute(self, _stmt):
            return _Result([existing])

    db = DbWithRow()
    routes = _routes()
    routes["/daily_spo2"] = {"data": [
        {"day": old_day.isoformat(), "spo2_percentage": {"average": 94.0}}
    ]}
    monkeypatch.setattr(oss.httpx, "AsyncClient",
                        lambda *a, **kw: FakeClient(routes))

    out = _run(oss.sync_oura_data(db, user_id=1, days_back=1, force=True))

    assert existing.spo2_average == 94.0
    assert out["spo2"] == 1
