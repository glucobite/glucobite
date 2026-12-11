"""⚖️ TEXTY SOUHLASŮ: ⭐ vykání, ⛔ žádné tykání — a proč to hlídá TEST.

🔴 **Nález 10. 9. 2026.** Text souhlasu `crash_reports` (verze 4) míchal
tykání a vykání v **jednom odstavci**:

    „…dokud ho **sám nezapneš**, neodesílá se nic. **Kdykoli ho můžete
    odvolat** v Nastavení…"
    „Aplikace funguje úplně stejně, ať ho **zapneš**, nebo ne."

a obsahoval gramatickou chybu **„Proč to po vám chceme"** (správně *po vás*).

⚠️ **Proč to není kosmetika.** Tohle je text, kterým člověk uděluje souhlas
se zpracováním **zdravotních dat** (zvláštní kategorie podle GDPR). Text,
který v jedné větě tyká a ve druhé vyká, ⛔ nepůsobí jako dokument, kterému
se dá věřit — a u studie ho čte etická komise.

🪤 **Proč to nechytil žádný existující test.** Testy souhlasů hlídají
**mechaniku** (verze, hash, odvolání, tombstone) — ⛔ nikdo nečetl, co v tom
textu doopravdy stojí. ⭐ Tenhle soubor je ta chybějící půlka.

⛔ **CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ:** ⛔ nekontroluje pravopis ani styl
obecně. Hlídá **jednu vlastnost, na které se majitel rozhodl** (*„vykáme"*),
a **jmenovitě** ty tvary, které se do textu už jednou dostaly. ⭐ Test, který
chce hlídat všechno, nehlídá nic.

🪤 **A JEDNA PAST, KTEROU JE POTŘEBA ZNÁT.** Texty se servírují **přímo
z tohohle JSON** (`routers/consents.py` → `get_consent_texts`), ⛔ ne z DB.
V DB (`consent_versions`) leží jen `version` + `text_hash`. ⇒ Každá změna
znaku v textu **mění hash** a bez `python backend/scripts/seed_consent_versions.py`
by další udělení souhlasu skončilo `text_hash_mismatch` (409).
⭐ Postup je popsaný v `_meta.how_to_change` přímo v tom souboru.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

_JSON = Path(__file__).resolve().parents[1] / "consent_texts.json"


def _texty() -> dict[str, str]:
    """Všechny lidsky čitelné řetězce z textů souhlasů → {popis místa: text}.

    ⛔ `_meta` se vynechává schválně: je to poznámka pro vývojáře
    („edituj tady a spusť seed"), ⛔ ne text pro pacienta. Tykání v ní
    nikoho nemate a zbytečné červené by test znevěrohodnilo.
    """
    data = json.loads(_JSON.read_text(encoding="utf-8"))
    out: dict[str, str] = {}

    def sbirej(uzel: object, cesta: str) -> None:
        if isinstance(uzel, dict):
            for k, v in uzel.items():
                if cesta == "" and k == "_meta":
                    continue
                sbirej(v, f"{cesta}.{k}" if cesta else k)
        elif isinstance(uzel, list):
            for i, v in enumerate(uzel):
                sbirej(v, f"{cesta}[{i}]")
        elif isinstance(uzel, str):
            out[cesta] = uzel

    sbirej(data, "")
    return out


def test_json_je_platny_a_neco_v_nem_je():
    """⭐ Pojistka pod ostatními testy: kdyby se soubor rozbil nebo vyprázdnil,
    ⛔ všechny testy níž by prošly nad ničím — a mlčely by."""
    texty = _texty()
    assert len(texty) >= 10, (
        f"V consent_texts.json je jen {len(texty)} řetězců — ⛔ to nevypadá "
        "jako celé texty souhlasů. Testy níž by pak netvrdily nic."
    )
    delsi = [t for t in texty.values() if len(t) > 200]
    assert delsi, "⛔ Žádný text není delší než 200 znaků — kde jsou těla souhlasů?"


#: ⭐ Tvary, které se do textů **opravdu dostaly** (10. 9. 2026), plus jejich
#: nejbližší příbuzní. ⛔ Není to seznam „všeho tykání v češtině" — takový
#: seznam nikdo neudržuje a plodí falešné poplachy.
#: ⚠️ `\b…\b` na obou stranách: ⛔ jinak by „zapneš" chytilo i uvnitř slova
#: a „ti" by trefilo každé „tisíc".
_TYKANI = (
    "nezapneš", "zapneš", "vypneš", "odvoláš",
    "můžeš", "chceš", "budeš", "máš", "dáš", "uděláš",
    "tvůj", "tvoje", "tvá", "tvé", "tvého", "tvým", "tvých",
)


@pytest.mark.parametrize("tvar", _TYKANI)
def test_texty_souhlasu_nikde_netykaji(tvar: str):
    """⭐ ROZHODNUTÍ MAJITELE (10. 9. 2026): **v aplikaci se vyká.**

    ⛔ Když tohle spadne, ⛔ NEOPRAVUJ to smazáním tvaru ze seznamu —
    oprav **text**. A pak ⚠️ **nezapomeň na server**:
    `python backend/scripts/seed_consent_versions.py` (přepočítá `text_hash`),
    jinak další udělení souhlasu skončí na `text_hash_mismatch`.
    """
    vzor = re.compile(rf"\b{re.escape(tvar)}\b", re.IGNORECASE)
    nalezy = {kde: t for kde, t in _texty().items() if vzor.search(t)}
    assert not nalezy, (
        f"⛔ Tykání „{tvar}“ v textech souhlasu: {list(nalezy)}. "
        "⭐ V aplikaci se VYKÁ (rozhodnutí majitele 10. 9. 2026). "
        "⚠️ Po opravě textu spusť `backend/scripts/seed_consent_versions.py`."
    )


def test_po_vas_ne_po_vam():
    """🪤 Konkrétní překlep, který v textu **byl** — „Proč to po vám chceme".

    ⭐ Vlastní test (ne součást seznamu výš), protože to ⛔ není tykání,
    ale **pádová chyba**: `po` se pojí se 6. pádem (*po vás*), ⛔ ne se 3.
    Kdyby to bylo schované mezi tykáním, další čtenář by nepochopil, proč
    to test hlídá.
    """
    nalezy = {kde: t for kde, t in _texty().items() if re.search(r"\bpo vám\b", t)}
    assert not nalezy, (
        f"⛔ „po vám“ v {list(nalezy)} — správně je **po vás** "
        "(předložka „po“ se pojí se 6. pádem)."
    )


def test_kdyz_se_text_zmenil_musi_se_preseedovat_hash():
    """⚠️ POJISTKA PROTI TICHÉMU 409.

    Texty se servírují **z tohohle JSON** (`routers/consents.py:109`),
    ale ověřují se proti `text_hash` v DB. ⇒ Změna textu **bez** spuštění
    `seed_consent_versions.py` udělá z každého dalšího udělení souhlasu
    `text_hash_mismatch` (409) — a ⛔ nikde jinde se to nepozná.

    ⭐ Test neumí sáhnout do produkční DB (a nemá). Hlídá tedy to jediné,
    co hlídat může: že **návod, jak to udělat správně, v souboru pořád je**.
    ⛔ Kdyby ho někdo smazal, další člověk tu past zopakuje.
    """
    meta = json.loads(_JSON.read_text(encoding="utf-8")).get("_meta", {})
    navod = str(meta.get("how_to_change", ""))
    assert "seed_consent_versions" in navod, (
        "⛔ V `_meta.how_to_change` zmizel odkaz na `seed_consent_versions.py`. "
        "⭐ Bez něj další člověk změní text a nechápe, proč souhlasy hází 409."
    )
