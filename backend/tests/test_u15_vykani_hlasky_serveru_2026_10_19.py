"""U15 / E1 zbytek (19. 10. 2026): chybové a vysvětlující hlášky serveru,
které uživatel vidí, VYKAJÍ.

JEN TEXT — podmínky, stavové kódy, kódy chyb, limity ani výpočet dávky se
nemění (``bolus_calculator_service.py`` beze změny).

Dnes padá (HEAD b8f8d1da): tykání v
  * ``routers/bolus_calculator.py`` (503 IOB „Zkus to za chvíli", nápovědy
    porce / sacharidů „Zkontroluj…", „tvé", „jíš… zvyš", validátory „když jsi
    nic nesnědl", „doplň ji… zadej"),
  * ``utils/validation_messages.py`` (``FIELD_ACTIONS``, ``GENERIC_ACTION``),
  * ``locales/cs.py`` + ``services/wearable_source_priority.py`` „čti spolu",
  * dalších hláškách (registrace, Libre, fotky, Oura, kategorie, strop
    sacharidů jídla / importu, meal event).
Pojistky (projdou na HEAD i po změně): stavové kódy a limity v textu.
"""
from __future__ import annotations

import ast
import asyncio
import re
from pathlib import Path

import pytest
from fastapi import HTTPException

_BACKEND = Path(__file__).resolve().parents[1]

_P = r"[^\W\d_]"  # písmeno (Unicode)
_TYKANI = [
    "jsi", "tě", "ti", "tebe", "tobě", "tvůj", "tvoje", "tvá", "tvé", "tvou",
    "tvých", "máš", "můžeš", "jíš", "zkus", "zkontroluj", "zadej", "doplň",
    "pošli", "vyber", "zvyš", "nezadávej", "nesnědl", "přihlas", "obnov", "čti",
]
_TYKANI_RE = re.compile(rf"(?<!{_P})(?:{'|'.join(_TYKANI)})(?!{_P})", re.IGNORECASE)

# Soubory s hláškami pro uživatele (ne OpenAPI popisy / logy).
_SOUBORY = [
    "routers/bolus_calculator.py",
    "utils/validation_messages.py",
    "routers/auth.py",
    "routers/libre.py",
    "routers/meal_events.py",
    "routers/oura.py",
    "schemas/meal_event.py",
    "services/meal_category_service.py",
    "services/meal_service.py",
    "services/meal_catalog_io.py",
    "services/wearable_source_priority.py",
]


def _literaly(cesta: Path) -> list[tuple[int, str]]:
    """Řetězcové literály souboru BEZ docstringů."""
    strom = ast.parse(cesta.read_text(encoding="utf-8"))
    docy = set()
    for n in ast.walk(strom):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if n.body and isinstance(n.body[0], ast.Expr) \
                    and isinstance(getattr(n.body[0], "value", None), ast.Constant):
                docy.add(id(n.body[0].value))
    return [(n.lineno, n.value) for n in ast.walk(strom)
            if isinstance(n, ast.Constant) and isinstance(n.value, str)
            and id(n) not in docy]


@pytest.mark.parametrize("soubor", _SOUBORY)
def test_hlasky_serveru_vykaji_2026_10_19(soubor):
    """⭐ DNES SPADNE: tykání v hláškách serveru."""
    nalezy = [(radek, _TYKANI_RE.findall(t)) for radek, t in
              _literaly(_BACKEND / soubor) if _TYKANI_RE.search(t)]
    assert nalezy == [], f"{soubor}: tykání {nalezy}"


def test_validacni_akce_vykaji_2026_10_19():
    """⭐ DNES SPADNE: ``FIELD_ACTIONS`` / ``GENERIC_ACTION`` tykaly."""
    from utils import validation_messages as vm

    for pole, text in {**vm.FIELD_ACTIONS, "GENERIC": vm.GENERIC_ACTION}.items():
        assert not _TYKANI_RE.search(text), f"{pole}: {text}"
    assert vm.GENERIC_ACTION == "Zkontrolujte zadanou hodnotu a zkuste to znovu."


def test_report_spo2_cte_se_spolu_vykani_a_katalog_sedi_2026_10_19():
    """⭐ DNES SPADNE: „čti spolu". cs katalog reportu = zdrojový text (EN
    překlad se hledá podle přesné shody)."""
    from locales import cs
    from services import wearable_source_priority as wsp

    text = wsp.METRIC_AGGREGATION["spo2_avg"]
    assert "čtěte spolu se spo2_measurements" in text
    assert cs.REPORT_TEXTS["report.p3b.mean_readings_per_day_read_together"] == text


def test_bolus_hlasky_nove_zneni_a_limity_beze_zmeny_2026_10_19():
    """⭐ DNES SPADNE (znění). Pojistka: limity a čísla v textu beze změny."""
    import routers.bolus_calculator as bc

    porce = bc._portions_hint(500)
    assert "Zkontrolujte u jídla v katalogu" in porce
    assert "vaší běžné porci" in porce
    assert f"{bc.PORTIONS_ABSOLUTE_MAX:g}" in porce

    sach = bc._carbs_hint(900, 400)
    assert "Zkontrolujte u jídla zadanou porci" in sach
    assert "Pokud opravdu jíte tolik, zvyšte limit" in sach
    assert "(900 g)" in sach and "400 g" in sach


def test_bolus_validatory_vykaji_2026_10_19():
    """⭐ DNES SPADNE: validátory porce / sacharidů tykaly."""
    import routers.bolus_calculator as bc

    with pytest.raises(Exception) as e0:
        bc.SuggestRequest.validate_portions(0.0)
    assert "když jste nic nesnědli, dávku nezadávejte" in str(e0.value)

    with pytest.raises(ValueError) as e1:
        bc.SuggestRequest.validate_carbs(0.0)
    assert "doplňte ji u jídla, nebo dávku zadejte ručně" in str(e1.value)

    with pytest.raises(ValueError) as e2:
        bc.SuggestRequest.validate_carbs(float("nan"))
    assert "Zkontrolujte zadanou porci u jídla" in str(e2.value)


def test_bolus_503_iob_vykani_kod_beze_zmeny_2026_10_19(monkeypatch):
    """⭐ DNES SPADNE (znění). Pojistka: 503 + kód ``iob_parametry_nedostupne``."""
    import routers.bolus_calculator as bc

    async def _spadne(*_a, **_k):
        raise RuntimeError("bez migrace")

    monkeypatch.setattr(bc, "efektivni_iob_parametry", _spadne)

    class _U:
        id = 1

    with pytest.raises(HTTPException) as e:
        asyncio.run(bc._iob_parametry_uzivatele(db=None, current_user=_U()))
    assert e.value.status_code == 503
    assert e.value.detail["kod"] == "iob_parametry_nedostupne"
    assert e.value.detail["zprava"].endswith("Zkuste to prosím za chvíli.")
