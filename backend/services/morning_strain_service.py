"""
M299: Morning Metabolic Strain Score (0-100).

Composite score predicting probability of worse glycemic control today,
based on Oura Ring nocturnal biometrics.

Weight consensus (4 AI research analyses):
- Temperature deviation: 30%  (strongest illness predictor)
- HRV z-score vs 7d baseline: 25%  (autonomic stress)
- Sleep score/quality: 25%  (recovery quality)
- RHR delta vs 7d baseline: 15%  (cardiovascular stress)
- Readiness score: 5%  (Oura composite, supplemental)

Risk levels:
- 0-24:  "low"      🟢 běžný den
- 25-49: "mild"     🟡 mírná zátěž
- 50-74: "elevated" 🟠 vyšší zátěž — častěji se koukni na glykémii
- 75+:   "high"     🔴 náročnější den — častěji glykémie, při vysokých ketony

⭐ B25.4 (3. 10. 2026, M-129 zbytek): ⛔ ŽÁDNÁ rada k dávce („konzervativní
dávkování", „opatrnější bolus/dávkování", „nemocenský režim"). Skóre je
🔬 interní ukazatel GlucoBite (zátěž podle teploty, HRV, spánku, klidového
tepu a readiness), ne předpověď. Text čte mobilní dashboard (pole ``tip``).

NOT a clinical diagnostic tool. Informational only.
"""
import logging
from datetime import timedelta
from statistics import mean, stdev

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.oura_daily_sleep import OuraDailySleep
from models.oura_daily_readiness import OuraDailyReadiness
from utils.time_utils import resolve_user_timezone, today_prague

logger = logging.getLogger("glucobite.morning_strain")

MIN_BASELINE_DAYS = 3

#: INT10: nejstarší noc, o kterou se ranní predikce smí opřít (0 = dnešní,
#: 1 = včerejší den pacienta). Starší ⇒ `available=false`.
MAX_NIGHT_AGE_DAYS = 1
#: INT10: důvod `available=false`, když poslední noc je starší než včera.
REASON_NO_RECENT_NIGHT = "no_recent_night"

#: ⭐ O110 → C (rozhodnutí majitele 26. 9. 2026, V4-20): kolik složek smí
#: chybět, aby se ranní predikce ještě ukázala. Chybí-li VÍC, skóre z půlky
#: dat by klamalo víc, než pomáhá (DK11) ⇒ `available=false` + důvod.
#: Jedna chybějící složka = jako dřív (neutrální příspěvek + „Chybí: …").
MAX_UNKNOWN_COMPONENTS = 1
#: O110: důvod `available=false`, když chybí víc než MAX_UNKNOWN_COMPONENTS.
REASON_TOO_MANY_UNKNOWN = "too_many_unknown_components"

# ── Risk level thresholds ─────────────────────────────────────────
# ⭐ B25.4 (3. 10. 2026, M-129): popisky i tipy BEZ rady k dávce. 🪤 Dřív
# „opatrnejsi davkovani" / „Konzervativni davkovani" / „opatrnejsi bolus" —
# člověk si ubral dávku a byl vysoko. Zátěž se popisuje, dávku řeší člověk
# s lékařem. Strážní test: test_b25_report_texty_2026_10_03.py.
RISK_LEVELS = [
    (75, "high", "Vysoka zatez"),
    (50, "elevated", "Vyssi zatez"),
    (25, "mild", "Mirna zatez"),
    (0,  "low", "Nizka zatez"),
]

RISK_TIPS = {
    "high": "Náročnější den — častěji se koukni na glykémii. Při vysokých hodnotách nezapomeň na ketony.",
    "elevated": "Den s vyšší zátěží — sleduj glykémii o něco častěji.",
    "mild": "Běžný den s mírnou zátěží.",
    "low": "Běžný den.",
}


def _clamp(val: float, lo: float = 0.0, hi: float = 100.0) -> float:
    return max(lo, min(hi, val))


async def calculate_morning_strain(
    db: AsyncSession,
    user_id: int,
) -> dict | None:
    """
    Compute Morning Metabolic Strain Score for today.
    Returns None if insufficient Oura data.
    """
    # TIMEZONE-FIX D5 2026-07: lokální dnešek, ne serverový (UTC) den — Oura
    # date-only tabulky jsou v lokálním dni; krátce po půlnoci by UTC den vybral
    # špatné "dnes" (latest) i 8denní baseline okno.
    # TZ-PACIENT (2026-09-22): lokální = zóna PACIENTA z profilu. "Ranní" zátěž
    # musí být ráno pacienta. ⛔ Jediný zdroj zóny = `resolve_user_timezone`.
    # Fail-safe: profil bez zóny → Europe/Prague → chování BEZE ZMĚNY.
    today = today_prague(await resolve_user_timezone(db, user_id))
    week_ago = today - timedelta(days=8)

    # 1. Load recent sleep data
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
        return None

    latest = sleep_rows[0]
    baseline_rows = sleep_rows[1:]

    # INT10 (V4-H 2026-09-26): ranní predikce smí stát JEN na dnešní nebo
    # včerejší noci (den pacienta). Dřív se vzal nejnovější řádek z 8 dní —
    # zelený odznak „nízké riziko" se tak mohl opírat o týden stará data.
    # ⛔ Stará noc ⇒ `available=false` + důvod (DK11: neznalost ≠ „v pořádku").
    if latest.date < today - timedelta(days=MAX_NIGHT_AGE_DAYS):
        return {
            "available": False,
            "reason": REASON_NO_RECENT_NIGHT,
            "last_date": latest.date.isoformat(),
        }

    # 2. Compute baselines
    hrv_vals = [s.average_hrv for s in baseline_rows if s.average_hrv]
    rhr_vals = [s.average_heart_rate for s in baseline_rows if s.average_heart_rate]

    if not hrv_vals:
        return None

    hrv_7d_avg = mean(hrv_vals)
    hrv_7d_sd = stdev(hrv_vals) if len(hrv_vals) >= 3 else hrv_7d_avg * 0.15
    rhr_7d_avg = mean(rhr_vals) if rhr_vals else None

    # 3. Latest night values
    # INT10: chybějící teplota = NEVÍME (⛔ ne „0 °C odchylky = bez rizika").
    # Příspěvek zůstává 0 (riziko nevymýšlíme), ale hodnota jde ven jako null
    # a komponenta se jmenuje v `unknown_components`.
    temp_dev = latest.temperature_deviation
    hrv_today = latest.average_hrv
    rhr_today = latest.average_heart_rate
    sleep_score = latest.score

    # 4. Load readiness — INT10: jen TÉŽE noci jako `latest` (⛔ nejnovější
    # z libovolného dne).
    rd_result = await db.execute(
        select(OuraDailyReadiness)
        .where(
            OuraDailyReadiness.user_id == user_id,
            OuraDailyReadiness.date == latest.date,
        )
        .order_by(OuraDailyReadiness.date.desc())
        .limit(1)
    )
    readiness = rd_result.scalar()
    readiness_score = readiness.score if readiness else None

    unknown_components = [
        name for name, value in (
            ("temperature", temp_dev),
            ("hrv", hrv_today),
            ("sleep", sleep_score),
            ("rhr", rhr_today),
            ("readiness", readiness_score),
        ) if value is None
    ]

    # ⭐ O110 → C (V4-20): chybí-li víc než jedna složka, skóre se ⛔ NEPOČÍTÁ
    # ani neposílá. Modelová situace: prsten neměřil teplotu a připravenost
    # ještě není ⇒ dřív „25/100 — nízké riziko" (ze známých údajů by vyšlo
    # třeba 40). Nově `available=false` + důvod + které složky chybí + noc.
    # ⭐ Stará APK (1.15) čte jen `available` ⇒ badge prostě neukáže (stejně
    # jako u `insufficient_data`), nic nespadne. Na dávku vliv nemá.
    if len(unknown_components) > MAX_UNKNOWN_COMPONENTS:
        return {
            "available": False,
            "reason": REASON_TOO_MANY_UNKNOWN,
            "date": latest.date.isoformat(),
            "unknown_components": unknown_components,
        }

    # ── Component scoring (each 0-100) ───────────────────────────

    # Temperature: 0 at 0°C deviation, 100 at +1.0°C (linear, clamped)
    temp_component = (
        _clamp(temp_dev / 1.0 * 100) if temp_dev is not None and temp_dev > 0 else 0
    )
    temp_contribution = round(temp_component * 0.30)

    # HRV z-score: 0 at z=0, 100 at z=-2 (lower HRV = worse)
    if hrv_today and hrv_7d_sd > 0:
        hrv_z = (hrv_today - hrv_7d_avg) / hrv_7d_sd
        hrv_component = _clamp((-hrv_z) / 2.0 * 100)  # negative z = high strain
    else:
        hrv_z = 0.0
        hrv_component = 0
    hrv_contribution = round(hrv_component * 0.25)

    # Sleep score inverse: 0 at score=100, 100 at score=0
    if sleep_score is not None:
        sleep_component = _clamp((100 - sleep_score))
    else:
        sleep_component = 50  # neutral if missing
    sleep_contribution = round(sleep_component * 0.25)

    # RHR delta: 0 at 0% rise, 100 at +20% rise
    if rhr_today and rhr_7d_avg and rhr_7d_avg > 0:
        rhr_delta_pct = (rhr_today - rhr_7d_avg) / rhr_7d_avg
        rhr_component = _clamp(rhr_delta_pct / 0.20 * 100) if rhr_delta_pct > 0 else 0
    else:
        rhr_delta_pct = 0.0
        rhr_component = 0
    rhr_contribution = round(rhr_component * 0.15)

    # Readiness inverse: 0 at score=100, 100 at score=0
    if readiness_score is not None:
        readiness_component = _clamp(100 - readiness_score)
    else:
        readiness_component = 50
    readiness_contribution = round(readiness_component * 0.05)

    # ── Total score ───────────────────────────────────────────────
    total = _clamp(
        temp_contribution + hrv_contribution + sleep_contribution
        + rhr_contribution + readiness_contribution
    )
    score = round(total)

    # ── Risk level ────────────────────────────────────────────────
    risk_level = "low"
    prediction = RISK_LEVELS[-1][2]
    for threshold, level, label in RISK_LEVELS:
        if score >= threshold:
            risk_level = level
            prediction = label
            break

    tip = RISK_TIPS.get(risk_level, "")

    result_dict = {
        "available": True,
        "score": score,
        "risk_level": risk_level,
        "date": latest.date.isoformat(),
        # INT10: které složky chybí (nevíme) — mobil je nesmí číst jako 0.
        "unknown_components": unknown_components,
        "components": {
            "temperature": {
                "value": round(temp_dev, 2) if temp_dev is not None else None,
                "contribution": temp_contribution,
            },
            "hrv": {
                "value": round(hrv_today, 1) if hrv_today else None,
                "z_score": round(hrv_z, 2),
                "baseline_avg": round(hrv_7d_avg, 1),
                "contribution": hrv_contribution,
            },
            "sleep": {
                "value": sleep_score,
                "contribution": sleep_contribution,
            },
            "rhr": {
                "value": round(rhr_today, 1) if rhr_today else None,
                "delta_pct": round(rhr_delta_pct * 100, 1),
                "contribution": rhr_contribution,
            },
            "readiness": {
                "value": readiness_score,
                "contribution": readiness_contribution,
            },
        },
        "prediction": prediction,
        "tip": tip,
    }

    logger.info(
        "morning_strain.calculated",
        extra={"user_id": user_id, "score": score, "risk_level": risk_level},
    )

    return result_dict


def strain_for_day_detail(
    sleep_row,
    baseline_hrv_avg: float,
    baseline_hrv_sd: float,
    baseline_rhr_avg: float | None,
    readiness_score: int | None = None,
) -> dict:
    """⭐ V4-19 (V4-H Předat 5, vlna V5-C): denní zátěž pro report se STEJNÝMI
    pravidly jako ranní skóre (:func:`calculate_morning_strain`, INT10).

    Dřív report počítal jinak: chybějící spánek = 13 bodů a připravenost = 3
    (ranní skóre: round(50 × 0,25) = 12 a round(50 × 0,05) = 2) a nevěděl,
    KTERÉ složky chyběly. Teď vrací i ``unknown_components`` (DK11: neznámo
    ≠ 0 ⇒ report napíše, u kolika dní skóre stojí na neúplných datech).
    Chybějící teplota / HRV / RHR přispívají 0 (riziko se nevymýšlí), stejně
    jako v ranním skóre. ⚠️ Skóre spánku se bere z ``OuraDailySleep.score``
    jako dosud — u starých dnů tam může být připravenost (O111, 🔒 čeká na
    rozhodnutí majitele).
    """
    temp_dev = sleep_row.temperature_deviation
    hrv_today = sleep_row.average_hrv
    rhr_today = sleep_row.average_heart_rate
    sleep_score = sleep_row.score

    unknown_components = [
        name for name, value in (
            ("temperature", temp_dev),
            ("hrv", hrv_today),
            ("sleep", sleep_score),
            ("rhr", rhr_today),
            ("readiness", readiness_score),
        ) if value is None
    ]

    temp_component = (
        _clamp(temp_dev / 1.0 * 100) if temp_dev is not None and temp_dev > 0 else 0
    )
    temp_c = round(temp_component * 0.30)

    if hrv_today and baseline_hrv_sd > 0:
        hrv_z = (hrv_today - baseline_hrv_avg) / baseline_hrv_sd
        hrv_component = _clamp((-hrv_z) / 2.0 * 100)
    else:
        hrv_component = 0
    hrv_c = round(hrv_component * 0.25)

    sleep_component = _clamp(100 - sleep_score) if sleep_score is not None else 50
    sleep_c = round(sleep_component * 0.25)

    if rhr_today and baseline_rhr_avg and baseline_rhr_avg > 0:
        rhr_delta = (rhr_today - baseline_rhr_avg) / baseline_rhr_avg
        rhr_component = _clamp(rhr_delta / 0.20 * 100) if rhr_delta > 0 else 0
    else:
        rhr_component = 0
    rhr_c = round(rhr_component * 0.15)

    readiness_component = (
        _clamp(100 - readiness_score) if readiness_score is not None else 50
    )
    rd_c = round(readiness_component * 0.05)

    return {
        "score": round(_clamp(temp_c + hrv_c + sleep_c + rhr_c + rd_c)),
        "unknown_components": unknown_components,
    }


def calculate_strain_for_day(
    sleep_row,
    baseline_hrv_avg: float,
    baseline_hrv_sd: float,
    baseline_rhr_avg: float | None,
    readiness_score: int | None = None,
) -> int:
    """
    Pure function: compute strain score for a single day.
    Used by report to compute strain for each day in the period.
    ⭐ V4-19: jen skóre z :func:`strain_for_day_detail` (stejná pravidla).
    """
    return strain_for_day_detail(
        sleep_row, baseline_hrv_avg, baseline_hrv_sd, baseline_rhr_avg,
        readiness_score=readiness_score,
    )["score"]
