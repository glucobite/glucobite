"""F9: identita dárce — ``donor_id``, tajný HMAC klíč, posun kalendáře, odvolací kód.

⭐ Generuje se JEDNOU na identitu (⛔ nikdy znovu pro tutéž identitu) —
nový klíč by u příjemce rozbil deduplikaci (``event_uid``).
🔴 R9: ``decrypt_json`` při chybě TIŠE vrací šifrovaný vstup ⇒ tady se ověřuje,
že výsledek nemá ``_enc`` a má všechny klíče; jinak ``identity_secret_unreadable``
a STOP (⛔ tiše vygenerovat nový klíč).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.donation import IDENTITY_ACTIVE, IDENTITY_REVOKED, DonationIdentity
from utils.field_crypto import decrypt_json, encrypt_json

ODVOLANI_PREFIX = "gb-revoke-v1:"


@dataclass(frozen=True)
class Tajemstvi:
    hmac_key: bytes
    shift_days: int
    revocation_code: str


class TajemstviNecitelne(Exception):
    """Tajemství identity nejde přečíst ⇒ ``identity_secret_unreadable``."""


def vygeneruj_posun() -> int:
    """``-7 × k``, ``k ∈ [52, 520]`` ⇒ 1–10 let zpět, násobek 7 (den v týdnu)."""
    return -7 * (secrets.randbelow(469) + 52)


def vygeneruj_odvolaci_kod() -> str:
    """20 náhodných bajtů (160 b) base32 bez ``=``, po 4 znacích spojené ``-``."""
    raw = base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")
    return "-".join(raw[i:i + 4] for i in range(0, len(raw), 4))


def dukaz_odvolani(code: str) -> str:
    """``sha256:`` + SHA-256(``gb-revoke-v1:`` + kód) — = ``withdrawal_proof``."""
    return "sha256:" + hashlib.sha256((ODVOLANI_PREFIX + code).encode("utf-8")).hexdigest()


def event_uid(hmac_key: bytes, tabulka: str, zdroj_id) -> str:
    """Stabilní pseudonymní ID řádku: HMAC-SHA256(klíč, ``tabulka:id``)[:32 hex]."""
    return hmac.new(hmac_key, f"{tabulka}:{zdroj_id}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:32]


def nove_tajemstvi() -> Tajemstvi:
    return Tajemstvi(secrets.token_bytes(32), vygeneruj_posun(), vygeneruj_odvolaci_kod())


def zasifruj(t: Tajemstvi) -> dict:
    return encrypt_json({
        "hmac_key": base64.b64encode(t.hmac_key).decode("ascii"),
        "shift_days": int(t.shift_days),
        "revocation_code": t.revocation_code,
    })


def rozsifruj(enc) -> Tajemstvi:
    """⛔ Nikdy nevrátí náhradní tajemství — při chybě ``TajemstviNecitelne``."""
    data = decrypt_json(enc)
    if not isinstance(data, dict) or "_enc" in data:
        raise TajemstviNecitelne("decrypt_failed")
    try:
        key = base64.b64decode(data["hmac_key"], validate=True)
        shift = data["shift_days"]
        code = data["revocation_code"]
    except Exception as exc:  # noqa: BLE001
        raise TajemstviNecitelne("missing_keys") from exc
    if (len(key) != 32 or not isinstance(shift, int) or isinstance(shift, bool)
            or shift >= 0 or shift % 7 != 0 or not isinstance(code, str)):
        raise TajemstviNecitelne("invalid_values")
    return Tajemstvi(key, shift, code)


async def aktivni_identita(db: AsyncSession, user_id: int) -> Optional[DonationIdentity]:
    res = await db.execute(
        select(DonationIdentity).where(
            DonationIdentity.user_id == user_id,
            DonationIdentity.state == IDENTITY_ACTIVE,
        )
    )
    return res.scalar_one_or_none()


async def zaloz_identitu(db: AsyncSession, user_id: int) -> tuple[DonationIdentity, Tajemstvi]:
    """Nová identita (⛔ commit — dělá volající)."""
    t = nove_tajemstvi()
    ident = DonationIdentity(
        user_id=user_id,
        donor_id=uuid.uuid4(),
        secret_enc=zasifruj(t),
        revocation_code_hash=dukaz_odvolani(t.revocation_code),
        state=IDENTITY_ACTIVE,
        package_seq=0,
    )
    db.add(ident)
    await db.flush()
    return ident, t


def odvolej(ident: DonationIdentity) -> None:
    ident.state = IDENTITY_REVOKED
    ident.revoked_at = datetime.now(timezone.utc)
