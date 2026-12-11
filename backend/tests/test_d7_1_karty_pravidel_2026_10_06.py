"""⭐ D7-1 (6. 10. 2026, rozhodnutí majitele 2 + T-06) — karty pravidel a vzorců
bez barvy hodnocení.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D6-A-D7-2026-10-05.md``
část B „### D7-1" a doplněk T-06 v ``PROMPT-D7-D8-REPORT-2026-10-06.md``:

* karty pravidel pro lékaře (plný report ``_rule_cards`` i souhrn
  ``_doc_rule_cards``): „Vysoka priorita" (dřív červená #C62828 / #FFEBEE)
  i „Stredni priorita" (dřív oranžová #E65100 / #FFF3E0) neutrálně
  (#ECEFF1 / #607D8B / #37474F); text štítku, pořadí a priority beze změny;
* karty „Vzorce v tvých datech": tóny ``watch`` (dřív #c47f2a) a ``good``
  (dřív #2e7d5b) stejnou neutrální barvou jako ``info``.

Modely: bazál 20 % + nalačno 7,3 ⇒ karta bazálu priorita 1 („Vysoka priorita")
a pravidlo nalačno priorita 2 („Stredni priorita"), obě bez červené / oranžové;
vzorec ``watch`` bez #c47f2a. Každý test „dnes spadne → po opravě projde".
Bez DB.
"""
from __future__ import annotations

import re

import pytest

from tests.test_d6_6_inzulin_bazal_nalacno_2026_10_05 import _adv, _bazal_veta, _render
from tests.test_d6_4b_vzorce_2026_10_05 import _render as _render_vzorce

NEUTRAL = ("#ECEFF1", "#607D8B", "#37474F")
STARE_PRAVIDLA = ("#C62828", "#FFEBEE", "#E65100", "#FFF3E0")
STARE_VZORCE = ("#c47f2a", "#2e7d5b", "#3b6ea5")


def _karty_pravidel(html: str, stitky: tuple[str, str]) -> list[str]:
    """Všechny karty pravidel (plný report i souhrn) — div s flexem až po konec karty."""
    karty = []
    for m in re.finditer(r'<div style="display:flex;gap:\d+px;align-items:flex-start;'
                         r'.*?</span></div>', html, flags=re.S):
        if any(f">{s}</b><br>" in m.group(0) for s in stitky):
            karty.append(m.group(0))
    return karty


def _adv_dve_priority() -> dict:
    # bazál 20 % a nalačno 7,3 (mimo 4,4–7,2) ⇒ bazál priorita 1, nalačno priorita 2
    return _adv(basal=20.0, fasting=7.3, night_tir=90.0)


def test_karty_pravidel_neutralne_stitky_zustavaji_2026_10_06():
    html = _render(_adv_dve_priority())
    karty = _karty_pravidel(html, ("Vysoká priorita", "Střední priorita"))
    # plný report + lékařský souhrn ⇒ každá karta 2×
    vysoke = [k for k in karty if ">Vysoká priorita</b>" in k]
    stredni = [k for k in karty if ">Střední priorita</b>" in k]
    assert len(vysoke) >= 2 and len(stredni) >= 2
    assert any(_bazal_veta(20) in k for k in vysoke)
    assert any("Ranní glykemie nalačno 7,3 mmol/L je nad 7,2" in k for k in stredni)
    for k in karty:
        for barva in STARE_PRAVIDLA:
            assert barva not in k, (barva, k[:200])
        for barva in NEUTRAL:
            assert barva in k, (barva, k[:200])
    assert '<b style="color:#C62828">Vysoká priorita</b>' not in html
    assert '<b style="color:#E65100">Střední priorita</b>' not in html


def test_karty_pravidel_poradi_priorit_beze_zmeny_2026_10_06():
    html = _render(_adv_dve_priority())
    # v plném reportu i v souhrnu stojí priorita 1 před prioritou 2
    for cast in html.split("Vysoká priorita</b><br>" + _bazal_veta(20))[1:]:
        assert "Střední priorita</b><br>Ranní glykemie nalačno 7,3" in cast


def test_karta_bazalu_20_bez_cervene_a_oranzove_2026_10_06():
    """Model ze zadání: bazál 20 % ⇒ „Vysoka priorita", v kartě není #C62828 ani #E65100."""
    html = _render(_adv(basal=20.0, fasting=6.0, night_tir=90.0))
    karty = [k for k in _karty_pravidel(html, ("Vysoká priorita",)) if _bazal_veta(20) in k]
    assert karty
    for k in karty:
        assert "#C62828" not in k and "#E65100" not in k


def test_anglicky_report_karty_neutralne_bez_cestiny_2026_10_06():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(_adv_dve_priority(), locale="en")
    assert _czech_hits(html) == [], _czech_hits(html)
    karty = _karty_pravidel(html, ("High priority", "Moderate priority"))
    assert any(">High priority</b>" in k for k in karty)
    assert any(">Moderate priority</b>" in k for k in karty)
    for k in karty:
        for barva in STARE_PRAVIDLA:
            assert barva not in k, barva
    assert "Vysoká priorita" not in html and "Střední priorita" not in html


def _vzorce_vsech_tonu() -> list[dict]:
    return [
        {"icon": "&#128137;", "tone": "watch", "title": "Vzorec watch", "text": "Popis watch."},
        {"icon": "&#128200;", "tone": "good", "title": "Vzorec good", "text": "Popis good."},
        {"icon": "&#128347;", "tone": "info", "title": "Vzorec info", "text": "Popis info."},
    ]


def _karta_vzorce(html: str, titulek: str) -> str:
    i = html.index(titulek)
    zac = html.rindex('<div style="background:#fff;', 0, i)
    return html[zac:html.index("</div></div>", i)]


@pytest.mark.parametrize("locale", ["cs", "en"])
def test_karty_vzorcu_vsechny_tony_neutralne_2026_10_06(locale):
    html = _render_vzorce(_vzorce_vsech_tonu(), locale=locale)
    karty = {t: _karta_vzorce(html, f"Vzorec {t}") for t in ("watch", "good", "info")}
    for t, k in karty.items():
        for barva in STARE_VZORCE:
            assert barva not in k, (t, barva)
        assert "#607D8B" in k and "color:#37474F" in k, t
    # všechny tóny mají stejný styl ⇒ karty se liší jen textem
    styly = {t: k.replace(t, "") .replace("&#128137;", "").replace("&#128200;", "")
             .replace("&#128347;", "") for t, k in karty.items()}
    assert len(set(styly.values())) == 1
    # pořadí karet beze změny
    assert html.index("Vzorec watch") < html.index("Vzorec good") < html.index("Vzorec info")


def test_karta_vzorce_watch_neni_oranzova_2026_10_06():
    """Model ze zadání: karta vzorce ``watch`` není #c47f2a (dřív byla)."""
    html = _render_vzorce(_vzorce_vsech_tonu()[:1])
    assert "#c47f2a" not in html
