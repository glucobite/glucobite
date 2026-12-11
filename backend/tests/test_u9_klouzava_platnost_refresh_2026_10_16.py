"""🔴 U9 (incident 16. 10. 2026) — klouzavá platnost refresh tokenu.

Incident: refresh token z telefonu vznikl 16. 9. 09:27 UTC s pevnou
platností +30 dní (`refresh_token_expire_days = 30`) a `/auth/refresh` ho
NEprodlužoval. 16. 10. ~12:10 místního server obnovu odmítl (401) ⇒ mobil
`forceLogout()` ⇒ „Aplikace není přihlášená k serveru — … alarmy (včetně
nočního hypo) se NEVYHODNOCOVALY".

Oprava (rozhodnutí majitele 16. 10.: „jednoznačně okamžitě implementujeme"):
* úspěšný `/auth/refresh` posune `expires_at` TÉHOŽ tokenu na
  `teď + 30 dní`, ⛔ nikdy za `created_at + 365 dní` (absolutní strop);
* ⛔ žádná rotace hodnoty tokenu (souběh popředí × pozadí mobilu);
* prošlý / revokovaný / neznámý token ⇒ 401 jako dřív, nic se nezmění;
* `/auth/refresh` i `/auth/login` vrací navíc `refresh_expires_at` (ISO UTC)
  a refresh obnoví i `max_age` cookie.

Bez DB (falešné repozitáře / falešná služba). Průchod přes skutečnou DB je
v `test_u9_refresh_db_2026_10_16.py` (⚠️ potřebuje test DB ⇒ ověří G5).

Na kódu PŘED U9 (HEAD b38ff92e) padá celý soubor (import
`posunuta_platnost_refresh_tokenu` neexistuje; refresh vracel jen str,
odpověď neměla `refresh_expires_at`, platnost se neposouvala).

    cd backend && .venv\\Scripts\\python.exe -m pytest --noconftest -q \
        tests/test_u9_klouzava_platnost_refresh_2026_10_16.py
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402

from config import settings  # noqa: E402
from services.auth_service import (  # noqa: E402
    AuthService,
    posunuta_platnost_refresh_tokenu,
)

UTC = timezone.utc
TED = datetime(2026, 10, 16, 10, 10, tzinfo=UTC)
LOGIN = datetime(2026, 9, 16, 9, 27, tzinfo=UTC)


# ═══════════════════════════════════════════════════════════════════════════
# Čistá funkce
# ═══════════════════════════════════════════════════════════════════════════

def test_konfigurace_30_dni_strop_365_2026_10_16():
    assert settings.refresh_token_expire_days == 30
    assert settings.refresh_token_max_lifetime_days == 365


def test_obnova_posune_platnost_na_ted_plus_30_dni_2026_10_16():
    # Incident: 16. 10. ráno měl token ještě ~1,5 h; po obnově +30 dní.
    nova = posunuta_platnost_refresh_tokenu(
        soucasna=LOGIN + timedelta(days=30),
        vytvoren=LOGIN,
        ted=TED - timedelta(hours=2),
        platnost_dni=30,
        strop_dni=365,
    )
    assert nova == TED - timedelta(hours=2) + timedelta(days=30)


def test_strop_365_dni_od_prihlaseni_2026_10_16():
    vytvoren = TED - timedelta(days=350)
    nova = posunuta_platnost_refresh_tokenu(
        soucasna=TED + timedelta(days=5),
        vytvoren=vytvoren,
        ted=TED,
        platnost_dni=30,
        strop_dni=365,
    )
    assert nova == vytvoren + timedelta(days=365), "⛔ nikdy za strop"


def test_obnova_nikdy_nezkrati_platnost_2026_10_16():
    soucasna = TED + timedelta(days=40)  # např. po změně konfigurace
    nova = posunuta_platnost_refresh_tokenu(
        soucasna=soucasna, vytvoren=TED, ted=TED, platnost_dni=30, strop_dni=365,
    )
    assert nova == soucasna


def test_naivni_cas_z_db_se_bere_jako_utc_2026_10_16():
    nova = posunuta_platnost_refresh_tokenu(
        soucasna=(TED + timedelta(days=1)).replace(tzinfo=None),
        vytvoren=LOGIN.replace(tzinfo=None),
        ted=TED,
        platnost_dni=30,
        strop_dni=365,
    )
    assert nova == TED + timedelta(days=30)
    assert nova.tzinfo is not None


# ═══════════════════════════════════════════════════════════════════════════
# Služba (falešné repozitáře)
# ═══════════════════════════════════════════════════════════════════════════

class _Db:
    def __init__(self):
        self.commity = 0

    async def commit(self):
        self.commity += 1

    async def flush(self):
        pass


class _TokenRepo:
    """Jeden token v „DB". `get_valid` napodobuje dotaz repozitáře."""

    def __init__(self, rt):
        self.rt = rt
        self.vytvoreno = 0

    async def get_valid(self, token):
        rt = self.rt
        if rt is None or token != rt.hodnota or rt.is_revoked:
            return None
        if rt.expires_at <= datetime.now(UTC):
            return None
        return rt

    async def create(self, **kw):  # ⛔ refresh nesmí vyrábět nový token
        self.vytvoreno += 1


class _UserRepo:
    async def get_by_id(self, _id):
        return SimpleNamespace(id=1, is_active=True)


def _sluzba(rt):
    db = _Db()
    s = AuthService(db)
    s.token_repo = _TokenRepo(rt)
    s.user_repo = _UserRepo()
    return s, db


def _token(*, vytvoren_pred_dny=30, vyprsi_za=timedelta(hours=1), revokovan=False):
    ted = datetime.now(UTC)
    return SimpleNamespace(
        hodnota="tajny-refresh",
        user_id=1,
        created_at=ted - timedelta(days=vytvoren_pred_dny),
        expires_at=ted + vyprsi_za,
        is_revoked=revokovan,
    )


@pytest.mark.asyncio
async def test_refresh_posune_expires_at_a_ulozi_2026_10_16():
    rt = _token()
    s, db = _sluzba(rt)
    pred = datetime.now(UTC)
    access, vyprsi = await s.refresh("tajny-refresh")
    assert access
    assert vyprsi == rt.expires_at
    assert rt.expires_at >= pred + timedelta(days=30) - timedelta(seconds=5)
    assert db.commity == 1, "posun platnosti se musí uložit (commit)"
    assert rt.hodnota == "tajny-refresh", "⛔ žádná rotace hodnoty"
    assert s.token_repo.vytvoreno == 0


@pytest.mark.asyncio
async def test_refresh_u_stropu_neposune_dal_2026_10_16():
    rt = _token(vytvoren_pred_dny=365, vyprsi_za=timedelta(hours=3))
    # created_at + 365 dní = teď ⇒ strop < současná platnost ⇒ beze změny
    puvodni = rt.expires_at
    s, db = _sluzba(rt)
    _, vyprsi = await s.refresh("tajny-refresh")
    assert vyprsi == puvodni
    assert db.commity == 0


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "rt",
    [
        _token(vyprsi_za=timedelta(minutes=-1)),  # prošlý
        _token(revokovan=True),                    # revokovaný (odhlášení)
        None,                                      # neznámý
    ],
    ids=["prosly", "revokovany", "neznamy"],
)
async def test_prosly_revokovany_neznamy_401_beze_zmeny_2026_10_16(rt):
    puvodni = rt.expires_at if rt else None
    s, db = _sluzba(rt)
    with pytest.raises(HTTPException) as e:
        await s.refresh("tajny-refresh")
    assert e.value.status_code == 401
    assert db.commity == 0
    if rt is not None:
        assert rt.expires_at == puvodni


@pytest.mark.asyncio
async def test_dva_soubezne_refreshe_tehoz_tokenu_oba_projdou_2026_10_16():
    """Popředí (AuthInterceptor) a pozadí (background isolát) obnovují tímtéž
    tokenem ve stejnou chvíli ⇒ OBA musí dostat 200 (žádná rotace)."""
    rt = _token()
    s, _ = _sluzba(rt)
    vysledky = await asyncio.gather(s.refresh("tajny-refresh"), s.refresh("tajny-refresh"))
    assert len(vysledky) == 2 and all(a for a, _ in vysledky)
    # A třetí obnova o chvíli později projde taky (hodnota se nezměnila).
    assert (await s.refresh("tajny-refresh"))[0]


# ═══════════════════════════════════════════════════════════════════════════
# Router (falešná služba) — tvar odpovědi + cookie
# ═══════════════════════════════════════════════════════════════════════════

class _FalesnaSluzba:
    def __init__(self):
        self.vyprsi = datetime.now(UTC) + timedelta(days=30)

    async def login(self, credentials, request=None):
        return "acc", "rt-hodnota", self.vyprsi

    async def refresh(self, refresh_token):
        if refresh_token != "rt-hodnota":
            raise HTTPException(status_code=401, detail="token_invalid")
        return "acc2", self.vyprsi


@pytest.fixture
def _app():
    from fastapi import FastAPI

    from middleware import rate_limit
    from routers import auth

    sluzba = _FalesnaSluzba()
    app = FastAPI()
    app.include_router(auth.router, prefix="/api/v1")
    app.dependency_overrides[auth._get_auth_service] = lambda: sluzba
    app.dependency_overrides[rate_limit.login_rate_limit] = lambda: None
    app.dependency_overrides[rate_limit.refresh_rate_limit] = lambda: None
    app.state.sluzba = sluzba
    return app


def _klient(app):
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="https://test"
    )


def _max_age(set_cookie: str) -> int:
    for cast in set_cookie.split(";"):
        k, _, v = cast.strip().partition("=")
        if k.lower() == "max-age":
            return int(v)
    raise AssertionError(f"cookie bez Max-Age: {set_cookie}")


@pytest.mark.asyncio
async def test_refresh_vraci_refresh_expires_at_a_obnovi_cookie_2026_10_16(_app):
    async with _klient(_app) as c:
        c.cookies.set("refresh_token", "rt-hodnota")
        r = await c.post("/api/v1/auth/refresh")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["access_token"] == "acc2"
    ocekavano = _app.state.sluzba.vyprsi
    assert datetime.fromisoformat(body["refresh_expires_at"]) == ocekavano
    assert body["refresh_expires_at"].endswith("+00:00"), "ISO v UTC"
    sc = r.headers.get("set-cookie", "")
    assert "refresh_token=rt-hodnota" in sc, "⛔ hodnota cookie se nemění"
    assert "HttpOnly" in sc
    assert abs(_max_age(sc) - 30 * 24 * 3600) < 60


@pytest.mark.asyncio
async def test_login_vraci_refresh_expires_at_2026_10_16(_app):
    async with _klient(_app) as c:
        r = await c.post(
            "/api/v1/auth/login",
            json={"email": "a@example.com", "password": "x"},
        )
    assert r.status_code == 200, r.text
    assert "refresh_expires_at" in r.json()
    assert abs(_max_age(r.headers["set-cookie"]) - 30 * 24 * 3600) < 60


@pytest.mark.asyncio
async def test_refresh_neplatny_401_bez_cookie_2026_10_16(_app):
    async with _klient(_app) as c:
        c.cookies.set("refresh_token", "cizi")
        r = await c.post("/api/v1/auth/refresh")
    assert r.status_code == 401
    assert "set-cookie" not in r.headers


# ═══════════════════════════════════════════════════════════════════════════
# Kontrakt backend × mobil (čte OBĚ strany)
# ═══════════════════════════════════════════════════════════════════════════

_MOBIL = Path(__file__).resolve().parents[2] / "mobile" / "lib"


def test_kontrakt_mobil_cte_refresh_expires_at_2026_10_16():
    from schemas.auth import TokenResponse

    assert "refresh_expires_at" in TokenResponse.model_fields
    # Aditivní: starý tvar (bez pole) je dál platná odpověď.
    assert TokenResponse(access_token="x").refresh_expires_at is None

    def cti(*cesta):
        return (_MOBIL.joinpath(*cesta)).read_text(encoding="utf-8")

    platnost = cti("core", "services", "platnost_prihlaseni.dart")
    api = cti("data", "remote", "auth_api.dart")
    bg = cti("core", "services", "background_cgm_service.dart")
    assert "data['refresh_expires_at']" in platnost, "mobil pole nečte"
    assert "DateTime.tryParse(raw)" in platnost, "ISO datum se nečte"
    # popředí: login i obnova; pozadí: obnova v background isolátu
    assert api.count("PlatnostPrihlaseni.ulozZOdpovedi(") == 2
    assert "PlatnostPrihlaseni.ulozZOdpovedi(" in bg
    assert "'access_token'" in api and "'access_token'" in bg
