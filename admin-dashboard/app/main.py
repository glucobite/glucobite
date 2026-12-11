from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime, timezone
import logging
from pathlib import Path
import secrets
from typing import Callable
from urllib.parse import parse_qs

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from jinja2 import Environment, FileSystemLoader, select_autoescape
from starlette.middleware.base import BaseHTTPMiddleware

from app.api_client import ApiError, DashboardApiClient
from app.alerting import HAAlertWatcher
from app.backup_status import snapshot as backup_snapshot
from app.config import DashboardSettings, SecretUnavailable, read_runtime_secret
from app.policy import (
    PATIENT_SOURCE_ANCHOR_LABELS,
    PATIENT_SOURCE_LABELS,
    PATIENT_SOURCE_STATE_LABELS,
    browser_policy,
    garmin_metric_summary,
    garmin_reject_summary,
    ingest_group_summary,
    outcome_summary,
    server_event_label,
)
from app.security import InMemorySessionStore, SessionRecord, constant_time_equal
from app.test_gate_status import read_test_gate_status
from app.versions import (
    app_update_verdict,
    app_version_verdict,
    backend_version_verdict,
    latest_app_version_from_system,
    note_html,
    note_plain,
    version_context,
    widget_version_verdict,
)


BASE_DIR = Path(__file__).resolve().parent
TEMPLATES = Environment(
    loader=FileSystemLoader(BASE_DIR / "templates"),
    autoescape=select_autoescape(("html", "xml")),
)
CSP = (
    "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'none'; "
    "form-action 'self'; script-src 'self' https://cdn.jsdelivr.net; "
    "style-src 'self'; img-src 'self' data:"
)
LOGGER = logging.getLogger("glucobite.admin_dashboard")


class SessionExpired(Exception):
    """AUD8-016: backendovy token uz neplati a nejde obnovit → vyzvi k reloginu."""


class SecurityHeadersMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        return response


def _render(template: str, *, status_code: int = 200, **context) -> HTMLResponse:
    return HTMLResponse(TEMPLATES.get_template(template).render(**context), status_code=status_code)


async def _urlencoded(request: Request) -> dict[str, str]:
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
    if content_type != "application/x-www-form-urlencoded":
        return {}
    try:
        body = (await request.body()).decode("utf-8", errors="strict")
        parsed = parse_qs(body, keep_blank_values=True, max_num_fields=8)
    except (UnicodeDecodeError, ValueError):
        return {}
    return {key: values[-1] for key, values in parsed.items() if values}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def _parse_iso(value: str | None) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def seconds_between(target: str | None, reference: str | None) -> int | None:
    """Kolik sekund je `target` PO `reference` (kladné = budoucnost, záporné = minulost).

    ⭐ Šablony s tím počítají relativní čas ("za 45 min" / "před 3 min") na
    kartách per-pacientského dohledu vůči razítku snímku dat (`source.as_of`),
    NE vůči hodinám v prohlížeči — stejně jako to backend dělá u vlastního
    `age_seconds`. Vrací `None`, když kterýkoli údaj chybí nebo se nedá
    naparsovat, aby šablona ukázala přiznané „—", ne vymyšlené číslo.
    """
    target_dt = _parse_iso(target)
    reference_dt = _parse_iso(reference)
    if target_dt is None or reference_dt is None:
        return None
    return int((target_dt - reference_dt).total_seconds())


TEMPLATES.globals["seconds_between"] = seconds_between
# ⭐ 2026-09-02: verdikt kompatibility verzí. Je to Jinja GLOBAL (ne kontext
# route), protože se vyhodnocuje nad daty, která přijdou až z backendu — verze
# APK je až uvnitř pole `data.patients[]`, verze backendu až v `data.backend`.
# ⛔ Obě funkce jsou čisté a nikdy nevyhazují: kdyby vyhodnocení verze shodilo
# render, přišel by dohled o stránku Pacienti kvůli kosmetickému údaji.
TEMPLATES.globals["app_version_verdict"] = app_version_verdict
TEMPLATES.globals["backend_version_verdict"] = backend_version_verdict
# 📱 2026-09-24: „potřebuje novou APK?" — verze pacienta × nejnovější vydané
# APK, které hlásí backend v `/system` (`data.backend.latest_app_version`).
# Čtyři stavy (✅ ⚠️ 🔴 ❔); ❔ ⛔ nikdy zelené. Čistá funkce, nikdy nevyhazuje.
TEMPLATES.globals["app_update_verdict"] = app_update_verdict
TEMPLATES.globals["latest_app_version_from_system"] = latest_app_version_from_system
# ⭐ 2026-09-07: ⌚ verze widgetu je od migrace 0080 PER PACIENTA
# (`p.app.widget_version`), takže se stejně jako APK musí vyhodnotit až
# v šabloně. ⚠️ Bere DVA argumenty — verzi a stáří jejího hlášení; bez toho
# druhého by „1.17.0" znamenalo totéž po pěti minutách i po třech měsících.
TEMPLATES.globals["widget_version_verdict"] = widget_version_verdict
# ⭐ 2026-09-07: skupinový verdikt „🚰 Tok dat ze zdrojů" (CGM jako skupina).
# Je to Jinja GLOBAL ze stejného důvodu jako verdikty verzí: vyhodnocuje se nad
# polem `data.ingest`, které přijde až z backendu. ⭐ A hlavně je to **TÁŽ
# funkce z `policy.py`, ze které rozhoduje hlídač** — obrazovka a poplach se
# tak ⛔ nemůžou rozejít. ⛔ Funkce nikdy nevyhazuje: kdyby souhrn shodil render,
# přišel by dohled o celý `/system` kvůli jedné větě.
TEMPLATES.globals["ingest_group_summary"] = ingest_group_summary
# ⌚ 2026-09-23: čerstvost Garminu PER METRIKA (`GB-CIQ-FRESH`). Táž funkce
# z `policy.py` staví text poplachu i řádky na `/system` — kroky už ⛔ nesmí
# schovat mrtvý tep ani na obrazovce, ani ve zprávě. Nikdy nevyhazuje.
TEMPLATES.globals["garmin_metric_summary"] = garmin_metric_summary
TEMPLATES.globals["garmin_reject_summary"] = garmin_reject_summary
# 🎯 2026-09-24: úspěšnost upozornění (hit / miss / ❔) per smyčka z
# `/system` → `schedulers.items[].outcome`. Táž funkce z `policy.py` dává
# tři stavy i popisky; ⛔ jen údaj na obrazovce, ⛔ žádný poplach. Nikdy
# nevyhazuje.
TEMPLATES.globals["outcome_summary"] = outcome_summary
# 👁️ 2026-09-23: per-pacientské „očekávané zdroje" na `/patients` — popisky
# stavů a kotev z `policy.py` (⛔ ne v šabloně), aby nový stav backendu nikdy
# nedošel na obrazovku syrový.
TEMPLATES.globals["PATIENT_SOURCE_LABELS"] = PATIENT_SOURCE_LABELS
TEMPLATES.globals["PATIENT_SOURCE_STATE_LABELS"] = PATIENT_SOURCE_STATE_LABELS
TEMPLATES.globals["PATIENT_SOURCE_ANCHOR_LABELS"] = PATIENT_SOURCE_ANCHOR_LABELS
# 🧾 2026-10-28 (329b): česky popisek k vybraným slugům serverových událostí
# na `/errors` (řez „typ chyby“). Neznámý slug zůstane syrový. Nikdy nevyhazuje.
TEMPLATES.globals["server_event_label"] = server_event_label
# ⭐ 2026-09-10: poznámky matice verzí se vykreslovaly jako HOLÝ TEXT, takže se
# na `/patients` doslova vypisovaly hvězdičky (`**takhle**`). ⛔ Odpovědí ⛔ NENÍ
# `|safe` — dohled nikde nevkládá HTML z dat a tohle nesmí být první výjimka.
# ⭐ `note_html` escapuje CELÝ vstup a TEPRVE PAK zvýrazní právě dva vzory
# (`**` → <strong>, backtick → <code>), takže z něj ⛔ nemá jak vylézt značka.
# ⚠️ `note_plain` je pro `title=` — v atributu se HTML ⛔ nevykreslí.
TEMPLATES.filters["note_html"] = note_html
TEMPLATES.filters["note_plain"] = note_plain


def _build_default_client(settings: DashboardSettings) -> DashboardApiClient | None:
    try:
        service_key = read_runtime_secret("service-key")
    except SecretUnavailable:
        return None
    return DashboardApiClient(
        base_url=settings.backend_origin,
        service_key=service_key,
        timeout_seconds=settings.api_timeout_seconds,
        stale_after_seconds=settings.stale_after_seconds,
    )


def _backup_files(settings: DashboardSettings) -> dict[str, dict]:
    """Stav potvrzenek — ⭐ pět karet, pět souborů.

    hlavní záloha dat · druhá kopie dat · ⭐ záloha celého serveru (2026-09-02)
    · 🔐 TLS certifikát (2026-09-08) · 🧹 úklid dat (2026-09-17).

    ⚠️ Jméno funkce (`_backup_files`) je ⛔ užší než obsah — jsou tu i věci,
    které se zálohami nesouvisejí. ⭐ Nechává se schválně: přejmenování by
    znamenalo sáhnout na `backup=` v kontextu šablony a na klíč, podle kterého
    to čte `/system` i hlídač poplachů, a to je riziko ⛔ bez užitku.
    📌 Pravda o obsahu je tady v docstringu a v `backup_status.snapshot`.

    ⚠️ 4. 9. 2026 (dohled 1.9.2) tu ubyl **čtvrtý** soubor
    `nas_pull_status.json`. Patřil k variantě „NAS si zálohy sám odveze přes
    SSH", která byla 3. 9. zamítnuta a ⛔ nikdy neběžela ⇒ ten soubor ⛔ nikdy
    nevznikl. ⭐ Druhá kopie dál vzniká **pushem** (`scripts/backup-to-nas.sh`,
    cron 4:20) a čte se z `nas_copy_status.json`.

    ⭐ JEDEN zdroj pro obrazovku `/system` i pro hlídač alertů — kdyby to byly
    dvě cesty, mohly by se rozejít a dashboard by ukazoval něco jiného, než
    na co se posílá webhook.

    ⚠️ Čte se synchronně přímo v request handleru: jsou to tři soubory po
    ~200 B na LOKÁLNÍM disku (`${GB_HOME}/data/`, ⛔ ne na NFS),
    takže to nemá co blokovat. ⛔ Kdyby se sem někdy dostala síťová cesta,
    musí to jít do `asyncio.to_thread` — jinak jeden spadlý mount zastaví
    celý dohled.
    """
    return backup_snapshot(
        backup_path=settings.backup_status_path,
        nas_copy_path=settings.nas_copy_status_path,
        server_backup_path=settings.server_backup_status_path,
        cert_path=settings.cert_status_path,
        # 🧹 2026-09-17: pátá potvrzenka — ÚKLID DAT. ⭐ Soubor se psal od
        # 26. 8. a ⛔ nikdo ho nečetl; tenhle řádek je ta chybějící půlka.
        cleanup_path=settings.cleanup_status_path,
        # 🔴 2026-09-21: deníky selhání — ⭐ „ZÁLOHA SELHALA 5×" místo
        # ❔ „NEVÍME". Potvrzenka dokládá úspěch, deník neúspěch.
        nas_copy_failures_path=settings.nas_copy_failures_path,
        server_backup_failures_path=settings.server_backup_failures_path,
        # 🧹 2026-09-26 (V5-Z3): deník selhání úklidu ⇒ 🔴 „ÚKLID SELHAL" místo ❔.
        cleanup_failures_path=settings.cleanup_failures_path,
    )


def _build_alert_watcher(
    settings: DashboardSettings, backend: DashboardApiClient | None
) -> HAAlertWatcher | None:
    if not settings.alerting_enabled or backend is None:
        return None
    try:
        webhook_url = read_runtime_secret("ha-webhook-url")
        username = read_runtime_secret("admin-username")
        password = read_runtime_secret("admin-password")
        return HAAlertWatcher(
            client=backend,
            admin_username=username,
            admin_password=password,
            webhook_url=webhook_url,
            dashboard_url=settings.public_dashboard_url,
            interval_seconds=settings.alerting_interval_seconds,
            reminder_hours=settings.alerting_reminder_hours,
            # ⛔ NEZÁVISLÁ CESTA VEN. Obojí je VOLITELNÉ a chybějící secret
            # watcher NESHODÍ — jinak by přidání druhé cesty mohlo shodit tu
            # první, což je přesně opačně, než jak má redundance fungovat.
            secondary_webhook_url=_optional_secret("alert-webhook-secondary-url"),
            deadman_ping_url=_optional_secret("alert-deadman-ping-url"),
            # ⭐ 2026-09-02: stav záloh se čte ZE SOUBORU, ne z backendu (viz
            # `app/backup_status.py`). Čte se v KAŽDÉM cyklu znovu — soubor se
            # jednou denně přepíše a cachovat by znamenalo hlásit včerejšek.
            backup_reader=lambda: _backup_files(settings),
            # ⭐ VM 16. 11. 2026: po (re)startu jedna zpráva „hlídač běží
            # a vidí data" — jinak by se správce po opravě webhooku nebo
            # servisního klíče a `restart dohled` nedozvěděl, že to funguje.
            announce_startup=True,
        )
    except (SecretUnavailable, ValueError):
        LOGGER.warning("alert_watcher.disabled_missing_or_invalid_config")
        return None


def _optional_secret(name: str) -> str | None:
    """Secret, jehož nepřítomnost NENÍ chyba (jen se ta cesta nepoužije)."""
    try:
        return read_runtime_secret(name)
    except SecretUnavailable:
        LOGGER.info("alert_watcher.optional_channel_absent name=%s", name)
        return None


def create_app(
    *,
    settings: DashboardSettings | None = None,
    api_client: DashboardApiClient | None = None,
    alert_watcher: HAAlertWatcher | None = None,
) -> FastAPI:
    config = settings or DashboardSettings()
    backend = api_client or _build_default_client(config)
    watcher = alert_watcher or _build_alert_watcher(config, backend)
    sessions = InMemorySessionStore(config.session_idle_seconds, config.session_absolute_seconds)

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        task = asyncio.create_task(watcher.run(), name="ha-alert-watcher") if watcher else None
        application.state.alert_watcher_started = task is not None
        try:
            yield
        finally:
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    dashboard = FastAPI(
        title="GlucoBite Admin Dashboard",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    dashboard.add_middleware(SecurityHeadersMiddleware)
    dashboard.mount("/static", StaticFiles(directory=BASE_DIR / "static"), name="static")

    def session_for(request: Request) -> SessionRecord | None:
        return sessions.get(request.cookies.get(config.session_cookie))

    def expired_response() -> RedirectResponse:
        """AUD8-016: session prezila backendovy token → fail-closed relogin.
        Nikdy nerenderujeme stranku plnou "neznamych dat" jako by bylo vse OK.
        """
        response = RedirectResponse("/login?expired=1", status_code=303)
        response.delete_cookie(config.session_cookie, path="/")
        return response

    async def refresh_if_needed(request: Request, record: SessionRecord) -> None:
        """AUD8-016: proaktivni vymena access tokenu pres refresh cookie.

        Deje se na JEDNOM miste (pred fetchi dane stranky), takze paralelni
        gather nikdy nespusti nekolik refreshu naraz. Selhani → SessionExpired.
        """
        if backend is None:
            return
        age = (datetime.now(timezone.utc) - record.validated_at).total_seconds()
        if age < config.access_refresh_after_seconds:
            return
        try:
            token = await asyncio.to_thread(
                backend.refresh, record.credentials.refresh_cookie
            )
        except ApiError as exc:
            LOGGER.warning("admin_dashboard.refresh_failed code=%s", exc.code)
            raise SessionExpired from None
        if sessions.rotate_access_token(
            request.cookies.get(config.session_cookie), token
        ) is None:
            raise SessionExpired

    async def require_admin(request: Request) -> SessionRecord | RedirectResponse:
        record = session_for(request)
        if record is None:
            return RedirectResponse("/login", status_code=303)
        try:
            await refresh_if_needed(request, record)
        except SessionExpired:
            sessions.destroy(request.cookies.get(config.session_cookie))
            return expired_response()
        return record

    def session_still_authenticated(sources: dict[str, dict]) -> bool:
        """AUD8-016: 401/403 z backendu se v obalce jevi jako state=unknown.
        Kdyz i po refreshi prijde neautentizovana odpoved, session je mrtva.
        """
        return not any(
            isinstance(envelope, dict)
            and envelope.get("error_code") in {"unauthenticated", "admin_required"}
            for envelope in sources.values()
        )

    async def gather_sources(jobs: dict[str, Callable[[], dict]]) -> dict[str, dict]:
        """AUD8-036: blokujici urllib fetche paralelne a mimo event loop.

        Puvodne se 7 fetchu overview volalo SEKVENCNE primo z async route →
        pomaly backend zablokoval cely event loop na desitky sekund (7 × 4 s
        timeout) a s nim i /health a vsechny ostatni requesty. to_thread je
        odsune do threadpoolu, semafor drzi pocet soubeznych spojeni na uzde.
        """
        semaphore = asyncio.Semaphore(max(1, config.fetch_concurrency))

        async def run(job: Callable[[], dict]) -> dict:
            async with semaphore:
                return await asyncio.to_thread(job)

        keys = list(jobs)
        results = await asyncio.gather(*(run(jobs[key]) for key in keys))
        return dict(zip(keys, results))

    def unsafe_request_allowed(request: Request) -> bool:
        host = request.headers.get("host", "").split(":", 1)[0].lower()
        if host not in config.allowed_hosts:
            return False
        origin = request.headers.get("origin", "")
        # Origin je bonusovy CSRF signal. Prazdny Origin i literal "null" (Firefox ho
        # posle u same-origin form POST kvuli Referrer-Policy: no-referrer) jsou
        # legitimni same-origin requesty -> tolerujeme (chrani SameSite=Strict cookie +
        # Host check + nginx IP allowlist + rate-limit). REALNY cizi Origin (napr.
        # https://evil.tld) prohlizec posle jen u cross-origin/CSRF utoku -> odmitnut.
        if origin not in ("", "null") and origin not in config.allowed_origins:
            return False
        return True

    def fetch(record: SessionRecord, endpoint: str, *, window: str | None = None) -> dict:
        if backend is None:
            return DashboardApiClient._unknown_envelope("secret_unavailable")
        return backend.get(endpoint, record.credentials.access_token, window=window)

    def fetch_study_invites(record: SessionRecord) -> dict:
        if backend is None:
            return DashboardApiClient._unknown_envelope("secret_unavailable")
        return backend.get_study_invites(record.credentials.access_token)

    def fetch_patient_ops(record: SessionRecord) -> dict:
        """⭐ Per-pacientský provozní stav. Jde přes `get_patient_ops`, ne přes
        obecné `fetch` — ta metoda má fail-closed kontrolu soukromí (odmítne
        řez, ve kterém by byl desetinný údaj nebo neanonymní štítek)."""
        if backend is None:
            return DashboardApiClient._unknown_envelope("secret_unavailable")
        return backend.get_patient_ops(record.credentials.access_token)

    def fetch_foods_not_found(record: SessionRecord) -> dict:
        """⭐ U7-7: „Potraviny: co lidé nenajdou" — přes `get_foods_not_found`
        (fail-closed kontrola tvaru), ⛔ ne přes obecné `fetch`."""
        if backend is None:
            return DashboardApiClient._unknown_envelope("secret_unavailable")
        return backend.get_foods_not_found(record.credentials.access_token)

    def fetch_study_summary(record: SessionRecord) -> dict:
        if backend is None:
            return DashboardApiClient._unknown_envelope("secret_unavailable")
        return backend.get_study_summary(record.credentials.access_token)

    def history_window(request: Request) -> str:
        requested = request.query_params.get("window", "7d")
        return requested if requested in {"7d", "30d", "90d"} else "7d"

    def audit(record: SessionRecord, action: str, section: str) -> bool:
        delivered = False
        if backend is not None:
            delivered = backend.audit(
                record.credentials.access_token,
                action=action,
                section=section,
                occurred_at=_now(),
            )
        if not delivered:
            LOGGER.warning(
                "admin_dashboard.audit_delivery_failed action=%s section=%s",
                action,
                section,
            )
        return delivered

    async def context(
        request: Request, record: SessionRecord, section: str, **sources: dict
    ) -> dict:
        audit_section = {
            "accounts-consents": "accounts_consents",
            "provenance": "overview",
        }.get(section, section)
        # AUD8-036: audit je take blokujici HTTP volani → mimo event loop.
        await asyncio.to_thread(audit, record, "admin_dashboard.view", audit_section)
        selected_history_window = sources.pop("history_window", None)
        study_target = sources.pop("study_target", None)
        return {
            "request": request,
            "csrf_token": record.csrf_token,
            "section": section,
            "sources": sources,
            "fetched_at": _now(),
            "history_window": selected_history_window,
            "study_target": study_target,
            "dashboard_policy": browser_policy(),
            # 🧩 U14 / F9: tvrzení platná jen pro produkci ⇒ z konfigurace.
            "provoz": config.provoz_context(),
            # ⭐ F0 D (majitel 3. 11. 2026): cesta projektu / provozní uživatel
            # v návodech stránky Systém z konfigurace (výchozí = dnešní text).
            "server_ops": config.server_ops_context(),
            # 🔒 RUN9d (10. 11. 2026): karta „Kopie záloh na NAS“ jen u majitele
            # (`DASHBOARD_NAS_COPY_CARD`); jinak obecná „Denní záloha“.
            "nas_copy_card": bool(config.nas_copy_card),
            # ⭐ VV-D2/D3 (29. 10. 2026): veřejné jméno serveru z konfigurace
            # (`DASHBOARD_PUBLIC_SERVER_HOST`); None ⇒ šablona řekne „nenastaveno".
            "server_host": config.public_server_host or None,
        }

    def alerting_status() -> str:
        """Stav hlídače alertů: ``armed`` | ``off`` | ``misconfigured``.

        ⚠️ POZITIVNÍ DETEKCE (2026-08-25). Do téhle chvíle NEEXISTOVAL způsob,
        jak zvenčí zjistit, jestli dohled vůbec umí zakřičet. ``/ready`` vracel
        ``ready`` úplně stejně s hlídačem i bez něj a jediná stopa po chybějícím
        secretu byla **jedna** řádka ``alert_watcher.disabled_missing_or_invalid_config``
        v logu při startu — která se během pár dní odroluje.

        Dohled, o kterém nevíš, jestli hlídá, je horší než žádný: spoléháš na něj.

        - ``armed``        — hlídač běží, webhook je nastavený
        - ``off``          — vypnuto vědomě (``ALERTING_ENABLED=false``)
        - ``misconfigured`` — ⛔ ZAPNUTO, ale hlídač se nepostavil
          (typicky chybí/prázdný secret ``ha-webhook-url``) → **nechodí NIC**
        """
        if getattr(dashboard.state, "alert_watcher_started", False):
            return "armed"
        return "off" if not config.alerting_enabled else "misconfigured"

    def alerting_channels() -> dict[str, bool]:
        """Fakt, ne rozhodnutí: vidí TENHLE kontejner volitelné kanály ven?

        ⭐ 2026-09-01 NÁLEZ: ``alert-deadman-ping-url`` a
        ``alert-webhook-secondary-url`` jsou secrety, které ``redeploy.sh``
        nemountoval (jen ``ha-webhook-url`` + trojice login secretů).
        Operátor by si secret založil na hostu podle
        ``docs/NAVOD-HLIDAC-HLIDACE.md``, restartoval dohled, a nic by se
        nezměnilo — ``_optional_secret`` chybějící soubor tiše polkne (jen
        log řádek, který nikdo nečte) a ``HAAlertWatcher`` se bez něj klidně
        postaví dál. Výsledek: „nikdy nenastaveno" a „nastaveno na hostu, ale
        nedoletlo mountem" vypadaly na dashboardu úplně stejně — v obou
        případech nic.

        Mount je teď opravený (viz ``deploy/redeploy.sh``), ale appka
        ZEVNITŘ kontejneru nemá jak poznat, jestli operátor na hostu vůbec
        něco vytvořil — to ví jen on. Tahle funkce tedy netvrdí „OK" ani
        „problém", jen ukazuje HOLÝ STAV (vidí/nevidí kanál), aby si ho
        operátor mohl hned na ``/system`` porovnat s tím, co sám nastavil —
        místo aby to zjistil až za hodinu na healthchecks.io, nebo vůbec.
        """
        return {
            "secondary_channel_configured": bool(
                watcher is not None and watcher.has_secondary_channel
            ),
            "deadman_ping_configured": bool(
                watcher is not None and watcher.has_deadman_ping
            ),
        }

    def backend_auth_status() -> str:
        """``ok`` | ``unauthenticated`` | ``unreachable`` | ``unknown`` — VIDÍ hlídač backend?

        👁️ VM-56-1 (1.18.1): ``unreachable`` = backend v posledním cyklu
        neodpověděl (výpadek) — dřív tu zůstalo ``ok``.

        ⭐ VM 16. 11. 2026: `alerting: armed` = hlídač se ⭐ postavil, ⛔ ne
        že backend přijímá servisní klíč. Při špatném klíči backend vracel
        401 a `/ready` přesto hlásil `ready … armed`. ⇒ Fakt z posledního
        cyklu hlídače; bez hlídače (alerting vypnutý) ❔ ``unknown``.
        ⚠️ Jen informace: `status` zůstává `ready` a HTTP 200 (deploy skripty
        čtou `"status":"ready"` a `"alerting":"armed"`), stejně jako `alerting`.
        """
        if watcher is None or not getattr(dashboard.state, "alert_watcher_started", False):
            return "unknown"
        value = getattr(watcher, "backend_auth", "unknown")
        return value if value in {"ok", "unauthenticated", "unreachable"} else "unknown"

    @dashboard.get("/health", include_in_schema=False)
    async def health():
        return {
            "status": "ok" if backend is not None else "degraded",
            "mode": "api-adapter",
            "alerting": alerting_status(),
            "backend_auth": backend_auth_status(),
        }

    @dashboard.get("/ready", include_in_schema=False)
    async def ready():
        if backend is None:
            return HTMLResponse(
                '{"status":"not_ready","mode":"api-adapter"}',
                status_code=503,
                media_type="application/json",
            )
        # `alerting` je ZÁMĚRNĚ jen informace, ne důvod k 503: dashboard bez
        # notifikací je pořád užitečný a nesmí kvůli nim spadnout deploy.
        return {
            "status": "ready",
            "mode": "api-adapter",
            "alerting": alerting_status(),
            "backend_auth": backend_auth_status(),
        }

    @dashboard.get("/login", response_class=HTMLResponse)
    async def login_page(request: Request):
        login_csrf_token = secrets.token_urlsafe(32)
        # AUD8-016: ?expired=1 = session prezila backendovy token a byla
        # zahozena. Rekni to nahlas, misto tiche stranky s "neznamymi daty".
        expired = request.query_params.get("expired") == "1"
        response = _render(
            "login.html",
            request=request,
            error="Přihlášení vypršelo — přihlaste se prosím znovu." if expired else None,
            login_csrf_token=login_csrf_token,
        )
        response.set_cookie(
            config.login_csrf_cookie,
            login_csrf_token,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/login",
            max_age=config.login_csrf_seconds,
        )
        return response

    @dashboard.post("/login")
    async def login(request: Request):
        if not unsafe_request_allowed(request):
            return HTMLResponse("request_not_allowed", status_code=403)
        form = await _urlencoded(request)
        login_csrf_cookie = request.cookies.get(config.login_csrf_cookie, "")
        login_csrf_form = form.get("login_csrf_token", "")
        if not login_csrf_cookie or not login_csrf_form or not constant_time_equal(
            login_csrf_cookie, login_csrf_form
        ):
            return HTMLResponse("csrf_invalid", status_code=403)
        email, password = form.get("email", ""), form.get("password", "")
        if backend is None or not email or not password:
            return _render(
                "login.html",
                request=request,
                error="Přihlášení se nezdařilo.",
                login_csrf_token=login_csrf_form,
            )
        try:
            # AUD8-036: login je blokujici HTTP volani → mimo event loop.
            credentials = await asyncio.to_thread(backend.login, email, password)
        except ApiError as exc:
            status = 403 if exc.code == "admin_required" else 200
            return _render(
                "login.html",
                request=request,
                error="Přihlášení se nezdařilo.",
                login_csrf_token=login_csrf_form,
                status_code=status,
            )
        session_id, record = sessions.create(credentials)
        probe = await asyncio.to_thread(fetch, record, "/overview")
        if probe.get("error_code") in {"unauthenticated", "admin_required"}:
            sessions.destroy(session_id)
            return HTMLResponse(probe["error_code"], status_code=403)
        await asyncio.to_thread(audit, record, "admin_dashboard.login", "overview")
        response = RedirectResponse("/", status_code=303)
        response.set_cookie(
            config.session_cookie,
            session_id,
            secure=True,
            httponly=True,
            samesite="strict",
            path="/",
            max_age=config.session_absolute_seconds,
        )
        response.delete_cookie(config.login_csrf_cookie, path="/login")
        return response

    @dashboard.post("/logout")
    async def logout(request: Request):
        record = session_for(request)
        if record is None:
            return RedirectResponse("/login", status_code=303)
        if not unsafe_request_allowed(request):
            return HTMLResponse("request_not_allowed", status_code=403)
        form = await _urlencoded(request)
        if not constant_time_equal(form.get("csrf_token", ""), record.csrf_token):
            return HTMLResponse("csrf_invalid", status_code=403)
        await asyncio.to_thread(audit, record, "admin_dashboard.logout", "overview")
        sessions.destroy(request.cookies.get(config.session_cookie))
        response = RedirectResponse("/login", status_code=303)
        response.delete_cookie(config.session_cookie, path="/")
        return response

    async def render_section(
        request: Request,
        record: SessionRecord,
        template: str,
        section: str,
        jobs: dict[str, Callable[[], dict]],
        **extras: object,
    ) -> HTMLResponse | RedirectResponse:
        """AUD8-036 + AUD8-016 na jednom miste: paralelni bounded fetch, pak
        kontrola, ze session je porad autentizovana, a teprve pak render."""
        sources = await gather_sources(jobs)
        if not session_still_authenticated(sources):
            sessions.destroy(request.cookies.get(config.session_cookie))
            LOGGER.warning("admin_dashboard.session_unauthenticated section=%s", section)
            return expired_response()
        return _render(
            template,
            **(await context(request, record, section, **sources, **extras)),
        )

    @dashboard.get("/", response_class=HTMLResponse)
    async def overview(request: Request):
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        window = history_window(request)
        return await render_section(
            request,
            record,
            "overview.html",
            "overview",
            {
                "overview": lambda: fetch(record, "/overview"),
                "models": lambda: fetch(record, "/models"),
                "shadow": lambda: fetch(record, "/model-a/shadow", window="7d"),
                "shadow_aggregate": lambda: fetch(
                    record, "/model-a/shadow-aggregate", window="7d"
                ),
                "shadow_history": lambda: fetch(
                    record, "/history/model-a-shadow", window=window
                ),
                "shadow_aggregate_history": lambda: fetch(
                    record, "/history/model-a-shadow-aggregate", window=window
                ),
                "shadow_comparison": lambda: fetch(
                    record, "/history/model-a-shadow", window="60d"
                ),
            },
            history_window=window,
        )

    @dashboard.get("/system", response_class=HTMLResponse)
    async def system(request: Request):
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        window = history_window(request)
        return await render_section(
            request,
            record,
            "system.html",
            "system",
            {
                "system": lambda: fetch(record, "/system"),
                "ingest_health": lambda: fetch(record, "/system/ingest-health"),
                "ingest_history": lambda: fetch(
                    record, "/history/ingest", window=window
                ),
                "ingest_comparison": lambda: fetch(
                    record, "/history/ingest", window="60d"
                ),
            },
            history_window=window,
            # ⭐ 2026-09-01: viditelnost hlídače alertů + jeho volitelných
            # kanálů (viz alerting_channels výš) — dřív nikde v UI, jen v
            # /health a /ready JSONu, který si nikdo neotevírá.
            alerting={"status": alerting_status(), **alerting_channels()},
            # ⭐ 2026-09-02: stav záloh (hlavní + druhá kopie na NAS). Do
            # dneška se `nas_copy_status.json` nikde nečetl, takže „kopie na
            # NAS přestala chodit" byla porucha bez pozorovatele.
            backup=_backup_files(config),
            # 🔬 2026-09-23: NOČNÍ BĚH CELÉ BACKENDOVÉ SADY (cron 3:30). Sada
            # byla 19.–21. 9. červená a nikdo to nevěděl; potvrzenku od 22. 9.
            # psal skript a ⛔ nikdo ji nečetl. ⭐ Tři stavy, ⛔ ne dva.
            # ⚠️ ZÁMĚRNĚ mimo `_backup_files`: karta ano, webhook ne (viz
            # docstring `app/test_gate_status.py`).
            test_gate=read_test_gate_status(
                config.test_gate_status_path,
                failures_path=config.test_gate_failures_path,
            ),
            # ⭐ 2026-09-02: čísla verzí součástí. Do dneška neexistoval způsob,
            # jak z prohlížeče zjistit, co na serveru běží — jediným
            # identifikátorem byl tag docker image, viditelný jen přes SSH.
            versions=version_context(),
        )

    @dashboard.get("/models", response_class=HTMLResponse)
    async def models(request: Request):
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        return await render_section(
            request,
            record,
            "models.html",
            "models",
            {
                "models": lambda: fetch(record, "/models"),
                "model_a": lambda: fetch(record, "/model-a/status"),
            },
        )

    @dashboard.get("/accounts-consents", response_class=HTMLResponse)
    async def accounts_consents(request: Request):
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        window = history_window(request)
        return await render_section(
            request,
            record,
            "accounts_consents.html",
            "accounts-consents",
            {
                "accounts": lambda: fetch(record, "/accounts-consents"),
                "accounts_history": lambda: fetch(
                    record, "/history/accounts", window=window
                ),
                "accounts_comparison": lambda: fetch(
                    record, "/history/accounts", window="60d"
                ),
            },
            history_window=window,
        )

    @dashboard.get("/patients", response_class=HTMLResponse)
    async def patients(request: Request):
        """⭐ JEDNA OBRAZOVKA: „fungovaly testerovi v noci alarmy?"

        Per pacienta (pseudonymně): kdy dorazila poslední CGM hodnota, jak
        velká byla v noci největší díra, běží mu sledování na pozadí, má
        oprávnění, vystřelila pojistka mrtvého muže, kdy naposledy dal telefon
        o sobě vědět a jakou má verzi APK.

        ⛔ ŽÁDNÁ ZDRAVOTNÍ DATA — a když by jich backend omylem poslal,
        `get_patient_ops` řez zahodí a stránka ukáže „nevím".
        """
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        return await render_section(
            request,
            record,
            "patients.html",
            "patients",
            {
                "patients": lambda: fetch_patient_ops(record),
                # 📱 2026-09-24: `/system` jen kvůli `data.backend.latest_app_version`
                # — „má pacient starší APK, než je k mání?" se srovnává se
                # STEJNÝM číslem, jaké server říká telefonu. Když se nenačte,
                # sloupec „Nová APK?" ukáže ❔, ⛔ stránka nespadne.
                "system": lambda: fetch(record, "/system"),
            },
            # ⭐ 2026-09-02: „co má pacient nainstalované a je to problém?"
            # Verdikt sám počítá Jinja global `app_version_verdict`; tohle je
            # kontext kolem něj (co je aktuální APK, proč o widgetu nevíme).
            versions=version_context(),
        )

    @dashboard.get("/study", response_class=HTMLResponse)
    async def study(request: Request):
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        return await render_section(
            request,
            record,
            "study.html",
            "study",
            {
                "study_invites": lambda: fetch_study_invites(record),
                "study_summary": lambda: fetch_study_summary(record),
            },
            study_target=config.study_recruitment_target,
        )

    @dashboard.get("/errors", response_class=HTMLResponse)
    async def errors(request: Request):
        """0065: co se v appce nejčastěji rozbíjí (agregát bez PHI).

        Backend vrací JEN technické skupiny (typ chyby / endpoint / obrazovka /
        verze APK) a metriku „kolikrát", nikdy volný text, user ID ani kohortní
        počty. Když nikdo nedal souhlas `analytics_diagnostics`, je tabulka
        prázdná → stav `not_instrumented` (NE falešná zelená).
        """
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        window = history_window(request)
        return await render_section(
            request,
            record,
            "errors.html",
            "errors",
            {"errors": lambda: fetch(record, "/errors/top", window=window)},
            history_window=window,
        )

    @dashboard.get("/foods", response_class=HTMLResponse)
    async def foods(request: Request):
        """⭐ U7-7 (15. 10. 2026): „Potraviny: co lidé nenajdou".

        Dvě tabulky top 20 — EAN (s odkazem na Open Food Facts) a textová
        hledání: počet, kolikrát OFF neodpověděl (šedě — limit / chyba,
        ⛔ není to důkaz, že výrobek chybí), první a poslední den.
        ⛔ Bez poplachů: stránka jen ukazuje, do alertů nevstupuje.
        Prázdná data ⇒ „zatím nic"; chyba backendu ⇒ „nenačetlo se" (DK11).
        """
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        return await render_section(
            request,
            record,
            "foods.html",
            "foods",
            {"foods": lambda: fetch_foods_not_found(record)},
        )

    @dashboard.get("/provenance", response_class=HTMLResponse)
    async def provenance(request: Request):
        record = await require_admin(request)
        if isinstance(record, RedirectResponse):
            return record
        return await render_section(
            request,
            record,
            "provenance.html",
            "provenance",
            {"overview": lambda: fetch(record, "/overview")},
        )

    return dashboard


app = create_app()


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
