from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.user import User
# Registrace modelu pro create_all/alembic — study_invite_service se importuje
# lazy (uvnitř register_study), takže bez tohoto by ho create_all v testech
# „neviděl". Sám model se nepoužívá zde (proto noqa).
from models.study_invite import StudyInvite  # noqa: F401
from repositories.audit_repo import AuditRepository
from repositories.refresh_token_repo import RefreshTokenRepository
from repositories.user_repo import UserRepository
from schemas.auth import LoginRequest
# Import na úrovni modulu i kvůli registraci modelu MealCategory pro
# create_all/alembic (stejný důvod jako u StudyInvite výše).
from services.user_bootstrap_service import add_default_meal_categories
from services.garmin_pair_service import mask_email
from utils.errors import AppError
from utils.logging import get_logger
from utils.logging_telemetry import bind_request_user
from utils.security import (
    create_access_token,
    generate_refresh_token,
    # AUD8-030 (2026-07-31): bcrypt (~300 ms CPU) jede v thread poolu, ne na
    # event loopu — jinak burst loginů zablokuje JEDINÝ worker (a s ním i CGM
    # zápisy a alarmy). Parametry hashe se NEMĚNÍ, jen místo výpočtu.
    hash_password_async,
    verify_password_async,
)
from utils.time_utils import now_utc

logger = get_logger(__name__)

#: ⭐ Z7-4 (29. 10. 2026): registrace BEZ kódu na serveru, kde bez pozvánky /
#: kódu účet vzniknout nemůže (STUDY_MODE). ⛔ Ne „neplatný kód" — žádný nebyl.
ZPRAVA_BEZ_KODU = "Na tomto serveru se bez pozvánky / kódu registrovat nejde."

#: ⭐ R2-3 (29. 10. 2026): prázdný server čeká na správce s e-mailem z
#: ``FIRST_ADMIN_EMAIL`` — ⛔ e-mail se ve větě neprozrazuje.
ZPRAVA_PRVNI_SPRAVCE_JINY_EMAIL = (
    "Tento server ještě nemá správce a první účet je vyhrazený pro e-mail, "
    "který nastavil provozovatel serveru. Zaregistrujte se tímto e-mailem, "
    "nebo provozovatele požádejte o pozvánku."
)

#: ⭐ R3-8 (31. 10. 2026): prázdný server — první účet jen s instalačním kódem
#: z logu serveru. ⛔ Kód se ve větě nikdy neopakuje.
ZPRAVA_PRVNI_SPRAVCE_BEZ_KODU = (
    "Tento server ještě nemá správce. První účet založí jen ten, kdo do pole "
    "„Kód pozvánky“ zadá jednorázový instalační kód, který server vypsal při "
    "startu do svého logu (řádek seed.first_admin_setup_token). Pokud server "
    "nespravujete, požádejte provozovatele o pozvánku."
)
#: ⭐ R3-8: server je prázdný, ale platný kód teď není (např. účty smazané za běhu).
ZPRAVA_PRVNI_SPRAVCE_KOD_NEPLATI = (
    "Tento server ještě nemá správce a instalační kód teď neplatí. Provozovatel "
    "serveru získá nový kód restartem backendu — vypíše se do logu serveru."
)

#: ⭐ RUN5-P6 / K-R5-14 (N-7, 3. 11. 2026): věty o prvním správci i anglicky
#: a slovensky. Jazyk z ``locale`` v těle registrace, jinak z hlavičky
#: ``Accept-Language``; bez nich (= dnešní appka, která neposílá ani jedno)
#: ⛔ beze změny česky ⇒ appka dál pozná větu podle „nemá správce“
#: (``register_page.dart`` ``jeVetaPrvnihoSpravce``). ⛔ Kód ani e-mail se
#: v žádném jazyce neopakují. Serverové i18n (``utils/i18n``) slovenštinu
#: nezná ⇒ ``sk`` se rozpozná jen tady, pro tyhle tři věty.
_ZPRAVY_PRVNI_SPRAVCE: dict[str, dict[str, str]] = {
    "jiny_email": {
        "cs": ZPRAVA_PRVNI_SPRAVCE_JINY_EMAIL,
        "en": (
            "This server has no administrator yet and the first account is "
            "reserved for the e-mail address set by the server operator. "
            "Register with that e-mail address, or ask the operator for an "
            "invitation."
        ),
        "sk": (
            "Tento server ešte nemá správcu a prvý účet je vyhradený pre e-mail, "
            "ktorý nastavil prevádzkovateľ servera. Zaregistrujte sa týmto "
            "e-mailom alebo požiadajte prevádzkovateľa o pozvánku."
        ),
    },
    "bez_kodu": {
        "cs": ZPRAVA_PRVNI_SPRAVCE_BEZ_KODU,
        "en": (
            "This server has no administrator yet. The first account can only "
            "be created by someone who enters, in the “Invite code” field, the "
            "one-time setup code that the server printed to its log at startup "
            "(line seed.first_admin_setup_token). If you do not run this "
            "server, ask the operator for an invitation."
        ),
        "sk": (
            "Tento server ešte nemá správcu. Prvý účet založí len ten, kto do "
            "poľa „Kód pozvánky“ zadá jednorazový inštalačný kód, ktorý server "
            "vypísal pri štarte do svojho logu (riadok "
            "seed.first_admin_setup_token). Ak server nespravujete, požiadajte "
            "prevádzkovateľa o pozvánku."
        ),
    },
    "kod_neplati": {
        "cs": ZPRAVA_PRVNI_SPRAVCE_KOD_NEPLATI,
        "en": (
            "This server has no administrator yet and the setup code is not "
            "valid right now. The server operator gets a new code by restarting "
            "the backend — it is printed to the server log."
        ),
        "sk": (
            "Tento server ešte nemá správcu a inštalačný kód teraz neplatí. "
            "Prevádzkovateľ servera získa nový kód reštartom backendu — vypíše "
            "sa do logu servera."
        ),
    },
}


def _jazyk_prvniho_spravce(req, request: Optional[Request]) -> str:
    """``cs`` / ``en`` / ``sk`` pro věty o prvním správci (výchozí ``cs``)."""
    from utils.i18n import normalize_locale

    zdroj = getattr(req, "locale", None) or None
    if not zdroj and request is not None:
        zdroj = request.headers.get("accept-language")
    if not zdroj:
        return "cs"
    for kus in str(zdroj).split(","):
        zaklad = kus.split(";")[0].strip().replace("_", "-").lower().split("-")[0]
        if zaklad == "sk":
            return "sk"
        if zaklad in ("cs", "en"):
            break
    return normalize_locale(str(zdroj))


def zprava_prvniho_spravce(klic: str, req=None,
                           request: Optional[Request] = None) -> str:
    """Věta o prvním správci v jazyce žadatele (N-7)."""
    return _ZPRAVY_PRVNI_SPRAVCE[klic][_jazyk_prvniho_spravce(req, request)]


def _stejny_email(a: Optional[str], b: Optional[str]) -> bool:
    return (a or "").strip().lower() == (b or "").strip().lower()


def _jako_utc(dt: datetime) -> datetime:
    """Naivní čas (SQLite v testech) bereme jako UTC; aware nechá být."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def iso_utc(dt: datetime) -> str:
    """ISO 8601 v UTC (`…+00:00`) pro pole `refresh_expires_at`."""
    return _jako_utc(dt).astimezone(timezone.utc).isoformat()


def posunuta_platnost_refresh_tokenu(
    *,
    soucasna: datetime,
    vytvoren: datetime,
    ted: datetime,
    platnost_dni: int,
    strop_dni: int,
) -> datetime:
    """⭐ U9 (incident 16. 10. 2026): nová `expires_at` po úspěšné obnově.

    Klouzavě `ted + platnost_dni`, ale ⛔ nikdy později než
    `vytvoren + strop_dni` (absolutní strop) a ⛔ nikdy DŘÍV než současná
    platnost (obnova přihlášení nesmí zkrátit). Čistá funkce — žádné I/O.

    Modelová situace: přihlášení 16. 9., telefon obnovuje každou hodinu ⇒
    platnost je pořád „za 30 dní od poslední obnovy"; po 365 dnech od
    přihlášení (16. 9. příštího roku) se dál neposouvá a mobil 14 dní předem
    varuje, ať se člověk přihlásí znovu heslem.
    """
    soucasna = _jako_utc(soucasna)
    strop = _jako_utc(vytvoren) + timedelta(days=strop_dni)
    nova = min(_jako_utc(ted) + timedelta(days=platnost_dni), strop)
    return nova if nova > soucasna else soucasna


class AuthService:
    def __init__(self, db: AsyncSession) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.token_repo = RefreshTokenRepository(db)
        self.audit_repo = AuditRepository(db)

    async def login(
        self, credentials: LoginRequest, request: Optional[Request] = None
    ) -> tuple[str, str, datetime]:
        """
        Authenticate user. Returns (access_token, refresh_token,
        refresh_expires_at) — U9: třetí položka = do kdy platí refresh token.
        Raises 401 on invalid credentials — same message for both wrong email and wrong password
        (prevents user enumeration).
        """
        ip = request.client.host if request and request.client else None
        ua = request.headers.get("user-agent") if request else None

        user = await self.user_repo.get_by_email(credentials.email)

        if not user or not await verify_password_async(
            credentials.password, user.hashed_password
        ):
            await self.audit_repo.create(
                action="auth.login_failed",
                user_id=user.id if user else None,
                ip_address=ip,
                user_agent=ua,
            )
            await self.db.commit()
            # 🔐 ZK-5 (Zkušebna Z, 27. 10. 2026): ⛔ celý e-mail do logu. Kdo
            # omylem napíše heslo do pole e-mailu (a projde tvarem adresy),
            # měl by ho jinak v logu. Stačí `l***@domena` (jako /pair).
            logger.warning(
                "auth.login_failed", email=mask_email(credentials.email), ip=ip
            )
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=AppError.INVALID_CREDENTIALS,
            )

        if not user.is_active:
            # Web 14. kolo 3.2 (25. 11. 2026): heslo je SPRAVNE, ucet je deaktivovany (vratne, data zustala).
            # Driv "spatne udaje" => clovek hledal chybu v hesle. Ted 403 + vlastni kod; bez spravneho hesla
            # se dal vraci jen INVALID_CREDENTIALS (zadna informace o uctu navic). Zpet: deploy/spravce/ucet_znovu_aktivovat.py
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=AppError.ACCOUNT_DEACTIVATED,
            )

        access_token = create_access_token(
            subject=str(user.id),
            secret_key=settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
            expires_minutes=settings.access_token_expire_minutes,
        )
        refresh_token = generate_refresh_token()
        expires_at = now_utc() + timedelta(days=settings.refresh_token_expire_days)

        await self.token_repo.create(
            user_id=user.id,
            token=refresh_token,
            expires_at=expires_at,
            ip_address=ip,
            user_agent=ua,
        )
        await self.audit_repo.create(
            action="auth.login",
            user_id=user.id,
            ip_address=ip,
            user_agent=ua,
        )
        await self.db.commit()

        logger.info("auth.login_success", user_id=user.id)
        return access_token, refresh_token, expires_at

    async def register(self, req, request: Optional[Request] = None) -> None:
        """K1 severka: self-service registrace. NEENUMERUJÍCÍ (variant A) —
        stejná odpověď pro nový i existující e-mail (endpoint vrací generický
        202 vždy). Vytvoří kompletní tenant (User + UserProfile + audit) v JEDNÉ
        transakci; commit až na konci → při chybě žádný poloúčet. NEautologinuje
        (kvůli neenumeraci); consenty se zapisují až ve wizardu (POST /consents).
        Nový uživatel je izolovaný tenant (is_admin=False, vlastní scope)."""
        import secrets

        from models.user_profile import UserProfile
        from utils.password_policy import PasswordPolicyError, validate_password

        ip = request.client.host if request and request.client else None
        ua = request.headers.get("user-agent") if request else None

        # Jednotné pravidlo síly hesla (stejné jako reset/change).
        try:
            validate_password(req.password)
        except PasswordPolicyError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        existing = await self.user_repo.get_by_email(req.email)
        if existing is not None:
            # NEENUMERACE: dummy hash (vyrovná timing) + interní audit; žádný
            # leak, žádný druhý účet. Odpověď stejná jako u nového e-mailu.
            await hash_password_async(req.password)
            await self.audit_repo.create(
                action="auth.register_duplicate",
                user_id=existing.id,
                ip_address=ip,
                user_agent=ua,
            )
            await self.db.commit()
            logger.info("auth.register_duplicate")
            return

        # Nový tenant — 1 transakce (User + Profile + audit).
        hashed = await hash_password_async(req.password)
        user = await self.user_repo.create(
            email=req.email,
            username=f"u_{secrets.token_hex(8)}",
            hashed_password=hashed,
            is_admin=False,
        )
        # Čitelný unikátní username (uživatel ho nezadává; login je přes e-mail).
        user.username = f"user_{user.id}"
        user.created_via = "self_signup"  # email_verified zůstává False (fáze 1 neblokuje)

        # Explicitní profil (dřív líně) → default thresholdy zdarma
        # (server_default target 3.9/10.0, post_meal 10.0, carbs_max 500).
        self.db.add(
            UserProfile(
                user_id=user.id,
                timezone=(req.timezone or None),
                locale=(req.locale or None),
            )
        )

        # „Den 1": bez kategorií je katalog jídel v mobilu nepoužitelný (mobil
        # umí jen GET /meal-categories, vytvořit si je uživatel nemůže).
        # ⛔ Jídla se ZÁMĚRNĚ neseedují — sacharidy se nesmí vymýšlet.
        add_default_meal_categories(self.db, user.id)

        # ⭐ B7 (B7.2 bod 3): vlastní kopie nejnovější šablony parametrů
        # aktivního inzulinu (v1 = Loop, 6 h) — ve stejné transakci jako účet.
        from services.iob_parametry import zkopiruj_sablonu
        await zkopiruj_sablonu(self.db, user.id)

        await self.audit_repo.create(
            action="auth.register", user_id=user.id, ip_address=ip, user_agent=ua
        )
        await self.db.commit()
        logger.info("auth.register_success", user_id=user.id)
        return

    async def register_study(self, req, request: Optional[Request] = None) -> None:
        """Studijní registrace (invite-only, `study_mode`). Ověří jednorázový zvací
        kód (existuje, nepoužitý, neexpirovaný), vytvoří izolovaný tenant s
        `created_via='study_invite'` a kód SPOTŘEBUJE — vše v JEDNÉ transakci
        (kód se „spálí" jen když účet fakt vznikne). Neplatný/použitý/expirovaný
        kód → 403. E-mail NEenumeruje (jako `register`). Právní krytí studie =
        PAPÍROVÝ informovaný souhlas (ne veřejné texty); consent evidence + audit
        platí dál. `consent_enforced` u studie zůstává OFF."""
        import secrets as _secrets

        from models.user_profile import UserProfile
        from services.study_invite_service import get_usable, mark_used
        from utils.password_policy import PasswordPolicyError, validate_password

        ip = request.client.host if request and request.client else None
        ua = request.headers.get("user-agent") if request else None

        try:
            validate_password(req.password)
        except PasswordPolicyError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

        kod = (getattr(req, "invite_code", None) or "").strip()
        if not kod:
            # ⭐ Z7-4 (29. 10. 2026): kód VŮBEC nezadán ⇒ vlastní věta (dřív
            # „Neplatný nebo použitý zvací kód." — nepravda, žádný kód nebyl).
            # Stav 403 beze změny (mobil překládá podle stavu, ne textu).
            await self.audit_repo.create(
                action="auth.register_study_missing_invite",
                ip_address=ip, user_agent=ua,
            )
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=ZPRAVA_BEZ_KODU,
            )

        invite = await get_usable(self.db, kod)
        if invite is None:
            # Neplatný / použitý / expirovaný kód → audit + 403 (odhalit chybu
            # KÓDU je OK, není to enumerace e-mailu). Žádný účet nevznikne.
            await self.audit_repo.create(
                action="auth.register_study_invalid_invite",
                ip_address=ip, user_agent=ua,
            )
            await self.db.commit()
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Neplatný nebo použitý zvací kód.",
            )

        existing = await self.user_repo.get_by_email(req.email)
        if existing is not None:
            # NEENUMERACE: dummy hash + audit; kód NEspotřebováváme (účastník smí
            # zkusit správný e-mail). Odpověď stejná jako u nového e-mailu.
            await hash_password_async(req.password)
            await self.audit_repo.create(
                action="auth.register_study_duplicate",
                user_id=existing.id, ip_address=ip, user_agent=ua,
            )
            await self.db.commit()
            logger.info("auth.register_study_duplicate")
            return

        hashed = await hash_password_async(req.password)
        user = await self.user_repo.create(
            email=req.email,
            username=f"u_{_secrets.token_hex(8)}",
            hashed_password=hashed,
            is_admin=False,
        )
        user.username = f"user_{user.id}"
        user.created_via = "study_invite"  # papírový souhlas kryje studii
        # 2026-08-28: e-mail bereme jako ověřený — účet vznikl jen díky
        # JEDNORÁZOVÉMU zvacímu kódu, který provozovatel doručil konkrétnímu
        # člověku mimo aplikaci. Kontrolu adresy tedy supluje kód (a spálí se).
        # ⛔ Tohle NEPLATÍ pro self-signup (`register`) — tam zůstává False,
        # dokud nebude hotový ověřovací tok; hlídá to guard v config.py
        # (enable_registration vyžaduje email_verification_enabled).
        user.email_verified = True
        self.db.add(
            UserProfile(
                user_id=user.id,
                timezone=(req.timezone or None),
                locale=(req.locale or None),
            )
        )
        # „Den 1" — viz komentář v `register`.
        add_default_meal_categories(self.db, user.id)
        # ⭐ B7 (B7.2 bod 3): kopie nejnovější šablony parametrů aktivního
        # inzulinu — viz `register`.
        from services.iob_parametry import zkopiruj_sablonu
        await zkopiruj_sablonu(self.db, user.id)
        await mark_used(self.db, invite, user.id)  # jednorázová spotřeba kódu
        await self.audit_repo.create(
            action="auth.register_study", user_id=user.id,
            ip_address=ip, user_agent=ua,
        )
        await self.db.commit()
        logger.info("auth.register_study_success", user_id=user.id)
        return

    # ─── ⭐ VV-R1 B (28. 10. 2026): první účet = správce, pozvánky domácnosti ───
    # Majitel: „ohledne registrace a domacnosti -> prosim B -> jednoznacne“.
    # `register` / `register_study` výše ⛔ beze změny.

    async def _zaloz_ucet(
        self, req, *, is_admin: bool, created_via: str, email_verified: bool
    ) -> User:
        """Kompletní tenant (User + profil + kategorie + šablona IOB) — stejné
        kroky jako `register_study`. ⛔ Necommituje (volající, jedna transakce)."""
        import secrets as _secrets

        from models.user_profile import UserProfile

        hashed = await hash_password_async(req.password)
        user = await self.user_repo.create(
            email=req.email,
            username=f"u_{_secrets.token_hex(8)}",
            hashed_password=hashed,
            is_admin=is_admin,
        )
        user.username = f"user_{user.id}"
        user.created_via = created_via
        user.email_verified = email_verified
        self.db.add(
            UserProfile(
                user_id=user.id,
                timezone=(getattr(req, "timezone", None) or None),
                locale=(getattr(req, "locale", None) or None),
            )
        )
        add_default_meal_categories(self.db, user.id)
        from services.iob_parametry import zkopiruj_sablonu
        await zkopiruj_sablonu(self.db, user.id)
        return user

    @staticmethod
    def _over_heslo(req) -> None:
        from utils.password_policy import PasswordPolicyError, validate_password

        try:
            validate_password(req.password)
        except PasswordPolicyError as exc:
            raise HTTPException(status_code=422, detail=str(exc))

    async def register_first_admin(self, req, request: Optional[Request] = None) -> bool:
        """První účet na PRÁZDNÉM serveru = správce (⭐ R3-8: jen s instalačním
        kódem z logu serveru v poli ``invite_code``).

        Vrací ``True``, když účet vznikl; ``False``, když server prázdný není
        (pak volající pokračuje běžnou cestou). Prázdnost se ověří pod
        transakčním zámkem (``household_invite_service``) ⇒ správce je jen jeden.
        """
        from services import setup_token_service
        from services.household_invite_service import server_je_prazdny_pod_zamkem

        if not await server_je_prazdny_pod_zamkem(self.db):
            return False  # ⛔ běžný server: chování registrace beze změny
        ip = request.client.host if request and request.client else None
        ua = request.headers.get("user-agent") if request else None
        # ⭐ R3-8 (31. 10. 2026, majitel 30. 10. „bod 3 -> ok super udelat
        # prosim!“): bez jednorázového instalačního kódu z logu serveru správce
        # NEVZNIKNE. Kód chodí v poli `invite_code`. ⛔ Kód se neloguje ani
        # nevrací; chybný pokus ho nespálí (audit + 403, commit uvolní zámek).
        if not setup_token_service.over(getattr(req, "invite_code", None)):
            if settings.enable_registration or settings.study_mode:
                # Veřejná / studijní registrace zapnutá ⇒ účet smí vzniknout
                # běžnou cestou (studijní kód, self-signup), ale ⛔ NIKDY jako
                # správce. Zámek uvolní commit / rollback té cesty.
                logger.info("auth.register_first_admin_skipped",
                            reason="bez_instalacniho_kodu_bezna_registrace")
                return False
            if not setup_token_service.je_aktivni():
                duvod, klic = "setup_token_neni_aktivni", "kod_neplati"
            elif (getattr(req, "invite_code", None) or "").strip():
                duvod, klic = "setup_token_neplatny", "bez_kodu"
            else:
                duvod, klic = "setup_token_chybi", "bez_kodu"
            zprava = zprava_prvniho_spravce(klic, req, request)
            await self.audit_repo.create(
                action="auth.register_first_admin_rejected",
                ip_address=ip, user_agent=ua,
            )
            await self.db.commit()
            logger.warning("auth.register_first_admin_rejected", reason=duvod,
                           email=mask_email(req.email))
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=zprava)
        self._over_heslo(req)  # 422 ⇒ rollback session uvolní i zámek
        # ⭐ R2-3 (29. 10. 2026): je-li nastaven FIRST_ADMIN_EMAIL, správcem se
        # stane JEN tento e-mail. Jiný ⇒ audit + 403 (commit uvolní zámek).
        vyhrazeny = (settings.first_admin_email or "").strip()
        if vyhrazeny and not _stejny_email(req.email, vyhrazeny):
            await self.audit_repo.create(
                action="auth.register_first_admin_rejected",
                ip_address=ip, user_agent=ua,
            )
            await self.db.commit()
            logger.warning("auth.register_first_admin_rejected",
                           reason="email_neni_FIRST_ADMIN_EMAIL",
                           email=mask_email(req.email))
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=zprava_prvniho_spravce("jiny_email", req, request),
            )
        user = await self._zaloz_ucet(
            req, is_admin=True, created_via="first_admin", email_verified=False,
        )
        await self.audit_repo.create(
            action="auth.register_first_admin", user_id=user.id,
            ip_address=ip, user_agent=ua,
        )
        await self.db.commit()  # uvolní i transakční zámek
        setup_token_service.zanikni()  # ⭐ R3-8: správce je ⇒ kód už neplatí
        logger.info("auth.register_first_admin_success", user_id=user.id)
        return True

    async def register_household(self, req, request: Optional[Request] = None) -> bool:
        """Registrace s pozvánkou „člen domácnosti".

        Vrací ``False``, když kód NENÍ platná pozvánka domácnosti (volající
        zkusí studijní kód / vrátí 403). ``True`` = vyřízeno (účet vznikl,
        nebo e-mail už existuje — neenumerace, kód se pak ⛔ nespálí).
        Spotřeba kódu je v TÉŽE transakci jako vytvoření účtu.
        """
        from services.household_invite_service import najdi_pouzitelnou, spotrebuj

        self._over_heslo(req)
        invite = await najdi_pouzitelnou(self.db, getattr(req, "invite_code", None) or "")
        if invite is None:
            return False
        ip = request.client.host if request and request.client else None
        ua = request.headers.get("user-agent") if request else None

        existing = await self.user_repo.get_by_email(req.email)
        if existing is not None:
            await hash_password_async(req.password)
            await self.audit_repo.create(
                action="auth.register_household_duplicate",
                user_id=existing.id, ip_address=ip, user_agent=ua,
            )
            await self.db.commit()
            logger.info("auth.register_household_duplicate")
            return True

        # ⭐ R2-2 (29. 10. 2026, majitel „udělat oboje naráz“): ⛔ už ne
        # `email_verified=True` natvrdo — kód sice doručil správce, ale adresu
        # nikdo neověřil. Účet začne NEověřený; ověřovací e-mail se pošle po
        # commitu (je-li SMTP + PUBLIC_BASE_URL, jinak se do logu řekne proč).
        # ⛔ Nic na ověření nečeká (přihlášení, data, alarmy v telefonu).
        # Souhlasy: účet začne BEZ souhlasů jako každý jiný — při
        # CONSENT_ENFORCED=true je vynucuje `require_consent`, appka se při
        # sběru dat ptá přes `needs_reconsent` (GET /consents).
        user = await self._zaloz_ucet(
            req, is_admin=False, created_via="household_invite", email_verified=False,
        )
        await spotrebuj(self.db, invite, user.id)
        await self.audit_repo.create(
            action="auth.register_household", user_id=user.id,
            ip_address=ip, user_agent=ua,
        )
        await self.db.commit()
        logger.info("auth.register_household_success", user_id=user.id,
                    invite_id=invite.id)
        # ⭐ R2-2: ověřovací e-mail na pozadí (⛔ registrace na SMTP nečeká).
        from services.email_verification_service import naplanuj_overeni
        naplanuj_overeni(user.id, user.email)
        return True

    async def refresh(self, refresh_token: str) -> tuple[str, datetime]:
        """
        Exchange a valid refresh token for a new access token.
        Raises 401 if token is invalid, expired, or revoked.

        ⭐ U9 (incident 16. 10. 2026): vrací (access_token, refresh_expires_at).
        Úspěšná obnova POSUNE platnost TÉHOŽ tokenu (klouzavě, se stropem
        `refresh_token_max_lifetime_days` od vzniku). Do 16. 10. platil token
        pevně 30 dní od loginu ⇒ po 30 dnech server obnovu odmítl a telefon
        se potichu odhlásil (alarmy na pozadí stály).
        ⛔ Hodnota tokenu se NEMĚNÍ (žádná rotace): popředí i pozadí mobilu
        obnovují tímtéž tokenem současně — rotace by jednoho z nich odhlásila.
        """
        rt = await self.token_repo.get_valid(refresh_token)
        if not rt:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=AppError.TOKEN_INVALID,
            )
        user = await self.user_repo.get_by_id(rt.user_id)
        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=AppError.INVALID_CREDENTIALS,
            )

        # ⭐ U9-F1-3: hodnoty z ORM objektů si ulož PŘED zápisem — po
        # případném rollbacku se na atributy `user` / `rt` ⛔ nesahá (async
        # lazy load ⇒ MissingGreenlet).
        user_id = user.id
        access_token = create_access_token(
            subject=str(user_id),
            secret_key=settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
            expires_minutes=settings.access_token_expire_minutes,
        )
        puvodni = _jako_utc(rt.expires_at)
        nova = posunuta_platnost_refresh_tokenu(
            soucasna=puvodni,
            vytvoren=rt.created_at or now_utc(),
            ted=now_utc(),
            platnost_dni=settings.refresh_token_expire_days,
            strop_dni=settings.refresh_token_max_lifetime_days,
        )
        posunuto = nova > puvodni
        if posunuto:
            # ⭐ U9-F1-3 (K-U9-3): posun platnosti je BEST-EFFORT. Chyba zápisu
            # do DB (plný disk, zámek…) ⛔ nesmí obnovu shodit na 500 — token
            # je ověřený, access token vydaný. ⇒ rollback, varování a vrátit
            # STAROU platnost (cookie dostane `max_age` podle ní).
            try:
                rt.expires_at = nova
                await self.db.commit()
            except Exception as exc:  # noqa: BLE001 — viz výše
                try:
                    await self.db.rollback()
                except Exception:  # noqa: BLE001 — rollback je jen úklid
                    pass
                # ⛔ Bez hodnoty tokenu.
                logger.warning(
                    "auth.refresh_platnost_neposunuta",
                    user_id=user_id,
                    chyba=type(exc).__name__,
                )
                nova = puvodni
                posunuto = False
        # ⛔ Bez hodnoty tokenu — jen to, ŽE a KAM se platnost posunula.
        logger.info(
            "auth.token_refreshed",
            user_id=user_id,
            refresh_platnost_posunuta=posunuto,
            refresh_expires_at=iso_utc(nova),
        )
        return access_token, nova

    async def logout(self, refresh_token: str, user_id: int | None) -> None:
        """Zneplatní refresh token (odhlášení).

        ⭐ U7-2 (rozhodnutí majitele 15. 10. 2026): odhlášení zneplatní refresh
        token i když access token už VYPRŠEL (`user_id is None`). Dřív
        `/auth/logout` s prošlým access tokenem skončil 401 a refresh token
        na serveru dál platil (až 30 dní).

        Pravidla:
        * ``user_id`` = přihlášený uživatel (platný access token) ⇒ jako dřív
          (revoke + audit `auth.logout`), ⛔ ale jen VLASTNÍ token — token
          jiného uživatele se ⛔ nerevokuje (odhlášení nesmí odhlásit nikoho
          jiného);
        * ``user_id is None`` (access chybí / vypršel / neplatný) ⇒ rozhoduje
          sám refresh token: kdo ho drží, smí ho zneplatnit (je to jeho
          vlastní přihlášení). Audit s `user_id` vlastníka tokenu;
        * neznámý token ⇒ nic (bez chyby — volající vrací 200 vždy).
        """
        rt = await self.token_repo.get_by_token(refresh_token)
        if rt is not None and user_id is not None and rt.user_id != user_id:
            # ⛔ Cizí token ⇒ nerevokovat; jen záznam do logu (bez tokenu).
            logger.warning("auth.logout_foreign_token", user_id=user_id)
            return
        if rt is None and user_id is None:
            return
        if rt is not None and not rt.is_revoked:
            rt.is_revoked = True
            await self.db.flush()
        komu = user_id if user_id is not None else rt.user_id
        await self.audit_repo.create(action="auth.logout", user_id=komu)
        await self.db.commit()
        logger.info("auth.logout", user_id=komu, access_token_valid=user_id is not None)

    async def change_password(
        self, user: User, current_password: str, new_password: str
    ) -> None:
        """D1: změna hesla přihlášeného uživatele.

        Ověří SOUČASNÉ heslo (verify_password) a teprve pak nastaví nové
        (hash_password → bcrypt). Hesla se NIKDY nelogují ani neukládají v
        plaintextu — do auditu jde jen akce + user_id, do logu jen user_id.
        Nové heslo musí být odlišné od současného (jinak 400).

        `user` je instance z get_current_user, připojená ke stejné request
        session jako self.db (FastAPI cachuje get_db), takže setnutí atributu +
        commit hodnotu skutečně uloží.
        """
        if not await verify_password_async(current_password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Současné heslo není správné.",
            )
        if await verify_password_async(new_password, user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nové heslo musí být odlišné od současného.",
            )
        user.hashed_password = await hash_password_async(new_password)
        # AUD7-009 (2026-07): po ZMĚNĚ hesla revokuj VŠECHNY refresh/device
        # relace uživatele — stejně jako RESET hesla (routers/password_reset.py
        # revoke_all_for_user). Bez toho ukradený refresh token přežije změnu
        # hesla a dál razí nové access tokeny. Revokují se i relace TOHOTO
        # zařízení: stávající access token dožije do expirace (krátký TTL), pak
        # si zařízení vyžádá nový login (shodně s resetem). Hesla se NELOGUJÍ
        # (do auditu jen akce + user_id). Okamžitá invalidace i vydaných access
        # JWT by vyžadovala session-versioning + migraci — mimo rozsah tohoto
        # fixu (viz docs/P1-BACKEND-VYSTUP.md).
        await self.token_repo.revoke_all_for_user(user.id)
        await self.audit_repo.create(
            action="auth.password_changed", user_id=user.id
        )
        await self.db.commit()
        logger.info("auth.password_changed", user_id=user.id)

    async def get_current_user_from_token(
        self, token: str, allow_device_token: bool = False
    ) -> User:
        """
        Decode access token and return the user.
        Used as a FastAPI dependency via get_current_user().

        B4 (2026-07): device token = 365denní JWT s claimem `device_type` (jen pro
        Garmin CIQ ingest). Na běžných API endpointech ho ODMÍTÁME — bez toho by
        long-lived full-scope token fungoval na exporty/bolus/CGM/inzulin. Jen CIQ
        ingest si předá `allow_device_token=True` (get_current_user_device).
        """
        from jose import JWTError

        from utils.security import verify_access_token

        try:
            payload = verify_access_token(
                token,
                secret_key=settings.jwt_secret_key,
                algorithm=settings.jwt_algorithm,
            )
            user_id: Optional[str] = payload.get("sub")
            if user_id is None:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=AppError.TOKEN_INVALID,
                )
        except JWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=AppError.TOKEN_INVALID,
            )

        # B4 (2026-07): scope check — device token (claim `device_type`) smí JEN
        # na Garmin CIQ ingest. Na ostatních bearer endpointech = 401.
        if "device_type" in payload and not allow_device_token:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=AppError.TOKEN_INVALID,
                headers={"WWW-Authenticate": "Bearer"},
            )

        # B1 (2026-08-26): device token jde ODVOLAT. Podpis JWT zneplatnit
        # nejde, takže se tady kontroluje evidence `device_tokens`: `jti`
        # musí existovat a nesmí mít `revoked_at`. Token BEZ `jti` (vydaný
        # před touhle změnou) projde — fail-open je záměrný a přesně
        # ohraničený, viz services/device_token_service.py.
        if "device_type" in payload:
            from services import device_token_service

            try:
                await device_token_service.assert_not_revoked(self.db, payload)
            except device_token_service.DeviceTokenRevoked:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail=AppError.TOKEN_INVALID,
                    headers={"WWW-Authenticate": "Bearer"},
                )

        user = await self.user_repo.get_by_id(int(user_id))
        if not user or not user.is_active:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=AppError.INVALID_CREDENTIALS,
            )
        # 2026-08: kdo je „u toho", až se něco rozbije. ContextVar (paměť, O(1),
        # žádné I/O) izolovaný na request task — telemetrie chyb z něj vezme
        # KANDIDÁTA na `user_id` řádku. Jestli se jmenovka opravdu uloží, se
        # rozhoduje až při zápisu podle souhlasu `analytics_diagnostics`
        # (utils/logging_telemetry, ROZHODNUTÍ 1b). Nikdy nevyhazuje — přihlášení
        # nesmí selhat kvůli telemetrii.
        bind_request_user(user.id)
        return user
