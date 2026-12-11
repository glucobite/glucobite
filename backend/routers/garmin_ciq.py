"""Garmin Connect IQ — serverová strana widgetu.

WIDGET v1 (zůstává, dokud běží staré hodinky)
    POST /api/v1/garmin-ciq/data     — jedna aktuální hodnota, device token
    GET  /api/v1/garmin-ciq/latest   — poslední čtení (uživatelský JWT)
    GET  /api/v1/garmin-ciq/history  — řada pro grafy (uživatelský JWT)

WIDGET v2 (kontrakt ``garmin-widget/docs/API-KONTRAKT-WIDGET-V2.md``)
    POST /api/v1/garmin-ciq/pair-init    — ⭐ hodinky si vyžádají kód (BEZ auth)
    POST /api/v1/garmin-ciq/pair-lookup  — ⭐ appka JEN PŘEČTE model hodinek (JWT)
    POST /api/v1/garmin-ciq/pair-confirm — ⭐ appka párování dokončí (JWT)
    POST /api/v1/garmin-ciq/pair-poll    — ⭐ hodinky si vyzvednou token (BEZ auth)
    POST /api/v1/garmin-ciq/unpair       — ⭐ hodinky odvolají SVŮJ token (device token)
    POST /api/v1/garmin-ciq/pair-code  — ⚠️ ZASTARALÉ, viz níž
    POST /api/v1/garmin-ciq/pair       — ⚠️ ZASTARALÉ, viz níž
    POST /api/v1/garmin-ciq/batch      — dávkový idempotentní ingest (device token)
                                         vzorky + ⭐ dokončené AKTIVITY
    GET  /api/v1/garmin-ciq/current    — glykémie + IOB + ⭐ statistiky 24 h
                                         na displej (device token)

⭐ OTOČENÉ PÁROVÁNÍ (2026-08-27, migrace 0077)
----------------------------------------------
Původní směr „appka vydá kód → hodinky ho zkonzumují" počítal s tím, že se kód
zadá v **App Settings widgetu v Garmin Connect Mobile**. To u **SIDELOADOVANÉ**
Connect IQ aplikace vůbec nejde — nepublikovaná appka se v Garmin Connect
Mobile neobjeví, takže App Settings nemá a kód není kam zadat.

Směr je proto otočený jako u párování televize: hodinky zobrazí kód, uživatel
ho opíše v appce. Podrobnosti a ⚠️ **varování o útoku podstrčeným kódem** jsou
u sekce 2b níž. Staré ``/pair-code`` + ``/pair`` **zůstávají beze změny
funkce** kvůli už rozdaným widgetům.

⛔ ``/pair-claim`` **ZRUŠEN** (2026-08-27, druhá vlna). Sváděl model hodinek
i svázání s účtem do jednoho volání, takže appka se uživatele mohla zeptat
„Spárovat tyhle hodinky?" až POTOM, co server párování dokončil — „Zrušit"
neodvolalo nic. Nahradily ho ``/pair-lookup`` (jen čte) + ``/pair-confirm``
(teprve váže). Zpětná kompatibilita se neřešila: otočené párování ještě nikde
neběželo (widget ho neuměl a appka s ním nebyla vydaná), takže jediné, co by
alias zachoval, je právě ta vada.

⭐ AKTIVITY (2026-08-26)
------------------------
``/batch`` přijímá kromě ``metrics`` i blok ``activities`` — intervaly
dokončených tréninků. Je to jediná osa, podle které se dá CGM křivka nakrájet
na „při sportu" a „po sportu": aerobní zátěž glykémii sráží (hypo umí přijít
i hodiny po skončení), anaerobní ji zvedá, a z holé křivky se to od sebe
oddělit nedá. Ukládá se do ``garmin_activities`` (migrace 0076).

⛔ Ani z aktivit nesmí vzniknout doporučení k dávkování. Report je popisuje,
nic víc.

⚠️ ``/data`` se **NESMÍ ZRUŠIT**. Widget v2 na něj padá zpátky, když ``/batch``
vrátí 404 (tj. při nasazení hodinek dřív než serveru), a hlavně na něm běží
staré widgety, které se samy neaktualizují.

⛔ HODINKY JSOU DISPLEJ, NE BUDÍK
---------------------------------
Z ničeho v tomhle souboru nesmí vzniknout alarm ani dávka:
  * alarmy zůstávají výhradně na telefonu (spolehlivé doručení, dedup,
    per-source brána) — ``/current`` je jednosměrné čtení a nic nespouští,
  * ``iob_u`` je informativní; kalkulačka dávky je jinde a hodinky do ní
    nevstupují,
  * ``stale`` říká hodinkám, že číslo je staré. Zastaralá glykémie tvářící se
    jako čerstvá je nebezpečnější než žádná.

⭐⛔ STATISTIKY NA ``/current`` SE SDÍLÍ S REPORTEM (2026-08-27, kontrakt v1.7)
------------------------------------------------------------------------------
``/current`` vrací i blok ``stats`` (TIR / % nízko / % vysoko / průměr / počet
měření za 24 h) a cílové rozmezí uživatele. Celý výpočet je v
``services/cgm_window_stats.py`` a **volá tytéž funkce jako report pro lékaře**
(``glucose_stats.glucose_band_percentages`` + filtr kvality
``cgm_ingest_guard.stats_exclusion_clause``).

⛔ Kdyby hodinky ukázaly jiný TIR než dokument, který jde doktorce, je to horší,
než kdyby neukazovaly nic. Tenhle typ chyby v projektu **už byl** (AUD8-004 —
dvě různé definice TIR v jednom reportu). ⛔ Nikdy sem nepsat vlastní výpočet
pásem ani vlastní podmínku nad ``quality_flag``.
"""
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings
from database import get_db
from middleware.rate_limit import (
    garmin_pair_code_rate_limit,
    garmin_pair_confirm_rate_limit,
    garmin_pair_init_rate_limit,
    garmin_pair_lookup_rate_limit,
    garmin_pair_poll_rate_limit,
    garmin_pair_rate_limit,
    garmin_pair_user_limit,
    garmin_unpair_rate_limit,
)
from models.garmin_ciq_sample import GarminCiqSample
from models.garmin_realtime_reading import GarminRealtimeReading
from models.user import User
from models.user_app_settings import UserAppSettings
from models.user_profile import UserProfile
from repositories.glucose_reading_repo import GlucoseReadingRepository
from routers.auth import get_current_user, get_current_user_device
from services import (
    cgm_source_priority,
    cgm_window_stats,
    device_token_service,
    garmin_pair_service,
)
from services import garmin_ciq_reject_stats as _reject_stats
from utils.errors import AppError
from utils.logging import get_logger
from utils.time_utils import safe_zoneinfo

logger = get_logger(__name__)

router = APIRouter(prefix="/garmin-ciq", tags=["garmin-ciq"])

bearer_scheme = HTTPBearer(auto_error=False)


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v1 — jedna hodnota (ZŮSTÁVÁ)
# ═══════════════════════════════════════════════════════════════════════════

class GarminCIQDataRequest(BaseModel):
    """Data payload from Garmin widget."""
    heart_rate: Optional[int] = None
    body_battery: Optional[int] = None
    stress: Optional[int] = None
    steps: Optional[int] = None
    timestamp: Optional[int] = None  # Unix timestamp (seconds since 1970-01-01)


@router.post(
    "/data",
    summary="Receive Garmin CIQ widget data",
    description=(
        "Stores realtime sensor data pushed from Garmin Connect IQ widget. "
        "Data includes heart rate, body battery, stress, and steps. "
        "⚠️ LEGACY (widget v1) — nesmí zmizet, dokud běží staré widgety; "
        "widget v2 sem padá zpátky, když /batch vrátí 404."
    ),
)
async def receive_ciq_data(
    data: GarminCIQDataRequest,
    # B4 (2026-07): JEDINÝ endpoint, který legitimně jede na device token
    # (hodinky/CIQ widget pushnou realtime data). Proto get_current_user_device,
    # který device token akceptuje. Read endpointy /latest a /history zůstávají
    # na get_current_user (device token tam = 401).
    current_user=Depends(get_current_user_device),
    db: AsyncSession = Depends(get_db),
):
    # Garmin Time.now().value() returns Unix timestamp directly
    # (seconds since 1970-01-01 00:00:00 UTC). No epoch offset needed.
    if data.timestamp is not None and data.timestamp > 0:
        ts = datetime.fromtimestamp(data.timestamp, tz=timezone.utc)
    else:
        ts = datetime.now(timezone.utc)

    # AUD8-028 (2026-08): IDEMPOTENTNÍ zápis. Hodinky při ztrátě spojení
    # tentýž vzorek pushnou znovu; slepý INSERT dělal duplicitní řádky, které
    # zkreslovaly denní agregaci (AVG stresu) a nafukovaly tabulku. Od migrace
    # 0063 je (user_id, timestamp) UNIQUE → ON CONFLICT DO UPDATE.
    # COALESCE(EXCLUDED.x, current) = pozdější, částečný push nikdy nepřepíše
    # už uloženou hodnotu na NULL.
    await _upsert_realtime_rows(
        db,
        current_user.id,
        {
            ts: {
                "heart_rate": data.heart_rate,
                "body_battery": data.body_battery,
                "stress": data.stress,
                "steps": data.steps,
            }
        },
    )
    await db.commit()

    return {"status": "saved", "timestamp": ts.isoformat()}


#: Sloupce ``garmin_realtime_readings``, které nese widget (v1 i v2).
#: ⛔ JEDINÝ seznam — čte ho ``/latest`` i ``_upsert_realtime_rows``. Dva
#: seznamy by se rozešly a projevilo by se to jako „metrika, která se zapisuje,
#: ale nikde není vidět" (přesně to se stalo u v2, viz níž).
REALTIME_COLUMNS = ("heart_rate", "body_battery", "stress", "steps")

#: Jak daleko zpět ``/latest`` hledá poslední hodnotu KAŽDÉ metriky zvlášť.
#: Shodné s ``MAX_SAMPLE_AGE`` (nejstarší vzorek, který ingest vůbec přijme) —
#: starší hodnota se v téhle tabulce z widgetu objevit nemůže. Okno zároveň
#: dotaz OHRANIČUJE: bez něj by u metriky, kterou uživatel nikdy neměl, index
#: ``(user_id, timestamp)`` doskenoval celou jeho historii.
LATEST_LOOKBACK = timedelta(hours=48)

#: Jak daleko od NEJNOVĚJŠÍ hodnoty smí ležet metrika, aby se ještě dostala do
#: plochých polí odpovědi (``heart_rate``, ``body_battery``, …).
#:
#: ⚠️ Ta plochá pole jsou jediné, co umí PŘEDCHOZÍ verze appky, a ta k nim
#: zobrazuje JEDEN čas („před X min"). Bez tohohle stropu by karta mohla ukázat
#: tep starý den vedle kroků starých minutu a tvářit se, že obojí je z téže
#: chvíle. Se stropem je nadhodnocení čerstvosti ohraničené na 60 minut.
#: ⛔ Pro nové klienty je pravdivý blok ``metrics`` — tam má každá metrika
#: SVŮJ čas a žádný strop se neuplatňuje.
LATEST_LEGACY_MAX_SPREAD = timedelta(minutes=60)

#: ⭐ O3 A / T1-06 (majitel 29. 9. 2026): 4 VOLITELNÉ Garmin sloty na dashboardu
#: mobilu. Blok ``dashboard_metrics`` v ``/latest`` nese VŽDY všech 11 metrik,
#: které server přijímá (``BATCH_METRICS``; hlídá test), každou s VLASTNÍM
#: časem měření. Kontrakt: ``docs/tester1/KONTRAKT-GARMIN-METRIKY.md``.
#:
#: Klíč → (jednotka, druh, desetinná místa):
#:   * ``sample``    — okamžikové měření (čas = čas měření na hodinkách),
#:   * ``day_total`` — DNEŠNÍ součet z ``ActivityMonitor`` (čas = kdy hodinky
#:                     součet přečetly; patří ke dni toho času v místním čase),
#:   * ``avg_7d``    — klidový tep spočítaný Garminem (7denní průměr).
#: ⛔ Chybějící hodnota = ``null``, ⛔ NIKDY 0 (naměřená 0 ≠ chybějící).
#: ⛔ Starý tvar (ploché klíče + ``metrics``) se tím NEMĚNÍ — je to kontrakt
#: vydané APK; nový blok je čistě aditivní.
DASHBOARD_METRICS: Dict[str, tuple[str, str, int]] = {
    "heart_rate": ("bpm", "sample", 0),
    "body_battery": ("score", "sample", 0),
    "stress": ("score", "sample", 0),
    "steps": ("steps", "day_total", 0),
    "resting_heart_rate": ("bpm", "avg_7d", 0),
    "calories": ("kcal", "day_total", 0),
    "floors": ("floors", "day_total", 0),
    "active_minutes": ("min", "day_total", 0),
    "respiration": ("breaths/min", "sample", 1),
    "spo2": ("%", "sample", 0),
    "distance": ("m", "day_total", 0),
}


def _as_utc_dt(dt: datetime) -> datetime:
    """SQLite (testy) vrací naivní čas; produkční PostgreSQL aware. Obojí = UTC."""
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def _latest_samples_per_metric(
    db: AsyncSession, user_id: int, metrics, *, since: datetime
) -> Dict[str, tuple[datetime, float]]:
    """Poslední vzorek KAŽDÉ metriky z ``garmin_ciq_samples`` (napříč zařízeními).

    Dva dotazy: ``MAX(timestamp)`` per metrika v okně, pak hodnoty na těch
    časech. Okno (``since``) je povinné — stejně jako u ``_latest_per_metric``
    nesmí dotaz doskenovat celou historii uživatele.
    """
    metrics = list(metrics)
    if not metrics:
        return {}
    newest = (
        await db.execute(
            select(GarminCiqSample.metric, func.max(GarminCiqSample.timestamp))
            .where(
                GarminCiqSample.user_id == user_id,
                GarminCiqSample.metric.in_(metrics),
                GarminCiqSample.timestamp >= since,
            )
            .group_by(GarminCiqSample.metric)
        )
    ).all()
    out: Dict[str, tuple[datetime, float]] = {}
    for metric, ts in newest:
        if ts is None:
            continue
        # Dvoje hodinky se stejným razítkem ⇒ deterministicky vyšší id (novější zápis).
        value = (
            await db.execute(
                select(GarminCiqSample.value)
                .where(
                    GarminCiqSample.user_id == user_id,
                    GarminCiqSample.metric == metric,
                    GarminCiqSample.timestamp == ts,
                )
                .order_by(GarminCiqSample.id.desc())
                .limit(1)
            )
        ).scalar()
        if value is not None:
            out[metric] = (_as_utc_dt(ts), value)
    return out


def _metric_value(raw, decimals: int):
    if raw is None:
        return None
    if decimals <= 0:
        return int(round(float(raw)))
    return round(float(raw), decimals)


async def _dashboard_metrics(
    db: AsyncSession,
    user_id: int,
    *,
    since: datetime,
    now: datetime,
    legacy: Dict[str, tuple[datetime, Any]],
) -> Dict[str, Dict[str, Any]]:
    """Blok ``dashboard_metrics`` (O3 A). ``legacy`` = 4 historické metriky
    z ``garmin_realtime_readings`` (tentýž zdroj jako ploché klíče ⇒ karta
    a sloty si ⛔ nemůžou odporovat); zbytek z ``garmin_ciq_samples``."""
    others = [m for m in DASHBOARD_METRICS if m not in REALTIME_COLUMNS]
    samples = await _latest_samples_per_metric(db, user_id, others, since=since)
    out: Dict[str, Dict[str, Any]] = {}
    for key, (unit, kind, decimals) in DASHBOARD_METRICS.items():
        hit = legacy.get(key) or samples.get(key)
        if hit is None or hit[1] is None:
            ts, value = None, None
        else:
            ts, value = _as_utc_dt(hit[0]), _metric_value(hit[1], decimals)
        out[key] = {
            "value": value,
            "measured_at": ts.isoformat() if ts is not None else None,
            # Hodinky smí být až 10 min napřed (MAX_CLOCK_SKEW) ⇒ ⛔ záporné stáří.
            "age_seconds": (
                max(0, int((now - ts).total_seconds())) if ts is not None else None
            ),
            "unit": unit,
            "kind": kind,
        }
    return out


async def _latest_per_metric(
    db: AsyncSession, user_id: int, *, since: datetime
) -> Dict[str, tuple[datetime, int, str]]:
    """Poslední NEPRÁZDNÁ hodnota každé metriky zvlášť.

    ⭐⛔ **PROČ TO NENÍ „nejnovější ŘÁDEK"** (regrese widgetu v2, 2026-08-27)
    ------------------------------------------------------------------------
    Do widgetu v1 přišel jeden push se VŠEMI metrikami naráz, takže nejnovější
    řádek nesl všechny čtyři hodnoty a stačilo ``ORDER BY timestamp DESC
    LIMIT 1``.

    Widget v2 posílá vzorky PER METRIKU s VLASTNÍMI časy, takže zrcadlení do
    téhle tabulky (``_mirror_to_realtime``) zakládá řádek, kde je vyplněný
    právě JEDEN sloupec. A nejnovější řádek je **vždycky ten se ``steps``**:
    kroky/kalorie/patra/dech čte widget jako denní součet a razítkuje je časem
    ``now`` (``GlucoBiteSamples._addDaily``), kdežto tep/stres/body battery
    pocházejí ze ``SensorHistory`` a mají čas MĚŘENÍ, tedy vždy v minulosti.
    Z ``REALTIME_COLUMNS`` je z té „denní" skupiny zrcadlený jen ``steps``.

    Výsledek: ``/latest`` vracel ``{steps: 8123, heart_rate: null,
    body_battery: null, stress: null}`` — na dashboardu zůstaly KROKY a všechno
    ostatní spadlo na „—", i když data v DB byla. Proto se každá metrika hledá
    samostatně.

    Vrací ``{sloupec: (čas, hodnota, source)}``; metrika bez dat v okně chybí.
    """
    out: Dict[str, tuple[datetime, int, str]] = {}
    for column in REALTIME_COLUMNS:
        col = getattr(GarminRealtimeReading, column)
        row = (
            await db.execute(
                select(
                    GarminRealtimeReading.timestamp,
                    col,
                    GarminRealtimeReading.source,
                )
                .where(
                    GarminRealtimeReading.user_id == user_id,
                    col.isnot(None),
                    GarminRealtimeReading.timestamp >= since,
                )
                .order_by(GarminRealtimeReading.timestamp.desc())
                .limit(1)
            )
        ).first()
        if row is not None:
            out[column] = (row[0], row[1], row[2])
    return out


@router.get(
    "/latest",
    summary="Get latest Garmin CIQ reading",
    description=(
        "Poslední hodnota KAŽDÉ metriky zvlášť (tep / body battery / stres / "
        "kroky). ⚠️ ZÁMĚRNĚ ne nejnovější ŘÁDEK: widget v2 posílá vzorky per "
        "metriku s vlastními časy, takže jeden řádek nese jen jednu hodnotu — "
        "starý dotaz kvůli tomu vracel jen `steps`. "
        "Ploché klíče (`heart_rate`, …) zůstávají kvůli zpětné kompatibilitě "
        "s vydanou appkou; navíc je tu aditivní blok `metrics` s ČASEM KAŽDÉ "
        "metriky zvlášť — nový klient má číst ten. "
        "⭐ 2026-09-29 (O3 A): aditivní blok `dashboard_metrics` — VŽDY všech "
        "11 metrik (tep, Body Battery, stres, kroky, klidový tep, kalorie, "
        "patra, aktivní minuty, dech, SpO₂, vzdálenost), každá s hodnotou "
        "(`null` = chybí, ⛔ ne 0), časem měření, stářím, jednotkou a druhem; "
        "+ `dashboard_metrics_as_of`. Kontrakt: "
        "docs/tester1/KONTRAKT-GARMIN-METRIKY.md."
    ),
)
async def get_latest_ciq(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    since = now - LATEST_LOOKBACK
    per_metric = await _latest_per_metric(db, current_user.id, since=since)

    if not per_metric:
        # V okně není nic. ⚠️ Spadneme na PŮVODNÍ chování (nejnovější řádek),
        # ať uživateli, který hodinky pár dní nenosil, karta nezmizí úplně —
        # ukáže poslední známé hodnoty s poctivě starým časem. Je to jedno
        # čtení po indexu, takže „historii nikdy neskenujeme" pořád platí.
        result = await db.execute(
            select(GarminRealtimeReading)
            .where(GarminRealtimeReading.user_id == current_user.id)
            .order_by(GarminRealtimeReading.timestamp.desc())
            .limit(1)
        )
        reading = result.scalar_one_or_none()
        if not reading:
            raise HTTPException(status_code=404, detail="No Garmin CIQ data")
        return {
            "timestamp": reading.timestamp.isoformat(),
            **{c: getattr(reading, c) for c in REALTIME_COLUMNS},
            "source": reading.source,
            "metrics": {
                c: {
                    "value": getattr(reading, c),
                    "timestamp": reading.timestamp.isoformat(),
                }
                for c in REALTIME_COLUMNS
                if getattr(reading, c) is not None
            },
            # ⭐ O3 A (aditivní): 4 historické metriky z posledního známého
            # řádku (s poctivě starým časem), ostatní z okna vzorků.
            "dashboard_metrics": await _dashboard_metrics(
                db, current_user.id, since=since, now=now,
                legacy={
                    c: (reading.timestamp, getattr(reading, c))
                    for c in REALTIME_COLUMNS
                    if getattr(reading, c) is not None
                },
            ),
            "dashboard_metrics_as_of": now.isoformat(),
        }

    newest = max(ts for ts, _value, _src in per_metric.values())
    # Ploché klíče = jeden okamžik ±LATEST_LEGACY_MAX_SPREAD, viz konstanta.
    legacy_cutoff = newest - LATEST_LEGACY_MAX_SPREAD
    return {
        "timestamp": newest.isoformat(),
        **{
            c: (
                per_metric[c][1]
                if c in per_metric and per_metric[c][0] >= legacy_cutoff
                else None
            )
            for c in REALTIME_COLUMNS
        },
        # Source nejnovější metriky — všechny řádky téhle tabulky pocházejí
        # z hodinek, takže se v praxi neliší.
        "source": next(
            src for ts, _v, src in per_metric.values() if ts == newest
        ),
        "metrics": {
            c: {"value": value, "timestamp": ts.isoformat()}
            for c, (ts, value, _src) in per_metric.items()
        },
        # ⭐ O3 A (aditivní) — viz `DASHBOARD_METRICS`.
        "dashboard_metrics": await _dashboard_metrics(
            db, current_user.id, since=since, now=now,
            legacy={c: (ts, value) for c, (ts, value, _src) in per_metric.items()},
        ),
        "dashboard_metrics_as_of": now.isoformat(),
    }


#: 1967: povolené hodnoty ``?metric=`` u ``/garmin-ciq/history`` (= sloupce
#: ``GarminRealtimeReading`` i pole ``GarminCIQReadingResponse``).
HISTORY_METRICS = ("heart_rate", "body_battery", "stress", "steps")


class GarminCIQReadingResponse(BaseModel):
    """Single historical reading from Garmin widget."""
    timestamp: datetime
    heart_rate: Optional[int] = None
    body_battery: Optional[int] = None
    stress: Optional[int] = None
    steps: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)


@router.get(
    "/history",
    response_model=List[GarminCIQReadingResponse],
    summary="Historical Garmin CIQ readings",
    description=(
        "Returns garmin_realtime_readings for the last N hours. Used for BB/Stress charts. "
        "Optional `metric` (heart_rate | body_battery | stress | steps) returns only "
        "readings where that metric has a value; without it the response is unchanged."
    ),
)
async def get_garmin_ciq_history(
    hours: int = Query(default=24, ge=1, le=168),
    # 1967 (28. 10. 2026): volitelný filtr. ⭐ Bez parametru PŘESNĚ dosavadní
    # chování (zpětná kompatibilita mobilu); neznámá hodnota ⇒ 422 (Literal).
    metric: Optional[Literal["heart_rate", "body_battery", "stress", "steps"]] = Query(default=None),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    since = datetime.now(timezone.utc) - timedelta(hours=hours)

    stmt = select(GarminRealtimeReading).where(
        GarminRealtimeReading.user_id == current_user.id,
        GarminRealtimeReading.timestamp >= since,
    )
    if metric is not None:
        stmt = stmt.where(getattr(GarminRealtimeReading, metric).is_not(None))
    result = await db.execute(stmt.order_by(GarminRealtimeReading.timestamp.asc()))
    return result.scalars().all()


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 1. PÁROVACÍ KÓD (mobilní appka, uživatelský JWT) — ZASTARALÉ
# ═══════════════════════════════════════════════════════════════════════════

class PairCodeResponse(BaseModel):
    code: str = Field(examples=["K7M4-P2XQ"])
    expires_in_seconds: int


@router.post(
    "/pair-code",
    response_model=PairCodeResponse,
    dependencies=[Depends(garmin_pair_code_rate_limit)],
    summary="[ZASTARALÉ] Vydej párovací kód pro hodinky",
    description=(
        "⚠️ ZASTARALÁ CESTA — použij /pair-init + /pair-lookup + /pair-confirm "
        "+ /pair-poll. "
        "Osmiznakový jednorázový kód s platností 10 minut. Uživatel ho zadá "
        "v Garmin Connect Mobile do NASTAVENÍ WIDGETU (App Settings) — a přesně "
        "tam je zakopaný pes: SIDELOADOVANÁ Connect IQ aplikace se v Garmin "
        "Connect Mobile vůbec neobjeví, takže App Settings nemá a kód není kam "
        "zadat. Endpoint zůstává jen kvůli už rozdaným widgetům. "
        "Nahrazuje vkládání device tokenu do zdrojáku (nález M146). "
        "V DB je jen hash kódu. Vydáním se ruší předchozí nepoužitý kód "
        "téhož uživatele."
    ),
)
async def create_pair_code(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PairCodeResponse:
    code, ttl_seconds = await garmin_pair_service.create_code(db, current_user.id)
    # ⛔ Kód se ZÁMĚRNĚ neloguje — logy jsou čitelnější než DB a kód je po
    # dobu své platnosti plnohodnotný přístup k účtu.
    logger.info("garmin_pair.code_issued", user_id=current_user.id)
    return PairCodeResponse(code=code, expires_in_seconds=ttl_seconds)


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 2. VÝMĚNA KÓDU ZA TOKEN (hodinky, BEZ autentizace) — ZASTARALÉ
# ═══════════════════════════════════════════════════════════════════════════

class PairRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64)
    #: Náhodné ID instalace, které si hodinky vygenerují při prvním spuštění.
    #: ⛔ NESMÍ to být sériové číslo hodinek (kontrakt v2, sekce 2).
    device_id: str = Field(min_length=1, max_length=64)
    device_model: Optional[str] = Field(default=None, max_length=64)


class PairResponse(BaseModel):
    device_token: str
    expires_in_days: int
    #: Maskovaný e-mail („l***@…") — aby uživatel na hodinkách viděl, že se
    #: spároval se SPRÁVNÝM účtem. ⛔ Nikdy celý e-mail.
    user_hint: str


async def _issue_paired_device_token(
    db: AsyncSession,
    *,
    user_id: int,
    device_id: str,
    device_model: Optional[str],
) -> PairResponse:
    """Vydej device token pro právě spárované hodinky.

    Sdílená koncovka OBOU cest (staré ``/pair`` i nové ``/pair-poll``), aby
    se jim chování nerozešlo — hlavně obsah claimů, evidence v ``device_tokens``
    (nález B1) a maskovaný ``user_hint``.

    ⛔ Účet, který mezitím zmizel nebo byl deaktivován, končí **stejnou hláškou**
    ``400 invalid_code``. Ven se nesmí dostat víc, než že to nevyšlo.

    ⭐⛔ **PŘEPÁROVÁNÍ ODVOLÁVÁ PŘEDCHOZÍ TOKEN TÉHOŽ ZAŘÍZENÍ** (2026-08-27,
    třetí vlna). Dřív se jen vydával další — trojí spárování jedněch hodinek
    k jednomu účtu nechalo **tři současně platné roční tokeny** a uživatel
    neměl jak poznat, který je „ten živý". ⚠️ Pořadí je nosné: odvolání běží
    PŘED evidencí nového tokenu, takže nemůže zabít ten, který se právě vydává
    (``keep_jti`` je druhá pojistka). Obojí padne do jednoho ``commit``.
    """
    from utils.security import create_access_token

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        logger.warning("garmin_pair.user_unusable", user_id=user_id)
        raise HTTPException(status_code=400, detail="invalid_code")

    jti = device_token_service.new_jti()
    # ⚠️ NEJDŘÍV odvolat staré, TEPRVE POTOM zaevidovat nový (viz docstring).
    await device_token_service.revoke_superseded(
        db,
        user_id=user_id,
        device_id=device_id,
        device_type="garmin_ciq",
        keep_jti=jti,
    )
    expires_at = datetime.now(timezone.utc) + device_token_service.DEVICE_TOKEN_TTL
    device_token = create_access_token(
        subject=str(user_id),
        secret_key=settings.jwt_secret_key,
        algorithm=settings.jwt_algorithm,
        expires_delta=device_token_service.DEVICE_TOKEN_TTL,
        extra_claims={
            "device_type": "garmin_ciq",
            "device_name": device_model or "unknown",
            # Zařízení je svázané s tokenem: `/batch` pak nemusí věřit
            # `device_id` z těla požadavku (viz `_resolve_device_id`).
            "device_id": device_id,
            "jti": jti,
        },
    )
    await device_token_service.register_issued_token(
        db,
        user_id=user_id,
        jti=jti,
        device_id=device_id,
        device_model=device_model,
        device_type="garmin_ciq",
        expires_at=expires_at,
    )
    await db.commit()
    logger.info("garmin_pair.paired", user_id=user_id, device_model=device_model)

    return PairResponse(
        device_token=device_token,
        expires_in_days=device_token_service.DEVICE_TOKEN_TTL.days,
        user_hint=garmin_pair_service.mask_email(user.email),
    )


@router.post(
    "/pair",
    response_model=PairResponse,
    dependencies=[Depends(garmin_pair_rate_limit)],
    summary="[ZASTARALÉ] Vyměň párovací kód za device token",
    description=(
        "⚠️ ZASTARALÁ CESTA (druhá půlka směru appka → hodinky) — kód se do "
        "hodinek zadává přes App Settings v Garmin Connect Mobile, které "
        "SIDELOADOVANÁ aplikace nemá. Nová cesta: /pair-init + /pair-lookup + "
        "/pair-confirm + /pair-poll. Endpoint zůstává kvůli už rozdaným "
        "widgetům. "
        "BEZ autentizace — drží to jen znalost kódu, proto je rate limit "
        "(5 pokusů / 15 min na IP) povinnou součástí endpointu. "
        "Neexistující, použitý i prošlý kód vrací STEJNOU hlášku. "
        "⛔ Sahá VÝHRADNĚ na kódy staré cesty — na rozdělané párování z "
        "/pair-init nedosáhne ani omylem (dřív na něm končil 500 a řádek už "
        "byl smazaný)."
    ),
    responses={
        400: {
            "description": (
                "invalid_code — neexistuje / použitý / prošlý / je to kód "
                "nové cesty"
            )
        },
        429: {"description": "too_many_attempts"},
    },
)
async def pair_device(
    request: PairRequest,
    db: AsyncSession = Depends(get_db),
) -> PairResponse:
    user_id = await garmin_pair_service.consume_code(db, request.code)
    if user_id is None:
        # ⛔ JEDNA HLÁŠKA pro všechny tři důvody (neexistuje / použitý /
        # prošlý). Kdyby se lišily, dalo by se hádáním zjišťovat, který kód
        # existuje — a tím zúžit prostor pro hrubou sílu.
        logger.info("garmin_pair.rejected")
        raise HTTPException(status_code=400, detail="invalid_code")

    return await _issue_paired_device_token(
        db,
        user_id=user_id,
        device_id=request.device_id,
        device_model=request.device_model,
    )


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 2b. ⭐ OTOČENÉ PÁROVÁNÍ (hodinky → appka), migrace 0077
# ═══════════════════════════════════════════════════════════════════════════
#
# PROČ SE SMĚR OTOČIL
# -------------------
# Původní směr (appka vydá kód → hodinky ho konzumují) počítal s tím, že se
# kód zadá v **App Settings widgetu v Garmin Connect Mobile**. To u
# **SIDELOADOVANÉ** Connect IQ aplikace vůbec nejde: nepublikovaná appka se
# v Garmin Connect Mobile neobjeví, takže žádné App Settings nemá. Párování
# tím pádem bylo pro testera nepoužitelné. A i po vydání v obchodě je
# opisování osmi znaků NA HODINKÁCH horší než opisování v telefonu.
#
# Nový směr je stejný jako párování televize:
#   1. /pair-init    — hodinky (bez autentizace) požádají o kód a zobrazí ho,
#   2. uživatel kód opíše V MOBILNÍ APPCE,
#   3. /pair-lookup  — appka (JWT) se JEN ZEPTÁ, čí hodinky to jsou; ⛔ NIC
#                      se v DB nemění,
#   4. appka ukáže dialog „Spárovat hodinky Venu Sq 2?" a čeká na uživatele,
#   5. /pair-confirm — teprve tohle sváže device_id s user_id,
#   6. /pair-poll    — hodinky se doptávají a vyzvednou si device token.
#
# ⚠️⚠️ ÚTOK PODSTRČENÝM KÓDEM — SERVER HO SÁM NEPOZNÁ
# ----------------------------------------------------
# Otočený směr má riziko, které původní neměl: útočník si nechá vygenerovat
# kód na SVÝCH hodinkách a podstrčí ho oběti („zadej si tohle do appky, ať ti
# to funguje"). Oběť kód potvrdí a útočníkovy hodinky dostanou device token
# k JEJÍM datům. Ze serveru to vypadá jako naprosto legitimní párování.
#
# ⛔ OBRANA JE V APPCE A JE POVINNÁ:
#   * /pair-lookup vrací `device_model`. Appka ho MUSÍ uživateli UKÁZAT
#     („Spárovat s hodinkami venusq2?") a vyžádat EXPLICITNÍ potvrzení dřív,
#     než zavolá /pair-confirm. Bez toho uživatel neví, čemu dává přístup.
#   * Platnost kódu je krátká (5 minut), takže podstrčení musí být „živé".
#   * Token jde kdykoli odvolat v seznamu zařízení (device_tokens, nález B1).
#
# ⭐⛔ PROČ JSOU TO DVA KROKY A NE JEDEN (a proč se to nesmí „zjednodušit")
# ------------------------------------------------------------------------
# Původní /pair-claim vracel `device_model` A ZÁROVEŇ kód rovnou svázal
# s účtem. Appka ale model potřebuje právě k tomu, aby se zeptala — takže se
# ptala AŽ POTOM, co server párování dokončil. „Zrušit" v dialogu tím pádem
# neodvolalo nic: hodinky si token přes /pair-poll vyzvedly tak jako tak
# a jediná obrana proti podstrčenému kódu byla čistě kosmetická.
#
# Proto:
#   * /pair-lookup je STRIKTNĚ READ-ONLY (nenastavuje user_id ani claimed_at),
#     takže „Zrušit" znamená, že se v DB opravdu nic nestalo,
#   * /pair-confirm vyžaduje `pairing_id` z lookupu → svázat účet BEZ toho,
#     aby appka model dostala, nejde ani omylem, ani „zkratkou".
#
# Je to přesně stejný model — a stejné zbytkové riziko (uživatel může dialog
# odklikat) — jako u párování televizí. Zbytek se serverově vyřešit nedá.

class PairInitRequest(BaseModel):
    # ⚠️ `str_strip_whitespace` NENÍ kosmetika: bez něj by `device_id = "   "`
    # prošel přes `min_length=1` a založil řádek s prázdným zařízením.
    # `device_id` je přitom bezpečnostně nosné — `/pair-poll` na něj matchuje,
    # takže „prázdné" zařízení by sedělo každému jinému prázdnému.
    # Se stripem takový vstup skončí na 422, ne na 500 (nebo hůř: na tichém
    # založení řádku, který si může vyzvednout kdokoli).
    model_config = ConfigDict(str_strip_whitespace=True)

    #: Náhodné ID instalace, které si hodinky vygenerují při prvním spuštění.
    #: ⛔ NESMÍ to být sériové číslo hodinek (kontrakt v2, sekce 2).
    device_id: str = Field(min_length=1, max_length=64)
    #: Model hodinek („venusq2"). Appka ho uživateli UKÁŽE před potvrzením —
    #: je to jediná obrana proti podstrčenému kódu, viz blok výš.
    device_model: Optional[str] = Field(default=None, max_length=40)

    @field_validator("device_id")
    @classmethod
    def _refuse_the_reserved_device_id(cls, value: str) -> str:
        """⛔ ``legacy-app`` je rezervované pro STAROU cestu.

        Je to jediný rozlišovač obou cest v jedné tabulce (viz
        ``garmin_pair_service.LEGACY_DEVICE_ID``). Kdyby si ho mohl nasadit
        řádek nové cesty, přestala by platit řada podmínek, které se o něj
        opírají — počínaje tím, že úklid v ``create_init_code`` by mazal
        nepotvrzené kódy VŠECH uživatelů ze staré cesty. Skutečné hodinky
        posílají ``ciq-…``, takže tohle nikoho legitimního nezasáhne.
        """
        if value.strip() == garmin_pair_service.LEGACY_DEVICE_ID:
            raise ValueError("device_id je rezervované")
        return value


class PairInitResponse(BaseModel):
    code: str = Field(examples=["K7M4-P2XQ"])
    expires_in_seconds: int


@router.post(
    "/pair-init",
    response_model=PairInitResponse,
    dependencies=[Depends(garmin_pair_init_rate_limit)],
    summary="⭐ Hodinky si vyžádají párovací kód na displej",
    description=(
        "BEZ autentizace. Založí kód s user_id = NULL (ještě se neví, komu "
        "bude patřit) a vrátí ho hodinkám, které ho zobrazí na displeji. "
        "Uživatel ho pak opíše v mobilní appce (/pair-lookup + /pair-confirm). "
        "Platnost 5 minut — kratší než u staré cesty, protože kód visí na "
        "displeji. V DB je jen hash. Předchozí NEPOTVRZENÝ kód téhož zařízení "
        "se ruší, ať na displeji nevisí kód, který server nezná. "
        "⛔ Ruší se jen kódy TÉHOŽ device_id z TÉHLE cesty — na řádky staré "
        "cesty (device_id = 'legacy-app') endpoint nesahá; jinak by jedno "
        "neautentizované volání smazalo nepotvrzené kódy všech uživatelů. "
        "Hodnota 'legacy-app' je proto v device_id rezervovaná (422). "
        "Rate limit (6 / 10 min na IP) je povinný: endpoint je bez auth "
        "a každé volání zakládá řádek v DB."
    ),
    responses={
        422: {"description": "device_id chybí, je prázdné nebo rezervované"},
        429: {"description": "too_many_attempts"},
    },
)
async def pair_init(
    request: PairInitRequest,
    db: AsyncSession = Depends(get_db),
) -> PairInitResponse:
    code, ttl_seconds = await garmin_pair_service.create_init_code(
        db,
        device_id=request.device_id,
        device_model=request.device_model,
    )
    # ⛔ Kód se ZÁMĚRNĚ neloguje — logy jsou čitelnější než DB a kód je po
    # dobu své platnosti cestou k účtu, který ho potvrdí.
    logger.info("garmin_pair.init_issued", device_model=request.device_model)
    return PairInitResponse(code=code, expires_in_seconds=ttl_seconds)


class PairLookupRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64, examples=["K7M4-P2XQ"])


class PairLookupResponse(BaseModel):
    """⛔ Co tu smí být: model hodinek a zbývající platnost. NIC VÍC.

    Volající zná jen osm znaků opsaných z displeje a **nemusí být majitel
    těch hodinek**. Z odpovědi se proto nesmí dozvědět nic nad rámec toho,
    s čím se chystá spárovat: žádné ``device_id`` (ID instalace), žádný náznak
    toho, komu rozdělané párování patří, žádné ID řádku ani čas vydání.
    """

    #: Model hodinek, které o kód požádaly. ⛔ Appka ho MUSÍ ukázat uživateli
    #: a vyžádat explicitní potvrzení — obrana proti podstrčenému kódu.
    #: ``None``, když ho hodinky neposlaly (starší build widgetu). To appka
    #: NESMÍ přejít mlčky — uživatel se musí dozvědět, že model nejde ověřit.
    device_model: Optional[str] = Field(default=None, examples=["venusq2"])
    #: ZBÝVAJÍCÍ platnost kódu, ne celé TTL. Kód může vypršet mezi lookupem
    #: a confirmem (okno je 5 minut) — appka podle toho pozná, jestli má cenu
    #: dialog vůbec otevírat, a může ukázat odpočet.
    expires_in_seconds: int = Field(examples=[248])
    #: Neprůhledná spojka pro ``/pair-confirm``. ⛔ Appka ji jen přenese beze
    #: změny; nesmí ji nikam ukládat, logovat ani ukazovat.
    pairing_id: str = Field(examples=["3f2a…"])


@router.post(
    "/pair-lookup",
    response_model=PairLookupResponse,
    dependencies=[Depends(garmin_pair_lookup_rate_limit)],
    summary="⭐ Appka se zeptá, S ČÍM se chystá spárovat (nic nemění)",
    description=(
        "Uživatelský JWT. ⛔ **Jen ČTE** — nenastavuje user_id ani claimed_at, "
        "takže dokud uživatel v dialogu nepotvrdí, na serveru žádné párování "
        "neexistuje a hodinky si přes /pair-poll nemají co vyzvednout. "
        "Vrací model hodinek (appka ho MUSÍ ukázat a vyžádat explicitní "
        "potvrzení — obrana proti podstrčenému kódu), zbývající platnost "
        "a pairing_id pro /pair-confirm. "
        "⛔ Neexistující, prošlý i už potvrzený kód vrací STEJNOU hlášku "
        "400 invalid_code. "
        "⚠️ Rate limit je tu stejně přísný jako u /pair-confirm (5 / 15 min "
        "na IP) a per-uživatel kbelík (10 / 15 min) SDÍLÍ s confirmem: "
        "endpoint nemá vedlejší efekt, takže by se na něm dalo hádat zadarmo."
    ),
    responses={
        400: {"description": "invalid_code — neexistuje / prošlý / už potvrzený"},
        429: {"description": "too_many_attempts"},
    },
)
async def pair_lookup(
    request: PairLookupRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PairLookupResponse:
    # Druhá brzda, per UŽIVATEL, SDÍLENÁ s /pair-confirm. Per-IP limit se dá
    # ředit rotací IP; tenhle kbelík platí bez ohledu na to, odkud se útočník
    # připojuje — a protože ho obě volání sdílejí, rozdělení claimu na dva
    # kroky prostor pro hádání NEZVĚTŠILO. Nedá se zapsat jako dependency —
    # ta běží dřív, než je znám `current_user`.
    garmin_pair_user_limit(current_user.id)

    outcome = await garmin_pair_service.lookup_code(db, request.code)
    if not outcome.ok:
        # ⛔ JEDNA HLÁŠKA pro všechny důvody (neexistuje / prošlý / už
        # potvrzený). Kdyby se lišily, dalo by se hádáním zjišťovat, který
        # kód existuje — a tím zúžit prostor pro hrubou sílu.
        logger.info("garmin_pair.lookup_rejected", user_id=current_user.id)
        raise HTTPException(status_code=400, detail="invalid_code")

    logger.info(
        "garmin_pair.lookup",
        user_id=current_user.id,
        device_model=outcome.device_model,
    )
    return PairLookupResponse(
        device_model=outcome.device_model,
        expires_in_seconds=outcome.expires_in_seconds,
        # `ok=True` znamená, že služba pairing_id vyplnila; `or ""` je jen
        # pojistka pro typovou kontrolu.
        pairing_id=outcome.pairing_id or "",
    )


class PairConfirmRequest(BaseModel):
    code: str = Field(min_length=1, max_length=64, examples=["K7M4-P2XQ"])
    #: ⛔ POVINNÉ. Hodnota z ``/pair-lookup`` pro TENTÝŽ kód. Bez ní se
    #: párování dokončit nedá — viz `garmin_pair_service.pairing_id_for`.
    pairing_id: str = Field(min_length=1, max_length=128)


class PairConfirmResponse(BaseModel):
    #: Model hodinek, se kterými se účet právě svázal. Vrací se znovu (i když
    #: ho appka zná z lookupu) proto, aby si mohla ověřit, že schválila TOTÉŽ,
    #: co potvrdila — a případný nesoulad ukázala uživateli.
    device_model: Optional[str] = Field(default=None, examples=["venusq2"])


@router.post(
    "/pair-confirm",
    response_model=PairConfirmResponse,
    dependencies=[Depends(garmin_pair_confirm_rate_limit)],
    summary="⭐ Uživatel párování POTVRDIL → teprve teď se sváže s účtem",
    description=(
        "Uživatelský JWT. Sváže kód s účtem (user_id + claimed_at); od téhle "
        "chvíle si hodinky můžou přes /pair-poll vyzvednout device token. "
        "⛔ Volá se AŽ POTÉ, co uživatel v dialogu potvrdil model hodinek "
        "z /pair-lookup — proto je `pairing_id` z lookupu POVINNÉ a bez něj "
        "endpoint párování nedokončí. "
        "⛔ Neexistující, prošlý, už potvrzený kód i nesedící pairing_id "
        "vrací STEJNOU hlášku 400 invalid_code. "
        "Rate limit 5 / 15 min na IP + SDÍLENÝ kbelík 10 / 15 min na uživatele."
    ),
    responses={
        400: {
            "description": (
                "invalid_code — neexistuje / prošlý (i mezi lookupem "
                "a confirmem) / už potvrzený / chybí nebo nesedí pairing_id"
            )
        },
        429: {"description": "too_many_attempts"},
    },
)
async def pair_confirm(
    request: PairConfirmRequest,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> PairConfirmResponse:
    # SDÍLENÝ kbelík s /pair-lookup — viz komentář tam.
    garmin_pair_user_limit(current_user.id)

    outcome = await garmin_pair_service.confirm_code(
        db,
        code=request.code,
        pairing_id=request.pairing_id,
        user_id=current_user.id,
    )
    if not outcome.ok:
        # ⛔ JEDNA HLÁŠKA pro všechny důvody — včetně „pairing_id nesedí".
        # Rozlišit „špatný kód" od „chybějícího lookupu" by z endpointu
        # udělalo orákulum.
        logger.info("garmin_pair.confirm_rejected", user_id=current_user.id)
        raise HTTPException(status_code=400, detail="invalid_code")

    logger.info(
        "garmin_pair.confirmed",
        user_id=current_user.id,
        device_model=outcome.device_model,
    )
    return PairConfirmResponse(device_model=outcome.device_model)


class PairPollRequest(BaseModel):
    # Stejný důvod jako u `PairInitRequest` — viz tam.
    model_config = ConfigDict(str_strip_whitespace=True)

    #: MUSÍ sedět s device_id z /pair-init — viz níž, proč.
    device_id: str = Field(min_length=1, max_length=64)
    code: str = Field(min_length=1, max_length=64)


@router.post(
    "/pair-poll",
    dependencies=[Depends(garmin_pair_poll_rate_limit)],
    summary="⭐ Hodinky se doptávají a vyzvednou si device token",
    description=(
        "BEZ autentizace. Doporučená kadence 5 s, dokud kód platí (5 min). "
        "200 = potvrzeno, tělo je stejné jako u /pair (device_token, "
        "expires_in_days, user_hint) a kód je tím JEDNORÁZOVĚ spotřebovaný. "
        "202 = kód ještě čeká na potvrzení v appce. "
        "400 invalid_code = cokoli jiného (neexistuje / prošlý / už "
        "vyzvednutý / patří jinému zařízení). "
        "⛔ device_id MUSÍ sedět s tím z /pair-init — jinak by si cizí "
        "zařízení mohlo vyzvednout token ke kódu, který právě potvrdil "
        "někdo jiný."
    ),
    responses={
        200: {"model": PairResponse, "description": "spárováno, token vydán"},
        202: {"description": "pending — uživatel kód ještě nepotvrdil"},
        400: {"description": "invalid_code"},
        429: {"description": "too_many_attempts"},
    },
)
async def pair_poll(
    request: PairPollRequest,
    response: Response,
    db: AsyncSession = Depends(get_db),
):
    outcome = await garmin_pair_service.consume_claimed_code(
        db, code=request.code, device_id=request.device_id
    )

    if outcome.status == "pending":
        # 202 = „ještě ne, ptej se dál". ⚠️ Vrací se JEN když sedí i device_id;
        # cizí zařízení se nesmí dozvědět ani to, že takový kód existuje.
        response.status_code = status.HTTP_202_ACCEPTED
        return {"status": "pending"}

    if outcome.status != "ready" or outcome.user_id is None:
        # ⛔ JEDNA HLÁŠKA pro všechny důvody, viz /pair-lookup.
        logger.info("garmin_pair.poll_rejected")
        raise HTTPException(status_code=400, detail="invalid_code")

    # `response_model` tu záměrně NENÍ (endpoint vrací dva různé tvary podle
    # stavu), takže se serializuje ručně.
    return (
        await _issue_paired_device_token(
            db,
            user_id=outcome.user_id,
            device_id=request.device_id,
            device_model=outcome.device_model,
        )
    ).model_dump()


# ═══════════════════════════════════════════════════════════════════════════
#  Autentizace hodinek pro v2 endpointy
# ═══════════════════════════════════════════════════════════════════════════

class DeviceContext(BaseModel):
    """Ověřené hodinky: uživatel + to, co víme z TOKENU (ne z těla requestu)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    user: object
    jti: Optional[str] = None
    token_device_id: Optional[str] = None


async def get_device_context(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> DeviceContext:
    """Jako ``get_current_user_device``, ale vrací i claimy tokenu.

    ``/batch`` potřebuje ``device_id`` a ``jti``; brát je z těla požadavku by
    znamenalo věřit klientovi v otázce identity zařízení. Ověření odvolání
    (B1) dělá ``AuthService.get_current_user_from_token`` — tady se jen
    přečtou claimy z už podepsaného tokenu.
    """
    from jose import JWTError

    from services.auth_service import AuthService
    from utils.security import verify_access_token

    if not credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=AppError.TOKEN_INVALID,
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Pořadí je záměrné: NEJDŘÍV plná validace (podpis, expirace, scope,
    # revokace), teprve pak čtení claimů. Obráceně by se claimy četly
    # z neověřeného tokenu.
    user = await AuthService(db).get_current_user_from_token(
        credentials.credentials, allow_device_token=True
    )
    try:
        payload = verify_access_token(
            credentials.credentials,
            secret_key=settings.jwt_secret_key,
            algorithm=settings.jwt_algorithm,
        )
    except JWTError:  # pragma: no cover — nemůže nastat, ověřeno o řádek výš
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=AppError.TOKEN_INVALID,
        )

    return DeviceContext(
        user=user,
        jti=payload.get("jti"),
        token_device_id=payload.get("device_id"),
    )


def _resolve_device_id(ctx: DeviceContext, body_device_id: Optional[str]) -> str:
    """Které ``device_id`` je to pravé.

    * Token spárovaný přes ``/pair`` ho **má v claimech** → platí ten a tělo
      requestu se ignoruje. Jinak by jedny hodinky mohly zapisovat pod
      identitou druhých (a rozhodit jim kurzor).
    * Starý token (vydaný přes ``/auth/device-token``) claim nemá → vezme se
      hodnota z těla. Je to slabší, ale token stejně patří jednomu člověku
      a alternativa by byla staré hodinky odstřihnout.
    * Když není ani jedno, použije se zástupná konstanta — sloupec je NOT NULL
      a NULL by v unikátním indexu znamenal ztrátu idempotence.
    """
    if ctx.token_device_id:
        return ctx.token_device_id[:64]
    if body_device_id:
        return body_device_id[:64]
    return "legacy"


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 2c. ⭐ ODPÁROVÁNÍ Z HODINEK (2026-08-27, třetí vlna)
# ═══════════════════════════════════════════════════════════════════════════
#
# ⛔ PROČ TENHLE ENDPOINT MUSÍ EXISTOVAT
# --------------------------------------
# `GlucoBiteDiag.unpair()` na hodinkách byl do téhle chvíle čistě LOKÁLNÍ:
# smazal `jwt_token` ze `Storage` a tím to skončilo. Token přitom platí
# **365 dní** a na serveru zůstal platný dál. Uživatel, který si hodinky
# odpojil (třeba právě proto, že je někomu dává nebo prodává), byl přesvědčený,
# že přístup zrušil — a nezrušil nic.
#
# Odvolání „z druhé strany" (`DELETE /auth/device-tokens/{id}`) existuje, ale
# vyžaduje mobilní appku a to, že uživatel v seznamu trefí správný řádek.
# Hodinky, které token drží, ho umí zrušit samy a bez omylu.

class UnpairResponse(BaseModel):
    status: str = Field(examples=["unpaired"])
    #: ``False`` znamená „nebylo co odvolávat" — token byl odvolaný už předtím,
    #: nebo je to starý token bez ``jti`` (před zavedením evidence, viz
    #: ``device_token_service``). ⚠️ Pro hodinky je to v OBOU případech úspěch:
    #: mají svůj `Storage` vyčistit tak jako tak.
    revoked: bool = False


@router.post(
    "/unpair",
    response_model=UnpairResponse,
    dependencies=[Depends(garmin_unpair_rate_limit)],
    summary="⭐ Hodinky odvolají SVŮJ vlastní device token",
    description=(
        "Autentizace DEVICE TOKENEM — tím, který se má odvolat. Hodinky si ho "
        "tedy ruší samy sobě a nic jiného odvolat neumí: `jti` se bere "
        "z ověřeného tokenu, ne z těla požadavku. "
        "⚠️ Volá se PŘED lokálním smazáním `Storage`; bez toho by token zůstal "
        "platný 365 dní, i když uživatel odpárování na hodinkách potvrdil. "
        "Idempotentní: opakované volání týmž tokenem už neprojde ověřením "
        "a vrátí 401 — pro hodinky je to totéž jako úspěch. "
        "Selhání sítě NENÍ důvod odpárování na hodinkách zrušit; příště se "
        "token odvolá z appky (`DELETE /auth/device-tokens/{id}`)."
    ),
    responses={
        401: {"description": "token neplatí (chybí, vypršel nebo už byl odvolán)"},
        429: {"description": "too_many_attempts"},
    },
)
async def unpair_device(
    ctx: DeviceContext = Depends(get_device_context),
    db: AsyncSession = Depends(get_db),
) -> UnpairResponse:
    revoked = await device_token_service.revoke_by_jti(
        db, user_id=ctx.user.id, jti=ctx.jti
    )
    await db.commit()
    logger.info(
        "garmin_ciq.unpaired",
        user_id=ctx.user.id,
        revoked=revoked,
        # ⛔ `jti` ani token se ZÁMĚRNĚ nelogují.
        had_jti=bool(ctx.jti),
    )
    return UnpairResponse(status="unpaired", revoked=revoked)


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 3. DÁVKOVÝ IDEMPOTENTNÍ INGEST
# ═══════════════════════════════════════════════════════════════════════════

#: Metriky, které Connect IQ umí vystavit a widget je posílá. Seznam je
#: PŘESNĚ podle kontraktu v2 (sekce 3, tabulka „Limity") — je to smlouva
#: s už přeloženým kódem hodinek, takže se nezužuje.
#:
#: ⛔ NEJDE (a nezkoušet znovu): spánek, teplota kůže, HRV — Connect IQ je
#:    nevystavuje. Na ty tři je jediná cesta Oura.
#:
#: ⭐ ``resting_heart_rate`` (přidáno 2026-08-27) — KLIDOVÝ TEP SPOČÍTANÝ
#:    GARMINEM, ne náš odhad. Je to ``UserProfile.getProfile()
#:    .averageRestingHeartRate``, tedy **sedmidenní klouzavý průměr**, ne
#:    hodnota dne; kdo ho zobrazuje, musí to takhle i popsat.
#:
#:    🪤 PROČ TO TU CHYBĚLO A PROČ TO BYLA TICHÁ ZTRÁTA: widget v2 tuhle
#:    metriku posílá od 26. 8. (``GlucoBiteSamples._addDaily`` +
#:    ``GlucoBiteCursors.METRICS``), ale server ji neměl v tomhle seznamu →
#:    každý cyklus ji zahodil jako ``unknown_metric`` a nikdy nevrátil kurzor.
#:    Nikde to nespadlo. Mezitím ``aggregate_realtime_to_daily`` dál plnil
#:    ``garmin_daily_data.resting_heart_rate`` hodnotou ``MIN(heart_rate)``
#:    (nález B2) — a protože v2 dodává ~5× hustší tep, tohle minimum klesalo
#:    systematicky dolů. V DOKTORSKÉM REPORTU tím vznikal trend, který na
#:    pacientovi neexistoval.
#:
#:    ⛔ ZÁMĚRNĚ NENÍ v ``_MIRROR_COLUMNS``: ``garmin_realtime_readings`` pro
#:    něj sloupec nemá a hlavně to NENÍ okamžikový vzorek — do tabulky
#:    minutových měření nepatří. Denní rollup si ho bere přímo
#:    z ``garmin_ciq_samples``.
#:
#: Hodnota = (min, max) plausibilní rozsah. Vzorek mimo rozsah se zahodí
#: a spočítá do `rejected.out_of_range`; jde o obranu proti poškozenému
#: čtení ze senzoru, ne o klinickou validaci.
BATCH_METRICS: Dict[str, tuple[float, float]] = {
    "heart_rate": (20, 250),
    "stress": (0, 100),
    "body_battery": (0, 100),
    "steps": (0, 200_000),
    "calories": (0, 30_000),
    "distance": (0, 1_000_000),      # metry
    "floors": (0, 2_000),
    "active_minutes": (0, 1_440),
    "respiration": (2, 60),          # dechů/min
    "spo2": (50, 100),               # %
    # Užší rozsah než u `heart_rate` schválně: klidový tep mimo 25–120 je
    # pokažené čtení, ne vzácný pacient. Sportovci se drží u dolní hranice.
    "resting_heart_rate": (25, 120),
}

#: Které metriky se zrcadlí i do staré ``garmin_realtime_readings`` — kvůli
#: dennímu rollupu, dashboardu a modelu (viz docstring modelu
#: ``garmin_ciq_sample``). Klíč = metrika, hodnota = název sloupce.
#: ⛔ Hodnoty MUSÍ být podmnožina ``REALTIME_COLUMNS`` (tabulka jiné sloupce
#: nemá) — hlídá to test.
_MIRROR_COLUMNS = {
    "heart_rate": "heart_rate",
    "body_battery": "body_battery",
    "stress": "stress",
    "steps": "steps",
}

#: Strop vzorků na jednu dávku (kontrakt: 200, ~12 kB JSON). Bluetooth dává
#: prakticky 400–800 B/s, takže na velikosti dávky opravdu záleží.
MAX_SAMPLES_PER_BATCH = 200

#: Vzorky starší než tohle server odmítne jako ``stale_sample``. Kontrakt v2.
MAX_SAMPLE_AGE = timedelta(hours=48)

#: Tolerance pro vzorek „z budoucnosti" — hodinky mají vlastní hodiny a pár
#: minut driftu je normální. Víc = zahodit, jinak by jeden špatně nastavený
#: čas posunul kurzor daleko dopředu a zahodil tím všechna další data.
MAX_CLOCK_SKEW = timedelta(minutes=10)

# ── AKTIVITY (2026-08-26) ───────────────────────────────────────────────────
#: Strop aktivit na dávku (kontrakt v2). Reálně jich vzniká pár denně; 20 je
#: několik dní bez spojení a zároveň zanedbatelný objem proti vzorkům.
MAX_ACTIVITIES_PER_BATCH = 20

#: Nejstarší aktivita, kterou má smysl přijmout. ⚠️ ZÁMĚRNĚ MNOHEM VÍC než
#: 48 h u vzorků: chybějící vzorek tepu z minulého týdne nikoho nezajímá,
#: chybějící trénink z minulého týdne je v korelaci sport↔glykémie díra.
#: Strop je tu jen proti hodinkám s úplně rozhozeným kalendářem.
MAX_ACTIVITY_AGE = timedelta(days=30)

#: Meze trvání dle kontraktu. Pod minutu to není trénink (spíš omylem spuštěné
#: a hned zastavené měření), nad den je to pokažený záznam.
MIN_ACTIVITY_DURATION_S = 60
MAX_ACTIVITY_DURATION_S = 86_400

#: Nejvyšší přijatelná průměrná rychlost (m/s). ~30 m/s = 108 km/h.
#: ✅ 2026-08-27: jednotka ``UserProfile.UserActivity.distance`` JE ověřená —
#: dokumentace Garminu říká „Distance covered by the activity **in meters**".
#: (Centimetry má ``ActivityMonitor.Info.distance``; ta záměna dvou různých
#: tříd byla zdrojem původní nejistoty.)
#: 🪤 POJISTKA PŘESTO ZŮSTÁVÁ. Nechrání jen proti záměně jednotek:
#:   * hodnota z hodinek může být poškozená (v tomhle projektu už se stalo, že
#:     tři strany tvrdily tři různé věci a nic nespadlo — ``resting_heart_rate``);
#:   * nesmyslně malé ``duration_s`` vyžene rychlost i při správných metrech;
#:   * budoucí zdroj aktivit (Garmin Connect / Health Connect) projde tímtéž
#:     kódem a jednotku mít stejnou nemusí.
#: Radši ``NULL`` než tichá lež v lékařském reportu.
MAX_ACTIVITY_SPEED_MS = 30

#: Klíč kurzoru aktivit v odpovědi. ⚠️ NENÍ to metrika — do ``BATCH_METRICS``
#: nepatří a hodinky ho čtou vlastním modulem (``GlucoBiteActivities``).
ACTIVITY_CURSOR_KEY = "activity"


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 4. AKTUÁLNÍ GLYKÉMIE + IOB (displej hodinek) — MODELY
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️ **PROČ JSOU TYHLE MODELY NAD BLOKEM `/batch` A NE U SVÉHO ENDPOINTU.**
# Od W33 přikládá `POST /batch` totéž tělo pod klíčem `current`
# (``BatchResponse.current``), aby widget nemusel posílat druhý request —
# a FastAPI si `response_model=BatchResponse` rozbaluje UŽ PŘI DEKORACI
# routy, tedy dřív, než by se doběhlo sem dolů. Dopředná reference
# (``Optional["CurrentResponse"]`` + ``model_rebuild()``) proto **nestačí**
# — spadne to při importu modulu, ne až za běhu.
# ⛔ Nestěhovat zpátky dolů „kvůli pořádku". Samotná logika (`/current`,
# `build_current_payload`) zůstala dole, u ostatních endpointů.

#: Práh čerstvosti. ⚠️ ZÁMĚRNĚ shodný s tím, co používá zbytek aplikace
#: (``cgm_source_priority.PREFERRED_STALE_AFTER`` = 15 min, mobilní
#: ``_isDataStale``, bolusová brána) — jedno číslo, jeden význam. Hodinky
#: nesmí označit za čerstvé to, co telefon označí za staré.
CURRENT_STALE_AFTER = cgm_source_priority.PREFERRED_STALE_AFTER

#: Prahy trendu v mmol/L/min. Shodné s mobilem
#: (``MockCgmService.calculateTrend``), aby šipka na zápěstí odpovídala šipce
#: na telefonu. Počítá se z posledních tří čtení VYBRANÉHO zdroje.
_TREND_FAST = 0.17
_TREND_SLOW = 0.06
_TREND_ARROWS = {
    "rising_fast": "↑",
    "rising": "↗",
    "flat": "→",
    "falling": "↘",
    "falling_fast": "↓",
    "unknown": "?",
}

#: mmol/L → mg/dL. Kanonická jednotka v celé aplikaci i v DB je mmol/L
#: (``glucose_readings.value``); mg/dL je čistě zobrazovací.
#: ⭐ Jedna konstanta (majitel 27. 10. 2026) — zdroj pravdy ``glucose_stats``.
from services.glucose_stats import MGDL_PER_MMOL as _MGDL_PER_MMOL  # noqa: E402


class CurrentStats(BaseModel):
    """⭐ Statistiky za posuvné okno (2026-08-27, kontrakt v1.7).

    ⛔⛔ **TATÁŽ DEFINICE JAKO REPORT PRO LÉKAŘE.** Vzniká výhradně
    v :mod:`services.cgm_window_stats`, který volá tytéž funkce jako
    ``export_report`` (``glucose_stats.glucose_band_percentages`` + filtr
    kvality ``cgm_ingest_guard.stats_exclusion_clause``). Kdyby hodinky
    ukázaly jiný TIR než dokument, který jde doktorce, je to horší, než
    kdyby neukazovaly nic — a tenhle typ chyby v projektu už byl (AUD8-004).
    """

    #: Délka okna v hodinách. ⛔ TIR bez uvedeného okna je nesdělitelné číslo;
    #: widget ho sice na hlavní obrazovce ukázat nemusí, ale MUSÍ ho dostat.
    window_h: int = Field(examples=[24])
    #: % času v cíli — pásmo ``low_threshold ≤ v ≤ high_threshold``.
    tir: float = Field(examples=[68.4])
    #: % času nízko. ⚠️ FIXNÍ klinický práh 3,9 mmol/L (70 mg/dL), NE
    #: ``low_threshold`` — „nízko" je klinická událost, ne osobní preference
    #: (ATTD 2019, a report to má stejně).
    #: ⛔ **NEPATŘÍ do trojice zobrazené jako rozdělení celku** — na to je
    #: ``below`` (viz níž). Widget ho ukazuje jako samostatný řádek
    #: „Pod 3,9 (hypo)".
    tbr: float = Field(examples=[6.2])
    #: ⭐ % času **pod cílem uživatele** (``v < low_threshold``) — kontrakt
    #: v1.9, 2026-08-27. ``below + tir + tar`` je ROZKLAD a sečte se na 100 %.
    #:
    #: ⛔ PROČ to přibylo: hodinky ukázaly „17 % nízko / 88 % v cíli / 0 %
    #: vysoko" = 105 %. ``tbr`` má fixní práh 3,9, ``tir`` začíná na prahu
    #: pacienta — u cíle začínajícího pod 3,9 se pásma překrývají. Trojice pod
    #: popisky „nízko / v cíli / vysoko" se ale čte jako rozdělení celku.
    #: Při ``low_threshold`` == 3,9 (výchozí) je ``below`` == ``tbr``.
    below: float = Field(default=0.0, examples=[4.1])
    #: % času vysoko — pásmo ``v > high_threshold``.
    tar: float = Field(examples=[25.4])
    #: Průměrná glykémie za okno, ve stejné jednotce jako ``glucose``.
    avg: float = Field(examples=[7.8])
    #: Okno PRŮMĚRU v hodinách. Dnes vždy ``== window_h`` — posílá se proto,
    #: že widget podle něj popisuje řádek („Prumer 24 h"); bez něj napíše jen
    #: „Prumer" a uživatel neví, za co. ⚠️ Kdyby se někdy chtěl kratší průměr
    #: (návrh v NAVRH-UI-WIDGET-V2 mluvil o 4 h), změní se TOHLE pole, ne
    #: ``window_h`` — pásma a průměr pak můžou mít každé své okno.
    avg_window_h: int = Field(examples=[24])
    #: Kolik měření se do výpočtu SKUTEČNĚ započítalo (po filtru kvality
    #: i po výběru zdroje). ⚠️ Bez tohohle čísla se procentům nedá věřit.
    count: int = Field(examples=[271])


class CurrentSeries(BaseModel):
    """⌚ W-CIF (23. 10. 2026): řada pro graf ciferníku GlucoBite Face.

    Formát, se kterým widget počítá od v2 (`GlucoBiteCurrent._storeSeries`):
    bez časového razítka u každého bodu — přes BLE záleží na každém bajtu.
    Bod ``i`` patří do 5min okna ``start + i * step_s``.
    ⛔ ``null`` = v tom okně žádné měření (mezera), NIKDY 0 a nic se nedopočítává.
    """
    start: int
    step_s: int
    values: List[Optional[float]]


class CurrentResponse(BaseModel):
    glucose: Optional[float] = None
    #: ⚠️ „mmol/L" nebo „mg/dL" PODLE PROFILU UŽIVATELE. Hodinky jednotku
    #: NEPŘEPOČÍTÁVAJÍ — jen zobrazí, co přijde, včetně popisku.
    unit: str
    trend: str
    trend_arrow: str
    measured_ago_s: Optional[int] = None
    iob_u: Optional[float] = None
    iob_measured_ago_s: Optional[int] = None
    server_time: int
    stale: bool

    # ── ⭐ PŘÍRŮSTEK v1.7 — vše ADITIVNÍ ────────────────────────────────────
    # Starý widget neznámé klíče v JSON slovníku prostě ignoruje (Monkey C),
    # takže nasazení serveru dřív než hodinek nic nerozbije. Všechna nová
    # pole jsou proto volitelná a mají výchozí hodnotu.

    #: Dolní mez cílového rozmezí UŽIVATELE (``user_profiles.target_low``).
    #: ⛔ Prahy se nesmí drátovat do hodinek — widget barví podle JEHO rozmezí.
    #: ⚠️ VE STEJNÉ JEDNOTCE jako ``glucose``: při ``mg/dL`` sem jde 70, ne 3.9.
    low_threshold: Optional[float] = None
    #: Horní mez cílového rozmezí uživatele (``user_profiles.target_high``).
    high_threshold: Optional[float] = None
    #: ⛔ ``null`` = **málo dat** (nový uživatel, čerstvě nasazený senzor).
    #: NIKDY se místo toho neposílají nuly — „0 % v cíli" je tvrzení, a to
    #: nepravdivé; widget na `null` napíše „nedostupne".
    stats: Optional[CurrentStats] = None
    #: ⌚ W-CIF (23. 10. 2026, jen když ``settings.garmin_cifernik_data``):
    #: změna glykémie VYBRANÉHO zdroje proti měření ~5 min staršímu, ve stejné
    #: jednotce jako ``glucose``. ``null`` = staršího měření (5 ± 2 min) není.
    delta: Optional[float] = None
    #: Posledních 3 h po 5 min, jen vybraný zdroj (viz :class:`CurrentSeries`).
    series: Optional[CurrentSeries] = None
    #: 💉 W-CIF 2 (23. 10. 2026, majitel: „čas od posledního píchnutí"): stáří
    #: poslední dávky RYCHLÉHO inzulinu (`insulin_type == "rapid"`, ⛔ priming,
    #: ⛔ smazané) v s, platné v okamžiku odpovědi. ``null`` = server žádnou nezná
    #: (⛔ nikdy 0). Hodinky si z něj spočtou čas dávky a stáří přepočítávají samy.
    last_bolus_ago_s: Optional[int] = None


class BatchRequest(BaseModel):
    device_id: Optional[str] = Field(default=None, max_length=64)
    #: ``{"heart_rate": [[1756200000, 72], [1756200060, 73]], ...}``
    #: Tvar ``[timestamp_unix, hodnota]`` — bez opakování názvu metriky
    #: u každého vzorku, aby dávka prošla přes pomalé BLE.
    #:
    #: ⚠️ ZÁMĚRNĚ ``Any`` MÍSTO ``List[List[float]]``. S přísným typem by
    #: Pydantic celou dávku odmítl 422 kvůli JEDNOMU pokaženému vzorku —
    #: hodinky by ji poslaly znovu, zase by spadla, a data té metriky by se
    #: zasekla NATRVALO. Validace proto celá patří do
    #: :func:`parse_batch_metrics`, která vadné vzorky spočítá a zahodí,
    #: ale zbytek dávky pustí.
    metrics: Dict[str, Any] = Field(default_factory=dict)

    #: ⭐ DOKONČENÉ AKTIVITY (2026-08-26). Aktivita NENÍ vzorek — je to
    #: interval ``{start_ts, end_ts, duration_s, sport, sub_sport, distance_m}``.
    #:
    #: PROČ TADY A NE VLASTNÍ ENDPOINT (rozhodnutí):
    #:  1. **Jeden request na cyklus.** Venu Sq 2 umí při souběžných
    #:     requestech odpojit BLE — kvůli tomu je i ``/current`` v background
    #:     service záměrně serializovaný AŽ za potvrzenou dávku. Druhý endpoint
    #:     by znamenal buď třetí sériový request (delší rádiové okno, víc
    #:     baterie, víc míst, kde to spadne), nebo souběžný (známý problém).
    #:  2. **Kurzor je jeden.** Hodinky posouvají kurzory až podle ``cursor``
    #:     v odpovědi. Rozdělením na dva endpointy vzniknou dvě odpovědi, dvě
    #:     poloviční potvrzení a stav „vzorky potvrzené, aktivity ne".
    #:  3. Kontrakt v2 to takhle rovnou navrhuje (blok ``activities`` uvnitř
    #:     dávky + ``cursor.activity``).
    #:
    #: ⚠️ ``Any`` ze stejného důvodu jako u ``metrics``: jedna pokažená
    #: aktivita nesmí odmítnout celou dávku a zaseknout tím data natrvalo.
    activities: Optional[Any] = None

    #: ⌚ VERZE WIDGETU (od widgetu 1.17.0, server ji ukládá od migrace 0080).
    #:
    #: ⚠️ ZÁMĚRNĚ ``Any`` MÍSTO ``Optional[str]`` a ⛔ **bez ``max_length``** —
    #: ze stejného důvodu jako ``metrics`` a ``activities`` výš. S přísným
    #: typem by jedna pokažená hodnota poslala **celou dávku vzorků** do 422;
    #: hodinky by ji zopakovaly, zase by spadla, a data by se zasekla
    #: NATRVALO. ⇒ Validace tvaru je v
    #: :func:`device_token_service.record_widget_version`, která neplatnou
    #: hodnotu **zahodí** a dávku pustí.
    #:
    #: ⭐ Starší backend tohle pole tiše ignoroval (``BatchRequest`` je
    #: Pydantic v2 **bez** ``extra="forbid"``) — proto šel widget 1.17.0
    #: nasadit dřív než server a hodinky se ⛔ nemusely přehrávat dvakrát.
    widget_version: Optional[Any] = None


class BatchResponse(BaseModel):
    accepted: int
    duplicates: int
    #: ⭐ Poslední timestamp, který server u dané metriky SKUTEČNĚ má.
    #: Hodinky si podle toho posunou kurzor — až po potvrzení, nikdy dřív.
    cursor: Dict[str, int]
    #: Rozpad zahozených vzorků. Nad rámec kontraktu (ten počítá jen s
    #: `accepted`/`duplicates`/`cursor`), ale čistě aditivní — Monkey C
    #: neznámý klíč v JSON slovníku ignoruje. Bez tohohle by „server data
    #: nemá a hodinky nevědí proč" byla neladitelná situace.
    rejected: Dict[str, int] = Field(default_factory=dict)
    #: ⭐ Aktivity se počítají ZVLÁŠŤ od vzorků. Kdyby se sčítaly dohromady,
    #: „přišlo 40 věcí" by neřeklo nic o tom, jestli dorazil trénink.
    activities_accepted: int = 0
    activities_duplicates: int = 0

    # ── ⭐⭐ W33 / kontrakt v2.2: PŘILOŽENÁ GLYKÉMIE ────────────────────────
    #: ⭐ **TOTÉŽ TĚLO, jaké vrací ``GET /garmin-ciq/current``** — vzniká
    #: VÝHRADNĚ v :func:`build_current_payload`, kterou volají obě místa.
    #:
    #: ⛔⛔ **NIKDY SEM NEPSAT DRUHÝ VÝPOČET.** Kdyby se tenhle blok začal
    #: skládat zvlášť, hodinky by po dávce ukázaly jiné číslo než po
    #: samostatném dotazu — a nikdo by nevěděl, které z nich lže. Přesně
    #: tenhle typ chyby v projektu už byl (**AUD8-004**: TIR spočtený
    #: v jednom dokumentu dvakrát a pokaždé jinak).
    #:
    #: PROČ TO TU JE: widget od 1.10.0 druhý request v cyklu ⛔ vůbec
    #: neodešle, když tenhle klíč dostane → **576 → 288 rádiových oken denně**.
    #: Rádio je nejdražší věc, kterou hodinky dělají.
    #:
    #: ``null`` znamená „dotáhni si to sám" — buď server nemá co ukázat
    #: (odpovídá 204 na ``/current``), nebo výpočet selhal. ⛔ Vzorky to
    #: nikdy neohrozí; přiložená glykémie je bonus, vzorky jsou ta práce.
    #:
    #: ⚠️ ZÁMĚRNĚ se neposílá s ``exclude_none``: kdyby ``/batch`` vynechával
    #: prázdná pole a ``/current`` je posílal jako ``null``, byla by to DVĚ
    #: různá těla — a přesně tomu se tu má zabránit. Widget si s ``null``
    #: poradí: ``null instanceof Lang.Dictionary`` je v Monkey C ``false``,
    #: takže se chová jako „klíč tu není" (na tomtéž stojí i jeho ošetření
    #: prázdné odpovědi ``data as ... or Null``).
    current: Optional[CurrentResponse] = None


@router.post(
    "/batch",
    response_model=BatchResponse,
    summary="Dávkový idempotentní ingest z hodinek",
    description=(
        "Přijme až 200 vzorků napříč metrikami a až 20 dokončených aktivit. "
        "Idempotence vzorků podle (user_id, device_id, metric, timestamp), "
        "aktivit podle (user_id, device_id, started_at) — opakované odeslání "
        "se započítá do `duplicates` a NIKDY nevytvoří druhý řádek. "
        "Odpověď obsahuje `cursor` = poslední timestamp, který server u dané "
        "metriky (a u klíče `activity` u aktivit) má; hodinky posouvají svůj "
        "kurzor až podle něj."
    ),
    responses={
        400: {"description": "batch_too_large / too_many_activities / no_metrics"}
    },
)
async def receive_batch(
    request: BatchRequest,
    ctx: DeviceContext = Depends(get_device_context),
    db: AsyncSession = Depends(get_db),
) -> BatchResponse:
    user_id = ctx.user.id
    device_id = _resolve_device_id(ctx, request.device_id)
    now = datetime.now(timezone.utc)
    oldest_allowed = now - MAX_SAMPLE_AGE
    newest_allowed = now + MAX_CLOCK_SKEW

    total_samples = sum(
        len(v) for v in (request.metrics or {}).values()
        if isinstance(v, (list, tuple))
    )
    if total_samples > MAX_SAMPLES_PER_BATCH:
        # ⚠️ Hodinky mají dávku dělit samy. Když sem přijde větší, je něco
        # špatně na jejich straně — a přijmout jen část by tiše ztratilo data
        # (kurzor by se posunul přes vzorky, které server nemá).
        raise HTTPException(status_code=400, detail="batch_too_large")

    if isinstance(request.activities, (list, tuple)) and (
        len(request.activities) > MAX_ACTIVITIES_PER_BATCH
    ):
        raise HTTPException(status_code=400, detail="too_many_activities")

    # ── 1. Roztřídění a validace ────────────────────────────────────────────
    parsed, in_batch_duplicates, rejected = parse_batch_metrics(
        request.metrics, oldest_allowed=oldest_allowed,
        newest_allowed=newest_allowed,
    )
    parsed_activities, activity_rejected = parse_batch_activities(
        request.activities,
        oldest_allowed=now - MAX_ACTIVITY_AGE,
        newest_allowed=newest_allowed,
    )
    # Rozpad důvodů se slévá do jednoho slovníku (klíče mají prefix
    # `activity_`), ať hodinky nemusí číst dvě různá místa.
    rejected.update(activity_rejected)

    # ⌚ 2026-09-24 (`GB-CIQ-REJECTED`): co se zahodilo, MUSÍ být vidět v
    # dohledu — dosud šel rozpad jen zpátky do hodinek (ignorují ho) a do logu
    # jako součet. Počítadlo v paměti procesu, čte ho `/system` (řádek Garmin,
    # pole `rejected`). U `unknown_metric` i JMÉNA metrik — bez nich by dohled
    # řekl „něco se odmítá", ale ne co. ⛔ Nikdy nesmí shodit dávku.
    try:
        _reject_stats.record(
            rejected,
            unknown_metrics={
                m: len(v) for m, v in (request.metrics or {}).items()
                if isinstance(v, (list, tuple)) and m not in BATCH_METRICS
            },
            now=now,
        )
    except Exception:  # noqa: BLE001
        logger.warning("garmin_ciq.batch.reject_stats_failed", user_id=user_id)

    # ── 2. Idempotentní zápis ───────────────────────────────────────────────
    accepted = 0
    if parsed:
        rows = [
            {
                "user_id": user_id,
                "device_id": device_id,
                "metric": metric,
                "timestamp": ts,
                "value": value,
            }
            for (metric, ts), value in parsed.items()
        ]
        # ⭐ DO NOTHING + RETURNING: vrátí PŘESNĚ ty řádky, které opravdu
        # vznikly. `duplicates` = co se nevrátilo. Kdyby tu bylo DO UPDATE,
        # nešlo by „duplicitu" odlišit od „přepsání" bez dalšího čtení.
        stmt = (
            pg_insert(GarminCiqSample)
            .values(rows)
            .on_conflict_do_nothing(
                index_elements=["user_id", "device_id", "metric", "timestamp"]
            )
            .returning(GarminCiqSample.id)
        )
        accepted = len((await db.execute(stmt)).fetchall())

        # Zrcadlení do staré tabulky — bez něj by přechod na /batch tiše
        # odřízl denní rollup, dashboard i doktorský report.
        await _mirror_to_realtime(db, user_id, parsed)

    # ⭐ Aktivity — vlastní tabulka, vlastní idempotenční klíč.
    # ⚠️ Selhání tady NESMÍ shodit už zpracované vzorky. Kdyby výjimka
    # (chybějící tabulka před migrací 0076, pokažený řádek) probublala ven,
    # celá dávka by dostala 500, hodinky by ji poslaly znovu, zase by spadla —
    # a data ze senzorů by se zasekla natrvalo kvůli jednomu tréninku.
    activities_accepted = 0
    activities_duplicates = 0
    if parsed_activities:
        # ⛔⛔ SAVEPOINT, ⛔ NE JEN try/except.
        #
        # 🪤 Do 8. 9. 2026 tu byl holý `try`. Ten sice zachytil výjimku, ⛔ ale
        # NEODDĚLIL zápis aktivit od zbytku transakce. Když `_store_activities`
        # spadne uprostřed (např. porušení FK), PostgreSQL označí **celou**
        # transakci za vadnou — a následný `db.commit()` níž pak selže
        # `InFailedSqlTransaction`. ⇒ Jeden pokažený trénink by shodil zápis
        # VZORKŮ, které už v té chvíli byly uložené.
        #
        # ⭐ To je přesně to, čemu měl ten `try` zabránit: aby data ze senzorů
        # nezasekl jeden trénink. Bez savepointu ta ochrana ⛔ nefungovala.
        #
        # `begin_nested()` otevře SAVEPOINT: když blok vyhodí, vrátí se
        # ⛔ jen on a transakce zůstane použitelná.
        try:
            async with db.begin_nested():
                activities_accepted, activities_duplicates = await _store_activities(
                    db, user_id, device_id, parsed_activities
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "garmin_ciq.activities_failed",
                user_id=user_id, error=str(exc)[:200],
            )
            rejected["activity_write_failed"] = len(parsed_activities)

    if ctx.jti:
        await device_token_service.touch_last_seen(db, ctx.jti)
        # ⌚ Verze widgetu (0080). ⛔ Nevyhazuje a ⛔ nezapisuje při každém
        # cyklu — viz docstring té funkce. Jede pod týmž commitem níž.
        await device_token_service.record_widget_version(
            db, ctx.jti, request.widget_version
        )
    await db.commit()

    duplicates = len(parsed) - accepted + in_batch_duplicates

    # ── 3. Kurzor ───────────────────────────────────────────────────────────
    cursor = await _read_cursor(
        db, user_id, device_id, metrics=set(request.metrics or {})
    )
    # Kurzor aktivit se čte, jen když hodinky nějaké poslaly — jinak by každý
    # obyčejný cyklus platil dotaz navíc.
    if isinstance(request.activities, (list, tuple)) and request.activities:
        try:
            activity_cursor = await _read_activity_cursor(db, user_id, device_id)
            if activity_cursor is not None:
                cursor[ACTIVITY_CURSOR_KEY] = activity_cursor
        except Exception as exc:  # noqa: BLE001
            # Chybějící kurzor = hodinky si nechají svůj a pošlou znovu.
            # Server to zahodí jako duplicitu. Bezpečný stav.
            logger.warning(
                "garmin_ciq.activity_cursor_failed",
                user_id=user_id, error=str(exc)[:200],
            )

    # ── 4. ⭐⭐ PŘILOŽENÁ GLYKÉMIE — ušetřený druhý request ──────────────────
    #    (widget: W33 / 1.10.0 · server: W34 · kontrakt v2.4, sekce 3c)
    #
    # ⭐ TOHLE JE TA ZMĚNA, KTERÁ PŮLÍ RÁDIOVÁ OKNA: 576 → 288 denně.
    # Widget ≥ 1.10.0 (`GlucoBiteBackground.onBatchReceive`) po nalezení klíče
    # `current` nastaví `_currentTried = true` a samostatný `GET /current`
    # v tomhle cyklu ⛔ vůbec neodešle. Rádio je nejdražší věc, kterou hodinky
    # dělají — jedno probuzení místo dvou.
    #
    # ⛔⛔ **TĚLO SE SDÍLÍ S `GET /current`** — `build_current_payload` je
    # JEDINÉ místo, kde vzniká. Kdyby si to `/batch` skládal po svém, ukázaly
    # by hodinky po dávce jiné číslo než po samostatném dotazu (nález
    # **AUD8-004**). ⛔ Sem nikdy nepsat vlastní verzi ani „zjednodušenou".
    #
    # ⛔⛔ **NESMÍ SHODIT VZORKY.** Ty jsou ta práce; glykémie je bonus.
    # Proto se to dělá AŽ PO `commit()` (výše) a v `try`: kdyby výpočet spadl
    # (nedostupný profil, chyba IOB, cokoli), vzorky už jsou trvale uložené,
    # odpověď odejde **bez** `current` a widget si ho dotáhne zvlášť — přesně
    # tak, jak to dělal do dneška. Horší varianta by byla 500: hodinky by
    # dávku poslaly znovu, zase by spadla, a data by se zasekla NATRVALO.
    # ⚠️ `rollback()` je nutný: po chybě na úrovni DB je transakce neplatná
    # a session by odcházela rozbitá do poolu.
    #
    # ⚠️ PROČ SE NEPŘIKLÁDÁ PODMÍNĚNĚ (např. „jen když je hodnota čerstvá"):
    # tělo se skládá **teď**, v tomhle requestu, ne z cache. Samostatný
    # `/current` o pár sekund později by nad týmiž daty vrátil doslova totéž
    # včetně `stale` — vynechat přiložení u zastaralé hodnoty by tedy
    # nezískalo čerstvější číslo, jen by to stálo to rádiové okno, kvůli
    # kterému se tohle celé dělá. „Zastaralá glykémie zadarmo" je nebezpečná
    # jen tehdy, když je STARŠÍ než to, co by přišlo samostatně — a to tady
    # ⛔ nastat nemůže, dokud se výsledek nezačne kešovat.
    # Jediné, co přiložení opravdu vypíná, je „server nemá co ukázat"
    # (= `/current` by vrátil 204) — pak klíč zůstane `null` a widget si
    # 204 dotáhne sám, protože v odpovědi na dávku ho poslat nelze.
    current: Optional[CurrentResponse] = None
    try:
        current = await build_current_payload(db, user_id, now=now)
    except Exception as exc:  # noqa: BLE001
        logger.warning(
            "garmin_ciq.batch.current_failed",
            user_id=user_id, error=str(exc)[:200],
        )
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            pass

    logger.info(
        "garmin_ciq.batch",
        user_id=user_id,
        accepted=accepted,
        duplicates=duplicates,
        rejected=sum(rejected.values()),
        activities_accepted=activities_accepted,
        current_attached=current is not None,
    )
    return BatchResponse(
        accepted=accepted,
        duplicates=duplicates,
        cursor=cursor,
        rejected=rejected,
        activities_accepted=activities_accepted,
        activities_duplicates=activities_duplicates,
        current=current,
    )


def parse_batch_metrics(
    metrics: Optional[Dict[str, Any]],
    *,
    oldest_allowed: datetime,
    newest_allowed: datetime,
) -> tuple[Dict[tuple[str, datetime], float], int, Dict[str, int]]:
    """Roztřiď a zvaliduj vzorky z dávky. Čistá funkce (kvůli testům bez DB).

    Vrací ``(parsed, in_batch_duplicates, rejected)``:
      * ``parsed`` — ``{(metrika, čas): hodnota}``. Slovník ZÁROVEŇ dedupuje
        uvnitř dávky: kdyby hodinky poslaly tentýž vzorek dvakrát,
        ``ON CONFLICT`` by na tom sice neztroskotal, ale počty
        ``accepted``/``duplicates`` v odpovědi by přestaly sedět.
      * ``in_batch_duplicates`` — kolik takových vzorků bylo.
      * ``rejected`` — rozpad zahozených podle důvodu.

    ⚠️ Jediný vzorek NIKDY neshodí celou dávku. Hodinky by ji poslaly znovu,
    zase by selhala a data by se zasekla natrvalo. Vadné vzorky se počítají
    a zahazují, zbytek projde.
    """
    parsed: Dict[tuple[str, datetime], float] = {}
    rejected: Dict[str, int] = {}
    in_batch_duplicates = 0

    def _reject(reason: str) -> None:
        rejected[reason] = rejected.get(reason, 0) + 1

    for metric, samples in (metrics or {}).items():
        if not isinstance(samples, (list, tuple)):
            # Metrika, u které nepřišel seznam (např. `"heart_rate": 72`).
            # Nedá se z toho nic vytěžit, ale ani to nesmí shodit dávku.
            _reject("malformed")
            continue

        bounds = BATCH_METRICS.get(metric)
        if bounds is None:
            # Neznámá metrika NESHODÍ celou dávku — novější widget smí posílat
            # věci, o kterých tenhle server ještě neví. Jen se spočítají.
            for _ in samples:
                _reject("unknown_metric")
            continue

        low, high = bounds
        for sample in samples:
            if not isinstance(sample, (list, tuple)) or len(sample) != 2:
                _reject("malformed")
                continue
            raw_ts, raw_value = sample
            try:
                ts = datetime.fromtimestamp(float(raw_ts), tz=timezone.utc)
                value = float(raw_value)
            except (TypeError, ValueError, OSError, OverflowError):
                _reject("malformed")
                continue

            if ts < oldest_allowed:
                # Kontrakt: starší než 48 h → `stale_sample`, hodinky je zahodí.
                _reject("stale_sample")
                continue
            if ts > newest_allowed:
                # Hodinky se špatně nastavenými hodinami by jinak posunuly
                # kurzor daleko dopředu a utnuly tím všechna další data.
                _reject("future_sample")
                continue
            if not (low <= value <= high):
                _reject("out_of_range")
                continue

            key = (metric, ts)
            if key in parsed:
                in_batch_duplicates += 1
                continue
            parsed[key] = value

    return parsed, in_batch_duplicates, rejected


async def _read_cursor(
    db: AsyncSession, user_id: int, device_id: str, *, metrics: set[str]
) -> Dict[str, int]:
    """``{metrika: poslední timestamp, který server má}`` — unixové sekundy.

    ⚠️ Kurzor je per ``(user, device, metric)``, ne jen per metrika. Kdyby byl
    společný pro celý účet, druhé hodinky by ho posunuly dopředu a ty první by
    přeskočily svoje vlastní nová data.

    ⚠️ Metrika, u které server NIC nemá, se do odpovědi **nedává**. Vrátit tam
    nulu by hodinkám řeklo „jsi na začátku epochy" a ony by poslaly všechno
    znovu; chybějící klíč naopak znamená „nech si svůj kurzor".
    """
    if not metrics:
        return {}
    known = [m for m in metrics if m in BATCH_METRICS]
    if not known:
        return {}

    rows = await db.execute(
        select(GarminCiqSample.metric, func.max(GarminCiqSample.timestamp))
        .where(
            GarminCiqSample.user_id == user_id,
            GarminCiqSample.device_id == device_id,
            GarminCiqSample.metric.in_(known),
        )
        .group_by(GarminCiqSample.metric)
    )
    cursor: Dict[str, int] = {}
    for metric, max_ts in rows.all():
        if max_ts is None:
            continue
        if max_ts.tzinfo is None:  # pojistka pro naivní hodnotu z DB
            max_ts = max_ts.replace(tzinfo=timezone.utc)
        cursor[metric] = int(max_ts.timestamp())
    return cursor


# ═══════════════════════════════════════════════════════════════════════════
#  AKTIVITY — validace, idempotentní zápis, kurzor
# ═══════════════════════════════════════════════════════════════════════════

def parse_batch_activities(
    activities: Any,
    *,
    oldest_allowed: datetime,
    newest_allowed: datetime,
) -> tuple[List[Dict[str, Any]], Dict[str, int]]:
    """Zvaliduj blok ``activities`` z dávky. Čistá funkce (kvůli testům bez DB).

    Vrací ``(parsed, rejected)``. ``parsed`` je seznam slovníků připravených
    k zápisu, seřazený podle ``started_at``.

    ⚠️ Jedna pokažená aktivita NIKDY neshodí celou dávku — stejné pravidlo jako
    u vzorků. Hodinky by ji poslaly znovu, zase by selhala, a se vzorky uvnitř
    téže dávky by se zasekly i ony.

    Důvody zahození mají prefix ``activity_``, aby se v jednom slovníku
    ``rejected`` nesplynuly s důvody u vzorků.
    """
    parsed: Dict[datetime, Dict[str, Any]] = {}
    rejected: Dict[str, int] = {}

    def _reject(reason: str) -> None:
        rejected[reason] = rejected.get(reason, 0) + 1

    if not isinstance(activities, (list, tuple)):
        if activities is not None:
            _reject("activity_malformed")
        return [], rejected

    for raw in activities:
        if not isinstance(raw, dict):
            _reject("activity_malformed")
            continue

        try:
            start_ts = float(raw["start_ts"])
            started_at = datetime.fromtimestamp(start_ts, tz=timezone.utc)
        except (KeyError, TypeError, ValueError, OSError, OverflowError):
            _reject("activity_malformed")
            continue

        sport = _as_enum_value(raw.get("sport"))
        if sport is None:
            # Bez sportu je z aktivity jen anonymní interval — a `sport` je
            # NOT NULL sloupec. Radši nic než řádek, který nic neříká.
            _reject("activity_malformed")
            continue

        duration_s = _activity_duration(raw, started_at)
        if duration_s is None:
            _reject("activity_bad_duration")
            continue

        if started_at < oldest_allowed:
            _reject("activity_stale")
            continue
        if started_at > newest_allowed:
            # Hodinky se špatně nastavenými hodinami by jinak posunuly kurzor
            # daleko dopředu a utnuly tím všechny další aktivity.
            _reject("activity_future")
            continue

        distance_m = _activity_distance(raw.get("distance_m"), duration_s)
        if distance_m is None and raw.get("distance_m") not in (None, 0):
            # Vzdálenost přišla, ale nedala se jí věřit (viz `_activity_distance`).
            # Aktivitu si necháme — interval a sport jsou to hlavní.
            _reject("activity_distance_dropped")

        if started_at in parsed:
            # Tentýž začátek dvakrát v jedné dávce. Vyhrává POZDĚJŠÍ záznam:
            # bývá to ten obohacený o `sub_sport` z `onActivityCompleted`.
            _reject("activity_dup_in_batch")

        parsed[started_at] = {
            "started_at": started_at,
            "ended_at": started_at + timedelta(seconds=duration_s),
            "duration_s": duration_s,
            "sport": sport,
            "sub_sport": _as_enum_value(raw.get("sub_sport")),
            "distance_m": distance_m,
        }

    return [parsed[k] for k in sorted(parsed)], rejected


def _as_enum_value(value: Any) -> Optional[int]:
    """``Activity.Sport`` / ``Activity.SubSport`` jako číslo 0–255, nebo ``None``.

    Hodinky posílají číselný enum. Cokoli mimo rozsah je pokažené čtení —
    ``SmallInteger`` by přeteklo a v reportu by z toho vznikl nesmyslný sport.
    """
    if isinstance(value, bool) or value is None:
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if 0 <= number <= 255 else None


def _activity_duration(raw: Dict[str, Any], started_at: datetime) -> Optional[int]:
    """Trvání v sekundách. Bere ``duration_s``, jinak dopočítá z ``end_ts``.

    ⚠️ ``end_ts`` se ZÁMĚRNĚ nepoužívá jako zdroj pravdy, když je k dispozici
    ``duration_s``: konec je na hodinkách odvozený od začátku, takže dvě
    nesouhlasná čísla znamenají pokažený záznam, ne dvě měření.
    """
    value = raw.get("duration_s")
    if value is None:
        end_ts = raw.get("end_ts")
        if end_ts is None:
            return None
        try:
            value = float(end_ts) - started_at.timestamp()
        except (TypeError, ValueError):
            return None
    try:
        duration = int(float(value))
    except (TypeError, ValueError):
        return None
    if not (MIN_ACTIVITY_DURATION_S <= duration <= MAX_ACTIVITY_DURATION_S):
        return None
    return duration


def _activity_distance(value: Any, duration_s: int) -> Optional[int]:
    """Vzdálenost v metrech, nebo ``None``, když jí nejde věřit.

    ✅ 2026-08-27: jednotka ``UserProfile.UserActivity.distance`` je podle
    dokumentace Garminu **v metrech** („Distance covered by the activity in
    meters"). Do té doby tu stálo „není ověřená" — záměna s
    ``ActivityMonitor.Info.distance``, což je jiná třída a **centimetry**.

    🪤 Kontrola přesto zůstává a jde na **průměrnou rychlost**, ne na
    vzdálenost: chytí i poškozenou hodnotu, nesmyslně krátké ``duration_s``
    a budoucí zdroj aktivit s jinou jednotkou. Viz ``MAX_ACTIVITY_SPEED_MS``.

    Radši chybějící údaj než tichá lež v lékařském reportu. Hodinky dělají
    tutéž kontrolu už u sebe (``GlucoBiteActivities._distance``) — tady je
    proto, že server nesmí věřit klientovi.
    """
    if value is None:
        return None
    try:
        meters = int(float(value))
    except (TypeError, ValueError):
        return None
    if meters <= 0:
        return None
    if duration_s > 0 and (meters / duration_s) > MAX_ACTIVITY_SPEED_MS:
        return None
    return meters


async def _store_activities(
    db: AsyncSession,
    user_id: int,
    device_id: str,
    activities: List[Dict[str, Any]],
) -> tuple[int, int]:
    """Idempotentní zápis aktivit. Vrací ``(accepted, duplicates)``.

    ⭐ Idempotence stojí na ``UNIQUE (user_id, device_id, started_at)``.
    Opakované odeslání téže aktivity **nikdy** nevytvoří druhý řádek.

    PROČ NEJDŘÍV ``SELECT`` A TEPRVE PAK ``UPSERT``
    -----------------------------------------------
    U vzorků stačí ``DO NOTHING ... RETURNING`` a ``accepted`` je přesně počet
    vrácených řádků. Tady to nejde: aktivita se **doplňuje**. ``sub_sport``
    chodí jen z události ``onActivityCompleted`` a může dorazit až v pozdější
    dávce než sám interval z historie — takže ``DO NOTHING`` by tu informaci
    natrvalo zahodil. A z ``DO UPDATE`` zase nejde odlišit „nové" od
    „přepsané" bez čtení. Jeden ``SELECT`` předem dá obojí přesně.

    SLUČOVÁNÍ PŘI KONFLIKTU
    -----------------------
    * ``ended_at`` / ``duration_s`` — novější hlášení vyhrává.
    * ``sub_sport`` / ``distance_m`` — ``COALESCE(nové, staré)``: NIKDY se
      nepřepíše známá hodnota na ``NULL``. Zpětná historie ``sub_sport``
      neobsahuje, takže bez tohohle by doslání z historie smazalo to jediné,
      co odlišuje posilovnu od běhu na pásu.
    * ``started_at`` se nemění nikdy — je to klíč.
    """
    from models.garmin_activity import GarminActivity

    starts = [a["started_at"] for a in activities]
    existing = set(
        (
            await db.execute(
                select(GarminActivity.started_at).where(
                    GarminActivity.user_id == user_id,
                    GarminActivity.device_id == device_id,
                    GarminActivity.started_at.in_(starts),
                )
            )
        )
        .scalars()
        .all()
    )
    # Pojistka pro naivní hodnoty z DB (SQLite v testech je vrací bez zóny).
    existing = {
        ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts
        for ts in existing
    }

    rows = [
        {
            "user_id": user_id,
            "device_id": device_id,
            "source": "ciq_widget",
            **activity,
        }
        for activity in activities
    ]
    table = GarminActivity.__table__
    stmt = pg_insert(GarminActivity).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "device_id", "started_at"],
        set_={
            "ended_at": stmt.excluded.ended_at,
            "duration_s": stmt.excluded.duration_s,
            "sport": stmt.excluded.sport,
            "sub_sport": func.coalesce(
                stmt.excluded.sub_sport, table.c.sub_sport
            ),
            "distance_m": func.coalesce(
                stmt.excluded.distance_m, table.c.distance_m
            ),
            "updated_at": func.now(),
        },
    )
    await db.execute(stmt)

    duplicates = len(existing)
    return len(activities) - duplicates, duplicates


async def _read_activity_cursor(
    db: AsyncSession, user_id: int, device_id: str
) -> Optional[int]:
    """Poslední ``started_at``, který server u těchhle hodinek SKUTEČNĚ má.

    ⚠️ Per ``(user, device)`` — stejně jako kurzor vzorků. Kdyby byl společný
    pro účet, druhé hodinky by ho posunuly dopředu a ty první by přeskočily
    svoje vlastní aktivity.

    ``None`` (= klíč se do odpovědi nedá) znamená „nech si svůj kurzor".
    Vrátit nulu by hodinkám řeklo „jsi na začátku epochy" a ony by poslaly
    celou historii znovu.
    """
    from models.garmin_activity import GarminActivity

    max_ts = (
        await db.execute(
            select(func.max(GarminActivity.started_at)).where(
                GarminActivity.user_id == user_id,
                GarminActivity.device_id == device_id,
            )
        )
    ).scalar()
    if max_ts is None:
        return None
    if max_ts.tzinfo is None:  # pojistka pro naivní hodnotu z DB
        max_ts = max_ts.replace(tzinfo=timezone.utc)
    return int(max_ts.timestamp())


async def _mirror_to_realtime(
    db: AsyncSession,
    user_id: int,
    parsed: Dict[tuple[str, datetime], float],
) -> None:
    """Zrcadlení čtyř historických metrik do ``garmin_realtime_readings``.

    Na téhle tabulce visí denní rollup (``aggregate_realtime_to_daily``),
    ``/latest``, ``/history`` a datová vrstva modelu. Widget v2 posílá data
    jinam, takže bez zrcadlení by se dashboard i report tiše zastavily.

    Zápis jde stejným UPSERTem jako legacy ``/data`` (AUD8-028), takže se nic
    nezduplikuje ani nepřepíše na NULL.
    """
    by_ts: Dict[datetime, dict] = {}
    for (metric, ts), value in parsed.items():
        column = _MIRROR_COLUMNS.get(metric)
        if column is None:
            continue
        by_ts.setdefault(ts, {})[column] = int(round(value))
    if by_ts:
        await _upsert_realtime_rows(db, user_id, by_ts)


async def _upsert_realtime_rows(
    db: AsyncSession, user_id: int, by_ts: Dict[datetime, dict]
) -> None:
    """UPSERT do ``garmin_realtime_readings`` (AUD8-028, migrace 0063).

    ``COALESCE(EXCLUDED.x, current)`` = pozdější, částečný push nikdy nepřepíše
    už uloženou hodnotu na NULL. Sdílí ho legacy ``/data`` i nový ``/batch``,
    aby existovala jediná definice toho, jak se do téhle tabulky zapisuje.
    """
    columns = REALTIME_COLUMNS
    rows = [
        {
            "user_id": user_id,
            "timestamp": ts,
            **{c: values.get(c) for c in columns},
        }
        for ts, values in by_ts.items()
    ]
    if not rows:
        return

    table = GarminRealtimeReading.__table__
    stmt = pg_insert(GarminRealtimeReading).values(rows)
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "timestamp"],
        set_={
            col: func.coalesce(stmt.excluded[col], table.c[col])
            for col in columns
        },
    )
    await db.execute(stmt)


# ═══════════════════════════════════════════════════════════════════════════
#  WIDGET v2 — 4. AKTUÁLNÍ GLYKÉMIE + IOB (displej hodinek) — LOGIKA
# ═══════════════════════════════════════════════════════════════════════════
# ⚠️ Modely (`CurrentStats`, `CurrentResponse`) a konstanty téhle sekce jsou
# ZÁMĚRNĚ výš, nad blokem `/batch` — důvod je u nich popsaný.


async def build_current_payload(
    db: AsyncSession,
    user_id: int,
    *,
    now: Optional[datetime] = None,
) -> Optional[CurrentResponse]:
    """⭐⭐ **JEDINÉ MÍSTO, KDE VZNIKÁ TĚLO „aktuální stav pro hodinky".**

    Vrací hotový :class:`CurrentResponse`, nebo ``None`` = „není co ukázat"
    (což ``GET /current`` překládá na **204** a ``POST /batch`` na vynechání
    klíče ``current``).

    ⛔⛔ **PROČ JE TO SDÍLENÁ FUNKCE A NE ZKOPÍROVANÝ KUS KÓDU**
    ------------------------------------------------------------
    Tělo se posílá ze **DVOU** míst:

      1. ``GET /api/v1/garmin-ciq/current`` — samostatný dotaz hodinek,
      2. ``POST /api/v1/garmin-ciq/batch`` → klíč ``current`` v odpovědi
         (⭐ díky tomu widget ≥ 1.10.0 druhý request v cyklu vůbec neodešle:
         **576 → 288 rádiových oken denně**; rádio je nejdražší položka
         spotřeby hodinek).

    Kdyby si každé místo skládalo odpověď samo, hodinky by po dávce mohly
    ukázat jinou glykémii / jiný TIR / jiné IOB než po samostatném dotazu —
    a nešlo by poznat, které z těch čísel lže. **Přesně tenhle typ chyby
    v projektu už byl:** nález **AUD8-004** (TIR spočtený v jednom dokumentu
    dvakrát a pokaždé jinak). ⛔ Proto sem nepatří ŽÁDNÁ větev typu
    „pro batch trochu jinak" — kdyby se cesty měly lišit, přestane platit
    jediná věc, kvůli které to takhle je.

    ⛔ **NIC SE TU NEKEŠUJE.** Výsledek se skládá vždy znovu, v okamžiku
    požadavku. Kdyby se hotové tělo někam odložilo, ``/batch`` by mohl
    přiložit **starší** hodnotu, než jakou by o pár sekund později vrátil
    samostatný ``/current`` — a widget by kvůli té přiložené ten čerstvý
    dotaz **vynechal**. Zastaralá glykémie „zadarmo" je horší než žádná.
    (60s cache uvnitř :mod:`services.cgm_window_stats` je něco jiného: týká
    se JEN statistik za 24 h, je uvnitř sdíleného výpočtu, a proto ji obě
    cesty vidí stejně — rozejít se přes ni nemůžou.)

    ⚠️ **NEDĚLÁ ZÁPISY.** Žádný ``touch_last_seen``, žádný ``commit`` —
    to zůstává na volajícím endpointu, protože každý z nich má svůj vlastní
    životní cyklus transakce (``/batch`` má v ní uložené vzorky).
    """
    # Import až tady: `bolus_calculator_service` je těžký modul a `garmin_ciq`
    # se importuje při startu. Zároveň se tím vyhýbáme kruhu přes routery.
    from services.bolus_calculator_service import _compute_server_iob

    now = now or datetime.now(timezone.utc)

    # ── Glykémie: PŘESNĚ ta samá cesta jako dashboard ───────────────────────
    # `list_recent_for_arbitration` (uvnitř `get_current`) je ten „filtr
    # kvality": bez smazaných, bez kalibrací, bez ručních zadání, nic
    # z budoucnosti. `quality_flag` se ZÁMĚRNĚ nefiltruje — stejně jako na
    # telefonu (označujeme, nezahazujeme).
    # JEDEN dotaz do profilu pro TŘI věci: preferenci zdroje (arbitráž),
    # cílové rozmezí (prahy statistik) a zónu (arbitráž zdrojů ve statistikách).
    # ⚠️ Prahy se ZÁMĚRNĚ berou odsud, ne z konstant — je to tentýž sloupec,
    # ze kterého je bere report (`export_report`, ~ř. 4943).
    profile = (
        await db.execute(
            select(
                UserProfile.data_source_preferences,
                UserProfile.target_low,
                UserProfile.target_high,
                UserProfile.timezone,
            ).where(UserProfile.user_id == user_id)
        )
    ).first()
    prefs = profile.data_source_preferences if profile else None
    tir_low, tir_high = cgm_window_stats.resolve_targets(
        profile.target_low if profile else None,
        profile.target_high if profile else None,
    )
    repo = GlucoseReadingRepository(db)
    # Rozepsané na dva kroky (místo `repo.get_current`) ZÁMĚRNĚ: potřebujeme
    # kromě výsledku arbitráže i samotnou řadu čtení, ze které se počítá trend.
    # Je to tatáž dvojice volání, kterou `repo.get_current` dělá uvnitř —
    # tedy stejný dotaz i stejná arbitráž jako na dashboardu.
    readings = await repo.list_recent_for_arbitration(user_id, now=now)
    selection = cgm_source_priority.select_current(
        readings, cgm_source_priority.parse_preference(prefs), now=now
    )

    if selection.chosen is None:
        # ⛔ „Není co ukázat" — volající to přeloží na 204 (hodinky ukážou
        # pomlčku), NIKDY na nulu. Nula by se dala přečíst jako těžká
        # hypoglykémie.
        return None

    chosen = selection.chosen
    age = now - chosen.timestamp
    stale = age > CURRENT_STALE_AFTER

    unit = await _resolve_glucose_unit(db, user_id)
    if unit == "mg/dL":
        glucose = float(round(chosen.value * _MGDL_PER_MMOL))
    else:
        glucose = round(chosen.value, 1)

    trend = _trend_from_series(readings, chosen.source_id)

    # ── ⌚ W-CIF: delta + řada pro ciferník (vypínač, výchozí VYPNUTO) ───────
    # ⛔ Jen ZOBRAZENÍ uložených měření — žádná matematika dávky ani IOB.
    # Jen VYBRANÝ zdroj (jako trend): míchání senzorů by graf rozházelo.
    # Řada má vlastní dotaz za 3 h se STEJNÝMI filtry kvality; dotaz výš
    # (45 min) krmí arbitráž a na ten se ⛔ nesahá.
    # Selhání NESMÍ připravit hodinky o glykémii (stejně jako statistiky a IOB).
    delta: Optional[float] = None
    series: Optional[CurrentSeries] = None
    if settings.garmin_cifernik_data:
        try:
            delta = _delta_for_watch(readings, chosen, unit)
            series_readings = await repo.list_recent_for_arbitration(
                user_id, now=now, lookback=_SERIES_LOOKBACK
            )
            series = _series_for_watch(series_readings, chosen.source_id, now, unit)
        except Exception as exc:  # noqa: BLE001
            logger.warning("garmin_ciq.current.cifernik_failed", user_id=user_id,
                           error=str(exc)[:200])
            delta, series = None, None

    # ── ⭐ Statistiky za 24 h: TATÁŽ pravidla jako report ────────────────────
    # ⛔ Nic se tu nepočítá — celý výpočet je v `services.cgm_window_stats`,
    # aby existovala JEDNA definice TIR sdílená s reportem pro lékaře
    # (nález AUD8-004: dvě definice v jednom dokumentu). Fantomové hodnoty
    # (`quality_flag`) vylučuje tentýž filtr jako report.
    # Selhání statistik NESMÍ připravit hodinky o glykémii — jako u IOB.
    #
    # ⚠️ POŘADÍ JE ZÁMĚRNÉ: statistiky (jeden indexovaný SELECT) běží PŘED
    # IOB. Kdyby těžší IOB skončil chybou na úrovni databáze, je transakce
    # neplatná a každý další dotaz v ní selže taky — statistiky by pak
    # nechyběly kvůli sobě, ale kvůli IOB.
    stats: Optional[CurrentStats] = None
    try:
        window = await cgm_window_stats.compute_window_stats(
            db,
            user_id,
            now=now,
            tir_low=tir_low,
            tir_high=tir_high,
            # Zóna JEN pro arbitráž zdrojů; okno je posuvné, takže do procent
            # žádná půlnoc nevstupuje (viz docstring modulu).
            tz=safe_zoneinfo(profile.timezone if profile else None),
        )
    except Exception as exc:  # noqa: BLE001
        logger.warning("garmin_ciq.current.stats_failed", user_id=user_id,
                       error=str(exc)[:200])
        window = None

    if window is not None:
        stats = CurrentStats(
            window_h=window.window_h,
            tir=window.tir,
            tbr=window.tbr,
            # ⭐ v1.9: rozklad dle prahů uživatele (sečte se na 100 %).
            # ⛔ Nepočítá se tady — jde ze stejné sdílené funkce jako zbytek.
            below=window.below,
            tar=window.tar,
            # ⚠️ Průměr i prahy MUSÍ jít ven ve stejné jednotce jako `glucose` —
            # hodinky nic nepřepočítávají a porovnat 3.9 s hodnotou v mg/dL by
            # obarvilo úplně všechno.
            avg=_to_display_unit(window.avg, unit),
            avg_window_h=window.window_h,
            count=window.count,
        )

    # ── IOB: stejná služba jako kalkulačka ──────────────────────────────────
    # `_compute_server_iob` je autoritativní serverový IOB (exponenciála oref0
    # model, per-pero subtypy, bez priming dávek) — tentýž, který vstupuje do
    # bolusového výpočtu. Vlastní kopie výpočtu by dřív nebo později ukázala
    # na zápěstí jiné číslo než v kalkulačce.
    # ⛔ Informativní. Nic na hodinkách z toho nesmí počítat dávku.
    iob_u: Optional[float] = None
    iob_age_s: Optional[int] = None
    # ⭐ B7: parametry aktivního inzulinu UŽIVATELE (jako kalkulačka). Když je
    # nejde načíst, IOB se spočte s hodnotami před B7 a zaloguje se to —
    # hodinky jsou jen informativní a glykémii to nesmí shodit.
    _iob_par = None
    try:
        from services.iob_parametry import efektivni_iob_parametry
        _iob_par = await efektivni_iob_parametry(db, user_id)
    except Exception as exc:  # noqa: BLE001
        logger.warning("garmin_ciq.current.iob_parametry_failed", user_id=user_id,
                       error=str(exc)[:200])
    try:
        from services.bolus_calculator_service import _IOB_PARAMETRY
        _iob_tok = _IOB_PARAMETRY.set(_iob_par)
        try:
            iob_u = await _compute_server_iob(db, user_id)
        finally:
            _IOB_PARAMETRY.reset(_iob_tok)
        iob_age_s = await _newest_dose_age_seconds(db, user_id, now)
    except Exception as exc:  # noqa: BLE001
        # Selhání IOB nesmí připravit hodinky o glykémii — ta je důležitější
        # a IOB je doplněk. Vrátí se jako `null`.
        logger.warning("garmin_ciq.current.iob_failed", user_id=user_id,
                       error=str(exc)[:200])

    # ── 💉 W-CIF 2: stáří posledního bolusu (rychlý inzulin) ─────────────────
    # Samostatný `try`: selhání ⛔ nesmí vzít glykémii ani IOB.
    last_bolus_s: Optional[int] = None
    try:
        last_bolus_s = await _newest_dose_age_seconds(db, user_id, now, insulin_type="rapid")
    except Exception as exc:  # noqa: BLE001
        logger.warning("garmin_ciq.current.last_bolus_failed", user_id=user_id,
                       error=str(exc)[:200])

    return CurrentResponse(
        glucose=glucose,
        unit=unit,
        trend=trend,
        trend_arrow=_TREND_ARROWS[trend],
        measured_ago_s=max(0, int(age.total_seconds())),
        iob_u=iob_u,
        iob_measured_ago_s=iob_age_s,
        server_time=int(now.timestamp()),
        stale=stale,
        low_threshold=_to_display_unit(tir_low, unit),
        high_threshold=_to_display_unit(tir_high, unit),
        stats=stats,
        delta=delta,
        series=series,
        last_bolus_ago_s=last_bolus_s,
    )


@router.get(
    "/current",
    response_model=CurrentResponse,
    summary="Aktuální glykémie a IOB pro displej hodinek",
    description=(
        "Bere glykémii STEJNOU cestou jako dashboard (priorita CGM zdrojů + "
        "filtr kvality) a IOB ze stejné služby jako bolus kalkulačka, aby "
        "hodinky neukazovaly jiné číslo než telefon. "
        "⭐ Od v1.7 vrací i cílové rozmezí uživatele (low_threshold/"
        "high_threshold) a blok `stats` = TIR / % nízko / % vysoko / průměr / "
        "počet měření za posledních 24 h. ⛔ Statistiky používají TUTÉŽ "
        "definici a tentýž filtr kvality jako report pro lékaře (viz "
        "services/cgm_window_stats.py) — rozejít se nesmí. `stats` = null "
        "znamená MÁLO DAT, nikdy se místo toho neposílají nuly. "
        "204 = uživatel nemá žádná použitelná CGM data. "
        "⛔ Displej, ne budík — alarmy zůstávají na telefonu."
    ),
    responses={204: {"description": "Žádná CGM data k zobrazení"}},
)
async def get_current(
    ctx: DeviceContext = Depends(get_device_context),
    db: AsyncSession = Depends(get_db),
):
    """Tenký obal nad :func:`build_current_payload`.

    ⛔⛔ **NIC SE TU NEPOČÍTÁ.** Celé tělo skládá sdílená funkce, protože
    TOTÉŽ tělo přikládá i ``POST /batch`` pod klíčem ``current`` — a kdyby
    každé místo mělo svůj výpočet, hodinky by po dávce ukázaly jiné číslo než
    po samostatném dotazu (nález **AUD8-004**). Sem patří už jen tři věci:
    HTTP status, ``touch_last_seen`` a commit.
    """
    payload = await build_current_payload(db, ctx.user.id)

    if ctx.jti:
        await device_token_service.touch_last_seen(db, ctx.jti)
        await db.commit()

    if payload is None:
        # ⛔ 204, ne nula a ne prázdné číslo — hodinky ukážou pomlčku.
        # Nula by se dala přečíst jako těžká hypoglykémie.
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    return payload


def _to_display_unit(value_mmol: float, unit: str) -> float:
    """mmol/L → jednotka, kterou hodinky zobrazují.

    ⚠️ Kanonická jednotka v DB i ve všech výpočtech je mmol/L; mg/dL je čistě
    zobrazovací. Používá se na TOTÉŽ, co `glucose` (×18, zaokrouhleno na celé),
    aby prahy, průměr i aktuální hodnota byly navzájem porovnatelné — jinak by
    widget barvil podle rozmezí v jiné škále, než ve které dostal číslo.
    """
    if unit == "mg/dL":
        return float(round(value_mmol * _MGDL_PER_MMOL))
    return round(value_mmol, 1)


async def _resolve_glucose_unit(db: AsyncSession, user_id: int) -> str:
    """„mmol/L" nebo „mg/dL" podle nastavení uživatele.

    ⚠️ Server nemá pro jednotku typovaný sloupec — je to ČISTĚ ZOBRAZOVACÍ
    preference a kanonicky se všechno počítá i ukládá v mmol/L
    (``glucose_readings.value``). Mobil ji posílá v JSONB blobu
    ``user_app_settings.settings['glucose_unit']`` (klíč `glucose_unit`,
    hodnoty „mmol/L" / „mg/dL"), takže se čte odtamtud — z TÉHOŽ místa, které
    naplňuje telefon.

    FAIL-SAFE: cokoli chybějícího nebo nečekaného → „mmol/L" (výchozí hodnota
    v mobilu). Špatně uložené nastavení nesmí shodit displej hodinek.

    📌 Nedostatek: dokud uživatel nesynchronizoval nastavení (nová instalace),
       blob neexistuje a hodinky ukážou mmol/L. Pro testera s mg/dL je to
       potřeba ověřit — viz poznámka v předávacím zápisu.
    """
    try:
        raw = (
            await db.execute(
                select(UserAppSettings.settings).where(
                    UserAppSettings.user_id == user_id
                )
            )
        ).scalar()
    except Exception as exc:  # noqa: BLE001
        logger.warning("garmin_ciq.unit_lookup_failed", error=str(exc)[:200])
        return "mmol/L"

    if isinstance(raw, dict):
        value = raw.get("glucose_unit")
        if isinstance(value, str) and value.strip().lower() in ("mg/dl", "mgdl"):
            return "mg/dL"
    return "mmol/L"


def _trend_from_series(readings, source_id: Optional[str]) -> str:
    """Trend VYBRANÉHO zdroje z jeho posledních tří čtení.

    Prahy jsou shodné s mobilem (±0,17 a ±0,06 mmol/L/min), aby šipka na
    zápěstí seděla se šipkou na telefonu. Míchat čtení ze dvou senzorů by
    trend udělalo prakticky náhodným, proto se počítá jen z jednoho zdroje.
    (⚠️ Dřív tu byl odkaz na serverovou službu prediktivního hypo — ta byla
    23. 9. 2026 smazána jako mrtvý kód; odůvodnění je v komentáři
    v ``routers/bolus_calculator.py``.)

    Vrací jednu z hodnot kontraktu: ``rising_fast`` | ``rising`` | ``flat`` |
    ``falling`` | ``falling_fast`` | ``unknown``.
    """
    if source_id is None:
        return "unknown"
    same = _points_of_source(readings, source_id)

    if len(same) < 3:
        return "unknown"
    recent = same[-3:]
    dt_min = (recent[-1][0] - recent[0][0]).total_seconds() / 60.0
    if dt_min <= 0:
        return "unknown"
    rate = (recent[-1][1] - recent[0][1]) / dt_min

    if rate > _TREND_FAST:
        return "rising_fast"
    if rate > _TREND_SLOW:
        return "rising"
    if rate < -_TREND_FAST:
        return "falling_fast"
    if rate < -_TREND_SLOW:
        return "falling"
    return "flat"


def _points_of_source(readings, source_id: str) -> list[tuple[datetime, float]]:
    """Čtení JEDNOHO zdroje jako ``(čas UTC, mmol/L)``, seřazená od nejstaršího.

    Společné pro trend, deltu i řadu ciferníku — ať všechny tři berou body
    úplně stejně (vadný čas / hodnota se přeskočí, naivní čas = UTC).
    """
    same: list[tuple[datetime, float]] = []
    for r in readings or ():
        if cgm_source_priority.source_id_for_reading(
            getattr(r, "source", None)
        ) != source_id:
            continue
        ts = getattr(r, "timestamp", None)
        if not isinstance(ts, datetime):
            continue
        if ts.tzinfo is None:  # pojistka pro naivní hodnotu z DB
            ts = ts.replace(tzinfo=timezone.utc)
        try:
            same.append((ts, float(r.value)))
        except (TypeError, ValueError):
            continue
    same.sort(key=lambda item: item[0])
    return same


# ⌚ W-CIF (23. 10. 2026): řada a delta pro ciferník GlucoBite Face.
#: 36 oken po 5 min = 3 h (ciferník nabízí 1 h / 3 h — majitel O2).
_SERIES_STEP_S = 300
_SERIES_SLOTS = 36
_SERIES_LOOKBACK = timedelta(seconds=_SERIES_STEP_S * _SERIES_SLOTS)
#: Delta = proti měření ~5 min staršímu; tolerance ±2 min (Dexcom à 5 min,
#: Libre à 1 min). Mimo toleranci ⇒ ``None`` (⛔ nic se neodhaduje).
_DELTA_BACK = timedelta(minutes=5)
_DELTA_TOLERANCE = timedelta(minutes=2)


def _series_for_watch(
    readings, source_id: Optional[str], now: datetime, unit: str
) -> Optional[CurrentSeries]:
    """Posledních 3 h VYBRANÉHO zdroje po 5min oknech zarovnaných na hodiny.

    Poslední okno je to, ve kterém leží ``now`` (⇒ výpadek se na konci řady
    projeví jako ``null`` — ciferník ho ukáže jako mezeru). V okně s víc
    měřeními (Libre à 1 min) vyhrává nejnovější. Nic z budoucnosti.
    ``None`` = v celém okně není ani jeden bod.
    """
    if source_id is None:
        return None
    now_ts = int(now.timestamp())
    start = now_ts - now_ts % _SERIES_STEP_S - (_SERIES_SLOTS - 1) * _SERIES_STEP_S
    values: list[Optional[float]] = [None] * _SERIES_SLOTS
    for ts, value in _points_of_source(readings, source_id):
        t = int(ts.timestamp())
        if t < start or t > now_ts:
            continue
        values[(t - start) // _SERIES_STEP_S] = _to_display_unit(value, unit)
    if all(v is None for v in values):
        return None
    return CurrentSeries(start=start, step_s=_SERIES_STEP_S, values=values)


def _delta_for_watch(readings, chosen, unit: str) -> Optional[float]:
    """Hlavní hodnota − měření téhož zdroje nejblíž 5 min před ní (± 2 min).

    ⛔ Bez takového měření ``None`` (ne 0). Rozdíl se počítá v mmol/L a až pak
    převede do jednotky displeje — stejně jako ``glucose``.
    """
    source_id = getattr(chosen, "source_id", None)
    if source_id is None:
        return None
    chosen_ts = chosen.timestamp
    if chosen_ts.tzinfo is None:
        chosen_ts = chosen_ts.replace(tzinfo=timezone.utc)
    target = chosen_ts - _DELTA_BACK
    best: Optional[tuple[datetime, float]] = None
    for ts, value in _points_of_source(readings, source_id):
        if ts >= chosen_ts or abs(ts - target) > _DELTA_TOLERANCE:
            continue
        if best is None or abs(ts - target) < abs(best[0] - target):
            best = (ts, value)
    if best is None:
        return None
    diff = float(chosen.value) - best[1]
    if unit == "mg/dL":
        return float(round(diff * _MGDL_PER_MMOL)) + 0.0
    return round(diff, 1) + 0.0


async def _newest_dose_age_seconds(
    db: AsyncSession, user_id: int, now: datetime, insulin_type: Optional[str] = None
) -> Optional[int]:
    """Stáří nejnovější dávky, kterou SERVER zná (vstup do IOB).

    Tohle je poctivá odpověď na „jak čerstvý je podklad pro IOB". Samotné IOB
    se počítá teď, ale je jen tak dobré, jak je dosynchronizovaný inzulinový
    ledger — když telefon nesynchronizoval, číslo roste a je to vidět.
    Vrací ``None``, když server nemá žádnou relevantní dávku.

    ⭐ W-CIF 2: ``insulin_type="rapid"`` = jen rychlý inzulin („čas od posledního
    píchnutí" na hodinkách). Bez parametru beze změny (všechny typy, vstup IOB).
    """
    from models.insulin_dose import InsulinDose

    cond = [
        InsulinDose.user_id == user_id,
        InsulinDose.is_deleted.is_(False),
        InsulinDose.is_prime.is_(False),
        InsulinDose.timestamp <= now,
    ]
    if insulin_type is not None:
        cond.append(InsulinDose.insulin_type == insulin_type)
    max_ts = (
        await db.execute(select(func.max(InsulinDose.timestamp)).where(*cond))
    ).scalar()
    if max_ts is None:
        return None
    if max_ts.tzinfo is None:  # pojistka pro naivní hodnotu z DB
        max_ts = max_ts.replace(tzinfo=timezone.utc)
    return max(0, int((now - max_ts).total_seconds()))
