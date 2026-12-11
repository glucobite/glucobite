"""Password reset endpoints for M14/M15.

POST /api/v1/auth/request-reset  — sends email with reset token
POST /api/v1/auth/reset-password — validates token + sets new password

M15: Rewritten to use aiosmtplib (SSL on connect, port 465 by default).
SMTP config reads from env: SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM

⭐ VV-S1 / VV-S2 (28. 10. 2026, „GlucoBite Open"): ⛔ žádný výchozí SMTP
server, odesílatel ani veřejná adresa majitele v kódu.
  * bez ``SMTP_HOST`` / ``SMTP_USER`` / ``SMTP_PASSWORD`` ⇒ e-mail neodejde,
    log ``password_reset.smtp_not_configured``, ``version-info`` →
    ``modules.password_reset_email = false`` (DK11),
  * bez ``PUBLIC_BASE_URL`` ⇒ e-mail jen s odkazem ``glucobite://`` a ručním
    kódem (bez https App Linku) + log ``password_reset.public_base_url_not_configured``.
"""

import os
import re
from datetime import datetime, timezone
from email.message import EmailMessage

import aiosmtplib
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, EmailStr
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
# AUDIT-FIX 2026-06 v2: rate limit na oba reset endpointy (e-mail bombing /
# brute-force tokenu bez auth) — stejny vzor jako login_rate_limit.
from middleware.rate_limit import (
    password_reset_rate_limit,
    password_reset_request_rate_limit,
)
from models.password_reset_token import PasswordResetToken
from models.user import User
# B-4 (KONTROLA-VLNA-SYAI-R1-SERVER, 28. 10. 2026): do logu jen maskovany
# e-mail (jako ZK-5 v `auth_service`) — endpoint je verejny a log zustava.
from services.garmin_pair_service import mask_email
from utils.logging import get_logger
# AUDIT-FIX 2026-07 (B2): reset token se do DB uklada jen jako otisk.
from utils.security import hash_token

logger = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

#: Cokoli ve tvaru e-mailove adresy (v textu chyby SMTP serveru).
_EMAIL_V_TEXTU = re.compile(r"[^\s<>()\[\]'\",;:]+@[^\s<>()\[\]'\",;:]+")


def _bez_emailu(text: str) -> str:
    """B-4: text chyby do logu ⛔ s celou adresou (SMTP ji do chyby dava,
    napr. ``<adresa>: Recipient address rejected``) ⇒ ``a***@domena``."""
    return _EMAIL_V_TEXTU.sub(lambda m: mask_email(m.group(0)), text or "")


# SMTP configuration from environment variables.
# ⭐ VV-S1/VV-S2 (28. 10. 2026): ⛔ bez výchozích hodnot majitele; prázdné =
# vypnuto. Odesílatel bez SMTP_FROM = SMTP_USER. (ADMIN_EMAIL se tu nikdy
# nepoužíval — odstraněn i s výchozí adresou majitele.)
SMTP_HOST = os.getenv("SMTP_HOST", "").strip()
SMTP_PORT = int(os.getenv("SMTP_PORT", "465"))
SMTP_USER = os.getenv("SMTP_USER", "")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD", "")
SMTP_FROM = os.getenv("SMTP_FROM", "").strip() or SMTP_USER

# AUD8-014: verejna adresa, na kterou miri Android App Link pro reset hesla.
# MUSI se shodovat s `android:host` v AndroidManifest.xml (a s domenou, na ktere
# je hostovany /.well-known/assetlinks.json), jinak Android odkaz neoveri.
# ⭐ VV-S2: ⛔ bez výchozí adresy majitele — prázdné ⇒ e-mail bez https odkazu.
PUBLIC_BASE_URL = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")


def smtp_nastaveno() -> bool:
    """⭐ VV-S1: je nastaveno vše, bez čeho e-mail s resetem nemá jak odejít?"""
    return bool(SMTP_HOST and SMTP_USER and SMTP_PASSWORD)


class RequestResetRequest(BaseModel):
    email: EmailStr


class RequestResetResponse(BaseModel):
    message: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: str


class ResetPasswordResponse(BaseModel):
    message: str


@router.post(
    "/request-reset",
    response_model=RequestResetResponse,
    summary="Request password reset",
    description="Sends a password reset email with a one-time token valid for 1 hour.",
)
async def request_reset(
    body: RequestResetRequest,
    request: Request,
    _rl: None = Depends(password_reset_request_rate_limit),  # AUDIT-FIX 2026-06 v2
    db: AsyncSession = Depends(get_db),
) -> RequestResetResponse:
    # M20: Log every call for double-email debugging
    # AUDIT-FIX 2026-06 #1: print() s e-mailem odstranen — stdout neni
    # strukturovany log a unikal do mountovanych logu v OneDrive.
    # Strukturovany logger.info nize zustava.
    client_ip = request.client.host if request.client else "unknown"
    logger.info(
        "password_reset.request_received",
        email=mask_email(body.email),
        client_ip=client_ip,
    )

    # Always return success to prevent email enumeration.
    result = await db.execute(
        select(User).where(User.email == body.email, User.is_active == True)  # noqa: E712  # SQLAlchemy filtr: `Sloupec == False/True` se překládá do SQL; pravdivostní test by se vyhodnotil v Pythonu na vždy-True objektu
    )
    user = result.scalar_one_or_none()

    if user:
        # Idempotency check: if a valid token for this user exists and
        # was created less than 5 minutes ago, don't send a new email.
        from datetime import timedelta

        recent_cutoff = datetime.now(timezone.utc) - timedelta(minutes=5)
        existing_result = await db.execute(
            select(PasswordResetToken).where(
                PasswordResetToken.user_id == user.id,
                PasswordResetToken.used == False,  # noqa: E712  # SQLAlchemy filtr (viz výše)
                PasswordResetToken.expires_at > datetime.now(timezone.utc),
                PasswordResetToken.created_at > recent_cutoff,
            )
        )
        existing_token = existing_result.scalar_one_or_none()

        if existing_token is None:
            token_str = PasswordResetToken.generate_token()
            # AUDIT-FIX 2026-07 (B2): do DB jen otisk; plaintext posleme e-mailem.
            reset_token = PasswordResetToken(
                user_id=user.id,
                token=hash_token(token_str),
                expires_at=PasswordResetToken.expiry_time(),
            )
            db.add(reset_token)
            await db.commit()

            # Send email (best-effort — don't fail the endpoint).
            try:
                # ⭐ R2-7 (29. 10. 2026): „email_sent" jen když se e-mail
                # opravdu odeslal — bez SMTP se dřív logovalo smtp_not_configured
                # A ZÁROVEŇ email_sent (lež v logu, DK11).
                odeslano = await _send_reset_email(user.email, token_str)
                if odeslano:
                    logger.info("password_reset.email_sent", user_id=user.id)
            except Exception as exc:
                logger.error(
                    "password_reset.email_failed",
                    error_type=type(exc).__name__,
                    error=_bez_emailu(str(exc)),
                )
        else:
            logger.info(
                "password_reset.idempotent_skip",
                user_id=user.id,
                reason="recent token exists",
            )

    return RequestResetResponse(
        message="If the email exists, a reset link has been sent."
    )


@router.post(
    "/reset-password",
    response_model=ResetPasswordResponse,
    summary="Reset password with token",
    description="Validates the reset token and sets a new password.",
)
async def reset_password(
    body: ResetPasswordRequest,
    _rl: None = Depends(password_reset_rate_limit),  # AUDIT-FIX 2026-06 v2
    db: AsyncSession = Depends(get_db),
) -> ResetPasswordResponse:
    # AUD8-030: bcrypt v thread poolu (nezablokuje jediný worker).
    from utils.security import hash_password_async

    # AUDIT-FIX 2026-07 (B2): prichozi plaintext token zahashujeme a hledame
    # podle otisku (v DB je ulozen jen hash).
    result = await db.execute(
        select(PasswordResetToken).where(
            PasswordResetToken.token == hash_token(body.token),
            PasswordResetToken.used == False,  # noqa: E712  # SQLAlchemy filtr (viz výše)
        )
    )
    reset_token = result.scalar_one_or_none()

    if not reset_token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid or expired reset token.",
        )

    if reset_token.expires_at < datetime.now(timezone.utc):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Reset token has expired.",
        )

    # K0 severka: jednotné pravidlo síly hesla (dřív min 6 → sjednoceno na policy
    # min 8 + blocklist; stejné pravidlo jako change-password i register).
    from utils.password_policy import PasswordPolicyError, validate_password

    try:
        validate_password(body.new_password)
    except PasswordPolicyError as _pw_err:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(_pw_err),
        )

    # Update user password.
    user_result = await db.execute(
        select(User).where(User.id == reset_token.user_id)
    )
    user = user_result.scalar_one_or_none()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="User not found.",
        )

    # AUDIT-FIX 2026-06 #1: model User ma sloupec `hashed_password` —
    # puvodni zapis na `user.password_hash` jen vytvoril ad-hoc atribut na
    # Python instanci, SQLAlchemy nic neulozilo a reset hesla REALNE
    # nefungoval (appka pritom hlasila uspech).
    user.hashed_password = await hash_password_async(body.new_password)
    reset_token.used = True

    # AUDIT-FIX 2026-06 #1: po uspesnem resetu revokovat VSECHNY refresh
    # tokeny uzivatele — stary (potencialne ukradeny) token nesmi prezit
    # zmenu hesla.
    from repositories.refresh_token_repo import RefreshTokenRepository

    await RefreshTokenRepository(db).revoke_all_for_user(user.id)

    await db.commit()

    logger.info("password_reset.completed", user_id=user.id)
    return ResetPasswordResponse(message="Password has been reset successfully.")


async def _send_reset_email(user_email: str, token: str) -> bool:
    """Send reset email via SMTP (aiosmtplib, SSL on port 465).

    ⭐ R2-7 (29. 10. 2026): vrací ``True`` jen když se e-mail opravdu předal
    SMTP serveru; ``False`` = neodesláno (SMTP nenastaveno). Chyba SMTP letí
    výjimkou jako dřív (volající ji zaloguje jako ``email_failed``).

    AUD8-014 — TRI cesty, zamerne, a v tomhle poradi:

      1. **HTTPS App Link** (nove primarni). AndroidManifest ma
         ``android:autoVerify="true"`` na ``…/reset-password``; jakmile je na
         serveru hostovany ``/.well-known/assetlinks.json`` se spravnym otiskem,
         Android odkaz OVERI a otevre rovnou appku. Custom scheme
         (``glucobite://``) muze zaregistrovat libovolna jina aplikace na
         telefonu a odchytit tak reset hesla — App Link ne, ten je vazany na
         podpisovy certifikat.
      2. **``glucobite://`` odkaz** (ponechan jako zaloha). Bez nej by se reset
         hesla ROZBIL vsem, kdo maji nainstalovanou starsi APK, ve ktere se App
         Link jeste neoveril (overeni probiha pri instalaci — kdo appku
         nainstaloval driv, nez assetlinks.json existoval, ma ho neovereny,
         dokud nedojde k reinstalaci/aktualizaci). Odstranit se smi az potom,
         co pujde ven APK bez custom-scheme filtru — viz poradi v trackeru.
      3. **Kod k rucnimu opsani** (byl tu uz driv, zustava). Posledni jistota,
         ktera funguje i kdyz selze obojí — a jediná cesta na starem telefonu
         bez funkčního odchytu odkazů.

    Odkazy ZAMERNE nikam neposilaji token pri pouhem OTEVRENI stranky: GET na
    ``/reset-password`` je staticka HTML napoveda (nginx/public/), token
    spotrebuje az POST ``/api/v1/auth/reset-password`` z appky. Diky tomu ho
    nespali antispamovy „link scanner" e-mailoveho klienta.
    """
    reset_url_app = f"glucobite://reset-password?token={token}"

    msg = EmailMessage()
    msg["Subject"] = "GlucoBite — Password Reset"
    msg["From"] = SMTP_FROM
    msg["To"] = user_email
    if PUBLIC_BASE_URL:
        reset_url_web = f"{PUBLIC_BASE_URL}/reset-password?token={token}"
        odkazy = (
            f"Open this link on your phone — it opens the GlucoBite app:\n"
            f"{reset_url_web}\n\n"
            f"If the link does not open the app (older app version), use this one:\n"
            f"{reset_url_app}\n\n"
        )
    else:
        # ⭐ VV-S2 (DK11): bez veřejné adresy serveru ⛔ žádný vymyšlený https
        # odkaz — jen custom scheme + ruční kód (funguje vždy).
        odkazy = (
            f"Open this link on your phone — it opens the GlucoBite app:\n"
            f"{reset_url_app}\n\n"
        )
    msg.set_content(
        f"You requested a password reset for GlucoBite.\n\n"
        f"{odkazy}"
        f"Or enter this token manually in the app "
        f"(Forgot password -> I have a code):\n{token}\n\n"
        f"This token is valid for 1 hour.\n\n"
        f"If you did not request this, please ignore this email."
    )

    if not smtp_nastaveno():
        # AUDIT-FIX 2026-06 #1: reset token se NIKDY neloguje (drive zde token
        # unikal do logu mountovanych v OneDrive).
        logger.warning(
            "password_reset.smtp_not_configured",
            hint="Set SMTP_HOST, SMTP_USER and SMTP_PASSWORD env vars",
            user_email=mask_email(user_email),
        )
        return False
    if not PUBLIC_BASE_URL:
        logger.warning(
            "password_reset.public_base_url_not_configured",
            hint="Set PUBLIC_BASE_URL - e-mail carries only glucobite:// link + manual code",
        )

    await aiosmtplib.send(
        msg,
        hostname=SMTP_HOST,
        port=SMTP_PORT,
        username=SMTP_USER,
        password=SMTP_PASSWORD,
        use_tls=True,  # SSL on connect (port 465)
        timeout=10,
    )
    return True
