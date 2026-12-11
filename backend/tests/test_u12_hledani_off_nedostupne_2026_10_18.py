"""U12 / B3 (zkušebna U11-B, 18. 10. 2026): hledání potravin, když Open Food
Facts neodpoví.

Dřív: ``off.search_timeout`` ⇒ ``GET /api/v1/foods/search`` 200 + prázdný
seznam ⇒ appka „Žádné výsledky pro …" (DK11: chybějící ≠ 0).

Teď: status 200 a tvar beze změny, jen ADITIVNĚ ``"source_unavailable": true``
a ``"reason": "off_unavailable"``, když OFF selhal (timeout / 429 / 5xx).
Bez selhání se tvar ⛔ nemění (starší APK, test tvaru BLS).

„Dnes padá" (HEAD 40c352e2): testy 1 a 2 (klíče chybí); 3 a 4 jsou
pojistky (projdou i dnes).

Bez DB (falešná session) — jde pustit i lokálně:
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \\
        tests/test_u12_hledani_off_nedostupne_2026_10_18.py
"""
from __future__ import annotations

import os

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

from routers import foods as foods_router  # noqa: E402
from services import food_lookup_service as fls  # noqa: E402


class _Vysledek:
    def scalars(self):
        return self

    def all(self):
        return []


class _FakeDB:
    """Prázdný lokální katalog `public_foods`."""

    async def execute(self, *a, **k):
        return _Vysledek()

    def add(self, o):
        pass

    async def commit(self):
        pass


class _Odp:
    def __init__(self, status_code, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def _off(*, chyba=None, status=200, produkty=()):
    class _K:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            if chyba is not None:
                raise chyba
            return _Odp(status, {"products": list(produkty)})

    return _K


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch):
    monkeypatch.setattr(fls, "_off_search_times", [])
    monkeypatch.delenv("USDA_API_KEY", raising=False)
    monkeypatch.setattr(foods_router, "zaznamenej_hledani", lambda *a, **k: None)


async def _hledej(q="rohlík"):
    return await foods_router.search_food(q=q, limit=20, db=_FakeDB())


async def test_off_timeout_hlasi_nedostupny_zdroj_2026_10_18(monkeypatch):
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(chyba=httpx.ReadTimeout("pomalý OFF")))
    out = await _hledej()
    assert out["results"] == [] and out["total"] == 0
    assert out["source_unavailable"] is True
    assert out["reason"] == "off_unavailable"
    assert {"results", "total", "sources"} <= set(out)


async def test_off_503_hlasi_nedostupny_zdroj_2026_10_18(monkeypatch):
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(status=503))
    out = await _hledej()
    assert out["source_unavailable"] is True and out["reason"] == "off_unavailable"


async def test_off_odpovedel_prazdne_tvar_beze_zmeny_2026_10_18(monkeypatch):
    """Pojistka: OFF odpověděl a nic nenašel = opravdu „nic" ⇒ ⛔ nový klíč."""
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(produkty=[]))
    out = await _hledej()
    assert set(out) == {"results", "total", "sources"}


async def test_vlastni_omezovac_hlasi_duvod_2026_10_18(monkeypatch):
    """⭐ U14 / B3 (18. 10. 2026): dřív pojistka „omezovač klíč nepřidává"
    (tehdy ❔ otázka pro majitele). Majitel 18. 10. rozhodl „bez ptaní" ⇒
    omezovač 10/min hlásí stejně aditivně ``source_unavailable`` +
    ``reason: "off_rate_limited"``. Dnes (HEAD 11bd9467) padá — klíče chybí.
    Podrobnější testy: ``test_u14_backend_zbytky_2026_10_18.py``."""
    monkeypatch.setattr(fls, "_can_search_off", lambda: False)
    out = await _hledej()
    assert set(out) == {"results", "total", "sources", "source_unavailable", "reason"}
    assert out["source_unavailable"] is True and out["reason"] == "off_rate_limited"
