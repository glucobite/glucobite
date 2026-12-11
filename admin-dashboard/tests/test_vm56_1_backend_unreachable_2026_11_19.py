"""VM-56-1 (ověření serveru 1.56.0 ve VM, 18. 11. 2026) — dohled 1.18.1.

Při výpadku backendu (7 min `stop`) hlásil `/ready` celou dobu
``backend_auth: ok`` ⇒ `health-check.ps1` „dohled vidi backend“ zeleně, i když
backend ležel. Hlídač s PŘEVZATÝM tokenem nedostane výjimku — klient vrátí
náhradní obálky s ``error_code: source_unavailable`` a `auth_odmitnuto` vyšlo
``False`` ⇒ ``ok``.

Po opravě:
* backend neodpovídá (náhradní obálky ``source_unavailable`` / ``timeout``,
  nebo přihlášení skončí ``source_unavailable``) ⇒ ``unreachable``;
* 401/403 ⇒ pořád ``unauthenticated`` (má přednost);
* úspěšné čtení ⇒ ``ok``; jiná chyba přihlášení ⇒ ``unknown`` jako dřív;
* `/ready` a `/health` hodnotu ``unreachable`` propustí (dřív by z ní bylo
  ``unknown``); ``status: ready`` + ``alerting: armed`` beze změny.
⛔ Poplachy se tím nemění — jen informační pole.
"""
from __future__ import annotations

import asyncio

from app.alerting import HAAlertWatcher
from app.policy import WATCHER_AUTH_COMPONENT
from tests.test_alerting import envelope
from tests.test_vm_nalezy_hlidac_2026_11_17 import TokenClient, _app, _StubWatcher


class DownClient(TokenClient):
    """TokenClient, kterému jde „vypnout backend“ (klient pak vrací náhradní obálky)."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.down_code: str | None = None

    def get(self, endpoint, token, *, window=None):
        if self.down_code:
            self.calls.append((endpoint, window))
            return envelope(state="unknown", error_code=self.down_code)
        return super().get(endpoint, token, window=window)

    def get_patient_ops(self, token):
        if self.down_code:
            return envelope(state="unknown", error_code=self.down_code)
        return super().get_patient_ops(token)


def _watcher(client):
    sent: list[dict] = []

    async def sender(url, payload):
        sent.append(payload)

    watcher = HAAlertWatcher(
        client=client,
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        sender=sender,
    )
    return watcher, sent


def test_vypadek_backendu_s_prevzatym_tokenem_je_unreachable_a_navrat_ok():
    client = DownClient()
    watcher, sent = _watcher(client)
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "ok"
    client.down_code = "source_unavailable"  # backend `stop`
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unreachable"  # dřív „ok“ (VM-56-1)
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unreachable"
    client.down_code = None  # backend zase běží
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "ok"
    # ⛔ výpadek ⛔ není ztráta oprávnění
    assert not [p for p in sent if p["component"] == WATCHER_AUTH_COMPONENT]


def test_timeout_je_taky_unreachable():
    client = DownClient()
    watcher, _ = _watcher(client)
    asyncio.run(watcher.run_cycle())
    client.down_code = "timeout"
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unreachable"


def test_prihlaseni_na_lezici_backend_je_unreachable():
    client = DownClient()
    client.login_error = "source_unavailable"
    watcher, _ = _watcher(client)
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unreachable"


def test_jina_chyba_prihlaseni_zustava_unknown():
    client = DownClient()
    client.login_error = "upstream_error"
    watcher, _ = _watcher(client)
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unknown"


def test_401_ma_prednost_pred_unreachable():
    client = DownClient()
    client.login_error = "unauthenticated"
    watcher, _ = _watcher(client)
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unauthenticated"
    client.login_error = None
    client.reject_everything = True
    asyncio.run(watcher.run_cycle())
    assert watcher.backend_auth == "unauthenticated"


def test_ready_a_health_propusti_unreachable():
    with _app(_StubWatcher("unreachable")) as client:
        response = client.get("/ready")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ready" and body["alerting"] == "armed"
        assert body["backend_auth"] == "unreachable"
        assert client.get("/health").json()["backend_auth"] == "unreachable"
