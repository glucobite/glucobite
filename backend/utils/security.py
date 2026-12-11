import asyncio
import hashlib
import secrets
import weakref
from datetime import datetime, timedelta, timezone

from jose import jwt
from passlib.context import CryptContext

from config import settings

# bcrypt rounds=12: ~300ms/hash — good security/UX balance (multi-user OK, K0 severka)
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto", bcrypt__rounds=12)


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


# ── AUD8-030 (2026-07-31, P2): bcrypt MIMO event loop ────────────────────────
# bcrypt(rounds=12) je ~300 ms čistého CPU. Volaný přímo z async handleru
# (login / change-password / registrace / reset hesla) zablokuje JEDINÝ worker →
# po tu dobu neprojde ŽÁDNÝ jiný request, ani CGM zápis nebo alarm. Deset
# souběžných loginů = ~3 s zamrzlá aplikace.
#
# Řešení: hash/verify jede v thread poolu (``asyncio.to_thread``) s BOUNDED
# souběhem. Semafor je nutný — bez něj by burst loginů zabral všechna vlákna
# default executoru (a ten sdílí zbytek aplikace, např. Alembic při startu nebo
# render reportu), takže by se blokování jen přesunulo o patro níž.
#
# Hashovací parametry se NEMĚNÍ (rounds=12, stejný CryptContext) — mění se JEN
# místo, kde se počítají. Rate limity zůstávají v routerech beze změny: pořadí
# je `rate_limit dependency → handler → tohle`, takže omezení se uplatní DŘÍV,
# než se sem vůbec dostane (semafor NENÍ náhrada rate limitu, jen ochrana
# vláken). Fronta na semaforu je proto shora omezená rate limitem.
_BCRYPT_MAX_CONCURRENCY = 4
# Per-loop, aby semafor NIKDY nezůstal navázaný na mrtvý event loop (aplikace má
# jeden, ale testy/skripty si loop dělají vlastní). WeakKey → po zániku loopu
# záznam sám zmizí.
_bcrypt_semaphores: "weakref.WeakKeyDictionary" = weakref.WeakKeyDictionary()


def _get_bcrypt_semaphore() -> asyncio.Semaphore:
    """Semafor pro AKTUÁLNÍ event loop (lazy — nikdy se nevyrábí při importu)."""
    loop = asyncio.get_running_loop()
    sem = _bcrypt_semaphores.get(loop)
    if sem is None:
        sem = asyncio.Semaphore(_BCRYPT_MAX_CONCURRENCY)
        _bcrypt_semaphores[loop] = sem
    return sem


async def hash_password_async(password: str) -> str:
    """``hash_password`` bez blokování event loopu (viz komentář výše)."""
    async with _get_bcrypt_semaphore():
        return await asyncio.to_thread(hash_password, password)


async def verify_password_async(plain: str, hashed: str) -> bool:
    """``verify_password`` bez blokování event loopu (viz komentář výše)."""
    async with _get_bcrypt_semaphore():
        return await asyncio.to_thread(verify_password, plain, hashed)


def create_access_token(
    subject: str,
    secret_key: str,
    algorithm: str = "HS256",
    expires_minutes: int = 60,
    expires_delta: timedelta | None = None,
    extra_claims: dict | None = None,
) -> str:
    """Create a signed JWT access token. subject = str(user_id).
    M143: Added expires_delta for device tokens (e.g. 30 days).
    """
    if expires_delta:
        expire = datetime.now(timezone.utc) + expires_delta
    else:
        expire = datetime.now(timezone.utc) + timedelta(minutes=expires_minutes)
    payload = {"sub": subject, "exp": expire, "type": "access"}
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, secret_key, algorithm=algorithm)


def verify_access_token(token: str, secret_key: str, algorithm: str = "HS256") -> dict:
    """
    Decode and verify JWT. Raises jose.JWTError on invalid or expired token.
    Returns the full payload dict.
    """
    return jwt.decode(token, secret_key, algorithms=[algorithm])


def generate_refresh_token() -> str:
    """Cryptographically secure random refresh token (stored in DB + HttpOnly cookie)."""
    return secrets.token_urlsafe(64)


def hash_token(token: str) -> str:
    """AUDIT-FIX 2026-07 (B2): jednosmerny otisk tokenu pro ulozeni v DB.

    Refresh i password-reset tokeny se do DB ukladaji POUZE jako
    sha256(token + PEPPER), NIKDY jako plaintext bearer secret. PEPPER je
    server-side secret (jwt_secret_key), takze samotny leak DB (nebo read-only
    pristup) UZ NESTACI k prevzeti session / resetu hesla — utocnik nezna pepper
    a z otisku token nedopocita. Klient dostane plaintext jen jednou; pri
    validaci hashujeme prichozi token a porovnavame otisky. Deterministicke =
    lze porovnavat i pouzit unique index na sloupci (64 hex znaku)."""
    return hashlib.sha256((token + settings.jwt_secret_key).encode()).hexdigest()
