"""Které řádky `requirements.txt` NEJSOU v tomhle prostředí splněné?

Použití (brána G5 / K2 v kontejneru, viz `docker/_brana-spolecne.sh`):

    python brana_zavislosti.py <requirements.txt> [<requirements-serving.txt> ...]

Vypíše nesplněné řádky (bez komentáře), jeden na řádek, a skončí 0.
Varování (řádek, kterému nerozumí) jdou na stderr. Chybějící soubor ⇒ exit 2.

🪤 PROČ TO EXISTUJE (K-G5-1, 24. 10. 2026)
Brána pouští testy NOVÉHO kódu v BĚŽÍCÍM kontejneru se STARÝMI balíky (nový
image se staví až po bráně). Backend 1.46.0 přidal `pyrage==1.4.0` ⇒ testy
F9 spadly / přeskočily se, protože balík v kontejneru 1.45.0 nebyl. Brána
proto před testy porovná `requirements.txt` s prostředím a chybějící piny
doinstaluje do DOČASNÉ složky v kopii repa (⛔ systémové site-packages).

⛔ Žádná síť, ⛔ žádné cizí knihovny (ani `packaging` — v image být nemusí):
jen stdlib. Porovnání verzí je vlastní, zjednodušené PEP 440:
  * operátory ==, !=, >=, <=, >, <, ~=, === a `==X.*` / `!=X.*`; víc čárkou;
  * verze N(.N)*, pre (a/b/rc), post, dev; lokální `+…` se ignoruje;
  * extras `pkg[x]` ⇒ porovnává se základní balík (extras samy ⛔ ne);
  * marker `; …` se nevyhodnocuje — řádek s nesplněným balíkem se vrátí
    CELÝ a marker vyhodnotí pip;
  * volby (`-r`, `-e`, `--index-url` …) a URL požadavky se ignorují
    s varováním na stderr.
⭐ Co nejde porovnat (nerozpoznaná verze), ⛔ nebereme jako splněné
  (DK11: chybějící ≠ v pořádku) ⇒ vrátí se a brána to pozná.

Jména se normalizují podle PEP 503 (`PyRage` = `pyrage`, `_`/`.` = `-`).
Nainstalovaná verze se bere z PRVNÍHO nálezu na `sys.path` (stejně jako
import) ⇒ dočasná složka brány na PYTHONPATH vyhrává nad site-packages.
"""
from __future__ import annotations

import importlib.metadata
import re
import sys

_JMENO = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)\s*(\[[^\]]*\])?\s*(.*)$")
_SPEC = re.compile(r"^\s*(===|==|!=|>=|<=|~=|>|<)\s*([^\s,;]+)\s*$")
_VERZE = re.compile(
    r"^v?(?P<rel>\d+(?:\.\d+)*)"
    r"(?:[-_.]?(?P<pre>a|alpha|b|beta|c|rc|pre|preview)[-_.]?(?P<pren>\d*))?"
    r"(?:-(?P<post1>\d+)|[-_.]?(?:post|rev|r)[-_.]?(?P<post2>\d*))?"
    r"(?:[-_.]?dev[-_.]?(?P<dev>\d*))?"
    r"(?:\+[a-z0-9.]+)?$"
)
_PRE_PORADI = {"a": 0, "alpha": 0, "b": 1, "beta": 1, "c": 2, "rc": 2, "pre": 2, "preview": 2}


def _varuj(text: str) -> None:
    print(f"brana_zavislosti: {text}", file=sys.stderr)


def normalizuj(jmeno: str) -> str:
    """PEP 503: malá písmena, běhy `-_.` ⇒ jedna `-`."""
    return re.sub(r"[-_.]+", "-", jmeno).lower()


def _klic(verze: str):
    """Porovnávací klíč verze, nebo None když jí nerozumíme."""
    m = _VERZE.match(verze.strip().lower())
    if not m:
        return None
    rel = [int(x) for x in m.group("rel").split(".")]
    while len(rel) > 1 and rel[-1] == 0:
        rel.pop()
    post = m.group("post1") if m.group("post1") is not None else m.group("post2")
    dev = m.group("dev")
    if m.group("pre"):
        pre = (0, _PRE_PORADI[m.group("pre")], int(m.group("pren") or 0))
    elif post is None and dev is not None:
        pre = (-1,)            # 1.0.dev1 < 1.0a1
    else:
        pre = (1,)             # vydání
    post_k = (0, int(post or 0)) if post is not None else (-1,)
    dev_k = (0, int(dev or 0)) if dev is not None else (1,)
    return (tuple(rel), pre, post_k, dev_k)


def _rel(verze: str) -> list[int] | None:
    m = _VERZE.match(verze.strip().lower())
    return [int(x) for x in m.group("rel").split(".")] if m else None


def _prefix_shoda(nainst: str, vzor: str) -> bool | None:
    """`==1.4.*`: release nainstalované verze začíná na 1.4."""
    a, b = _rel(nainst), _rel(vzor)
    if a is None or b is None:
        return None
    a = a + [0] * max(0, len(b) - len(a))
    return a[: len(b)] == b


def splnuje(nainst: str, op: str, cil: str) -> bool | None:
    """Splňuje nainstalovaná verze jeden specifikátor? None = nevíme."""
    if op == "===":
        return nainst.strip() == cil.strip()
    if op in ("==", "!=") and cil.endswith(".*"):
        shoda = _prefix_shoda(nainst, cil[:-2])
        if shoda is None:
            return None
        return shoda if op == "==" else not shoda
    a, b = _klic(nainst), _klic(cil)
    if a is None or b is None:
        return None
    if op == "~=":
        rel = _rel(cil)
        if rel is None or len(rel) < 2:
            return None
        vzor = ".".join(str(x) for x in rel[:-1])
        shoda = _prefix_shoda(nainst, vzor)
        return None if shoda is None else (a >= b and shoda)
    return {
        "==": a == b, "!=": a != b, ">=": a >= b,
        "<=": a <= b, ">": a > b, "<": a < b,
    }[op]


def nainstalovane(cesty: list[str] | None = None) -> dict[str, str]:
    """{normalizované jméno: verze}; první nález na cestě vyhrává (jako import)."""
    vysledek: dict[str, str] = {}
    hledat = sys.path if cesty is None else cesty
    for dist in importlib.metadata.distributions(path=list(hledat)):
        jmeno = dist.metadata["Name"] if dist.metadata else None
        if not jmeno:
            continue
        vysledek.setdefault(normalizuj(jmeno), dist.version or "")
    return vysledek


def nesplnene(radky, cesty: list[str] | None = None) -> list[str]:
    """Vrátí řádky požadavků (bez komentáře), které prostředí NESPLŇUJE."""
    prostredi = nainstalovane(cesty)
    vysledek: list[str] = []
    for surovy in radky:
        radek = re.sub(r"(^|\s)#.*$", "", surovy).strip()
        if not radek:
            continue
        if radek.startswith("-"):
            _varuj(f"volbu ignoruji: {radek}")
            continue
        pozadavek = radek.split(";", 1)[0].strip()
        if "@" in pozadavek or "://" in pozadavek:
            _varuj(f"URL pozadavek ignoruji: {radek}")
            continue
        m = _JMENO.match(pozadavek)
        if not m:
            _varuj(f"radku nerozumim (beru jako nesplneny): {radek}")
            vysledek.append(radek)
            continue
        jmeno, specs = normalizuj(m.group(1)), m.group(3).strip()
        verze = prostredi.get(jmeno)
        if verze is None:
            vysledek.append(radek)
            continue
        ok = True
        for cast in filter(None, (c.strip() for c in specs.split(","))):
            s = _SPEC.match(cast)
            vysl = splnuje(verze, s.group(1), s.group(2)) if s else None
            if vysl is None:
                _varuj(f"{jmeno} {verze} vs '{cast}': nejde porovnat (beru jako nesplnene)")
                ok = False
                break
            if not vysl:
                ok = False
                break
        if not ok:
            vysledek.append(radek)
    return vysledek


def main(argv: list[str]) -> int:
    # Run6 (3. 11. 2026, KONTROLA-G5-OPRAVA): víc souborů najednou —
    # Dockerfile instaluje i `requirements-serving.txt` (lightgbm, numpy, scipy)
    # ⇒ nový pin tam by brána jinak neviděla. Kterýkoli soubor chybí ⇒ exit 2.
    if len(argv) < 2:
        _varuj("pouziti: python brana_zavislosti.py <requirements.txt> [<dalsi.txt> ...]")
        return 2
    radky: list[str] = []
    for cesta in argv[1:]:
        try:
            with open(cesta, encoding="utf-8") as f:
                radky.extend(f.read().splitlines())
        except OSError as e:
            _varuj(f"soubor nejde precist: {e}")
            return 2
    vypsane: set[str] = set()
    for r in nesplnene(radky):
        if r not in vypsane:
            vypsane.add(r)
            print(r)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
