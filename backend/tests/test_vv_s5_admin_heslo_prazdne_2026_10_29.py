"""⭐ VV-S5 / VV-R1 (29. 10. 2026) — prázdné ``ADMIN_PASSWORD`` = první registrovaný je správce.

Majitel 28. 10. 2026 doslova: *„ok jak doporucujes, admin password prazdne = prvni spravce“*.

Dnes spadne (prázdné heslo v production shodí start; seed by založil správce
s prázdným heslem a obsadil prázdný server) → po opravě projde:
  • prázdné heslo ⇒ start projde, seed správce se NEzaloží, první registrace = správce;
  • nastavené heslo ⇒ seed správce jako dřív; slabé nastavené heslo dál blokuje production.

Statické testy (bez DB): ``pytest --noconftest -k "not db"``. DB test běží ve Zkušebně.
"""
from __future__ import annotations

import asyncio
import os
import uuid

import pytest

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://test@localhost:5432/test")
os.environ.setdefault("JWT_SECRET_KEY", "vv-s5-testovaci-klic-jen-pro-pytest-0123456789abcdef")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

from pydantic import ValidationError  # noqa: E402

import seed as seed_mod  # noqa: E402
from config import Settings, settings  # noqa: E402

_JWT = "9f3c1a7e5b2d8f4a6c0e9b1d3f5a7c2e" * 2
_DB_URL = "postgresql+asyncpg://glucobite:Xk9mQ2pLr7vWnZ4t@db:5432/glucobite"
_PW = "SilneHeslo123!"


def _nastaveni(**kw):
    base = dict(
        _env_file=None, environment="production", database_url=_DB_URL,
        jwt_secret_key=_JWT, admin_password="Kv7#pQz9!wXr4@Nb",
        status_api_key="", garmin_encryption_key="",
    )
    base.update(kw)
    return Settings(**base)


class _FalesnaDB:
    """Zapisuje, co by seed vložil (bez PostgreSQL)."""

    def __init__(self):
        self.pridano = []
        self._id = 0
        self.commitnuto = False

    def add(self, obj):
        self.pridano.append(obj)

    async def flush(self):
        for o in self.pridano:
            if getattr(o, "id", None) is None:
                self._id += 1
                o.id = self._id

    async def commit(self):
        self.commitnuto = True


# ── config ──────────────────────────────────────────────────────────────────

def test_prazdne_heslo_neblokuje_start_v_production_2026_10_29():
    assert _nastaveni(admin_password="").admin_password == ""


def test_nastavene_slabe_heslo_dal_blokuje_production_2026_10_29():
    with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
        _nastaveni(admin_password="CHANGE_ME_strong_password")


# ── seed ────────────────────────────────────────────────────────────────────

def test_prazdne_heslo_seed_spravce_nezaklada_2026_10_29(monkeypatch):
    monkeypatch.setattr(settings, "admin_password", "")
    assert seed_mod.admin_seed_vypnut() is True
    db = _FalesnaDB()
    asyncio.run(seed_mod._seed(db))
    assert db.pridano == []  # ⛔ žádný správce s prázdným heslem, server zůstane prázdný
    assert db.commitnuto is False


def test_heslo_z_mezer_je_prazdne_2026_10_29(monkeypatch):
    monkeypatch.setattr(settings, "admin_password", "   ")
    assert seed_mod.admin_seed_vypnut() is True


def test_nastavene_heslo_seed_zalozi_spravce_jako_driv_2026_10_29(monkeypatch):
    from models.user import User

    monkeypatch.setattr(settings, "admin_password", _PW)
    monkeypatch.setattr(settings, "admin_email", "Admin@GlucoBite.local")
    assert seed_mod.admin_seed_vypnut() is False
    db = _FalesnaDB()
    asyncio.run(seed_mod._seed(db))
    spravci = [o for o in db.pridano if isinstance(o, User)]
    assert len(spravci) == 1
    assert spravci[0].is_admin is True and spravci[0].username == "admin"
    assert spravci[0].email == "admin@glucobite.local"
    assert spravci[0].hashed_password and spravci[0].hashed_password != _PW
    assert db.commitnuto is True


# ── DB (Zkušebna): bez seedu je první registrace správce ────────────────────

@pytest.mark.asyncio
async def test_db_prazdne_heslo_bez_seedu_prvni_registrace_spravce_2026_10_29(
    client, db, monkeypatch,
):
    from sqlalchemy import select

    from middleware import rate_limit
    from models.user import User
    from services import household_invite_service as hi

    monkeypatch.setattr(settings, "admin_password", "")
    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    rate_limit._buckets.clear()

    puvodni = {r[0] for r in (await db.execute(select(User.id))).all()}

    async def _nejaky_novy(session):
        ids = {r[0] for r in (await session.execute(select(User.id))).all()}
        return bool(ids - puvodni)

    monkeypatch.setattr(hi, "_nejaky_uzivatel", _nejaky_novy)

    await seed_mod._seed(db)  # prázdné heslo ⇒ nic
    assert {r[0] for r in (await db.execute(select(User.id))).all()} == puvodni

    # ⭐ R3-8 (31. 10. 2026): start prázdného serveru vypíše instalační kód do
    # logu; první účet ho zadá do pole „Kód pozvánky“ (`invite_code`).
    from structlog.testing import capture_logs

    from services import setup_token_service as st

    with capture_logs() as logy:
        seed_mod.vypis_instalacni_kod()
    kod = next(z["setup_kod"] for z in logy if z["event"] == "seed.first_admin_setup_token")

    email = f"s5_{uuid.uuid4().hex[:10]}@glucobite.local"
    r = await client.post("/api/v1/auth/register",
                          json={"email": email, "password": _PW, "invite_code": kod})
    st.zanikni()
    assert r.status_code == 202, r.text
    u = (await db.execute(select(User).where(User.email == email))).scalar_one()
    assert u.is_admin is True and u.created_via == "first_admin"
    rate_limit._buckets.clear()
