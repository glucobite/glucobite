"""⭐ R3-8 (31. 10. 2026) — jednorázový instalační kód (setup token) prvního správce.

Majitel 30. 10. 2026 doslova: *„bod 3 -> ok super udelat prosim!“* (po modelové
situaci: na prázdném serveru se správcem stane kdokoli, kdo se první zaregistruje
s e-mailem z ``FIRST_ADMIN_EMAIL`` — e-mail jde uhodnout).

Řešení: při startu PRÁZDNÉHO serveru (žádný účet, prázdné ``ADMIN_PASSWORD``)
backend vygeneruje jednorázový kód a JEDNOU ho vypíše do logu. První účet
(= správce) vznikne jen s tímto kódem v poli ``invite_code``; pak kód zanikne.
Server, kde účty už jsou (majitel), kód nevytváří a registrace je beze změny.

Dnes spadne (``services.setup_token_service`` neexistuje, první účet vznikne bez
kódu, router s ``invite_code`` cestu prvního správce nezkusí) → po opravě projde.
Bez DB (``--noconftest``); DB varianta: ``test_r3_8_setup_token_db_2026_10_31.py``.
"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from structlog.testing import capture_logs

from config import settings

_PW = "SilneHeslo123!"


class _AuditSpy:
    def __init__(self):
        self.akce = []

    async def create(self, **kw):
        self.akce.append(kw["action"])


def _sluzba(monkeypatch, *, prazdny: bool = True):
    from services import auth_service as asvc
    from services import household_invite_service as hi

    async def _prazdnost(_db):
        return prazdny

    monkeypatch.setattr(hi, "server_je_prazdny_pod_zamkem", _prazdnost)

    class _Db:
        commits = 0

        async def commit(self):
            _Db.commits += 1

    s = asvc.AuthService.__new__(asvc.AuthService)
    s.db, s.audit_repo = _Db(), _AuditSpy()
    zalozeno = []

    async def _zaloz(req, **kw):
        zalozeno.append((req.email, kw))
        return SimpleNamespace(id=1)

    s._zaloz_ucet = _zaloz
    return s, zalozeno


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch):
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "first_admin_email", "")
    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    st.zanikni()
    yield
    st.zanikni()


def _req(email="kdokoli@example.test", kod=None):
    return SimpleNamespace(email=email, password=_PW, invite_code=kod)


@pytest.mark.parametrize("flag", ["enable_registration", "study_mode"])
def test_verejna_registrace_bez_tokenu_neni_spravce_2026_10_31(monkeypatch, flag):
    """Prázdný server + zapnutá veřejná / studijní registrace + bez kódu ⇒ ⛔ ne
    správce: ``False`` = běžná cesta (self-signup / studijní kód), žádný účet tady."""
    from services import setup_token_service as st

    monkeypatch.setattr(settings, flag, True)
    st.vytvor()
    s, zalozeno = _sluzba(monkeypatch)
    assert asyncio.run(s.register_first_admin(_req(kod="STUDIJNI-KOD"), None)) is False
    assert zalozeno == [] and s.audit_repo.akce == []
    assert st.je_aktivni() is True  # kód dál čeká na správce


# ── bez tokenu správce nevznikne (podmínka auditora) ─────────────────────────

def test_bez_tokenu_spravce_nevznikne_2026_10_31(monkeypatch):
    from services import setup_token_service as st

    kod = st.vytvor()
    s, zalozeno = _sluzba(monkeypatch)
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(_req(), None))
    assert e.value.status_code == 403
    assert kod not in str(e.value.detail)  # ⛔ token nikdy do HTTP odpovědi
    assert zalozeno == []
    assert s.audit_repo.akce == ["auth.register_first_admin_rejected"]
    assert st.je_aktivni() is True  # chybný pokus kód nespálí


def test_spatny_token_spravce_nevznikne_2026_10_31(monkeypatch):
    from services import setup_token_service as st

    kod = st.vytvor()
    s, zalozeno = _sluzba(monkeypatch)
    spatny = "AAAA-BBBB-CCCC-DDDD" if kod != "AAAA-BBBB-CCCC-DDDD" else "EEEE-FFFF-GGGG-HHHH"
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(_req(kod=spatny), None))
    assert e.value.status_code == 403
    assert kod not in str(e.value.detail)
    assert zalozeno == []


def test_bez_vygenerovaneho_tokenu_spravce_nevznikne_2026_10_31(monkeypatch):
    """Server prázdný, ale kód v paměti není (např. všechny účty smazány za
    běhu) ⇒ fail-closed 403 s větou, jak kód získat (DK11)."""
    from services import auth_service as asvc

    s, zalozeno = _sluzba(monkeypatch)
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(_req(kod="AAAA-BBBB-CCCC-DDDD"), None))
    assert e.value.status_code == 403
    assert e.value.detail == asvc.ZPRAVA_PRVNI_SPRAVCE_KOD_NEPLATI
    assert zalozeno == []


def test_spravny_token_zalozi_spravce_a_zanikne_2026_10_31(monkeypatch):
    from services import setup_token_service as st

    kod = st.vytvor()
    s, zalozeno = _sluzba(monkeypatch)
    # opsaný z logu: malá písmena, mezery místo pomlček
    opsany = kod.lower().replace("-", " ")
    assert asyncio.run(s.register_first_admin(_req(kod=opsany), None)) is True
    assert zalozeno and zalozeno[0][1]["is_admin"] is True
    assert zalozeno[0][1]["created_via"] == "first_admin"
    assert st.je_aktivni() is False  # ⭐ po vzniku správce kód zanikne
    assert st.over(kod) is False


def test_token_a_first_admin_email_plati_oba_2026_10_31(monkeypatch):
    from services import auth_service as asvc
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "first_admin_email", "Spravce@Example.test")
    kod = st.vytvor()
    s, zalozeno = _sluzba(monkeypatch)
    with pytest.raises(HTTPException) as e:  # správný kód, cizí e-mail
        asyncio.run(s.register_first_admin(_req("utocnik@example.test", kod), None))
    assert e.value.detail == asvc.ZPRAVA_PRVNI_SPRAVCE_JINY_EMAIL
    assert zalozeno == [] and st.je_aktivni() is True
    assert asyncio.run(s.register_first_admin(_req("spravce@example.test", kod), None)) is True


# ── u majitele beze změny: server s účty ─────────────────────────────────────

def test_server_s_ucty_token_nehraje_roli_2026_10_31(monkeypatch):
    from services import setup_token_service as st

    s, zalozeno = _sluzba(monkeypatch, prazdny=False)
    assert asyncio.run(s.register_first_admin(_req(), None)) is False
    assert asyncio.run(s.register_first_admin(_req(kod="NECO-JINEHO"), None)) is False
    assert zalozeno == [] and s.audit_repo.akce == []
    assert st.je_aktivni() is False


class _Vysledek:
    def __init__(self, hodnota):
        self._h = hodnota

    def scalar_one_or_none(self):
        return self._h


class _Session:
    def __init__(self, uzivatel):
        self._u = uzivatel

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        return False

    async def execute(self, _q):
        return _Vysledek(self._u)


def test_start_serveru_s_ucty_token_nevytvori_2026_10_31(monkeypatch):
    import seed
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(seed, "AsyncSessionLocal", lambda: _Session(object()))
    with capture_logs() as logy:
        asyncio.run(seed.run_seed_if_empty())
    udalosti = [z["event"] for z in logy]
    assert "seed.skipped" in udalosti
    assert "seed.first_admin_setup_token" not in udalosti
    assert st.je_aktivni() is False


def test_start_s_admin_password_token_nevytvori_2026_10_31(monkeypatch):
    import seed
    from services import setup_token_service as st

    async def _seed_nic(_db):
        return None

    monkeypatch.setattr(settings, "admin_password", "Silne-heslo-spravce-123")
    monkeypatch.setattr(seed, "AsyncSessionLocal", lambda: _Session(None))
    monkeypatch.setattr(seed, "_seed", _seed_nic)
    with capture_logs() as logy:
        asyncio.run(seed.run_seed_if_empty())
    assert "seed.first_admin_setup_token" not in [z["event"] for z in logy]
    assert st.je_aktivni() is False


# ── start prázdného serveru: kód vznikne a v logu je JEDNOU ──────────────────

def test_start_prazdneho_serveru_vypise_token_jednou_2026_10_31(monkeypatch):
    import seed
    from services import setup_token_service as st
    from utils.logging_telemetry import _WARNING_ERROR_MARKERS

    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(seed, "AsyncSessionLocal", lambda: _Session(None))
    with capture_logs() as logy:
        asyncio.run(seed.run_seed_if_empty())
    radky = [z for z in logy if z["event"] == "seed.first_admin_setup_token"]
    assert len(radky) == 1
    kod = radky[0]["setup_kod"]
    assert st.je_aktivni() is True and st.over(kod) is True
    # ⛔ do telemetrie (app_error_log) ne: varování bez příznaku chyby
    assert not any(m in radky[0] for m in _WARNING_ERROR_MARKERS)
    # kód je jen v tomhle jednom řádku
    jinde = [z for z in logy if z is not radky[0] and kod in repr(z)]
    assert jinde == []


# ── router: kód z pole „Kód pozvánky“ jde na cestu prvního správce ───────────

def test_router_s_kodem_zkusi_prvniho_spravce_2026_10_31():
    from routers import auth as auth_router
    from schemas.auth import RegisterRequest

    volani = []

    class _Sluzba:
        async def register_first_admin(self, body, request):
            volani.append(("first_admin", body.invite_code))
            return True

        async def register_household(self, body, request):
            volani.append(("household", body.invite_code))
            return True

    body = RegisterRequest(email="spravce@example.test", password=_PW,
                           invite_code="ABCD-EFGH-JKMN-PQRS")
    r = asyncio.run(auth_router.register(body, None, None, _Sluzba()))
    assert volani == [("first_admin", "ABCD-EFGH-JKMN-PQRS")]
    assert "ABCD" not in str(r)


def test_router_server_s_ucty_kod_jde_na_pozvanku_jako_driv_2026_10_31():
    from routers import auth as auth_router
    from schemas.auth import RegisterRequest

    volani = []

    class _Sluzba:
        async def register_first_admin(self, body, request):
            volani.append("first_admin")
            return False  # server s účty

        async def register_household(self, body, request):
            volani.append("household")
            return True

    body = RegisterRequest(email="clen@example.test", password=_PW,
                           invite_code="ABCD-EFGH-JKMN-PQRS")
    asyncio.run(auth_router.register(body, None, None, _Sluzba()))
    assert volani == ["first_admin", "household"]


# ── pojistka: kód v URL se v access logu maskuje ─────────────────────────────

def test_access_log_maskuje_invite_code_2026_10_31():
    from utils.access_log import _redact_query as redact_query

    assert "ABCD" not in redact_query("invite_code=ABCD-EFGH-JKMN-PQRS&x=1")
