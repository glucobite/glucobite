"""F9 Darování dat — API pro mobil (spec §7). Vše jen vlastní data (``get_current_user``).

⭐ Výchozí VYPNUTO ⇒ ``GET /donation/status`` vrací ``available=false`` +
``reason_code`` (DK11). ⭐ ``POST /donation/revoke`` funguje vždy.
Server balíčky připraví ke stažení; s nastavenou ``DONATION_DROPBOX_URL``
(F9-S, 1.47.0) je odešle do přijímací schránky — automaticky (plánovač) i ručně
``POST /packages/{id}/send``. Bez schránky ⇒ ``dropbox_not_configured`` (DK11).
``GET /donation/documents`` vrací návrhy dokumentů (i při vypnutém darování).
Chyby: ``{"detail": {"code", "message", "reason_code"?}}``.
"""
from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from middleware import rate_limit
from models.donation import (
    PKG_BUILDING,
    PKG_DELETED,
    PKG_READY,
    DonationPackage,
)
from routers.auth import get_current_user
from schemas.donation import (
    DonationDocumentsOut,
    DonationEnableIn,
    DonationEnableOut,
    DonationPreviewIn,
    DonationPreviewOut,
    DonationRevocationSendOut,
    DonationRevokeIn,
    DonationRevokeOut,
    DonationSendOut,
    DonationSettingsIn,
    DonationSettingsOut,
    DonationStatus,
    PackageOut,
)
from services.donation import konfigurace as K
from services import donation_schranka as schranka
from services.donation import dokumenty, odchozi, sluzba
from services.donation.kategorie import JadroNelzeVypnout
from utils.errors import AppError
from utils.logging import get_logger
from utils.tasks import fire_and_forget

logger = get_logger(__name__)

router = APIRouter(prefix="/donation", tags=["donation"])


def _chyba(status_code: int, code: str, message: str, reason_code: str | None = None):
    detail = {"code": code, "message": message}
    if reason_code is not None:
        detail["reason_code"] = reason_code
    return HTTPException(status_code=status_code, detail=detail)


async def _vlastni_balicek(db: AsyncSession, user_id: int, package_id: int) -> DonationPackage:
    p = await db.get(DonationPackage, package_id)
    if p is None or p.user_id != user_id:
        # ⛔ Cizí balíček = 404 (neprozradit, že existuje).
        raise _chyba(404, AppError.DONATION_PACKAGE_NOT_FOUND, "Balíček nenalezen.")
    return p


@router.get("/status", response_model=DonationStatus)
async def get_status(current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    return await sluzba.stav(db, current_user.id)


@router.put("/settings", response_model=DonationSettingsOut)
async def put_settings(body: DonationSettingsIn, current_user=Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    try:
        return await sluzba.uloz_nastaveni(
            db, current_user.id, body.categories, body.interval_days,
            contact_email=body.contact_email, contact_opt_in=body.contact_opt_in,
            share_household=body.share_household)
    except JadroNelzeVypnout as exc:
        raise _chyba(422, AppError.DONATION_CORE_CATEGORY_REQUIRED, str(exc))
    except ValueError as exc:
        raise _chyba(422, AppError.DONATION_UNKNOWN_CATEGORY, str(exc))


@router.post("/preview", response_model=DonationPreviewOut)
async def post_preview(body: DonationPreviewIn, current_user=Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    rate_limit._check(f"donation_preview:{current_user.id}", 6, 60)
    try:
        if body.categories is not None:
            from services.donation.kategorie import normalizuj_kategorie

            normalizuj_kategorie(body.categories)
        return await sluzba.nahled(db, current_user.id, body.categories)
    except JadroNelzeVypnout as exc:
        raise _chyba(422, AppError.DONATION_CORE_CATEGORY_REQUIRED, str(exc))
    except ValueError as exc:
        raise _chyba(422, AppError.DONATION_UNKNOWN_CATEGORY, str(exc))
    finally:
        await db.rollback()  # ⛔ náhled nic neukládá


@router.post("/enable", response_model=DonationEnableOut)
async def post_enable(body: DonationEnableIn, current_user=Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    try:
        return await sluzba.zapnout(
            db, current_user.id, categories=body.categories, interval_days=body.interval_days,
            adult_and_own_data=body.adult_and_own_data, consent_version=body.consent_version)
    except JadroNelzeVypnout as exc:
        raise _chyba(422, AppError.DONATION_CORE_CATEGORY_REQUIRED, str(exc))
    except ValueError as exc:
        raise _chyba(422, AppError.DONATION_UNKNOWN_CATEGORY, str(exc))
    except sluzba.DarovaniChyba as exc:
        await db.rollback()
        raise _chyba(exc.status, exc.code, "Darování nejde zapnout.", exc.reason_code)


@router.post("/disable", response_model=DonationStatus)
async def post_disable(current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    await sluzba.vypnout(db, current_user.id)
    return await sluzba.stav(db, current_user.id)


@router.post("/packages", response_model=PackageOut, status_code=status.HTTP_202_ACCEPTED)
async def post_package(current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    uid = current_user.id
    server = K.dostupnost_serveru()
    if not server.available:
        raise _chyba(409, AppError.DONATION_UNAVAILABLE, "Darování není dostupné.",
                     server.reason_code)
    stavba = (await db.execute(select(DonationPackage.id).where(
        DonationPackage.user_id == uid, DonationPackage.status == PKG_BUILDING).limit(1))).first()
    if stavba is not None:
        raise _chyba(409, AppError.DONATION_ALREADY_BUILDING, "Balíček se už staví.", K.R_BUILDING)
    s = await sluzba.nastaveni(db, uid)
    if s is None or not s.enabled:
        raise _chyba(409, AppError.DONATION_UNAVAILABLE, "Darování je vypnuté.", K.R_USER_DISABLED)
    if not await sluzba.ma_souhlas_darovani(db, uid):
        raise _chyba(409, AppError.DONATION_CONSENT_MISSING, "Chybí souhlas.", K.R_CONSENT_MISSING)
    rate_limit._check(f"donation_build:{uid}", 3, 3600)
    p = await sluzba.zaloz_balicek(db, uid, "manual")
    if p is None:
        raise _chyba(409, AppError.DONATION_UNAVAILABLE, "Chybí identita dárce.", K.R_REVOKED)
    out = sluzba.balicek_out(p)
    asyncio.create_task(fire_and_forget(sluzba.postav_balicek(uid, "manual", p.id),
                                        "donation_build_manual"))
    return out


@router.get("/packages", response_model=list[PackageOut])
async def list_packages(current_user=Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    rows = (await db.execute(select(DonationPackage).where(
        DonationPackage.user_id == current_user.id)
        .order_by(DonationPackage.created_at.desc(), DonationPackage.id.desc()))).scalars()
    return [sluzba.balicek_out(p) for p in rows]


@router.get("/packages/{package_id}/preview", response_class=PlainTextResponse)
async def package_preview(package_id: int, current_user=Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    p = await _vlastni_balicek(db, current_user.id, package_id)
    if p.status != PKG_READY:
        raise _chyba(410, AppError.DONATION_PACKAGE_GONE, "Balíček už není k dispozici.",
                     p.reason_code)
    data = odchozi.precti(current_user.id, f"{p.donation_id}.preview.txt")
    if data is None:
        raise _chyba(410, AppError.DONATION_PACKAGE_GONE, "Náhled není k dispozici.", K.R_NEVIME)
    return PlainTextResponse(data.decode("utf-8"), media_type="text/plain; charset=utf-8")


@router.get("/packages/{package_id}/download")
async def package_download(package_id: int, current_user=Depends(get_current_user),
                           db: AsyncSession = Depends(get_db)):
    p = await _vlastni_balicek(db, current_user.id, package_id)
    if p.status != PKG_READY or not p.file_name:
        raise _chyba(410, AppError.DONATION_PACKAGE_GONE, "Balíček už není k dispozici.",
                     p.reason_code)
    data = odchozi.precti(current_user.id, p.file_name)
    if data is None:
        raise _chyba(410, AppError.DONATION_PACKAGE_GONE, "Soubor balíčku chybí.", K.R_NEVIME)
    p.downloaded_at = datetime.now(timezone.utc)
    await db.commit()
    return Response(content=data, media_type="application/octet-stream",
                    headers={"Content-Disposition": f'attachment; filename="{p.file_name}"'})


@router.delete("/packages/{package_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_package(package_id: int, current_user=Depends(get_current_user),
                         db: AsyncSession = Depends(get_db)):
    p = await _vlastni_balicek(db, current_user.id, package_id)
    if p.status == PKG_BUILDING:
        raise _chyba(409, AppError.DONATION_ALREADY_BUILDING, "Balíček se právě staví.", K.R_BUILDING)
    odchozi.smaz(current_user.id, p.file_name)
    odchozi.smaz(current_user.id, f"{p.donation_id}.preview.txt")
    if p.status == PKG_READY:
        p.status, p.deleted_at = PKG_DELETED, datetime.now(timezone.utc)
    await db.commit()
    return Response(status_code=204)


@router.post("/revoke", response_model=DonationRevokeOut)
async def post_revoke(body: DonationRevokeIn, current_user=Depends(get_current_user),
                      db: AsyncSession = Depends(get_db)):
    if not body.confirm:
        raise _chyba(422, AppError.CONFIRMATION_REQUIRED, "Odvolání je potřeba potvrdit.")
    return await sluzba.odvolat(db, current_user.id)


# ─────────────────────────────────────── F9-S přijímací schránka (1.47.0) ──

@router.post("/packages/{package_id}/send", response_model=DonationSendOut)
async def send_package(package_id: int, current_user=Depends(get_current_user),
                       db: AsyncSession = Depends(get_db)):
    """Ruční „Odeslat teď“ / opakování (automat posílá sám). ⛔ Výjimka ven."""
    uid = current_user.id
    await _vlastni_balicek(db, uid, package_id)  # ⛔ cizí = 404
    rate_limit._check(f"donation_send:{uid}", 10, 3600)
    try:
        return await schranka.odesli_balicek(db, uid, package_id)
    except schranka.OdeslaniChyba as exc:
        raise _chyba(exc.status, AppError.DONATION_SEND_FAILED, exc.message, exc.reason_code)
    except Exception as exc:  # noqa: BLE001 — ⛔ obsah / klíč do logu
        await db.rollback()
        logger.error("donation.send_failed", user_id=uid, package_id=package_id,
                     error=type(exc).__name__)
        raise _chyba(502, AppError.DONATION_SEND_FAILED, "Odeslání se nepovedlo.", K.R_NEVIME)


@router.post("/revocation/send", response_model=DonationRevocationSendOut)
async def send_revocation(current_user=Depends(get_current_user),
                          db: AsyncSession = Depends(get_db)):
    """Odvolací zpráva do schránky + smazání ještě nevyzvednutých balíčků.
    ⭐ Funguje i při ``DONATION_ENABLED=false`` (odvolání vždy)."""
    uid = current_user.id
    rate_limit._check(f"donation_revocation_send:{uid}", 5, 3600)
    try:
        return await schranka.odesli_odvolani(db, uid)
    except schranka.OdeslaniChyba as exc:
        raise _chyba(exc.status, AppError.DONATION_SEND_FAILED, exc.message, exc.reason_code)
    except Exception as exc:  # noqa: BLE001
        await db.rollback()
        logger.error("donation.revocation_send_failed", user_id=uid, error=type(exc).__name__)
        raise _chyba(502, AppError.DONATION_SEND_FAILED, "Odeslání se nepovedlo.", K.R_NEVIME)


@router.get("/documents", response_model=DonationDocumentsOut)
async def get_documents(lang: str | None = Query(default=None, max_length=16),
                        current_user=Depends(get_current_user)):
    """Dokumenty k darování (``status="approved"`` = schválené, od 1. 12. 2026). Chybí jazyk ⇒ cs.
    ⭐ Funguje i při vypnutém darování."""
    return dokumenty.dokumenty(lang)
