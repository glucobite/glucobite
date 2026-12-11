"""⭐ D6-9 (5. 10. 2026) — strážní grep na konci balíku D6.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-PREVZETI-D5-A-D6-2026-10-05.md``
oddíl „### D6-9": v šabloně reportu (kromě komentářů a docstringů) nesmí
zůstat fráze, které D6 odstranil — hodnocení „Výborná kompenzace", doporučení
bez zdroje, ruční „ADA 2024 / ADA 2025", AASM, věta o zdravotnickém prostředku,
„naznačuje nedostatečný", „> 3U", „Konzistentní se semafory", pásmo 0,5–0,7.

Dnes spadne: před D6 byly všechny fráze v tištěných řetězcích šablony.
Bez DB (čte zdroják).
"""
from __future__ import annotations

import ast
from pathlib import Path

import pytest

_SABLONA = Path(__file__).resolve().parents[1] / "routers" / "report_html.py"

ZAKAZANE = (
    # 🟡 D8-8 (6. 10. 2026, rozhodnutí 7): dřív celé "AASM" — D8-8 vrací
    # JEDINOU větu „AASM doporucuje dospelym 7 a vice hodin spanku" + cit
    # LX5-04 (`spanek_aasm_veta_d88`) ⇒ zakázané jsou staré tvary a jiný
    # výskyt hlídá `test_aasm_jen_veta_d8_8_2026_10_06`.
    "Výborná kompenzace", "Doporučeno", "ADA 2024", "ADA 2025",
    "ref. AASM", "referenc&#237; AASM", "AASM 2023",
    "není zdravotnický", "naznačuje nedostatečný", "&gt;3U",
    "Konzistentní se semafory", "0,5-0,7", "0,5–0,7",
)


def _tistene_retezce() -> list[str]:
    """Všechny řetězcové konstanty šablony kromě docstringů."""
    strom = ast.parse(_SABLONA.read_text(encoding="utf-8"))
    docstringy = set()
    for uzel in ast.walk(strom):
        if isinstance(uzel, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if uzel.body and isinstance(uzel.body[0], ast.Expr) and isinstance(
                    getattr(uzel.body[0], "value", None), ast.Constant):
                docstringy.add(id(uzel.body[0].value))
    vysledek = []
    for uzel in ast.walk(strom):
        if isinstance(uzel, ast.Constant) and isinstance(uzel.value, str) and id(uzel) not in docstringy:
            vysledek.append(uzel.value)
    return vysledek


@pytest.mark.parametrize("fraze", ZAKAZANE)
def test_zakazana_fraze_neni_v_tistenych_textech_2026_10_05(fraze):
    nalezy = [r[:80] for r in _tistene_retezce() if fraze in r]
    assert nalezy == [], (fraze, nalezy)


#: 🟡 D8-8: jediný povolený tištěný řetězec s „AASM".
AASM_POVOLENO_D88 = "AASM doporučuje dospělým "


def test_aasm_jen_veta_d8_8_2026_10_06():
    """Záporná kontrola: „AASM" smí být v šabloně JEN ve větě D8-8
    (LX5-04); staré „ref. AASM 2023" / „pod referenci AASM" ne."""
    nalezy = [r[:80] for r in _tistene_retezce() if "AASM" in r]
    assert nalezy == [AASM_POVOLENO_D88], nalezy


# ⭐ Z-1 (6. 10. 2026, závěr běhu D7+D8, zadání PROMPT-D7-D8-REPORT oddíl
# „### Z-1" bod 1): rozšíření strážního grepu o fráze, které D7 / D8 odstranily
# (D7-2 S5-56 šipky snapshotů, D7-4 S5-61 trend AUC, D7-6 S5-21 / S5-74 / S5-75
# Red Flag / Vysoké riziko / Teplotní anomálie, D8-5 S5-85 / S5-126 noční hypo
# a hypo hodiny, S5-66 „Klesající HbA1c = zlepšení"). Grep 6. 10. 2026: v
# tištěných řetězcích šablony ani v katalogových textech klíčů, které šablona /
# export_report jmenují, už žádná není ⇒ test je pojistka proti návratu.
# „Zlepseni" samo zakázané NENÍ: „Zlepseni TIR o 5 % je podle konsenzu
# klinicky vyznamne" má citaci L4-01 (D8-2) ⇒ zakázané jsou tvary u šipek.
ZAKAZANE_Z1 = (
    "hlavne v noci", "Hlavne v noci", "typicky noc",
    "Red Flag", "Red flag", "RED FLAG",
    "Vysoké riziko", "vysoké riziko", "Vysok&#233; riziko",
    "anomalie", "Anomálie",
    "= zlepšení", "= zhoršení", "&#8595; zlepšení", "&#8593; zhoršení",
    "&#8595; = zlepšení", "lepší kompenzace", "horší kompenzace",
)

#: Totéž v katalogu (cs s diakritikou, en) — jen klíče, které šablona nebo
#: export_report jmenují doslovně (staré klíče se nemažou, úklid po 31. 10.).
ZAKAZANE_Z1_KATALOG_CS = (
    "hlavně v noci", "hlavne v noci", "typicky noc", "Red Flag", "Red flag",
    "Vysoké riziko", "Vysoké riziko", "vysoké riziko", "vysoké riziko",
    "anomálie", "anomalie", "= zlepšení", "= zhoršení", "= zlepšení", "= zhoršení",
    "&#8595; zlepšení", "&#8593; zhoršení",
)
ZAKAZANE_Z1_KATALOG_EN = (
    "mainly overnight", "typically night", "Red Flag", "Red flag",
    "High risk", "high risk", "anomal", "= improvement", "= worsening",
    "&#8595; improvement", "&#8593; worsening",
)

_EXPORT = Path(__file__).resolve().parents[1] / "routers" / "export_report.py"


@pytest.mark.parametrize("fraze", ZAKAZANE_Z1)
def test_z1_zakazana_fraze_neni_v_tistenych_textech_2026_10_06(fraze):
    nalezy = [r[:80] for r in _tistene_retezce() if fraze in r]
    assert nalezy == [], (fraze, nalezy)


def _pouzite_klice() -> set[str]:
    import re
    klice: set[str] = set()
    for soubor in (_SABLONA, _EXPORT):
        klice |= set(re.findall(r"[\"'](report\.[A-Za-z0-9_.]+)[\"']",
                                soubor.read_text(encoding="utf-8")))
    return klice


def test_z1_katalog_pouzitych_klicu_bez_zakazanych_frazi_2026_10_06():
    from locales import cs, en
    klice = _pouzite_klice()
    assert len(klice) > 20, len(klice)  # pojistka, že regex klíče našel
    katalog_cs = {**cs.MESSAGES, **cs.REPORT_TEXTS}
    katalog_en = {**en.MESSAGES, **en.REPORT_TEXTS}
    nalezy = []
    for k in sorted(klice):
        for katalog, fraze_vse in ((katalog_cs, ZAKAZANE_Z1_KATALOG_CS),
                                   (katalog_en, ZAKAZANE_Z1_KATALOG_EN)):
            text = katalog.get(k)
            if isinstance(text, str):
                nalezy += [(k, f) for f in fraze_vse if f in text]
    assert nalezy == [], nalezy
