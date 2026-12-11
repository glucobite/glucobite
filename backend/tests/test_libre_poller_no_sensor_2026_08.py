"""LibreLinkUp poller — co je CHYBA a co NORMÁLNÍ STAV (2026-08-16).

Kontext (dohled majiteli hlásil `server:libre.fetch_failed`):
Přepis polleru z 5.–6. 8. (guard přes `services/cgm_ingest_guard`) přestal
u „žádný aktivní senzor" utíkat pryč a začal sahat na `/graph` i tehdy. Ten GET
navíc je ZÁMĚR (fail-open kvůli alarmům), ale Abbott ho může odmítnout 4xx —
a to není vada appky, jen důsledek dotazu na pacienta, který nic neměří.

Testy drží tenhle rozdíl na uzdě, aby se ztišením nezakryla skutečná porucha:

  A) senzor NENÍ + /graph 4xx      → `no_sensor_no_graph`, log INFO (ticho)
  B) senzor JE + /graph 4xx        → `error` + `libre.fetch_failed` (křik)
  C) senzor NENÍ + /graph 5xx/síť  → `error` (ztišujeme jen 4xx, nic víc)
  D) token cache se zahazuje JEN u auth chyb (jinak login storm → rate-limit)
  E) POZITIVNÍ DETEKCE: `tasks.libre_sync` hlásí `libre.ingest_stale`, když
     Abbott říká „senzor je" a přesto nic neteče — tj. hlídá STAV, ne příznak.

Čistý unit test: žádná DB, žádná síť (HTTP vrstva je zastoupená fake metodami).
"""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from services import libre_link_up_poller as llu
from tasks import libre_sync

#: ⛔⛔ NEVRACEJ SEM PEVNÉ DATUM. Tenhle test byl červený od 29. 8. 2026.
#:
#: 🪤 CO SE STALO
#: Stálo tu `NOW = datetime(2026, 8, 16, ...)` a test B stavěl senzor jako
#: „aktivovaný před 2 dny" **od toho zmrazeného data**. Jenže poller se ptá
#: SKUTEČNÝCH hodin (`datetime.now`) a životnost senzoru Libre je ~14 dní.
#: ⇒ Test byl zelený jen do 30. 8. 2026. Pak byl „senzor aktivovaný 14. 8."
#: pro kód **expirovaný**, poller správně zvolil tichou větev
#: `no_sensor_no_graph` — a test spadl na `assert res["status"] == "error"`.
#:
#: ⭐ Padal tedy nad NAPROSTO ZDRAVÝM KÓDEM. To je nejhorší druh červeného
#: testu: nikdo ho nespouštěl, protože „stejně padá", a v tom šumu se
#: v tomhle projektu už dvakrát ztratil skutečný nález.
#:
#: ⇒ Čas se počítá od TEĎ. Test tím netvrdí nic o kalendáři a je zelený
#: napořád — a když spadne, je to doopravdy kód.
#: ⚠️ Absolutní datum smí být jen tam, kde je testovaná vlastnost sama
#: závislá na konkrétním dni (např. přechod letního času).
def _now() -> datetime:
    return datetime.now(timezone.utc)


NOW = _now()
FERNET_KEY = "0" * 43 + "="  # 32 nulových bajtů v urlsafe base64


class _FakeConn:
    """Náhrada za řádek `libre_connections` (jen pole, na která poller sahá)."""

    def __init__(self):
        self.user_id = 1
        self.is_active = True
        self.enc_email = "enc-email"
        self.enc_password = "enc-password"
        self.region = "api-eu.libreview.io"
        self.patient_id = "patient-1"
        self.sensor_serial = None
        self.sensor_activated_at = None
        self.sensor_expires_at = None
        self.last_sync_at = None


class _FakeDb:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    async def commit(self):
        self.commits += 1

    async def rollback(self):
        self.rollbacks += 1


class _LogSpy:
    """Zachytává, co poller zaloguje — a hlavně NA JAKÉ ÚROVNI."""

    def __init__(self):
        self.errors: list[tuple] = []
        self.infos: list[tuple] = []
        self.warnings: list[tuple] = []

    def error(self, event, **kw):
        self.errors.append((event, kw))

    def info(self, event, **kw):
        self.infos.append((event, kw))

    def warning(self, event, **kw):
        self.warnings.append((event, kw))

    @property
    def error_events(self):
        return [e for e, _ in self.errors]

    @property
    def info_events(self):
        return [e for e, _ in self.infos]


def _make_poller(monkeypatch, *, sensor: dict | None, graph_exc: Exception):
    """Poller s vypnutou DB i sítí; `/graph` vždy vyhodí `graph_exc`."""
    spy = _LogSpy()
    monkeypatch.setattr(llu, "logger", spy)

    poller = llu.LibreLinkUpPoller(_FakeDb(), FERNET_KEY)
    conn = _FakeConn()

    async def _get_connection(user_id):
        return conn

    async def _user_tz(user_id):
        return ZoneInfo("Europe/Prague")

    async def _login(client, email, password, host, redirects=0):
        return llu._LluSession(
            token="t", account_id="a", host=host, patient_id=None,
            expires_at=NOW.timestamp() + 3600,
        )

    async def _get_connections(client, sess, email):
        payload = {"patientId": "patient-1"}
        if sensor is not None:
            payload["sensor"] = sensor
        return payload

    async def _get_graph(client, sess, patient_id, email):
        raise graph_exc

    monkeypatch.setattr(poller, "_get_connection", _get_connection)
    monkeypatch.setattr(poller, "_user_tz", _user_tz)
    monkeypatch.setattr(poller, "_decrypt", lambda enc: "x")
    monkeypatch.setattr(poller, "_login", _login)
    monkeypatch.setattr(poller, "_get_connections", _get_connections)
    monkeypatch.setattr(poller, "_get_graph", _get_graph)
    return poller, spy


@pytest.fixture(autouse=True)
def _clean_caches():
    llu._auth_cache.clear()
    libre_sync._last_ok.clear()
    libre_sync._last_stale_log.clear()
    yield
    llu._auth_cache.clear()
    libre_sync._last_ok.clear()
    libre_sync._last_stale_log.clear()


# ── _LluError nese kontext ───────────────────────────────────────────────────

def test_llu_error_carries_stage_and_status():
    """Bez stage/status byl v logu jen `_LluError` — nedalo se nic vyšetřit."""
    e = llu._LluError("graph_http_400", stage="graph", status=400)
    assert e.code == "graph_http_400"
    assert (e.stage, e.status) == ("graph", 400)
    assert str(e) == "graph_http_400"


# ── A) normální stav: senzor není a Abbott odmítne graf ──────────────────────

@pytest.mark.asyncio
async def test_no_sensor_plus_graph_4xx_is_not_an_error(monkeypatch):
    poller, spy = _make_poller(
        monkeypatch,
        sensor=None,  # Abbott: žádný objekt `sensor` = senzor není
        graph_exc=llu._LluError("graph_http_400", stage="graph", status=400),
    )

    res = await poller.sync_from_db(1)

    assert res["status"] == "no_sensor_no_graph"
    assert res["reason"] == "graph_http_400"
    assert res["sensor_present"] is False
    # ⛔ tohle je jádro fixu: majitele to nesmí budit
    assert "libre.fetch_failed" not in spy.error_events
    assert "libre.sync.no_sensor_no_graph" in spy.info_events


# ── B) skutečná vada: senzor JE, ale data nejdou ─────────────────────────────

@pytest.mark.asyncio
async def test_active_sensor_plus_graph_4xx_still_screams(monkeypatch):
    poller, spy = _make_poller(
        monkeypatch,
        # ⚠️ „před 2 dny" se ZÁMĚRNĚ počítá od SKUTEČNÉHO teď (`_now()`),
        # ⛔ ne od konstanty. Životnost senzoru Libre je ~14 dní; s pevným
        # datem by tenhle senzor po dvou týdnech „expiroval" a test by začal
        # padat nad zdravým kódem (přesně to se stalo 29. 8. 2026).
        sensor={"sn": "SN-1", "a": int((_now() - timedelta(days=2)).timestamp())},
        graph_exc=llu._LluError("graph_http_400", stage="graph", status=400),
    )

    res = await poller.sync_from_db(1)

    assert res["status"] == "error"
    assert res["stage"] == "graph"
    assert res["sensor_present"] is True
    assert "libre.fetch_failed" in spy.error_events
    # diagnostika: v logu musí být KDE a s JAKÝM kódem to spadlo
    _, kw = next(x for x in spy.errors if x[0] == "libre.fetch_failed")
    assert kw["reason"] == "graph_http_400"
    assert kw["stage"] == "graph"
    assert kw["status"] == 400


# ── C) ztišujeme JEN 4xx, nic jiného ─────────────────────────────────────────

@pytest.mark.asyncio
async def test_no_sensor_plus_graph_5xx_is_still_an_error(monkeypatch):
    poller, spy = _make_poller(
        monkeypatch,
        sensor=None,
        graph_exc=llu._LluError("graph_http_503", stage="graph", status=503),
    )
    res = await poller.sync_from_db(1)
    assert res["status"] == "error"
    assert "libre.fetch_failed" in spy.error_events


@pytest.mark.asyncio
async def test_no_sensor_plus_network_error_is_still_an_error(monkeypatch):
    poller, spy = _make_poller(
        monkeypatch, sensor=None, graph_exc=OSError("connection reset"),
    )
    res = await poller.sync_from_db(1)
    assert res["status"] == "error"
    assert res["reason"] == "OSError"
    assert "libre.fetch_failed" in spy.error_events


@pytest.mark.asyncio
async def test_connections_failure_is_never_silenced(monkeypatch):
    """Selhání DŘÍV než u /graph = o senzoru nic nevíme → vždy chyba."""
    poller, spy = _make_poller(
        monkeypatch, sensor=None,
        graph_exc=llu._LluError("unused", stage="graph", status=400),
    )

    async def _boom(client, sess, email):
        raise llu._LluError("connections_http_400", stage="connections", status=400)

    monkeypatch.setattr(poller, "_get_connections", _boom)

    res = await poller.sync_from_db(1)
    assert res["status"] == "error"
    assert res["stage"] == "connections"
    assert "libre.fetch_failed" in spy.error_events


# ── D) token cache: zahoď jen u auth chyb ────────────────────────────────────

@pytest.mark.asyncio
async def test_non_auth_failure_keeps_token_cache(monkeypatch):
    """Jinak by trvalý 400 nutil k plnému loginu každých 60 s → Abbott
    rate-limit, tj. z neškodného stavu skutečná porucha."""
    poller, _ = _make_poller(
        monkeypatch, sensor=None,
        graph_exc=llu._LluError("graph_http_400", stage="graph", status=400),
    )
    await poller.sync_from_db(1)
    assert 1 in llu._auth_cache


@pytest.mark.asyncio
async def test_auth_failure_drops_token_cache(monkeypatch):
    poller, _ = _make_poller(
        monkeypatch, sensor=None,
        graph_exc=llu._LluAuthError("graph_http_403", stage="graph", status=403),
    )
    # Retry po _LluAuthError skončí stejnou výjimkou → cache musí pryč.
    await poller.sync_from_db(1)
    assert 1 not in llu._auth_cache


# ── E) POZITIVNÍ DETEKCE (hlídá stav, ne příznak) ────────────────────────────

class _TaskLogSpy(_LogSpy):
    pass


def _health(monkeypatch):
    spy = _TaskLogSpy()
    monkeypatch.setattr(libre_sync, "logger", spy)
    return spy


def test_ingest_stale_fires_when_sensor_is_on_but_nothing_flows(monkeypatch):
    spy = _health(monkeypatch)
    t0 = NOW
    libre_sync._check_ingest_health(1, {"status": "ok"}, t0)

    later = t0 + timedelta(seconds=libre_sync.INGEST_STALE_AFTER_SEC + 60)
    libre_sync._check_ingest_health(
        1, {"status": "error", "reason": "graph_http_400", "stage": "graph",
            "sensor_present": True}, later,
    )
    assert "libre.ingest_stale" in spy.error_events


def test_ingest_stale_is_silent_when_no_sensor_is_attached(monkeypatch):
    """Bez senzoru žádná data přijít NEMAJÍ — křik by naučil ignorovat dohled."""
    spy = _health(monkeypatch)
    t0 = NOW
    libre_sync._check_ingest_health(1, {"status": "ok"}, t0)

    later = t0 + timedelta(seconds=libre_sync.INGEST_STALE_AFTER_SEC + 60)
    libre_sync._check_ingest_health(
        1, {"status": "no_sensor_no_graph", "sensor_present": False}, later,
    )
    assert "libre.ingest_stale" not in spy.error_events


def test_ingest_stale_clock_restarts_after_sensor_returns(monkeypatch):
    """Po týdnu na Dexcomu nesmí watchdog vystřelit hned první minutu na Libre."""
    spy = _health(monkeypatch)
    t0 = NOW
    libre_sync._check_ingest_health(1, {"status": "ok"}, t0)

    week = t0 + timedelta(days=7)
    libre_sync._check_ingest_health(
        1, {"status": "no_sensor_no_graph", "sensor_present": False}, week,
    )
    # Senzor nalepen; první tik po něm ještě selže — ale hodiny se právě
    # zresetovaly, takže se nekřičí.
    libre_sync._check_ingest_health(
        1, {"status": "error", "sensor_present": True, "stage": "graph"},
        week + timedelta(seconds=60),
    )
    assert "libre.ingest_stale" not in spy.error_events


def test_ingest_stale_is_throttled(monkeypatch):
    spy = _health(monkeypatch)
    t0 = NOW
    libre_sync._check_ingest_health(1, {"status": "ok"}, t0)
    bad = {"status": "error", "sensor_present": True, "stage": "graph"}

    t = t0 + timedelta(seconds=libre_sync.INGEST_STALE_AFTER_SEC + 60)
    for _ in range(5):
        libre_sync._check_ingest_health(1, bad, t)
        t += timedelta(seconds=60)
    assert spy.error_events.count("libre.ingest_stale") == 1


def test_ingest_success_clears_stale_state(monkeypatch):
    spy = _health(monkeypatch)
    t0 = NOW
    libre_sync._check_ingest_health(1, {"status": "ok"}, t0)
    bad = {"status": "error", "sensor_present": True, "stage": "graph"}
    late = t0 + timedelta(seconds=libre_sync.INGEST_STALE_AFTER_SEC + 60)
    libre_sync._check_ingest_health(1, bad, late)
    assert spy.error_events.count("libre.ingest_stale") == 1

    libre_sync._check_ingest_health(1, {"status": "ok"}, late + timedelta(minutes=1))
    libre_sync._check_ingest_health(1, bad, late + timedelta(minutes=2))
    # Po úspěchu se počítá nová lhůta → hned znovu se nekřičí.
    assert spy.error_events.count("libre.ingest_stale") == 1
