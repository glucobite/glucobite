"""M304d: Food database endpoints — barcode lookup, search, seed.

GET  /api/v1/foods/barcode/{barcode}  — lookup by barcode (OFF proxy + cache)
GET  /api/v1/foods/search?q=...       — hybrid search (cache + OFF)
GET  /api/v1/foods/{id}               — get food by ID
POST /api/v1/foods/seed               — import CZ seed data (auth required)
GET  /api/v1/foods/ops/not-found      — POTRAVINY-OFF: top „nenalezeno" (X-API-Key)
"""
import logging
import secrets

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from routers.auth import require_admin
from models.public_food import PublicFood
from services.food_lookup_service import (
    OFF_RATE_LIMITED,
    OFF_RETRY_AFTER_S,
    OFF_UNAVAILABLE,
    food_to_dict,
    lookup_barcode_detail,
    lookup_usda,
    nenalezeno_prehled,
    search_foods_detail,
    zaznamenej_hledani,
    zaznamenej_sken,
)

logger = logging.getLogger("glucobite.foods")

router = APIRouter(prefix="/foods", tags=["foods"])


@router.get("/barcode/{barcode}", summary="M304: Lookup food by barcode (OFF proxy)")
async def get_food_by_barcode(
    barcode: str,
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Lookup food by EAN/UPC barcode.
    Checks local cache first, then Open Food Facts API.
    No auth required — public data.
    """
    result, stav = await lookup_barcode_detail(db, barcode)
    if stav == "limit":
        # ⭐ U7-1 (rozhodnutí majitele 15. 10. 2026): vlastní omezovač OFF je
        # plný ⇒ HNED 503, ⛔ ne 404 (nevypadá to jako chybějící výrobek)
        # a ⛔ nepočítá se do „nenalezeno". Globální handler v `main.py`
        # dict s `error` rozbalí do těla ⇒ po drátě
        # `{"error": "off_rate_limited", "message": …, "retry_after_s": 60,
        #   "status_code": 503}`; mobil čte `error` (kontrakt
        # `tests/test_u7_omezovac_skenu_2026_10_15.py`). Hlavička Retry-After
        # by handlerem neprošla ⇒ číslo je v těle.
        raise HTTPException(
            status_code=503,
            detail={
                "error": OFF_RATE_LIMITED,
                "message": ("Databáze výrobků je teď přetížená. Zkuste to prosím "
                            "za minutu, nebo zadejte hodnoty ručně."),
                "retry_after_s": OFF_RETRY_AFTER_S,
            },
        )
    # ⭐ POTRAVINY-OFF: měření „nenalezeno" — jen EAN + počet + den, ⛔ bez
    # uživatele (endpoint je navíc bez přihlášení). Nikdy nevyhodí.
    zaznamenej_sken(barcode, stav)
    if result is None and stav == "off_neodpovedel":
        # ⭐ U7-1b (majitel 15. 10. 2026): OFF SÁM neodpověděl (429 / 503 /
        # timeout) a výrobek nemáme v cache ⇒ nevíme, jestli existuje ⇒
        # 503 `off_unavailable`, ⛔ ne 404 „nenalezeno" (DK11). Do měření
        # se počítá jako dosud (`off_neodpovedel`, v dohledu šedě).
        raise HTTPException(
            status_code=503,
            detail={
                "error": OFF_UNAVAILABLE,
                "message": ("Databáze výrobků je teď přetížená. Zkuste to prosím "
                            "za minutu, nebo zadejte hodnoty ručně."),
                "retry_after_s": OFF_RETRY_AFTER_S,
            },
        )
    if result is None:
        raise HTTPException(status_code=404, detail="Produkt s timto carovym kodem nenalezen.")
    return result


@router.get("/search", summary="M304: Hybrid food search (cache + OFF)")
async def search_food(
    q: str = Query(..., min_length=2, max_length=100, description="Search query"),
    limit: int = Query(default=20, ge=1, le=50),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """
    Search foods by name. Hybrid: local cache first, then OFF API.
    Returns {"results": [...], "total": N, "sources": ["cache", "off"]}.
    No auth required — public data.
    """
    result, off_stav = await search_foods_detail(db, q, limit=limit)

    # If very few results and USDA key available → supplement
    if result["total"] < 3:
        usda_results = await lookup_usda(db, q, limit=5)
        if usda_results:
            seen = {r["name"].lower() for r in result["results"]}
            for ur in usda_results:
                if ur["name"].lower() not in seen:
                    result["results"].append(ur)
                    result["total"] += 1
            if usda_results:
                result["sources"].append("usda")

    # ⭐ POTRAVINY-OFF: „0 výsledků" se počítá až PO USDA doplňku (to vidí
    # člověk). Jen normalizovaný dotaz, ⛔ bez uživatele. Nikdy nevyhodí.
    zaznamenej_hledani(q, len(result["results"]), off_stav)

    # ⭐ U12 / B3 (zkušebna U11-B, 18. 10. 2026): DK11 — „databáze nedostupná"
    # ⛔ ≠ „nic jsme nenašli". Dřív OFF timeout ⇒ 200 + prázdný seznam ⇒
    # appka „Žádné výsledky pro …". Status i tvar beze změny; JEN když OFF
    # selhal, přibudou ADITIVNÍ klíče (starší APK je ignoruje):
    #   source_unavailable: true — OFF jsme se ptali, ale neodpověděl
    #                        (výsledky mohou být neúplné, i když něco přišlo
    #                        z lokálního katalogu);
    #   reason: "off_unavailable" — timeout / 429 / 5xx (kód jako u skenu EAN).
    # Bez selhání se tvar ⛔ nemění (`{"results", "total", "sources"}`, hlídá
    # `test_potraviny_bls_db_2026_10_01.py::test_api_search_tvar_odpovedi_beze_zmeny`).
    # ⭐ U14 / B3 (18. 10. 2026): i vlastní omezovač 10/min (`off_stav ==
    # "limit"`) OFF vůbec nezavolal ⇒ výsledky mohou být neúplné stejně jako
    # při výpadku. Dřív 200 + (často prázdný) seznam bez vysvětlení. Teď stejné
    # ADITIVNÍ klíče, jen jiný důvod: `reason: "off_rate_limited"` (kód jako u
    # 503 skenu EAN). Status i ostatní tvar beze změny.
    if off_stav == "chyba":
        result["source_unavailable"] = True
        result["reason"] = OFF_UNAVAILABLE
    elif off_stav == "limit":
        result["source_unavailable"] = True
        result["reason"] = OFF_RATE_LIMITED
    return result


@router.get(
    "/ops/not-found",
    summary="POTRAVINY-OFF: co lidé hledají a nenajdou (interní, X-API-Key)",
    responses={
        200: {"description": "Top N nenalezených skenů a hledání (agregát)"},
        401: {"description": "Chybějící/neplatný X-API-Key nebo STATUS_API_KEY nenastaven"},
    },
)
async def food_not_found_report(
    top: int = Query(default=50, ge=1, le=500, description="Kolik položek na druh"),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
) -> dict:
    """Read-only provozní přehled pro správce. Chráněno ``X-API-Key``
    (``STATUS_API_KEY``) STEJNĚ jako ``/api/health/ops`` a
    ``/api/model-shadow/recent`` — fail-closed 401.

    Vrací jen agregát (EAN / normalizovaný dotaz, počet, první a poslední den).
    ⛔ Žádná uživatelská data — proto smí žít v routeru `foods`
    (``_ROUTERS_NO_USER_DATA``).
    """
    if not settings.status_api_key or not (
        # bytes ⇒ ne-ASCII hlavička skončí 401, ⛔ ne 500 (TypeError u str)
        x_api_key and secrets.compare_digest(
            x_api_key.encode("utf-8"), settings.status_api_key.encode("utf-8"))
    ):
        raise HTTPException(status_code=401, detail="invalid_api_key")
    return nenalezeno_prehled(top=top)


@router.get("/{food_id}", summary="M304: Get food by ID")
async def get_food_by_id(
    food_id: int,
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await db.execute(select(PublicFood).where(PublicFood.id == food_id))
    food = result.scalar()
    if not food:
        raise HTTPException(status_code=404, detail="Potravina nenalezena.")
    # ⭐ V2b-Z (předání V2b-B): stejný výstup jako hledání a sken — nese
    # příznaky NUT01 (`carbs_include_fiber`, `carbs_note`) a C17 (`needs_refresh`).
    return food_to_dict(food)


@router.post("/seed", summary="M305b: Import CZ seed data (admin only)")
async def seed_food_data(
    db: AsyncSession = Depends(get_db),
    # AUDIT-FIX 2026-06 v2: seed zapisuje do sdilene tabulky public_foods →
    # vyzaduje is_admin (drive stacil bezny login). Ne-admin dostane 403.
    current_user=Depends(require_admin),
) -> dict:
    """
    Import ~160 Czech staple foods + restaurant chain items.
    Idempotent — upserts by name+source.
    """
    from scripts.seed_food_data import run_seed
    stats = await run_seed(db)
    return stats
