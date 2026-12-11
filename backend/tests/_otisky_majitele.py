"""🛡️ Otisky údajů majitele pro strážní testy (F0 skupina A, 3. 11. 2026).

⭐ Majitel 3. 11. 2026: A „ano" — strážní testy hlídají, že se údaje majitele
(doména, LAN IP, název stroje, jméno, e-mail, cesta na serveru…) ⛔ nevrátí do
kódu. Dřív je k tomu měly v sobě DOSLOVA ⇒ ve veřejném repu by prozradily
právě to, co chrání. Teď mají jen **osolené otisky** (SHA-256 ze soli + hodnoty).

Jak to funguje (BFU):
  1. Text souboru se rozseká na „slova" (písmena, číslice a ``. @ : / - _``).
  2. Z každého slova se vezmou i všechny souvislé kousky mezi oddělovači
     (``a.b.c`` ⇒ ``a``, ``a.b``, ``a.b.c``, ``b``, ``b.c``, ``c``), malými písmeny.
  3. Každý kousek se otiskne se solí a porovná s otisky níž.
  ⇒ test spadne, když se hodnota vrátí — a hodnota v testu není.

Sůl (tajná, ⛔ nikdy ven): ``tools/export/otisky-majitele-sul.txt`` v soukromém
repu (⛔ v allowlistu exportu, T20) nebo proměnná ``GB_OTISKY_SUL``. Bez soli
otisky krátkých hodnot (IP) nejdou dopočítat.

Režimy:
  • **master** (sůl je) — plná kontrola; ⛔ sůl nesedí (kontrolní otisk) ⇒ STOP;
  • **master bez soli** (je ``docs/BACKLOG.md``, sůl chybí) ⇒ ``AssertionError``
    (⛔ tiché vypnutí pojistky);
  • **veřejné repo** (bez soli i bez ``docs/``) — otisky se nedají spočítat ⇒
    :func:`najdi` vrací prázdno; testy dál kontrolují vše ostatní (❔ obecné
    vzory pro veřejné repo rozhodne auditor, F0 §4.7).

⚠️ Kopie stejného pomocníka: ``admin-dashboard/tests/_otisky_majitele.py`` a
``mobile/test/_otisky_majitele.dart`` — otisky i algoritmus musí sedět
(hlídá ``backend/tests/test_f0_strazni_testy_otisky_2026_11_03.py``).
Nový otisk: spočítej lokálně ``otisk("hodnota")`` — ⛔ hodnotu do repa nepiš.

⭐ VEŘEJNÁ NÁHRADA (K7-17, 5. 11. 2026): v tomhle veřejném souboru jsou místo osolených otisků údajů
autora **neutrální hodnoty** (SHA-256 jen ze jména konstanty) — veřejné repo o autorovi nenese nic.
Bez soli běží strážní testy v režimu „verejne“ (najdi() = prázdno), takže se nic neztrácí.
"""
from __future__ import annotations

import hashlib
import os
import re
from functools import lru_cache
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SUL_SOUBOR = REPO / "tools" / "export" / "otisky-majitele-sul.txt"
ZNACKA_MASTERU = REPO / "docs" / "BACKLOG.md"

#: otisk("glucobite-otisky-kontrola") — pozná špatnou sůl.
KONTROLA = "2aad7dd829f273d8fe5db3761fc660645019ee9c5b36a5b4c015fcfb3871f4c6"

# ── otisky (⛔ hodnoty) ──────────────────────────────────────────────────────
DOMENA = "e12ae7b18de282815616fa65ab094ffef960386a0d8b9bb4f50c14da1b4819e8"
DOMENA_BEZ_TLD = "fad620362696de2e54d321b26b2806fa5f7444a8b90f49e389f15b3780224a82"
DOMENA_ZACATEK = "64ed0c92b93f992671779b12c51c517c89496127600ef13998404d3d8e12be11"
LAN_IP = "1dde6a61fae17a61d4be53d62b65f7883dcac03654cd92ec303a417dd0e4ef64"
STROJ = "5bd8c861ad56c72ac1e321da05596c185bac93ca0a966f1363b5612c99e7b61b"
SMTP = "f34d3c707ac26b8a7b3d1b51da9ca8e116564f060c1f79e8ee32d6192feaea89"
EMAIL_JMENO = "320946776cb20b25968b11e3154f59703c4a0e2f664dd409b3d46fb4b9385246"
PRIJMENI = "219e208f18fea934f2f87a4b2175fe114da3bd41250d4e7d4b32590e725dc030"
JMENO = "3e59d28fd58040bb7588a9c78561f88e25f3f61648f21566c366bf757add7b9c"
PROJEKT_NA_SERVERU = "bd1cfc203248e83861d5f8404db8874fa608fe0f96195c73fc3574c869b4fd00"
PROVOZNI_UZIVATEL = "80a2d0ad2dc33e88cc12080cb7b4128f44aa2a864ca4b221b38d0bf6ecdc05aa"

#: Popisky pro hlášky testů (⛔ hodnota — jen co to je).
POPISKY = {
    DOMENA: "doména serveru majitele",
    DOMENA_BEZ_TLD: "doména serveru majitele (bez koncovky)",
    DOMENA_ZACATEK: "začátek domény majitele",
    LAN_IP: "LAN IP serveru majitele",
    STROJ: "název stroje majitele",
    SMTP: "SMTP poskytovatel majitele",
    EMAIL_JMENO: "e-mail majitele (část před @)",
    PRIJMENI: "příjmení majitele",
    JMENO: "jméno majitele",
    PROJEKT_NA_SERVERU: "cesta projektu na serveru majitele",
    PROVOZNI_UZIVATEL: "provozní uživatel serveru majitele",
}

_SLOVO = re.compile(r"[\w.@:/\-]+")
_ODDELOVACE = ".@:/-_"
_MAX_DELKA = 80


@lru_cache(maxsize=1)
def _sul() -> bytes | None:
    hodnota = os.environ.get("GB_OTISKY_SUL", "").strip()
    if not hodnota and SUL_SOUBOR.is_file():
        hodnota = SUL_SOUBOR.read_text(encoding="utf-8").strip()
    if not hodnota:
        if ZNACKA_MASTERU.is_file():
            raise AssertionError(
                "⛔ Soukromé repo bez soli otisků (tools/export/otisky-majitele-sul.txt "
                "nebo GB_OTISKY_SUL) — strážní testy by nic nehlídaly. Sůl obnov ze "
                "zálohy repa (⛔ novou nevymýšlej — otisky by nesedily)."
            )
        return None
    return hodnota.encode("utf-8")


@lru_cache(maxsize=200_000)
def _otisk_se_soli(sul: bytes, hodnota: str) -> str:
    return hashlib.sha256(sul + b"\x00" + hodnota.lower().encode("utf-8")).hexdigest()


def rezim() -> str:
    """``master`` (sůl je a sedí) nebo ``verejne`` (bez soli mimo master)."""
    sul = _sul()
    if sul is None:
        return "verejne"
    if _otisk_se_soli(sul, "glucobite-otisky-kontrola") != KONTROLA:
        raise AssertionError("⛔ Sůl otisků nesedí s kontrolním otiskem (jiná / poškozená).")
    return "master"


def otisk(hodnota: str) -> str | None:
    """Osolený otisk hodnoty (malými písmeny); ve veřejném režimu ``None``."""
    if rezim() != "master":
        return None
    sul = _sul()
    assert sul is not None
    return _otisk_se_soli(sul, hodnota)


def kousky(text: str) -> set[str]:
    """Všechna slova textu a jejich souvislé kousky mezi oddělovači (malými)."""
    vysledek: set[str] = set()
    for slovo in set(_SLOVO.findall(text)):
        slovo = slovo.lower()
        zacatky = [0] + [i + 1 for i, z in enumerate(slovo) if z in _ODDELOVACE]
        konce = [i for i, z in enumerate(slovo) if z in _ODDELOVACE] + [len(slovo)]
        for z in zacatky:
            for k in konce:
                if k > z and k - z <= _MAX_DELKA:
                    vysledek.add(slovo[z:k].strip(_ODDELOVACE))
    vysledek.discard("")
    return vysledek


def najdi(text: str, otisky) -> set[str]:
    """Které z ``otisky`` se v textu objevují (vrací otisky, ⛔ hodnoty)."""
    if rezim() != "master":
        return set()
    sul = _sul()
    assert sul is not None
    hledane = set(otisky)
    return {o for o in (_otisk_se_soli(sul, k) for k in kousky(text)) if o in hledane}


def popis(nalezene) -> str:
    """Čitelná hláška nálezu bez hodnot."""
    return ", ".join(sorted(POPISKY.get(o, o[:12]) for o in nalezene))
