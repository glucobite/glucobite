"""FB-F (2026-07): Proaktivní risk alerty — read-only endpoint pro mobil.

GET /api/v1/alerts/proactive → aktuální jemné proaktivní signály + recovery
status + personalizované rizikové hodiny, aby si je mobil mohl POLLOVAT a
zobrazit (informativní bannery/notifikace). NIC neupravuje inzulín; anti-spam
(edge-trigger) řeší tasks/proactive_alerts_monitor.py přes notification_log —
tenhle endpoint jen ČTE spočtené signály + nedávno zalogované jemné alerty.

Multi-user: vždy `current_user.id` (Depends(get_current_user)). Styl zrcadlí
routers/statistics.py (Pydantic response modely + jeden GET).
"""
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from routers.auth import get_current_user
from services import proactive_alerts_service as pas
from utils.i18n import resolve_locale

router = APIRouter(prefix="/alerts", tags=["alerts"])

# Jemné alerty, které edge-triggered loguje proactive_alerts_monitor. Bereme je
# z notification_log jako „aktivní" (F3/F6 za 24 h, týdenní F8 za 7 dní).
_GENTLE_TYPES = ("night_hypo_nudge", "post_exercise_watch", "weekly_recovery")


# ── Response modely (schéma pro mobilní tým) ─────────────────────────────

class ProactiveAlertItem(BaseModel):
    type: str                 # night_hypo_nudge | post_exercise_watch | weekly_recovery
    fired_at: str             # ISO
    message: str              # lokalizované jemné znění (service.get_alert_message)
    extra: Optional[dict] = None


class RecoveryStatusOut(BaseModel):
    status: str               # low | normal | good  (FB-F4 banner vstup)
    hrv_today: Optional[float] = None
    hrv_baseline: Optional[float] = None
    readiness_today: Optional[float] = None
    readiness_baseline: Optional[float] = None
    available: bool
    # ⭐ 2026-09-04: z JAKÉHO DNE data jsou (ISO datum) + jestli jsou starší než
    # limit (`pas.CURRENT_MAX_AGE_DAYS`). Dřív se poslední dostupný den bral jako
    # „dnešek" bez ohledu na stáří → týden stará recovery krmila banner.
    as_of: Optional[str] = None
    stale: bool = False


class NightHypoRiskOut(BaseModel):
    level: str                # elevated | normal
    score: int
    factors: List[str]


class PostExerciseOut(BaseModel):
    detected: bool
    steps_today: Optional[int] = None
    steps_baseline: Optional[int] = None
    note: Optional[str] = None


class WeeklyRecoveryOut(BaseModel):
    flag: bool                # low_recovery_high_variability
    glucose_cv: Optional[float] = None
    hrv_z: Optional[float] = None
    week_hrv_mean: Optional[float] = None
    baseline_hrv_mean: Optional[float] = None


class WearableCoverageOut(BaseModel):
    source: str               # oura | garmin | health_connect
    label: str
    days_present: int
    coverage_pct: float
    last_date: Optional[str] = None
    gap_days: Optional[int] = None
    ever: bool
    # prompt „doplnit/přepojit zdroj". ⛔ U Health Connectu je VŽDY False —
    # pokrytí HC měří jen ruční pull-to-refresh v mobilu, ne stav zdroje
    # (viz proactive_alerts_service.COVERAGE_NO_ATTENTION_SOURCES).
    needs_attention: bool
    # ⭐ 2026-09-09 (rozbor tří stavů, B-01) — ADITIVNÍ pole, starší APK je
    # ignoruje. Řádek se vrací JEN pro zdroj, který uživatel MÁ (token /
    # spárování), takže `configured` je vždy True; `state` = ok / gap /
    # never_arrived / pending. Zdroj, který nemá, v seznamu VŮBEC není.
    configured: bool = True
    state: Optional[str] = None
    connected_since: Optional[str] = None


class RiskyHoursOut(BaseModel):
    hours: List[int]          # pražské hodiny dne (0–23)
    source: str               # personalized | default
    total_lows: int


class ProactiveAlertsResponse(BaseModel):
    active_alerts: List[ProactiveAlertItem]
    recovery_status: RecoveryStatusOut
    night_hypo_risk: NightHypoRiskOut
    post_exercise: PostExerciseOut
    weekly_recovery_variability: WeeklyRecoveryOut
    wearables_coverage: List[WearableCoverageOut]
    risky_hours: RiskyHoursOut
    server_time: str


@router.get(
    "/proactive",
    response_model=ProactiveAlertsResponse,
    summary="FB-F: proaktivní risk signály + aktivní jemné alerty (mobil poll)",
)
async def get_proactive_alerts(
    request: Request,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> ProactiveAlertsResponse:
    """Read-only: signály se počítají on-demand (levné dotazy — malé denní tabulky
    + SQL agregace pro hodinovou distribuci a CV). Monitor je zvlášť edge-triggerer,
    takže `active_alerts` už jsou anti-spam-ované (jen to, co monitor zalogoval)."""
    from models.notification_log import NotificationLog

    now = datetime.now(timezone.utc)

    # P-05: jazyk lokalizovaných textů (jemný alert message + night-hypo faktory).
    # Accept-Language → čeština (utils.i18n.resolve_locale). Default cs → beze změny.
    locale = resolve_locale(request=request)

    # 1) Spočítej aktuální signály (recovery / night-hypo / exercise / weekly /
    #    coverage / risky_hours) — multi-user přes current_user.id.
    signals = await pas.compute_proactive_signals(db, current_user.id, locale=locale)

    # 2) „Aktivní" jemné alerty = nedávno zalogované monitorem. F3/F6 drž 24 h,
    #    týdenní F8 až 7 dní.
    since = now - timedelta(days=7)
    res = await db.execute(
        select(NotificationLog)
        .where(
            NotificationLog.user_id == current_user.id,
            NotificationLog.type.in_(_GENTLE_TYPES),
            NotificationLog.fired_at >= since,
        )
        .order_by(NotificationLog.fired_at.desc())
    )
    day_ago = now - timedelta(hours=24)
    active: List[ProactiveAlertItem] = []
    for r in res.scalars().all():
        if r.type != "weekly_recovery" and r.fired_at < day_ago:
            continue  # denní typy starší než 24 h už nejsou „aktivní"
        active.append(ProactiveAlertItem(
            type=r.type,
            fired_at=r.fired_at.isoformat(),
            message=pas.get_alert_message(r.type, locale),  # P-05: lokalizované
            # extra = plain JSONB (revert D-02 → NEšifrované, čteme přímo).
            extra=r.extra,
        ))

    return ProactiveAlertsResponse(
        active_alerts=active,
        recovery_status=RecoveryStatusOut(**signals["recovery_status"]),
        night_hypo_risk=NightHypoRiskOut(**signals["night_hypo_risk"]),
        post_exercise=PostExerciseOut(**signals["post_exercise"]),
        weekly_recovery_variability=WeeklyRecoveryOut(
            **signals["weekly_recovery_variability"]
        ),
        wearables_coverage=[
            WearableCoverageOut(**c) for c in signals["wearables_coverage"]
        ],
        risky_hours=RiskyHoursOut(**signals["risky_hours"]),
        server_time=now.isoformat(),
    )
