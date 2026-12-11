"""
Statistics endpoints for CGM analytics, TIR trends, correlation data, and meal analysis.

GET /api/v1/statistics/cgm-stats — CGM summary (TIR, GMI, CV, avg, SD)
GET /api/v1/statistics/daily-tir — Daily TIR percentages for trend chart
GET /api/v1/statistics/iob-cgm-overlay — IOB+CGM paired data for overlay chart
GET /api/v1/statistics/stress-cgm — Stress×CGM scatter data
GET /api/v1/statistics/meal-responses — Meal AUC data (M151)
GET /api/v1/statistics/missed-bolus — Missed bolus events (M151)
POST /api/v1/statistics/recalculate-meals — Full historical meal calc (M151)
GET /api/v1/statistics/isf-estimates — ISF per time block (M152)
GET /api/v1/statistics/bolus-timing — Bolus timing aggregation (M152)
GET /api/v1/statistics/data-quality — Data quality warnings (M152)
POST /api/v1/statistics/recalculate-isf — Background ISF calc (M152)
"""
import statistics as pystats
from bisect import bisect_right
from datetime import datetime, timedelta, timezone
from typing import List, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_db
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose  # Sprint 12
from models.iob_timeline import IOBTimeline
from models.meal import Meal  # Sprint 12
from models.meal_category import MealCategory  # Sprint 12
from models.meal_event import MealEvent  # Sprint 12
from models.report_snapshot import ReportSnapshot  # M320 (Uloha 5.2)
from routers.auth import get_current_user
from services import cgm_ingest_guard as cgm_guard  # CGM GUARD 2026-08 (quality_flag)
from services import cgm_source_priority  # 2026-08: arbitráž dvou CGM zdrojů
from services import cgm_window_stats  # 2026-09-18: resolve_targets (SSOT prahů)
from services import glucose_stats as gs  # REFACTOR 2026-06 (repoint glucose_stats)
from services.stress_cgm import pair_stress_with_cgm  # AUDIT-FIX 2026-06 (O(n+m))
from utils.field_crypto import decrypt_json  # D-02: at-rest šifrování metrics
from utils.logging import get_logger
# AUDIT-FIX 2026-07 (kap. 1 timezone) + P-04: per-user zóna s Prague fallbackem
from utils.time_utils import PRAGUE_TZ, resolve_user_timezone

logger = get_logger(__name__)

router = APIRouter(prefix="/statistics", tags=["statistics"])


def _prague_day_str(ts: datetime, tz=None) -> str:
    """AUDIT-FIX 2026-07 (kap. 1 timezone): lokalni kalendarni datum pro denni
    bucketovani. `timestamp` je v DB TIMESTAMPTZ (UTC) → cteni po 22:00/23:00
    UTC patri do NASLEDUJICIHO lokalniho dne. Sjednoceno s reportem
    (export_report: to_local() / SQL func.timezone(...), viz AUDIT-FIX
    2026-06 v6), aby obrazovka Statistiky a report ukazovaly STEJNE denni
    TIR u mereni kolem pulnoci.

    P-04 (2026-07): volitelny `tz` = zona UZIVATELE z profilu
    (resolve_user_timezone); None = Europe/Prague → beze zmeny chovani."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(tz if tz is not None else PRAGUE_TZ).strftime("%Y-%m-%d")


async def _resolve_user_targets(db: AsyncSession, user_id: int) -> tuple:
    """⭐ 2026-09-18: cílové rozmezí UŽIVATELE pro TIR/TAR na obrazovce Statistiky.

    ⛔ PROČ TOHLE VZNIKLO: `/cgm-stats` i `/daily-tir` volaly
    `gs.glucose_band_percentages(values)` **bez prahů**, tedy s výchozími
    3,9–10,0 natvrdo — zatímco report pro lékařku počítá TIR z
    ``user_profiles.target_low/target_high`` (``export_report`` ~ř. 5592).
    Pacient s vlastním cílem (např. 3,8–7,8) tak viděl v appce JINÝ TIR než
    v dokumentu, který jde doktorce. Tatáž třída chyby jako nález **AUD8-004**
    (denní karta reportu vs. headline) — viz docstring
    ``services/cgm_window_stats.py``.

    ⛔ ŽÁDNÝ NOVÝ ZDROJ PRAVDY: prahy se berou přes
    :func:`services.cgm_window_stats.resolve_targets`, tedy tutéž funkci,
    kterou používají hodinky (``routers/garmin_ciq.py`` ~ř. 2093) a která je
    doslova tatáž větev jako report (``float(up.target_low) if up and
    up.target_low else 3.9`` — včetně toho, že 0 propadne na výchozí).

    ⚠️ Profil chybí (nový uživatel) → (3,9; 10,0) → chování BEZE ZMĚNY.

    Vlastní dotaz (a ne rozšíření ``resolve_user_timezone``) je záměr:
    ``resolve_user_timezone`` je sdílený util volaný z desítek míst a jeho
    kontrakt (vrací ZoneInfo) se kvůli dvěma sloupcům nemění. Vybírají se jen
    dva sloupce — ⛔ ne celý ORM objekt: ``user_profiles`` nese JSONB sloupce,
    které se v SQLite harnessech testů nedají z modelu vyrobit.
    """
    from models.user_profile import UserProfile

    row = (await db.execute(
        select(UserProfile.target_low, UserProfile.target_high)
        .where(UserProfile.user_id == user_id)
    )).first()
    return cgm_window_stats.resolve_targets(
        row.target_low if row else None,
        row.target_high if row else None,
    )


# ─── C15 (V3-C, 26. 9. 2026): KTERÁ čtení smí do TIR/GMI/CV ─────────────────
#
# 🔴 DO 26. 9. 2026 tu byl jen filtr `source != 'manual'` + kalibrace +
# `quality_flag`. Do statistik v appce tak padaly:
#   * SMAZANÉ hodnoty (`is_deleted`) — uživatel chybnou 2,0 smazal a ona mu
#     dál kazila TIR,
#   * hodnoty Z BUDOUCNOSTI (telefon / hodinky s rozhozenými hodinami),
#   * zdroj `mock` (report ho vylučuje),
#   * OBA SENZORY NARÁZ — souběh Libre (~1/min) + Dexcom (~1/5 min) se sečetl,
#     Libre vážil pětkrát víc a TIR nebyl ani jednoho z nich.
# Report pro lékařku i hodinky (`services/cgm_window_stats.py`) to přitom
# dělají správně ⇒ nad jedněmi daty vznikala DVĚ čísla (třída AUD8-004).
# Charakterizační test toho dluhu:
# `test_report_quality_flag_2026_08.py::test_known_remaining_divergences_report_vs_statistics`.
#
# ⭐ Základní filtr je DOSLOVA ten z `cgm_window_stats.compute_window_stats`
# (tatáž konstanta `NON_SENSOR_SOURCES`, tentýž `stats_exclusion_clause`).
# ⭐ Arbitráž zdroje se ⛔ NEKOPÍRUJE — volá se reportová
# `export_report._resolve_cgm_sources` (stejně jako `cgm_window_stats`).
# Rozdíl proti hodinkám je vědomý: hodinky mají 24h okno a berou jen
# `primary`; tady je okno až 90 dní, a kdo v něm vyměnil Libre za Dexcom, by
# s jedním `primary` přišel o půlku dat. Proto SEGMENTY vlastnictví (tatáž
# pravidla předání / souběhu / hystereze jako v reportu).

async def _cgm_radky_pro_statistiky(
    db: AsyncSession, user_id: int, since: datetime, now: datetime,
    period_days: int,
) -> tuple[list, list]:
    """Senzorová čtení pro `/cgm-stats` a `/daily-tir` → ``(řádky, segmenty)``.

    Řádky mají ``.source``, ``.value``, ``.timestamp`` a jsou seřazené podle
    času. ``segmenty`` jsou neprázdné jen při víc než jednom zdroji v okně
    (pro výpočet pokrytí per segment — `_calculate_cgm_coverage`)."""
    rows = (await db.execute(
        select(GlucoseReading.source, GlucoseReading.value,
               GlucoseReading.timestamp)
        .where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.timestamp >= since,
            # ⚠️ Nic z budoucnosti — stejně jako `cgm_window_stats`.
            GlucoseReading.timestamp <= now,
            # ── Základní filtr SHODNÝ s reportem a hodinkami ──
            GlucoseReading.source.notin_(cgm_window_stats.NON_SENSOR_SOURCES),
            GlucoseReading.is_calibration == False,  # noqa: E712
            GlucoseReading.is_deleted == False,  # noqa: E712
            # CGM GUARD 2026-08: podezřelé hodnoty (senzor mimo tělo / po
            # expiraci / warm-up / zamrzlá řada) se NEPOČÍTAJÍ; data se nemažou.
            cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag),
        )
        .order_by(GlucoseReading.timestamp.asc())
    )).fetchall()
    # ⭐ TZ-N4 (run5, 31. 10. 2026; majitel *„oprav VSECHNO“*): arbitráž
    # zdrojů dělí dny v pásmu PACIENTA (jako report). Zóna se čte jen při
    # víc zdrojích — jediný zdroj arbitráž nepotřebuje (beze změny, bez dotazu).
    tz = None
    if len({r.source for r in rows}) > 1:
        tz = await resolve_user_timezone(db, user_id)
    return _jeden_zdroj_v_kazdem_okamziku(rows, period_days, tz=tz)


def _jeden_zdroj_v_kazdem_okamziku(rows, period_days: int,
                                   tz=None) -> tuple[list, list]:
    """Z řádků víc CGM zdrojů nech v každém okamžiku JEN vlastníka úseku.

    Čistá funkce (bez DB). Jediný zdroj ⇒ řádky beze změny (nejčastější
    případ, bit-identický s dřívějším chováním).

    FAIL-SAFE (jako `cgm_window_stats._primary_source`): když arbitráž
    selže, vezme se zdroj s NEJVÍC čteními. ⛔ Nikdy „všechny dohromady" —
    jeden zdroj je vždycky lepší než slitina.

    ``tz`` (TZ-N4): pásmo pacienta pro dělení dnů arbitráže; None = Praha.
    """
    rows = list(rows)
    if len({r.source for r in rows}) <= 1:
        return rows, []
    try:
        from routers.export_report import _resolve_cgm_sources

        # TZ-N4: den pacienta (None = Europe/Prague ⇒ beze změny).
        primary, segments = _resolve_cgm_sources(
            rows, tz if tz is not None else PRAGUE_TZ, period_days)
        if segments:
            # Segmenty navazují bez mezery: i-tý platí [start_i, start_i+1),
            # první start=None, poslední end=None (viz `_CgmSegment`).
            starts = [s.start for s in segments[1:]]
            kept = [
                r for r in rows
                if segments[bisect_right(starts, r.timestamp)].source == r.source
            ]
            return kept, (segments if len(segments) > 1 else [])
        if primary:
            return [r for r in rows if r.source == primary], []
    except Exception as exc:  # noqa: BLE001
        logger.warning("statistics.cgm_arbitration_failed", error=str(exc)[:200])
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.source] = counts.get(r.source, 0) + 1
    best = max(counts.items(), key=lambda item: (item[1], item[0]))[0]
    return [r for r in rows if r.source == best], []


# ─── Response models ──────────────────────────────────────────────

class CGMStatsResponse(BaseModel):
    period_days: int
    avg_glucose: float
    sd_glucose: float
    cv_percent: float
    gmi_percent: float
    gmi_mmolmol: float
    tir_percent: float
    # ⚠️ U14 / F10 (zkušebna U11-A, 18. 10. 2026): pásma jsou KUMULATIVNÍ
    # (jako u reportu, `gs.glucose_band_percentages`), ⛔ ne rozdělení celku:
    #   tbr1_percent = < 3,9 VČETNĚ < 3,0 (⊇ tbr2_percent),
    #   tbr2_percent = < 3,0,
    #   tar1_percent = > tir_high VČETNĚ > 13,9 (⊇ tar2_percent),
    #   tar2_percent = > 13,9.
    # ⛔ Nikdy nesčítat tbr1 + tbr2 ani tar1 + tar2 (dvojí započtení).
    # Rozdělení celku = below_target + tir + tar1 (= 100 %). Pásma „jen mezi"
    # dávají přídavná pole `tbr_3_0_3_9_percent` a
    # `tar_nad_cilem_do_13_9_percent` níže. Ověřeno 18. 10.: report, mobil
    # (`statistics_models.dart`, `report_data.dart`, statistiky) ani dohled
    # tbr1 + tbr2 / tar1 + tar2 nesčítají.
    tbr1_percent: float
    tbr2_percent: float
    tar1_percent: float
    tar2_percent: float
    total_readings: int
    sensor_active_percent: float
    # ⭐ U14 / F10: PŘÍDAVNÁ, výslovně pojmenovaná NEkumulativní pásma (starší
    # klient je ignoruje; ⛔ žádné zobrazované číslo se nemění).
    #   tbr_3_0_3_9_percent         = 3,0 ≤ v < 3,9 (= tbr1 − tbr2),
    #   tar_nad_cilem_do_13_9_percent = tir_high < v ≤ 13,9 (= tar1 − tar2);
    #     `None`, když je horní mez pacienta nad 13,9 (pásma do sebe nezapadají).
    # Počítá se z NEzaokrouhlených pásem ⇒ může se od rozdílu zaokrouhlených
    # polí lišit o 0,1. `None` jen u odpovědi, která pole nezná.
    tbr_3_0_3_9_percent: Optional[float] = None
    tar_nad_cilem_do_13_9_percent: Optional[float] = None
    # ⭐ 2026-09-18: prahy, ze kterých `tir_percent`/`tar1_percent` vznikly.
    # ⛔ TIR bez uvedeného rozmezí je nesdělitelné číslo — a od téhle změny
    # to UŽ NENÍ vždycky 3,9–10,0. Pole jsou PŘÍDAVNÁ (starý klient je
    # ignoruje), ať má mobil z čeho vzít popisek místo natvrdo psaného
    # rozsahu. ⚠️ TBR1/TBR2/TITR zůstávají na FIXNÍCH klinických prazích
    # (3,9 / 3,0 / 3,9–7,8) — hypoglykémie není osobní preference.
    tir_low: float = 3.9
    tir_high: float = 10.0
    # ⭐ B18.4 (2. 10. 2026, M-104): % času POD CÍLEM PACIENTA (< tir_low).
    # Pruh „Čas v rozmezí" v appce = below_target + tir + tar1 = 100 %.
    # ⛔ Nezaměňovat s `tbr1_percent` (fixní 3,9) — ten se u cíle od 3,8
    # s TIR překrývá (dřív 4 + 83 + 16 = 103 %). Přídavné pole: starší
    # klient ho ignoruje; `None` jen u odpovědi, která ho nezná.
    below_target_percent: Optional[float] = None
    # ⭐ B19.3 (2. 10. 2026, M-115): TITR 3,9–7,8 ze SERVERU — stejná funkce
    # a filtry jako report (`gs.glucose_band_percentages`, váhy časem). Appka
    # dřív počítala TITR sama z lokální DB (jiné filtry, váha 1 na čtení).
    # Přídavné pole: starší klient ho ignoruje.
    titr_percent: Optional[float] = None
    # ⭐ B19.1 (2. 10. 2026, M-113, M-136): GMI až od dostatku dat.
    # `days_with_data` = počet 24h úseků okna s ≥ 70 % dat
    # (`gs.dny_s_daty_okna`); `gmi_stav` = "ok" (≥ 14) / "orientacni"
    # (10–13) / "malo_dat" (< 10 ⇒ appka ukáže „—" s vysvětlením).
    # Přídavná pole; `gmi_percent` zůstává (starší APK ho čte jako dřív).
    days_with_data: Optional[int] = None
    gmi_stav: Optional[str] = None


class DailyTIRResponse(BaseModel):
    date: str
    tir_percent: float
    avg_glucose: float
    reading_count: int


class IOBCGMPointResponse(BaseModel):
    timestamp: str
    iob_value: float
    cgm_value: Optional[float] = None


class StressCGMPointResponse(BaseModel):
    timestamp: str
    stress: int
    cgm_value: float


# ─── Endpoints ─────────────────────────────────────────────────────

@router.get("/cgm-stats", response_model=CGMStatsResponse,
            summary="CGM summary statistics")
async def get_cgm_stats(
    days: int = Query(default=14, ge=1, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    # ⭐ 2026-09-18: prahy PACIENTA (viz `_resolve_user_targets`). Načítá se
    # PŘED CGM dotazem záměrně — ať je v kódu vidět, že procenta bez prahů
    # nedávají smysl a nesmí se spočítat „a prahy dodáme potom".
    _tir_low, _tir_high = await _resolve_user_targets(db, current_user.id)

    # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): CGM metriky (TIR/GMI/CV...) jen ze
    # senzorovych cteni — manualni/kalibracni hodnoty zkresluji CV/GMI.
    # source i is_calibration jsou NOT NULL → bez manualnich dat se nic nemeni.
    # ZMENA K OVERENI na datech s manualnimi zaznamy.
    # CGM GUARD 2026-08: + vyloucit hodnoty oznacene pri ingestu jako podezrele
    # (senzor mimo telo / po expiraci / warm-up / zamrzla rada). Data se NEMAZOU,
    # jen se nepocitaji do TIR/GMI/CV. quality_flag IS NULL (historie) projde.
    # GB-REP-SENSORPCT (2026-08-28): tahame i `timestamp` — kadence senzoru se
    # odvozuje Z DAT (viz vypocet sensor_active_percent nize), ne natvrdo.
    # ⭐ C15 (V3-C, 26. 9. 2026): + smazané, budoucí, `mock` ven a při dvou
    # senzorech JEDEN vlastník úseku — viz `_cgm_radky_pro_statistiky`.
    _rows, _segments = await _cgm_radky_pro_statistiky(
        db, current_user.id, since, now, days)
    values = [row.value for row in _rows]
    n = len(values)

    if n == 0:
        return CGMStatsResponse(
            period_days=days, avg_glucose=0, sd_glucose=0,
            cv_percent=0, gmi_percent=0, gmi_mmolmol=0,
            tir_percent=0, tbr1_percent=0, tbr2_percent=0,
            tar1_percent=0, tar2_percent=0,
            # U14 / F10: stejně jako ostatní pásma prázdné odpovědi
            # (`total_readings=0` říká, že dat není).
            tbr_3_0_3_9_percent=0,
            tar_nad_cilem_do_13_9_percent=(
                0 if _tir_high <= gs.TAR2_THRESHOLD else None),
            below_target_percent=0,
            titr_percent=0, days_with_data=0, gmi_stav=gs.gmi_stav(0),
            total_readings=0, sensor_active_percent=0,
            # ⚠️ Prahy jdou ven i u prázdné odpovědi — klient podle nich píše
            # popisek a ten musí sedět, i když jsou všechna procenta 0.
            tir_low=_tir_low, tir_high=_tir_high,
        )

    # REFACTOR 2026-06 (repoint glucose_stats): mean/SD/CV, GMI a pásma
    # přepojeny na services/glucose_stats. Chování identické: mean_sd_cv vrací
    # výběrovou SD (n-1, pystats.stdev) pro n>1 a 0 pro n==1; mean = sum/n
    # (== pystats.mean pro n>=1). CV: gs dělí (sd/mean) pro mean truthy — pro
    # glykémii (vždy >0) shodné s původním `avg > 0`.
    # ⭐ B21.1 (2. 10. 2026, M-105): váhy ČASEM — TATÁŽ funkce jako report
    # (`gs.vahy_casem`, čtení zastupuje ±7,5 min k sousedům) ⇒ appka i report
    # ukážou nad stejnými daty stejná procenta. `_rows` jsou už po výběru
    # jednoho senzoru na úsek (C15) ⇒ dva senzory se nesčítají.
    _vahy = gs.vahy_casem([row.timestamp for row in _rows], okno=(since, now))
    avg, sd, cv = gs.mean_sd_cv(values, vahy=_vahy)

    # GMI: gs.gmi_percent(mean) == 3.31 + 0.02392 * (mean * MGDL_PER_MMOL) (identické).
    # ⭐ B19.1 (M-136): mmol/mol ze ZAOKROUHLENÉHO GMI % — stejně jako report
    # (dřív z nezaokrouhleného ⇒ u hranice o 1 mmol/mol jinak než report).
    gmi_pct, gmi_mmol = gs.gmi_zaokrouhlene(avg)
    # ⭐ B19.1: kolik 24h úseků okna má ≥ 70 % dat ⇒ stav GMI.
    _dny_s_daty = gs.dny_s_daty_okna([row.timestamp for row in _rows], since, now)

    # Pásma: TIR/TAR1 za prahy PACIENTA, TBR1/TBR2/TAR2 fixní klinické.
    #
    # 🔴 ZMĚNA 18. 9. 2026 — dřív tu bylo `gs.glucose_band_percentages(values)`
    # BEZ prahů, tedy natvrdo 3,9–10,0, zatímco report pro lékařku už od M217
    # počítá TIR z profilu pacienta. Nad JEDNÍMI daty tak existovala DVĚ
    # RŮZNÁ ČÍSLA a nikdo v appce ani v dokumentu neměl jak poznat, které je
    # které. (Táž třída chyby jako AUD8-004 — viz `_resolve_user_targets`.)
    #
    # ⚠️ Mění se `tir_percent` a `tar1_percent` — ale JEN pacientovi, který si
    # cíl opravdu přenastavil. Při výchozím 3,9–10,0 jsou čísla bit-identická
    # s předchozím chováním.
    # ⛔ `tbr1` (<3,9), `tbr2` (<3,0) a `tar2` (>13,9) zůstávají na FIXNÍCH
    # prazích — konsenzus ATTD/Battelino 2019; hypoglykémie nezačíná tam, kde
    # si ji kdo nastaví.
    _b = gs.glucose_band_percentages(values, tir_low=_tir_low, tir_high=_tir_high,
                                     vahy=_vahy)  # B21.1
    tir = _b["tir"]
    tbr1 = _b["tbr1"]
    tbr2 = _b["tbr2"]
    tar1 = _b["tar1"]
    tar2 = _b["tar2"]

    # ⛔ GB-REP-SENSORPCT (2026-08-28): tady bylo `expected = days * 1440`,
    # tedy JEDNO ČTENÍ ZA MINUTU jako jediná uvažovaná kadence. Pětiminutový
    # senzor (Dexcom) měl proto STROP ~20 % a v aplikaci
    # (`insulin_statistics_page.dart`) svítilo oranžové „19 %", zatímco report
    # u TÝCHŽ dat psal ~95 %. Nebyla to „jiná definice" — byl to špatný vzorec.
    #
    # ⭐ Jmenovatel teď počítá TATÁŽ funkce jako v reportu
    # (`_calculate_cgm_coverage`): kadence = 86400 / medián odstupů čtení, tzn.
    # 60 s → 1440/den, 300 s → 288/den, 900 s → 96/den — bez číselníku zdrojů.
    # ⛔ Žádná třetí kopie vzorce. Import je uvnitř funkce záměrně: modul
    # `routers.export_report` je těžký (scipy) a načítá se tak až při volání —
    # stejný vzor jako `services/cgm_window_stats.py:_resolve_cgm_sources`.
    #
    # ⚠️ Rozdíl proti reportu, který ZŮSTÁVÁ a je v pořádku: report počítá
    # pokrytí PER SEGMENT vlastnictví zdroje (Libre 40 dní + Dexcom 20 dní má
    # dva různé jmenovatele) nad KALENDÁŘNÍMI dny, kdežto tenhle endpoint má
    # posuvné okno „posledních N dní od teď" (segmenty řeší od C15 / V3-C
    # 26. 9. 2026 taky — viz níž). Čísla se proto
    # při přechodu mezi zdroji můžou lišit o jednotky procent; ⛔ řádově (20 %
    # vs 95 %) se lišit nesmí — na to je test
    # `test_report_crash_guards_2026_08.py::test_sensor_active_percent_parity_report_vs_statistics`.
    #
    # ⭐ C15 (V3-C): když v okně vládlo víc senzorů (výměna Libre → Dexcom),
    # jde se PER SEGMENT, každý svou kadencí — přesně jako report. Bez toho by
    # jedna kadence ze sloučeného proudu podhodnotila dny s řidším senzorem.
    # Jediný zdroj ⇒ volání beze změny (bit-identické s předchozím stavem).
    from routers.export_report import _calculate_cgm_coverage
    _ts = [row.timestamp for row in _rows]
    if _segments:
        active_pct = _calculate_cgm_coverage(
            _ts, float(days), window=(since, now),
            segments=_segments)["coverage_pct"]
    else:
        active_pct = _calculate_cgm_coverage(_ts, float(days))["coverage_pct"]

    return CGMStatsResponse(
        period_days=days,
        avg_glucose=round(avg, 2), sd_glucose=round(sd, 2),
        cv_percent=round(cv, 1),
        gmi_percent=gmi_pct, gmi_mmolmol=gmi_mmol,
        tir_percent=round(tir, 1),
        tbr1_percent=round(tbr1, 1), tbr2_percent=round(tbr2, 1),
        tar1_percent=round(tar1, 1), tar2_percent=round(tar2, 1),
        # U14 / F10: přídavná NEkumulativní pásma (viz model).
        tbr_3_0_3_9_percent=round(max(0.0, tbr1 - tbr2), 1),
        tar_nad_cilem_do_13_9_percent=(
            round(max(0.0, tar1 - tar2), 1)
            if _tir_high <= gs.TAR2_THRESHOLD else None),
        below_target_percent=round(_b["below_target"], 1),
        titr_percent=round(_b["titr"], 1),  # B19.3
        days_with_data=_dny_s_daty, gmi_stav=gs.gmi_stav(_dny_s_daty),  # B19.1
        total_readings=n, sensor_active_percent=round(active_pct, 1),
        tir_low=_tir_low, tir_high=_tir_high,
    )


@router.get("/daily-tir", response_model=List[DailyTIRResponse],
            summary="Daily TIR percentages")
async def get_daily_tir(
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): denni TIR jen ze senzorovych cteni
    # (konzistentni s /cgm-stats). ZMENA K OVERENI na datech s manualnimi zaznamy.
    # CGM GUARD 2026-08: + vyloucit oznacene podezrele hodnoty (viz /cgm-stats).
    # ⭐ C15 (V3-C, 26. 9. 2026): TATÁŽ funkce jako /cgm-stats — smazané,
    # budoucí a `mock` ven, při dvou senzorech jeden vlastník úseku. ⛔ Graf
    # „TIR trend po dnech" nesmí vybrat jiný zdroj než souhrnná karta nad ním.
    rows, _segments = await _cgm_radky_pro_statistiky(
        db, current_user.id, since, now, days)

    # Group by date in Python (simpler than complex SQL for portability)
    # AUDIT-FIX 2026-07 (kap. 1 timezone): bucket dle LOKALNIHO data, ne UTC
    # (drive ts.strftime na UTC hodnote → jiny den nez report u nocnich cteni).
    # P-04: zona UZIVATELE z profilu (fallback Europe/Prague) — pro prazskeho
    # uzivatele identicke buckety jako dosud.
    _user_tz = await resolve_user_timezone(db, current_user.id)
    # ⭐ 2026-09-18: prahy PACIENTA i pro DENNÍ TIR. Bez toho by graf „TIR trend
    # po dnech" kreslil jiné měřítko než souhrnná karta nad ním (a než report) —
    # dvě čísla z jedné obrazovky, která se nedají porovnat.
    _tir_low, _tir_high = await _resolve_user_targets(db, current_user.id)
    daily: dict[str, list[float]] = {}
    # ⭐ B21.1 (2. 10. 2026): váhy ČASEM (jako report); váha čtení na hranici
    # dne smí sahat přes půlnoc o ≤ 7,5 min — denní graf je orientační.
    _vahy = gs.vahy_casem([row.timestamp for row in rows], okno=(since, now))
    daily_w: dict[str, list[float]] = {}
    for row, _w in zip(rows, _vahy):
        day_str = _prague_day_str(row.timestamp, tz=_user_tz)
        daily.setdefault(day_str, []).append(row.value)
        daily_w.setdefault(day_str, []).append(_w)

    return [
        DailyTIRResponse(
            date=day_str,
            # REFACTOR 2026-06 (repoint glucose_stats): TIR přepojen na gs.
            # 🔴 ZMĚNA 18. 9. 2026: + prahy pacienta (dřív se volalo bez nich,
            # tedy natvrdo 3,9–10,0). Report počítá denní TIR z profilu
            # (`export_report` ~ř. 5739) — tohle je ta samá definice.
            tir_percent=round(gs.glucose_band_percentages(
                vals, tir_low=_tir_low, tir_high=_tir_high,
                vahy=daily_w[day_str])["tir"], 1),  # B21.1
            avg_glucose=round(gs.mean_sd_cv(vals, vahy=daily_w[day_str])[0], 2),
            reading_count=len(vals),
        )
        for day_str, vals in sorted(daily.items())
    ]


@router.get("/iob-cgm-overlay", response_model=List[IOBCGMPointResponse],
            summary="IOB + CGM paired data for overlay chart")
async def get_iob_cgm_overlay(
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
            IOBTimeline.iob_value > 0,
        )
        .order_by(IOBTimeline.timestamp.asc())
    )
    points = result.scalars().all()

    return [
        IOBCGMPointResponse(
            timestamp=p.timestamp.isoformat(),
            iob_value=round(p.iob_value, 2),
            cgm_value=round(p.cgm_value, 2) if p.cgm_value else None,
        )
        for p in points
    ]


@router.get("/stress-cgm", response_model=List[StressCGMPointResponse],
            summary="Stress × CGM scatter data")
async def get_stress_cgm(
    days: int = Query(default=7, ge=1, le=30),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from models.garmin_realtime_reading import GarminRealtimeReading

    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    garmin_result = await db.execute(
        select(GarminRealtimeReading)
        .where(
            GarminRealtimeReading.user_id == current_user.id,
            GarminRealtimeReading.timestamp >= since,
            GarminRealtimeReading.timestamp <= now,  # C15: nic z budoucnosti
            GarminRealtimeReading.stress.isnot(None),
        )
        .order_by(GarminRealtimeReading.timestamp.asc())
    )
    garmin = garmin_result.scalars().all()

    if not garmin:
        return []

    # C15 (V3-C, 26. 9. 2026): smazaná a budoucí glykémie se nepárují.
    # ⭐ B24.1 (3. 10. 2026, M-118, B24.0 a): + stejný výběr jako `/cgm-stats`
    # a report — `_cgm_radky_pro_statistiky` (jeden senzor na úsek, bez
    # ručních / zkušebních / kalibračních bodů, filtr kvality). 🪤 Dřív se
    # stres pároval s nejbližším bodem KTERÉHOKOLI zdroje (i glukometru).
    cgm_list, _segmenty = await _cgm_radky_pro_statistiky(
        db, current_user.id, since, now, days)

    if not cgm_list:
        return []

    # AUDIT-FIX 2026-06: dříve O(n×m) (min() ve smyčce přes celý CGM seznam).
    # Nyní O(n+m) přes bisect v services.stress_cgm — výsledek identický
    # (viz tests/test_stress_cgm_pairing.py). cgm_list je už seřazený vzestupně.
    paired = pair_stress_with_cgm(
        [(g.timestamp, g.stress) for g in garmin],
        [(r.timestamp, r.value) for r in cgm_list],
        max_diff_min=7.5,
    )
    return [
        StressCGMPointResponse(
            timestamp=ts.isoformat(),
            stress=stress,
            cgm_value=cgm_value,
        )
        for ts, stress, cgm_value in paired
    ]


# ─── M151: Meal AUC + Missed Bolus endpoints ─────────────────────

class MealResponseData(BaseModel):
    meal_event_id: int
    baseline_cgm: Optional[float] = None
    auc_value: Optional[float] = None
    peak_value: Optional[float] = None
    peak_time_min: Optional[int] = None
    cgm_coverage_pct: Optional[float] = None
    is_clean: bool = True
    bolus_timing_min: Optional[int] = None
    calculated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class MissedBolusData(BaseModel):
    meal_event_id: int
    timestamp: datetime
    cgm_rise_mmol: float
    severity: str
    confirmed: bool = False

    model_config = ConfigDict(from_attributes=True)


@router.get("/meal-responses", response_model=List[MealResponseData],
            summary="Meal AUC responses (M151)")
async def get_meal_responses(
    days: int = Query(default=30, ge=7, le=90),
    clean_only: bool = Query(default=False),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from models.meal_response import MealResponse

    since = datetime.now(timezone.utc) - timedelta(days=days)
    # L-01 (AUDIT-CODEX 2026-07): perioda podle času ZDROJOVÉHO jídla přes join
    # na MealEvent.timestamp, NE MealResponse.calculated_at. Full historical
    # recalc přepíše calculated_at=now() i dávným jídlům → filtr na calculated_at
    # by do "posledních N dní" vtáhl celou přepočítanou historii.
    query = (
        select(MealResponse)
        .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
        .where(
            MealResponse.user_id == current_user.id,
            MealEvent.timestamp >= since,
            MealEvent.deleted_at.is_(None),
        )
    )
    if clean_only:
        query = query.where(MealResponse.is_clean == True)  # noqa: E712
    result = await db.execute(query.order_by(MealEvent.timestamp.desc()))
    return result.scalars().all()


@router.get("/missed-bolus", response_model=List[MissedBolusData],
            summary="Missed bolus events (M151)")
async def get_missed_bolus(
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from models.missed_bolus_event import MissedBolusEvent

    since = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        select(MissedBolusEvent)
        .where(MissedBolusEvent.user_id == current_user.id,
               MissedBolusEvent.timestamp >= since)
        .order_by(MissedBolusEvent.timestamp.desc()))
    return result.scalars().all()


@router.post("/recalculate-meals", status_code=202,
             summary="Full historical meal calculation (M151)")
async def recalculate_meals(
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    background_tasks.add_task(_bg_meal_recalc, current_user.id)
    return {"status": "started", "message": "Meal calculation started in background"}


async def _bg_meal_recalc(user_id: int):
    from database import AsyncSessionLocal
    from services.meal_auc_service import run_full_historical
    from utils.db_locks import LOCK_CLASS_MEAL_RECALC, user_recalc_lock

    logger.info("meal_recalc.bg.start", user_id=user_id)
    try:
        # C2 (AUDIT-CODEX-2 2026-07): per-user zámek sdílený s recalc_monitorem —
        # dva překryté meal přepočty by závodily na delete/upsert (uq_meal_response).
        # Když už běží, tenhle přeskoč (ne 500, ne částečný stav).
        async with user_recalc_lock(user_id, LOCK_CLASS_MEAL_RECALC) as got_lock:
            if not got_lock:
                logger.info("meal_recalc.bg.skip_locked", user_id=user_id)
                return
            async with AsyncSessionLocal() as db:
                auc, missed = await run_full_historical(db, user_id)
                logger.info("meal_recalc.bg.done", user_id=user_id, auc=auc, missed=missed)
    except Exception as e:
        logger.error("meal_recalc.bg.error", user_id=user_id, error=str(e)[:200])


# ─── M152: ISF + Bolus timing + Data quality ─────────────────────

class ISFEstimateData(BaseModel):
    time_block: str
    isf_value: float
    confidence_score: str
    sample_count: int
    avg_cgm_drop: Optional[float] = None
    avg_dose: Optional[float] = None
    calculated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class BolusTimingResponse(BaseModel):
    total_meals: int
    meals_with_bolus: int
    meals_without_bolus: int
    avg_timing_min: Optional[float] = None
    median_timing_min: Optional[float] = None
    early_bolus_count: int = 0
    late_bolus_count: int = 0
    optimal_count: int = 0


class DataQualityResponse(BaseModel):
    isf_available: bool
    isf_warning: Optional[str] = None
    meal_data_complete: bool
    meal_warning: Optional[str] = None
    slow_insulin_recorded: bool
    slow_insulin_warning: Optional[str] = None
    overall_completeness_pct: float


@router.get("/isf-estimates", response_model=List[ISFEstimateData],
            summary="ISF estimates per time block (M152)")
async def get_isf_estimates(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from models.isf_estimate import ISFEstimate

    result = await db.execute(
        select(ISFEstimate)
        .where(ISFEstimate.user_id == current_user.id)
        .order_by(ISFEstimate.calculated_at.desc())
    )
    return result.scalars().all()


@router.get("/bolus-timing", response_model=BolusTimingResponse,
            summary="Bolus timing aggregation (M152)")
async def get_bolus_timing(
    days: int = Query(default=30, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from models.meal_response import MealResponse

    since = datetime.now(timezone.utc) - timedelta(days=days)
    # L-01 (AUDIT-CODEX 2026-07): perioda podle času ZDROJOVÉHO jídla (join na
    # MealEvent.timestamp), NE MealResponse.calculated_at — jinak full recalc
    # (calculated_at=now()) zkreslí total_meals / meals_with(out)_bolus.
    result = await db.execute(
        select(MealResponse)
        .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
        .where(MealResponse.user_id == current_user.id,
               MealEvent.timestamp >= since,
               MealEvent.deleted_at.is_(None))
    )
    responses = result.scalars().all()
    total = len(responses)
    with_bolus = [r for r in responses if r.bolus_timing_min is not None]
    timings = [r.bolus_timing_min for r in with_bolus]

    return BolusTimingResponse(
        total_meals=total,
        meals_with_bolus=len(with_bolus),
        meals_without_bolus=total - len(with_bolus),
        avg_timing_min=round(pystats.mean(timings), 1) if timings else None,
        median_timing_min=round(pystats.median(timings), 1) if timings else None,
        early_bolus_count=sum(1 for t in timings if t < -5),
        late_bolus_count=sum(1 for t in timings if t > 15),
        optimal_count=sum(1 for t in timings if -15 <= t <= 0),
    )


@router.get("/data-quality", response_model=DataQualityResponse,
            summary="Data quality warnings for export (M152)")
async def get_data_quality(
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    from models.isf_estimate import ISFEstimate
    from models.insulin_dose import InsulinDose
    from models.meal_event import MealEvent

    since = datetime.now(timezone.utc) - timedelta(days=days)

    isf_result = await db.execute(
        select(ISFEstimate).where(ISFEstimate.user_id == current_user.id).limit(1))
    has_isf = isf_result.scalar() is not None

    meal_result = await db.execute(
        select(func.count(MealEvent.id)).where(
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= since))
    meal_count = meal_result.scalar() or 0
    meal_complete = meal_count >= (days * 0.5)

    slow_result = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.user_id == current_user.id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.insulin_type == 'long',
            InsulinDose.timestamp >= since))
    slow_count = slow_result.scalar() or 0
    has_slow = slow_count >= (days * 0.5)

    completeness = ((1 if has_isf else 0) + (1 if meal_complete else 0) + (1 if has_slow else 0)) / 3 * 100

    return DataQualityResponse(
        isf_available=has_isf,
        isf_warning=None if has_isf else
            "ISF odhad neni k dispozici — nedostatek izolovanych korekcnich davek.",
        meal_data_complete=meal_complete,
        meal_warning=None if meal_complete else
            f"Data jidel jsou neuplna ({meal_count} jidel za {days} dni).",
        slow_insulin_recorded=has_slow,
        slow_insulin_warning=None if has_slow else
            "Bazalni inzulin neni zaznamenan. TDD zahrnuje pouze rychly inzulin.",
        overall_completeness_pct=round(completeness, 1),
    )


@router.post("/recalculate-isf", status_code=202,
             summary="Background ISF calculation (M152)")
async def recalculate_isf(
    background_tasks: BackgroundTasks,
    current_user=Depends(get_current_user),
):
    background_tasks.add_task(_bg_isf_calc, current_user.id)
    return {"status": "started"}


async def _bg_isf_calc(user_id: int):
    from database import AsyncSessionLocal
    from services.isf_service import calculate_isf_from_corrections
    from utils.db_locks import LOCK_CLASS_ISF_RECALC, user_recalc_lock

    logger.info("isf_recalc.bg.start", user_id=user_id)
    try:
        # C2 (AUDIT-CODEX-2 2026-07): per-user zámek sdílený s recalc_monitorem —
        # dva překryté ISF přepočty by závodily na delete/upsert
        # (uq_isf_user_date_block). Když už běží, tenhle přeskoč.
        async with user_recalc_lock(user_id, LOCK_CLASS_ISF_RECALC) as got_lock:
            if not got_lock:
                logger.info("isf_recalc.bg.skip_locked", user_id=user_id)
                return
            async with AsyncSessionLocal() as db:
                saved = await calculate_isf_from_corrections(db=db, user_id=user_id)
                logger.info("isf_recalc.bg.done", user_id=user_id, blocks=saved)
    except Exception as e:
        logger.error("isf_recalc.bg.error", user_id=user_id, error=str(e)[:200])


# ─── M153: Hypo Risk Score ───────────────────────────────────────

class HypoRiskScoreResponse(BaseModel):
    score: int
    risk_level: str  # low/medium/high/critical
    cgm_value: Optional[float] = None
    cgm_trend: Optional[str] = None
    iob_value: Optional[float] = None
    body_battery: Optional[int] = None
    stress: Optional[int] = None
    contributing_factors: List[str] = []
    timestamp: str
    # VINT-02 (N2 2026-09-28, 🗣️ Q-C2 B) — ADITIVNÍ pole, starší APK/dohled ho
    # ignorují (mobil čte jen `score` a `iob_value`). Stáří hodnoty
    # `cgm_value` v minutách (teď − razítko měření); None = žádná CGM hodnota.
    # > 15 min = hodnota je z „rozšířeného" 20min okna (prioritní/vybraný
    # senzor už je za prahem čerstvosti alarmu ALARM_FRESHNESS).
    cgm_age_min: Optional[float] = None


@router.get("/hypo-risk", response_model=HypoRiskScoreResponse,
            summary="Current Hypo Risk Score (M153)")
async def get_hypo_risk(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await calculate_risk_score(db, current_user.id)


#: VINT-02: nejstarší CGM, které hypo-risk ještě vezme (okno dotazu). Nad
#: ALARM_FRESHNESS (15 min) jen z prioritního/vybraného senzoru (Q-C2 B).
RISK_CGM_MAX_AGE = timedelta(minutes=20)


def _cgm_age_min(ts, now: datetime) -> Optional[float]:
    """VINT-02: stáří měření v minutách (1 desetinné místo); naivní = UTC."""
    if not isinstance(ts, datetime):
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return round(max((now - ts).total_seconds(), 0.0) / 60.0, 1)


async def calculate_risk_score(
    db: AsyncSession,
    user_id: int,
) -> HypoRiskScoreResponse:
    """Hypo Risk Score 0-100. CGM<4.5+falling=+40, IOB>2=+30, BB<40=+20, stress>70=+10."""
    now = datetime.now(timezone.utc)
    score = 0
    factors: List[str] = []

    # 1. CGM + trend
    #
    # 🔁 K2-1 / K3-1 / DK2 (25. 9. 2026) — PRIORITNÍ SENZOR PLATÍ I TADY.
    # Do 25. 9. se bral NEJHORŠÍ (nejnižší) čerstvý bod napříč senzory
    # (`worst_case_per_source`, „nepřekročitelné pravidlo #2"). Majitel:
    # *„si člověk prostě vybere senzor a ten má prioritu, druhý tam je ‚jen do
    # počtu'"* ⇒ hodnota ze STEJNÉHO výběru jako obrazovka (preference
    # z profilu), prioritní mlčí > 15 min ⇒ druhý senzor (K3-1).
    # ⚠️ Vědomý důsledek (DK2): prioritní Dexcom 5,5 + Libre 3,2 ⇒ skóre 3,2
    # nevidí. Hlavní alarmy zajišťuje aplikace senzoru (DK1).
    # 🆕 O1 → c (25. 9. 2026, *„jednoznačně C"*): priorita NENASTAVENÁ + ≥ 2
    # čerstvé senzory ⇒ `select_for_alarm` vrací NEJHORŠÍ (nejnižší) čerstvou
    # hodnotu, jako před V1 — bez nastavené priority se hypo z Dexcomu nesmí
    # ztratit za novějším Libre. S nastavenou prioritou beze změny.
    # Trend se dál počítá z řady VYBRANÉHO zdroje (ne z promíchané řady).
    cgm_result = await db.execute(
        select(GlucoseReading)
        .where(GlucoseReading.user_id == user_id,
               # R1 (RUN8, majitel 5. 11. 2026): smazaná ruční glykémie není vstup.
               GlucoseReading.is_deleted.is_(False),
               GlucoseReading.timestamp >= now - RISK_CGM_MAX_AGE)
        .order_by(GlucoseReading.timestamp.desc())
        .limit(60))
    recent_cgm = list(cgm_result.scalars().all())

    from models.user_profile import UserProfile  # lokálně: jen tahle sekce
    prefs_res = await db.execute(
        select(UserProfile.data_source_preferences).where(
            UserProfile.user_id == user_id
        )
    )
    cgm_preference = cgm_source_priority.parse_preference(prefs_res.scalar())

    chosen = cgm_source_priority.select_for_alarm(
        recent_cgm, cgm_preference, now=now
    )
    cgm_ts = None
    if chosen is not None:
        cgm_value = chosen.value
        cgm_ts = chosen.timestamp
        series = [
            r for r in recent_cgm
            if cgm_source_priority.source_id_for_reading(r.source) == chosen.source_id
        ]
    else:
        # Čerstvá (≤ 15 min) hodnota senzoru NENÍ. Dvě situace:
        #   a) žádný zdroj z registru (jen ruční zadání / neznámý zdroj) →
        #      jako dřív: nejnovější řádek a trend z celé řady;
        #   b) senzor(y) data mají, ale starší než ALARM_FRESHNESS (16–20 min).
        #
        # 🗣️ VINT-02 / Q-C2 B (majitel 28. 9. 2026: „B – nic neubrat"):
        # v situaci b) se bere jen PRIORITNÍ/VYBRANÝ senzor — tentýž výběr
        # jako obrazovka (`select_current`: priorita, K3-1 prioritní mlčí
        # > 15 min ⇒ druhý). V tomhle stavu je to vždy senzor s nejnovějším
        # bodem, takže HODNOTA `cgm_value` je stejná jako dřív (⭐ DK5: nic se
        # neubírá). Změna: trend ⛔ NESLEPUJE dva senzory — řádky nevybraného
        # senzoru se z řady vyřadí (ruční/neznámé řádky zůstávají jako dřív).
        # Max stáří = RISK_CGM_MAX_AGE (20 min, dotaz výš). Stáří hodnoty jde
        # do výstupu jako `cgm_age_min`.
        sel_stale = cgm_source_priority.select_current(
            recent_cgm, cgm_preference, now=now
        )
        sel_sid = sel_stale.chosen.source_id if sel_stale.chosen else None
        usable = [
            r for r in recent_cgm
            if cgm_source_priority.source_id_for_reading(r.source) in (None, sel_sid)
        ]
        cgm_value = usable[0].value if usable else None
        cgm_ts = usable[0].timestamp if usable else None
        series = usable[:4]

    cgm_trend = None
    if len(series) >= 2:
        delta = series[0].value - series[-1].value
        mins = (series[0].timestamp - series[-1].timestamp).total_seconds() / 60
        rate = delta / mins if mins > 0 else 0
        cgm_trend = "rapidly_falling" if rate < -0.2 else "falling" if rate < -0.1 else "rising" if rate > 0.1 else "stable"

    if cgm_value is not None:
        if cgm_value < 4.5 and cgm_trend in ("falling", "rapidly_falling"):
            score += 40
            factors.append(f"CGM {cgm_value:.1f} a klesa")
        elif cgm_value < 4.0:
            score += 35
            factors.append(f"CGM {cgm_value:.1f} (nizka)")
        elif cgm_value < 5.0 and cgm_trend == "rapidly_falling":
            score += 25
            factors.append(f"CGM {cgm_value:.1f} rychle klesa")

    # 2. IOB
    iob_result = await db.execute(
        select(IOBTimeline)
        .where(IOBTimeline.user_id == user_id,
               IOBTimeline.timestamp >= now - timedelta(minutes=10))
        .order_by(IOBTimeline.timestamp.desc()).limit(1))
    iob_point = iob_result.scalar()
    iob_value = iob_point.iob_value if iob_point else None

    if iob_value and iob_value > 2.0:
        score += 30
        factors.append(f"IOB {iob_value:.1f}U")
    elif iob_value and iob_value > 1.0:
        score += 15
        factors.append(f"IOB {iob_value:.1f}U")

    # 3. Body Battery + Stress (Garmin)
    from models.garmin_realtime_reading import GarminRealtimeReading
    garmin_result = await db.execute(
        select(GarminRealtimeReading)
        .where(GarminRealtimeReading.user_id == user_id,
               GarminRealtimeReading.timestamp >= now - timedelta(minutes=15))
        .order_by(GarminRealtimeReading.timestamp.desc()).limit(1))
    garmin = garmin_result.scalar()

    bb = garmin.body_battery if garmin else None
    stress = garmin.stress if garmin else None

    if bb is not None and bb < 25:
        score += 20
        factors.append(f"BB {bb}% (velmi nizka)")
    elif bb is not None and bb < 40:
        score += 20
        factors.append(f"BB {bb}% (nizka)")

    if stress is not None and stress > 70:
        score += 10
        factors.append(f"Stres {stress}")

    risk_level = "critical" if score >= 70 else "high" if score >= 50 else "medium" if score >= 30 else "low"

    return HypoRiskScoreResponse(
        score=min(100, score), risk_level=risk_level,
        cgm_value=cgm_value, cgm_trend=cgm_trend,
        iob_value=iob_value, body_battery=bb, stress=stress,
        contributing_factors=factors, timestamp=now.isoformat(),
        cgm_age_min=_cgm_age_min(cgm_ts, now) if cgm_value is not None else None)


# ── N4: čerstvost per zdroj — ⭐ zdroje i prahy z REGISTRU ─────────────
# ⭐ 2026-09-09: přidání nového wearable = jeden `WearableSourceSpec` s
# `freshness=FreshnessSpec(...)` v `services/wearable_source_registry.py`.
# ⛔ Tady žádný seznam zdrojů není (rozbor tří stavů, vzor V3).

class SourceFreshness(BaseModel):
    key: str
    label: str
    kind: str  # realtime | daily
    last_ts: Optional[str]
    age_minutes: Optional[float]
    expected_interval_min: int
    stale: bool   # data dříve chodila, ale teď > stale_factor × interval
    ever: bool    # má vůbec nějaká data
    # #221: akční nápověda pro appku, když je zdroj stale (klíč → lokalizovaná
    # hláška/akce v mobilu). Oura syncuje ring→cloud až po otevření Oura appky,
    # takže „stale" typicky spraví otevření appky (ne re-pairing).
    # 2026-09-04: `reconnect_oura` = JISTÝ stav mrtvého tokenu (viz níže).
    action_hint: Optional[str] = None
    # 2026-09-04: z ČEHO je spočítané `last_ts` — ať se dá poznat, že se neměří
    # „kdy jsme řádek vložili", ale kdy data reálně vznikla.
    #   data     = kotva na skutečná data (Oura: HR vzorek / konec spánku)
    #   inserted = fallback na `created_at` (staré řádky bez `bedtime_end`)
    anchor: Optional[str] = None
    # ⭐ 2026-09-09 (rozbor B-03) — ADITIVNÍ pole, starší APK je ignoruje.
    # Řádek se vrací JEN pro zdroj, který uživatel MÁ (token / spárování) ⇒
    # `configured` je vždy True. Kdo zdroj odpojil, řádek nedostane a mobil
    # přestane hlásit „⚠️ data nepřicházejí" — ⭐ bez nového APK.
    #   state: ok | stale | never_arrived
    configured: bool = True
    state: Optional[str] = None


class SourceFreshnessResponse(BaseModel):
    sources: List[SourceFreshness]
    server_time: str


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    """Naivní datetime ber jako UTC. Sloupce jsou `timestamptz` (aware), ale
    kotva se skládá z víc tabulek — jediné naivní `datetime` by jinak shodilo
    celý endpoint na `TypeError` při odečtu. Pojistka musí přežít, ne spadnout."""
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


async def _oura_freshness_anchor(
    db: AsyncSession, user_id: int
) -> tuple[Optional[datetime], Optional[str]]:
    """Kdy naposledy Oura data VZNIKLA (ne kdy jsme je vložili).

    ⭐ 2026-09-09: implementace se přestěhovala do registru
    (``wearable_source_registry._anchor_oura``) — tady zůstává jen alias,
    ať nespadne nic, co tuhle funkci importovalo jménem. Popis kotvy
    (``data`` = HR vzorek / konec spánku, ``inserted`` = fallback na
    ``created_at``) platí beze změny.
    """
    from services import wearable_source_registry as _wsr

    return await _wsr.spec_for("oura").freshness.anchor(db, user_id)


async def _oura_token_dead(db: AsyncSession, user_id: int) -> bool:
    """Je Oura token prokazatelně mrtvý (→ „Odpojit a připojit znovu")?
    Pravidlo je jedno jediné a bydlí v `services.oura_auth_service`."""
    from models.oura_token import OuraToken
    from services import oura_auth_service

    token = (await db.execute(
        select(OuraToken).where(OuraToken.user_id == user_id)
    )).scalar()
    return oura_auth_service.needs_reconnect(token)


@router.get(
    "/source-freshness",
    response_model=SourceFreshnessResponse,
    summary="N4: čerstvost dat per zdroj (Garmin/Oura/… — rozšiřitelné)",
)
async def get_source_freshness(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> SourceFreshnessResponse:
    from services import wearable_source_registry as _wsr

    now = datetime.now(timezone.utc)
    # ⭐ 2026-09-09 (rozbor tří stavů, B-03): zdroje, prahy i kotvy jsou
    # v REGISTRU (`WearableSourceSpec.freshness`). Historie prahů:
    # N4 tuning 2026-07: Garmin CIQ = realtime push, běžné mezery (mimo dosah /
    # nabíječka) → 90 min (30×3). Oura = 1 zdroj, daily práh. Health Connect
    # bez outage detekce (`freshness=None` — HC data se do serveru dostanou jen
    # ručním potažením obrazovky, viz COVERAGE_NO_ATTENTION_SOURCES).
    # ⭐ 2026-09-04 (Oura): kotva = kdy data VZNIKLA (HR vzorek / konec spánku),
    # práh 48 h = 24 h kadence + 6 h poller + rezerva. Detail:
    # docs/ROZBOR-OURA-FABLE-2026-09-04.md
    #
    # ⭐⭐ ŘÍDÍ SE TÍM, CO UŽIVATEL MÁ: řádek jde ven JEN pro zdroj, který má
    # (`is_configured`: Oura = token, Garmin = aktivní device token). Dřív
    # rozhodovalo `ever = max(ts) IS NOT NULL` — a protože odpojení data nemaže,
    # odpojený Garmin/Oura hlásil `stale=True, ever=True` navždy ⇒ mobil
    # „⚠️ data nepřicházejí" à 6 h bez konce. Vynechaný řádek = mobil mlčí,
    # ⭐ bez nového APK (smyčka v appce iteruje jen to, co server pošle).
    #
    # ⭐ W-1 (2026-09-09, oprava auditu): navíc se řídí ZÁMĚREM uživatele
    # (`SourceOwnership.watch` přes `_wsr.is_watched`). Kdo řekl „nepoužívám"
    # / „teď nehlídat", má token klidně dál v DB — ale řádek se ⛔ nevrátí,
    # takže mobil neukáže „Garmin: data nepřicházejí". Bez řádku v
    # `user_data_sources` je `watch=True` ⇒ chování beze změny (bezpečné
    # nasazení). `pause` = `dont_use` pro tenhle čtenář (rozdíl je jen v UI).
    # ⛔ Kontrola jde PŘED kotvou — u zdroje, který se nehlídá, jsou dotazy do
    # tabulek wearables zbytečné (stejně jako v `routers/data_sources.py`).
    ownership = await _wsr.user_wearable_sources(db, current_user.id)
    out: List[SourceFreshness] = []
    for spec in _wsr.all_sources():
        fr = spec.freshness
        if fr is None:
            continue  # zdroj čerstvost neměří (HC)
        key = spec.key
        own = ownership.get(key)
        if not _wsr.is_watched(own):
            continue  # ⚪ uživatel řekl „nehlídat" → řádek vůbec nevracet (W-1)
        last, anchor = await fr.anchor(db, current_user.id)
        last = _as_utc(last)
        ever = last is not None
        connected = own.connected if own else None
        if not _wsr.is_configured(connected, ever):
            continue  # ⚪ nemá → řádek vůbec nevracet
        age = (now - last).total_seconds() / 60.0 if last else None
        stale = bool(ever and age is not None and age > fr.stale_factor * fr.interval_min)
        # #221: co appka nabídne uživateli, když je daný zdroj „stale". Oura ring
        # nahrává do cloudu retrospektivně po otevření Oura appky → „otevři appku"
        # (ne re-pairing). Garmin výpadek = hodinky mimo dosah → jen informativní.
        hint = fr.stale_hint if stale else None
        if key == "oura" and stale and await _oura_token_dead(db, current_user.id):
            # ⭐ JISTOTA místo dohadu: data nechodí ≥ 48 h A token je prokazatelně
            # mrtvý (prošlý o víc než jeden cyklus polleru; refresh token je u
            # Oury JEDNORÁZOVÝ → jednou nezapsaný refresh = mrtvo navždy).
            # V tomhle stavu je rada „otevři appku Oura" ŠPATNĚ — pomůže jen
            # „Odpojit → Připojit". Starší APK neznámý hint složí do obecné
            # (a pravdivé) hlášky „data nepřicházejí / zkontroluj připojení".
            hint = "reconnect_oura"
        state = "stale" if stale else ("ok" if ever else "never_arrived")
        out.append(
            SourceFreshness(
                key=key, label=spec.label, kind=fr.kind,
                last_ts=last.isoformat() if last else None,
                age_minutes=round(age, 1) if age is not None else None,
                expected_interval_min=fr.interval_min, stale=stale, ever=ever,
                action_hint=hint, anchor=anchor,
                configured=True, state=state,
            )
        )
    return SourceFreshnessResponse(sources=out, server_time=now.isoformat())


# ── AUDIT v6: Night hypo pattern (M249) — přesunuto na backend ─────────
# Aby běžel i na POZADÍ (bg isolate nemá Drift), 14denní korelace
# "večerní bolus → noční hypo" se počítá serverově. Zrcadlí lokální logiku.

class NightHypoPatternResponse(BaseModel):
    should_alert: bool
    pattern_count: int
    timestamp: str


@router.get(
    "/night-hypo-pattern",
    response_model=NightHypoPatternResponse,
    summary="Night hypo pattern (M249): večerní bolus → noční hypo, 14 dní",
)
async def get_night_hypo_pattern(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NightHypoPatternResponse:
    """14denní korelace: večerní rapid bolus (18–22h lokálně) → noční hypo
    (<3.9 mmol/L, 22h–06h) do 3 h od bolusu. should_alert = počet dní
    s tímto vzorcem >= 2. Priming dávky se filtrují přes amount >= 1.0
    (backend nemá is_prime flag).

    P-04 (2026-07): večerní/noční okna jedou v zóně UŽIVATELE z profilu
    (fallback Europe/Prague) — pro pražského uživatele beze změny."""
    tz = await resolve_user_timezone(db, current_user.id)
    now_local = datetime.now(tz)
    window_start = (now_local - timedelta(days=15)).astimezone(timezone.utc)

    doses_res = await db.execute(
        select(InsulinDose.timestamp).where(
            InsulinDose.user_id == current_user.id,
            InsulinDose.timestamp >= window_start,
            InsulinDose.insulin_type == "rapid",
            InsulinDose.amount >= 1.0,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
        )
    )
    dose_ts = [t.astimezone(tz) for (t,) in doses_res.all()]

    # O93 → B (V3-OPRAVY, 26. 9. 2026 — 🗣️ „zbytek dle doporuceni"):
    # vzorec vede k upozornění (mobil `background_cgm_service.dart`, id 22)
    # ⇒ alarmová zóna (DK5). Ubírají se JEN hodnoty, které uživatel sám
    # SMAZAL (chybná 3,2 po nasazení senzoru), a body „z budoucnosti"
    # (rozhozené hodiny telefonu). ⛔ Záměrně NE `_cgm_radky_pro_statistiky`
    # (arbitráž zdroje, `stats_exclusion_clause`, `mock`) — to by ubralo
    # i nesmazaná nízká čtení (např. z druhého senzoru nebo s `quality_flag`)
    # a mohlo ztišit skutečné noční hypo.
    # Test: `tests/test_night_hypo_pattern_smazane_2026_09_26.py`.
    cgm_res = await db.execute(
        select(GlucoseReading.timestamp, GlucoseReading.value).where(
            GlucoseReading.user_id == current_user.id,
            GlucoseReading.timestamp >= window_start,
            GlucoseReading.timestamp <= now_local.astimezone(timezone.utc),
            GlucoseReading.source != "manual",
            GlucoseReading.is_calibration == False,  # noqa: E712
            GlucoseReading.is_deleted == False,  # noqa: E712
        )
    )
    cgm = [(t.astimezone(tz), v) for (t, v) in cgm_res.all()]

    pattern_count = 0
    for day_offset in range(1, 15):
        day = now_local - timedelta(days=day_offset)
        ev_start = day.replace(hour=18, minute=0, second=0, microsecond=0)
        ev_end = day.replace(hour=22, minute=0, second=0, microsecond=0)
        day_rapid = [t for t in dose_ts if ev_start <= t <= ev_end]
        if not day_rapid:
            continue
        night_start = day.replace(hour=22, minute=0, second=0, microsecond=0)
        nxt = day + timedelta(days=1)
        night_end = nxt.replace(hour=6, minute=0, second=0, microsecond=0)
        night_lows = [
            t for (t, v) in cgm if night_start <= t <= night_end and v < 3.9
        ]
        if not night_lows:
            continue
        matched = False
        for dose_t in day_rapid:
            for low_t in night_lows:
                diff_min = (low_t - dose_t).total_seconds() / 60.0
                if 0 < diff_min <= 180:
                    matched = True
                    break
            if matched:
                break
        if matched:
            pattern_count += 1

    return NightHypoPatternResponse(
        should_alert=pattern_count >= 2,
        pattern_count=pattern_count,
        timestamp=now_local.isoformat(),
    )


# ── Sprint 12: Meal-dose statistics per category ─────────────────────

class MealDoseCategoryStat(BaseModel):
    category: str
    meal_count: int
    avg_dose: float
    min_dose: float
    max_dose: float
    total_insulin: float


class MealDoseStatsResponse(BaseModel):
    period_days: int
    categories: List[MealDoseCategoryStat]
    total_meals_with_dose: int
    total_insulin_u: float


@router.get(
    "/meal-dose-stats",
    response_model=MealDoseStatsResponse,
    summary="Sprint 12: pr\u016Fm\u011Brn\u00E9 d\u00E1vkov\u00E1n\u00ED per kategorie j\u00EDdla",
    description=(
        "Aggreguje rapid insulin doses spárované s meal_events "
        "(Sprint 10 meal_event_id) v posledních ``days`` dnech a "
        "groupuje podle kategorie jídla z meals.category_id → "
        "meal_categories.name. Vrací avg/min/max dávku a počet "
        "jídel per kategorie."
    ),
)
async def meal_dose_stats(
    days: int = Query(default=30, ge=7, le=365),
    db: AsyncSession = Depends(get_db),
    current_user=Depends(get_current_user),
) -> MealDoseStatsResponse:
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)

    # Jedna dávka může být linked právě k jednomu meal_eventu, takže
    # můžeme GROUP BY kategorie + agregovat InsulinDose.amount přímo.
    # Filtry: jen rapid (basal/mixed do statistiky jídelních dávek
    # nepatří), jen ne-smazaná jídla, timestamp v okně.
    # category_snapshot používáme jako fallback když Meal má NULL kategorii
    # (např. food-DB záznam bez explicitní kategorie) — tyto dávky pak
    # spadnou pod "Ostatní".
    # Sprint 14 FIX-1: PostgreSQL does not recognise COALESCE(...) in
    # GROUP BY as equivalent to the same expression in SELECT, so the
    # previous version raised "column meal_categories.name must appear
    # in the GROUP BY clause". GROUP BY directly on MealCategory.name
    # (NULL bucket is a valid group), then fold NULL → "Ostatní" in
    # Python below.
    rows_r = await db.execute(
        select(
            MealCategory.name.label("category"),
            func.count(func.distinct(MealEvent.id)).label("meal_count"),
            func.avg(InsulinDose.amount).label("avg_dose"),
            func.min(InsulinDose.amount).label("min_dose"),
            func.max(InsulinDose.amount).label("max_dose"),
            func.sum(InsulinDose.amount).label("total_insulin"),
        )
        .select_from(MealEvent)
        .join(InsulinDose, InsulinDose.meal_event_id == MealEvent.id)
        .outerjoin(Meal, MealEvent.meal_id == Meal.id)
        .outerjoin(MealCategory, Meal.category_id == MealCategory.id)
        .where(
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= cutoff,
            InsulinDose.insulin_type == "rapid",
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
        )
        .group_by(MealCategory.name)
        .order_by(func.avg(InsulinDose.amount).desc())
    )

    categories: list[MealDoseCategoryStat] = []
    total_meals = 0
    total_insulin = 0.0
    for row in rows_r.fetchall():
        avg = float(row.avg_dose) if row.avg_dose is not None else 0.0
        mn = float(row.min_dose) if row.min_dose is not None else 0.0
        mx = float(row.max_dose) if row.max_dose is not None else 0.0
        tot = float(row.total_insulin) if row.total_insulin is not None else 0.0
        categories.append(
            MealDoseCategoryStat(
                # Sprint 14 FIX-1: fold NULL category (food-DB rows
                # without an explicit category) into "Ostatní" here
                # rather than in the SQL.
                category=row.category or "Ostatn\u00ED",
                meal_count=int(row.meal_count or 0),
                avg_dose=round(avg, 1),
                min_dose=round(mn, 1),
                max_dose=round(mx, 1),
                total_insulin=round(tot, 1),
            )
        )
        total_meals += int(row.meal_count or 0)
        total_insulin += tot

    return MealDoseStatsResponse(
        period_days=days,
        categories=categories,
        total_meals_with_dose=total_meals,
        total_insulin_u=round(total_insulin, 1),
    )


# ─── M320 (Uloha 5.2): Dlouhodoby trend metrik z report snapshotu ─────────────

# Mapovani kratkych nazvu (mobil) → klice v report_snapshots.metrics (JSONB)
_METRIC_TREND_KEYS = {
    "tir": "tir_pct",
    "titr": "titr_pct",
    "tbr1": "tbr1_pct",
    "tbr2": "tbr2_pct",
    "tar1": "tar1_pct",
    "tar2": "tar2_pct",
    "gmi": "gmi_pct",
    "cv": "cv_pct",
    "mean": "mean_glucose",
    "gri": "gri",
    "adrr": "adrr",
    "tdd": "tdd",
    "tdd_kg": "tdd_per_kg",
    "sensor": "sensor_active_pct",
}


class MetricTrendPoint(BaseModel):
    date: str          # prazske datum snapshotu (YYYY-MM-DD)
    value: float
    # ⭐ D1-6 (3. 10. 2026, ⏭️ z OPRAVY-OPR-3): metodika výpočtu procent
    # snapshotu — 1 = z počtu čtení (do 1. 10. 2026), 2 = z času se senzorem
    # (B21.1, od 2. 10. 2026), None = neznámá (snapshot z 2. 10. bez klíče).
    # Tatáž funkce jako tabulka v reportu (`report_html._metodika_snimku`).
    # Aditivní pole — starý klient ho ignoruje.
    metodika: Optional[int] = None


class MetricTrendResponse(BaseModel):
    metric: str        # normalizovany nazev (klic v metrics JSONB)
    period_days: int   # delka obdobi reportu, ze ktereho snapshoty pochazi
    months: int
    points: List[MetricTrendPoint]
    # ⭐ D1-6: den změny metodiky (nasazení 1.36.0) — klient smí v grafu
    # ukázat zlom; šipky / trend přes něj nesrovnávat.
    zlom_metodiky: str = "2026-10-02"


@router.get(
    "/metric-trend",
    response_model=MetricTrendResponse,
    summary="M320: Dlouhodoby trend metriky z report snapshotu",
    description=(
        "Vrati casovou radu jedne metriky z ulozenych report snapshotu "
        "(tabulka report_snapshots, plni se pri kazdem vygenerovani reportu, "
        "max 1 snapshot/den pro dane obdobi). `metric` prijima kratke nazvy "
        "(tir, titr, tbr1, tbr2, tar1, tar2, gmi, cv, mean, gri, adrr, tdd, "
        "tdd_kg, sensor) i prime JSONB klice (tir_pct...). Snapshoty bez dane "
        "metriky se preskakuji."
    ),
)
async def get_metric_trend(
    metric: str = Query(default="tir", max_length=30),
    months: int = Query(default=12, ge=1, le=36),
    period_days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> MetricTrendResponse:
    _m = metric.strip().lower()
    key = _METRIC_TREND_KEYS.get(_m, _m)
    if key not in _METRIC_TREND_KEYS.values():
        raise HTTPException(
            status_code=400,
            detail=f"Neznama metrika '{metric}'. Povolene: {sorted(_METRIC_TREND_KEYS)}")

    # Lokalni "dnes" minus N mesicu (~30 dni/mesic) — generated_at je Date.
    # P-04: zona UZIVATELE (fallback Prague) — konzistentni se snapshot klicem
    # generated_at, ktery report uklada v teze (report) zone.
    _user_tz = await resolve_user_timezone(db, current_user.id)
    since = (datetime.now(_user_tz) - timedelta(days=months * 30)).date()
    result = await db.execute(
        select(ReportSnapshot.generated_at, ReportSnapshot.metrics)
        .where(ReportSnapshot.user_id == current_user.id,
               ReportSnapshot.period_days == period_days,
               ReportSnapshot.generated_at >= since)
        .order_by(ReportSnapshot.generated_at.asc()))

    # ⭐ D1-6: tatáž funkce metodiky jako tabulka „Trend metrik mezi reporty"
    # (lazy import — report_html je velký modul).
    from routers.report_html import _metodika_snimku

    points: List[MetricTrendPoint] = []
    for row in result.fetchall():
        # D-02: metrics je at-rest šifrované ({"_enc": token}). decrypt_json
        # dešifruje nové řádky, legacy plaintext vrátí beze změny.
        _metrics = decrypt_json(row.metrics) or {}
        _val = _metrics.get(key)
        if isinstance(_val, (int, float)):
            points.append(MetricTrendPoint(
                date=str(row.generated_at), value=float(_val),
                metodika=_metodika_snimku(row, _metrics)))

    return MetricTrendResponse(
        metric=key, period_days=period_days, months=months, points=points)


# ═══════════════════════════════════════════════════════════════════════════
# T2-B (2026-09-29, O5 A / T1-10): DENNÍ SOUHRN VÝŽIVY — rozsah „Den"
#
# Součty kcal / sacharidy / bílkoviny / tuky / vláknina za JEDEN kalendářní den
# v zóně PACIENTA (user_profiles.timezone, fallback Praha) ze SNÍMKŮ výživy
# u zapsaných jídel (meal_events.nutrition_*, migrace 0095).
#
# ⭐ DK11 — NEZNÁMÉ ≠ 0: jídlo bez údaje se do součtu NEPOČÍTÁ jako 0. Každá
# živina nese `known_count` / `unknown_count` a `is_complete`; `sum` je jen ze
# známých hodnot a `null`, když není známé nic. Klient má neúplný součet
# ukázat jako „nejméně X" (T2-C).
# ⛔ Jen čte; do výpočtu dávky nic nevstupuje.
# Záznamy před 0095 snímek nemají ⇒ počítají se jako „bez údaje" (historie
# se zpětně nedopočítává — viz docs/tester1/zaznamy/T2-B.md).
# ═══════════════════════════════════════════════════════════════════════════


class NutrientDayTotal(BaseModel):
    sum: Optional[float] = None
    known_count: int
    unknown_count: int
    is_complete: bool


class NutritionDayResponse(BaseModel):
    date: str
    timezone: str
    meal_count: int
    fully_known_count: int
    is_complete: bool
    nutrients: dict[str, NutrientDayTotal]


@router.get(
    "/nutrition/day",
    response_model=NutritionDayResponse,
    summary="T2-B: denní souhrn výživy (rozsah Den)",
    description=(
        "Součty kcal/sacharidů/bílkovin/tuků/vlákniny za kalendářní den "
        "v zóně pacienta ze snímků u zapsaných jídel. Neznámé ≠ 0: "
        "`known_count`, `unknown_count`, `is_complete`; `sum` jen ze známých "
        "(null když není známé nic)."
    ),
)
async def get_nutrition_day(
    date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$",
                      description="Kalendářní den YYYY-MM-DD (zóna pacienta)."),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> NutritionDayResponse:
    from datetime import date as _date

    from services.meal_nutrition import summarize_day

    try:
        day = _date.fromisoformat(date)
    except ValueError:
        raise HTTPException(status_code=422, detail="Neplatné datum (YYYY-MM-DD).")
    tz = await resolve_user_timezone(db, current_user.id)
    try:
        start_local = datetime(day.year, day.month, day.day, tzinfo=tz)
        # Další den přes date (ne +24 h) ⇒ správně i u přechodu na letní čas.
        nxt = day + timedelta(days=1)
        end_local = datetime(nxt.year, nxt.month, nxt.day, tzinfo=tz)
        start_utc = start_local.astimezone(timezone.utc)
        end_utc = end_local.astimezone(timezone.utc)
    except OverflowError:
        # Revize 30. 9. 2026: okraj kalendáře (9999-12-31, 0001-01-01) dřív ⇒ 500.
        raise HTTPException(status_code=422, detail="Neplatné datum (YYYY-MM-DD).")
    result = await db.execute(
        select(MealEvent).where(
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= start_utc,
            MealEvent.timestamp < end_utc,
        )
    )
    events = list(result.scalars().all())
    summary = summarize_day(events)
    return NutritionDayResponse(
        date=day.isoformat(),
        timezone=getattr(tz, "key", str(tz)),
        meal_count=summary["meal_count"],
        fully_known_count=summary["fully_known_count"],
        is_complete=summary["is_complete"],
        nutrients={k: NutrientDayTotal(**v) for k, v in summary["nutrients"].items()},
    )
