"""🖨️ 2. 12. 2026 (backend 1.56.8) — tisk reportu pro lékaře z telefonu.

Nález Zkušebny (snímky pro web RL-2 / RL-4): v Chrome na Androidu
1) PDF uložené tlačítkem „Tisknout / Uložit PDF“ mělo místo grafů prázdná
   místa (Chart.js canvas se při tisku nevykreslí),
2) tlačítko tisku leželo mimo obrazovku (široké řádky karet roztáhly stránku).

Oprava je jen v HTML / JS / CSS reportu. Test hlídá, že:
* tlačítko volá ``gbTisk()`` (grafy ⇒ obrázky, pak ``print``), ne holé ``window.print()``;
* stejný převod běží i při tisku z menu prohlížeče (``beforeprint``) a vrací se v ``afterprint``;
* lékařský souhrn se neskrývá hned za ``print()`` (Android nečeká), ale v ``afterprint``;
* přetéká jen ``.pg`` (``overflow-x:auto``), v tisku ``overflow:visible``;
* obrázek grafu má v tisku celou šířku stránky (výška nejvýš 340 px) a kontejner s pevnou výškou ho neuřízne.

Bez DB (render ze syntetického modelu sanity testu).
"""
from __future__ import annotations

import re

import pytest

from tests import test_b4_texty_reportu_golden_2026_11_05 as g


@pytest.fixture(scope="module", params=("cs", "en"))
def html(request) -> str:
    return g.render("vychozi", request.param)


def test_tlacitko_vola_gbtisk(html: str) -> None:
    assert '<button class="print-btn" onclick="gbTisk()">' in html
    assert 'onclick="window.print()"' not in html


def test_grafy_na_obrazky_pred_tiskem_a_zpet(html: str) -> None:
    assert "function gbGrafyNaObrazky()" in html
    assert "toDataURL('image/png')" in html
    assert "window.addEventListener('beforeprint',gbGrafyNaObrazky)" in html
    assert "window.addEventListener('afterprint',gbGrafyZpet)" in html
    # nevykreslený (skrytý) canvas se nepřevádí — prázdný obrázek by nic nespravil
    assert "if(!w||!h||!c.width||!c.height)continue;" in html


def test_souhrn_se_skryva_az_po_tisku(html: str) -> None:
    telo = html[html.index("function printDocSummary(){"):]
    telo = telo[: telo.index("</script>")]
    assert "addEventListener('afterprint',uklid)" in telo
    # ⛔ dřív: window.print(); hned za ním skrytí souhrnu (na Androidu před tiskem)
    assert not re.search(r"window\.print\(\);\s*if\(wasHidden\)", telo)
    assert "gbGrafyNaObrazky();window.print();" in telo


def test_pretika_jen_obsah_ne_stranka(html: str) -> None:
    assert ".pg{max-width:900px;margin:0 auto;background:#fff;overflow-x:auto}" in html
    assert ".pg{max-width:100%;box-shadow:none;margin:0;overflow:visible}" in html


def test_obrazek_grafu_v_tisku_jako_canvas(html: str) -> None:
    assert "img.gb-graf-tisk{page-break-inside:avoid;break-inside:avoid;max-height:340px !important" in html
    # kontejner s pevnou výškou nesmí obrázek přes celou šířku uříznout
    assert "div:has(>img.gb-graf-tisk){height:auto !important" in html
    # obrázek přes celou šířku stránky (dřív šířka displeje telefonu ⇒ graf přes půl strany)
    assert "im.style.width='100%';im.style.height='auto'" in html
