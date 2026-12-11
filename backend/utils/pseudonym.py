"""K7 — Pseudonymizace subjektů pro de-id dataset + suppression list.

Vydělené z ``services/deid_dataset`` do lehkého util modulu bez těžkých závislostí
(jen ``config.settings`` + stdlib), aby ho mohl importovat i ``consent_service``
(revoke → suppress subjektu) BEZ rizika import-cyklu / tažení ML závislostí.

``subject_id`` = ``gb-<HMAC-SHA256(user_id, salt)[:16]>`` — deterministický,
stabilní per uživatel (longitudinální linkování napříč běhy), nereverzibilní bez
saltu. Salt = server secret (``data_encryption_key``, fallback ``jwt_secret_key``).
Rotace saltu = změna všech pseudonymů (záměr).
"""
from __future__ import annotations

import hashlib
import hmac

from config import settings


def _dataset_salt() -> bytes:
    """Server secret jako HMAC salt. ``data_encryption_key`` (D-02) je sémanticky
    nejlepší; fallback ``jwt_secret_key`` (vždy ≥32 zn.) → subject_id je stabilní
    i bez DATA_ENCRYPTION_KEY."""
    salt = settings.data_encryption_key or settings.jwt_secret_key or "glucobite-deid"
    return salt.encode("utf-8")


def pseudonymous_subject_id(user_id: int) -> str:
    """Deterministický pseudonym user_id → subject_id (HMAC-SHA256, zkráceno).
    Nereverzibilní bez saltu; stabilní per uživatel."""
    digest = hmac.new(_dataset_salt(), f"user:{user_id}".encode("utf-8"), hashlib.sha256)
    return f"gb-{digest.hexdigest()[:16]}"
