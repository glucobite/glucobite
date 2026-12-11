from datetime import datetime, timedelta, timezone
from email.message import Message
import json

import pytest

from app.api_client import ApiError, DashboardApiClient, SCHEMA_VERSION, TransportResponse


def envelope(*, state="ok", freshness="fresh", data=None, as_of=None):
    now = datetime.now(timezone.utc)
    stamp = (as_of or now).isoformat().replace("+00:00", "Z")
    return {
        "schema_version": SCHEMA_VERSION,
        "generated_at": stamp,
        "as_of": stamp,
        "state": state,
        "source_kind": "runtime",
        "freshness": freshness,
        "data": {} if data is None else data,
    }


class QueueTransport:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def request(self, method, url, *, headers, body, timeout):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": body, "timeout": timeout})
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def response(status, body=None, cookies=()):
    headers = Message()
    for value in cookies:
        headers.add_header("Set-Cookie", value)
    payload = b"" if body is None else json.dumps(body).encode()
    return TransportResponse(status, headers, payload)


def client_with(transport):
    return DashboardApiClient(base_url="https://backend.test", service_key="synthetic-service", transport=transport)


def test_login_contract_and_refresh_cookie_stay_in_server_result():
    transport = QueueTransport([response(200, {"access_token": "synthetic-jwt", "token_type": "bearer"}, ["refresh_token=synthetic-refresh; HttpOnly; Secure"])])
    credentials = client_with(transport).login("admin@example.test", "fixture-only")
    assert credentials.access_token == "synthetic-jwt"
    assert credentials.refresh_cookie == "synthetic-refresh"
    assert set(json.loads(transport.calls[0]["body"])) == {"email", "password"}


def test_login_missing_refresh_cookie_is_contract_mismatch():
    transport = QueueTransport([response(200, {"access_token": "synthetic-jwt", "token_type": "bearer"})])
    with pytest.raises(ApiError, match="login_contract_mismatch"):
        client_with(transport).login("admin@example.test", "fixture-only")


@pytest.mark.parametrize("code", ["timeout", "source_unavailable", "rate_limited"])
def test_transport_errors_fail_closed_without_detail(code):
    result = client_with(QueueTransport([ApiError(code)])).get("/overview", "synthetic-jwt")
    assert result["state"] == "unknown" and result["data"] is None and result["error_code"] == code


def test_schema_mismatch_fails_closed():
    payload = envelope(); payload["schema_version"] = "unexpected"
    result = client_with(QueueTransport([response(200, payload)])).get("/overview", "synthetic-jwt")
    assert result["state"] == "unknown" and result["error_code"] == "schema_mismatch"


def test_old_data_is_stale_not_ok():
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    result = client_with(QueueTransport([response(200, envelope(as_of=old))])).get("/overview", "synthetic-jwt")
    assert result["state"] == "stale" and result["freshness"] == "stale"


def test_suppressed_state_survives_staleness_and_has_no_data_inference():
    old = datetime.now(timezone.utc) - timedelta(hours=2)
    result = client_with(QueueTransport([response(200, envelope(state="suppressed", data=None, as_of=old))])).get("/accounts-consents", "synthetic-jwt")
    assert result["state"] == "suppressed" and result["freshness"] == "stale"


def test_shadow_window_is_allowlisted():
    with pytest.raises(ApiError, match="invalid_window"):
        client_with(QueueTransport([])).get("/model-a/shadow", "synthetic-jwt", window="1h")


def test_history_query_is_allowlisted_and_model_history_forces_day_bucket():
    transport = QueueTransport([response(200, envelope(data={"series": []}))])
    result = client_with(transport).get("/history/model-a-shadow", "synthetic-jwt", window="30d")
    assert result["state"] == "ok"
    assert transport.calls[0]["url"].endswith("/history/model-a-shadow?window=30d&bucket=day")


def test_aggregate_history_forces_day_bucket():
    transport = QueueTransport([response(200, envelope(data={"series": []}))])
    result = client_with(transport).get(
        "/history/model-a-shadow-aggregate", "synthetic-jwt", window="7d"
    )
    assert result["state"] == "ok"
    assert transport.calls[0]["url"].endswith(
        "/history/model-a-shadow-aggregate?window=7d&bucket=day"
    )


@pytest.mark.parametrize("window", ["60d", "90d"])
def test_deployed_long_history_windows_are_allowlisted(window):
    transport = QueueTransport([response(200, envelope(data={"series": []}))])
    result = client_with(transport).get("/history/ingest", "synthetic-jwt", window=window)
    assert result["state"] == "ok"
    assert transport.calls[0]["url"].endswith(f"/history/ingest?window={window}")


def test_long_windows_remain_forbidden_on_snapshot_endpoints():
    transport = QueueTransport([])
    with pytest.raises(ApiError, match="invalid_window"):
        client_with(transport).get("/model-a/shadow", "synthetic-jwt", window="90d")
    assert transport.calls == []


def test_history_rejects_unknown_window_without_request():
    transport = QueueTransport([])
    with pytest.raises(ApiError, match="invalid_window"):
        client_with(transport).get("/history/ingest", "synthetic-jwt", window="365d")
    assert transport.calls == []


def test_shadow_aggregate_uses_allowlisted_window():
    transport = QueueTransport([response(200, envelope(state="suppressed", data={"reason": "cohort_below_k"}))])
    result = client_with(transport).get("/model-a/shadow-aggregate", "synthetic-jwt", window="7d")
    assert result["state"] == "suppressed"
    assert transport.calls[0]["url"].endswith("/model-a/shadow-aggregate?window=7d")


def test_study_invites_use_admin_get_without_service_key_and_drop_internal_ids():
    transport = QueueTransport([response(200, [
        {
            "id": 12,
            "note": "P01",
            "used": False,
            "used_at": None,
            "expires_at": "2099-08-23T12:00:00Z",
            "created_at": "2026-07-24T12:00:00Z",
        },
        {
            "id": 13,
            "note": "P00",
            "used": True,
            "used_at": "2026-07-24T13:00:00Z",
            "expires_at": "2020-01-01T00:00:00Z",
            "created_at": "2026-07-23T12:00:00Z",
        },
    ])])
    result = client_with(transport).get_study_invites("synthetic-jwt")
    assert result["state"] == "ok"
    assert result["data"]["counts"] == {"issued": 2, "used": 1, "unused": 1, "expired": 0}
    assert result["data"]["invites"][0]["status"] == "unused"
    assert result["data"]["invites"][1]["status"] == "used"
    assert "id" not in result["data"]["invites"][0]
    call = transport.calls[0]
    assert call["method"] == "GET"
    assert call["url"].endswith("/api/v1/auth/study/invites")
    assert call["headers"]["Authorization"] == "Bearer synthetic-jwt"
    assert "X-Dashboard-Service-Key" not in call["headers"]
    assert call["body"] is None


def test_study_invites_compute_expired_without_exposing_code_material():
    transport = QueueTransport([response(200, [{
        "id": 12,
        "note": "P01",
        "used": False,
        "used_at": None,
        "expires_at": "2020-01-01T00:00:00Z",
        "created_at": "2019-12-01T00:00:00Z",
    }])])
    result = client_with(transport).get_study_invites("synthetic-jwt")
    assert result["data"]["invites"][0]["status"] == "expired"
    assert result["data"]["counts"]["expired"] == 1
    assert "code" not in result["data"]["invites"][0]


@pytest.mark.parametrize("sensitive", ["code", "code_hash"])
def test_study_invites_fail_closed_if_backend_ever_returns_sensitive_field(sensitive):
    item = {
        "id": 1, "note": "P01", "used": False, "used_at": None,
        "expires_at": None, "created_at": "2026-07-24T12:00:00Z",
        sensitive: "must-never-reach-browser",
    }
    result = client_with(QueueTransport([response(200, [item])])).get_study_invites(
        "synthetic-jwt"
    )
    assert result["state"] == "unknown"
    assert result["data"] is None
    assert result["error_code"] == "study_invites_sensitive_field"
    assert "must-never-reach-browser" not in json.dumps(result)


def test_study_summary_accepts_only_aggregate_account_counts_and_daily_series():
    payload = envelope(data={
        "accounts": {"total": 8, "active": 7, "inactive": 1, "active_last_7d": 6},
        "registrations_series": [
            {"as_of": "2026-07-23", "registered_count": 5, "cumulative_count": 5},
            {"as_of": "2026-07-24", "registered_count": 3, "cumulative_count": 8},
        ],
    })
    transport = QueueTransport([response(200, payload)])
    result = client_with(transport).get_study_summary("synthetic-jwt")
    assert result["state"] == "ok"
    assert result["data"]["accounts"]["total"] == 8
    assert transport.calls[0]["url"].endswith(
        "/api/internal/admin-dashboard/v1/study/summary"
    )


def test_study_summary_accepts_real_empty_state_and_null_recent_activity():
    payload = envelope(data={
        "accounts": {"total": 0, "active": 0, "inactive": 0, "active_last_7d": None},
        "registrations_series": [],
    })
    result = client_with(QueueTransport([response(200, payload)])).get_study_summary(
        "synthetic-jwt"
    )
    assert result["state"] == "ok"
    assert result["data"]["accounts"]["active_last_7d"] is None
    assert result["data"]["registrations_series"] == []


def test_study_summary_rejects_nonzero_total_without_registration_series():
    payload = envelope(data={
        "accounts": {"total": 1, "active": 1, "inactive": 0, "active_last_7d": None},
        "registrations_series": [],
    })
    result = client_with(QueueTransport([response(200, payload)])).get_study_summary(
        "synthetic-jwt"
    )
    assert result["state"] == "unknown"
    assert result["data"] is None
    assert result["error_code"] == "study_summary_contract_mismatch"


def test_study_summary_preserves_unknown_null_data_without_renderable_values():
    payload = envelope(state="unknown", data=None)
    payload["data"] = None
    result = client_with(QueueTransport([response(200, payload)])).get_study_summary(
        "synthetic-jwt"
    )
    assert result["state"] == "unknown"
    assert result["data"] is None


@pytest.mark.parametrize("extra", [
    {"users": [{"email": "patient@example.test"}]},
    {"accounts": {"total": 1, "active": 1, "inactive": 0, "user_ids": [42]}},
])
def test_study_summary_fail_closed_rejects_per_user_or_unknown_fields(extra):
    data = {
        "accounts": {"total": 1, "active": 1, "inactive": 0},
        "registrations_series": [
            {"as_of": "2026-07-24", "registered_count": 1, "cumulative_count": 1}
        ],
    }
    if "accounts" in extra:
        data["accounts"] = extra["accounts"]
    else:
        data.update(extra)
    result = client_with(QueueTransport([response(200, envelope(data=data))])).get_study_summary(
        "synthetic-jwt"
    )
    assert result["state"] == "unknown"
    assert result["data"] is None
    assert "patient@example.test" not in json.dumps(result)


def test_audit_payload_has_exact_allowlisted_shape():
    transport = QueueTransport([response(204)])
    ok = client_with(transport).audit("synthetic-jwt", action="admin_dashboard.view", section="models", occurred_at="2026-07-21T07:00:00Z")
    assert ok is True
    assert set(json.loads(transport.calls[0]["body"])) == {"action", "section", "occurred_at"}


def test_study_view_is_an_allowlisted_audit_section():
    transport = QueueTransport([response(204)])
    assert client_with(transport).audit(
        "synthetic-jwt",
        action="admin_dashboard.view",
        section="study",
        occurred_at="2026-07-24T12:00:00Z",
    )


def test_audit_rejects_non_allowlisted_values_without_request():
    transport = QueueTransport([])
    assert client_with(transport).audit("synthetic-jwt", action="other", section="models", occurred_at="now") is False
    assert transport.calls == []


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
