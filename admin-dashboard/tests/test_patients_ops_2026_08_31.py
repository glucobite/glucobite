"""PER-PACIENTSKÝ DOHLED v dashboardu (2026-08-31).

Čtyři věci, které se tu hlídají — každá odpovídá jedné reálné díře:

1. ⛔ **Do dohledu se nedostane zdravotní údaj cizího člověka.** Dashboard se
   NESPOLÉHÁ na to, že backend posílá jen provozní data — ověřuje si to a
   fail-closed odmítne celý řez.
2. **Stavy se nesplétají mezi pacienty.** (Nález: `/system` ingest byl globální
   `func.max()` bez filtru na uživatele → uživateli B nechodí data, kartě
   svítí zelená.)
3. ⛔ **Nespamovat.** `degraded` (= „vidět ráno") NESMÍ posílat notifikaci;
   `critical` pošle jednu a pak jen připomínky.
4. ⛔ **Poplach se musí dostat ven i když umře stroj.** Druhá cesta + externí
   dead-man ping.
"""
from datetime import datetime, timedelta, timezone

import pytest

from app.alerting import HAAlertWatcher, evaluate_patients, patient_definitions
from app.api_client import BackendCredentials, DashboardApiClient, SCHEMA_VERSION
from app.policy import CRITICAL_STATES, WARNING_STATES
from tests.conftest import envelope, patient, patient_ops_data


# ═══════════════════════════════════════════════════════════════════════════
# 1) ⛔ SOUKROMÍ: fail-closed síto v api_clientu
# ═══════════════════════════════════════════════════════════════════════════


class _StubClient(DashboardApiClient):
    """Klient s podstrčenou odpovědí — testujeme JEN validační vrstvu."""

    def __init__(self, payload):
        super().__init__(base_url="https://backend.test", service_key="k")
        self._payload = payload

    def get(self, endpoint, access_token, *, window=None):
        assert endpoint == "/patients/ops"
        return self._payload


def _ok_envelope(data):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now,
        "as_of": now,
        "state": "ok",
        "source_kind": "runtime",
        "freshness": "fresh",
        "data": data,
    }


def test_clean_operational_slice_passes_through():
    client = _StubClient(_ok_envelope(patient_ops_data()))
    result = client.get_patient_ops("token")
    assert result["state"] == "ok"
    assert result["data"]["patients"][0]["label"] == "P-aa11bb"


def test_glucose_value_in_slice_is_refused_not_rendered():
    """⭐ Nejdůležitější test souboru. Kdyby budoucí změna backendu do řezu
    pustila naměřenou glykémii, dashboard ji NESMÍ vykreslit — ani „jen na
    admin stránce". Pravidlo je strukturální (žádné desetinné číslo), takže
    ho nejde obejít přejmenováním pole."""
    leaky = patient_ops_data()
    leaky["patients"][0]["cgm"]["last_value_mmol"] = 3.1
    result = _StubClient(_ok_envelope(leaky)).get_patient_ops("token")
    assert result["state"] == "unknown"
    assert result["error_code"] in {
        "patient_ops_health_data_leak", "patient_ops_contract_mismatch"
    }
    assert result["data"] is None


def test_float_hidden_deep_in_the_slice_is_still_refused():
    leaky = patient_ops_data()
    leaky["patients"][0]["heartbeat"]["some_average"] = 7.4
    result = _StubClient(_ok_envelope(leaky)).get_patient_ops("token")
    assert result["state"] == "unknown"
    assert result["error_code"] == "patient_ops_health_data_leak"


def test_identifier_instead_of_pseudonym_is_refused():
    """E-mail, jméno ani interní ID nemají v dohledu co dělat. Štítek musí
    odpovídat pseudonymu ``P-xxxxxx``."""
    leaky = patient_ops_data(patients=[patient(label="tester@example.com")])
    result = _StubClient(_ok_envelope(leaky)).get_patient_ops("token")
    assert result["state"] == "unknown"
    assert result["error_code"] == "patient_ops_identifier_leak"


def test_unknown_key_is_refused():
    leaky = patient_ops_data()
    leaky["patients"][0]["diagnosis_note"] = "text"
    result = _StubClient(_ok_envelope(leaky)).get_patient_ops("token")
    assert result["state"] == "unknown"
    assert result["error_code"] == "patient_ops_contract_mismatch"


# ═══════════════════════════════════════════════════════════════════════════
# 2) OBRAZOVKA: stavy se nesplétají mezi pacienty
# ═══════════════════════════════════════════════════════════════════════════


def test_page_shows_each_patient_separately(admin_client, fake_api):
    """⭐ Přesně ten nález, kvůli kterému tohle vzniklo: globální agregát bez
    filtru na uživatele. Zdravý pacient nesmí přebít mrtvého."""
    fake_api.patient_ops = envelope(data=patient_ops_data(
        patients=[
            patient(label="P-000dea", state="critical",
                    reasons=["heartbeat_stale", "cgm_gap_night_now"]),
            patient(label="P-111fit", state="ok"),
        ],
        worst="critical",
    ))
    response = admin_client.get("/patients")
    assert response.status_code == 200
    assert "P-000dea" in response.text
    assert "P-111fit" in response.text
    assert "Alarmy NEFUNGUJÍ" in response.text
    assert "TELEFON MLČÍ" in response.text


def test_page_never_renders_glucose_units(admin_client, fake_api):
    fake_api.patient_ops = envelope(data=patient_ops_data())
    response = admin_client.get("/patients")
    assert "mmol" not in response.text.lower()


def test_page_is_fail_closed_when_slice_is_refused(admin_client, fake_api):
    fake_api.patient_ops = {
        **envelope(state="unknown", data=None),
        "state": "unknown",
        "data": None,
        "error_code": "patient_ops_health_data_leak",
    }
    response = admin_client.get("/patients")
    assert response.status_code == 200
    assert "není dostupný" in response.text
    # Nesmí to vypadat jako klid.
    assert "Funguje" not in response.text


def test_missing_heartbeat_is_visible_as_a_finding(admin_client, fake_api):
    row = patient(state="degraded", reasons=["heartbeat_never"])
    row["heartbeat"] = {"supported": False, "last_at": None, "age_seconds": None}
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="degraded"))
    response = admin_client.get("/patients")
    assert "nikdy se neozval" in response.text
    assert "telefon nikdy nehlásil svůj stav" in response.text
    # ⛔ 2026-08-31: dřív tu stálo „nehlásí (starší APK)" — TVRZENÍ o příčině,
    # kterou neznáme. Nová instalace, zabitá služba i telefon bez sítě vypadají
    # odsud úplně stejně.
    assert "nehlásí (starší APK)" not in response.text


# ═══════════════════════════════════════════════════════════════════════════
# 2b) ⛔ TŘI STAVY: víme OK / víme problém / NEVÍME (2026-08-31)
#
# Vada, kterou to opravuje: u účtu bez jediného tepu stránka pod prázdným
# časem tvrdila ČERVENĚ „VYPNUTO uživatelem" a „služba neběží". Backend ty
# klíče vůbec neposílá → Jinja podstrčí Undefined (falsy) → vykreslila se
# záporná větev. Mlčící telefon o sobě z definice NIC neřekne; tvrdit
# „vypnuto" je stejná chyba jako zelená fajfka nad nulou dat, jen otočená.
# ═══════════════════════════════════════════════════════════════════════════


def _silent_phone_row(state="degraded", reasons=("heartbeat_never",)):
    """Pacient, od kterého server nikdy nedostal tep — přesně jak to posílá
    backend (`heartbeat` bez příznaků, `permissions` i `watchdog` prázdné)."""
    row = patient(state=state, reasons=list(reasons))
    row["heartbeat"] = {"supported": False, "last_at": None, "age_seconds": None}
    row["permissions"] = {}
    row["watchdog"] = {}
    return row


def test_no_heartbeat_never_claims_the_monitoring_is_off(admin_client, fake_api):
    """⛔ Bez tepu NEVÍME, jestli monitoring běží — a tak se to musí napsat."""
    fake_api.patient_ops = envelope(
        data=patient_ops_data([_silent_phone_row()], worst="degraded")
    )
    text = admin_client.get("/patients").text
    assert "VYPNUTO uživatelem" not in text
    assert "služba neběží" not in text
    assert "nevíme, jestli monitoring běží" in text


def test_no_heartbeat_does_not_claim_the_watchdog_is_missing(admin_client, fake_api):
    """„—" u pojistky znamenalo dvě různé věci: „víme, že není nasazená" a
    „nevíme". Stejný znak pro obojí = tři stavy splynuly ve dva."""
    fake_api.patient_ops = envelope(
        data=patient_ops_data([_silent_phone_row()], worst="degraded")
    )
    text = admin_client.get("/patients").text
    assert "nenasazená" not in text
    assert "o pojistce nemáme žádný údaj" in text


def test_unknown_permissions_are_stated_not_hidden(admin_client, fake_api):
    """Schovaná sekce se čte jako „nic k řešení". Nevíme ≠ v pořádku."""
    fake_api.patient_ops = envelope(
        data=patient_ops_data([_silent_phone_row()], worst="degraded")
    )
    text = admin_client.get("/patients").text
    assert "Zazvoní alarm vůbec?" in text          # sekce se NESCHOVÁVÁ
    assert "o oprávněních nemáme jediný údaj" in text
    assert "NOTIFIKACE ZAKÁZANÉ" not in text       # ⛔ žádné tvrzení
    assert "notifikace povolené" not in text       # ⛔ ani opačné


def test_phone_that_reports_monitoring_off_is_still_called_off(admin_client, fake_api):
    """⭐ Protipól: když telefon VYPNUTÝ monitoring skutečně nahlásí, dohled to
    musí říct natvrdo. Oprava vady 2 nesmí umlčet legitimní nález."""
    row = patient(state="critical", reasons=["monitoring_disabled"])
    row["heartbeat"]["monitoring_enabled"] = False
    row["heartbeat"]["fgs_running"] = False
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="critical"))
    text = admin_client.get("/patients").text
    assert "VYPNUTO uživatelem" in text
    assert "služba neběží" in text
    assert "má vypnuté sledování na pozadí" in text


def test_null_permission_from_a_live_phone_is_unknown_not_denied(admin_client, fake_api):
    """Telefon se ozval, ale oprávnění neumí zjistit → „nevíme", ne „zakázané"."""
    row = patient(state="unknown", reasons=["monitoring_unknown"])
    row["permissions"]["notifications"] = None
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="unknown"))
    text = admin_client.get("/patients").text
    assert "nevíme, jestli smí notifikovat" in text
    assert "NOTIFIKACE ZAKÁZANÉ" not in text


def test_empty_reason_list_on_a_non_ok_state_is_not_read_as_calm(admin_client, fake_api):
    """Prázdný seznam nálezů u NE-ok stavu se nesmí tvářit jako klid."""
    fake_api.patient_ops = envelope(
        data=patient_ops_data([patient(state="unknown", reasons=[])], worst="unknown")
    )
    text = admin_client.get("/patients").text
    assert "Žádný nález. Sběr běží" not in text
    assert "není</strong> potvrzeně v pořádku" in text


def test_missing_night_data_is_unknown_not_a_dash(admin_client, fake_api):
    """„—" nad nocí bez jediného měření se čte jako změřená nula."""
    row = patient(state="not_started", reasons=["never_reported"])
    row["cgm"] = {
        "last_at": None, "age_seconds": None, "source": None,
        "night_max_gap_seconds": None, "night_coverage_pct": None, "night_readings": 0,
    }
    row["heartbeat"] = {"supported": False, "last_at": None, "age_seconds": None}
    row["permissions"] = {}
    row["watchdog"] = {}
    fake_api.patient_ops = envelope(data=patient_ops_data([row], worst="not_started"))
    text = admin_client.get("/patients").text
    assert "noc nemáme z čeho spočítat" in text


# ═══════════════════════════════════════════════════════════════════════════
# 2c) ⭐ TŘI STAVY SE MUSÍ LIŠIT I BARVOU — a barva řídí stav platformy
#
# `dashboard.js` skládá banner „stav platformy" z tříd `state-*` na odznacích
# podle `policy.CRITICAL_STATES` / `WARNING_STATES`. Šablona dřív mapovala
# `critical` I `not_started` na `state-unknown`:
#   * servisní účet „Ještě nezačal" tím zbarvil CELOU platformu žlutě
#     (poplach, který je špatně první den, se do třetího dne ignoruje);
#   * a pacient s prokazatelně nefunkčními alarmy měl tutéž žlutou.
# ═══════════════════════════════════════════════════════════════════════════


def test_each_patient_state_has_its_own_badge_class(admin_client, fake_api):
    fake_api.patient_ops = envelope(data=patient_ops_data(
        patients=[
            patient(label="P-000aaa", state="critical", reasons=["heartbeat_stale"]),
            patient(label="P-111bbb", state="unknown", reasons=["monitoring_unknown"]),
            patient(label="P-222ccc", state="not_started", reasons=["never_reported"]),
        ],
        worst="critical",
    ))
    text = admin_client.get("/patients").text
    assert "state-critical" in text
    assert "state-not_started" in text
    assert "state-unknown" in text


def test_critical_patient_turns_the_platform_red():
    """⛔ REGRESE: nejhorší nález nesmí mít slabší signál než „nevíme"."""
    assert "critical" in CRITICAL_STATES
    assert "critical" not in WARNING_STATES
    # …a odznak, ze kterého to JS čte, tu třídu opravdu nese.
    assert ".status-badge.state-critical" in _styles()


def test_not_started_alone_does_not_degrade_the_platform():
    """⭐ Fail-safe: účet, u kterého si nejsme jistí, se ZOBRAZÍ (řádek navíc je
    lepší než přehlédnutý pacient), ale sám o sobě nezhorší celou platformu."""
    assert "not_started" not in WARNING_STATES
    assert "not_started" not in CRITICAL_STATES
    # Barvu ale mít musí, jinak splyne s ostatními stavy.
    assert ".status-badge.state-not_started" in _styles()


def _styles() -> str:
    from pathlib import Path

    return (Path(__file__).resolve().parents[1] / "app" / "static" / "styles.css").read_text(
        encoding="utf-8"
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2d) SERVISNÍ ÚČET NENÍ PACIENT (vada 1)
# ═══════════════════════════════════════════════════════════════════════════


def test_service_account_count_survives_the_privacy_filter():
    """Vyloučení musí projít fail-closed sítem — jinak by se kvůli novému klíči
    zahodil celý řez a stránka by ukázala „nevím"."""
    data = patient_ops_data()
    data["service_accounts_excluded"] = 1
    result = _StubClient(_ok_envelope(data)).get_patient_ops("token")
    assert result["state"] == "ok"
    assert result["data"]["service_accounts_excluded"] == 1


def test_service_account_exclusion_is_visible_on_the_page(admin_client, fake_api):
    """⛔ Tichý filtr je za měsíc filtr, o kterém nikdo neví."""
    data = patient_ops_data()
    data["service_accounts_excluded"] = 1
    fake_api.patient_ops = envelope(data=data)
    text = admin_client.get("/patients").text
    assert "Servisní účty vyloučené ze sledování" in text
    assert "PATIENT_OPS_SERVICE_ACCOUNTS" in text
    # ⛔ Ven jde POUZE počet — nikdy e-mail servisního účtu.
    assert "@" not in text.split("Servisní účty vyloučené")[1][:400]


def test_no_patients_left_is_not_reported_as_a_healthy_platform(admin_client, fake_api):
    """Když po vyloučení servisních účtů nezbude nikdo, nesmí to vypadat jako
    „všechno v pořádku" — je to prázdno, ne zelená."""
    fake_api.patient_ops = envelope(data={
        "contract": "patient-ops-v1",
        "patients": [],
        "worst_state": "ok",
        "counts": {},
        "service_accounts_excluded": 1,
    })
    text = admin_client.get("/patients").text
    assert "Zatím žádný sledovaný účet" in text
    assert "Alarmy NEFUNGUJÍ" not in text


# ═══════════════════════════════════════════════════════════════════════════
# 3) ⛔ POPLACH: jeden na pacienta, degraded nebudí
# ═══════════════════════════════════════════════════════════════════════════


def _sources(patients, *, backend_ok=True):
    base = {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data={}),
        "models": envelope(data={}),
        "ingest": envelope(data={}),
        "model_a": envelope(data={}),
        "shadow": envelope(data={}),
        "errors": envelope(data={}),
        "patients": envelope(data=patient_ops_data(patients)),
    }
    if not backend_ok:
        base["patients"] = {**base["patients"], "state": "unknown", "data": None}
    return base


def test_only_critical_patients_page():
    observed = evaluate_patients(_sources([
        patient(label="P-000aaa", state="critical", reasons=["heartbeat_stale"]),
        patient(label="P-111bbb", state="degraded", reasons=["cgm_gap_last_night"]),
        patient(label="P-222ccc", state="ok"),
    ]))
    assert observed == {
        "patient:P-000aaa": True,
        "patient:P-111bbb": False,   # ⛔ „vidět ráno" NEBUDÍ
        "patient:P-222ccc": False,
    }


def test_unreadable_patient_slice_produces_no_patient_alerts():
    """Nečitelný řez = NEVÍME. Vyhlásit poplach na výpadek dohledu je práce
    komponenty `backend`, ne falešný poplach na pacienta (a naopak: ani se
    netvrdí, že je vše v pořádku)."""
    assert evaluate_patients(_sources([patient()], backend_ok=False)) == {}


def test_alert_message_lists_reasons_and_recovery_does_not_claim_health():
    definitions = patient_definitions(_sources([
        patient(label="P-000aaa", state="critical",
                reasons=["notifications_denied", "heartbeat_stale"]),
    ]))
    definition = definitions["patient:P-000aaa"]
    assert "P-000aaa" in definition.message
    assert "ZAKÁZANÉ NOTIFIKACE" in definition.message
    # ⛔ O ZDRAVÍ pacienta dohled netvrdí nic — jen o sledování.
    assert "sledování zase funguje" in definition.recovery
    assert "zdravý" not in definition.recovery


# ── integrace přes celý watcher ────────────────────────────────────────────


class _WatchClient:
    def __init__(self, patients, *, fail=False):
        self.patients = patients
        self.fail = fail
        self.calls = 0

    def login(self, username, password):
        return BackendCredentials("jwt", "refresh")

    def get(self, endpoint, token, *, window=None):
        if self.fail:
            raise OSError("backend down")
        return {
            "/overview": envelope(data={"system": {"database": {"state": "ok"}}}),
            "/system": envelope(data={
                "database": {"state": "ok"}, "migrations": {"state": "ok"},
                "schedulers": {"state": "ok"},
            }),
            "/models": envelope(data={}),
            "/system/ingest-health": envelope(data={
                "sources": [{"source_key": "dexcom", "pipeline_state": "ok"}]
            }),
            "/model-a/status": envelope(data={
                "runtime_state": "active", "rollback_state": "clear"
            }),
            "/model-a/shadow": envelope(data={
                "attempt_count": 200, "eligible_attempt_count": 200, "paired_count": 160
            }),
            "/errors/top": envelope(data={
                "channels": {"server": {"pipeline": {"state": "alive"}, "slices": {}}},
                "slices": {},
            }),
            # ⚖️ 2026-09-22: hlídač čte i kohortní souhlasy. ⛔ Bez pole
            # `sber_bez_souhlasu` = ❔ starší backend ⇒ poplach o souhlasech
            # se ⛔ nevyhlásí a ⛔ nemá jak předběhnout pacienta.
            "/accounts-consents": envelope(data={}),
        }[endpoint]

    def get_patient_ops(self, token):
        self.calls += 1
        if self.fail:
            raise OSError("backend down")
        return envelope(data=patient_ops_data(self.patients))


class _Clock:
    def __init__(self):
        self.value = datetime(2026, 8, 31, 2, 0, tzinfo=timezone.utc)

    def __call__(self):
        return self.value

    def advance(self, **kwargs):
        self.value += timedelta(**kwargs)


def _watcher(client, sent, *, secondary=None, ping=None, pings=None, clock=None):
    async def sender(url, payload):
        sent.append((url, payload))

    async def pinger(url):
        pings.append(url)

    return HAAlertWatcher(
        client=client,
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=clock or _Clock(),
        secondary_webhook_url=secondary,
        deadman_ping_url=ping,
        pinger=pinger if pings is not None else None,
    )


@pytest.mark.asyncio
async def test_critical_patient_sends_one_alert_then_only_reminders():
    """⛔ Poplach, který chodí každou noc, se za týden ignoruje. Trvalý problém
    proto pošle JEDNU zprávu a pak už jen připomínku à 3 h."""
    clock = _Clock()
    sent = []
    client = _WatchClient([patient(label="P-000aaa", state="critical",
                                   reasons=["heartbeat_stale"])])
    watcher = _watcher(client, sent, clock=clock)

    await watcher.run_cycle()
    assert [p["component"] for _, p in sent] == ["patient:P-000aaa"]
    assert sent[0][1]["severity"] == "critical"

    # Pět minut a nic nového → ticho.
    clock.advance(minutes=5)
    await watcher.run_cycle()
    assert len(sent) == 1

    # Po třech hodinách připomínka, ne nový poplach.
    clock.advance(hours=3)
    await watcher.run_cycle()
    assert sent[-1][1]["severity"] == "reminder"
    assert "P-000aaa" in sent[-1][1]["message"]

    # Zotavení řekne, že funguje SLEDOVÁNÍ — ne že je pacient zdravý.
    client.patients = [patient(label="P-000aaa", state="ok")]
    clock.advance(minutes=5)
    await watcher.run_cycle()
    assert sent[-1][1]["severity"] == "recovery"
    assert "sledování zase funguje" in sent[-1][1]["message"]


@pytest.mark.asyncio
async def test_degraded_patient_never_wakes_the_owner():
    """„Dnes v noci byla díra" je informace pro ranní pohled, ne budíček.
    Kdyby to posílalo notifikaci, přišla by po každé nedokonalé noci."""
    sent = []
    client = _WatchClient([patient(label="P-000aaa", state="degraded",
                                   reasons=["cgm_gap_last_night", "battery_optimized"])])
    watcher = _watcher(client, sent)
    await watcher.run_cycle()
    await watcher.run_cycle()
    assert [p["component"] for _, p in sent if p["component"].startswith("patient:")] == []


@pytest.mark.asyncio
async def test_alert_goes_out_through_both_paths():
    """⛔ Home Assistant běží na TOMTÉŽ stroji jako backend. Druhá cesta musí
    dostat tutéž zprávu nezávisle."""
    sent = []
    client = _WatchClient([patient(label="P-000aaa", state="critical",
                                   reasons=["heartbeat_stale"])])
    watcher = _watcher(client, sent, secondary="https://ntfy.test/glucobite-secret")
    await watcher.run_cycle()
    urls = [url for url, _ in sent]
    assert "https://ha.test/api/webhook/secret" in urls
    assert "https://ntfy.test/glucobite-secret" in urls


@pytest.mark.asyncio
async def test_failing_primary_path_does_not_block_the_second_one():
    delivered = []

    async def flaky_sender(url, payload):
        if "ha.test" in url:
            raise OSError("webhook_unavailable")
        delivered.append(url)

    client = _WatchClient([patient(label="P-000aaa", state="critical",
                                   reasons=["heartbeat_stale"])])
    watcher = HAAlertWatcher(
        client=client,
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        sender=flaky_sender,
        now=_Clock(),
        secondary_webhook_url="https://ntfy.test/glucobite-secret",
    )
    await watcher.run_cycle()
    assert delivered == ["https://ntfy.test/glucobite-secret"]


@pytest.mark.asyncio
async def test_deadman_ping_only_when_backend_was_really_read():
    """⛔ Pozitivní detekce. Ping znamená „dohled žije A VIDÍ backend".
    Kdyby se pingovalo i při nečitelném backendu, externí hlídka by mlčela
    přesně tehdy, kdy má křičet."""
    pings = []
    healthy = _WatchClient([patient(label="P-000aaa", state="ok")])
    watcher = _watcher(healthy, [], ping="https://hc-ping.test/uuid", pings=pings)
    await watcher.run_cycle()
    assert pings == ["https://hc-ping.test/uuid"]

    dead = _WatchClient([], fail=True)
    pings2 = []
    watcher2 = _watcher(dead, [], ping="https://hc-ping.test/uuid", pings=pings2)
    await watcher2.run_cycle()
    assert pings2 == []   # backend nečitelný → mlčíme → externí hlídka zakřičí


@pytest.mark.asyncio
async def test_invalid_secondary_url_is_rejected_at_construction():
    with pytest.raises(ValueError):
        HAAlertWatcher(
            client=_WatchClient([]),
            admin_username="a",
            admin_password="b",
            webhook_url="https://ha.test/hook",
            dashboard_url="https://192.0.2.10:9443",
            secondary_webhook_url="not-a-url",
        )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
