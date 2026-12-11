"""F9 (23. 10. 2026) — nový souhlas ``data_donation`` (K7, ⚖️ pracovní text).

⭐ Dnes spadne (účel neexistuje) → po implementaci projde.
* účel je ve výčtu a má použitelný text (dědí globální verzi 5);
* re-consent politika ho zná (smí se zastavit) a text o lhůtě říká pravdu;
* brána je fail-closed a NEZÁVISLÁ na ``consent_enforced``;
* oprava „anonymizovaných“ ⇒ „pseudonymizovaných“ v docstringu účelů.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from models.consent_purpose import CONSENT_PURPOSE_SET, ConsentPurpose
from services import consent_katalog, reconsent_policy

BACKEND = Path(__file__).resolve().parents[1]


def test_ucel_existuje_a_ma_text_2026_10_23():
    assert ConsentPurpose.DATA_DONATION.value == "data_donation"
    assert "data_donation" in CONSENT_PURPOSE_SET
    assert consent_katalog.ma_text("data_donation") is True
    # ⭐ 25. 10. 2026 (F9-S/F9-M, nové znění — automatické odesílání): vlastní
    # verze 6 jen u data_donation (verze per účel); dřív dědil globální 5.
    # ⭐ RUN10 13. 11. 2026 (majitel): znění bez NÁVRH ⇒ verze 7.
    assert consent_katalog.verze_ucelu("data_donation") == 7


def test_text_je_pracovni_a_poctivy_2026_10_23():
    data = json.loads((BACKEND / "consent_texts.json").read_text(encoding="utf-8"))
    polozka = data["locales"]["cs"]["data_donation"]
    # ⭐ 25. 10. 2026: NÁVRH s automatickým odesíláním (majitel) ⇒ věta
    # „server ho nikam neposílá“ už neplatí; hlídá se nové znění.
    assert polozka["version"] == 7
    assert "data_donation_pracovni_text_2026_10_23" in data["_meta"]
    assert "data_donation_navrh_2026_10_25" in data["_meta"]
    telo = polozka["body"]
    for nutne in ("Pseudonymizovaná data nejsou anonymní", "1× denně automaticky",
                  "Jen pro dospělé", "Odvolání kdykoli", "názvy", "datum ani rok narození"):
        assert nutne in telo, nutne
    assert "server ho nikam neposílá" not in telo
    # ⭐ RUN10 13. 11. 2026: bez NÁVRH, bez zástupných [doplní se], bez jména správce natvrdo.
    for zakazane in ("NÁVRH", "[doplní", "advokát", "@glucobite.app"):
        assert zakazane not in telo, zakazane
        assert zakazane not in polozka["title"], zakazane
    assert "nejdéle 24 měsíců" in telo
    cyklus = data["locales"]["cs"]["data_donation_cycle"]
    assert cyklus["version"] == 6
    assert "NÁVRH" not in cyklus["body"] and "NÁVRH" not in cyklus["title"]


def test_reconsent_politika_zna_ucel_2026_10_23():
    prehled = reconsent_policy.prehled()
    assert prehled["data_donation"]["smi_se_zastavit"] is True
    assert "nikdo" not in prehled["data_donation"]["duvod"]


def test_docstring_rika_pseudonymizovanych_2026_10_23():
    zdroj = (BACKEND / "models" / "consent_purpose.py").read_text(encoding="utf-8")
    assert "(anonymizovaných)" not in zdroj
    assert "(pseudonymizovaných)" in zdroj


@pytest.mark.asyncio
async def test_brana_je_fail_closed_2026_10_23(monkeypatch):
    from services.donation import souhlas

    class _Rozbita:
        def __init__(self, _db):
            pass

        async def has_consent(self, *_a):
            raise RuntimeError("DB pryč")

    monkeypatch.setattr(souhlas, "ConsentService", _Rozbita)
    assert await souhlas.ma_souhlas_darovani(object(), 1) is False


@pytest.mark.asyncio
async def test_brana_nezavisi_na_consent_enforced_2026_10_23(monkeypatch):
    from config import settings
    from services.donation import souhlas

    class _Bez:
        def __init__(self, _db):
            pass

        async def has_consent(self, *_a):
            return False

    monkeypatch.setattr(settings, "consent_enforced", False)
    monkeypatch.setattr(souhlas, "ConsentService", _Bez)
    assert await souhlas.ma_souhlas_darovani(object(), 1) is False
    zdroj = (BACKEND / "services" / "donation" / "souhlas.py").read_text(encoding="utf-8")
    assert "require_consent(" not in zdroj


@pytest.mark.db
@pytest.mark.asyncio
async def test_seed_pri_startu_vyrobi_radek_a_g7_ok_2026_10_23(db):
    """⚠️ Jen s DB: seed nového účelu ⇒ stav ``ok`` (brána G7)."""
    from sqlalchemy import select

    from models.consent_version import ConsentVersion
    from services.consent_seed_pri_startu import zajisti_texty_souhlasu

    class _Sf:
        def __call__(self):
            return self

        async def __aenter__(self):
            return db

        async def __aexit__(self, *a):
            return False

    assert await zajisti_texty_souhlasu(_Sf()) in ("ok", "naseedovano")
    radek = (await db.execute(select(ConsentVersion).where(
        ConsentVersion.purpose == "data_donation", ConsentVersion.version == 7))).scalars().first()
    assert radek is not None and radek.text_hash
