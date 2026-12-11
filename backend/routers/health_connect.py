"""
Health Connect API endpoints.

POST /api/v1/health-connect/daily    — Save daily HC summary from Flutter
GET  /api/v1/health-connect/daily    — Get HC history (last N days)
GET  /api/v1/health-connect/daily/{date} — Get HC data for specific date
POST /api/v1/health-connect/heart-rate-batch — Save HR timeline points
GET  /api/v1/health-connect/heart-rate — Get HR timeline (last N hours)
"""
from datetime import date as date_type, datetime, timedelta, timezone
from typing import List

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.health_connect_daily import HC_DAILY_METRIKY, HealthConnectDaily
from models.health_connect_hr_reading import HealthConnectHRReading
from routers.auth import get_current_user
from schemas.health_connect import (
    HRBatchCreate,
    HRPointResponse,
    HealthConnectDailyCreate,
    HealthConnectDailyResponse,
)
from utils.health_connect_dedup import dedup_hr_points
from utils.time_utils import resolve_user_timezone, today_prague

# 🔴 AUD-07/2 (14. 9. 2026): souhlas se ZPRACOVANIM dat z tohoto zdroje.
#
# ⚠️ NEBLOKUJE, dokud `CONSENT_ENFORCED=False` (utils/consent_gate.py:49) —
# tohle je PRIPRAVA, ⛔ ne zapnuti. Zamek se zapina jednim registrem, az bude
# vynuceni hotove VSUDE.
#
# ⛔ ZAMERNE NENI na:
#   * `disconnect` / `DELETE` — *cestu VEN nikdy nezamykej.* Kdo odvolal
#     souhlas, se musi umet odpojit; jinak ho odvolani uvezni.
#   * `status` / `GET` cteni — clovek musi videt, v jakem stavu je, aby se
#     mohl rozhodnout.
#   * cokoli na ALARMOVE ceste glykemie — viz
#     `tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py`.
_CONSENT_GATE = Depends(require_consent(ConsentPurpose.THIRD_PARTY_INTEGRATIONS.value))


logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/health-connect", tags=["health-connect"])


@router.post(
    "/daily",
    summary="Save daily Health Connect summary",
    description="Upsert daily HC data for the given date. Called by Flutter after HC fetch.",
    dependencies=[_CONSENT_GATE],
)
async def save_daily(
    data: HealthConnectDailyCreate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # AUD8-042 (2026-08-04): jeden atomicky UPSERT misto SELECT → if → INSERT.
    #
    # PROC: denni HC souhrn posilaji DVA nezavisle isolaty (popredi + background
    # sluzba). Kdyz se trefily do stejneho okamziku, oba SELECTy nenasly nic a
    # oba se pokusily INSERTovat → v produkci na tom druhy zapis spadl na
    # unique constraintu ``uq_health_connect_daily_user_date`` (migrace 0007),
    # tj. 500 a ztraceny sync; v testovacim schematu (create_all), kde constraint
    # az dosud nebyl v modelu, by naopak vznikl DRUHY RADEK na tyz den a
    # ``scalar_one_or_none()`` v GET by pak hazel MultipleResultsFound.
    # ON CONFLICT DO UPDATE resi obe varianty a dela z endpointu idempotentni
    # operaci: N-krat poslany tyz den = jeden radek se stejnym obsahem.
    #
    # SEMANTIKA SLOUCENI ZUSTAVA STEJNA jako u puvodniho kodu: prepisujeme jen
    # pole, ktera prisla NEprazdna (``COALESCE(excluded.x, tabulka.x)``).
    # Zamerne — klient posila ``null`` u metriky, kterou zrovna neumi zmerit
    # (napr. kdyz je pro kroky preferovany Garmin CIQ), a to NESMI vymazat
    # drive ulozenou hodnotu.
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    record_date = date_type.fromisoformat(data.date)
    payload = data.model_dump(exclude={"date"})
    # ⭐ N19 (run5, 31. 10. 2026; DK11 chybějící ≠ 0): den BEZ JEDINÉ hodnoty
    # (telefon bez oprávnění Health Connect posílá samé `null`) se ⛔ neukládá —
    # jinak by se počítal jako „den s daty". Na existující řádek by takový
    # zápis stejně nic nezměnil (COALESCE níž), takže se jen nezakládá nový.
    if not any(payload.get(pole) is not None for pole in HC_DAILY_METRIKY):
        return {"status": "empty", "date": data.date}
    now_utc = datetime.now(timezone.utc)

    stmt = pg_insert(HealthConnectDaily).values(
        user_id=current_user.id,
        date=record_date,
        updated_at=now_utc,
        **payload,
    )
    # `source` ma NOT NULL + server_default, takze COALESCE nepotrebuje;
    # vsechna ostatni pole jsou nullable → merge pres COALESCE.
    merge_columns = {
        name: func.coalesce(getattr(stmt.excluded, name), getattr(HealthConnectDaily, name))
        for name in payload
        if name != "source"
    }
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "date"],
        set_={
            **merge_columns,
            "source": stmt.excluded.source,
            "updated_at": now_utc,
        },
    )
    await db.execute(stmt)
    await db.commit()
    return {"status": "saved", "date": data.date}


@router.get(
    "/daily/{date}",
    response_model=HealthConnectDailyResponse,
    summary="Get HC data for a specific date",
)
async def get_daily(
    date: str,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    record_date = date_type.fromisoformat(date)
    result = await db.execute(
        select(HealthConnectDaily).where(
            HealthConnectDaily.user_id == current_user.id,
            HealthConnectDaily.date == record_date,
        )
    )
    record = result.scalar_one_or_none()
    if not record:
        raise HTTPException(status_code=404, detail="No HC data for this date")
    return HealthConnectDailyResponse(
        date=record.date.isoformat(),
        steps=record.steps,
        sleep_duration_seconds=record.sleep_duration_seconds,
        sleep_deep_seconds=record.sleep_deep_seconds,
        sleep_rem_seconds=record.sleep_rem_seconds,
        sleep_light_seconds=record.sleep_light_seconds,
        resting_heart_rate=record.resting_heart_rate,
        avg_heart_rate=record.avg_heart_rate,
        avg_spo2=record.avg_spo2,
        calories=record.calories,
        data_sources=record.data_sources,
        source=record.source,
        updated_at=record.updated_at.isoformat() if record.updated_at else None,
    )


@router.get(
    "/daily",
    response_model=List[HealthConnectDailyResponse],
    summary="Get HC history (last N days)",
)
async def get_daily_history(
    days: int = Query(default=30, ge=1, le=365),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # TIMEZONE-FIX D5 2026-07: lokální dnešek, ne serverový (UTC) den — jinak
    # krátce po půlnoci vrací okno posunuté o den (date column = lokální den).
    # TZ-PACIENT (2026-09-22): lokální = zóna PACIENTA z profilu, ne natvrdo
    # Praha. ⛔ Žádný nový mechanismus — `resolve_user_timezone` je jediné
    # místo, které o zóně rozhoduje. Fail-safe: profil bez zóny → Europe/Prague
    # → okno BEZE ZMĚNY oproti dnešku.
    since = today_prague(await resolve_user_timezone(db, current_user.id)) - timedelta(days=days)
    result = await db.execute(
        select(HealthConnectDaily)
        .where(
            HealthConnectDaily.user_id == current_user.id,
            HealthConnectDaily.date >= since,
        )
        .order_by(HealthConnectDaily.date.desc())
    )
    records = result.scalars().all()
    return [
        HealthConnectDailyResponse(
            date=r.date.isoformat(),
            steps=r.steps,
            sleep_duration_seconds=r.sleep_duration_seconds,
            sleep_deep_seconds=r.sleep_deep_seconds,
            sleep_rem_seconds=r.sleep_rem_seconds,
            sleep_light_seconds=r.sleep_light_seconds,
            resting_heart_rate=r.resting_heart_rate,
            avg_heart_rate=r.avg_heart_rate,
            avg_spo2=r.avg_spo2,
            calories=r.calories,
            data_sources=r.data_sources,
            source=r.source,
            updated_at=r.updated_at.isoformat() if r.updated_at else None,
        )
        for r in records
    ]


# ─── M139: Heart rate timeline ──────────────────────────────────────

@router.post(
    "/heart-rate-batch",
    summary="Save HR timeline points from Health Connect",
    dependencies=[_CONSENT_GATE],
)
async def save_hr_batch(
    data: HRBatchCreate,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # C3 (AUDIT-CODEX-2 2026-07): jediný bulk INSERT ... ON CONFLICT DO NOTHING
    # místo N+1 (per-bod SELECT + add). Počet bodů je zastropovaný ve schématu
    # (HRBatchCreate.points max_length=2000). Duplicity (uq_hc_hr_user_timestamp
    # — ať už v DB, nebo uvnitř batche) se idempotentně přeskočí; jeden
    # duplicitní bod tak NESHODÍ celý batch (dřív by second-writer spadl na
    # unique constraintu při commitu).
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    total = len(data.points)
    if total == 0:
        return {
            "status": "saved",
            "saved": 0,
            "skipped": 0,
            "in_batch_duplicates": 0,
            "in_batch_conflicts": 0,
        }

    # TIMEZONE-FIX D1 2026-07: normalizuj na UTC PŘED uložením do timestamptz
    # (viz HRPoint).
    # AUD8-042 (2026-08-04): dedup uvnitř batche už NENÍ "první v poli vyhrává"
    # (to bylo závislé na pořadí, které poslal mobil — dva stejné importy mohly
    # uložit jinou hodnotu). Vítěz se vybírá deterministicky podle zdroje,
    # a KOLIZE (stejná minuta, jiná hodnota — typicky hodinky vs. telefon) se
    # počítají zvlášť a hlásí, aby ztráta nebyla tichá. Detaily a zdůvodnění
    # klíče (proč NE `source` v unique) viz utils/health_connect_dedup.py.
    deduped, dedup_stats = dedup_hr_points(data.points)
    if dedup_stats.conflicts:
        logger.warning(
            "health_connect.hr_batch_conflicts",
            user_id=current_user.id,
            **dedup_stats.as_dict(),
        )
    rows = [
        {
            "user_id": current_user.id,
            "timestamp": point.timestamp,
            "heart_rate": point.heart_rate,
            "source": point.source,
        }
        for point in deduped
    ]

    stmt = (
        pg_insert(HealthConnectHRReading)
        .values(rows)
        .on_conflict_do_nothing(index_elements=["user_id", "timestamp"])
        .returning(HealthConnectHRReading.id)
    )
    # RETURNING vrátí jen SKUTEČNĚ vložené řádky (konflikty se přeskočí a
    # nevracejí) → saved = počet nových, skipped = zbytek (duplicity v batchi
    # i už existující (user_id, timestamp)).
    result = await db.execute(stmt)
    saved = len(result.fetchall())
    await db.commit()
    return {
        "status": "saved",
        "saved": saved,
        "skipped": total - saved,
        # AUD8-042: rozpad `skipped` — ať je z odpovědi poznat, jestli se
        # zahodila jen duplicita (bezpečné), nebo dvě RŮZNÉ hodnoty na tutéž
        # minutu (stojí za pozornost: dva zdroje měří totéž).
        "in_batch_duplicates": dedup_stats.exact_duplicates,
        "in_batch_conflicts": dedup_stats.conflicts,
    }


@router.get(
    "/heart-rate",
    response_model=List[HRPointResponse],
    summary="Get HR timeline (last N hours)",
)
async def get_hr_timeline(
    hours: int = Query(default=24, ge=1, le=168),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)
    result = await db.execute(
        select(HealthConnectHRReading)
        .where(
            HealthConnectHRReading.user_id == current_user.id,
            HealthConnectHRReading.timestamp >= since,
        )
        .order_by(HealthConnectHRReading.timestamp.asc())
    )
    return [
        HRPointResponse(
            timestamp=r.timestamp.isoformat(),
            heart_rate=r.heart_rate,
            source=r.source,
        )
        for r in result.scalars().all()
    ]
