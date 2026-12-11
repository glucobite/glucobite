from datetime import datetime, timezone
import re

import pytest
from fastapi.testclient import TestClient

from app.api_client import ApiError, BackendCredentials, SCHEMA_VERSION
from app.config import DashboardSettings
from app.main import create_app


# ── ⭐ TEST01 (audit 2026-09-25, V1-H2): `async def` testy se ⛔ NESMÍ přeskočit ──
# Šest testů v `test_patients_ops_2026_08_31.py` (mj. „poplach jde oběma
# cestami", „deadman pinguje jen při přečteném backendu") je `async def`
# s `@pytest.mark.asyncio`. V čistém venv jen z `requirements.lock` (= CI)
# chyběl async plugin ⇒ pytest je ⛔ tiše PŘESKOČIL („6 skipped") a zelená
# sada netvrdila o poplachu nic.
# ⇒ `pytest-asyncio` je teď v `requirements.lock`; a kdyby přesto chyběl,
#    pustí je tenhle záložní háček přes `asyncio.run` — ⛔ nikdy skip.
#    CI navíc selže na jakémkoli skipu (`.github/workflows/ci.yml`).
def pytest_configure(config):
    if not config.pluginmanager.hasplugin("asyncio"):
        config.addinivalue_line(
            "markers", "asyncio: async test (bez pytest-asyncio ho pustí conftest)"
        )


@pytest.hookimpl(tryfirst=True)
def pytest_pyfunc_call(pyfuncitem):
    import asyncio
    import inspect

    if not inspect.iscoroutinefunction(pyfuncitem.obj):
        return None
    if pyfuncitem.config.pluginmanager.hasplugin("asyncio"):
        return None  # ⭐ pytest-asyncio je k dispozici ⇒ ať to udělá on
    argnames = pyfuncitem._fixtureinfo.argnames
    kwargs = {name: pyfuncitem.funcargs[name] for name in argnames}
    asyncio.run(pyfuncitem.obj(**kwargs))
    return True


def envelope(state="ok", data=None, freshness="fresh"):
    now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": now,
        "as_of": now,
        "state": state,
        "source_kind": "runtime",
        "freshness": freshness,
        "data": {} if data is None else data,
    }


def patient(label="P-aa11bb", state="ok", reasons=None, **overrides):
    """Jeden pacient v tvaru kontraktu ``patient-ops-v1``.

    ⛔ Schválně tu není jediné desetinné číslo — přesně tak, jak to backend
    posílá a jak to `api_client.get_patient_ops` vynucuje.
    """
    row = {
        "label": label,
        "state": state,
        "reasons": reasons or [],
        "cgm": {
            "last_at": "2026-08-31T05:00:00Z",
            "age_seconds": 240,
            "source": "dexcom_g7",
            "night_max_gap_seconds": 600,
            "night_coverage_pct": 97,
            "night_readings": 116,
        },
        "night_window": {
            "start": "2026-08-30T20:00:00Z",
            "end": "2026-08-31T06:00:00Z",
        },
        "heartbeat": {
            "supported": True,
            "last_at": "2026-08-31T05:02:00Z",
            "age_seconds": 120,
            "monitoring_enabled": True,
            "fgs_running": True,
            "last_cycle_fgs_at": "2026-08-31T05:02:00Z",
            "last_cycle_wm_at": "2026-08-31T04:50:00Z",
            "last_cycle_fg_at": None,
            "last_push_success_at": "2026-08-31T05:02:00Z",
            "consecutive_failures": 0,
            "last_error_code": None,
            "last_error_at": None,
            "backend_token_fault_code": None,
            "cgm_source": "dexcom",
            "cgm_source_connected": True,
        },
        "permissions": {
            "notifications": True,
            "battery_unrestricted": True,
            "exact_alarms": True,
            "dnd_policy": True,
            "dnd_bypass_active": True,
            "alarm_low_enabled": True,
            "alarm_signal_loss_enabled": True,
        },
        "watchdog": {
            "armed_for": "2026-08-31T05:45:00Z",
            "last_fired_at": None,
            "fired_count": 0,
        },
        # ⌚ `widget_version*` přibylo 2026-09-07 (migrace 0080). ⚠️ Fixtura
        # ZÁMĚRNĚ nechává `None`: většina testů nemá s widgetem co do činění
        # a `None` je pravdivý výchozí stav (hodinky se nemusely ozvat).
        # Testy, které widget řeší, si hodnoty dosadí přes `overrides`.
        "app": {
            # 🔢 31. 10. 2026 (run5 P6): dřív „1.42.0+142“ — vymyšlená, matici
            # neznámá verze; APK 1.42.0 od run5 opravdu existuje ⇒ posun na
            # 9.42.0 (zůstává neznámá, záměr fixture beze změny).
            "version": "9.42.0+142", "os": "android", "os_sdk": 36,
            "widget_version": None, "widget_version_at": None,
        },
    }
    row.update(overrides)
    return row


def patient_ops_data(patients=None, worst="ok"):
    rows = [patient()] if patients is None else patients
    counts = {}
    for row in rows:
        counts[row["state"]] = counts.get(row["state"], 0) + 1
    return {
        "contract": "patient-ops-v1",
        "patients": rows,
        "worst_state": worst,
        "counts": counts,
        "thresholds": {
            "cgm_gap_warn_seconds": 1800,
            "cgm_gap_night_critical_seconds": 10800,
            "cgm_gap_day_critical_seconds": 21600,
            "heartbeat_warn_seconds": 5400,
            "heartbeat_critical_seconds": 10800,
            "night_hours_local": [22, 8],
        },
    }


#: ⭐ 2026-09-18 — blok `anonymization`, který backend přikládá ke KAŽDÉMU
#: agregátu místo sundaného prahu k≥5 (`admin_dashboard_service.anonymization_meta`).
#: `single_subject=True` je to, podle čeho si obrazovka napíše pravdu, že
#: „medián napříč uživateli" je ve skutečnosti hodnota jednoho člověka.
_ANON_ONE = {
    "mode": "aggregate_no_identifiers_v1", "cohort_size": 1, "k_threshold": 5,
    "k_suppression": False, "below_k": True, "single_subject": True,
}
#: ⚪ Zdroj, který NIKDO nemá (kohorta 0). ⚠️ `single_subject=False`: kohorta 0
#: ⛔ není „jeden člověk", je to „žádný".
_ANON_NONE = {
    "mode": "aggregate_no_identifiers_v1", "cohort_size": 0, "k_threshold": 5,
    "k_suppression": False, "below_k": True, "single_subject": False,
}


def suppressed_k_responses():
    """Odpovědi backendu SE ZAPNUTOU k-suppression (`AGGREGATE_K_SUPPRESSION=True`).

    ⭐ PROČ TO TU ZŮSTÁVÁ, KDYŽ SE PRÁH 2026-09-18 SUNDAL: fail-closed
    vykreslení je pořád živý kód (starší backend ho posílat umí a `K_THRESHOLD`
    se dá vrátit jedním řádkem) — ⛔ a kód bez testu je kód, o kterém nevíme,
    jestli funguje. ⛔ Testy, které hlídají „pod suppression se neukáže ani
    jedno číslo", si proto tenhle tvar dosadí VÝSLOVNĚ; ⛔ už není výchozí,
    protože výchozí má být to, co backend opravdu posílá.
    """
    return {
        "/accounts-consents": envelope(
            state="suppressed",
            data={"accounts": {"total": 1}, "consents": None,
                  "reason": "cohort_below_k"},
        ),
        "/history/accounts": envelope(
            state="suppressed", data={"series": None, "reason": "cohort_below_k"}
        ),
        "/model-a/shadow-aggregate": envelope(
            state="suppressed", data={"reason": "cohort_below_k"}
        ),
        "/system/ingest-health": envelope(
            state="suppressed",
            data={
                "reason": "cohort_below_k",
                "k_threshold": 5,
                "sources": [
                    {"source_key": key, "kind": kind, "state": "suppressed",
                     "reason": "cohort_below_k", "k_threshold": 5,
                     "connected_users": None}
                    for key, kind in (
                        ("dexcom", "realtime"), ("libre", "realtime"),
                        ("garmin", "realtime"), ("oura", "daily"),
                        ("health_connect", "daily"),
                    )
                ],
            },
        ),
    }


class FakeApiClient:
    def __init__(self):
        self.audit_payloads = []
        self.audit_result = True
        self.login_error = None
        # AUD8-016 fixture stav pro obnovu access tokenu.
        self.refresh_calls = []
        self.refresh_error = None
        self.refreshed_token = "synthetic-access-value-2"
        self.valid_access_tokens = {
            "synthetic-access-value",
            "synthetic-access-value-2",
        }
        self.get_calls = []
        self.responses = {
            "/overview": envelope(data={
                "system": {},
                # ⭐ 2026-09-18 — PRÁH k≥5 SUNDÁN, MÍSTO NĚJ ANONYMIZACE.
                # ⛔ Fixtura ⛔ NESMÍ dál modelovat kontrakt, který backend
                # už neposílá (tvrdé poučení 7. 9.: „zelený test nad vymyšleným
                # tvarem dat je horší než žádný"). Tohle je tvar, který
                # `admin_dashboard_service.get_overview` posílá DNES: jeden
                # aktivní pacient, souhrny se vydávají anonymizovaně.
                # ⭐ Suppressed varianta žije v `suppressed_k_responses()` níž
                # a testy, které hlídají fail-closed vykreslení, si ji dosadí.
                "privacy": {
                    "k_threshold": 5,
                    "clinical_cards": "available",
                    "anonymization": {
                        "mode": "aggregate_no_identifiers_v1", "cohort_size": 1,
                        "k_threshold": 5, "k_suppression": False,
                        "below_k": True, "single_subject": True,
                    },
                    "real_patients": 1,
                    "review": "not_required",
                    # ⭐ T1-29 (2026-09-29): backend posílá, kolik pacientů
                    # rozhodnutí KRYJE (po potvrzení majitele 2) + potvrzení.
                    "review_limit": 2,
                    "review_confirmed_for": 2,
                    "review_confirmed_on": "2026-09-29",
                    "review_confirmed_ref": "docs/tester1/PLAN-VLN.md — Rozhodnutí majitele 29. 9. 2026, O14 A",
                },
            }),
            # 🪤 2026-09-07: `ingest` byl prázdný seznam — tvar, který backend
            # NIKDY neposílá. Sonda `/system → data.ingest` (bez k-anonymity)
            # vrací VŽDY pět řádků a právě ona měla 1.–4. 9. 2026 jako jediná
            # pravdu o výpadku Oury. Prázdný mock znamenal, že se nedalo
            # otestovat ani vykreslení, ani poplach.
            # ⭐ Tři různé stavy schválně: ok / stale / nikdy nic nedodal.
            "/system": envelope(state="stale", freshness="stale", data={
                # 🔴 2026-09-23 — CHYBĚL CELÝ ZDRAVOTNÍ BLOK, VČETNĚ
                # `alembic_version`. Fixtura posílala ⛔ JEN `ingest`, takže
                # čtyři karty nahoře na stránce Systém (🗄️ Databáze, 🧱 Migrace
                # schématu, ⏰ Plánované úlohy, 📁 Úložiště) se v KAŽDÉM testu
                # vykreslily jako ❔ `unknown` — tedy stav, který backend
                # posílá jen tehdy, když sonda spadla.
                # ⛔ Důsledek: vykreslení zdravých ani rozjetých migrací
                # ⛔ NEBYLO čím otestovat, a kdo to chtěl vidět, musel pustit
                # dohled proti ŽIVÉMU backendu nad ŽIVOU DB — tedy nechat si
                # stav vnutit tabulkou `alembic_version` na serveru.
                # ⭐ Tohle je tvar, který `admin_dashboard_service.get_system`
                # posílá DNES (`backend/services/admin_dashboard_service.py`
                # `get_system` + `_migrations_state`). Hlídá
                # `test_conftest_hermeticky_dohled_2026_09_23.py`.
                # ⚠️ `current`/`head` jsou SEZNAMY revizí (`sorted(...)`),
                # ⛔ ne řetězce — a `match` je to, podle čeho se barví.
                # ⛔ `backend: {version}` sem ZÁMĚRNĚ NEPATŘÍ: fixtura hraje
                # build starší než 1.8.0 a `test_versions_2026_09_02.py::
                # test_system_page_admits_unknown_backend_version` na tom
                # stojí — stránka musí umět přiznat „Backend svoji verzi
                # neposlal". ⭐ Kdo potřebuje verzi, dosadí si ji v testu.
                "api": {"state": "ok"},
                "database": {"state": "ok", "response_time_ms": 1.2},
                "migrations": {"state": "ok", "current": ["0080"],
                               "head": ["0080"], "match": True},
                "schedulers": {"state": "ok", "counts": {}, "items": []},
                "storage": {"state": "ok"},
                "ingest": [
                {"key": "dexcom", "kind": "realtime", "age_seconds": 300.0,
                 "state": "ok", "freshness": "fresh",
                 "last_ingest_at": "2026-09-04T05:00:00Z"},
                {"key": "oura", "kind": "daily", "age_seconds": 259200.0,
                 "state": "stale", "freshness": "stale",
                 "last_ingest_at": "2026-09-01T05:00:00Z"},
                {"key": "health_connect", "kind": "daily", "age_seconds": None,
                 "state": "not_instrumented", "freshness": "unknown",
                 "last_ingest_at": None},
                ],
            }),
            "/models": envelope(data={"models": []}),
            "/model-a/status": envelope(data={"runtime_state": "active", "serving_approved": False}),
            "/model-a/shadow": envelope(data={"attempt_count": 1}),
            # ⭐ 2026-09-18: jeden shadow uživatel už ⛔ NENÍ `suppressed` —
            # agregát se vydá a `anonymization.single_subject` říká, že
            # „medián" je ve skutečnosti hodnota jednoho člověka.
            "/model-a/shadow-aggregate": envelope(data={
                "window": "7d",
                "scope": "aggregate_across_users",
                "anonymization": {
                    "mode": "aggregate_no_identifiers_v1", "cohort_size": 1,
                    "k_threshold": 5, "k_suppression": False,
                    "below_k": True, "single_subject": True,
                },
                "active_shadow_users": 1,
                "total_attempts": 100,
                "paired_count": 80,
                "mae_mmol": {"median": 0.9, "iqr": [0.9, 0.9], "n_users": 1},
                "interval_coverage_pct": {"median": 80.0, "n_users": 1},
                "p95_latency_ms": 15.0,
                "rapid_change": {"state": "not_instrumented",
                                 "definition_version": "model-a-rapid-change-v1"},
            }),
            # 🪤 2026-09-07 — TENHLE MOCK MODELOVAL KONTRAKT, KTERÝ BACKEND
            # NEPOSÍLÁ, a proto testy neodhalily lež „připojeno None".
            # Skutečnost: suppression byla PER ZDROJ (pět řádků se `state:
            # suppressed`, `connected_users: None`) — `sources` NIKDY není
            # `None`.
            # ⭐⭐ 2026-09-18 — A TEĎ UŽ NENÍ ANI TA SUPPRESSION: práh k≥5 je
            # sundaný (rozhodnutí majitele). Karta posílá skutečné počty; zdroj,
            # který NIKDO nemá, je ⚪ `not_configured` (⛔ ne `suppressed`
            # a ⛔ ne `unknown` — trvalé ❔ nad něčím, co je v pořádku, je
            # trénink ignorovat ❔).
            # ⭐ Zelený test nad vymyšleným tvarem dat je horší než žádný —
            # projekt na to už jednou doplatil („496 řádků testů nad mrtvým
            # kódem", docs/CLAUDE-KNOWLEDGE-GOTCHAS.md). ⇒ ⛔ Nesmí tu zůstat
            # tvar, který backend přestal posílat; suppressed varianta žije
            # v `suppressed_k_responses()` níž.
            # ⚠️ Stavy schválně KORESPONDUJÍ s `/system → ingest` výš (Dexcom
            # teče, Oura tři dny mlčí) — dvě karty o tomtéž si ⛔ nesmí
            # odporovat.
            "/system/ingest-health": envelope(data={
                "k_threshold": 5,
                "anonymization": {
                    "mode": "aggregate_no_identifiers_v1", "cohort_size": 1,
                    "k_threshold": 5, "k_suppression": False,
                    "below_k": True, "single_subject": True,
                },
                "sources": [
                    {"source_key": "dexcom", "kind": "realtime", "state": "ok",
                     "anonymization": _ANON_ONE, "connected_users": 1,
                     "fresh_users": 1, "fresh_pct": 100.0,
                     "median_staleness_seconds": 300.0, "p90_staleness_seconds": 300.0,
                     "pipeline_state": "ok", "fresh_threshold_seconds": 1800},
                    # ⚪ Majitel je od 7/2026 na Dexcomu ⇒ Libre nikdo nemá.
                    {"source_key": "libre", "kind": "realtime",
                     "state": "not_configured", "connected_users": 0,
                     "pipeline_state": "not_configured", "anonymization": _ANON_NONE},
                    {"source_key": "garmin", "kind": "realtime", "state": "ok",
                     "anonymization": _ANON_ONE, "connected_users": 1,
                     "fresh_users": 1, "fresh_pct": 100.0,
                     "median_staleness_seconds": 120.0, "p90_staleness_seconds": 120.0,
                     "pipeline_state": "ok", "fresh_threshold_seconds": 10800},
                    {"source_key": "oura", "kind": "daily", "state": "ok",
                     "anonymization": _ANON_ONE, "connected_users": 1,
                     "fresh_users": 0, "fresh_pct": 0.0,
                     "median_staleness_seconds": 259200.0,
                     "p90_staleness_seconds": 259200.0,
                     "pipeline_state": "stale", "fresh_threshold_seconds": 259200},
                    {"source_key": "health_connect", "kind": "daily",
                     "state": "not_configured", "connected_users": 0,
                     "pipeline_state": "not_configured", "anonymization": _ANON_NONE},
                ],
            }),
            "/history/model-a-shadow": envelope(data={"series": []}),
            "/history/model-a-shadow-aggregate": envelope(
                data={"series": [], "definition_version": "model-a-rapid-change-v1"}
            ),
            "/history/ingest": envelope(data={"series": []}),
            # ⭐ 2026-09-18: historie i souhlasy se vydávají — jsou to POČTY
            # bez identifikátorů, ⛔ ne profil člověka.
            "/history/accounts": envelope(data={"series": [
                {"as_of": "2026-09-17", "total": 1, "active": 1, "admin": 1,
                 "consents_granted": 3, "consents_revoked": 0},
            ]}),
            "/accounts-consents": envelope(data={
                "accounts": {"total": 1, "active": 1, "inactive": 0, "admin": 1},
                "consents": [
                    {"purpose": "essential", "granted": 1, "revoked": 0, "unknown": 0},
                ],
                "consent_enforcement": "enabled",
                "anonymization": _ANON_ONE,
            }),
            # 0065: diagnostika chyb appky (agregát bez PHI). Default =
            # „zatím nic nenaměřeno" → stránka nesmí kreslit falešnou zelenou.
            "/errors/top": envelope(
                state="not_instrumented",
                freshness="unknown",
                data={"window": "7d", "total_events": 0, "total_rows": 0, "slices": {}},
            ),
            "/study/summary": envelope(
                data={
                    "accounts": {
                        "total": 0,
                        "active": 0,
                        "inactive": 0,
                        "active_last_7d": None,
                    },
                    "registrations_series": [],
                }
            ),
            # ⭐ U7-7 (15. 10. 2026): tvar `food_lookup_service.nenalezeno_prehled`
            # (POTRAVINY-OFF) — výchozí = zatím nic nenalezeno.
            "/foods/not-found": envelope(data={
                "od": "2026-10-01",
                "celkem": {"sken": 0, "hledani": 0},
                "nenalezeno_unikatnich": {"sken": 0, "hledani": 0},
                "nenalezeno_vyskytu": {"sken": 0, "hledani": 0},
                "sken": [],
                "hledani": [],
                "strop_polozek": 2000,
                "poznamka": "Jen agregát.",
            }),
        }
        # 2026-08-31: per-pacientský provozní dohled. Default = jeden zdravý
        # pacient, ať se na něm dá testovat, že se stavy nesplétají.
        self.patient_ops = envelope(data=patient_ops_data())
        self.study_invites = envelope(data={
            "invites": [{
                "note": "P01",
                "status": "unused",
                "used_at": None,
                "expires_at": "2026-08-23T12:00:00Z",
                "created_at": "2026-07-24T12:00:00Z",
            }],
            "counts": {"issued": 1, "used": 0, "unused": 1, "expired": 0},
        })

    def login(self, email, password):
        if self.login_error:
            raise ApiError(self.login_error)
        if (email, password) != ("admin@example.test", "fixture-only"):
            raise ApiError("unauthenticated", 401)
        return BackendCredentials("synthetic-access-value", "synthetic-refresh-value")

    def refresh(self, refresh_cookie):
        # AUD8-016: dashboard si po ~45 min vymeni access token pres refresh cookie.
        self.refresh_calls.append(refresh_cookie)
        if self.refresh_error:
            raise ApiError(self.refresh_error)
        return self.refreshed_token

    def get(self, endpoint, access_token, *, window=None):
        assert access_token in self.valid_access_tokens
        if endpoint.startswith("/history/") or endpoint in {"/model-a/shadow", "/errors/top"}:
            assert window in {"7d", "30d", "60d", "90d"}
        self.get_calls.append((endpoint, window))
        return self.responses[endpoint]

    def audit(self, access_token, *, action, section, occurred_at):
        assert access_token in self.valid_access_tokens
        self.audit_payloads.append({"action": action, "section": section, "occurred_at": occurred_at})
        return self.audit_result

    def get_study_invites(self, access_token):
        assert access_token in self.valid_access_tokens
        self.get_calls.append(("/api/v1/auth/study/invites", None))
        return self.study_invites

    def get_study_summary(self, access_token):
        assert access_token in self.valid_access_tokens
        self.get_calls.append(("/study/summary", None))
        return self.responses["/study/summary"]

    def get_foods_not_found(self, access_token, top=20):
        """U7-7: stránka „Potraviny: co lidé nenajdou"."""
        assert access_token in self.valid_access_tokens
        self.get_calls.append(("/foods/not-found", top))
        return self.responses["/foods/not-found"]

    def get_patient_ops(self, access_token):
        assert access_token in self.valid_access_tokens
        self.get_calls.append(("/patients/ops", None))
        return self.patient_ops


@pytest.fixture
def fake_api():
    return FakeApiClient()


@pytest.fixture
def client(fake_api):
    # 🧩 U14 / F9 (18. 10. 2026): sdílený klient = PRODUKCE majitele, tedy
    # i s konfigurací, kterou produkce dostává v `deploy/redeploy.sh`
    # (potvrzení soukromí, IP allowlist). Čistý self-host bez ní hlídá
    # `test_u14_dohled_konfigurace_2026_10_18.py`.
    settings = DashboardSettings(
        allowed_hosts=("testserver",),
        allowed_origins=("https://testserver",),
        privacy_review_confirmed=True,
        ip_allowlist="lan_vpn",
        # 🔒 RUN9d: produkce majitele má kartu „Kopie záloh na NAS“.
        nas_copy_card=True,
    )
    with TestClient(
        create_app(api_client=fake_api, settings=settings), base_url="https://testserver"
    ) as test_client:
        yield test_client


@pytest.fixture
def admin_client(client):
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


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
