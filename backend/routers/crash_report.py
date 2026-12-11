"""Crash report endpoint for M14.

POST /api/v1/crash-report — receives crash report and emails it.
No authentication required. Health data is sanitized.

2026-09-21 (backlog „crash report jde přes smtplib.SMTP('localhost', 25)“):
e-mail se posílá přes ``aiosmtplib`` a TU SAMOU ``SMTP_*`` konfiguraci jako
reset hesla (``routers/password_reset.py``). Dřív se blokujícím ``smtplib``
zkoušel port 25 na localhostu, kde v kontejneru nic neposlouchá — uživatel
dostal 200, do logu šlo jen ``smtp_unavailable`` a nikomu nic nepřišlo.
Adresát jde z ``CRASH_REPORT_EMAIL_TO``.

⭐ VV-S1 / VV-S2 (28. 10. 2026, „GlucoBite Open"): ⛔ žádné výchozí osobní
adresy ani SMTP server majitele v kódu. Prázdné ``CRASH_REPORT_EMAIL_TO`` /
``SMTP_HOST`` / ``SMTP_USER`` / ``SMTP_PASSWORD`` = posílání hlášení e-mailem
VYPNUTÉ: endpoint dál vrací 200 (klient report odeslal; ⛔ žádné opakování),
v odpovědi řekne, že e-mail na tomhle serveru nastavený není, do logu jde
``crash_report.smtp_not_configured`` (DK11) a ``version-info`` →
``modules.crash_report_email = false``. Majitel nastavil hodnoty v ``.env``
na serveru 28. 10. 2026.
"""

import os
import re
from datetime import datetime, timezone
from email.message import EmailMessage

import aiosmtplib
import bleach
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
# AUDIT-FIX 2026-06 v2: endpoint je bez auth → rate limit proti e-mail
# bombingu (kazdy report = pokus o odeslani e-mailu).
from middleware.rate_limit import crash_report_rate_limit
from models.consent_purpose import ConsentPurpose
from routers.auth import get_current_user_optional
from services.consent_service import ConsentService
from utils.log_redaction import sanitize_technical_text
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(tags=["crash-report"])

# SMTP konfigurace z prostředí — STEJNÉ proměnné a STEJNÉ výchozí hodnoty jako
# `routers/password_reset.py` (jeden účet pro odchozí poštu, ne dva).
# ⭐ VV-S1/VV-S2 (28. 10. 2026): ⛔ žádné výchozí hodnoty majitele — prázdné
# = vypnuto (viz docstring modulu). Odesílatel bez SMTP_FROM = SMTP_USER.
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip() or SMTP_USER
# Adresát hlášení pádů. ⛔ Bez fallbacku — prázdné = e-mail s pády vypnutý.
CRASH_EMAIL_TO = os.getenv("CRASH_REPORT_EMAIL_TO", "").strip()

#: DK11: co klient uslyší, když server e-mail s pády nastavený nemá.
#: ⭐ R2-6 (29. 10. 2026): věta dřív tvrdila „only logged", ale do logu šla jen
#: verze a platforma — chyba a stack se zahodily. Teď se do logu opravdu zapíše
#: OČIŠTĚNÝ obsah (``crash_report.logged_without_email``) a věta říká přesně to.
ZPRAVA_BEZ_EMAILU = (
    "Crash report received, but this server has no crash report e-mail "
    "configured (CRASH_REPORT_EMAIL_TO / SMTP_*) — the report was written to "
    "the server log only (redacted, error and shortened stack trace)."
)

#: ⭐ R2-6: stropy očištěného obsahu v logu (log není archiv hlášení).
LOG_MAX_ERROR = 500
LOG_MAX_STACK = 2000


class CrashReportRequest(BaseModel):
    app_version: str = ""
    platform: str = ""
    device: str = ""
    error: str = ""
    stack_trace: str = ""
    extra: str = ""


class CrashReportResponse(BaseModel):
    message: str


@router.post(
    "/crash-report",
    response_model=CrashReportResponse,
    summary="Submit crash report",
    description="Receives a crash report from the mobile app. No auth required. Health data is stripped.",
)
async def submit_crash_report(
    body: CrashReportRequest,
    _rl: None = Depends(crash_report_rate_limit),  # AUDIT-FIX 2026-06 v2
    user=Depends(get_current_user_optional),
    db: AsyncSession = Depends(get_db),
) -> CrashReportResponse:
    # Test 10 (consent): je-li žadatel PŘIHLÁŠEN a vynucování zapnuté, respektuj
    # opt-out `crash_reports` — bez souhlasu se payload NESBÍRÁ (neposílá e-mail),
    # ale služba běží dál (2xx). Anonym (bez tokenu) i enforced=False → beze změny.
    if user is not None and settings.consent_enforced:
        has = await ConsentService(db).has_consent(
            user.id, ConsentPurpose.CRASH_REPORTS.value
        )
        if not has:
            logger.info("crash_report.suppressed_by_consent", user_id=user.id)
            return CrashReportResponse(
                message="Crash report suppressed (crash_reports opt-out)."
            )

    # Sanitize all fields — strip any potential health data or HTML.
    sanitized = CrashReportRequest(
        app_version=bleach.clean(body.app_version[:100]),
        platform=bleach.clean(body.platform[:50]),
        device=bleach.clean(body.device[:100]),
        error=bleach.clean(body.error[:2000]),
        stack_trace=bleach.clean(body.stack_trace[:5000]),
        extra=bleach.clean(body.extra[:1000]),
    )

    logger.info(
        "crash_report.received",
        app_version=sanitized.app_version,
        platform=sanitized.platform,
    )

    # Send email (best-effort). Selhání pošty NIKDY nesmí shodit endpoint —
    # klient už report odeslal, 200 je správná odpověď; chyba jde do logu.
    # ⭐ VV-S1: nenastavený e-mail ⇒ 200 + srozumitelná zpráva (DK11),
    # ⛔ ne 503 — klient by report posílal pořád dokola.
    if not email_nastaven():
        await _send_crash_email(sanitized)  # jen zaloguje smtp_not_configured
        # ⭐ R2-6 (29. 10. 2026, DK11): obsah se NEZAHODÍ potichu — do logu
        # očištěný (redact_technical: e-maily, tokeny, PHI, sériová čísla)
        # a zkrácený. Pole `device` / `extra` ⛔ do logu (volný text klienta).
        _zaloguj_ocistene(sanitized)
        return CrashReportResponse(message=ZPRAVA_BEZ_EMAILU)
    try:
        await _send_crash_email(sanitized)
    except Exception as exc:
        logger.error("crash_report.email_failed", error=str(exc))

    return CrashReportResponse(message="Crash report received. Thank you.")


#: ⭐ R3-4 (3. 11. 2026): co `redact_technical` nezná a v hlášení pádu appky
#: bývá — odkaz na report pro lékaře (``/report/<token>`` = 48h přístup ke
#: zdravotní dokumentaci), zvací / instalační kód (``invite_code=…``,
#: ``code=…``, OAuth ``state=…``) a kód pozvánky v textu chyby.
_RE_CRASH_REPORT_TOKEN = re.compile(
    r"(/report/)(?!_assets(?:[/?\s]|$))(?!<redacted>)[A-Za-z0-9_.~%-]{8,}")
_RE_CRASH_KOD_KV = re.compile(
    # „code“ / „state“ jen jako parametr URL (``code=…``) — „status code: 403“
    # v textu chyby zůstává čitelné; kód pozvánky i s dvojtečkou.
    r"""\b(invite_code|invite|setup_token|kod|kód|(?:code|state)(?==))\b(\s*[:=]\s*)"""
    r"""['\"]?(?!<redacted>)[^\s'\",;}&]+""",
    re.IGNORECASE,
)


def _ocisti_text_padu(text: str, max_len: int, *, collapse_ws: bool = False):
    """R3-4: vzory hlášení pádu + obecná redakce (``sanitize_technical_text``)."""
    try:
        t = _RE_CRASH_REPORT_TOKEN.sub(r"\1<redacted>", text or "")
        t = _RE_CRASH_KOD_KV.sub(r"\1\2<redacted>", t)
    except Exception:  # noqa: BLE001 — redakce nesmí shodit endpoint
        return "<redaction-failed>"
    return sanitize_technical_text(t, max_len, collapse_ws=collapse_ws)


def _zaloguj_ocistene(report: CrashReportRequest) -> None:
    """⭐ R2-6: zapiš do logu očištěné hlášení (bez e-mailu na serveru).

    ⭐ R3-4 (3. 11. 2026): ``telemetry=False`` — endpoint je ANONYMNÍ, a bez
    odhlášení by každý POST přes structlog odbočku plnil ``app_error_log``
    a dohled (cizí člověk by tak psal řádky do přehledu chyb). Zápis do logu
    kontejneru zůstává (DK11: obsah se nezahazuje).
    """
    logger.warning(
        "crash_report.logged_without_email",
        app_version=report.app_version,
        platform=report.platform,
        error=_ocisti_text_padu(report.error, LOG_MAX_ERROR, collapse_ws=True),
        stack_trace=_ocisti_text_padu(report.stack_trace, LOG_MAX_STACK),
        telemetry=False,
    )


def bezi_testy() -> bool:
    """Běžíme uvnitř pytestu? ⭐ Pak ⛔ NIKDY neodesílat poštu.

    🔴🔴 DOLOŽENO 21. 9. 2026: K2 brána běží uvnitř produkčního kontejneru
    se skutečným `.env`. Testy zavolaly `/api/v1/crash-report` a majiteli
    přišly **čtyři skutečné e-maily** s textem „Error: boom".

    ⚠️ Hlavní pojistka je v `tests/conftest.py` (maže `SMTP_*` z prostředí).
    Tahle je **druhá vrstva** — pro případ, že testy conftest obejdou
    (jiný runner, doctest, ruční `TestClient` mimo sadu).
    ⭐ U odchozí pošty se obrana do hloubky vyplatí: cena za zbytečnou
    opatrnost je nula, cena za omyl je e-mail, který ⛔ nejde vzít zpět.
    """
    return bool(os.getenv("PYTEST_CURRENT_TEST") or os.getenv("PYTEST_VERSION"))


def smtp_configured() -> bool:
    """Je nastaveno vše, bez čeho e-mail nemá jak odejít?

    ⛔ Pod pytestem vrací VŽDY `False` — viz :func:`bezi_testy`.
    """
    if bezi_testy():
        return False
    return email_nastaven()


def email_nastaven() -> bool:
    """⭐ VV-S1: je v konfiguraci vše pro e-mail s pády? (bez pojistky testů;
    pro ``version-info`` a odpověď endpointu — jen ano / ne, ⛔ hodnoty)."""
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD and CRASH_EMAIL_TO)


async def _send_crash_email(report: CrashReportRequest) -> None:
    """Send crash report via email (aiosmtplib, SSL on connect). Best-effort.

    Bez `SMTP_USER`/`SMTP_PASSWORD` se NIC neposílá a zaloguje se
    `crash_report.smtp_not_configured` — pozitivní detekce: chybějící
    konfigurace musí být v logu vidět, ne se tvářit jako doručeno.
    """
    if not smtp_configured():
        logger.warning(
            "crash_report.smtp_not_configured",
            hint="Set SMTP_HOST, SMTP_USER, SMTP_PASSWORD and CRASH_REPORT_EMAIL_TO env vars",
            app_version=report.app_version,
        )
        return

    msg = EmailMessage()
    msg["Subject"] = f"GlucoBite Crash Report — {report.app_version}"
    msg["From"] = SMTP_FROM
    msg["To"] = CRASH_EMAIL_TO
    msg.set_content(
        f"Crash Report — {datetime.now(timezone.utc).isoformat()}\n\n"
        f"App Version: {report.app_version}\n"
        f"Platform: {report.platform}\n"
        f"Device: {report.device}\n\n"
        f"Error:\n{report.error}\n\n"
        f"Stack Trace:\n{report.stack_trace}\n\n"
        f"Extra:\n{report.extra}\n"
    )

    await aiosmtplib.send(
        msg,
        hostname=SMTP_HOST,
        port=SMTP_PORT,
        username=SMTP_USER,
        password=SMTP_PASSWORD,
        use_tls=True,  # SSL on connect (port 465) — stejně jako reset hesla
        timeout=10,
    )
    logger.info("crash_report.email_sent", app_version=report.app_version)
