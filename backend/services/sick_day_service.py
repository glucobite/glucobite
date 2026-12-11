"""
M298: Sick Day Detection Service.

Detects signs of illness/inflammation from Oura Ring nocturnal biometrics.
DM1 patients experience +20-50% insulin resistance during illness.
Oura can detect onset 1-3 days BEFORE symptoms via temperature, HRV, RHR.

IMPORTANT: GlucoBite NEVER automatically adjusts doses.
This is an INFORMATIONAL service only — user confirms all actions.

Clinical references:
- Oura temperature deviation correlates with CRP inflammatory markers (Grant et al. 2020)
- HRV depression precedes illness symptoms by 24-72h (Stone et al. 2021)
- ADA Sick Day Management Guidelines 2025
"""
import logging
from datetime import timedelta
from statistics import mean

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.oura_daily_sleep import OuraDailySleep
from models.oura_daily_readiness import OuraDailyReadiness
from utils.time_utils import resolve_user_timezone, today_prague

logger = logging.getLogger("glucobite.sick_day")

# ── Thresholds (based on 4-AI-research consensus) ────────────────
TEMP_WARNING = 0.3      # °C above personal baseline
TEMP_ALERT = 0.5        # °C
TEMP_URGENT = 0.8       # °C
HRV_DROP_WARNING = 0.10  # 10% drop
HRV_DROP_MILD = 0.15     # 15% drop
HRV_DROP_ALERT = 0.20    # 20% drop
RHR_RISE_ALERT = 0.10    # 10% rise
MIN_BASELINE_DAYS = 3    # minimum days to compute baseline
# ⭐ 2026-09-04: horní hranice stáří „poslední noci". Dřív se `sleep_rows[0]`
# bral jako dnešek BEZ OHLEDU na to, jak je starý — když Oura pár dní mlčela
# (prsten na nabíječce, mrtvý token, vypršelé členství), tvářila se stará noc
# jako dnešní a informativní banner v kalkulačce hlásil „nemoc" ze starých dat.
# 3 dny = stejná tolerance jako `gap_days > 3` u pokrytí wearables.
# ⛔ Detekce NEVSTUPUJE do výpočtu dávky (endpoint je INFORMATIONAL ONLY, viz
# routers/oura.py:/sick-day-check) — mění se jen to, kdy se banner ukáže.
MAX_DATA_AGE_DAYS = 3

# ── B27.2 (M-098, 3. 10. 2026): text nemoci — JEDINÝ zdroj pravdy ─────────
# Runbook B27.2: jeden text ze serveru, mobil ho jen zobrazí (dashboard
# i kalkulačka dávky). ⛔ Bez směru dávky (žádné „opatrnější dávkování"):
# při nemoci se inzulin nevysazuje a jeho potřeba často roste [L5-66].
# Ketony hlavně nad 11,1 mmol/l [L5-01] — ⛔ ne 13,9.
# ⏳ Text čeká na schválení lékařkou (docs/OTAZKY-PRO-DIABETOLOGA.md).
# ⚠️ Mobil má stejnou větu jako záložní konstantu (`kSickDayTextZaloha`
# v mobile/lib/data/remote/oura_api_client.dart) — měnit OBĚ místa naráz.
SICK_DAY_PRAH_KETONU_MMOL = "11,1"
SICK_DAY_NADPIS_UPOZORNENI = "Tělo pod zátěží"
SICK_DAY_NADPIS_VYRAZNE = "Možná nemoc"
# ⭐ U14 / E1 A (majitel 18. 10. 2026): vykání, význam beze změny.
SICK_DAY_TEXT_SABLONA = (
    "🤒 Možná nemoc ({zdroj}: {ukazatele}). Inzulin nevysazujte — při nemoci "
    "potřeba inzulinu často roste. Měřte častěji glykémii a ketony (hlavně nad "
    + SICK_DAY_PRAH_KETONU_MMOL
    + " mmol/l). Postup při nemoci proberte s lékařem."
)


def _cz_cislo(hodnota: float, desetinna: int = 1) -> str:
    """Číslo s desetinnou čárkou (0.6 → „0,6")."""
    return f"{hodnota:.{desetinna}f}".replace(".", ",")


def sestav_text_nemoci(
    severity: str,
    *,
    temp_dev: float,
    hrv_drop_pct: float,
    rhr_rise_pct: float,
    zdroj: str = "Oura",
) -> tuple[str, str]:
    """B27.2: (nadpis, text) upozornění na možnou nemoc. Čistá funkce.

    * nadpis: „Tělo pod zátěží" (warning) / „Možná nemoc" (alert, urgent);
    * text: stejný pro všechny stupně, mění se jen ukazatele v závorce.
    `hrv_drop_pct` a `rhr_rise_pct` jsou podíly (0,18 = 18 %).
    """
    ukazatele: list[str] = []
    if temp_dev > TEMP_WARNING:
        ukazatele.append(f"teplota +{_cz_cislo(temp_dev)} °C")
    if hrv_drop_pct > HRV_DROP_WARNING:
        ukazatele.append(f"HRV −{_cz_cislo(hrv_drop_pct * 100, 0)} %")
    if rhr_rise_pct > RHR_RISE_ALERT:
        ukazatele.append(f"klidový tep +{_cz_cislo(rhr_rise_pct * 100, 0)} %")
    if not ukazatele:
        # Nemělo by nastat (stupeň vzniká jen z těchto ukazatelů) — ale nic
        # nesmí zmizet potichu: řekneme aspoň obecně, odkud signál je.
        ukazatele.append("noční ukazatele")
    nadpis = (
        SICK_DAY_NADPIS_UPOZORNENI if severity == "warning"
        else SICK_DAY_NADPIS_VYRAZNE
    )
    text = SICK_DAY_TEXT_SABLONA.format(
        zdroj=zdroj, ukazatele=", ".join(ukazatele),
    )
    return nadpis, text


async def check_sick_day_indicators(
    db: AsyncSession,
    user_id: int,
) -> dict | None:
    """
    Check Oura nocturnal data for signs of illness/strain.

    Returns None if everything is normal or insufficient data.
    Returns a dict with severity and indicators if strain detected.
    """
    # TIMEZONE-FIX D5 2026-07: lokální dnešek, ne serverový (UTC) den — Oura
    # date-only tabulky jsou v lokálním dni; krátce po půlnoci by UTC den vybral
    # špatné "dnes" (latest) i 8denní baseline okno.
    # TZ-PACIENT (2026-09-22): lokální = zóna PACIENTA z profilu. Nemocný den
    # má pacient tam, kde spí, ne tam, kde stojí server. ⛔ Jediný zdroj zóny =
    # `resolve_user_timezone`. Fail-safe: bez zóny → Europe/Prague → BEZE ZMĚNY.
    today = today_prague(await resolve_user_timezone(db, user_id))
    week_ago = today - timedelta(days=8)  # 8 to include full 7-day window

    # 1. Load recent sleep data (last 8 days)
    result = await db.execute(
        select(OuraDailySleep)
        .where(
            OuraDailySleep.user_id == user_id,
            OuraDailySleep.date >= week_ago,
            OuraDailySleep.date <= today,
        )
        .order_by(OuraDailySleep.date.desc())
    )
    sleep_rows = result.scalars().all()

    if len(sleep_rows) < MIN_BASELINE_DAYS:
        return None  # Not enough data for baseline

    latest = sleep_rows[0]
    baseline_rows = sleep_rows[1:]  # everything except latest = baseline

    # ⭐ 2026-09-04: STARÁ DATA NEJSOU DNEŠEK. Když je poslední noc starší než
    # MAX_DATA_AGE_DAYS, nevíme, jak na tom uživatel je → ❔ NEVÍME, tedy
    # nic netvrdíme (žádný banner). Dřív se stará noc porovnávala se ještě
    # starší baseline a mohla vyrobit „detekci nemoci" ze týden starých dat.
    data_age_days = (today - latest.date).days
    if data_age_days > MAX_DATA_AGE_DAYS:
        logger.info(
            "sick_day.skipped_stale_data",
            extra={"user_id": user_id, "latest_date": latest.date.isoformat(),
                   "age_days": data_age_days},
        )
        return None

    # 2. Compute 7d baselines
    hrv_vals = [s.average_hrv for s in baseline_rows if s.average_hrv]
    rhr_vals = [s.average_heart_rate for s in baseline_rows if s.average_heart_rate]

    if not hrv_vals or not rhr_vals:
        return None

    hrv_7d_avg = mean(hrv_vals)
    rhr_7d_avg = mean(rhr_vals)

    # 3. Latest night values
    temp_dev = latest.temperature_deviation or 0.0
    hrv_today = latest.average_hrv or hrv_7d_avg
    rhr_today = latest.average_heart_rate or rhr_7d_avg
    sleep_score = latest.score

    # 4. Compute deltas
    hrv_drop_pct = (hrv_7d_avg - hrv_today) / hrv_7d_avg if hrv_7d_avg > 0 else 0
    rhr_rise_pct = (rhr_today - rhr_7d_avg) / rhr_7d_avg if rhr_7d_avg > 0 else 0

    # 5. Load latest readiness for supplemental data
    rd_result = await db.execute(
        select(OuraDailyReadiness)
        .where(OuraDailyReadiness.user_id == user_id)
        .order_by(OuraDailyReadiness.date.desc())
        .limit(1)
    )
    readiness = rd_result.scalar()
    readiness_score = readiness.score if readiness else None

    # 6. Severity scoring (OR logic — any single trigger suffices)
    severity = None

    # URGENT: Very high temp OR temp+HRV combo
    if temp_dev > TEMP_URGENT or (temp_dev > TEMP_ALERT and hrv_drop_pct > HRV_DROP_MILD):
        severity = "urgent"
    # ALERT: High temp OR significant HRV drop OR significant RHR rise
    elif temp_dev > TEMP_ALERT or hrv_drop_pct > HRV_DROP_ALERT or rhr_rise_pct > RHR_RISE_ALERT:
        severity = "alert"
    # WARNING: Moderate temp+HRV combo OR moderate single indicators
    elif (temp_dev > TEMP_WARNING and hrv_drop_pct > HRV_DROP_WARNING):
        severity = "warning"
    elif temp_dev > TEMP_WARNING or hrv_drop_pct > HRV_DROP_MILD:
        severity = "warning"

    if severity is None:
        return None

    # 7. ⭐ B27.2 (M-098, 3. 10. 2026): JEDEN text bez směru dávky.
    # Dřív tu podle stupně přibývaly rady „Zvažte opatrnější dávkování
    # inzulinu" a „ketony při CGM > 13,9" — rada SNÍŽIT dávku při nemoci je
    # nebezpečná (potřeba inzulinu při nemoci často ROSTE ⇒ riziko ketoacidózy).
    # Stupeň teď mění jen nadpis (a barvu v mobilu), ne radu.
    nadpis, text = sestav_text_nemoci(
        severity,
        temp_dev=temp_dev,
        hrv_drop_pct=hrv_drop_pct,
        rhr_rise_pct=rhr_rise_pct,
    )

    result_dict = {
        "detected": True,
        "severity": severity,
        "date": latest.date.isoformat(),
        # ⭐ 2026-09-04: stáří dat ve dnech (0 = dnešní noc) — aby UI mohlo
        # napsat, Z JAKÉHO DNE indikátory jsou, ne jen „dnes".
        "data_age_days": data_age_days,
        "temp_deviation": round(temp_dev, 2),
        "hrv_today": round(hrv_today, 1),
        "hrv_7d_avg": round(hrv_7d_avg, 1),
        "hrv_drop_pct": round(hrv_drop_pct * 100, 1),
        "rhr_today": round(rhr_today, 1),
        "rhr_7d_avg": round(rhr_7d_avg, 1),
        "rhr_rise_pct": round(rhr_rise_pct * 100, 1),
        "sleep_score": sleep_score,
        "readiness_score": readiness_score,
        # ⭐ B27.2: mobil (dashboard i kalkulačka) zobrazí JEN tyto dva řetězce.
        "nadpis": nadpis,
        "text": text,
        # Zpětná kompatibilita (starší klienti pole parsují): jediná položka =
        # tentýž text. ⛔ Žádné další věty sem nepřidávat.
        "recommended_actions": [text],
    }

    logger.info(
        "sick_day.detected",
        extra={"user_id": user_id, "severity": severity,
               "temp": temp_dev, "hrv_drop": round(hrv_drop_pct * 100, 1)},
    )

    return result_dict
