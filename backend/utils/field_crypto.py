"""D-02: app-vrstvé Fernet šifrování citlivých NEagregovaných blobů *at-rest*.

Dvouvrstvý model at-rest šifrování (viz docs/DESIGN-D02-encryption.md):

  * **App-vrstva (TENTO modul)** — šifruje jen NEagregované „bloby", které
    server nikdy nemusí filtrovat/agregovat v SQL: fotky jídel,
    ``app_event_log.payload``, ``report_snapshots.metrics``,
    ``notification_log.extra`` (a do budoucna labs dokumenty/hodnoty). Data
    jdou do DB/na disk už zašifrovaná; klíč drží jen aplikace.
  * **Disk-vrstva (provoz, NE tento kód)** — objemová *dotazovaná* data
    (glucose_readings, insulin_doses, meal_events, IOB, cíle v profilu…) se
    app-vrstvou NEšifrují, protože je server musí agregovat v SQL. Ta pokrývá
    šifrování disku/volume Postgresu (LUKS/dm-crypt).

Přechodné (transitional) čtení: staré, ještě NEšifrované řádky/soubory se čtou
dál správně — dešifrovací funkce poznají „vypadá to jako šifrované?" a když ne,
vrátí hodnotu beze změny (legacy plaintext). Migrace ani big-bang přepis NENÍ
potřeba; nové zápisy jdou šifrovaně, staré dohnat volitelným idempotentním
skriptem ``scripts/encrypt_existing_blobs.py``.

Klíč: ``settings.data_encryption_key`` = ``DATA_ENCRYPTION_KEY`` (doporučeno mít
SEPARÁTNÍ od creds) s fallbackem na ``cred_encryption_key`` (aby feature běžela
i bez nové env proměnné). Stejný Fernet vzor jako Oura/Garmin/Dexcom creds.

Zásady chování při chybě/chybějícím klíči:
  * **encrypt** = fail-fast → vyhodí ``FieldCryptoError`` (radši selhat než
    tiše uložit citlivá data v plaintextu v domnění, že jsou šifrovaná).
    Volající (batch insert / upload / snapshot) chybu ošetří lokálně.
  * **decrypt** = legacy fallback → při chybě zaloguje a vrátí vstup beze
    změny (nikdy nezhodí čtení).
"""
from __future__ import annotations

import json
from typing import Any, Optional

from cryptography.fernet import Fernet, InvalidToken

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

# Stabilní prefix Fernet tokenu (base64url z verze 0x80 + timestamp) — každý
# Fernet token dneška začíná "gAAAAA". Slouží k detekci „už zašifrováno?".
_FERNET_PREFIX = "gAAAAA"
# Klíč JSONB obálky šifrovaného objektu — validní JSON pro JSONB sloupec.
_ENC_KEY = "_enc"


class FieldCryptoError(RuntimeError):
    """Šifrování/klíč selhalo. Používá se pro fail-fast u encrypt cest."""


def _fernet() -> Fernet:
    """Fernet z ``settings.data_encryption_key`` (fallback na cred klíč).
    Když klíč chybí → fail-closed (FieldCryptoError)."""
    key = settings.data_encryption_key
    if not key:
        raise FieldCryptoError(
            "DATA_ENCRYPTION_KEY (ani fallback CREDENTIALS_ENCRYPTION_KEY / "
            "legacy GARMIN_ENCRYPTION_KEY) není nastaven — citlivá data nelze "
            "šifrovat at-rest (fail-closed)."
        )
    return Fernet(key.encode() if isinstance(key, str) else key)


# ── detekce „už zašifrováno?" (public — používá i backfill skript) ───────────
def looks_like_token(value: Any) -> bool:
    """True, když ``value`` vypadá jako Fernet token string ("gAAAAA…")."""
    return isinstance(value, str) and value.startswith(_FERNET_PREFIX)


def is_encrypted_json(value: Any) -> bool:
    """True jen pro naši JSONB obálku ``{"_enc": "<token>"}`` (přesně 1 klíč)."""
    return (
        isinstance(value, dict)
        and len(value) == 1
        and looks_like_token(value.get(_ENC_KEY))
    )


def is_encrypted_bytes(b: Any) -> bool:
    """True, když bytes začínají Fernet prefixem (soubor je zašifrovaný)."""
    if not isinstance(b, (bytes, bytearray, memoryview)):
        return False
    return bytes(b[:6]) == _FERNET_PREFIX.encode("ascii")


# ── strings ──────────────────────────────────────────────────────────────────
def encrypt_str(plaintext: Optional[str]) -> Optional[str]:
    """Fernet-zašifruje string → token "gAAAAA…". ``None`` projde beze změny.
    Fail-fast: chybějící klíč → FieldCryptoError."""
    if plaintext is None:
        return None
    return _fernet().encrypt(str(plaintext).encode("utf-8")).decode("ascii")


def decrypt_str(value: Any) -> Any:
    """Přechodné čtení: když ``value`` vypadá jako Fernet token, dešifruj; jinak
    vrať beze změny (LEGACY plaintext / None). Čtení nikdy nezhodí."""
    if not looks_like_token(value):
        return value  # legacy plaintext / None / nešifrovatelné
    try:
        return _fernet().decrypt(value.encode("ascii")).decode("utf-8")
    except (InvalidToken, FieldCryptoError, ValueError, TypeError) as exc:
        logger.error("field_crypto.decrypt_str_failed", error=type(exc).__name__)
        return value  # bezpečný fallback — nezablokovat čtení


# ── JSON / dict (pro JSONB sloupce) ──────────────────────────────────────────
def encrypt_json(obj: Any) -> Optional[dict]:
    """Zašifruje JSON-serializovatelný objekt do JSONB obálky
    ``{"_enc": "<fernet token JSON stringu>"}`` (validní JSON pro JSONB).
    ``None`` projde beze změny (nullable sloupce). Fail-fast u chybějícího klíče.
    """
    if obj is None:
        return None
    raw = json.dumps(obj, ensure_ascii=False, separators=(",", ":"), default=str)
    return {_ENC_KEY: encrypt_str(raw)}


def decrypt_json(value: Any) -> Any:
    """Přechodné čtení JSONB: ``{"_enc": token}`` → dešifruj + ``json.loads``;
    jinak vrať ``value`` beze změny (legacy plaintext JSON / None / skalár).
    Čtení nikdy nezhodí (při chybě zaloguje a vrátí vstup)."""
    if not is_encrypted_json(value):
        return value  # legacy plaintext / None / skalár / cizí dict
    try:
        raw = _fernet().decrypt(value[_ENC_KEY].encode("ascii")).decode("utf-8")
        return json.loads(raw)
    except (InvalidToken, FieldCryptoError, ValueError, TypeError) as exc:
        logger.error("field_crypto.decrypt_json_failed", error=type(exc).__name__)
        return value  # bezpečný fallback


# ── bytes (pro soubory — fotky jídel, budoucí labs dokumenty) ────────────────
def encrypt_bytes(b: Optional[bytes]) -> Optional[bytes]:
    """Fernet-zašifruje bytes (obsah souboru). ``None`` projde beze změny.
    Fail-fast u chybějícího klíče. Výstup je base64url token (začíná "gAAAAA")."""
    if b is None:
        return None
    return _fernet().encrypt(bytes(b))


def decrypt_bytes(b: Optional[bytes]) -> Optional[bytes]:
    """Přechodné čtení souboru: dešifruj; při ``InvalidToken`` (= legacy
    NEšifrovaný soubor) vrať původní bytes. Čtení nikdy nezhodí."""
    if b is None:
        return None
    try:
        return _fernet().decrypt(bytes(b))
    except (InvalidToken, FieldCryptoError, ValueError, TypeError) as exc:
        logger.warning("field_crypto.decrypt_bytes_failed", error=type(exc).__name__)
        return bytes(b)  # legacy plaintext soubor (nebo nedešifrovatelné)
