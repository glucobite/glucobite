"""Diagnostická telemetrie chyb aplikace (``app_error_log``, migrace 0065).

    POST /api/v1/app-errors            — dávkový ingest (opt-in, consent-gated)
    GET  /api/v1/app-errors/summary    — „co se nejčastěji rozbíjí" (agregace;
                                          group_by=device|manufacturer|os|os_sdk
                                          odpovídá na „která zařízení / od které
                                          verze systému")
    GET  /api/v1/app-errors/recent     — posledních N chyb (detail dešifrovaný)
    DELETE /api/v1/app-errors          — smaž MOJI diagnostiku (odvolání)

⛔ **Souhlas.** Ingest visí na ``require_diagnostics_consent`` — účel
``analytics_diagnostics``, **fail-closed a nezávisle na ``consent_enforced``**.
Bez uděleného souhlasu vrací 403 ``consent_required:analytics_diagnostics`` a
neuloží se NIC. Klient tenhle stav pozná a frontu zahodí (neposílá dokola).

Čtení (summary/recent) je user-scoped a souhlasem podmíněné NENÍ — vlastní
uložená data smí uživatel vidět (a smazat) i po odvolání souhlasu.

🖥️ **DRUHÝ KANÁL — SERVEROVÉ CHYBY (0068).** Do téže tabulky zapisuje i backend
sám (``utils/logging_telemetry.py``): neošetřené výjimky, ``logger.error`` a
selhání schedulerů/pollerů. Tenhle router s tím nemá nic společného a ZÁMĚRNĚ:

  * serverové řádky mají ``user_id IS NULL``, takže je user-scoped dotazy níž
    (``== current_user.id``) nikdy nevrátí ani nesmažou — uživatel je nevidí,
    protože to není jeho diagnostika, ale provozní log provozovatele;
  * nechodí přes tenhle ingest, takže se jich netýká ani consent gate, ani
    rate limit (nemají klienta, který by je posílal);
  * čte je jen dohled přes ``/api/internal/admin-dashboard/v1/errors/top``.

Proč serverové chyby NESPADAJÍ pod ``analytics_diagnostics`` (a co se za tu
výjimku platí) je celé rozepsané v docstringu ``utils/logging_telemetry.py``.
"""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from middleware.rate_limit import app_errors_rate_limit
from routers.auth import get_current_user
from schemas.app_error import (
    AppErrorRead,
    AppErrorsBatchCreate,
    AppErrorsBatchResponse,
    AppErrorsListResponse,
    AppErrorsSummaryResponse,
)
from services.app_error_service import AppErrorService
from utils.diagnostics_consent import require_diagnostics_consent
from utils.field_crypto import decrypt_json
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/app-errors", tags=["app-errors"])


def _service(db: AsyncSession = Depends(get_db)) -> AppErrorService:
    return AppErrorService(db)


@router.post(
    "",
    response_model=AppErrorsBatchResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Batch ingest chyb aplikace (opt-in diagnostika)",
    description=(
        "Dávka chyb z mobilu (max 200). Vyžaduje souhlas "
        "'analytics_diagnostics' — bez něj 403 a nic se neuloží. "
        "Idempotence přes (user_id, idempotency_key)."
    ),
    dependencies=[Depends(require_diagnostics_consent)],
)
async def create_errors_batch(
    data: AppErrorsBatchCreate,
    _rl: None = Depends(app_errors_rate_limit),
    current_user=Depends(get_current_user),
    service: AppErrorService = Depends(_service),
) -> AppErrorsBatchResponse:
    # `data.device` = kontext zařízení pro CELOU dávku (model telefonu, verze
    # systému, verze APK). Klient ho posílá jednou, server ho rozkopíruje do
    # řádků, ať jde agregovat v SQL. Volitelný — starší APK ho nemá.
    accepted, duplicates, rejected = await service.create_batch(
        data.errors, current_user.id, data.device
    )
    return AppErrorsBatchResponse(
        accepted_count=accepted,
        duplicate_count=duplicates,
        rejected_items=rejected,
    )


@router.get(
    "/summary",
    response_model=AppErrorsSummaryResponse,
    summary="Co se nejčastěji rozbíjí (agregace mých chyb)",
)
async def errors_summary(
    days: int = Query(default=7, ge=1, le=90),
    group_by: str = Query(
        default="kind",
        # `device` / `manufacturer` / `os` / `os_sdk` / `platform` (0067) =
        # „která zařízení / které verze systému". Musí odpovídat allowlistu
        # GROUP_COLUMNS v repositáři (do SQL se řetězec z requestu nedostane).
        pattern=(
            "^(kind|endpoint|screen|version|fingerprint|source|status"
            "|device|manufacturer|os|os_sdk|platform)$"
        ),
    ),
    limit: int = Query(default=25, ge=1, le=100),
    current_user=Depends(get_current_user),
    service: AppErrorService = Depends(_service),
) -> AppErrorsSummaryResponse:
    data = await service.summary(
        days=days, group_by=group_by, user_id=current_user.id, limit=limit
    )
    return AppErrorsSummaryResponse(**data)


@router.get(
    "/recent",
    response_model=AppErrorsListResponse,
    summary="Posledních N mých chyb (volný text dešifrovaný)",
)
async def errors_recent(
    days: int = Query(default=7, ge=1, le=90),
    limit: int = Query(default=100, ge=1, le=500),
    current_user=Depends(get_current_user),
    service: AppErrorService = Depends(_service),
) -> AppErrorsListResponse:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = await service.repo.list_recent(
        current_user.id, since=since, limit=limit
    )
    items = []
    for row in rows:
        read = AppErrorRead.model_validate(row)
        # D-02: detail je v DB {"_enc": token}. decrypt_json dešifruje nové
        # řádky a legacy plaintext vrátí beze změny; děje se to na Pydantic
        # modelu (mimo ORM) → žádný write-back do DB.
        read.detail = decrypt_json(read.detail)
        items.append(read)
    return AppErrorsListResponse(
        items=items, server_time=datetime.now(timezone.utc)
    )


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Smaž veškerou moji diagnostiku (odvolání souhlasu)",
)
async def delete_my_errors(
    request: Request,
    current_user=Depends(get_current_user),
    service: AppErrorService = Depends(_service),
) -> None:
    deleted = await service.repo.delete_for_user(current_user.id)
    # 2026-08: serverové řádky se nemažou (provozní log infrastruktury), ale
    # jmenovku ztratí i tady — jinak by „smaž moji diagnostiku" nechalo
    # ``user_id`` viset na řádcích, které uživatel ve výpisu ani nevidí.
    #
    # ⭐ B8-DIAG (nález 4, 1. 10. 2026): odjmenování běží ve vlastním
    # SAVEPOINTu. Do 1. 10. tu savepoint nebyl ⇒ kolize na
    # ``uq_app_error_log_system_idem`` (viz repo) shodila celý request na 500
    # a ROLLBACK vrátil i smazání mobilních řádků. Samotnou kolizi opravuje
    # repo (klíč ``anon:<id>``); tohle je pojistka do budoucna: selhání
    # odjmenování se ⛔ nespolkne potichu (varování v logu, stejný event jako
    # ``services/diagnostics_purge``), ale ⛔ nevrátí výmaz mobilní
    # diagnostiky ani nevrátí 500.
    try:
        async with service.db.begin_nested():
            unlinked = await service.repo.unlink_server_rows_for_user(
                current_user.id
            )
    except Exception as exc:  # noqa: BLE001 — best-effort, viz komentář výš
        unlinked = 0
        logger.warning(
            "diagnostics.purge_failed",
            user_id=current_user.id,
            step="unlink_route",
            error=type(exc).__name__,
        )
    await service.db.commit()
    # Bez auditu záměrně: tabulka je sama o sobě provozní log a mazání vlastní
    # diagnostiky je běžná uživatelská akce (viz app_event_service docstring).
    request.state.deleted_error_rows = deleted  # pro test/telemetrii
    request.state.unlinked_server_error_rows = unlinked
