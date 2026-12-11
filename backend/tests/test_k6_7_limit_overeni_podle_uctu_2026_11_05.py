"""⭐ K6-7 (RUN8 A16, 5. 11. 2026): limit R3-9 „poslat znovu ověřovací e-mail“
nejen podle IP, ale i podle ÚČTU / E-MAILU.

Dnes (před opravou) hlídá ``POST /api/v1/auth/resend-verification`` jen IP
(3 / min) ⇒ kdo střídá IP (mobilní síť, VPN), může jednomu člověku poslat
neomezeně ověřovacích e-mailů (e-mailový bombing vlastní schránky / SMTP kvóta
serveru). Po opravě: nejvýš 3 odeslání za hodinu na účet (a na e-mail), i když
každý požadavek přijde z jiné IP. Jiný účet tím omezen není.

⛔ Pod pytestem se pošta nikdy neposílá (``naplanuj_overeni`` se jen zachytí).
"""
import pytest

from models.user import User
from utils.security import hash_password

URL = "/api/v1/auth/resend-verification"


@pytest.fixture
def zachyceno(monkeypatch):
    from services import email_verification_service as ev

    volano = []
    monkeypatch.setattr(ev, "naplanuj_overeni", lambda uid, email: volano.append((uid, email)))
    monkeypatch.setattr(ev, "proc_nelze_poslat", lambda: None)
    return volano


@pytest.fixture
def limit_zapnuty(monkeypatch):
    """Limiter je pod ENVIRONMENT=test vypnutý ⇒ zapnout až v těle testu."""
    from middleware import rate_limit

    def zapni():
        monkeypatch.setattr(rate_limit, "_ENABLED", True)
        monkeypatch.setattr(rate_limit, "_buckets", {})

    return zapni


async def _prihlas(client, email, heslo):
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": heslo})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_k6_7_jiny_ip_kazdy_pozadavek_ucet_presto_omezen_2026_11_05(
    client, db, test_user, auth_headers, zachyceno, limit_zapnuty
):
    test_user.email_verified = False
    await db.flush()
    limit_zapnuty()
    kody = []
    for i in range(5):
        h = dict(auth_headers)
        h["X-Real-IP"] = f"203.0.113.{10 + i}"  # každý pokus jiná IP
        r = await client.post(URL, headers=h)
        kody.append(r.status_code)
    assert kody[:3] == [200, 200, 200], kody
    assert kody[3:] == [429, 429], kody  # dnes: [200, 200] (jen IP limit)
    assert len(zachyceno) == 3


async def test_k6_7_jiny_ucet_neni_omezen_2026_11_05(
    client, db, test_user, auth_headers, zachyceno, limit_zapnuty
):
    test_user.email_verified = False
    druhy = User(email="druhy-k67@glucobite.local", username="druhy_k67",
                 hashed_password=hash_password("DruheHeslo123!"), is_active=True,
                 email_verified=False)
    db.add(druhy)
    await db.flush()
    h2 = await _prihlas(client, "druhy-k67@glucobite.local", "DruheHeslo123!")
    limit_zapnuty()
    for i in range(4):
        h = dict(auth_headers)
        h["X-Real-IP"] = f"198.51.100.{i + 1}"
        await client.post(URL, headers=h)
    h2 = dict(h2)
    h2["X-Real-IP"] = "198.51.100.200"
    r = await client.post(URL, headers=h2)
    assert r.status_code == 200, r.text
    assert (druhy.id, druhy.email) in zachyceno


async def test_k6_7_overeny_ucet_limit_nespotrebuje_2026_11_05(
    client, db, test_user, auth_headers, zachyceno, limit_zapnuty
):
    """„Už ověřeno“ nic neposílá ⇒ nesmí ubírat z limitu na účet."""
    test_user.email_verified = True
    await db.flush()
    limit_zapnuty()
    for i in range(5):
        h = dict(auth_headers)
        h["X-Real-IP"] = f"192.0.2.{i + 1}"
        r = await client.post(URL, headers=h)
        assert r.status_code == 200
        assert r.json()["status"] == "already_verified"
    assert zachyceno == []


def test_k6_7_klic_limitu_nenese_e_mail_v_citelne_podobe_2026_11_05():
    """Klíče limiteru žijí v paměti a mohou skončit v diagnostice ⇒ e-mail jen jako otisk."""
    from middleware import rate_limit

    klice = rate_limit.klice_limitu_overeni(42, "Nekdo@Example.org")
    assert any("42" in k for k in klice)
    assert all("nekdo" not in k.lower() and "example" not in k.lower() for k in klice)
    # stejný e-mail jinou velikostí písmen = stejný klíč
    assert klice == rate_limit.klice_limitu_overeni(42, "nekdo@example.org")
