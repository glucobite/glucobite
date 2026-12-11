"""Alerty k majiteli: mrtvá cesta DB/migrací + notifikace z telemetrie chyb.

PROČ EXISTUJE
-------------
Dvě věci z auditu #8 a z přání majitele:

  1. **AUD8-M6-001 — mrtvá cesta.** Alerting vyhodnocoval `database`/`migrations`
     jako `state in CRITICAL_STATES` (`error|down|failed|conflict|rolled_back`),
     jenže backend pro ně emituje jen `ok`/`unknown` (DB) a `ok`/`degraded`/
     `unknown` (migrace). Výsledek: výpadek DB ani rozjetá migrace se NIKDY
     neposlaly — definice v ALERTS existovaly, ale nešlo je vyvolat.
     Testy níž krmí evaluator PŘESNĚ tím, co backend vrací (ne vymyšlenými
     stavy) — přesně to audit doporučoval.

  2. **„Ať pokud bude nějaká chyba, dostanu notifikaci."** — s tím, že to
     NESMÍ spamovat. Sada hlídá všechny čtyři brzdy: učící cyklus, práh,
     per-key cooldown a globální cooldown se souhrnnou zprávou.

    cd admin-dashboard && python -m pytest tests/test_alerting_errors_2026_08.py -q
"""
import asyncio
import json

from app.alerting import ERROR_ALERT_COMPONENT, HAAlertWatcher, evaluate_sources
from app.policy import (
    CRITICAL_STATES,
    ERROR_SPIKE_MIN_DELTA,
    HEALTHY_STATES,
    is_unhealthy,
)

from tests.test_alerting import FakeClock, WatchClient, errors_envelope, envelope, make_watcher


# ═══════════════════════════════════════════════════════════════════════════
# AUD8-M6-001 — mrtvá cesta u DB / migrací
# ═══════════════════════════════════════════════════════════════════════════

def _sources(**system):
    return {
        "overview": envelope(data={"system": {}}),
        "system": envelope(data=system),
        "models": envelope(),
        "model_a": envelope(data={"runtime_state": "active", "rollback_state": "clear"}),
        "shadow": envelope(data={"attempt_count": 4, "paired_count": 4}),
        "ingest": envelope(data={"sources": [{"pipeline_state": "ok"}]}),
        "errors": errors_envelope(),
    }


def test_m6_001_database_unknown_now_alerts():
    """Přesně ten stav, který backend při výpadku DB opravdu vrací (HTTP 200,
    `state: unknown`) — a který se dřív NIKDY neposlal."""
    result = evaluate_sources(_sources(
        database={"state": "unknown"},
        migrations={"state": "ok"},
        schedulers={"state": "ok"},
    ))
    assert result["database"] is True
    assert result["migrations"] is False


def test_m6_001_migrations_degraded_now_alerts():
    """Rozjetá migrace = `degraded`, což taky nebylo v CRITICAL_STATES."""
    result = evaluate_sources(_sources(
        database={"state": "ok"},
        migrations={"state": "degraded"},
        schedulers={"state": "ok"},
    ))
    assert result["migrations"] is True


def test_m6_001_the_dead_path_is_provably_gone():
    """Doklad příčiny: stavy, které backend pro DB/migrace REÁLNĚ emituje,
    v CRITICAL_STATES nikdy nebyly. Kdyby se vyhodnocení vrátilo k tomu výčtu,
    tenhle test to ukáže jako mrtvou cestu, ne jako „prošlo"."""
    really_emitted = {"unknown", "degraded"}
    assert not (really_emitted & CRITICAL_STATES)  # ← proto to bylo mrtvé
    assert all(is_unhealthy(state) for state in really_emitted)  # ← proto už není


def test_healthy_stays_silent():
    """Oprava nesmí vyrobit opačný problém — falešné poplachy z klidného stavu."""
    for healthy in sorted(HEALTHY_STATES):
        result = evaluate_sources(_sources(
            database={"state": healthy},
            migrations={"state": healthy},
            schedulers={"state": healthy},
        ))
        assert result["database"] is False, healthy
        assert result["migrations"] is False, healthy
        assert result["scheduler"] is False, healthy


def test_missing_component_is_not_reported_as_broken():
    """Chybějící pole v odpovědi ≠ porucha — jinak by starší backend spustil
    poplach jen tím, že něco neposlal."""
    result = evaluate_sources(_sources())
    assert "database" not in result
    assert "migrations" not in result


# ═══════════════════════════════════════════════════════════════════════════
# Sběrač serverových chyb — pozitivní detekce
# ═══════════════════════════════════════════════════════════════════════════

def test_dead_error_pipeline_raises_an_alert():
    """Mrtvý sběrač = dohled ukazuje prázdno, které vypadá jako klid."""
    sources = _sources(database={"state": "ok"})
    sources["errors"] = errors_envelope(pipeline_state="stalled")
    assert evaluate_sources(sources)["error_telemetry"] is True


def test_alive_or_deliberately_disabled_pipeline_is_silent():
    for state, expected in (("alive", False), ("disabled", False), ("unknown", True)):
        sources = _sources(database={"state": "ok"})
        sources["errors"] = errors_envelope(pipeline_state=state)
        assert evaluate_sources(sources)["error_telemetry"] is expected, state


# ═══════════════════════════════════════════════════════════════════════════
# Notifikace z telemetrie — a hlavně: ŽÁDNÝ SPAM
# ═══════════════════════════════════════════════════════════════════════════

def _watcher_with(errors, sent, clock):
    client = WatchClient(errors=errors)
    watcher = make_watcher(client, _collect(sent), now=clock)
    return client, watcher


def _collect(sent):
    async def sender(_url, payload):
        sent.append(payload)
    return sender


def test_first_cycle_only_learns_baseline_no_storm_on_restart():
    """Restart dashboardu (nebo deploy) NESMÍ ohlásit všechny existující typy
    chyb jako nové. Bez tohohle by každý redeploy poslal storm."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(
        errors_envelope({"AttributeError": 50, "TimeoutError": 12}), sent, clock
    )
    asyncio.run(watcher.run_cycle())
    assert sent == []


def test_new_error_type_sends_exactly_one_notification():
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"AttributeError": 5}), sent, clock)
    asyncio.run(watcher.run_cycle())            # baseline
    client.errors = errors_envelope({"AttributeError": 5, "TimeoutError": 1})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())            # nový typ → 1 notifikace
    assert len(sent) == 1
    assert sent[0]["component"] == ERROR_ALERT_COMPONENT
    assert "TimeoutError" in sent[0]["message"]


def test_same_error_is_not_repeated_every_cycle():
    """Jádro anti-spamu: chyba, která trvá, se nehlásí každých pět minut."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 1}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({"A": 1, "B": 1})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    for _ in range(20):
        clock.advance(minutes=35)   # i po globálním cooldownu
        asyncio.run(watcher.run_cycle())
    assert len(sent) == 1, "táž chyba se nahlásila víckrát"


def test_twenty_new_types_arrive_as_one_summary_not_twenty_pushes():
    """Raději jedna souhrnná notifikace než dvacet."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 1}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({f"Error{i}": 3 for i in range(20)})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 1
    assert "20" in sent[0]["message"]
    assert "další" in sent[0]["message"]  # zbytek shrnutý, ne vypsaný


def test_global_cooldown_defers_but_never_drops():
    """Co spadne do globálního cooldownu, se NEZAHODÍ — počká a odejde
    v příští souhrnné zprávě. Jinak by se to už nikdy nenahlásilo (klíč mezitím
    přestane být 'nový')."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 1}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({"A": 1, "B": 1})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())            # odejde B
    client.errors = errors_envelope({"A": 1, "B": 1, "C": 1})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())            # C spadne do cooldownu
    assert len(sent) == 1
    clock.advance(minutes=40)                   # cooldown vypršel
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 2
    assert "C" in sent[1]["message"]


def test_small_fluctuation_of_a_known_error_is_not_a_spike():
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 100}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({"A": 100 + ERROR_SPIKE_MIN_DELTA - 1})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert sent == []


def test_real_spike_is_reported():
    """Náraz musí projít OBĚMA prahy (absolutním i násobkem)."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 10}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({"A": 500})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 1
    assert "náraz" in sent[0]["message"]


def test_unreadable_errors_source_does_not_reset_the_baseline():
    """Po výpadku backendu se všechno nesmí tvářit jako 'nové' — to by byl
    storm pokaždé, co dohled na chvíli ztratí spojení."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 5, "B": 5}), sent, clock)
    asyncio.run(watcher.run_cycle())            # baseline
    client.errors = errors_envelope({}, state="unknown")
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())            # nečitelné
    client.errors = errors_envelope({"A": 5, "B": 5})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())            # zase čitelné, nic nového
    assert sent == []


def test_error_notification_payload_carries_no_secrets_or_free_text():
    """Webhook do Home Assistantu má stejný přísný tvar jako stavové alerty."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"A": 1}), sent, clock)
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({
        "A": 1,
        # nepřátelský klíč: kdyby něco propadlo serverovou redakcí, tady se to
        # ještě jednou seřízne (a hlavně se to nesmí dostat ven celé)
        "Error: bg 3.2 mmol/L user@example.com": 3,
    })
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    payload = sent[0]
    assert set(payload) == {"severity", "component", "message", "url", "at"}
    assert payload["url"] == "https://192.0.2.10:9443/errors"
    serialized = json.dumps(payload)
    for forbidden in ("admin-secret@example.test", "password-secret", "jwt-secret",
                      "refresh-secret", "webhook-secret", "user@example.com"):
        assert forbidden not in serialized


def test_ha_outage_does_not_break_future_error_notices():
    """Výpadek HA nesmí watcher shodit ani zacyklit."""
    sent = []
    clock = FakeClock()
    client = WatchClient(errors=errors_envelope({"A": 1}))

    async def exploding(_url, _payload):
        raise OSError("HA je pryč")

    watcher = HAAlertWatcher(
        client=client,
        admin_username="admin-secret@example.test",
        admin_password="password-secret",
        webhook_url="https://ha.test/api/webhook/webhook-secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        sender=exploding,
        now=clock,
    )
    asyncio.run(watcher.run_cycle())
    client.errors = errors_envelope({"A": 1, "B": 1})
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())            # POST selže, nesmí vyhodit
    clock.advance(minutes=40)
    client.errors = errors_envelope({"A": 1, "B": 1, "C": 1})
    watcher._sender = _collect(sent)
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 1


def test_server_and_mobile_errors_are_kept_apart():
    """`AttributeError` z backendu a z mobilu jsou dvě různé věci — sloučit je
    by znamenalo, že náraz jednoho se schová v šumu druhého."""
    sent = []
    clock = FakeClock()
    client, watcher = _watcher_with(errors_envelope({"AttributeError": 5}), sent, clock)
    asyncio.run(watcher.run_cycle())
    # týž název, ale v MOBILNÍM řezu → musí se brát jako nový klíč
    errors = errors_envelope({"AttributeError": 5})
    errors["data"]["slices"]["kind"] = [
        {"key": "DioException.badResponse", "rows": 1, "events": 9,
         "last_seen": "2026-07-23T10:00:00Z"}
    ]
    client.errors = errors
    clock.advance(minutes=5)
    asyncio.run(watcher.run_cycle())
    assert len(sent) == 1
    assert "DioException.badResponse" in sent[0]["message"]


def test_alerting_is_enabled_by_default_now():
    """Dřív byl alerting defaultně vypnutý — dohled alerty uměl, ale nikdy je
    neposlal."""
    import os

    from app.config import DashboardSettings

    previous = os.environ.pop("ALERTING_ENABLED", None)
    try:
        assert DashboardSettings().alerting_enabled is True
        os.environ["ALERTING_ENABLED"] = "false"
        assert DashboardSettings().alerting_enabled is False
    finally:
        os.environ.pop("ALERTING_ENABLED", None)
        if previous is not None:
            os.environ["ALERTING_ENABLED"] = previous
