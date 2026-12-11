"""F9-S (25. 10. 2026): odeslání balíčků darování do přijímací schránky.

Kontrakt: ``docs/open-source-master-public-2026-10-16/priprava/
F9-S-SCHRANKA-KONTRAKT-2026-10-25.md`` (+ změna majitele 25. 10.: odesílání je
AUTOMATICKÉ po jednorázovém souhlasu, klíč objektu volí klient).

⭐ JEDINÉ místo backendu darování, které mluví ven (``httpx``). Exportér
``services/donation/**`` dál nic neodesílá (hlídá test H-4 přes AST).
⭐ Výchozí VYPNUTO: prázdná ``DONATION_DROPBOX_URL`` ⇒ nic se neodešle,
API řekne ``dropbox_not_configured`` (DK11).

🕶️ Minimalizace vazby dárce ↔ balíček (majitel 25. 10. „co nejvíc čisté“):
* klíč objektu = ``HMAC-SHA256(hmac_key dárce, "gb-drop-key:" + donation_id)[:32 hex]``;
* mazací token = ``HMAC-SHA256(hmac_key dárce, "gb-drop-delete:" + donation_id)`` (hex);
  schránka dostane jen ``SHA-256(UTF-8 hex tokenu)`` ⇒ balíčky jednoho dárce nespojí;
* ⛔ klíč ani token se NEUKLÁDAJÍ do DB, ⛔ nelogují (ani ``donor_id``, ani adresa);
* po úspěšném odeslání se soubor z odchozí složky smaže.

⛔ Výjimka ven nikdy (chyba ⇒ ``reason_code``); ⛔ výpočet dávky / IOB / alarmy.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from datetime import datetime, timezone
from typing import Callable, Optional

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.donation import (
    IDENTITY_ACTIVE,
    KIND_DATA,
    KIND_REVOCATION,
    PKG_DELETED_REVOKED,
    PKG_READY,
    PKG_SENT,
    DonationIdentity,
    DonationPackage,
    DonationSettings,
)
from services.donation import konfigurace as K
from services.donation import odchozi
from services.donation.identita import TajemstviNecitelne, aktivni_identita, rozsifruj
from services.donation.souhlas import ma_souhlas_darovani
from utils.logging import get_logger, ztlum_http_knihovny

logger = get_logger(__name__)
# K-F9S-2 (28. 10. 2026): httpx na INFO loguje celou URL (klíč objektu) ⇒ ztlumit.
ztlum_http_knihovny()

# ─────────────────────────────────────────────────────────── reason_code ──
R_DROPBOX_NOT_CONFIGURED = "dropbox_not_configured"
R_DONATION_DISABLED = "donation_disabled"
R_PACKAGE_NOT_READY = "package_not_ready"
R_PACKAGE_TOO_LARGE = "package_too_large"
R_DROPBOX_UNREACHABLE = "dropbox_unreachable"
R_DROPBOX_REJECTED = "dropbox_rejected"
R_NOT_REVOKED = "not_revoked"

#: ⭐ Kódy odeslání (mobil je mapuje na věty). Vedle nich se vrací i kódy
#: z ``konfigurace.REASON_CODES`` (``consent_missing``, ``user_disabled``,
#: ``identity_secret_unreadable``, ``revoked``, ``no_recipients``…).
SEND_REASON_CODES: tuple[str, ...] = (
    R_DROPBOX_NOT_CONFIGURED, R_DONATION_DISABLED, R_PACKAGE_NOT_READY,
    R_PACKAGE_TOO_LARGE, R_DROPBOX_UNREACHABLE, R_DROPBOX_REJECTED, R_NOT_REVOKED,
)

#: Chyby, které automat zkusí znovu příští tik (dočasné). Ostatní (balíček
#: moc velký, schránka balíček odmítla jako vadný…) jen ručně „Odeslat teď“.
OPAKOVATELNE: tuple[str, ...] = (R_DROPBOX_UNREACHABLE, "dropbox_rejected:quota_exceeded",
                                 "dropbox_rejected:server_error")

MAX_ODESLANI_ZA_TIK = 3

#: 🧪 Testy sem dají ``httpx.MockTransport`` (⛔ v produkci vždy ``None``).
_transport: Optional[httpx.AsyncBaseTransport] = None

#: ≤ 31 znaků ⇒ ``dropbox_rejected:<kód>`` se vejde do ``send_error`` (48).
_KOD_SCHRANKY = re.compile(r"^[a-z_]{1,31}$")


class OdeslaniChyba(Exception):
    """Odeslání se nepovedlo ⇒ router z toho udělá ``_chyba`` (DK11)."""

    def __init__(self, status: int, reason_code: str, message: str,
                 kod_schranky: Optional[str] = None):
        super().__init__(reason_code)
        self.status, self.reason_code, self.message = status, reason_code, message
        self.kod_schranky = kod_schranky

    @property
    def kod_pro_zapis(self) -> str:
        """Do ``send_error``: ``dropbox_rejected:<kód schránky>`` nebo kód."""
        if self.kod_schranky:
            return f"{self.reason_code}:{self.kod_schranky}"[:48]
        return self.reason_code


def _ted() -> datetime:
    return datetime.now(timezone.utc)


# ─────────────────────────────────────────────────── odvozené klíče (HMAC) ──

def klic_objektu(hmac_key: bytes, donation_id: str) -> str:
    """32 hex — klíč objektu ve schránce (``d/<klíč>`` resp. ``r/<klíč>``)."""
    return hmac.new(hmac_key, f"gb-drop-key:{donation_id}".encode("utf-8"),
                    hashlib.sha256).hexdigest()[:32]


def mazaci_token(hmac_key: bytes, donation_id: str) -> str:
    """64 hex — mazací token (⛔ ukládat, ⛔ logovat; odvodí se, když je potřeba)."""
    return hmac.new(hmac_key, f"gb-drop-delete:{donation_id}".encode("utf-8"),
                    hashlib.sha256).hexdigest()


def otisk_tokenu(token: str) -> str:
    """Kanonický otisk pro ``X-GB-Delete-Hash``: hex SHA-256 UTF-8 hex řetězce
    tokenu malými písmeny (= ``darovani-schranka/src/index.js``)."""
    return hashlib.sha256(token.lower().encode("utf-8")).hexdigest()


# ─────────────────────────────────────────────────────────────── HTTP ──

def _klient() -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=float(settings.donation_dropbox_timeout_s),
                             follow_redirects=False, transport=_transport,
                             headers={"user-agent": "GlucoBite-donation"})


def _kod_odpovedi(r: httpx.Response) -> str:
    """Kód chyby schránky (``{"error": {"code"}}``), očištěný; jinak podle stavu."""
    try:
        kod = r.json()["error"]["code"]
        if isinstance(kod, str) and _KOD_SCHRANKY.match(kod):
            return kod
    except Exception:  # noqa: BLE001
        pass
    return "server_error" if r.status_code >= 500 else f"http_{r.status_code}"


async def _nahraj(cesta: str, data: bytes, headers: dict[str, str]) -> None:
    """``PUT`` do schránky. 201 i 409 ``exists`` (tentýž odvozený klíč = tentýž
    balíček už tam je) = úspěch. Jinak ``OdeslaniChyba``."""
    zaklad = K.adresa_schranky()
    if zaklad is None:
        raise OdeslaniChyba(409, R_DROPBOX_NOT_CONFIGURED, "Schránka není nastavená.")
    try:
        async with _klient() as c:
            r = await c.put(zaklad + cesta, content=data, headers={
                "content-type": "application/octet-stream", **headers})
    except httpx.HTTPError as exc:
        raise OdeslaniChyba(502, R_DROPBOX_UNREACHABLE,
                            f"Schránka nedostupná ({type(exc).__name__}).") from None
    if r.status_code == 201:
        return
    kod = _kod_odpovedi(r)
    if r.status_code == 409 and kod == "exists":
        return
    raise OdeslaniChyba(502, R_DROPBOX_REJECTED, f"Schránka balíček odmítla: {kod}", kod)


async def _smaz_ve_schrance(klic: str, token: str) -> str:
    """``DELETE /v1/drop/{klíč}`` → ``deleted`` | ``not_found`` | ``failed``."""
    zaklad = K.adresa_schranky()
    if zaklad is None:
        return "failed"
    try:
        async with _klient() as c:
            r = await c.delete(f"{zaklad}/v1/drop/{klic}",
                               headers={"x-gb-delete-token": token})
    except httpx.HTTPError:
        return "failed"
    if r.status_code == 204:
        return "deleted"
    if r.status_code == 404:
        return "not_found"
    return "failed"


# ──────────────────────────────────────────── RUN9 fail-closed: příjemci ──

def _over_prijemce() -> None:
    """RUN9 (9. 11. 2026, majitel: darování připravit naostro, klíče dodá později).

    ⭐ Fail-closed: dokud na serveru NENÍ platný veřejný klíč příjemce (prázdný
    ``recipients.json`` / prázdná ``DONATION_RECIPIENTS``, neplatný klíč, chybí
    ``pyrage``), ⛔ do schránky NEODEJDE NIC — ani při ``DONATION_ENABLED=true``
    a vyplněné ``DONATION_DROPBOX_URL``, ani starší balíček z odchozí složky.
    Kontroluje se PŘED jakýmkoli HTTP voláním i DB dotazem; důvod jde ven jako
    ``reason_code`` (``no_recipients`` / ``recipients_invalid`` /
    ``encryption_unavailable``, DK11).
    ⭐ Ruční ``odesli_odvolani`` to ZÁMĚRNĚ nevolá: smazání dříve odeslaných dat
    dárce ve schránce musí jít vždy (i po odebrání klíče); bez příjemců odvolací
    zpráva nevznikne a bez odeslaných dat se nic nemaže ⇒ bez klíče ⛔ HTTP."""
    dost = K.dostupnost_serveru()
    kod = None if dost.available else dost.reason_code
    if kod:
        raise OdeslaniChyba(409, kod, "Na serveru chybí platný veřejný klíč příjemce "
                                      "darovaných dat — nic se neodesílá.")


# ──────────────────────────────────────────────────── odeslání balíčku ──

async def _tajemstvi(db: AsyncSession, p: DonationPackage):
    ident = await db.get(DonationIdentity, p.identity_id)
    if ident is None:
        raise OdeslaniChyba(409, K.R_REVOKED, "Identita dárce chybí.")
    try:
        return ident, rozsifruj(ident.secret_enc)
    except TajemstviNecitelne:
        raise OdeslaniChyba(409, K.R_IDENTITY_SECRET_UNREADABLE,
                            "Tajemství dárce nejde přečíst.") from None


async def _zapis_chybu(db: AsyncSession, package_id: int, kod: str) -> None:
    try:
        await db.rollback()
        p = await db.get(DonationPackage, package_id)
        if p is not None:
            p.send_error = kod[:48]
        await db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.error("donation_dropbox.mark_failed", package_id=package_id,
                     error=type(exc).__name__)


async def odesli_balicek(db: AsyncSession, user_id: int, package_id: int) -> dict:
    """Odešle VLASTNÍ datový balíček ``ready`` do ``PUT /v1/drop/{klíč}``.

    → ``{"status": "sent"|"already_sent", "sent_at"}``; jinak ``OdeslaniChyba``.
    ⭐ Kontroluje vše znovu (flag, schránka, zapnuto, souhlas) — volá ho ruční
    „Odeslat teď“ i automat. Cizí balíček řeší router (404) před voláním."""
    p = await db.get(DonationPackage, package_id)
    if p is None or p.user_id != user_id:
        raise OdeslaniChyba(404, R_PACKAGE_NOT_READY, "Balíček nenalezen.")
    if p.kind == KIND_DATA and p.status == PKG_SENT and p.sent_at is not None:
        return {"status": "already_sent", "sent_at": p.sent_at}
    if p.kind != KIND_DATA or p.status != PKG_READY or not p.file_name:
        raise OdeslaniChyba(409, R_PACKAGE_NOT_READY, "Balíček není připravený k odeslání.")
    if not K.schranka_nastavena():
        raise OdeslaniChyba(409, R_DROPBOX_NOT_CONFIGURED, "Schránka není nastavená.")
    if not settings.donation_enabled:
        raise OdeslaniChyba(409, R_DONATION_DISABLED, "Darování je na serveru vypnuté.")
    _over_prijemce()
    s = (await db.execute(select(DonationSettings).where(
        DonationSettings.user_id == user_id))).scalar_one_or_none()
    if s is None or not s.enabled:
        raise OdeslaniChyba(409, K.R_USER_DISABLED, "Darování je vypnuté.")
    if not await ma_souhlas_darovani(db, user_id):
        raise OdeslaniChyba(409, K.R_CONSENT_MISSING, "Chybí souhlas.")
    ident, taj = await _tajemstvi(db, p)
    if ident.state != IDENTITY_ACTIVE:
        raise OdeslaniChyba(409, K.R_REVOKED, "Darování bylo odvoláno.")
    data = odchozi.precti(user_id, p.file_name)
    if data is None:
        raise OdeslaniChyba(409, R_PACKAGE_NOT_READY, "Soubor balíčku chybí.")
    if len(data) > settings.donation_dropbox_max_bytes:
        await _zapis_chybu(db, package_id, R_PACKAGE_TOO_LARGE)
        raise OdeslaniChyba(413, R_PACKAGE_TOO_LARGE, "Balíček je pro schránku moc velký.")
    donation_id = str(p.donation_id)
    klic = klic_objektu(taj.hmac_key, donation_id)
    hash_ = otisk_tokenu(mazaci_token(taj.hmac_key, donation_id))
    file_name = p.file_name
    # ⭐ Bez otevřené transakce během sítě (až 30 s).
    await db.commit()
    try:
        await _nahraj(f"/v1/drop/{klic}", data, {"x-gb-delete-hash": hash_})
    except OdeslaniChyba as exc:
        kod = exc.kod_pro_zapis
        await _zapis_chybu(db, package_id, kod)
        logger.warning("donation_dropbox.send_failed", user_id=user_id, package_id=package_id,
                       reason_code=kod)
        raise
    ted = _ted()
    p = await db.get(DonationPackage, package_id)
    p.status, p.sent_at, p.send_error = PKG_SENT, ted, None
    await db.commit()
    # ⭐ Minimalizace: soubor ve schránce ⇒ z odchozí složky pryč.
    odchozi.smaz(user_id, file_name)
    odchozi.smaz(user_id, f"{donation_id}.preview.txt")
    velikost = len(data)
    logger.info("donation_dropbox.sent", user_id=user_id, package_id=package_id,
                size=velikost)
    return {"status": "sent", "sent_at": ted}


# ─────────────────────────────────────────────────────────── odvolání ──

async def _posledni_odvolana_identita(db: AsyncSession, user_id: int
                                      ) -> Optional[DonationIdentity]:
    return (await db.execute(select(DonationIdentity).where(
        DonationIdentity.user_id == user_id, DonationIdentity.state != IDENTITY_ACTIVE)
        .order_by(DonationIdentity.revoked_at.desc().nullslast(),
                  DonationIdentity.id.desc()).limit(1))).scalar_one_or_none()


async def odesli_odvolani(db: AsyncSession, user_id: int) -> dict:
    """Odvolací zpráva → ``PUT /v1/revoke/{klíč}`` + smazání ještě nevyzvednutých
    datových balíčků odvolané identity (``DELETE /v1/drop/{klíč}`` s tokenem).

    ⭐ Funguje i při ``DONATION_ENABLED=false`` (odvolání vždy). Chybí-li
    odvolací balíček (při odvolání nebyli příjemci), zkusí ho vyrobit teď.
    Selže-li nahrání odvolání ⇒ ``OdeslaniChyba`` (smazání se zkusí i tak)."""
    from services.donation.sluzba import vyrob_odvolaci_balicek

    if not K.schranka_nastavena():
        raise OdeslaniChyba(409, R_DROPBOX_NOT_CONFIGURED, "Schránka není nastavená.")
    if await aktivni_identita(db, user_id) is not None:
        raise OdeslaniChyba(409, R_NOT_REVOKED, "Darování ještě není odvolané.")

    odvolaci = (await db.execute(select(DonationPackage).where(
        DonationPackage.user_id == user_id, DonationPackage.kind == KIND_REVOCATION,
        DonationPackage.status.in_((PKG_READY, PKG_SENT)))
        .order_by(DonationPackage.created_at.desc(), DonationPackage.id.desc())
        .limit(1))).scalar_one_or_none()
    duvod: Optional[str] = None
    if odvolaci is None:
        ident = await _posledni_odvolana_identita(db, user_id)
        if ident is None:
            duvod = "no_identity"
        else:
            try:
                code: Optional[str] = rozsifruj(ident.secret_enc).revocation_code
            except TajemstviNecitelne:
                code = None
            odvolaci, duvod = await vyrob_odvolaci_balicek(db, user_id, ident, code,
                                                           trigger="revocation_send")
            await db.commit()

    # 1) smazat odeslané datové balíčky odvolaných identit (ještě ve schránce?)
    vysledek = {"deleted": 0, "not_found": 0, "failed": 0}
    odeslane = list((await db.execute(select(DonationPackage, DonationIdentity).join(
        DonationIdentity, DonationIdentity.id == DonationPackage.identity_id).where(
        DonationPackage.user_id == user_id, DonationPackage.kind == KIND_DATA,
        DonationPackage.status == PKG_SENT,
        DonationIdentity.state != IDENTITY_ACTIVE))).all())
    hotove: list[int] = []
    for p, ident in odeslane:
        try:
            taj = rozsifruj(ident.secret_enc)
        except TajemstviNecitelne:
            vysledek["failed"] += 1
            continue
        did = str(p.donation_id)
        stav = await _smaz_ve_schrance(klic_objektu(taj.hmac_key, did),
                                       mazaci_token(taj.hmac_key, did))
        vysledek[stav] += 1
        if stav != "failed":
            hotove.append(p.id)
    if hotove:
        ted = _ted()
        for pid in hotove:
            p = await db.get(DonationPackage, pid)
            p.status, p.reason_code, p.deleted_at = PKG_DELETED_REVOKED, K.R_REVOKED, ted
        await db.commit()

    out = {"revocation": None, "reason_code_if_null": duvod,
           "drops_deleted": vysledek["deleted"], "drops_not_found": vysledek["not_found"],
           "drops_failed": vysledek["failed"]}
    if odvolaci is None:
        return out
    if odvolaci.status == PKG_SENT and odvolaci.sent_at is not None:
        out["revocation"] = {"status": "already_sent", "sent_at": odvolaci.sent_at}
        out["reason_code_if_null"] = None
        return out

    # 2) odvolací zpráva
    pid = odvolaci.id
    data = odchozi.precti(user_id, odvolaci.file_name) if odvolaci.file_name else None
    if data is None:
        out["reason_code_if_null"] = R_PACKAGE_NOT_READY
        return out
    ident = await db.get(DonationIdentity, odvolaci.identity_id)
    try:
        taj = rozsifruj(ident.secret_enc) if ident is not None else None
    except TajemstviNecitelne:
        taj = None
    if taj is None:
        out["reason_code_if_null"] = K.R_IDENTITY_SECRET_UNREADABLE
        return out
    klic = klic_objektu(taj.hmac_key, str(odvolaci.donation_id))
    file_name = odvolaci.file_name
    await db.commit()
    try:
        # ⛔ Bez mazacího otisku: odvolání se ve schránce mazat nemá.
        await _nahraj(f"/v1/revoke/{klic}", data, {})
    except OdeslaniChyba as exc:
        await _zapis_chybu(db, pid, exc.kod_pro_zapis)
        logger.warning("donation_dropbox.revocation_failed", user_id=user_id,
                       reason_code=exc.reason_code)
        raise
    ted = _ted()
    p = await db.get(DonationPackage, pid)
    p.status, p.sent_at, p.send_error = PKG_SENT, ted, None
    await db.commit()
    odchozi.smaz(user_id, file_name)
    logger.info("donation_dropbox.revocation_sent", user_id=user_id)
    out["revocation"] = {"status": "sent", "sent_at": ted}
    out["reason_code_if_null"] = None
    return out


# ─────────────────────────────────────────────────── automat (plánovač) ──

async def odesli_cekajici(session_factory: Callable, limit: int = MAX_ODESLANI_ZA_TIK) -> int:
    """Tik plánovače: odešle čekající balíčky (data zapnutých dárců + odvolání).

    ⭐ Volá se JEN při ``DONATION_ENABLED=true`` a nastavené schránce (jinak
    ⛔ žádný DB dotaz navíc). Dočasné chyby se zkusí příští tik; trvalé jen
    ručně. ⛔ Nikdy nevyhodí. → počet odeslaných."""
    if not settings.donation_enabled or not K.schranka_nastavena():
        return 0
    try:
        _over_prijemce()
    except OdeslaniChyba as exc:
        # RUN9 (9. 11. 2026): bez veřejného klíče ⇒ ⛔ HTTP i ⛔ DB dotaz (fail-closed).
        logger.info("donation_dropbox.auto_skip_server", reason_code=exc.reason_code)
        return 0
    odeslano = 0
    try:
        async with session_factory() as db:
            opakovat = DonationPackage.send_error.is_(None) | DonationPackage.send_error.in_(
                OPAKOVATELNE)
            data = list((await db.execute(
                select(DonationPackage.id, DonationPackage.user_id).join(
                    DonationSettings, DonationSettings.user_id == DonationPackage.user_id)
                .where(DonationSettings.enabled.is_(True), DonationPackage.kind == KIND_DATA,
                       DonationPackage.status == PKG_READY, DonationPackage.sent_at.is_(None),
                       opakovat)
                .order_by(DonationPackage.created_at.asc(), DonationPackage.id.asc())
                .limit(limit))).all())
            odvolani = list((await db.execute(
                select(DonationPackage.user_id).where(
                    DonationPackage.kind == KIND_REVOCATION, DonationPackage.status == PKG_READY,
                    DonationPackage.sent_at.is_(None), opakovat)
                .order_by(DonationPackage.created_at.asc()).limit(limit))).scalars())
            await db.rollback()
    except Exception as exc:  # noqa: BLE001
        logger.error("donation_dropbox.pending_query_failed", error=type(exc).__name__)
        return 0
    for pid, uid in data:
        try:
            async with session_factory() as db:
                await odesli_balicek(db, uid, pid)
            odeslano += 1
        except OdeslaniChyba as exc:
            logger.info("donation_dropbox.auto_skip", user_id=uid, package_id=pid,
                        reason_code=exc.reason_code)
        except Exception as exc:  # noqa: BLE001
            logger.error("donation_dropbox.auto_failed", user_id=uid, package_id=pid,
                         error=type(exc).__name__)
    for uid in dict.fromkeys(odvolani):
        try:
            async with session_factory() as db:
                out = await odesli_odvolani(db, uid)
            odeslano += 1 if (out.get("revocation") or {}).get("status") == "sent" else 0
        except OdeslaniChyba as exc:
            logger.info("donation_dropbox.auto_revocation_skip", user_id=uid,
                        reason_code=exc.reason_code)
        except Exception as exc:  # noqa: BLE001
            logger.error("donation_dropbox.auto_revocation_failed", user_id=uid,
                         error=type(exc).__name__)
    return odeslano
