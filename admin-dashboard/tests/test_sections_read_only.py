import ast
import logging
from pathlib import Path

from tests.conftest import suppressed_k_responses


SECTIONS = {
    "/": "Provoz na jedné obrazovce",
    "/system": "Health, migrace a plánované úlohy",
    "/models": "Lifecycle a runtime",
    "/errors": "Co se nejčastěji rozbíjí",
    "/accounts-consents": "Pouze kohortní počty",
    "/study": "Provozní metadata náboru",
    # 2026-08-31: per-pacientský provozní dohled („fungovaly mu v noci alarmy?")
    # RUN9c: obecně a vykaně (dřív „…si výpadku všimne majitel sám")
    "/patients": "U vlastní aplikace si výpadku všimnete sami",
    "/provenance": "Stav a časová relevance",
}


def test_all_sections_render_state_aware(admin_client):
    for path, heading in SECTIONS.items():
        response = admin_client.get(path)
        assert response.status_code == 200
        assert heading in response.text
        assert "SERVER-SIDE API" in response.text


def test_privacy_suppression_has_no_consent_values(admin_client, fake_api):
    """⛔ Když backend souhlasy NEVYDÁ, ⛔ nesmí se objevit ani jedno číslo.

    ⚠️ 2026-09-18: tenhle stav už ⛔ není výchozí (práh k≥5 sundán —
    `AGGREGATE_K_SUPPRESSION`), ⭐ ale fail-closed vykreslení zůstává živým
    kódem ⇒ test taky. ⛔ Co hlídá, se ⛔ nezměnilo: pod suppression ⛔ žádná
    hodnota, ⛔ žádná dopočítaná nula.
    """
    fake_api.responses.update(suppressed_k_responses())
    response = admin_client.get("/accounts-consents")
    assert "Skryto kvůli soukromí" in response.text
    assert "Backend souhlasy nevydal" in response.text
    assert "cohort_below_k" in response.text
    assert "granted" not in response.text
    assert "revoked" not in response.text


def test_prah_sundan_souhlasy_se_vydaji_a_rikaji_ze_je_uzivatel_jeden(admin_client):
    """⭐⭐ 2026-09-18 — DRUHÁ POLOVINA: bez suppression se souhlasy VYDAJÍ.

    ⭐ To je celý smysl rozhodnutí: dohled musí umět ukázat, že enforcement
    souhlasů funguje. ⛔ A zároveň ⛔ nesmí u toho lhát — při jednom aktivním
    účtu ⛔ neznamená „kolik lidí" kohortu, ale majitele.
    """
    response = admin_client.get("/accounts-consents")
    assert "udělené 1 · odvolané 0" in response.text
    assert "Aktivní účet je dnes JEDEN" in response.text
    # ⛔ Žádný identifikátor se na stránku nedostane (fail-closed síto
    # `api_client._assert_aggregate_anonymous`).
    assert "@" not in response.text.split("<body")[-1].replace("&#64;", "")


def test_stale_system_never_renders_as_ok(admin_client):
    response = admin_client.get("/system")
    assert "⏳ Zastaralé" in response.text
    assert "state · stale" in response.text
    assert "state · ok" not in response.text


def test_system_renders_aggregated_ingest_health(admin_client, fake_api):
    fake_api.responses["/system/ingest-health"] = {
        **fake_api.responses["/system/ingest-health"],
        "state": "ok",
        "data": {"sources": [{
            "source_key": "dexcom", "kind": "cgm", "state": "ok",
            "connected_users": 8, "fresh_users": 7, "fresh_pct": 87.5,
            "median_staleness_seconds": 300, "p90_staleness_seconds": 900,
            "pipeline_state": "ok", "fresh_threshold_seconds": 1800,
        }]},
    }
    response = admin_client.get("/system")
    assert response.status_code == 200
    assert "Dexcom" in response.text
    assert "připojeno 8 · čerstvých 87.5 % · medián 300 s" in response.text
    assert "sources[dexcom]" in response.text


def test_pages_offer_cache_safe_manual_refresh(admin_client):
    response = admin_client.get("/models")
    assert response.status_code == 200
    assert 'href="/models"' in response.text
    assert "Obnovit" in response.text
    assert response.headers["cache-control"] == "no-store"


def test_footer_reports_active_ip_allowlist(admin_client):
    response = admin_client.get("/")
    assert "IP allowlist: aktivní · LAN + VPN" in response.text
    assert "deployment hardening TBD" not in response.text


def test_friendly_metric_keeps_code_and_accessible_help(admin_client, fake_api):
    fake_api.responses["/model-a/shadow-aggregate"] = {
        **fake_api.responses["/model-a/shadow-aggregate"],
        "state": "ok",
        "data": {
            "active_shadow_users": 7,
            "total_attempts": 42,
            "paired_count": 31,
            "mae_mmol": {"median": 0.7, "iqr": [0.6, 0.8], "n_users": 7},
            "interval_coverage_pct": {"median": 80.0, "n_users": 7},
            "p95_latency_ms": 12.0,
        },
    }
    response = admin_client.get("/")
    assert "📏 Medián chyby" in response.text
    assert "mae_mmol.median" in response.text
    assert "0.7 mmol/L" in response.text
    assert 'aria-label="Vysvětlení metriky 📏 Medián chyby"' in response.text
    assert "Rozkliknout detail Modelu A" in response.text
    assert "Rapid-change zatím nemá otagované řádky" in response.text
    assert "rapid_change" in response.text


def test_model_a_detail_renders_rapid_aggregate_when_backend_supplies_it(admin_client, fake_api):
    fake_api.responses["/model-a/shadow-aggregate"] = {
        **fake_api.responses["/model-a/shadow-aggregate"],
        "state": "ok",
        "data": {
            "active_shadow_users": 9,
            "total_attempts": 100,
            "paired_count": 80,
            "mae_mmol": {"median": 0.9, "iqr": [0.8, 1.0], "n_users": 9},
            "interval_coverage_pct": {"median": 80.0, "n_users": 9},
            "p95_latency_ms": 15.0,
            "rapid_change": {
                "state": "ok",
                "mae_mmol": {"median": 0.6, "iqr": [0.5, 0.7], "n_users": 7},
                "interval_coverage_pct": {"median": 84.0, "iqr": [80.0, 87.0], "n_users": 7},
                "latency_ms": {"p50": 8.2, "p95": 17.9, "n": 180},
                "definition_version": "model-a-rapid-change-v1",
            },
        },
    }
    response = admin_client.get("/")
    assert "⚡ Rapid MAE — medián" in response.text
    assert "rapid_change.mae_mmol.median" in response.text
    assert "0.6 mmol/L" in response.text
    assert "Rapid-change zatím nemá otagované řádky" not in response.text


def test_model_a_detail_respects_nested_rapid_suppression(admin_client, fake_api):
    fake_api.responses["/model-a/shadow-aggregate"] = {
        **fake_api.responses["/model-a/shadow-aggregate"],
        "state": "ok",
        "data": {
            "active_shadow_users": 9,
            "total_attempts": 100,
            "paired_count": 80,
            "mae_mmol": {"median": 0.9, "iqr": 0.2, "n_users": 9},
            "interval_coverage_pct": {"median": 80.0, "n_users": 9},
            "p95_latency_ms": 15.0,
            "rapid_change": {"state": "suppressed", "reason": "cohort_below_k"},
        },
    }
    response = admin_client.get("/")
    # ⚠️ 2026-09-18 se změnil jen TEXT (suppressed už ⛔ není provozní záměr,
    # je to zbytek po sundaném prahu). ⛔ Co test hlídá, zůstává: vnořená
    # suppression ⛔ nesmí propustit ani jedno číslo.
    assert "Backend rapid-change řez nevydal" in response.text
    assert "rapid_change.mae_mmol.median" not in response.text


def test_aggregate_rapid_history_renders_only_backend_series(admin_client, fake_api):
    fake_api.responses["/history/model-a-shadow-aggregate"] = {
        **fake_api.responses["/history/model-a-shadow-aggregate"],
        "data": {
            "definition_version": "model-a-rapid-change-v1",
            "series": [{
                "as_of": "2026-07-23T23:59:59Z",
                "overall": {
                    "state": "ok",
                    "mae_mmol": {"median": 0.9, "iqr": [0.8, 1.0], "n_users": 7},
                    "interval_coverage_pct": {"median": 80.0, "iqr": [76, 84], "n_users": 7},
                    "latency_ms": {"p50": 8, "p95": 18, "n": 100},
                },
                "rapid_change": {
                    "state": "ok",
                    "mae_mmol": {"median": 0.6, "iqr": [0.5, 0.7], "n_users": 6},
                    "interval_coverage_pct": {"median": 83.0, "iqr": [79, 86], "n_users": 6},
                    "latency_ms": {"p50": 8, "p95": 17, "n": 30},
                },
            }],
        },
    }
    response = admin_client.get("/")
    assert 'id="shadow-aggregate-history-data"' in response.text
    assert 'id="rapid-mae-chart"' in response.text
    assert 'id="rapid-coverage-chart"' in response.text
    assert 'id="rapid-latency-chart"' in response.text
    assert "model-a-rapid-change-v1" in response.text


def test_rapid_chart_code_turns_nested_suppression_into_gap():
    script = (Path(__file__).parents[1] / "app" / "static" / "charts.js").read_text()
    assert 'point[slice].state !== "ok"' in script
    assert 'return null' in script
    assert '["mae_mmol", "iqr", 0]' in script
    assert '["mae_mmol", "iqr", 1]' in script


def test_multiuser_sections_fail_closed_under_k_threshold(admin_client, fake_api):
    """⛔ Se ZAPNUTOU suppression ⛔ nesmí z multiuser řezů vypadnout číslo.

    ⚠️ 2026-09-18: suppression už ⛔ není výchozí (práh sundán), takže si ji
    test dosadí sám. ⛔ Kontrakt testu se ⛔ nemění — mění se jen to, odkud se
    ten stav bere, a copy (viz `test_dohled_nelze_lhat_zelene_2026_09_07`).
    """
    fake_api.responses.update(suppressed_k_responses())
    overview = admin_client.get("/")
    system = admin_client.get("/system")
    assert "Backend shadow agregát nevydal" in overview.text
    assert "active_shadow_users" not in overview.text
    assert "Neukazujeme to — připojených účtů je míň než 5" in system.text
    assert "AGGREGATE_K_SUPPRESSION" in system.text
    assert "připojeno None" not in system.text


def test_prague_time_and_auto_refresh_are_external_and_accessible(admin_client):
    response = admin_client.get("/provenance")
    assert 'class="js-prague-time"' in response.text
    assert "Europe/Prague" in response.text
    assert 'id="auto-refresh-toggle"' in response.text
    assert '/static/dashboard.js' in response.text
    script = (Path(__file__).parents[1] / "app" / "static" / "dashboard.js").read_text()
    assert 'timeZone: zone' in script
    assert 'window.location.reload(), DASHBOARD_POLICY.autoRefreshMs' in script


def test_status_codes_have_friendly_badges(admin_client):
    response = admin_client.get("/system")
    assert 'class="status-badge state-stale"' in response.text
    assert 'aria-label="Stav: Zastaralé"' in response.text


def test_model_cards_use_real_contract_fields_and_friendly_labels(admin_client, fake_api):
    fake_api.responses["/models"]["data"]["models"] = [
        {
            "model_key": "A",
            "gate": "M4",
            "verdict": None,
            "deployment": "active",
            "serving_approved": False,
            "model_id": "model-a-shadow",
            "contract_version": "model-a-v1",
            "source": {"hash_verified": True},
        }
    ]
    response = admin_client.get("/models")
    assert "🤖 Model A" in response.text
    assert "model_key · A" in response.text
    assert "🚦 Brána vývoje" in response.text
    assert "source.hash_verified" in response.text


def test_overview_renders_account_friendly_names_and_privacy_code(admin_client, fake_api):
    """⭐ Friendly název + kódové pole u každé karty (diagnostika).

    ⚠️ 2026-09-18: karta „🔒 Práh soukromí" (`privacy.k_threshold`) zmizela —
    ⛔ práh už nic neschovává, takže by jeho vypsání ⛔ tvrdilo nepravdu.
    ⭐ Nahradily ji dvě karty, které říkají, co dnes platí: JAK jsou souhrny
    chráněné a KOLIK je skutečných pacientů (na tom číslu stojí celé
    rozhodnutí — viz `test_privacy_review_*` níž).
    """
    fake_api.responses["/overview"]["data"].update(
        {
            "accounts": {"total": 6, "active": 5, "inactive": 1, "admin": 1},
            "privacy": {
                "k_threshold": 5, "clinical_cards": "available",
                "anonymization": {"mode": "aggregate_no_identifiers_v1",
                                  "cohort_size": 5, "k_threshold": 5,
                                  "k_suppression": False, "below_k": False,
                                  "single_subject": False},
                "real_patients": 1, "review": "not_required", "review_limit": 1,
            },
        }
    )
    response = admin_client.get("/")
    assert "👥 Uživatelé celkem" in response.text
    assert "accounts.total" in response.text
    assert "🔒 Ochrana souhrnů" in response.text
    assert "privacy.anonymization.mode" in response.text
    assert "🎭 anonymizace (práh sundán)" in response.text
    assert "privacy.real_patients" in response.text


def test_history_window_switch_and_real_series_render(admin_client, fake_api):
    fake_api.responses["/history/model-a-shadow"] = {
        **fake_api.responses["/history/model-a-shadow"],
        "data": {"series": [{"as_of": "2026-07-18", "attempt_count": 5}]},
    }
    response = admin_client.get("/?window=30d")
    assert response.status_code == 200
    assert 'href="/?window=30d" aria-current="page"' in response.text
    assert 'id="shadow-history-data"' in response.text
    assert '"attempt_count": 5' in response.text


def test_suppressed_account_history_never_emits_chart_data(admin_client, fake_api):
    """⛔ Suppressed historie ⛔ nesmí vypustit datový JSON pro graf.

    ⚠️ 2026-09-18: stav si test dosazuje sám (práh sundán), ⛔ guard beze změny.
    """
    fake_api.responses.update(suppressed_k_responses())
    response = admin_client.get("/accounts-consents")
    assert "Backend historii nevydal" in response.text
    assert "history/accounts · cohort_below_k" in response.text
    assert 'id="accounts-history-data"' not in response.text


def test_chart_code_preserves_missing_days_as_null():
    script = (Path(__file__).parents[1] / "app" / "static" / "charts.js").read_text()
    assert "byDay.has(day) ? byDay.get(day) : null" in script
    assert "spanGaps: false" in script


def test_p2_delta_panels_preserve_semantic_directions(admin_client, fake_api):
    fake_api.responses["/history/model-a-shadow"]["data"] = {
        "series": [{"as_of": "2026-07-01", "mae_mmol": 1.0}]
    }
    response = admin_client.get("/?window=7d")
    assert 'data-trend-key="mae_mmol" data-trend-better="lower"' in response.text
    assert 'data-trend-key="availability_pct" data-trend-better="higher"' in response.text
    assert "nedostatek předchozího okna" in response.text


def test_p2_alert_policy_is_centralized_and_platform_strip_exists(admin_client):
    response = admin_client.get("/models")
    assert 'id="platform-status"' in response.text
    assert 'id="dashboard-policy"' in response.text
    assert 'data-alert-label="Model A runtime"' in response.text
    script = (Path(__file__).parents[1] / "app" / "static" / "dashboard.js").read_text()
    assert script.count("const DASHBOARD_POLICY") == 1
    assert "criticalStates: new Set(rawPolicy.criticalStates)" in script
    assert "pairedWindowCriticalMax: rawPolicy.pairedWindowCriticalMax" in script
    assert "shadowStallCycles: rawPolicy.shadowStallCycles" in script
    assert "platform.replaceChildren" in script


def test_30d_delta_uses_deployed_60d_comparison(admin_client, fake_api):
    response = admin_client.get("/?window=30d")
    assert 'data-delta-window="30d"' in response.text
    assert 'data-delta-days="30"' in response.text
    assert ("/history/model-a-shadow", "60d") in fake_api.get_calls
    script = (Path(__file__).parents[1] / "app" / "static" / "dashboard.js").read_text()
    assert "![7, 30].includes(days)" in script
    assert "metricDelta(source, item.dataset.trendKey, mode, days)" in script


def test_90d_window_is_available_without_fabricated_90d_delta(admin_client, fake_api):
    response = admin_client.get("/?window=90d")
    assert response.status_code == 200
    assert 'href="/?window=90d" aria-current="page"' in response.text
    assert 'data-delta-window="90d" data-delta-days="0"' in response.text
    assert ("/history/model-a-shadow", "90d") in fake_api.get_calls
    assert ("/history/model-a-shadow-aggregate", "90d") in fake_api.get_calls


def test_system_and_accounts_offer_90d_history_and_use_60d_comparison(admin_client, fake_api):
    assert 'href="/system?window=90d"' in admin_client.get("/system").text
    assert 'href="/accounts-consents?window=90d"' in admin_client.get("/accounts-consents").text
    assert ("/history/ingest", "60d") in fake_api.get_calls
    assert ("/history/accounts", "60d") in fake_api.get_calls


def test_audit_failure_warns_once_without_interrupting_render(admin_client, fake_api, caplog):
    fake_api.audit_result = False
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="glucobite.admin_dashboard"):
        response = admin_client.get("/models")
    assert response.status_code == 200
    warnings = [r.getMessage() for r in caplog.records if "audit_delivery_failed" in r.getMessage()]
    assert warnings == ["admin_dashboard.audit_delivery_failed action=admin_dashboard.view section=models"]
    forbidden = ("synthetic-access-value", "synthetic-refresh-value", "fixture-only")
    assert not any(value in warnings[0] for value in forbidden)
    fake_api.audit_result = True
    caplog.clear()
    with caplog.at_level(logging.WARNING, logger="glucobite.admin_dashboard"):
        assert admin_client.get("/models").status_code == 200
    assert not [r for r in caplog.records if "audit_delivery_failed" in r.getMessage()]


def test_only_login_and_logout_are_local_post_routes(fake_api):
    from app.main import create_app

    paths = {r.path for r in create_app(api_client=fake_api).routes if "POST" in getattr(r, "methods", set())}
    assert paths == {"/login", "/logout"}


def test_app_has_no_database_client_imports():
    app_root = Path(__file__).parents[1] / "app"
    forbidden = {"sqlalchemy", "asyncpg", "psycopg", "sqlite3"}
    found = set()
    for source in app_root.glob("*.py"):
        tree = ast.parse(source.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                found.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                found.add(node.module.split(".")[0])
    assert not (found & forbidden)


def test_templates_have_no_production_controls():
    templates = Path(__file__).parents[1] / "app" / "templates"
    combined = "\n".join(path.read_text(encoding="utf-8") for path in templates.glob("*.html"))
    forbidden = ("retrain", "kill-switch", "activate model", "delete user")
    assert not any(term in combined.lower() for term in forbidden)


def test_p3_export_is_client_side_and_uses_only_rendered_chart_values(admin_client):
    response = admin_client.get("/")
    assert 'id="export-view-csv"' in response.text
    script = (Path(__file__).parents[1] / "app" / "static" / "charts.js").read_text()
    assert "exportableCharts" in script
    assert "chart.data.datasets" in script
    assert "typeof value === \"number\" && Number.isFinite(value)" in script
    assert "toBase64Image" in script
    assert "innerHTML" not in script


def test_p3_suppressed_views_do_not_emit_exportable_series(admin_client, fake_api):
    """⛔ Ze suppressed pohledu ⛔ nesmí jít nic exportovat (ani canvas, ani JSON).

    ⚠️ 2026-09-18: stav si test dosazuje sám (práh sundán), ⛔ guard beze změny.
    """
    fake_api.responses.update(suppressed_k_responses())
    response = admin_client.get("/accounts-consents")
    assert "Backend historii nevydal" in response.text
    assert 'id="accounts-history-data"' not in response.text
    assert 'id="accounts-history-chart"' not in response.text


def test_p3_personalization_placeholder_auto_activates_from_contract(admin_client, fake_api):
    fake_api.responses["/overview"]["data"]["instrumentation"] = {
        "readiness": True,
        "per_user_models": 7,
        "training_queue": 0,
    }
    response = admin_client.get("/")
    assert "Roadmapa K8" in response.text
    assert "aktivní — data jsou dostupná" in response.text
    assert "7 aktivních" in response.text
    assert "zatím neaktivní — rozsvítí se s daty" in response.text


def test_p3_mobile_and_accessibility_hooks_are_present(admin_client):
    response = admin_client.get("/")
    assert 'id="export-status" class="sr-only" role="status" aria-live="polite"' in response.text
    template = (Path(__file__).parents[1] / "app" / "templates" / "overview.html").read_text()
    assert 'aria-label="Rozbalit detail Modelu A"' in template
    styles = (Path(__file__).parents[1] / "app" / "static" / "styles.css").read_text()
    assert "@media (max-width: 520px)" in styles
    assert "@media (prefers-reduced-motion: reduce)" in styles
    assert "focus-visible" in styles


def test_study_invite_overview_is_read_only_and_contains_no_code_material(admin_client, fake_api):
    response = admin_client.get("/study")
    assert response.status_code == 200
    assert "🎟️ Přehled zvacích kódů" in response.text
    assert "P01" in response.text
    assert "● Nepoužitý" in response.text
    assert "study.invites.issued" in response.text
    assert "plaintext ani hash" in response.text
    assert "must-never-reach-browser" not in response.text
    assert "code_hash" not in response.text
    assert ("/api/v1/auth/study/invites", None) in fake_api.get_calls


def test_study_note_is_html_escaped(admin_client, fake_api):
    fake_api.study_invites["data"]["invites"][0]["note"] = "<script>patient-marker</script>"
    response = admin_client.get("/study")
    assert "&lt;script&gt;patient-marker&lt;/script&gt;" in response.text
    assert "<script>patient-marker</script>" not in response.text


def test_study_summary_contract_renders_aggregates_progress_and_timeline(admin_client, fake_api):
    fake_api.responses["/study/summary"] = {
        **fake_api.responses["/study/summary"],
        "state": "ok",
        "data": {
            "accounts": {"total": 8, "active": 7, "inactive": 1, "active_last_7d": 6},
            "registrations_series": [
                {"as_of": "2026-07-23", "registered_count": 3, "cumulative_count": 5},
                {"as_of": "2026-07-24", "registered_count": 3, "cumulative_count": 8},
            ],
        },
    }
    response = admin_client.get("/study")
    assert "8 z 15 zapojeno" in response.text
    assert "study.accounts.active_last_7d" in response.text
    assert 'id="study-recruitment-chart"' in response.text
    assert 'id="study-recruitment-data"' in response.text
    assert "patient@example" not in response.text


def test_study_empty_summary_is_honest_and_does_not_fabricate_chart(admin_client):
    response = admin_client.get("/study")
    assert "0 z 15 zapojeno" in response.text
    assert "Timeline zatím nemá body" in response.text
    assert "study.accounts.active_last_7d" in response.text
    assert "nejde o nulu" in response.text
    assert 'id="study-recruitment-data"' not in response.text


def test_study_unknown_summary_fails_closed_without_metrics_or_chart(admin_client, fake_api):
    fake_api.responses["/study/summary"] = {
        **fake_api.responses["/study/summary"],
        "state": "unknown",
        "data": None,
        "error_code": "backend_failure",
    }
    response = admin_client.get("/study")
    assert "Analýza studie je dočasně nedostupná" in response.text
    assert "fail-closed nezobrazuje žádná čísla ani graf" in response.text
    assert "study.accounts.total" not in response.text
    assert 'id="study-recruitment-data"' not in response.text


def test_study_guide_is_static_copy_friendly_and_has_no_write_route(admin_client):
    response = admin_client.get("/study")
    assert response.text.count('class="secondary-button copy-command"') == 2
    assert 'data-copy-target="study-login-command"' in response.text
    assert 'data-copy-target="study-invite-command"' in response.text
    assert "&lt;admin-email&gt;" in response.text
    assert "&lt;heslo&gt;" in response.text
    assert "Kód se zobrazí jen jednou" in response.text
    script = (Path(__file__).parents[1] / "app" / "static" / "dashboard.js").read_text()
    assert "navigator.clipboard.writeText(target.textContent)" in script
    assert "innerHTML" not in script


def test_study_chart_uses_only_aggregate_series():
    script = (Path(__file__).parents[1] / "app" / "static" / "charts.js").read_text()
    assert 'read("study-recruitment-data")' in script
    assert '"registered_count"' in script
    assert '"cumulative_count"' in script
    assert "email" not in script


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................


def test_errors_section_shows_top_groups_without_free_text(admin_client, fake_api):
    """0065: dohled ukaze technicke skupiny chyb — a nic jineho.

    Kontrola dvou veci najednou: (1) agregat se vykresli, (2) na strance neni
    nic, co by mohlo byt PHI nebo volny text (backend ho neposila a sablona ho
    nema kam vzit)."""
    fake_api.responses["/errors/top"] = {
        **fake_api.responses["/errors/top"],
        "state": "ok",
        "freshness": "fresh",
        "data": {
            "window": "7d",
            "scope": "aggregate_across_users",
            "total_events": 42,
            "total_rows": 17,
            "slices": {
                "kind": [{"key": "DioException.badResponse", "rows": 9, "events": 30,
                          "last_seen": "2026-08-03T10:00:00Z"}],
                "endpoint": [{"key": "/api/v1/insulin/doses/", "rows": 9, "events": 30,
                              "last_seen": "2026-08-03T10:00:00Z"}],
                "screen": [{"key": "bolus_calculator", "rows": 4, "events": 6,
                            "last_seen": "2026-08-03T09:00:00Z"}],
                "version": [{"key": "1.0.0+1", "rows": 17, "events": 42,
                             "last_seen": "2026-08-03T10:00:00Z"}],
            },
        },
    }
    response = admin_client.get("/errors")
    assert response.status_code == 200
    assert "DioException.badResponse" in response.text
    assert "/api/v1/insulin/doses/" in response.text
    assert "bolus_calculator" in response.text
    # Zadny volny text / stack / user id se do dohledu nedostane.
    assert "stack" not in response.text.lower()
    assert "user_id" not in response.text


def test_errors_section_shows_device_and_os_slices(admin_client, fake_api):
    """0067: rezy podle ZARIZENI a VERZE SYSTEMU.

    Kvuli nim kontext zarizeni vznikl — „pada to jen na Samsungu?" a „rozbilo
    se to od Androidu 15?". Zaroven kontrola, ze se do dohledu dostane jen
    KATEGORICKY udaj (model, vyrobce), ne identifikator kusu."""
    fake_api.responses["/errors/top"] = {
        **fake_api.responses["/errors/top"],
        "state": "ok",
        "freshness": "fresh",
        "data": {
            "window": "7d",
            "scope": "aggregate_across_users",
            "total_events": 12,
            "total_rows": 5,
            "slices": {
                "kind": [{"key": "fgs_service_died", "rows": 5, "events": 12,
                          "last_seen": "2026-08-03T03:00:00Z",
                          "device_variants": 2}],
                "device": [{"key": "samsung SM-S911B", "rows": 4, "events": 10,
                            "last_seen": "2026-08-03T03:00:00Z",
                            "device_variants": 1}],
                "manufacturer": [{"key": "samsung", "rows": 4, "events": 10,
                                  "last_seen": "2026-08-03T03:00:00Z",
                                  "device_variants": 1}],
                "os": [{"key": "Android 15 (SDK 35)", "rows": 5, "events": 12,
                        "last_seen": "2026-08-03T03:00:00Z",
                        "device_variants": 2}],
            },
        },
    }
    response = admin_client.get("/errors")
    assert response.status_code == 200
    assert "samsung SM-S911B" in response.text
    assert "Android 15 (SDK 35)" in response.text
    # Chybejici rezy (starsi backend) se vykresli jako prazdno, ne jako pad.
    assert "Zadna data v tomto rezu" in response.text or "Žádná data v tomto řezu" in response.text


def test_errors_section_empty_is_not_rendered_as_ok(admin_client):
    """Prazdna tabulka (nikdo nedal souhlas) NENI zelena — pozitivni detekce."""
    response = admin_client.get("/errors")
    assert response.status_code == 200
    assert "Za období nedorazil ani jeden záznam" in response.text
    assert "state · not_instrumented" in response.text
    # Zadny status badge nesmi rict "V poradku" — prazdno se nekresli jako OK.
    assert 'aria-label="Stav: V pořádku"' not in response.text
