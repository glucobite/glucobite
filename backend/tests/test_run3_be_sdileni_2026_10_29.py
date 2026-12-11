"""⭐ run3 (29. 10. 2026) — backend: R2-3/4/5/6/7/8/10, R2-2, Z7-4, VV-S3/S4, štítek IOB.

Každý test „dnes spadne → po opravě projde" (bez PostgreSQL, ``--noconftest``;
pozvánky domácnosti nad SQLite v paměti):
  • R2-4  ``invite_code`` v query stringu se v access logu rediguje;
  • R2-7  ``password_reset.email_sent`` jen když e-mail opravdu odešel;
  • R2-6  bez e-mailu na pády se do logu zapíše OČIŠTĚNÝ obsah a věta nelže;
  • R2-8  ``IntegrityError`` ⇒ do logu jen typ + constraint (⛔ e-mail, hash),
          engine s ``hide_parameters``;
  • Z7-4  STUDY_MODE bez kódu ⇒ vlastní věta (⛔ „neplatný kód");
  • R2-5  smazání účtu vynuluje odkazy v pozvánkách domácnosti (⛔ maže, ⛔ oživí);
  • R2-10 / VV-S3 / VV-S4  výchozí hodnoty bez údajů majitele (servisní účet,
          uživatel 1, potvrzení soukromí);
  • R2-3  ``FIRST_ADMIN_EMAIL``: první účet jen s vyhrazeným e-mailem;
  • R2-2  pozvaný začne s NEověřeným e-mailem; ověřovací token ⛔ JWT;
  • štítek IOB bez jména osoby.
"""
from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest
from structlog.testing import capture_logs

from tests import _otisky_majitele as om

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test@localhost:5432/test")
os.environ.setdefault("JWT_SECRET_KEY", "run3-testovaci-klic-jen-pro-pytest-0123456789abcdef")
os.environ.setdefault("ENVIRONMENT", "test")

BACKEND = Path(__file__).resolve().parents[1]
REPO = BACKEND.parent


@pytest.fixture(scope="session")
def setup_schema():
    """No-op přepis DB fixtury z conftest.py — modul DB nepotřebuje."""
    yield


# ── R2-4 ────────────────────────────────────────────────────────────────────

def test_r2_4_invite_code_v_access_logu_redigovany_2026_10_29():
    from utils.access_log import REDACTED, redact_url_path

    out = redact_url_path("/api/v1/auth/register?invite_code=ABCD-EFGH-JKMN-PQRS&lang=cs")
    assert "ABCD" not in out
    assert f"invite_code={REDACTED}" in out and "lang=cs" in out


# ── R2-7 ────────────────────────────────────────────────────────────────────

class _Vysledek:
    def __init__(self, hodnota):
        self._h = hodnota

    def scalar_one_or_none(self):
        return self._h


class _FakeDb:
    def __init__(self, user):
        self._fronta = [_Vysledek(user), _Vysledek(None)]

    async def execute(self, *_a, **_k):
        return self._fronta.pop(0)

    def add(self, _o):
        pass

    async def commit(self):
        pass


def _request():
    return SimpleNamespace(client=SimpleNamespace(host="127.0.0.1"), headers={})


def test_r2_7_bez_smtp_neni_email_sent_2026_10_29(monkeypatch):
    import routers.password_reset as pr

    monkeypatch.setattr(pr, "smtp_nastaveno", lambda: False)
    user = SimpleNamespace(id=7, email="clen@example.test")
    with capture_logs() as logy:
        asyncio.run(pr.request_reset(pr.RequestResetRequest.model_construct(email="clen@example.test"),
                                     _request(), None, _FakeDb(user)))
    udalosti = [z["event"] for z in logy]
    assert "password_reset.smtp_not_configured" in udalosti
    assert "password_reset.email_sent" not in udalosti


def test_r2_7_s_smtp_email_sent_2026_10_29(monkeypatch):
    import routers.password_reset as pr

    monkeypatch.setattr(pr, "smtp_nastaveno", lambda: True)
    odeslano = []

    async def _send(msg, **kw):
        odeslano.append(msg["To"])

    monkeypatch.setattr(pr.aiosmtplib, "send", _send)
    user = SimpleNamespace(id=8, email="clen@example.test")
    with capture_logs() as logy:
        asyncio.run(pr.request_reset(pr.RequestResetRequest.model_construct(email="clen@example.test"),
                                     _request(), None, _FakeDb(user)))
    assert odeslano == ["clen@example.test"]
    assert "password_reset.email_sent" in [z["event"] for z in logy]


def test_r2_7_send_vraci_bool_2026_10_29(monkeypatch):
    import routers.password_reset as pr

    monkeypatch.setattr(pr, "smtp_nastaveno", lambda: False)
    assert asyncio.run(pr._send_reset_email("a@example.test", "tok")) is False


# ── R2-6 ────────────────────────────────────────────────────────────────────

def test_r2_6_bez_emailu_ocisteny_obsah_v_logu_2026_10_29():
    import routers.crash_report as cr

    report = cr.CrashReportRequest(
        app_version="1.40.0", platform="android", device="Pixel",
        error="StateError: user jan.novak@example.test token=abc123secret",
        stack_trace="#0 foo (package:mobile/x.dart:12:5)\n" * 400,
        extra="poznamka s volnym textem",
    )
    with capture_logs() as logy:
        cr._zaloguj_ocistene(report)
    zaznam = next(z for z in logy if z["event"] == "crash_report.logged_without_email")
    assert "jan.novak@example.test" not in zaznam["error"]
    assert "abc123secret" not in zaznam["error"]
    assert "StateError" in zaznam["error"]
    assert 0 < len(zaznam["stack_trace"]) <= cr.LOG_MAX_STACK
    assert "x.dart:12:5" in zaznam["stack_trace"]
    assert "device" not in zaznam and "extra" not in zaznam
    assert "only logged" not in cr.ZPRAVA_BEZ_EMAILU
    assert "server log" in cr.ZPRAVA_BEZ_EMAILU


# ── R2-8 ────────────────────────────────────────────────────────────────────

def test_r2_8_integrity_error_bez_emailu_a_hashe_2026_10_29():
    from sqlalchemy.exc import IntegrityError

    import main

    class _Asyncpg(Exception):
        constraint_name = "uq_users_email"

    orig = Exception('duplicate key value violates unique constraint "uq_users_email"\n'
                     "DETAIL:  Key (email)=(jan.novak@example.test) already exists.")
    orig.__cause__ = _Asyncpg()
    exc = IntegrityError("INSERT INTO users (email, hashed_password) VALUES ($1, $2)",
                         ("jan.novak@example.test", "$2b$12$tajnyhash"), orig)
    try:
        raise exc
    except IntegrityError as e:
        pole = main._popis_neosetrene_chyby(e)
    vse = repr(pole)
    assert "jan.novak" not in vse and "$2b$12$" not in vse
    assert pole["error_type"] == "IntegrityError"
    assert pole["constraint"] == "uq_users_email"
    assert "exc_info" not in pole
    jina = main._popis_neosetrene_chyby(ValueError("x"))
    assert jina == {"error": "x", "error_type": "ValueError", "exc_info": True}


def test_r2_8_engine_skryva_parametry_2026_10_29():
    src = (BACKEND / "database.py").read_text(encoding="utf-8")
    assert "hide_parameters=True" in src


# ── Z7-4 ────────────────────────────────────────────────────────────────────

def test_z7_4_study_bez_kodu_vlastni_veta_2026_10_29():
    from fastapi import HTTPException

    from services import auth_service as asvc

    class _Audit:
        def __init__(self):
            self.akce = []

        async def create(self, **kw):
            self.akce.append(kw["action"])

    class _Db:
        async def commit(self):
            pass

    s = asvc.AuthService.__new__(asvc.AuthService)
    s.db, s.audit_repo = _Db(), _Audit()
    req = SimpleNamespace(email="x@example.test", password="SilneHeslo123!", invite_code="  ")
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_study(req, None))
    assert e.value.status_code == 403
    assert e.value.detail == asvc.ZPRAVA_BEZ_KODU
    assert "Neplatný" not in e.value.detail
    assert s.audit_repo.akce == ["auth.register_study_missing_invite"]


# ── R2-5 (SQLite v paměti) ──────────────────────────────────────────────────

@pytest.fixture
async def sqlite_db():
    from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

    from models.base import Base
    from models.household_invite import HouseholdInvite

    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=[HouseholdInvite.__table__])
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


async def test_r2_5_smazani_clena_a_spravce_pozvanky_2026_10_29(sqlite_db):
    from sqlalchemy import select

    from models.household_invite import HouseholdInvite as HI
    from services import household_invite_service as hi

    ted = datetime.now(timezone.utc)
    pozde = ted + timedelta(days=5)
    sqlite_db.add_all([
        HI(id=1, code_hash="a" * 64, note="Jana (manželka)", created_by=1,
           used_by_user_id=5, used_at=ted, expires_at=pozde),           # použil člen 5
        HI(id=2, code_hash="b" * 64, note="Petr", created_by=5,
           expires_at=pozde),                                             # vydal 5, aktivní
        HI(id=3, code_hash="c" * 64, note="cizí", created_by=1,
           expires_at=pozde),                                             # netýká se
        HI(id=4, code_hash="d" * 64, note=None, created_by=1, revoked_by=5,
           revoked_at=ted, expires_at=pozde),                             # zrušil 5
    ])
    await sqlite_db.commit()

    pocty = await hi.anonymizuj_po_vymazu_uctu(sqlite_db, 5)
    await sqlite_db.commit()
    assert pocty == {"pouzite_clenem": 1, "zrusene_aktivni": 1,
                     "vydane_spravcem": 1, "zrusene_spravcem": 1}

    radky = {r.id: r for r in (await sqlite_db.execute(select(HI))).scalars().all()}
    assert len(radky) == 4                                   # ⛔ nic se nemaže
    assert radky[1].used_by_user_id is None and radky[1].note is None
    assert radky[1].used_at is not None
    assert hi.stav_pozvanky(radky[1]) == hi.STAV_POUZITA      # ⛔ znovu neožije
    assert radky[2].created_by is None and radky[2].note is None
    assert hi.stav_pozvanky(radky[2]) == hi.STAV_ZRUSENA
    assert radky[3].note == "cizí" and radky[3].created_by == 1
    assert radky[4].revoked_by is None


def test_r2_5_hard_delete_vola_anonymizaci_a_darovani_rozhodnuto_2026_10_29():
    src = (BACKEND / "services" / "data_subject_service.py").read_text(encoding="utf-8")
    i_anon = src.index("anonymizuj_po_vymazu_uctu(self.db, uid)")
    i_users = src.index("await self.db.execute(delete(User).where(User.id == uid))")
    assert i_anon < i_users                                  # ve stejné transakci, před users
    from services.donation import kategorie as K

    assert K.ROZHODNUTO.get("household_invites") == "nikdy"


# ── R2-10 / VV-S3 / VV-S4 ───────────────────────────────────────────────────

def test_vychozi_hodnoty_bez_udaju_majitele_2026_10_29():
    from config import Settings

    f = Settings.model_fields
    assert f["patient_ops_service_accounts"].default == ""
    assert f["status_user_id"].default is None
    assert f["model_shadow_user_id"].default is None
    assert f["privacy_review_confirmed_for"].default == 0
    assert f["privacy_review_confirmed_on"].default == ""
    assert f["privacy_review_confirmed_ref"].default == ""
    assert f["first_admin_email"].default == ""


@pytest.mark.parametrize("hodnota,cekam", [("", None), ("  ", None), ("1", 1), ("42", 42)])
def test_vv_s3_prazdne_env_je_nenastaveno_2026_10_29(monkeypatch, hodnota, cekam):
    from config import Settings

    monkeypatch.setenv("STATUS_USER_ID", hodnota)
    monkeypatch.setenv("MODEL_SHADOW_USER_ID", hodnota)
    s = Settings(_env_file=None)
    assert s.status_user_id == cekam and s.model_shadow_user_id == cekam


def test_vv_s3_shadow_bez_uctu_nic_nedela_2026_10_29(monkeypatch):
    from config import settings
    from services import model_shadow_service as svc

    monkeypatch.setattr(settings, "model_shadow_user_id", None)
    assert svc.shadow_user_id() is None
    assert asyncio.run(svc.run_shadow_cycle(object())) == 0
    assert asyncio.run(svc.run_actual_fill(object())) == 0
    monkeypatch.setattr(settings, "model_shadow_user_id", 1)
    assert svc.shadow_user_id() == 1
    assert not hasattr(svc, "SHADOW_USER_ID")


def test_vv_s3_tik_bez_uctu_rekne_proc_jednou_2026_10_29(monkeypatch):
    from config import settings
    from tasks import model_shadow_sync as t

    monkeypatch.setattr(settings, "model_shadow_enabled", True)
    monkeypatch.setattr(settings, "model_shadow_user_id", None)
    monkeypatch.setattr(t, "_hlaseno_bez_uctu", False)
    with capture_logs() as logy:
        assert asyncio.run(t._run_once()) == 0
        assert asyncio.run(t._run_once()) == 0
    skip = [z for z in logy if z["event"] == "model_shadow.skipped"]
    assert len(skip) == 1 and skip[0]["reason"] == "shadow_user_not_configured"


def test_vv_s3_nikde_natvrdo_uzivatel_1_2026_10_29():
    for rel in ("tasks/model_shadow_sync.py", "services/model_shadow_service.py",
                "routers/model_shadow.py", "services/admin_dashboard_service.py"):
        src = (BACKEND / rel).read_text(encoding="utf-8")
        assert "SHADOW_USER_ID = 1" not in src, rel
        assert "== SHADOW_USER_ID" not in src, rel


def test_env_example_zna_nove_promenne_2026_10_29():
    text = (REPO / ".env.example").read_text(encoding="utf-8")
    for klic in ("MODEL_SHADOW_USER_ID", "STATUS_USER_ID", "FIRST_ADMIN_EMAIL",
                 "PATIENT_OPS_SERVICE_ACCOUNTS", "PRIVACY_REVIEW_CONFIRMED_FOR"):
        assert f"# {klic}=" in text, klic
    # ⭐ F0 A (majitel 3. 11. 2026): LAN IP majitele jen jako otisk
    assert om.LAN_IP not in om.najdi(text, {om.LAN_IP})
    assert "admin@dashboard.cz" not in text


# ── R2-3 ────────────────────────────────────────────────────────────────────

class _AuditSpy:
    def __init__(self):
        self.akce = []

    async def create(self, **kw):
        self.akce.append(kw["action"])


def _sluzba_prazdny_server(monkeypatch):
    from services import auth_service as asvc
    from services import household_invite_service as hi

    async def _prazdny(_db):
        return True

    monkeypatch.setattr(hi, "server_je_prazdny_pod_zamkem", _prazdny)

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
    # ⭐ R3-8 (31. 10. 2026): první správce jen s instalačním kódem z logu ⇒
    # testy R2-3 (e-mail) ho posílají v `invite_code`; bez kódu viz
    # `test_r3_8_setup_token_2026_10_31.py`.
    from services import setup_token_service as st

    kod = st.vytvor()
    monkeypatch.setattr(st, "_otisk", st._otisk)  # po testu se obnoví
    return s, zalozeno, kod


def test_r2_3_jiny_email_na_prazdnem_serveru_403_2026_10_29(monkeypatch):
    from fastapi import HTTPException

    from config import settings
    from services import auth_service as asvc

    monkeypatch.setattr(settings, "first_admin_email", "Spravce@Example.test")
    s, zalozeno, kod = _sluzba_prazdny_server(monkeypatch)
    req = SimpleNamespace(email="utocnik@example.test", password="SilneHeslo123!",
                          invite_code=kod)
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(req, None))
    assert e.value.status_code == 403
    assert e.value.detail == asvc.ZPRAVA_PRVNI_SPRAVCE_JINY_EMAIL
    assert "Spravce" not in e.value.detail and "example" not in e.value.detail
    assert zalozeno == []
    assert s.audit_repo.akce == ["auth.register_first_admin_rejected"]


def test_r2_3_vyhrazeny_email_zalozi_spravce_2026_10_29(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "first_admin_email", "Spravce@Example.test")
    s, zalozeno, kod = _sluzba_prazdny_server(monkeypatch)
    req = SimpleNamespace(email=" spravce@example.TEST ", password="SilneHeslo123!",
                          invite_code=kod)
    assert asyncio.run(s.register_first_admin(req, None)) is True
    assert zalozeno and zalozeno[0][1]["is_admin"] is True


def test_r2_3_bez_nastaveni_dosavadni_chovani_2026_10_29(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "first_admin_email", "")
    s, zalozeno, kod = _sluzba_prazdny_server(monkeypatch)
    req = SimpleNamespace(email="kdokoli@example.test", password="SilneHeslo123!",
                          invite_code=kod)
    assert asyncio.run(s.register_first_admin(req, None)) is True


def test_r2_3_start_varuje_bez_ochrany_2026_10_29(monkeypatch):
    import seed
    from config import settings

    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(settings, "first_admin_email", "")
    with capture_logs() as logy:
        asyncio.run(seed._seed(None))
    assert "seed.first_admin_unprotected" in [z["event"] for z in logy]
    monkeypatch.setattr(settings, "first_admin_email", "spravce@example.test")
    with capture_logs() as logy:
        asyncio.run(seed._seed(None))
    assert "seed.first_admin_unprotected" not in [z["event"] for z in logy]


# ── R2-2: ověření e-mailu ───────────────────────────────────────────────────

def test_r2_2_pozvany_zacina_neovereny_2026_10_29():
    src = (BACKEND / "services" / "auth_service.py").read_text(encoding="utf-8")
    assert 'created_via="household_invite", email_verified=False' in src
    assert 'created_via="household_invite", email_verified=True' not in src
    assert "naplanuj_overeni(user.id, user.email)" in src


def test_r2_2_token_overeni_neni_prihlaseni_2026_10_29():
    from fastapi import HTTPException

    from services import auth_service as asvc
    from services import email_verification_service as ev

    tok = ev.vytvor_token(5, "Clen@Example.test")
    assert ev.token_plati_pro(tok, 5, "clen@example.test")
    assert not ev.token_plati_pro(tok, 5, "jiny@example.test")   # změna e-mailu
    assert not ev.token_plati_pro(tok, 6, "clen@example.test")
    prosly = ev.vytvor_token(5, "clen@example.test", ted=0)
    assert not ev.token_plati_pro(prosly, 5, "clen@example.test")
    assert ev.rozeber_token("x.y.z") is None
    # ⛔ jako Bearer token nefunguje (není to JWT)
    s = asvc.AuthService.__new__(asvc.AuthService)
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.get_current_user_from_token(tok))
    assert e.value.status_code == 401


def test_r2_2_bez_smtp_rekne_proc_2026_10_29(monkeypatch):
    import routers.password_reset as pr
    from services import email_verification_service as ev

    monkeypatch.setattr(pr, "smtp_nastaveno", lambda: False)
    with capture_logs() as logy:
        assert asyncio.run(ev.posli_overeni(5, "clen@example.test")) == ev.DUVOD_SMTP
    z = next(z for z in logy if z["event"] == "auth.email_verification_not_sent")
    assert z["reason"] == ev.DUVOD_SMTP and "email" not in z


def test_r2_2_overeni_nic_neblokuje_2026_10_29():
    """⛔ Přihlášení ani přístup k datům na `email_verified` nečekají (alarmy jsou
    v telefonu) — pojistka, ať tam někdo blokaci nepřidá potichu."""
    for rel in ("services/auth_service.py", "routers/auth.py", "utils/consent_gate.py"):
        src = (BACKEND / rel).read_text(encoding="utf-8")
        assert "if not user.email_verified" not in src.replace(
            "    if not user.email_verified:\n        user.email_verified = True", ""), rel


# ── štítek IOB ──────────────────────────────────────────────────────────────

def test_stitek_iob_bez_jmena_osoby_2026_10_29():
    from services import iob_parametry as ip

    # ⭐ F0 A (majitel 3. 11. 2026): jméno a příjmení majitele jen jako otisky
    nalezene = om.najdi(ip.SABLONA_V1_SCHVALIL, {om.JMENO, om.PRIJMENI})
    assert not nalezene, om.popis(nalezene)
    assert ip.SABLONA_V1_SCHVALIL.startswith("provozovatel instance")
    assert ip.SABLONA_V1 == {
        "fiasp": {"dia": 360, "peak": 55}, "lyumjev": {"dia": 360, "peak": 55},
        "humalog": {"dia": 360, "peak": 75}, "apidra": {"dia": 360, "peak": 75},
        "novorapid": {"dia": 360, "peak": 75}, "other": {"dia": 360, "peak": 75},
    }
