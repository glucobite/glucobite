"""
🔐 ZK-5 (Zkušebna Z, 27. 10. 2026): neúspěšné přihlášení ⛔ nesmí zapsat do
logu celé pole `email`. Kdo omylem napíše heslo do pole e-mailu (a má tvar
adresy), měl by ho jinak v logu serveru.

dnes spadne (v logu celý e-mail) → po opravě projde (jen `h***@domena`).
"""
import pytest
from httpx import AsyncClient

import services.auth_service as auth_service


class _ZachytLogu:
    def __init__(self):
        self.zaznamy = []

    def warning(self, event, **kw):
        self.zaznamy.append((event, kw))

    def __getattr__(self, _name):
        return lambda *a, **kw: None


@pytest.mark.asyncio
async def test_neuspesne_prihlaseni_loguje_jen_maskovany_email_2026_10_27(
    client: AsyncClient, monkeypatch
):
    zachyt = _ZachytLogu()
    monkeypatch.setattr(auth_service, "logger", zachyt)
    tajne = "HesloOmylem123@example.org"

    resp = await client.post(
        "/api/v1/auth/login",
        json={"email": tajne, "password": "cokoli123"},
    )

    assert resp.status_code == 401
    selhani = [kw for ev, kw in zachyt.zaznamy if ev == "auth.login_failed"]
    assert len(selhani) == 1
    # Validátor schématu e-mail před maskováním převede na malá písmena.
    assert selhani[0]["email"] == "h***@example.org"
    assert "HesloOmylem123" not in repr(zachyt.zaznamy)
    assert "hesloomylem123" not in repr(zachyt.zaznamy).lower()
