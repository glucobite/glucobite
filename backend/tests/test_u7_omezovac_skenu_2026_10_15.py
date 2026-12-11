"""⭐ U7-1 (15. 10. 2026) — vlastní omezovač Open Food Facts i pro SKEN EAN.

OFF povoluje 15 čtení produktu (`/api/v2/product`) za minutu z jedné IP a
celý server je pro OFF jedna IP ⇒ ve špičce hrozil ban IP. Hledání omezovač
mělo (10/min), sken ne.

Rozhodnutí majitele 15. 10. 2026: když je limit vyčerpaný, server **hned
odpoví 503** (`off_rate_limited`), ⛔ nikdy 404 / „nenalezeno" a ⛔ nepočítá
se do statistiky nenalezených (`nenalezeno_prehled` / `food_not_found.json`).
Mobil při 503 ukáže „Databáze výrobků je teď přetížená. Zkuste to prosím za
minutu, nebo zadejte hodnoty ručně." a nabídne ruční zadání.

Proti kódu PŘED U7-1 (ověřeno 15. 10. 2026 bez zápisu do gitu: `git archive
HEAD backend mobile/lib` do scratchpadu + tenhle soubor): **padá 6 z 6** —
13. sken šel do OFF a skončil 404, omezovač, kód chyby ani kontrakt mobilu
neexistují (`test_okno_se_po_minute_uvolni` a `test_nalez_v_cache_omezovac_neresi`
padají na chybějícím `_OFF_PRODUCT_MAX_PER_MIN`; po opravě hlídají, že se okno
uvolní a že cache omezovač neblokuje). Po opravě 6 / 6 prochází.

Bez DB (falešná DB i falešné OFF):
    cd backend && .venv\\Scripts\\python.exe -m pytest --noconftest -q \
        tests/test_u7_omezovac_skenu_2026_10_15.py
"""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

from services import food_lookup_service as fls  # noqa: E402

REPO = Path(__file__).resolve().parents[2]
MOBIL_KLIENT = REPO / "mobile" / "lib" / "data" / "remote" / "food_api_client.dart"
MOBIL_SKENER = (REPO / "mobile" / "lib" / "presentation" / "pages" / "food"
                / "barcode_scanner_page.dart")
MAIN = REPO / "backend" / "main.py"

_PravyKlient = httpx.AsyncClient

EAN_A = "8594001234561"
EAN_B = "4056489641018"


class _Vysledek:
    def __init__(self, radek=None):
        self._radek = radek

    def scalars(self):
        return self

    def all(self):
        return []

    def scalar(self):
        return self._radek


class _FakeDB:
    def __init__(self, radek=None):
        self._radek = radek

    async def execute(self, *a, **k):
        return _Vysledek(self._radek)

    def add(self, o):
        pass

    async def commit(self):
        pass


class _Odp:
    def __init__(self, status_code: int, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        return self._body


def _off(volani: list):
    """Falešný OFF: každý sken = 404 „product not found"."""

    class _K:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            volani.append(url)
            return _Odp(404, {"status": 0, "status_verbose": "product not found"})

    return _K


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch, tmp_path):
    monkeypatch.setattr(fls, "_off_product_times", [], raising=False)
    monkeypatch.setattr(fls, "_off_search_times", [])
    monkeypatch.setattr(fls, "_nenalezeno_cesta", lambda: tmp_path / "food_not_found.json")
    fls._nenalezeno_reset()
    yield
    fls._nenalezeno_reset()


@pytest.fixture
def _app(monkeypatch):
    """Aplikace se STEJNÝM globálním handlerem HTTPException jako `main.py`
    (tvar po drátě), bez DB."""
    from fastapi import FastAPI, HTTPException

    import main
    from database import get_db
    from routers import foods

    app = FastAPI()
    app.add_exception_handler(HTTPException, main.http_exception_handler)
    app.include_router(foods.router, prefix="/api/v1")

    async def _db():
        yield _FakeDB()

    app.dependency_overrides[get_db] = _db
    return app


def _klient(app):
    return _PravyKlient(transport=httpx.ASGITransport(app=app), base_url="http://t")


# ═══════════════════════════════════════════════════════════════════════════
# Služba
# ═══════════════════════════════════════════════════════════════════════════

def test_limit_skenu_je_pod_limitem_off_2026_10_15():
    """Limit OFF je 15 čtení/min/IP ⇒ náš strop musí být pod ním."""
    assert 0 < fls._OFF_PRODUCT_MAX_PER_MIN < 15
    assert fls.OFF_RATE_LIMITED == "off_rate_limited"


async def test_plne_okno_off_nevola_vrati_limit_2026_10_15(monkeypatch):
    """⭐ Po `_OFF_PRODUCT_MAX_PER_MIN` voláních za minutu ⛔ další do OFF nejde."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani))
    for _ in range(fls._OFF_PRODUCT_MAX_PER_MIN):
        _, stav = await fls.lookup_barcode_detail(_FakeDB(), EAN_A)
        assert stav == "nenalezeno"
    assert len(volani) == fls._OFF_PRODUCT_MAX_PER_MIN

    vysledek, stav = await fls.lookup_barcode_detail(_FakeDB(), EAN_B)
    assert (vysledek, stav) == (None, "limit")
    assert len(volani) == fls._OFF_PRODUCT_MAX_PER_MIN, "13. sken ⛔ nesmí jít do OFF"


async def test_okno_se_po_minute_uvolni_2026_10_15(monkeypatch):
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani))
    stare = time.monotonic() - 61
    monkeypatch.setattr(fls, "_off_product_times", [stare] * fls._OFF_PRODUCT_MAX_PER_MIN)
    _, stav = await fls.lookup_barcode_detail(_FakeDB(), EAN_A)
    assert stav == "nenalezeno" and len(volani) == 1


async def test_nalez_v_cache_omezovac_neresi_2026_10_15(monkeypatch):
    """Pojistka: čerstvý řádek z `public_foods` se vrátí i při plném okně
    (OFF se nevolá, není co omezovat)."""
    from datetime import datetime, timezone

    from models.public_food import PublicFood

    radek = PublicFood(id=1, barcode=EAN_A, name="Rohlík", source="off", source_id=EAN_A,
                       confidence="C", carbs_per_100g=55.0,
                       last_fetched_at=datetime.now(timezone.utc))
    monkeypatch.setattr(fls, "_off_product_times",
                        [time.monotonic()] * fls._OFF_PRODUCT_MAX_PER_MIN, raising=False)
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani))
    vysledek, stav = await fls.lookup_barcode_detail(_FakeDB(radek), EAN_A)
    assert stav == "cache" and vysledek["barcode"] == EAN_A and volani == []


# ═══════════════════════════════════════════════════════════════════════════
# Router — tvar PO DRÁTĚ + měření „nenalezeno"
# ═══════════════════════════════════════════════════════════════════════════

async def test_router_plne_okno_503_ne_404_a_nepocita_se_2026_10_15(_app, monkeypatch):
    """⭐⭐ Rozhodnutí majitele: plné okno ⇒ HNED 503 `off_rate_limited`,
    ⛔ ne 404, a ⛔ nic do `food_not_found` (ani do jmenovatele)."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani))
    monkeypatch.setattr(fls, "_off_product_times",
                        [time.monotonic()] * fls._OFF_PRODUCT_MAX_PER_MIN, raising=False)

    async with _klient(_app) as c:
        r = await c.get(f"/api/v1/foods/barcode/{EAN_A}")

    assert r.status_code == 503, r.text
    telo = r.json()
    assert telo["error"] == "off_rate_limited"
    assert telo["status_code"] == 503
    assert telo["retry_after_s"] == 60
    assert "přetížená" in telo["message"] and "ručně" in telo["message"]
    assert volani == [], "OFF se ⛔ nesmí zavolat"

    p = fls.nenalezeno_prehled()
    assert p["sken"] == [], "omezený sken ⛔ není nenalezeno"
    assert p["celkem"]["sken"] == 0


def test_kontrakt_kod_chyby_backend_i_mobil_2026_10_15():
    """⭐⭐ JEDEN test, který čte OBĚ strany (gotcha „tvar chyby po drátě").

    Backend: router vyhodí dict s `error` = `OFF_RATE_LIMITED` a globální
    handler `main.py` ho rozbalí (klíč `error`, ⛔ `detail` neexistuje).
    Mobil: stejný řetězec, čte `data['error']` při 503 a skener z toho
    udělá vlastní větu (ne „nenalezeno")."""
    routers_foods = (REPO / "backend" / "routers" / "foods.py").read_text(encoding="utf-8")
    assert re.search(r'"error":\s*OFF_RATE_LIMITED', routers_foods)
    assert "status_code=503" in routers_foods
    main_src = MAIN.read_text(encoding="utf-8")
    assert 'content = {**detail, "status_code": exc.status_code}' in main_src

    klient = MOBIL_KLIENT.read_text(encoding="utf-8")
    m = re.search(r"const String kKodPretizeniDatabazeVyrobku = '([^']+)';", klient)
    assert m and m.group(1) == fls.OFF_RATE_LIMITED
    assert "statusCode != 503" in klient
    # U7-1b: porovnání přes `_jeKodPretizeni` (bere i `off_unavailable`).
    assert "_jeKodPretizeni(data['error'])" in klient
    assert "kod == kKodPretizeniDatabazeVyrobku" in klient

    skener = MOBIL_SKENER.read_text(encoding="utf-8")
    assert "jePretizeniDatabazeVyrobku(e)" in skener
    assert "l10n.barcodeDatabaseBusy" in skener


# ═══════════════════════════════════════════════════════════════════════════
# U7-1b (majitel 15. 10. 2026: „jednoznačně to doplň") — OFF SÁM neodpověděl
# ═══════════════════════════════════════════════════════════════════════════
# Proti kódu před U7-1b (commit f57185aa) padají oba testy: OFF 429 / timeout
# a výrobek není v cache ⇒ router vracel 404 „nenalezeno" (DK11: neověřeno ≠
# neexistuje) a kód `off_unavailable` ani mobil neznal.

def _off_chyba(volani: list, *, timeout: bool = False):
    """Falešný OFF, který sám neodpoví: 429 (přetížený) nebo timeout."""

    class _K:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            volani.append(url)
            if timeout:
                raise httpx.ReadTimeout("OFF neodpověděl")
            return _Odp(429, {})

    return _K


@pytest.mark.parametrize("timeout", [False, True])
async def test_router_off_sam_neodpovedel_503_ne_404_2026_10_15(_app, monkeypatch, timeout):
    """OFF 429 / timeout a výrobek nemáme ⇒ 503 `off_unavailable`, ⛔ ne 404.
    Do měření se počítá jako dosud (`off_neodpovedel`, v dohledu šedě)."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off_chyba(volani, timeout=timeout))

    async with _klient(_app) as c:
        r = await c.get(f"/api/v1/foods/barcode/{EAN_A}")

    assert r.status_code == 503, r.text
    telo = r.json()
    assert telo["error"] == fls.OFF_UNAVAILABLE == "off_unavailable"
    assert telo["status_code"] == 503
    assert "přetížená" in telo["message"] and "ručně" in telo["message"]
    assert len(volani) == 1

    p = fls.nenalezeno_prehled()
    assert p["celkem"]["sken"] == 1
    assert p["sken"] and p["sken"][0]["off_neodpovedel"] == 1


def test_kontrakt_off_unavailable_backend_i_mobil_2026_10_15():
    """⭐⭐ Obě strany: router vyhodí `OFF_UNAVAILABLE`, mobil zná stejný kód
    a `jePretizeniDatabazeVyrobku` ho bere jako přetížení (ne „nenalezeno")."""
    routers_foods = (REPO / "backend" / "routers" / "foods.py").read_text(encoding="utf-8")
    assert re.search(r'"error":\s*OFF_UNAVAILABLE', routers_foods)
    klient = MOBIL_KLIENT.read_text(encoding="utf-8")
    m = re.search(r"const String kKodNedostupnostiDatabazeVyrobku = '([^']+)';", klient)
    assert m and m.group(1) == fls.OFF_UNAVAILABLE
    assert "kod == kKodNedostupnostiDatabazeVyrobku" in klient
