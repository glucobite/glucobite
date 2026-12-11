"""conftest podepisuje testovací tokeny VŽDY testovacím tajemstvím.

PROČ TENHLE SOUBOR EXISTUJE (backlog 21. 9. 2026)
-------------------------------------------------
``tests/conftest.py`` nastavoval ``JWT_SECRET_KEY`` přes ``os.environ.setdefault``.
Na notebooku to bylo jedno. Jenže K2 brána běží UVNITŘ produkčního kontejneru
(``docker/run-k2-gate.sh``), kde je ``JWT_SECRET_KEY`` v prostředí — a
``setdefault`` ho nechal být. Testovací tokeny se tak podepisovaly PRODUKČNÍM
tajemstvím. Neškodilo to (tokeny šly jen proti testovací app), ale sada
nebyla hermetická: totéž, kvůli čemu se 3. 9. 2026 natvrdo nastavil
``ENVIRONMENT=test``.

Co se tu hlídá: tajemství, kterým app v testech tokeny podepisuje, je to
z conftestu — bez ohledu na to, co bylo v prostředí před startem pytestu.

🪤 Mutace, na které test musí zčervenat: vrátit ``setdefault`` a pustit sadu
s ``JWT_SECRET_KEY=neco-jineho`` v prostředí.
"""
from __future__ import annotations

import os

import pytest
from jose import jwt

from config import settings
from tests import conftest


def test_prostredi_i_settings_nesou_testovaci_tajemstvi():
    assert os.environ["JWT_SECRET_KEY"] == conftest.TEST_JWT_SECRET_KEY
    assert settings.jwt_secret_key == conftest.TEST_JWT_SECRET_KEY


def test_conftest_nastavuje_tajemstvi_natvrdo_ne_setdefault():
    """Zdrojová pojistka: ``setdefault`` u JWT_SECRET_KEY = návrat nehermetičnosti."""
    src = open(conftest.__file__, encoding="utf-8").read()
    assert 'os.environ["JWT_SECRET_KEY"] = TEST_JWT_SECRET_KEY' in src
    assert 'setdefault("JWT_SECRET_KEY"' not in src


@pytest.mark.asyncio
async def test_token_z_loginu_se_overi_testovacim_tajemstvim(client, test_user):
    """Důkaz na celé cestě: token vydaný přihlášením jde dekódovat testovacím
    tajemstvím. Kdyby app podepisovala něčím z prostředí, dekódování spadne."""
    r = await client.post("/api/v1/auth/login",
                          json={"email": test_user.email, "password": "TestPassword123!"})
    assert r.status_code == 200, r.text
    token = r.json()["access_token"]
    claims = jwt.decode(token, conftest.TEST_JWT_SECRET_KEY, algorithms=["HS256"])
    assert str(claims["sub"]) == str(test_user.id)
