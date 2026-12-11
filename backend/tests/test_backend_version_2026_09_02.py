"""🔒 POJISTKA: verze backendu se nesmí rozejít s changelogem (2026-09-02).

PROČ TENHLE SOUBOR EXISTUJE
---------------------------
Mobil měl verzi v repu na **pěti** místech a **dvě z nich se rozešla** — tester
četl v Nastavení jiné číslo, než jaké šlo do hlášení o pádu (příručka 40,
kapitola 1.1). Vyřešilo se to jednou konstantou **a testem**, protože konstanta
bez testu je jen šesté zrcadlo.

Backend dostal verzi teprve dneškem. Aby se to nezopakovalo, platí tady totéž:

    ``build_info.BACKEND_VERSION``  ==  nejvyšší ``## [x.y.z]``
                                        v ``docs/changelog/CHANGELOG-BACKEND.md``

⇒ Kdo zvedne jedno a zapomene na druhé, **shodí test, ne testera.**

⛔ Tenhle soubor ZÁMĚRNĚ nesahá na DB, síť ani na `main`. Je to čtení dvou
souborů — musí jít spustit i tam, kde testovací Postgres není.
"""
from __future__ import annotations

from pathlib import Path
import re

from build_info import BACKEND_VERSION


#: backend/tests/x.py → backend/tests → backend → kořen repa
_REPO_ROOT = Path(__file__).resolve().parents[2]
# G-2 (19. 11. 2026): testy proti changelogům (backend, APK) -> test_backend_version_soukrome_2026_11_19.py
# (čtou soukromé docs/changelog, veřejný export je nenese).

_SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def test_backend_version_is_plain_semver():
    """⛔ Žádný git hash, žádné '-dev', žádné '+build'. Majiteli to nic neřekne."""
    assert _SEMVER.match(BACKEND_VERSION), (
        f"BACKEND_VERSION={BACKEND_VERSION!r} není semver major.minor.patch."
    )


def test_public_health_endpoint_does_not_leak_backend_version():
    """⛔ REGRESE: `/api/health` je NEAUTENTIZOVANÝ a přes nginx veřejný.

    Projekt už jednou vědomě odstranil `environment` z `/api/health` kvůli
    info-disclosure. Přesná verze serveru je informace téhož druhu, proto
    ``FastAPI(version=...)`` ⛔ **záměrně zůstává** na historické "1.0.0" a
    ``BACKEND_VERSION`` se sem ⛔ nesmí dostat. Verze jde ven jen za
    `X-API-Key` (`/api/health/ops`) a za admin identitou (dohled `/system`).

    ⚠️ Čte se ZDROJOVÝ TEXT přes ``ast``, ne běžící app — schválně, ať test
    nepotřebuje DB. ⛔ A schválně přes AST, ne přes hledání podřetězce:
    v ``main.py`` je u toho místa **komentář, který slovo `BACKEND_VERSION`
    obsahuje** (vysvětluje, proč tam nepatří). Textový test by na něj spadl.
    """
    import ast

    tree = ast.parse((_REPO_ROOT / "backend" / "main.py").read_text(encoding="utf-8"))
    versions = [
        keyword.value
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "FastAPI"
        for keyword in node.keywords
        if keyword.arg == "version"
    ]
    assert len(versions) == 1, "V main.py není právě jedno FastAPI(version=...)."
    assert isinstance(versions[0], ast.Constant) and versions[0].value == "1.0.0", (
        "FastAPI(version=...) už není konstanta \"1.0.0\". Pokud se tam dostal "
        "BACKEND_VERSION, teče skutečná verze serveru do VEŘEJNÉHO /api/health. "
        "Viz docstring build_info.py."
    )


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
