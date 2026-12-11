"""🔐 B-4 (KONTROLA-VLNA-SYAI-R1-SERVER, 28. 10. 2026): reset hesla ⛔ nesmí
zapsat do logu celý e-mail (ZK-5 opravil jen přihlášení).

Kde se logovalo celé pole:
  * ``password_reset.request_received`` — veřejný endpoint, KAŽDÉ volání
    (i neexistující adresa, i heslo omylem v poli e-mailu);
  * ``password_reset.smtp_not_configured`` — „Tvůj server" bez SMTP, při
    každém resetu;
  * ``password_reset.email_failed`` — ``str(exc)`` od SMTP serveru adresu
    obsahuje (``<adresa>: Recipient address rejected``).

dnes spadne (v logu celý e-mail) → po opravě projde (jen ``t***@domena``).
"""
import asyncio

import pytest
from httpx import AsyncClient

import routers.password_reset as pr


class _ZachytLogu:
    def __init__(self):
        self.zaznamy = []

    def _zapis(self, event, **kw):
        self.zaznamy.append((event, kw))

    info = warning = error = _zapis

    def __getattr__(self, _name):
        return lambda *a, **kw: None


TAJNY_LOCAL = "tajny.uzivatel"
TAJNY = f"{TAJNY_LOCAL}@example.com"


def test_bez_emailu_zamaskuje_adresu_v_textu_chyby_2026_10_28():
    text = f"(550, '5.1.1 <{TAJNY}>: Recipient address rejected')"
    vystup = pr._bez_emailu(text)
    assert TAJNY_LOCAL not in vystup
    assert "t***@example.com" in vystup
    assert "Recipient address rejected" in vystup
    assert pr._bez_emailu("Connection timed out") == "Connection timed out"
    assert pr._bez_emailu("") == ""


def test_bez_smtp_loguje_jen_maskovany_email_2026_10_28(monkeypatch):
    zachyt = _ZachytLogu()
    monkeypatch.setattr(pr, "logger", zachyt)
    monkeypatch.setattr(pr, "SMTP_USER", "")
    monkeypatch.setattr(pr, "SMTP_PASSWORD", "")

    asyncio.run(pr._send_reset_email(TAJNY, "token-xyz"))

    zaznam = [kw for ev, kw in zachyt.zaznamy if ev == "password_reset.smtp_not_configured"]
    assert len(zaznam) == 1
    assert zaznam[0]["user_email"] == "t***@example.com"
    assert TAJNY_LOCAL not in repr(zachyt.zaznamy)
    assert "token-xyz" not in repr(zachyt.zaznamy)


@pytest.mark.asyncio
async def test_zadost_o_reset_loguje_jen_maskovany_email_2026_10_28(
    client: AsyncClient, monkeypatch
):
    zachyt = _ZachytLogu()
    monkeypatch.setattr(pr, "logger", zachyt)
    # Heslo omylem v poli e-mailu (má tvar adresy) — účet neexistuje.
    tajne = "hesloomylem123@example.org"

    resp = await client.post("/api/v1/auth/request-reset", json={"email": tajne})

    assert resp.status_code == 200
    prijato = [kw for ev, kw in zachyt.zaznamy if ev == "password_reset.request_received"]
    assert len(prijato) == 1
    assert prijato[0]["email"].lower() == "h***@example.org"
    assert "hesloomylem123" not in repr(zachyt.zaznamy).lower()


@pytest.mark.asyncio
async def test_chyba_smtp_neloguje_celou_adresu_2026_10_28(
    client: AsyncClient, db, monkeypatch
):
    from models.user import User
    from utils.security import hash_password

    db.add(User(
        email=TAJNY, username="reset_b4_2026_10_28",
        hashed_password=hash_password("TestPassword123!"), is_active=True,
    ))
    await db.flush()

    zachyt = _ZachytLogu()
    monkeypatch.setattr(pr, "logger", zachyt)

    async def _smtp_odmitl(user_email, token):
        raise RuntimeError(f"(550, '5.1.1 <{user_email}>: Recipient address rejected')")

    monkeypatch.setattr(pr, "_send_reset_email", _smtp_odmitl)

    resp = await client.post("/api/v1/auth/request-reset", json={"email": TAJNY})

    assert resp.status_code == 200
    selhani = [kw for ev, kw in zachyt.zaznamy if ev == "password_reset.email_failed"]
    assert len(selhani) == 1
    assert selhani[0]["error_type"] == "RuntimeError"
    assert "t***@example.com" in selhani[0]["error"]
    assert "Recipient address rejected" in selhani[0]["error"]
    assert TAJNY_LOCAL not in repr(zachyt.zaznamy).lower()
