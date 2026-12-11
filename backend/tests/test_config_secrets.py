"""
AUDIT-FIX 2026-07 (uloha 6.1): testy fail-fast guardu na slabe sekrety
v config.Settings.

Bezi BEZ databaze — testuje se JEN validace Settings:

    pytest tests/test_config_secrets.py

Session-scoped autouse fixtura `setup_schema` z conftest.py (drop/create
tabulek v test DB) je nize prepsana no-op verzi, aby tento modul nevyzadoval
bezici PostgreSQL. Pri behu cele sady s DB se nic nemeni — ostatni moduly
dostanou puvodni fixturu.
"""
import logging

import pytest
from pydantic import ValidationError

from config import Settings

# ── no-DB override ────────────────────────────────────────────────────────────


@pytest.fixture(scope="session")
def setup_schema():
    """No-op prepis DB fixtury z conftest.py — tento modul DB nepotrebuje."""
    yield


# ── testovaci hodnoty ─────────────────────────────────────────────────────────

STRONG_JWT = "9f3c1a7e5b2d8f4a6c0e9b1d3f5a7c2e" * 2  # 64 hex znaku, zadny vzor
STRONG_ADMIN = "Kv7#pQz9!wXr4@Nb"
STRONG_DB_URL = "postgresql+asyncpg://glucobite:Xk9mQ2pLr7vWnZ4t@db:5432/glucobite"

# Slaby JWT stejneho tvaru jako drivejsi vyvojova hodnota (vzory "lokalni" /
# "test"). ⭐ F0 E, majitel 3. 11. 2026: ⛔ drivejsi skutecne hodnoty z .env
# v testu doslovne nejsou — vymyslena hodnota chyti STEJNY vzor.
LIVE_WEAK_JWT = "tohle-je-vymyslene-lokalni-testovaci-tajemstvi-nad-32-znaku"


def make_settings(**overrides):
    """Settings bez .env a s explicitnimi kwargs (prebiji env promenne)."""
    kwargs = dict(
        _env_file=None,
        environment="production",
        database_url=STRONG_DB_URL,
        jwt_secret_key=STRONG_JWT,
        admin_password=STRONG_ADMIN,
        status_api_key="",
        garmin_encryption_key="",
    )
    kwargs.update(overrides)
    return Settings(**kwargs)


# ── production: fail-fast ─────────────────────────────────────────────────────


class TestProductionFailFast:
    def test_zivy_testovaci_jwt_odmitne_start(self):
        # Akceptacni kriterium ulohy 6.1: ENVIRONMENT=production + testovaci
        # JWT secret z .env -> Settings() spadne -> backend NENASTARTUJE.
        with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
            make_settings(jwt_secret_key=LIVE_WEAK_JWT)

    def test_jwt_se_vzorem_test(self):
        with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
            make_settings(jwt_secret_key="x" * 40 + "-TEST-" + "y" * 10)

    def test_prazdny_jwt(self):
        with pytest.raises(ValidationError, match="JWT_SECRET_KEY"):
            make_settings(jwt_secret_key="")

    def test_kratky_jwt(self):
        # Zadny zakazany vzor, ale < 32 znaku (viz .env.example: min 32).
        with pytest.raises(ValidationError, match="32"):
            make_settings(jwt_secret_key="smyslene-9f3c1a7")  # 16 znaku, smyslena hodnota

    def test_admin_password_admin123(self):
        with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
            make_settings(admin_password="admin123")

    def test_prazdne_admin_password_smi_vv_s5(self):
        # ⭐ VV-S5 (29. 10. 2026, majitel 28. 10.: „ok jak doporucujes, admin
        # password prazdne = prvni spravce“): prázdné heslo = žádný seed správce,
        # správcem je první registrovaný účet ⇒ start NEblokuje (dřív raise).
        settings = make_settings(admin_password="")
        assert settings.admin_password == ""

    def test_changeme_s_podtrzitky_z_env_example(self):
        # "CHANGE_ME_strong_password" nesmi projit — normalizace oddelovacu
        # ('_', '-') musi zajistit match vzoru "changeme".
        with pytest.raises(ValidationError, match="changeme"):
            make_settings(admin_password="CHANGE_ME_strong_password")

    def test_db_heslo_znamy_default(self):
        # Heslo bez zakazaneho vzoru -> musi ho chytit seznam znamych defaultu
        # (od 3. 11. 2026 seznam otisku, F0 E). "glucobite" = DB user == heslo.
        url = "postgresql+asyncpg://glucobite:glucobite@db:5432/glucobite"
        with pytest.raises(ValidationError, match="DATABASE_URL"):
            make_settings(database_url=url)

    def test_db_url_bez_hesla_projde(self):
        # URL bez hesla (napr. peer auth) guard neblokuje.
        settings = make_settings(
            database_url="postgresql+asyncpg://glucobite@db:5432/glucobite"
        )
        assert settings.environment == "production"

    def test_status_api_key_slaby_kdyz_nastaveny(self):
        with pytest.raises(ValidationError, match="STATUS_API_KEY"):
            make_settings(status_api_key="changeme-api-key")

    def test_status_api_key_prazdny_smi(self):
        # Prazdny STATUS_API_KEY = endpoint fail-closed (401) — guard
        # nesmi kvuli nemu blokovat start.
        settings = make_settings(status_api_key="")
        assert settings.status_api_key == ""

    def test_hlaska_vyjmenuje_vsechny_slabe_sekrety(self):
        with pytest.raises(ValidationError) as exc_info:
            make_settings(jwt_secret_key=LIVE_WEAK_JWT, admin_password="admin123")
        message = str(exc_info.value)
        assert "JWT_SECRET_KEY" in message
        assert "ADMIN_PASSWORD" in message

    def test_environment_case_insensitive(self):
        with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
            make_settings(environment="Production", admin_password="admin123")

    def test_environment_prod_alias(self):
        with pytest.raises(ValidationError, match="ADMIN_PASSWORD"):
            make_settings(environment="prod", admin_password="admin123")

    def test_silne_sekrety_projdou(self):
        settings = make_settings()
        assert settings.environment == "production"
        assert settings.jwt_secret_key == STRONG_JWT


# ── development: jen warning, zadny pad ──────────────────────────────────────


class TestDevelopmentWarnsOnly:
    def test_slabe_sekrety_nespadnou_jen_varuji(self, caplog):
        with caplog.at_level(logging.WARNING, logger="glucobite.config"):
            settings = make_settings(
                environment="development",
                jwt_secret_key=LIVE_WEAK_JWT,
                admin_password="admin123",
            )
        # Nespadlo — presne stav dnesniho dev serveru.
        assert settings.environment == "development"
        # Varovani jmenuje konkretni sekrety.
        assert "SLABE SEKRETY" in caplog.text
        assert "JWT_SECRET_KEY" in caplog.text
        assert "ADMIN_PASSWORD" in caplog.text

    def test_hodnota_sekretu_neunikne_do_logu(self, caplog):
        with caplog.at_level(logging.WARNING, logger="glucobite.config"):
            make_settings(environment="development", jwt_secret_key=LIVE_WEAK_JWT)
        assert LIVE_WEAK_JWT not in caplog.text

    def test_silne_sekrety_bez_varovani(self, caplog):
        with caplog.at_level(logging.WARNING, logger="glucobite.config"):
            make_settings(environment="development")
        assert "SLABE SEKRETY" not in caplog.text
