"""B8 (AUDIT-CODEX-2 2026-07): stored-XSS v HTML reportu pres rescue note.

Rescue `note` se do reportu vkladala do atributu title="..." jen pres
utils.text.sanitize_text (strhne HTML tagy, ale NEescapuje uvozovky), takze
payload typu `x" onmouseover="alert(1)` uzavrel title atribut a pridal event
handler -> stored-XSS ve verejnem token HTML reportu se zdravotnimi daty.

Fix: routers/report_html._esc() (html.escape quote=True) na VSECHNY user texty
v reportu (rescue note + meal/category names). Tenhle modul overuje:
  1) render-test _esc() se skutecnym `"` payloadem (uvozovka neunikne z atributu),
  2) zdrojovy guard, ze vulnerable interpolace jdou pres _esc().

Plny render _build_html() vyzaduje kompletni ReportDataResponse (tezky integracni
scaffold), takze primarni XSS ochranu overujeme na _esc() + zdrojovem guardu nad
routers/report_html.py (stejny vzor jako tests/test_report_labels.py).

Bez PostgreSQL:
    python -m pytest tests/test_report_xss_2026_07.py -q --noconftest
"""
from pathlib import Path

import pytest

import routers.report_html as report_html_mod
from routers.report_html import _esc


# -- override: vypnout PostgreSQL setup z conftest.py pro tento modul --------
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _source() -> str:
    return Path(report_html_mod.__file__).read_text(encoding="utf-8")


# ═══ 1) render-test _esc() se skutecnym payloadem ═══════════════════════════

def test_esc_double_quote_cannot_break_out_of_title():
    """`"`-containing rescue note nesmi uniknout z title="..." atributu."""
    payload = 'x" onmouseover="alert(1)'
    out = _esc(payload)

    # syrova uvozovka zmizi -> nelze ukoncit title="..."
    assert '"' not in out
    assert "&quot;" in out

    # cely rendrovany title atribut zustava bezpecny (payload je uvnitr hodnoty)
    title_attr = f'<span title="{out}">'
    assert 'onmouseover="alert(1)"' not in title_attr
    assert title_attr.count('"') == 2  # jen ohraniceni atributu, nic navic


def test_esc_escapes_tags_ampersand_and_apostrophe():
    assert _esc("<script>alert(1)</script>") == "&lt;script&gt;alert(1)&lt;/script&gt;"
    assert _esc("Rice & Chicken") == "Rice &amp; Chicken"
    assert _esc("O'Brien") == "O&#x27;Brien"


def test_esc_none_is_empty_string():
    assert _esc(None) == ""


# ═══ 2) zdrojovy guard nad routers/report_html.py ═══════════════════════════

def test_rescue_note_title_routes_through_esc():
    src = _source()
    # puvodni vulnerable interpolace uz v souboru NENI
    assert 'title="{note[:80]}"' not in src
    # rescue note se do title atributu vklada uz jen escapovana
    assert 'title="{_esc(note[:80])}"' in src


def test_import_html_present():
    assert "import html" in _source()


def test_meal_and_category_names_are_escaped():
    """Meal/category jmena (user text) se pri interpolaci escapuji pres _esc()."""
    src = _source()
    # syre (neescapovane) interpolace meal_name/meal/category uz nezustaly
    assert '{e["meal_name"]}' not in src
    assert '{a["meal_name"]}' not in src
    assert '{m["meal_name"]}' not in src
    assert '{b["meal"]}' not in src
    # a naopak: escapovane varianty tam jsou
    assert '{_esc(e["meal_name"])}' in src
    assert '{_esc(a["meal_name"])}' in src
    assert '{_esc(m["meal_name"])}' in src
    assert '{_esc(b["meal"])}' in src
    assert '{_esc(_best_icr["meal_name"])}' in src
    assert '{_esc(_worst_icr["meal_name"])}' in src
    assert '_esc(_top_tar_contributor["meal_name"])' in src
    assert '_esc(c.get("category"' in src
