"""VV-B10 (vlna Syai + R1 + Tvůj server, 27. 10. 2026, runbook §3.6):
``GET /api/v1/version-info`` řekne appce, co má server zapnuté.

CO SE ZAMYKÁ
------------
1. ⭐ ADITIVNĚ: stará pole (force-update) beze změny — starší appky je čtou dál.
2. ``api_contract_version`` (int) + ``modules`` (jen ``bool``).
3. ⛔ Endpoint je VEŘEJNÝ ⇒ ⛔ adresy, e-maily, klíče ani přesná verze backendu
   (``build_info.py``: „verze jde ven jen tam, kam se člověk musí prokázat").
4. Moduly = JEN existující přepínače (⛔ nové flagy) a odpovídají jim.
5. Registrace (VV-B11): ``registration`` = jde vůbec zavolat
   ``POST /auth/register`` (veřejně NEBO studijně se zvacím kódem).
6. ⛔ Selhání výpočtu modulů ⛔ neshodí force-update — ``modules`` se jen
   nepošle (appka se chová jako u staršího serveru).

🔴 Dnes spadne: ``api_contract_version`` ani ``modules`` server neposílá.
"""
from __future__ import annotations

import asyncio
import json

import pytest

from config import settings
from routers import version_info as vi

STARA_POLE = ("min_supported_version", "latest_version", "update_url", "message")
MODULY = {
    "registration", "registration_invite_only", "oura", "garmin_ciq",
    "garmin_cifernik_data", "donation", "password_reset_email",
    "dexcom_server_poll", "libre_server_poll", "export", "photo_upload",
    # ⭐ B-2 (28. 10. 2026): server zná zdroj `syai_app`
    # (test_version_info_cgm_syai_2026_10_28.py).
    "cgm_syai",
    # ⭐ VV-S1 + VV-R1 B (28. 10. 2026): e-mail s pády a pozvánky domácnosti
    # (test_vv_s1_s2_bez_udaju_majitele / test_vv_r1_domacnost_2026_10_28.py).
    "crash_report_email", "household_invites",
}


def _zavolej() -> dict:
    return asyncio.run(vi.version_info())


def test_stara_pole_beze_zmeny_2026_10_27(monkeypatch):
    monkeypatch.setattr(settings, "min_supported_app_version", "1.30.0")
    monkeypatch.setattr(settings, "latest_app_version", "1.37.0")
    monkeypatch.setattr(settings, "app_update_url", "")
    monkeypatch.setattr(settings, "app_update_message", "")
    body = _zavolej()
    assert body["min_supported_version"] == "1.30.0"
    assert body["latest_version"] == "1.37.0"
    assert body["update_url"] == ""
    assert body["message"] == ""


def test_kontrakt_a_moduly_jsou_v_odpovedi_2026_10_27():
    body = _zavolej()
    assert body["api_contract_version"] == 1
    assert isinstance(body["api_contract_version"], int)
    assert set(body["modules"]) == MODULY
    assert all(isinstance(v, bool) for v in body["modules"].values())
    assert set(body) == set(STARA_POLE) | {"api_contract_version", "modules"}


def test_verejny_endpoint_neprozradi_verzi_ani_tajemstvi_2026_10_27():
    from build_info import BACKEND_VERSION

    body = _zavolej()
    assert "server_version" not in body
    text = json.dumps(body["modules"]) + json.dumps(
        {k: v for k, v in body.items() if k not in STARA_POLE}
    )
    assert BACKEND_VERSION not in text
    assert "@" not in text and "http" not in text


@pytest.mark.parametrize(
    "verejna, studie, registrace, jen_kod",
    [
        (False, False, False, False),  # dnešní produkce: registrace zavřená
        (True, False, True, False),
        (False, True, True, True),     # studijní režim: jen se zvacím kódem
        (True, True, True, False),
    ],
)
def test_registrace_podle_serveru_2026_10_27(monkeypatch, verejna, studie, registrace, jen_kod):
    monkeypatch.setattr(settings, "enable_registration", verejna)
    monkeypatch.setattr(settings, "study_mode", studie)
    moduly = _zavolej()["modules"]
    assert moduly["registration"] is registrace
    assert moduly["registration_invite_only"] is jen_kod


def test_moduly_odpovidaji_nastaveni_2026_10_27(monkeypatch):
    monkeypatch.setattr(settings, "donation_enabled", True)
    monkeypatch.setattr(settings, "garmin_cifernik_data", False)
    monkeypatch.setattr(settings, "enable_export", False)
    monkeypatch.setattr(settings, "enable_photo_upload", True)
    monkeypatch.setattr(settings, "oura_client_id", "x")
    monkeypatch.setattr(settings, "oura_client_secret", "")
    m = _zavolej()["modules"]
    assert m["donation"] is True
    assert m["garmin_cifernik_data"] is False
    assert m["export"] is False
    assert m["photo_upload"] is True
    assert m["oura"] is False  # bez secretu OAuth Oury nejde
    assert m["garmin_ciq"] is True


def test_serverove_pollery_cgm_podle_klice_2026_10_27(monkeypatch):
    monkeypatch.setattr(settings, "credentials_encryption_key", "")
    monkeypatch.setattr(settings, "garmin_encryption_key", "")
    m = _zavolej()["modules"]
    assert m["dexcom_server_poll"] is False and m["libre_server_poll"] is False
    monkeypatch.setattr(settings, "credentials_encryption_key", "k" * 44)
    m = _zavolej()["modules"]
    assert m["dexcom_server_poll"] is True and m["libre_server_poll"] is True


def test_reset_hesla_emailem_podle_smtp_2026_10_27(monkeypatch):
    from routers import password_reset as pr

    monkeypatch.setattr(pr, "SMTP_USER", "")
    monkeypatch.setattr(pr, "SMTP_PASSWORD", "")
    assert _zavolej()["modules"]["password_reset_email"] is False
    monkeypatch.setattr(pr, "SMTP_USER", "u")
    monkeypatch.setattr(pr, "SMTP_PASSWORD", "p")
    # ⭐ VV-S1 (28. 10. 2026): bez SMTP_HOST (už bez výchozího serveru
    # majitele) e-mail neodejde ⇒ False; s hostem True.
    monkeypatch.setattr(pr, "SMTP_HOST", "")
    assert _zavolej()["modules"]["password_reset_email"] is False
    monkeypatch.setattr(pr, "SMTP_HOST", "smtp.example.test")
    assert _zavolej()["modules"]["password_reset_email"] is True


def test_selhani_modulu_neshodi_force_update_2026_10_27(monkeypatch):
    def _boom():
        raise RuntimeError("boom")

    monkeypatch.setattr(vi, "server_modules", _boom)
    body = _zavolej()
    assert "modules" not in body
    for pole in STARA_POLE:
        assert pole in body
    assert body["api_contract_version"] == 1


async def test_endpoint_bez_prihlaseni_vraci_moduly_2026_10_27(client):
    resp = await client.get("/api/v1/version-info")
    assert resp.status_code == 200
    data = resp.json()
    assert "min_supported_version" in data
    assert set(data["modules"]) == MODULY
