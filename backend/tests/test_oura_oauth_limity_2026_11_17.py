"""Oura OAuth — stropy (úklid rizik 17. 11. 2026).

CO SE ZAMYKÁ
------------
1. ``/oura/login`` + ``/oura/login-url``: max 20 vydaných `state` / 10 min na
   ÚČET (sdílený kbelík) — zacyklená appka nenafoukne ``oauth_states``.
2. ``/oura/callback`` (bez přihlášení): max 30 / min na IP.
3. Paměť spotřebovaných podpisů (``_spotrebovane_podpisy``) má tvrdý strop;
   plná mapa ⛔ neshodí přihlášení, jen zahodí nejstarší otisk.
4. ``/report/{token}`` má limit dál (S-02) — kotva, ať se neztratí.
Stropy jsou ZÁMĚRNĚ volné (legitimní uživatel je nikdy nepotká).
"""
from __future__ import annotations

import inspect

import pytest
from fastapi import HTTPException

from middleware import rate_limit as rl
from routers import oura


@pytest.fixture
def limiter(monkeypatch):
    monkeypatch.setattr(rl, "_ENABLED", True)
    monkeypatch.setattr(rl, "_buckets", {})
    monkeypatch.setattr(rl, "_okno_klice", {})


class _Req:
    def __init__(self, ip: str):
        self.headers = {"x-real-ip": ip}
        self.client = None


def test_start_oauth_limit_na_ucet(limiter):
    for _ in range(rl.OURA_OAUTH_START_MAX_ZA_10_MIN):
        rl.oura_oauth_start_user_limit(7)
    with pytest.raises(HTTPException) as e:
        rl.oura_oauth_start_user_limit(7)
    assert e.value.status_code == 429
    # jiný účet má vlastní kbelík
    rl.oura_oauth_start_user_limit(8)


def test_start_oauth_limit_je_volny():
    assert rl.OURA_OAUTH_START_MAX_ZA_10_MIN >= 10
    assert rl.OURA_CALLBACK_MAX_ZA_MINUTU >= 10


def test_callback_limit_na_ip(limiter):
    for _ in range(rl.OURA_CALLBACK_MAX_ZA_MINUTU):
        rl.oura_callback_rate_limit(_Req("198.51.100.1"))
    with pytest.raises(HTTPException) as e:
        rl.oura_callback_rate_limit(_Req("198.51.100.1"))
    assert e.value.status_code == 429
    rl.oura_callback_rate_limit(_Req("198.51.100.2"))


def test_endpointy_limit_opravdu_volaji():
    for fn in (oura.oura_login, oura.oura_login_url):
        assert "oura_oauth_start_user_limit" in inspect.getsource(fn), fn.__name__
    route = next(r for r in oura.router.routes if r.path.endswith("/callback"))
    volane = {d.call for d in route.dependant.dependencies}
    assert rl.oura_callback_rate_limit in volane


def test_spotrebovane_podpisy_maji_strop(monkeypatch):
    oura._spotrebovane_podpisy.clear()
    monkeypatch.setattr(oura, "_MAX_SPOTREBOVANYCH", 3)
    try:
        for uid in range(1, 6):
            state = oura._create_state_signed(uid)
            assert oura._pop_state_user_id_signed(state) == uid
            assert len(oura._spotrebovane_podpisy) <= 3
    finally:
        oura._spotrebovane_podpisy.clear()


def test_report_token_ma_limit_dal():
    from routers import report_html

    route = next(r for r in report_html.router.routes
                 if getattr(r, "path", "") == "/report/{token}")
    volane = {d.call for d in route.dependant.dependencies}
    assert rl.public_report_rate_limit in volane
