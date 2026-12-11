import re

from app.main import CSP


def login_csrf_token(client):
    page = client.get("/login")
    match = re.search(r'name="login_csrf_token" value="([^"]+)"', page.text)
    assert match is not None
    return match.group(1)


def login_data(client, email="wrong@example.test", password="wrong-fixture"):
    return {
        "email": email,
        "password": password,
        "login_csrf_token": login_csrf_token(client),
    }


def test_anonymous_dashboard_redirects_to_login(client):
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303
    assert response.headers["location"] == "/login"


def test_login_rejects_untrusted_origin(client):
    response = client.post(
        "/login",
        data=login_data(client, "admin@example.test", "fixture-only"),
        headers={"Origin": "https://untrusted.invalid"},
    )
    assert response.status_code == 403


def test_failed_login_is_generic(client):
    response = client.post(
        "/login",
        data=login_data(client),
        headers={"Origin": "https://testserver"},
    )
    assert response.status_code == 200
    assert "Přihlášení se nezdařilo" in response.text


def test_login_without_origin_is_allowed(client):
    # Nektere prohlizece Origin u same-origin form POST vynechaji. Platny login
    # CSRF token + Host check chrani request i bez tohoto bonusoveho signalu.
    response = client.post(
        "/login",
        data=login_data(client),
    )
    assert response.status_code == 200
    assert "Přihlášení se nezdařilo" in response.text


def test_login_with_null_origin_is_allowed(client):
    # Firefox posle Origin: null u same-origin form POST s Referrer-Policy no-referrer.
    # S platnym login CSRF tokenem musi projit; cizi Origin je nadale odmitnut.
    response = client.post(
        "/login",
        data=login_data(client),
        headers={"Origin": "null"},
    )
    assert response.status_code == 200
    assert "Přihlášení se nezdařilo" in response.text


def test_login_rejects_missing_csrf_token_even_with_null_origin(client):
    client.get("/login")
    response = client.post(
        "/login",
        data={"email": "wrong@example.test", "password": "wrong-fixture"},
        headers={"Origin": "null"},
    )
    assert response.status_code == 403
    assert response.text == "csrf_invalid"


def test_login_rejects_mismatched_csrf_token(client):
    client.get("/login")
    response = client.post(
        "/login",
        data={
            "email": "wrong@example.test",
            "password": "wrong-fixture",
            "login_csrf_token": "wrong-token",
        },
        headers={"Origin": "https://testserver"},
    )
    assert response.status_code == 403
    assert response.text == "csrf_invalid"


def test_login_csrf_cookie_is_hardened(client):
    response = client.get("/login")
    cookie = response.headers["set-cookie"].lower()
    assert "glucobite_login_csrf=" in cookie
    assert "secure" in cookie
    assert "httponly" in cookie
    assert "samesite=strict" in cookie
    assert "path=/login" in cookie


def test_browser_cookie_is_opaque_and_sensitive_values_never_render(client):
    response = client.post(
        "/login",
        data=login_data(client, "admin@example.test", "fixture-only"),
        headers={"Origin": "https://testserver"},
        follow_redirects=False,
    )
    cookie = response.headers["set-cookie"].lower()
    assert "secure" in cookie and "httponly" in cookie and "samesite=strict" in cookie
    combined = cookie + response.text + client.get("/").text
    for sensitive in ("synthetic-access-value", "synthetic-refresh-value", "fixture-only"):
        assert sensitive not in combined


def test_csrf_is_required_for_logout(admin_client):
    response = admin_client.post(
        "/logout", data={"csrf_token": "wrong"}, headers={"Origin": "https://testserver"}
    )
    assert response.status_code == 403
    assert admin_client.get("/").status_code == 200


def test_valid_csrf_logs_out(admin_client):
    page = admin_client.get("/")
    csrf = re.search(r'name="csrf_token" value="([^"]+)"', page.text)
    assert csrf is not None
    response = admin_client.post(
        "/logout",
        data={"csrf_token": csrf.group(1)},
        headers={"Origin": "https://testserver"},
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert admin_client.get("/", follow_redirects=False).status_code == 303


def test_security_headers_and_no_store(admin_client):
    response = admin_client.get("/")
    assert response.headers["content-security-policy"] == CSP
    assert "'unsafe-inline'" not in response.headers["content-security-policy"]
    assert "script-src 'self' https://cdn.jsdelivr.net" in response.headers["content-security-policy"]
    assert "https://cdn.jsdelivr.net" in response.text
    assert "sha384-FcQlsUOd0TJjROrBxhJdUhXTUgNJQxTMcxZe6nHbaEfFL1zjQ+bq/uRoBQxb0KMo" in response.text
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-frame-options"] == "DENY"
    assert response.headers["x-content-type-options"] == "nosniff"


def test_ready_reports_ready_and_fail_closed(client, monkeypatch):
    readiness = client.get("/ready")
    assert readiness.status_code == 200
    # 2026-08-25: přibylo pole `alerting` (pozitivní detekce hlídače — viz
    # tests/test_alerting_status_2026_08_25.py). Kontrolujeme podmnožinu, ať
    # tenhle test hlídá readiness kontrakt a ne úplný výčet polí.
    telo = readiness.json()
    assert telo["status"] == "ready"
    assert telo["mode"] == "api-adapter"
    assert telo["alerting"] in {"armed", "off", "misconfigured"}
    from fastapi.testclient import TestClient
    from app.main import create_app

    monkeypatch.setattr("app.main._build_default_client", lambda _settings: None)
    with TestClient(create_app(), base_url="https://testserver") as unavailable_client:
        unavailable = unavailable_client.get("/ready")
    assert unavailable.status_code == 503
    assert unavailable.json() == {"status": "not_ready", "mode": "api-adapter"}


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
