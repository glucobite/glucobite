"""KOTVA: in-memory rate limiter platí jen dokud běží JEDEN worker.

CO SE TU ZMĚŘILO (23. 9. 2026) — ⛔ a proč se kvůli tomu NIC nepřepsalo
----------------------------------------------------------------------
``middleware/rate_limit.py:67`` drží ``_buckets`` v paměti procesu. Při víc
workerech má každý proces vlastní kbelíky ⇒ efektivní limit je až N× volnější.
To je pravda — ⭐ jenže **kolik workerů se reálně spouští?**

Změřeno v repu:

* ``docker/Dockerfile`` → ``CMD ["uvicorn", "main:app", …, "--workers", "1", …]``
  ⇒ **1**
* ``docker/docker-compose.yml`` → služba ``glucobite`` má ``container_name``
  (⇒ ⛔ nejde škálovat na víc replik) a ⛔ žádné ``replicas`` / ``scale``
* ⛔ žádný ``gunicorn``, ⛔ žádná ``WEB_CONCURRENCY``, ⛔ žádné druhé
  ``uvicorn.run`` v repu

⇒ **Dnes je to neškodné.** ⭐⭐ *Změřené číslo tohle rozhodnutí nezlepšilo —
rovnou ho ZRUŠILO:* sdílený store (Redis = nová infra, nebo DB = zápis na
každý login) by dnes řešil poruchu, která ⛔ nemůže nastat, a zaplatil by se
novou součástkou, která umí tiše umřít.

⇒ ⛔ Kód se nemění. Místo toho tahle **kotva**: ozve se ve chvíli, kdy počet
workerů (nebo počet instancí) přibude — tedy přesně tehdy, kdy se dnešní
vědomé rozhodnutí stane vadou.

🪤 AŽ TOHLE SPADNE, ⛔ NEZVYŠUJ ČÍSLO V TESTU. Znamená to, že se nasazení
rozjelo na víc procesů a limity se tím **naředily**. Postup je v docstringu
``middleware/rate_limit.py`` (⭐ doporučeno: ``limit_req`` v nginxu — vynutí
limit PŘED backendem a funguje pro libovolný počet workerů i instancí, ⛔ bez
nové infry).

⛔ Tenhle soubor ⛔ NEPOTŘEBUJE databázi ani běžící app — čte repo.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests import _cesty_repa as cr

_REPO_ROOT = Path(__file__).resolve().parents[2]
_DOCKERFILE = _REPO_ROOT / "docker" / "Dockerfile"
# G-2 (19. 11. 2026): compose čteme z tests/_cesty_repa.py — soukromé repo: produkce
# docker/docker-compose.yml i vzor deploy/docker-compose.example.yml, veřejný export: vzor.
_RATE_LIMIT = _REPO_ROOT / "backend" / "middleware" / "rate_limit.py"


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — tenhle modul nepotřebuje PostgreSQL."""
    yield


def _dockerfile() -> str:
    return _DOCKERFILE.read_text(encoding="utf-8")


def test_backend_se_spousti_s_jednim_workerem():
    """ZMĚŘENO: `--workers 1`. Jiné číslo = limity se naředily."""
    match = re.search(r'"--workers",\s*"(\d+)"', _dockerfile())
    assert match is not None, (
        "V docker/Dockerfile už není explicitní `--workers` — ⛔ uvicorn pak "
        "bere výchozí hodnotu a nikdo neví, kolik procesů běží."
    )
    pocet = int(match.group(1))
    assert pocet == 1, (
        f"Backend se spouští s {pocet} workery. ⛔ `_buckets` v "
        "middleware/rate_limit.py je per proces ⇒ rate limit je až "
        f"{pocet}× volnější, než tvrdí. ⭐ Doplň `limit_req` do nginx.conf "
        "(postup je v docstringu toho modulu), ⛔ neupravuj tenhle test."
    )


def test_neni_druhy_spousteci_mechanismus():
    """`gunicorn` / `WEB_CONCURRENCY` by počet procesů změnily potichu."""
    text = _dockerfile()
    assert "gunicorn" not in text
    assert "WEB_CONCURRENCY" not in text


def test_compose_soubory_v_repu_2026_11_19():
    """Měřidlo pro test níž: vzor všude, v soukromém repu i produkce (⛔ tiché vynechání)."""
    soubory = [p for p, _m in cr.compose_s_mountem()]
    assert cr.COMPOSE_VZOR in soubory
    if cr.SOUKROME_REPO:
        assert cr.COMPOSE_PRODUKCE in soubory


@pytest.mark.parametrize("compose_cesta", [p for p, _m in cr.compose_s_mountem()],
                         ids=lambda p: p.relative_to(cr.KOREN).as_posix())
def test_backend_bezi_v_jedine_instanci(compose_cesta):
    """`container_name` ⇒ ⛔ nejde `docker compose up --scale`; žádné repliky.

    Produkce má `container_name: glucobite` povinně; vzor `deploy/` ho (19. 11. 2026) nemá,
    repliky ⛔ nesmí mít ani on."""
    compose = compose_cesta.read_text(encoding="utf-8")
    if compose_cesta == cr.COMPOSE_PRODUKCE:
        assert "container_name: glucobite" in compose
    assert "replicas" not in compose


def test_omezeni_je_v_kodu_POJMENOVANE():
    """Vědomé rozhodnutí musí být čitelné z kódu, ⛔ ne jen z commitu."""
    src = _RATE_LIMIT.read_text(encoding="utf-8")
    assert "IN-MEMORY, SINGLE-PROCESS" in src
    assert "limit_req" in src  # postup při škálování je popsaný na místě
    assert "test_rate_limit_jeden_worker_2026_09_23" in src  # odkaz na kotvu


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
