"""Ověření e-mailu při registraci — rozhodnutí a pojistka (2026-08-28).

NÁLEZ
-----
``users.email_verified`` existuje, ale NIC ho nevynucuje: ``AuthService.register``
ho nechává ``False`` a ``login`` se na něj nedívá. U VEŘEJNÉ registrace to
znamená, že si kdokoli založí účet na cizí e-mail — a e-mail je tady zároveň
login i cesta k resetu hesla.

ROZHODNUTÍ (viz shrnutí v BACKLOG.md)
------------------------------------
Prvního testera zve provozovatel osobně, takže se NESTAVÍ celý ověřovací tok.
Místo toho:

  * pozvaný tester jde cestou ``study_mode`` (invite-only). Kontrolu adresy tam
    supluje JEDNORÁZOVÝ zvací kód doručený mimo aplikaci → účet dostane
    ``email_verified=True``;
  * self-signup zůstává ``email_verified=False``;
  * a VEŘEJNOU registraci nejde omylem zapnout: ``enable_registration=True``
    nově vyžaduje ``email_verification_enabled=True`` (guard v ``config.py``,
    backend jinak NENASTARTUJE).

Tenhle soubor hlídá, že to platí i po budoucích úpravách.
"""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from models.user import User


# ── config guard ─────────────────────────────────────────────────────────────

def test_public_registration_requires_email_verification_flag():
    from config import Settings

    with pytest.raises(Exception) as exc:
        Settings(
            environment="development",
            enable_registration=True,
            consent_enforced=True,
            email_verification_enabled=False,
            study_mode=False,
        )
    assert "EMAIL_VERIFICATION_ENABLED" in str(exc.value)


def test_invite_only_study_mode_is_not_blocked_by_the_guard():
    """Pozvaný tester musí projít — jinak by pojistka zablokovala i to,
    co je bezpečné."""
    from config import Settings

    s = Settings(
        environment="development",
        enable_registration=False,
        study_mode=True,
        consent_enforced=False,
        email_verification_enabled=False,
    )
    assert s.study_mode is True


def test_email_verification_is_off_by_default():
    """Sanity: flag je jen POJISTKA, ne tvrzení, že ověření existuje."""
    from config import Settings

    assert Settings.model_fields["email_verification_enabled"].default is False


# ── chování registrace ───────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_study_invite_registration_marks_email_verified(db, monkeypatch):
    from config import settings as cfg
    from models.study_invite import StudyInvite
    from services.auth_service import AuthService
    from services.study_invite_service import hash_code

    monkeypatch.setattr(cfg, "study_mode", True, raising=False)

    code = f"INV-{uuid.uuid4().hex[:8].upper()}"
    db.add(StudyInvite(code_hash=hash_code(code)))
    await db.flush()

    email = f"tester-{uuid.uuid4().hex[:6]}@glucobite.local"
    req = type(
        "Req", (), {"email": email, "password": "TesterHeslo123!",
                    "invite_code": code, "timezone": "Europe/Prague", "locale": "cs"}
    )()
    await AuthService(db).register_study(req)

    user = (await db.execute(select(User).where(User.email == email))).scalar_one()
    assert user.created_via == "study_invite"
    assert user.email_verified is True, (
        "Zvací kód doručený osobně je to, co u pozvaného testera nahrazuje "
        "ověřovací e-mail — účet má být označen jako ověřený."
    )


@pytest.mark.asyncio
async def test_self_signup_leaves_email_unverified(db, monkeypatch):
    """Self-signup NESMÍ tvrdit, že je e-mail ověřený — ověřovací tok neexistuje."""
    from config import settings as cfg
    from services.auth_service import AuthService

    monkeypatch.setattr(cfg, "enable_registration", True, raising=False)

    email = f"self-{uuid.uuid4().hex[:6]}@glucobite.local"
    req = type(
        "Req", (), {"email": email, "password": "TesterHeslo123!",
                    "timezone": "Europe/Prague", "locale": "cs"}
    )()
    await AuthService(db).register(req)

    user = (await db.execute(select(User).where(User.email == email))).scalar_one()
    assert user.created_via == "self_signup"
    assert user.email_verified is False
