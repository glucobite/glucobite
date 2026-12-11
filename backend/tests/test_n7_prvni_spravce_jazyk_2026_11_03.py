"""⭐ RUN5-P6 / K-R5-14 (N-7, 3. 11. 2026): věty „server ještě nemá správce“
i anglicky a slovensky.

Dnes spadne (``auth_service`` věty jen česky, ``zprava_prvniho_spravce``
neexistuje) → po opravě projde.

⛔ Bez jazyka (dnešní appka neposílá ``locale`` ani ``Accept-Language``) zůstává
věta BAJT PO BAJTU česká ⇒ appka ji dál pozná podle „nemá správce“.
Bez DB (``--noconftest``).
"""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from config import settings

_PW = "SilneHeslo123!"


class _AuditSpy:
    async def create(self, **kw):
        return None


class _Db:
    async def commit(self):
        return None


def _sluzba(monkeypatch):
    from services import auth_service as asvc
    from services import household_invite_service as hi

    async def _prazdnost(_db):
        return True

    monkeypatch.setattr(hi, "server_je_prazdny_pod_zamkem", _prazdnost)
    s = asvc.AuthService.__new__(asvc.AuthService)
    s.db, s.audit_repo = _Db(), _AuditSpy()

    async def _zaloz(req, **kw):
        raise AssertionError("účet nesmí vzniknout")

    s._zaloz_ucet = _zaloz
    return s


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch):
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "first_admin_email", "")
    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    st.zanikni()
    yield
    st.zanikni()


def _req(locale=None, email="kdokoli@example.test", kod=None):
    return SimpleNamespace(email=email, password=_PW, invite_code=kod, locale=locale)


def _request(accept_language=None):
    headers = {} if accept_language is None else {"accept-language": accept_language}
    return SimpleNamespace(headers=headers, client=None)


def _detail(monkeypatch, req, request):
    from services import setup_token_service as st

    st.vytvor()
    s = _sluzba(monkeypatch)
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(req, request))
    assert e.value.status_code == 403
    return e.value.detail


def test_n7_bez_jazyka_cesky_beze_zmeny_2026_11_03(monkeypatch):
    from services import auth_service as asvc

    assert _detail(monkeypatch, _req(), None) == asvc.ZPRAVA_PRVNI_SPRAVCE_BEZ_KODU
    assert _detail(monkeypatch, _req(), _request()) == asvc.ZPRAVA_PRVNI_SPRAVCE_BEZ_KODU
    assert "nemá správce" in asvc.ZPRAVA_PRVNI_SPRAVCE_BEZ_KODU


@pytest.mark.parametrize("hlavicka", ["en", "en-US,en;q=0.9", "en_GB"])
def test_n7_anglicky_podle_accept_language_2026_11_03(monkeypatch, hlavicka):
    detail = _detail(monkeypatch, _req(), _request(hlavicka))
    assert detail.startswith("This server has no administrator yet.")
    assert "seed.first_admin_setup_token" in detail


@pytest.mark.parametrize("hlavicka", ["sk", "sk-SK,sk;q=0.9,cs;q=0.8"])
def test_n7_slovensky_podle_accept_language_2026_11_03(monkeypatch, hlavicka):
    detail = _detail(monkeypatch, _req(), _request(hlavicka))
    assert detail.startswith("Tento server ešte nemá správcu.")


def test_n7_locale_v_tele_ma_prednost_pred_hlavickou_2026_11_03(monkeypatch):
    detail = _detail(monkeypatch, _req(locale="en"), _request("cs"))
    assert detail.startswith("This server has no administrator yet.")


def test_n7_neznamy_jazyk_cesky_2026_11_03(monkeypatch):
    from services import auth_service as asvc

    detail = _detail(monkeypatch, _req(), _request("de-DE,fr;q=0.5"))
    assert detail == asvc.ZPRAVA_PRVNI_SPRAVCE_BEZ_KODU


def test_n7_jiny_email_anglicky_bez_ozveny_2026_11_03(monkeypatch):
    from services import setup_token_service as st

    monkeypatch.setattr(settings, "first_admin_email", "Spravce@Example.test")
    kod = st.vytvor()
    s = _sluzba(monkeypatch)
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(
            _req(email="utocnik@example.test", kod=kod), _request("en")))
    assert e.value.detail.startswith("This server has no administrator yet and")
    assert "Spravce@Example.test".lower() not in e.value.detail.lower()
    assert kod not in e.value.detail


def test_n7_kod_neplati_slovensky_2026_11_03(monkeypatch):
    s = _sluzba(monkeypatch)  # kód v paměti není
    with pytest.raises(HTTPException) as e:
        asyncio.run(s.register_first_admin(
            _req(kod="AAAA-BBBB-CCCC-DDDD"), _request("sk")))
    assert e.value.detail.startswith("Tento server ešte nemá správcu a inštalačný kód")


def test_n7_vsechny_vety_maji_tri_jazyky_a_neopakuji_kod_2026_11_03():
    from services import auth_service as asvc

    for klic, jazyky in asvc._ZPRAVY_PRVNI_SPRAVCE.items():
        assert set(jazyky) == {"cs", "en", "sk"}, klic
        for text in jazyky.values():
            assert "{" not in text and text.strip() == text
