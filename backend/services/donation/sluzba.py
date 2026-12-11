"""F9: orchestrace darování — stav, nastavení, náhled, zapnutí, stavba, odvolání.

🔴 H-6 (nesmí zpomalit běh): stavba balíčku běží na pozadí, ZIP + šifrování
v ``asyncio.to_thread``, globálně max 1 stavba naráz (semafor), čtení po
dávkách v READ ONLY transakci se ``statement_timeout='30s'``, celkový strop
``donation_build_timeout_s``. Selhání = ``donation_packages.status='failed'``
+ ``reason_code`` — ⛔ nikdy výjimka do jiné smyčky.
⭐ Souhlas se kontroluje na začátku stavby I těsně před zápisem souboru.
⛔ Tenhle modul nic neodesílá ven (odeslání do přijímací schránky dělá
``services/donation_schranka.py``, F9-S); výpočet dávky / IOB / alarmy beze změny.
"""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional

from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from models.donation import (
    IDENTITY_ACTIVE,
    KIND_DATA,
    KIND_REVOCATION,
    PKG_BUILDING,
    PKG_DELETED,
    PKG_DELETED_REVOKED,
    PKG_FAILED,
    PKG_READY,
    DonationIdentity,
    DonationPackage,
    DonationSettings,
)
from services.donation import FORMAT_VERSION
from services.donation import konfigurace as K
from services.donation.identita import (
    Tajemstvi,
    TajemstviNecitelne,
    aktivni_identita,
    dukaz_odvolani,
    nove_tajemstvi,
    odvolej,
    rozsifruj,
    zaloz_identitu,
)
from services.donation.kategorie import (
    JADRO,
    KATEGORIE,
    normalizuj_kategorie,
    vychozi_kategorie,
)
from services.donation.souhlas import (
    DATA_DONATION_PURPOSE,
    ma_souhlas_cyklu,
    ma_souhlas_darovani,
)
from utils.logging import get_logger

logger = get_logger(__name__)

R_NO_IDENTITY = "no_identity"  # ⚠️ doplněno k §7 (odvolání bez dřívější identity)
MAX_PULENI = 6

_semafory: dict[int, asyncio.Semaphore] = {}


def semafor() -> asyncio.Semaphore:
    """Globální Semafor(1) pro aktuální smyčku (testy mají smyčku na test)."""
    loop = asyncio.get_running_loop()
    s = _semafory.get(id(loop))
    if s is None:
        _semafory.clear()
        s = _semafory[id(loop)] = asyncio.Semaphore(1)
    return s


def _ted() -> datetime:
    return datetime.now(timezone.utc)


def _verze_backendu() -> Optional[str]:
    try:
        from build_info import BACKEND_VERSION

        return str(BACKEND_VERSION)
    except Exception:  # noqa: BLE001
        return None


# ─────────────────────────────────────────────────────────── čtení stavu ──

async def nastaveni(db: AsyncSession, user_id: int) -> Optional[DonationSettings]:
    return (await db.execute(
        select(DonationSettings).where(DonationSettings.user_id == user_id))).scalar_one_or_none()


async def _nastaveni_nebo_nove(db: AsyncSession, user_id: int) -> DonationSettings:
    s = await nastaveni(db, user_id)
    if s is None:
        # ⭐ F9-S (25. 10.): výchozí interval 1 den (server posílá 1× denně).
        s = DonationSettings(user_id=user_id, enabled=False, categories=vychozi_kategorie(),
                             interval_days=1, cursor={})
        db.add(s)
        await db.flush()
    return s


def balicek_out(p: DonationPackage) -> dict:
    return {
        "id": p.id, "donation_id": str(p.donation_id), "kind": p.kind, "status": p.status,
        "reason_code": p.reason_code, "trigger": p.trigger, "created_at": p.created_at,
        "ready_at": p.ready_at, "period_shifted": p.period_shifted, "counts": p.counts,
        "size_bytes": p.size_bytes, "sha256_short": (p.sha256 or "")[:16] or None,
        "downloaded_at": p.downloaded_at,
        # F9-S (0106): kdy balíček přijala schránka + poslední chyba (jen kód).
        "sent_at": getattr(p, "sent_at", None), "send_error": getattr(p, "send_error", None),
    }


def nastaveni_out(s: Optional[DonationSettings]) -> dict:
    if s is None:
        return {"enabled": False, "categories": vychozi_kategorie(), "interval_days": 1,
                "contact_email": None, "contact_opt_in": False, "share_household": False}
    return {
        "contact_email": getattr(s, "contact_email", None),
        "contact_opt_in": bool(getattr(s, "contact_opt_in", False)),
        "share_household": bool(getattr(s, "share_household", False)),
        "enabled": bool(s.enabled), "categories": normalizuj_kategorie(
            {k: v for k, v in (s.categories or {}).items() if k in KATEGORIE}, prisne=False),
        "interval_days": s.interval_days, "next_due_at": s.next_due_at,
        "last_package_at": s.last_package_at, "last_reason_code": s.last_reason_code,
        "adult_confirmed_at": s.adult_confirmed_at,
    }


async def _verze_souhlasu(db: AsyncSession, user_id: int) -> Optional[int]:
    from models.user_consent import UserConsent

    return (await db.execute(select(UserConsent.consent_version).where(
        UserConsent.user_id == user_id, UserConsent.purpose == DATA_DONATION_PURPOSE))).scalar()


async def _ma_data(db: AsyncSession, user_id: int) -> dict[str, Optional[bool]]:
    from services.donation.cteni import _modely

    modely = _modely()
    from models.iob_parametry import UserIobSetting
    from models.user_profile import UserProfile

    modely = {**modely, "user_profiles": UserProfile, "user_iob_settings": UserIobSetting}
    out: dict[str, Optional[bool]] = {}
    for key, kat in KATEGORIE.items():
        try:
            nalez = False
            for tab in kat.sloupce:
                cls = modely.get(tab)
                if cls is None:
                    continue
                r = (await db.execute(select(cls.id).where(cls.user_id == user_id).limit(1))).first()
                if r is not None:
                    nalez = True
                    break
            out[key] = nalez
        except Exception:  # noqa: BLE001 — nevíme ⇒ None (⛔ False)
            out[key] = None
    return out


async def stav(db: AsyncSession, user_id: int) -> dict:
    """``GET /donation/status`` — ⭐ nikdy výjimka (⇒ ``nevime``)."""
    server = K.dostupnost_serveru()
    schranka = K.schranka_nastavena()
    try:
        s = await nastaveni(db, user_id)
        ident = await aktivni_identita(db, user_id)
        souhlas = await ma_souhlas_darovani(db, user_id)
        verze = await _verze_souhlasu(db, user_id)
        posledni = (await db.execute(
            select(DonationPackage).where(DonationPackage.user_id == user_id)
            .order_by(DonationPackage.created_at.desc(), DonationPackage.id.desc()).limit(1)
        )).scalar_one_or_none()
        ma_data = await _ma_data(db, user_id)
        posledni_odeslani = (await db.execute(
            select(func.max(DonationPackage.sent_at)).where(
                DonationPackage.user_id == user_id, DonationPackage.kind == KIND_DATA))).scalar()
        if not server.available:
            kod = server.reason_code
        elif not souhlas:
            kod = K.R_CONSENT_MISSING
        elif s is None or not s.enabled:
            kod = K.R_USER_DISABLED
        elif posledni is not None and posledni.status == PKG_BUILDING:
            kod = K.R_BUILDING
        else:
            kod = (s.last_reason_code or K.R_OK)
        return {
            "available": server.available, "reason_code": kod,
            "enabled": bool(s and s.enabled),
            "consent": {"granted": souhlas, "version": verze},
            "identity": {
                "exists": ident is not None,
                "donor_id_short": str(ident.donor_id)[:8] if ident else None,
                "revocation_code_shown": bool(ident and ident.revocation_code_shown_at),
            },
            "settings": nastaveni_out(s),
            "last_package": balicek_out(posledni) if posledni else None,
            "next_due_at": s.next_due_at if s else None,
            "recipients": [{"label": p.label, "fingerprint_short": K.otisk_kratky(p.fingerprint)}
                           for p in server.recipients],
            "recipients_overridden_by_env": server.recipients_overridden_by_env,
            "format_version": FORMAT_VERSION,
            "categories_catalog": [
                {"key": k, "default": v.vychozi, "risk": v.riziko, "has_data": ma_data.get(k),
                 "required": k in JADRO}
                for k, v in KATEGORIE.items()],
            # F9-S (aditivní): schránka nastavená? kdy naposled odesláno, kdy příště.
            "dropbox_configured": schranka,
            "last_sent_at": posledni_odeslani,
            "next_send_after": (s.next_due_at if (schranka and server.available and s is not None
                                                  and s.enabled and souhlas) else None),
        }
    except Exception as exc:  # noqa: BLE001
        logger.error("donation.status_failed", user_id=user_id, error=type(exc).__name__)
        return {
            "available": False, "reason_code": K.R_NEVIME, "enabled": False,
            "consent": {"granted": False, "version": None},
            "identity": {"exists": False, "donor_id_short": None, "revocation_code_shown": False},
            "settings": nastaveni_out(None), "last_package": None, "next_due_at": None,
            "recipients": [], "recipients_overridden_by_env": False,
            "format_version": FORMAT_VERSION,
            "categories_catalog": [{"key": k, "default": v.vychozi, "risk": v.riziko,
                                    "has_data": None, "required": k in JADRO}
                                   for k, v in KATEGORIE.items()],
            "dropbox_configured": schranka, "last_sent_at": None, "next_send_after": None,
        }


# ──────────────────────────────────────────────── nastavení / zapnutí ──

async def household_id(session_factory: Callable) -> Optional[str]:
    """F9-S: náhodné ``household_id`` serveru (32 hex), vznikne JEDNOU (řádek
    ``id=1`` v ``donation_server``). ⭐ Čistě ``secrets`` — ⛔ IP / hostname.
    Chyba ⇒ ``None`` (klíč v manifestu chybí, stavba nespadne)."""
    import secrets

    from models.donation import DonationServer

    try:
        async with session_factory() as db:
            r = await db.get(DonationServer, 1)
            if r is None:
                if db.bind is not None and db.bind.dialect.name == "postgresql":
                    from sqlalchemy.dialects.postgresql import insert

                    await db.execute(insert(DonationServer).values(
                        id=1, household_id=secrets.token_hex(16)).on_conflict_do_nothing())
                else:
                    db.add(DonationServer(id=1, household_id=secrets.token_hex(16)))
                await db.commit()
                r = await db.get(DonationServer, 1, populate_existing=True)
            return r.household_id if r is not None else None
    except Exception as exc:  # noqa: BLE001
        logger.error("donation.household_id_failed", error=type(exc).__name__)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass
        return None


async def uloz_nastaveni(db: AsyncSession, user_id: int, categories: dict,
                         interval_days: int, *, contact_email: Optional[str] = None,
                         contact_opt_in: Optional[bool] = None,
                         share_household: Optional[bool] = None) -> dict:
    """``None`` u F9-S polí = beze změny (starší APK je neposílá ⇒ ⛔ přepsat).
    Změna se projeví od dalšího balíčku."""
    s = await _nastaveni_nebo_nove(db, user_id)
    s.categories = normalizuj_kategorie(categories)
    s.interval_days = int(interval_days)
    if contact_opt_in is not None:
        s.contact_opt_in = bool(contact_opt_in)
    if share_household is not None:
        s.share_household = bool(share_household)
    if not s.contact_opt_in:
        s.contact_email = None  # ⭐ vypnutý opt-in ⇒ e-mail pryč (⛔ potichu zůstat)
    elif contact_email is not None:
        s.contact_email = contact_email or None
    s.updated_at = _ted()
    if s.enabled and s.last_package_at is not None:
        s.next_due_at = s.last_package_at + timedelta(days=s.interval_days)
    await db.commit()
    return nastaveni_out(s)


class DarovaniChyba(Exception):
    def __init__(self, status: int, code: str, reason_code: Optional[str] = None):
        super().__init__(code)
        self.status, self.code, self.reason_code = status, code, reason_code


async def zapnout(db: AsyncSession, user_id: int, *, categories: dict, interval_days: int,
                  adult_and_own_data: bool, consent_version: str) -> dict:
    if not adult_and_own_data:
        raise DarovaniChyba(422, "adult_and_own_data_required")
    server = K.dostupnost_serveru()
    if not server.available:
        raise DarovaniChyba(409, "donation_unavailable", server.reason_code)
    if not await ma_souhlas_darovani(db, user_id):
        raise DarovaniChyba(409, "consent_missing", K.R_CONSENT_MISSING)
    verze = await _verze_souhlasu(db, user_id)
    if str(verze) != str(consent_version).split(".")[0]:
        raise DarovaniChyba(409, "consent_missing", K.R_CONSENT_MISSING)
    kategorie = normalizuj_kategorie(categories)
    ted = _ted()
    s = await _nastaveni_nebo_nove(db, user_id)
    s.enabled, s.categories, s.interval_days = True, kategorie, int(interval_days)
    s.adult_confirmed_at, s.enabled_at, s.updated_at = ted, ted, ted
    s.next_due_at = ted
    s.last_reason_code = None
    ident = await aktivni_identita(db, user_id)
    kod: Optional[str] = None
    if ident is None:
        ident, t = await zaloz_identitu(db, user_id)
        s.cursor = {}  # ⭐ nová identita = data od začátku (nový posun, nové UID)
        kod = t.revocation_code
        ident.revocation_code_shown_at = ted
        uz_ukazan = False
    elif ident.revocation_code_shown_at is None:
        try:
            kod = rozsifruj(ident.secret_enc).revocation_code
        except TajemstviNecitelne:
            raise DarovaniChyba(409, "donation_unavailable", K.R_IDENTITY_SECRET_UNREADABLE)
        ident.revocation_code_shown_at = ted
        uz_ukazan = False
    else:
        uz_ukazan = True
    # ⭐ F9-M: pásma věku a délky diabetu se ZMRAZÍ jednou pro identitu (M1, M2).
    try:
        from services.donation.subjekt import zmraz_pasma

        await zmraz_pasma(db, user_id, ident)
    except Exception as exc:  # noqa: BLE001 — bez pásem zapnutí nespadne (DK11 v balíčku)
        logger.error("donation.bands_freeze_failed", user_id=user_id, error=type(exc).__name__)
    await db.commit()
    return {"enabled": True, "donor_id": str(ident.donor_id), "revocation_code": kod,
            "revocation_code_already_shown": uz_ukazan, "next_due_at": s.next_due_at}


async def vypnout(db: AsyncSession, user_id: int) -> None:
    s = await _nastaveni_nebo_nove(db, user_id)
    s.enabled = False
    s.disabled_at = s.updated_at = _ted()
    await db.commit()


# ──────────────────────────────────────────────────────────── stavba ──

def _pokryti(pm) -> dict:
    from services.donation.model import D_GLUKOZA, D_SENZOR_START

    gl = sorted(u.cas.ms for u in pm.udalosti if u.druh == D_GLUKOZA)
    dny = {u.cas.iso[:10] for u in pm.udalosti if u.druh == D_GLUKOZA}
    mezery = sum(1 for a, b in zip(gl, gl[1:]) if b - a > 30 * 60 * 1000)
    return {"days_with_cgm": len(dny), "cgm_gaps_over_30_min": mezery,
            "sensor_changes": sum(1 for u in pm.udalosti if u.druh == D_SENZOR_START),
            "first": pm.period_from, "last": pm.period_to}


def sestav_soubory(model, tajemstvi: Tajemstvi, *, donation_id: str, donor_id: str,
                   package_seq: int, recipients: list[K.Prijemce],
                   contact_email: Optional[str] = None,
                   household_id: Optional[str] = None) -> tuple[dict[str, bytes], dict]:
    """ČISTÁ: model → soubory ZIPu (bez šifrování) + souhrn. Běží v ``to_thread``."""
    from services.donation.manifest import (
        json_bajty,
        popis_souboru,
        postav_manifest,
        postav_meta,
        sha256_hex,
    )
    from services.donation.nahled import postav_nahled
    from services.donation.nightscout import na_nightscout, pocet_zaznamu
    from services.donation.pseudonym import pseudonymizuj

    pm = pseudonymizuj(model, tajemstvi)
    objekty = na_nightscout(pm)
    objekty["meta.json"] = postav_meta(pm=pm, model=model, backend_version=_verze_backendu(),
                                       coverage=_pokryti(pm), contact_email=contact_email)
    soubory = {n: json_bajty(o) for n, o in objekty.items()}
    counts = {n.removesuffix(".json"): pocet_zaznamu(o) or 0
              for n, o in objekty.items() if n not in ("meta.json", "subject.json")}
    period = {"from": pm.period_from, "to": pm.period_to}
    nahled = postav_nahled(soubory, counts=counts, kategorie=pm.kategorie,
                           period_from=pm.period_from, period_to=pm.period_to).encode("utf-8")
    soubory["preview.txt"] = nahled
    manifest = postav_manifest(
        kind=KIND_DATA, donation_id=donation_id, donor_id=donor_id, package_seq=package_seq,
        period=period, kategorie=pm.kategorie, counts=counts,
        files=popis_souboru(soubory, objekty), preview_sha256=sha256_hex(nahled),
        withdrawal_proof=dukaz_odvolani(tajemstvi.revocation_code),
        recipients=[{"label": p.label, "fingerprint": p.fingerprint} for p in recipients],
        backend_version=_verze_backendu(), household_id=household_id)
    soubory["manifest.json"] = json_bajty(manifest)
    souhrn = {"counts": counts, "period": period, "manifest_sha256": sha256_hex(soubory["manifest.json"]),
              "preview_sha256": manifest["preview_sha256"], "missing": dict(model.meta_chybi),
              "dropped": dict(model.dropped)}
    return soubory, souhrn


async def _oznac(session_factory, package_id: int, status: str, reason: Optional[str],
                 user_id: int) -> None:
    try:
        async with session_factory() as db:
            p = await db.get(DonationPackage, package_id)
            if p is not None:
                p.status, p.reason_code = status, reason
            s = await nastaveni(db, user_id)
            if s is not None:
                s.last_reason_code = reason
                if status == PKG_FAILED and s.enabled:
                    # ⭐ Selhání neopakovat každý tik — další pokus za hodinu.
                    s.next_due_at = _ted() + timedelta(hours=1)
            await db.commit()
    except Exception as exc:  # noqa: BLE001
        logger.error("donation.mark_failed", package_id=package_id, error=type(exc).__name__)


async def zaloz_balicek(db: AsyncSession, user_id: int, trigger: str) -> Optional[DonationPackage]:
    """Řádek ``building`` (pro ruční stavbu vrací API hned 202)."""
    ident = await aktivni_identita(db, user_id)
    if ident is None:
        return None
    ident.package_seq = (ident.package_seq or 0) + 1
    p = DonationPackage(user_id=user_id, identity_id=ident.id, donation_id=uuid.uuid4(),
                        kind=KIND_DATA, status=PKG_BUILDING, trigger=trigger,
                        package_seq=ident.package_seq, format_version=FORMAT_VERSION)
    db.add(p)
    await db.commit()
    await db.refresh(p)
    return p


async def _cti_read_only(session_factory, user_id, kategorie, kurzor, limit, *,
                         pasma: Optional[dict] = None, cyklus_bez_souhlasu: bool = False):
    from services.donation.cteni import nacti_model

    async with session_factory() as db:
        try:
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                # READ ONLY jde nastavit jen jako PRVNÍ příkaz transakce
                # (čerstvá session); sdílená session (testy) ho přeskočí.
                if not db.in_transaction():
                    await db.execute(text("SET TRANSACTION READ ONLY"))
                await db.execute(text("SET LOCAL statement_timeout = '30s'"))
        except Exception:  # noqa: BLE001 — bez READ ONLY jen SELECT stejně
            pass
        try:
            return await nacti_model(db, user_id, kategorie, kurzor, limit_radku=limit,
                                     pasma=pasma, cyklus_bez_souhlasu=cyklus_bez_souhlasu)
        finally:
            await db.rollback()


async def _postav(user_id: int, trigger: str, package_id: Optional[int],
                  session_factory: Callable) -> str:
    from services.donation import odchozi
    from services.donation.balicek import (
        PrijemciNeplatni,
        SifrovaniNedostupne,
        rozbalena_velikost,
        sestav_balicek,
    )
    from services.donation.cteni import LIMIT_RADKU

    server = K.dostupnost_serveru()
    async with session_factory() as db:
        if package_id is None:
            if not server.available:
                return server.reason_code
            if not await ma_souhlas_darovani(db, user_id):
                return K.R_CONSENT_MISSING
            p = await zaloz_balicek(db, user_id, trigger)
            if p is None:
                return R_NO_IDENTITY
            package_id = p.id
        p = await db.get(DonationPackage, package_id)
        ident = await db.get(DonationIdentity, p.identity_id)
        s = await nastaveni(db, user_id)
        if not server.available:
            reason = server.reason_code
        elif not await ma_souhlas_darovani(db, user_id):
            reason = K.R_CONSENT_MISSING
        elif s is None or not s.enabled:
            reason = K.R_USER_DISABLED
        elif ident is None or ident.state != IDENTITY_ACTIVE:
            reason = K.R_REVOKED
        else:
            reason = None
        if reason is not None:
            await db.rollback()
            await _oznac(session_factory, package_id, PKG_FAILED, reason, user_id)
            return reason
        try:
            taj = rozsifruj(ident.secret_enc)
        except TajemstviNecitelne:
            await db.rollback()
            await _oznac(session_factory, package_id, PKG_FAILED,
                         K.R_IDENTITY_SECRET_UNREADABLE, user_id)
            return K.R_IDENTITY_SECRET_UNREADABLE
        kategorie = normalizuj_kategorie(
            {k: v for k, v in (s.categories or {}).items() if k in KATEGORIE}, prisne=False)
        kurzor = dict(s.cursor or {})
        donation_id, donor_id, seq = str(p.donation_id), str(ident.donor_id), p.package_seq or 1
        interval = s.interval_days
        # ⭐ F9-S: kontakt / rodina JEN při výslovném opt-in (jinak klíče chybí).
        kontakt = s.contact_email if (getattr(s, "contact_opt_in", False)
                                      and getattr(s, "contact_email", None)) else None
        sdilet_rodinu = bool(getattr(s, "share_household", False))
        # ⭐ F9-M: cyklus jen se ZVLÁŠTNÍM souhlasem (jinak efektivně vypnutý).
        cyklus_bez_souhlasu = False
        if kategorie.get("cycle") and not await ma_souhlas_cyklu(db, user_id):
            kategorie = {**kategorie, "cycle": False}
            cyklus_bez_souhlasu = True
        # ⭐ F9-M: pásma zmrazená v identitě (identita z doby před 1.47.0 ⇒ teď).
        from services.donation.subjekt import pasma_identity, zmraz_pasma

        if ident.bands_frozen_at is None:
            pasma = await zmraz_pasma(db, user_id, ident)
            await db.commit()
        else:
            pasma = pasma_identity(ident)
        await db.rollback()
    household = await household_id(session_factory) if sdilet_rodinu else None

    limit = LIMIT_RADKU
    for _pokus in range(MAX_PULENI):
        model, novy_kurzor = await _cti_read_only(session_factory, user_id, kategorie, kurzor, limit,
                                                  pasma=pasma,
                                                  cyklus_bez_souhlasu=cyklus_bez_souhlasu)
        soubory, souhrn = await asyncio.to_thread(
            sestav_soubory, model, taj, donation_id=donation_id, donor_id=donor_id,
            package_seq=seq, recipients=server.recipients, contact_email=kontakt,
            household_id=household)
        rozbaleno = rozbalena_velikost(soubory)
        if rozbaleno <= settings.donation_max_uncompressed_bytes:
            try:
                data = await asyncio.to_thread(sestav_balicek, soubory,
                                               [r.recipient for r in server.recipients])
            except SifrovaniNedostupne:
                await _oznac(session_factory, package_id, PKG_FAILED,
                             K.R_ENCRYPTION_UNAVAILABLE, user_id)
                return K.R_ENCRYPTION_UNAVAILABLE
            except PrijemciNeplatni:
                await _oznac(session_factory, package_id, PKG_FAILED,
                             K.R_RECIPIENTS_INVALID, user_id)
                return K.R_RECIPIENTS_INVALID
            if len(data) <= settings.donation_max_package_bytes:
                break
        limit = max(1, limit // 2)  # ⭐ půlení: zbytek dat jde dalším balíčkem
    else:
        await _oznac(session_factory, package_id, PKG_FAILED, K.R_TOO_LARGE, user_id)
        return K.R_TOO_LARGE

    import hashlib

    file_name = f"{donation_id}.gbdonation"
    async with session_factory() as db:
        # ⭐ Souhlas ZNOVU těsně před zápisem souboru.
        if not await ma_souhlas_darovani(db, user_id):
            await db.rollback()
            await _oznac(session_factory, package_id, PKG_FAILED, K.R_CONSENT_MISSING, user_id)
            return K.R_CONSENT_MISSING
        if odchozi.celkova_velikost() + len(data) > settings.donation_outbox_max_total_bytes:
            await _rotace(db, user_id, vynutit=True)
            if odchozi.celkova_velikost() + len(data) > settings.donation_outbox_max_total_bytes:
                await db.rollback()
                await _oznac(session_factory, package_id, PKG_FAILED, K.R_DISK_LOW, user_id)
                return K.R_DISK_LOW
        try:
            await asyncio.to_thread(odchozi.zapis_atomicky, user_id, file_name, data)
            await asyncio.to_thread(odchozi.zapis_atomicky, user_id,
                                    f"{donation_id}.preview.txt", soubory["preview.txt"])
        except odchozi.MaloMista:
            odchozi.smaz(user_id, file_name)
            await db.rollback()
            await _oznac(session_factory, package_id, PKG_FAILED, K.R_DISK_LOW, user_id)
            return K.R_DISK_LOW
        except odchozi.NelzeZapsat:
            odchozi.smaz(user_id, file_name)
            await db.rollback()
            await _oznac(session_factory, package_id, PKG_FAILED, K.R_OUTBOX_UNWRITABLE, user_id)
            return K.R_OUTBOX_UNWRITABLE
        try:
            p = await db.get(DonationPackage, package_id)
            s = await nastaveni(db, user_id)
            ted = _ted()
            p.status, p.reason_code, p.ready_at = PKG_READY, None, ted
            p.file_name, p.size_bytes = file_name, len(data)
            p.uncompressed_bytes = rozbalena_velikost(soubory)
            p.sha256 = hashlib.sha256(data).hexdigest()
            p.manifest_sha256, p.preview_sha256 = souhrn["manifest_sha256"], souhrn["preview_sha256"]
            p.counts, p.missing = souhrn["counts"], {**souhrn["missing"],
                                                     "dropped": souhrn["dropped"]}
            p.categories = kategorie
            p.period_shifted = souhrn["period"]
            p.period_from_utc, p.period_to_utc = model.period_from_utc, model.period_to_utc
            p.recipients = [{"label": r.label, "fingerprint": r.fingerprint}
                            for r in server.recipients]
            s.cursor = json.loads(json.dumps(novy_kurzor, default=str))
            s.last_package_at, s.last_reason_code = ted, K.R_OK
            s.next_due_at = ted + timedelta(days=interval)
            await db.flush()
            await _rotace(db, user_id)
            await db.commit()
        except Exception:
            await db.rollback()
            odchozi.smaz(user_id, file_name)
            odchozi.smaz(user_id, f"{donation_id}.preview.txt")
            raise
    logger.info("donation.package_ready", user_id=user_id, package_id=package_id,
                size=len(data))
    return K.R_OK


async def _rotace(db: AsyncSession, user_id: int, *, vynutit: bool = False) -> int:
    """Max ``donation_max_packages_per_user`` hotových datových balíčků; nejdřív
    stažené. Nestažený jen při ``vynutit`` (globální strop). ⇒ ``deleted/rotace``."""
    from services.donation import odchozi

    hotove = list((await db.execute(
        select(DonationPackage).where(DonationPackage.user_id == user_id,
                                      DonationPackage.status == PKG_READY,
                                      DonationPackage.kind == KIND_DATA)
        .order_by(DonationPackage.created_at.asc(), DonationPackage.id.asc()))).scalars())
    smazano = 0
    nadbytek = len(hotove) - settings.donation_max_packages_per_user
    kandidati = [p for p in hotove if p.downloaded_at is not None]
    if vynutit:
        kandidati += [p for p in hotove if p.downloaded_at is None]
        nadbytek = max(nadbytek, 1)
    for p in kandidati[:max(nadbytek, 0)]:
        if odchozi.smaz(user_id, p.file_name):
            odchozi.smaz(user_id, f"{p.donation_id}.preview.txt")
            p.status, p.reason_code, p.deleted_at = PKG_DELETED, K.R_ROTACE, _ted()
            smazano += 1
    await db.flush()
    return smazano


async def postav_balicek(user_id: int, trigger: str, package_id: Optional[int] = None,
                         session_factory: Optional[Callable] = None) -> str:
    """⭐ Jediný vstup stavby (plánovač i ruční). ⛔ Nikdy nevyhodí → ``reason_code``."""
    if session_factory is None:
        from database import AsyncSessionLocal

        session_factory = AsyncSessionLocal
    async with semafor():
        try:
            return await asyncio.wait_for(
                _postav(user_id, trigger, package_id, session_factory),
                timeout=settings.donation_build_timeout_s)
        except asyncio.TimeoutError:
            reason = K.R_TIMEOUT
        except Exception as exc:  # noqa: BLE001
            logger.error("donation.build_failed", user_id=user_id, error=type(exc).__name__)
            reason = K.R_NEVIME
    try:
        from services.donation import odchozi

        odchozi.uklid_tmp(user_id)
    except Exception:  # noqa: BLE001
        pass
    if package_id is None:
        try:
            async with session_factory() as db:
                p = (await db.execute(select(DonationPackage).where(
                    DonationPackage.user_id == user_id, DonationPackage.status == PKG_BUILDING)
                    .order_by(DonationPackage.id.desc()).limit(1))).scalar_one_or_none()
                package_id = p.id if p else None
        except Exception:  # noqa: BLE001
            package_id = None
    if package_id is not None:
        await _oznac(session_factory, package_id, PKG_FAILED, reason, user_id)
    return reason


# ───────────────────────────────────────────────────────────── náhled ──

async def nahled(db: AsyncSession, user_id: int, categories: Optional[dict]) -> dict:
    """``POST /donation/preview`` — celé počty přes COUNT, ukázka z posledních 24 h.

    ⛔ Nic se neukládá; funguje i při ``available=false`` (bez šifrování).
    Ukázka používá DOČASNÉ tajemství (jiný posun než skutečný dárce)."""
    from services.donation.cteni import SEKVENCNI, OKENKOVE, _modely, nacti_model
    from services.donation.manifest import json_bajty
    from services.donation.nahled import ODSTRANENO, postav_nahled
    from services.donation.nightscout import SOUBORY_KATEGORII, na_nightscout, pocet_zaznamu
    from services.donation.pseudonym import pseudonymizuj

    if categories is None:
        s = await nastaveni(db, user_id)
        categories = (s.categories if s else None) or {}
    kategorie = normalizuj_kategorie({k: v for k, v in categories.items() if k in KATEGORIE}
                                     if isinstance(categories, dict) else {}, prisne=False)
    cyklus_bez_souhlasu = False
    if kategorie.get("cycle") and not await ma_souhlas_cyklu(db, user_id):
        kategorie = {**kategorie, "cycle": False}
        cyklus_bez_souhlasu = True
    ident = await aktivni_identita(db, user_id)
    pasma = None
    if ident is not None and ident.bands_frozen_at is not None:
        from services.donation.subjekt import pasma_identity

        pasma = pasma_identity(ident)
    try:
        if db.bind is not None and db.bind.dialect.name == "postgresql":
            await db.execute(text("SET LOCAL statement_timeout = '10s'"))
    except Exception:  # noqa: BLE001
        pass
    modely = _modely()
    pocty_tab: dict[str, int] = {}
    for tab, kk in SEKVENCNI.items():
        if any(kategorie.get(k) for k in kk):
            cls = modely[tab]
            q = select(func.count()).select_from(cls).where(cls.user_id == user_id)
            if hasattr(cls, "is_deleted"):
                q = q.where(cls.is_deleted.is_(False))
            if hasattr(cls, "deleted_at"):
                q = q.where(cls.deleted_at.is_(None))
            pocty_tab[tab] = int((await db.execute(q)).scalar() or 0)
    for tab, (kat, _o) in OKENKOVE.items():
        if kategorie.get(kat):
            cls = modely[tab]
            pocty_tab[tab] = int((await db.execute(
                select(func.count()).select_from(cls).where(cls.user_id == user_id))).scalar() or 0)
    soubor_tabulek = {
        "entries": ("glucose_readings",),
        "treatments": ("insulin_doses", "meal_events", "rescue_events", "sensor_sessions",
                       "bolus_suggestions"),
        "devicestatus": ("iob_timeline",),
        "gb_alerts": ("notification_log", "missed_bolus_events"),
        "garmin": ("garmin_daily_data", "garmin_activities"),
        "oura": ("oura_daily_sleep", "oura_daily_readiness", "oura_heartrate"),
        "health_connect": ("health_connect_daily", "health_connect_hr_readings"),
        "body": ("weight_readings", "hba1c_readings"),
    }
    counts = {f: sum(pocty_tab.get(t, 0) for t in tabs) for f, tabs in soubor_tabulek.items()
              if f"{f}.json" in SOUBORY_KATEGORII
              and any(kategorie.get(k) for k in SOUBORY_KATEGORII[f"{f}.json"])}
    od = _ted() - timedelta(days=1)
    kurzor: dict[str, Any] = {t: {"do": (od + timedelta(days=7)).isoformat()} for t in OKENKOVE}
    model, _ = await nacti_model(db, user_id, kategorie, kurzor, limit_radku=2000, jen_od=od,
                                 pasma=pasma, cyklus_bez_souhlasu=cyklus_bez_souhlasu)
    model.udalosti = [u for u in model.udalosti if u.t_utc >= od]
    model.nahrobky = []
    model.denni = [d for d in model.denni if d.den >= od.date()]
    pm = pseudonymizuj(model, nove_tajemstvi())
    objekty = na_nightscout(pm)
    soubory = {n: json_bajty(o) for n, o in objekty.items()}
    text_nahledu = postav_nahled(
        soubory, counts={n.removesuffix(".json"): pocet_zaznamu(o) or 0 for n, o in objekty.items()
                         if n != "subject.json"},
        kategorie=kategorie, period_from=pm.period_from, period_to=pm.period_to)
    if "profile.json" in objekty:
        counts["profile"] = len(objekty["profile.json"])
    return {"counts": counts, "period": {"from": pm.period_from, "to": pm.period_to},
            "removed": list(ODSTRANENO), "preview_text": text_nahledu, "sample_window_days": 1}


# ─────────────────────────────────────────────────────────── odvolání ──

def _soubory_odvolani(donor_id: str, code: str, donation_id: str, recipients) -> dict[str, bytes]:
    from services.donation.manifest import json_bajty, popis_souboru, postav_manifest

    rev = {"format": "glucobite-donation", "format_version": FORMAT_VERSION,
           "kind": "revocation", "donor_id": donor_id, "revocation_code": code, "scope": "all"}
    soubory = {"revocation.json": json_bajty(rev)}
    manifest = postav_manifest(
        kind=KIND_REVOCATION, donation_id=donation_id, donor_id=donor_id, package_seq=1,
        period={"from": None, "to": None}, kategorie={}, counts={},
        files=popis_souboru(soubory, {}), preview_sha256=None,
        withdrawal_proof=dukaz_odvolani(code),
        recipients=[{"label": r.label, "fingerprint": r.fingerprint} for r in recipients],
        backend_version=_verze_backendu())
    soubory["manifest.json"] = json_bajty(manifest)
    return soubory


async def vyrob_odvolaci_balicek(db: AsyncSession, user_id: int, ident: DonationIdentity,
                                 code: Optional[str], *, trigger: str
                                 ) -> tuple[Optional[DonationPackage], Optional[str]]:
    """``.gbrevoke`` do odchozí složky + řádek ``kind='revocation'`` (⛔ commit).

    → (balíček, None) nebo (None, ``reason_code``). ⛔ Nikdy nevyhodí.
    Použije ``odvolat`` (při odvolání) i F9-S ``/revocation/send`` (doplnění,
    když při odvolání příjemci chyběli)."""
    from services.donation import odchozi
    from services.donation.balicek import sestav_balicek

    if code is None:
        return None, K.R_IDENTITY_SECRET_UNREADABLE
    prijemci, duvod = K.prijemci_pro_odvolani()
    if duvod is not None:
        return None, duvod
    donation_id = str(uuid.uuid4())
    try:
        soubory = _soubory_odvolani(str(ident.donor_id), code, donation_id, prijemci)
        data = await asyncio.to_thread(sestav_balicek, soubory, [r.recipient for r in prijemci])
        file_name = f"{donation_id}.gbrevoke"
        await asyncio.to_thread(odchozi.zapis_atomicky, user_id, file_name, data)
        import hashlib

        p = DonationPackage(
            user_id=user_id, identity_id=ident.id, donation_id=uuid.UUID(donation_id),
            kind=KIND_REVOCATION, status=PKG_READY, trigger=trigger,
            file_name=file_name, size_bytes=len(data), ready_at=_ted(),
            sha256=hashlib.sha256(data).hexdigest(), format_version=FORMAT_VERSION,
            recipients=[{"label": r.label, "fingerprint": r.fingerprint} for r in prijemci])
        db.add(p)
        await db.flush()
        return p, None
    except Exception as exc:  # noqa: BLE001 — kód i donor_id se vrátí ručně
        logger.error("donation.revocation_package_failed", user_id=user_id,
                     error=type(exc).__name__)
        return None, K.R_OUTBOX_UNWRITABLE


async def odvolat(db: AsyncSession, user_id: int) -> dict:
    """⭐ Funguje i při ``DONATION_ENABLED=false``. Souhlas → odvolán, darování
    vypnuto, čekající balíčky smazány, identita ``revoked``, ``.gbrevoke`` když
    jsou příjemci (jinak kód + ``donor_id`` k ručnímu odeslání, DK11)."""
    from services.consent_service import ConsentService
    from services.donation import odchozi

    await ConsentService(db).revoke(user_id, DATA_DONATION_PURPOSE, source="donation_revoke")
    ted = _ted()
    s = await nastaveni(db, user_id)
    if s is not None:
        s.enabled, s.disabled_at, s.updated_at = False, ted, ted
        s.last_reason_code = K.R_REVOKED
    cekajici = list((await db.execute(select(DonationPackage).where(
        DonationPackage.user_id == user_id, DonationPackage.kind == KIND_DATA,
        DonationPackage.status.in_((PKG_READY, PKG_BUILDING))))).scalars())
    smazano = 0
    for p in cekajici:
        if odchozi.smaz(user_id, p.file_name):
            odchozi.smaz(user_id, f"{p.donation_id}.preview.txt")
            p.status, p.reason_code, p.deleted_at = PKG_DELETED_REVOKED, K.R_REVOKED, ted
            smazano += 1
    ident = await aktivni_identita(db, user_id)
    if ident is None:
        await db.commit()
        return {"revoked": True, "deleted_packages": smazano, "revocation_package": None,
                "reason_code_if_null": R_NO_IDENTITY, "donor_id": None, "revocation_code": None}
    donor_id = str(ident.donor_id)
    try:
        code: Optional[str] = rozsifruj(ident.secret_enc).revocation_code
    except TajemstviNecitelne:
        code = None
    odvolej(ident)
    await db.flush()
    balicek, duvod = await vyrob_odvolaci_balicek(db, user_id, ident, code, trigger="revoke")
    await db.commit()
    return {"revoked": True, "deleted_packages": smazano,
            "revocation_package": balicek_out(balicek) if balicek else None,
            "reason_code_if_null": None if balicek else duvod,
            "donor_id": donor_id, "revocation_code": code}


async def due_uzivatele(db: AsyncSession, limit: int = 3) -> list[int]:
    res = await db.execute(
        select(DonationSettings.user_id).where(
            DonationSettings.enabled.is_(True), DonationSettings.next_due_at <= _ted())
        .order_by(DonationSettings.next_due_at.asc()).limit(limit))
    return [r[0] for r in res.all()]
