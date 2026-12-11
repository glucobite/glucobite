"""
Dohledové centrum (interní admin dashboard) — HTTP router.

Prefix: ``/api/internal/admin-dashboard/v1``. Additivní, read-only (jediný
povolený write = POST /audit-events). NESAHÁ na klinickou cestu.

FÁZE F1: /overview + /system + /audit-events + audit action typy (spec §5).

Auth (spec §2): dedikovaný service credential (ODDĚLENÝ od STATUS_API_KEY,
samostatná rotace, není v browseru) + doložená admin identita (is_admin).
Fail-closed: 401 ``unauthenticated`` (chybějící/špatný credential nebo
nepřihlášený), 403 ``admin_required`` (ne-admin). Konkrétní secret lifecycle
a mechanismus MUSÍ projít backend security review (spec §2/§12).
"""
from __future__ import annotations

import secrets
from typing import Literal, Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from routers.auth import get_current_user
from services.admin_dashboard_service import (
    get_accounts_consents,
    get_app_errors,
    get_foods_not_found,
    get_history_accounts,
    get_history_ingest,
    get_history_model_a_shadow,
    get_history_shadow_aggregate,
    get_ingest_health,
    get_model_a_shadow,
    get_model_a_status,
    get_models,
    get_overview,
    get_patient_ops,
    get_shadow_aggregate,
    get_study_summary,
    get_system,
)
from services.audit_service import AuditService

router = APIRouter(
    prefix="/api/internal/admin-dashboard/v1",
    tags=["admin-dashboard"],
)

# ── Audit action typy (spec §5) — bez nové tabulky ──────────────────────
AUDIT_LOGIN = "admin_dashboard.login"
AUDIT_LOGIN_FAILED = "admin_dashboard.login_failed"
AUDIT_LOGOUT = "admin_dashboard.logout"
AUDIT_VIEW = "admin_dashboard.view"
AUDIT_ACCESS_DENIED = "admin_dashboard.access_denied"
_AUDIT_ACTIONS = frozenset({
    AUDIT_LOGIN, AUDIT_LOGIN_FAILED, AUDIT_LOGOUT, AUDIT_VIEW, AUDIT_ACCESS_DENIED,
})

# Section allowlist (spec §4.7/§5). Volný text NEPŘÍPUSTNÝ.
_SECTIONS = frozenset({
    "overview", "system", "models", "model_a", "shadow", "accounts_consents",
    "errors",  # 0065 — diagnostika chyb aplikace
    "patients",  # 2026-08 — per-pacientský provozní dohled
    "foods",  # U7-7 (15. 10. 2026) — „Potraviny: co lidé nenajdou"
})
_AUDIT_ENTITY = "admin_dashboard_section"

_NO_STORE = {"Cache-Control": "no-store"}


def _client_ip(request: Request) -> Optional[str]:
    """IP klienta (backend ji odvozuje, klient nesmí zadat — spec §4.7).
    Bez hostname; zkráceno."""
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()[:64]
    return request.client.host[:64] if request.client else None


async def require_service_and_admin(
    x_service_key: Optional[str] = Header(None, alias="X-Dashboard-Service-Key"),
    current_user=Depends(get_current_user),
):
    """Fail-closed brána: platný dedikovaný service credential + admin identita.

    - service credential NENÍ STATUS_API_KEY (spec §2), prázdný default =
      endpoint je 401 dokud není v .env (fail-closed);
    - ``get_current_user`` řeší 401 pro nepřihlášeného (auth scheme);
    - ne-admin → 403 ``admin_required``.

    POZN. pro security review (spec §2/§12): udělat service credential striktně
    VNĚJŠÍ hranou (kontrola PŘED resolucí uživatele) + secret lifecycle/rotace
    jsou předmětem review. Nyní se obojí VYNUCUJE (obojí musí projít)."""
    key = settings.admin_dashboard_service_key
    if not key or not (x_service_key and secrets.compare_digest(x_service_key, key)):
        raise HTTPException(status_code=401, detail="unauthenticated", headers=_NO_STORE)
    if not getattr(current_user, "is_admin", False):
        raise HTTPException(status_code=403, detail="admin_required", headers=_NO_STORE)
    return current_user


@router.get("/overview", summary="Dohledové centrum: lehké shrnutí pro první render")
async def overview(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_overview(db)


@router.get("/system", summary="Dohledové centrum: sanitizovaný ops + ingest freshness")
async def system(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_system(db)


# ⭐ 2026-09-18 — „k-anon" / „k=5 suppressed" ZMIZELO Z POPISKŮ ENDPOINTŮ,
# protože přestalo být pravda: majitel rozhodl práh k≥5 z celého dohledu
# SUNDAT a nahradit ho anonymizací (viz `services.admin_dashboard_service`,
# blok u `K_THRESHOLD`). ⛔ Popisek v OpenAPI, který slibuje ochranu, jež už
# neběží, je horší než žádný — čte ho i právník.
@router.get("/system/ingest-health", summary="Dohled: agregát zdraví ingestu per zdroj (anonymizovaný)")
async def system_ingest_health(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_ingest_health(db)


@router.get("/model-a/status", summary="Dohledové centrum: Model A runtime stav (model-a-status-v1)")
async def model_a_status(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_model_a_status(db)


@router.get("/model-a/shadow", summary="Dohledové centrum: Model A shadow agregáty (bez raw řádků)")
async def model_a_shadow(
    response: Response,
    window: Literal["24h", "7d", "30d"] = "24h",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_model_a_shadow(db, window)


@router.get("/model-a/shadow-aggregate", summary="Dohled: Model A shadow agregát přes uživatele (anonymizovaný)")
async def model_a_shadow_aggregate(
    response: Response,
    window: Literal["24h", "7d", "30d"] = "7d",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_shadow_aggregate(db, window)


@router.get("/models", summary="Dohledové centrum: karty A/B/C (manifest hash-allowlist)")
async def models(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_models(db)


@router.get("/accounts-consents", summary="Dohledové centrum: účty + consenty (anonymizované)")
async def accounts_consents(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_accounts_consents(db)


@router.get("/study/summary", summary="Dohled: provozní agregát studie (jen study_invite účty)")
async def study_summary(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    """Provozní přehled STUDIJNÍCH účtů (`created_via='study_invite'`): počty +
    denní řada náboru. JEN agregáty — žádné identifikátory osob, žádná zdravotní
    data. Kontrakt: docs/admin/KONTRAKT-POZADAVEK-STUDIE-SUMMARY. Read-only."""
    response.headers["Cache-Control"] = "no-store"
    return await get_study_summary(db)


@router.get(
    "/patients/ops",
    summary="Dohled: per-pacientský PROVOZNÍ stav (běží mu alarmy?) — bez PHI",
)
async def patients_ops(
    response: Response,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    """⭐ Jediná obrazovka, ze které se ráno pozná, jestli testerovi v noci
    fungovaly alarmy.

    Vrací per pacienta: kdy dorazila poslední CGM hodnota, **jak velká byla
    v noci největší díra**, jestli mu běží sledování na pozadí, jestli má
    oprávnění (notifikace / baterie / přesné budíky / přebití Nerušit),
    jestli vystřelila pojistka mrtvého muže, kdy naposledy dal telefon o sobě
    vědět a jakou má verzi APK.

    ⛔ ŽÁDNÁ ZDRAVOTNÍ DATA: jen časová razítka, délky děr v sekundách, počty
    a boolean příznaky. Ani jedna glykémie — ze zdravotních tabulek se čte
    výhradně sloupec ``glucose_readings.timestamp``.

    ⚠️ k≥5 se zde VĚDOMĚ neuplatňuje (viz docstring ``get_patient_ops``):
    otázka „funguje TOMUHLE člověku hypo alarm?" je z definice individuální.
    Osoba je zastoupena stabilním štítkem (``P-3f9a7c``), ne e-mailem ani ID.
    """
    response.headers["Cache-Control"] = "no-store"
    return await get_patient_ops(db)


@router.get(
    "/errors/top",
    summary="Dohled: co se v appce nejčastěji rozbíjí (agregát, bez PHI)",
)
async def errors_top(
    response: Response,
    window: Literal["7d", "30d", "60d", "90d"] = "7d",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    """Technický agregát z ``app_error_log`` (0065). Bez volného textu, bez
    user ID, bez kohortních veličin — viz docstring ``get_app_errors``."""
    response.headers["Cache-Control"] = "no-store"
    return await get_app_errors(db, window)


@router.get(
    "/foods/not-found",
    summary="Dohled: potraviny, které lidé nenajdou (agregát EAN / dotazů, bez uživatelů)",
)
async def foods_not_found(
    response: Response,
    top: int = Query(default=20, ge=1, le=100, description="Kolik položek na druh"),
    _admin=Depends(require_service_and_admin),
):
    """⭐ U7-7 (15. 10. 2026, BACKLOG „🧾 Zbytky B8" bod 2): top N nenalezených
    skenů EAN a textových hledání pro stránku dohledu „Potraviny".

    Stejná brána jako ostatní cesty dohledu (service key + ``is_admin``),
    ⛔ ne ``STATUS_API_KEY`` (ten chrání ``/api/v1/foods/ops/not-found``).
    Uvnitř jen ``food_lookup_service.nenalezeno_prehled`` — agregát bez
    user_id / IP / časů, bez DB. ⛔ Bez poplachů."""
    response.headers["Cache-Control"] = "no-store"
    return get_foods_not_found(top)


# ── F4: historické / trend endpointy ────────────────────────────────────

@router.get("/history/model-a-shadow", summary="Dohledové centrum: denní trend Model A shadow")
async def history_model_a_shadow(
    response: Response,
    window: Literal["7d", "30d", "60d", "90d"] = "7d",
    bucket: Literal["day"] = "day",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_history_model_a_shadow(db, window, bucket)


@router.get("/history/ingest", summary="Dohledové centrum: per-source denní flow ingestu")
async def history_ingest(
    response: Response,
    window: Literal["7d", "30d", "60d", "90d"] = "7d",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_history_ingest(db, window)


@router.get("/history/accounts", summary="Dohledové centrum: růst účtů/consentů (anonymizovaný)")
async def history_accounts(
    response: Response,
    window: Literal["7d", "30d", "60d", "90d"] = "30d",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_history_accounts(db, window)


@router.get(
    "/history/model-a-shadow-aggregate",
    summary="Dohled: denní Model A shadow AGREGÁT přes uživatele + rapid řez (anonymizovaný)",
)
async def history_model_a_shadow_aggregate(
    response: Response,
    window: Literal["7d", "30d", "60d", "90d"] = "7d",
    bucket: Literal["day"] = "day",
    db: AsyncSession = Depends(get_db),
    _admin=Depends(require_service_and_admin),
):
    response.headers["Cache-Control"] = "no-store"
    return await get_history_shadow_aggregate(db, window, bucket)


class AuditEventIn(BaseModel):
    """POST /audit-events (spec §4.7). ``extra=forbid`` → odmítne cokoli navíc
    (entity ID, old/new value, query string, referrer…). user ID a IP si
    backend odvodí sám, klient je NESMÍ zadat."""
    model_config = ConfigDict(extra="forbid")

    action: str
    section: str
    occurred_at: Optional[str] = None  # klient smí poslat; backend mu pro čas nedůvěřuje

    @field_validator("action")
    @classmethod
    def _v_action(cls, v: str) -> str:
        if v not in _AUDIT_ACTIONS:
            raise ValueError("action not allowed")
        return v

    @field_validator("section")
    @classmethod
    def _v_section(cls, v: str) -> str:
        if v not in _SECTIONS:
            raise ValueError("section not allowed")
        return v


@router.post("/audit-events", status_code=204, summary="Dohledové centrum: audit (jediný write)")
async def audit_event(
    payload: AuditEventIn,
    request: Request,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(require_service_and_admin),
):
    """Jediný povolený write side-effect. Ukládá jen: user ID (je-li známé),
    action, entity_type=admin_dashboard_section, allowlist section, IP,
    zkrácený user-agent. ŽÁDNÉ query parametry, metriky, PHI, tokeny, cookies
    ani service credential (spec §5)."""
    ua = (request.headers.get("user-agent") or "")[:200]
    await AuditService(db).log(
        action=payload.action,
        user_id=getattr(current_user, "id", None),
        entity_type=_AUDIT_ENTITY,
        entity_id=None,
        old_value=None,
        new_value={"section": payload.section},  # allowlist section, žádné PHI/metriky
        ip_address=_client_ip(request),
        user_agent=ua,
    )
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        raise HTTPException(status_code=503, detail="source_unavailable", headers=_NO_STORE)
    return Response(status_code=204, headers=_NO_STORE)
