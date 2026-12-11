"""U6-6 (13. 10. 2026): texty karty dávky VYKAJÍ a mají diakritiku.

Rozhodnutí majitele 13. 10. 2026: všechny texty karty dávky (návrh k jídlu,
korekce, „Na pero", strop aktivního inzulinu, porce / historie) oslovují
uživatele VYKÁNÍM v množném čísle bez rodu („Zkontrolujte", „jste snědli",
„Rozhodnutí je na vás") a mají správnou českou diakritiku. Majitel na kartě
viděl např. „Rozhodni sám (klidně 0).", „Orientacni doporuceni — konzultujte
s lekarem." a „KOLIKRÁT jsi snědl svou běžnou porci.".

⛔ JEN TEXT: klíče, placeholdery `{…}`, čísla ani podmínky se nemění
(výpočet dávky, `na_pero.py` a golden testy beze změny).

CO SE HLÍDÁ
  A. `bolus.*` / `korekce.*` v `locales/cs.py`: žádné tykání (jsi, ti, tvůj…,
     rozkaz „zkontroluj / rozhodni / počkej…", 2. os. „máš / víš…"), žádné
     „sám / sama" ani „SNÍŽIL JSEM TI" (oslovení / hlas appky bez rodu).
     Výjimka jen výslovně v `_VYJIMKY` (s důvodem). U6-9 (13. 10. 2026):
     poslední výjimka („tvé" v `portion_over_catalog_multiple`) zrušena —
     majitel schválil vykání i v golden literálu („ty texty prosím").
  B. Žádná známá slova bez diakritiky („Orientacni", „davka", „prekrocily"…).
  C. Placeholdery změněných klíčů jsou TYTÉŽ jako před U6-6 (jinak by
     `str.format` spadl nebo tiše vypustil číslo).
  D. `bolus.combined_iob_cap` (cs i en) začíná jedním z prefixů, které
     mobil hledá přes `startsWith` v `meal_insight_card.dart`
     (`_jeHlaskaKombIob`) — jinak by se hláška na kartě ukázala dvakrát.
     Mobil si nechává i starý prefix bez diakritiky (starý server).
  E. Popis endpointu `/suggest` (OpenAPI) má diakritiku.

„Dnes padá" (HEAD 8e4b64bb): A našel tykání / rod ve 24 klíčích (např.
`bolus.na_pero.mene_nez_krok` „Rozhodni sám", `bolus.portion_basis.v1`
„jsi snědl", `bolus.dose_adjusted.v1` „SNÍŽIL JSEM TI"), B ve 20 klíčích
(`bolus.disclaimer.v1` „Orientacni doporuceni… lekarem", `bolus.combined_iob_cap`
„davka by prekrocily"…), E „Orientacni — konzultujte s lekarem.".
C a D jsou pojistky (na HEAD projdou, po změně textu musí projít dál).
"""
from __future__ import annotations

import re
import string
from pathlib import Path

import pytest

from locales import cs, en
from utils.i18n import translator

_KOREN = Path(__file__).resolve().parents[2]
_KARTA = _KOREN / "mobile" / "lib" / "presentation" / "widgets" / "meal_insight_card.dart"
_ROUTER = Path(__file__).resolve().parents[1] / "routers" / "bolus_calculator.py"

_P = r"[^\W\d_]"  # písmeno (Unicode)

_TYKANI = [
    "jsi", "tě", "ti", "tebe", "tobě", "tebou", "tvůj", "tvoje", "tvá", "tvé",
    "tvého", "tvém", "tvou", "tvoji", "tvých", "tvým", "sis", "ses", "abys",
    "klepni", "ťukni", "rozhodni", "zkus", "zadej", "zkontroluj", "nastav",
    "oprav", "ověř", "uprav", "počkej", "zvaž", "změř", "započítej", "doplň",
    "spočítej", "odečti", "vyber", "potvrď", "sám", "sama",
]
_TYKANI_RE = re.compile(
    rf"(?<!{_P})(?:{'|'.join(_TYKANI)})(?!{_P})", re.IGNORECASE)
_DRUHA_OSOBA_RE = re.compile(
    rf"(?<!{_P})({_P}+(?:eš|íš|áš))(?!{_P})", re.IGNORECASE)
_NE_DRUHA_OSOBA = {"váš", "náš", "příliš", "nejspíš"}
# Hlas appky v 1. os. mužského rodu („SNÍŽIL JSEM TI DÁVKU") — bez rodu.
_JSEM_RE = re.compile(rf"{_P}+l\s+jsem(?!{_P})|jsem\s+{_P}+l(?!{_P})",
                      re.IGNORECASE)

# ⛔ Výjimky (klíč → slova, která tam ZATÍM smějí zůstat) — každá s důvodem.
# U6-9 (13. 10. 2026): prázdné — `portion_over_catalog_multiple` už vyká.
_VYJIMKY: dict[str, set[str]] = {}

# Slova, která se v textech karty psala BEZ diakritiky (celá slova).
_BEZ_DIAKRITIKY = [
    "Orientacni", "doporuceni", "lekarem", "davka", "davku", "davky",
    "davkami", "prekrocily", "Aktivni", "aktivniho", "hypoglykemie",
    "osetrete", "Aktualni", "neni", "starsi", "glykemie", "glykemii",
    "pouzita", "NIZKOU", "Zmerte", "zvazte", "rucne", "Uspesne", "nemaji",
    "zaznamenane", "snizena", "kvuli", "klesajicimu", "klesa", "mensi",
    "vyckejte", "poslednich", "prumer", "Hodne", "absolutnim",
    "bezpecnostnim", "prevysuje", "potrebu", "jidla", "sacharidu", "Vysoky",
    "nedavkujte", "presnost", "nedostupny", "malo", "potreba", "aplikovana",
    "rozdil", "pouzit", "serverovy",
]
_BEZ_DIAKRITIKY_RE = re.compile(
    rf"(?<!{_P})(?:{'|'.join(_BEZ_DIAKRITIKY)})(?!{_P})", re.IGNORECASE)

# Placeholdery klíčů změněných v U6-6 — přesně jako před změnou (HEAD 8e4b64bb).
_PLACEHOLDERY_PRED_U6_6 = {
    "bolus.disclaimer.v1": set(),
    "bolus.hypo_block.v1": set(),
    "bolus.cgm_stale.v1": set(),
    "bolus.no_recorded_boluses": set(),
    "bolus.falling_correction": {"new", "old", "predicted"},
    "bolus.falling_dose": set(),
    "bolus.falling_fast": {"rate"},
    "bolus.stacking": set(),
    "bolus.relative_cap": {"cap", "label"},
    "bolus.cap.average": set(),
    "bolus.cap.icr": set(),
    "bolus.combined_iob_cap": {"cap", "new"},
    "bolus.high_iob": set(),
    "bolus.absolute_cap": {"cap"},
    "bolus.tdd40_warning": {"dose", "limit"},
    "bolus.eat_carbs_reason": {"carbs", "iob"},
    "bolus.eat_carbs_warning": set(),
    "bolus.na_pero.mene_nez_krok": {"step"},
    "korekce.nevim_cgm": set(),
    "korekce.nevim_isf": set(),
    "korekce.nula.pokles": set(),
    "korekce.upozorneni.N1": {"cas"},
    "korekce.upozorneni.N2": set(),
    "korekce.upozorneni.N3": {"iob"},
    "bolus.iob_strop_varovani": {"cap", "iob", "strop"},
    "bolus.iob_strop_varovani_nula": {"iob", "strop"},
    "bolus.isf_nesouhlas": {"pocet", "rucni", "vypocteny"},
    "bolus.isf_rule_100": {"isf", "tdd"},
    "bolus.isf_tdd_sparse": {"days", "minimum"},
    "bolus.isf_unavailable": set(),
    "bolus.iob_diag": {"client", "difference", "server"},
    "bolus.portion_basis.v1": {"amount", "catalog", "multiplier", "unit"},
    "bolus.portion_unresolved.v1": {"detail"},
    "bolus.portion_unresolved.reason.measured_unit_without_catalog": set(),
    "bolus.history_block.v1": {"computed", "history", "limit"},
    "bolus.dose_limited.bez_puvodni": {"final", "labels"},
    "bolus.dose_limited.v1": {"final", "labels", "original"},
    "bolus.dose_adjusted.v1": {"delta", "final", "original", "reasons"},
    "bolus.dose_adjusted_up.v1": {"delta", "final", "original", "reasons"},
    "bolus.dose_adjusted_pred_stropem.v1": {"labels", "reasons"},
    "bolus.dose_adjusted_up_pred_stropem.v1": {"labels", "reasons"},
    "bolus.adjust_reason.G4_low_glucose_warning": set(),
    "bolus.limit.G1_max_dose_cap": set(),
    "bolus.carbs_mismatch.v1": {"catalog", "client"},
}


def _karta_klice() -> dict[str, str]:
    return {k: v for k, v in cs.MESSAGES.items()
            if k.startswith(("bolus.", "korekce."))}


def _placeholdery(text: str) -> set[str]:
    return {pole for _, pole, _, _ in string.Formatter().parse(text)
            if pole is not None}


def _tykani(klic: str, text: str) -> list[str]:
    nalez = [m.group(0) for m in _TYKANI_RE.finditer(text)]
    nalez += [m.group(1) for m in _DRUHA_OSOBA_RE.finditer(text)
              if m.group(1).lower() not in _NE_DRUHA_OSOBA]
    nalez += [m.group(0) for m in _JSEM_RE.finditer(text)]
    povolene = _VYJIMKY.get(klic, set())
    return [w for w in nalez if w.lower() not in povolene]


def test_texty_karty_davky_vykaji_bez_rodu_2026_10_13():
    nalezy = {k: h for k, v in _karta_klice().items() if (h := _tykani(k, v))}
    assert nalezy == {}, f"tykání / rod v textech karty dávky: {nalezy}"


def test_texty_karty_davky_maji_diakritiku_2026_10_13():
    nalezy = {k: _BEZ_DIAKRITIKY_RE.findall(v)
              for k, v in _karta_klice().items()
              if _BEZ_DIAKRITIKY_RE.search(v)}
    assert nalezy == {}, f"slova bez diakritiky: {nalezy}"


@pytest.mark.parametrize("klic", sorted(_PLACEHOLDERY_PRED_U6_6))
def test_placeholdery_beze_zmeny_2026_10_13(klic):
    assert _placeholdery(cs.MESSAGES[klic]) == _PLACEHOLDERY_PRED_U6_6[klic]
    # Anglický text má tytéž placeholdery (stejné volání `tr(...)`).
    if klic in en.MESSAGES:
        assert _placeholdery(en.MESSAGES[klic]) == _PLACEHOLDERY_PRED_U6_6[klic]


def _prefixy_mobilu() -> list[str]:
    zdroj = _KARTA.read_text(encoding="utf-8")
    telo = re.search(
        r"static bool _jeHlaskaKombIob\(String w\) \{(.*?)\n  \}", zdroj, re.S)
    assert telo, "meal_insight_card.dart: _jeHlaskaKombIob nenalezena"
    prefixy = re.findall(r"startsWith\('([^']*)'\)", telo.group(1))
    assert len(prefixy) >= 3, prefixy
    return prefixy


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_kombinovany_strop_sedi_s_prefixem_v_mobilu_2026_10_13(locale):
    text = translator(locale)("bolus.combined_iob_cap", cap=16.0, new=4.0)
    prefixy = _prefixy_mobilu()
    assert any(text.startswith(p) for p in prefixy), (text, prefixy)


def test_mobil_zna_stary_i_novy_prefix_2026_10_13():
    """Starý server posílá text bez diakritiky — mobil ho musí poznat dál."""
    prefixy = _prefixy_mobilu()
    assert "IOB + davka by prekrocily" in prefixy
    assert "IOB + dávka by překročily" in prefixy


def test_popis_suggest_ma_diakritiku_2026_10_13():
    zdroj = _ROUTER.read_text(encoding="utf-8")
    assert "Orientacni — konzultujte s lekarem." not in zdroj
    assert "Orientační — konzultujte s lékařem." in zdroj
