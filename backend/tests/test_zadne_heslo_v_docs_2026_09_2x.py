"""🔐 V archivních dokumentech ⛔ nesmí zůstat skutečné přihlašovací údaje.

## Proč (NEW20, rozhodnutí majitele KOLO-2 A + KOLO-3 A, vlna V6-D)

``docs/archive-context/GLUCOBITE-SESSION-HANDOFF-MAY2026.md`` (a jeho kopie
``_1.md``) obsahovaly v ukázce ``curl … /auth/login`` e-mail a heslo
k produkčnímu účtu. Majitel heslo změnil; v souborech se hodnota nahradila
zástupným textem. ⚠️ Stará hodnota **zůstává v historii gitu** — přepis
historie je rozhodnutí majitele (⛔ tenhle test ho nedělá ani nevyžaduje).

## Co test hlídá (a co ⛔ nedělá)

* V ``docs/archive-context/*.md`` nesmí být JSON/curl klíč ``"password"``
  s neprázdnou hodnotou, která **není** zástupná — povolené jsou jen
  ``<…>`` (např. ``<HESLO>``) nebo ``[ODSTRANĚNO …]``.
* Totéž pro zápis ``password=…`` / ``heslo: …`` v jednom řádku.
* ⛔ Test **nikdy nevypisuje** nalezenou hodnotu — hlásí jen soubor, řádek
  a délku. ⛔ Hodnota hesla v testu není (hledá se obecný vzor).

⭐ „Dnes spadne → po opravě projde": před úklidem 26. 9. 2026 test našel
2 výskyty (1 v každém souboru), po úklidu 0.

➕ Ve stejném souboru (vlna V6-D, jediný nový testový soubor balíku) jsou
i testy **OPS09** — výjimky ``.gitignore`` pro zvuky alarmu (``test_ops09_*``).
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parents[2]
# G-2 (19. 11. 2026): testy nad soukromým archivem docs/archive-context (test_archiv_*,
# test_archivni_dokument_*, test_ukazka_curl_*) jsou v test_zadne_heslo_v_docs_soukrome_2026_11_19.py
# (veřejný export archiv nenese). Tady zůstal detektor (+ jeho mutace) a OPS09 nad .gitignore.

#: ``"password": "hodnota"`` (JSON v curl ukázce), i s mezerami.
_JSON_PASSWORD = re.compile(r'"(?:password|passwd|heslo)"\s*:\s*"([^"]*)"', re.IGNORECASE)
#: ``password=hodnota`` / ``heslo: hodnota`` mimo JSON (curl -u, .env ukázky).
_PROSTY_PASSWORD = re.compile(
    r"(?<![\w\"])(?:password|passwd|heslo)\s*[=:]\s*([^\s\"'`,;}]+)", re.IGNORECASE
)


def _je_zastupna(hodnota: str) -> bool:
    h = hodnota.strip()
    if not h:
        return True
    if h.startswith("<") and h.endswith(">"):
        return True
    if h.startswith("[ODSTRANĚNO") or h.startswith("[ODSTRANENO"):
        return True
    # Proměnné shellu / šablony: $HESLO, ${PASSWORD}, {PASSWORD}
    if re.fullmatch(r"\$\{?[A-Z_][A-Z0-9_]*\}?|\{[A-Z_][A-Z0-9_]*\}", h):
        return True
    return False


def _nalezy(text: str) -> list[tuple[int, int]]:
    """(řádek, délka hodnoty) pro každou nezástupnou hodnotu — ⛔ bez hodnoty."""
    out: list[tuple[int, int]] = []
    for cislo, radek in enumerate(text.splitlines(), start=1):
        for rx in (_JSON_PASSWORD, _PROSTY_PASSWORD):
            for m in rx.finditer(radek):
                if not _je_zastupna(m.group(1)):
                    out.append((cislo, len(m.group(1))))
    return out


# ═══════════════════════════════════════════════════════════════════════════
# OPS09 (V6-D) — výjimky .gitignore pro zvuky alarmu opravdu platí
# ═══════════════════════════════════════════════════════════════════════════
#
# V .gitignore vyhrává POSLEDNÍ odpovídající řádek. Výjimky
# ``!mobile/android/app/src/main/res/raw/**`` a ``!mobile/assets/**`` stály
# PŘED ``*.mp3`` … ``*.ogg`` ⇒ ty je přebily a budoucí vlastní zvuk hypo alarmu
# by git tiše vynechal (z čistého klonu / CI by byl alarm NĚMÝ).
#
# ⛔ git se nespouští (pravidla vlny) — níž je malý parser .gitignore podle
# dokumentace gitu (poslední shoda vyhrává, vzor bez „/" platí v každé
# úrovni, vyloučený rodičovský adresář nejde výjimkou vrátit).

_GITIGNORE = _REPO_ROOT / ".gitignore"


def _vzor_na_regex(vzor: str) -> tuple[re.Pattern[str], bool]:
    """Vrátí (regex nad cestou relativní ke kořeni, jen_adresar)."""
    jen_adresar = vzor.endswith("/")
    vzor = vzor.rstrip("/")
    ukotveny = "/" in vzor
    vzor = vzor.lstrip("/")
    i, out = 0, ""
    while i < len(vzor):
        if vzor.startswith("**/", i):
            out += r"(?:.*/)?"
            i += 3
        elif vzor.startswith("/**", i) and i + 3 == len(vzor):
            out += r"/.*"
            i += 3
        elif vzor.startswith("**", i):
            out += r".*"
            i += 2
        elif vzor[i] == "*":
            out += r"[^/]*"
            i += 1
        elif vzor[i] == "?":
            out += r"[^/]"
            i += 1
        else:
            out += re.escape(vzor[i])
            i += 1
    prefix = "" if ukotveny else r"(?:.*/)?"
    return re.compile(rf"^{prefix}{out}$"), jen_adresar


def _nacti_pravidla(text: str) -> list[tuple[str, re.Pattern[str], bool, bool]]:
    pravidla = []
    for radek in text.splitlines():
        r = radek.rstrip()
        if not r or r.startswith("#"):
            continue
        negace = r.startswith("!")
        vzor = r[1:] if negace else r
        rx, jen_adresar = _vzor_na_regex(vzor)
        pravidla.append((r, rx, jen_adresar, negace))
    return pravidla


def _posledni_shoda(pravidla, cesta: str, je_adresar: bool):
    vysledek = None
    for radek, rx, jen_adresar, negace in pravidla:
        if jen_adresar and not je_adresar:
            continue
        if rx.match(cesta):
            vysledek = (radek, negace)
    return vysledek


def _ignorovano(pravidla, cesta: str) -> str | None:
    """Vrátí řádek pravidla, které soubor ignoruje, jinak None."""
    casti = cesta.split("/")
    for n in range(1, len(casti)):
        adresar = "/".join(casti[:n])
        shoda = _posledni_shoda(pravidla, adresar, je_adresar=True)
        if shoda and not shoda[1]:
            return shoda[0]  # vyloučený rodič ⇒ výjimka pod ním nepomůže
    shoda = _posledni_shoda(pravidla, cesta, je_adresar=False)
    if shoda and not shoda[1]:
        return shoda[0]
    return None


_ZVUKY_KTERE_PATRI_DO_APK = [
    "mobile/android/app/src/main/res/raw/hypo_alarm.mp3",
    "mobile/android/app/src/main/res/raw/hypo_alarm.ogg",
    "mobile/android/app/src/main/res/raw/hypo_alarm.wav",
    "mobile/android/app/src/main/res/raw/hypo_alarm.m4a",
    "mobile/android/app/src/main/res/raw/hypo_alarm.aac",
    "mobile/assets/sounds/alarm.wav",
    "mobile/assets/alarm.mp3",
    "mobile/assets/sounds/alarm.ogg",
    "mobile/assets/sounds/alarm.m4a",
    "mobile/assets/sounds/alarm.aac",
]


@pytest.mark.parametrize("cesta", _ZVUKY_KTERE_PATRI_DO_APK)
def test_ops09_zvuk_alarmu_v_mobilu_neni_ignorovan(cesta: str):
    pravidla = _nacti_pravidla(_GITIGNORE.read_text(encoding="utf-8"))
    pravidlo = _ignorovano(pravidla, cesta)
    assert pravidlo is None, (
        f"{cesta} by git tiše vynechal (pravidlo „{pravidlo}“) ⇒ alarm z čistého "
        "klonu / CI by byl NĚMÝ. Výjimky musí stát ZA *.mp3 … *.ogg (OPS09)."
    )


@pytest.mark.parametrize(
    "cesta",
    [
        "backend/x.mp3",
        "nahravky/schuzka.m4a",
        "Landing page - studie/video.mp4",
        "mobile/assets/video.mp4",  # výjimka jen pro zvuky, ne pro video
        "mobile/android/app/src/main/res/raw/x.mp4",
        ".env",
        "mobile/android/key.properties.jks",
    ],
)
def test_ops09_ostatni_nahravky_zustavaji_ignorovane(cesta: str):
    pravidla = _nacti_pravidla(_GITIGNORE.read_text(encoding="utf-8"))
    assert _ignorovano(pravidla, cesta) is not None, cesta


def test_ops09_parser_umi_spadnout():
    """⭐ Stav před opravou (výjimky PŘED *.mp3) parser pozná jako chybu."""
    stary = "!mobile/assets/**\n*.mp3\n"
    novy = "*.mp3\n!mobile/assets/**/*.mp3\n"
    assert _ignorovano(_nacti_pravidla(stary), "mobile/assets/a.mp3") == "*.mp3"
    assert _ignorovano(_nacti_pravidla(novy), "mobile/assets/a.mp3") is None
    # Vyloučený rodičovský adresář výjimka nevrátí (pravidlo gitu).
    assert _ignorovano(_nacti_pravidla("tmp/\n!tmp/a.mp3\n"), "tmp/a.mp3") == "tmp/"


@pytest.mark.parametrize(
    ("radek", "ocekavano"),
    [
        ('-d \'{"email":"a@example.com","password":"Tajne123"}\'', 1),
        ('-d \'{"email":"<EMAIL>","password":"<HESLO>"}\'', 0),
        ('"password":"[ODSTRANĚNO 2026-09-26 — heslo změněno]"', 0),
        ('"password": ""', 0),
        ("DB_PASSWORD=${DB_PASSWORD}", 0),
        ("heslo: nekdo123", 1),
        ("password_reset_tokens, refresh_tokens,", 0),
    ],
)
def test_detektor_umi_spadnout(radek: str, ocekavano: int):
    """⭐ „Zelený test, který neumí spadnout, netvrdí nic" — vymyšlené hodnoty."""
    assert len(_nalezy(radek)) == ocekavano
