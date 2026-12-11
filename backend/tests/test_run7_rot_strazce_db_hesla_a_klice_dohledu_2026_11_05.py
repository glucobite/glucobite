"""⭐ RUN7-ROT (RUN8 A15, 5. 11. 2026) — strážce slabých tajemství i pro
``DB_PASSWORD`` / ``POSTGRES_PASSWORD`` a ``ADMIN_DASHBOARD_SERVICE_KEY``.

Majitel 3. 11. 2026: *„1 -> jo dej mi vedet co mam ja pripadne BFU udelat“* ⇒
rozšířit strážce (``config.Settings._guard_weak_secrets``, F0 E — otisky) a
sepsat BFU postup výměny (``docs/PROVOZ-VYMENA-PRISTUPOVYCH-KLICU-2026-11-05.md``).

Dnes (před opravou) backend v ``production`` NASTARTUJE, i když je v ``.env``
``DB_PASSWORD=CHANGE_ME…`` nebo ``ADMIN_DASHBOARD_SERVICE_KEY=CHANGE_ME…`` (ze
vzoru ``.env.example``) — hlídá se jen heslo v ``DATABASE_URL``. Po opravě odmítne
stejně jako u ostatních tajemství. Prázdný klíč dohledu = dohled vypnutý
(fail-closed 401) ⇒ smí; prázdné ``DB_PASSWORD`` backend nečte (heslo nese
``DATABASE_URL``) ⇒ smí.

⛔ Hodnoty tajemství nikdy do hlášky. ⛔ Šifrovací klíče se tu neřeší (nerotují se).
Bez DB.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from config import Settings

_SILNE = dict(
    _env_file=None,
    environment="production",
    database_url="postgresql+asyncpg://glucobite:Xk9mQ2pLr7vWnZ4t@db:5432/glucobite",
    jwt_secret_key="smysleny-jwt-9f3c1a7e5b2d8f4a6c0e" * 2,  # smyšlená silná hodnota
    admin_password="Kv7#pQz9!wXr4@Nb",
    status_api_key="",
    garmin_encryption_key="",
)

#: veřejné zástupné hodnoty ze vzoru `.env.example` (⛔ žádné skutečné tajemství)
_VZOR_DB = "CHANGE_ME_strong_password"
_VZOR_KLIC = "CHANGE_ME_random_service_key"


@pytest.fixture(scope="session")
def setup_schema():
    """No-op přepis DB fixtury z conftest.py — modul DB nepotřebuje."""
    yield


@pytest.mark.parametrize("pole,nazev,hodnota", [
    ("db_password", "DB_PASSWORD", _VZOR_DB),
    ("postgres_password", "POSTGRES_PASSWORD", _VZOR_DB),
    ("db_password", "DB_PASSWORD", "test1234567890abcdef"),
    ("admin_dashboard_service_key", "ADMIN_DASHBOARD_SERVICE_KEY", _VZOR_KLIC),
    ("admin_dashboard_service_key", "ADMIN_DASHBOARD_SERVICE_KEY", "glucobite"),
])
def test_rot_slabe_tajemstvi_v_production_odmitnuto_2026_11_05(pole, nazev, hodnota):
    with pytest.raises(ValidationError) as e:
        Settings(**{**_SILNE, pole: hodnota})
    zprava = str(e.value)
    assert nazev in zprava
    assert hodnota not in zprava  # ⛔ hodnota do hlášky / logu


@pytest.mark.parametrize("pole", ["db_password", "postgres_password",
                                  "admin_dashboard_service_key"])
def test_rot_prazdne_smi_2026_11_05(pole):
    assert Settings(**{**_SILNE, pole: ""}).environment == "production"


def test_rot_silne_hodnoty_projdou_2026_11_05():
    s = Settings(**{**_SILNE,
                    # V-2 (19. 11. 2026): smyšlené silné hodnoty se stopwordem
                    # gitleaks („smyslen“) ⇒ bez výjimky v .gitleaks.toml.
                    "db_password": "smysleny-db-Xk9mQ2pLr7vWnZ4t",
                    "postgres_password": "smysleny-db-Xk9mQ2pLr7vWnZ4t",
                    "admin_dashboard_service_key": "smysleny-klic-9f3c1a7e5b2d8f4a6c0e" * 2})
    assert s.environment == "production"


def test_rot_mimo_production_jen_varovani_2026_11_05(caplog):
    s = Settings(**{**_SILNE, "environment": "development", "db_password": _VZOR_DB,
                    "admin_dashboard_service_key": _VZOR_KLIC})
    assert s.environment == "development"
    text = caplog.text
    assert "DB_PASSWORD" in text and "ADMIN_DASHBOARD_SERVICE_KEY" in text
    assert _VZOR_DB not in text and _VZOR_KLIC not in text


def test_rot_hlaska_odkazuje_na_bfu_postup_2026_11_05():
    with pytest.raises(ValidationError) as e:
        Settings(**{**_SILNE, "admin_dashboard_service_key": _VZOR_KLIC})
    # ⭐ RUN10 / VR-7 (13. 11. 2026): hláška obecně pro veřejné instalace —
    # ⛔ soukromý runbook autora ani „ve složce docker“; odkaz na veřejný postup.
    assert "PROVOZ-VYMENA" not in str(e.value)
    assert "ve slozce docker" not in str(e.value)
    assert "docs/self-host/NAVOD-SPRAVCE-NASTAVENI-SERVERU.md" in str(e.value)  # 17. 11. 2026 verejny navod
    assert "SECURITY-ROTATE-SECRETS" not in str(e.value)
    assert "NIKDY nemenit" in str(e.value)


# test_rot_bfu_postup_existuje_a_nesifrovaci_klice_nerotuje_2026_11_05 (G-2, 19. 11. 2026) ->
# test_run7_rot_strazce_db_hesla_a_klice_dohledu_soukrome_2026_11_19.py: čte soukromý runbook autora
# (docs/PROVOZ-VYMENA-...), který veřejný export nenese.
