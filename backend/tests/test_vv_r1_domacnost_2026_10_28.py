"""⭐ VV-R1 B (28. 10. 2026) — registrace a členové domácnosti.

Majitel 28. 10. 2026 doslova: *„ohledne registrace a domacnosti -> prosim B -> jednoznacne“*.
Varianta B: první účet na prázdném serveru = správce (bez kódu); správce vydá
pozvánku (jednorázová, 7 dní, lze zrušit); pozvaný si založí vlastní účet;
cizí člověk bez pozvánky se nezaregistruje.

Dnes spadne (``/household/invites`` neexistuje, první účet není správce,
``invite_code`` pozvánky domácnosti registrace nezná) → po opravě projde.
Návrh: ``docs/NAVRH-VV-R1-REGISTRACE-DOMACNOST-2026-10-28.md``.
"""
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import select

from config import settings
from models.household_invite import HouseholdInvite
from models.user import User
from services import household_invite_service as hi
from utils.security import hash_password

_PW = "SilneHeslo123!"


@pytest.fixture(autouse=True)
def _rezim_tvuj_server(monkeypatch):
    """„Tvůj server": veřejná registrace ani studie zapnuté nejsou."""
    from middleware import rate_limit

    monkeypatch.setattr(settings, "enable_registration", False)
    monkeypatch.setattr(settings, "study_mode", False)
    rate_limit._buckets.clear()
    yield
    rate_limit._buckets.clear()


@pytest_asyncio.fixture
async def prazdny_server(db, monkeypatch):
    """Simulace PRÁZDNÉHO serveru i v testovací DB, kde mohou ležet účty
    z jiných testů (``committed_db``): „nějaký uživatel" = účet, který vznikl
    AŽ v tomhle testu. Transakční zámek (``pg_advisory_xact_lock``) jede doopravdy."""
    from sqlalchemy import select as _select

    puvodni = {r[0] for r in (await db.execute(_select(User.id))).all()}

    async def _nejaky_novy(session):
        ids = {r[0] for r in (await session.execute(_select(User.id))).all()}
        return bool(ids - puvodni)

    monkeypatch.setattr(hi, "_nejaky_uzivatel", _nejaky_novy)
    # ⭐ R3-8 (31. 10. 2026): první správce jen s instalačním kódem z logu
    # serveru ⇒ fixture vrací kód (bez kódu viz test_r3_8_setup_token_*).
    from services import setup_token_service as st

    kod = st.vytvor()
    yield kod
    st.zanikni()


@pytest_asyncio.fixture
async def spravce(db) -> User:
    u = User(
        email="spravce_dom@glucobite.local", username="spravce_dom",
        hashed_password=hash_password(_PW), is_active=True, is_admin=True,
    )
    db.add(u)
    await db.flush()
    return u


@pytest_asyncio.fixture
async def clen(db) -> User:
    u = User(
        email="clen_dom@glucobite.local", username="clen_dom",
        hashed_password=hash_password(_PW), is_active=True, is_admin=False,
    )
    db.add(u)
    await db.flush()
    return u


async def _login(client, email: str) -> dict:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": _PW})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def _email() -> str:
    return f"dom_{uuid.uuid4().hex[:10]}@glucobite.local"


async def _registruj(client, email: str, code=None):
    body = {"email": email, "password": _PW}
    if code is not None:
        body["invite_code"] = code
    return await client.post("/api/v1/auth/register", json=body)


async def _uzivatel(db, email: str):
    return (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()


# ── čisté funkce (bez DB) ────────────────────────────────────────────────────

def test_kod_ma_tvar_a_normalizace_2026_10_28():
    kod = hi.vygeneruj_kod()
    assert len(kod) == 19 and kod.count("-") == 3
    assert set(kod.replace("-", "")) <= set(hi.ABECEDA)
    assert hi.otisk_kodu(kod) == hi.otisk_kodu(kod.lower().replace("-", " "))
    assert hi.otisk_kodu(kod) != kod  # ⛔ plaintext


def test_odkaz_s_serverem_jen_kdyz_je_nastaven_2026_10_28():
    assert hi.odkaz_pozvanky("AB-CD") == "glucobite://register?invite_code=AB-CD"
    assert "&server=https%3A%2F%2Fdomov.example" in hi.odkaz_pozvanky(
        "AB-CD", "https://domov.example/")


# ── první účet = správce ─────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_prvni_ucet_na_prazdnem_serveru_je_spravce_2026_10_28(client, db, prazdny_server):
    email = _email()
    r = await _registruj(client, email, prazdny_server)  # R3-8: kód z logu
    assert r.status_code == 202, r.text
    u = await _uzivatel(db, email)
    assert u is not None and u.is_admin is True
    assert u.created_via == "first_admin"


@pytest.mark.asyncio
async def test_druhy_ucet_bez_kodu_odmitnut_2026_10_28(client, db, prazdny_server):
    prvni = await _registruj(client, _email(), prazdny_server)  # R3-8: kód z logu
    assert prvni.status_code == 202  # první = správce
    druhy = _email()
    r = await _registruj(client, druhy)
    assert r.status_code == 404, r.text  # registrace bez pozvánky „neexistuje"
    assert await _uzivatel(db, druhy) is None


@pytest.mark.asyncio
async def test_cizi_bez_kodu_na_serveru_s_ucty_odmitnut_2026_10_28(client, db, spravce):
    email = _email()
    assert (await _registruj(client, email)).status_code == 404
    assert (await _registruj(client, email, "NEEX-ISTU-JICI-KOD1")).status_code == 403
    assert await _uzivatel(db, email) is None


def test_prazdnost_se_overuje_pod_zamkem_2026_10_28():
    """Souběh dvou prvních registrací: kontrola → zámek → kontrola znovu."""
    import inspect

    src = inspect.getsource(hi.server_je_prazdny_pod_zamkem)
    assert src.index("_nejaky_uzivatel") < src.index("pg_advisory_xact_lock")
    assert src.count("_nejaky_uzivatel") == 2


# ── pozvánky ────────────────────────────────────────────────────────────────

@pytest.mark.asyncio
async def test_platna_pozvanka_zalozi_clena_a_spali_se_2026_10_28(client, db, spravce):
    h = await _login(client, spravce.email)
    r = await client.post("/api/v1/household/invites", json={"note": "manželka"}, headers=h)
    assert r.status_code == 201, r.text
    data = r.json()
    kod = data["code"]
    assert data["invite_link"].startswith("glucobite://register?invite_code=")
    expires = datetime.fromisoformat(data["expires_at"])
    assert timedelta(days=6, hours=23) < expires - datetime.now(timezone.utc) <= timedelta(days=7)

    email = _email()
    ok = await _registruj(client, email, kod.lower())  # opsáno malými písmeny
    assert ok.status_code == 202, ok.text
    u = await _uzivatel(db, email)
    assert u is not None and u.is_admin is False
    assert u.created_via == "household_invite"
    # vlastní účet ⇒ přihlásí se svým heslem
    assert (await _login(client, email))["Authorization"].startswith("Bearer ")

    # použitá ⇒ druhý pokus odmítnut
    znovu = _email()
    assert (await _registruj(client, znovu, kod)).status_code == 403
    assert await _uzivatel(db, znovu) is None
    seznam = (await client.get("/api/v1/household/invites", headers=h)).json()
    assert [i["status"] for i in seznam] == ["used"]
    # použitou nejde zrušit
    assert (await client.delete(f"/api/v1/household/invites/{data['id']}",
                                headers=h)).status_code == 409


@pytest.mark.asyncio
async def test_prosla_pozvanka_odmitnuta_2026_10_28(client, db, spravce):
    row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id)
    row.expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
    await db.flush()
    email = _email()
    assert (await _registruj(client, email, kod)).status_code == 403
    assert await _uzivatel(db, email) is None
    assert hi.stav_pozvanky(row) == hi.STAV_PROSLA


@pytest.mark.asyncio
async def test_zrusena_pozvanka_odmitnuta_2026_10_28(client, db, spravce):
    h = await _login(client, spravce.email)
    data = (await client.post("/api/v1/household/invites", json={}, headers=h)).json()
    r = await client.delete(f"/api/v1/household/invites/{data['id']}", headers=h)
    assert r.status_code == 204
    # idempotentně
    assert (await client.delete(f"/api/v1/household/invites/{data['id']}",
                                headers=h)).status_code == 204
    email = _email()
    assert (await _registruj(client, email, data["code"])).status_code == 403
    assert await _uzivatel(db, email) is None
    seznam = (await client.get("/api/v1/household/invites", headers=h)).json()
    assert [i["status"] for i in seznam] == ["revoked"]


@pytest.mark.asyncio
async def test_ne_spravce_nesmi_zvat_2026_10_28(client, spravce, clen):
    h = await _login(client, clen.email)
    assert (await client.post("/api/v1/household/invites", json={}, headers=h)).status_code == 403
    assert (await client.get("/api/v1/household/invites", headers=h)).status_code == 403
    assert (await client.post("/api/v1/household/invites", json={})).status_code == 401


@pytest.mark.asyncio
async def test_pozvanka_od_byvaleho_spravce_neplati_2026_10_28(client, db, spravce):
    """Správce přestal být správce (nebo účet zrušen) ⇒ jeho pozvánky neplatí."""
    _row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id)
    spravce.is_admin = False
    await db.flush()
    email = _email()
    assert (await _registruj(client, email, kod)).status_code == 403
    assert await _uzivatel(db, email) is None


@pytest.mark.asyncio
async def test_strop_aktivnich_pozvanek_2026_10_28(client, db, spravce, monkeypatch):
    monkeypatch.setattr(hi, "MAX_AKTIVNICH_NA_SPRAVCE", 2)
    h = await _login(client, spravce.email)
    for _ in range(2):
        assert (await client.post("/api/v1/household/invites", json={},
                                  headers=h)).status_code == 201
    assert (await client.post("/api/v1/household/invites", json={},
                              headers=h)).status_code == 409


@pytest.mark.asyncio
async def test_existujici_email_s_pozvankou_kod_nespali_2026_10_28(client, db, spravce, clen):
    """Neenumerace: stejná 202, žádný druhý účet a kód zůstane použitelný."""
    row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id)
    await db.flush()
    r = await _registruj(client, clen.email, kod)
    assert r.status_code == 202
    await db.refresh(row)
    assert row.used_by_user_id is None
    rows = (await db.execute(select(User).where(User.email == clen.email))).scalars().all()
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_v_db_jen_otisk_kodu_2026_10_28(db, spravce):
    row, kod = await hi.vytvor_pozvanku(db, spravce_id=spravce.id)
    ulozeno = (await db.execute(
        select(HouseholdInvite.code_hash).where(HouseholdInvite.id == row.id)
    )).scalar_one()
    assert ulozeno == hi.otisk_kodu(kod) and kod not in ulozeno


@pytest.mark.asyncio
async def test_studijni_kod_dal_funguje_2026_10_28(client, db, spravce, monkeypatch):
    """⛔ Server majitele beze změny: STUDY_MODE + studijní kód projde jako dřív."""
    from services.study_invite_service import create_invite

    monkeypatch.setattr(settings, "study_mode", True)
    _inv, code = await create_invite(db, created_by=spravce.id)
    await db.flush()
    email = _email()
    assert (await _registruj(client, email, code)).status_code == 202
    u = await _uzivatel(db, email)
    assert u is not None and u.created_via == "study_invite" and u.is_admin is False
    # bez kódu na serveru s účty ⇒ 403 jako dřív (studijní větev)
    assert (await _registruj(client, _email())).status_code == 403


def test_version_info_household_invites_2026_10_28():
    from routers import version_info as vi

    moduly = vi.server_modules()
    assert moduly["household_invites"] is True
    assert "registration_invite_only" in moduly
