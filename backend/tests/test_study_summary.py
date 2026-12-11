"""Dohledový endpoint `GET /api/internal/admin-dashboard/v1/study/summary` —
8 akceptačních testů dle kontraktu `docs/admin/KONTRAKT-POZADAVEK-STUDIE-SUMMARY`.

Ověřuje: (1) ne-admin → 403; (2) chybějící/špatný service key → 401/403;
(3) jen povolená pole; (4) active+inactive==total; (5) poslední cumulative==total
+ řada vzestupná; (6) žádný identifikátor osoby; (7) Cache-Control: no-store;
(8) endpoint nic v DB nemění (read-only, ani auditní mutace).

Zdroj dat = POUZE účty `users.created_via='study_invite'`. Ostatní účty (admin,
ne-admin, self-register) do agregátů NEVSTUPUJÍ (test to vynucuje přítomností
ne-studijních účtů).
"""
import json
import uuid
from datetime import datetime, timezone

import pytest
import pytest_asyncio

from config import settings
from models.user import User
from utils.security import hash_password

_PW = "Zkr7Myqp2wLm"                      # projde policy (min 8, bez blocklistu)
_SVC_KEY = "test-dashboard-service-key-abc123"
_URL = "/api/internal/admin-dashboard/v1/study/summary"

# Povolené tvary (fail-closed: nic navíc).
_ENVELOPE_KEYS = {
    "schema_version", "generated_at", "as_of", "state", "source_kind",
    "freshness", "data",
}
_ACCOUNT_KEYS = {"total", "active", "inactive", "active_last_7d"}
_POINT_KEYS = {"as_of", "registered_count", "cumulative_count"}


@pytest.fixture(autouse=True)
def _set_service_key(monkeypatch):
    """Endpoint je bez service key 401 (fail-closed default ''). Testy ho nastaví
    na známou hodnotu; `require_service_and_admin` ho čte za běhu z `settings`."""
    monkeypatch.setattr(settings, "admin_dashboard_service_key", _SVC_KEY)


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    from middleware import rate_limit
    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


def _svc(headers: dict) -> dict:
    return {**headers, "X-Dashboard-Service-Key": _SVC_KEY}


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _mk_user(*, email, admin=False, active=True, created_via=None, created_at=None) -> User:
    return User(
        email=email,
        username=f"u_{uuid.uuid4().hex[:12]}",
        hashed_password=hash_password(_PW),
        is_active=active,
        is_admin=admin,
        created_via=created_via,
        **({"created_at": created_at} if created_at is not None else {}),
    )


@pytest_asyncio.fixture
async def admin_user(db) -> User:
    u = _mk_user(email="dash_admin@glucobite.local", admin=True)
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def nonadmin_user(db) -> User:
    u = _mk_user(email="dash_nonadmin@glucobite.local", admin=False)
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def study_users(db) -> dict:
    """5 studijních účtů: 2 dne 07-23 (aktivní), 3 dne 07-24 (2 aktivní, 1 ne).
    → total=5, active=4, inactive=1; řada [(07-23,2,2),(07-24,3,5)].
    Plus 1 NE-studijní účet (self_register) — MUSÍ zůstat mimo agregáty."""
    d23 = datetime(2026, 7, 23, 9, 0, tzinfo=timezone.utc)
    d24 = datetime(2026, 7, 24, 14, 0, tzinfo=timezone.utc)
    users = [
        _mk_user(email=f"s_{uuid.uuid4().hex[:8]}@study.local",
                 created_via="study_invite", active=True, created_at=d23),
        _mk_user(email=f"s_{uuid.uuid4().hex[:8]}@study.local",
                 created_via="study_invite", active=True, created_at=d23),
        _mk_user(email=f"s_{uuid.uuid4().hex[:8]}@study.local",
                 created_via="study_invite", active=True, created_at=d24),
        _mk_user(email=f"s_{uuid.uuid4().hex[:8]}@study.local",
                 created_via="study_invite", active=True, created_at=d24),
        _mk_user(email=f"s_{uuid.uuid4().hex[:8]}@study.local",
                 created_via="study_invite", active=False, created_at=d24),
        # NE-studijní účet → nesmí ovlivnit total/série
        _mk_user(email=f"x_{uuid.uuid4().hex[:8]}@self.local",
                 created_via="self_register", active=True, created_at=d24),
    ]
    for u in users:
        db.add(u)
    await db.flush()
    return {"total": 5, "active": 4, "inactive": 1}


# ── 1) ne-admin → 403 ─────────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_1_non_admin_forbidden(client, nonadmin_user):
    h = await _login(client, nonadmin_user.email)
    r = await client.get(_URL, headers=_svc(h))
    assert r.status_code == 403, r.text


# ── 2) chybějící / špatný service key → 401/403 ───────────────────────────
@pytest.mark.asyncio
async def test_2_missing_or_bad_service_key(client, admin_user):
    h = await _login(client, admin_user.email)
    r_missing = await client.get(_URL, headers=h)                        # bez klíče
    assert r_missing.status_code in (401, 403), r_missing.text
    r_bad = await client.get(_URL, headers={**h, "X-Dashboard-Service-Key": "spatny-klic"})
    assert r_bad.status_code in (401, 403), r_bad.text


# ── 3) jen povolená pole ──────────────────────────────────────────────────
@pytest.mark.asyncio
async def test_3_only_allowed_fields(client, admin_user, study_users):
    h = await _login(client, admin_user.email)
    r = await client.get(_URL, headers=_svc(h))
    assert r.status_code == 200, r.text
    body = r.json()
    assert set(body) == _ENVELOPE_KEYS, body
    assert body["schema_version"] == "admin-dashboard-api-v1"
    assert body["state"] == "ok"
    assert body["source_kind"] == "runtime"
    data = body["data"]
    assert set(data) == {"accounts", "registrations_series"}, data
    assert set(data["accounts"]) == _ACCOUNT_KEYS, data["accounts"]
    for pt in data["registrations_series"]:
        assert set(pt) == _POINT_KEYS, pt


# ── 4) active + inactive == total; active_last_7d = null ──────────────────
@pytest.mark.asyncio
async def test_4_active_inactive_sum(client, admin_user, study_users):
    h = await _login(client, admin_user.email)
    r = await client.get(_URL, headers=_svc(h))
    acc = r.json()["data"]["accounts"]
    assert acc["total"] == study_users["total"]           # jen study_invite účty
    assert acc["active"] == study_users["active"]
    assert acc["inactive"] == study_users["inactive"]
    assert acc["active"] + acc["inactive"] == acc["total"]
    assert acc["active_last_7d"] is None


# ── 5) poslední cumulative == total; řada vzestupná ───────────────────────
@pytest.mark.asyncio
async def test_5_series_cumulative_and_ascending(client, admin_user, study_users):
    h = await _login(client, admin_user.email)
    r = await client.get(_URL, headers=_svc(h))
    data = r.json()["data"]
    series = data["registrations_series"]
    assert series, "study_users → neprázdná řada"
    dates = [p["as_of"] for p in series]
    assert dates == sorted(dates), dates                  # vzestupně podle data
    cum = [p["cumulative_count"] for p in series]
    assert cum == sorted(cum), cum                        # kumulativa monotónní
    assert cum[-1] == data["accounts"]["total"]           # poslední == total
    assert sum(p["registered_count"] for p in series) == data["accounts"]["total"]
    # konkrétní očekávané body (2 dny)
    assert series[0] == {"as_of": "2026-07-23", "registered_count": 2, "cumulative_count": 2}
    assert series[1] == {"as_of": "2026-07-24", "registered_count": 3, "cumulative_count": 5}


# ── 6) žádný identifikátor osoby ──────────────────────────────────────────
@pytest.mark.asyncio
async def test_6_no_person_identifiers(client, admin_user, study_users):
    h = await _login(client, admin_user.email)
    r = await client.get(_URL, headers=_svc(h))
    blob = json.dumps(r.json()).lower()
    for needle in (
        "@", "email", "username", "user_id", "used_by", "invite",
        "note", "hash", "password", "study.local", "self.local",
    ):
        assert needle not in blob, f"únik identifikátoru: {needle!r}"


# ── 7) Cache-Control: no-store ────────────────────────────────────────────
@pytest.mark.asyncio
async def test_7_no_store(client, admin_user, study_users):
    h = await _login(client, admin_user.email)
    r = await client.get(_URL, headers=_svc(h))
    assert r.headers.get("Cache-Control") == "no-store"


# ── 8) read-only: žádná mutace DB (účty ani audit) ────────────────────────
@pytest.mark.asyncio
async def test_8_read_only_no_mutation(client, admin_user, study_users, db):
    from sqlalchemy import func, select
    from models.audit_log import AuditLog

    h = await _login(client, admin_user.email)            # login PŘED měřením → izoluje GET
    u0 = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    a0 = (await db.execute(select(func.count()).select_from(AuditLog))).scalar_one()
    r = await client.get(_URL, headers=_svc(h))
    assert r.status_code == 200, r.text
    u1 = (await db.execute(select(func.count()).select_from(User))).scalar_one()
    a1 = (await db.execute(select(func.count()).select_from(AuditLog))).scalar_one()
    assert (u0, a0) == (u1, a1), "endpoint nesmí nic vkládat/mazat (účty ani audit)"
