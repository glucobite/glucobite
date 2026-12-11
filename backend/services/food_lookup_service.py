"""
M304c: Food lookup service — OFF + USDA proxy with local cache.

Open Food Facts API V2: https://wiki.openfoodfacts.org/API
USDA FoodData Central: https://fdc.nal.usda.gov/api-guide.html

Rate limits (OFF dokumentace, ověřeno 1. 10. 2026):
- OFF: 10 hledání/min/IP (`/cgi/search.pl`), 15 čtení produktu/min/IP;
  povinný vlastní User-Agent `AppName/Version (ContactEmail)`.
- USDA: 1000 req/hour with API key

⭐ POTRAVINY-OFF (1. 10. 2026):
- hledání: nejdřív `cc=cz`; když je výsledků málo, JEDNO doplňkové
  celosvětové hledání (`lc=cs`, bez `cc`) — jen když v minutovém okně zbývá
  rezerva (`_OFF_SVET_REZERVA`), dedup podle EAN, CZ výsledky první;
- User-Agent z nastavení (`OFF_CONTACT` / `OFF_USER_AGENT`);
- měření „nenalezeno" (sken EAN / hledání s 0 výsledky) — jen agregát
  (normalizovaný dotaz / EAN, počet, první a poslední DEN), ⛔ žádné user_id.
⛔ Nic z toho nemění čísla potravin ani výpočet dávky; výsledky z OFF nesou
`source` a `confidence` jako dřív.

⭐ POTRAVINY-BLS (1. 10. 2026): v lokálním katalogu jsou i položky BLS 4.0
(`source = "bls"`, import `scripts/import_bls.py`). Lokální hledání navíc
bez diakritiky, víceslovně a podle synonym BLS; pořadí podle shody
(`_lokalni_hledani`). BLS sacharidy jsou bez vlákniny ⇒ `carbs_include_fiber`
= False. Logika OFF (CZ → celosvětově, limity, měření) beze změny.
"""
import json
import logging
import os
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from build_info import BACKEND_VERSION
from models.public_food import PublicFood
from services import bls_katalog

logger = logging.getLogger("glucobite.food_lookup")

OFF_BASE = "https://world.openfoodfacts.org"
USDA_BASE = "https://api.nal.usda.gov/fdc/v1"
CACHE_TTL_DAYS = 30
OFF_TIMEOUT = 10.0

# Simple in-memory rate limiter for OFF search
_off_search_times: list[float] = []
_OFF_SEARCH_MAX_PER_MIN = 10

# ⭐ U7-1 (15. 10. 2026): vlastní omezovač i pro SKEN (`/api/v2/product`).
# OFF povoluje 15 čtení produktu/min/IP a celý server je pro OFF jedna IP ⇒
# ve špičce (víc lidí skenuje najednou) by hrozil ban IP. Necháváme rezervu
# pod limitem OFF (12 < 15), kdyby hodiny OFF počítaly okno jinak než my.
# Rozhodnutí majitele 15. 10. 2026: když je plno, server HNED odpoví 503
# (`off_rate_limited`), ⛔ ne 404 — nevypadá to jako chybějící výrobek a
# ⛔ nepočítá se do měření „nenalezeno". Počítají se jen skutečná volání OFF
# (nález v cache `public_foods` OFF nevolá, omezovač se ho netýká).
_off_product_times: list[float] = []
_OFF_PRODUCT_MAX_PER_MIN = 12
#: Strojový kód chyby po drátě (router → mobil). Kontrakt hlídá
#: `tests/test_u7_omezovac_skenu_2026_10_15.py` (čte i mobil).
OFF_RATE_LIMITED = "off_rate_limited"
#: Za kolik sekund to má smysl zkusit znovu (okno omezovače).
OFF_RETRY_AFTER_S = 60
#: ⭐ U7-1b (majitel 15. 10. 2026: „jednoznačně to doplň"): OFF SÁM neodpověděl
#: (429 / 503 / timeout / jiná chyba) a výrobek nemáme ani v cache ⇒ 503 s tímto
#: kódem, ⛔ ne 404 „nenalezeno" (DK11: neověřeno ≠ neexistuje). Mobil ukáže
#: stejnou větu jako u `OFF_RATE_LIMITED`. Kontrakt hlídá
#: `tests/test_u7_omezovac_skenu_2026_10_15.py` (čte i mobil).
OFF_UNAVAILABLE = "off_unavailable"

# ⭐ POTRAVINY-OFF: doplňkové celosvětové hledání.
# Spustí se jen, když cache + CZ hledání dalo MÉNĚ než tolik výsledků …
_OFF_SVET_KDYZ_MENE_NEZ = 5
# … a jen když po něm v minutovém okně zůstane volno aspoň pro tolik PRVNÍCH
# hledání dalších lidí. Celkem se tak ⛔ nikdy nepřekročí
# `_OFF_SEARCH_MAX_PER_MIN` a ve špičce se doplněk vzdá dřív než první hledání.
_OFF_SVET_REZERVA = 4


# ═══════════════════════════════════════════════════════════════════════════
# User-Agent (POTRAVINY-OFF)
# ═══════════════════════════════════════════════════════════════════════════

_UA_BEZ_KONTAKTU = "contact not configured"
_ua_varovani_vypsano = False
_ua_neplatne_vypsano: set[str] = set()


def _bezpecna_hlavicka(text: str) -> str | None:
    """Hodnota hlavičky bez CR/LF a jen v ASCII (jinak httpx spadne).

    🪤 P3 NEW-INT-01-01 (audit 1. 10. 2026): dřív se kontrolovalo latin-1,
    ale `httpx` textovou hlavičku kóduje jako **ASCII** ⇒ `Jiří <…>` prošel
    kontrolou a požadavek na OFF pak spadl ještě před sítí (hledání i sken).
    ⭐ Diakritika se proto převede (`á` → `a`), aby kontakt nezmizel; co se
    převést nedá (emoji), vrátí `None`.
    """
    t = re.sub(r"[\r\n\t]+", " ", text or "").strip()
    if not t:
        return None
    t = unicodedata.normalize("NFKD", t)
    t = "".join(z for z in t if not unicodedata.combining(z))
    if not t.isascii():
        return None
    return t


def _hlavicka_z_nastaveni(nazev: str, hodnota: str) -> str | None:
    """`_bezpecna_hlavicka` + JEDNO varování, když nastavená hodnota neprojde.

    ⛔ Neplatné nastavení nesmí zmizet potichu (DK11) — jinak by log tvrdil
    „nastav OFF_CONTACT", i když nastavený je, jen s nepovoleným znakem.
    ⛔ Hodnotu samotnou do logu nepíšeme (kontakt provozovatele).
    """
    vysledek = _bezpecna_hlavicka(hodnota)
    if vysledek is None and (hodnota or "").strip() and nazev not in _ua_neplatne_vypsano:
        _ua_neplatne_vypsano.add(nazev)
        logger.warning(
            "off.user_agent_neplatny_znak: %s je nastavený, ale obsahuje znak, "
            "který nejde poslat v hlavičce (např. emoji) — ignoruji ho", nazev)
    return vysledek


def user_agent() -> str:
    """User-Agent pro OFF: `GlucoBite/<BACKEND_VERSION> (<OFF_CONTACT>)`.

    OFF chce `AppName/Version (ContactEmail)`. ⛔ Kontakt si kód nevymýšlí —
    když `OFF_CONTACT` chybí, jde ven „contact not configured" a do logu
    JEDNOU varování (majitel ho má nastavit). `OFF_USER_AGENT` přebije vše.
    """
    global _ua_varovani_vypsano
    from config import settings  # líně — modul jde importovat i bez .env

    cely = _hlavicka_z_nastaveni(
        "OFF_USER_AGENT", getattr(settings, "off_user_agent", "") or "")
    if cely:
        return cely
    kontakt = _hlavicka_z_nastaveni(
        "OFF_CONTACT", getattr(settings, "off_contact", "") or "")
    if not kontakt:
        if not _ua_varovani_vypsano:
            _ua_varovani_vypsano = True
            logger.warning(
                "off.user_agent_bez_kontaktu: nastav OFF_CONTACT (OFF chce "
                "kontaktní e-mail v User-Agentu, jinak hrozí ban IP)")
        kontakt = _UA_BEZ_KONTAKTU
    return f"GlucoBite/{BACKEND_VERSION} ({kontakt})"


def _parse_serving_g(raw: str | None) -> float | None:
    """Parse serving size string like '150 g', '30g', '1 bar (40 g)' → float grams."""
    if not raw:
        return None
    m = re.search(r"(\d+[\.,]?\d*)\s*g", raw.lower())
    if m:
        return float(m.group(1).replace(",", "."))
    return None


def _off_product_to_dict(product: dict) -> dict:
    """Convert OFF API product response to our internal format."""
    nut = product.get("nutriments") or {}
    completeness = product.get("completeness", 0)
    return {
        "barcode": product.get("code"),
        "name": product.get("product_name") or product.get("product_name_en") or "?",
        "name_cs": product.get("product_name_cs"),
        "brand": product.get("brands"),
        "carbs_per_100g": nut.get("carbohydrates_100g"),
        "fat_per_100g": nut.get("fat_100g"),
        "protein_per_100g": nut.get("proteins_100g"),
        "energy_kcal_per_100g": nut.get("energy-kcal_100g"),
        "fiber_per_100g": nut.get("fiber_100g"),
        "sugar_per_100g": nut.get("sugars_100g"),
        "serving_size_g": _parse_serving_g(product.get("serving_size")),
        "serving_description": product.get("serving_size"),
        "source": "off",
        "source_id": product.get("code"),
        "confidence": "B" if completeness and completeness > 0.7 else "C",
        "category": (product.get("categories_tags") or [""])[0] if product.get("categories_tags") else None,
    }


def _can_search_off() -> bool:
    """Simple rate limiter: max 10 OFF search requests per minute."""
    now = time.monotonic()
    _off_search_times[:] = [t for t in _off_search_times if now - t < 60]
    if len(_off_search_times) >= _OFF_SEARCH_MAX_PER_MIN:
        return False
    _off_search_times.append(now)
    return True


def _can_fetch_off_product() -> bool:
    """⭐ U7-1: smí sken teď zavolat OFF `/api/v2/product`? Nejvýš
    `_OFF_PRODUCT_MAX_PER_MIN` za posledních 60 s (stejný mechanismus jako
    `_can_search_off`, vlastní okno — OFF počítá čtení produktu zvlášť)."""
    now = time.monotonic()
    _off_product_times[:] = [t for t in _off_product_times if now - t < 60]
    if len(_off_product_times) >= _OFF_PRODUCT_MAX_PER_MIN:
        return False
    _off_product_times.append(now)
    return True


def _can_search_off_svet() -> bool:
    """⭐ POTRAVINY-OFF: smí jít DRUHÉ (celosvětové) hledání?

    Sdílí okno s `_can_search_off` (týž seznam časů) ⇒ součet obou ⛔ nikdy
    nepřekročí `_OFF_SEARCH_MAX_PER_MIN`. Navíc musí po něm zůstat volno pro
    `_OFF_SVET_REZERVA` prvních hledání — doplněk je „nice to have", první
    hledání dalšího člověka má přednost. Když by limit přečerpal ⇒ False
    (raději jen jedno hledání).
    """
    now = time.monotonic()
    _off_search_times[:] = [t for t in _off_search_times if now - t < 60]
    if len(_off_search_times) + 1 + _OFF_SVET_REZERVA > _OFF_SEARCH_MAX_PER_MIN:
        return False
    _off_search_times.append(now)
    return True


# ── NUT01 / D005: definice sacharidů podle zdroje ───────────────────────────
# USDA FoodData Central: „Carbohydrate, by difference" = sacharidy VČETNĚ
# vlákniny. Evropská etiketa (a tedy i to, co člověk počítá) je bez vlákniny.
# Rozhodnutí D005: výrazné upozornění na kartě i u návrhu, ⛔ bez potvrzování,
# ⛔ vlákninu NEodečítat, číslo se NEMĚNÍ. Backend jen nese příznak.
# U6-9 (13. 10. 2026): vykání, stejné znění jako `kUsdaVlakninaText` v mobilu.
USDA_CARBS_NOTE = "Sacharidy včetně vlákniny (USDA) — ověřte na etiketě."


def _carbs_include_fiber(source: str | None) -> bool | None:
    """True = víme, že sacharidy zahrnují vlákninu (USDA).

    False = víme, že NE: ⭐ POTRAVINY-BLS — BLS „Kohlenhydrate, verfügbar"
    (CHO) jsou využitelné sacharidy bez vlákniny (BLS 4.0 Dokumentation 3.3/5.3).
    None = nevíme (OFF, seed…) — DK11: chybějící údaj je neznalost, ⛔ ne „ne".
    """
    if source == "usda":
        return True
    if source == bls_katalog.SOURCE:
        return False
    return None


def _needs_refresh(food: PublicFood) -> bool:
    """C17 / Q10 A: řádek je podezřelý ze slití nebo čeká na nové stažení.

    - `last_fetched_at IS NULL` ⇒ označený skriptem `katalog_slite_stale`
      (nebo nikdy nestažený) — při dalším skenu se stáhne znovu;
    - OFF řádek, kde `source_id` ≠ `barcode` ⇒ data jiného výrobku (slití).
    Seed data (`source` ≠ off/usda) se nestahují ⇒ nikdy True.
    """
    if food.source not in ("off", "usda"):
        return False
    if food.last_fetched_at is None:
        return True
    return bool(
        food.source == "off" and food.barcode and food.source_id
        and food.source_id != food.barcode
    )


def _s_priznaky(d: dict, *, needs_refresh: bool = False) -> dict:
    """Doplní do výstupu příznaky pro mobil (kontrakt V2b-B, FOOD06/NUT01)."""
    incl = _carbs_include_fiber(d.get("source"))
    d["carbs_include_fiber"] = incl
    d["carbs_note"] = USDA_CARBS_NOTE if incl else None
    d["needs_refresh"] = needs_refresh
    return d


def food_to_dict(food: PublicFood) -> dict:
    """`PublicFood.to_dict()` + příznaky NUT01 (`carbs_include_fiber`,
    `carbs_note`) a C17 (`needs_refresh`). Používat všude, kde řádek z
    `public_foods` odchází klientovi."""
    return _s_priznaky(food.to_dict(), needs_refresh=_needs_refresh(food))


async def _upsert_food(db: AsyncSession, data: dict) -> PublicFood:
    """Upsert a food item into public_foods by barcode, or by name+source+source_id.

    ⭐ C17 / Q10 A (2026-09-25): dřív se po nenalezeném barcode hledalo jen
    podle `name`+`source` ⇒ jogurt B (14 g) přepsal jogurt A (5 g) stejného
    názvu — a barcode zůstal A ⇒ další sken A vrátil 14 g. Teď se podle jména
    smí najít JEN řádek **bez barcode** a se **stejným `source_id`** (USDA
    fdcId, seed…). Jinak vzniká nový řádek. Řádek s barcode se najde jen
    podle barcode.
    """
    existing = None
    if data.get("barcode"):
        result = await db.execute(
            select(PublicFood).where(PublicFood.barcode == data["barcode"]).limit(1)
        )
        existing = result.scalar()
    if not existing and data.get("name") and data.get("source"):
        source_id = data.get("source_id") or None
        result = await db.execute(
            select(PublicFood).where(
                PublicFood.name == data["name"],
                PublicFood.source == data["source"],
                PublicFood.barcode.is_(None),
                (PublicFood.source_id == source_id) if source_id is not None
                else or_(PublicFood.source_id.is_(None), PublicFood.source_id == ""),
            ).limit(1)
        )
        existing = result.scalar()

    now = datetime.now(timezone.utc)
    if existing:
        for key in ("name", "name_cs", "brand", "carbs_per_100g", "fat_per_100g",
                     "protein_per_100g", "energy_kcal_per_100g", "fiber_per_100g",
                     "sugar_per_100g", "serving_size_g", "serving_description",
                     "source_id", "confidence", "category"):
            val = data.get(key)
            if val is not None:
                setattr(existing, key, val)
        # Řádek bez barcode, který teď dostal data s barcode (stejné source_id
        # ⇒ tentýž výrobek): barcode doplnit, ať se příště najde podle něj.
        if existing.barcode is None and data.get("barcode"):
            existing.barcode = data["barcode"]
        existing.last_fetched_at = now
        existing.updated_at = now
        return existing
    else:
        food = PublicFood(
            barcode=data.get("barcode"),
            name=data["name"],
            name_cs=data.get("name_cs"),
            brand=data.get("brand"),
            carbs_per_100g=data.get("carbs_per_100g"),
            fat_per_100g=data.get("fat_per_100g"),
            protein_per_100g=data.get("protein_per_100g"),
            energy_kcal_per_100g=data.get("energy_kcal_per_100g"),
            fiber_per_100g=data.get("fiber_per_100g"),
            sugar_per_100g=data.get("sugar_per_100g"),
            serving_size_g=data.get("serving_size_g"),
            serving_description=data.get("serving_description"),
            source=data.get("source", "off"),
            source_id=data.get("source_id"),
            confidence=data.get("confidence", "C"),
            category=data.get("category"),
            last_fetched_at=now,
        )
        db.add(food)
        return food


async def lookup_barcode(db: AsyncSession, barcode: str) -> dict | None:
    """
    Lookup a food by barcode.
    1. Check local cache (public_foods)
    2. If cache miss or stale → fetch from OFF API
    3. Upsert result into cache
    """
    vysledek, _stav = await lookup_barcode_detail(db, barcode)
    return vysledek


async def lookup_barcode_detail(db: AsyncSession, barcode: str) -> tuple[dict | None, str]:
    """Jako `lookup_barcode`, navíc STAV pro měření „nenalezeno":

    - ``"cache"`` / ``"off"`` — nalezeno;
    - ``"nenalezeno"`` — OFF odpověděl, že výrobek nezná (nebo nemá název);
    - ``"off_neodpovedel"`` — chyba / timeout / ne-200 (např. 429, 503).
      ⚠️ To NENÍ důkaz, že výrobek chybí — měření to drží zvlášť.
    - ``"limit"`` — ⭐ U7-1: OFF se NEVOLAL, vlastní omezovač skenu je plný
      (`_OFF_PRODUCT_MAX_PER_MIN`). Router odpoví 503, ⛔ ne 404, a do
      měření „nenalezeno" se to nepočítá.

    ⭐ Sken je celosvětový: `/api/v2/product/{ean}` na `world.` ⛔ bez `cc`.
    """
    barcode = barcode.strip()
    cutoff = datetime.now(timezone.utc) - timedelta(days=CACHE_TTL_DAYS)

    # 1. Check cache
    result = await db.execute(
        select(PublicFood).where(
            PublicFood.barcode == barcode,
            PublicFood.last_fetched_at >= cutoff,
        ).limit(1)
    )
    cached = result.scalar()
    # C17: slitý řádek (source_id ≠ barcode) se z cache NEVRACÍ ani čerstvý —
    # stáhne se znovu a přepíše správnými daty tohoto barcode.
    if cached and not _needs_refresh(cached):
        return food_to_dict(cached), "cache"

    # 2. Fetch from OFF — ⭐ U7-1: jen když to dovolí vlastní omezovač.
    if not _can_fetch_off_product():
        logger.warning("off.barcode_rate_limited", extra={"barcode": barcode})
        return None, "limit"
    try:
        async with httpx.AsyncClient(timeout=OFF_TIMEOUT) as client:
            r = await client.get(
                f"{OFF_BASE}/api/v2/product/{barcode}.json",
                params={"fields": "code,product_name,product_name_cs,product_name_en,brands,"
                                  "nutriments,serving_size,categories_tags,completeness"},
                headers={"User-Agent": user_agent()},
            )
            # OFF vrací u neznámého EAN 404 + {"status": 0} — to je „nenalezeno",
            # ne porucha. Jiné kódy (429, 503, 5xx) = OFF neodpověděl.
            if r.status_code not in (200, 404):
                logger.warning("off.barcode_fetch_failed", extra={"barcode": barcode, "status": r.status_code})
                return None, "off_neodpovedel"
            try:
                body = r.json()
            except Exception:  # noqa: BLE001 — 404 bez JSON těla
                body = None
            if not isinstance(body, dict) or "status" not in body:
                if r.status_code == 404:
                    return None, "nenalezeno"
                return None, "off_neodpovedel"
            if body.get("status") != 1:
                return None, "nenalezeno"
            product = body.get("product", {})
            if not product.get("product_name"):
                return None, "nenalezeno"
    except Exception as e:
        logger.warning("off.barcode_timeout", extra={"barcode": barcode, "error": str(e)})
        return None, "off_neodpovedel"

    # 3. Upsert
    data = _off_product_to_dict(product)
    food = await _upsert_food(db, data)
    await db.commit()
    return food_to_dict(food), "off"


def _klic_potraviny(barcode, source, name) -> str:
    """⭐ V2b-4 / O60 (V5-Z2): klíč deduplikace výsledků hledání — **barcode,
    jinak zdroj + jméno**. Stejné pravidlo jako mobil (`klicPotraviny`
    v ``food_search_page.dart``, V2b-M2 / C17 / Q10 A). Dřív se dedupovalo
    jen podle jména ⇒ výrobek B se skryl za výrobkem A stejného jména
    (a člověk vybral A s jinými sacharidy)."""
    kod = (barcode or "").strip() if isinstance(barcode, str) else barcode
    if kod:
        return f"kod:{kod}"
    return f"jmeno:{source or ''}|{(name or '').strip().lower()}"


_OFF_SEARCH_FIELDS = "code,product_name,product_name_cs,brands,nutriments,completeness,serving_size"


async def _off_hledej(query: str, page_size: int, *, cz: bool) -> tuple[str, list[dict]]:
    """Jedno volání `/cgi/search.pl`. Vrací (stav, produkty).

    stav: ``"ok"`` (200) | ``"chyba"`` (ne-200, timeout, výjimka).
    ``cz=True`` ⇒ `cc=cz` (jen výrobky se zemí Česko); ``cz=False`` ⇒ bez `cc`
    (celosvětově). `lc=cs` vždy — české názvy, kde existují.
    """
    params = {
        "search_terms": query,
        "search_simple": "1",
        "action": "process",
        "json": "1",
        "fields": _OFF_SEARCH_FIELDS,
        "page_size": str(max(1, min(page_size, 50))),
        "lc": "cs",
    }
    if cz:
        params["cc"] = "cz"
    try:
        async with httpx.AsyncClient(timeout=OFF_TIMEOUT) as client:
            r = await client.get(
                f"{OFF_BASE}/cgi/search.pl",
                params=params,
                headers={"User-Agent": user_agent()},
            )
            if r.status_code != 200:
                logger.warning("off.search_failed",
                               extra={"status": r.status_code, "cz": cz})
                return "chyba", []
            body = r.json()
            produkty = body.get("products") if isinstance(body, dict) else None
            return "ok", list(produkty or [])
    except Exception as e:
        logger.warning("off.search_timeout", extra={"query": query, "cz": cz, "error": str(e)})
        return "chyba", []


def _slozit_sql(sloupec):
    """SQL obdoba `bls_katalog.slozit`: bez diakritiky a malými písmeny.

    Jen vestavěné `translate` + `lower` (⛔ žádné rozšíření `unaccent`,
    ⛔ žádná migrace)."""
    return func.lower(func.translate(
        sloupec, bls_katalog.SQL_DIAKRITIKA_Z, bls_katalog.SQL_DIAKRITIKA_NA))


def _lokalni_hledani(query: str, local_limit: int):
    """⭐ POTRAVINY-BLS: dotaz do lokálního katalogu `public_foods`.

    Najde řádek, když (cokoli z):
    * dotaz je v `name` / `name_cs` / `brand` (ILIKE — beze změny proti dřív),
    * dotaz bez diakritiky je v názvu bez diakritiky („knedlik" → „Knedlík"),
    * víceslovný dotaz: každé slovo je v názvu („houskový knedlík" →
      „Knedlík houskový"),
    * dotaz sedí na synonymum BLS položky (synonyma žijí v datovém souboru,
      ⛔ ne v DB — viz `services/bls_katalog.py`).
    Pořadí: přesná shoda → název začíná dotazem → slovo v názvu začíná
    dotazem → synonymum → zbytek; pak `confidence`, kratší název, název.
    ⛔ Tvar výsledku ani čísla se nemění — jen co a v jakém pořadí se najde.
    """
    pattern = f"%{query}%"
    q = bls_katalog.slozit(query)
    slova = [s for s in q.split(" ") if len(s) >= 2]
    zobrazeny = func.coalesce(PublicFood.name_cs, PublicFood.name)
    nazev_s = _slozit_sql(zobrazeny)

    podminky = [
        PublicFood.name.ilike(pattern),
        PublicFood.name_cs.ilike(pattern),
        PublicFood.brand.ilike(pattern),
    ]
    podminky += [_slozit_sql(PublicFood.name).like(f"%{q}%"),
                 _slozit_sql(PublicFood.name_cs).like(f"%{q}%")]
    if len(slova) > 1:
        podminky.append(and_(*[nazev_s.like(f"%{s}%") for s in slova]))
    synonyma = bls_katalog.source_ids_podle_synonym(query)
    shoda_synonyma = and_(PublicFood.source == bls_katalog.SOURCE,
                          PublicFood.source_id.in_(synonyma)) if synonyma else None
    if shoda_synonyma is not None:
        podminky.append(shoda_synonyma)

    pravidla = [
        (nazev_s == q, 0),
        (nazev_s.like(f"{q}%"), 1),
        (or_(nazev_s.like(f"% {q}%"), nazev_s.like(f"%({q}%")), 2),
    ]
    if shoda_synonyma is not None:
        pravidla.append((shoda_synonyma, 3))
    poradi = case(*pravidla, else_=4)

    return (
        select(PublicFood)
        .where(or_(*podminky))
        .order_by(poradi, PublicFood.confidence.asc(), func.length(zobrazeny), PublicFood.name)
        .limit(local_limit)
    )


async def search_foods(db: AsyncSession, query: str, limit: int = 20) -> dict:
    """
    Hybrid search: local cache first, then OFF API for additional results.
    Returns {"results": [...], "total": N, "sources": ["cache", "off"]}.
    """
    vysledek, _stav = await search_foods_detail(db, query, limit=limit)
    return vysledek


async def search_foods_detail(db: AsyncSession, query: str, limit: int = 20) -> tuple[dict, str]:
    """Jako `search_foods`, navíc stav OFF pro měření „nenalezeno":

    ``"odpovedel"`` — aspoň jedno hledání v OFF vrátilo 200;
    ``"limit"`` — OFF se nevolal kvůli vlastnímu omezovači (10/min);
    ``"chyba"`` — OFF se volal, ale neodpověděl;
    ``"nevolano"`` — nebylo třeba (cache dala dost výsledků).

    ⭐ POTRAVINY-OFF — pořadí: cache → OFF `cc=cz` → (když je výsledků
    < `_OFF_SVET_KDYZ_MENE_NEZ` a omezovač dovolí) OFF celosvětově.
    Dedup podle `_klic_potraviny` (EAN, jinak zdroj + jméno) ⇒ výrobek, který
    vrátí obě hledání, je jednou a na místě CZ výsledku.
    """
    query = query.strip()
    if not query or len(query) < 2:
        return {"results": [], "total": 0, "sources": []}, "nevolano"

    sources_used = []
    results = []
    seen_keys: set[str] = set()  # V2b-4: barcode, jinak zdroj + jméno

    # 1. Local cache search (ILIKE — works without pg_trgm too)
    # ⭐ POTRAVINY-BLS: + bez diakritiky, + všechna slova, + synonyma BLS,
    # pořadí podle shody (přesná → začátek → slovo → synonymum → zbytek).
    local_limit = min(limit, 15)
    local_r = await db.execute(_lokalni_hledani(query, local_limit))
    local_foods = local_r.scalars().all()
    for f in local_foods:
        results.append(food_to_dict(f))
        seen_keys.add(_klic_potraviny(f.barcode, f.source, f.name))
    if local_foods:
        sources_used.append("cache")

    async def _pridej(produkty: list[dict]) -> int:
        """Přidá nové (nededuplikované) produkty na konec; vrací kolik přibylo."""
        pribylo = 0
        for product in produkty:
            if not isinstance(product, dict) or not product.get("product_name", ""):
                continue
            data = _off_product_to_dict(product)
            klic = _klic_potraviny(data.get("barcode"), data.get("source"), data.get("name"))
            if klic in seen_keys:
                continue
            await _upsert_food(db, data)
            results.append(_s_priznaky(dict(data)))
            seen_keys.add(klic)
            pribylo += 1
        return pribylo

    # 2. If we need more results → query OFF API (nejdřív jen Česko)
    off_stav = "nevolano"
    remaining = limit - len(results)
    if remaining > 0:
        if not _can_search_off():
            off_stav = "limit"
        else:
            stav_cz, produkty_cz = await _off_hledej(query, remaining, cz=True)
            off_stav = "odpovedel" if stav_cz == "ok" else "chyba"
            try:
                pribylo = await _pridej(produkty_cz)
                if produkty_cz:
                    sources_used.append("off")

                # 3. ⭐ POTRAVINY-OFF: málo výsledků ⇒ JEDNO celosvětové hledání.
                # ⛔ Ne po chybě OFF (429/503 = zpomalit, ne přidávat).
                # ⛔ Ne, když by přečerpalo minutový limit (raději jen jedno).
                zbyva = limit - len(results)
                if (stav_cz == "ok" and zbyva > 0
                        and len(results) < min(_OFF_SVET_KDYZ_MENE_NEZ, limit)
                        and _can_search_off_svet()):
                    # Překryv s CZ výsledky se zahodí dedupem ⇒ o ně víc.
                    stav_svet, produkty_svet = await _off_hledej(
                        query, zbyva + len(produkty_cz), cz=False)
                    if stav_svet == "ok":
                        off_stav = "odpovedel"
                    pribylo_svet = await _pridej(produkty_svet)
                    if pribylo_svet and "off" not in sources_used:
                        sources_used.append("off")
                    logger.info("off.search_svet", extra={
                        "cz_pribylo": pribylo, "svet_pribylo": pribylo_svet})
                await db.commit()
            except Exception as e:
                logger.warning("off.search_upsert_failed", extra={"query": query, "error": str(e)})

    return ({"results": results[:limit], "total": len(results), "sources": sources_used},
            off_stav)


async def lookup_usda(db: AsyncSession, query: str, limit: int = 5) -> list[dict]:
    """
    Fallback search via USDA FoodData Central.
    Requires USDA_API_KEY env var. Returns empty list if not configured.
    """
    api_key = os.getenv("USDA_API_KEY")
    if not api_key:
        return []

    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            r = await client.get(
                f"{USDA_BASE}/foods/search",
                params={
                    "query": query,
                    "pageSize": str(limit),
                    "api_key": api_key,
                    "dataType": "Foundation,SR Legacy",
                },
            )
            if r.status_code != 200:
                return []

            results = []
            for food in r.json().get("foods", []):
                nut_map = {}
                for n in food.get("foodNutrients", []):
                    nut_map[n.get("nutrientName", "")] = n.get("value")

                data = {
                    "name": food.get("description", "?"),
                    "carbs_per_100g": nut_map.get("Carbohydrate, by difference"),
                    "fat_per_100g": nut_map.get("Total lipid (fat)"),
                    "protein_per_100g": nut_map.get("Protein"),
                    "energy_kcal_per_100g": nut_map.get("Energy"),
                    "fiber_per_100g": nut_map.get("Fiber, total dietary"),
                    "sugar_per_100g": nut_map.get("Sugars, total including NLEA"),
                    "source": "usda",
                    "source_id": str(food.get("fdcId", "")),
                    "confidence": "A",
                    "category": food.get("foodCategory"),
                }
                await _upsert_food(db, data)
                # NUT01 / D005: číslo beze změny (⛔ vláknina se neodečítá),
                # jen příznak + text upozornění pro kartu i návrh.
                results.append(_s_priznaky(dict(data)))
            await db.commit()
            return results
    except Exception as e:
        logger.warning("usda.search_error", extra={"query": query, "error": str(e)})
        return []


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ POTRAVINY-OFF — měření „co lidé hledají a nenajdou"
# ═══════════════════════════════════════════════════════════════════════════
#
# PROČ: bez čísla nejde vyhodnotit žádnou variantu databáze potravin
# (docs/VYZKUM-DATABAZE-POTRAVIN-2026-10-01.md § 5.2/3, § 7.4/1).
#
# CO SE UKLÁDÁ (a nic víc):
#   * sken EAN, který nenašel nic — jen platný EAN (8/12/13/14 číslic se
#     správnou kontrolní číslicí; překlep ve čtení není „chybějící výrobek");
#   * textové hledání s 0 výsledky (po USDA doplňku) — jen NORMALIZOVANÝ
#     dotaz (malá písmena, jedna mezera, max. 60 znaků). Dotaz s „@" nebo s
#     6+ číslicemi za sebou se ⛔ NEUKLÁDÁ (e-mail, telefon, rodné číslo…);
#   * u každé položky: počet, kolikrát z toho OFF neodpověděl (limit /
#     chyba — to NENÍ důkaz, že výrobek chybí), první a poslední DEN (UTC,
#     ⛔ ne čas — u malé skupiny by čas skenu identifikoval člověka);
#   * celkový počet skenů a hledání (jmenovatel pro „kolik % nic nenajde").
# ⛔ Žádné user_id, ⛔ IP, ⛔ časy jednotlivých dotazů ⇒ data nejsou osobní
#   a výmaz účtu se jich netýká.
#
# KDE: `<data>/food_not_found.json` = rodič `settings.upload_dir` (v
# kontejneru /app/data = bind-mount ../data, přežije restart i nasazení).
# ⛔ Záměrně BEZ vlastní env proměnné — stejný důvod jako
# `erasure_ledger.cesta_deniku()`: conftest přesměrovává jen UPLOAD_DIR.
# Paměť + zápis nejvýš jednou za `_NENALEZENO_ZAPIS_S` (atomicky přes .tmp).
# Strop `_NENALEZENO_STROP` položek na druh; při přetečení vypadne nejslabší
# (nejmenší počet, nejstarší poslední výskyt).
# ⛔ Žádná migrace DB. Backend běží s `--workers 1` (docker/Dockerfile).

NENALEZENO_SOUBOR = "food_not_found.json"
_NENALEZENO_STROP = 2000
_NENALEZENO_ZAPIS_S = 60.0
_NENALEZENO_DOTAZ_MAX = 60
_NENALEZENO_DRUHY = ("sken", "hledani")

_nenalezeno: dict | None = None
_nenalezeno_zmena = False
_nenalezeno_zapsano = 0.0


def _nenalezeno_cesta() -> Path:
    from config import settings
    return Path(settings.upload_dir).parent / NENALEZENO_SOUBOR


def _dnes() -> str:
    return datetime.now(timezone.utc).date().isoformat()


def _prazdny_stav() -> dict:
    return {"verze": 1, "od": _dnes(), "celkem": {d: 0 for d in _NENALEZENO_DRUHY},
            "sken": {}, "hledani": {}}


def ean_platny(kod) -> str | None:
    """EAN-8 / UPC-A (12) / EAN-13 / GTIN-14 se správnou kontrolní číslicí."""
    if not isinstance(kod, str):
        return None
    k = kod.strip()
    if len(k) not in (8, 12, 13, 14) or not k.isdigit():
        return None
    telo, kontrola = k[:-1], int(k[-1])
    soucet = sum(int(c) * (3 if i % 2 == 0 else 1) for i, c in enumerate(reversed(telo)))
    return k if (10 - soucet % 10) % 10 == kontrola else None


def normalizuj_dotaz(dotaz) -> str | None:
    """Normalizovaný dotaz pro měření, nebo None (= neukládat)."""
    if not isinstance(dotaz, str):
        return None
    s = unicodedata.normalize("NFC", dotaz).lower()
    s = re.sub(r"\s+", " ", s).strip()
    if len(s) < 2:
        return None
    # ⛔ Možné osobní údaje: e-mail, telefon, rodné číslo, číslo karty…
    if "@" in s or re.search(r"\d{6,}", re.sub(r"[\s./-]", "", s)):
        return None
    return s[:_NENALEZENO_DOTAZ_MAX].strip()


def _ocisti_polozku(p) -> dict | None:
    """Položka ze souboru: jen známá pole a správné typy (soubor není svatý)."""
    if not isinstance(p, dict):
        return None
    try:
        pocet = int(p.get("pocet", 0))
        neodp = int(p.get("off_neodpovedel", 0))
    except (TypeError, ValueError):
        return None
    prvni, posledni = p.get("prvni"), p.get("posledni")
    if pocet <= 0 or not isinstance(prvni, str) or not isinstance(posledni, str):
        return None
    return {"pocet": pocet, "off_neodpovedel": max(0, min(neodp, pocet)),
            "prvni": prvni[:10], "posledni": posledni[:10]}


def _nenalezeno_stav() -> dict:
    """Stav v paměti; při prvním použití se načte ze souboru."""
    global _nenalezeno, _nenalezeno_zapsano
    if _nenalezeno is not None:
        return _nenalezeno
    stav = _prazdny_stav()
    try:
        cesta = _nenalezeno_cesta()
        if cesta.is_file():
            data = json.loads(cesta.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                if isinstance(data.get("od"), str):
                    stav["od"] = data["od"][:10]
                celkem = data.get("celkem") if isinstance(data.get("celkem"), dict) else {}
                for druh in _NENALEZENO_DRUHY:
                    try:
                        stav["celkem"][druh] = max(0, int(celkem.get(druh, 0)))
                    except (TypeError, ValueError):
                        pass
                    zdroj = data.get(druh) if isinstance(data.get(druh), dict) else {}
                    over = ean_platny if druh == "sken" else normalizuj_dotaz
                    for klic, p in zdroj.items():
                        if len(stav[druh]) >= _NENALEZENO_STROP:
                            break
                        k = over(klic)
                        cista = _ocisti_polozku(p)
                        if k and k == klic and cista:
                            stav[druh][k] = cista
    except Exception as e:  # noqa: BLE001 — měření nesmí shodit potraviny
        logger.warning("food_not_found.nacteni_selhalo", extra={"error": type(e).__name__})
    _nenalezeno = stav
    _nenalezeno_zapsano = time.monotonic()
    return stav


def nenalezeno_zapis(vynutit: bool = False) -> bool:
    """Zapíše stav do souboru (atomicky). Bez `vynutit` nejvýš 1× za interval."""
    global _nenalezeno_zmena, _nenalezeno_zapsano
    if _nenalezeno is None or not _nenalezeno_zmena:
        return False
    if not vynutit and time.monotonic() - _nenalezeno_zapsano < _NENALEZENO_ZAPIS_S:
        return False
    try:
        cesta = _nenalezeno_cesta()
        cesta.parent.mkdir(parents=True, exist_ok=True)
        tmp = cesta.with_name(cesta.name + ".tmp")
        tmp.write_text(json.dumps(_nenalezeno, ensure_ascii=False, sort_keys=True),
                       encoding="utf-8")
        os.replace(tmp, cesta)
        _nenalezeno_zmena = False
        _nenalezeno_zapsano = time.monotonic()
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning("food_not_found.zapis_selhal", extra={"error": type(e).__name__})
        # Další pokus až po intervalu — ať se při plném disku nezkouší každý request.
        _nenalezeno_zapsano = time.monotonic()
        return False


def _vyhod_nejslabsi(tabulka: dict) -> None:
    klic = min(tabulka, key=lambda k: (tabulka[k]["pocet"], tabulka[k]["posledni"], k))
    del tabulka[klic]


def _zapocti(druh: str, klic: str | None, *, nenalezeno: bool, off_odpovedel: bool) -> None:
    global _nenalezeno_zmena
    stav = _nenalezeno_stav()
    stav["celkem"][druh] += 1
    _nenalezeno_zmena = True
    if nenalezeno and klic:
        tab = stav[druh]
        dnes = _dnes()
        p = tab.get(klic)
        if p is None:
            if len(tab) >= _NENALEZENO_STROP:
                _vyhod_nejslabsi(tab)
            p = tab[klic] = {"pocet": 0, "off_neodpovedel": 0, "prvni": dnes, "posledni": dnes}
        p["pocet"] += 1
        if not off_odpovedel:
            p["off_neodpovedel"] += 1
        p["posledni"] = dnes
    nenalezeno_zapis()


def zaznamenej_sken(ean: str, stav: str) -> None:
    """Router po skenu. `stav` z `lookup_barcode_detail`. ⛔ Nikdy nevyhodí.

    ⭐ U7-1: ``"limit"`` (OFF jsme se vůbec nezeptali — vlastní omezovač) se
    ⛔ nepočítá vůbec: ani do „nenalezeno", ani do jmenovatele `celkem` —
    člověk dostal 503 „zkuste za minutu" a sken nejspíš zopakuje."""
    if stav == "limit":
        return
    try:
        nenalezeno = stav in ("nenalezeno", "off_neodpovedel")
        _zapocti("sken", ean_platny(ean), nenalezeno=nenalezeno,
                 off_odpovedel=(stav == "nenalezeno"))
    except Exception as e:  # noqa: BLE001
        logger.warning("food_not_found.sken_selhal", extra={"error": type(e).__name__})


def zaznamenej_hledani(dotaz: str, pocet_vysledku: int, off_stav: str) -> None:
    """Router po hledání (už i s USDA). `off_stav` ze `search_foods_detail`.
    ⛔ Nikdy nevyhodí."""
    try:
        _zapocti("hledani", normalizuj_dotaz(dotaz), nenalezeno=(pocet_vysledku == 0),
                 off_odpovedel=(off_stav == "odpovedel"))
    except Exception as e:  # noqa: BLE001
        logger.warning("food_not_found.hledani_selhal", extra={"error": type(e).__name__})


def nenalezeno_prehled(top: int = 50) -> dict:
    """Read-only přehled pro správce: top N nenalezených skenů a hledání."""
    stav = _nenalezeno_stav()

    def _seznam(druh: str, pole: str) -> list[dict]:
        tab = stav[druh]
        poradi = sorted(tab, key=lambda k: (-tab[k]["pocet"], _neg_den(tab[k]["posledni"]), k))
        return [{pole: k, **tab[k],
                 "pocet_off_odpovedel": tab[k]["pocet"] - tab[k]["off_neodpovedel"]}
                for k in poradi[:top]]

    return {
        "od": stav["od"],
        "celkem": dict(stav["celkem"]),
        "nenalezeno_unikatnich": {d: len(stav[d]) for d in _NENALEZENO_DRUHY},
        "nenalezeno_vyskytu": {d: sum(p["pocet"] for p in stav[d].values())
                               for d in _NENALEZENO_DRUHY},
        "sken": _seznam("sken", "ean"),
        "hledani": _seznam("hledani", "dotaz"),
        "strop_polozek": _NENALEZENO_STROP,
        "poznamka": ("Jen agregát: normalizovaný dotaz / EAN, počet, první a poslední den "
                     "(UTC). Žádné user_id ani časy. 'off_neodpovedel' = OFF se nedal "
                     "zeptat (limit 10/min, chyba) — není to důkaz, že výrobek chybí."),
    }


def _neg_den(den: str) -> tuple:
    """Klíč pro řazení „novější první" u ISO data (bez převodu na datum)."""
    return tuple(-ord(c) for c in den)


def _nenalezeno_reset() -> None:
    """Jen pro testy: zapomenout stav v paměti (soubor nechá být)."""
    global _nenalezeno, _nenalezeno_zmena, _nenalezeno_zapsano
    _nenalezeno = None
    _nenalezeno_zmena = False
    _nenalezeno_zapsano = 0.0
