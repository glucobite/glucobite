import asyncio
import os
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from fastapi.responses import Response
from pydantic import AwareDatetime
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from models.consent_purpose import ConsentPurpose
from routers.auth import get_current_user
from schemas.common import PaginatedResponse
from schemas.meal_event import MealEventCreate, MealEventRead, MealEventUpdate
from services import storage_service
from services.meal_event_service import MealEventService
from utils.consent_gate import require_consent
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/meal-events", tags=["meal-events"])

# F5: max velikost nahrávané fotky (chrání paměť před obřím uploadem).
_MAX_PHOTO_BYTES = 10 * 1024 * 1024  # 10 MB


def _service(db: AsyncSession = Depends(get_db)) -> MealEventService:
    return MealEventService(db)


@router.post(
    "/",
    response_model=MealEventRead,
    status_code=status.HTTP_201_CREATED,
    # D-01 consent-gate (care_analytics). NEBLOKUJÍCÍ dokud consent_enforced=False.
    dependencies=[Depends(require_consent(ConsentPurpose.CARE_ANALYTICS.value))],
    summary="Zaznamenat jídlo ★",
    description=(
        "Hlavní endpoint. Uloží meal event, zapíše do InfluxDB (best-effort), "
        "aktualizuje HA helpery (best-effort). "
        "Idempotentní — duplicitní request se stejným idempotency_key vrátí "
        "existující záznam bez duplikátu."
    ),
    responses={
        201: {"description": "Úspěšně uloženo"},
        401: {"description": "Neautorizováno"},
        422: {"description": "Validační chyba (čas v budoucnosti, starší než 7 dní, chybí meal_id i meal_name_override)"},
        429: {"description": "Rate limit — max 60/min"},
    },
)
async def create_meal_event(
    data: MealEventCreate,
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> MealEventRead:
    event = await service.create(data, current_user.id)
    return MealEventRead.model_validate(event)


@router.get(
    "/",
    response_model=PaginatedResponse[MealEventRead],
    summary="Historie jídel",
    description="Stránkovaný seznam meal eventů. Filtrovat lze dle časového rozsahu.",
    responses={
        200: {"description": "OK"},
        401: {"description": "Neautorizováno"},
    },
)
async def list_meal_events(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    from_dt: Optional[AwareDatetime] = Query(default=None, alias="from"),
    to_dt: Optional[AwareDatetime] = Query(default=None, alias="to"),
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> PaginatedResponse[MealEventRead]:
    events, total = await service.list_paginated(
        current_user.id,
        page=page,
        page_size=page_size,
        from_dt=from_dt,
        to_dt=to_dt,
    )
    return PaginatedResponse.build(
        items=[MealEventRead.model_validate(e) for e in events],
        total=total,
        page=page,
        page_size=page_size,
    )


@router.get(
    "/search",
    response_model=list[MealEventRead],
    summary="Hledat v historii jídel",
    description=(
        "H2: Vyhledá meal eventy podle názvu jídla nebo poznámky (ILIKE, "
        "diakritika se NEignoruje). Min 2 znaky. Slouží k nalezení i starší "
        "historie, která ještě není stažená v lokální DB mobilu."
    ),
    responses={
        200: {"description": "Výsledky hledání (newest first)"},
        401: {"description": "Neautorizováno"},
        422: {"description": "Hledaný výraz je příliš krátký (min 2 znaky)"},
    },
)
async def search_meal_events(
    q: str = Query(min_length=2, description="Hledaný výraz (min 2 znaky)"),
    limit: int = Query(default=50, ge=1, le=200),
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> list[MealEventRead]:
    events = await service.search(current_user.id, q, limit=limit)
    return [MealEventRead.model_validate(e) for e in events]


@router.get(
    "/{event_id}",
    response_model=MealEventRead,
    summary="Detail záznamu",
    description="Vrátí detail jednoho meal eventu.",
    responses={
        200: {"description": "OK"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Záznam nenalezen"},
    },
)
async def get_meal_event(
    event_id: int,
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> MealEventRead:
    event = await service.get_or_404(event_id, current_user.id)
    return MealEventRead.model_validate(event)


@router.put(
    "/{event_id}",
    response_model=MealEventRead,
    summary="Upravit záznam",
    description="Aktualizuje čas, porci nebo poznámku záznamu. Maximálně 7 dní zpět.",
    responses={
        200: {"description": "Aktualizováno"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Záznam nenalezen"},
        422: {"description": "Validační chyba"},
    },
)
async def update_meal_event(
    event_id: int,
    data: MealEventUpdate,
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> MealEventRead:
    event = await service.update(event_id, data, current_user.id)
    return MealEventRead.model_validate(event)


@router.delete(
    "/{event_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Smazat záznam",
    description="Soft delete — nastaví deleted_at. Hard delete probíhá automaticky po 90 dnech.",
    responses={
        204: {"description": "Smazáno"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Záznam nenalezen"},
    },
)
async def delete_meal_event(
    event_id: int,
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> None:
    await service.delete(event_id, current_user.id)


@router.post(
    "/{event_id}/duplicate",
    response_model=MealEventRead,
    status_code=status.HTTP_201_CREATED,
    summary="Zopakovat jídlo",
    description=(
        "Vytvoří kopii záznamu s aktuálním časem a novým idempotency_key. "
        "Použití: tlačítko 'Zopakovat poslední' v Quick Add."
    ),
    responses={
        201: {"description": "Duplikát vytvořen"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Zdrojový záznam nenalezen"},
    },
)
async def duplicate_meal_event(
    event_id: int,
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> MealEventRead:
    event = await service.duplicate(event_id, current_user.id)
    return MealEventRead.model_validate(event)


def _require_photo_upload_enabled() -> None:
    """503, když je feature vypnutá (enable_photo_upload=false). Fail-closed."""
    if not settings.enable_photo_upload:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Nahrávání fotek je vypnuté (enable_photo_upload=false).",
        )


@router.post(
    "/{event_id}/photo",
    response_model=MealEventRead,
    summary="Nahrát fotku jídla",
    description=(
        "F5: Nahraje fotku k meal eventu (multipart/form-data). Server ji zmenší "
        "(max 1024 px) a uloží jako WebP do upload_dir/{user_id}/{event_id}.webp, "
        "nastaví photo_path. Max 10 MB. Za flagem enable_photo_upload (jinak 503)."
    ),
    responses={
        200: {"description": "Fotka uložena"},
        401: {"description": "Neautorizováno"},
        404: {"description": "Záznam nenalezen"},
        413: {"description": "Fotka je příliš velká (max 10 MB)"},
        415: {"description": "Nepodporovaný / poškozený obrázek"},
        503: {"description": "Nahrávání fotek je vypnuté / dočasná chyba úložiště"},
    },
)
async def upload_meal_photo(
    event_id: int,
    file: UploadFile = File(...),
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> MealEventRead:
    _require_photo_upload_enabled()
    # Ověř vlastnictví (404, pokud event nepatří current_userovi) PŘED čtením dat.
    await service.get_or_404(event_id, current_user.id)

    # Bounded read — přečteme max 10 MB + 1 B; když je toho víc, odmítneme
    # (klient nemůže vyčerpat paměť serveru obřím uploadem).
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

    # Pillow (resize + WebP) je CPU-bound → mimo event loop. Nevalidní/poškozený
    # obrázek vyhodí výjimku → 415. Klientskému názvu souboru se nevěří (cesta
    # se odvozuje z user_id + event_id ve storage_service).
    # FOOD03 (audit 2026-09-23): 415 JEN pro neplatný obrázek. Chyba šifrování /
    # zápisu na disk je chyba serveru ⇒ 503, mobil fotku nechá ve frontě a zkusí
    # znovu (415 by ji v telefonu natrvalo zahodil — DK11 „nic nezmizí potichu").
    try:
        rel_path = await asyncio.to_thread(
            storage_service.save_meal_photo, current_user.id, event_id, raw
        )
    except storage_service.InvalidPhotoError as e:
        logger.warning(
            "meal_photo.decode_failed", event_id=event_id, error=str(e)[:200]
        )
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail="Nepodporovaný nebo poškozený obrázek.",
        )
    except Exception as e:  # cokoli jiného = přechodná chyba serveru
        logger.error(
            "meal_photo.store_failed",
            event_id=event_id,
            error_type=type(e).__name__,
            error=str(e)[:200],
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Fotku se teď nepodařilo uložit, zkuste to později.",
        )

    event = await service.set_photo_path(event_id, current_user.id, rel_path)
    return MealEventRead.model_validate(event)


@router.get(
    "/{event_id}/photo",
    summary="Stáhnout fotku jídla",
    description=(
        "F5: Vrátí WebP fotku meal eventu (user-scoped). 404 když fotka není. "
        "Za flagem enable_photo_upload (jinak 503)."
    ),
    responses={
        200: {"description": "WebP fotka", "content": {"image/webp": {}}},
        401: {"description": "Neautorizováno"},
        404: {"description": "Fotka / záznam nenalezen"},
        503: {"description": "Nahrávání fotek je vypnuté"},
    },
)
async def get_meal_photo(
    event_id: int,
    current_user=Depends(get_current_user),
    service: MealEventService = Depends(_service),
) -> Response:
    _require_photo_upload_enabled()
    # get_or_404 ověří vlastnictví (user-scoped) i existenci eventu.
    event = await service.get_or_404(event_id, current_user.id)
    if not event.photo_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="K tomuto záznamu není fotka.",
        )
    abs_path = storage_service.get_meal_photo_path(current_user.id, event_id)
    if not os.path.exists(abs_path):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Soubor fotky nenalezen.",
        )
    # D-02: soubor je na disku Fernet-šifrovaný → načti + DEŠIFRUJ, ať mobil
    # dostane plaintext WebP (přechodné čtení: legacy nešifrované soubory
    # projdou beze změny). Čtení+decrypt je synchronní → mimo event loop.
    data = await asyncio.to_thread(
        storage_service.read_meal_photo_bytes, current_user.id, event_id
    )
    return Response(content=data, media_type="image/webp")
