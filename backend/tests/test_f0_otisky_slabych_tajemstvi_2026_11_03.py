"""🔴 F0 skupina E (3. 11. 2026) — slabá tajemství v `config.py` jen jako OTISKY.

⭐ Majitel 3. 11. 2026: E „ano" — `_KNOWN_DEFAULT_SECRETS` ⇒ uložit jen osolené
otisky, porovnávat podle otisku; chování STEJNÉ (server dál odmítne tytéž slabé
hodnoty). ⛔ Bez rotace (D3). ⛔ Hodnoty nikde v testu — ani tady.

Dnes (před opravou) spadne:
  • `config._KNOWN_DEFAULT_SECRETS` existuje a nese hodnoty doslovně;
  • v hlavičce `config.py` je řetězec, jehož otisk je v seznamu slabých hodnot.
Po opravě projde. Že je odmítaná množina PŘESNĚ stejná jako dřív, hlídá
pevný seznam otisků (od 10. 12. 2026 jen 4 obecná slova, audit A-023).

Bez DB:
    cd backend && .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider \\
        tests/test_f0_otisky_slabych_tajemstvi_2026_11_03.py
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest
from pydantic import ValidationError

import config
from config import Settings

_CONFIG_PY = Path(__file__).resolve().parents[1] / "config.py"

#: Pevná množina = 4 obecná slova (admin, password, heslo, glucobite); otisky
#: dřívějších hodnot z .env odstraněny 10. 12. 2026 (nezávislý audit A-023).
#: ⛔ Měnit jen vědomě (přidání slabé hodnoty = nový otisk, ne text).
_OCEKAVANE_OTISKY = frozenset({
    "5c9a98cb098995c439b591878f5dae9432c1da945cdd7f57fe8a4146cb913931",
    "835165d679ad14ca2cabe7e505c430dfa9333a6f94f087fe67cadd203b07939c",
    "bf5f730fcb3a521a523ceba1d45b4162f82c2e4c02deb22f4e50600c5621c068",
    "f1aaf14777298eb3d73d443a0f0d3b899dfaa004999dd2ebf2cf665b941f0884",
})

_SILNE = dict(
    _env_file=None,
    environment="production",
    database_url="postgresql+asyncpg://glucobite:Xk9mQ2pLr7vWnZ4t@db:5432/glucobite",
    jwt_secret_key="smysleny-jwt-9f3c1a7e5b2d8f4a6c0e" * 2,  # smyslena silna hodnota
    admin_password="Kv7#pQz9!wXr4@Nb",
    status_api_key="",
    garmin_encryption_key="",
)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op přepis DB fixtury z conftest.py — modul DB nepotřebuje."""
    yield


def _retezce_v_hlavicce_configu() -> list[str]:
    """Řetězcové konstanty `config.py` PŘED `class Settings` (tam byl seznam)."""
    strom = ast.parse(_CONFIG_PY.read_text(encoding="utf-8"))
    vysledek: list[str] = []
    for uzel in strom.body:
        if isinstance(uzel, ast.ClassDef) and uzel.name == "Settings":
            break
        for pod in ast.walk(uzel):
            if isinstance(pod, ast.Constant) and isinstance(pod.value, str) \
                    and 0 < len(pod.value) <= 64:
                vysledek.append(pod.value)
    return vysledek


def test_e_seznam_doslovnych_hodnot_zmizel_2026_11_03():
    assert not hasattr(config, "_KNOWN_DEFAULT_SECRETS")
    assert hasattr(config, "_KNOWN_DEFAULT_SECRET_HASHES")


def test_e_v_configu_neni_zadna_slaba_hodnota_doslovne_2026_11_03():
    nalezy = [
        i for i, retezec in enumerate(_retezce_v_hlavicce_configu())
        if config._secret_fingerprint(config._normalize_secret(retezec))
        in config._KNOWN_DEFAULT_SECRET_HASHES
    ]
    # ⛔ Do hlášky jen pořadí, ⛔ hodnotu.
    assert nalezy == [], f"slabá hodnota doslovně v config.py (pořadí řetězců {nalezy})"


def test_e_odmitana_mnozina_je_presne_ta_dnesni_2026_11_03():
    assert config._KNOWN_DEFAULT_SECRET_HASHES == _OCEKAVANE_OTISKY
    assert all(len(h) == 64 and int(h, 16) >= 0 for h in _OCEKAVANE_OTISKY)


@pytest.mark.parametrize("obecna", ["admin", "password", "heslo", "glucobite",
                                    "ADMIN", " Heslo ", "pass_word"])
def test_e_obecne_slabe_hodnoty_dal_odmitnuty_2026_11_03(obecna):
    """Obecná slova (ne údaj majitele) — stejná normalizace jako dřív."""
    assert config._weak_secret_reason(obecna) == "je znamy testovaci default"


def test_e_server_v_production_dal_odmitne_slabe_db_heslo_2026_11_03():
    url = "postgresql+asyncpg://glucobite:glucobite@db:5432/glucobite"
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(**{**_SILNE, "database_url": url})
    assert Settings(**_SILNE).environment == "production"


def test_e_mechanismus_otisku_chyti_podvrzenou_hodnotu_2026_11_03(monkeypatch):
    """Mutace: vymyšlená hodnota bez vzoru projde; s jejím otiskem v seznamu ne."""
    vymyslena = "JineSlabeHeslo987"
    assert config._weak_secret_reason(vymyslena) is None
    otisk = config._secret_fingerprint(config._normalize_secret(vymyslena))
    monkeypatch.setattr(config, "_KNOWN_DEFAULT_SECRET_HASHES",
                        config._KNOWN_DEFAULT_SECRET_HASHES | {otisk})
    assert config._weak_secret_reason(vymyslena) == "je znamy testovaci default"
    url = f"postgresql+asyncpg://glucobite:{vymyslena}@db:5432/glucobite"
    with pytest.raises(ValidationError, match="DATABASE_URL"):
        Settings(**{**_SILNE, "database_url": url})
