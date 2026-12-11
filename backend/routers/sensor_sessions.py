"""Sledování životnosti CGM senzoru — serverová ZÁLOHA sessions + LLU detekce.

GET    /api/v1/sensors/sessions            → seznam sessions current usera
GET    /api/v1/sensors/sessions/detected   → NÁVRH z LibreLinkUp (nezakládá nic!)
PUT    /api/v1/sensors/sessions            → upsert sady (idempotentně dle client_session_id)
DELETE /api/v1/sensors/sessions/{client_session_id} → soft delete (tombstone)

Návrh: ``docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md``.

PROČ: uživatel potřebuje před cestou vědět „mám s sebou vzít náhradní senzor,
nebo to počká domů?". Stav musí přežít výměnu telefonu → server (mobilní secure
storage se nepřenáší). Vzor 1:1 podle ``routers/pen_configs.py``.

⚠️ ZDROJ PRAVDY = MOBIL. Server na PUT bezvýhradně přepíše svůj řádek, na GET
jen vydá poslední nahlášený stav a NIKDY z těchhle sloupců nic klinicky
nepočítá (IOB/bolus/TDD je z insulin_doses; ingest glukózy má vlastní
SENSOR-ACTIVE GUARD v ``services/libre_link_up_poller.py``, kterého se tenhle
router ANI NEDOTKNE).

⚠️ PUT NEMAŽE sessions, které v těle chybí (jen upsert). Mobil posílá jen
posledních pár session; kdyby PUT mazal zbytek, přišli bychom o historii.
Mazání jde výhradně explicitním DELETE.

⚠️ /detected NIC NEZAKLÁDÁ. Vrací jen „LibreLinkUp hlásí senzor SN=… aktivovaný
v …" + příznak, jestli už takovou session máme. Založení je vždy akce uživatele
(potvrzení v mobilu) — konzistentní s pravidlem „u zásob se ptáme" (návrh §3a).

Multi-user od začátku: vše přes Depends(get_current_user), žádné hardcoded ID.
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Path, Query, status
from models.consent_purpose import ConsentPurpose
from utils.consent_gate import require_consent
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.libre_connection import LibreConnection
from models.sensor_session import SensorSession
from routers.auth import get_current_user
from services.sensor_lifetime import (
    MAX_DURATION_DAYS,
    MIN_DURATION_DAYS,
    clamp_duration_days,
    default_duration_days,
    evaluate,
    family_of,
)
from utils.logging import get_logger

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
_CONSENT_GATE = Depends(require_consent(ConsentPurpose.CARE_ANALYTICS.value))


logger = get_logger(__name__)

router = APIRouter(prefix="/sensors", tags=["sensors"])

#: Bezpečnostní strop na jeden PUT (reálně mobil posílá ≤ 10 posledních).
MAX_SESSIONS_PER_REQUEST = 50

#: Kolik sessions maximálně vydá GET (historie výměn se hodí, ale nemá růst).
DEFAULT_LIST_LIMIT = 20
MAX_LIST_LIMIT = 100

#: Tolerance pro „tuhle LLU aktivaci už mám zaznamenanou" (ruční zadání se
#: nikdy netrefí na minutu přesně — uživatel klikne o pár hodin později).
_DETECT_MATCH_WINDOW = timedelta(hours=12)


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Naive datetime → UTC (asyncpg neumí naive do timestamptz).

    Mobil posílá časy v UTC (``toUtc().toIso8601String()``), tohle je jen
    pojistka pro starší/cizí klienty, aby request neskončil 500.
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


# --------------------------------------------------------------------------- IO
class SensorSessionIn(BaseModel):
    client_session_id: str = Field(..., min_length=1, max_length=64)
    started_at: datetime
    expected_duration_days: int = Field(
        ..., ge=MIN_DURATION_DAYS, le=MAX_DURATION_DAYS
    )
    # ZÁMĚRNĚ volný string (ne Literal) — viz docstring modelu: neznámý typ
    # nesmí shodit PUT a přijít tak o zálohu session.
    sensor_type: Optional[str] = Field(None, max_length=50)
    source: str = Field("manual", max_length=20)
    sensor_serial: Optional[str] = Field(None, max_length=100)
    ended_at: Optional[datetime] = None
    supply_deducted: bool = False

    @field_validator("sensor_type")
    @classmethod
    def _norm_type(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip().lower()
        return v or None

    @field_validator("source")
    @classmethod
    def _norm_source(cls, v: str) -> str:
        v = (v or "").strip().lower()
        # Neznámou hodnotu radši normalizujeme na 'manual', než abychom
        # 422-ovali (fail-safe: horší je ztratit zálohu než mít nepřesný štítek).
        return v if v in ("manual", "auto_llu") else "manual"


class SensorSessionsPut(BaseModel):
    sessions: List[SensorSessionIn] = Field(..., max_length=MAX_SESSIONS_PER_REQUEST)


class SensorSessionResponse(BaseModel):
    client_session_id: str
    started_at: datetime
    expected_duration_days: int
    sensor_type: Optional[str] = None
    source: str
    sensor_serial: Optional[str] = None
    ended_at: Optional[datetime] = None
    supply_deducted: bool = False
    updated_at: Optional[datetime] = None
    # ── odvozené (server je jen POČÍTÁ pro pohodlí klienta a dashboardu) ──
    ends_at: datetime
    #: ⚠️ CELÉ 24h BLOKY (dolů), ne kalendářní dny — kdo to chce ukázat
    #: člověku, ať k tomu přidá `remaining_hours` a `ends_at` i s hodinou,
    #: jinak se to proti počítání podle kalendáře rozejde až o CELÝ DEN.
    remaining_days: int
    #: Zbývající celé hodiny (dolů); doplněk k `remaining_days`.
    remaining_hours: int = 0
    overdue_days: int
    #: 'ok' | 'ending' | 'overdue' — POZOR: ukončená session (ended_at) má 'ended'.
    state: str


class DetectedSensorResponse(BaseModel):
    """Návrh z LibreLinkUp. `available=False` = není co nabízet."""

    available: bool
    sensor_serial: Optional[str] = None
    activated_at: Optional[datetime] = None
    #: True = tuhle aktivaci už máme jako session (mobil se nemá ptát znovu).
    already_tracked: bool = False
    #: Předvyplněná délka podle typu (uživatel ji smí přepsat).
    suggested_duration_days: int = 14
    #: Proč není k dispozici — pro diagnostiku v UI/logu, ne pro uživatele.
    reason: Optional[str] = None


def _to_response(row: SensorSession) -> SensorSessionResponse:
    if row.ended_at is not None:
        # Ukončená session se neodpočítává — jen se archivuje.
        life = evaluate(row.started_at, row.expected_duration_days, now=row.ended_at)
        state = "ended"
        remaining_days = 0
        remaining_hours = 0
        overdue_days = 0
    else:
        life = evaluate(row.started_at, row.expected_duration_days)
        state = life.state
        remaining_days = life.remaining_days
        remaining_hours = life.remaining_hours
        overdue_days = life.overdue_days
    return SensorSessionResponse(
        client_session_id=row.client_session_id,
        started_at=row.started_at,
        expected_duration_days=int(row.expected_duration_days),
        sensor_type=row.sensor_type,
        source=row.source or "manual",
        sensor_serial=row.sensor_serial,
        ended_at=row.ended_at,
        supply_deducted=bool(row.supply_deducted),
        updated_at=row.updated_at,
        ends_at=life.ends_at,
        remaining_days=remaining_days,
        remaining_hours=remaining_hours,
        overdue_days=overdue_days,
        state=state,
    )


# ------------------------------------------------------------------- endpoints
@router.get(
    "/sessions",
    response_model=List[SensorSessionResponse],
    summary="Životnost senzoru — seznam sessions (nejnovější první)",
)
async def list_sensor_sessions(
    limit: int = Query(DEFAULT_LIST_LIMIT, ge=1, le=MAX_LIST_LIMIT),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[SensorSessionResponse]:
    """Sessions current usera (bez soft-smazaných), nejnovější první."""
    result = await db.execute(
        select(SensorSession)
        .where(
            SensorSession.user_id == current_user.id,
            SensorSession.is_deleted.is_(False),
        )
        .order_by(SensorSession.started_at.desc(), SensorSession.id.desc())
        .limit(limit)
    )
    return [_to_response(r) for r in result.scalars().all()]


@router.get(
    "/sessions/detected",
    response_model=DetectedSensorResponse,
    summary="Životnost senzoru — NÁVRH z LibreLinkUp (nic nezakládá)",
)
async def detected_sensor(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> DetectedSensorResponse:
    """Co o senzoru ví LibreLinkUp — jako NÁVRH k potvrzení, ne jako fakt.

    Zdroj: ``libre_connections.sensor_serial`` / ``sensor_activated_at``, které
    plní LLU poller z ``/llu/connections`` (pole ``sensor.sn`` / ``sensor.a``).
    Tenhle endpoint **jen čte DB** — žádné volání Abbott API, žádný zápis.

    Dexcom přes Share tohle nemá (Share vrací pouze glukózu), takže pro Dexcom
    zůstává ruční zadání vždy — proto se tu Dexcom vůbec neřeší.
    """
    conn = (
        await db.execute(
            select(LibreConnection).where(LibreConnection.user_id == current_user.id)
        )
    ).scalar_one_or_none()

    if conn is None:
        return DetectedSensorResponse(available=False, reason="no_libre_connection")
    activated = _as_utc(conn.sensor_activated_at)
    if activated is None:
        # Buď poller ještě neběžel, nebo Abbott u téhle connection ``sensor.a``
        # nevrací. Bez času aktivace se session odvodit NEDÁ → ruční zadání.
        return DetectedSensorResponse(
            available=False,
            sensor_serial=conn.sensor_serial,
            reason="no_activation_timestamp",
        )

    # Máme už session pro tenhle senzor? Shoda podle SÉRIA (spolehlivé), a když
    # sérium chybí, tak podle blízkosti času nasazení (ruční zadání se netrefí
    # na minutu).
    rows = (
        await db.execute(
            select(SensorSession).where(
                SensorSession.user_id == current_user.id,
                SensorSession.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    #
    # ⚠️ SOUBĚŽNÉ SENZORY (8/2026): shoda PODLE ČASU se smí dívat jen na
    # senzory téže rodiny (+ ty bez určeného typu, což jsou starší záznamy).
    # Bez toho by stačilo nasadit Dexcom pár hodin před Librem a detekce Libre
    # by se navždy odmlčela („to už mám"), přestože o Libre senzoru appka nic
    # neví. Sérium shodu dělá vždycky — to je spolehlivé.
    already = False
    for row in rows:
        if conn.sensor_serial and row.sensor_serial == conn.sensor_serial:
            already = True
            break
        row_family = family_of(row.sensor_type)
        if row_family is not None and row_family != "libre":
            continue  # jiný senzor, jiná session
        started = _as_utc(row.started_at)
        if started is not None and abs(started - activated) <= _DETECT_MATCH_WINDOW:
            already = True
            break

    return DetectedSensorResponse(
        available=True,
        sensor_serial=conn.sensor_serial,
        activated_at=activated,
        already_tracked=already,
        # `sensor.w` z LLU ZÁMĚRNĚ nepoužíváme jako životnost — mobil ho
        # pozoroval jako 60 (= minuty warm-upu, ne dny) a poller ho taky
        # ignoruje (viz SENSOR_LIFETIME_DAYS v libre_link_up_poller).
        suggested_duration_days=default_duration_days("libre2plus"),
    )


@router.put(
    "/sessions",
    response_model=List[SensorSessionResponse],
    summary="Životnost senzoru — upsert sady (idempotentně dle client_session_id)",
    dependencies=[_CONSENT_GATE],
)
async def upsert_sensor_sessions(
    body: SensorSessionsPut,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> List[SensorSessionResponse]:
    """Upsert sessions z mobilu. Mobil = zdroj pravdy → přepisujeme svůj řádek.

    Idempotentní: opakovaný PUT se stejným tělem nic nezmění (kromě updated_at).
    Session, která v těle CHYBÍ, se nemaže (viz docstring modulu).
    """
    if not body.sessions:
        return []

    existing_rows = (
        await db.execute(
            select(SensorSession).where(SensorSession.user_id == current_user.id)
        )
    ).scalars().all()
    by_client_id = {r.client_session_id: r for r in existing_rows}

    now = datetime.now(timezone.utc)
    touched: list[SensorSession] = []
    created = 0

    for s in body.sessions:
        row = by_client_id.get(s.client_session_id)
        if row is None:
            row = SensorSession(
                user_id=current_user.id, client_session_id=s.client_session_id
            )
            db.add(row)
            by_client_id[s.client_session_id] = row
            created += 1
        started = _as_utc(s.started_at)
        # started_at je NOT NULL; _as_utc vrací None jen pro None vstup, který
        # pydantic nepustí — přesto fail-safe, ať nikdy neuložíme NULL.
        if started is not None:
            row.started_at = started
        row.expected_duration_days = clamp_duration_days(s.expected_duration_days)
        row.sensor_type = s.sensor_type
        row.source = s.source
        row.sensor_serial = s.sensor_serial
        row.ended_at = _as_utc(s.ended_at)
        row.supply_deducted = s.supply_deducted
        row.is_deleted = False
        row.updated_at = now
        touched.append(row)

    await db.commit()
    for row in touched:
        await db.refresh(row)

    logger.info(
        "sensor_session.upserted",
        user_id=current_user.id,
        count=len(touched),
        created=created,
    )
    return [_to_response(r) for r in touched]


@router.delete(
    "/sessions/{client_session_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Životnost senzoru — soft delete (tombstone)",
)
async def delete_sensor_session(
    client_session_id: str = Path(..., min_length=1, max_length=64),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Soft delete. Cizí/neexistující id = no-op (204) — tenant izolace přes
    ``user_id`` v predikátu, žádné prozrazení existence cizí session."""
    row = (
        await db.execute(
            select(SensorSession).where(
                SensorSession.user_id == current_user.id,
                SensorSession.client_session_id == client_session_id,
            )
        )
    ).scalar_one_or_none()
    if row is None or row.is_deleted:
        return
    row.is_deleted = True
    row.updated_at = datetime.now(timezone.utc)
    await db.commit()
    logger.info(
        "sensor_session.deleted",
        user_id=current_user.id,
        client_session_id=client_session_id,
    )
