"""🖨️ 7. 12. 2026 (backend 1.56.10) — report pro lékaře: V7-5 a V7-8.

Majitel 7. 12. 2026: *„V7-5 - ano udelat, V7-8 - udelat“* (před Sestavou 1.0.0).

* **V7-5:** pruh nahoře v telefonu radil „Ctrl+P → Uložit jako PDF“ (Ctrl+P
  v telefonu není) ⇒ odkaz na tlačítko „Tisknout / Uložit PDF“ vpravo dole
  (cs i en přes katalog ``report.p3b.ctrl_p_save_pdf``); v PDF zůstávala velká
  prázdná místa, protože celé dlouhé sekce (``.sec``) se při tisku nesměly
  rozdělit ⇒ ``.sec`` se smí rozdělit, nadpis sekce (``.st``) se neodtrhne,
  grafy a karty dál celé.
* **V7-8:** graf AGP v PDF z telefonu jen přes půl stránky (úzký canvas
  z displeje telefonu, obrázek omezený výškou 340 px) ⇒ před převodem na
  obrázek se graf Chart.js, který je užší než poměr 1000 : 340, dočasně
  překreslí na 1000 × 340 a hned vrátí.

Výpočty, čísla v reportu a data grafů beze změny (golden B4 liší jen o tyto
úseky). Bez DB (render ze syntetického modelu sanity testu).
"""
from __future__ import annotations

import pytest

from tests import test_b4_texty_reportu_golden_2026_11_05 as g


@pytest.fixture(scope="module", params=("cs", "en"))
def jazyk_html(request) -> tuple[str, str]:
    return request.param, g.render("vychozi", request.param)


def test_v7_5_pruh_odkazuje_na_tlacitko(jazyk_html) -> None:
    jazyk, html = jazyk_html
    assert "Ctrl+P → Uložit jako PDF" not in html
    assert "Ctrl+P → Save as PDF" not in html
    if jazyk == "cs":
        assert "<strong>tlačítko Tisknout / Uložit PDF vpravo dole</strong>" in html
    else:
        assert "<strong>the Print / Save PDF button at the bottom right</strong>" in html


def test_v7_5_sekce_se_smi_rozdelit_nadpis_ne(jazyk_html) -> None:
    _, html = jazyk_html
    assert ".sec{page-break-inside:auto;break-inside:auto}" in html
    assert ".sec{page-break-inside:avoid;break-inside:avoid}" not in html
    assert ".st{page-break-after:avoid;break-after:avoid}" in html
    # grafy a karty dál celé
    assert "canvas{page-break-inside:avoid;break-inside:avoid" in html
    assert ".dc{page-break-inside:avoid;break-inside:avoid}" in html


def test_v7_8_uzky_graf_se_pred_tiskem_prekresli_na_sirku(jazyk_html) -> None:
    _, html = jazyk_html
    f = html[html.index("function gbGrafyNaObrazky()"):]
    f = f[: f.index("function gbGrafyZpet()")]
    assert "Chart.getChart(c)" in f
    # N52-2 (Zkušebna 1.52.0): jen vysoké / úzké grafy (AGP v telefonu ~1,1 : 1); malé grafy s pevnou
    # výškou 120 px (GMI / CV trend, ~2,75 : 1) se nepřekreslují — jinak v PDF zploštělé proužky
    assert "(w/h)<2&&" in f
    # N52-2: jen grafy přes (skoro) celou šířku stránky; poloviční sloupce jako v 1.56.8
    assert "w>=0.8*pw" in f
    assert "(w/h)<(1000/340)" not in f
    # N52-2 b (Zkušebna 1.52.0): rozvržení se nesmí změnit dřív, než se vyfotí malé grafy ⇒
    # 1) plán (rozměry ze stejného okamžiku), 2) malé grafy toDataURL BEZ překreslení,
    # 3) teprve pak velké: resize(1000,340) → toDataURL → resize(), 4) až nakonec obrázky do stránky.
    plan = f.index("plan.push(")
    male = f.index("if(plan[j].siroky)continue;")
    velke = f.index("q.ch.resize(1000,340);q.url=q.c.toDataURL('image/png');")
    zpet = f.index("q.ch.resize();")
    vloz = f.index("p.c.parentNode.insertBefore(im,p.c);")
    assert plan < male < velke < zpet < vloz
