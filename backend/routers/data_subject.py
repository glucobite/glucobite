"""Data-subject rights (GDPR — Codex nález D-04).

Tři endpointy nad ``DataSubjectService`` a jeho centrálním registrem
``OWNED_TABLES`` (JEDEN zdroj pravdy o všech user-owned datech):

  GET    /api/v1/data/export         → kompletní export dat uživatele (ZIP|JSON)
                                        s manifestem (verze, čas, tabulky + počty)
  POST   /api/v1/account/deactivate  → měkká, VRATNÁ deaktivace účtu
  DELETE /api/v1/account             → nevratné, kaskádové smazání účtu + dat
                                        (vyžaduje potvrzení v body: {"confirm": true})

Multi-user od začátku: vše přes ``Depends(get_current_user)``. KAŽDÁ operace
běží VÝHRADNĚ nad ``current_user`` — žádný ``user_id`` z requestu, žádný
cross-user přístup. Každá operace se auditně loguje ve službě
(``data.export`` / ``account.deactivated`` / ``account.deleted``) s důvěryhodnou
klientskou IP (``X-Real-IP`` od nginx — nepodvrhnutelná, viz
``middleware.rate_limit._client_ip``).

Router je záměrně tenký: veškerá data-subject logika (sestavení exportu,
revokace tokenů, FK-bezpečná kaskáda, mazání souborů, audit + commit) je ve
službě. Router jen vynucuje auth + potvrzení a streamuje odpověď.
"""
from __future__ import annotations

import os
from enum import Enum
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.background import BackgroundTask

from database import get_db
from middleware.rate_limit import _client_ip, account_delete_rate_limit
from routers.auth import get_current_user
from services.data_subject_service import DataSubjectService
from utils.errors import AppError
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["data-subject"])


# --------------------------------------------------------------------------- IO
class DataExportFormat(str, Enum):
    """Formát exportu. ZIP obsahuje i binární fotky jídel (files/), JSON je
    jeden dokument bez binárek."""

    zip = "zip"
    json = "json"


class DeactivateResponse(BaseModel):
    status: str = "deactivated"
    user_id: int


class AccountDeleteRequest(BaseModel):
    # Povinné explicitní potvrzení — destruktivní, NEVRATNÁ operace. Bez
    # `confirm: true` router vrátí 400 a nic nesmaže.
    confirm: bool = Field(
        default=False,
        description="Musí být true — potvrzení nevratného smazání účtu a všech dat.",
    )
    # AUD8-025 (2026-07-31): STEP-UP re-autentizace. Samotný bearer token
    # (TTL 60 min) na nevratné smazání VŠECH zdravotních dat nestačí — ukradený
    # token by stačil k likvidaci účtu. Heslo je jediné, co útočník s ukradeným
    # tokenem nemá. Pole je POVINNÉ (fail-closed).
    password: str = Field(
        ...,
        min_length=1,
        description=(
            "Aktuální heslo uživatele — znovuověření před nevratným smazáním. "
            "Neukládá se ani neloguje."
        ),
    )


class AccountDeleteResponse(BaseModel):
    status: str = "deleted"
    user_id: int
    total_rows: int
    files_deleted: int
    deleted: dict[str, int]
    # ⭐ V5-Z2 (V5-B Předat 3, SECOPS03) — ADITIVNÍ: kolik souborů smazat
    # nešlo (zůstaly v koši, dočistí je týdenní úklid). Mobil dnes čte jen
    # `files_deleted`; 0 = vše doloženě smazané. DK11: nic nezmizí potichu.
    files_cleanup_pending: int = 0
    # ⭐ K-F9-1 (F9-S, 25. 10. 2026) — ADITIVNÍ: měl uživatel darování dat?
    # ``None`` = nevíme (DK11). Výmaz se tím ⛔ neblokuje; appka nabízí
    # odvolání PŘEDEM (GET /donation/status → identity / last_sent_at).
    had_donation: Optional[bool] = None
    donation_revoked: Optional[bool] = None
    #: Datové balíčky ve schránce od neodvolané identity (zůstanou u výzkumu).
    donation_sent_not_revoked: Optional[int] = None


# --------------------------------------------------------------- deps / helpers
def _service(db: AsyncSession = Depends(get_db)) -> DataSubjectService:
    return DataSubjectService(db)


def _client_context(request: Request) -> tuple[Optional[str], Optional[str]]:
    """Kontext pro audit: důvěryhodná klientská IP (``X-Real-IP`` od nginx,
    nepodvrhnutelná — viz ``middleware.rate_limit._client_ip``) + oříznutý
    User-Agent (sloupec je String(500))."""
    ip = _client_ip(request)
    ua = request.headers.get("user-agent")
    return ip, (ua[:500] if ua else None)


def _safe_unlink(path: str) -> None:
    """Best-effort úklid dočasného ZIP souboru po odeslání odpovědi."""
    try:
        os.remove(path)
    except OSError:
        logger.warning("data.export.cleanup_failed", path=path)


# ------------------------------------------------------------------- endpoints
@router.get(
    "/data/export",
    summary="Export všech mých dat (GDPR)",
    description=(
        "Sestaví a stáhne KOMPLETNÍ export dat přihlášeného uživatele přes "
        "centrální registr `OWNED_TABLES`. Obsahuje manifest (verze schématu, "
        "čas, seznam tabulek + počty řádků, redigované sloupce) a account sekci. "
        "Formát `zip` (default) přikládá i fotky jídel; `json` je jeden dokument "
        "bez binárek. Tajné sloupce (tokeny, šifrované cizí přihlašovací údaje, "
        "hash hesla) jsou redigované. Auditně logováno jako `data.export`."
    ),
    responses={
        200: {"description": "Export soubor (application/zip nebo application/json)"},
        401: {"description": "Neautorizováno"},
    },
)
async def export_my_data(
    request: Request,
    fmt: DataExportFormat = Query(
        DataExportFormat.zip,
        alias="format",
        description="Formát exportu: 'zip' (vč. fotek) nebo 'json'.",
    ),
    current_user=Depends(get_current_user),
    service: DataSubjectService = Depends(_service),
):
    """GET /api/v1/data/export — kompletní export dat current_usera."""
    ip, ua = _client_context(request)

    if fmt == DataExportFormat.zip:
        tmp_path, filename, _summary = await service.export_all_zip(
            current_user, ip=ip, ua=ua
        )
        # FileResponse odstreamuje ZIP z disku (bounded paměť) a BackgroundTask
        # ho po odeslání smaže — soubor nezůstane v temp adresáři.
        return FileResponse(
            tmp_path,
            media_type="application/zip",
            filename=filename,
            background=BackgroundTask(_safe_unlink, tmp_path),
        )

    # 2026-09-21: JSON jde stejnou cestou jako ZIP — dočasný soubor na disku
    # (řádky streamované, bounded paměť), FileResponse ho odstreamuje a
    # BackgroundTask smaže. Dřív se celý dokument držel v paměti jako bytes.
    tmp_path, filename, _summary = await service.export_all_json(
        current_user, ip=ip, ua=ua
    )
    return FileResponse(
        tmp_path,
        media_type="application/json",
        filename=filename,
        background=BackgroundTask(_safe_unlink, tmp_path),
    )


@router.post(
    "/account/deactivate",
    response_model=DeactivateResponse,
    summary="Deaktivovat můj účet (vratné)",
    description=(
        "Měkká, VRATNÁ deaktivace účtu: nastaví `is_active=False` a revokuje "
        "všechny refresh tokeny. Zastaví login i budoucí sync (auth kontroluje "
        "`is_active`). Data zůstávají — účet lze znovu aktivovat. Auditně "
        "logováno jako `account.deactivated`."
    ),
    responses={
        200: {"description": "Účet deaktivován"},
        401: {"description": "Neautorizováno"},
    },
)
async def deactivate_my_account(
    request: Request,
    current_user=Depends(get_current_user),
    service: DataSubjectService = Depends(_service),
) -> DeactivateResponse:
    """POST /api/v1/account/deactivate — měkká, vratná deaktivace current_usera."""
    ip, ua = _client_context(request)
    await service.deactivate(current_user, ip=ip, ua=ua)
    return DeactivateResponse(user_id=current_user.id)


@router.delete(
    "/account",
    response_model=AccountDeleteResponse,
    summary="Smazat můj účet a všechna data (NEVRATNÉ)",
    description=(
        "NEVRATNÉ, kaskádové fyzické smazání účtu a VŠECH user-owned dat přes "
        "registr `OWNED_TABLES` (FK-bezpečné pořadí) + smazání souborů uživatele "
        "+ revokace/smazání tokenů. Audit `account.deleted` se zapíše PŘED "
        "smazáním (stopa přežije — `audit_logs.user_id` se vynuluje SET NULL). "
        "Operuje VÝHRADNĚ nad current_userem. VYŽADUJE potvrzení i STEP-UP "
        "znovuověření v body (`{\"confirm\": true, \"password\": \"…\"}`) — bez "
        "potvrzení 400, se špatným heslem 401; v obou případech se nic nesmaže. "
        "Vratnou alternativou je `POST /account/deactivate`."
    ),
    responses={
        200: {"description": "Účet a data nevratně smazány"},
        400: {"description": "Chybí potvrzení (confirm != true)"},
        401: {"description": "Neautorizováno / špatné heslo (step-up)"},
        429: {"description": "Příliš mnoho pokusů"},
    },
)
async def delete_my_account(
    body: AccountDeleteRequest,
    request: Request,
    _rl: None = Depends(account_delete_rate_limit),  # AUD8-025
    current_user=Depends(get_current_user),
    service: DataSubjectService = Depends(_service),
) -> AccountDeleteResponse:
    """DELETE /api/v1/account — nevratné smazání current_usera + dat. Vyžaduje
    `{"confirm": true, "password": "<aktuální heslo>"}`."""
    if not body.confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=AppError.CONFIRMATION_REQUIRED,
        )

    ip, ua = _client_context(request)
    # AUD8-025: STEP-UP re-autentizace PŘED čímkoli destruktivním. Neúspěch =
    # 401 + auditní stopa `account.delete_denied`; data zůstávají nedotčená.
    # Pořadí `confirm` → `password` je záměr: bez potvrzení se heslo vůbec
    # neověřuje (endpoint tak nejde použít jako orákulum na hesla).
    await service.require_password_reauth(current_user, body.password, ip=ip, ua=ua)
    # user.id si přečteme PŘED smazáním (po hard_delete je řádek pryč).
    uid = current_user.id
    result = await service.hard_delete(current_user, ip=ip, ua=ua)

    counts = result["deleted"]
    return AccountDeleteResponse(
        user_id=uid,
        total_rows=sum(counts.values()),
        files_deleted=result["files_deleted"],
        files_cleanup_pending=int(result.get("files_cleanup_pending") or 0),
        deleted=counts,
        had_donation=result.get("had_donation"),
        donation_revoked=result.get("donation_revoked"),
        donation_sent_not_revoked=result.get("donation_sent_not_revoked"),
    )
