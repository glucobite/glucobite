"""⭐ D3-4 (4. 10. 2026, K-D2-4) — poslední barvy hodnocení.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D2-A-D3-2026-10-04.md``
oddíl „### D3-4":

* karta stackingu „prumer IOB pri inj." (oranžově #E65100) a „max komb. IOB"
  (červeně #C62828) ⇒ #333;
* řádky tabulky stacking příhod: IOB oranžově, komb. IOB červeně, tučně ⇒
  #333 bez zvýraznění;
* box M242 „Lecba hypo: 0/N" žlutý (#FFF8E1 / #F9A825 / #F57F17) + „system pak
  zobrazi analyzu efektivity" ⇒ neutrálně jako vedlejší box (#F5F5F5 /
  #90A4AE / #546E7A) + výzva jako D2-3;
* ⛔ beze změny box „Propojení stacking → hypoglykémie" (B24.4) a „Noční L2".

Modely: 30 známých dávek ⇒ v kartě ani tabulce není #E65100 ani #C62828;
3 hypa bez léčby ⇒ box „0/3" neutrální, bez „analyzu efektivity"; EN bez češtiny.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import inspect

import routers.report_html as rh
from tests.test_d2_2_stacking_minimum_2026_10_03 import _render as _render_st, _stats
from tests.test_d2_3_zotaveni_bez_hodnoceni_2026_10_03 import _render as _render_hypo

_HODNOTICI = ("#E65100", "#C62828")


def _bez_diakritiky(text: str) -> str:
    """⭐ FIND-3415 (24. 11. 2026): záporná kontrola hlídá staré znění v OBOU
    tvarech (ASCII i s diakritikou) — po převodu 1.56.3 měla smíšené tvary."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text)
                   if not unicodedata.combining(c))


def _stacking_sekce(html: str) -> str:
    i = html.index('<div class="st">Stacking inzulinu')
    j = html.index("Komb. IOB = IOB při injekci", i)
    return html[i:j]


def test_stacking_karty_a_tabulka_bez_hodnotici_barvy_2026_10_04():
    st = _stats(zname=30, stacking=12)
    assert len(st["stacking_events"]) == 12
    sek = _stacking_sekce(_render_st(st))
    assert "průměr IOB při inj." in sek and "max komb. IOB" in sek
    assert "<tbody>" in sek  # tabulka příhod je v sekci
    for barva in _HODNOTICI:
        assert barva not in sek, barva
    assert "font-weight:700\">3.0 U" not in sek  # řádky bez zvýraznění
    assert 'color:#333">3,0 U</td>' in sek       # IOB při inj. neutrálně
    assert 'color:#333">5,0 U</td>' in sek       # komb. IOB neutrálně


def test_box_propojeni_b24_4_nedotcen_2026_10_04():
    """⛔ Nesahat: počty událostí v boxu „Propojení" zůstávají červeně."""
    src = inspect.getsource(rh)
    assert ("background:#FFEBEE;border-left:4px solid #C62828;" in src
            and "<b>Propojení stacking &#8594; hypoglykemie:</b>" in src)


def test_box_lecba_0_ze_3_neutralne_2026_10_04():
    html = _render_hypo(hypo=3, paired=0, s_lecbou=None, bez_lecby=None)
    i = html.index("&#129657; Léčba hypo: 0/3 příhod zaznamenáno.")
    box = html[html.rindex("<div", 0, i):i + 300]
    assert "background:#F5F5F5;border-left:3px solid #90A4AE" in box
    assert "color:#546E7A" in box
    for barva in ("#FFF8E1", "#F9A825", "#F57F17"):
        assert barva not in box, barva
    # 🟡 R-1.7 (6. 10. 2026, N-4): dřív výzva „Pouzivejte tlacitko … popis doby
    # zotaveni s lecbou a bez lecby pak bude uplnejsi" → popis chybějících dat.
    assert ("Chybí data: bez zapsané léčby nelze popsat dobu zotavení s léčbou "
            "a bez léčby.") in box
    assert _bez_diakritiky("Používejte tlačítko") not in _bez_diakritiky(box)
    assert _bez_diakritiky("analýzu efektivity") not in _bez_diakritiky(html)


def test_anglicky_report_bez_cestiny_2026_10_04():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render_hypo(hypo=3, paired=0, s_lecbou=None, bez_lecby=None, locale="en")
    assert _czech_hits(html) == []
    # 🟡 R-1.7 (N-4): dřív „… Use the 🩹 Hypo treatment button in the app — …"
    assert ("&#129657; Hypo treatment: 0/3 events recorded. Missing data: without "
            "recorded treatment, recovery time with and without treatment cannot be "
            "described.") in html
    assert "Use the &#129657; Hypo treatment button" not in html
    assert "the system will then show the effectiveness analysis" not in html
    html_st = _render_st(_stats(zname=30, stacking=12), locale="en")
    assert _czech_hits(html_st) == []
