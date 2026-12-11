"""F9 (23. 10. 2026) — API darování + stavba balíčku + výmaz účtu.

⭐ Dnes spadne (router neexistuje) → po implementaci projde.
Bez DB: tvar schémat API, výmaz odchozí složky (funkce), registr výmazu.
S DB (``@pytest.mark.db`` — pustí koordinátor ve Zkušebně / sandboxu):
auth 401, cizí balíček 404, stav vypnutý (DK11), enable bez souhlasu 409, kód
jen 1×, jádro nejde vypnout (422), revoke bez flagu projde, stavba balíčku
s testovacím klíčem, odvolání souhlasu ⇒ ``consent_missing``, rotace,
download hlavičky, rate limit, výmaz účtu smaže dárcovská data i soubory.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from config import settings
from schemas.donation import DonationEnableIn, DonationSettingsIn, DonationStatus
from services.data_subject_service import OWNED_TABLES


def test_schemata_api_validuji_interval_2026_10_23():
    assert DonationSettingsIn(categories={}, interval_days=30).interval_days == 30
    with pytest.raises(ValidationError):
        DonationSettingsIn(categories={}, interval_days=14)
    with pytest.raises(ValidationError):
        DonationEnableIn(categories={}, interval_days=2, adult_and_own_data=True,
                         consent_version="5")
    assert "categories_catalog" in DonationStatus.model_fields


def test_registr_vymazu_obsahuje_darovani_a_historii_2026_10_23():
    by = {t.key: t for t in OWNED_TABLES}
    for k in ("user_profile_history", "donation_packages", "donation_settings",
              "donation_identity"):
        assert by[k].include_in_hard_delete
    assert by["donation_identity"].include_in_export is False  # tajné
    assert by["donation_packages"].include_in_export is True
    klice = [t.key for t in OWNED_TABLES]
    assert klice.index("donation_packages") < klice.index("donation_identity")  # FK


def test_vymaz_smaze_odchozi_slozku_uzivatele_2026_10_23(monkeypatch, tmp_path):
    from services import data_subject_service as dss
    from services.donation import odchozi

    monkeypatch.setattr(settings, "donation_outbox_dir", str(tmp_path / "out"))
    monkeypatch.setattr(settings, "donation_min_free_disk_bytes", 0)
    odchozi.zapis_atomicky(41, "a.gbdonation", b"x")
    odchozi.zapis_atomicky(42, "b.gbdonation", b"y")
    assert dss._smaz_odchozi_darovani(41) == (1, 0)
    assert not os.path.exists(odchozi.slozka_uzivatele(41))
    assert os.path.exists(odchozi.slozka_uzivatele(42))  # ⛔ cizí složka zůstává


# ═════════════════════════════════════════════════════════ s DB ══

def _klic_a_prijemci(monkeypatch, tmp_path):
    import pyrage
    ident = pyrage.x25519.Identity.generate()  # ⭐ v testu, ⛔ v repu
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "donation_recipients", f"test={ident.to_public()}")
    monkeypatch.setattr(settings, "donation_outbox_dir", str(tmp_path / "outbox"))
    monkeypatch.setattr(settings, "donation_min_free_disk_bytes", 0)
    return ident


async def _souhlas(db, uid):
    from services.consent_service import ConsentService

    await ConsentService(db).grant(uid, "data_donation", version=5, locale="cs")
    await db.commit()


class _SF:
    """Session factory nad testovací session (stavba si otevírá vlastní session)."""

    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *a):
        return False


def _chyba(r) -> dict:
    """🪤 Globální handler (`main.py` `http_exception_handler`) balí slovníkový
    `detail` do klíče `error` (vzor `test_iob_parametry_db_2026_10_02.py:84`)
    ⇒ na drátě je `{"error": {"code", "message", "reason_code"}, "status_code"}`."""
    body = r.json()
    assert isinstance(body.get("error"), dict), r.text
    return body["error"]


ENABLE = {"categories": {}, "interval_days": 7, "adult_and_own_data": True,
          "consent_version": "5"}


@pytest.mark.db
@pytest.mark.asyncio
async def test_bez_prihlaseni_401_2026_10_23(client):
    for metoda, cesta in (("get", "/api/v1/donation/status"), ("post", "/api/v1/donation/revoke"),
                          ("get", "/api/v1/donation/packages")):
        r = await getattr(client, metoda)(cesta)
        assert r.status_code == 401, cesta


@pytest.mark.db
@pytest.mark.asyncio
async def test_stav_vypnuto_dk11_2026_10_23(client, auth_headers):
    r = await client.get("/api/v1/donation/status", headers=auth_headers)
    assert r.status_code == 200
    b = r.json()
    assert b["available"] is False and b["reason_code"] == "server_disabled"
    assert {c["key"] for c in b["categories_catalog"] if c["required"]} == {
        "glucose", "insulin", "carbs", "rescue", "profile", "sensors"}
    r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r.status_code == 409
    assert _chyba(r)["reason_code"] == "server_disabled"


@pytest.mark.db
@pytest.mark.asyncio
async def test_enable_bez_souhlasu_409_a_kod_jen_1x_2026_10_23(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    # 🪤 id si vzít HNED: po commitu v requestu je test_user „expired" a líné
    # načtení atributu v async session = MissingGreenlet (Zkušebna 23. 10.).
    uid = test_user.id
    _klic_a_prijemci(monkeypatch, tmp_path)
    r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r.status_code == 409 and _chyba(r)["code"] == "consent_missing"
    bad = {**ENABLE, "adult_and_own_data": False}
    await _souhlas(db, uid)
    assert (await client.post("/api/v1/donation/enable", json=bad,
                              headers=auth_headers)).status_code == 422
    r1 = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r1.status_code == 200, r1.text
    assert r1.json()["revocation_code"]
    r2 = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r2.json()["revocation_code"] is None
    assert r2.json()["revocation_code_already_shown"] is True
    assert r1.json()["donor_id"] == r2.json()["donor_id"]


@pytest.mark.db
@pytest.mark.asyncio
async def test_jadro_nejde_vypnout_422_2026_10_23(client, auth_headers):
    r = await client.put("/api/v1/donation/settings",
                         json={"categories": {"glucose": False}, "interval_days": 7},
                         headers=auth_headers)
    assert r.status_code == 422
    assert _chyba(r)["code"] == "donation_core_category_required"
    r = await client.put("/api/v1/donation/settings",
                         json={"categories": {"neznama": True}, "interval_days": 7},
                         headers=auth_headers)
    assert r.status_code == 422


@pytest.mark.db
@pytest.mark.asyncio
async def test_revoke_funguje_i_s_vypnutym_flagem_2026_10_23(client, auth_headers):
    assert settings.donation_enabled is False
    r = await client.post("/api/v1/donation/revoke", json={"confirm": True}, headers=auth_headers)
    assert r.status_code == 200
    b = r.json()
    assert b["revoked"] is True and b["revocation_package"] is None
    assert b["reason_code_if_null"]  # DK11: proč odvolací balíček nevznikl


@pytest.mark.db
@pytest.mark.asyncio
async def test_stavba_balicku_a_cizi_404_a_download_2026_10_23(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    import io
    import zipfile

    import pyrage

    from models.glucose_reading import GlucoseReading
    from services.donation import sluzba

    ident = _klic_a_prijemci(monkeypatch, tmp_path)
    await _souhlas(db, test_user.id)
    r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r.status_code == 200, r.text
    t0 = datetime.now(timezone.utc) - timedelta(hours=3)
    for i in range(5):
        db.add(GlucoseReading(user_id=test_user.id, value=6.0 + i / 10, source="libre_llu",
                              timestamp=t0 + timedelta(minutes=5 * i),
                              idempotency_key=str(uuid.uuid4())))
    await db.commit()
    assert await sluzba.postav_balicek(test_user.id, "manual", session_factory=_SF(db)) == "ok"
    seznam = (await client.get("/api/v1/donation/packages", headers=auth_headers)).json()
    p = seznam[0]
    assert p["status"] == "ready" and p["counts"]["entries"] == 5
    r = await client.get(f"/api/v1/donation/packages/{p['id']}/download", headers=auth_headers)
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/octet-stream"
    assert f'filename="{p["donation_id"]}.gbdonation"' in r.headers["content-disposition"]
    with zipfile.ZipFile(io.BytesIO(pyrage.decrypt(r.content, [ident]))) as zf:
        assert "entries.json" in zf.namelist()
    nahled = await client.get(f"/api/v1/donation/packages/{p['id']}/preview",
                              headers=auth_headers)
    assert nahled.status_code == 200 and "entries.json" in nahled.text
    assert (await client.get("/api/v1/donation/packages/999999/download",
                             headers=auth_headers)).status_code == 404
    # druhý balíček: kurzor ⇒ žádné staré CGM znovu
    assert await sluzba.postav_balicek(test_user.id, "manual", session_factory=_SF(db)) == "ok"
    druhy = (await client.get("/api/v1/donation/packages", headers=auth_headers)).json()[0]
    assert druhy["counts"]["entries"] == 0
    assert (await client.delete(f"/api/v1/donation/packages/{p['id']}",
                                headers=auth_headers)).status_code == 204
    assert (await client.get(f"/api/v1/donation/packages/{p['id']}/download",
                             headers=auth_headers)).status_code == 410


@pytest.mark.db
@pytest.mark.asyncio
async def test_odvolany_souhlas_zastavi_stavbu_2026_10_23(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    from services.consent_service import ConsentService
    from services.donation import sluzba

    uid = test_user.id  # 🪤 viz test výš (MissingGreenlet po commitu)
    _klic_a_prijemci(monkeypatch, tmp_path)
    await _souhlas(db, uid)
    r = await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    assert r.status_code == 200, r.text
    p = await sluzba.zaloz_balicek(db, uid, "manual")
    assert p is not None
    pid = p.id
    await ConsentService(db).revoke(uid, "data_donation")
    kod = await sluzba.postav_balicek(uid, "manual", pid, session_factory=_SF(db))
    assert kod == "consent_missing"
    await db.refresh(p)
    assert (p.status, p.reason_code) == ("failed", "consent_missing")
    slozka = tmp_path / "outbox" / str(uid)
    assert not slozka.exists() or not os.listdir(slozka)  # ⛔ žádný soubor nevznikl


@pytest.mark.db
@pytest.mark.asyncio
async def test_prilis_velky_balicek_too_large_2026_10_23(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    from services.donation import sluzba

    _klic_a_prijemci(monkeypatch, tmp_path)
    await _souhlas(db, test_user.id)
    await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    monkeypatch.setattr(settings, "donation_max_package_bytes", 10)
    assert await sluzba.postav_balicek(test_user.id, "manual",
                                       session_factory=_SF(db)) == "too_large"


@pytest.mark.db
@pytest.mark.rate_limit_on
@pytest.mark.asyncio
async def test_rate_limit_nahledu_2026_10_23(client, auth_headers):
    kody = [(await client.post("/api/v1/donation/preview", json={},
                               headers=auth_headers)).status_code for _ in range(7)]
    assert kody[:6] == [200] * 6 and kody[6] == 429


@pytest.mark.db
@pytest.mark.asyncio
async def test_vymaz_uctu_smaze_darovaci_data_2026_10_23(
        client, auth_headers, db, test_user, monkeypatch, tmp_path):
    from sqlalchemy import select

    from models.donation import DonationIdentity, DonationSettings
    from services.data_subject_service import DataSubjectService
    from services.donation import odchozi

    _klic_a_prijemci(monkeypatch, tmp_path)
    await _souhlas(db, test_user.id)
    await client.post("/api/v1/donation/enable", json=ENABLE, headers=auth_headers)
    odchozi.zapis_atomicky(test_user.id, "x.gbdonation", b"z")
    uid = test_user.id
    out = await DataSubjectService(db).hard_delete(test_user)
    assert out["deleted"]["donation_identity"] == 1
    assert out["donation_files_deleted"] == 1 and out["donation_files_pending"] == 0
    assert (await db.execute(select(DonationIdentity).where(
        DonationIdentity.user_id == uid))).first() is None
    assert (await db.execute(select(DonationSettings).where(
        DonationSettings.user_id == uid))).first() is None
    assert not os.path.exists(odchozi.slozka_uzivatele(uid))


# ⭐ Izolační test dvou uživatelů přesunut 23. 10. 2026 (koordinátor) do
# ``test_multiuser_isolation.py`` (brána ``test_mapped_isolation_tests_really_exist``
# chce funkci v tom modulu) — ``_ROUTER_ISOLATION_TESTS["donation"]``.
