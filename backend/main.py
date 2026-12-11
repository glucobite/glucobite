import asyncio
import re
import time
import traceback
from datetime import datetime, timezone

from alembic import command
from alembic.config import Config
from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError as SAIntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from build_info import BACKEND_VERSION  # jediný zdroj pravdy o verzi backendu
from config import settings
from database import engine, get_db, wait_for_db
from middleware.timeout import PublicReportTimeoutMiddleware  # S-02 report timeout
from routers.auth import router as auth_router
from routers.export import router as export_router
from routers.glucose import router as glucose_router
from routers.insulin import router as insulin_router
from routers.meal_categories import router as meal_categories_router
from routers.meal_events import router as meal_events_router
from routers.meals import router as meals_router
from routers.sync import router as sync_router
from routers.password_reset import router as password_reset_router
from routers.crash_report import router as crash_report_router
from routers.meal_events_since import router as meal_events_since_router
from routers.garmin import router as garmin_router
from routers.dexcom import router as dexcom_router
from routers.libre import router as libre_router  # 2026-07 LibreLinkUp poller (redundance Libre)
from routers.health_connect import router as hc_router
from routers.wearables import router as wearables_router
from routers.garmin_ciq import router as garmin_ciq_router
from routers.iob import router as iob_router
from routers.statistics import router as statistics_router
from routers.export_report import router as export_report_router
from routers.report_html import router as report_html_router
from routers.rescue import router as rescue_router
from routers.profile import router as profile_router  # M213
from routers.pens import router as pens_router  # M236b
from routers.pen_configs import router as pen_configs_router  # M3-003 Vlna D
from routers.sensor_sessions import router as sensor_sessions_router  # životnost senzoru
from routers.oura import router as oura_router  # M284
from routers.blood_pressure import router as bp_router  # M295
from routers.health_readings import hba1c_router, weight_router  # historical HbA1c + weight
from routers.bolus_calculator import router as bolus_calculator_router  # M261
from routers.post_meal_alerts import router as post_meal_alerts_router  # Sprint 11
from routers.notifications import router as notifications_router  # N5
from routers.app_settings import router as app_settings_router  # F3 logging feature
from routers.app_events import router as app_events_router  # F4 logging feature
from routers.app_errors import router as app_errors_router  # 0065 diagnostika chyb
from routers.alerts import router as alerts_router  # FB-F proactive risk
from routers.supplies import router as supplies_router  # hlídání zásob (insulin + senzory)
from routers.consents import router as consents_router  # D-01 consent foundation
from routers.data_subject import router as data_subject_router  # D-04 data-subject rights (export/deactivate/delete)
from routers.donation import router as donation_router  # F9 darování dat (výchozí VYPNUTO)
from routers.labs import router as labs_router  # karta pacienta (Fáze B) — lab hodnoty + dokumenty
# AUD8-037 (2026-08-04): tyhle dva importy byly až dole mezi `include_router`
# voláními (ruff E402). Přesunuty k ostatním routerům — pořadí registrace rout
# určují `app.include_router(...)` volání níž, ta zůstala beze změny.
from routers.foods import router as foods_router  # M304
from routers.version_info import router as version_info_router  # force-update
from routers.app_kontakt import router as app_kontakt_router  # U14 / E6: kontakt z konfigurace
from routers.app_privacy import router as app_privacy_router  # zásady ochrany údajů ze serveru (17. 11. 2026)
from routers.server_update import router as server_update_router  # P3: vyšla nová verze serveru
from routers.household import router as household_router  # VV-R1 B: pozvánky domácnosti
# 0079 — provozní tep telefonu (per-pacientský dohled; ⛔ bez zdravotních dat)
from routers.monitor_heartbeat import router as monitor_heartbeat_router
# 0081 — záměr uživatele u wearable zdrojů (use/dont_use/pause); ⛔ bez zdravotních dat
from routers.data_sources import router as data_sources_router
from seed import run_seed_if_empty
# AUD8-035: kanonické názvy scheduler smyček (sdílené s task_registry → jména
# tasků v logu i v /health/ops sedí na sebe).
from tasks.task_registry import (
    TASK_BOLUS_OUTCOME,
    TASK_DEXCOM,
    TASK_LIBRE,
    TASK_MEAL_PROTOCOL_REBUILD,  # ⭐ NEW16 (V2b-A2)
    TASK_MODEL_SHADOW,
    TASK_NOTIFICATION_OUTCOME,
    TASK_OUTCOME,
    TASK_POST_MEAL,
    TASK_PROACTIVE,
    TASK_RECALC,
    TASK_RISK,
    TASK_SERVER_ERROR_FLUSH,
    TASK_WEARABLES,
)
from utils.errors import AppError
# AUD8-020: report token (/report/{token}) je 48h přístup k PHI a nesmí skončit
# v access logu ANI v `app_error_log`. Redakce je společná pro obě cesty.
from utils.access_log import (
    install_access_log_redaction,
    install_uvicorn_error_redaction,
    redact_url_path,
)
# 2026-09-02: hlavička `X-App-Version` (appka ji posílá od začátku, backend ji
# do dneška nikde nečetl). Používá se JEN v chybových handlerech níž a je
# fail-open — chybějící/nesmyslná hodnota vrátí None a nic neodmítne.
from utils.app_version_header import app_version_from_request
from utils.logging import get_logger, setup_logging
# 2026-08-04: pozitivní detekce zapisovatelnosti settings.upload_dir (/app/data).
from utils import storage_health
# AUD8-035: supervizovaný start + bounded drain scheduler smyček.
from utils.tasks import (
    request_scheduler_stop,
    shutdown_scheduler_tasks,
    start_scheduler,
)
# INCIDENT-PORTION #5: české hlášky i pro chyby z `Field(...)` (viz handler níže)
from utils.validation_messages import describe_validation_errors, jsonable

# ------------------------------------------------------------------ logging
setup_logging(debug=settings.debug)
# AUD8-020 (2026-08): uvicorn loguje KAŽDÝ request jako `"GET /report/<token>
# HTTP/1.1" 200` do stdout kontejneru. Ten token je jednorázový 48h přístup ke
# kompletní zdravotní dokumentaci — kdo má docker logy, má report pacienta.
# Filtr ho z access záznamu vymaže; IP, čas, metoda, status a user-agent
# zůstávají. Auditní stopa „odkaz byl otevřen" žije nezávisle v aplikaci
# (`report_html._record_access` → audit_log 'report.viewed' + access_count),
# takže se přehledem o přístupech nic neztrácí. Volá se AŽ po setup_logging,
# aby případná chyba nezůstala bez logu; instalace je idempotentní.
install_access_log_redaction()
# ⭐ R3-3 (3. 11. 2026): traceback v `uvicorn.error` bez textu IntegrityError
# (`Key (email)=…`, parametry INSERTu) — viz `utils/access_log.py`.
install_uvicorn_error_redaction()
logger = get_logger(__name__)

# ------------------------------------------------------------------ app init
app = FastAPI(
    title="GlucoBite API",
    # ⚠️ ZÁMĚRNĚ zůstává "1.0.0" a ⛔ NEJDE sem `BACKEND_VERSION`.
    # Tohle pole se vrací i v NEAUTENTIZOVANÝCH `/api/health` a
    # `/api/health/live`, a ty jsou přes nginx (`location /api/`) veřejné na
    # internetu. Projekt už jednou vědomě odstranil `environment` z
    # `/api/health` kvůli info-disclosure (viz komentář v `readiness()`) —
    # přesná verze serveru je informace téhož druhu.
    # ⭐ Skutečná verze backendu žije v `build_info.BACKEND_VERSION` a jde ven
    # jen tam, kde se volající musí prokázat: `/api/health/ops` (X-API-Key)
    # a dohledové centrum `/system` (service key + admin).
    version="1.0.0",
    # Docs only visible in dev — protected by Nginx in production to local network
    # AUDIT-FIX 2026-06 v2: zuzeno z `!= "production"` na `== "development"` —
    # Swagger se uz nezapne omylem pro "staging"/"test"/preklep v ENVIRONMENT.
    docs_url="/internal/docs" if settings.environment == "development" else None,
    redoc_url="/internal/redoc" if settings.environment == "development" else None,
    openapi_url="/internal/openapi.json" if settings.environment == "development" else None,
)

# ------------------------------------------------------------------ CORS
# allow_origins from .env — never ["*"] (required for HttpOnly cookie auth)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_credentials=True,  # required for HttpOnly cookie
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Requested-With"],
    expose_headers=["X-Total-Count"],
)

# ------------------------------------------------------------------ report timeout (S-02)
# Centralni pojistka: verejne report GET/HEAD cesty (/report/{token}[/pdf]) se
# tvrde utnou po REPORT_REQUEST_TIMEOUT_SECONDS (config.report_request_timeout_seconds,
# default 30 s, clampnuto v middleware.timeout do [1, 300] s) -> 504, aby dlouhy
# render neblokoval worker. Report routy maji i primy guard (public_report_timeout);
# tohle je app-wide backstop. Pro ostatni cesty je middleware cisty pass-through.
# Bez argumentu -> middleware cte env sam (zachova interni clamp).
app.add_middleware(PublicReportTimeoutMiddleware)

# ------------------------------------------------------------------ routers
app.include_router(auth_router, prefix="/api/v1")
app.include_router(meal_categories_router, prefix="/api/v1")
app.include_router(meals_router, prefix="/api/v1")
# 🚧 ⛔ NEPŘESOUVAT POD `meal_events_router` (2026-09-10).
# Oba routery mají TÝŽ prefix `/meal-events` a FastAPI hledá shodu v POŘADÍ
# REGISTRACE. `meal_events_router` má `GET /{event_id}` (int), takže kdyby se
# registroval dřív, spolkl by i `/meal-events/since` a endpoint by vracel
# 422 `int_parsing` — což se přesně dělo, dokud tenhle řádek stál až za ním.
# ⭐ Pojistka proti opakování: `tests/test_route_shadowing_2026_09.py` prochází
# všechny routy aplikace a hlásí každou pojmenovanou podcestu zastíněnou
# parametrickou routou — nespoléhej na to, že si toho někdo všimne očima.
app.include_router(meal_events_since_router, prefix="/api/v1")
app.include_router(meal_events_router, prefix="/api/v1")
app.include_router(export_router, prefix="/api/v1")
app.include_router(glucose_router, prefix="/api/v1")
app.include_router(insulin_router, prefix="/api/v1")
app.include_router(sync_router, prefix="/api/v1")
app.include_router(password_reset_router, prefix="/api/v1")
app.include_router(crash_report_router, prefix="/api/v1")
# (`meal_events_since_router` je registrovaný nahoře, PŘED `meal_events_router` —
#  viz komentář tam. Tady stával a tím se `/meal-events/since` stínilo.)
app.include_router(garmin_router, prefix="/api/v1")
app.include_router(dexcom_router, prefix="/api/v1")  # 2026-07 Dexcom Share
app.include_router(libre_router, prefix="/api/v1")  # 2026-07 LibreLinkUp poller (redundance Libre)
app.include_router(hc_router, prefix="/api/v1")
# ⭐ Sloučené denní metriky z náramků — appka má číst tudy, ne ze tří
# endpointů zvlášť (jinak vznikne čtvrtá definice priority zdrojů).
app.include_router(wearables_router, prefix="/api/v1")
app.include_router(garmin_ciq_router, prefix="/api/v1")
app.include_router(iob_router, prefix="/api/v1")
app.include_router(notifications_router, prefix="/api/v1")  # N5
app.include_router(statistics_router, prefix="/api/v1")
app.include_router(export_report_router, prefix="/api/v1")
app.include_router(report_html_router)  # No prefix — /report/{token} is public
app.include_router(rescue_router, prefix="/api/v1")
app.include_router(profile_router, prefix="/api/v1")  # M213
app.include_router(pens_router, prefix="/api/v1")    # M236b
# M3-003 Vlna D: záloha konfigurace per (stav náplně/jehly) — /pens/configs
app.include_router(pen_configs_router, prefix="/api/v1")
# Životnost CGM senzoru („kolik dní zbývá") — /sensors/sessions. Serverová
# záloha, protože mobilní secure storage se nepřenáší na nový telefon.
app.include_router(sensor_sessions_router, prefix="/api/v1")
app.include_router(bolus_calculator_router, prefix="/api/v1")  # M261
app.include_router(post_meal_alerts_router, prefix="/api/v1")  # Sprint 11
app.include_router(oura_router, prefix="/api/v1")  # M284
app.include_router(bp_router, prefix="/api/v1")  # M295
app.include_router(hba1c_router, prefix="/api/v1")  # historical HbA1c
app.include_router(weight_router, prefix="/api/v1")  # historical weight
app.include_router(foods_router, prefix="/api/v1")  # M304
app.include_router(app_settings_router, prefix="/api/v1")  # F3 logging feature
app.include_router(app_events_router, prefix="/api/v1")  # F4 logging feature
app.include_router(app_errors_router, prefix="/api/v1")  # 0065 diagnostika chyb (opt-in)
app.include_router(alerts_router, prefix="/api/v1")  # FB-F proactive risk
app.include_router(supplies_router, prefix="/api/v1")  # hlídání zásob (insulin + senzory)
app.include_router(consents_router, prefix="/api/v1")  # D-01 consent foundation
app.include_router(data_subject_router, prefix="/api/v1")  # D-04 data-subject rights (export/deactivate/delete)
app.include_router(donation_router, prefix="/api/v1")  # F9 darování dat (výchozí VYPNUTO, nic se neodesílá)
app.include_router(labs_router, prefix="/api/v1")  # karta pacienta (Fáze B) — lab hodnoty + dokumenty
app.include_router(version_info_router, prefix="/api/v1")  # force-update kontrola verze appky
app.include_router(app_kontakt_router, prefix="/api/v1")  # U14 / E6: GET /api/v1/app/kontakt
app.include_router(app_privacy_router, prefix="/api/v1")  # GET /api/v1/app/privacy (veřejné, bez přihlášení)
app.include_router(server_update_router, prefix="/api/v1")  # P3: GET /api/v1/app/server-update
app.include_router(household_router, prefix="/api/v1")  # VV-R1 B: /api/v1/household/invites
# ⭐ Provozní tep telefonu — jediná cesta, jak se server dozví, že pacientovi
# přestalo běžet sledování na pozadí (a tedy i noční hypo alarmy).
app.include_router(monitor_heartbeat_router, prefix="/api/v1")  # 0079
app.include_router(data_sources_router, prefix="/api/v1")  # 0081 záměr u wearable zdrojů (registr pro mobil)

# Model A SHADOW — interní read-only status endpoint (bez /v1, jako /health/ops).
# Celý include je v try/except: shadow subsystém NIKDY nesmí shodit start aplikace
# (guardrail izolace). Router žije, i když je feature dormant (vrací prázdno).
try:
    from routers.model_shadow import router as model_shadow_router
    app.include_router(model_shadow_router)  # /api/model-shadow/recent (X-API-Key)
except Exception as _model_shadow_router_exc:  # noqa: BLE001
    logger.error("model_shadow.router_disabled", error=type(_model_shadow_router_exc).__name__)

# Dohledové centrum (interní admin dashboard) — additivní, izolované, read-only
# (kromě POST /audit-events). Selhání importu NESMÍ shodit start appky (stejný
# obranný vzor jako model_shadow). Router má vlastní plný prefix (bez /v1 navíc).
# NEnasazovat na produkci bez backend security review + p95 smoke (spec §2/§12).
try:
    from routers.admin_dashboard import router as admin_dashboard_router
    app.include_router(admin_dashboard_router)  # /api/internal/admin-dashboard/v1 (service key + is_admin)
except Exception as _admin_dashboard_router_exc:  # noqa: BLE001
    logger.error("admin_dashboard.router_disabled", error=type(_admin_dashboard_router_exc).__name__)

# ------------------------------------------------------------------ health endpoints

@app.get(
    "/api/health/live",
    tags=["health"],
    summary="Liveness probe",
    description=(
        "Core liveness check — DB connectivity only. "
        "Used exclusively by deploy.sh: HTTP 503 triggers automatic rollback. "
        "Integration failures do NOT appear here and do NOT cause rollback."
    ),
    responses={
        200: {"description": "Application is alive"},
        503: {"description": "DB unavailable — rollback triggered"},
    },
)
async def liveness():
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "version": app.version}
    except Exception as exc:
        logger.error("health.live.fail", error=str(exc))
        return JSONResponse(
            status_code=503,
            content={"status": "error", "detail": "db_unavailable"},
        )


@app.get(
    "/api/health",
    tags=["health"],
    summary="Readiness probe",
    description=(
        "Full readiness check — DB + storage. "
        "Returns status='degraded' when a sub-check is not ok, but always HTTP 200. "
        "Degraded status NEVER triggers rollback — rollback is driven solely "
        "by /api/health/live."
    ),
    responses={
        200: {"description": "ok or degraded — never triggers rollback"},
    },
)
async def readiness():
    t_start = time.time()
    checks: dict = {}

    # AUDIT-FIX 2026-07 (kap. 4.1 info-disclosure): endpoint je NEAUTENTIZOVANY
    # → odpoved obsahuje jen statusy (ok/error/degraded/unreachable/
    # not_configured). Text vyjimky (str(exc) — muze obsahovat DSN/hostname/
    # verze) a `environment` se NEPOSILAJI — jdou pouze do logu.

    # Core — failure here means the app is broken
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["database"] = {"status": "ok"}
    except Exception as exc:
        checks["database"] = {"status": "error"}
        logger.error("health.db.fail", error=str(exc))

    # Uložiště (settings.upload_dir) — 2026-08-04, POZITIVNÍ DETEKCE.
    # Skutečný zápisový test (zapiš → přečti → smaž), ne jen „spadl request?".
    # Bind-mount ../data:/app/data přebije chown z Dockerfile, takže se
    # /app/data umí tiše stát jen pro čtení → nešly by nahrát lékařské
    # dokumenty ani uložit cache reportu. Výsledek je cachovaný (max 5 min),
    # takže polling /api/health nedělá I/O při každém dotazu.
    # NIKDY nevyhazuje a NIKDY nevrací 503 — jen degraded (rollback pouští
    # výhradně /api/health/live, a ten se uložiště nedotýká: report a uploady
    # jsou méně důležité než alarmy).
    try:
        await storage_health.check_upload_dir()
    except Exception as exc:  # noqa: BLE001
        logger.error("health.storage.check_fail", error=str(exc))
    checks["storage"] = storage_health.public_status()

    # 🗑️ 2026-09-17: zde byly pingy na InfluxDB a Home Assistant. Odchozí zápis
    # jídla do obou byl smazán ⇒ ⛔ nemá smysl hlídat dostupnost něčeho, kam už
    # nic neposíláme. Důsledek: `/api/health` se už NIKDY nezbarví na `degraded`
    # kvůli cizímu serveru — degraded teď znamená NAŠI vadu.
    # Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md
    # ⛔ Poplachy dohledu do HA jsou JINÁ VĚC a žijí dál (admin-dashboard/alerting.py).

    # overall: ok only when every check is ok
    overall = "ok" if all(v["status"] == "ok" for v in checks.values()) else "degraded"

    return {
        "status": overall,
        "version": app.version,
        # AUDIT-FIX 2026-07: "environment" zamerne odstraneno (info-disclosure)
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "response_time_ms": round((time.time() - t_start) * 1000, 2),
        "checks": checks,
    }


# ------------------------------------------------------------------ ops status (O-01)


def _alembic_script_heads() -> set[str]:
    """O-01: head revize z Alembic migraci na disku (synchronni, cte soubory).
    Pouziva STEJNOU alembic.ini jako startup migrace (viz startup()), takze
    porovnani sedi s tim, co by upgrade("head") nasadil. Volat v executoru."""
    from alembic.script import ScriptDirectory

    cfg = Config("alembic.ini")
    script = ScriptDirectory.from_config(cfg)
    return set(script.get_heads())


@app.get(
    "/api/health/ops",
    tags=["health"],
    summary="Ops status — schedulery + stav migraci (chraneno API klicem)",
    description=(
        "O-01: provozni observabilita. Vraci in-memory snapshot vsech "
        "background scheduler smycek (kdy naposledy tikly/uspely/selhaly, po "
        "sobe jdouci selhani, stale/missing/failing priznaky) + kontrolu, zda "
        "je DB na alembic head (migrations_ok). "
        "Chraneno X-API-Key (STATUS_API_KEY) STEJNE jako /status/last-meal — "
        "fail-closed: bez klice / pri neshode vraci 401. Neni to liveness a "
        "NIKDY netriggeruje rollback. Chyby jsou sanitizovane (jen trida "
        "vyjimky) — zadne PHI, tokeny ani DSN se nevraci (jdou jen do logu)."
    ),
    responses={
        200: {"description": "Ops snapshot (schedulery + stav migraci)"},
        401: {"description": "Chybejici/neplatny X-API-Key nebo STATUS_API_KEY nenastaven"},
    },
)
async def ops_status(
    x_api_key: str | None = Header(None, alias="X-API-Key"),
):
    import secrets

    # Fail-closed — stejny vzor jako /status/last-meal (konstantni cas porovnani).
    if not settings.status_api_key or not (
        x_api_key and secrets.compare_digest(x_api_key, settings.status_api_key)
    ):
        raise HTTPException(status_code=401, detail="invalid_api_key")

    from tasks.task_registry import snapshot as _task_snapshot

    schedulers = _task_snapshot()

    # --- Alembic: aktualni revize DB vs. script head(s) --------------------
    migrations: dict = {}
    migrations_ok: bool | None = None
    try:
        loop = asyncio.get_event_loop()
        heads = set(await loop.run_in_executor(None, _alembic_script_heads))
        async with engine.connect() as conn:
            res = await conn.execute(text("SELECT version_num FROM alembic_version"))
            db_revs = {r[0] for r in res.fetchall()}
        migrations_ok = bool(db_revs) and db_revs == heads
        migrations = {
            "ok": migrations_ok,
            "current": sorted(db_revs),
            "head": sorted(heads),
        }
    except Exception as exc:
        # Detail chyby (muze obsahovat DSN/hostname) jde jen do logu, ne do odpovedi.
        logger.error("health.ops.alembic_check_fail", error=str(exc))
        migrations = {"ok": None, "current": None, "head": None, "status": "check_failed"}
        migrations_ok = None

    # 2026-08-04: stav ÚLOŽIŠTĚ (settings.upload_dir). Chráněný endpoint →
    # smí obsahovat i fázi testu a třídu výjimky (cesta a text chyby ne).
    try:
        await storage_health.check_upload_dir()
    except Exception as exc:  # noqa: BLE001
        logger.error("health.ops.storage_check_fail", error=str(exc))
    storage = storage_health.ops_status()

    # 2026-08-26: stav ZÁLOH — POZITIVNÍ DETEKCE.
    #
    # 6. 8. 2026 se zjistilo, že zálohy tiše neběžely 22 DNÍ (15. 7. → 6. 8.).
    # Cron byl nastavený správně, ale `scripts/backup.sh` neměl v gitu právo
    # na spuštění. Hlídalo se přitom „spadla záloha?" — jenže ona vůbec
    # nestartovala, takže nebylo co spadnout. **Nepřítomnost chyby není důkaz
    # úspěchu.** Proto se tady měří STÁŘÍ poslední ÚSPĚŠNÉ zálohy.
    #
    # `backup_status.json` píše `scripts/backup.sh` AŽ NA KONCI běhu (pod
    # `set -e`), takže jeho existence znamená „všechny kroky doopravdy prošly".
    # Do kontejneru se dostane přes bind-mount `../data:/app/data`.
    #
    # NIKDY nevyhazuje a nikdy nemění `status` odpovědi — rozhodnutí, co je
    # ještě v pořádku, dělá dohledový dashboard (práh 36 h).
    backup: dict = {"ok": None, "age_hours": None, "status": "unknown"}
    try:
        import json as _json
        from pathlib import Path as _Path

        marker = _Path(settings.upload_dir).parent / "backup_status.json"
        if not marker.is_file():
            # Rozlišujeme „nikdy neproběhla" od „proběhla dávno" — první je
            # typicky čerstvá instalace, druhé je porucha.
            backup = {"ok": False, "age_hours": None, "status": "never_ran"}
        else:
            data = _json.loads(marker.read_text(encoding="utf-8"))
            finished = datetime.fromisoformat(
                str(data.get("finished_at", "")).replace("Z", "+00:00")
            )
            age_h = (
                datetime.now(timezone.utc) - finished
            ).total_seconds() / 3600.0
            backup = {
                "ok": age_h <= 36.0,
                "age_hours": round(age_h, 2),
                "status": "ok" if age_h <= 36.0 else "stale",
                # Nulová velikost = záloha „proběhla", ale je prázdná. To je
                # horší než žádná, protože vypadá jako splněná povinnost.
                "db_bytes": int(data.get("db_bytes") or 0),
                "uploads_bytes": int(data.get("uploads_bytes") or 0),
                "model_registry_bytes": int(data.get("model_registry_bytes") or 0),
            }
            if backup["db_bytes"] <= 0 or backup["uploads_bytes"] <= 0:
                backup["ok"] = False
                backup["status"] = "empty_artifact"
    except Exception as exc:  # noqa: BLE001
        logger.error("health.ops.backup_check_fail", error=type(exc).__name__)
        backup = {"ok": None, "age_hours": None, "status": "check_failed"}

    return {
        "status": "ok",
        # ⚠️ `version` je HISTORICKÉ pole (mrtvá Swagger metadata, viz komentář
        # u `FastAPI(...)` výš) — zůstává, aby se nerozbily starší runbooky.
        "version": app.version,
        # ⭐ 2026-09-02: SKUTEČNÁ verze backendu. Tenhle endpoint je za
        # `X-API-Key`, takže se sem smí (na rozdíl od veřejného /api/health).
        # ⇒ `curl -H "X-API-Key: $STATUS_API_KEY" .../api/health/ops` teď
        # odpovídá i na otázku „jaký KÓD na serveru běží?" — dosud šlo zjistit
        # jen schéma (Alembic head), a to se při deployi bez migrace nemění.
        "backend_version": BACKEND_VERSION,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "migrations_ok": migrations_ok,
        "migrations": migrations,
        "schedulers": schedulers,
        "storage": storage,
        "backup": backup,
    }


# ------------------------------------------------------------------ status endpoint

@app.get(
    "/api/v1/status/last-meal",
    tags=["status"],
    summary="Poslední jídlo (chráněno API klíčem)",
    description=(
        "Endpoint for Home Assistant polling. "
        "AUDIT-FIX 2026-06 v2: requires X-API-Key header matching the "
        "STATUS_API_KEY env var — the endpoint used to be fully public and "
        "leaked health data (meal/time/portion/note) to the internet. "
        "Returns 401 when STATUS_API_KEY is unset or the key does not match."
    ),
    responses={
        200: {"description": "Last meal event or null"},
        401: {"description": "Missing/invalid X-API-Key or STATUS_API_KEY not configured"},
    },
)
async def last_meal(
    db: AsyncSession = Depends(get_db),
    x_api_key: str | None = Header(None, alias="X-API-Key"),
):
    from repositories.meal_event_repo import MealEventRepository
    from utils.time_utils import format_for_display

    # AUDIT-FIX 2026-06 v2: fail-closed — bez nastaveneho STATUS_API_KEY
    # nebo pri neshode klice vracime 401 (drive verejne zdravotni data).
    # secrets.compare_digest = konstantni cas porovnani (timing attack).
    import secrets

    if not settings.status_api_key or not (
        x_api_key and secrets.compare_digest(x_api_key, settings.status_api_key)
    ):
        raise HTTPException(status_code=401, detail="invalid_api_key")

    repo = MealEventRepository(db)

    # AUDIT-FIX P-03 2026-07: uzivatel uz NENI natvrdo == 1 — cte se z
    # settings.status_user_id (env STATUS_USER_ID, default 1 = puvodni chovani,
    # nerozbije Home Assistant integraci majitele).
    # TODO (public multi-user): globalni X-API-Key nedokaze rozlisit uzivatele.
    # Pro verejny multi-user je potreba per-user / per-device status token, ktery
    # user_id nese sam (ne jeden globalni klic + jeden globalni STATUS_USER_ID).
    # ⭐ VV-S3 (29. 10. 2026): výchozí STATUS_USER_ID už NENÍ 1 (GlucoBite Open —
    # cizí server by jinak tiše vydával jídla prvního účtu). Nenastaveno ⇒
    # `last_meal: null` + `reason` (DK11: ne „žádné jídlo", ale „nenastaveno").
    if settings.status_user_id is None:
        return {"last_meal": None, "reason": "status_user_not_configured"}
    event = await repo.get_last_for_user(user_id=settings.status_user_id)

    if not event:
        return {"last_meal": None}

    return {
        "last_meal": {
            "id": event.id,
            "meal_name": event.meal_name_snapshot,
            "category": event.category_snapshot,
            "portion_value": event.portion_value,
            "portion_unit": event.portion_unit,
            "timestamp_utc": event.timestamp.isoformat(),
            "timestamp_display": format_for_display(event.timestamp),
            "note": event.note,
        }
    }


# ------------------------------------------------------------------ error handlers
@app.exception_handler(RequestValidationError)
async def validation_error_handler(request: Request, exc: RequestValidationError):
    # exc.errors() may contain non-serializable objects (e.g. ValueError in ctx).
    # Stripping the ctx key keeps the response JSON-safe across all Pydantic versions.
    # INCIDENT-PORTION #5: `input` navíc prochází `jsonable()`. JSON od klienta
    # může obsahovat `NaN`/`Infinity` (Python json.loads je BERE) a ty by se do
    # těla vrátily jako nevalidní JSON → mobil by místo české hlášky spadl na
    # parsování odpovědi, tedy zase „chyba serveru".
    safe_errors = []
    for err in exc.errors():
        safe_err = {
            k: jsonable(v) if k == "input" else v
            for k, v in err.items() if k != "ctx"
        }
        safe_errors.append(safe_err)
    # INCIDENT-PORTION #4 (2026-07-31): když validátor vyhodí VLASTNÍ hlášku
    # (`raise ValueError("česky, co je špatně a co s tím")`), musí se dostat až
    # k uživateli — jinak vidí jen „chyba serveru 422". Pydantic v2 ji předává
    # jako typ `value_error` s prefixem „Value error, ".
    #
    # INCIDENT-PORTION #5 (2026-07-31): to ale řešilo jen POLOVINU problému.
    # Chyby z `Field(...)` (`le`, `ge`, `min_length`, špatný typ, chybějící
    # pole) mají typ `less_than_equal` & spol. a vracely anglickou technickou
    # větu — přesně tudy propadl případ „Chocolate 300 g" (`portions le=100`).
    # `utils.validation_messages` proto překládá KAŽDOU chybu do češtiny
    # (co je špatně, jaká hodnota přišla, jaká je mez, co udělat + proč).
    # Pozor: mez (`ctx`) se čte z NEOŘEZANÝCH chyb — `safe_errors` ji zahazuje.
    described = describe_validation_errors(exc.errors())
    # Bez logu byl tenhle druh chyby prakticky nedohledatelný: validace spadne
    # dřív, než se handler (a jeho logování) vůbec spustí.
    logger.warning(
        "request_validation_error",
        # AUD8-020: `path` neputuje jen do logu — structlog processor ho odbočí
        # do `app_error_log.endpoint` (DB) a do dohledového centra.
        # `normalize_endpoint()` šablonuje jen číselná/hex/UUID ID, takže
        # base64url token z /report/{token} by jí prošel CELÝ a uložil se
        # natrvalo. Redakce proto musí být tady, u zdroje.
        path=redact_url_path(str(request.url.path)) if request is not None else None,
        # 2026-09-02: KTERÉ APK to poslalo. Bez toho se u hlášky „appka mi
        # hlásí chybu" nedalo poznat, jestli jde o starý build v kapse testera,
        # nebo o skutečnou regresi serveru. Fail-open: None, když hlavička
        # chybí nebo nedává smysl (viz utils/app_version_header.py).
        app_version=app_version_from_request(request),
        field=described["field"],
        constraint=described["constraint"],
        limit=described["limit"],
        error_count=len(safe_errors),
    )
    return JSONResponse(
        status_code=422,
        content={
            "error": AppError.VALIDATION_ERROR,
            "detail": safe_errors,
            "message": described["message"],
            # Strojově čitelná část — klient nemusí parsovat text.
            "field": described["field"],
            "constraint": described["constraint"],
            "value": described["value"],
            "limit": described["limit"],
        },
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    # INCIDENT-PORTION #4 (2026-07-31): dosud se CELÝ `detail` cpal do pole
    # `error`. Když je detail řetězec (drtivá většina volání), chování zůstává
    # BAJT PO BAJTU stejné. Když je to dict se strojovým kódem `error`
    # (+ lidsky srozumitelnou hláškou `message`), rozbalí se do těla odpovědi,
    # aby klient nemusel zobrazovat jen „chyba serveru 422".
    detail = exc.detail
    if isinstance(detail, dict) and isinstance(detail.get("error"), str):
        content = {**detail, "status_code": exc.status_code}
    else:
        content = {"error": detail, "status_code": exc.status_code}
    return JSONResponse(status_code=exc.status_code, content=content)


_RE_CONSTRAINT = re.compile(r'constraint "([A-Za-z0-9_]{1,63})"')


def _nazev_constraintu(exc: BaseException) -> str | None:
    """⭐ R2-8: název porušeného omezení (``uq_users_email``) — ⛔ ne hodnoty.

    asyncpg ho nese v ``constraint_name`` (SQLAlchemy ho balí do ``exc.orig``
    a ten do ``__cause__``); záloha = regex na text ``constraint "…"``. Název
    constraintu je jméno ze schématu, osobní údaj neobsahuje.
    """
    kandidati = [exc, getattr(exc, "orig", None)]
    orig = getattr(exc, "orig", None)
    if orig is not None:
        kandidati.append(getattr(orig, "__cause__", None))
    for k in kandidati:
        nazev = getattr(k, "constraint_name", None) if k is not None else None
        if isinstance(nazev, str) and nazev:
            return nazev[:63]
    try:
        m = _RE_CONSTRAINT.search(str(exc))
    except Exception:  # noqa: BLE001 — popis chyby nesmí shodit handler
        m = None
    return m.group(1) if m else None


def _popis_neosetrene_chyby(exc: BaseException) -> dict:
    """Pole pro ``logger.error("unhandled_exception", …)``.

    ⭐ R2-8 (29. 10. 2026): u ``IntegrityError`` ⛔ ``str(exc)`` ani
    ``exc_info`` — asyncpg DETAIL obsahuje ``Key (email)=(…)`` a SQLAlchemy
    text parametry INSERTu (e-mail, bcrypt hash). Do logu / ``app_error_log``
    jde jen typ + název constraintu + čistý stack (rámce bez textu výjimky).
    Ostatní výjimky beze změny.
    """
    if isinstance(exc, SAIntegrityError):
        constraint = _nazev_constraintu(exc)
        ramce = "".join(traceback.format_tb(exc.__traceback__)[-12:])
        return {
            "error": f"{type(exc).__name__} (constraint={constraint or 'unknown'})",
            "error_type": type(exc).__name__,
            "constraint": constraint,
            "exception": f"{ramce}{type(exc).__name__}: <hidden — R2-8>",
        }
    return {"error": str(exc), "error_type": type(exc).__name__, "exc_info": True}


@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    # 2026-08: tenhle `logger.error` je ZÁROVEŇ zápis do telemetrie
    # (`app_error_log`, source=`server_exception`) — odbočku dělá structlog
    # processor `utils.logging_telemetry.telemetry_processor`, ne kód tady.
    # Proto přibylo `method` + `status_code`: bez nich by se v dohledu nedalo
    # grupovat podle „která metoda na kterém endpointu padá". Zápis do
    # telemetrie je čistě paměťový a nikdy nevyhazuje, takže tenhle handler
    # nemůže selhat kvůli němu.
    logger.error(
        "unhandled_exception",
        # AUD8-020: viz komentář ve validation_error_handler — tenhle řádek
        # končí v tabulce `app_error_log` a v dohledu, takže token z
        # /report/{token} se tudy dřív ukládal do DB natrvalo.
        path=redact_url_path(str(request.url.path)),
        method=request.method,
        # 2026-09-02: viz validation_error_handler — verze APK, ze kterého
        # request přišel. U 500 je to ta nejcennější otázka („jakou máš
        # verzi?") a dosud se odpověď zahazovala na vstupu.
        app_version=app_version_from_request(request),
        status_code=500,
        **_popis_neosetrene_chyby(exc),
    )
    # NEVER return stack trace in production
    return JSONResponse(
        status_code=500,
        content={"error": AppError.INTERNAL_ERROR, "message": "Interní chyba serveru"},
    )


# ------------------------------------------------------------------ lifecycle
@app.on_event("startup")
async def startup() -> None:
    # 2026-08-04 (P1): ÚLOŽIŠTĚ — skutečný zápisový test do settings.upload_dir
    # HNED na začátku startu, ať se případný problém objeví v logu dřív než
    # cokoli jiného. Bind-mount ../data:/app/data přebije chown z Dockerfile,
    # takže /app/data umí být root:root a kontejner (uid 100) do něj nezapíše —
    # tiše přestanou fungovat nahrávané lékařské dokumenty I cache reportu.
    #
    # FAIL-LOUD, NE FAIL-STOP: při chybě se zaloguje ERROR (a přes structlog
    # telemetrii i řádek v app_error_log → vidí to dohledové centrum) a stav se
    # promítne do /api/health a /api/health/ops. Aplikace ale běží dál —
    # alarmy a CGM cesta jsou důležitější než report a uploady. Test navíc
    # neběží na eventloopu (asyncio.to_thread) a sám nikdy nevyhazuje.
    try:
        await storage_health.check_upload_dir(force=True, at_startup=True)
    except Exception as _storage_probe_exc:  # noqa: BLE001
        logger.error(
            "storage.startup_check_failed",
            error=type(_storage_probe_exc).__name__,
        )

    # 2026-08-25: VENDOROVANÝ Chart.js — POZITIVNÍ DETEKCE.
    # ⭐ U14 / F6 (18. 10. 2026): backend/static/vendor/*.js jsou V GITU
    # (pinnuté SHA-256); backend/scripts/vendor_report_assets.sh je na serveru
    # jen ověří (stahuje, až když chybí / nesedí hash).
    #
    # PROČ TO VŮBEC HLÍDAT: když soubory chybí, NIC SE NEROZBIJE. Report se
    # vykreslí úplně stejně — jen zase přes cizí CDN (report_html.py:
    # _chart_lib_script_tags). Je to tiché supply-chain zhoršení
    # v medicínském dokumentu, které se jinak nijak neprojeví, takže se
    # hlídá STAV („je vendorováno?"), ne příznak selhání.
    # Přesně tenhle případ nastal po čistém klonu a nikdo se to nedozvěděl.
    #
    # FAIL-LOUD, NE FAIL-STOP — stejně jako úložiště výše. Report přes CDN
    # je pořád lepší než backend, který nenaběhne.
    try:
        from routers.report_html import missing_vendor_assets

        _missing = missing_vendor_assets()
        if _missing:
            # Hodnota MUSÍ být string: redact_log_context zahazuje list/dict
            # (utils/log_redaction.py) → jinak by z poplachu zbylo dropped_keys.
            logger.error(
                "report.vendor_assets_missing",
                missing=",".join(sorted(_missing)),
                missing_count=len(_missing),
                hint="spust backend/scripts/vendor_report_assets.sh a rebuildni image",
            )
        else:
            logger.info("report.vendor_assets.ok")
    except Exception as _vendor_probe_exc:  # noqa: BLE001
        logger.error(
            "report.vendor_assets_check_failed",
            error=type(_vendor_probe_exc).__name__,
        )

    # ⚖️ 2026-09-18: TEXTY SOUHLASU — ⭐ POZITIVNÍ DETEKCE, ❔ HLASITÝ STAV.
    #
    # 🔴 Nález 17. 9.: účel `report_sharing` je ve výčtu `ConsentPurpose` od
    # 14. 9., ⛔ ale v `consent_texts.json` pro něj ⛔ **není ani řádka**.
    # ⛔ A nic o tom nikde neřeklo ani slovo — `/consents/texts` ten klíč
    # prostě nevydal a tvářil se v pořádku.
    #
    # ⭐⭐ *Souhlas se zástupným textem je právně HORŠÍ než žádný souhlas.*
    # ⇒ Účel bez textu se ⛔ **nenabízí** (grant → 409 `consent_text_missing`)
    # a ten stav musí být **vidět v logu** ⛔ dřív, než ho někdo objeví
    # v databázi jako `granted`.
    #
    # FAIL-LOUD, ⛔ NE FAIL-STOP — jako úložiště a vendor assety výš.
    # Chybějící text souhlasu ⛔ nesmí shodit backend: alarmy a CGM cesta
    # jsou důležitější a souhlas se stejně ⛔ nenabízí, takže nehrozí škoda.
    try:
        from services.consent_katalog import zkontroluj_a_zaloguj

        zkontroluj_a_zaloguj()
    except Exception as _consent_probe_exc:  # noqa: BLE001
        logger.error(
            "consent.katalog_check_failed",
            error=type(_consent_probe_exc).__name__,
        )

    await wait_for_db()

    # MVP convenience: run migrations on startup = simple single-instance deployment.
    # Trade-off: startup coupled to DB init.
    #
    # S-03 (AUDIT-CODEX-3 2026-07): migrace+seed běží pod GLOBÁLNÍM Postgres
    # advisory lockem (utils/db_locks.startup_migration_lock). V multi-instance /
    # multi-worker nasazení tak migruje a seeduje vždy jen JEDNA instance;
    # ostatní na zámku POČKAJÍ a jejich následný upgrade(head) je no-op (DB už
    # je na head), run_seed_if_empty() vidí neprázdnou users tabulku → skip.
    # Auto-migrace se tím NEruší — pro single instanci (dnešní nasazení) je
    # zámek vždy volný a chování je beze změny (jen jeden lock roundtrip navíc).
    #
    # IMPORTANT: command.upgrade() is synchronous. Calling it directly inside an
    # async handler means env.py's asyncio.run() hits a "loop already running" error
    # and the coroutine is never awaited. Fix: run in a thread pool executor so
    # Alembic's asyncio.run() gets a clean loop with no existing event loop.
    from utils.db_locks import startup_migration_lock

    alembic_cfg = Config("alembic.ini")
    # ⛔⛔ 2026-09-04 — BEZ TOHOHLE ŘÁDKU JE BACKEND SLEPÝ. Neodstraňovat.
    # `command.upgrade()` načte `migrations/env.py`, který volá `fileConfig()`
    # nad `alembic.ini`. Ten má `[logger_root] level = WARN` a `fileConfig`
    # navíc ve výchozím stavu **vypne existující loggery** ⇒ ⛔ od téhle chvíle
    # se v celém procesu zahodí VŠECHNO pod WARNING: `migrate_seed.done`,
    # všech 14 `*_sync.started`, `wearables.batch_start`, i selhání syncu.
    # ⚠️ Reálný dopad (4. 9. 2026): 19 řádků logu za 48 h a **tři dny mrtvá
    # synchronizace Oury, o které se nikdo nedozvěděl**.
    # ⭐ Logování si nastavuje aplikace (`utils/logging.py`), ⛔ ne migrace.
    alembic_cfg.attributes["configure_logger"] = False
    loop = asyncio.get_event_loop()
    async with startup_migration_lock():
        # Zámek drží právě jedna instance → v multi-instance migruje jen jedna.
        logger.info("startup.migrate_seed.begin_locked")
        await loop.run_in_executor(None, lambda: command.upgrade(alembic_cfg, "head"))

        # Seed only if DB is empty (first run)
        await run_seed_if_empty()

        # ⭐ U12 / F3 (18. 10. 2026): texty souhlasů v DB × consent_texts.json.
        # Chybí-li řádky (čistá instalace / zapomenutý seed), pustí se
        # idempotentní seed; produkce se souladem = no-op. Pod zámkem migrace
        # ⇒ seeduje jen jedna instance. ⛔ FAIL-SAFE: funkce nikdy nevyhazuje
        # a má časový strop — start, alarmy ani CGM smyčky nikdy neblokuje.
        try:
            from services.consent_seed_pri_startu import zajisti_texty_souhlasu

            await zajisti_texty_souhlasu()
        except Exception as _consent_seed_exc:  # noqa: BLE001
            logger.warning(
                "consent.seed_pri_startu.chyba",
                error=type(_consent_seed_exc).__name__,
            )
    logger.info("startup.migrate_seed.done")

    # M153: Start background Hypo Risk Monitor (every 5 min)
    from tasks.risk_monitor import schedule_risk_monitor
    start_scheduler(schedule_risk_monitor(), TASK_RISK)

    # M313: Start background Outcome Monitor (every 1 hour)
    from tasks.outcome_monitor import schedule_outcome_monitor
    start_scheduler(schedule_outcome_monitor(), TASK_OUTCOME)

    # Sprint 11: Start background Post-Meal Monitor (every 15 min).
    # Scans meal_events aged 1.5–2.5h, reads latest CGM, flags each
    # event with an alert level so the mobile client can surface a
    # local notification on its next poll.
    from tasks.post_meal_monitor import schedule_post_meal_monitor
    start_scheduler(schedule_post_meal_monitor(), TASK_POST_MEAL)

    # Start background Report Recalc Monitor (every 12h). Keeps the doctor
    # report's pre-computed tables (meal_responses / missed_bolus_events /
    # isf_estimates) fresh so it no longer shows "insufficient data" until
    # the user manually hits the /statistics/recalculate-* endpoints.
    from tasks.recalc_monitor import schedule_recalc_monitor
    start_scheduler(schedule_recalc_monitor(), TASK_RECALC)

    # 2026-07 Wearables auto-sync (every 6h): Oura API pull + Garmin real-time→daily
    # aggregation. Odstraní ruční spouštění agregace/oura sync.
    from tasks.wearables_sync import schedule_wearables_sync
    start_scheduler(schedule_wearables_sync(), TASK_WEARABLES)

    # 2026-07 Dexcom Share poller (~5 min): druhý CGM zdroj vedle Libre. Čte
    # Dexcom Share cloud → glucose_readings(source='dexcom_share'). Přeskočí se
    # bez DEXCOM_SHARE_USERNAME/PASSWORD (fail-closed) → dokud provozovatel nedostane
    # senzor a nevyplní .env, nedělá nic.
    from tasks.dexcom_sync import schedule_dexcom_sync
    start_scheduler(schedule_dexcom_sync(), TASK_DEXCOM)

    # 2026-07 LibreLinkUp poller (~60s): serverová REDUNDANCE pro Libre. Čte LLU
    # cloud → glucose_readings(source='libre_api') nezávisle na telefonu → Libre
    # „běží dvakrát" jako Dexcom (žádné díry pro model). Přeskočí se bez
    # cred_encryption_key nebo bez aktivního LibreConnection (fail-closed) →
    # dokud provozovatel nenaseeduje LLU creds (/libre/connect nebo seed skript),
    # nedělá nic.
    from tasks.libre_sync import schedule_libre_sync
    start_scheduler(schedule_libre_sync(), TASK_LIBRE)

    # F1 (2026-07): Bolus outcome monitor (každých 30 min). Vyhodnotí post-dose
    # CGM v okně [návrh, +4h] u bolus_suggestions bez outcome → zapíše outcome
    # (min/end/TIR/hypo/delta) + outcome_evaluated_at. Viz DESIGN-logging-feature.
    from tasks.bolus_outcome_monitor import schedule_bolus_outcome_monitor
    start_scheduler(schedule_bolus_outcome_monitor(), TASK_BOLUS_OUTCOME)

    # F2 (2026-07): Notification outcome monitor (každých 30 min). U notifikací
    # bez outcome zhodnotí následné CGM → naplnila se predikce? → outcome
    # ("hit"/"miss"/"na") + evaluated_at. Viz DESIGN-logging-feature.
    from tasks.notification_outcome_monitor import schedule_notification_outcome_monitor
    start_scheduler(schedule_notification_outcome_monitor(),
                    TASK_NOTIFICATION_OUTCOME)

    # FB-F (2026-07): Proactive alerts monitor (hodinově). Pre-computuje per-user
    # proaktivní signály (recovery/night-hypo/post-exercise/weekly) a edge-triggered
    # loguje JEN genuinně nové jemné alerty do notification_log → mobil je surface-uje
    # přes /alerts/proactive bez spamu. NIC neupravuje inzulín. Viz DESIGN-fable-features-FB-F.
    from tasks.proactive_alerts_monitor import schedule_proactive_alerts_monitor
    start_scheduler(schedule_proactive_alerts_monitor(), TASK_PROACTIVE)

    # 2026-07: Model A SHADOW scheduler (5 min) — SAMOSTATNÝ, izolovaný sběr
    # predikce↔realita jen pro user_id=1. Deployne se DORMANT: dokud
    # MODEL_SHADOW_ENABLED není true, každý tik jen zkontroluje kill-switch a
    # skončí (žádná práce). Nikdy nesahá na klinickou cestu. Fail-safe: import i
    # start jsou v try/except, aby shadow NIKDY neshodil start aplikace.
    try:
        from tasks.model_shadow_sync import schedule_model_shadow
        start_scheduler(schedule_model_shadow(), TASK_MODEL_SHADOW)
    except Exception as _model_shadow_task_exc:  # noqa: BLE001
        logger.error(
            "model_shadow.scheduler_start_failed",
            error=type(_model_shadow_task_exc).__name__,
        )

    # ⭐ NEW16 (V2b-A2, 2026-09-25, Q4 A 🔁): TÝDENNÍ přestavba historie jídel
    # (14 dní zpět, pojistka k přestavbě po každé změně). Start v try/except —
    # pojistka NIKDY nesmí shodit boot.
    try:
        from tasks.meal_protocol_rebuild_monitor import (
            schedule_meal_protocol_rebuild_monitor,
        )
        start_scheduler(schedule_meal_protocol_rebuild_monitor(),
                        TASK_MEAL_PROTOCOL_REBUILD)
    except Exception as _rebuild_task_exc:  # noqa: BLE001
        logger.error(
            "meal_protocol_rebuild_monitor.scheduler_start_failed",
            error=type(_rebuild_task_exc).__name__,
        )

    # ⭐ F9 (23. 10. 2026): darování dat — hodinový tik. Výchozí VYPNUTO
    # (DONATION_ENABLED=false ⇒ tik bez DB dotazu). Balíčky jen do odchozí
    # složky, ⛔ nic se neodesílá. Start v try/except — ⛔ nesmí shodit boot.
    try:
        from tasks.donation_export_monitor import schedule_donation_export_monitor
        from tasks.task_registry import TASK_DONATION_EXPORT
        start_scheduler(schedule_donation_export_monitor(), TASK_DONATION_EXPORT)
    except Exception as _donation_task_exc:  # noqa: BLE001
        logger.error(
            "donation_export_monitor.scheduler_start_failed",
            error=type(_donation_task_exc).__name__,
        )

    # 2026-08: flush SERVEROVÉ telemetrie chyb (paměťový buffer → app_error_log).
    # Samotný SBĚR běží už od setup_logging (structlog processor) a je čistě
    # paměťový; tahle smyčka jen jednou za minutu vyprázdní buffer do DB.
    # Kdyby se nespustila, chyby se dál sbírají do stropu bufferu a pak se
    # zahazují — aplikace ani alarmy tím nejsou dotčené. Start je proto v
    # try/except jako u shadow: telemetrie NIKDY nesmí shodit boot.
    try:
        from utils.logging_telemetry import schedule_server_error_flush
        start_scheduler(schedule_server_error_flush(), TASK_SERVER_ERROR_FLUSH)
    except Exception as _srv_err_task_exc:  # noqa: BLE001
        logger.error(
            "server_error_telemetry.scheduler_start_failed",
            error=type(_srv_err_task_exc).__name__,
        )

    logger.info("app.started", environment=settings.environment, port=settings.app_port)


@app.on_event("shutdown")
async def shutdown() -> None:
    logger.info("app.shutting_down")
    # AUD8-035: signál scheduler smyčkám HNED na začátku vypínání — rozdělaný tik
    # doběhne, další už nezačne. Signál je jen nastavení příznaku (neblokuje),
    # takže následující čekání na in-flight requesty a drain fire-and-forget
    # tasků slouží zároveň jako lhůta pro doběhnutí schedulerů.
    request_scheduler_stop()
    await asyncio.sleep(2)  # allow in-flight requests to finish
    # Graceful drain fire-and-forget tasků PŘED dispose enginu → jejich
    # `async with AsyncSessionLocal()` stihne await-nout session.close (jinak
    # RuntimeWarning "AsyncSession.close was never awaited" + nedokončený zápis).
    from utils.tasks import shutdown_background_tasks
    drained = await shutdown_background_tasks(timeout=5.0)
    if drained:
        logger.info("app.background_tasks_cancelled", count=drained)
    # AUD8-035: scheduler smyčky až TEĎ a s TVRDÝM stropem (max 2 s dohromady) —
    # dřív běžely dál a engine se disposnul pod jejich rozdělanou DB prací.
    # Strop je nutný: shutdown se nesmí zaseknout (docker stop → SIGKILL).
    cancelled = await shutdown_scheduler_tasks(grace=1.0, cancel_timeout=1.0)
    if cancelled:
        logger.info("app.schedulers_cancelled", count=cancelled)
    # 2026-08: poslední vyprázdnění bufferu serverových chyb PŘED dispose enginu.
    # Právě poslední minuta před restartem je ta zajímavá (restart bývá reakce
    # na poruchu). Ohraničené časem a nikdy nevyhazuje — shutdown se nesmí
    # zaseknout ani spadnout kvůli provoznímu logu.
    try:
        from utils.logging_telemetry import final_flush
        flushed = await final_flush(timeout=3.0)
        if flushed:
            logger.info("server_error_telemetry.final_flush", rows=flushed)
    except Exception:  # noqa: BLE001
        pass
    await engine.dispose()
    logger.info("app.shutdown_complete")
