"""⭐ D3-3 (4. 10. 2026, K-D2-2) — „Dávka na dávku" při 0 známých dávkách.

Zadání ``docs/audit-overeni-2026-10-02/PROMPT-NASAZENI-D2-A-D3-2026-10-04.md``
oddíl „### D3-3": ``_calc_stacking_stats`` při ``doses_with_iob == 0`` vrátí
``has_data: False`` a sekce v reportu zmizela ⇒ lékař nerozliší „nevíme" od
„nic tam není" (DK11). Nově (jen renderer):

* ``has_data`` False a ``doses_unknown_iob > 0`` ⇒ sekce s „malo dat: 0 davek
  se znamym aktivnim inzulinem (u {N} davek neznamy; potreba ≥ 20)",
  ⛔ procento, insight, pravidlo;
* všechny varianty „málo dat" doplní „u {m} dávek neznámý", když je údaj v datech;
* 0 rychlých dávek nebo starší payload bez klíče ⇒ sekce chybí jako dřív;
* výpočet a ``has_data`` v ``export_report`` beze změny.

Každý test „dnes spadne → po opravě projde". Bez DB (``--noconftest``).
"""
from __future__ import annotations

import inspect

from routers import export_report as er
import routers.report_html as rh
from tests.test_d2_2_stacking_minimum_2026_10_03 import _render, _stats

_SEKCE = "Stacking inzulinu"
_INSIGHT = "<strong>Stacking inzulinu:</strong>"
_PRAVIDLO = "Časté korekce při vysokém IOB"


def _sekce(html: str) -> str:
    i = html.index('<div class="st">' + _SEKCE)
    return html[i:i + 2500]


def test_40_davek_nezname_iob_sekce_s_malo_dat_2026_10_04():
    st = _stats(zname=0, stacking=0, celkem=40)
    # data beze změny: has_data False, 0 známých, 40 neznámých
    assert st["has_data"] is False
    assert st["doses_with_iob"] == 0 and st["doses_unknown_iob"] == 40
    html = _render(st)
    assert ('<div class="st">' + _SEKCE) in html
    sek = _sekce(html)
    assert ("málo dat: 0 dávek se známým aktivním inzulinem "
            "(u 40 dávek neznámý; potřeba &#8805; 20)") in sek
    assert "%</div>" not in sek  # ⛔ procento
    assert _INSIGHT not in html and _PRAVIDLO not in html
    assert "Propojení stacking" not in html


def test_0_rychlych_davek_sekce_chybi_2026_10_04():
    st = _stats(zname=0, stacking=0, celkem=0)
    assert st["has_data"] is False and st.get("doses_unknown_iob", 0) == 0
    html = _render(st)
    assert ('<div class="st">' + _SEKCE) not in html


def test_starsi_payload_bez_klice_sekce_chybi_2026_10_04():
    html = _render({"has_data": False})
    assert ('<div class="st">' + _SEKCE) not in html


def test_2_zname_z_60_u_58_neznamy_2026_10_04():
    html = _render(_stats(zname=2, stacking=1))
    # 🟡 D4-5 b (5. 10. 2026; změna existujícího testu): „2 davky" (dřív
    # „2 davek"); „u 58 davek" (2. pád) beze změny.
    assert ("málo dat: 2 dávky se známým aktivním inzulinem "
            "(u 58 dávek neznámý; potřeba &#8805; 20)") in html


def test_varianta_chybi_pocet_znamych_s_neznamymi_2026_10_04():
    t = rh.stacking_malo_dat_text_d22({"doses_unknown_iob": 7})
    assert t == ("málo dat: počet dávek se známým aktivním inzulinem chybí v datech "
                 "(u 7 dávek neznámý; potřeba &#8805; 20)")
    # bez obou klíčů beze změny (⛔ nedomýšlet 0)
    assert rh.stacking_malo_dat_text_d22({}) == (
        "málo dat: počet dávek se známým aktivním inzulinem chybí v datech "
        "(potřeba &#8805; 20)")


def test_export_report_has_data_beze_zmeny_2026_10_04():
    src = inspect.getsource(er._calc_stacking_stats)
    assert "if doses_with_iob == 0:" in src


def test_anglicky_report_bez_cestiny_2026_10_04():
    from tests.test_report_en_p3b_2026_09_28 import _czech_hits
    html = _render(_stats(zname=0, stacking=0, celkem=40), locale="en")
    assert ("too little data: 0 doses with known active insulin "
            "(unknown for 40 doses; needed &#8805; 20)") in html
    assert _czech_hits(html) == []
    assert "málo dat" not in html
