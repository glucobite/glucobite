"""⭐ R3-9 (3. 11. 2026): „požádejte o nový odkaz“, ale znovu poslat nešlo.

``POST /api/v1/auth/resend-verification`` — jen PŘIHLÁŠENÝ uživatel, pro sebe.
Dnes spadne (endpoint neexistuje ⇒ 404) → po opravě projde.
⛔ Pod pytestem se pošta nikdy neposílá (``naplanuj_overeni`` se tu jen zachytí).
"""
import pytest

URL = "/api/v1/auth/resend-verification"


@pytest.fixture
def zachyceno(monkeypatch):
    from services import email_verification_service as ev

    volano = []
    monkeypatch.setattr(ev, "naplanuj_overeni", lambda uid, email: volano.append((uid, email)))
    return volano


async def test_r3_9_neovereny_dostane_novy_odkaz_2026_11_03(
    client, db, test_user, auth_headers, zachyceno, monkeypatch
):
    from services import email_verification_service as ev

    monkeypatch.setattr(ev, "proc_nelze_poslat", lambda: None)
    test_user.email_verified = False
    await db.flush()
    r = await client.post(URL, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "scheduled"
    assert zachyceno == [(test_user.id, test_user.email)]


async def test_r3_9_overeny_nic_neposila_2026_11_03(
    client, db, test_user, auth_headers, zachyceno
):
    test_user.email_verified = True
    await db.flush()
    r = await client.post(URL, headers=auth_headers)
    assert r.status_code == 200
    assert r.json()["status"] == "already_verified"
    assert zachyceno == []


async def test_r3_9_bez_smtp_rekne_proc_2026_11_03(
    client, db, test_user, auth_headers, zachyceno, monkeypatch
):
    from services import email_verification_service as ev

    monkeypatch.setattr(ev, "proc_nelze_poslat", lambda: ev.DUVOD_SMTP)
    test_user.email_verified = False
    await db.flush()
    r = await client.post(URL, headers=auth_headers)
    assert r.status_code == 503
    assert r.json()["reason"] == "smtp_not_configured"  # DK11: proč, ⛔ hodnoty
    assert zachyceno == []


async def test_r3_9_anonym_nesmi_2026_11_03(client, zachyceno):
    r = await client.post(URL)
    assert r.status_code in (401, 403)
    assert zachyceno == []
