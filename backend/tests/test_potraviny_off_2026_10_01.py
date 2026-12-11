"""⭐ POTRAVINY-OFF (1. 10. 2026) — vytěžit líp Open Food Facts a měřit,
co lidé hledají a nenajdou.

Podklad: docs/VYZKUM-DATABAZE-POTRAVIN-2026-10-01.md (kap. 1, 5, doporučení A),
záznam: docs/tester1/zaznamy/POTRAVINY-OFF.md.

1. Hledání: nejdřív `cc=cz`; když je výsledků málo, JEDNO celosvětové
   hledání (`lc=cs`, bez `cc`), dedup podle EAN, CZ první — ⛔ nikdy přes
   limit OFF 10 hledání/min (celý server = 1 IP). Sken EAN je celosvětový.
2. User-Agent z nastavení `GlucoBite/<verze> (<OFF_CONTACT>)` — ⛔ ne
   nedoručitelné `contact@glucobite.local`, ⛔ bez vymyšleného e-mailu.
3. Měření „nenalezeno" — jen agregát (EAN / normalizovaný dotaz, počet,
   první a poslední DEN), ⛔ žádné user_id ani časy; read-only endpoint pro
   správce za `X-API-Key`.

⭐ „Zelený test, který neumí spadnout, netvrdí nic." Proti kódu PŘED
POTRAVINY-OFF (ověřeno 1. 10. 2026 v kopii s původní službou, routerem a
config.py): **18 z 22 padá** (chybí druhé hledání / `user_agent()` / měření /
endpoint), 4 pojistky procházejí i předtím — `test_sken_je_celosvetovy_bez_cc`,
`test_hledani_dost_cz_vysledku_druhe_nevola`, `test_hledani_po_chybe_cz_nezkousi_svet`,
`test_hledani_plny_limit_off_nevola` (hlídají, že oprava nerozbila staré chování).

Statické (bez DB, falešné OFF i DB):
    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \
        tests/test_potraviny_off_2026_10_01.py
"""
from __future__ import annotations

import json
import os
import time

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import httpx  # noqa: E402
import pytest  # noqa: E402

from build_info import BACKEND_VERSION  # noqa: E402
from config import settings  # noqa: E402
from services import food_lookup_service as fls  # noqa: E402

# Skutečný klient pro volání naší ASGI appky — `fls.httpx` je TENTÝŽ modul,
# takže monkeypatch `fls.httpx.AsyncClient` by jinak přepsal i tenhle.
_PravyKlient = httpx.AsyncClient

# Platné EAN-13 (správná kontrolní číslice)
EAN_A = "8594001234561"
EAN_B = "4056489641018"
EAN_C = "3017624010701"


# ═══════════════════════════════════════════════════════════════════════════
# Falešná DB a falešné OFF
# ═══════════════════════════════════════════════════════════════════════════

class _Vysledek:
    def scalars(self):
        return self

    def all(self):
        return []

    def scalar(self):
        return None


class _FakeDB:
    """Prázdná cache `public_foods`; zápisy jen sbírá."""

    def __init__(self):
        self.pridano: list = []

    async def execute(self, *a, **k):
        return _Vysledek()

    def add(self, o):
        self.pridano.append(o)

    async def commit(self):
        pass


class _Odp:
    def __init__(self, status_code: int, body):
        self.status_code = status_code
        self._body = body

    def json(self):
        if self._body is None:
            raise ValueError("bez JSON")
        return self._body


def _produkt(kod: str | None, jmeno: str, sach: float = 10.0) -> dict:
    return {"code": kod, "product_name": jmeno, "completeness": 0.9,
            "nutriments": {"carbohydrates_100g": sach}}


def _off(volani: list, *, cz=(), svet=(), status_cz=200, status_svet=200,
         sken: dict | None = None):
    """Falešný `httpx.AsyncClient`: rozliší hledání CZ (`cc=cz`) a celosvětové."""

    class _K:
        def __init__(self, *a, **k):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get(self, url, params=None, headers=None):
            volani.append({"url": url, "params": dict(params or {}),
                           "headers": dict(headers or {})})
            if "search.pl" in url:
                if (params or {}).get("cc") == "cz":
                    return _Odp(status_cz, {"products": list(cz)})
                return _Odp(status_svet, {"products": list(svet)})
            if "/api/v2/product/" in url:
                odp = (sken or {}).get(url.rsplit("/", 1)[-1].removesuffix(".json"))
                if odp is None:
                    return _Odp(404, {"status": 0, "status_verbose": "product not found"})
                return odp
            return _Odp(404, {})

    return _K


@pytest.fixture(autouse=True)
def _cisty_stav(monkeypatch, tmp_path):
    """Každý test: prázdné minutové okno, prázdné měření v dočasném souboru."""
    # `raising=False` / `getattr`: ať proti kódu PŘED opravou padá každý
    # test na svém tvrzení, ⛔ ne všechny najednou na fixtuře.
    monkeypatch.setattr(fls, "_off_search_times", [])
    # U7-1 (15. 10. 2026): i okno omezovače skenu (12/min) prázdné.
    monkeypatch.setattr(fls, "_off_product_times", [], raising=False)
    monkeypatch.setattr(fls, "_nenalezeno_cesta",
                        lambda: tmp_path / "food_not_found.json", raising=False)
    _reset = getattr(fls, "_nenalezeno_reset", lambda: None)
    _reset()
    if "off_contact" in type(settings).model_fields:
        monkeypatch.setattr(settings, "off_contact", "")
        monkeypatch.setattr(settings, "off_user_agent", "")
    yield
    _reset()


def _hledani(volani):
    return [v for v in volani if "search.pl" in v["url"]]


# ═══════════════════════════════════════════════════════════════════════════
# 1. Hledání bez zbytečného filtru země
# ═══════════════════════════════════════════════════════════════════════════

async def test_hledani_doplni_celosvetove_kdyz_cz_nic_nenajde(monkeypatch):
    """⭐ Výrobek z Lidlu má v OFF jen zemi DE. Dřív: jediné hledání `cc=cz`
    ⇒ 0 výsledků. Po opravě: druhé hledání bez `cc` ho najde."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(
        volani, cz=[], svet=[_produkt(EAN_B, "Milbona jogurt bílý", 4.0)]))

    out, stav = await fls.search_foods_detail(_FakeDB(), "milbona jogurt", limit=20)

    assert [r["barcode"] for r in out["results"]] == [EAN_B]
    assert stav == "odpovedel"
    h = _hledani(volani)
    assert len(h) == 2
    assert h[0]["params"].get("cc") == "cz" and h[0]["params"]["lc"] == "cs"
    assert "cc" not in h[1]["params"] and h[1]["params"]["lc"] == "cs"
    # Zdroj a confidence beze změny (⛔ nic nového do výpočtu dávky).
    r = out["results"][0]
    assert r["source"] == "off" and r["confidence"] in ("B", "C")
    assert r["carbs_per_100g"] == 4.0


async def test_hledani_dedup_podle_ean_a_cz_prvni(monkeypatch):
    """⭐ CZ vrátí A, svět vrátí A (jiný název — jiný jazyk) + B.
    A jednou a na místě CZ výsledku (s CZ názvem), B za ním."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(
        volani,
        cz=[_produkt(EAN_A, "Jogurt bílý", 5.0)],
        svet=[_produkt(EAN_A, "Joghurt natur", 5.0), _produkt(EAN_B, "Joghurt Milbona", 4.0)]))

    out = await fls.search_foods(_FakeDB(), "jogurt", limit=20)

    kody = [r["barcode"] for r in out["results"]]
    assert kody == [EAN_A, EAN_B], kody
    assert out["results"][0]["name"] == "Jogurt bílý"
    assert out["total"] == 2
    assert out["sources"] == ["off"]


async def test_hledani_dost_cz_vysledku_druhe_nevola(monkeypatch):
    """Pojistka: CZ dal dost výsledků ⇒ ⛔ žádné druhé hledání (šetří limit)."""
    volani: list = []
    dost = getattr(fls, "_OFF_SVET_KDYZ_MENE_NEZ", 5)
    cz = [_produkt(f"859400123456{i}", f"Rohlík {i}") for i in range(dost)]
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, cz=cz, svet=[_produkt(EAN_B, "x")]))

    out = await fls.search_foods(_FakeDB(), "rohlík", limit=20)

    assert len(_hledani(volani)) == 1
    assert len(out["results"]) == dost


async def test_hledani_po_chybe_cz_nezkousi_svet(monkeypatch):
    """Pojistka: OFF vrátil 503/429 ⇒ zpomalit, ⛔ ne přidat druhé volání."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(
        volani, status_cz=503, svet=[_produkt(EAN_B, "x")]))

    out = await fls.search_foods(_FakeDB(), "rohlík", limit=20)

    assert len(_hledani(volani)) == 1
    assert out["results"] == []
    if hasattr(fls, "search_foods_detail"):
        fls._off_search_times.clear()
        _, stav = await fls.search_foods_detail(_FakeDB(), "rohlík", limit=20)
        assert stav == "chyba"


async def test_druhe_hledani_neprecerpa_limit_raději_jen_jedno(monkeypatch):
    """⭐ V okně už je 6 hledání ⇒ CZ projde (7.), celosvětové ⛔ ne
    (7 + 1 + rezerva 4 > 10). Dřív `_can_search_off_svet` neexistoval."""
    now = time.monotonic()
    monkeypatch.setattr(fls, "_off_search_times", [now] * 6)
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(
        volani, cz=[], svet=[_produkt(EAN_B, "x")]))

    out, stav = await fls.search_foods_detail(_FakeDB(), "rohlík", limit=20)

    assert len(_hledani(volani)) == 1
    assert _hledani(volani)[0]["params"].get("cc") == "cz"
    assert len(fls._off_search_times) == 7
    assert out["results"] == [] and stav == "odpovedel"


async def test_davka_hledani_nikdy_pres_10_za_minutu(monkeypatch):
    """⭐ 15 hledání po sobě, CZ nic nenajde ⇒ do OFF ⛔ nikdy víc než 10
    volání za minutu; doplněk se vzdá dřív než první hledání."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, cz=[], svet=[]))

    stavy = []
    for i in range(15):
        _, stav = await fls.search_foods_detail(_FakeDB(), f"dotaz {i}", limit=20)
        stavy.append(stav)

    h = _hledani(volani)
    assert len(h) == fls._OFF_SEARCH_MAX_PER_MIN == 10
    cz = [v for v in h if v["params"].get("cc") == "cz"]
    svet = [v for v in h if "cc" not in v["params"]]
    # Rezerva: aspoň 4 PRVNÍ hledání přijdou na řadu i po vyčerpání doplňků.
    assert len(cz) >= fls._OFF_SVET_REZERVA + len(svet)
    assert len(svet) >= 1
    assert stavy.count("limit") == 15 - len(cz)


async def test_hledani_plny_limit_off_nevola(monkeypatch):
    now = time.monotonic()
    monkeypatch.setattr(fls, "_off_search_times", [now] * 10)
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, cz=[_produkt(EAN_A, "x")]))
    out = await fls.search_foods(_FakeDB(), "rohlík", limit=20)
    assert volani == [] and out["results"] == []
    if hasattr(fls, "search_foods_detail"):
        _, stav = await fls.search_foods_detail(_FakeDB(), "rohlík", limit=20)
        assert stav == "limit"


async def test_sken_je_celosvetovy_bez_cc(monkeypatch):
    """Ověření (bez změny): sken jde na `world.` `/api/v2/product/{ean}` ⛔ bez `cc`."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, sken={
        EAN_B: _Odp(200, {"status": 1, "product": _produkt(EAN_B, "Milbona", 4.0)})}))

    r = await fls.lookup_barcode(_FakeDB(), EAN_B)

    assert r["barcode"] == EAN_B and r["source"] == "off"
    assert volani[0]["url"] == f"https://world.openfoodfacts.org/api/v2/product/{EAN_B}.json"
    assert "cc" not in volani[0]["params"]


async def test_sken_404_je_nenalezeno_503_je_off_neodpovedel(monkeypatch):
    """⭐ OFF vrací u neznámého EAN 404 + status 0 ⇒ „nenalezeno";
    503/timeout ⇒ „off_neodpovedel" (nesmí se počítat jako chybějící výrobek)."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, sken={
        EAN_C: _Odp(503, None)}))
    r1, s1 = await fls.lookup_barcode_detail(_FakeDB(), EAN_A)
    r2, s2 = await fls.lookup_barcode_detail(_FakeDB(), EAN_C)
    assert (r1, s1) == (None, "nenalezeno")
    assert (r2, s2) == (None, "off_neodpovedel")
    # Starý vstup `lookup_barcode` vrací pořád jen dict | None.
    assert await fls.lookup_barcode(_FakeDB(), EAN_A) is None


# ═══════════════════════════════════════════════════════════════════════════
# 2. User-Agent
# ═══════════════════════════════════════════════════════════════════════════

def test_user_agent_vychozi_bez_vymysleneho_emailu():
    """⭐ Dřív natvrdo `contact@glucobite.local` (nedoručitelné) + „DM1"."""
    ua = fls.user_agent()
    assert ua == f"GlucoBite/{BACKEND_VERSION} (contact not configured)"
    assert "@" not in ua and "glucobite.local" not in ua and "DM1" not in ua


def test_user_agent_z_nastaveni(monkeypatch):
    """⭐ OFF_CONTACT ⇒ `AppName/Version (ContactEmail)`; OFF_USER_AGENT přebije."""
    monkeypatch.setattr(settings, "off_contact", "provoz@example.org")
    assert fls.user_agent() == f"GlucoBite/{BACKEND_VERSION} (provoz@example.org)"
    monkeypatch.setattr(settings, "off_user_agent", "GlucoBite/9.9 (x@example.org)")
    assert fls.user_agent() == "GlucoBite/9.9 (x@example.org)"


def test_user_agent_neproleze_cr_lf_ani_ne_latin1(monkeypatch):
    monkeypatch.setattr(settings, "off_contact", "a@example.org\r\nX-Evil: 1")
    assert "\r" not in fls.user_agent() and "\n" not in fls.user_agent()
    monkeypatch.setattr(settings, "off_contact", "kontakt 🍞")
    assert fls.user_agent().endswith("(contact not configured)")


async def test_user_agent_jde_do_skenu_i_hledani(monkeypatch):
    """⭐ Hlavička v SKUTEČNÉM požadavku je ta z nastavení (sken i hledání)."""
    monkeypatch.setattr(settings, "off_contact", "provoz@example.org")
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, cz=[], svet=[]))
    await fls.lookup_barcode_detail(_FakeDB(), EAN_A)
    await fls.search_foods_detail(_FakeDB(), "rohlík", limit=5)
    ocekavany = f"GlucoBite/{BACKEND_VERSION} (provoz@example.org)"
    assert volani and all(v["headers"]["User-Agent"] == ocekavany for v in volani)


def test_config_ma_off_promenne_s_prazdnym_vychozim():
    from config import Settings
    pole = Settings.model_fields
    assert pole["off_contact"].default == "" and pole["off_user_agent"].default == ""


# ═══════════════════════════════════════════════════════════════════════════
# 3. Měření „nenalezeno"
# ═══════════════════════════════════════════════════════════════════════════

def test_ean_platny_a_normalizace_dotazu():
    assert fls.ean_platny(EAN_A) == EAN_A
    assert fls.ean_platny("8594001234560") is None  # špatná kontrolní číslice
    assert fls.ean_platny("12345") is None and fls.ean_platny("abc") is None
    assert fls.normalizuj_dotaz("  Rohlík   TUKOVÝ ") == "rohlík tukový"
    assert fls.normalizuj_dotaz("jan.novak@example.org") is None  # e-mail
    assert fls.normalizuj_dotaz("777 123 456") is None          # telefon
    assert fls.normalizuj_dotaz("8594001234561") is None        # EAN do hledání ne
    assert fls.normalizuj_dotaz("jogurt 2x150 g") == "jogurt 2x150 g"
    assert len(fls.normalizuj_dotaz("a" * 200)) == fls._NENALEZENO_DOTAZ_MAX


def test_mereni_jen_agregat_bez_uzivatele(tmp_path):
    """⭐ Sken a hledání bez výsledku ⇒ EAN / dotaz, počet, první a poslední
    DEN. Soubor ⛔ neobsahuje nic jiného (žádné user_id, čas, IP)."""
    fls.zaznamenej_sken(EAN_A, "nenalezeno")
    fls.zaznamenej_sken(EAN_A, "off_neodpovedel")
    fls.zaznamenej_sken(EAN_B, "off")           # nalezeno ⇒ jen do celku
    fls.zaznamenej_sken("12345", "nenalezeno")  # neplatný EAN ⇒ jen do celku
    fls.zaznamenej_hledani("  Rohlík   Tukový ", 0, "odpovedel")
    fls.zaznamenej_hledani("rohlík tukový", 0, "limit")
    fls.zaznamenej_hledani("chleba", 3, "odpovedel")  # něco našel ⇒ jen do celku
    fls.zaznamenej_hledani("jan.novak@example.org", 0, "odpovedel")

    p = fls.nenalezeno_prehled(top=10)
    assert p["celkem"] == {"sken": 4, "hledani": 4}
    assert [x["ean"] for x in p["sken"]] == [EAN_A]
    s = p["sken"][0]
    assert s["pocet"] == 2 and s["off_neodpovedel"] == 1 and s["pocet_off_odpovedel"] == 1
    assert [x["dotaz"] for x in p["hledani"]] == ["rohlík tukový"]
    assert p["hledani"][0]["pocet"] == 2 and p["hledani"][0]["off_neodpovedel"] == 1

    assert fls.nenalezeno_zapis(vynutit=True) is True
    data = json.loads((tmp_path / fls.NENALEZENO_SOUBOR).read_text(encoding="utf-8"))
    assert set(data) == {"verze", "od", "celkem", "sken", "hledani"}
    for druh in ("sken", "hledani"):
        for polozka in data[druh].values():
            assert set(polozka) == {"pocet", "off_neodpovedel", "prvni", "posledni"}
            assert len(polozka["prvni"]) == 10 and "T" not in polozka["posledni"]
    text = json.dumps(data)
    assert "user" not in text and "seznam" not in text and '"12345"' not in text


def test_mereni_prezije_restart_a_soubor_se_cisti(tmp_path):
    """⭐ Zápis ⇒ „restart" (reset paměti) ⇒ načtení. Podvržené položky
    v souboru (ne-EAN, e-mail, cizí pole) se při načtení zahodí."""
    fls.zaznamenej_sken(EAN_A, "nenalezeno")
    fls.zaznamenej_hledani("knedlík", 0, "odpovedel")
    fls.nenalezeno_zapis(vynutit=True)

    cesta = tmp_path / fls.NENALEZENO_SOUBOR
    data = json.loads(cesta.read_text(encoding="utf-8"))
    data["sken"]["12345"] = {"pocet": 99, "off_neodpovedel": 0, "prvni": "x", "posledni": "x"}
    data["hledani"]["a@example.com"] = {"pocet": 99, "off_neodpovedel": 0, "prvni": "x", "posledni": "x"}
    data["hledani"]["knedlík"]["user_id"] = 7
    cesta.write_text(json.dumps(data), encoding="utf-8")

    fls._nenalezeno_reset()
    p = fls.nenalezeno_prehled()
    assert [x["ean"] for x in p["sken"]] == [EAN_A]
    assert [x["dotaz"] for x in p["hledani"]] == ["knedlík"]
    assert "user_id" not in p["hledani"][0]
    assert p["celkem"] == {"sken": 1, "hledani": 1}


def test_mereni_ma_strop_vypadne_nejslabsi(monkeypatch):
    """⭐ Strop velikosti: nová položka vytlačí tu s nejmenším počtem."""
    monkeypatch.setattr(fls, "_NENALEZENO_STROP", 3)
    for _ in range(3):
        fls.zaznamenej_hledani("silný dotaz", 0, "odpovedel")
    fls.zaznamenej_hledani("slabý jedna", 0, "odpovedel")
    fls.zaznamenej_hledani("slabý dva", 0, "odpovedel")
    fls.zaznamenej_hledani("nový", 0, "odpovedel")
    dotazy = [x["dotaz"] for x in fls.nenalezeno_prehled()["hledani"]]
    assert len(dotazy) == 3
    assert dotazy[0] == "silný dotaz" and "nový" in dotazy


def test_mereni_nikdy_nevyhodi(monkeypatch):
    """Rozbité úložiště ⛔ nesmí shodit sken ani hledání."""
    def _boom():
        raise OSError("disk")
    monkeypatch.setattr(fls, "_nenalezeno_cesta", _boom)
    fls._nenalezeno_reset()
    fls.zaznamenej_sken(EAN_A, "nenalezeno")
    fls.zaznamenej_hledani("rohlík", 0, "odpovedel")
    assert fls.nenalezeno_zapis(vynutit=True) is False


# ── router: měření + read-only endpoint za X-API-Key ───────────────────────

@pytest.fixture
def _app(monkeypatch):
    from fastapi import FastAPI

    from database import get_db
    from routers import foods

    app = FastAPI()
    app.include_router(foods.router, prefix="/api/v1")

    async def _db():
        yield _FakeDB()

    app.dependency_overrides[get_db] = _db
    monkeypatch.delenv("USDA_API_KEY", raising=False)
    monkeypatch.setattr(settings, "status_api_key", "klic-pro-test-ops-123")
    return app


def _klient(app):
    return _PravyKlient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def test_router_zaznamena_sken_a_hledani_a_endpoint_vrati_top(_app, monkeypatch):
    """⭐ Sken 404 + hledání s 0 výsledky ⇒ v přehledu pro správce."""
    volani: list = []
    monkeypatch.setattr(fls.httpx, "AsyncClient", _off(volani, cz=[], svet=[]))
    async with _klient(_app) as c:
        assert (await c.get(f"/api/v1/foods/barcode/{EAN_A}")).status_code == 404
        assert (await c.get(f"/api/v1/foods/barcode/{EAN_A}")).status_code == 404
        r = await c.get("/api/v1/foods/search", params={"q": "Knedlík Houskový"})
        assert r.status_code == 200 and r.json()["results"] == []

        ops = await c.get("/api/v1/foods/ops/not-found",
                          headers={"X-API-Key": "klic-pro-test-ops-123"})
    assert ops.status_code == 200, ops.text
    p = ops.json()
    assert p["sken"][0]["ean"] == EAN_A and p["sken"][0]["pocet"] == 2
    assert p["hledani"][0]["dotaz"] == "knedlík houskový"
    assert p["celkem"] == {"sken": 2, "hledani": 1}


async def test_endpoint_fail_closed_401(_app, monkeypatch):
    """⭐ Bez klíče / se špatným / s ne-ASCII / když klíč není nastaven ⇒ 401."""
    async with _klient(_app) as c:
        assert (await c.get("/api/v1/foods/ops/not-found")).status_code == 401
        assert (await c.get("/api/v1/foods/ops/not-found",
                            headers={"X-API-Key": "spatny"})).status_code == 401
        assert (await c.get("/api/v1/foods/ops/not-found",
                            headers={"X-API-Key": "klíč".encode("utf-8")})).status_code == 401
        monkeypatch.setattr(settings, "status_api_key", "")
        assert (await c.get("/api/v1/foods/ops/not-found",
                            headers={"X-API-Key": ""})).status_code == 401


async def test_ops_cesta_neni_zastinena_food_id(_app):
    """`/ops/not-found` ⛔ nesmí skončit v `/{food_id}` (422 int_parsing)."""
    async with _klient(_app) as c:
        r = await c.get("/api/v1/foods/ops/not-found")
    assert r.status_code == 401 and "int_parsing" not in r.text
