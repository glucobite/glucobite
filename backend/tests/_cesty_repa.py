"""G-2 (19. 11. 2026): cesty k provoznim souborum pro testy - plati v soukromem repu i ve verejnem exportu.

Soukrome repo ma produkcni konfiguraci autora (``nginx/nginx.conf``, ``nginx/public/``,
``docker/docker-compose.yml``) i verejne vzory (``deploy/nginx.example.conf``,
``deploy/docker-compose.example.yml``). Verejny export (``tools/export/allowlist-core.txt``)
produkcni soubory nenese a ``nginx/security_headers.conf`` + ``nginx/public/reset-password.html``
premapuje do ``deploy/nginx/...``.

Testy proto kontroluji KAZDY z techto souboru, ktery v repu je: v soukromem repu produkci I vzor
(oba musi existovat - zadne tiche vynechani, hlida ``povinne_chybi``), ve verejnem vzor.
Zadna kontrola se tim neoslabuje, soukrome repo navic hlida i vzor.
"""
from __future__ import annotations

from pathlib import Path

KOREN = Path(__file__).resolve().parents[2]

#: soukrome repo = ma nastroj exportu (verejny klon ho nema; stejne pravidlo jako K7-34 v test_f0_strazni)
SOUKROME_REPO = (KOREN / "tools" / "export" / "export.py").is_file()  # export-t28: ok (jen pro rozliseni repa)

NGINX_PRODUKCE = KOREN / "nginx" / "nginx.conf"  # export-t28: ok (jen soukrome repo)
NGINX_VZOR = KOREN / "deploy" / "nginx.example.conf"
COMPOSE_PRODUKCE = KOREN / "docker" / "docker-compose.yml"  # export-t28: ok (jen soukrome repo)
COMPOSE_VZOR = KOREN / "deploy" / "docker-compose.example.yml"

#: (soubor, ocekavany mount nginx/public) - produkce bezi z docker/, vzor z deploy/
_COMPOSE_MOUNT = {
    COMPOSE_PRODUKCE: "../nginx/public:/etc/nginx/public:ro",
    COMPOSE_VZOR: "./nginx/public:/etc/nginx/public:ro",
}


def nginx_konfigurace() -> tuple[Path, ...]:
    """Vsechny nginx konfigurace v repu (soukrome: produkce + vzor, verejne: vzor)."""
    return tuple(p for p in (NGINX_PRODUKCE, NGINX_VZOR) if p.is_file())


def compose_s_mountem() -> tuple[tuple[Path, str], ...]:
    """(compose soubor, ocekavany mount nginx/public) pro kazdy compose v repu."""
    return tuple((p, m) for p, m in _COMPOSE_MOUNT.items() if p.is_file())


def nginx_soubor(rel: str) -> Path:
    """``nginx/<rel>`` (soukrome repo) nebo ``deploy/nginx/<rel>`` (export ho tam premapuje)."""
    for p in (KOREN / "nginx" / rel, KOREN / "deploy" / "nginx" / rel):
        if p.is_file():
            return p
    raise AssertionError(f"nginx/{rel} ani deploy/nginx/{rel} v repu neni")


def povinne_chybi() -> list[str]:
    """Co v repu chybi: vzory vsude, produkcni soubory navic v soukromem repu."""
    povinne = [NGINX_VZOR, COMPOSE_VZOR]
    if SOUKROME_REPO:
        povinne += [NGINX_PRODUKCE, COMPOSE_PRODUKCE]
    return [p.relative_to(KOREN).as_posix() for p in povinne if not p.is_file()]
