"""⭐ K-RUN3-1 (RUN8 B3 a, 5. 11. 2026): ověření e-mailu až tlačítkem „Potvrdit“.

🪤 Odkaz v e-mailu (R2-2) byl GET, který rovnou nastavil ``email_verified`` ⇒
skener pošty / náhled odkazu (Outlook SafeLinks, antiviry, náhledy v chatu)
odkaz otevře sám a účet se „ověří“ bez člověka ⇒ příznak lže.

Rozhodnutí majitele 5. 11. 2026: **B3 a** — odkaz jen OTEVŘE stránku, ověří až
tlačítko „Potvrdit“ (POST se stejným tokenem). GET nic nemění.

Dnes spadne (GET ověří sám, POST neexistuje ⇒ 405) → po opravě projde.
⛔ Pod pytestem se pošta nikdy neposílá.
"""
import re

import pytest

from models.user import User
from utils.security import hash_password

URL = "/api/v1/auth/verify-email"


@pytest.fixture
async def neovereny(db):
    u = User(email="overit-k-run3-1@glucobite.local", username="overit_krun31",
             hashed_password=hash_password("OveritHeslo123!"), is_active=True,
             email_verified=False)
    db.add(u)
    await db.flush()
    return u


def _token(u):
    from services import email_verification_service as ev

    return ev.vytvor_token(u.id, u.email)


async def test_k_run3_1_get_jen_ukaze_tlacitko_nic_neoveri_2026_11_05(client, db, neovereny):
    r = await client.get(URL, params={"token": _token(neovereny)})
    assert r.status_code == 200, r.text
    await db.refresh(neovereny)
    assert neovereny.email_verified is False  # dnes: True (skener by ověřil sám)
    html = r.text
    assert "Potvrdit" in html and "Confirm" in html
    form = re.search(r"<form[^>]*>", html)
    assert form, html
    f = form.group(0)
    assert 'method="post"' in f
    # ⭐ nginx (SECOPS10) odmítá na /api/ tělo application/x-www-form-urlencoded
    # (415) ⇒ formulář nesmí poslat výchozí enctype; text/plain bez polí projde.
    assert 'enctype="text/plain"' in f
    assert "verify-email?token=" in f
    # ⛔ token přes Referer jinam ne; ⛔ žádný skript (CSP script-src 'self')
    assert 'name="referrer" content="no-referrer"' in html
    assert "<script" not in html.lower()


async def test_k_run3_1_post_overi_a_je_idempotentni_2026_11_05(client, db, neovereny):
    t = _token(neovereny)
    r = await client.post(URL, params={"token": t}, headers={"Content-Type": "text/plain"})
    assert r.status_code == 200, r.text
    assert "ověřený" in r.text
    await db.refresh(neovereny)
    assert neovereny.email_verified is True
    # druhé stisknutí (dvojklik, Zpět + znovu) = stejná odpověď, žádná chyba
    r2 = await client.post(URL, params={"token": t}, headers={"Content-Type": "text/plain"})
    assert r2.status_code == 200
    assert "ověřený" in r2.text


async def test_k_run3_1_post_neplatny_token_400_2026_11_05(client, db, neovereny):
    r = await client.post(URL, params={"token": "1.2.3"})
    assert r.status_code == 400
    assert "neplatný" in r.text
    await db.refresh(neovereny)
    assert neovereny.email_verified is False


async def test_k_run3_1_get_neplatny_token_bez_tlacitka_2026_11_05(client):
    r = await client.get(URL, params={"token": "1.2.3"})
    assert r.status_code == 400
    assert "<form" not in r.text


async def test_k_run3_1_get_uz_overeny_bez_tlacitka_2026_11_05(client, db, neovereny):
    neovereny.email_verified = True
    await db.flush()
    r = await client.get(URL, params={"token": _token(neovereny)})
    assert r.status_code == 200
    assert "<form" not in r.text
    assert "ověřený" in r.text


async def test_k_run3_1_stranka_nenese_token_do_logu_2026_11_05(client, db, neovereny, capsys):
    """⛔ Token se nikdy nezapisuje do logu aplikace (GET ani POST)."""
    t = _token(neovereny)
    await client.get(URL, params={"token": t})
    await client.post(URL, params={"token": t})
    out = capsys.readouterr()
    assert t.split(".")[2] not in out.out + out.err


async def test_k_run3_1_e_mail_rika_stisknete_potvrdit_2026_11_05(monkeypatch):
    """Text e-mailu musí říct, že po otevření odkazu je třeba stisknout „Potvrdit“."""
    import aiosmtplib

    from services import email_verification_service as ev

    poslano = []

    async def _falesne_send(msg, **_kw):
        poslano.append(msg)

    monkeypatch.setattr(ev, "proc_nelze_poslat", lambda: None)
    monkeypatch.setattr(ev, "_verejna_adresa", lambda: "https://glucobite.example")
    monkeypatch.setattr(aiosmtplib, "send", _falesne_send)
    assert await ev.posli_overeni(7, "nekdo@glucobite.example") is None
    telo = poslano[0].get_content()
    assert "Potvrdit" in telo
    assert "Confirm" in telo


# ── nginx: POST tlačítka musí projít i přes produkční nginx a vzor pro cizí servery ──
from tests import _cesty_repa as cr  # noqa: E402

# G-2 (19. 11. 2026): každá nginx konfigurace, která v repu je — soukromé: produkce i vzor,
# veřejný export: vzor (``tests/_cesty_repa.py``; produkce se v soukromém repu vyžaduje níž).
_NGINXY = cr.nginx_konfigurace()


def test_k_run3_1_nginx_konfigurace_v_repu_2026_11_19():
    assert cr.NGINX_VZOR in _NGINXY
    if cr.SOUKROME_REPO:
        assert cr.NGINX_PRODUKCE in _NGINXY


def _map(text: str, hlavicka: str) -> list[tuple[str, str]]:
    i = text.index(hlavicka)
    blok = text[text.index("{", i) + 1: text.index("}", i)]
    pravidla = []
    for r in blok.splitlines():
        r = r.split("#", 1)[0].strip().rstrip(";").strip()
        if not r:
            continue
        klic, hodnota = r.rsplit(None, 1)
        pravidla.append((klic.strip('"'), hodnota))
    return pravidla


def _vyhodnot(pravidla, vstup: str) -> str:
    """Zjednodušené nginx `map`: první shodný regulární výraz, jinak default."""
    default = "0"
    for klic, hodnota in pravidla:
        if klic == "default":
            default = hodnota
            continue
        if klic.startswith("~*"):
            if re.search(klic[2:], vstup, re.I):
                return hodnota
        elif klic.startswith("~"):
            if re.search(klic[1:], vstup):
                return hodnota
        elif klic == vstup:
            return hodnota
    return default


def _blokovano(text: str, content_type: str, metoda: str) -> str:
    ct = _vyhodnot(_map(text, "map $http_content_type $gb_ct_urlencoded"), content_type)
    return _vyhodnot(_map(text, 'map "$gb_ct_urlencoded:$request_method:$uri" $gb_api_form_blocked'),
                     f"{ct}:{metoda}:/api/v1/auth/verify-email")


@pytest.mark.parametrize("conf", _NGINXY, ids=lambda p: p.name)
def test_k_run3_1_nginx_pusti_post_tlacitka_2026_11_05(conf):
    t = conf.read_text(encoding="utf-8")
    # formulář tlačítka (text/plain) i GET odkazu projdou …
    assert _blokovano(t, "text/plain", "POST") == "0"
    assert _blokovano(t, "", "POST") == "0"
    assert _blokovano(t, "", "GET") == "0"
    # … výchozí HTML formulář (urlencoded) by dostal 415 ⇒ proto enctype text/plain
    assert _blokovano(t, "application/x-www-form-urlencoded", "POST") == "1"
    i = t.index("location = /api/v1/auth/verify-email {")
    blok = t[i: t.index("}", t.index("proxy_pass", i))]
    assert "limit_except" not in blok and "return 405" not in blok
    assert "glucobite_verify_redacted" in blok  # ⛔ token do access logu ne (R3-6)
