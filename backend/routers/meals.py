import asyncio
import json
import os
import statistics as pystats
from datetime import datetime, timezone
from typing import Literal, Optional

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    Query,
    Request,
    UploadFile,
    status,
)
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from middleware import rate_limit
from models.meal import Meal
from models.meal_protocol import MealProtocol
from routers.auth import get_current_user
from schemas.common import PaginatedResponse
from schemas.meal import (
    MEAL_SOURCE_AI,
    MEAL_SOURCE_MANUAL,
    MealCreate,
    MealRead,
    MealUpdate,
    SecondRiseDeclarationUpdate,
)
from services.delayed_absorption import (
    SOURCE_BOTH,
    SOURCE_DECLARED,
    SOURCE_DETECTED,
)
from schemas import meal_catalog as catalog_rules
from schemas.meal_catalog import MealCatalogFileV1, MealImportResponse
from services import meal_catalog_io, storage_service
from services.meal_service import MealService
from utils.file_magic import is_photo_image
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/meals", tags=["meals"])


def _service(db: AsyncSession = Depends(get_db)) -> MealService:
    return MealService(db)


@router.get(
    "/favorites",
    response_model=list[MealRead],
    summary="Oblíbená jídla",
    description="Vrátí všechna jídla označená jako oblíbená (is_favorite=True).",
    responses={200: {"description": "OK"}, 401: {"description": "Neautorizováno"}},
)
async def get_favorites(
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> list[MealRead]:
    meals = await service.get_favorites(current_user.id)
    return [MealRead.model_validate(m) for m in meals]


@router.get(
    "/recent",
    response_model=list[MealRead],
    summary="Naposledy použitá jídla",
    description="Vrátí až 8 unikátních jídel použitých v posledních 30 dnech, seřazených od nejnovějšího.",
    responses={200: {"description": "OK"}, 401: {"description": "Neautorizováno"}},
)
async def get_recent(
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> list[MealRead]:
    meals = await service.get_recent(current_user.id)
    return [MealRead.model_validate(m) for m in meals]


@router.get(
    "/stats",
    summary="M289: MIDI stats per meal (for catalog UI)",
)
async def meal_stats(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> list[dict]:
    """Return occurrence count, MIDI confidence, success rate per meal."""
    # All active meals for user
    meals_r = await db.execute(
        select(
            Meal.id,
            Meal.name,
            Meal.carbs_grams,
            # 2026-08-07: ruční zadání pizza efektu. Čte se z řádku jídla,
            # takže seznam katalogu nestojí ani o jeden dotaz navíc — plná
            # detekce (`detect_delayed_absorption`) načítá CGM křivky ke
            # každému protokolu a do seznamu N jídel nepatří.
            Meal.second_rise_declared,
            Meal.second_rise_delay_min,
            Meal.second_rise_source,
        )
        .where(Meal.user_id == current_user.id, Meal.is_active == True)  # noqa: E712
    )
    meals_list = meals_r.fetchall()
    if not meals_list:
        return []

    # Protocols grouped by meal_id
    proto_r = await db.execute(
        select(
            MealProtocol.meal_id,
            func.count(MealProtocol.id).label("total"),
            func.count(MealProtocol.id).filter(
                MealProtocol.success == True  # noqa: E712
            ).label("successful"),
            func.count(MealProtocol.id).filter(
                MealProtocol.outcome_evaluated == True  # noqa: E712
            ).label("evaluated"),
            # MU03: čitatel úspěšnosti = úspěšné MEZI vyhodnocenými.
            func.count(MealProtocol.id).filter(
                MealProtocol.outcome_evaluated == True,  # noqa: E712
                MealProtocol.success == True,  # noqa: E712
            ).label("successful_evaluated"),
            func.max(MealProtocol.created_at).label("last_eaten"),
        )
        .where(MealProtocol.user_id == current_user.id)
        .group_by(MealProtocol.meal_id)
    )
    proto_map: dict = {}
    for row in proto_r.fetchall():
        if row.meal_id:
            proto_map[row.meal_id] = {
                "total": row.total,
                "successful": row.successful,
                "evaluated": row.evaluated,
                "successful_evaluated": row.successful_evaluated,
                "last_eaten": row.last_eaten.date().isoformat() if row.last_eaten else None,
            }

    # MIDI averages for meals with ≥3 successful protocols
    midi_r = await db.execute(
        select(MealProtocol.meal_id, MealProtocol.actions)
        .where(
            MealProtocol.user_id == current_user.id,
            MealProtocol.success == True,  # noqa: E712
            MealProtocol.shared_bolus == False,  # noqa: E712
        )
    )
    midi_doses: dict[int, list] = {}
    for row in midi_r.fetchall():
        if not row.meal_id:
            continue
        boluses = [a.get("amount", 0) for a in (row.actions or []) if a.get("type") == "bolus"]
        if boluses:
            midi_doses.setdefault(row.meal_id, []).append(boluses[0])

    # Pizza effect detection (simplified — check for second doses)
    pizza_r = await db.execute(
        select(MealProtocol.meal_id)
        .where(
            MealProtocol.user_id == current_user.id,
            MealProtocol.second_rise_detected == True,  # noqa: E712
        )
    )
    pizza_ids = {r.meal_id for r in pizza_r.fetchall() if r.meal_id}

    result = []
    for meal in meals_list:
        stats = proto_map.get(meal.id, {})
        total = stats.get("total", 0)
        successful = stats.get("successful", 0)
        # ⭐ MU03 (2026-09-25, dřív AUD8-037): úspěšnost = úspěšné / VYHODNOCENÉ.
        # Dřív odpověď nesla jen `occurrence_count` (=total) a mobil dělil jím
        # ⇒ 5 úspěšných + 3 ještě nevyhodnocené = 63 % místo 100 %.
        # Nově `evaluated_count` + hotové `success_rate` (0–1); nic
        # vyhodnoceného ⇒ None = nevíme (⛔ ne 0 %). Staré klíče zůstávají.
        evaluated = stats.get("evaluated", 0)
        successful_evaluated = stats.get("successful_evaluated", 0)
        success_rate = (
            round(successful_evaluated / evaluated, 3) if evaluated > 0 else None
        )

        doses = midi_doses.get(meal.id, [])
        avg_midi = round(pystats.mean(doses), 1) if len(doses) >= 3 else None

        if len(doses) >= 5:
            conf = "high"
        elif len(doses) >= 3:
            conf = "medium"
        else:
            conf = "low"

        # ── pizza efekt: co appka viděla vs. co řekl uživatel ────────────────
        # `delayed_absorption` zůstává tím, co UI ukazuje jako příznak — nově
        # ale s ohledem na uživatele: jeho výrok má přednost (i to „nemá").
        # `..._source` musí jít vidět všude, kde se pizza efekt zobrazuje,
        # jinak by seznam tvrdil „naměřeno", i když to jen někdo napsal.
        _pizza_detected = meal.id in pizza_ids
        _declared = meal.second_rise_declared
        if _declared is None:
            _pizza_effective = _pizza_detected
            _pizza_source = SOURCE_DETECTED if _pizza_detected else None
        else:
            _pizza_effective = _declared
            if _declared and _pizza_detected:
                _pizza_source = SOURCE_BOTH
            else:
                _pizza_source = meal.second_rise_source or SOURCE_DECLARED

        result.append({
            "meal_id": meal.id,
            "meal_name": meal.name,
            "carbs_grams": meal.carbs_grams,
            "occurrence_count": total,
            "successful_count": successful,
            "evaluated_count": evaluated,
            "success_rate": success_rate,
            "midi_confidence": conf,
            "avg_midi": avg_midi,
            "last_eaten": stats.get("last_eaten"),
            "delayed_absorption": _pizza_effective,
            "delayed_absorption_source": _pizza_source,
            "delayed_absorption_delay_min": meal.second_rise_delay_min,
            # Naměřený stav zvlášť — ať UI umí ukázat „vy říkáte ano,
            # měření zatím nic" bez druhého kola dotazů.
            "delayed_absorption_detected": _pizza_detected,
        })

    return result


@router.get(
    "/search",
    response_model=list[MealRead],
    summary="Hledat jídla",
    description="Vyhledá jídla podle jména nebo aliasu. Minimálně 2 znaky, diakritika ignorována.",
    responses={
        200: {"description": "Výsledky hledání"},
        400: {"description": "Hledaný výraz je příliš krátký (min 2 znaky)"},
        401: {"description": "Neautorizováno"},
    },
)
async def search_meals(
    q: str = Query(min_length=2, description="Hledaný výraz (min 2 znaky)"),
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> list[MealRead]:
    meals = await service.search(q, current_user.id)
    return [MealRead.model_validate(m) for m in meals]


# ═══════════════════════════════════════════════════════════════════════════
# T2-B / T1-34 (2026-09-29): IMPORT a EXPORT katalogu (JSON formát v1)
#
# 🗣️ Majitel: katalog připravený přes AI mimo appku, „striktně tak, aby to
# nemohla být zbraň proti naší aplikaci". Formát a pravidla:
# docs/tester1/FORMAT-KATALOG-JSON.md, schemas/meal_catalog.py.
#
# ⚠️ Registrace PŘED `/{meal_id}` — jinak by GET /meals/export spolkla
# parametrická routa (hlídá tests/test_route_shadowing_2026_09.py).
# ═══════════════════════════════════════════════════════════════════════════

#: Strop importů na uživatele: 10 požadavků / 10 min (náhled + import + oprava
#: se vejdou; zacyklený klient ne). Kbelík per UŽIVATEL — endpoint je za JWT.
IMPORT_RATE_MAX = 10
IMPORT_RATE_WINDOW_S = 600


def _import_error(status_code: int, code: str, message: str) -> HTTPException:
    return HTTPException(status_code=status_code, detail={"error": code, "message": message})


async def _read_body_capped(request: Request, limit: int) -> bytes:
    """Přečte tělo nejvýš do ``limit`` bajtů; víc ⇒ 413 (paměť serveru se
    nevyčerpá ani při lživém / chybějícím Content-Length)."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > limit:
        raise _import_error(
            status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "payload_too_large",
            f"Soubor je příliš velký (nejvýš {limit // 1024} KiB).",
        )
    buf = bytearray()
    async for chunk in request.stream():
        buf.extend(chunk)
        if len(buf) > limit:
            raise _import_error(
                status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "payload_too_large",
                f"Soubor je příliš velký (nejvýš {limit // 1024} KiB).",
            )
    return bytes(buf)


@router.post(
    "/import",
    response_model=MealImportResponse,
    summary="Import katalogu jídel z JSON (formát v1)",
    description=(
        "Tělo = soubor ve formátu `glucobite-meal-catalog` verze 1 "
        "(docs/tester1/FORMAT-KATALOG-JSON.md). Max 500 položek a 1 MiB. "
        "Výsledek PO POLOŽKÁCH: `created` / `skipped_duplicate` / `filled` / "
        "`rejected` + `reason_code` a český `reason`. Duplicity podle názvu "
        "(bez ohledu na velikost písmen) se přeskočí; `fill_empty=<index>` "
        "(opakovatelné) u vybraných duplicit doplní JEN prázdná pole, když sedí "
        "porce. `dry_run=true` nic nezapíše. Položky nesou `source='import'`, "
        "s `source=ai` (U5-1: návrh AI asistenta v telefonu) `source='ai'`; "
        "obálka formátu v1 je v obou případech stejná. Fotky se neimportují."
    ),
    responses={
        200: {"description": "Zpracováno (výsledek po položkách)"},
        401: {"description": "Neautorizováno"},
        413: {"description": "Soubor je větší než 1 MiB"},
        422: {"description": "Soubor jako celek neodpovídá formátu (verze, obálka, > 500 položek)"},
        429: {"description": "Příliš mnoho importů za sebou"},
    },
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/json": {
                "schema": MealCatalogFileV1.model_json_schema(),
            }},
        }
    },
)
async def import_meal_catalog(
    request: Request,
    dry_run: bool = Query(False, description="Jen vyhodnotit, nic nezapsat."),
    fill_empty: list[int] = Query(
        default=[],
        description="Indexy položek (od 0), u kterých se u duplicity doplní jen prázdná pole.",
    ),
    # U5-1 (12. 10. 2026): původ NOVĚ založených položek. Query parametr, ne
    # klíč obálky ⇒ formát v1 zůstává přísný (neznámý klíč = 422) a starý
    # server parametr ignoruje (uloží `import`). Neznámá hodnota = 422.
    source: Literal["import", "ai"] = Query(
        "import",
        description="Původ položek: `import` (soubor) nebo `ai` (návrh AI asistenta).",
    ),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> MealImportResponse:
    rate_limit._check(
        f"meals_import:{current_user.id}",
        max_requests=IMPORT_RATE_MAX,
        window_seconds=IMPORT_RATE_WINDOW_S,
    )
    if len(fill_empty) > catalog_rules.MAX_ITEMS:
        raise _import_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "too_many_items",
            f"Parametr fill_empty smí mít nejvýš {catalog_rules.MAX_ITEMS} hodnot.",
        )
    raw = await _read_body_capped(request, catalog_rules.MAX_BYTES)
    try:
        doc = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise _import_error(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "json_invalid",
            "Soubor není platný JSON (UTF-8).",
        )
    try:
        items = catalog_rules.validate_envelope(doc)
    except catalog_rules.ImportFormatError as e:
        raise _import_error(status.HTTP_422_UNPROCESSABLE_ENTITY, e.code, e.message)
    return await meal_catalog_io.import_catalog(
        db, current_user.id, items, fill_empty_indexes=fill_empty, dry_run=dry_run,
        source=source,
    )


@router.get(
    "/export",
    response_model=MealCatalogFileV1,
    summary="Export katalogu jídel do JSON (formát v1)",
    description=(
        "Všechna aktivní jídla ve stejném formátu jako import "
        "(`glucobite-meal-catalog` v1), bez fotek a interních id. "
        "Neznámé hodnoty = null."
    ),
    responses={200: {"description": "OK"}, 401: {"description": "Neautorizováno"}},
)
async def export_meal_catalog(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    from repositories.meal_repo import MealRepository

    meals = await MealRepository(db).list_all_active(current_user.id)
    return meal_catalog_io.build_export(meals)


@router.get(
    "/",
    response_model=PaginatedResponse[MealRead],
    summary="Seznam jídel",
    description="Stránkovaný seznam aktivních jídel. Filtrovat lze dle category_id a is_favorite.",
    responses={
        200: {"description": "OK"},
        401: {"description": "Neautorizováno"},
    },
)
async def list_meals(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    category_id: Optional[int] = Query(default=None, gt=0),
    is_favorite: Optional[bool] = Query(default=None),
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> PaginatedResponse[MealRead]:
    meals, total = await service.list_active(
        current_user.id,
        category_id=category_id,
        is_favorite=is_favorite,
        page=page,
        page_size=page_size,
    )
    return PaginatedResponse.build(
        items=[MealRead.model_validate(m) for m in meals],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.post(
    "/",
    response_model=MealRead,
    status_code=status.HTTP_201_CREATED,
    summary="Vytvořit jídlo",
    description="Přidá nové jídlo do katalogu. Klíč (key) musí být unikátní a ve formátu ^[a-z0-9_]+$.",
    responses={
        201: {"description": "Jídlo vytvořeno"},
        401: {"description": "Neautorizováno"},
        409: {"description": "Jídlo s tímto klíčem již existuje"},
        422: {"description": "Validační chyba"},
    },
)
async def create_meal(
    data: MealCreate,
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> MealRead:
    meal = await service.create(data, current_user.id)
    return MealRead.model_validate(meal)


@router.get(
    "/{meal_id}",
    response_model=MealRead,
    summary="Detail jídla",
    description="Vrátí detail jednoho jídla podle ID.",
    responses={
        200: {"description": "OK"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno"},
    },
)
async def get_meal(
    meal_id: int,
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> MealRead:
    meal = await service.get_or_404(meal_id, current_user.id)
    return MealRead.model_validate(meal)


@router.put(
    "/{meal_id}",
    response_model=MealRead,
    summary="Upravit jídlo",
    description=(
        "Aktualizuje název, kategorii, porci nebo poznámku jídla. "
        "U5-1: `source='manual'` = člověk vědomě potvrdil / upravil makroživiny "
        "položky navržené AI (`source='ai'` → `manual`, štítek AI zmizí); "
        "u jiného původu se nic nemění. Vynechané pole = beze změny."
    ),
    responses={
        200: {"description": "Jídlo aktualizováno"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno"},
        422: {"description": "Validační chyba"},
    },
)
async def update_meal(
    meal_id: int,
    data: MealUpdate,
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> MealRead:
    await _potvrdit_ai_puvod(service, meal_id, current_user.id, data)
    meal = await service.update(meal_id, data, current_user.id)
    return MealRead.model_validate(meal)


async def _potvrdit_ai_puvod(
    service: MealService, meal_id: int, user_id: int, data: MealUpdate
) -> None:
    """U5-1 (rozhodnutí majitele 2): ``source='manual'`` v PUT = člověk vědomě
    potvrdil / upravil makroživiny položky navržené AI ⇒ ``ai`` → ``manual``.

    Změna se jen připraví v session; zapíše ji TENTÝŽ commit jako zbytek úpravy
    v ``MealService.update`` (chyba úpravy ⇒ nic se nezapíše). Jen VLASTNÍ
    položka (cizí / neexistující ⇒ nic; 404 vrátí ``update``) a jen z ``ai``
    (import, barcode… ⛔ nepřepisovat). Bez ``source`` v těle ⇒ nic."""
    if data.source != MEAL_SOURCE_MANUAL:
        return
    meal = await service.repo.get_by_id_any_state(meal_id, user_id)
    if meal is None or meal.source != MEAL_SOURCE_AI:
        return
    meal.source = MEAL_SOURCE_MANUAL
    await service.audit.log(
        action="meal.ai_confirmed",
        user_id=user_id,
        entity_type="meal",
        entity_id=meal.id,
        old_value={"source": MEAL_SOURCE_AI},
        new_value={"source": MEAL_SOURCE_MANUAL},
    )


@router.delete(
    "/{meal_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Smazat jídlo",
    description="Soft delete — nastaví is_active=False. Historické meal events nejsou ovlivněny.",
    responses={
        204: {"description": "Smazáno"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno"},
    },
)
async def delete_meal(
    meal_id: int,
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> None:
    await service.delete(meal_id, current_user.id)


# ═══════════════════════════════════════════════════════════════════════════
# Fotka POLOŽKY KATALOGU (2026-09-23, migrace 0087)
#
# 🗣️ Přání majitele: „když už si někdo dělá nějaký katalog, tak ať se
# synchronizuje CELÝ kompletně, všechna data o každé položce včetně fotek."
#
# Do teď fotka položky katalogu žila ⛔ jen v telefonu → po odhlášení /
# přeinstalaci nenávratně pryč. Fotky ZAPSANÝCH jídel (meal_events) se
# přitom nahrávají i stahují — ⭐ tady je TENTÝŽ vzor (routers/meal_events.py:
# upload_meal_photo / get_meal_photo), ne druhý mechanismus:
#   • tentýž feature flag `enable_photo_upload` (503 fail-closed),
#   • tentýž strop 10 MB (413), tentýž Pillow decode → 415,
#   • táž izolace uživatelů: vlastnictví ověřuje `MealService.get_or_404`
#     PŘED čtením těla ⇒ cizí ID = 404 (ne 403 — žádné orákulum existence,
#     viz tests/test_multiuser_isolation.py),
#   • navíc 🔒 kontrola MAGIC BYTES (utils/file_magic, sdílené s labs) —
#     ⛔ příponě ani Content-Type od klienta se nevěří.
# ⛔ Bolusová matematika ani alarmová cesta se fotky netýkají.
# ═══════════════════════════════════════════════════════════════════════════

# Max velikost nahrávané fotky — stejný strop jako meal_events (chrání paměť).
_MAX_PHOTO_BYTES = 10 * 1024 * 1024  # 10 MB


def _require_photo_upload_enabled() -> None:
    """503, když je feature vypnutá (enable_photo_upload=false). Fail-closed."""
    if not settings.enable_photo_upload:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Nahrávání fotek je vypnuté (enable_photo_upload=false).",
        )


@router.post(
    "/{meal_id}/photo",
    response_model=MealRead,
    summary="Nahrát fotku položky katalogu",
    description=(
        "Nahraje fotku k jídlu v katalogu (multipart/form-data, pole `file`). "
        "Server ověří magic bytes (JPEG/PNG/WebP), zmenší (max 1024 px), uloží "
        "jako šifrovaný WebP do upload_dir/{user_id}/meals/{meal_id}.webp a "
        "nastaví photo_path. Max 10 MB. Za flagem enable_photo_upload (jinak 503)."
    ),
    responses={
        200: {"description": "Fotka uložena"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno (nebo není vaše)"},
        413: {"description": "Fotka je příliš velká (max 10 MB)"},
        415: {"description": "Nepodporovaný / poškozený obrázek"},
        503: {"description": "Nahrávání fotek je vypnuté / úložiště teď nejde (zkuste znovu)"},
    },
)
async def upload_catalog_photo(
    meal_id: int,
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> MealRead:
    _require_photo_upload_enabled()
    # Ověř vlastnictví (404, pokud jídlo nepatří current_userovi) PŘED čtením dat.
    await service.get_or_404(meal_id, current_user.id)

    # Bounded read — max 10 MB + 1 B; víc = 413 (klient nevyčerpá paměť serveru).
    raw = await file.read(_MAX_PHOTO_BYTES + 1)
    if len(raw) > _MAX_PHOTO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail="Fotka je příliš velká (max 10 MB).",
        )
    if not raw:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Prázdný soubor.",
        )
    # 🔒 Magic bytes: JPEG/PNG/WebP podle OBSAHU. Přípona ani Content-Type
    # od klienta nerozhodují (`photo.jpg` s textem uvnitř = 415).
    if not is_photo_image(raw):
        logger.warning(
            "catalog_photo.bad_magic",
            meal_id=meal_id,
            user_id=current_user.id,
            declared=file.content_type,
        )
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Nepodporovaný typ souboru (povoleno: JPEG, PNG, WebP).",
        )

    # Pillow (resize + WebP + Fernet) je CPU-bound → mimo event loop.
    # Poškozený obrázek (správný magic, špatný zbytek) ⇒ InvalidPhotoError → 415;
    # cokoli jiného (úložiště, šifrování) ⇒ 503 (V4-7).
    # Klientskému názvu souboru se nevěří (cesta = user_id + meal_id).
    try:
        rel_path = await asyncio.to_thread(
            storage_service.save_catalog_photo, current_user.id, meal_id, raw
        )
    except storage_service.InvalidPhotoError as e:
        logger.warning(
            "catalog_photo.decode_failed", meal_id=meal_id, error=str(e)[:200]
        )
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Nepodporovaný nebo poškozený obrázek.",
        )
    except Exception as e:
        # V4-7 (V4-G Předat 1, vlna V5-C; obdoba FOOD03 u fotek jídel):
        # chyba ÚLOŽIŠTĚ (šifrovací klíč, plný disk, práva) ⛔ není „vadný
        # obrázek". 415 by telefon četl jako trvalou vadu a fotku z fronty
        # zahodil; 503 = přechodné, zkusí to znovu.
        logger.error(
            "catalog_photo.store_failed",
            meal_id=meal_id,
            error_type=type(e).__name__,
            error=str(e)[:200],
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Fotku se teď nepodařilo uložit, zkuste to později.",
        )

    meal = await service.set_photo_path(meal_id, current_user.id, rel_path)
    return MealRead.model_validate(meal)


@router.get(
    "/{meal_id}/photo",
    summary="Stáhnout fotku položky katalogu",
    description=(
        "Vrátí WebP fotku jídla z katalogu (user-scoped). 404 když fotka není "
        "nebo jídlo není vaše. Za flagem enable_photo_upload (jinak 503)."
    ),
    responses={
        200: {"description": "WebP fotka", "content": {"image/webp": {}}},
        401: {"description": "Neautorizováno"},
        404: {"description": "Fotka / jídlo nenalezeno"},
        503: {"description": "Nahrávání fotek je vypnuté"},
    },
)
async def get_catalog_photo(
    meal_id: int,
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> Response:
    _require_photo_upload_enabled()
    # get_or_404 ověří vlastnictví (user-scoped) i existenci jídla.
    meal = await service.get_or_404(meal_id, current_user.id)
    if not meal.photo_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="K tomuto jídlu není fotka.",
        )
    abs_path = storage_service.get_catalog_photo_path(current_user.id, meal_id)
    if not os.path.exists(abs_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Soubor fotky nenalezen.",
        )
    # D-02: soubor je na disku Fernet-šifrovaný → načti + DEŠIFRUJ mimo event loop.
    data = await asyncio.to_thread(
        storage_service.read_catalog_photo_bytes, current_user.id, meal_id
    )
    return Response(content=data, media_type="image/webp")


@router.delete(
    "/{meal_id}/photo",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Odebrat fotku položky katalogu",
    description=(
        "Smaže fotku jídla z katalogu (soubor + photo_path=NULL). Idempotentní: "
        "jídlo bez fotky vrátí také 204. Jídlo samotné zůstává. "
        "Za flagem enable_photo_upload (jinak 503)."
    ),
    responses={
        204: {"description": "Fotka odebrána (nebo už nebyla)"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno (nebo není vaše)"},
        503: {"description": "Nahrávání fotek je vypnuté"},
    },
)
async def delete_catalog_photo(
    meal_id: int,
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> None:
    _require_photo_upload_enabled()
    # Vlastnictví PŘED jakýmkoli sáhnutím na disk (cizí jídlo ⇒ 404).
    await service.get_or_404(meal_id, current_user.id)
    await asyncio.to_thread(
        storage_service.delete_catalog_photo, current_user.id, meal_id
    )
    await service.set_photo_path(meal_id, current_user.id, None)


# ═══════════════════════════════════════════════════════════════════════════
# Pizza efekt (druhý vzestup) — RUČNÍ ZADÁNÍ + PRŮHLEDNOST (2026-08-07)
#
# Automatická detekce chce ≥3 vyhodnocené protokoly NA JEDNO jídlo. Kdo má
# pizzu rozepsanou po pizzeriích, ten se toho prahu nedočká a appka mlčí —
# a hlavně mu nikdy neřekne PROČ mlčí. Tyhle dva endpointy řeší obojí:
# uživatel smí svoje vědění zapsat, a vidí, kolik dat appce ještě chybí.
#
# ⛔ Do VÝŠE dávky to nevstupuje. Rozbor: services/delayed_absorption.py.
# ═══════════════════════════════════════════════════════════════════════════


def _second_dose_portion_context(
    meal, portions: float | None,
) -> tuple[float | None, float | None]:
    """Kontext porce pro přepočet DRUHÉ (pizza) dávky — nebo `(None, None)`.

    ⛔ ŽÁDNÁ NOVÁ MATEMATIKA. Násobitel počítá TÁŽ funkce, kterou k tomu
    používá bolus kalkulačka (`_resolve_portion_multiplier`), a reference je
    TÁŽ katalogová porce. Kdyby se tu počítalo vlastním vzorcem, rozešlo by se
    to s `/bolus-calculator/suggest` a dvě místa by o téže porci tvrdila
    každé něco jiného.

    Fail-closed: když násobitel nelze bezpečně určit (chybí katalogová porce,
    nesedí jednotky, poměr nad stropem), vrací se `(None, None)` → volající
    dostane dosavadní nepřepočtený průměr s `second_dose_basis =
    "unscaled_no_portion_context"`, tedy VIDITELNĚ neškálované číslo.
    ⛔ Nikdy se nevrací samotná reference bez násobitele — to by vypadalo
    jako „přepočteno", aniž by se přepočítalo.
    """
    if portions is None:
        return None, None

    from services.bolus_calculator_service import (
        _is_finite_positive,
        _resolve_portion_multiplier,
    )

    catalog_portion_value = getattr(meal, "default_portion_value", None)
    # ⛔ Bez katalogové porce se normalizovat NEDÁ a ⛔ 1.0 se NEDOSAZUJE (to je
    # vědomá odchylka druhé dávky od první — viz „TŘI VĚDOMÉ ODCHYLKY" v
    # meal_protocol_service). `_resolve_portion_multiplier` by tu uměl vrátit
    # `legacy_no_catalog`, což je pro PRVNÍ dávku v pořádku, ale pro druhou by
    # to byl násobitel bez reference → končíme rovnou.
    if not _is_finite_positive(catalog_portion_value):
        return None, None

    multiplier, _basis = _resolve_portion_multiplier(
        portions=float(portions),
        # Mobil jednotku neposílá (stejně jako u `/suggest`) — katalog je
        # jediný zdroj pravdy a klient bere jednotku z TÉHOŽ jídla.
        portion_unit=None,
        catalog_portion_unit=getattr(meal, "default_portion_unit", None),
        catalog_portion_value=catalog_portion_value,
    )
    if multiplier is None:
        return None, None
    return multiplier, catalog_portion_value


@router.get(
    "/{meal_id}/delayed-absorption",
    summary="Pizza efekt u jídla — co appka naměřila + co řekl uživatel",
    description=(
        "Sladěný pohled: výsledek (`detected`, `suggested_notification_delay_min`, "
        "`source`, `status`), samostatně `declared` a `measured`, a `transparency` "
        "s tím, kolik dat automatické detekci ještě chybí.\n\n"
        "`portions` (volitelné, 2026-09-22) = KOLIK toho pacient snědl. Když se "
        "pošle, vrátí se `avg_second_dose` PŘEPOČTENÝ na tuhle porci a "
        "`second_dose_basis='scaled_to_portion'` — stejným výpočtem, jaký dělá "
        "`/bolus-calculator/suggest`. Bez něj se chová přesně jako dřív "
        "(`unscaled_no_portion_context`). Slouží připomínce pizza efektu, když "
        "uživatel po naplánování změní porci."
    ),
    responses={
        200: {"description": "OK"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno"},
        422: {"description": "Porce mimo meze"},
    },
)
async def get_meal_delayed_absorption(
    meal_id: int,
    portions: Optional[float] = Query(
        None,
        gt=0,
        le=2000,
        description="Snědené množství v katalogové jednotce jídla.",
    ),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> dict:
    meal = await service.get_or_404(meal_id, current_user.id)
    from services.meal_protocol_service import detect_delayed_absorption

    portion_multiplier, catalog_portion_value = _second_dose_portion_context(
        meal, portions,
    )
    pizza = await detect_delayed_absorption(
        db,
        current_user.id,
        meal_id,
        portion_multiplier=portion_multiplier,
        catalog_portion_value=catalog_portion_value,
    )
    # ⭐ B8.4 bod 5 (2. 10. 2026): „druhá dávka nad 40 % TDD" i po přepočtu
    # porce (mobil se ptá sem). Jen informace; TDD neznámý / chyba ⇒ bez ní.
    from services.meal_protocol_service import pridej_tdd40

    try:
        from services.bolus_calculator_service import _get_avg_tdd

        tdd = await _get_avg_tdd(db, current_user.id)
    except Exception:  # noqa: BLE001 — informace nesmí shodit detail jídla
        tdd = None
    return pridej_tdd40(pizza, tdd)


@router.put(
    "/{meal_id}/delayed-absorption",
    summary="Ručně zadat/zrušit pizza efekt u jídla",
    description=(
        "`has_second_rise=true` + `delay_min` = tohle jídlo má druhý vzestup. "
        "`false` = nemá ho (vědomé popření, ne prázdno). "
        "`null` = beru zpět, ať rozhoduje měření. "
        "`acknowledge_measurement=true` = viděl jsem, co appka naměřila, "
        "a zůstávám u svého — umlčí opakované hlášení rozporu, dokud se MĚŘENÍ "
        "nezmění. Vrací stejný pohled jako GET."
    ),
    responses={
        200: {"description": "Uloženo"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Jídlo nenalezeno"},
        422: {"description": "Zpoždění mimo meze 20–300 min"},
    },
)
async def set_meal_delayed_absorption(
    meal_id: int,
    data: SecondRiseDeclarationUpdate,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
    service: MealService = Depends(_service),
) -> dict:
    from services import delayed_absorption as da
    from services.meal_protocol_service import (
        _detect_from_protocols,
        detect_delayed_absorption,
    )

    meal = await service.get_or_404(meal_id, current_user.id)

    if data.has_second_rise is None:
        # „Beru zpět." Deklarace se MAŽE celá včetně stopy o rozhodnutí —
        # od téhle chvíle rozhoduje měření a případný budoucí rozpor je
        # nová informace, na kterou se má appka znovu zeptat.
        meal.second_rise_declared = None
        meal.second_rise_delay_min = None
        meal.second_rise_source = None
        meal.second_rise_declared_at = None
        meal.second_rise_reviewed_delay_min = None
        meal.second_rise_reviewed_at = None
        await db.commit()
        return await detect_delayed_absorption(db, current_user.id, meal_id)

    # Naměřený stav si vyžádáme ZVLÁŠŤ (bez deklarace), protože ho potřebujeme
    # ke dvěma věcem: určit původ uložené hodnoty a zapsat „tohle už uživatel
    # viděl". Deklarace by nám ho v tu chvíli přebila.
    measured = await _detect_from_protocols(db, current_user.id, meal_id)

    delay = da.clamp_declared_delay(data.delay_min) if data.has_second_rise else None

    # PŮVOD: když se zadané číslo shoduje s tím, co appka naměřila, je to
    # příjem NAŠÍ hodnoty (uživatel klepl na „přijmout naměřené"), ne jeho
    # vlastní odhad. Zapsat 'declared' by bylo nepřesné — a přesně o tom
    # tenhle sloupec je (viz rescue_events.carbs_source: hodnota bez kontextu
    # lže). Neshoda i prázdný čas = 'declared'.
    measured_delay = measured.get("suggested_notification_delay_min")
    if (
        data.has_second_rise
        and delay is not None
        and measured.get("detected")
        and measured_delay == delay
    ):
        meal.second_rise_source = da.SOURCE_DETECTED
    else:
        meal.second_rise_source = da.SOURCE_DECLARED

    meal.second_rise_declared = data.has_second_rise
    meal.second_rise_delay_min = delay
    meal.second_rise_declared_at = datetime.now(timezone.utc)

    if data.acknowledge_measurement:
        meal.second_rise_reviewed_delay_min = da.review_key_for(measured)
        meal.second_rise_reviewed_at = datetime.now(timezone.utc)
    else:
        # Nové zadání bez potvrzení = uživatel měření neviděl → ať se appka
        # klidně ozve, pokud si to s ním nesedne.
        meal.second_rise_reviewed_delay_min = None
        meal.second_rise_reviewed_at = None

    await db.commit()

    view = da.reconcile(
        measured=measured,
        declared=da.DeclaredSecondRise(
            has_second_rise=meal.second_rise_declared,
            delay_min=meal.second_rise_delay_min,
            source=meal.second_rise_source,
            declared_at=meal.second_rise_declared_at,
            reviewed_delay_min=meal.second_rise_reviewed_delay_min,
            reviewed_at=meal.second_rise_reviewed_at,
        ),
    )
    logger.info(
        "meal.second_rise_declared",
        meal_id=meal_id,
        user_id=current_user.id,
        has_second_rise=data.has_second_rise,
        delay_min=delay,
        source=meal.second_rise_source,
        status=view["status"],
    )
    return view
