"""⭐ R2-2 (29. 10. 2026) — ověření e-mailu NOVĚ zakládaných účtů (pozvánky domácnosti).

Majitel 29. 10. 2026: *„udělat oboje naráz“* (souhlasy + ověření e-mailu) a
*„vydávání pozvánek udělej“*. Dřív pozvánka nastavila ``email_verified=True``
natvrdo („kód doručil správce osobně"), aniž by kdokoli ověřil, že adresa patří
pozvanému. Teď účet začne NEověřený a server mu (má-li odchozí poštu) pošle
odkaz k ověření.

⛔ CO TO ZÁMĚRNĚ NEDĚLÁ (DK11 + bezpečí):
  * ⛔ nic neblokuje — přihlášení, data ani alarmy (alarmy jsou v telefonu)
    na ``email_verified`` nečekají. Neověřený účet funguje jako dosud; jen
    je ve stavu vidět, že adresa ověřená není.
  * ⛔ stávající účty se nemění (migrace 0057 je při zavedení sloupce označila
    za ověřené; tenhle modul je nikdy nepřepisuje na False).
  * ⛔ bez odchozí pošty (``SMTP_*``) nebo bez veřejné adresy serveru
    (``PUBLIC_BASE_URL``) se nic neposílá — a řekne se proč (log
    ``auth.email_verification_not_sent`` s ``reason``).

TOKEN: ⛔ není to JWT. Přístupový token se ověřuje jen podpisem (``sub``) —
JWT se stejným klíčem by z odkazu v e-mailu udělal 7denní přihlášení. Proto
vlastní tvar ``<uid>.<exp>.<podpis>`` s HMAC-SHA256 nad
``"email-verify-v1|uid|email|exp"`` a klíčem odvozeným z ``JWT_SECRET_KEY``
s oddělenou doménou. E-mail je v podpisu ⇒ po změně adresy starý odkaz neplatí.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import os
import time
from email.message import EmailMessage
from typing import Optional
from urllib.parse import quote

from config import settings
from utils.logging import get_logger

logger = get_logger(__name__)

#: Platnost odkazu k ověření.
PLATNOST_SEKUND = 7 * 24 * 3600
_DOMENA = b"glucobite-email-verify-v1"

#: Důvody, proč se e-mail neposlal (jdou do logu, ⛔ adresa).
DUVOD_SMTP = "smtp_not_configured"
DUVOD_ADRESA_SERVERU = "public_base_url_not_configured"
DUVOD_TESTY = "running_under_pytest"

# Silné reference na běžící odesílání (asyncio jinak úlohu může zahodit).
_bezici: set[asyncio.Task] = set()


def _klic() -> bytes:
    return hmac.new(settings.jwt_secret_key.encode("utf-8"), _DOMENA, hashlib.sha256).digest()


#: R3-7: horní mez `users.id` (PostgreSQL INTEGER).
MAX_UID = 2**31 - 1


def _podpis(uid: int, email: str, exp: int) -> str:
    zprava = f"email-verify-v1|{int(uid)}|{(email or '').strip().lower()}|{int(exp)}"
    return hmac.new(_klic(), zprava.encode("utf-8"), hashlib.sha256).hexdigest()


def vytvor_token(uid: int, email: str, ted: Optional[float] = None) -> str:
    exp = int((ted if ted is not None else time.time()) + PLATNOST_SEKUND)
    return f"{int(uid)}.{exp}.{_podpis(uid, email, exp)}"


def rozeber_token(token: str, ted: Optional[float] = None) -> Optional[tuple[int, int, str]]:
    """``(uid, exp, podpis)`` když má token správný TVAR a neprošel; jinak ``None``.
    Podpis se ověřuje až proti e-mailu z DB (:func:`token_plati_pro`)."""
    try:
        uid_s, exp_s, sig = (token or "").strip().split(".")
        uid, exp = int(uid_s), int(exp_s)
    except (ValueError, AttributeError):
        return None
    # ⭐ R3-7 (3. 11. 2026): `users.id` je INTEGER (int32) ⇒ větší `uid`
    # dřív prošel do `db.get(User, …)` ⇒ DataError ⇒ 500 + řádek v telemetrii
    # z anonymního odkazu. Takový token je prostě neplatný (⇒ 400 stránka).
    if (uid <= 0 or uid > MAX_UID or len(sig) != 64
            or not all(c in "0123456789abcdef" for c in sig)):
        return None
    if exp < int(ted if ted is not None else time.time()):
        return None
    return uid, exp, sig


def token_plati_pro(token: str, uid: int, email: str, ted: Optional[float] = None) -> bool:
    rozbor = rozeber_token(token, ted)
    if rozbor is None or rozbor[0] != int(uid):
        return False
    return hmac.compare_digest(rozbor[2], _podpis(uid, email, rozbor[1]))


def _bezi_testy() -> bool:
    # ⛔ Pod pytestem NIKDY skutečná pošta (poučení crash_report 21. 9. 2026).
    return bool(os.getenv("PYTEST_CURRENT_TEST") or os.getenv("PYTEST_VERSION"))


def _verejna_adresa() -> str:
    from routers import password_reset as _pr

    return (getattr(settings, "public_base_url", "") or _pr.PUBLIC_BASE_URL or "").strip().rstrip("/")


def odkaz(token: str) -> Optional[str]:
    base = _verejna_adresa()
    if not base:
        return None
    return f"{base}/api/v1/auth/verify-email?token={quote(token)}"


def proc_nelze_poslat() -> Optional[str]:
    """``None`` = poslat jde; jinak důvod (⛔ hodnoty konfigurace)."""
    from routers import password_reset as _pr

    if not _pr.smtp_nastaveno():
        return DUVOD_SMTP
    if not _verejna_adresa():
        return DUVOD_ADRESA_SERVERU
    if _bezi_testy():
        return DUVOD_TESTY
    return None


async def posli_overeni(uid: int, email: str) -> Optional[str]:
    """Pošli odkaz k ověření. Vrací ``None`` = odesláno, jinak důvod.
    ⛔ Nikdy nevyhazuje (selhání pošty nesmí rozbít registraci)."""
    from services.garmin_pair_service import mask_email

    duvod = proc_nelze_poslat()
    if duvod is not None:
        logger.info("auth.email_verification_not_sent", user_id=uid, reason=duvod)
        return duvod
    try:
        import aiosmtplib

        from routers import password_reset as _pr

        msg = EmailMessage()
        msg["Subject"] = "GlucoBite — ověření e-mailu / e-mail verification"
        msg["From"] = _pr.SMTP_FROM
        msg["To"] = email
        msg.set_content(
            "Dobrý den,\n\nna serveru GlucoBite vznikl účet s touto adresou (pozvánka "
            "do domácnosti). Pokud jste to vy, otevřete odkaz a na stránce stiskněte "
            "tlačítko „Potvrdit“:\n"
            f"{odkaz(vytvor_token(uid, email))}\n\n"
            "Odkaz platí 7 dní. Pokud jste účet nezakládali, e-mail ignorujte.\n\n"
            "---\n"
            "An account with this address was created on a GlucoBite server "
            "(household invite). If it was you, open the link above and press "
            "the “Confirm” button on the page. The link is valid for 7 days.\n"
        )
        await aiosmtplib.send(
            msg, hostname=_pr.SMTP_HOST, port=_pr.SMTP_PORT,
            username=_pr.SMTP_USER, password=_pr.SMTP_PASSWORD,
            use_tls=True, timeout=10,
        )
    except Exception as exc:  # noqa: BLE001 — pošta nesmí shodit registraci
        logger.error("auth.email_verification_failed", user_id=uid,
                     error_type=type(exc).__name__, email=mask_email(email))
        return "smtp_error"
    logger.info("auth.email_verification_sent", user_id=uid)
    return None


def naplanuj_overeni(uid: int, email: str) -> None:
    """Pošli na pozadí (⛔ registrace na SMTP nečeká — ani kvůli délce
    odpovědi, ani kvůli rozlišitelnosti „nový vs. existující e-mail")."""
    try:
        uloha = asyncio.get_running_loop().create_task(posli_overeni(uid, email))
    except RuntimeError:  # bez běžící smyčky (skript) ⇒ nic, ale nahlas
        logger.info("auth.email_verification_not_sent", user_id=uid, reason="no_event_loop")
        return
    _bezici.add(uloha)
    uloha.add_done_callback(_bezici.discard)
