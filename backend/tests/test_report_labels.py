"""TIR POPISKY V HTML REPORTU — dvě měřítka, obě pojmenovaná.

CO TENHLE MODUL HLÍDÁ (a proč byl 18. 9. 2026 přepsán)
------------------------------------------------------
Původní znění (AUDIT-FIX 2026-07, kap. 4.3) hlídalo JEDINOU věc: že se
v ``routers/report_html.py`` nikde nevyskytuje řetězec „3,9–10,0". To byl
zástupný příznak skutečného požadavku — *TIR popisky musí popisovat cílové
rozmezí PACIENTA, ne natvrdo napsaný konsenzus* — a jako každý zástupný
příznak přestal platit, jakmile se realita posunula:

  * 18. 9. 2026 (rozhodnutí majitele) je mezinárodní TIR 3,9–10,0 v sestavě
    **vědomě viditelný** jako VEDLEJŠÍ číslo vedle hlavního (pacientského).
    Je to jediné číslo srovnatelné s prahem ≥ 70 %, s literaturou, s jinými
    CGM systémy a s vlastní historií pacienta — a jediné, které krmí
    GlucoBite Wellness Score.
  * Zákaz řetězce by tedy nově ⛔ zakazoval správné chování a tlačil by
    autora k tomu, aby číslo z reportu radši vyhodil, než aby test spadl.
  * Navíc test četl CELÝ zdroják včetně komentářů, takže padal i na
    komentáři, který jen VYSVĚTLUJE, proč se to které měřítko používá.

⭐ Nově se hlídá to, co se hlídat mělo:
  1. popisky hlavního (headline) TIR interpolují meze PACIENTA z profilu,
  2. mezinárodní rozmezí se v šabloně nepíše natvrdo — staví se z konstant
     ``STD_TIR_LOW/HIGH`` a smí být jen tam, kde je i slovo „mezinarodni",
  3. **poznámka o dvou měřítkách je v sestavě VŽDY** (dřív jen u
     nestandardního cíle) a výslovně říká, které z čísel krmí skóre.

Bod 3 je testovaný CHOVÁNÍM (``build_tir_scale_note`` je proto module-level
funkce), ne shodou řetězců. Body 1 a 2 zůstávají regresní stráží nad zdrojem —
plný render ``_build_html()`` vyžaduje kompletní ``ReportDataResponse``,
což je integrační test, ne tenhle modul.

Testy NEVYŽADUJÍ PostgreSQL (no-op setup_schema).
"""
import re
import unicodedata
from pathlib import Path

import pytest

import routers.report_html as report_html_mod


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _source() -> str:
    return Path(report_html_mod.__file__).read_text(encoding="utf-8")


#: „3,9–10,0" / „3.9-10" / „3,9&#8211;10,0" — všechny podoby mezinárodního
#: rozmezí, jak by se daly do šablony napsat natvrdo.
_STD_RANGE_RE = re.compile(
    r"3[,.]9\s*(?:-|–|&#8211;|\\u2013)\s*10(?:[,.]0)?")


def _code_lines() -> list:
    """Řádky, které NEJSOU komentář. ⚠️ Hrubé, ale pro tenhle účel dost dobré:
    hledáme řetězce, které se dostanou do HTML, a ty v komentáři nejsou."""
    return [ln for ln in _source().splitlines() if not ln.lstrip().startswith("#")]


# ═══════════════════════════════════════════════════════════════════════════
# 1. Hlavní (headline) TIR popisuje cíl PACIENTA
# ═══════════════════════════════════════════════════════════════════════════
def test_patient_range_variables_are_used():
    """TIR popisky interpoluji pacientske promenne a ty se plni z profilu."""
    src = _source()
    # ⭐ BE-4 (29. 10. 2026): v tabulce / dlaždici přes `_cislo_cz_d73` (cs čárka) — jen formát.
    assert "_cislo_cz_d73(_tir_low_html)" in src
    assert "_cislo_cz_d73(_tir_high_html)" in src
    # promenne se plni z profilu pacienta (fallback ADA 3.9/10.0)
    assert '_up_early.get("target_low")' in src
    assert '_up_early.get("target_high")' in src


def test_no_hardcoded_std_range_in_emitted_strings():
    """Mezinarodni rozmezi se v sablone ⛔ nepise natvrdo.

    Smi se objevit jen na radku, ktery ho zaroven POJMENUJE jako mezinarodni
    (nebo ho staví z konstant ``STD_TIR_*``). Tim se odlisi „vime, ze tohle je
    druhe meritko" od „zapomneli jsme predat prahy pacienta" — presne to
    rozliseni chybelo u nalezu 18. 9. 2026 (vikendova sekce, 12mesicni trend).
    """
    def _fold(s: str) -> str:
        """Bez diakritiky a malymi — v tomhle souboru se pise „mezinarodni"
        (HTML bez diakritiky) i „mezinárodní" (docstringy). ⛔ Test nesmi
        zalezet na tom, ktera podoba je zrovna na radku."""
        return "".join(c for c in unicodedata.normalize("NFD", s.lower())
                       if unicodedata.category(c) != "Mn")

    offenders = [
        ln.strip() for ln in _code_lines()
        if _STD_RANGE_RE.search(ln)
        and "mezinarodni" not in _fold(ln)
        and "STD_TIR" not in ln
    ]
    assert not offenders, (
        "natvrdo psane rozmezi 3,9-10,0 v popisku, ktery ho neoznacuje jako "
        "mezinarodni meritko:\n  " + "\n  ".join(offenders))


def test_trend_label_is_built_from_data_not_hardcoded():
    """Popisek 12mesicniho trendu bere meritko Z DAT (`trend["tir_scale"]`).

    🪤 Do 18. 9. 2026 tam byl rozsah natvrdo, zatimco vypocet (`export_report.
    get_historical_trend`) mel svuj vlastni — nedalo se poznat, jestli si
    odpovidaji.
    """
    src = _source()
    assert 'trend.get("tir_scale")' in src
    assert "{_trend_tir_lbl}" in src


# ═══════════════════════════════════════════════════════════════════════════
# 2. Poznamka o DVOU MERITKACH — testovana chovanim
# ═══════════════════════════════════════════════════════════════════════════
_NOTE = report_html_mod.build_tir_scale_note


@pytest.mark.parametrize("low,high", [
    (3.9, 10.0),   # standardni cil — poznamka se drive NEUKAZOVALA
    (3.8, 7.8),    # uzsi vlastni cil
    (3.5, 10.0),   # sirsi cil (dolni mez pod konsenzem)
])
def test_two_scale_note_is_always_rendered(low, high):
    """⛔ Poznamka nesmi zmizet ani u standardniho cile.

    Mezinarodni TIR je jedine cislo srovnatelne s prahem ≥70 % a s literaturou
    a jedine, ktere krmi Wellness Score. Kdyby v dokumentu nebylo, lekarka
    nema jak zjistit, z ceho skore vzniklo.
    """
    html = _NOTE(tir_patient=64.2, tir_low=low, tir_high=high, tir_std=71.5)
    assert html, "poznamka o dvou meritkach chybi"
    assert "dvou měřítkách" in html, "chybí veta, že jde o dvě různá měřítka"
    # obe cisla, obe rozmezi
    assert "64.2 %" in html or "64,2" in html
    assert "71,5 %" in html
    assert f"{low:.1f}".replace(".", ",") in html and f"{high:.1f}".replace(".", ",") in html  # BE-4: cs čárka
    assert "mezinárodní" in html.lower()
    # ⭐ musi byt napsano, KTERE meritko krmi skore
    assert "Wellness Score" in html


def test_two_scale_note_says_numbers_match_for_standard_target():
    """U standardniho cile jsou obe cisla stejna — at to nevypada jako omyl."""
    html = _NOTE(tir_patient=71.5, tir_low=3.9, tir_high=10.0, tir_std=71.5)
    assert "shoduje" in html


def test_two_scale_note_warns_numbers_are_not_comparable():
    """U vlastniho cile musi rict, ze cisla ⛔ nejde odecitat ani srovnavat."""
    html = _NOTE(tir_patient=52.0, tir_low=3.8, tir_high=7.8, tir_std=71.5)
    assert "nejde o rozpor" in html
    assert "odečítat" in html


def test_two_scale_note_empty_only_when_value_missing():
    """Jediny povoleny duvod, proc poznamka chybi: mezinarodni TIR neni
    spocitany (starsi ulozeny report bez `tir_std_pct`). ⛔ Ne „protoze je cil
    standardni"."""
    assert _NOTE(tir_patient=70.0, tir_low=3.9, tir_high=10.0,
                 tir_std=None) == ''
