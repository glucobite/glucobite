"""AUD8-025 (2026-07-31, P2): nevratné smazání účtu bez step-up autentizace.

`DELETE /api/v1/account` mazal VŠECHNA zdravotní data uživatele na základě
platného bearer tokenu (TTL 60 min) + `{"confirm": true}`. Ukradený token tedy
stačil k trvalé likvidaci účtu. Nově je povinné znovuověření aktuálním heslem
(jediné, co útočník s ukradeným tokenem nemá) + rate limit + auditní stopa
odmítnutých pokusů.

Bez PostgreSQL:
    python -m pytest tests/test_account_delete_stepup_2026_07.py -q --noconftest
"""
import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from middleware import rate_limit as rl
from routers import data_subject as ds
from services.data_subject_service import DataSubjectService
from utils.security import hash_password


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji PostgreSQL."""
    yield


PW = "Spravne-Heslo-2026!"


class _User:
    def __init__(self):
        self.id = 42
        self.email = "u@example.com"
        self.username = "u42"
        self.hashed_password = hash_password(PW)


class _FakeDb:
    def __init__(self):
        self.commits = 0

    async def commit(self):
        self.commits += 1


class _SpyAudit:
    def __init__(self):
        self.entries = []

    async def log(self, **kw):
        self.entries.append(kw)


# ── 1. Služba: samotné znovuověření ─────────────────────────────────────────
def _service_with_spy():
    svc = DataSubjectService.__new__(DataSubjectService)
    svc.db = _FakeDb()
    svc.audit = _SpyAudit()
    return svc


@pytest.mark.asyncio
async def test_reauth_accepts_correct_password():
    svc = _service_with_spy()
    await svc.require_password_reauth(_User(), PW)
    assert svc.audit.entries == []


@pytest.mark.asyncio
@pytest.mark.parametrize("bad", ["spatne", "", None])
async def test_reauth_rejects_and_audits(bad):
    svc = _service_with_spy()
    with pytest.raises(HTTPException) as exc:
        await svc.require_password_reauth(_User(), bad, ip="1.2.3.4", ua="ua")
    assert exc.value.status_code == 401
    assert [e["action"] for e in svc.audit.entries] == ["account.delete_denied"]
    # Stopa musí být commitnutá — jinak by zmizela s rollbackem requestu.
    assert svc.db.commits == 1
    # Heslo (ani ten pokus) se NIKDY nesmí objevit v auditní stopě.
    trail = str(svc.audit.entries)
    assert PW not in trail
    if bad:
        assert bad not in trail


# ── 2. Endpoint: pořadí kontrol, fail-closed, rate limit ────────────────────
class _SpyService:
    def __init__(self, password_ok=True):
        self.password_ok = password_ok
        self.reauth_calls = 0
        self.delete_calls = 0

    async def require_password_reauth(self, _user, password, **_kw):
        self.reauth_calls += 1
        if not self.password_ok or password != PW:
            raise HTTPException(status_code=401, detail="invalid_credentials")

    async def hard_delete(self, _user, **_kw):
        self.delete_calls += 1
        return {"deleted": {"glucose_readings": 3}, "files_deleted": 1}


@pytest.fixture
def client_and_spy():
    rl._buckets.clear()
    spy = _SpyService()
    app = FastAPI()
    app.include_router(ds.router, prefix="/api/v1")
    app.dependency_overrides[ds.get_current_user] = lambda: _User()
    app.dependency_overrides[ds._service] = lambda: spy
    with TestClient(app) as c:
        yield c, spy
    rl._buckets.clear()


def test_delete_requires_password_field(client_and_spy):
    client, spy = client_and_spy
    r = client.request("DELETE", "/api/v1/account", json={"confirm": True})
    assert r.status_code == 422, r.text
    assert spy.reauth_calls == 0 and spy.delete_calls == 0


def test_delete_rejects_wrong_password(client_and_spy):
    client, spy = client_and_spy
    r = client.request("DELETE", "/api/v1/account",
                       json={"confirm": True, "password": "spatne"})
    assert r.status_code == 401
    assert spy.delete_calls == 0, "data se smazala i při špatném hesle"


def test_confirm_is_checked_before_password(client_and_spy):
    """Bez `confirm` se heslo vůbec neověřuje → endpoint není orákulum na hesla."""
    client, spy = client_and_spy
    r = client.request("DELETE", "/api/v1/account",
                       json={"confirm": False, "password": "cokoliv"})
    assert r.status_code == 400
    assert spy.reauth_calls == 0 and spy.delete_calls == 0


def test_delete_succeeds_with_correct_password(client_and_spy):
    client, spy = client_and_spy
    r = client.request("DELETE", "/api/v1/account",
                       json={"confirm": True, "password": PW})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["user_id"] == 42 and body["total_rows"] == 3
    assert spy.reauth_calls == 1 and spy.delete_calls == 1


@pytest.mark.rate_limit_on
def test_delete_is_rate_limited(client_and_spy):
    """Brute-force hesla přes tenhle endpoint musí narazit na limit.

    ⚠️ Marker je povinný: ``tests/conftest.py`` limiter pro celou sadu VYPÍNÁ
    (jinak si testy navzájem vyčerpají kbelík a padají na 429). Bez markeru by
    tenhle test „prošel" jen tam, kde limiter zrovna běžel — tedy náhodou.
    """
    client, _spy = client_and_spy
    codes = [
        client.request("DELETE", "/api/v1/account",
                       json={"confirm": True, "password": "spatne"}).status_code
        for _ in range(7)
    ]
    assert 429 in codes, codes


def test_export_and_deactivate_do_not_require_password():
    """GDPR export ani vratná deaktivace se step-upem NESMÍ omezit."""
    import inspect

    export_params = inspect.signature(ds.export_my_data).parameters
    deact_params = inspect.signature(ds.deactivate_my_account).parameters
    assert "password" not in export_params
    assert "body" not in deact_params  # deaktivace nemá vůbec žádné tělo
