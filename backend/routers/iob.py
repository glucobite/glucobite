"""
IOB (Insulin On Board) endpoints.

POST /api/v1/iob/recalculate — Retroactively calculate IOB timeline (async background).
    ⭐ C21 (2026-09-25): běží-li už přepočet, vrací ``{"status": "queued"}`` a
    požadavek se provede po doběhnutí (dřív ``already_running`` = zahozeno).
POST /api/v1/iob/recalculate-full — Full calculation from oldest dose (async background).
GET  /api/v1/iob/timeline — Get IOB timeline for charts.
GET  /api/v1/iob/nastaveni — ⭐ B7: parametry aktivního inzulinu uživatele.
PUT  /api/v1/iob/nastaveni — ⭐ B7: změna parametrů (meze, audit, přepočet −9 h).
GET  /api/v1/iob/nabeh-nanecisto — ⭐ B30.2 f1: 🔬 odhad náběhu z vlastních dat (jen čtení).
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.iob_timeline import IOBTimeline
from routers.auth import get_current_user
from services.recalc_invalidation import (
    _merge_pending,
    _running_recalculations,
    run_iob_recalc,
)
from utils.logging import get_logger

logger = get_logger(__name__)

router = APIRouter(prefix="/iob", tags=["iob"])

# M149c: Mutex — prevents parallel recalculations for the same user.
# In-memory set of user_ids currently being recalculated.
# ⭐ C21 (V2a-A3, Q13 A, 2026-09-25): mutex i fronta čekajících požadavků žijí
# v ``services.recalc_invalidation`` (jeden objekt pro router, hooky, sync
# push i pravidelnou kontrolu). Tady jen re-export kvůli zpětné kompatibilitě.
# Požadavek během běžícího přepočtu se ⛔ už nezahazuje („already_running"),
# ale zapamatuje a provede po doběhnutí (status „queued").
__all__ = ["router", "_running_recalculations"]


# ⛔ DoS STROP 2026-08-28: `from_timestamp` neměl DOLNÍ mez. `"1900-01-01"` =
# ~13 milionů iterací v background tasku na JEDINÉM uvicorn workeru
# (docker/Dockerfile --workers 1) → API stojí VŠEM, včetně cesty pro CGM data.
# Mutex `_running_recalculations` chrání jen před PARALELNÍMI přepočty téhož
# uživatele, ne před jedním nekonečným.
#
# ZÁMĚRNĚ CLAMP, NE ODMÍTNUTÍ: přepočet IOB je klinicky užitečná operace a
# 422 by ji klientovi rozbila. Starší hranice se jen utne a zaloguje —
# starší data stejně nemají na aktuální IOB vliv (nejdelší inzulín « 400 dní).
MAX_RECALC_WINDOW_DAYS = 90       # /iob/recalculate — inkrementální okno
MAX_FULL_RECALC_WINDOW_DAYS = 400  # /iob/recalculate-full — „od nejstarší dávky"
MAX_NEW_DOSE_TIMESTAMPS = 500      # tolik dávek nikdy nepřijde z jednoho skenu


def _floor_from_timestamp(value: Optional[datetime], max_days: int) -> Optional[datetime]:
    """Ořízne `from_timestamp` na `now - max_days`. Naivní čas bereme jako UTC
    (jinak by porovnání spadlo na TypeError a přepočet by tiše selhal)."""
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    floor = datetime.now(timezone.utc) - timedelta(days=max_days)
    if value < floor:
        logger.warning(
            "iob.recalculate.from_timestamp_clamped",
            requested=value.isoformat(), floor=floor.isoformat(),
        )
        return floor
    return value


class RecalculateRequest(BaseModel):
    from_timestamp: Optional[datetime] = None
    to_timestamp: Optional[datetime] = None
    new_dose_timestamps: Optional[List[datetime]] = Field(
        default=None, max_length=MAX_NEW_DOSE_TIMESTAMPS
    )

    @field_validator("from_timestamp")
    @classmethod
    def _clamp_from(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _floor_from_timestamp(v, MAX_RECALC_WINDOW_DAYS)


class IOBPointResponse(BaseModel):
    timestamp: datetime
    iob_value: float
    cgm_value: Optional[float] = None
    active_doses: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


class FullRecalculateRequest(BaseModel):
    from_timestamp: Optional[datetime] = None

    @field_validator("from_timestamp")
    @classmethod
    def _clamp_from(cls, v: Optional[datetime]) -> Optional[datetime]:
        return _floor_from_timestamp(v, MAX_FULL_RECALC_WINDOW_DAYS)


# ─── Background task wrappers ─────────────────────────────────────
# Přepočet si otevírá VLASTNÍ DB session (``run_iob_recalc`` v
# services/recalc_invalidation), protože request session je po odpovědi
# zavřená. Mutex brání paralelnímu běhu; ⭐ C21: souběžný požadavek se
# zapamatuje a provede po doběhnutí. M236b pen_subtypes se načítají tamtéž.

def _parse_dt(value) -> Optional[datetime]:
    if not value:
        return None
    return datetime.fromisoformat(value) if isinstance(value, str) else value


async def _bg_recalculate(user_id: int, request_data: dict):
    """Background task for /recalculate.

    ⭐ C21: deleguje na ``run_iob_recalc`` — běží-li už přepočet, požadavek
    se zapamatuje a provede po něm (dřív „skipped_mutex" = zahozeno).
    Chyba přepočtu se jen zaloguje (uvnitř ``run_iob_recalc``)."""
    logger.info("iob.bg_recalculate.start", user_id=user_id,
                new_doses=len(request_data.get("new_dose_timestamps", []) or []))
    new_timestamps = request_data.get("new_dose_timestamps")
    if new_timestamps:
        status = await run_iob_recalc(
            user_id, kind="new_doses",
            new_dose_timestamps=[_parse_dt(t) for t in new_timestamps],
            source="api",
        )
    else:
        now = datetime.now(timezone.utc)
        status = await run_iob_recalc(
            user_id, kind="window",
            from_time=_parse_dt(request_data.get("from_timestamp"))
            or (now - timedelta(hours=24)),
            to_time=_parse_dt(request_data.get("to_timestamp")) or now,
            source="api",
        )
    logger.info("iob.bg_recalculate.result", user_id=user_id, status=status)


async def _bg_recalculate_full(user_id: int, from_timestamp: Optional[str]):
    """Background task for /recalculate-full (⭐ C21: přes ``run_iob_recalc``)."""
    logger.info("iob.bg_full.start", user_id=user_id)
    status = await run_iob_recalc(
        user_id, kind="full", from_time=_parse_dt(from_timestamp), source="api_full",
    )
    logger.info("iob.bg_full.result", user_id=user_id, status=status)


def _queue_while_running(user_id: int, *, full: bool = False,
                         from_time: Optional[datetime] = None,
                         new_dose_timestamps: Optional[List[datetime]] = None) -> dict:
    """⭐ C21: přepočet už běží ⇒ požadavek zapamatovat (sloučené okno);
    běžící přepočet ho po doběhnutí provede. Dřív se zahodil."""
    if full:
        _merge_pending(user_id, full=True, full_from=from_time)
    elif new_dose_timestamps:
        _merge_pending(user_id, from_time=min(
            (t if t.tzinfo else t.replace(tzinfo=timezone.utc))
            for t in new_dose_timestamps))
    else:
        _merge_pending(user_id, from_time=from_time)
    logger.info("iob.recalculate.queued", user_id=user_id, full=full)
    return {
        "status": "queued",
        "message": "Recalculation in progress — request queued, will run after it",
    }


# ─── Endpoints ─────────────────────────────────────────────────────

@router.post(
    "/recalculate",
    status_code=202,
    summary="Retroactively calculate IOB timeline (background)",
    description=(
        "Starts IOB calculation in the background. Returns 202 immediately. "
        "Triggered after NFC pen scan when new insulin doses are available."
    ),
)
async def recalculate_iob(
    request: RecalculateRequest,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    user_id = current_user.id

    # M149c + ⭐ C21: běží-li přepočet, požadavek se zapamatuje (ne zahodí).
    # Bez `from_timestamp` a nových dávek = výchozí okno 24 h (jako _bg_recalculate).
    if user_id in _running_recalculations:
        return _queue_while_running(
            user_id,
            from_time=request.from_timestamp
            or (datetime.now(timezone.utc) - timedelta(hours=24)),
            new_dose_timestamps=request.new_dose_timestamps,
        )

    # Serialize request data for background task
    req_data = {}
    if request.new_dose_timestamps:
        req_data["new_dose_timestamps"] = [
            t.isoformat() for t in request.new_dose_timestamps
        ]
    if request.from_timestamp:
        req_data["from_timestamp"] = request.from_timestamp.isoformat()
    if request.to_timestamp:
        req_data["to_timestamp"] = request.to_timestamp.isoformat()

    background_tasks.add_task(_bg_recalculate, user_id, req_data)

    return {"status": "started", "message": "IOB recalculation started in background"}


@router.post(
    "/recalculate-full",
    status_code=202,
    summary="Full retroactive IOB calculation (background)",
    description=(
        "Calculates IOB from the oldest dose to now in the background. "
        "Used when adding a pen for the first time. May cover months."
    ),
)
async def recalculate_iob_full_endpoint(
    request: FullRecalculateRequest,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    user_id = current_user.id

    # M149c + ⭐ C21: běží-li přepočet, požadavek se zapamatuje (ne zahodí).
    if user_id in _running_recalculations:
        return _queue_while_running(
            user_id, full=True, from_time=request.from_timestamp)

    from_ts = request.from_timestamp.isoformat() if request.from_timestamp else None
    background_tasks.add_task(_bg_recalculate_full, user_id, from_ts)

    return {"status": "started", "message": "Full IOB recalculation started in background"}


@router.get(
    "/timeline",
    response_model=List[IOBPointResponse],
    summary="Get IOB timeline for charts",
    description="Returns IOB values with paired CGM readings for the last N hours.",
)
async def get_iob_timeline(
    hours: int = Query(default=24, ge=1, le=168),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)

    result = await db.execute(
        select(IOBTimeline)
        .where(
            IOBTimeline.user_id == current_user.id,
            IOBTimeline.timestamp >= since,
        )
        .order_by(IOBTimeline.timestamp.asc())
    )
    return result.scalars().all()


# ═════════════════════════════════════════════════════════════════════════════
# ⭐ B7 (medicínský audit 2026-10): parametry aktivního inzulinu uživatele
# GET  /api/v1/iob/nastaveni — efektivní hodnoty, předvolba, zdroj, meze, historie
# PUT  /api/v1/iob/nastaveni — změna (validace mezí na serveru, audit log)
# Admin část v dohledu ODLOŽENA (NOC-OTAZKY B31) — změnu „správcem" umí
# `services.iob_parametry.uloz_nastaveni(zdroj="spravce")`, endpoint zatím není.
# ═════════════════════════════════════════════════════════════════════════════

# B7.4 „Platnost změny": timeline se přepočítá od (změna − 9 h); body před
# změnou zůstanou (parametry se berou podle času, A6).
PREPOCET_PO_ZMENE_NASTAVENI = timedelta(hours=9)


class IobNastaveniPolozka(BaseModel):
    insulin_subtype: str = Field(..., min_length=1, max_length=50)
    dia_min: Optional[int] = Field(None, ge=0, le=10000)
    peak_min: Optional[int] = Field(None, ge=0, le=10000)


class IobNastaveniRequest(BaseModel):
    polozky: List[IobNastaveniPolozka] = Field(default_factory=list, max_length=12)
    # loop / aaps = předvolba (hodnoty doplní server, když chybí),
    # vlastni = posuvníky, vychozi = „Vrátit výchozí (jako Loop)" ze šablony.
    predvolba: str = Field("vlastni", pattern="^(loop|aaps|vlastni|vychozi)$")
    poznamka: Optional[str] = Field(None, max_length=500)


async def _locale_uzivatele(db: AsyncSession, user_id: int, request) -> str:
    from models.user_profile import UserProfile
    from utils.i18n import resolve_locale

    profile = (await db.execute(
        select(UserProfile).where(UserProfile.user_id == user_id)
    )).scalar_one_or_none()
    return resolve_locale(profile=profile, request=request)


@router.get(
    "/nastaveni",
    summary="B7: Parametry aktivního inzulinu uživatele",
    description=(
        "Efektivní DIA / vrchol účinku pro každý typ rychlého inzulinu, "
        "předvolba (loop / aaps / vlastni / prevzato), zdroj, meze a historie. "
        "Zdroj pravdy pro mobil (cache s `verze`)."
    ),
)
async def get_iob_nastaveni(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from services.iob_parametry import efektivni_iob_parametry, popis_nastaveni

    return popis_nastaveni(await efektivni_iob_parametry(db, current_user.id))


@router.get(
    "/nabeh-nanecisto",
    summary="B30.2 f1: odhad náběhu inzulinu z vlastních dat (🔬 nanečisto)",
    description=(
        "Nejnovější odhad doby náběhu (vrcholu účinku) pro každý typ rychlého "
        "inzulinu z čistých korekcí uživatele (ruční přepočet skriptem). "
        "Jen pro informaci — výpočet dávky ani aktivního inzulinu se nemění."
    ),
)
async def get_iob_nabeh_nanecisto(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """⭐ B30.2 fáze 1. ⛔ Nic nemění; chyba (např. migrace 0102 ještě
    neproběhla) ⇒ prázdný seznam s ``dostupne=False`` (DK11: appka řekne
    „nevím", ne 0) — obrazovka nastavení B7 na tomhle nezávisí."""
    from models.iob_parametry import IobNabehOdhad
    from services.iob_nabeh import popis_radku

    try:
        radky = (await db.execute(
            select(IobNabehOdhad)
            .where(IobNabehOdhad.user_id == current_user.id)
            .order_by(IobNabehOdhad.created_at.desc(), IobNabehOdhad.id.desc())
            .limit(60)
        )).scalars().all()
    except Exception as exc:  # noqa: BLE001 — informační endpoint nesmí shodit nic
        await db.rollback()
        logger.warning("iob.nabeh_nanecisto.nedostupne", user_id=current_user.id,
                       error=type(exc).__name__)
        return {"faze": "nanecisto", "dostupne": False, "odhady": []}
    nejnovejsi: dict = {}
    for r in radky:
        nejnovejsi.setdefault(r.insulin_subtype, r)
    return {
        "faze": "nanecisto",
        "dostupne": True,
        "odhady": [popis_radku(r) for r in nejnovejsi.values()],
    }


@router.put(
    "/nastaveni",
    summary="B7: Změna parametrů aktivního inzulinu",
    description=(
        "Meze: DIA 240–540 min po 15, vrchol Fiasp/Lyumjev 35–100 a ostatní "
        "50–120 min po 5, vrchol ≤ DIA/2 − 5. DIA pod 300 min se uloží s "
        "varováním. Nové hodnoty platí od okamžiku uložení; starší výpočty se "
        "nepřepisují."
    ),
)
async def put_iob_nastaveni(
    body: IobNastaveniRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    from services import iob_parametry as ip

    locale = await _locale_uzivatele(db, current_user.id, request)
    polozky = [
        (p.insulin_subtype.strip().lower(), p.dia_min, p.peak_min)
        for p in body.polozky
    ]
    if not polozky and body.predvolba == "vychozi":
        polozky = [(s, None, None) for s in ip.SUBTYPY]
    if body.predvolba in ("loop", "aaps"):
        predvolba = ip.SABLONA_V1 if body.predvolba == "loop" else ip.PREDVOLBA_AAPS
        if not polozky:
            polozky = [(s, None, None) for s in ip.SUBTYPY]
        polozky = [
            (s,
             d if d is not None else predvolba.get(s, {}).get("dia"),
             p if p is not None else predvolba.get(s, {}).get("peak"))
            for s, d, p in polozky
        ]
    if not polozky:
        raise HTTPException(status_code=422, detail={
            "kod": "iob_parametry_neplatne",
            "zprava": ("Chybí, co se má změnit." if locale.startswith(("cs", "sk"))
                       else "Nothing to change."),
            "chyby": [],
        })
    try:
        varovani, zmeny = await ip.uloz_nastaveni(
            db, current_user.id, polozky,
            predvolba=body.predvolba, zmenil_user_id=current_user.id,
            zdroj="uzivatel", poznamka=body.poznamka,
        )
    except ip.NeplatneParametry as exc:
        await db.rollback()
        chyby = [
            {"kod": k, "insulin_subtype": s,
             "zprava": ip.text_kodu(k, s, d, p, locale)}
            for k, s, d, p in exc.chyby
        ]
        raise HTTPException(status_code=422, detail={
            "kod": "iob_parametry_neplatne",
            "zprava": chyby[0]["zprava"] if chyby else "",
            "chyby": chyby,
        })
    await db.commit()

    if zmeny:
        logger.info("iob.nastaveni.zmena", user_id=current_user.id,
                    subtypy=[z["insulin_subtype"] for z in zmeny],
                    predvolba=body.predvolba)
        now = datetime.now(timezone.utc)
        background_tasks.add_task(
            run_iob_recalc, current_user.id, kind="window",
            from_time=now - PREPOCET_PO_ZMENE_NASTAVENI, to_time=now,
            source="iob_nastaveni",
        )

    out = ip.popis_nastaveni(await ip.efektivni_iob_parametry(db, current_user.id))
    out["varovani"] = [
        {"kod": k, "insulin_subtype": s, "zprava": ip.text_kodu(k, s, d, p, locale)}
        for k, s, d, p in varovani
    ]
    out["zmeneno"] = len(zmeny)
    return out
