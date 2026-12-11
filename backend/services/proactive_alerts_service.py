"""FB-F (2026-07): Proaktivní risk signály — výpočetní jádro (multi-user).

Pattern-based, INFORMATIVNÍ decision-support pro osobní DM1 nástroj majitele.
NIC z toho NEUPRAVUJE inzulín — jsou to jen jemné signály, které edge-triggered
surface-uje mobil (banner/notifikace). Tady se pouze POČÍTÁ (read-only):

  - recovery_status ............ FB-F4/F3 vstup: dnešní HRV/readiness vs 14denní baseline
  - night_hypo_risk ............ FB-F3: večerní jemné skóre rizika noční hypo
  - post_exercise_flag ......... FB-F6: bylo dnes cvičení? → hlídat noc
  - weekly_recovery_variability  FB-F8: týdenní CV glykémie × HRV z-skóre
  - wearables_coverage ......... FB-F10: pokrytí per zdroj (Oura/Garmin/HC) → mezery
  - risky_hours ................ FB-F5: personalizované nejrizikovější hypo hodiny

Bezpečnostní rámec: FB-F3 je SLABÝ prediktor (R²~0,15) → záměrně konzervativní
práh + jemné znění. FB-F4 = jen recovery flag (mobil ukáže „nižší recovery —
častěji se koukni na glykémii"; ⭐ B25.4 3. 10. 2026: bez rady se směrem
dávky), NIKDY sám nemění dávku.

Multi-user: každá funkce se volá s explicitním `user_id`. Denní wearable veličiny
se čtou přes report resolver `resolved_daily` (bere nejlepší zdroj per den → čtenář
je nezávislý na Oura/Garmin/HC). CGM a inzulín přes přímé dotazy; hodinová
distribuce hypo a týdenní CV běží AGREGOVANĚ v SQL, aby byl endpoint levný.
Statistiky jsou záměrně jednoduché heuristiky v1 (dobře okomentované).
"""
import statistics as pystats
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from sqlalchemy import Date, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

# P-04 (2026-07): per-user timezone z profilu (fallback Europe/Prague).
from utils.time_utils import PRAGUE_TZ, resolve_user_timezone
from utils.i18n import translator

# ── Ladicí konstanty (heuristiky v1) ─────────────────────────────────────
RECENT_DAYS = 14              # baseline okno pro recovery / kroky / TDD
RISKY_HOURS_LOOKBACK_DAYS = 60  # historie CGM pro hodinovou distribuci hypo
RISKY_HOURS_MIN_LOWS = 15     # minimum hypo epizod, aby se hodiny personalizovaly
DEFAULT_RISKY_HOURS = [0, 1, 12]  # bezpečný default: 00–02 h + 12–13 h (FB-F5)
COVERAGE_DAYS = 14            # okno pro pokrytí wearables (FB-F10)
# ⭐ 2026-09-04: horní hranice stáří „dnešního" wearable dne. Denní řady chodí
# se zpožděním (Oura poller 6 h, Garmin CIQ jen když jsou hodinky v dosahu),
# takže „poslední dostupný den" bývá legitimně včerejší. Starší než tohle už ale
# NENÍ „dnes" — a tvářit se tak by znamenalo krmit informativní bannery týden
# starou recovery. Pravidlo tří stavů: ✅ víme · ⛔ problém · ❔ NEVÍME
# (= „current" je None → available=False → banner se neukáže).
CURRENT_MAX_AGE_DAYS = 2

# ⛔⛔ NEVRACET ZPĚT bez toho, aby se ZMĚNIL ZPŮSOB MĚŘENÍ (2026-09-04) ⛔⛔
# Zdroje, u kterých se `needs_attention` (→ notifikace „📡 …: data chybí")
# NIKDY nenastavuje, protože pokrytí v naší tabulce NEMĚŘÍ STAV ZDROJE.
#
# Health Connect: řádky do `health_connect_daily` NEPÍŠE žádný poller ani
# hodinky — píše je VÝHRADNĚ mobil, a to jen když uživatel ručně potáhne dolů
# (nebo ťukne na sync) na obrazovce „Přehled dat" (`garmin_dashboard_page.dart`
# → POST /health-connect/daily). Hlavní dashboard si jen předehřeje cache a na
# server neposílá nic. ⇒ „pokrytí HC" = JAK ČASTO UŽIVATEL TAHÁ OBRAZOVKU,
# ⛔ ne jestli Health Connect funguje. Majitel měl v HC povoleno všech 7 řádků
# a hláška chodila stejně (a bez noční brány, až 1×/24 h) — prokazatelně
# falešná.
# ⭐ Pravidlo tří stavů: ✅ víme, že to jede · ⛔ víme, že to stojí ·
#    ❔ NEVÍME → ⛔ netvrdíme NIC. HC je dnes třetí případ: nemáme čím jeho stav
#    změřit, takže o něm mlčíme. Řádek v odpovědi zůstává (čísla pokrytí jsou
#    pravdivá o TOM, CO NÁM DORAZILO), jen z něj nikdy neplyne výzva k akci.
# ⇒ Vrátit HC do pravidla lze TEPRVE, až budeme mít pozitivní detekci stavu HC
#   (např. mobil hlásí `getGrantedPermissions` po typech + automatický sync,
#   ne jen pull-to-refresh). Do té doby by šlo jen o obnovení falešné hlášky.
COVERAGE_NO_ATTENTION_SOURCES = frozenset({"health_connect"})
WEEKLY_CV_THRESHOLD = 36.0   # klinický cíl variability glykémie: CV < 36 %
HYPO_THRESHOLD = 3.9         # mmol/L — klinická mez hypoglykémie

# ── P-05: verzovaná jemná znění — katalog cs/en ─────────────────────────
ALERT_MESSAGE_KEYS = {
    "night_hypo_nudge": "alert.night_hypo_nudge.v1",
    "post_exercise_watch": "alert.post_exercise_watch.v1",
    "weekly_recovery": "alert.weekly_recovery.v1",
}


def get_alert_message(alert_type: str, locale: str | None = None) -> str:
    """Return a localised, versioned medical alert message."""
    key = ALERT_MESSAGE_KEYS.get(alert_type)
    return translator(locale)(key) if key else ""


# Backward-compatible Czech constants for callers not yet passing locale.
MSG_NIGHT_HYPO = get_alert_message("night_hypo_nudge", "cs")
MSG_POST_EXERCISE = get_alert_message("post_exercise_watch", "cs")
MSG_WEEKLY_RECOVERY = get_alert_message("weekly_recovery", "cs")
MSG_RECOVERY_LOW = translator("cs")("alert.recovery_low.v1")

# Typy jemných alertů, které edge-triggered loguje monitor → mobil je surface-uje.
ALERT_MESSAGES = {
    "night_hypo_nudge": MSG_NIGHT_HYPO,      # FB-F3
    "post_exercise_watch": MSG_POST_EXERCISE,  # FB-F6
    "weekly_recovery": MSG_WEEKLY_RECOVERY,   # FB-F8
}


# ── Drobné helpery ───────────────────────────────────────────────────────
# P-04 (2026-07): denní buckety a „dnes" jedou v ZÓNĚ UŽIVATELE z profilu
# (compute_* funkce berou volitelné `tz`; None → Europe/Prague). Pro pražské
# uživatele (NULL/Europe/Prague v profilu) je chování BEZE ZMĚNY.

def _local_today(tz: ZoneInfo):
    """Dnešní LOKÁLNÍ kalendářní datum v zóně uživatele (dřív _prague_today)."""
    return datetime.now(tz).date()


def _local_midnight_utc(d, tz: ZoneInfo) -> datetime:
    """Lokální půlnoc daného dne převedená do UTC (pro filtr timestamptz sloupců)."""
    return datetime(d.year, d.month, d.day, 0, 0, tzinfo=tz).astimezone(timezone.utc)


def _round(v, ndigits=1):
    return round(float(v), ndigits) if v is not None else None


async def _daily_series(db: AsyncSession, user_id: int, metric: str, days: int,
                        tz: Optional[ZoneInfo] = None):
    """Vrátí [(date, float_value)] pro wearable metriku za posledních `days` dní,
    seřazeně vzestupně dle data.

    ⭐ Čte přes SPOLEČNÝ resolver ``services.wearable_source_priority``, takže
    bere nejlepší dostupný zdroj per den a je nezávislý na Oura/Garmin/HC.
    Do 2026-08-27 se sem resolver tahal **lazy importem z routeru**
    ``export_report``, aby se obešel kruh — což znamenalo, že alerty závisely
    na routeru reportu. Teď je pravidlo ve službě a import je normální.

    ⚠️ ZÁMĚRNĚ BEZ ``user_prefs``: alert je bezpečnostní upozornění a má
    vidět KAŽDÝ dostupný zdroj ve výchozím pořadí. Uživatelská volba
    „chci vidět Ouru" nesmí způsobit, že se alert nespustí, protože zvolený
    zdroj ten den mlčel. (🔁 K2-1, 25. 9. 2026: u CGM alarmů tenhle princip
    už NEPLATÍ — majitel rozhodl *„beru ten s prioritou na všechno včetně
    alarmů"*, alarm jde přes ``cgm_source_priority.select_for_alarm``. Pro
    wearable alerty zůstává pravidlo „každý dostupný zdroj" beze změny.)

    ⚠️⭐ 18. 9. 2026 — DOLOŽENÁ NULA KROKŮ SEM NOVĚ DOCHÁZÍ.
    Resolver už `steps = 0` nezahazuje, pokud je ve stejném řádku svědek
    měření (viz ``wearable_source_priority._ZERO_WITNESS``). Dopady, které
    si někdo za měsíc může splést s chybou:
      * den v posteli je nově v řadě jako 0 ⇒ `current` je opravdu dnešek,
        ⛔ ne poslední den, kdy se pacient náhodou hýbal;
      * baseline (průměr) klesne ⇒ poměrové prahy (1,4× / 1,5×) se
        spouštějí snáz. ⭐ Chyba směrem k OPATRNOSTI: víc „hlídej noc",
        ne míň.
    ⛔ Prahy samotné se NEMĚNILY. ⛔ Do výpočtu dávky ani do glykemických
    alarmů tahle řada nevstupuje (viz hlavička modulu)."""
    from services import wearable_source_priority as _wp

    today = _local_today(tz if tz is not None else PRAGUE_TZ)
    from_date = today - timedelta(days=days)
    merged = await _wp.resolve_daily(db, user_id, metric, from_date, today)
    out = []
    for d, point in merged.items():
        try:
            out.append((d, float(point.value)))
        except (TypeError, ValueError):
            continue
    out.sort(key=lambda x: x[0])
    return out


def _last_date(series):
    """Datum posledního bodu řady (nebo None). Slouží k tomu, aby volající mohl
    říct, Z JAKÉHO DNE data jsou — i když se kvůli stáří nepoužijí."""
    return series[-1][0] if series else None


def _split_current_baseline(series, today=None,
                            max_age_days: Optional[int] = CURRENT_MAX_AGE_DAYS):
    """series = [(date, val)] vzestupně. Vrátí (current, base_mean, base_std, n).
    `current` = poslední dostupný den (může být i „včerejší", když dnešek ještě
    nedosynchronizoval); baseline = předchozí dny.

    ⭐ 2026-09-04 — LIMIT STÁŘÍ: když je poslední den starší než `max_age_days`
    (vůči `today` v zóně uživatele), vrátí se ``current=None`` = ❔ NEVÍME.
    Do té doby se týden stará „recovery" tvářila jako dnešní a tiše krmila
    informativní bannery (FB-F4 recovery low, FB-F3 faktory, FB-F6 cvičení).
    ⛔ Netýká se dávkování ani alarmů — tyhle signály do výpočtu dávky ani do
    glykemických alarmů NEVSTUPUJÍ (jen bannery / jemné notifikace).
    `today=None` (nebo `max_age_days=None`) = staré chování bez limitu."""
    if not series:
        return None, None, None, 0
    last_date, current = series[-1]
    if (today is not None and max_age_days is not None and last_date is not None
            and (today - last_date).days > max_age_days):
        current = None  # ❔ nevíme, jak je na tom dnešek → žádné tvrzení
    baseline_vals = [v for _, v in series[:-1]]
    if not baseline_vals:
        return current, None, None, 0
    mean = pystats.mean(baseline_vals)
    std = pystats.pstdev(baseline_vals) if len(baseline_vals) >= 2 else 0.0
    return current, mean, std, len(baseline_vals)


def _classify_vs_baseline(today, base_mean, base_std, low_ratio, good_ratio):
    """low/normal/good vs vlastní baseline. Preferuje z-skóre (když je rozptyl),
    jinak poměr k průměru. None = nedostatek dat."""
    if today is None or base_mean is None or base_mean <= 0:
        return None
    if base_std and base_std > 0:
        z = (today - base_mean) / base_std
        if z <= -0.75:
            return "low"
        if z >= 0.75:
            return "good"
        return "normal"
    ratio = today / base_mean
    if ratio <= low_ratio:
        return "low"
    if ratio >= good_ratio:
        return "good"
    return "normal"


def _classify_readiness(today, base_mean):
    """Oura readiness je 0–100 skóre → prahy v bodech + odchylka od baseline."""
    if today is None:
        return None
    if today < 70:
        return "low"
    if base_mean is not None and today <= base_mean - 5:
        return "low"
    if today >= 85:
        return "good"
    return "normal"


# ── FB-F4/F3 vstup: recovery status ──────────────────────────────────────

async def compute_recovery_status(db: AsyncSession, user_id: int,
                                  tz: Optional[ZoneInfo] = None) -> dict:
    """Dnešní HRV/readiness vs 14denní baseline → low|normal|good.

    Readiness (Oura kompozit) má přednost před samotným HRV; když ani jedno není
    dostupné → status "normal" + available=False (mobil to nezvýrazní).
    Vstup pro FB-F4 banner („nízká recovery", B25.4: bez rady k dávce) i FB-F3 skóre.
    P-04: `tz` = zóna uživatele (None → Europe/Prague).

    ⭐ 2026-09-04: poslední den se bere jako „dnešek" jen do stáří
    `CURRENT_MAX_AGE_DAYS`; starší data → available=False (banner se neukáže).
    `as_of` říká, Z JAKÉHO DNE data ve skutečnosti jsou, `stale` že jsou za
    limitem — ať se dá i v UI ukázat pravda místo mlčení."""
    _tz = tz if tz is not None else PRAGUE_TZ
    today = _local_today(_tz)
    hrv = await _daily_series(db, user_id, "hrv", RECENT_DAYS, tz=tz)
    readiness = await _daily_series(db, user_id, "readiness", RECENT_DAYS, tz=tz)

    hrv_today, hrv_base, hrv_std, _ = _split_current_baseline(hrv, today=today)
    rdy_today, rdy_base, _rdy_std, _ = _split_current_baseline(readiness, today=today)

    # Z jakého dne je poslední dostupný údaj (bez ohledu na limit stáří).
    _dates = [d for d in (_last_date(readiness), _last_date(hrv)) if d is not None]
    as_of = max(_dates) if _dates else None
    stale = bool(as_of is not None and (today - as_of).days > CURRENT_MAX_AGE_DAYS)

    hrv_class = _classify_vs_baseline(hrv_today, hrv_base, hrv_std,
                                      low_ratio=0.85, good_ratio=1.15)
    rdy_class = _classify_readiness(rdy_today, rdy_base)

    status = rdy_class or hrv_class or "normal"
    available = (rdy_class is not None) or (hrv_class is not None)

    return {
        "status": status,  # low|normal|good
        "hrv_today": _round(hrv_today),
        "hrv_baseline": _round(hrv_base),
        "readiness_today": _round(rdy_today),
        "readiness_baseline": _round(rdy_base),
        "available": available,
        # ⭐ 2026-09-04: transparentnost — z jakého dne data jsou a jestli jsou
        # za limitem stáří (mobil/UI to může ukázat; starší APK klíč ignoruje).
        "as_of": as_of.isoformat() if as_of else None,
        "stale": stale,
    }


# ── FB-F3: večerní skóre rizika noční hypo ───────────────────────────────

async def _tdd_today_and_baseline(db: AsyncSession, user_id: int,
                                  tz: Optional[ZoneInfo] = None):
    """Denní součet TERAPEUTICKÝCH dávek (bez priming/průtoku pera, bez smazaných),
    bucketováno po LOKÁLNÍCH dnech uživatele (P-04; None → Europe/Prague).
    Vrátí (tdd_dnes, tdd_baseline_průměr)."""
    from models.insulin_dose import InsulinDose

    _tz = tz if tz is not None else PRAGUE_TZ
    today = _local_today(_tz)
    start = today - timedelta(days=RECENT_DAYS)
    day_col = cast(func.timezone(_tz.key, InsulinDose.timestamp), Date)
    res = await db.execute(
        select(day_col, func.sum(InsulinDose.amount))
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # priming není terapeutická dávka
            InsulinDose.timestamp >= _local_midnight_utc(start, _tz),
        )
        .group_by(day_col)
    )
    per_day = {d: float(u) for d, u in res.all() if u is not None}
    tdd_today = per_day.get(today)
    baseline_vals = [v for d, v in per_day.items() if d != today]
    tdd_base = pystats.mean(baseline_vals) if baseline_vals else None
    return tdd_today, tdd_base


async def _last_bolus_today(db: AsyncSession, user_id: int,
                            tz: Optional[ZoneInfo] = None):
    """Poslední dnešní rapid bolus (bez priming/smazaných). Vrátí (lokální_hodina,
    U) nebo None (P-04: zóna uživatele; None → Europe/Prague). Timing pozdního
    velkého bolusu zvyšuje IOB do noci."""
    from models.insulin_dose import InsulinDose

    _tz = tz if tz is not None else PRAGUE_TZ
    today = _local_today(_tz)
    res = await db.execute(
        select(InsulinDose.timestamp, InsulinDose.amount)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.insulin_type == "rapid",
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.timestamp >= _local_midnight_utc(today, _tz),
        )
        .order_by(InsulinDose.timestamp.desc())
        .limit(1)
    )
    row = res.first()
    if not row:
        return None
    ts, amount = row
    return ts.astimezone(_tz).hour, float(amount)


async def compute_night_hypo_risk(db: AsyncSession, user_id: int,
                                  recovery: Optional[dict] = None,
                                  tz: Optional[ZoneInfo] = None,
                                  locale: str | None = None) -> dict:
    """FB-F3: jemné večerní skóre rizika noční hypo z recovery + denní aktivity +
    TDD + timingu posledního bolusu. Slabý prediktor → práh držíme konzervativně
    (elevated až od ~2 faktorů). Vrací {level, score, factors}.
    P-04: `tz` = zóna uživatele (None → Europe/Prague)."""
    tr = translator(locale)
    if recovery is None:
        recovery = await compute_recovery_status(db, user_id, tz=tz)

    steps = await _daily_series(db, user_id, "steps", RECENT_DAYS, tz=tz)
    # ⭐ 2026-09-04: limit stáří — týden staré kroky nesmí figurovat jako „dnešní
    # aktivita" ve faktorech nočního rizika (informativní nudge, ne dávka).
    steps_today, steps_base, _s, _n = _split_current_baseline(
        steps, today=_local_today(tz if tz is not None else PRAGUE_TZ))
    tdd_today, tdd_base = await _tdd_today_and_baseline(db, user_id, tz=tz)
    last_bolus = await _last_bolus_today(db, user_id, tz=tz)

    score = 0
    factors = []

    # Nízká recovery koreluje s příští-noční hypo (Fable big-data nález).
    if recovery.get("status") == "low":
        score += 30
        factors.append(tr("alert.factor.low_recovery"))

    # Výrazně vyšší denní aktivita → opožděná (noční) hypo.
    if steps_today is not None and steps_base and steps_base > 0 \
            and steps_today >= 1.4 * steps_base:
        score += 25
        factors.append(tr("alert.factor.higher_activity"))

    # Vyšší denní dávka inzulínu než obvykle → víc IOB přes noc.
    if tdd_today is not None and tdd_base and tdd_base > 0 \
            and tdd_today >= 1.2 * tdd_base:
        score += 20
        factors.append(tr("alert.factor.higher_tdd"))

    # Večerní nezanedbatelný rapid bolus (18–23 h) → aktivní IOB do noci.
    if last_bolus is not None:
        hour, amount = last_bolus
        if 18 <= hour <= 23 and amount >= 3.0:
            score += 25
            factors.append(tr("alert.factor.evening_bolus"))

    level = "elevated" if score >= 50 else "normal"
    return {"level": level, "score": score, "factors": factors}


# ── FB-F6: post-exercise noční watch ─────────────────────────────────────

async def compute_post_exercise_flag(db: AsyncSession, user_id: int,
                                     tz: Optional[ZoneInfo] = None) -> dict:
    """FB-F6: bylo dnes „cvičení"? Heuristika v1 = dnešní kroky výrazně nad vlastní
    baseline (≥1,5×) NEBO absolutně vysoko (≥12 000). Když ano → hlídat noc.
    P-04: `tz` = zóna uživatele (None → Europe/Prague).
    ⭐ 2026-09-04: „dnešní" kroky platí jen do stáří CURRENT_MAX_AGE_DAYS —
    jinak by se stará špička tvářila jako dnešní cvičení."""
    steps = await _daily_series(db, user_id, "steps", RECENT_DAYS, tz=tz)
    steps_today, steps_base, _s, _n = _split_current_baseline(
        steps, today=_local_today(tz if tz is not None else PRAGUE_TZ))

    detected = False
    if steps_today is not None:
        if steps_base and steps_base > 0 and steps_today >= 1.5 * steps_base:
            detected = True
        elif steps_today >= 12000:
            detected = True

    return {
        "detected": detected,
        "steps_today": int(steps_today) if steps_today is not None else None,
        "steps_baseline": int(steps_base) if steps_base is not None else None,
        "note": MSG_POST_EXERCISE if detected else None,
    }


# ── FB-F8: týdenní recovery × variabilita ────────────────────────────────

async def _glucose_cv(db: AsyncSession, user_id: int, days: int) -> Optional[float]:
    """Variabilita glykémie CV% = SD/průměr × 100 za posledních `days` dní.
    Spočítá AGREGOVANĚ v SQL (avg + stddev_samp) → jedno čtení, levné. CGM zdroje
    (bez manuálního glukometru / kalibrací / smazaných). None při málu dat."""
    from models.glucose_reading import GlucoseReading

    start = datetime.now(timezone.utc) - timedelta(days=days)
    res = await db.execute(
        select(
            func.avg(GlucoseReading.value),
            func.stddev_samp(GlucoseReading.value),
            func.count(),
        ).where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.timestamp >= start,
            GlucoseReading.source != "manual",
            GlucoseReading.is_calibration == False,  # noqa: E712
            GlucoseReading.is_deleted == False,  # noqa: E712
        )
    )
    mean, sd, n = res.first()
    if not mean or not sd or n is None or n < 20:
        return None
    return float(sd) / float(mean) * 100.0


async def _hrv_zscore(db: AsyncSession, user_id: int, week_days: int, base_days: int,
                      tz: Optional[ZoneInfo] = None):
    """HRV z-skóre tohoto týdne vůči delší baseline. Záporné = recovery dolů.
    Vrátí (z, week_mean, base_mean) nebo (None, ...) při málu dat.
    P-04: `tz` = zóna uživatele (None → Europe/Prague)."""
    series = await _daily_series(db, user_id, "hrv", base_days, tz=tz)
    if len(series) < 4:
        return None, None, None
    week_start = _local_today(tz if tz is not None else PRAGUE_TZ) - timedelta(days=week_days)
    week_vals = [v for d, v in series if d > week_start]
    base_vals = [v for d, v in series if d <= week_start]
    week_mean = pystats.mean(week_vals) if week_vals else None
    if not week_vals or len(base_vals) < 2:
        return None, week_mean, None
    base_mean = pystats.mean(base_vals)
    base_std = pystats.pstdev(base_vals)
    if base_std <= 0:
        return None, week_mean, base_mean
    return (week_mean - base_mean) / base_std, week_mean, base_mean


async def compute_weekly_recovery_variability(db: AsyncSession, user_id: int,
                                               tz: Optional[ZoneInfo] = None) -> dict:
    """FB-F8: flag „low_recovery_high_variability" = týdenní CV glykémie nad klinický
    práh (36 %) A zároveň HRV z-skóre výrazně záporné (recovery pod baseline).
    P-04: `tz` = zóna uživatele (None → Europe/Prague); CV okno zůstává čistě UTC."""
    cv = await _glucose_cv(db, user_id, days=7)
    hrv_z, week_hrv, base_hrv = await _hrv_zscore(db, user_id, week_days=7,
                                                  base_days=28, tz=tz)

    flag = bool(
        cv is not None and cv > WEEKLY_CV_THRESHOLD
        and hrv_z is not None and hrv_z < -0.5
    )
    return {
        "flag": flag,
        "glucose_cv": _round(cv),
        "hrv_z": _round(hrv_z, 2),
        "week_hrv_mean": _round(week_hrv),
        "baseline_hrv_mean": _round(base_hrv),
    }


# ── FB-F10: kontinuita wearables (pokrytí per zdroj) ─────────────────────

#: ⭐ Po kolika dnech od připojení je „připojeno, ale nikdy nic nedorazilo"
#: prokázaná porucha (stav ⛔), ne jen čerstvě spárované zařízení.
COVERAGE_NEVER_ARRIVED_AFTER_DAYS = 7


def classify_coverage(*, configured: bool, ever: bool, coverage_pct: float,
                      gap_days: Optional[int], since_days: Optional[int],
                      no_attention: bool) -> tuple[Optional[str], bool]:
    """⭐ Čistá funkce (testovatelná): stav řádku pokrytí + `needs_attention`.

    Vrací ``(state, needs_attention)``; ``state=None`` = ⚪ zdroj nemá → ⛔ řádek
    se do odpovědi VŮBEC nedává (mobilní notifikace „📡 data chybí" iteruje jen
    to, co server pošle — vynechaný řádek = žádná notifikace, bez APK).

    Stavy:
      * ``ok``             — má a v okně teče bez velké mezery,
      * ``gap``            — ⛔ má, dřív chodil, teď pokrytí < 50 % nebo > 3 dny nic,
      * ``never_arrived``  — ⛔ má připojeno > N dní a nikdy nic nedorazilo
                             (dřív neviditelný stav: `ever=False` ⇒ ticho),
      * ``pending``        — má, čerstvě připojeno, ještě nic — ⛔ nehlásit.
    ``no_attention`` (Health Connect) drží `needs_attention=False` vždy — u HC
    pokrytí neměří stav zdroje (viz `COVERAGE_NO_ATTENTION_SOURCES`).
    """
    if not configured:
        return None, False
    if ever:
        gap = coverage_pct < 50.0 or (gap_days is not None and gap_days > 3)
        state = "gap" if gap else "ok"
        return state, bool(gap and not no_attention)
    if since_days is not None and since_days > COVERAGE_NEVER_ARRIVED_AFTER_DAYS:
        return "never_arrived", not no_attention
    return "pending", False


async def compute_wearables_coverage(db: AsyncSession, user_id: int,
                                     days: int = COVERAGE_DAYS,
                                     tz: Optional[ZoneInfo] = None) -> list:
    """FB-F10: per zdroj spočítá pokrytí za posledních `days` dní + poslední den
    dat. P-04: `tz` = zóna uživatele (None → Europe/Prague).

    ⭐⭐ 2026-09-09 (rozbor tří stavů, B-01) — ŘÍDÍ SE TÍM, CO UŽIVATEL MÁ:
    zdroje se iterují z ``services.wearable_source_registry`` (⛔ žádný seznam
    tady) a řádek jde do odpovědi JEN pro zdroj, který uživatel má
    (``is_configured``: Oura = token, Garmin = aktivní device token, HC = z dat).
    Dřív rozhodovalo ``ever = max(date) IS NOT NULL`` = „někdy přiteklo" — a
    protože odpojení data nemaže, kdo Ouru/Garmin odpojil nebo odložil, dostával
    „📡 data chybí" každých 24 h navždy. Teď: nemá → řádek není → mobil mlčí,
    ⭐ bez nového APK. Nově vidět i ⛔ „připojeno > 7 dní, nikdy nic nedorazilo".

    ⛔ Zdroje z `COVERAGE_NO_ATTENTION_SOURCES` (dnes Health Connect) mají
    `needs_attention` VŽDY False — u nich pokrytí neměří stav zdroje, viz
    komentář u té konstanty.

    ⭐ W-1 (2026-09-09, oprava auditu): navíc se řídí ZÁMĚREM uživatele
    (``SourceOwnership.watch`` přes ``_wsr.is_watched``). Kdo řekl
    „nepoužívám" / „teď nehlídat", dostane ⛔ žádný řádek ⇒ zdroj se
    ⛔ nezapočítává a ⛔ nealarmuje (notifikace „📡 data chybí" iteruje jen
    to, co server pošle — bez APK). Bez řádku v ``user_data_sources`` je
    ``watch=True`` ⇒ chování beze změny (bezpečné nasazení). ``pause`` =
    ``dont_use`` pro tenhle čtenář — rozdíl je jen v UI mobilu.
    🔴 Týká se VÝHRADNĚ pokrytí wearables. Ostatní signály v tomhle modulu
    (noční hypo, recovery, post-exercise, rizikové hodiny) ``ownership`` ⛔
    nečtou a tahle změna se jich nedotýká.
    ⛔ Nevstupuje do dávky, IOB ani alarmů glykémie — jen hlášení o zdroji."""
    from services import wearable_source_registry as _wsr

    _tz = tz if tz is not None else PRAGUE_TZ
    today = _local_today(_tz)
    window_start = today - timedelta(days=days - 1)
    now_utc = datetime.now(timezone.utc)

    ownership = await _wsr.user_wearable_sources(db, user_id)
    out = []
    for spec in _wsr.all_sources():
        model = spec.coverage_daily_model
        if model is None:
            continue  # zdroj bez denní tabulky pokrytí neměří (registr to říká)
        key = spec.key
        _no_attention = key in COVERAGE_NO_ATTENTION_SOURCES
        own = ownership.get(key)
        if not _wsr.is_watched(own):
            # ⚪ Uživatel řekl „nehlídat" (dont_use / pause) → řádek vůbec
            # nevracet, ⛔ ani dotaz do tabulky (W-1). `own` může být None —
            # `is_watched` to ošetřuje (None = nevíme = hlídat jako dnes).
            continue
        connected = own.connected if own else None
        # ⭐ N19 (run5, 31. 10. 2026; DK11): řádek bez jediné hodnoty
        # (Health Connect bez oprávnění) ⛔ není den s daty.
        _filtr = getattr(spec, "coverage_daily_filter", None)
        _extra = (_filtr(),) if _filtr is not None else ()

        # ever + poslední den z celé historie (levné: max(date)).
        last_date = (await db.execute(
            select(func.max(model.date)).where(model.user_id == user_id, *_extra)
        )).scalar()
        ever = last_date is not None
        if not _wsr.is_configured(connected, ever):
            # ⚪ NEMÁ (odpojil / nikdy nepřipojil) → řádek vůbec nevracet.
            continue

        rows = await db.execute(
            select(model.date).where(
                model.user_id == user_id,
                model.date >= window_start,
                model.date <= today,
                *_extra,
            )
        )
        days_present = len({r[0] for r in rows.all()})
        coverage = round(days_present / days * 100.0, 1)
        gap_days = (today - last_date).days if last_date else None
        since_days = None
        if own and own.since is not None:
            since_days = max(0, (now_utc - own.since).days)

        state, needs_attention = classify_coverage(
            configured=True, ever=ever, coverage_pct=coverage, gap_days=gap_days,
            since_days=since_days, no_attention=_no_attention)

        out.append({
            "source": key,
            "label": spec.label,
            "days_present": days_present,
            "coverage_pct": coverage,
            "last_date": last_date.isoformat() if last_date else None,
            "gap_days": gap_days,
            "ever": ever,
            "needs_attention": needs_attention,
            # ⭐ 2026-09-09 (aditivní pole — starší APK je ignoruje):
            "configured": True,
            "state": state,
            "connected_since": own.since.isoformat() if own and own.since else None,
        })
    return out


# ── FB-F5: personalizované rizikové hodiny ───────────────────────────────

async def compute_risky_hours(db: AsyncSession, user_id: int,
                              lookback_days: int = RISKY_HOURS_LOOKBACK_DAYS,
                              tz: Optional[ZoneInfo] = None) -> dict:
    """FB-F5: nejrizikovější hypo hodiny z historické CGM (<3,9) distribuce podle
    LOKÁLNÍ hodiny dne uživatele (agregace v SQL; P-04: None → Europe/Prague).
    Málo dat → bezpečný default 00–02 h + 12–13 h. Jinak vybere hodiny s ≥40 %
    maxima (a ≥3 absolutně), max 6."""
    from models.glucose_reading import GlucoseReading

    _tz = tz if tz is not None else PRAGUE_TZ
    start = datetime.now(timezone.utc) - timedelta(days=lookback_days)
    hour_col = func.date_part("hour", func.timezone(_tz.key, GlucoseReading.timestamp))
    res = await db.execute(
        select(hour_col, func.count()).where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.timestamp >= start,
            GlucoseReading.value < HYPO_THRESHOLD,
            GlucoseReading.source != "manual",
            GlucoseReading.is_calibration == False,  # noqa: E712
            GlucoseReading.is_deleted == False,  # noqa: E712
        ).group_by(hour_col)
    )
    counts = {int(hr): int(lows) for hr, lows in res.all() if hr is not None}
    total = sum(counts.values())

    if total < RISKY_HOURS_MIN_LOWS or not counts:
        return {"hours": list(DEFAULT_RISKY_HOURS), "source": "default", "total_lows": total}

    top = max(counts.values())
    picked = sorted(h for h, c in counts.items() if c >= max(3, 0.4 * top))[:6]
    if not picked:
        return {"hours": list(DEFAULT_RISKY_HOURS), "source": "default", "total_lows": total}
    return {"hours": picked, "source": "personalized", "total_lows": total}


# ── Agregátor: všechny signály najednou (endpoint + monitor) ─────────────

async def compute_proactive_signals(db: AsyncSession, user_id: int,
                                    tz: Optional[ZoneInfo] = None,
                                    locale: str | None = None) -> dict:
    """Spočítá VŠECHNY proaktivní signály pro jednoho uživatele. Volá endpoint
    (poll) i monitor (edge-trigger). Read-only, levné dotazy.

    P-04 (2026-07): `tz` = zóna uživatele pro denní buckety / „dnes" / lokální
    hodiny. None → resolve z profilu (user_profiles.timezone, fallback
    Europe/Prague) — volající se stejnou session (monitor) může tz předat,
    ať se profil nečte dvakrát."""
    if tz is None:
        tz = await resolve_user_timezone(db, user_id)
    recovery = await compute_recovery_status(db, user_id, tz=tz)
    night = await compute_night_hypo_risk(
        db, user_id, recovery=recovery, tz=tz, locale=locale)
    exercise = await compute_post_exercise_flag(db, user_id, tz=tz)
    weekly = await compute_weekly_recovery_variability(db, user_id, tz=tz)
    coverage = await compute_wearables_coverage(db, user_id, tz=tz)
    risky = await compute_risky_hours(db, user_id, tz=tz)
    return {
        "recovery_status": recovery,
        "night_hypo_risk": night,
        "post_exercise": exercise,
        "weekly_recovery_variability": weekly,
        "wearables_coverage": coverage,
        "risky_hours": risky,
    }
