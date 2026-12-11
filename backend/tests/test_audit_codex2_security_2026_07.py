"""AUDIT-CODEX-2 2026-07 — bezpecnostni nalezy B1, B2, B3.

B1 — rate-limit klic se bere z duveryhodne X-Real-IP (nginx), NE z klientem
     podvrzitelne X-Forwarded-For.
B2 — refresh + password-reset tokeny se do DB ukladaji jen jako sha256 otisk.
B3 — Oura access/refresh tokeny se sifruji Fernet at-rest.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from starlette.datastructures import Headers


# ── helpers ───────────────────────────────────────────────────────────────────
def _fake_request(headers: dict, host: str | None = "10.0.0.9"):
    """Minimalni napodobenina Starlette Request pro _client_ip()."""
    client = SimpleNamespace(host=host) if host is not None else None
    return SimpleNamespace(headers=Headers(headers), client=client)


# ── B1: rate-limit key nesmi jit obejit XFF spoofingem ────────────────────────
def test_client_ip_prefers_trusted_real_ip():
    from middleware.rate_limit import _client_ip

    req = _fake_request({"x-real-ip": "203.0.113.7", "x-forwarded-for": "1.2.3.4"})
    assert _client_ip(req) == "203.0.113.7"


def test_client_ip_ignores_spoofed_xff_same_bucket():
    """Utocnik posle pri kazdem requestu jinou X-Forwarded-For; dokud nginx
    nastavuje stejnou X-Real-IP, klic (bucket) se NESMI zmenit."""
    from middleware.rate_limit import _client_ip

    req_a = _fake_request({"x-real-ip": "203.0.113.7", "x-forwarded-for": "9.9.9.9"})
    req_b = _fake_request({"x-real-ip": "203.0.113.7", "x-forwarded-for": "8.8.8.8"})
    req_c = _fake_request({"x-real-ip": "203.0.113.7"})  # bez XFF vubec
    assert _client_ip(req_a) == _client_ip(req_b) == _client_ip(req_c) == "203.0.113.7"


def test_client_ip_falls_back_to_connection_host():
    from middleware.rate_limit import _client_ip

    # Zadna X-Real-IP (napr. primy pristup mimo nginx) -> connection host.
    assert _client_ip(_fake_request({}, host="10.1.2.3")) == "10.1.2.3"
    assert _client_ip(_fake_request({}, host=None)) == "unknown"


# ── B2: hash_token + repository ukladaji jen otisk ────────────────────────────
def test_hash_token_deterministic_and_not_plaintext():
    from utils.security import hash_token

    plain = "super-secret-token-xyz"
    h1 = hash_token(plain)
    h2 = hash_token(plain)
    assert h1 == h2                      # deterministicke (lze porovnavat/indexovat)
    assert h1 != plain                   # nikdy neni plaintext
    assert len(h1) == 64                 # sha256 hex
    assert all(c in "0123456789abcdef" for c in h1)
    assert hash_token("jiny-token") != h1


@pytest.mark.asyncio
async def test_refresh_token_stored_and_matched_as_hash(db, test_user):
    from repositories.refresh_token_repo import RefreshTokenRepository
    from utils.security import hash_token

    repo = RefreshTokenRepository(db)
    plaintext = "plaintext-refresh-abc123"
    expires = datetime.now(timezone.utc) + timedelta(days=30)

    row = await repo.create(user_id=test_user.id, token=plaintext, expires_at=expires)
    # V DB je ulozen otisk, NE plaintext.
    assert row.token != plaintext
    assert row.token == hash_token(plaintext)

    # Lookup podle plaintextu funguje (repo si ho zahashuje).
    found = await repo.get_valid(plaintext)
    assert found is not None and found.id == row.id

    # Podvrzeny / jiny token se nenajde.
    assert await repo.get_valid("nope-not-it") is None

    # Revoke podle plaintextu; pak uz get_valid nic nevrati.
    await repo.revoke(plaintext)
    assert await repo.get_valid(plaintext) is None


# ── B3: Oura tokeny se sifruji at-rest (Fernet) ───────────────────────────────
def test_oura_token_encrypt_decrypt_roundtrip(monkeypatch):
    from cryptography.fernet import Fernet

    from config import settings
    from services import oura_auth_service

    monkeypatch.setattr(settings, "credentials_encryption_key", Fernet.generate_key().decode())

    plain = "oura_access_token_abc123"
    enc = oura_auth_service._encrypt(plain)
    assert enc != plain                                  # ciphertext != plaintext
    assert oura_auth_service._decrypt(enc) == plain      # round-trip


def test_oura_encrypt_fails_closed_without_key(monkeypatch):
    from config import settings
    from services import oura_auth_service

    monkeypatch.setattr(settings, "credentials_encryption_key", "")
    monkeypatch.setattr(settings, "garmin_encryption_key", "")
    with pytest.raises(ValueError):
        oura_auth_service._encrypt("whatever")
