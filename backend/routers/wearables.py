"""Denní data z náramků pro dashboard v appce — ⭐ JEDNÍM PRAVIDLEM.

PROČ TENHLE ROUTER
------------------
Mobilní appka si dnes tahá wearable data ze tří míst zvlášť
(``/garmin/daily-data``, ``/oura/latest``, ``/health-connect/daily``) a
rozhoduje si sama, co zobrazí. To je **čtvrtá definice** téhož pravidla vedle
reportu, alertů a pipeline modelu — a přesně takhle vznikl nález **AUD8-004**
(TIR spočítaný v jednom dokumentu dvakrát jinak).

Tenhle endpoint vrací hodnoty už rozhodnuté společným resolverem
``services/wearable_source_priority.py``. Appka pak jen kreslí.

⛔ CO TENHLE ROUTER NEDĚLÁ
--------------------------
* **Nesčítá zdroje.** Per den vyhrává jeden — proto nemůže dojít k dvojímu
  započtení kroků (Garmin i telefon je hlásí oba).
* **Nespouští alarm.** Je to čtení pro zobrazení; hypo/hyper cesta je jinde
  a preferencí zdroje se záměrně neřídí.
* **Nevstupuje do výpočtu dávky.**

⭐ KAŽDÁ HODNOTA NESE ZDROJ. Bez toho by uživatel po výměně náramku viděl
skok v grafu a neměl jak zjistit proč.
"""
from datetime import timedelta
from typing import Optional

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.user_profile import UserProfile
from routers.auth import get_current_user
from services import wearable_source_priority as _wp
from services import wearable_source_registry as _wsr
from utils.time_utils import resolve_user_timezone, today_prague

router = APIRouter(prefix="/wearables", tags=["wearables"])

#: Strop okna. 90 dní × 18 metrik je ~1600 řádků na dotaz — dost pro grafy
#: a pořád jeden index-scan na zdroj.
MAX_DAYS = 90


class WearableValue(BaseModel):
    """⭐ Hodnota VŽDY se zdrojem — holé číslo se odsud nevrací."""
    value: float
    source: str
    source_label: str


class WearableDay(BaseModel):
    date: str
    metrics: dict[str, WearableValue]


class WearableDailyResponse(BaseModel):
    days: list[WearableDay]
    #: Kolik dnů dodal který zdroj, per metrika — proveniencie pro UI
    #: („tep: Garmin 12 dní, Oura 2 dny").
    sources: dict[str, dict[str, int]]
    #: Metrika → slovní popis agregace. ⭐ Appka to má zobrazit u čísla:
    #: číslo, u kterého není poznat, jak vzniklo, umí lhát (nález B2).
    aggregation: dict[str, str]
    #: Metriky, které má odkud dostat (uživatel má zdroj připojený), ale
    #: v okně nic nedorazilo. ⭐ POZITIVNÍ DETEKCE — appka má ukázat „zdroj
    #: nedodává", ne prázdné místo. ⛔ 2026-09-09 (rozbor B-06): dřív sem
    #: padla KAŽDÁ prázdná metrika — i ta, jejíž zdroj uživatel nikdy neměl,
    #: a appka psala „vaše připojená zařízení to neposílají" o zařízeních,
    #: která neexistovala.
    missing: list[str]
    #: ⚪ Metriky, jejichž ŽÁDNÝ zdroj uživatel nemá (dle registru). Appka je
    #: NEMÁ kreslit jako „neměřeno" — tahle data prostě nesbírá. Aditivní
    #: pole: starší APK ho ignoruje (a tyhle metriky už nedostane v `missing`).
    not_configured: list[str] = []


@router.get(
    "/daily",
    response_model=WearableDailyResponse,
    summary="Denní metriky z náramků, sloučené podle priority zdrojů",
    description=(
        "Vrací denní wearable metriky už ROZHODNUTÉ společným resolverem "
        "(Garmin / Oura / Health Connect), každou se zdrojem. Priorita se "
        "rozhoduje per metrika a respektuje volbu uživatele v profilu. "
        "⛔ Zdroje se nikdy nesčítají — per den vyhrává jeden."
    ),
)
async def get_wearable_daily(
    days: int = Query(default=14, ge=1, le=MAX_DAYS),
    metrics: Optional[str] = Query(
        default=None,
        description="Čárkou oddělený seznam metrik; prázdné = všechny.",
    ),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    # TZ-PACIENT (2026-09-22): "dnešek" je den PACIENTA (user_profiles.timezone),
    # ne natvrdo pražský. Denní přehled wearables je tabulka po kalendářních
    # dnech — když se den řeže jinde, než ho žije pacient, poslední řádek je
    # rozdělaný cizí den. ⛔ Jediný zdroj zóny = `resolve_user_timezone`.
    # Fail-safe: profil bez zóny → Europe/Prague → okno BEZE ZMĚNY.
    _user_tz = await resolve_user_timezone(db, current_user.id)
    to_date = today_prague(_user_tz)
    from_date = to_date - timedelta(days=days - 1)

    requested = _wp.known_metrics()
    if metrics:
        wanted = {m.strip() for m in metrics.split(",") if m.strip()}
        # Neznámá metrika se tiše zahodí (ne 400): appka může být novější
        # i starší než server a rozbít dashboard kvůli překlepu v query
        # je horší než ukázat o jednu hodnotu míň.
        requested = tuple(m for m in requested if m in wanted)

    prefs_row = (
        await db.execute(
            select(UserProfile.data_source_preferences).where(
                UserProfile.user_id == current_user.id
            )
        )
    ).scalar_one_or_none()
    user_prefs = prefs_row or {}

    by_day: dict = {}
    sources: dict[str, dict[str, int]] = {}
    missing: list[str] = []
    not_configured: list[str] = []

    # ⭐ 2026-09-09: které zdroje uživatel MÁ — z registru (Oura = token,
    # Garmin = aktivní device token, HC = z dat v okně). FAIL-SAFE: když
    # přehled selže, chová se to jako dřív (všechno prázdné = `missing`).
    _overview = None
    try:
        from datetime import datetime as _dt, time as _time

        # RUN4-TZ (31. 10. 2026): okno přehledu zdrojů = TÝŽ den pacienta
        # jako `from_date` / `to_date` výš (dřív natvrdo Praha ⇒ u pacienta
        # v New Yorku okno posunuté o 6 h proti řádkům tabulky). Profil bez
        # zóny ⇒ `resolve_user_timezone` = Praha ⇒ u majitele BEZE ZMĚNY.
        _tz = _user_tz
        _overview = await _wsr.build_report_overview(
            db, current_user.id,
            _dt.combine(from_date, _time.min, tzinfo=_tz),
            _dt.combine(to_date + timedelta(days=1), _time.min, tzinfo=_tz),
            tz_name=getattr(_tz, "key", None) or "Europe/Prague",
        )
    except Exception:  # noqa: BLE001 — popisná vrstva, nesmí shodit dashboard
        _overview = None

    for metric in requested:
        resolved = await _wp.resolve_daily(
            db, current_user.id, metric, from_date, to_date,
            user_prefs=user_prefs,
        )
        if not resolved:
            # ⚪ žádný zdroj metriky nemá → `not_configured` (appka o tom mlčí);
            # ⛔ zdroj má, ale nic nepřišlo → `missing` (appka řekne „nedodává").
            if _wsr.metric_has_source(metric, _overview) is False:
                not_configured.append(metric)
            else:
                missing.append(metric)
            continue
        sources[metric] = _wp.source_breakdown(resolved)
        for day, point in resolved.items():
            try:
                value = float(point.value)
            except (TypeError, ValueError):
                continue
            by_day.setdefault(day, {})[metric] = WearableValue(
                value=value,
                source=point.source,
                source_label=_wp.SOURCE_LABELS.get(point.source, point.source),
            )

    return WearableDailyResponse(
        days=[
            WearableDay(date=day.isoformat(), metrics=by_day[day])
            for day in sorted(by_day)
        ],
        sources=sources,
        aggregation={m: _wp.METRIC_AGGREGATION[m] for m in requested
                     if m in _wp.METRIC_AGGREGATION},
        missing=missing,
        not_configured=not_configured,
    )
