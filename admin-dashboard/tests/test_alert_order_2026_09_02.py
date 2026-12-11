"""⭐ POŘADÍ POPLACHŮ: pacient → infra → zálohy.

PROČ TENHLE TEST EXISTUJE
-------------------------
Do 2. 9. 2026 vkládala `evaluate_sources` per-pacientské poplachy jako
**poslední** — až za backend, databázi, migrace, scheduler, úložiště, Model A
a ingest. `HAAlertWatcher.run_cycle` posílá webhooky **v pořadí, v jakém jsou
klíče ve slovníku** (Python drží pořadí vkládání), a každý webhook má timeout
**4 s na kanál** — a kanály jsou dva (HA + volitelný sekundární). Osm infra
poplachů před pacientem tedy umělo odsunout zprávu „tomuhle člověku nefungují
alarmy" o desítky sekund.

⛔ **To je špatná priorita.** Infra poplach říká „něco se pokazilo a ráno to
spravíš". Pacientský říká „teď v noci nikdo nezazvoní". Mrtvý CGM alarm je
vždycky přednější než plný disk.

⚠️ Zálohy jsou správně poslední už od 2. 9. (`_apply_backup_files`) a tenhle
test to **zamyká taky**, aby se to při příštím přeskládání nerozjelo.

⛔ Nezakládá se tu žádný nový mechanismus — jen se testuje pořadí klíčů, které
už `run_cycle` respektuje.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from app.alerting import ALERTS, HAAlertWatcher, evaluate_sources
from app.api_client import BackendCredentials
from app.policy import PATIENT_ALERT_PREFIX


# ── Pomocníci ───────────────────────────────────────────────────────────────

def _envelope(data=None, state="ok"):
    return {"state": state, "data": {} if data is None else data}


def _patient(label, state, reasons):
    return {"label": label, "state": state, "reasons": list(reasons)}


def _sources(*, patients, scheduler="failed", database="degraded"):
    """Zdroje, kde je rozbité NAJEDNOU: pacient i několik infra komponent.

    ⭐ Přesně ta situace, ve které na pořadí záleží — když je rozbité jen
    jedno, žádná fronta nevznikne a test by neměřil nic.
    """
    return {
        "overview": _envelope(data={"system": {}}),
        "system": _envelope(data={
            "database": {"state": database},
            "migrations": {"state": "degraded"},
            "schedulers": {"state": scheduler},
            "storage": {"state": "degraded"},
        }),
        "models": _envelope(),
        "ingest": _envelope(data={
            "sources": [{"source_key": "dexcom", "pipeline_state": "unknown"}]
        }),
        "model_a": _envelope(data={
            "runtime_state": "failed", "rollback_state": "active"
        }),
        "shadow": _envelope(data={
            "attempt_count": 200, "eligible_attempt_count": 200, "paired_count": 0
        }),
        "errors": _envelope(data={
            "channels": {"server": {"pipeline": {"state": "dead"}, "slices": {}}},
            "slices": {},
        }),
        "patients": _envelope(data={
            "contract": "patient-ops-v1",
            "patients": patients,
            "worst_state": "critical",
            "counts": {},
        }),
    }


#: Komponenty, které NEJSOU o pacientovi. Bere se ze skutečné tabulky `ALERTS`,
#: ⛔ ne z ručního seznamu — jinak by nová infra komponenta test tiše obešla
#: (přesně ta třída chyby jako „vynucující scaffold", který porovnával dva
#: ruční seznamy).
_INFRA = set(ALERTS) - {"backup", "backup_nas", "server_backup"}
_BACKUPS = {"backup", "backup_nas", "server_backup"}


def _positions(keys):
    return {key: index for index, key in enumerate(keys)}


# ── 1) Pořadí klíčů z `evaluate_sources` ────────────────────────────────────

def test_pacient_je_pred_vsemi_infra_komponentami():
    """⭐ Jádro věci: pacient první, infra až za ním."""
    observed = evaluate_sources(_sources(patients=[
        _patient("P-000aaa", "critical", ["heartbeat_stale"]),
    ]))
    order = _positions(list(observed))
    patient_index = order[PATIENT_ALERT_PREFIX + "P-000aaa"]

    infra_present = [key for key in order if key in _INFRA]
    # Pojistka proti bezzubému testu: kdyby se infra komponenty přestaly
    # vyhodnocovat, „pacient je první" by platilo triviálně.
    assert len(infra_present) >= 5, infra_present
    for key in infra_present:
        assert patient_index < order[key], (
            f"⛔ infra poplach '{key}' stojí PŘED pacientem — "
            "mrtvý CGM alarm nesmí čekat na plný disk"
        )


def test_vsichni_pacienti_jsou_pred_infra_i_kdyz_jsou_v_poradku():
    """⛔ Ani „zdravý" pacient nesmí infra komponenty pustit dopředu.

    `observed` obsahuje i pacienty ve stavu `False` (jsou potřeba pro zotavení).
    Kdyby se řadili až za infra, byla by fronta u prvního zhoršení zase špatně.
    """
    observed = evaluate_sources(_sources(patients=[
        _patient("P-000aaa", "critical", ["heartbeat_stale"]),
        _patient("P-111bbb", "ok", []),
        _patient("P-222ccc", "degraded", ["cgm_gap_last_night"]),
    ]))
    order = _positions(list(observed))
    patient_indexes = [v for k, v in order.items() if k.startswith(PATIENT_ALERT_PREFIX)]
    infra_indexes = [v for k, v in order.items() if k in _INFRA]

    assert len(patient_indexes) == 3
    assert max(patient_indexes) < min(infra_indexes)


def test_bez_pacientu_se_poradi_infra_nemeni():
    """⛔ Regrese opačným směrem: prázdný řez pacientů nesmí infra rozhodit."""
    observed = evaluate_sources(_sources(patients=[]))
    keys = [key for key in observed if key in _INFRA]
    assert keys[0] == "backend"  # backend je první infra komponenta, jako dřív
    assert not any(key.startswith(PATIENT_ALERT_PREFIX) for key in observed)


# ── 2) Pořadí skutečně odeslaných webhooků (celý cyklus) ────────────────────

class _Client:
    def __init__(self, patients):
        self._sources = _sources(patients=patients)

    def login(self, username, password):
        return BackendCredentials("jwt", "refresh")

    def get(self, endpoint, token, *, window=None):
        return {
            "/overview": self._sources["overview"],
            "/system": self._sources["system"],
            "/models": self._sources["models"],
            "/system/ingest-health": self._sources["ingest"],
            "/model-a/status": self._sources["model_a"],
            "/model-a/shadow": self._sources["shadow"],
            "/errors/top": self._sources["errors"],
            # ⚖️ 2026-09-22: hlídač čte i kohortní souhlasy. ⛔ Bez pole
            # `sber_bez_souhlasu` = ❔ starší backend ⇒ poplach o souhlasech
            # se ⛔ nevyhlásí a pořadí fronty tím ⛔ nijak nehne.
            "/accounts-consents": _envelope(),
        }[endpoint]

    def get_patient_ops(self, token):
        return self._sources["patients"]


def _watcher(client, sent, *, backup_reader=None):
    async def sender(url, payload):
        sent.append(payload["component"])

    return HAAlertWatcher(
        client=client,
        admin_username="admin@test",
        admin_password="pw",
        webhook_url="https://ha.test/api/webhook/secret",
        dashboard_url="https://192.0.2.10:9443",
        interval_seconds=1,
        reminder_hours=3,
        sender=sender,
        now=lambda: datetime(2026, 9, 2, 3, 0, tzinfo=timezone.utc),
        backup_reader=backup_reader,
    )


def test_webhook_o_pacientovi_odchazi_jako_prvni():
    """⭐ Kontrakt měřený tam, kde na něm záleží: na skutečné frontě odeslání."""
    sent: list[str] = []
    client = _Client([_patient("P-000aaa", "critical", ["heartbeat_stale"])])
    asyncio.run(_watcher(client, sent).run_cycle())

    assert sent[0] == PATIENT_ALERT_PREFIX + "P-000aaa"
    assert len([c for c in sent if c in _INFRA]) >= 5


def test_zalohy_zustavaji_uplne_posledni():
    """⚠️ Zálohy byly poslední správně už předtím — tohle to zamyká."""
    sent: list[str] = []
    client = _Client([_patient("P-000aaa", "critical", ["heartbeat_stale"])])

    def backup_reader():
        return {
            "backup": {"state": "error"},
            "backup_nas": {"state": "error"},
            "server_backup": {"state": "error"},
        }

    asyncio.run(_watcher(client, sent, backup_reader=backup_reader).run_cycle())

    order = _positions(sent)
    patient_index = order[PATIENT_ALERT_PREFIX + "P-000aaa"]
    backup_indexes = [order[key] for key in _BACKUPS if key in order]
    infra_indexes = [v for k, v in order.items() if k in _INFRA]

    assert len(backup_indexes) == 3
    # pacient < infra < zálohy — celý zamčený řetěz na jednom místě
    assert patient_index < min(infra_indexes)
    assert max(infra_indexes) < min(backup_indexes)


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
