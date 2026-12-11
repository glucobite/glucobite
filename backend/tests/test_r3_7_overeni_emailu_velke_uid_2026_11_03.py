"""⭐ R3-7 (3. 11. 2026): odkaz ověření e-mailu s ``uid`` nad rozsah INTEGER.

Dřív ``db.get(User, 99999999999)`` ⇒ asyncpg DataError ⇒ **500** + řádek
v telemetrii z anonymního odkazu. Teď je takový token neplatný ⇒ **400** stránka
„odkaz je neplatný“ (jako každý jiný špatný odkaz).

Dnes spadne (``rozeber_token`` vrátí ``uid``, endpoint 500) → po opravě projde.
"""
import time

from services import email_verification_service as ev

_SIG = "a" * 64


def _token(uid: int) -> str:
    return f"{uid}.{int(time.time()) + 3600}.{_SIG}"


def test_r3_7_uid_nad_int32_neni_platny_tvar_2026_11_03():
    assert ev.rozeber_token(_token(2**31)) is None
    assert ev.rozeber_token(_token(99_999_999_999)) is None
    assert ev.rozeber_token(_token(2**31 - 1)) is not None  # hranice ještě platí


async def test_r3_7_endpoint_vraci_400_ne_500_2026_11_03(client):
    r = await client.get("/api/v1/auth/verify-email",
                         params={"token": _token(99_999_999_999)})
    assert r.status_code == 400
    assert "neplatný" in r.text
