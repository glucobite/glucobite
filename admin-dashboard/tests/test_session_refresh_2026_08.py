"""AUD8-016 + AUD8-036 (2026-08): dohled nesmi prezit backendovy token
a nesmi blokovat event loop.

AUD8-016 — backend access JWT plati 60 min, dashboard session az 8 h. Refresh
cookie se ukladala, ale NIKDY nepouzila; 401 se v obalce prepsalo na "unknown"
a stranka vypadala prihlasene, jen ukazovala "neznama data". Ted se token
proaktivne obnovi a kdyz to nejde, session se zahodi a uzivatel jde na login.

AUD8-036 — overview delalo az 7 fetchu SEKVENCNE blokujicim urllib primo
z async route. Ted jdou pres to_thread a paralelne s ohranicenym stropem.
"""
from __future__ import annotations

import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

from app.api_client import ApiError, DashboardApiClient
from app.config import DashboardSettings
from app.main import create_app

from tests.conftest import FakeApiClient


def _login(client) -> None:
    page = client.get("/login")
    token = re.search(r'name="login_csrf_token" value="([^"]+)"', page.text)
    assert token is not None
    response = client.post(
        "/login",
        data={
            "email": "admin@example.test",
            "password": "fixture-only",
            "login_csrf_token": token.group(1),
        },
        headers={"Origin": "https://testserver"},
        follow_redirects=False,
    )
    assert response.status_code == 303


def _client(fake, **overrides):
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        **overrides,
    )
    return TestClient(
        create_app(api_client=fake, settings=settings), base_url="https://testserver"
    )


# ── AUD8-016 ────────────────────────────────────────────────────────────────

class TokenTrackingApiClient(FakeApiClient):
    def __init__(self):
        super().__init__()
        self.tokens_seen = []

    def get(self, endpoint, access_token, *, window=None):
        self.tokens_seen.append(access_token)
        return super().get(endpoint, access_token, window=window)


def test_expired_access_token_is_refreshed_server_side():
    """Po prahu se access token vymeni pres refresh cookie a dalsi fetche uz
    jedou s NOVYM tokenem — zadne 'neznama data'."""
    fake = TokenTrackingApiClient()
    with _client(fake, access_refresh_after_seconds=0) as client:
        _login(client)
        fake.tokens_seen.clear()
        response = client.get("/")
        assert response.status_code == 200
        assert "Provoz na jedné obrazovce" in response.text
    assert fake.refresh_calls, "refresh se vubec nezavolal"
    assert set(fake.refresh_calls) == {"synthetic-refresh-value"}
    # Dukaz, ze rotace opravdu dosedla do session, ne jen probehla.
    assert set(fake.tokens_seen) == {"synthetic-access-value-2"}


def test_failed_refresh_ends_the_session_instead_of_showing_unknown(fake_api):
    with _client(fake_api, access_refresh_after_seconds=0) as client:
        _login(client)
        fake_api.refresh_error = "unauthenticated"
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login?expired=1"
        # Session cookie musi byt zahozena — dohled uz nesmi vypadat prihlaseny.
        assert client.get("/", follow_redirects=False).status_code == 303
        login_page = client.get("/login?expired=1")
        assert "Přihlášení vypršelo" in login_page.text


def test_unauthenticated_envelope_forces_relogin(fake_api):
    """Kdyz backend odpovi 401, obalka je state=unknown a stranka by se
    vyrenderovala jako by bylo vse OK — jen s "neznamymi daty". To je presne
    AUD8-016. Ted musi dohled session zahodit a poslat na login."""
    with _client(fake_api) as client:
        _login(client)  # login probe jde jeste na zdravou odpoved
        fake_api.responses["/models"] = DashboardApiClient._unknown_envelope(
            "unauthenticated"
        )
        response = client.get("/", follow_redirects=False)
        assert response.status_code == 303
        assert response.headers["location"] == "/login?expired=1"
        assert client.get("/", follow_redirects=False).status_code == 303


def test_session_survives_below_the_refresh_threshold(fake_api):
    """Cerstva session se NESMI zbytecne refreshovat (rate limit na /refresh)."""
    with _client(fake_api) as client:
        _login(client)
        assert client.get("/").status_code == 200
        assert client.get("/system").status_code == 200
    assert fake_api.refresh_calls == []


def test_refresh_threshold_is_below_backend_jwt_lifetime():
    """Prah obnovy musi byt mensi nez platnost access JWT (60 min v
    backend/config.py), jinak token stihne vyprset driv, nez ho obnovime."""
    assert DashboardSettings().access_refresh_after_seconds < 60 * 60


# ── AUD8-036 ────────────────────────────────────────────────────────────────

class SlowFakeApiClient(FakeApiClient):
    """Meri soubeznost fetchu a jak dlouho trvaji."""

    delay = 0.08

    def __init__(self):
        super().__init__()
        self._lock = threading.Lock()
        self.active = 0
        self.max_active = 0

    def _enter(self):
        with self._lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)

    def _exit(self):
        with self._lock:
            self.active -= 1

    def get(self, endpoint, access_token, *, window=None):
        self._enter()
        try:
            time.sleep(self.delay)
            return super().get(endpoint, access_token, window=window)
        finally:
            self._exit()


def test_overview_fetches_run_in_parallel_and_bounded():
    fake = SlowFakeApiClient()
    with _client(fake, fetch_concurrency=4) as client:
        _login(client)
        fake.max_active = 0
        started = time.monotonic()
        response = client.get("/")
        elapsed = time.monotonic() - started
    assert response.status_code == 200
    # 7 fetchu × 0.08 s sekvencne = 0.56 s; pri stropu 4 to jsou 2 davky.
    assert elapsed < 0.45, f"fetche porad bezi sekvencne ({elapsed:.2f}s)"
    assert fake.max_active > 1, "fetche nebezi paralelne"
    assert fake.max_active <= 4, f"strop soubeznosti nedodrzen ({fake.max_active})"


def test_blocking_client_is_never_called_directly_from_a_route():
    """Pojistka proti regresi: v routach se nesmi objevit primy blokujici fetch."""
    import inspect

    from app import main as dashboard_main

    source = inspect.getsource(dashboard_main)
    # Vsechny blokujici cesty musi jit pres to_thread / gather_sources.
    assert "asyncio.to_thread(backend.login" in source
    assert "await gather_sources(jobs)" in source
    assert "asyncio.to_thread(job)" in source
    assert "asyncio.Semaphore" in source


def test_refresh_uses_refresh_cookie_and_validates_contract():
    """Klient posila refresh cookie a fail-closed odmitne cizi/rozbitou odpoved."""

    class Transport:
        def __init__(self, payload):
            self.payload = payload
            self.headers = None

        def request(self, method, url, *, headers, body, timeout):
            import email.message
            import json

            from app.api_client import TransportResponse

            self.headers = headers
            message = email.message.Message()
            return TransportResponse(200, message, json.dumps(self.payload).encode())

    transport = Transport({"access_token": "novy", "token_type": "bearer"})
    client = DashboardApiClient(
        base_url="http://backend", service_key="k", transport=transport
    )
    assert client.refresh("cookie-value") == "novy"
    assert transport.headers["Cookie"] == "refresh_token=cookie-value"

    bad = DashboardApiClient(
        base_url="http://backend",
        service_key="k",
        transport=Transport({"access_token": "novy", "token_type": "mac"}),
    )
    with pytest.raises(ApiError):
        bad.refresh("cookie-value")

    empty = DashboardApiClient(base_url="http://backend", service_key="k")
    with pytest.raises(ApiError):
        empty.refresh(None)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
