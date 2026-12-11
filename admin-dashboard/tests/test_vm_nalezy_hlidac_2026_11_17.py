"""VM 16. 11. 2026 — nálezy z auditu serveru (BACKLOG „Nálezy z auditu serveru ve VM“ body 2, 3, 5).

1. ⭐ Po (re)startu hlídač pošle JEDNU zprávu „běží a vidí data" — restart zapomene
   ohlášené poplachy, takže zpráva o zotavení by jinak nepřišla nikdy
   (opravený webhook, opravený servisní klíč + `restart dohled`).
2. ⭐ 401/403 nad převzatým tokenem ⇒ hned v tomtéž cyklu nové přihlášení;
   ⛔ nad čerstvým přihlášením se nic neopakuje a poplach se ⛔ neztiší.
3. ⭐ `/ready` a `/health` nesou `backend_auth`; `status: ready` + `alerting: armed`
   zůstávají (čtou je deploy skripty).
"""
from __future__ import annotations

import asyncio
import logging

from fastapi.testclient import TestClient

from app.alerting import HAAlertWatcher, STARTUP_COMPONENT
from app.api_client import ApiError, BackendCredentials
from app.config import DashboardSettings
from app.main import create_app
from app.policy import WATCHER_AUTH_COMPONENT, WATCHER_AUTH_CYCLES
from tests.test_alerting import WatchClient, envelope


class TokenClient(WatchClient):
    """WatchClient s tokeny, které můžou přestat platit, a s počítáním přihlášení."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.logins = 0
        self.valid_tokens: set[str] = set()
        self.reject_everything = False  # špatný servisní klíč
        self.login_error: str | None = None

    def login(self, username, password):
        if self.login_error:
            raise ApiError(self.login_error)
        self.logins += 1
        token = f"jwt-{self.logins}"
        self.valid_tokens.add(token)
        return BackendCredentials(token, "refresh-secret")

    def _ok(self, token):
        return token in self.valid_tokens and not self.reject_everything

    def get(self, endpoint, token, *, window=None):
        if not self._ok(token):
            self.calls.append((endpoint, window))
            return envelope(state="unknown", error_code="unauthenticated")
        return super().get(endpoint, "jwt-secret", window=window)

    def get_patient_ops(self, token):
        if not self._ok(token):
            return envelope(state="unknown", error_code="unauthenticated")
        return super().get_patient_ops("jwt-secret")


def _watcher(client, sender, *, announce_startup=False):
    return HAAlertWatcher(
        client=client,
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        sender=sender,
        announce_startup=announce_startup,
    )


def _collector():
    sent: list[dict] = []

    async def sender(url, payload):
        sent.append(payload)

    return sent, sender


# ── 2. re-login na 401 ────────────────────────────────────────────────────────

def test_neplatny_drzeny_token_se_hned_v_cyklu_vymeni_a_poplach_nevznikne():
    client = TokenClient()
    sent, sender = _collector()
    watcher = _watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    assert client.logins == 1 and watcher.backend_auth == "ok"
    # Výpadek backendu / nový JWT_SECRET_KEY ⇒ držený token přestal platit.
    client.valid_tokens.clear()
    for _ in range(WATCHER_AUTH_CYCLES + 1):
        asyncio.run(watcher.run_cycle())
    assert client.logins == 2  # jedno nové přihlášení hned v prvním cyklu
    assert watcher.backend_auth == "ok"
    assert not [p for p in sent if p["component"] == WATCHER_AUTH_COMPONENT]


def test_odmitnuti_po_cerstvem_prihlaseni_se_neopakuje_a_poplach_prijde():
    """⛔ Neztišit: špatný servisní klíč = poplach po WATCHER_AUTH_CYCLES cyklech jako dřív."""
    client = TokenClient()
    client.reject_everything = True
    sent, sender = _collector()
    watcher = _watcher(client, sender)
    for _ in range(WATCHER_AUTH_CYCLES):
        asyncio.run(watcher.run_cycle())
    # Každý cyklus právě jedno (čerstvé) přihlášení — žádné zdvojené opakování.
    assert client.logins == WATCHER_AUTH_CYCLES
    assert watcher.backend_auth == "unauthenticated"
    auth = [p for p in sent if p["component"] == WATCHER_AUTH_COMPONENT]
    assert len(auth) == 1 and auth[0]["severity"] == "critical"


def test_odmitnuti_prevzateho_i_noveho_tokenu_se_pocita_jako_odmitnuti():
    client = TokenClient()
    sent, sender = _collector()
    watcher = _watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    client.reject_everything = True
    for _ in range(WATCHER_AUTH_CYCLES):
        asyncio.run(watcher.run_cycle())
    auth = [p for p in sent if p["component"] == WATCHER_AUTH_COMPONENT]
    assert [p["severity"] for p in auth] == ["critical"]


def test_read_failed_zahodi_token_loguje_duvod_a_dalsi_cyklus_se_prihlasi(caplog):
    client = TokenClient()
    sent, sender = _collector()
    watcher = _watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    assert watcher._credentials is not None
    # Výpadek: přihlášení neprojde (backend není) — a mezitím token vypršel.
    client.valid_tokens.clear()
    client.login_error = "source_unavailable"
    with caplog.at_level(logging.WARNING, logger="glucobite.admin_dashboard.alerting"):
        asyncio.run(watcher.run_cycle())
    assert "alert_watcher.read_failed reason=source_unavailable" in caplog.text
    assert watcher._credentials is None
    # VM-56-1 (dohled 1.18.1): backend neodpověděl ⇒ `unreachable` (dřív `unknown`).
    assert watcher.backend_auth == "unreachable"
    # Backend je zpátky ⇒ další cyklus projde (⛔ žádné read_failed „až do restartu").
    client.login_error = None
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="glucobite.admin_dashboard.alerting"):
        asyncio.run(watcher.run_cycle())
    assert "read_failed" not in caplog.text
    assert watcher.backend_auth == "ok"


def test_odmitnute_prihlaseni_je_unauthenticated():
    client = TokenClient()
    client.login_error = "unauthenticated"
    sent, sender = _collector()
    watcher = _watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unauthenticated"


# ── 1. zpráva po spuštění ─────────────────────────────────────────────────────

def test_vychozi_hlidac_zpravu_po_spusteni_neposila():
    client = TokenClient()
    sent, sender = _collector()
    watcher = _watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    assert sent == []


def test_po_spusteni_jedna_zprava_az_kdyz_hlidac_vidi_data():
    client = TokenClient()
    client.reject_everything = True  # špatný servisní klíč po restartu
    sent, sender = _collector()
    watcher = _watcher(client, sender, announce_startup=True)
    asyncio.run(watcher.run_cycle())
    assert not [p for p in sent if p["component"] == STARTUP_COMPONENT]
    client.reject_everything = False  # opraveno
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())
    startup = [p for p in sent if p["component"] == STARTUP_COMPONENT]
    assert len(startup) == 1
    assert startup[0]["severity"] == "recovery"
    assert "vidí data" in startup[0]["message"]
    assert "žádný aktivní poplach" in startup[0]["message"]
    assert startup[0]["url"].endswith("/system")


def test_zprava_po_spusteni_vyjmenuje_aktivni_poplachy_a_neni_recovery():
    client = TokenClient(scheduler="failed")
    sent, sender = _collector()
    watcher = _watcher(client, sender, announce_startup=True)
    asyncio.run(watcher.run_cycle())
    assert [p["component"] for p in sent] == ["scheduler", STARTUP_COMPONENT]
    assert sent[0]["severity"] == "critical"  # poplach dál normálně a PRVNÍ
    assert sent[1]["severity"] == "reminder"
    assert "aktivní poplachy: 1 (scheduler)" in sent[1]["message"]


def test_nedorucena_zprava_po_spusteni_se_zkusi_znovu():
    client = TokenClient()
    sent: list[dict] = []
    broken = {"on": True}

    async def sender(url, payload):
        if broken["on"]:
            raise OSError("webhook_unavailable")
        sent.append(payload)

    watcher = _watcher(client, sender, announce_startup=True)
    asyncio.run(watcher.run_cycle())
    assert sent == []
    broken["on"] = False  # správce opravil adresu webhooku
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())
    assert [p["component"] for p in sent] == [STARTUP_COMPONENT]


def test_produkcni_hlidac_ma_zpravu_po_spusteni_zapnutou(monkeypatch):
    from app import main

    secrets = {
        "ha-webhook-url": "https://ha.test/api/webhook/x",
        "admin-username": "watcher@example.test",
        "admin-password": "pw",
    }

    def fake_secret(name):
        if name in secrets:
            return secrets[name]
        raise main.SecretUnavailable(name)

    monkeypatch.setattr(main, "read_runtime_secret", fake_secret)
    watcher = main._build_alert_watcher(
        DashboardSettings(alerting_enabled=True), TokenClient()  # type: ignore[arg-type]
    )
    assert watcher is not None and watcher._startup_pending is True


# ── 3. /ready nese backend_auth ───────────────────────────────────────────────

class _StubWatcher:
    def __init__(self, auth):
        self.backend_auth = auth
        self.has_secondary_channel = False
        self.has_deadman_ping = False

    async def run(self) -> None:  # pragma: no cover
        await asyncio.Event().wait()


def _app(watcher):
    return TestClient(create_app(
        settings=DashboardSettings(alerting_enabled=True),
        api_client=object(),  # type: ignore[arg-type]
        alert_watcher=watcher,  # type: ignore[arg-type]
    ))


def test_ready_prozradi_odmitnuty_servisni_klic_a_zustane_kompatibilni():
    with _app(_StubWatcher("unauthenticated")) as client:
        response = client.get("/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready" and body["alerting"] == "armed"
        assert body["backend_auth"] == "unauthenticated"
        assert client.get("/health").json()["backend_auth"] == "unauthenticated"
        # Regexy deploy skriptů (health-check.ps1, deploy-dashboard.ps1):
        import re
        assert re.search(r'"status"\s*:\s*"ready"', response.text)
        assert re.search(r'"alerting"\s*:\s*"armed"', response.text)


def test_ready_backend_auth_ok_a_neznamy():
    with _app(_StubWatcher("ok")) as client:
        assert client.get("/ready").json()["backend_auth"] == "ok"
    with _app(_StubWatcher("cokoli")) as client:
        assert client.get("/ready").json()["backend_auth"] == "unknown"
    with TestClient(create_app(
        settings=DashboardSettings(alerting_enabled=False),
        api_client=object(),  # type: ignore[arg-type]
    )) as client:
        assert client.get("/ready").json()["backend_auth"] == "unknown"
