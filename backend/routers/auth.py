# B1 (2026-08-26): `datetime`/`timezone` kvůli evidenci vydaných device tokenů.
# `timedelta` už tady po B1 nikdo nepoužívá (délku platnosti drží
# `device_token_service.DEVICE_TOKEN_TTL`), proto z importu vypadla.
from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel as _BaseModel, Field as _Field
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
# AUDIT-FIX 2026-06 v2: + refresh_rate_limit (drive limitovan jen login); K1 severka: + register_rate_limit
from middleware.rate_limit import (
    login_rate_limit,
    password_reset_rate_limit,
    password_reset_request_rate_limit,
    refresh_rate_limit,
    register_rate_limit,
)
from schemas.auth import (
    LoginRequest,
    RegisterRequest,
    StudyInviteCreateRequest,
    StudyInviteCreateResponse,
    StudyInviteItem,
    TokenResponse,
    UserRead,
)
from services.auth_service import AuthService, iso_utc
from utils.logging import get_logger
from utils.time_utils import now_utc

logger = get_logger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

bearer_scheme = HTTPBearer(auto_error=False)

REFRESH_COOKIE = "refresh_token"
COOKIE_MAX_AGE = 30 * 24 * 3600  # 30 days (záloha, když platnost neznáme)


def _nastav_refresh_cookie(response: Response, hodnota: str, vyprsi) -> None:
    """⭐ U9 (16. 10. 2026): refresh cookie s `max_age` = do konce platnosti
    tokenu v DB (login i každá obnova). ⛔ Hodnota se nemění (žádná rotace)."""
    try:
        zbyva = int((vyprsi - now_utc()).total_seconds())
    except Exception:  # noqa: BLE001 — cookie nikdy nesmí shodit přihlášení
        zbyva = COOKIE_MAX_AGE
    response.set_cookie(
        key=REFRESH_COOKIE,
        value=hodnota,
        httponly=True,
        secure=True,
        samesite="strict",
        max_age=max(zbyva, 0),
    )


def _get_auth_service(db: AsyncSession = Depends(get_db)) -> AuthService:
    return AuthService(db)


async def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """
    FastAPI dependency — extracts Bearer token from Authorization header,
    decodes it, and returns the current active user.
    Import this wherever auth is required.
    """
    from fastapi import HTTPException, status

    from utils.errors import AppError

    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=AppError.TOKEN_INVALID,
            headers={"WWW-Authenticate": "Bearer"},
        )
    service = AuthService(db)
    return await service.get_current_user_from_token(credentials.credentials)


async def get_current_user_optional(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """Jako get_current_user, ale při CHYBĚJÍCÍM/neplatném tokenu vrátí None místo
    401. Pro anonymně přístupné endpointy, které chtějí přizpůsobit chování
    přihlášenému uživateli (crash-report respektuje `crash_reports` consent)."""
    if not credentials:
        return None
    try:
        service = AuthService(db)
        return await service.get_current_user_from_token(credentials.credentials)
    except Exception:
        return None


async def get_current_user_device(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
):
    """B4 (2026-07): Auth dependency pro Garmin CIQ ingest.

    Jako get_current_user, ale AKCEPTUJE i device token (JWT s claimem
    `device_type`). Používá ji JEN CIQ ingest endpoint (POST /garmin-ciq/data) —
    díky tomu je 365denní device token omezen jen na zápis realtime dat z hodinek
    a NEFUNGUJE na ostatních bearer endpointech (ty jedou přes get_current_user,
    který device token odmítá).
    """
    from fastapi import HTTPException, status

    from utils.errors import AppError

    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=AppError.TOKEN_INVALID,
            headers={"WWW-Authenticate": "Bearer"},
        )
    service = AuthService(db)
    return await service.get_current_user_from_token(
        credentials.credentials, allow_device_token=True
    )


async def require_admin(current_user=Depends(get_current_user)):
    """AUDIT-FIX 2026-06 v2: FastAPI dependency pro admin-only endpointy.

    Endpointy /sync/admin/link-doses, /foods/seed a /bolus-calculator/backfill
    se jmenovaly "admin", ale stacil bezny login. Model User ma sloupec
    `is_admin` — tady ho konecne vynucujeme. Ne-admin dostane 403.
    """
    from fastapi import HTTPException, status

    from utils.errors import AppError

    if not getattr(current_user, "is_admin", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=AppError.INSUFFICIENT_PERMISSIONS,
        )
    return current_user


@router.post(
    "/login",
    response_model=TokenResponse,
    summary="Přihlášení",
    description="Ověří email + heslo, vrátí access_token v body a nastaví refresh_token jako HttpOnly cookie.",
    responses={
        200: {"description": "Přihlášení úspěšné"},
        401: {"description": "Neplatné přihlašovací údaje"},
        429: {"description": "Příliš mnoho pokusů — zkuste za minutu"},
    },
)
async def login(
    credentials: LoginRequest,
    request: Request,
    response: Response,
    _rl: None = Depends(login_rate_limit),
    service: AuthService = Depends(_get_auth_service),
) -> TokenResponse:
    access_token, refresh_token, refresh_expires_at = await service.login(
        credentials, request
    )
    _nastav_refresh_cookie(response, refresh_token, refresh_expires_at)
    return TokenResponse(
        access_token=access_token, refresh_expires_at=iso_utc(refresh_expires_at)
    )


@router.post(
    "/register",
    status_code=status.HTTP_202_ACCEPTED,
    summary="Registrace (severka, za flagem ENABLE_REGISTRATION)",
    description=(
        "Self-service registrace e-mail+heslo. Fail-closed: dokud "
        "ENABLE_REGISTRATION není true, vrací 404. Neenumerující — stejná "
        "odpověď pro volný i obsazený e-mail. NEautologinuje (uživatel se pak "
        "přihlásí heslem); consenty se nastaví ve wizardu. ⭐ VV-R1 B: první účet "
        "na prázdném serveru = správce — ⭐ R3-8: jen s jednorázovým instalačním "
        "kódem z logu serveru v `invite_code`; `invite_code` přijme i pozvánku "
        "domácnosti (`POST /household/invites`)."
    ),
    responses={
        202: {"description": "Registrace přijata"},
        403: {"description": "Neplatná / prošlá / použitá / zrušená pozvánka nebo studijní kód"},
        404: {"description": "Registrace není povolena (flag OFF) a nebyl zadán kód"},
        422: {"description": "Slabé heslo nebo neplatný e-mail"},
        429: {"description": "Příliš mnoho pokusů — zkuste za minutu"},
    },
)
async def register(
    body: RegisterRequest,
    request: Request,
    _rl: None = Depends(register_rate_limit),
    service: AuthService = Depends(_get_auth_service),
):
    # ⭐ VV-R1 B (28. 10. 2026, majitel „ohledne registrace a domacnosti ->
    # prosim B -> jednoznacne“) — PŘED dosavadními cestami, v každém režimu:
    #  • PRÁZDNÝ server (žádný účet) ⇒ první účet = SPRÁVCE (⭐ R3-8: jen
    #    s instalačním kódem z logu serveru v `invite_code`).
    #  • kód POZVÁNKY DOMÁCNOSTI ⇒ vlastní účet člena (nezávisle na flazích).
    # Server, kde účty už jsou (majitel), a jiný kód ⇒ dál beze změny níž.
    # ⭐ R3-8 (31. 10. 2026): na prázdném serveru je v `invite_code` jednorázový
    # instalační kód z logu ⇒ cesta prvního správce se zkouší VŽDY (i s kódem).
    # Server s účty ⇒ `register_first_admin` hned vrátí False (jeden SELECT)
    # a pozvánka domácnosti / studie jde dál přesně jako dřív.
    invite_code = (body.invite_code or "").strip()
    if await service.register_first_admin(body, request):
        return {"message": "Registrace přijata. Pokud je e-mail volný, přihlaste se svým heslem."}
    if invite_code and await service.register_household(body, request):
        return {"message": "Registrace přijata. Pokud je e-mail volný, přihlaste se svým heslem."}

    # Dvě cesty, jinak fail-closed 404:
    #  • VEŘEJNÁ registrace (ENABLE_REGISTRATION=true) — plný veřejný launch.
    #  • STUDIJNÍ invite-only (STUDY_MODE=true) — jen s platným zvacím kódem
    #    od admina; veřejná registrace zůstává zavřená (guard je vylučuje).
    if settings.enable_registration:
        await service.register(body, request)
    elif settings.study_mode:
        await service.register_study(body, request)
    elif invite_code:
        # ⭐ VV-R1 B: kód zadán, ale není platná pozvánka (prošlá / použitá /
        # zrušená / neexistuje) ⇒ řekni to (DK11; chyba KÓDU není enumerace).
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Neplatná, prošlá, použitá nebo zrušená pozvánka.",
        )
    else:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    # Neenumerující generická odpověď (nový i existující e-mail stejně).
    return {"message": "Registrace přijata. Pokud je e-mail volný, přihlaste se svým heslem."}


# ─── ⭐ R2-2 (29. 10. 2026): ověření e-mailu odkazem z e-mailu ───
# Odkaz `…/api/v1/auth/verify-email?token=…` otevře prohlížeč (⛔ appka se
# nemění). Token NENÍ JWT (viz services/email_verification_service). ⛔ Nic
# nevyžaduje přihlášení a nic nemaže — jen nastaví `users.email_verified`.
#
# ⭐ K-RUN3-1 (RUN8 B3 a, 5. 11. 2026): GET jen UKÁŽE stránku s tlačítkem
# „Potvrdit“; ověří až POST se stejným tokenem. Skener pošty / náhled odkazu
# (dělají GET) tak účet „neověří“ bez člověka. POST je idempotentní (dvojklik =
# stejná stránka). CSRF tu nehrozí: bez platného tokenu z e-mailu POST nic
# nezmění a s tokenem by šlo ověřit i přímo. Formulář posílá
# `enctype="text/plain"` BEZ polí (token je v adrese) — nginx na /api/ tělo
# `application/x-www-form-urlencoded` odmítá (SECOPS10, 415) a backend tak
# nemusí číst formulář vůbec. ⛔ Token do logu ne (nginx: redigovaný formát
# `glucobite_verify_redacted`; stránka: `no-referrer`).

_OVERENI_HTML = (
    "<!doctype html><html lang=\"cs\"><head><meta charset=\"utf-8\">"
    "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
    "<meta name=\"referrer\" content=\"no-referrer\">"
    "<meta name=\"robots\" content=\"noindex\">"
    "<title>GlucoBite</title></head><body style=\"font-family:sans-serif;"
    "max-width:32rem;margin:2rem auto;padding:0 1rem\"><h1>GlucoBite</h1>"
    "<p>{cs}</p><p lang=\"en\">{en}</p>{form}</body></html>"
)

_OVERENI_FORM = (
    "<form method=\"post\" action=\"verify-email?token={token}\" enctype=\"text/plain\">"
    "<button type=\"submit\" style=\"font-size:1.1rem;padding:.6rem 1.4rem\">"
    "Potvrdit / Confirm</button></form>"
)


def _overeni_stranka(cs: str, en: str, *, form: str = "", kod: int = 200):
    from fastapi.responses import HTMLResponse

    return HTMLResponse(_OVERENI_HTML.format(cs=cs, en=en, form=form), status_code=kod,
                        headers={"Cache-Control": "no-store"})


def _overeni_neplatne():
    return _overeni_stranka(
        cs="Odkaz k ověření e-mailu je neplatný nebo prošlý. Požádejte "
           "správce serveru o nový.",
        en="The e-mail verification link is invalid or expired.",
        kod=status.HTTP_400_BAD_REQUEST,
    )


def _overeni_hotovo():
    return _overeni_stranka(
        cs="Hotovo — e-mail je ověřený. Okno můžete zavřít.",
        en="Done — the e-mail address is verified. You can close this window.")


async def _overeni_uzivatel(db: AsyncSession, token: str):
    """Uživatel, ke kterému token platí; jinak ``None`` (⛔ token do logu)."""
    from models.user import User
    from services import email_verification_service as ev

    rozbor = ev.rozeber_token(token)
    user = await db.get(User, rozbor[0]) if rozbor else None
    if user is None or not user.is_active or not ev.token_plati_pro(token, user.id, user.email):
        logger.info("auth.email_verification_invalid")
        return None
    return user


@router.get(
    "/verify-email",
    summary="Stránka ověření e-mailu s tlačítkem Potvrdit (R2-2, K-RUN3-1)",
    include_in_schema=True,
    responses={
        200: {"description": "Stránka s tlačítkem Potvrdit (nebo: už ověřeno)"},
        400: {"description": "Odkaz je neplatný nebo prošlý (HTML stránka)"},
        429: {"description": "Příliš mnoho pokusů"},
    },
)
async def verify_email(
    token: str = "",
    _rl: None = Depends(password_reset_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    """⭐ K-RUN3-1: ⛔ GET nic nemění — jen ukáže tlačítko „Potvrdit“."""
    from html import escape
    from urllib.parse import quote

    user = await _overeni_uzivatel(db, token)
    if user is None:
        return _overeni_neplatne()
    if user.email_verified:
        return _overeni_hotovo()
    return _overeni_stranka(
        cs="Potvrďte prosím, že tato e-mailová adresa patří vám — stiskněte "
           "tlačítko „Potvrdit“. Pokud jste účet nezakládali, stránku zavřete.",
        en="Please confirm that this e-mail address belongs to you — press "
           "“Confirm”. If you did not create the account, close this page.",
        form=_OVERENI_FORM.format(token=escape(quote(token.strip(), safe=""), quote=True)),
    )


@router.post(
    "/verify-email",
    summary="Potvrzení e-mailu tlačítkem Potvrdit (K-RUN3-1)",
    include_in_schema=True,
    responses={
        200: {"description": "E-mail ověřen (HTML stránka); opakování = totéž"},
        400: {"description": "Odkaz je neplatný nebo prošlý (HTML stránka)"},
        429: {"description": "Příliš mnoho pokusů"},
    },
)
async def verify_email_confirm(
    request: Request,
    token: str = "",
    _rl: None = Depends(password_reset_rate_limit),
    db: AsyncSession = Depends(get_db),
):
    user = await _overeni_uzivatel(db, token)
    if user is None:
        return _overeni_neplatne()
    if not user.email_verified:
        user.email_verified = True
        from repositories.audit_repo import AuditRepository
        ip = request.client.host if request.client else None
        await AuditRepository(db).create(action="auth.email_verified", user_id=user.id,
                                         ip_address=ip)
        await db.commit()
        logger.info("auth.email_verified", user_id=user.id)
    return _overeni_hotovo()


@router.post(
    "/resend-verification",
    summary="Poslat znovu odkaz k ověření e-mailu (R3-9)",
    responses={
        200: {"description": "Odesláno na pozadí, nebo e-mail už je ověřený"},
        503: {"description": "Server nemá odchozí poštu / veřejnou adresu (reason)"},
        429: {"description": "Příliš mnoho pokusů"},
    },
)
async def resend_verification(
    _rl: None = Depends(password_reset_request_rate_limit),
    current_user=Depends(get_current_user),
):
    """⭐ R3-9 (3. 11. 2026): stránka ověření říká „požádejte o nový odkaz“,
    ale znovu poslat nešlo ⇒ účet bez doručeného e-mailu zůstal neověřený
    navždy. Teď si nový odkaz pošle PŘIHLÁŠENÝ uživatel sám (⛔ anonymně ne
    — žádná enumerace adres ani e-mailový bombing cizích lidí).

    DK11: když poslat nejde, řekne proč (``reason``: ``smtp_not_configured`` /
    ``public_base_url_not_configured``) — ⛔ hodnoty konfigurace se nevrací.
    ⛔ Nic neblokuje: přihlášení, data ani alarmy na ověření nečekají.
    """
    from services import email_verification_service as ev

    if current_user.email_verified:
        return {"status": "already_verified",
                "message": "E-mail je už ověřený."}
    duvod = ev.proc_nelze_poslat()
    if duvod is not None and duvod != ev.DUVOD_TESTY:
        logger.info("auth.email_verification_not_sent", user_id=current_user.id,
                    reason=duvod)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"error": "email_verification_unavailable", "reason": duvod,
                    "message": "Tento server teď neumí posílat e-maily — "
                               "ověření zařídí správce serveru."},
        )
    # ⭐ K6-7 (RUN8 A16): kromě IP i limit na účet / e-mail (3 / h) — počítá
    # se jen skutečné odeslání (⛔ „už ověřeno“ ani 503 limit neubírají).
    from middleware.rate_limit import verification_resend_account_limit
    verification_resend_account_limit(current_user.id, current_user.email)
    ev.naplanuj_overeni(current_user.id, current_user.email)
    return {"status": "scheduled",
            "message": "Odkaz k ověření jsme poslali na váš e-mail (platí 7 dní)."}


# ─── Studijní režim: admin správa zvacích kódů (invite-only) ───
# Jen když STUDY_MODE=true (jinak 404) + jen admin. Plaintext kód se vrací JEDNOU.

def _require_study_mode() -> None:
    if not settings.study_mode:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")


@router.post(
    "/study/invite",
    response_model=StudyInviteCreateResponse,
    summary="Studijní režim: vytvoř zvací kód (admin)",
    description=(
        "Vytvoří jednorázový zvací kód pro studijního účastníka. Plaintext kód se "
        "vrací JEDNOU — admin ho bezpečně předá. V DB je jen SHA-256 hash. Jen "
        "STUDY_MODE=true + admin."
    ),
    responses={
        200: {"description": "Kód vytvořen (plaintext jednou)"},
        403: {"description": "Není admin"},
        404: {"description": "Studijní režim není zapnutý"},
    },
)
async def create_study_invite(
    body: StudyInviteCreateRequest,
    admin=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> StudyInviteCreateResponse:
    _require_study_mode()
    from services.study_invite_service import create_invite

    invite, code = await create_invite(
        db, created_by=admin.id, note=body.note, ttl_days=body.ttl_days
    )
    await db.commit()
    return StudyInviteCreateResponse(
        code=code,
        note=invite.note,
        expires_at=invite.expires_at.isoformat() if invite.expires_at else None,
    )


@router.get(
    "/study/invites",
    response_model=list[StudyInviteItem],
    summary="Studijní režim: seznam zvacích kódů (admin, BEZ plaintextu)",
    responses={
        200: {"description": "Seznam kódů (metadata, bez kódů)"},
        403: {"description": "Není admin"},
        404: {"description": "Studijní režim není zapnutý"},
    },
)
async def list_study_invites(
    admin=Depends(require_admin),
    db: AsyncSession = Depends(get_db),
) -> list[StudyInviteItem]:
    _require_study_mode()
    from sqlalchemy import select

    from models.study_invite import StudyInvite

    rows = (
        await db.execute(select(StudyInvite).order_by(StudyInvite.created_at.desc()))
    ).scalars().all()
    return [
        StudyInviteItem(
            id=r.id,
            note=r.note,
            used=r.used_by_user_id is not None,
            used_at=r.used_at.isoformat() if r.used_at else None,
            expires_at=r.expires_at.isoformat() if r.expires_at else None,
            created_at=r.created_at.isoformat() if r.created_at else None,
        )
        for r in rows
    ]


@router.post(
    "/refresh",
    response_model=TokenResponse,
    summary="Obnova access tokenu",
    description=(
        "Vymění platný refresh_token cookie za nový access_token. U9: posune "
        "platnost téhož refresh tokenu (klouzavě, strop 365 dní od přihlášení), "
        "obnoví cookie a vrátí `refresh_expires_at` (ISO UTC)."
    ),
    responses={
        200: {"description": "Nový access_token"},
        401: {"description": "Neplatný nebo expirovaný refresh token"},
        429: {"description": "Příliš mnoho pokusů — zkuste za minutu"},
    },
)
async def refresh(
    response: Response,
    refresh_token: Optional[str] = Cookie(None, alias=REFRESH_COOKIE),
    # AUDIT-FIX 2026-06 v2: rate limit i na refresh (brute-force ukradeneho cookie)
    _rl: None = Depends(refresh_rate_limit),
    service: AuthService = Depends(_get_auth_service),
) -> TokenResponse:
    from fastapi import HTTPException

    from utils.errors import AppError

    if not refresh_token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail=AppError.TOKEN_INVALID)
    new_access_token, refresh_expires_at = await service.refresh(refresh_token)
    # ⭐ U9: platnost se na serveru posunula ⇒ posuň i cookie (TÁŽ hodnota,
    # nové `max_age`). Bez toho by cookie jar mobilu cookie po 30 dnech od
    # loginu sám zahodil a obnova by skončila 401 i s platným tokenem v DB.
    _nastav_refresh_cookie(response, refresh_token, refresh_expires_at)
    return TokenResponse(
        access_token=new_access_token,
        refresh_expires_at=iso_utc(refresh_expires_at),
    )


class LogoutRequest(_BaseModel):
    """U7-2: nepovinné tělo odhlášení (když klient nemá cookie jar)."""

    refresh_token: Optional[str] = _Field(default=None, max_length=1024)


@router.post(
    "/logout",
    status_code=status.HTTP_200_OK,
    summary="Odhlášení",
    description=(
        "Revokuje refresh token v DB a smaže cookie. Refresh token z cookie "
        "(přednost) nebo z těla `{\"refresh_token\": …}`. Funguje i s prošlým "
        "access tokenem (U7-2) a je idempotentní: bez refresh tokenu nebo "
        "s neznámým vrátí také 200."
    ),
    responses={200: {"description": "Odhlášení úspěšné (i když nebylo co zneplatnit)"}},
)
async def logout(
    response: Response,
    body: Optional[LogoutRequest] = None,
    refresh_token: Optional[str] = Cookie(None, alias=REFRESH_COOKIE),
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    service: AuthService = Depends(_get_auth_service),
):
    # ⭐ U7-2 (rozhodnutí majitele 15. 10. 2026): dřív `Depends(get_current_user)`
    # ⇒ s PROŠLÝM access tokenem 401 a refresh token v DB dál platil (mobil
    # chybu spolkne a jen smaže data v telefonu). Teď:
    # * platný access token ⇒ jako dřív (revoke + audit), ⛔ jen vlastní token;
    # * prošlý / neplatný / žádný access ⇒ refresh token se zneplatní sám
    #   za sebe (kdo ho drží, smí odhlásit SVOJE přihlášení);
    # * bez refresh tokenu ⇒ i tak 200 a smazaná cookie (idempotentní).
    current_user_id: Optional[int] = None
    if credentials:
        try:
            user = await service.get_current_user_from_token(credentials.credentials)
            current_user_id = user.id
        except (HTTPException, ValueError):
            # 401 (prošlý / neplatný / device token) nebo `sub` není číslo
            current_user_id = None
    token = refresh_token or (body.refresh_token if body else None)
    if token:
        await service.logout(token, current_user_id)
    response.delete_cookie(REFRESH_COOKIE)
    return {"message": "Odhlášení úspěšné"}


@router.get(
    "/me",
    response_model=UserRead,
    summary="Aktuální uživatel",
    description="Vrátí profil přihlášeného uživatele.",
    responses={
        200: {"description": "Profil uživatele"},
        401: {"description": "Neautorizováno"},
    },
)
async def me(current_user=Depends(get_current_user)) -> UserRead:
    return UserRead.model_validate(current_user)


# ─── M143: Device token for Garmin widget (30-day validity) ───
# AUD8-037 (2026-08-04): importy `timedelta` / `_BaseModel` / `_Field` byly tady
# uprostřed souboru (ruff E402) → přesunuty nahoru k ostatním importům.
# Aliasy `_BaseModel`/`_Field` zůstaly beze změny, žádné jméno v modulu se
# nepřekrývá.


class DeviceTokenRequest(_BaseModel):
    device_type: str = "garmin_ciq"
    device_name: str | None = None


class DeviceTokenResponse(_BaseModel):
    device_token: str
    expires_in_days: int
    device_type: str


@router.post(
    "/device-token",
    response_model=DeviceTokenResponse,
    summary="Generate long-lived device token",
    description=(
        # AUD8-046: popis dřív tvrdil 30 dní, kód vydává 365 (M144) — srovnáno.
        "Creates a 365-day JWT for IoT devices (Garmin widget). "
        "Requires valid access token (logged-in user)."
    ),
)
async def create_device_token(
    request: DeviceTokenRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from config import settings
    from services import device_token_service
    from utils.security import create_access_token

    # B1 (2026-08-26): token se nově EVIDUJE, aby šel odvolat. Endpoint sám
    # zůstává beze změny tvaru požadavku i odpovědi — majitelovy hodinky na
    # něm právě běží a nesmí je to rozbít.
    jti = device_token_service.new_jti()
    expires_at = datetime.now(timezone.utc) + device_token_service.DEVICE_TOKEN_TTL

    # M144: 365-day token (was 30 days in M143)
    device_token = create_access_token(
        subject=str(current_user.id),
        secret_key=settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
        expires_delta=device_token_service.DEVICE_TOKEN_TTL,
        extra_claims={
            "device_type": request.device_type,
            "device_name": request.device_name or "unknown",
            "jti": jti,
        },
    )
    await device_token_service.register_issued_token(
        db,
        user_id=current_user.id,
        jti=jti,
        device_model=request.device_name,
        device_type=request.device_type,
        expires_at=expires_at,
    )
    await db.commit()

    return DeviceTokenResponse(
        device_token=device_token,
        expires_in_days=device_token_service.DEVICE_TOKEN_TTL.days,
        device_type=request.device_type,
    )


# ─── B1: výpis a odvolání zařízení (uživatelský JWT) ───
# Aby si člověk mohl hodinky odpojit sám, bez rotace JWT_SECRET_KEY (ta
# odhlásí úplně všechny) a bez zásahu do DB.


class DeviceTokenItem(_BaseModel):
    id: int
    device_type: str
    device_model: str | None = None
    #: Náhodné ID instalace z hodinek. Není to sériové číslo — viz kontrakt v2.
    device_id: str | None = None
    created_at: datetime
    last_seen_at: datetime | None = None
    revoked_at: datetime | None = None
    expires_at: datetime | None = None


@router.get(
    "/device-tokens",
    response_model=list[DeviceTokenItem],
    summary="Moje spárovaná zařízení",
    description=(
        "Seznam vydaných device tokenů (hodinky). Obsahuje i odvolané, ať je "
        "vidět historie. ⚠️ Tokeny vydané před zavedením evidence (bez `jti`) "
        "tady NEJSOU a odvolat je nelze — poznají se právě tím, že chybí."
    ),
)
async def list_device_tokens(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[DeviceTokenItem]:
    from services import device_token_service

    rows = await device_token_service.list_for_user(db, current_user.id)
    return [DeviceTokenItem.model_validate(r, from_attributes=True) for r in rows]


@router.delete(
    "/device-tokens/{token_id}",
    summary="Odpojit zařízení",
    description="Odvolá device token. Hodinky pak dostanou 401 a vyzvou k novému spárování.",
    responses={404: {"description": "Zařízení neexistuje nebo nepatří tomuto účtu"}},
)
async def revoke_device_token(
    token_id: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from services import device_token_service
    from utils.errors import AppError

    revoked = await device_token_service.revoke(
        db, user_id=current_user.id, token_id=token_id
    )
    if not revoked:
        # Stejná odpověď pro „cizí" i „neexistující" — ať nejde přes cizí `id`
        # zjišťovat, kolik zařízení mají jiní uživatelé.
        raise HTTPException(status_code=404, detail=AppError.NOT_FOUND)
    await db.commit()
    return {"status": "revoked", "id": token_id}


# ─── D1 (2026-07): změna hesla přihlášeného uživatele ───


class ChangePasswordRequest(_BaseModel):
    # min_length=1: staré heslo jen ověřujeme (nechceme prozradit pravidla).
    current_password: str = _Field(min_length=1)
    # Nové heslo — rozumné minimum. Neloguje se, jen se zahashuje (bcrypt).
    new_password: str = _Field(min_length=8, max_length=128)


@router.post(
    "/change-password",
    status_code=status.HTTP_200_OK,
    summary="Změna hesla",
    description=(
        "Ověří současné heslo a nastaví nové (bcrypt). Vyžaduje přihlášení. "
        "Hesla se nikde nelogují."
    ),
    responses={
        200: {"description": "Heslo bylo změněno"},
        400: {"description": "Současné heslo není správné nebo je nové stejné"},
        401: {"description": "Neautorizováno"},
        422: {"description": "Nové heslo je příliš krátké (min 8 znaků)"},
    },
)
async def change_password(
    body: ChangePasswordRequest,
    current_user=Depends(get_current_user),
    service: AuthService = Depends(_get_auth_service),
):
    # K0 severka: jednotné pravidlo síly hesla — blocklist nad rámec Pydantic
    # min_length (stejná policy jako reset i register).
    from utils.password_policy import PasswordPolicyError, validate_password

    try:
        validate_password(body.new_password)
    except PasswordPolicyError as _pw_err:
        raise HTTPException(status_code=422, detail=str(_pw_err))

    await service.change_password(
        current_user, body.current_password, body.new_password
    )
    return {"message": "Heslo bylo změněno"}
