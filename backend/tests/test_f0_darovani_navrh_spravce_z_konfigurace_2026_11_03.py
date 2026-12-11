"""📜 F0 skupina F (3. 11. 2026) — návrhy textů darování: jasně NÁVRH, správce z konfigurace.

⭐ Majitel 3. 11. 2026: F — *„pustit hned ven, není důvod je tutlat"* ⇒ 3 návrhy
textů darování (`contracts/donation/texts/{cs,en,sk}.json`) mohou do veřejného
repa hned, ALE:
  • musí být zřetelně označené „NÁVRH – zatím neschváleno advokátem"
    (en „DRAFT – not yet reviewed by a lawyer");
  • jméno a kontakt správce ⛔ natvrdo — z konfigurace serveru
    (`DONATION_CONTROLLER_NAME` / `DONATION_CONTROLLER_EMAIL`), aby tripwire
    exportu nezastavil export na jménu majitele;
  • ⛔ souhlas v6 v `consent_texts.json` se NEMĚNÍ (zůstává do advokáta).

Dnes spadne (jméno a e-mail majitele v textech, žádná konfigurace, staré
označení) → po opravě projde. ⛔ Hodnoty majitele jen jako otisky.
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from services.donation import dokumenty as D
from tests import _otisky_majitele as om

BACKEND = Path(__file__).resolve().parents[1]
TEXTY = BACKEND / "contracts" / "donation" / "texts"
OZNACENI = {
    "cs": "**NÁVRH – zatím neschváleno advokátem, není platné.**",
    "sk": "**NÁVRH – zatiaľ neschválené advokátom, nie je platné.**",
    "en": "**DRAFT – not yet reviewed by a lawyer, not valid.**",
}


@pytest.fixture
def bez_spravce(monkeypatch):
    from config import settings

    monkeypatch.setattr(settings, "donation_controller_name", "")
    monkeypatch.setattr(settings, "donation_controller_email", "")
    return monkeypatch, settings


@pytest.mark.parametrize("lang", ["cs", "en", "sk"])
def test_f_soubory_bez_jmena_a_emailu_majitele_2026_11_03(lang):
    raw = (TEXTY / f"{lang}.json").read_text(encoding="utf-8")
    nalezene = om.najdi(raw, {om.JMENO, om.PRIJMENI, om.EMAIL_JMENO,
                              om.PROVOZNI_UZIVATEL})
    assert not nalezene, om.popis(nalezene)
    data = json.loads(raw)
    # ⭐ 1. 12. 2026: majitel potvrdil právní texty (25. a 26. 11. „ano“) ⇒ approved.
    assert data["status"] == "approved"
    # ⭐ RUN10 (majitel 13. 11. 2026 „slovo navrh -> smazat vsude a texty
    # upravit jakoze kompletne“): označení NÁVRH / DRAFT ani zástupné
    # „[doplní se]“ / poznámky pro advokáta v textech NEJSOU.
    for doc in data["documents"]:
        assert OZNACENI[lang] not in doc["body_markdown"], (lang, doc["id"])
        for slovo in ("NÁVRH", "DRAFT", "(NÁVRH)", "[doplní", "[Doplní", "[to be",
                      "[To be", "advokát", "Lawyer", "❔"):
            assert slovo not in doc["body_markdown"], (lang, doc["id"], slovo)
            assert slovo not in doc["title"], (lang, doc["id"], slovo)
    vse = "".join(d["body_markdown"] for d in data["documents"])
    assert D.ZASTUPNE_SPRAVCE in vse and D.ZASTUPNE_EMAIL in vse


@pytest.mark.parametrize("lang", ["cs", "en", "sk"])
def test_f_bez_konfigurace_text_rekne_nenastaveno_2026_11_03(bez_spravce, lang):
    d = D.dokumenty(lang)
    vse = "\n".join(x["body_markdown"] for x in d["documents"])
    jmeno, email = D.NENASTAVENO[lang]
    assert jmeno in vse and email in vse
    assert D.ZASTUPNE_SPRAVCE not in vse and D.ZASTUPNE_EMAIL not in vse
    assert "{" not in vse.replace("{{", "")  # žádná nedosazená zástupná značka


def test_f_s_konfiguraci_dosadi_spravce_2026_11_03(bez_spravce):
    monkeypatch, settings = bez_spravce
    monkeypatch.setattr(settings, "donation_controller_name", "Pacient A Správce")
    monkeypatch.setattr(settings, "donation_controller_email", "spravce@example.test")
    for lang in ("cs", "en", "sk"):
        vse = "\n".join(x["body_markdown"] for x in D.dokumenty(lang)["documents"])
        assert vse.count("Pacient A Správce") >= 4, lang
        assert vse.count("spravce@example.test") >= 4, lang
        assert D.NENASTAVENO[lang][0] not in vse


def test_f_souhlas_v6_zustava_beze_zmeny_2026_11_03():
    """⛔ Souhlas darování v `consent_texts.json` (v6) do advokáta beze změny —
    F0 F se ho netýká (změna = nová verze = všem znovu)."""
    data = json.loads((BACKEND / "consent_texts.json").read_text(encoding="utf-8"))
    assert "data_donation" in json.dumps(data, ensure_ascii=False)
    src = (BACKEND / "services" / "donation" / "dokumenty.py").read_text(encoding="utf-8")
    assert "consent_texts" not in src


def test_f_config_a_env_example_2026_11_03():
    from config import Settings

    assert Settings.model_fields["donation_controller_name"].default == ""
    assert Settings.model_fields["donation_controller_email"].default == ""
    env = (BACKEND.parent / ".env.example").read_text(encoding="utf-8")
    # 13. 11. 2026 majitel: vzor jako jeho server => kontakt spravce = verejny kontakt projektu.
    assert "\nDONATION_CONTROLLER_NAME=" in env  # 13. 11. 2026 majitel: jmeno spravce vyzkumu ve vzoru
    # ⛔ adresa doslova ne (strazni test otisku majitele) - jen ze je vyplnena kontaktem na domene projektu
    import re as _re
    assert _re.search(r"(?m)^DONATION_CONTROLLER_EMAIL=[^@\s]+@glucobite\.app$", env)
