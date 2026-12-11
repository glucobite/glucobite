# VEREJNA NAHRADA (GENERALKA-1, 19. 11. 2026) - v exportu misto soukromeho originalu.
# Vypusteny jen kontroly provozniho admin-dashboard/deploy/redeploy.sh nebo soukromych docs
# (ve verejnem repu nejsou). Puvod: tools/export/nahrady-core.toml.
import asyncio
from datetime import datetime, timedelta, timezone
import json
import logging

from app.alerting import ALERTS, HAAlertWatcher, evaluate_sources
from app.api_client import BackendCredentials
from app.config import DashboardSettings
from app.main import create_app
from app.policy import CRITICAL_STATES, browser_policy


def envelope(data=None, state="ok", error_code=None):
    value = {"state": state, "data": {} if data is None else data}
    if error_code:
        value["error_code"] = error_code
    return value


def errors_envelope(kinds=None, *, pipeline_state="alive", state="ok"):
    """Odpoved /errors/top ve tvaru, jaky vraci backend po 0068 (dva kanaly)."""
    slices = [
        {"key": key, "rows": 1, "events": events, "last_seen": "2026-07-23T10:00:00Z"}
        for key, events in (kinds or {}).items()
    ]
    return envelope(
        state=state,
        data={
            "window": "7d",
            "total_events": sum((kinds or {}).values()),
            "total_rows": len(slices),
            "slices": {"kind": []},
            "channels": {
                "mobile": {"state": "not_instrumented", "rows": 0, "events": 0},
                "server": {
                    "state": "ok",
                    "rows": len(slices),
                    "events": sum((kinds or {}).values()),
                    "pipeline": {"state": pipeline_state},
                    "slices": {"kind": slices},
                },
            },
        },
    )


class WatchClient:
    def __init__(self, *, scheduler="ok", errors=None):
        self.scheduler = scheduler
        # 2026-08-26: detektor uz nemeri DERIVACI kumulativnich citacu,
        # ale POMER sparovanych ze zpusobilych pokusu (viz policy).
        self.attempts = 200
        self.eligible = 200
        self.paired = 160
        self.calls = []
        # 2026-08: telemetrie chyb. Default = ziva pipeline, zadne chyby →
        # zadna notifikace (aby stavajici testy meraly jen to, co merily).
        self.errors = errors if errors is not None else errors_envelope()
        # 2026-08-31: per-pacientský dohled. Default = žádný pacient → stávající
        # testy měří přesně to, co měřily. Nový test si sem svého pacienta vloží.
        self.patients = envelope(data={
            "contract": "patient-ops-v1", "patients": [], "worst_state": "ok",
            "counts": {},
        })

    def login(self, username, password):
        assert username == "admin-secret@example.test"
        assert password == "password-secret"
        return BackendCredentials("jwt-secret", "refresh-secret")

    def get(self, endpoint, token, *, window=None):
        assert token == "jwt-secret"
        self.calls.append((endpoint, window))
        responses = {
            "/overview": envelope(data={"system": {"database": {"state": "ok"}}}),
            "/system": envelope(data={
                "database": {"state": "ok"},
                "migrations": {"state": "ok"},
                "schedulers": {"state": self.scheduler},
            }),
            "/models": envelope(data={"models": []}),
            "/system/ingest-health": envelope(data={
                "sources": [{"source_key": "dexcom", "pipeline_state": "ok"}]
            }),
            "/model-a/status": envelope(data={
                "runtime_state": "active", "rollback_state": "clear"
            }),
            "/model-a/shadow": envelope(data={
                "attempt_count": self.attempts,
                "eligible_attempt_count": self.eligible,
                "paired_count": self.paired,
            }),
            "/errors/top": self.errors,
            # ⚖️ 2026-09-22: hlídač čte i kohortní souhlasy. ⛔ Bez pole
            # `sber_bez_souhlasu` = ❔ starší backend ⇒ poplach o souhlasech
            # se ⛔ nevyhlásí a pořadí fronty tím ⛔ nijak nehne.
            "/accounts-consents": envelope(data={}),
        }
        return responses[endpoint]

    def get_patient_ops(self, token):
        assert token == "jwt-secret"
        self.calls.append(("/patients/ops", None))
        return self.patients


class FakeClock:
    def __init__(self):
        self.value = datetime(2026, 7, 23, 12, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


def make_watcher(client, sender, *, reminder_hours=3, now=None):
    return HAAlertWatcher(
        client=client,
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=reminder_hours,
        sender=sender,
        now=now,
    )


def test_policy_is_one_python_source_serialized_for_browser():
    public = browser_policy()
    assert set(public["criticalStates"]) == CRITICAL_STATES
    script = (
        __import__("pathlib").Path(__file__).parents[1] / "app" / "static" / "dashboard.js"
    ).read_text()
    assert 'document.getElementById("dashboard-policy")' in script
    assert 'new Set(["error"' not in script


def test_first_critical_sends_once_persistent_critical_is_silent_and_recovery_sends():
    client = WatchClient(scheduler="failed")
    sent = []

    async def sender(url, payload):
        sent.append((url, payload))

    watcher = make_watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 1
    assert sent[0][1]["component"] == "scheduler"
    assert sent[0][1]["severity"] == "critical"

    client.scheduler = "ok"
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 2
    assert sent[1][1]["severity"] == "recovery"


def test_payload_is_strictly_allowlisted_and_contains_no_credentials_or_metrics():
    client = WatchClient(scheduler="failed")
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    asyncio.run(make_watcher(client, sender).run_cycle())
    payload = sent[0]
    assert set(payload) == {"severity", "component", "message", "url", "at"}
    assert payload["url"] == "https://192.0.2.10:9443/system"
    assert "+02:00" in payload["at"] or "+01:00" in payload["at"]
    serialized = json.dumps(payload)
    for forbidden in (
        "admin-secret@example.test", "password-secret", "jwt-secret", "refresh-secret",
        "webhook-secret", "attempt_count", "paired_count", "active_users", "mae_mmol",
    ):
        assert forbidden not in serialized


def test_shadow_stall_je_pomer_a_chce_dva_cykly_a_zotavi_se():
    """PŘEPSÁNO 2026-08-26 — detektor už neměří derivaci, ale POMĚR.

    Původní verze porovnávala kumulativní čítače mezi dvěma vzorky. To blikalo
    i ve zdravém stavu (backendový shadow tik a alertovací cyklus jsou dva
    nezávislé 5min schedulery — stačil jitter) a 25. 8. poslalo šest zpráv
    „přestal / zase páruje" za odpoledne.
    """
    client = WatchClient()  # 160/200 = 0,80 → zdravé
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender)
    asyncio.run(watcher.run_cycle())
    assert sent == []

    client.paired = 20  # 20/200 = 0,10 → pod prahem
    asyncio.run(watcher.run_cycle())  # první cyklus pod prahem: ještě ticho
    assert sent == []
    asyncio.run(watcher.run_cycle())  # druhý → poplach
    assert [(item["component"], item["severity"]) for item in sent] == [
        ("shadow_pairing", "critical")
    ]

    client.paired = 160  # zpět na 0,80 → nad CLEAR
    asyncio.run(watcher.run_cycle())
    assert sent[-1]["severity"] == "recovery"


def test_shadow_hystereze_nebliká_kolem_prahu():
    """⭐ Přesně ten problém z 25. 8.: hodnota kolem prahu → šest zpráv za odpoledne.

    Mezi MIN (0,35) a CLEAR (0,55) se stav NESMÍ měnit ani jedním směrem.
    """
    client = WatchClient()
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender)
    # Kmitání v šedé zóně ze ZDRAVÉHO stavu → nikdy nesmí vzniknout poplach.
    for paired in (90, 100, 85, 105, 92, 88):  # 0,42–0,53
        client.paired = paired
        asyncio.run(watcher.run_cycle())
    assert sent == [], "šedá zóna nesmí vyrobit poplach"


def test_shadow_sedou_zonou_se_poplach_neuhasi():
    """Opačný směr hystereze: jednou rozsvícený poplach zhasne až NAD CLEAR."""
    client = WatchClient()
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender)
    client.paired = 10  # 0,05
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())
    assert sent[-1]["severity"] == "critical"

    client.paired = 90  # 0,45 — šedá zóna, NEstačí na zotavení
    asyncio.run(watcher.run_cycle())
    assert sent[-1]["severity"] == "critical", "šedá zóna nesmí hlásit zotavení"

    client.paired = 160  # 0,80 → až teď
    asyncio.run(watcher.run_cycle())
    assert sent[-1]["severity"] == "recovery"


def test_shadow_malo_dat_nerozhoduje():
    """Po restartu / na čerstvé instalaci se poměr z hrstky řádků nepočítá."""
    client = WatchClient()
    client.eligible = 5
    # ⚠️ `paired = 1`, ne 0: nula spouští SAMOSTATNÝ backstop v `evaluate_sources`
    # (`PAIRED_WINDOW_CRITICAL_MAX`, „aspoň jeden pár za 7 dní"), který s poměrovým
    # detektorem nesouvisí. Tady se testuje jen ten poměrový.
    client.paired = 1  # poměr 0,20, ale vzorek je bezcenný
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender)
    for _ in range(4):
        asyncio.run(watcher.run_cycle())
    assert sent == []


def test_reminder_fires_once_per_three_hour_window_and_recovery_resets_timer():
    client = WatchClient(scheduler="failed")
    clock = FakeClock()
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender, reminder_hours=3, now=clock)
    asyncio.run(watcher.run_cycle())
    assert [item["severity"] for item in sent] == ["critical"]

    clock.advance(hours=2, minutes=59)
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 1
    clock.advance(minutes=1)
    asyncio.run(watcher.run_cycle())
    asyncio.run(watcher.run_cycle())
    assert [item["severity"] for item in sent] == ["critical", "reminder"]
    assert "déle než 3 h" in sent[-1]["message"]

    clock.advance(hours=3)
    asyncio.run(watcher.run_cycle())
    assert [item["severity"] for item in sent] == ["critical", "reminder", "reminder"]

    client.scheduler = "ok"
    asyncio.run(watcher.run_cycle())
    assert sent[-1]["severity"] == "recovery"
    client.scheduler = "failed"
    asyncio.run(watcher.run_cycle())
    assert sent[-1]["severity"] == "critical"
    clock.advance(hours=2, minutes=59)
    asyncio.run(watcher.run_cycle())
    assert [item["severity"] for item in sent] == [
        "critical", "reminder", "reminder", "recovery", "critical"
    ]


def test_zero_reminder_hours_preserves_original_silent_behavior():
    client = WatchClient(scheduler="failed")
    clock = FakeClock()
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender, reminder_hours=0, now=clock)
    asyncio.run(watcher.run_cycle())
    clock.advance(days=7)
    asyncio.run(watcher.run_cycle())
    assert [item["severity"] for item in sent] == ["critical"]


def test_reminder_payload_keeps_same_safe_allowlist():
    client = WatchClient(scheduler="failed")
    clock = FakeClock()
    sent = []

    async def sender(_url, payload):
        sent.append(payload)

    watcher = make_watcher(client, sender, reminder_hours=3, now=clock)
    asyncio.run(watcher.run_cycle())
    clock.advance(hours=3)
    asyncio.run(watcher.run_cycle())
    payload = sent[-1]
    assert payload["severity"] == "reminder"
    assert set(payload) == {"severity", "component", "message", "url", "at"}
    serialized = json.dumps(payload)
    for forbidden in (
        "admin-secret@example.test", "password-secret", "jwt-secret",
        "refresh-secret", "webhook-secret", "paired_count", "attempt_count",
    ):
        assert forbidden not in serialized


def test_unavailable_ha_is_swallowed_and_does_not_break_future_cycles(caplog):
    client = WatchClient(scheduler="failed")

    async def unavailable(_url, _payload):
        raise OSError("synthetic HA outage")

    watcher = make_watcher(client, unavailable)
    with caplog.at_level(logging.WARNING, logger="glucobite.admin_dashboard.alerting"):
        asyncio.run(watcher.run_cycle())
        asyncio.run(watcher.run_cycle())
    warnings = [record.getMessage() for record in caplog.records]
    # ⭐ Upraveno 2026-09-25 podle SECOPS04 (audit V1-H2, rozhodnutí majitele
    # v `docs/audit-realizace-2026-09-25/vlny/V1.md`): nedoručený poplach se
    # ⛔ nepočítá jako odeslaný ⇒ druhý cyklus to zkusí znovu. Dřív tu stál
    # jediný warning (= druhý cyklus mlčel). Záměr testu trvá: výpadek HA se
    # spolkne, nic nespadne — a pokus je ⭐ nejvýš jeden za cyklus.
    assert warnings == ["alert_watcher.webhook_failed component=scheduler"] * 2


def test_disabled_alerting_starts_no_background_task(fake_api):
    from fastapi.testclient import TestClient

    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        alerting_enabled=False,
    )
    with TestClient(
        create_app(api_client=fake_api, settings=settings), base_url="https://testserver"
    ) as client:
        assert client.app.state.alert_watcher_started is False


def test_enabled_alerting_without_webhook_secret_fails_safe(fake_api, monkeypatch):
    from fastapi.testclient import TestClient
    from app.config import SecretUnavailable

    def missing_secret(name):
        raise SecretUnavailable("secret_unavailable")

    monkeypatch.setattr("app.main.read_runtime_secret", missing_secret)
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        alerting_enabled=True,
    )
    with TestClient(
        create_app(api_client=fake_api, settings=settings), base_url="https://testserver"
    ) as client:
        assert client.app.state.alert_watcher_started is False
        assert client.get("/health").status_code == 200


def test_reminder_env_defaults_to_three_and_empty_or_zero_disables(monkeypatch):
    monkeypatch.delenv("ALERTING_REMINDER_HOURS", raising=False)
    assert DashboardSettings().alerting_reminder_hours == 3
    monkeypatch.setenv("ALERTING_REMINDER_HOURS", "")
    assert DashboardSettings().alerting_reminder_hours == 0
    monkeypatch.setenv("ALERTING_REMINDER_HOURS", "0")
    assert DashboardSettings().alerting_reminder_hours == 0


def test_evaluator_distinguishes_critical_components_without_exposing_values():
    result = evaluate_sources({
        "overview": envelope(data={"system": {"database": {"state": "down"}}}),
        "system": envelope(data={
            "migrations": {"state": "failed"}, "schedulers": {"state": "running"}
        }),
        "models": envelope(),
        "model_a": envelope(data={"runtime_state": "rolled_back", "rollback_state": "rollback"}),
        "shadow": envelope(data={"attempt_count": 4, "eligible_attempt_count": 4, "paired_count": 0}),
        "ingest": envelope(data={"sources": [{"pipeline_state": "unknown"}]}),
    })
    assert result == {
        "backend": False,
        "database": True,
        "migrations": True,
        "scheduler": False,
        "model_a_runtime": True,
        "model_a_rollback": True,
        "shadow_pairing": True,
        "ingest_pipeline": True,
    }
    assert set(result) <= set(ALERTS)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
