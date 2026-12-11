import html
import re
import unicodedata

import bleach

# NEW15 (K4-3, 2026-09-25): kolik vrstev HTML entit ještě rozbalíme. Reálná
# data mají nejvýš 2 (dvojí sanitizace: „&amp;amp;"); strop jen brání
# nekonečné smyčce na patologickém vstupu.
_MAX_VRSTEV_ENTIT = 10

_RIDICI_ZNAKY = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
# Podle HTML specifikace začíná tag jen `<` + ASCII písmeno, `/`, `!` nebo `?`.
_ZACATEK_TAGU = re.compile(r"<(?=[A-Za-z/!?])")


def _odstran_ridici(text: str) -> str:
    r"""Strip control characters except tab (\x09) and newline (\x0a, \x0d)."""
    return _RIDICI_ZNAKY.sub("", text)


def _jedno_kolo(text: str) -> str:
    r"""Strhne tagy (bleach), vrátí entity zpět na znaky a smaže řídicí znaky.

    Řídicí znaky se mažou V KAŽDÉM kole: entita „&#1;" se rozbalí na řídicí
    znak a jeho smazání by jinak až na konci mohlo z „<\x01script>" udělat
    „<script>", které už žádné další kolo nestrhne.
    """
    return _odstran_ridici(html.unescape(bleach.clean(text, tags=[], strip=True)))


def sanitize_text(text: str) -> str:
    """Remove HTML tags (XSS protection). MANDATORY before saving any user text to DB.

    NEW15 (K4-3, 2026-09-25): do DB se ukládá **čistý text** — „A & B", ⛔ ne
    „A &amp; B". ``bleach.clean`` sám znaky `&`, `<`, `>` escapuje, a protože
    se text sanitizuje na víc místech (router i service), vznikalo v katalogu
    „roasted &amp;amp; salted". Escapuje se až **při výstupu do HTML**
    (``routers/report_html._esc``) — mobil vykresluje čistý text.

    ⭐ Ochrana proti XSS zůstává: kolo „strhnout tagy → vrátit entity" se
    opakuje, dokud se text mění. Tag zakódovaný entitami
    (``&lt;script&gt;``) se tak po rozbalení v dalším kole strhne taky
    ⇒ do DB se ⛔ nedostane žádný HTML tag, ani zakódovaný. Samostatné `<`
    (např. „3 < 5") zůstane jako znak. Výsledek je idempotentní.
    """
    # Řídicí znaky PRYČ HNED NA ZAČÁTKU: kdyby se mazaly až po rozbalení
    # entit, z „<\x01script>" (pro HTML parser text, ne tag) by po jejich
    # odstranění vznikl skutečný „<script>".
    cleaned = _odstran_ridici(text)
    for _ in range(_MAX_VRSTEV_ENTIT):
        dalsi = _jedno_kolo(cleaned)
        if dalsi == cleaned:
            break
        cleaned = dalsi
    else:
        # Patologický vstup (víc než _MAX_VRSTEV_ENTIT vrstev entit): radši
        # necháme escapovanou podobu bez tagů než riskovat neověřený `<`.
        cleaned = bleach.clean(cleaned, tags=[], strip=True)
    # Obrana do hloubky: NEUKONČENÝ tag („x <img src=x onerror=…" bez „>")
    # bleach nechá jako text a po rozbalení entit by v DB zůstal jako `<img`.
    # Kdyby ho kdokoli vložil do HTML bez escapu, prohlížeč z něj tag udělá.
    # ⇒ `<` následované písmenem, `/`, `!` nebo `?` (jen tak začíná HTML tag)
    # dostane mezeru: „< img" prohlížeč za tag nepovažuje. „3 < 5" a „<3"
    # zůstanou beze změny. Idempotentní (po úpravě už vzor nesedí).
    cleaned = _ZACATEK_TAGU.sub("< ", cleaned)
    return cleaned.strip()


def normalize_text(text: str) -> str:
    """'Kuře + rýže' → 'kure + ryze' — diacritics-insensitive search normalization."""
    return (
        unicodedata.normalize("NFD", text)
        .encode("ascii", "ignore")
        .decode("utf-8")
        .lower()
        .strip()
    )
