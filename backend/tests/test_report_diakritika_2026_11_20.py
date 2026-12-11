"""⭐ 20. 11. 2026 (backend 1.56.3) — Zpráva pro lékaře česky S DIAKRITIKOU.

Majitel 20. 11. 2026 schválil: české texty zprávy („Klicove metriky", „Lekarsky
souhrn", „Cas v rozmezi", „Report vyprsi", „Pro trvale ulozeni" …) psát
spisovně s diakritikou. Dřív byla šablona i katalog ``locales/cs.py``
(``REPORT_TEXTS``) záměrně ASCII — jen zvyklost (P-05 „neměnit zdroj
anglického překladu"), ⛔ žádné technické omezení: stránka je UTF-8
(``<meta charset="UTF-8">``), PDF vzniká tiskem z prohlížeče, mobil zprávu
neparsuje.

⛔ Čísla ani výpočty se nemění (důkaz: GOLDEN ``tests/golden_b4_2026_11_05``
— zlatý render se liší jen diakritikou, viz ``test_b4_texty_reportu_golden``).

Bez DB.
"""
from __future__ import annotations

import collections
import re

import pytest

from locales import cs, en
from tests import test_b4_texty_reportu_golden_2026_11_05 as g
from tests import test_r1_sanity_renderu_2026_10_06 as s

#: Staré ASCII nadpisy / věty zprávy (bez diakritiky) ⇒ v českém renderu už nesmí být.
STARE_ASCII = (
    "Klicove metriky",
    "Lekarsky souhrn",
    "Cas v rozmezi",
    "Report vyprsi",
    "Pro trvale ulozeni",
    "Hypoglykemie — primarni nalez",
    "Denni profily CGM",
)

#: … a jejich spisovná podoba, která tam být MUSÍ.
NOVE = (
    "Klíčové metriky",
    "Lékařský souhrn",
    "Čas v rozmezí",
    "Report vyprší",
    "Pro trvalé uložení",
    "Hypoglykemie — primární nález",
)


def _viditelny(html: str) -> str:
    """Viditelný text zprávy (bez skriptů, stylů a HTML komentářů)."""
    return s._txt(re.sub(r"<!--.*?-->", " ", html, flags=re.S))


@pytest.mark.parametrize("scenar", list(g.SCENARE))
def test_cesky_render_nema_stare_ascii_nadpisy_2026_11_20(scenar):
    html = _viditelny(g.render(scenar, "cs"))
    for stary in STARE_ASCII:
        assert stary not in html, stary


@pytest.mark.parametrize("scenar", list(g.SCENARE))
def test_cesky_render_ma_nadpisy_s_diakritikou_2026_11_20(scenar):
    html = _viditelny(g.render(scenar, "cs"))
    for novy in NOVE:
        assert novy in html, novy


@pytest.mark.parametrize("scenar", list(g.SCENARE))
def test_anglicky_render_bez_ceskych_nadpisu_2026_11_20(scenar):
    """EN překlad dál funguje (katalog cs = přesně to, co šablona píše)."""
    html = _viditelny(g.render(scenar, "en"))
    for text in NOVE + STARE_ASCII:
        assert text not in html, text
    assert "Key metrics" in html


def test_katalog_report_texts_bez_starych_ascii_nadpisu_2026_11_20():
    """Katalog = zdroj EN překladu ⇒ musí psát přesně to, co šablona (s diakritikou)."""
    hodnoty = set(cs.REPORT_TEXTS.values())
    for stary in ("Klicove metriky", "Lekarsky souhrn", "Denni profily CGM", "Spanek",
                  "Fyzicka aktivita", "Lecba hypoglykemie"):
        assert stary not in hodnoty, stary
    assert cs.REPORT_TEXTS["report.p3b.key_metrics"] == "Klíčové metriky"
    assert cs.REPORT_TEXTS["report.daily_profiles"] == "Denní profily CGM"
    assert cs.REPORT_TEXTS["report.clinician_summary"] == "Lékařský souhrn"


def test_katalog_jeden_cesky_text_jeden_anglicky_preklad_2026_11_20():
    """Po doplnění diakritiky se dva klíče nesmí sejít na STEJNÉM českém textu
    s RŮZNÝM anglickým překladem — pořadí náhrad by pak záviselo na náhodě
    (hash množiny klíčů) a EN zpráva by nebyla deterministická."""
    preklady: dict[str, set[str]] = collections.defaultdict(set)
    for k, v in cs.REPORT_TEXTS.items():
        if k in en.REPORT_TEXTS and en.REPORT_TEXTS[k] != v:
            preklady[v].add(en.REPORT_TEXTS[k])
    kolize = {v: t for v, t in preklady.items() if len(t) > 1}
    assert kolize == {}, kolize
