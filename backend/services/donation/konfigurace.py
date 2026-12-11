"""F9: dostupnost darování a příjemci (veřejné klíče age) — spec §6, §7.

⭐ Fail-closed: vypnutý flag / žádný příjemce / neplatný příjemce / chybí
šifrování ⇒ ``available=False`` + ``reason_code`` (DK11). ⛔ Nikdy výjimka ven.
⭐ ``REASON_CODES`` = JEDINÝ seznam kódů (mobil je mapuje na texty).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

R_OK = "ok"
R_SERVER_DISABLED = "server_disabled"
R_NO_RECIPIENTS = "no_recipients"
R_RECIPIENTS_INVALID = "recipients_invalid"
R_ENCRYPTION_UNAVAILABLE = "encryption_unavailable"
R_CONSENT_MISSING = "consent_missing"
R_USER_DISABLED = "user_disabled"
R_REVOKED = "revoked"
R_IDENTITY_SECRET_UNREADABLE = "identity_secret_unreadable"
R_DISK_LOW = "disk_low"
R_OUTBOX_UNWRITABLE = "outbox_unwritable"
R_BUILDING = "building"
R_TIMEOUT = "timeout"
R_TOO_LARGE = "too_large"
R_ROTACE = "rotace"
R_NEVIME = "nevime"

#: ⭐ Jediný seznam (pořadí = spec §7). Nový kód = i text v mobilu.
REASON_CODES: tuple[str, ...] = (
    R_OK, R_SERVER_DISABLED, R_NO_RECIPIENTS, R_RECIPIENTS_INVALID,
    R_ENCRYPTION_UNAVAILABLE, R_CONSENT_MISSING, R_USER_DISABLED, R_REVOKED,
    R_IDENTITY_SECRET_UNREADABLE, R_DISK_LOW, R_OUTBOX_UNWRITABLE, R_BUILDING,
    R_TIMEOUT, R_TOO_LARGE, R_ROTACE, R_NEVIME,
)

#: Výchozí soubor příjemců (v repu, ve vydání; prázdný = nedostupné).
VYCHOZI_SOUBOR_PRIJEMCU = (
    Path(__file__).resolve().parents[2] / "contracts" / "donation" / "recipients.json"
)


@dataclass(frozen=True)
class Prijemce:
    label: str
    recipient: str
    fingerprint: str


@dataclass
class Dostupnost:
    available: bool
    reason_code: str
    recipients: list[Prijemce] = field(default_factory=list)
    recipients_overridden_by_env: bool = False


def otisk(recipient: str) -> str:
    """Otisk příjemce = ``sha256:`` + SHA-256 řetězce ``age1…``."""
    return "sha256:" + hashlib.sha256(recipient.strip().encode("utf-8")).hexdigest()


def otisk_kratky(fingerprint: str) -> str:
    """Prvních 16 hex znaků po 4 (pro UI) — ``abcd ef01 2345 6789``."""
    hexa = fingerprint.split(":", 1)[-1][:16]
    return " ".join(hexa[i:i + 4] for i in range(0, len(hexa), 4))


def sifrovani_dostupne() -> bool:
    """Je k dispozici ``pyrage``? (líný import ⇒ start aplikace nespadne)."""
    try:
        import pyrage  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def _platny_age(recipient: str) -> bool:
    if not isinstance(recipient, str) or not recipient.startswith("age1"):
        return False
    try:
        from pyrage import x25519

        x25519.Recipient.from_str(recipient)
        return True
    except ImportError:
        # Bez pyrage nejde ověřit — formát aspoň hrubě (šifrovat stejně nepůjde
        # ⇒ dostupnost skončí na `encryption_unavailable`).
        return len(recipient) >= 59
    except Exception:  # noqa: BLE001
        return False


def _z_env(raw: str) -> list[tuple[str, str]]:
    out = []
    for kus in raw.split(";"):
        kus = kus.strip()
        if not kus:
            continue
        label, _, rec = kus.partition("=")
        out.append((label.strip(), rec.strip()))
    return out


def nacti_prijemce() -> tuple[list[Prijemce], str, bool]:
    """→ (příjemci, reason_code, přepsáno_env). Fail-closed: 1 neplatný ⇒ žádný."""
    try:
        if settings.donation_recipients.strip():
            logger.warning("donation.recipients_overridden_by_env")
            dvojice = _z_env(settings.donation_recipients)
            prijemci: list[Prijemce] = []
            for label, rec in dvojice:
                if not label or not _platny_age(rec):
                    return [], R_RECIPIENTS_INVALID, True
                prijemci.append(Prijemce(label[:64], rec, otisk(rec)))
            return prijemci, (R_OK if prijemci else R_NO_RECIPIENTS), True

        cesta = Path(settings.donation_recipients_file or VYCHOZI_SOUBOR_PRIJEMCU)
        if not cesta.exists():
            return [], R_NO_RECIPIENTS, False
        data = json.loads(cesta.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("format_version") != 1:
            return [], R_RECIPIENTS_INVALID, False
        odvolane = {
            r.get("fingerprint") for r in data.get("revoked", []) or [] if isinstance(r, dict)
        }
        prijemci = []
        for r in data.get("recipients", []) or []:
            if not isinstance(r, dict):
                return [], R_RECIPIENTS_INVALID, False
            if r.get("status", "active") != "active":
                continue
            rec, label = r.get("recipient"), r.get("label")
            if not isinstance(label, str) or not label or not _platny_age(rec):
                return [], R_RECIPIENTS_INVALID, False
            fp = otisk(rec)
            if r.get("fingerprint") and r.get("fingerprint") != fp:
                return [], R_RECIPIENTS_INVALID, False
            if fp in odvolane:
                continue
            prijemci.append(Prijemce(label[:64], rec, fp))
        return prijemci, (R_OK if prijemci else R_NO_RECIPIENTS), False
    except Exception as exc:  # noqa: BLE001
        logger.error("donation.recipients_unreadable", error=type(exc).__name__)
        return [], R_RECIPIENTS_INVALID, False


def dostupnost_serveru() -> Dostupnost:
    """Server-level dostupnost (⛔ DB). Pořadí důvodů: flag → příjemci → šifrování."""
    try:
        prijemci, kod, env = nacti_prijemce()
        if not settings.donation_enabled:
            return Dostupnost(False, R_SERVER_DISABLED, prijemci, env)
        if kod != R_OK:
            return Dostupnost(False, kod, [], env)
        if not sifrovani_dostupne():
            return Dostupnost(False, R_ENCRYPTION_UNAVAILABLE, prijemci, env)
        return Dostupnost(True, R_OK, prijemci, env)
    except Exception as exc:  # noqa: BLE001
        logger.error("donation.availability_failed", error=type(exc).__name__)
        return Dostupnost(False, R_NEVIME)


def prijemci_pro_odvolani() -> tuple[list[Prijemce], Optional[str]]:
    """Příjemci pro ``.gbrevoke`` — ⭐ funguje i při vypnutém flagu."""
    prijemci, kod, _env = nacti_prijemce()
    if kod != R_OK:
        return [], kod
    if not sifrovani_dostupne():
        return [], R_ENCRYPTION_UNAVAILABLE
    return prijemci, None


# ────────────────────────────────────────────── F9-S přijímací schránka ──
# ⭐ Jen kontrola ADRESY (⛔ žádný HTTP klient tady — H-4: ``services/donation/``
# nic neodesílá; odesílá ``services/donation_schranka.py``).

_SMYCKA = ("127.0.0.1", "localhost", "::1")


def adresa_schranky() -> Optional[str]:
    """Platná základní adresa schránky bez koncového ``/``, jinak ``None``.

    Jen ``https://``; ``http://`` jen pro smyčku (testy, Zkušebna). ⛔ Uživatel
    a heslo v adrese, dotaz ani fragment (adresa se nikdy neloguje)."""
    try:
        from urllib.parse import urlsplit

        raw = (settings.donation_dropbox_url or "").strip()
        if not raw:
            return None
        u = urlsplit(raw)
        if u.username or u.password or u.query or u.fragment or not u.hostname:
            return None
        if u.scheme == "https":
            pass
        elif u.scheme == "http" and u.hostname in _SMYCKA:
            pass
        else:
            return None
        return raw.rstrip("/")
    except Exception:  # noqa: BLE001 — neplatná adresa = nenastaveno (fail-closed)
        return None


def schranka_nastavena() -> bool:
    return adresa_schranky() is not None
