"""M284c+M298+M299: Oura Ring OAuth2 + health intelligence endpoints.

GET  /api/v1/oura/login         — redirect to Oura authorize
GET  /api/v1/oura/callback      — receive auth code, exchange for tokens
GET  /api/v1/oura/status        — check connection status
POST /api/v1/oura/disconnect    — remove tokens
GET  /api/v1/oura/latest        — latest data for dashboard badge
GET  /api/v1/oura/sick-day-check — M298: sick day detection
GET  /api/v1/oura/morning-strain — M299: morning metabolic strain score

Ref: docs/phase4/OURA-RING-INTEGRATION.md
"""
import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from middleware import rate_limit
from models.oura_token import OuraToken
from routers.auth import get_current_user
from models.oura_daily_readiness import OuraDailyReadiness
from models.oura_daily_sleep import OuraDailySleep
from services import oauth_state_service, oura_auth_service
from services.oura_sync_service import sync_oura_data
from utils.logging import get_logger

# 🔴 AUD-07/2 (14. 9. 2026): souhlas se ZPRACOVANIM dat z tohoto zdroje.
#
# ⚠️ NEBLOKUJE, dokud `CONSENT_ENFORCED=False` (utils/consent_gate.py:49) —
# tohle je PRIPRAVA, ⛔ ne zapnuti. Zamek se zapina jednim registrem, az bude
# vynuceni hotove VSUDE.
#
# ⛔ ZAMERNE NENI na:
#   * `disconnect` / `DELETE` — *cestu VEN nikdy nezamykej.* Kdo odvolal
#     souhlas, se musi umet odpojit; jinak ho odvolani uvezni.
#   * `status` / `GET` cteni — clovek musi videt, v jakem stavu je, aby se
#     mohl rozhodnout.
#   * cokoli na ALARMOVE ceste glykemie — viz
#     `tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py`.
_CONSENT_GATE = Depends(require_consent(ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value))


logger = get_logger(__name__)

router = APIRouter(prefix="/oura", tags=["oura"])

# ── E2 (2026-08-26): CSRF `state` OAuth2 flow ────────────────────────────────
#
# PŮVODNÍ STAV: obyčejný dict v paměti procesu. Restart backendu uprostřed
# přihlašování (deploy, `docker compose up -d`, OOM) mapu vyprázdnil →
# callback z Oury skončil hláškou „odkaz je neplatný nebo vypršel" a uživatel
# neměl jak zjistit proč. Při víc workerech to selhávalo i bez restartu
# (`/login-url` obsloužil worker A, `/callback` worker B).
#
# NYNÍ: primárně tabulka `oauth_states` (migrace 0074) — přežije restart
# i přepnutí workeru; jednorázová konzumace `DELETE ... RETURNING`; v DB jen
# SHA-256 hash. Detail invariantů viz `services/oauth_state_service.py`.
#
# ⚠️ ZÁLOŽNÍ VRSTVA ZŮSTÁVÁ JEN JAKO FAIL-SAFE PRO DOSTUPNOST — použije se
# pouze tehdy, když ZALOŽENÍ `state` v DB selže (typicky ještě neproběhlá
# migrace 0074). Mezi nasazením kódu a spuštěním migrace tak přihlášení nespadne.
#
# ⭐ VV / Oura `_pending_states` (28. 10. 2026): záloha už ⛔ NENÍ dict v paměti
# procesu (po restartu / s víc workery se v něm OAuth ztrácel), ale
# **podepsaný `state`**: ``s1.<user_id>.<expirace>.<nonce>.<HMAC>``.
# HMAC-SHA256 klíčem odvozeným z existujícího ``settings.jwt_secret_key``
# (⛔ žádné nové tajemství v .env, ⛔ žádná migrace) ⇒ ověří ho kterýkoli
# worker i po restartu. Platí stejné TTL (10 min). Podvržený / upravený /
# prošlý `state` se odmítne (``hmac.compare_digest``). Jednorázovost v rámci
# procesu drží ``_spotrebovane_podpisy`` (jen otisky už použitých podpisů do
# jejich expirace — ⛔ ne úložiště `state`; flow na nich nezávisí).
# ⭐ BE-3 (29. 10. 2026): je-li DB dostupná, spotřebovaný podpis se navíc zapíše
# do `oauth_states` (``_zapis_spotrebu_podpisu_db``) ⇒ jednorázovost platí i
# napříč workery / po restartu; bez DB zůstává jen paměť procesu.
# Bezpečnost to neoslabuje: neznámý `state` se odmítne v OBOU vrstvách.
_STATE_TTL = timedelta(minutes=10)
_OAUTH_PROVIDER = "oura"
_SIGNED_PREFIX = "s1"
#: podpis (hex) → expirace; jen ochrana proti opakovanému použití v procesu.
_spotrebovane_podpisy: dict[str, datetime] = {}
#: ⭐ 17. 11. 2026 (úklid rizik): tvrdý strop paměti otisků. Prošlé se mažou při
#: každém ověření; strop jistí, že mapa nemůže růst bez meze ani při záplavě
#: (sem se dostane jen PLATNÝ podpis, tj. legitimní přihlášení do 10 min).
#: Plno ⇒ zahodí se otisk s nejdřívější expirací (⛔ nikdy chyba přihlášení).
_MAX_SPOTREBOVANYCH = 10_000


def _state_klic() -> bytes:
    """Klíč pro podpis `state` odvozený z JWT tajemství (oddělený účel)."""
    return hmac.new(settings.jwt_secret_key.encode("utf-8"),
                    b"gb-oura-oauth-state:v1", hashlib.sha256).digest()


def _podpis(user_id: int, exp: int, nonce: str) -> str:
    zprava = f"{_SIGNED_PREFIX}:{user_id}:{exp}:{nonce}".encode("utf-8")
    return hmac.new(_state_klic(), zprava, hashlib.sha256).hexdigest()


def _create_state_signed(user_id: int, now: datetime | None = None) -> str:
    """Záložní cesta — podepsaný `state` (přežije restart i jiný worker)."""
    now = now or datetime.now(timezone.utc)
    exp = int((now + _STATE_TTL).timestamp())
    nonce = secrets.token_urlsafe(16).replace(".", "_")
    return f"{_SIGNED_PREFIX}.{int(user_id)}.{exp}.{nonce}.{_podpis(int(user_id), exp, nonce)}"


#: ⭐ BE-2 (29. 10. 2026): přesný tvar podepsaného `state` — JEN ASCII.
#: ``hmac.compare_digest(str, str)`` s ne-ASCII znakem vyhodí ``TypeError`` ⇒
#: dřív 500 místo 400; navíc ``int()`` bere i ne-ASCII číslice (``"٤٢"``).
#: ⛔ Žádné ``\d`` / ``\w`` (v Pythonu matchují i Unicode) — jen výčty znaků.
_SIGNED_STATE_RE = re.compile(
    r"s1\.([0-9]{1,12})\.([0-9]{1,12})\.([A-Za-z0-9_-]{1,64})\.([0-9a-f]{64})"
)


def _pop_state_user_id_signed(state: str, now: datetime | None = None) -> int | None:
    """Ověř podepsaný `state`. ``None`` = odmítnout (podvržený / prošlý / použitý)."""
    now = now or datetime.now(timezone.utc)
    m = _SIGNED_STATE_RE.fullmatch(state or "")
    if m is None:
        # Jiný tvar (i ne-ASCII) = podvržený ⇒ odmítnout (400), ⛔ nikdy 500.
        return None
    uid_s, exp_s, nonce, podpis = m.groups()
    user_id, exp = int(uid_s), int(exp_s)
    # Porovnání BAJTŮ (tvar ověřen výše ⇒ čisté ASCII, kódování nemůže selhat).
    if not hmac.compare_digest(podpis.encode("ascii"),
                               _podpis(user_id, exp, nonce).encode("ascii")):
        logger.warning("oura.callback_bad_signature")
        return None
    ted = int(now.timestamp())
    for k, kdy in list(_spotrebovane_podpisy.items()):
        if kdy.timestamp() < ted:
            _spotrebovane_podpisy.pop(k, None)
    if exp < ted or exp > ted + int(_STATE_TTL.total_seconds()) + 60:
        logger.warning("oura.callback_expired_state")
        return None
    if podpis in _spotrebovane_podpisy:
        return None
    while len(_spotrebovane_podpisy) >= _MAX_SPOTREBOVANYCH:
        nejstarsi = min(_spotrebovane_podpisy, key=_spotrebovane_podpisy.__getitem__)
        _spotrebovane_podpisy.pop(nejstarsi, None)
    _spotrebovane_podpisy[podpis] = datetime.fromtimestamp(exp, tz=timezone.utc)
    return user_id


async def _create_state(db: AsyncSession, user_id: int) -> str:
    """Vydej `state`. DB (přežije restart) → jen při selhání podepsaný `state`."""
    try:
        return await oauth_state_service.create_state(
            db, user_id, _OAUTH_PROVIDER, ttl=_STATE_TTL)
    except Exception:
        # Nejčastější důvod: tabulka `oauth_states` ještě neexistuje (migrace
        # 0074 neproběhla). Session je po chybě nepoužitelná → rollback.
        logger.warning("oura.state_db_fallback", exc_info=True)
        try:
            await db.rollback()
        except Exception:
            logger.warning("oura.state_db_rollback_failed", exc_info=True)
        return _create_state_signed(user_id)


async def _pop_state_user_id(db: AsyncSession, state: str) -> int | None:
    """Ověř + jednorázově spotřebuj `state`. ``None`` = callback ODMÍTNOUT.

    Pořadí je DB → podpis: `state` vydaný do DB je v DB, `state` vydaný přes
    fail-safe větev nese vlastní podpis. Ani jedna vrstva nepřijme hodnotu,
    kterou sama nevydala, takže „zkusit obě" bezpečnost nesnižuje.
    """
    try:
        user_id = await oauth_state_service.consume_state(
            db, state, _OAUTH_PROVIDER)
    except Exception:
        logger.warning("oura.state_db_lookup_failed", exc_info=True)
        try:
            await db.rollback()
        except Exception:
            logger.warning("oura.state_db_rollback_failed", exc_info=True)
        user_id = None
    if user_id is not None:
        return user_id
    user_id = _pop_state_user_id_signed(state)
    if user_id is None:
        return None
    if not await _zapis_spotrebu_podpisu_db(db, state, user_id):
        return None
    return user_id


#: ⭐ BE-3 (29. 10. 2026): jednorázovost podepsaného `state` NAPŘÍČ procesy.
#: Spotřebovaný podpis se zapíše do EXISTUJÍCÍ tabulky `oauth_states` (⛔ žádná
#: migrace) pod odděleným ``provider`` ⇒ ``consume_state(..., "oura")`` ho nikdy
#: nepřijme jako platný `state`; unikátní index ``state_hash`` = druhé použití
#: (jiný worker / po restartu) skončí ``IntegrityError`` ⇒ odmítnout. Řádek
#: expiruje s podpisem (úklid v ``create_state``). V DB jen SHA-256.
#: ⚠️ Když DB nejde (typicky chybí tabulka — právě proto vznikl podepsaný
#: `state`), zůstává jen ochrana v paměti procesu (``_spotrebovane_podpisy``).
_SIGNED_USED_PROVIDER = "oura_signed_used"
_SIGNED_USED_PREFIX = "gb-oura-signed-used:v1:"


async def _zapis_spotrebu_podpisu_db(db: AsyncSession, state: str, user_id: int) -> bool:
    """``False`` = podpis už byl spotřebován jinde (DB) ⇒ odmítnout.

    ``True`` = zapsáno, nebo DB nedostupná (pak drží jen paměť procesu).
    """
    from sqlalchemy.exc import IntegrityError

    from models.oauth_state import OAuthState

    m = _SIGNED_STATE_RE.fullmatch(state)
    podpis, exp = m.group(4), int(m.group(2))  # tvar už ověřen v _pop_state_user_id_signed
    try:
        db.add(OAuthState(
            state_hash=oauth_state_service.hash_state(_SIGNED_USED_PREFIX + podpis),
            provider=_SIGNED_USED_PROVIDER,
            user_id=user_id,
            expires_at=datetime.fromtimestamp(exp, tz=timezone.utc),
        ))
        await db.commit()
        return True
    except IntegrityError:
        # Duplicitní otisk = replay z jiného workeru / po restartu
        # (nebo účet mezitím smazán — i pak správně odmítnout).
        logger.warning("oura.callback_signed_state_replay")
        await _bezpecny_rollback(db)
        return False
    except Exception:
        logger.warning("oura.signed_state_db_record_unavailable", exc_info=True)
        await _bezpecny_rollback(db)
        return True


async def _bezpecny_rollback(db: AsyncSession) -> None:
    try:
        await db.rollback()
    except Exception:
        logger.warning("oura.state_db_rollback_failed", exc_info=True)


# ── VV-S7 (28. 10. 2026): Oura NENASTAVENÁ na serveru ⇒ říct proč (DK11) ──
# Bez ``OURA_CLIENT_ID`` + ``OURA_CLIENT_SECRET`` OAuth Oury nejde (stejná
# podmínka jako modul ``oura`` v ``/version-info``). Dřív by `/login` poslal
# uživatele na Ouru s prázdným ``client_id`` a ten by skončil na cizí chybě.
# ⛔ ZÁMĚRNĚ NENÍ na `disconnect` (cestu ven nikdy nezamykej), `status`
# (řekne ``configured: false``) ani na čtení už uložených dat.
R_OURA_NOT_CONFIGURED = "oura_not_configured"
_NOT_CONFIGURED_MSG = (
    "Oura není na tomto serveru nastavená (chybí OURA_CLIENT_ID / "
    "OURA_CLIENT_SECRET). Připojení prstenu teď nejde — správce serveru ji "
    "musí nastavit."
)


def _vyzaduj_konfiguraci() -> None:
    if not oura_auth_service.je_nakonfigurovana():
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={"reason_code": R_OURA_NOT_CONFIGURED,
                    "message": _NOT_CONFIGURED_MSG},
        )


_KONFIGURACE = Depends(_vyzaduj_konfiguraci)


@router.get(
    "/login",
    summary="M284: Redirect to Oura OAuth2 authorization",
    description="Starts OAuth2 flow. Opens Oura consent page in browser.",
    dependencies=[_KONFIGURACE],
)
async def oura_login(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> RedirectResponse:
    rate_limit.oura_oauth_start_user_limit(current_user.id)
    state = await _create_state(db, current_user.id)
    url = oura_auth_service.get_authorize_url(state)
    logger.info("oura.login_redirect", user_id=current_user.id)
    return RedirectResponse(url=url, status_code=status.HTTP_302_FOUND)


@router.post(
    "/login-url",
    summary="M284: Create Oura OAuth2 authorization URL",
    description="Returns an Oura consent URL that can be opened without API auth headers.",
    dependencies=[_KONFIGURACE, _CONSENT_GATE],
)
async def oura_login_url(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    rate_limit.oura_oauth_start_user_limit(current_user.id)
    state = await _create_state(db, current_user.id)
    url = oura_auth_service.get_authorize_url(state)
    logger.info("oura.login_url_created", user_id=current_user.id)
    return {"authorize_url": url}


def _oura_result_html(success: bool, message: str) -> str:
    """AUDIT-FIX 2026-06: hezká návratová stránka místo holého JSON.

    Prohlížeč po souhlasu Oury skončí na /callback — uživateli ukážeme
    přívětivou stránku „vraťte se do aplikace" místo syrového JSONu.
    """
    icon = "✅" if success else "⚠️"
    title = "Oura připojena" if success else "Připojení se nezdařilo"
    accent = "#C77D43" if success else "#D9534F"
    # Pozn.: NE f-string — CSS používá { } a escapování by bylo křehké.
    # Placeholdery se nahradí přes .replace().
    template = """<!DOCTYPE html>
<html lang="cs"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>GlucoBite - Oura</title>
<style>
  html,body{margin:0;height:100%;background:#171210;color:#F5E6C8;
    font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif;}
  .wrap{display:flex;align-items:center;justify-content:center;height:100%;padding:24px;box-sizing:border-box;}
  .card{max-width:380px;width:100%;background:#211915;border:1px solid #3A2C22;
    border-radius:20px;padding:32px 26px;text-align:center;}
  .icon{font-size:54px;line-height:1;margin-bottom:14px;}
  h1{font-size:21px;margin:0 0 8px;color:__ACCENT__;}
  p{font-size:15px;line-height:1.5;color:#C9A97A;margin:0 0 22px;}
  .hint{font-size:13px;color:#8a7a66;}
</style></head>
<body><div class="wrap"><div class="card">
  <div class="icon">__ICON__</div>
  <h1>__TITLE__</h1>
  <p>__MSG__</p>
  <p class="hint">Tuto záložku můžete zavřít a vrátit se do aplikace GlucoBite.</p>
</div></div></body></html>"""
    return (
        template.replace("__ACCENT__", accent)
        .replace("__ICON__", icon)
        .replace("__TITLE__", title)
        .replace("__MSG__", message)
    )


@router.get(
    "/callback",
    summary="M284: OAuth2 callback — exchange code for tokens",
    response_class=HTMLResponse,
    # ⭐ 17. 11. 2026: callback běží BEZ přihlášení ⇒ volný strop na IP.
    dependencies=[Depends(rate_limit.oura_callback_rate_limit)],
)
async def oura_callback(
    code: str,
    state: str = "",
    db: AsyncSession = Depends(get_db),
) -> HTMLResponse:
    # VV-S7: bez konfigurace ⛔ nespotřebovat `state`, jen říct proč (DK11).
    if not oura_auth_service.je_nakonfigurovana():
        logger.warning("oura.callback_not_configured")
        return HTMLResponse(
            _oura_result_html(False, _NOT_CONFIGURED_MSG),
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        )
    # Validate state (CSRF + jediný nosič identity — callback jde bez přihlášení)
    user_id = await _pop_state_user_id(db, state)
    if user_id is None:
        # E2: do logu se NEVYPISUJE ani prefix `state` (je to tajemství
        # rozdělaného flow); pro korelaci stačí, že událost nastala.
        logger.warning("oura.callback_no_state")
        return HTMLResponse(
            _oura_result_html(
                False,
                "Odkaz pro přihlášení je neplatný nebo vypršel (platí 10 minut). "
                "Zkuste připojení v aplikaci znovu.",
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )

    try:
        await oura_auth_service.exchange_code(db, user_id, code)
        logger.info("oura.callback_success", user_id=user_id)
        return HTMLResponse(
            _oura_result_html(
                True,
                "Prsten Oura je úspěšně propojený s GlucoBite. "
                "Data se začnou synchronizovat.",
            )
        )
    except Exception as e:
        logger.error("oura.callback_error", error=str(e))
        return HTMLResponse(
            _oura_result_html(
                False,
                "Při výměně přihlašovacího kódu nastala chyba. Zkuste to prosím znovu.",
            ),
            status_code=status.HTTP_400_BAD_REQUEST,
        )


@router.get(
    "/status",
    summary="M284: Check Oura connection status",
)
async def oura_status(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    result = await db.execute(
        select(OuraToken).where(OuraToken.user_id == current_user.id)
    )
    token = result.scalar()
    # VV-S7: aditivní pole (starší APK ignoruje) — je Oura na serveru nastavená?
    configured = oura_auth_service.je_nakonfigurovana()
    extra = {"configured": configured}
    if not configured:
        extra["reason_code"] = R_OURA_NOT_CONFIGURED
    if not token:
        return {"connected": False, **extra}
    # OURA-SPO2-FIX 2026-07: vystav, zda je SpO2 scope skutecne udeleny, aby to
    # mobil mohl ukazat a vyzvat k re-authorizaci. Oura vraci UDELENE scopes s
    # prefixem `extapi:` (napr. "extapi:daily extapi:heartrate extapi:personal
    # extapi:spo2"), proto hledame podretezec "spo2" — matchne `extapi:spo2`
    # i pripadny holy `spo2`.
    scopes_str = token.scopes or ""
    granted_scopes = scopes_str.split()
    spo2_authorized = any("spo2" in s.lower() for s in granted_scopes)
    # ⭐ 2026-09-04: „connected" doteď znamenalo jen „v DB je řádek s tokenem" —
    # takže i u prokazatelně MRTVÉHO tokenu (refresh selhal, a refresh token je
    # u Oury jednorázový) svítilo „✅ Připojeno" a uživatel neměl šanci se to
    # dozvědět. Přidáváme JISTÝ stav místo dohadu:
    #   needs_reconnect=True → jediná náprava je „Odpojit → Připojit Oura Ring".
    # ⛔ `connected` schválně NEPŘEKLÁPÍME na False: znamená „integrace je
    # nastavená" a stávající APK na něm staví celou dlaždici (sync/odpojit,
    # polling po návratu z OAuth). Nové pole je aditivní — starší APK ho jen
    # ignoruje a pravdu mu zatím řekne `action_hint="reconnect_oura"` z
    # /statistics/source-freshness. Text dlaždice = úkol pro příští APK.
    # ⚠️ Tady NIKDY neposílat access/refresh token ani jeho část — endpoint je
    # čistě diagnostický (jen platnost, scopes, časy).
    reconnect = oura_auth_service.needs_reconnect(token)
    return {
        "connected": True,
        "expires_at": token.expires_at.isoformat(),
        "scopes": token.scopes,
        "granted_scopes": granted_scopes,
        "spo2_authorized": spo2_authorized,
        "updated_at": token.updated_at.isoformat(),
        "needs_reconnect": reconnect,
        # ok = platí / brzy se obnoví · needs_reconnect = jistě mrtvé spojení
        "connection_state": "needs_reconnect" if reconnect else "ok",
        **extra,
    }


@router.post(
    "/disconnect",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="M284: Remove Oura tokens",
)
async def oura_disconnect(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> None:
    await oura_auth_service.disconnect(db, current_user.id)


@router.post(
    "/sync",
    summary="M285: Sync Oura data (last 3 days)",
    dependencies=[_CONSENT_GATE],
)
async def oura_sync(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    # VV-S7: kontrola v těle (⛔ ne v ``dependencies`` — `/sync-if-stale` má
    # mít stejný zámek jako `/sync` a ten na pozadí ⛔ nesmí vracet 503).
    _vyzaduj_konfiguraci()
    return await sync_oura_data(db, current_user.id, days_back=3, force=True)


#: ⭐ U12 / R5 B: `/sync-if-stale` nevolá Ouru, když poslední doběhlý sync
#: (automat i ruční) je mladší než tohle. Zároveň přirozená brzda volání.
SYNC_IF_STALE_FRESH_SEC = 20 * 60
#: Okno dat pro sync při otevření appky (= rychlý tik serverové smyčky).
SYNC_IF_STALE_DAYS_BACK = 2


@router.post(
    "/sync-if-stale",
    summary="U12: Sync Oura jen když jsou data starší než 20 min (otevření appky)",
    description=(
        "Mobil volá při otevření / návratu do aplikace (bez těla). "
        "Oura nepřipojena ⇒ {status: not_connected}. Poslední doběhlý sync "
        "< 20 min ⇒ {status: fresh, last_sync_at} bez volání Oury. Jinak "
        "sync 2 dní (force) a stejný JSON jako /oura/sync. Chyba ⇒ 200 "
        "{status: error, reason}, nikdy 500."
    ),
    dependencies=[_CONSENT_GATE],
)
async def oura_sync_if_stale(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    # ⛔ Nikdy 500: appka to volá na pozadí při každém návratu, chyba tu
    # nesmí nic shodit — vrátí se důvod (DK11) a appka jede dál.
    try:
        from services import oura_sync_service as _oss

        has_token = (await db.execute(
            select(OuraToken.id).where(OuraToken.user_id == current_user.id)
        )).scalar() is not None
        if not has_token:
            return {"status": "not_connected"}
        # VV-S7: token je, ale server Ouru nemá nastavenou ⇒ ⛔ volat Ouru
        # nejde; ⛔ nikdy 500/503 na pozadí — stávající tvar chyby + důvod (DK11).
        if not oura_auth_service.je_nakonfigurovana():
            return {"status": "error", "reason": R_OURA_NOT_CONFIGURED}
        # „Doběhlý" = completed i partial (data se zapsala); chyba tokenu ani
        # výjimka čas nenastaví ⇒ další otevření appky to zkusí znovu.
        last = _oss._last_sync_ts.get(current_user.id)
        now = datetime.now(timezone.utc)
        if last is not None and (now - last).total_seconds() < SYNC_IF_STALE_FRESH_SEC:
            return {"status": "fresh", "last_sync_at": last.isoformat()}
        return await sync_oura_data(
            db, current_user.id, days_back=SYNC_IF_STALE_DAYS_BACK, force=True,
        )
    except Exception as exc:  # noqa: BLE001 — viz výše
        logger.warning("oura.sync_if_stale_failed", user_id=current_user.id,
                       error=type(exc).__name__)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return {"status": "error", "reason": type(exc).__name__}


@router.post(
    "/sync/full",
    summary="M285: Full Oura backfill (last 90 days)",
    dependencies=[_CONSENT_GATE],
)
async def oura_sync_full(
    days: int = 90,
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    _vyzaduj_konfiguraci()  # VV-S7
    return await sync_oura_data(db, current_user.id, days_back=min(days, 365), force=True)


@router.get(
    "/latest",
    summary="M287: Latest Oura data (for dashboard badge)",
)
async def oura_latest(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    # Latest sleep
    sleep_r = await db.execute(
        select(OuraDailySleep)
        .where(OuraDailySleep.user_id == current_user.id)
        .order_by(OuraDailySleep.date.desc())
        .limit(1)
    )
    sleep = sleep_r.scalar()
    # Latest readiness
    rd_r = await db.execute(
        select(OuraDailyReadiness)
        .where(OuraDailyReadiness.user_id == current_user.id)
        .order_by(OuraDailyReadiness.date.desc())
        .limit(1)
    )
    rd = rd_r.scalar()
    if not sleep and not rd:
        return {"available": False}
    return {
        "available": True,
        "readiness_score": rd.score if rd else None,
        "sleep_score": sleep.score if sleep else None,
        "temperature_deviation": round(sleep.temperature_deviation, 2) if sleep and sleep.temperature_deviation is not None else None,
        "average_hrv": round(sleep.average_hrv, 1) if sleep and sleep.average_hrv else None,
        "last_date": (sleep.date if sleep else rd.date).isoformat() if (sleep or rd) else None,
    }


# ── M298: Sick Day Detection ─────────────────────────────────────
@router.get(
    "/sick-day-check",
    summary="M298: Detect illness/strain from Oura nocturnal biometrics",
)
async def oura_sick_day_check(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    """
    Checks latest Oura data for signs of illness/inflammation.
    Returns {"detected": false} if everything is normal or insufficient data.
    Returns full indicators dict if strain detected.
    INFORMATIONAL ONLY — does not change any doses.
    """
    from services.sick_day_service import check_sick_day_indicators
    result = await check_sick_day_indicators(db, current_user.id)
    if result is None:
        return {"detected": False}
    return result


# ── M299: Morning Metabolic Strain Score ──────────────────────────
@router.get(
    "/morning-strain",
    summary="M299: Morning Metabolic Strain Score (0-100)",
)
async def oura_morning_strain(
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> dict:
    """
    Composite score predicting probability of worse glycemic control today.
    Based on Oura nocturnal biometrics: temperature, HRV, sleep, RHR, readiness.
    Returns {"available": false, "reason": ...} if insufficient data.

    INT10 (V4-H 2026-09-26): ``reason`` je aditivní klíč (starší APK ho
    ignoruje): ``no_recent_night`` (poslední noc starší než včera, přibude
    ``last_date``) nebo ``insufficient_data`` (málo nocí / chybí HRV baseline).

    O110 → C (V4-20 2026-09-26): ``too_many_unknown_components`` — poslední
    noc je čerstvá, ale chybí víc než jedna složka (přibude ``date``
    a ``unknown_components``); skóre se ⛔ neposílá. Výsledek služby se
    předává beze změny.
    """
    from services.morning_strain_service import calculate_morning_strain
    result = await calculate_morning_strain(db, current_user.id)
    if result is None:
        return {"available": False, "reason": "insufficient_data"}
    return result
