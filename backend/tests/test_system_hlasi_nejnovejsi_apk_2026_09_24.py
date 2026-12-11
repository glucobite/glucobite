"""📱 `/system` pro dohled hlásí, jaké APK je NEJNOVĚJŠÍ (24. 9. 2026).

🗣️ Majitel 24. 9. 2026: *„HA upozornění, že NĚKDO z pacientů používá starší
APK než je nové — i s informací, zda je APK kompletně kompatibilní, nebo to
chce poslat novou verzi danému uživateli."*

Dohled to srovnává s verzí pacienta z heartbeatu. ⭐ Nejnovější verze musí
být TÁŽ, kterou server říká telefonu v `/api/v1/version-info` — jinak by
dohled a appka tvrdily každý něco jiného. Obojí jde ze `settings.latest_app_version`
(= `build_info.LATEST_APP_VERSION`, `.env` přebije).

CO SE HLÍDÁ
  A. `data.backend.latest_app_version` je v obálce `/system` a rovná se tomu,
     co dostává appka z `/version-info`.
  B. `data.backend.app_update_url_set` je jen ANO/NE — ⛔ samotný odkaz se
     do obálky ⛔ nedostane (dohled ho nepotřebuje a nemá ho kam dát).
  C. Pole jsou ADITIVNÍ — `version` zůstalo, nic se nepřejmenovalo.

    cd backend && python -m pytest tests/test_system_hlasi_nejnovejsi_apk_2026_09_24.py -q
"""
import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test")
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")

import pytest  # noqa: E402

from build_info import BACKEND_VERSION  # noqa: E402
from config import settings  # noqa: E402
from routers.version_info import version_info  # noqa: E402
from services import admin_dashboard_service as ads  # noqa: E402


def _bez_db(monkeypatch):
    """`/system` bez databáze — stejný trik jako v testu wearables (D-03)."""
    async def _db_state(db):
        return "ok", 1

    async def _mig_state(db):
        return "ok", {"current": ["0088"], "head": ["0088"], "match": True}

    async def _storage():
        return "ok", {}

    async def _ingest(db):
        return []

    monkeypatch.setattr(ads, "_database_state", _db_state)
    monkeypatch.setattr(ads, "_migrations_state", _mig_state)
    monkeypatch.setattr(ads, "_storage_state", _storage)
    monkeypatch.setattr(ads, "_scheduler_summary", lambda snap: ("ok", {}, []))
    monkeypatch.setattr(ads, "_ingest_freshness", _ingest)


@pytest.mark.asyncio
async def test_system_rika_dohledu_totez_co_telefonu(monkeypatch):
    _bez_db(monkeypatch)
    monkeypatch.setattr(settings, "latest_app_version", "9.8.7")
    monkeypatch.setattr(settings, "app_update_url", "")

    backend = (await ads.get_system(None))["data"]["backend"]
    telefon = await version_info()

    assert backend["version"] == BACKEND_VERSION  # C — nic se nerozbilo
    assert backend["latest_app_version"] == "9.8.7"
    assert backend["latest_app_version"] == telefon["latest_version"]  # A
    assert backend["app_update_url_set"] is False


@pytest.mark.asyncio
async def test_odkaz_se_neposila_jen_fakt_ze_existuje(monkeypatch):
    _bez_db(monkeypatch)
    monkeypatch.setattr(settings, "app_update_url", "https://example.test/tajny/GlucoBite.apk")

    backend = (await ads.get_system(None))["data"]["backend"]
    assert backend["app_update_url_set"] is True  # B
    assert "example.test" not in repr(backend)
    # ➕ P3 RUN9b (10. 11. 2026): `update_check` = stav kontroly veřejného
    # seznamu vydání na GitHubu (⛔ nenese APP_UPDATE_URL — hlídá řádek výš).
    assert set(backend) == {"version", "latest_app_version", "app_update_url_set", "update_check"}


@pytest.mark.asyncio
async def test_prazdny_odkaz_z_mezer_je_nenastaveny(monkeypatch):
    _bez_db(monkeypatch)
    monkeypatch.setattr(settings, "app_update_url", "   ")
    assert (await ads.get_system(None))["data"]["backend"]["app_update_url_set"] is False


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
