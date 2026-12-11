"""M284d: Oura Ring OAuth2 token management.

get_valid_token() — returns valid access token, auto-refreshes if expired.
exchange_code() — exchanges authorization code for tokens.

Ref: docs/phase4/OURA-RING-INTEGRATION.md
"""
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
from cryptography.fernet import Fernet, InvalidToken
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.oura_token import OuraToken
from utils.logging import get_logger

logger = get_logger(__name__)

OURA_TOKEN_URL = "https://api.ouraring.com/oauth/token"
OURA_AUTHORIZE_URL = "https://cloud.ouraring.com/oauth/authorize"

# ⭐ 2026-09-04: rezerva po vypršení access tokenu, po které je spojení
# považováno za MRTVÉ (a jediná náprava je „Odpojit → Připojit").
#
# PROČ TO JDE TVRDIT JISTĚ: Oura refresh token je podle oficiální dokumentace
# JEDNORÁZOVÝ („The refresh token is single-use … invalidated after being
# used"). Když Oura refresh přijme (starý refresh token tím spálí) a my nový
# nezapíšeme (výpadek DB / restart / výjimka v commitu), je token mrtvý NAVŽDY
# — žádný další pokus už neuspěje. Úspěšný refresh naopak `expires_at` posune
# (viz get_valid_token), takže „prošlé o víc než rezervu" znamená, že se
# refresh za celý jeden cyklus polleru (6 h, tasks/wearables_sync.py) nepovedl.
# ⇒ Rada „otevři appku Oura" je v tomhle stavu ŠPATNĚ; správně je „připoj znovu".
TOKEN_DEAD_GRACE = timedelta(hours=6)


def _as_utc(dt: datetime | None) -> datetime | None:
    """Naivní datetime (SQLite/některé driver cesty) ber jako UTC — ať se
    nikdy neporovná aware s naive (TypeError v diagnostice = pád endpointu)."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def needs_reconnect(token: "OuraToken | None",
                    now: datetime | None = None) -> bool:
    """JISTÝ stav „odpoj a připoj znovu" — token existuje, ale jeho platnost
    vypršela o víc než :data:`TOKEN_DEAD_GRACE`, takže obnova prokazatelně
    selhává. ⛔ Žádný token / platný token → False (o tom nic netvrdíme)."""
    if token is None or token.expires_at is None:
        return False
    _now = now or datetime.now(timezone.utc)
    return _as_utc(token.expires_at) < _now - TOKEN_DEAD_GRACE


# === AUDIT-FIX 2026-07 (B3): Fernet sifrovani Oura tokenu at-rest ===========
# Stejny app-wide cred klic jako Garmin/Dexcom (settings.cred_encryption_key).
# access_token i refresh_token se sifruji pred ulozenim do DB a desifruji az
# tesne pred pouzitim (volani Oura API / vraceni Bearer tokenu volajicimu).
def _fernet() -> Fernet:
    key = settings.cred_encryption_key
    if not key:
        raise ValueError(
            "CREDENTIALS_ENCRYPTION_KEY (ani legacy GARMIN_ENCRYPTION_KEY) neni "
            "nastaven — Oura tokeny nelze sifrovat at-rest (fail-closed)."
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


def _encrypt(plain: str) -> str:
    """Fernet-zasifruje token string pred ulozenim do DB."""
    return _fernet().encrypt(plain.encode()).decode()


def _decrypt(enc: str) -> str:
    """Fernet-desifruje ulozeny token; volat jen tesne pred pouzitim."""
    try:
        return _fernet().decrypt(enc.encode()).decode()
    except InvalidToken as e:
        logger.error("oura.token.decrypt_failed")
        raise ValueError("Failed to decrypt Oura token") from e


def je_nakonfigurovana() -> bool:
    """VV-S7 (28. 10. 2026): je Oura na tomhle serveru nastavená?

    ⭐ Stejná podmínka jako modul ``oura`` v ``/version-info``
    (``routers/version_info.py``): bez ``OURA_CLIENT_ID`` i ``OURA_CLIENT_SECRET``
    OAuth Oury nejde ⇒ router vrací ``oura_not_configured`` (DK11 — říct proč)."""
    return bool(settings.oura_client_id and settings.oura_client_secret)


def get_authorize_url(state: str) -> str:
    """Build Oura OAuth2 authorization URL."""
    # OURA-SPO2-FIX 2026-07: spravny nazev SpO2 scope je `spo2`, NE `spo2Daily`.
    # Oficialni Oura docs (https://cloud.ouraring.com/docs/authentication) uvadeji
    # 8 scopu: email, personal, daily, heartrate, workout, tag, session, spo2.
    # V dokumentaci je radek "`spo2`Daily SpO2 Average recorded during sleep" bez
    # mezery mezi kodem scope (`spo2`) a popisem ("Daily ...") -> puvodne omylem
    # slepeno na `spo2Daily`. Oura neznamy scope TISE zahodi (proto se SpO2 nikdy
    # neudelil), zatimco daily/heartrate/personal se udelovaly spravne.
    # Pozn.: pri REQUESTU se scopes uvadeji bez prefixu; Oura je vraci s prefixem
    # `extapi:` (napr. "extapi:daily extapi:heartrate extapi:personal extapi:spo2").
    params = {
        "client_id": settings.oura_client_id,
        "redirect_uri": settings.oura_redirect_uri,
        "response_type": "code",
        "scope": "daily heartrate spo2 personal",
        "state": state,
    }
    qs = urlencode(params)
    return f"{OURA_AUTHORIZE_URL}?{qs}"


async def exchange_code(db: AsyncSession, user_id: int, code: str) -> OuraToken:
    """Exchange authorization code for access + refresh tokens."""
    async with httpx.AsyncClient(timeout=15.0) as client:
        response = await client.post(OURA_TOKEN_URL, data={
            "grant_type": "authorization_code",
            "code": code,
            "client_id": settings.oura_client_id,
            "client_secret": settings.oura_client_secret,
            "redirect_uri": settings.oura_redirect_uri,
        })
    response.raise_for_status()
    data = response.json()

    now = datetime.now(timezone.utc)
    expires_at = now + timedelta(seconds=data.get("expires_in", 86400))

    # Upsert: one token per user
    result = await db.execute(
        select(OuraToken).where(OuraToken.user_id == user_id)
    )
    token = result.scalar()

    # AUDIT-FIX 2026-07 (B3): access i refresh token sifrujeme pred ulozenim.
    enc_access = _encrypt(data["access_token"])
    new_refresh = data.get("refresh_token")
    if token:
        token.access_token = enc_access
        # Oura nemusi vzdy vratit novy refresh token — pak nechame stary
        # (uz zasifrovany) beze zmeny.
        if new_refresh:
            token.refresh_token = _encrypt(new_refresh)
        token.expires_at = expires_at
        token.scopes = data.get("scope", "")
        token.updated_at = now
        # 🔴 AUD-07/2 dodelavka (15. 9. 2026): CESTA ZPATKY.
        # ⭐ Kdo se znovu proklika OAuth u Oury, tim RIKA „chci to zpatky" —
        # takze vypinac z odvolani souhlasu se tady MUSI vratit na True.
        # ⛔ Bez tohohle by reconnect tise nic neudelal a clovek by videl
        # „pripojeno", zatimco by se nesbiralo. ⭐⭐ Cestu VEN nikdy nezamykej
        # — a cestu ZPATKY taky ne.
        token.is_active = True
    else:
        token = OuraToken(
            user_id=user_id,
            access_token=enc_access,
            refresh_token=_encrypt(new_refresh or ""),
            expires_at=expires_at,
            scopes=data.get("scope", ""),
        )
        db.add(token)

    await db.commit()
    await db.refresh(token)
    logger.info("oura.token_exchanged", user_id=user_id)
    return token


async def get_valid_token(db: AsyncSession, user_id: int) -> str | None:
    """Return valid access token. Auto-refresh if expired. None if unavailable."""
    result = await db.execute(
        select(OuraToken).where(OuraToken.user_id == user_id)
    )
    token = result.scalar()
    if not token:
        return None

    # 🔴 AUD-07/2 dodelavka (15. 9. 2026, migrace 0083) — JEDINA brana sberu.
    #
    # ⚠️ Do 15. 9. Oura ZADNY vypinac nemela: odvolani souhlasu
    # `third_party_integrations` odpojilo Dexcom a Libre, ⛔ ale Oura Ring
    # sbirala spanek, tep a SpO2 dal. ⭐ Tudy prochazi KAZDE volani Oura API
    # (uloha i rucni sync), takze staci jedno misto.
    #
    # ⭐ Vraci se None = „nepripojeno" — tvar, ktery volajici uz umi
    # (`sync_oura_data` se korektne ukonci). ⛔ ZADNA vyjimka: uloha
    # `wearables_sync` bezi i pro ostatni uzivatele a ⛔ nesmi spadnout.
    if not token.is_active:
        logger.info("oura.sber_zastaven_odvolanim_souhlasu", user_id=user_id)
        return None

    now = datetime.now(timezone.utc)

    # Still valid (with 5 min buffer)
    if token.expires_at > now + timedelta(minutes=5):
        # AUDIT-FIX 2026-07 (B3): v DB je token sifrovany -> desifrujeme az tady.
        return _decrypt(token.access_token)

    # Need refresh
    try:
        # AUDIT-FIX 2026-07 (B3): refresh token desifrujeme tesne pred odeslanim.
        refresh_plain = _decrypt(token.refresh_token)
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.post(OURA_TOKEN_URL, data={
                "grant_type": "refresh_token",
                "refresh_token": refresh_plain,
                "client_id": settings.oura_client_id,
                "client_secret": settings.oura_client_secret,
            })

        if response.status_code == 200:
            data = response.json()
            new_access = data["access_token"]
            # AUDIT-FIX 2026-07 (B3): nove tokeny zase sifrujeme pred ulozenim.
            token.access_token = _encrypt(new_access)
            new_refresh = data.get("refresh_token")
            if new_refresh:
                token.refresh_token = _encrypt(new_refresh)
            token.expires_at = now + timedelta(seconds=data.get("expires_in", 86400))
            token.updated_at = now
            await db.commit()
            logger.info("oura.token_refreshed", user_id=user_id)
            return new_access
        else:
            logger.warning(
                "oura.token_refresh_failed",
                user_id=user_id, status=response.status_code,
                body=response.text[:200],
            )
            return None
    except Exception as e:
        logger.error("oura.token_refresh_error", user_id=user_id, error=str(e))
        return None


async def disconnect(db: AsyncSession, user_id: int) -> None:
    """Remove Oura tokens for user."""
    result = await db.execute(
        select(OuraToken).where(OuraToken.user_id == user_id)
    )
    token = result.scalar()
    if token:
        await db.delete(token)
        await db.commit()
        logger.info("oura.disconnected", user_id=user_id)
