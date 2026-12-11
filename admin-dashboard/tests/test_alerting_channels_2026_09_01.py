"""2026-09-01 NÁLEZ: `deploy/redeploy.sh` mountoval jen `ha-webhook-url` +
trojici login secretů — `alert-webhook-secondary-url` a `alert-deadman-ping-url`
(oba v `app/config.py._SECRET_NAMES` a čtené v `app/alerting.py`) se do
kontejneru nikdy nedostaly. Operátor by si secret podle
`docs/NAVOD-HLIDAC-HLIDACE.md` založil na hostu, restartoval dohled — a nic
by se nezměnilo, protože `_optional_secret` chybějící soubor tiše polkne
(log řádek, který nikdo nečte).

Fix má dvě části:
  1. `deploy/redeploy.sh` teď oba secrety mountuje podmíněně (jen když na
     hostu existují), stejně jako `ha-webhook-url` — to je shellový skript,
     mimo dosah pytestu (viz `test_redeploy_mounts_all_secrets_2026_09_01.py`
     pro statickou kontrolu).
  2. `/system` teď VIDITELNĚ ukazuje, jestli tenhle běžící kontejner
     jednotlivé volitelné kanály vůbec vidí — aby „nikdy nenastaveno" a
     „nastaveno na hostu, ale nedoletlo mountem" nevypadaly na dashboardu
     stejně (viz `app.main.alerting_channels`). Tenhle test pokrývá (2).
"""
from __future__ import annotations

import asyncio
import re

from app.config import DashboardSettings
from app.main import create_app
from fastapi.testclient import TestClient

from tests.conftest import FakeApiClient


class _StubWatcher:
    """Minimální náhrada HAAlertWatcher — testujeme jen viditelnost kanálů."""

    def __init__(self, *, secondary: str | None = None, deadman: str | None = None) -> None:
        self._secondary_webhook_url = secondary
        self._deadman_ping_url = deadman

    @property
    def has_secondary_channel(self) -> bool:
        return self._secondary_webhook_url is not None

    @property
    def has_deadman_ping(self) -> bool:
        return self._deadman_ping_url is not None

    async def run(self) -> None:  # pragma: no cover — jen drží task naživu
        await asyncio.Event().wait()


def _client_with_watcher(watcher: object | None) -> TestClient:
    settings = DashboardSettings(
        allowed_hosts=("testserver",), allowed_origins=("https://testserver",)
    )
    return TestClient(
        create_app(api_client=FakeApiClient(), settings=settings, alert_watcher=watcher),  # type: ignore[arg-type]
        base_url="https://testserver",
    )


def _login(client: TestClient) -> TestClient:
    login_page = client.get("/login")
    login_csrf = re.search(r'name="login_csrf_token" value="([^"]+)"', login_page.text)
    assert login_csrf is not None
    response = client.post(
        "/login",
        data={
            "email": "admin@example.test",
            "password": "fixture-only",
            "login_csrf_token": login_csrf.group(1),
        },
        headers={"Origin": "https://testserver"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    return client


def test_system_page_shows_channels_not_visible_to_container_when_absent():
    """Dnešní stav (secret nikdy založený NEBO založený, ale nedoletlý mountem)
    — appka je nemá jak rozlišit zevnitř, ale MUSÍ to aspoň ukázat, ne mlčet."""
    with _client_with_watcher(_StubWatcher()) as client:
        page = _login(client).get("/system")
        assert page.status_code == 200
        assert "nevidí to tenhle kontejner" in page.text
        # metric_row vykreslí stavovou třídu 2× na řádek (obálka + status_badge)
        assert page.text.count("state-not_configured") == 4


def test_system_page_shows_channels_visible_when_watcher_has_them():
    with _client_with_watcher(
        _StubWatcher(secondary="https://ntfy.sh/topic", deadman="https://hc-ping.com/uuid")
    ) as client:
        page = _login(client).get("/system")
        assert page.status_code == 200
        assert "vidí to tenhle kontejner" in page.text
        assert page.text.count("state-configured") == 4
        # ⚠️ nekontrolovat nepřítomnost "nevidí to tenhle kontejner" — ta věta
        # se objevuje i v nápovědě (help_bubble) bez ohledu na aktuální stav.
        assert page.text.count("state-not_configured") == 0


def test_system_page_shows_main_alerting_status_when_watcher_missing():
    """Bez hlídače vůbec (žádný ha-webhook-url) musí `/system` ukázat
    „misconfigured", ne se tvářit, že notifikace nikoho nezajímají."""
    with _client_with_watcher(None) as client:
        page = _login(client).get("/system")
        assert page.status_code == 200
        assert "state-misconfigured" in page.text
        assert "NEFUNGUJE" in page.text


def test_alerting_channel_properties_reflect_constructor_args():
    """Jednotková kontrola properties na skutečném HAAlertWatcher (ne stubu)."""
    from app.alerting import HAAlertWatcher

    class _FakeApiClient:
        pass

    bare = HAAlertWatcher(
        client=_FakeApiClient(),  # type: ignore[arg-type]
        admin_username="a",
        admin_password="b",
        webhook_url="https://ha.test/api/webhook/x",
        dashboard_url="https://192.0.2.10:9443",
    )
    assert bare.has_secondary_channel is False
    assert bare.has_deadman_ping is False

    wired = HAAlertWatcher(
        client=_FakeApiClient(),  # type: ignore[arg-type]
        admin_username="a",
        admin_password="b",
        webhook_url="https://ha.test/api/webhook/x",
        dashboard_url="https://192.0.2.10:9443",
        secondary_webhook_url="https://ntfy.sh/topic",
        deadman_ping_url="https://hc-ping.com/uuid",
    )
    assert wired.has_secondary_channel is True
    assert wired.has_deadman_ping is True


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
