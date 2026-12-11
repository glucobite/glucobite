"""⚖️ UX02 (audit 2026-09-23, vlna V3, balík V3-F) — verze souhlasu PO ÚČELECH.

Rozhodnutí majitele 18. 9. 2026: verze souhlasu je **per účel**, ⛔ ne jedna
globální. Server ji v ``/consents/texts`` posílá u každé položky
(``routers/consents.py``) a ``ConsentService.grant`` přijme ⛔ jen verzi,
která je pro účel **aktivní** (``consent_versions``).

Tenhle soubor ⛔ nic neopravuje — dokládá kontrakt, na který se od V3-F
spoléhá mobil (``ConsentTextEntry.version``):

* ``/texts`` nese per-účel verzi (globál 5, účel 6 ⇒ účel 6, ostatní 5);
* grant s verzí účelu (6) **projde** a uloží se 6;
* grant se starou globální 5, když je účel na 6, se ⛔ neuloží (409) —
  server nikdy nezapíše doklad o znění, které už neplatí;
* ⭐ **zpětná kompatibilita:** starší APK (1.14/1.15) posílá globální
  verzi jako řetězec ``"5.0"`` (``kConsentVersion``) — dokud je účel na 5,
  musí projít **tak jako dnes**; stejně tak grant úplně bez verze.

⛔ Alarmová cesta tu není dotčená: grant je jen zápis dokladu o souhlasu.
"""
from __future__ import annotations

import json

import pytest
import pytest_asyncio
from sqlalchemy import select

from models.consent_version import ConsentVersion
from models.user import User
from models.user_consent import UserConsent
from services import consent_katalog as katalog
from utils.security import hash_password

_PW = "ConsentVerzeUcelu123!"
UCEL = "care_analytics"
JINY = "model_training"


@pytest.fixture(autouse=True)
def _reset_rate_limit():
    from middleware import rate_limit

    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


@pytest_asyncio.fixture
async def uzivatel(db) -> User:
    u = User(
        email="consent_verze_ucelu@glucobite.local",
        username="consent_verze_ucelu",
        hashed_password=hash_password(_PW),
        is_active=True,
        is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _login(client, email: str) -> dict:
    r = await client.post(
        "/api/v1/auth/login", json={"email": email, "password": _PW}
    )
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
def katalog_ucel_6(tmp_path, monkeypatch):
    """Skutečný ``consent_texts.json``, jen ``care_analytics`` dostane
    vlastní ``version: 6`` (globál zůstává). ⛔ Soubor v repu se nemění."""
    data = json.loads(katalog.CESTA_JSON.read_text(encoding="utf-8"))
    globalni = data["version"]
    data["locales"]["cs"][UCEL]["version"] = globalni + 1
    cesta = tmp_path / "consent_texts.json"
    cesta.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(katalog, "CESTA_JSON", cesta)
    return globalni


async def _radek(db, user_id: int) -> UserConsent:
    return (
        await db.execute(
            select(UserConsent).where(
                UserConsent.user_id == user_id, UserConsent.purpose == UCEL
            )
        )
    ).scalar_one()


# ═══════════════════════════════════════════════════════════════════════════
# 1 · /consents/texts nese verzi PO ÚČELECH
# ═══════════════════════════════════════════════════════════════════════════


async def test_texts_nese_verzi_ucelu_i_globalni(client, katalog_ucel_6):
    globalni = katalog_ucel_6
    r = await client.get("/api/v1/consents/texts", params={"locale": "cs"})
    assert r.status_code == 200, r.text
    telo = r.json()

    # ⭐ Globální zůstává — čte ji starší APK. ⛔ Nesmí zmizet.
    assert telo["version"] == globalni
    assert telo["purposes"][UCEL]["version"] == globalni + 1
    # Účel bez vlastní verze dědí globální.
    assert telo["purposes"][JINY]["version"] == globalni


async def test_texts_bez_verzi_ucelu_vsechny_dedi_globalni(client):
    """⭐ Účel bez vlastní verze = globální.

    🔢 25. 10. 2026 (F9-S/F9-M): ``data_donation`` dostal jako PRVNÍ účel
    vlastní ``version`` 6 (nové znění NÁVRHU, majitel) ⇒ test dál hlídá totéž
    pravidlo, jen u účelů BEZ vlastní verze; u účelu s vlastní verzí musí
    endpoint vrátit právě ji (⛔ globální)."""
    r = await client.get("/api/v1/consents/texts", params={"locale": "cs"})
    assert r.status_code == 200, r.text
    telo = r.json()
    assert telo["purposes"], "⛔ katalog je prázdný — test by neměřil nic"
    for ucel, polozka in telo["purposes"].items():
        if ucel == "data_donation":
            assert polozka["version"] == 7, ucel  # RUN10 13. 11. 2026
        elif ucel == "data_donation_cycle":
            assert polozka["version"] == 6, ucel  # RUN10 13. 11. 2026
        else:
            assert polozka["version"] == telo["version"], ucel


# ═══════════════════════════════════════════════════════════════════════════
# 2 · GRANT — přijme verzi účelu, ⛔ neuloží zastaralou
# ═══════════════════════════════════════════════════════════════════════════


async def test_grant_verze_ucelu_6_projde_a_ulozi_6(client, db, uzivatel):
    """⭐ Modelová situace STAV: katalog globál 5, účel 6 ⇒ grant 6 projde."""
    db.add(ConsentVersion(
        purpose=UCEL, version=6, text_hash="hash-v6", locale="cs",
        is_active=True,
    ))
    await db.flush()
    h = await _login(client, uzivatel.email)

    r = await client.post(
        "/api/v1/consents",
        json={"purpose": UCEL, "version": "6", "locale": "cs",
              "text_hash": "hash-v6"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 6
    assert (await _radek(db, uzivatel.id)).consent_version == 6

    st = await client.get("/api/v1/consents", headers=h)
    ca = next(c for c in st.json()["consents"] if c["purpose"] == UCEL)
    assert ca["needs_reconsent"] is False


async def test_grant_stara_globalni_5_pri_ucelu_6_se_neulozi(
    client, db, uzivatel
):
    """⛔ Server ⛔ nezapíše doklad o znění 5, když platí znění 6.

    ⭐ Tohle je důvod UX02: appka, která by dál posílala globální 5, by
    souhlas ⛔ neuložila — proto od V3-F posílá verzi účelu.
    """
    db.add(ConsentVersion(
        purpose=UCEL, version=6, text_hash="hash-v6", locale="cs",
        is_active=True,
    ))
    await db.flush()
    h = await _login(client, uzivatel.email)

    r = await client.post(
        "/api/v1/consents",
        json={"purpose": UCEL, "version": "5.0", "locale": "cs"},
        headers=h,
    )
    assert r.status_code == 409, r.text
    assert "stale_or_unknown_version" in r.text


# ═══════════════════════════════════════════════════════════════════════════
# 3 · ⭐ ZPĚTNÁ KOMPATIBILITA — starší APK 1.14/1.15
# ═══════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("verze", ["5.0", "5", 5])
async def test_stara_apk_globalni_verze_projde_jako_dnes(
    client, db, uzivatel, verze
):
    """⭐ Starší APK posílá ``kConsentVersion = '5.0'`` (řetězec). Dokud je
    účel na 5, musí to projít **tak jako dnes** — ⛔ nerozbít starou APK
    na novém serveru."""
    db.add(ConsentVersion(
        purpose=UCEL, version=5, text_hash="hash-v5", locale="cs",
        is_active=True,
    ))
    await db.flush()
    h = await _login(client, uzivatel.email)

    r = await client.post(
        "/api/v1/consents",
        json={"purpose": UCEL, "version": verze, "locale": "cs"},
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 5


async def test_grant_bez_verze_projde_a_ulozi_aktivni(client, db, uzivatel):
    """⭐ Klient bez verze ⇒ server doplní svou (server-authoritative)."""
    db.add(ConsentVersion(
        purpose=UCEL, version=6, text_hash="hash-v6", locale="cs",
        is_active=True,
    ))
    await db.flush()
    h = await _login(client, uzivatel.email)

    r = await client.post(
        "/api/v1/consents", json={"purpose": UCEL, "locale": "cs"}, headers=h
    )
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 6
