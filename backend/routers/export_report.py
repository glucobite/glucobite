"""
M150: Export report data endpoint.
GET /api/v1/export/report-data — Complete data for PDF generation in Flutter.
M150h: Advanced metrics (MODD, LBGI/HBGI/ADRR, hypo detection, dawn phenomenon).
B21.6 (2. 10. 2026): MAGE odstraněno (M-110).
"""
import asyncio  # PERF-FIX 2026-07: kooperativni cancellation (request.is_disconnected)
import math
import statistics as pystats
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from typing import List, NamedTuple, Optional
from zoneinfo import ZoneInfo

from scipy.signal import savgol_filter  # M181: SG Rate of Fall

# M184: Timezone helpers — all displayed times converted to the report
# timezone. P-04 (2026-07): dřív natvrdo Europe/Prague; teď per-user zóna
# z profilu přes _report_tz_var (contextvar níž; default = REPORT_TZ), takže
# bez profilu / pro pražské uživatele je chování BEZE ZMĚNY.
REPORT_TZ = ZoneInfo("Europe/Prague")


def to_local(dt: datetime) -> datetime:
    """Convert UTC datetime to the report timezone (per-user; default Prague).

    P-04: čte _report_tz_var (nastavuje build_report_data / AGP / CSV entrypoint
    z user_profiles.timezone). Default contextvaru = REPORT_TZ → mimo build
    (testy, staré cesty) je výsledek identický s původním Europe/Prague."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(_report_tz_var.get())


def fmt_time(dt: datetime) -> str:
    """Format datetime as HH:MM in report-local time (per-user; default Prague)."""
    if dt is None:
        return "—"
    return to_local(dt).strftime("%H:%M")


def fmt_datetime(dt: datetime) -> str:
    """Format datetime as DD.MM HH:MM in report-local time (per-user; default Prague)."""
    if dt is None:
        return "—"
    return to_local(dt).strftime("%d.%m %H:%M")


def _agp_block_index(ts: datetime) -> int:
    """AUDIT-FIX 2026-07 (kap. 1 timezone): index 5min AGP slotu (0-287)
    z PRAZSKEHO casu, ne UTC. 24h AGP profil musi sedet na denni rytmus
    pacienta (jinak posun +1/+2 h dle DST). Sdileno obema AGP endpointy."""
    _lt = to_local(ts)
    return (_lt.hour * 60 + _lt.minute) // 5


def prague_period_start(period_to_local: datetime, days: int) -> datetime:
    """AUDIT-FIX 2026-07 (kap. 2.7): DST-safe zacatek obdobi reportu.

    P-04 (2026-07): funguje pro LIBOVOLNOU zonu — zona se bere z tzinfo
    vstupu (build_report_data predava pulnoc v per-user report zone).

    `period_to_local` = prazska pulnoc (aware, REPORT_TZ). Odecteni timedelta
    na aware ZoneInfo datetimu je WALL-CLOCK aritmetika: vysledek je pulnoc
    o `days` KALENDARNICH dni drive i pres zmenu DST (brezen/rijen), kdy ma
    obdobi v UTC delku N*24h +/- 1h. Drive `period_to - timedelta(days=N)`
    (pevnych N*24h v UTC) -> v DST tydnu zacatek 23:00/01:00 lokalne misto
    pulnoci. Replace na pulnoc je pojistka pro volajici, kteri predaji jiny
    cas nez pulnoc. Vraci UTC instant (Praha nema prechod DST o pulnoci,
    takze lokalni pulnoc vzdy existuje a je jednoznacna).
    Testy: tests/test_report_period_dst_2026_07.py (brezen + rijen).
    """
    _from_local = (period_to_local - timedelta(days=days)).replace(
        hour=0, minute=0, second=0, microsecond=0)
    return _from_local.astimezone(timezone.utc)


def tdd_kg_interp(tdd_kg: float) -> str:
    """AUDIT-FIX 2026-07 (kap. 4.3): normativni pasmo DOSPELY DM1 = 0,5-0,7
    U/kg/den (typicka celkova denni potreba mimo honeymoon; ADA/ISPAD).
    Drive dolni mez 0,4 -> hodnoty 0,40-0,49 se ukazovaly jako "norma".
    <0,5 = nizsi potreba (vyssi senzitivita / rezidualni sekrece),
    >0,7 = vyssi potreba (rezistence, nemoc, puberta). Jen informativni
    kontext v reportu — NEvstupuje do zadneho vypoctu davek.

    ⭐ D6-6: šablona pole nepoužívá; v reportu je 0,4–1,0 (L1-18); úklid po 31. 10."""
    key = ("report.tdd_per_kg.low" if tdd_kg < 0.5 else
           "report.tdd_per_kg.normal" if tdd_kg <= 0.7 else
           "report.tdd_per_kg.high")
    return _tr(key)

import bisect  # AUDIT-FIX 2026-06 v2 (kap. 3.3): okenni vyhledavani CGM bez N+1 dotazu
import csv
import io
import json
import os

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import Time, and_, cast, event as sa_event, false as sa_false, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import with_loader_criteria

from database import get_db
# ⚖️ 18. 9. 2026: `ConsentPurpose` se tu ⛔ UŽ NEIMPORTUJE. Účel
# `report_sharing` byl odebrán — vydání odkazu ven je teď POTVRZENÍ ÚKONU
# (`_potvrzeni_sdileni` níž), ⛔ ne trvalý souhlas. ⛔ Import nevracet.
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.iob_timeline import IOBTimeline
from models.meal import Meal  # Sprint 12
from models.meal_category import MealCategory  # Sprint 12
from models.meal_event import MealEvent
from models.meal_response import MealResponse
from routers.auth import get_current_user
from services import cgm_ingest_guard as cgm_guard  # CGM GUARD 2026-08 (quality_flag)
from services import cgm_source_comparison  # D4 2026-08 (Libre vs Dexcom v reportu)
from services import denni_okna  # ⭐ B20.2 (3. 10. 2026): jedna definice noci + bloky dne
from services import glucose_stats as gs  # REFACTOR 2026-06 (repoint glucose_stats)
# ⭐ JEDINÁ PRAVDA pro „ze kterého náramku je tahle denní hodnota".
# ⛔ Nezakládat tu druhou definici — viz AUD8-004 (dvě definice TIR).
from services import wearable_source_priority as _wear_prio
# AUD8-015 (2026-08): _cpu(f, ...) == await f(...) v thread poolu. Pouziva se
# JEN na ciste funkce (bez DB session, bez zapisu do contextvars) — vysledek je
# identicky, meni se jen to, ze event loop mezitim muze obsluhovat mobil,
# dashboard a hlavne CGM/alarm cesty. Vypinac: REPORT_CPU_OFFLOAD=0.
from services.report_jobs import run_cpu as _cpu
# V3-OPRAVY (26. 9. 2026, V3-REVIZE L4): práh pokrytí pro srovnání jídel —
# JEDNA konstanta (C13, kontrakt V3-D), ⛔ ne vlastní kopie 70.0.
from services.meal_auc_service import (
    MIN_POKRYTI_SROVNANI_PCT as MEAL_RANKING_MIN_COVERAGE_PCT,
)
# ⭐ B25.2 (3. 10. 2026): report páruje stres s glykémií PO DNECH
# (`stres_tir_po_dnech`) ⇒ `services.stress_cgm.pair_stress_with_cgm` tu už není
# potřeba (dál ho používá `routers/statistics.py`).
from utils.insulin_types import (  # AUDIT-FIX 2026-06 2.3: kanonicke typy + sdileny TDD
    RAPID_TYPES,  # ⭐ B24.4: SQL protějšek is_rapid_type (souvislosti u hyp)
    avg_tdd_from_daily,
    daily_tdd_local,
    is_basal_type,
    is_rapid_type,
)
# ⚖️ 18. 9. 2026: `require_consent` se tu ⛔ UŽ NEIMPORTUJE — viz komentář
# u `models.consent_purpose` výš a `_potvrzeni_sdileni` níž.
from utils.i18n import resolve_locale, translator
from utils.logging import get_logger
# P-04 (2026-07): per-user timezone reportu (fallback Europe/Prague).
from utils.time_utils import resolve_user_timezone, safe_zoneinfo

logger = get_logger(__name__)

# ═════════════════════════════════════════════════════════════════════════════
# ⭐ MEZINÁRODNÍ (konsenzuální) CÍLOVÉ ROZMEZÍ — 18. 9. 2026
# ═════════════════════════════════════════════════════════════════════════════
# 3,9–10,0 mmol/L dle ADA/ATTD (Battelino 2019, cíl ≥ 70 % času v pásmu).
#
# ⛔ NENÍ to „výchozí hodnota, když chybí profil" — na to je fallback ve
# `cgm_window_stats.resolve_targets`. Tohle je **druhé, záměrně neměnné
# měřítko**, které v reportu existuje VEDLE cíle pacienta, protože:
#   1. je to jediné číslo srovnatelné s literaturou a s jinými CGM systémy,
#   2. je to jediné číslo srovnatelné s VLASTNÍ historií pacienta (cíl si
#      může kdykoli přenastavit — měřítko se tím nesmí pohnout),
#   3. krmí GlucoBite Wellness Score (viz `_calc_gbite_wellness`).
#
# ⚠️ Číselně se shoduje s výchozími parametry
# `glucose_stats.glucose_band_percentages` i s `cgm_window_stats.DEFAULT_TIR_*`
# — a shodovat se MUSÍ. Konstanty tu jsou proto, aby šlo v kódu poznat
# „tady je to vědomě mezinárodní" od „tady jsme jen zapomněli předat prahy";
# přesně to rozlišení chybělo u nálezů 18. 9. 2026 (víkendová sekce, 12měsíční
# trend, Wellness Score).
STD_TIR_LOW = 3.9
STD_TIR_HIGH = 10.0

# 2026-08-04: vyvojove debug logy reportu (MEAL_DEBUG, EATING_WINDOW_DEBUG).
# Do 8/2026 se logovaly natvrdo na urovni WARNING pri KAZDEM renderu — vcetne
# seznamu 90 hodnot a casu jidel, tzn. PHI-blizky obsah v provoznim logu, ktery
# navic zaplavil docker log a schoval skutecna varovani. Nyni jsou vypnute a
# zapinaji se jen vedome pres env REPORT_DEBUG_LOGS=1 (a i pak jdou na DEBUG).
_REPORT_DEBUG_LOGS = (
    os.getenv("REPORT_DEBUG_LOGS", "0").strip().lower() not in {"", "0", "false", "no", "off"}
)

# AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): CGM metriky (TIR/TBR/TAR, GMI, CV,
# AGP, CONGA, MODD, heatmapa...) se pocitaji JEN ze senzorovych cteni.
# Manualni glukometr (source='manual') a kalibracni hodnoty (is_calibration)
# nejsou kontinualni → zkresluji CV/GMI/TIR i percentily AGP.
# Oba sloupce jsou NOT NULL (source: libre_api|libre2|libre3|dexcom_g7|mock|
# libre_ble|manual; is_calibration default false), takze filtr je bezpecny:
# u pacientu bez manualnich/kalibracnich zaznamu nevyfiltruje nic a vysledky
# zustavaji beze zmeny. ZMENA K OVERENI na realnych datech s manualnimi zaznamy.
# Pozn.: zamerne NEpouzito u zobrazeni dennich krivek (surova data), CSV
# exportu a u vyhodnoceni korekci (tam je manualni glykemie validni hodnota).
#
# CGM GUARD 2026-08-26: filtr nove obsahuje i `quality_flag` (viz
# cgm_quality_clause) — hodnoty, o kterych appka pri ingestu sama zjistila, ze
# jsou neduveryhodne (senzor mimo telo, warm-up, zamrzla rada), se nepocitaji
# do TIR/GMI/CV/prumeru/hypo. Do 8/2026 je report pro LEKARKU pocital, zatimco
# obrazovka Statistiky uz je vylucovala → dve ruzne pravdy nad stejnymi daty.
import contextvars

# 2026-07 (Dexcom = druhy CGM zdroj vedle Libre): kdyz v okne bezi Libre I
# Dexcom, stejne stats dotazy by pres OBA zdroje ZDVOJILY body (TIR/GMI/CV/
# AGP...). Proto je filtr dynamicky: kazdy builder na svem zacatku zavola
# _resolve_cgm_sources(...) a nastavi _cgm_primary_var + _cgm_segments_var.
# Mock/manual/kalibrace/soft-delete nejsou nikdy klinickym zdrojem reportu.
# Diky __iter__ funguje `*CGM_SENSOR_ONLY` beze zmeny na ~13 mistech a filtr se
# vyhodnoti az pri STAVBE dotazu (synchronne, po set() v danem builderu).
#
# GB-CGM-PRIMARY (2026-07-31, P1) — SEGMENTOVY vyber misto "jeden zdroj na cele
# obdobi": puvodne vyhral JEDINY zdroj s nejlepsi normalizovanou coverage za cele
# okno a vsechna cteni ostatnich zdroju z reportu VYPADLA. Po prechodu Libre ->
# Dexcom (napr. 76 dni Libre + 14 dni Dexcom v 90dennim okne) tak report tise
# zahodil poslednich 14 dni ve VSECH CGM metrikach (TIR/GMI/CV/AGP/denni profily/
# vzorce) a jen hlasil nizsi coverage. Nyni se okno rozseka na SEGMENTY s prave
# jednim vlastnikem; filtr vraci OR pres segmenty -> zadny bod se neztrati a
# v kazdem okamziku vlastni data prave jeden zdroj -> body se nikdy nezdvoji.
#
# GB-CGM-PRIMARY v2 (2026-07-31) — hranice na SKUTECNEM case prepnuti, ne na
# pulnoci. v1 sekala okno na LOKALNI DNY a cely den pridelila jednomu vlastnikovi.
# Jenze senzor se nemeni o pulnoci: kdyz uzivatel vymeni Libre za Dexcom ve 14:00,
# ma ten den data OBA zdroje — v1 zahodila pulku realnych dat a vyrobila umelou
# ~14h diru (zkreslena coverage + AGP; lekarka vidi neexistujici vypadek senzoru).
# v2 pracuje s AKTIVNIMI INTERVALY zdroju (souvisle useky, kde zdroj realne
# dodava data — viz _cgm_active_intervals) a rozlisuje dva rezimy:
#   (A) PREDANI (handover): v danem useku dodava data jen JEDEN zdroj -> vlastni
#       ho okamzite, BEZ hystereze. Hranice segmentu tak lezi na skutecnem case
#       prepnuti (konec streamu stareho / prvni cteni noveho zdroje), ne o pulnoci,
#       a NEZTRATI se ani jeden bod.
#   (B) SOUBEH (overlap): v useku dodavaji data OBA zdroje (uzivatel cilene nosi
#       dva senzory) -> vitezi lepsi dle _cgm_source_quality + hystereze. Body
#       porazeneho se pro ten usek zahazuji ZAMERNE, jinak by se okamziky pocitaly
#       2x (nafouknuty TIR/GMI/CV).
# Mrtva zona (nedodava nikdo) patri dosavadnimu vlastnikovi -> segmenty na sebe
# vzdy navazuji (segment[i].end == segment[i+1].start), takze NIKDY nevznikne
# usek, ktery nevlastni nikdo.
_cgm_primary_var: contextvars.ContextVar = contextvars.ContextVar(
    "cgm_primary_source", default=None
)

# GB-CGM-PRIMARY: seznam _CgmSegment (viz nize) pro tento build reportu.
# None / prazdny seznam => chovani BEZE ZMENY vuci stavu pred opravou
# (fallback na _cgm_primary_var, resp. na notin_(manual, mock)).
_cgm_segments_var: contextvars.ContextVar = contextvars.ContextVar(
    "cgm_segments", default=None
)

# Kolik procent lepsi musi byt vyzyvatel, aby prevzal den od dosavadniho
# vlastnika. Bez hystereze by se pri SOUBEZNEM behu dvou senzoru vlastnictvi
# mohlo prehazovat den po dni (desitky segmentu = zbytecne obri OR v SQL).
# Vysledek zustava korektni i bez hystereze — jde jen o stabilitu segmentu.
_CGM_SEGMENT_HYSTERESIS = 0.25

# Fail-safe strop: kdyby segmentace i tak vygenerovala nesmyslne mnoho useku,
# nejdriv se pohlcuji NEJKRATSI vnitrni useky (viz _build_cgm_segments) a teprve
# pri uplnem selhani se pada na puvodni chovani (jeden primary zdroj) — NIKDY na
# "zadny filtr" (ten by body ZDVOJIL — to je klinicky horsi nez chybejici usek).
_CGM_MAX_SEGMENTS = 24

# GB-CGM-PRIMARY v2: kdy povazujeme zdroj za "prestal dodavat data". Aktivni
# interval zdroje se preruší az pri mezere VYRAZNE delsi nez jeho kadence
# (Libre ~1 min, Dexcom ~5 min; kadence se odvozuje z dat pres
# _cgm_expected_per_day). Bezny sum ani ztrata par ctení zdroj "neukonci" —
# skutecny vypadek senzoru (hodiny bez dat) se tak NEinterpretuje jako prepnuti.
_CGM_ACTIVE_GAP_FACTOR = 6
_CGM_ACTIVE_GAP_MIN = timedelta(minutes=30)

# Minimalni delka kandidatniho useku pri arbitrazi. Hranice aktivnich intervalu,
# ktere lezi bliz nez tohle, se slucuji — jinak by vznikaly mikrouseky, kde je
# odhad kvality cisty sum (a s nim prehazovani vlastnictvi sem a tam).
# 30 min zaroven odpovida prahu, kdy uz zdroj povazujeme za nedodavajici.
_CGM_MIN_SLICE = timedelta(minutes=30)

# P-04 (2026-07): per-user TIMEZONE reportu. Cely soubor historicky pocital v
# Europe/Prague (REPORT_TZ) — natvrdo v to_local() i v SQL
# func.timezone('Europe/Prague', ...). Aby report/AGP/CSV fungovaly i pro
# uzivatele v jine zone, nese se AKTUALNI zona buildu v contextvaru (stejny
# vzor jako _cgm_primary_var vyse): kazdy entrypoint (build_report_data,
# get_agp_data[_internal], CSV exporty) ji na zacatku nastavi z profilu
# uzivatele (user_profiles.timezone; NULL/nevalidni → safe_zoneinfo fallback
# Europe/Prague). Default contextvaru = REPORT_TZ → kdyz zadny entrypoint nic
# nenastavi (testy, prime volani helperu), chovani je BEZE ZMENY (Prague).
# DST-safe: vzdy ZoneInfo, nikdy fixni offset. Kazdy request/task ma vlastni
# context → zadny prusak zony mezi uzivateli.
_report_tz_var: contextvars.ContextVar = contextvars.ContextVar(
    "report_tz", default=REPORT_TZ
)
_report_locale_var: contextvars.ContextVar = contextvars.ContextVar(
    "report_locale", default="cs"
)


def _tr(key: str, **values) -> str:
    """Translate report-data text in this async build context (P-05)."""
    return translator(_report_locale_var.get())(key, **values)


def _fmt_units(value: float, *, locale: str) -> str:
    """6.0 → „6“, 4.5 → „4,5“ (cs) / „4.5“ (en). Jen zobrazení."""
    text = f"{round(float(value), 1):.1f}".rstrip("0").rstrip(".")
    if text == "-0":
        text = "0"
    return text.replace(".", ",") if locale.lower().startswith("cs") else text


def _mmol_d85(value: float) -> str:
    """⭐ D8-5 (6. 10. 2026): „3,9" / „10,0" (cs) · „3.9" / „10.0" (en) — číslo
    z konstanty do textu karty (mimo český řetězec katalogu). Jen zobrazení."""
    text = f"{float(value):.1f}"
    loc = (_report_locale_var.get() or "cs").lower()
    return text.replace(".", ",") if loc.startswith("cs") else text


def _fmt_units_delta(delta: float, *, locale: str) -> str:
    """+2 / −0,5 / ±0 — znaménko vždy vidět (report pro lékaře)."""
    d = round(float(delta), 1)
    if d == 0:
        return "±0"
    sign = "+" if d > 0 else "−"
    return sign + _fmt_units(abs(d), locale=locale)


#: Kolik posledních „přijato X, podáno Y“ řádků nese report (nejnovější první).
BOLUS_OBSERVED_ITEMS_MAX = 20


def _bolus_observed_summary(rows, *, locale: str | None = None) -> dict:
    """M18 / Q9 B (2026-09-25): „přijato 6 U, podáno 8 U (+2 U)“.

    ``rows`` = řádky ``bolus_suggestions`` (stačí ``actual_dose``,
    ``observed_dose``, ``created_at``). Počítá se JEN z návrhů, které byly
    přijaté (``actual_dose``) A mají pozorování (``observed_dose``).
    ⭐ ``observed_dose`` NULL = NEVÍME ⇒ ⛔ nepočítá se jako 0 ani jako shoda,
    jen se sečte do ``observed_missing_count`` (nic nezmizí potichu).
    Delta = podáno − přijato. ⛔ ``avg_override`` (přijato − navrženo) se tím
    nemění — jsou to dvě různá tvrzení.
    """
    loc = locale or _report_locale_var.get() or "cs"
    tr = translator(loc)
    accepted = [b for b in rows if getattr(b, "actual_dose", None) is not None]
    observed = [b for b in accepted if getattr(b, "observed_dose", None) is not None]
    deltas = [round(float(b.observed_dose) - float(b.actual_dose), 1) for b in observed]
    newest = sorted(
        observed,
        key=lambda b: (b.created_at is not None, b.created_at),
        reverse=True,
    )[:BOLUS_OBSERVED_ITEMS_MAX]
    items = []
    for b in newest:
        delta = round(float(b.observed_dose) - float(b.actual_dose), 1)
        items.append({
            "created_at": b.created_at.isoformat() if b.created_at else None,
            "accepted": float(b.actual_dose),
            "observed": float(b.observed_dose),
            "delta": delta,
            "text": tr(
                "report.bolus_observed_line",
                accepted=_fmt_units(b.actual_dose, locale=loc),
                observed=_fmt_units(b.observed_dose, locale=loc),
                delta=_fmt_units_delta(delta, locale=loc),
            ),
        })
    return {
        "observed_count": len(observed),
        "observed_missing_count": len(accepted) - len(observed),
        "observed_differs_count": sum(1 for d in deltas if d != 0),
        "avg_observed_delta": (
            round(pystats.mean(deltas), 1) if deltas else None
        ),
        "observed_items": items,
    }


def _report_tz() -> ZoneInfo:
    """P-04: aktualni timezone tohoto report buildu (per-user; default Prague)."""
    return _report_tz_var.get()


def _report_tz_sql() -> str:
    """P-04: IANA nazev aktualni report zony pro SQL func.timezone(<nazev>, ts).
    Pro default vraci 'Europe/Prague' → SQL identicke s puvodnim literalem."""
    return _report_tz_var.get().key


def _local_today_report() -> date:
    """TZ-PACIENT (2026-09-22): DNESNI KALENDARNI DEN PACIENTA.

    ⭐ JEDINE misto v tomhle modulu, ktere rika "dneska je". Vsechno, co pocita
    vek pacienta, roky s DM1 nebo dny od posledniho odberu, si dnesek bere
    odsud — ⛔ ne pres `date.today()`.

    PROC: `date.today()` bere zonu PROCESU. Kontejner bezi v UTC, takze mezi
    pulnoci a 02:00 praskeho casu vracel VCEREJSI datum. Vek pacienta pak mohl
    v reportu klesnout o rok a "dny od odberu" sedet o jedna vedle zbytku
    dokumentu (nalez AUD8-037).

    ⚠️ NEMENI zadnou glykemickou metriku: TIR, pocty mereni ani hranice obdobi
    se pocitaji z `_report_tz()` uz drive a tahle funkce do nich nevstupuje.

    Fail-safe: contextvar ma default REPORT_TZ (Europe/Prague), takze primo
    volany helper i test bez nastaveneho buildu se chovaji jako dosud."""
    return datetime.now(_report_tz()).date()


class _CgmSegment(NamedTuple):
    """Casovy usek, ve kterem data reportu vlastni prave JEDEN CGM zdroj.

    start/end jsou tz-aware instanty SKUTECNEHO prepnuti zdroje odvozene z dat
    (v1 je pokladala na lokalni pulnoc — viz komentar GB-CGM-PRIMARY v2 vyse);
    interval je HALF-OPEN [start, end) — stejna konvence jako zbytek reportu
    (viz "D2: half-open" u period_from/period_to).

    Segmenty jdou za sebou BEZ MEZERY: segment[i].end == segment[i+1].start.

    start=None / end=None znamena NEOMEZENO. Prvni segment ma vzdy start=None a
    posledni end=None zamerne: nekolik konzumentu CGM_SENSOR_ONLY sahá MIMO
    reportove okno (get_historical_trend = 12 mesicu zpet, _compute_prev_period_diff
    = predchozi obdobi, AGP endpointy = days+1). Kdyby byly krajni segmenty
    orezane na okno, tyhle dotazy by vratily NULA radku. Neomezene kraje =
    hranice segmentu jsou pouze BODY PREPNUTI zdroje, mimo okno plati nejblizsi
    znamy vlastnik. Pri jedinem zdroji je tak filtr bit-identicky s puvodnim
    `source == primary`.

    GB-CGM-COVERAGE (2026-08): `expected_per_day` = kadence VLASTNIKA segmentu
    (ctení/den) odvozena z jeho dat v celem okne — viz _cgm_expected_per_day.
    Nese se v segmentu, aby vypocet pokryti nemusel kadenci hadat z promichaneho
    proudu vic zdroju (to byl root cause podhodnoceneho pokryti). None = neznama
    (starsi/rucne sestavene segmenty) → pokryti spadne na puvodni odhad z dat.
    """

    start: Optional[datetime]
    end: Optional[datetime]
    source: str
    points: int
    expected_per_day: Optional[int] = None


def _cgm_segment_clause(segments):
    """OR pres segmenty: or_(and_(ts >= s, ts < e, source == src), ...)."""
    clauses = []
    for seg in segments:
        conds = [GlucoseReading.source == seg.source]
        if seg.start is not None:
            conds.append(GlucoseReading.timestamp >= seg.start)
        if seg.end is not None:
            conds.append(GlucoseReading.timestamp < seg.end)  # D2: half-open
        clauses.append(and_(*conds))
    return or_(*clauses)


def _cgm_source_predicate():
    """Zdrojovy predikat CGM_SENSOR_ONLY (segmenty > primary > non-manual/mock)."""
    segments = _cgm_segments_var.get()
    primary = _cgm_primary_var.get()
    if segments:
        try:
            if len(segments) == 1:
                # Jediny zdroj / jediny usek → doslova puvodni predikat.
                return GlucoseReading.source == segments[0].source
            return _cgm_segment_clause(segments)
        except Exception:
            # FAIL-SAFE: pad na PUVODNI chovani (jeden primary), NIKDY na
            # "zadny filtr" — ten by pri dvou senzorech zdvojil body.
            logger.exception(
                "cgm_segments: stavba OR filtru selhala — fallback na primary")
    if primary:
        return GlucoseReading.source == primary
    return GlucoseReading.source.notin_(("manual", "mock"))


def cgm_quality_clause():
    """CGM GUARD 2026-08: JEDINE misto, kde report rika „tuhle hodnotu pust do
    VYPOCTU".

    Deleguje na ``services.cgm_ingest_guard.stats_exclusion_clause`` — tzn.
    DOSLOVA stejnou podminku, jakou uz pouziva ``routers/statistics.py``
    (/statistics/cgm-stats, /statistics/daily-tir). Diky tomu nemuze report a
    obrazovka Statistiky ukazat dve ruzna cisla nad stejnymi daty.

    Co se vylucuje: hodnoty, o kterych appka pri ingestu sama zjistila, ze jsou
    neduveryhodne (senzor mimo telo / po expiraci / warm-up / zamrzla rada) —
    viz ``cgm_ingest_guard.STATS_EXCLUDED_FLAGS``. Historie (``quality_flag IS
    NULL``) i slabsi priznak ``trend_unreliable`` PROJDOU.

    ⛔ Hypoglykemie se timhle NIKDY neztrati: guard hodnoty <= 4,0 mmol/L vubec
    neoznacuje (``HYPO_FAIL_OPEN_MMOL``), takze zadny filtr postaveny na
    ``quality_flag`` je nemuze vyhodit.

    ⚠️ NEKOPIROVAT tuhle podminku do dotazu rucne. Bud pouzij
    ``*CGM_SENSOR_ONLY`` (obsahuje ji), nebo zavolej tuhle funkci.
    """
    return cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag)


def cgm_reading_is_suspect(quality_flag) -> bool:
    """Python protejsek :func:`cgm_quality_clause` (pro rozhodovani nad JIZ
    nactenymi radky). Stejna mnozina priznaku → stejne rozhodnuti jako SQL."""
    return quality_flag in cgm_guard.STATS_EXCLUDED_FLAGS


class _CgmSensorOnly:
    """Iterovatelny dynamicky filtr senzorovych CGM cteni (viz komentar vyse).

    ``include_quality=False`` = varianta BEZ filtru kvality; slouzi VYHRADNE
    k vykreslovani krivky (viz :data:`CGM_SENSOR_WITH_SUSPECT`), kde chceme
    podezrely usek videt jako MEZERU, ne ho tise zahodit. Do zadneho vypoctu
    (TIR/GMI/prumer/hypo) tahle varianta nepatri.
    """

    def __init__(self, *, include_quality: bool = True):
        self._include_quality = include_quality

    def __iter__(self):
        # Vyhodnoceni AZ ZDE (pri stavbe dotazu) je zamer — viz komentar vyse.
        yield _cgm_source_predicate()
        yield GlucoseReading.is_calibration == False  # noqa: E712
        yield GlucoseReading.is_deleted == False  # noqa: E712
        if self._include_quality:
            # CGM GUARD 2026-08: jeden radek tady = quality_flag se propise do
            # VSECH ~13 reportovych dotazu naraz (TIR/GMI/CV/AGP/denni/mesicni/
            # srovnani period/wellness). Viz cgm_quality_clause().
            yield cgm_quality_clause()


CGM_SENSOR_ONLY = _CgmSensorOnly()
#: Stejny filtr BEZ vyloucení podezrelych hodnot — jen pro krivku (mezera misto
#: zahozeni). NIKDY nepouzivat pro vypocet metrik.
CGM_SENSOR_WITH_SUSPECT = _CgmSensorOnly(include_quality=False)


# ─── GB-CGM-COVERAGE (2026-08): kadence Z DAT, pokryti PER SEGMENT ──────────
#
# PROBLEM: _cgm_expected_per_day umelo klasifikovalo kadenci na dve moznosti
# (1440 = "1min", jinak 288 = "5min") a _calculate_cgm_coverage tuhle JEDNU
# kadenci aplikovalo na CELE obdobi ze SLOUCENEHO proudu vsech zdroju. Po
# prechodu Libre (~1/min) → Dexcom (~1/5 min) prevazil v medianu hustsi Libre →
# i pro dny s Dexcomem se cekalo 1440 ctení/den, takze DOKONALE pokryti dalo
# 288/1440 = 20 %. Report tak hlasil 69 % (90 dni) / 39 % (60 dni) misto ~100 %.
#
# RESENI: expected = Σ (delka useku ve dnech × kadence TOHO useku); usek =
# segment vlastnictvi zdroje (viz _CgmSegment) orezany na pocitane okno.
#
# UNIVERZALNOST (pozadavek majitele): nikde neni ciselnik zdroju ani seznam
# povolenych kadenci. Kadence = 86400 / median odstupu ctení daneho zdroje, tzn.
# treti/ctvrty poskytovatel (5 min, 15 min, 30 s, cokoliv v rozsahu nize) se
# odvodi SAM, bez zasahu do kodu.
#
# ZAOKROUHLOVANI (rozhodnuto vedome): kadence je SPOJITA (86400/median), NE
# snapovana na ciselnik "znamych" kadenci. Snapovani na nejblizsi znamou hodnotu
# by u zdroje mimo ciselnik (napr. 4 min → "5 min") SNIZILO jmenovatele a tim
# NAFOUKLO pokryti — a nadhodnocene pokryti je klinicky horsi nez podhodnocene
# (lekarka by verila datum, ktera nejsou). Spojity odhad se naopak sam
# normalizuje: expected vychazi z realne pozorovane hustoty daneho zdroje.
# Jediny "snap" je kosmeticky proti jitteru: odchylka do 5 % od CELE MINUTY se
# srovna na celou minutu (61 s → 60 s → 1440/den misto 1416/den), takze bezne
# zdroje maji v reportu hezka cisla (1440 / 288 / 96) a chyba je shora omezena
# 5 % (a jde stejne casto na obe strany).
_CGM_CADENCE_FAST_CAP_S = 15 * 60      # 1. pruchod: puvodni okno (1min/5min zdroje)
_CGM_CADENCE_SLOW_CAP_S = 60 * 60      # 2. pruchod: pomalejsi zdroje (15/30 min)
_CGM_CADENCE_MIN_SECONDS = 30.0        # 2880/den — hustsi uz nepovazujeme za realne
_CGM_CADENCE_MAX_SECONDS = 30 * 60.0   # 48/den — ridsi uz neni kontinualni monitor
_CGM_CADENCE_SNAP_TOLERANCE = 0.05     # jitter → snap na celou minutu (viz vyse)
# Kolik odstupu musi mit USEK, aby se jeho vlastni odhad kadence bral vazne.
# Min pod tim = odhad je sum (par bodu v jinak prazdnem dni) → pouzije se
# kadence zdroje z celeho okna.
_CGM_COVERAGE_MIN_INTERVALS = 12
# Kdyz kadenci nelze urcit vubec (0/1 bod, jen obri mezery): 288/den = puvodni
# default funkce → chovani beze zmeny vuci stavu pred touto opravou.
_CGM_COVERAGE_DEFAULT_PER_DAY = 288


def _cgm_per_day_from_interval(interval_s: float) -> int:
    """Odstup dvou ctení [s] → kadence [ctení/den] (spojite, viz komentar vyse)."""
    if not interval_s or interval_s <= 0:
        return _CGM_COVERAGE_DEFAULT_PER_DAY
    minutes = round(interval_s / 60.0)
    if minutes >= 1 and abs(interval_s - minutes * 60.0) <= _CGM_CADENCE_SNAP_TOLERANCE * interval_s:
        interval_s = minutes * 60.0  # jen kosmeticky srovnani jitteru
    interval_s = min(max(interval_s, _CGM_CADENCE_MIN_SECONDS), _CGM_CADENCE_MAX_SECONDS)
    return max(1, int(round(86400.0 / interval_s)))


def _cgm_median_interval_seconds(timestamps, *, min_intervals: int = 1):
    """Robustni median odstupu sousednich ctení. None = nedostatek podkladu.

    Dva pruchody: nejdriv okno do _CGM_CADENCE_FAST_CAP_S (== puvodni chovani pro
    1min/5min zdroje), a teprve kdyz v nem neni dost odstupu, sirsi okno do
    _CGM_CADENCE_SLOW_CAP_S (pomalejsi poskytovatel). Median (ne prumer) ignoruje
    vypadky senzoru i par zpozdenych/duplicitnich paketu.
    """
    ordered = sorted(ts for ts in timestamps if ts is not None)
    if len(ordered) < 2:
        return None
    deltas = [d for d in ((right - left).total_seconds()
                          for left, right in zip(ordered, ordered[1:])) if d > 0]
    if not deltas:
        return None
    need = max(1, int(min_intervals))
    for cap in (_CGM_CADENCE_FAST_CAP_S, _CGM_CADENCE_SLOW_CAP_S):
        pool = [d for d in deltas if d <= cap]
        if len(pool) >= need:
            return pystats.median(pool)
    return None


def _cgm_cadence_per_day(timestamps, *, min_intervals: int = 1):
    """Kadence [ctení/den] odvozena Z DAT; None kdyz je podkladu malo."""
    median_s = _cgm_median_interval_seconds(timestamps, min_intervals=min_intervals)
    return None if median_s is None else _cgm_per_day_from_interval(median_s)


def _cgm_expected_per_day(timestamps) -> int:
    """Kadence CGM (ctení/den) odvozena z dat; 288 kdyz ji nelze urcit.

    UNIVERZALNI (drive vracelo jen 1440/288): 60 s → 1440, 300 s → 288 (stejne
    jako driv), 900 s → 96, 1800 s → 48 — bez jmen zdroju a bez ciselniku.
    """
    return (_cgm_cadence_per_day(timestamps, min_intervals=1)
            or _CGM_COVERAGE_DEFAULT_PER_DAY)


def _cgm_coverage_pieces(ordered_ts: list, window, segments) -> list:
    """Rozdel pocitane okno na useky s jednou kadenci: [(podil, kadence, pozorovano)].

    `podil` = jaka cast okna na usek pripada (Σ == 1.0). Delka okna se zamerne
    prepocitava na `period_days` volajiciho (viz _calculate_cgm_coverage), aby se
    nezmenila semantika jmenovatele u volajicich, kterym okno a period_days
    nesedi presne (mesicni trend: [1. 00:00, posledni 23:59:59] vs. pocet dni).

    Kadence useku = max(kadence zdroje z celeho okna, odhad z dat useku), tedy
    vzdy ta HUSTSI z obou. Zamerne: odhad z useku smi jmenovatele jen ZVYSIT
    (= pokryti snizit), nikdy snizit. Kdyby zdroj v nejakem useku tise zredil
    proud (napr. Libre spadne z 1/min na 1/15 min), spojity odhad by z toho udelal
    "plne pokryti"; takhle se to projevi jako NIZSI pokryti — podhodnoceni je
    bezpecnejsi nez nadhodnoceni. Naopak kdyz je kadence zdroje MIMO reportove
    okno vyssi (historicky trend 12 mesicu zpet), odhad z useku ji zvedne a
    pokryti se nenafoukne.
    """
    if segments is None:
        segments = _cgm_segments_var.get()
    spans = []  # [(start, end, segment|None)]
    if window and segments:
        w_from, w_to = window
        if w_from is not None and w_to is not None and w_to > w_from:
            for seg in segments:
                _s = w_from if seg.start is None else max(seg.start, w_from)
                _e = w_to if seg.end is None else min(seg.end, w_to)
                if _e > _s:
                    spans.append((_s, _e, seg))
    total_s = sum((e - s).total_seconds() for s, e, _seg in spans)
    if not spans or total_s <= 0:
        # Bez okna/segmentu (nebo jediny usek) → jeden usek = cele obdobi;
        # kadence z dodanych timestampu = PUVODNI chovani funkce.
        only_seg = segments[0] if segments and len(segments) == 1 else None
        return [(1.0, _cgm_piece_cadence(ordered_ts, ordered_ts, only_seg),
                 len(ordered_ts))]

    pieces = []
    last = len(spans) - 1
    for idx, (_s, _e, seg) in enumerate(spans):
        # Krajni useky sahaji "do nekonecna": body mimo okno (mesicni trend,
        # predchozi obdobi) tak nezmizi z citatele → Σ pozorovanych == len(ts).
        lo = 0 if idx == 0 else bisect.bisect_left(ordered_ts, _s)
        hi = len(ordered_ts) if idx == last else bisect.bisect_left(ordered_ts, _e)
        piece_ts = ordered_ts[lo:hi]
        pieces.append(((_e - _s).total_seconds() / total_s,
                       _cgm_piece_cadence(piece_ts, ordered_ts, seg),
                       len(piece_ts)))
    return pieces


def _cgm_piece_cadence(piece_ts: list, all_ts: list, seg) -> int:
    """Kadence jednoho useku: hustsi z (kadence zdroje, odhad z dat useku)."""
    base = getattr(seg, "expected_per_day", None) if seg is not None else None
    if base is None:
        # Zadny segment (nebo bez ulozene kadence) → puvodni odhad z dat.
        base = _cgm_cadence_per_day(all_ts or piece_ts, min_intervals=1)
    refined = _cgm_cadence_per_day(piece_ts, min_intervals=_CGM_COVERAGE_MIN_INTERVALS)
    candidates = [c for c in (base, refined) if c]
    return max(candidates) if candidates else _CGM_COVERAGE_DEFAULT_PER_DAY


def _calculate_cgm_coverage(timestamps, period_days: float, *,
                            window=None, segments=None) -> dict:
    """Single coverage SSOT: observed / Σ(delka useku × kadence toho useku).

    `window` = (od, do) pocitaneho obdobi (aware). Kdyz se preda, pokryti se
    pocita PER SEGMENT vlastnictvi CGM zdroje, kazdy segment svou vlastni
    kadenci — jinak by 90denni okno "Libre 40 dni + Dexcom 20 dni" melo
    jednotny jmenovatel 1440/den a dny s Dexcomem by i pri dokonalem pokryti
    vysly na 20 % (root cause). Bez `window` (a bez segmentu) je vysledek
    IDENTICKY s puvodni funkci.

    `expected_per_day` ve vystupu = CASOVE VAZENA kadence obdobi (= expected /
    dny), aby platilo expected == dny × expected_per_day. Pri jedine kadenci je
    to presne puvodni cislo (1440 / 288).

    Vysledne pokryti je CASOVE vazeny prumer pokryti jednotlivych useku, ne
    podil poctu bodu. Rozdil je podstatny: kdyby se scitaly BODY, vazil by usek
    s 1min zdrojem 5x vic nez stejne dlouhy usek s 5min zdrojem (chybejici den
    Libre by "stal" petkrat vic nez chybejici den Dexcomu) — cislo v reportu ma
    ale rikat "jakou CAST obdobi mame data". Pri jedine kadenci vychazi obe
    varianty identicky (= puvodni vzorec).

    ⭐ B21.2 (2. 10. 2026, M-117): ``coverage_pct`` = ČAS, který čtení
    zastupují (součet vah ``gs.vahy_casem`` — ±7,5 min k sousedům, oříznuto
    na okno) ÷ čas období. Dřív = počet čtení ÷ očekávaný počet podle
    (hustší) kadence úseku ⇒ noc jen z 15min historie Libre vedle minutového
    dne vyšla na 6,7 %, přestože data pokrývají celou noc. ⭐ Nic nemizí
    potichu: ``sparse_pct`` = kolik % času období pokrývají jen ŘÍDKÁ data
    (čtení po 10 a více min) — report to píše jako „z toho {X} % času jen
    z řídkých dat". Kadence (``expected_per_day``, ``expected_readings``,
    ``cadences``) zůstávají jako informace o zdroji.
    """
    ordered = sorted(ts for ts in timestamps if ts is not None)
    observed = len(ordered)
    days = max(0.0, float(period_days))
    pieces = _cgm_coverage_pieces(ordered, window, segments)
    expected = 0.0
    for frac, cadence, obs in pieces:
        expected += days * frac * cadence
    expected_per_day = expected / days if days > 0 else 0.0
    # B21.2: pokrytí ČASEM. Jmenovatel = délka okna (je-li), jinak dny × 24 h.
    if window and window[0] is not None and window[1] is not None and window[1] > window[0]:
        _period_min = (window[1] - window[0]).total_seconds() / 60.0
        _pokryto, _ridke = gs.pokryti_casem(ordered, okno=window)
    else:
        _period_min = days * 1440.0
        _pokryto, _ridke = gs.pokryti_casem(ordered)
    covered_fraction = min(1.0, _pokryto / _period_min) if _period_min > 0 else 0.0
    sparse_fraction = min(covered_fraction, _ridke / _period_min) if _period_min > 0 else 0.0
    missing_hours = max(0.0, 1.0 - covered_fraction) * days * 24 if expected else 0.0
    return {
        "expected_per_day": int(round(expected_per_day)) if expected_per_day else (
            _cgm_expected_per_day(ordered)),
        "expected_readings": round(expected),
        "coverage_pct": round(min(100.0, covered_fraction * 100), 1) if expected else 0.0,
        "missing_hours": round(missing_hours, 1),
        "missing_days": round(missing_hours / 24, 2),
        # Transparentnost (viz _cgm_segments_payload): z kolika ruznych kadenci
        # je jmenovatel slozeny. 1 = jednotna kadence (puvodni pripad).
        "cadences": sorted({c for _f, c, _o in pieces}),
        "observed": observed,
        # ⭐ B21.2: % času období pokryté jen řídkými daty (čtení po ≥ 10 min).
        "sparse_pct": round(sparse_fraction * 100, 1) if expected else 0.0,
    }


#: ⭐ B21.2 (2. 10. 2026, M-117): „den s daty" = den pokrytý CGM aspoň ze 70 %
#: ČASU (dřív stačilo 1 čtení). Mezinárodní doporučení [L4-03]: aspoň 14 dní
#: s ≥ 70 % dat; při 80–100 % dat stačí 10 dní.
DEN_S_DATY_MIN_POKRYTI_PCT = 70.0


def _dny_s_daty(timestamps, period_from: datetime, period_to: datetime) -> int:
    """⭐ B21.2: počet lokálních dnů období ``[period_from, period_to)``, které
    CGM pokrývá aspoň ze ``DEN_S_DATY_MIN_POKRYTI_PCT`` (70 %) času.

    Pokrytí dne = ``gs.pokryti_casem`` (váhy ±7,5 min, oříznuté na den) ÷
    délka dne (DST den má 23 / 25 h). Den = půlnoc–půlnoc v zóně reportu.
    """
    ts = sorted(t for t in timestamps if t is not None)
    if period_from is None or period_to is None or period_to <= period_from:
        return 0
    cur = to_local(period_from).replace(hour=0, minute=0, second=0, microsecond=0)
    n = 0
    while cur.astimezone(timezone.utc) < period_to:
        nxt = cur + timedelta(days=1)  # wall-clock ⇒ další lokální půlnoc
        a = max(cur.astimezone(timezone.utc), period_from)
        b = min(nxt.astimezone(timezone.utc), period_to)
        den_min = (nxt.astimezone(timezone.utc)
                   - cur.astimezone(timezone.utc)).total_seconds() / 60.0
        lo = bisect.bisect_left(ts, a)
        hi = bisect.bisect_left(ts, b)
        pokryto, _ridke = gs.pokryti_casem(ts[lo:hi], okno=(a, b))
        if den_min > 0 and pokryto / den_min * 100.0 >= DEN_S_DATY_MIN_POKRYTI_PCT:
            n += 1
        cur = nxt
    return n


def _cgm_source_quality(source: str, timestamps, span_days: float,
                        expected_per_day: int | None = None) -> tuple:
    """SSOT kvality jednoho CGM zdroje na danem useku — klic pro max()/sort().

    GB-CGM-PRIMARY: vytazeno z _resolve_cgm_primary, aby CELOOBDOBOVA arbitraz
    i DENNI arbitraz (segmentace) pouzivaly IDENTICKOU metriku a tie-breakery
    (drive to bylo inline jen v _resolve_cgm_primary).

    Poradi klicu (vetsi = lepsi):
      1. coverage_score  = pozorovano / (kadence * dny)  → intervalove
         normalizovano, aby 1min Libre neporazilo 5min Dexcom jen poctem bodu,
      2. -missing_hours  = mene chybejicich hodin,
      3. pocet bodu,
      4. nejcerstvejsi bod  → az POSLEDNI tie-breaker, aby jediny novy bod
         neodfiltroval kompletni stream,
      5. jmeno zdroje     → deterministicky rozstrel (stabilni segmentace).

    `expected_per_day`: kadence zdroje. Pri segmentaci se predava kadence
    spocitana z CELEHO obdobi (robustnejsi nez z jednoho dne, kde muze byt
    hrstka bodu); pri neuvedeni se detekuje z `timestamps` — presne jako driv.
    """
    if expected_per_day is None:
        expected_per_day = _cgm_expected_per_day(timestamps)
    observed = len(timestamps)
    expected = expected_per_day * max(0.0, float(span_days))
    coverage_score = observed / expected if expected else 0.0
    missing_hours = (max(0.0, expected - observed) / expected_per_day * 24
                     if expected_per_day else 0.0)
    return (coverage_score, -missing_hours, observed, max(timestamps), source)


def _cgm_cadence_seconds(expected_per_day: int) -> float:
    """Nominalni odstup dvou cteni zdroje (1440/den → 60 s, 288/den → 300 s)."""
    return 86400.0 / expected_per_day if expected_per_day else 300.0


def _cgm_active_intervals(sorted_ts: list, cadence_s: float) -> list:
    """GB-CGM-PRIMARY v2: souvisle useky, kde zdroj REALNE dodava data.

    Vraci [(start, end), ...] serazene, half-open. Usek se preruší az kdyz je
    mezera delsi nez max(kadence * _CGM_ACTIVE_GAP_FACTOR, _CGM_ACTIVE_GAP_MIN)
    → par ztracenych ctení zdroj "neukonci" a skutecny vypadek senzoru se
    NEinterpretuje jako prepnuti (usek jen skonci a zase zacne; kdyz mezitim
    nedodava nikdo jiny, mrtvou zonu podedi dosavadni vlastnik).

    `end` je posunuty o JEDNU kadenci za posledni cteni: cteni v case T pokryva
    interval [T, T+kadence), takze hranice segmentu polozena na konec useku
    nikdy neorizne posledni realny bod.
    """
    if not sorted_ts:
        return []
    gap = max(timedelta(seconds=cadence_s * _CGM_ACTIVE_GAP_FACTOR),
              _CGM_ACTIVE_GAP_MIN)
    cover = timedelta(seconds=cadence_s)
    out = []
    run_start = prev = sorted_ts[0]
    for ts in sorted_ts[1:]:
        if ts - prev > gap:
            out.append((run_start, prev + cover))
            run_start = ts
        prev = ts
    out.append((run_start, prev + cover))
    return out


def _build_cgm_segments(by_source: dict, tz=None) -> list:
    """GB-CGM-PRIMARY v2: rozdel obdobi na segmenty s prave jednim vlastnikem.

    `by_source`: {source: [aware timestampy]} — uz PREDFILTROVANE (bez manual/
    mock/kalibraci/smazanych) za reportove okno. `tz` se uz NEPOUZIVA (v1 sekala
    okno na lokalni dny; v2 klade hranice na skutecny cas prepnuti) — parametr
    zustava kvuli volajicim/testum.

    Postup (ciste funkce, bez DB — testovatelne):
      1. per zdroj kadence z CELEHO obdobi + AKTIVNI INTERVALY (viz
         _cgm_active_intervals),
      2. z hranic vsech intervalu vznikne casova osa udalosti; hranice blizsi nez
         _CGM_MIN_SLICE se sloucí (jinak by arbitraz bezela nad mikrouseky, kde
         je kvalita cisty sum),
      3. kazdemu useku se prideli vlastnik:
           (A) PREDANI  — data dodava jen jeden zdroj → vlastni ho OKAMZITE, bez
               hystereze (jinak by se realna data zahodila a vznikla umela dira),
           (B) SOUBEH   — data dodava vic zdroju → vyhrava lepsi dle
               _cgm_source_quality(span=delka useku) + hystereze
               _CGM_SEGMENT_HYSTERESIS (stabilita pri paralelnim noseni),
           (C) MRTVA ZONA — nedodava nikdo → usek patri dosavadnimu vlastnikovi,
      4. sousedni useky se stejnym vlastnikem se sloucí do SEGMENTU,
      5. prvni segment ma start=None a posledni end=None (viz _CgmSegment).

    INVARIANTY: segmenty na sebe navazuji bez mezery (segment[i].end ==
    segment[i+1].start) a v kazdem okamziku vlastni data prave jeden zdroj.

    Vraci [] kdyz nejsou zadna data (fail-safe → volajici zustane u puvodniho
    jednoho primary zdroje).
    """
    if not by_source:
        return []
    sorted_ts = {s: sorted(t) for s, t in by_source.items() if t}
    if not sorted_ts:
        return []
    if len(sorted_ts) == 1:
        _src, _ts = next(iter(sorted_ts.items()))
        # Jediny zdroj → jediny NEOMEZENY segment = bit-identicke s puvodnim
        # `source == primary`. Nejcastejsi pripad, nesmi se zmenit.
        # GB-CGM-COVERAGE: + kadence zdroje (jmenovatel pokryti, viz _CgmSegment).
        return [_CgmSegment(None, None, _src, len(_ts), _cgm_expected_per_day(_ts))]

    # 1. Kadence per zdroj z CELEHO obdobi (stabilnejsi nez z jednoho useku).
    expected_per_day = {s: _cgm_expected_per_day(t) for s, t in sorted_ts.items()}
    intervals = {s: _cgm_active_intervals(t, _cgm_cadence_seconds(expected_per_day[s]))
                 for s, t in sorted_ts.items()}
    starts = {s: [iv[0] for iv in ivs] for s, ivs in intervals.items()}

    # 2. Casova osa udalosti (zacatky/konce aktivnich intervalu) → kandidatni useky.
    events = sorted({e for ivs in intervals.values() for iv in ivs for e in iv})
    bounds = [events[0]]
    for e in events[1:]:
        if e - bounds[-1] >= _CGM_MIN_SLICE:
            bounds.append(e)
    if len(bounds) < 2:
        # Vsechna data se vejdou do jednoho useku → jedina arbitraz nad vsim.
        bounds.append(max(events[-1], events[0] + _CGM_MIN_SLICE))

    # 3. Vlastnik kazdeho useku.
    owners = []  # [(zacatek_useku, vlastnik)]
    prev_owner = None
    for lo_t, hi_t in zip(bounds, bounds[1:]):
        span_days = (hi_t - lo_t).total_seconds() / 86400.0
        present = {}
        for src, ts in sorted_ts.items():
            lo = bisect.bisect_left(ts, lo_t)
            hi = bisect.bisect_left(ts, hi_t)
            if hi > lo:
                present[src] = ts[lo:hi]
        if not present:
            owner = prev_owner  # (C) MRTVA ZONA → dedi dosavadni vlastnik
        elif len(present) == 1:
            # (A) PREDANI — dodava jen jeden zdroj. Prepni HNED (zadna hystereze),
            # jinak by se realna data zahodila a v reportu vznikla umela dira.
            only = next(iter(present))
            owner = only
            if prev_owner is not None and prev_owner != only:
                # Vyjimka: dosavadni vlastnik porad BEZI (jeho aktivni interval
                # usek pokryva), jen v nem shodou okolnosti nema bod → nechavame
                # mu vlastnictvi, at se nehazi tam a zpet kvuli sumu. Pri
                # _CGM_MIN_SLICE == prahu neaktivity je to hranicni pripad.
                idx = bisect.bisect_right(starts[prev_owner], lo_t) - 1
                if idx >= 0 and intervals[prev_owner][idx][1] >= hi_t:
                    owner = prev_owner
        else:
            # (B) SOUBEH — oba senzory dodavaji data; vybrat prave jednoho,
            # jinak by se okamziky pocitaly 2x (nafouknuty TIR/GMI/CV).
            ranked = sorted(
                (_cgm_source_quality(src, tss, span_days, expected_per_day[src])
                 for src, tss in present.items()),
                reverse=True)
            owner = ranked[0][-1]
            if prev_owner is not None and owner != prev_owner and prev_owner in present:
                incumbent = next(q for q in ranked if q[-1] == prev_owner)
                # Vyzyvatel musi byt VYRAZNE lepsi, jinak si usek nechava
                # dosavadni vlastnik → stabilni segmenty pri soubehu dvou senzoru.
                if ranked[0][0] <= incumbent[0] * (1.0 + _CGM_SEGMENT_HYSTERESIS):
                    owner = prev_owner
        if owner is None:
            continue  # prvni usek vzdy nejaka data ma; obrana proti necekanemu
        owners.append((lo_t, owner))
        prev_owner = owner

    if not owners:
        return []

    # 4. Slouceni sousedu se stejnym vlastnikem.
    runs = []  # [(zacatek_segmentu, vlastnik)]
    for lo_t, owner in owners:
        if not runs or runs[-1][1] != owner:
            runs.append((lo_t, owner))

    # Fail-safe strop: misto tvrdeho padu na jediny primary (= puvodni bug, ztrata
    # celeho useku dat) pohlcujeme NEJKRATSI vnitrni useky do predchoziho
    # vlastnika, dokud se nevejdeme. Kraje se nikdy nepohlcuji (jsou neomezene).
    _guard, _absorbed, _before = 0, None, len(runs)
    while len(runs) > _CGM_MAX_SEGMENTS and _guard < 10000:
        _guard += 1
        shortest_i, shortest_d = None, None
        for i in range(1, len(runs) - 1):
            d = runs[i + 1][0] - runs[i][0]
            if shortest_d is None or d < shortest_d:
                shortest_i, shortest_d = i, d
        if shortest_i is None:
            break
        _absorbed = shortest_d  # nejdelsi pohlceny usek = horni odhad ztraty
        runs.pop(shortest_i)
        merged = [runs[0]]
        for r in runs[1:]:
            if r[1] != merged[-1][1]:
                merged.append(r)
        runs = merged
    if _absorbed is not None:
        # JEDEN zaznam za cely build (ne v cyklu — jinak by to zaplavilo log).
        logger.warning("cgm_segments: prilis mnoho useku — nejkratsi pohlceny",
                       segments_before=_before, segments_after=len(runs),
                       longest_absorbed=str(_absorbed), sources=sorted(sorted_ts))

    # 5. Segmenty (krajni neomezene) + pocty bodu, ktere jimi realne projdou.
    segments = []
    for idx, (start_ts, owner) in enumerate(runs):
        start = None if idx == 0 else start_ts
        end = None if idx == len(runs) - 1 else runs[idx + 1][0]
        owner_ts = sorted_ts[owner]
        lo = 0 if start is None else bisect.bisect_left(owner_ts, start)
        hi = len(owner_ts) if end is None else bisect.bisect_left(owner_ts, end)
        # GB-CGM-COVERAGE: kadence VLASTNIKA z celeho okna (uz spocitana vyse) →
        # pokryti pak ma pro kazdy usek spravny jmenovatel (1440 vs 288 vs ...).
        segments.append(_CgmSegment(start, end, owner, max(0, hi - lo),
                                    expected_per_day.get(owner)))
    return segments


def _resolve_cgm_sources(db_rows, tz, period_days: int):
    """Z radku [(source, timestamp)] urci (primary, segments). Bez DB — testovatelne."""
    by_source: dict[str, list] = {}
    for row in db_rows:
        by_source.setdefault(row.source, []).append(row.timestamp)
    if len(by_source) <= 1:
        primary = next(iter(by_source), None)
    else:
        primary = max(
            _cgm_source_quality(source, timestamps, period_days)
            for source, timestamps in by_source.items())[-1]
    try:
        segments = _build_cgm_segments(by_source, tz)
    except Exception:
        # FAIL-SAFE: pad na puvodni chovani (jeden primary na cele obdobi).
        logger.exception("cgm_segments: segmentace selhala — fallback na primary")
        segments = []
    return primary, segments


async def _load_cgm_sources(db, user_id, period_from, period_to):
    """GB-CGM-PRIMARY: jeden dotaz → (primary zdroj, segmenty vlastnictvi).

    `primary` = puvodni celoobdobovy vitez (zpetna kompatibilita: pouziva se pro
    pole data_sources_used["cgm"]["source"] a jako fail-safe filtru).
    `segments` = casove useky s prave jednim vlastnikem (viz _build_cgm_segments).
    """
    rows = (await db.execute(
        select(GlucoseReading.source, GlucoseReading.timestamp)
        .where(GlucoseReading.user_id == user_id,
               GlucoseReading.source.notin_(("manual", "mock")),
               GlucoseReading.is_calibration == False,  # noqa: E712
               GlucoseReading.is_deleted == False,  # noqa: E712
               GlucoseReading.timestamp >= period_from,
               GlucoseReading.timestamp < period_to)  # D2: half-open [from, to)
        .order_by(GlucoseReading.source, GlucoseReading.timestamp))).fetchall()
    _tz = _report_tz()
    period_days = _cgm_window_period_days(period_from, period_to, _tz)
    # V3-OPRAVY R01 (V3-REVIZE L1, 26. 9. 2026): segmentace je čistý Python
    # (bez DB, bez contextvars) ⇒ mimo event loop (`run_cpu`). Výsledek
    # identický; loop mezitím obslouží ingest CGM a návrh dávky.
    return await _cpu(_resolve_cgm_sources, rows, _tz, period_days)


def _cgm_window_period_days(period_from, period_to, tz) -> int:
    """Počet lokálních dní okna arbitráže (sdíleno `_load_cgm_sources`
    a trendem, ať obě cesty dají `_resolve_cgm_sources` totéž číslo)."""
    return max(0, (
        period_to.astimezone(tz).date() - period_from.astimezone(tz).date()
    ).days)


def _cgm_rows_for_sources(rows, primary, segments) -> list:
    """Python protějšek ``*CGM_SENSOR_ONLY`` nad řádky, které už prošly
    základním filtrem ``_load_cgm_sources`` (bez manual/mock/kalibrací/
    smazaných). Nechá řádky vlastníka úseku a bez podezřelého
    ``quality_flag`` — DOSLOVA tatáž rozhodnutí jako SQL:

    * zdroj = :func:`_cgm_source_predicate` (1 segment ⇒ jeho zdroj; víc ⇒
      half-open ``[start, end)`` segmentu; bez segmentů ⇒ ``primary``; bez
      obojího ⇒ vše, co prošlo základním filtrem = ``notin_(manual, mock)``),
    * kvalita = :func:`cgm_reading_is_suspect` (= ``cgm_quality_clause``).

    Pořadí řádků se zachová. Čistá funkce (bez DB) ⇒ smí do ``run_cpu``.
    """
    if segments:
        if len(segments) == 1:
            _src = segments[0].source
            owner = lambda r: r.source == _src  # noqa: E731
        else:
            # Segmenty navazují bez mezery: i-tý platí [start_i, start_i+1),
            # první start=None, poslední end=None (viz `_CgmSegment`).
            _starts = [sg.start for sg in segments[1:]]
            owner = lambda r: segments[bisect.bisect_right(_starts, r.timestamp)].source == r.source  # noqa: E731
    elif primary:
        owner = lambda r: r.source == primary  # noqa: E731
    else:
        owner = lambda r: True  # noqa: E731
    return [r for r in rows
            if owner(r) and not cgm_reading_is_suspect(r.quality_flag)]


def _trend_cgm_from_one_query(rows, tz, period_days: int):
    """R01 (V3-OPRAVY): arbitráž okna trendu + výběr řádků z JEDNOHO dotazu.

    Vrací ``(primary, segments, řádky_pro_výpočet)``. Čistá funkce ⇒ běží
    celá v ``run_cpu`` (dřív ~2,8 s na event loopu u 12 měsíců minutového
    Libre). Arbitráž dostane tytéž (source, timestamp) jako
    ``_load_cgm_sources`` (pořadí řádků na výsledek nemá vliv —
    ``_build_cgm_segments`` si časy třídí sám a pořadí zdrojů rozhoduje jen
    podle kvality s názvem zdroje jako posledním kritériem).
    """
    primary, segments = _resolve_cgm_sources(rows, tz, period_days)
    return primary, segments, _cgm_rows_for_sources(rows, primary, segments)


async def _resolve_cgm_primary(db, user_id, period_from, period_to):
    """Choose the best real CGM source by full-period coverage/quality.

    Ponechano jako tenky wrapper nad _load_cgm_sources kvuli volajicim mimo
    tento modul / testum. Report sam pouziva _load_cgm_sources (potrebuje i
    segmenty).
    """
    primary, _segments = await _load_cgm_sources(db, user_id, period_from, period_to)
    return primary


async def _apply_cgm_sources(db, user_id, period_from, period_to, *, where: str):
    """Nastavi CGM arbitraz (_cgm_primary_var + _cgm_segments_var) pro TENTO build.

    JEDINE misto, kde se contextvary CGM arbitraze nastavuji — kazdy entrypoint,
    ktery pak stavi dotaz s ``*CGM_SENSOR_ONLY``, ho MUSI zavolat PRED prvnim
    takovym dotazem (filtr se vyhodnocuje az pri stavbe dotazu).

    NALEZ-4 (2026-07-31, P2): drive to delal jen ``build_report_data``. Verejny
    ``/export/agp-data`` (a jeho interni dvojce pro HTML/PDF) arbitraz NIKDY
    nedelal → ``_cgm_primary_var`` bylo v jeho requestu None a filtr se smrsknul
    na ``source NOT IN ('manual','mock')``. Pri soubehu Libre+Dexcom tak do
    stejneho 5min AGP bloku padly body OBOU senzoru → percentily se pocitaly
    z dvojnasobku vzorku (pasma umele uzsi, median tazeny k hustsimu zdroji).

    Pri JEDINEM zdroji je vysledek beze zmeny: ``_build_cgm_segments`` vrati
    jediny NEOMEZENY segment → filtr je ``source == <ten jediny>``, coz vybere
    presne tytez radky jako puvodni ``notin_(('manual','mock'))``.
    Kdyz uzivatel nema zadna senzorova data, segmenty jsou prazdne a primary
    None → filtr zustava doslova puvodni.
    """
    primary, segments = await _load_cgm_sources(db, user_id, period_from, period_to)
    _cgm_primary_var.set(primary)
    _cgm_segments_var.set(segments)
    if segments and len(segments) > 1:
        logger.info("cgm_segments.multi", where=where, segments=len(segments),
                    sources=[s.source for s in segments],
                    # v2: hranice = skutecny cas prepnuti (drive lokalni pulnoc)
                    boundaries=[s.start.isoformat() for s in segments
                                if s.start is not None],
                    primary=primary)
    return primary, segments

# ─── M150h: Advanced CGM calculation functions ──────────────────

# ⛔ B21.6 (2. 10. 2026, M-110, varianta A): `calculate_mage` SMAZÁNO. Algoritmus
# bez vyhlazení dával u minutového Libre 0,00 („Nízká variabilita") a u Dexcomu
# se šumem zhruba polovinu skutečné hodnoty. Kolísání ukazují CV a SD (B19.2).
# Vrátit jen publikovaným algoritmem s klouzavými průměry po rozhodnutí
# majitele (runbook kap. 5, O13).


def calculate_modd(readings: list) -> float:
    """MODD = Mean Of Daily Differences — prumer |G(t) - G(t-24h)| mezi po sobe
    jdoucimi dny ve STEJNY cas dne (Molnar 1972). Meri denni reprodukovatelnost
    (predvidatelnost prubehu = snazsi nastaveni davkovani).

    AUDIT-FIX 2026-07 (A6): drive se hodnoty v kazdem 5min slotu SEROVALY
    (`sorted(bv)`) a prumerovaly rozdily sousedu -> to ZTRATI denni parovani a
    systematicky PODHODNOTI stridavou variabilitu. Priklad stejneho casu ve 3
    dnech [5, 15, 5]: po serazeni [5, 5, 15] -> diffs [0, 10] -> MODD 5; spravne
    po dnech -> diffs [10, 10] -> MODD 10.

    Nove parujeme kazde cteni s ctenim ~24 h drive (+-7.5 min tolerance, stejny
    vzor jako CONGA(24) nize) a bereme prumer ABSOLUTNICH rozdilu -> zachova
    denni parovani stejneho casu dne. `readings`: ORM/Row objekty s .timestamp
    (aware) a .value, serazene VZESTUPNE podle timestampu (jako cgm_rows)."""
    ts_list = [r.timestamp for r in readings]
    _hi_delta = timedelta(minutes=24 * 60 - 7.5)  # partner ts_j <= ts_i - 23h52.5m
    _lo_delta = timedelta(minutes=24 * 60 + 7.5)  # partner ts_j >= ts_i - 24h07.5m
    diffs = []
    for i in range(len(readings)):
        ts_i = readings[i].timestamp
        hi_bound = ts_i - _hi_delta
        lo_bound = ts_i - _lo_delta
        # Nejvetsi ts_j <= hi_bound mezi indexy < i (serazeno vzestupne) =
        # nejblizsi cteni ~24 h pred ts_i. Stejna technika jako _calc_conga.
        hi_idx = bisect.bisect_right(ts_list, hi_bound, 0, i) - 1
        if hi_idx >= 0 and ts_list[hi_idx] >= lo_bound:
            diffs.append(abs(readings[i].value - readings[hi_idx].value))
    return round(pystats.mean(diffs), 2) if diffs else 0.0


# REFACTOR 2026-06 (repoint glucose_stats): lokální calculate_lbgi_hbgi
# odstraněna a přepojena na services.glucose_stats.calculate_lbgi_hbgi (volání
# níže používají gs.calculate_lbgi_hbgi).
# EKVIVALENCE: gs verze používá stejný vzorec (bg_mg = v*MGDL_PER_MMOL; f = 1.509*
# (ln(bg_mg)^1.084 − 5.381); r = 10*f²), stejný AUDIT-FIX 2.3 jmenovatel
# (celkové validní N), stejné round(.,2). Drobné odlišnosti jsou numericky
# neutrální: (a) gs přeskakuje None (report posílá jen ne-None DB hodnoty);
# (b) gs řadí f==0 mimo low/high místo do high — ale při f==0 je r=10*0²=0,
# takže příspěvek k high_sum byl beztak 0 → identický výsledek.


def _calc_conga(cgm_rows: list, n_hours: int, ts_list: list | None = None) -> dict:
    """CONGA(n) = SD( G(t) - G(t - n*60min) ) for all t where both points exist.
    McDonnell et al. 2005. cgm_rows: list of ORM objects with .timestamp and .value,
    sorted ascending by timestamp.
    Returns dict with conga_value (float|None) and n_pairs (int).

    PERF-FIX 2026-07: puvodni O(n^2) vnitrni zpetny sken nahrazen bisectem nad
    predpocitanym seznamem timestampu (`ts_list`). cgm_rows je serazene vzestupne,
    takze partner ke ctenimu i je nejblizsi zaznam v okne [ts_i-(n+7.5)min,
    ts_i-(n-7.5)min] s NEJVETSIM ts_j (== prvni zasah puvodniho zpetneho skenu,
    ktery sel od i-1 dolu). Vysledek IDENTICKY: stejne okno +/-7.5 min, stejne
    tie-break (prvni zasah = nejvetsi ts_j < ts_i), stejny poradek diffs (dle i).
    ts_list se predpocita jednou a sdili napric vsemi 3 CONGA volanimi.
    """
    n_minutes = n_hours * 60
    if ts_list is None:
        ts_list = [r.timestamp for r in cgm_rows]
    # Horni/dolni hranice ts_j (v sekundach kolem ts_i):
    #   ts_i - (n_minutes + 7.5)*60  <=  ts_j  <=  ts_i - (n_minutes - 7.5)*60
    _lo_delta = timedelta(minutes=n_minutes + 7.5)
    _hi_delta = timedelta(minutes=n_minutes - 7.5)
    diffs = []
    for i in range(len(cgm_rows)):
        ts_i = cgm_rows[i].timestamp
        val_i = cgm_rows[i].value
        hi_bound = ts_i - _hi_delta   # ts_j <= hi_bound (inkluzivne)
        lo_bound = ts_i - _lo_delta   # ts_j >= lo_bound (inkluzivne)
        # Nejvetsi ts_j <= hi_bound: kandidat je index bisect_right(hi_bound)-1.
        # Puvodni sken bral prvni zasah od i-1 dolu (== nejvetsi ts_j v okne, j<i),
        # takze omezime hledani na indexy < i.
        hi_idx = bisect.bisect_right(ts_list, hi_bound, 0, i) - 1
        best = None
        if hi_idx >= 0:
            ts_j = ts_list[hi_idx]
            if ts_j >= lo_bound:
                best = cgm_rows[hi_idx].value
        if best is not None:
            diffs.append(val_i - best)
    if len(diffs) < 10:
        return {"conga_value": None, "n_pairs": len(diffs)}
    return {"conga_value": round(pystats.stdev(diffs), 3), "n_pairs": len(diffs)}


#: Minimum CGM čtení v 6h bloku, aby se dalo o bloku vůbec něco tvrdit.
#:
#: ⛔⭐ NULA ČTENÍ NENÍ „NULA PROCENT ČASU POD 3,9" (oprava 2026-08-27).
#: Do téhle opravy vracely ``_calc_hypo_risk_blocks`` i ``_calc_tar_risk_blocks``
#: pro blok BEZ JEDINÉHO ČTENÍ ``tbr_pct = 0.0`` a ``risk = "low"``. Report to
#: vykreslil jako ZELENÝ semafor a napsal „✓ Nocni profil v norme." — tedy
#: potvrzení nálezu nad nulou dat, a zrovna u NOCI, kde senzor vypadává
#: nejčastěji (poloha na ruce, kompresní artefakty, konec životnosti).
#: Je to tentýž vzor jako nález post-cvičebního TAR ze stejného dne.
#:
#: PROČ 12: dvanáct čtení ≈ 1 hodina pětiminutového CGM. Pod tím má jedno
#: jediné čtení váhu > 8 procentních bodů — „TBR 8 %" pak znamená jen
#: „jedna z dvanácti hodnot byla nízko". Shodná úvaha i konstanta jako
#: ``services/cgm_window_stats.MIN_READINGS``.
RISK_BLOCK_MIN_READINGS = 12


#: ⭐ B20.5 (3. 10. 2026): v blocích se už NEPOUŽÍVÁ (epizody = `cgm_epizody`,
#: ≥ 15 min); konstanta zůstává kvůli kompatibilitě importů.
#: C12: minimální délka TAR epizody v blocích denní doby (min). 25 min =
#: šest po sobě jdoucích 5min čtení — původní „běh ≥ 6 čtení", teď v ČASE
#: (1min Libre dřív dávalo „epizodu" už po 5 minutách).
TAR_BLOCK_EPISODE_MIN_MIN = 25


def _block_index_for_hour(hour: int, blocks: list):
    """C12: index bloku denní doby pro lokální hodinu (None = mimo bloky)."""
    for i, blk in enumerate(blocks):
        s, e = blk["start"], blk["end"]
        if blk["night"]:
            if hour >= s or hour < e:
                return i
        elif s <= hour < e:
            return i
    return None


def _episode_counts_by_block(start_hours: list, blocks: list) -> list:
    """C12: kolik epizod ZAČALO v jednotlivých blocích (podle lokální hodiny)."""
    counts = [0] * len(blocks)
    for h in start_hours:
        i = _block_index_for_hour(h, blocks)
        if i is not None:
            counts[i] += 1
    return counts


def _run_start_hours(rows_sorted: list, predicate, *, min_dur_min: float,
                     gap_max_min: float | None = None) -> list:
    """C12: lokální hodiny začátků souvislých úseků, kde ``predicate(value)``.

    Nad CELOU časově seřazenou řadou. Úsek se dělí, když mezera mezi dvěma
    po sobě jdoucími čteními přesáhne ``gap_max_min`` (výchozí
    :data:`HYPO_GAP_MAX_MIN` — výpadek senzoru). Započte se úsek s délkou
    (první → poslední čtení) ≥ ``min_dur_min``, i otevřený na konci dat.
    """
    gap = HYPO_GAP_MAX_MIN if gap_max_min is None else gap_max_min
    out: list = []
    start = last = None

    def _close():
        if start is not None and (last - start).total_seconds() / 60 >= min_dur_min:
            out.append(to_local(start).hour)

    for r in rows_sorted:
        if predicate(r.value):
            if start is not None and (r.timestamp - last).total_seconds() / 60 > gap:
                _close()
                start = None
            if start is None:
                start = r.timestamp
            last = r.timestamp
        else:
            _close()
            start = last = None
    _close()
    return out


def _bloky_dne_semaforu() -> list:
    """⭐ B20.2 (3. 10. 2026, M-107): bloky semaforů z JEDINÉ tabulky
    :data:`services.denni_okna.BLOKY_DNE` (noc = 00:00–05:59, pozdní večer
    22:00–23:59 zvlášť, ostatní časy beze změny). ``night`` = blok přes
    půlnoc (po B20.2 žádný)."""
    return [
        {"key": k, "label": lbl, "hours": f"{od:02d}\u2013{do:02d}",
         "start": od, "end": do, "night": od > do}
        for k, lbl, od, do in denni_okna.BLOKY_DNE
    ]


#: ⭐ B20.7 (3. 10. 2026, M-133): JEDNA tabulka prahů pro semafor i text
#: bloků dne (% ČASU, váhy B21.1). Červená = aspoň jedna podmínka ≥ prahu,
#: zelená = VŠECHNY podmínky pod prahem, žádné mezistupně. Prahy = cíle
#: konsenzu pro celý den [L4-01]; použít je i pro bloky dne je PRAXE (aby si
#: semafor a text neodporovaly), ne konsenzus — report to píše v nápovědě.
#: (metrika → cíl „< X %"); ``pod_3_9_65`` = od 65 let (Q18, B19.5).
SEMAFOR_PRAHY_B207 = {
    "pod_3_0": 1.0,
    "pod_3_9": 4.0,
    "pod_3_9_65": 1.0,
    "nad_13_9": 5.0,
    "nad_10_0": 25.0,
}
#: ⭐ B20.7: „málo dat" = čas se senzorem < 70 % času bloku za období
#: (dřív 12 čtení — u Libre po 1 min = 12 minut). Stejná hranice jako
#: „den s daty" (B21.2).
SEMAFOR_MIN_POKRYTI_PCT = 70.0

#: ⭐ D3-1 (4. 10. 2026, K-D2-1): JEDINÁ hranice věkových skupin reportu.
#: „Od 65 let" (Q18, B19.5) = věk ≥ 65 VČETNĚ — dřív `> 65`, tedy až od 66.
#: Konsenzus věkovou hranici nemá (skupinu určuje riziko, L4-01) ⇒ číslo 65
#: je rozhodnutí majitele. ⛔ Druhá kopie hranice — vždy přes vekova_skupina().
VEK_SENIOR_OD = 65
VEK_DOSPELY_OD = 18


def vekova_skupina(vek) -> str:
    """⭐ D3-1: věková skupina reportu z věku v celých letech.

    ``vek >= 65`` ⇒ ``"senior"``, ``vek < 18`` ⇒ ``"pediatrie"``, jinak
    ``"dospeli"``. ``None`` (datum narození v profilu chybí) ⇒ ``"dospeli"``
    jako dřív. Používá ji ``_build_report_data_core`` (``user_profile``
    ``age_group``) i karta vzorce „Bazál a noční hypoglykémie"."""
    if vek is not None and vek >= VEK_SENIOR_OD:
        return "senior"
    if vek is not None and vek < VEK_DOSPELY_OD:
        return "pediatrie"
    return "dospeli"


def _semafor_b207(podminky: list, pokryti_pct, n) -> dict:
    """⭐ B20.7: vyhodnocení jedné tabulky prahů.

    ``podminky`` = ``[(metrika, hodnota %, cíl %)]``; ``hodnota None`` =
    neznámá (DK11). Výsledek ``risk``: ``"high"`` (aspoň jedna podmínka
    ≥ cíle), ``"low"`` (všechny známé a pod cílem), ``"nodata"`` (málo dat
    nebo chybí údaj, bez kterého zelenou nejde potvrdit).
    ``pokryti_pct None`` (volání bez ``days`` mimo report / starý payload) ⇒
    původní minimum :data:`RISK_BLOCK_MIN_READINGS` čtení.
    """
    if pokryti_pct is not None:
        if pokryti_pct < SEMAFOR_MIN_POKRYTI_PCT:
            return {"risk": "nodata", "porusene": [], "duvod_nodata": "pokryti"}
    elif not n or n < RISK_BLOCK_MIN_READINGS:
        return {"risk": "nodata", "porusene": [], "duvod_nodata": "cteni"}
    porusene = [{"metrika": m, "hodnota": h, "cil": c}
                for m, h, c in podminky if h is not None and h >= c]
    if porusene:
        return {"risk": "high", "porusene": porusene, "duvod_nodata": None}
    if any(h is None for _m, h, _c in podminky):
        return {"risk": "nodata", "porusene": [], "duvod_nodata": "chybi_udaj"}
    return {"risk": "low", "porusene": [], "duvod_nodata": None}


def hypo_semafor_b207(tbr_pct, tbr2_pct, pokryti_pct=None, *, senior: bool = False,
                      n=None) -> dict:
    """⭐ B20.7: hypo semafor bloku — pod 3,0 ≥ 1 % NEBO pod 3,9 ≥ 4 %
    (od 65 let ≥ 1 %, ``senior``)."""
    cil_39 = SEMAFOR_PRAHY_B207["pod_3_9_65" if senior else "pod_3_9"]
    return _semafor_b207([("pod_3_0", tbr2_pct, SEMAFOR_PRAHY_B207["pod_3_0"]),
                          ("pod_3_9", tbr_pct, cil_39)], pokryti_pct, n)


def hyper_semafor_b207(tar_std_pct, tar2_pct, pokryti_pct=None, *, n=None) -> dict:
    """⭐ B20.7: hyper semafor bloku — nad 13,9 ≥ 5 % NEBO nad 10,0 ≥ 25 %
    (B18.1: mezinárodní > 10,0, ⛔ ne horní mez pacienta)."""
    return _semafor_b207([("nad_13_9", tar2_pct, SEMAFOR_PRAHY_B207["nad_13_9"]),
                          ("nad_10_0", tar_std_pct, SEMAFOR_PRAHY_B207["nad_10_0"])],
                         pokryti_pct, n)


def _bloky_vazene_b207(cgm_rows: list, days) -> tuple:
    """⭐ B20.7: (bloky, [(řádky, váhy) pro blok], [pokrytí % pro blok]).

    Váhy čtení = :func:`services.glucose_stats.vahy_casem` (B21.1) nad CELOU
    řadou; čtení patří do bloku podle LOKÁLNÍ hodiny. Pokrytí = součet vah
    v bloku ÷ (dny × délka bloku) × 100, nejvýš 100. ``days None`` ⇒ pokrytí
    ``None`` (viz :func:`_semafor_b207`).
    """
    blocks = _bloky_dne_semaforu()  # ⭐ B20.2: jedna tabulka `denni_okna.BLOKY_DNE`
    # AUDIT-FIX 2026-07 (kap. 1 timezone): bloky z PRAŽSKÉ hodiny, ne UTC.
    _local_hours = [to_local(r.timestamp).hour for r in cgm_rows]
    _vahy = gs.vahy_casem([r.timestamp for r in cgm_rows]) if cgm_rows else []
    casti, pokryti = [], []
    for blk in blocks:
        okno = (blk["start"], blk["end"])
        idx = [i for i, h in enumerate(_local_hours) if denni_okna.v_okne(h, okno)]
        rows = [cgm_rows[i] for i in idx]
        w = [_vahy[i] for i in idx]
        casti.append((rows, w))
        if days is None:
            pokryti.append(None)
        else:
            delka_min = ((blk["end"] - blk["start"]) % 24 or 24) * 60
            celkem = float(days) * delka_min
            pokryti.append(round(min(100.0, sum(w) / celkem * 100.0), 1)
                           if celkem > 0 else 0.0)
    return blocks, casti, pokryti


def _pct_vahy(rows: list, w: list, podminka) -> float:
    """⭐ B20.7: % ČASU (váhy B21.1), kdy ``podminka(hodnota)``; bez času 0,0
    (blok je pak „nodata", číslo se nezobrazí)."""
    tot = sum(w)
    if tot <= 0:
        return 0.0
    return round(sum(x for r, x in zip(rows, w) if podminka(r.value)) / tot * 100.0, 1)


def _calc_hypo_risk_blocks(cgm_rows: list, days: int, *, senior: bool = False) -> list:
    """M190: Hypo risk per time block. Returns list of 5 dicts.
    ⭐ B20.2 (3. 10. 2026): bloky z `denni_okna.BLOKY_DNE` — Noc 00-06,
    Rano 06-12, Odpoledne 12-18, Vecer 18-22, Pozdni vecer 22-24
    (dřív Noc 22-06 + 3 bloky).

    ⭐ B20.7 (3. 10. 2026, M-133): semafor z JEDNÉ tabulky prahů
    (:func:`hypo_semafor_b207`): 🔴 pod 3,0 ≥ 1 % nebo pod 3,9 ≥ 4 %
    (65+ ≥ 1 %), 🟢 jen když platí všechno, ⚪ čas se senzorem < 70 % času
    bloku. Procenta z ČASU (váhy B21.1), ne z počtu čtení.
    🪤 Dřív: TBR > 5 % nebo > 0,5 hypo/den = high, 2–5 % = medium, minimum
    12 čtení; text „✓ Nocni profil v norme" i při 2 % pod 3,0.
    ``n`` = počet čtení (zůstává), ``hypo_count`` = epizody B20.1 začínající
    v bloku (údaj, ⛔ už nevstupuje do barvy).
    """
    blocks, casti, pokryti = _bloky_vazene_b207(cgm_rows, days)
    # ⭐ C12: epizody nad CELOU řadou (`detect_hypo_events` → `cgm_epizody`),
    # přiřazené do bloku podle lokální hodiny začátku.
    _ep_counts = _episode_counts_by_block(
        [ev["hour"] for ev in detect_hypo_events(
            sorted(cgm_rows, key=lambda r: r.timestamp))],
        blocks)
    result = []
    for k, blk in enumerate(blocks):
        rows, w = casti[k]
        tbr_pct = _pct_vahy(rows, w, lambda v: v < 3.9)
        tbr2_pct = _pct_vahy(rows, w, lambda v: v < 3.0)
        sem = hypo_semafor_b207(tbr_pct, tbr2_pct, pokryti[k], senior=senior, n=len(rows))
        result.append({
            "key": blk["key"],              # ⭐ V3-5: klíč okna (report porovnává podle něj)
            "label": blk["label"],
            "hours": blk["hours"],
            "tbr_pct": tbr_pct,
            "tbr2_pct": tbr2_pct,           # ⭐ B20.7
            "hypo_count": _ep_counts[k],
            "risk": sem["risk"],
            "porusene": sem["porusene"],    # ⭐ B20.7: které podmínky (pro text)
            "duvod_nodata": sem["duvod_nodata"],
            "pokryti_pct": pokryti[k],      # ⭐ B20.7: čas se senzorem v bloku
            "senior": bool(senior),
            # ⭐ Počet čtení cestuje S výsledkem — bez něj report nepozná
            # rozdíl mezi „nebyla hypoglykémie" a „neměřilo se".
            "n": len(rows),
        })
    return result


def _calc_tar_risk_blocks(cgm_rows: list, tir_high: float = 10.0, days=None) -> list:
    """M228: TAR risk per time block — symmetric complement to _calc_hypo_risk_blocks().
    ⭐ B20.2: bloky z `denni_okna.BLOKY_DNE` (Noc 00-06 … Pozdni vecer 22-24).
    TAR1 = % času > tir_high (cíl pacienta) — jen údaj, bez hodnocení.
    TAR_STD = % času > 10.0 mmol/L (mezinárodní, B18.1) a TAR2 > 13.9.
    ⭐ B20.5: Episode = MEZINÁRODNÍ hyper epizoda (> 10,0 ≥ 15 min, `cgm_epizody`).
    ⭐ B20.7 (3. 10. 2026, M-133): semafor z JEDNÉ tabulky prahů
    (:func:`hyper_semafor_b207`): 🔴 nad 13,9 ≥ 5 % nebo nad 10,0 ≥ 25 %,
    🟢 jen když platí obojí, ⚪ čas se senzorem < 70 % času bloku (``days``).
    Mezistupeň „medium" (15 % / 1 %) ZRUŠEN. Procenta z ČASU (váhy B21.1).
    """
    blocks, casti, pokryti = _bloky_vazene_b207(cgm_rows, days)
    _tar_ep_counts = _episode_counts_by_block(
        [ev["hour"] for ev in _detect_tar_episodes(cgm_rows)],
        blocks)
    result = []
    for k, blk in enumerate(blocks):
        rows, w = casti[k]
        tar1_pct = _pct_vahy(rows, w, lambda v: v > tir_high)
        tar2_pct = _pct_vahy(rows, w, lambda v: v > 13.9)
        tar_std_pct = _pct_vahy(rows, w, lambda v: v > 10.0)  # B18.1, ⛔ ne tir_high
        sem = hyper_semafor_b207(tar_std_pct, tar2_pct, pokryti[k], n=len(rows))
        result.append({
            "key": blk["key"],              # ⭐ V3-5: klíč okna (report porovnává podle něj)
            "label": blk["label"],
            "hours": blk["hours"],
            "tar1_pct": tar1_pct,
            "tar2_pct": tar2_pct,
            # B18.1: mezinárodní > 10,0 — z něj (a z > 13,9) je `risk`.
            "tar_std_pct": tar_std_pct,
            "tar_episode_count": _tar_ep_counts[k],
            "risk": sem["risk"],
            "porusene": sem["porusene"],
            "duvod_nodata": sem["duvod_nodata"],
            "pokryti_pct": pokryti[k],
            "tir_high": tir_high,
            "n": len(rows),
        })
    return result


# AUDIT-FIX 2026-07 (kap. 2 gap-guard): mezera mezi po sobe jdoucimi
# podprahovymi ctenimi > HYPO_GAP_MAX_MIN minut = vypadek senzoru →
# aktualni epizoda se uzavre (a zapocita, pokud trvala >= min_dur) a dalsi
# podprahove cteni zaklada NOVOU epizodu. Bez toho vypadek LLU slucoval
# dve kratka hypo do jedne falesne dlouhe (nadhodnocena delka, pocet minut
# i "nejdelsi hypo" v tabulce pro lekare). Vzor: _calc_night_safety (gap >60).
# ⭐ B20.1 (2. 10. 2026): hypo EPIZODY (`detect_hypo_events`) uz tuto konstantu
# NEpouzivaji — vypadek dat tam je > 16 min (`services.cgm_epizody.VYPADEK_MIN`;
# OPR-1 bod 3: kontrakt v2, p99 odstupu historie Libre 15,13 min; epizody
# podle Battelino 2023 tab. 4). ⭐ B20.5 (3. 10. 2026): TAR epizody
# (`_detect_tar_episodes`) i pocty epizod v TAR blocich jdou take pres
# `cgm_epizody`; konstanta zustava pro `_run_start_hours` (uz bez volajiciho
# v reportu) a dalsi useky casu pod/nad prahem.
HYPO_GAP_MAX_MIN = 25


def detect_hypo_events(readings: list, threshold: float = 3.9, min_dur: int = 15) -> list:
    """Hypo epizody pro report — ⭐ B20.1 (M-106, 2. 10. 2026): DEFINICE EPIZODY
    je jediná funkce :func:`services.cgm_epizody.epizody_hypo` (Battelino 2023,
    tab. 4): začátek ≥ 15 min souvisle pod 3,9, konec ≥ 15 min souvisle ≥ 3,9,
    trvání z ČASU (váhy B21.1), úroveň 2 = uvnitř ≥ 15 min souvisle pod 3,0,
    výpadek dat > 15 min ⇒ konec nepozorován.
    🪤 CO TU BYLO: délka = první → poslední nízké čtení (tři čtení Dexcomu =
    10 min ⇒ epizoda se nezapočetla), konec prvním čtením ≥ 3,9 (šumové 3,9
    hypo rozsekalo), úroveň 2 podle jediného čtení ⇒ report systematicky
    ukazoval MÉNĚ hyp. ``min_dur`` se už nepoužívá (pevně 15 min podle
    definice); parametr zůstává kvůli kompatibilitě volání.

    Tato funkce jen převádí výstup na dřívější klíče reportu + doplňuje
    M181 rychlost poklesu (Savitzky-Golay nad ≤ 4 čteními ≥ prahu do 20 min
    před začátkem; rapid <= -0.10, moderate <= -0.055 mmol/L/min).
    ``nocturnal`` + ``hour`` z PRAŽSKÉ hodiny začátku (to_local).
    """
    from services import cgm_epizody
    rows = cgm_epizody.serazena_cteni(readings)
    events = []
    for ep in cgm_epizody.epizody_hypo(rows, hranice=threshold):
        ep_start = ep["zacatek"]
        h = to_local(ep_start).hour if hasattr(ep_start, "hour") else 0
        _okno_ep = (denni_okna.okno_epizody(to_local(ep_start), to_local(ep["konec"]))
                    if hasattr(ep_start, "hour") else {"pres_pulnoc": False})
        pre = [p for p in rows[:ep["i_od"]] if p.value >= threshold][-4:]
        pre = [p for p in pre
               if (ep_start - p.timestamp).total_seconds() <= 20 * 60]
        rate_of_fall = None
        fall_type = None
        slope = None
        if len(pre) >= 3:
            _ys = [p.value for p in pre]
            _ts = [p.timestamp for p in pre]
            _ys_f = list(savgol_filter(_ys, window_length=3, polyorder=2))
            _dt_min = (_ts[-1] - _ts[-2]).total_seconds() / 60
            if _dt_min > 0:
                slope = (_ys_f[-1] - _ys_f[-2]) / _dt_min
        elif len(pre) == 2:
            # Simple slope fallback when SG not applicable
            _dt_min = (pre[-1].timestamp - pre[0].timestamp).total_seconds() / 60
            if _dt_min > 0:
                slope = (pre[-1].value - pre[0].value) / _dt_min
        if slope is not None:
            rate_of_fall = round(slope, 3)
            if slope <= -0.1:
                fall_type = "rapid"
            elif slope <= -0.055:
                fall_type = "moderate"
            else:
                fall_type = "slow"
        events.append({
            "start": ep_start.isoformat(),
            "start_local": fmt_time(ep_start),  # M184: local time for display
            "start_date_local": to_local(ep_start).strftime("%d.%m"),  # M194: date column
            "duration_min": round(ep["trvani_min"]),
            "nadir": round(ep["nejnizsi"], 2),
            # ⭐ B20.1: úroveň 2 jen po ≥ 15 min souvisle pod 3,0 (ne 1 čtení).
            "level": ep["uroven"],
            # ⭐ B20.2 (3. 10. 2026): noc = `denni_okna.NOC` (00:00–05:59),
            # pozdní večer 22:00–23:59 zvlášť; epizoda přes půlnoc patří do
            # okna, kde ZAČALA (`pres_pulnoc` = poznámka „(přes půlnoc)").
            "nocturnal": denni_okna.je_noc(h),
            "pozdni_vecer": denni_okna.je_pozdni_vecer(h),
            "pres_pulnoc": _okno_ep["pres_pulnoc"],
            "hour": h,
            "rate_of_fall": rate_of_fall,
            "fall_type": fall_type,
            # ⭐ C11: True = data skončila, když bylo pořád pod prahem ⇒
            # `duration_min` je jen „aspoň tolik".
            "ongoing_at_data_end": ep["data_skoncila_v_epizode"],
            # ⭐ B20.1 (aditivně): konec potvrzený 15 min ≥ prahu? (False i po
            # výpadku dat > 15 min) + prodloužené hypo (> 120 min) + konec.
            "end": ep["konec"].isoformat(),
            "konec_pozorovan": ep["konec_pozorovan"],
            "prodlouzena": ep["prodlouzena"],
            # ⭐ B20.6 (3. 10. 2026, M-128): doba zotavení z EPIZODY B20.1
            # (začátek → potvrzený konec); konec nepozorován ⇒ None.
            "zotaveni_min": zotaveni_min_b206(rows, ep),
        })
    return events


def detect_hypo_events_uroven2(readings: list) -> list:
    """⭐ B20.8 (3. 10. 2026, B18.3 / M-103, NOC-SKIP-02): UDÁLOSTI pod 3,0.

    Každá epizoda úrovně 2 = ≥ 15 min souvisle pod 3,0, konec po ≥ 15 min
    souvisle ≥ 3,0 (Battelino 2023 tab. 4 [L4-03], [L4-23]) — JEDINÁ funkce
    :func:`services.cgm_epizody.epizody_hypo_uroven2` (⛔ vlastní definice).
    Report je uvádí jako seznam událostí (datum, čas, délka, nejnižší) bez
    ohledu na procenta; jejich POČET je ``hypo_level2`` všude v reportu.
    Jedna epizoda pod 3,9 může obsahovat víc událostí pod 3,0 (tabulka hyp
    pak u ní píše „L2" jednou).
    """
    from services import cgm_epizody
    rows = cgm_epizody.serazena_cteni(readings)
    out = []
    for ep in cgm_epizody.epizody_hypo_uroven2(rows):
        z = ep["zacatek"]
        h = to_local(z).hour if hasattr(z, "hour") else 0
        _okno = (denni_okna.okno_epizody(to_local(z), to_local(ep["konec"]))
                 if hasattr(z, "hour") else {"pres_pulnoc": False})
        out.append({
            "start": z.isoformat(),
            "start_local": fmt_time(z),
            "start_date_local": to_local(z).strftime("%d.%m"),
            "end": ep["konec"].isoformat(),
            "duration_min": round(ep["trvani_min"]),
            "nadir": round(ep["nejnizsi"], 2),
            "level": 2,
            "hour": h,
            "nocturnal": denni_okna.je_noc(h),
            "pozdni_vecer": denni_okna.je_pozdni_vecer(h),
            "pres_pulnoc": _okno["pres_pulnoc"],
            "konec_pozorovan": ep["konec_pozorovan"],
            "ongoing_at_data_end": ep["data_skoncila_v_epizode"],
            "prodlouzena": ep["prodlouzena"],
        })
    return out


def zotaveni_min_b206(rows: list, ep: dict) -> int | None:
    """⭐ B20.6 (3. 10. 2026, M-128): doba zotavení z hypa z EPIZODY B20.1.

    Zotavení = od ZAČÁTKU epizody (první čtení pod prahem) do POTVRZENÉHO
    KONCE = první čtení zpět na/nad prahem, za kterým glykémie zůstala
    ≥ 15 min souvisle na/nad prahem (``cgm_epizody``, Battelino 2023 tab. 4).
    ⛔ Žádná vlastní definice — jen čte ``konec_pozorovan`` / ``i_do`` z
    :func:`services.cgm_epizody.epizody_hypo` (``rows`` = ``serazena_cteni``).
    Konec nepozorován (výpadek dat > 16 min nebo konec dat) ⇒ ``None`` —
    ⛔ nikdy krátké zotavení (DK11: chybějící ≠ číslo).
    🪤 Dřív (M183, `_add_recovery_times`): od NADIRU ke 2 čtením ≥ 4,0 ⇒
    konec závisel na senzoru (Dexcom 5 min × Libre 15 min) a nezačínal
    začátkem epizody.
    """
    if not ep.get("konec_pozorovan"):
        return None
    i = ep["i_do"] + 1
    if i >= len(rows):
        return None
    return round((rows[i].timestamp - ep["zacatek"]).total_seconds() / 60)


#: ⭐ B20.6: pásma rozložení doby zotavení (min) — jen popis, ⛔ bez hodnocení
#: („ideální", cílová zóna, „opožděná léčba" pryč). Klíč → horní mez (včetně).
ZOTAVENI_PASMA_B206 = (("0_15", 15), ("16_30", 30), ("31_60", 60), ("nad_60", None))


def rozlozeni_zotaveni_b206(events: list) -> dict:
    """⭐ B20.6 (3. 10. 2026, M-128): rozložení doby zotavení 0–15 / 16–30 /
    31–60 / > 60 min z ``zotaveni_min`` (:func:`zotaveni_min_b206`).

    * ``s_koncem`` = epizody s potvrzeným koncem (jen ty jsou v pásmech);
    * ``bez_konce`` = ``konec_pozorovan is False`` (výpadek nebo konec dat) ⇒
      do pásem se ⛔ nepočítají, report je ukáže zvlášť (NOC-REP-03);
    * ``nezname`` = příhoda bez obou údajů (payload ze starší verze) ⇒ také
      zvlášť, nic nezmizí potichu (DK11).
    """
    out = {k: 0 for k, _ in ZOTAVENI_PASMA_B206}
    out.update({"s_koncem": 0, "bez_konce": 0, "nezname": 0})
    for e in events or []:
        if not isinstance(e, dict):
            continue
        z = e.get("zotaveni_min")
        if z is not None:
            out["s_koncem"] += 1
            for k, mez in ZOTAVENI_PASMA_B206:
                if mez is None or z <= mez:
                    out[k] += 1
                    break
        elif e.get("konec_pozorovan") is False:
            out["bez_konce"] += 1
        else:
            out["nezname"] += 1
    return out


def statistika_zotaveni_d1(events: list) -> dict:
    """⭐ D1-1 (3. 10. 2026, N3-B20.6-2): souhrn doby zotavení z JEDNÉ definice.

    Průměr, maximum i počty stojí jen na ``zotaveni_min`` (B20.6, od ZAČÁTKU
    epizody B20.1 do POTVRZENÉHO konce) — ⛔ ne na staré ``recovery_time_min``
    (M183, od nadiru ke 2 čtením ≥ 4,0). Epizody „konec nepozorován"
    (``zotaveni_min`` None) do průměru ⛔ nepatří, počítají se zvlášť
    (``bez_konce`` / ``nezname``, DK11: chybějící ≠ číslo).
    ``slow_recoveries`` (> 45 min) zůstává JEN v datech kvůli zpětné
    kompatibilitě API — report ho ⛔ nečte (bez hodnocení, D1-1 b).
    """
    zot = [e["zotaveni_min"] for e in events or []
           if isinstance(e, dict) and e.get("zotaveni_min") is not None]
    rz = rozlozeni_zotaveni_b206(events)
    return {
        "zotaveni_definice": "b206",
        "avg_recovery_min": round(pystats.mean(zot), 1) if zot else None,
        "max_recovery_min": max(zot) if zot else None,
        "slow_recoveries": sum(1 for t in zot if t > 45),  # jen data, report nečte
        "s_koncem": rz["s_koncem"],
        "bez_konce": rz["bez_konce"],
        "nezname": rz["nezname"],
        "rozlozeni_b206": rz,
    }


def _denni_karta_hypo(epizody_dne: list, hodnoty_dne: list) -> dict:
    """⭐ B20.2 (3. 10. 2026, M-107): příznaky hypo denní karty reportu.

    * ``has_hypo`` = aspoň jedna hypo EPIZODA (B20.1: ≥ 15 min souvisle pod
      3,9), která ZAČALA v tento den (přes půlnoc ⇒ den začátku);
    * ``has_severe_hypo`` = epizoda úrovně 2 (≥ 15 min souvisle pod 3,0);
    * ``low_without_episode`` = čtení pod 3,9 bylo, epizoda ne ⇒ karta řekne
      „kratce pod 3,9 (bez epizody)" (DK11 — nic nezmizí potichu).
    🪤 Dřív ``any(v < 3.9)`` / ``any(v < 3.0)`` z jediného čtení ⇒ karta „⚠ hypo"
    i tam, kde tabulka hyp (epizody) žádné hypo neměla.
    """
    ma = bool(epizody_dne)
    return {
        "has_hypo": ma,
        "has_severe_hypo": any(e.get("level") == 2 for e in epizody_dne),
        "low_without_episode": (not ma) and any(v < 3.9 for v in hodnoty_dne),
    }


#: ⭐ NOC-REP-07 (3. 10. 2026, dodělávka B20.4): MINIMUM dat pro „hypo za
#: týden měření". Frekvence se ze ZMĚŘENÉHO času přepočítává na týden (× 7 dní
#: ÷ změřené dny) — čím méně měření, tím víc jedna příhoda „nafoukne" číslo.
#: Model: 14 dní, pokrytí 5 % = 16,8 h měření, 1 epizoda ⇒ dřív „10,0 za
#: týden" (jediná náhoda vypadala jako vzorec).
#:   * ``HYPO_FREKVENCE_MIN_HODIN = 72`` — pod 3 dny (72 h) měření dá už
#:     JEDINÁ epizoda ≥ 2,3 za týden; tak krátký úsek navíc nepokryje ani
#:     rozdíl všední den / víkend. 72 h je zároveň 3 plné „dny s daty".
#:   * ``HYPO_FREKVENCE_MIN_POKRYTI_PCT = 20`` — pod 20 % pokrytí jsou 4/5
#:     období neznámé a číslo je extrapolace ×5 a víc (tady už nejde o
#:     „orientační" odhad, ale o domněnku).
#: Pod kterýmkoli z minim ⇒ ``rate_per_week = None`` + ``malo_dat = True``
#: ⇒ šablona „— (malo dat …)" s důvodem (DK11: chybějící ≠ 0). Mezi minimem
#: a 70 % pokrytí zůstává štítek „orientacni" (B20.4). Hodnoty minim jsou
#: rozhodnutí implementace (noc 3. 10. 2026) — mezinárodní konsenzus pro
#: počet příhod za týden minimum neuvádí; k potvrzení majitelem.
HYPO_FREKVENCE_MIN_HODIN = 72.0
HYPO_FREKVENCE_MIN_POKRYTI_PCT = 20.0


def hypo_frekvence_malo_dat(measured_hours: float | None,
                            pokryti_pct: float | None) -> bool:
    """⭐ NOC-REP-07: True = na „hypo za týden měření" je málo dat (viz
    ``HYPO_FREKVENCE_MIN_HODIN`` / ``HYPO_FREKVENCE_MIN_POKRYTI_PCT``).
    Jedna funkce pro výpočet i šablonu (starší data v cache klíč nemají)."""
    return (float(measured_hours or 0.0) < HYPO_FREKVENCE_MIN_HODIN
            or float(pokryti_pct or 0.0) < HYPO_FREKVENCE_MIN_POKRYTI_PCT)


def hypo_frekvence_za_tyden_mereni(pocet: int, pocet_l2: int, days: float,
                                    pokryti_pct: float) -> dict:
    """⭐ B20.4 (M-109, 2. 10. 2026): „hypo za týden MĚŘENÍ".

    frekvence = epizody (B20.1) ÷ ZMĚŘENÝ čas (dny × pokrytí časem B21.2) × 7.
    Dřív ÷ celé období ⇒ při polovičním pokrytí poloviční frekvence („1,0/týden
    ✓ splňuje cíl"). Cíle „ADA 2026 < 1/týden" a „L2 < 0,1/týden" SMAZÁNY bez
    náhrady (ADA má cíle v % času, ne v počtu epizod) — klíče ``rate_target``
    / ``l2_rate_target`` pryč. Pod 70 % pokrytí ``orientacni = True``.
    ``rate_per_week = None`` = senzor nic nezměřil ⇒ neznámé (⛔ ne 0, DK11).
    ⭐ NOC-REP-07: pod minimem dat (:func:`hypo_frekvence_malo_dat`) taky
    ``None`` a ``malo_dat = True`` (šablona napíše proč).
    """
    days = float(days or 0.0)
    pokryti_pct = float(pokryti_pct or 0.0)
    report_weeks = days / 7.0 if days > 0 else 1.0
    measured_weeks = (days * pokryti_pct / 100.0) / 7.0 if days > 0 else 0.0
    measured_hours = measured_weeks * 7.0 * 24.0
    malo_dat = hypo_frekvence_malo_dat(measured_hours, pokryti_pct)
    lze = measured_weeks > 0 and not malo_dat
    return {
        "report_weeks": round(report_weeks, 2),
        "measured_weeks": round(measured_weeks, 2),
        "measured_hours": round(measured_hours, 1),
        "coverage_pct": round(pokryti_pct, 1),
        "orientacni": pokryti_pct < 70.0,
        "malo_dat": malo_dat,
        "rate_per_week": round(pocet / measured_weeks, 1) if lze else None,
        "l2_rate_per_week": round(pocet_l2 / measured_weeks, 1) if lze else None,
    }


#: ⭐ K2 (Q-A7 A, 28. 9. 2026): nejdelší mezera mezi dvěma po sobě jdoucími
#: CGM body, přes kterou se ještě smí počítat doba zotavení z hypa. STEJNÁ
#: hranice jako AUC / epizody (`services.meal_protocol_service.METRIKY_MAX_MEZERA_MIN`,
#: O55) — shodu hlídá test, import se vědomě nedělá (router ⇏ služba jídel).
RECOVERY_MAX_GAP_MIN = 20


def _add_recovery_times(events: list, readings: list) -> None:
    """M183: Compute recovery_time_min for each hypo event (in-place mutation).
    Recovery = time from nadir to first pair of 2 consecutive CGM readings >= 4.0.

    ⭐⭐ K2 (audit 27. 9., rozhodnutí majitele 28. 9. 2026 — Q-A7 A):
    když mezi nadirem a potvrzujícím bodem (nebo mezi dvěma body při hledání)
    chybí CGM data déle než :data:`RECOVERY_MAX_GAP_MIN` minut, doba zotavení
    je NEZNÁMÁ: ``recovery_time_min = None`` + ``recovery_unknown_gap = True``.
    🪤 CO TU BYLO: 15min hypo, pak den bez dat ⇒ „zotavení 1440 min" (červeně)
    a zkreslený průměr doby zotavení s/bez léčby. Neznámé ⛔ není číslo —
    do průměrů se nepočítá, ale počet takových příhod report uvádí (DK11).
    """
    for ev in events:
        ev["recovery_time_min"] = None
        ev["recovery_unknown_gap"] = False
        # ⭐ R05 (V3-A 2026-09): kotva `recovery_time_min` = NADIR, ne začátek
        # epizody. `nadir_offset_min` = minuty od začátku epizody k nadiru —
        # bez něj nejde spočítat „od podání léčby k zotavení" (podání se měří
        # od ZAČÁTKU epizody). None = nadir nenalezen.
        ev["nadir_offset_min"] = None
    if not events or not readings:
        return
    sorted_r = sorted(readings, key=lambda r: r.timestamp)
    # PERF-FIX 2026-08-04: puvodne O(udalosti x cteni) — pro KAZDOU hypo udalost
    # se skenoval cely seznam cteni dvakrat (vyrez okna + dopredny sken od
    # zacatku). Na 90dennim reportu (54 udalosti x 108 000 cteni) to delalo
    # ~11,7 M iteraci = 9,4 s z 21 s celeho buildu — nejdrazsi jednotlive misto.
    # Nyni se okno i start dopredneho skenu najdou bisectem nad serazenymi
    # timestampy. VYSTUP JE IDENTICKY:
    #   * vyrez [bisect_left(start), bisect_right(end)) == puvodni podminka
    #     start <= ts <= end (obe meze inkluzivni);
    #   * poradi ve vyrezu je stejne jako driv (sorted je stabilni), takze
    #     min(..., key=value) vybere pri shode TENTYZ prvni nejnizsi zaznam;
    #   * bisect_right(nadir_ts) == prvni index s ts > nadir_ts, tj. presne to,
    #     co delalo puvodni `if r.timestamp <= nadir_ts: continue` (vcetne
    #     preskoceni duplicitnich timestampu rovnych nadiru).
    _rec_ts = [r.timestamp for r in sorted_r]
    for ev in events:
        start = datetime.fromisoformat(ev["start"])
        end = start + timedelta(minutes=ev["duration_min"] + 10)
        # Find nadir reading within hypo window
        _lo = bisect.bisect_left(_rec_ts, start)
        _hi = bisect.bisect_right(_rec_ts, end)
        hypo_r = [r for r in sorted_r[_lo:_hi] if r.value < 3.9]
        if not hypo_r:
            continue
        nadir_r = min(hypo_r, key=lambda r: r.value)
        nadir_ts = nadir_r.timestamp
        ev["nadir_offset_min"] = round((nadir_ts - start).total_seconds() / 60, 1)
        # Scan forward for 2 consecutive readings >= 4.0
        prev_above = False
        _prev_ts = nadir_ts
        for r in sorted_r[bisect.bisect_right(_rec_ts, nadir_ts):]:
            # ⭐ K2: mezera v datech před potvrzením zotavení ⇒ neznámé.
            if (r.timestamp - _prev_ts).total_seconds() / 60 > RECOVERY_MAX_GAP_MIN:
                ev["recovery_unknown_gap"] = True
                break
            _prev_ts = r.timestamp
            if r.value >= 4.0:
                if prev_above:
                    ev["recovery_time_min"] = round(
                        (r.timestamp - nadir_ts).total_seconds() / 60)
                    break
                prev_above = True
            else:
                prev_above = False


# ⭐⭐ B25.2 (3. 10. 2026, M-126): KORELACE POCTIVĚ S PÁSMEM NEJISTOTY.
# ⚖️ Prahy n ≥ 30 a hranice síly jsou PRAXE NAVRŽENÁ AUDITEM (ne konsenzus);
# konstanty na jednom místě. Síla jen podle 95% intervalu (Fisherova
# transformace), na BLIŽŠÍ mezi intervalu k nule:
#   interval přes nulu nebo bližší mez < 0,3 ⇒ „zatím nejisté",
#   0,3–0,5 ⇒ „slabá", 0,5–0,7 ⇒ „střední", ≥ 0,7 ⇒ „silná"
# (stejná pásma jako `report_html.correlation_strength_label`, jen místo
# „velmi slabá" je „zatím nejisté"). Hlavní box „Vzorce v tvých datech" jen
# když není „zatím nejisté" (⇒ interval neprochází nulou) A n ≥ 30 dní.
# Ostatní jdou do 🔬 „Sledujeme — zatím nejisté" (nic nezmizí potichu).
#: Minimum dní (párů) pro hlavní box.
KORELACE_MIN_N_HLAVNI = 30
#: Hranice síly na bližší mezi 95% intervalu (slabá, střední, silná).
KORELACE_HRANICE_SILY = (0.3, 0.5, 0.7)
#: z-hodnota pro 95% interval.
KORELACE_Z_95 = 1.959964
#: Minimum párů, aby se r vůbec počítalo (beze změny, dřív `_pearson` n < 8).
KORELACE_MIN_N_VYPOCET = 8


def korelace_s_nejistotou(xs: list, ys: list,
                          min_n: int = KORELACE_MIN_N_VYPOCET) -> dict:
    """⭐ B25.2 (M-126): Pearsonovo r + 95% interval (Fisherova transformace).

    Vrací ``{"r", "n", "ci_low", "ci_high", "sila", "jiste"}``:
      * ``r`` zaokrouhlené na 2 desetinná místa (``None`` = nespočítáno:
        méně než ``min_n`` párů nebo nulový rozptyl — ❔ neznámé, ne 0);
      * ``ci_low``/``ci_high`` = 95% interval (``None`` při n ≤ 3);
      * ``sila`` ∈ ``"zatim_nejiste" | "slaba" | "stredni" | "silna"``;
      * ``jiste`` = smí do hlavního boxu (síla ≠ zatím nejisté A n ≥
        :data:`KORELACE_MIN_N_HLAVNI`).
    Model runbooku: r = −0,22, n = 16 ⇒ interval −0,64 až +0,31 ⇒ zatím nejisté.
    """
    n = min(len(xs), len(ys))
    out = {"r": None, "n": n, "ci_low": None, "ci_high": None,
           "sila": "zatim_nejiste", "jiste": False}
    if n < max(min_n, 3):
        return out
    xs, ys = list(xs)[:n], list(ys)[:n]
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return out
    r = max(-1.0, min(1.0, num / (dx * dy)))
    out["r"] = round(r, 2)
    if n <= 3:
        return out
    lo, hi = interval_korelace(r, n)
    out["ci_low"], out["ci_high"] = round(lo, 2), round(hi, 2)
    out["sila"] = sila_korelace(lo, hi)
    out["jiste"] = out["sila"] != "zatim_nejiste" and n >= KORELACE_MIN_N_HLAVNI
    return out


def interval_korelace(r: float, n: int) -> tuple[float, float]:
    """⭐ B25.2: 95% interval Pearsonova r (Fisherova z-transformace), n > 3."""
    if abs(r) >= 1.0:
        return float(r), float(r)
    z = math.atanh(r)
    se = 1.0 / math.sqrt(n - 3)
    return math.tanh(z - KORELACE_Z_95 * se), math.tanh(z + KORELACE_Z_95 * se)


def sila_korelace(lo: float, hi: float) -> str:
    """⭐ B25.2: síla jen podle intervalu — bližší mez k nule proti
    :data:`KORELACE_HRANICE_SILY`; interval přes nulu ⇒ „zatím nejisté"."""
    blizsi = 0.0 if lo <= 0.0 <= hi else min(abs(lo), abs(hi))
    s1, s2, s3 = KORELACE_HRANICE_SILY
    return ("silna" if blizsi >= s3 else "stredni" if blizsi >= s2
            else "slaba" if blizsi >= s1 else "zatim_nejiste")


#: Minimum nocí pro korelaci Oura × CGM (beze změny, M300b).
OURA_KORELACE_MIN_N = 7


def oura_korelace(oura_sleep: list, daily_tir: list, daily_tdd: list) -> list[dict]:
    """⭐ B25.2 (3. 10. 2026, M-126): korelace Oura × CGM poctivě.

    * čas v rozmezí MEZINÁRODNĚ 3,9–10 (``tir_std_percent``), jen ze DNŮ
      S DATY (pokrytí ≥ :data:`DEN_S_DATY_MIN_POKRYTI_PCT`, B21.2) — 🪤 dřív
      TIR za pásmem pacienta a dny s jediným čtením;
    * každá korelace s n ≥ :data:`OURA_KORELACE_MIN_N` se UKÁŽE s r, 95%
      intervalem, n a silou (`korelace_s_nejistotou`) — 🪤 dřív jen |r| > 0,25
      (zbytek zmizel potichu) a bez intervalu;
    * popisky bez šipek „→" (šipka čte jako příčina).
    Den bez nových polí (starší data) se do korelace nebere.
    """
    tir_by_date: dict = {}
    for d in daily_tir or []:
        _t = d.get("tir_std_percent")
        _c = d.get("coverage_pct")
        if (isinstance(_t, (int, float)) and isinstance(_c, (int, float))
                and _c >= DEN_S_DATY_MIN_POKRYTI_PCT):
            tir_by_date[str(d.get("date"))] = float(_t)
    tdd_by_date = {str(d.get("date")): d.get("tdd") for d in (daily_tdd or [])
                   if isinstance(d.get("tdd"), (int, float))}

    def _dalsi(den) -> str:
        return str(den + timedelta(days=1))

    # (popisek, ikona, hodnota z noci, den cílové hodnoty, cíl, 0 je platná?)
    # 0 u skóre / tepu / HRV = nenaměřeno (jako dřív `if s.score`); teplotní
    # odchylka 0,0 je platná hodnota.
    definice = (
        ("Spánkové skóre a čas v rozmezí následující den", "\U0001f634",
         lambda s: s.score, _dalsi, tir_by_date, False),
        ("Teplota a denní dávka inzulinu", "\U0001f321️",
         lambda s: s.temperature_deviation, str, tdd_by_date, True),
        ("Klidový tep a čas v rozmezí", "\U0001f4c9",
         lambda s: s.average_heart_rate, str, tir_by_date, False),
        ("HRV a čas v rozmezí", "\U0001f49c",
         lambda s: s.average_hrv, str, tir_by_date, False),
        ("Teplota a čas v rozmezí následující den", "\U0001f321️",
         lambda s: s.temperature_deviation, _dalsi, tir_by_date, True),
    )
    out: list[dict] = []
    for label, icon, hodnota, klic_dne, cil, nula_platna in definice:
        xs, ys = [], []
        for s in oura_sleep or []:
            x = hodnota(s)
            if x is None or (x == 0 and not nula_platna):
                continue
            y = cil.get(klic_dne(s.date))
            if y is None:
                continue
            xs.append(float(x))
            ys.append(float(y))
        k = korelace_s_nejistotou(xs, ys, min_n=OURA_KORELACE_MIN_N)
        if k["r"] is None:
            continue
        out.append({"label": label, "icon": icon, **k})
    return out


#: ⭐ B25.1 (3. 10. 2026, M-124): trend HRV = průměr POSLEDNÍCH 3 NOCÍ proti
#: 7dennímu průměru (dřív jediná poslední noc ⇒ jedna špatná noc = „klesající").
HRV_TREND_NOCI = 3
#: Minimum nocí pro trend vůbec (beze změny, M300a: 5 nocí pro 7denní průměr).
HRV_TREND_MIN_NOCI = 5
#: Hranice ±15 % proti 7dennímu průměru (beze změny, M300a).
HRV_TREND_PRAH = 0.15


def hrv_trend_3_noci(hrvs: list) -> dict | None:
    """⭐ B25.1 (M-124): trend HRV z průměru posledních :data:`HRV_TREND_NOCI`
    nocí × 7denní průměr (±15 %). ``hrvs`` = noční HRV seřazené podle data
    (nejstarší první), jen naměřené hodnoty. Méně než :data:`HRV_TREND_MIN_NOCI`
    nocí ⇒ ``None`` (❔ málo dat — Wellness složku „HRV trend" vynechá,
    ⛔ nedosazuje). Vrací ``{"avg_7d", "cv_7d", "trend", "latest",
    "avg_3_noci", "n_noci"}``; ``latest`` = poslední noc (jen pro zobrazení).
    """
    h = [float(v) for v in (hrvs or []) if v]
    if len(h) < HRV_TREND_MIN_NOCI or len(h) < HRV_TREND_NOCI:
        return None
    h7 = h[-7:]
    avg7 = pystats.mean(h7)
    cv = (round(pystats.stdev(h7) / avg7 * 100, 1)
          if avg7 > 0 and len(h7) >= 3 else 0)
    avg3 = pystats.mean(h[-HRV_TREND_NOCI:])
    trend = ("klesajici" if avg3 < avg7 * (1 - HRV_TREND_PRAH)
             else "stoupajici" if avg3 > avg7 * (1 + HRV_TREND_PRAH)
             else "stabilni")
    return {"avg_7d": round(avg7, 1), "cv_7d": cv, "trend": trend,
            "latest": round(h[-1], 1), "avg_3_noci": round(avg3, 1),
            "n_noci": HRV_TREND_NOCI}


def po_snidani_popis(jidla: list) -> dict:
    """⭐ B25.4 (3. 10. 2026, M-129): POPIS ranního bloku místo „možné příčiny".

    Dřív v textu TAR bloku „Ráno": „Možné souvislosti: dawn fenomén, bolus ke
    snídani" (dřív ještě „nedostatečný/zpožděný bolus") ⇒ rada se směrem
    dávky. Nově jen čísla: medián vrcholu glykémie po snídani, medián času
    vrcholu a počet dní.

    ``jidla`` = trojice ``(čas jídla aware, vrchol mmol/l | None, minuta
    vrcholu | None)`` z ČISTÝCH odezev jídel (``MealResponse.is_clean``).
    „Snídaně" = PRVNÍ jídlo dne v ranním bloku (``denni_okna.BLOKY_DNE``
    „rano", 06–12 lokálně). Jídlo bez vrcholu se nepočítá (neznámé ≠ 0).
    Vrací ``{"dni", "median_vrchol", "median_min"}``; bez dat ``dni = 0``
    a čísla ``None``.
    """
    _od, _do = next((od, do) for k, _p, od, do in denni_okna.BLOKY_DNE if k == "rano")
    po_dnech: dict = {}
    for ts, vrchol, minuta in jidla:
        if ts is None or vrchol is None:
            continue
        lt = to_local(ts)
        if not (_od <= lt.hour < _do):
            continue
        d = lt.date()
        if d not in po_dnech or lt < po_dnech[d][0]:
            po_dnech[d] = (lt, float(vrchol), minuta)
    if not po_dnech:
        return {"dni": 0, "median_vrchol": None, "median_min": None}
    vrcholy = [v for _lt, v, _m in po_dnech.values()]
    minuty = [float(m) for _lt, _v, m in po_dnech.values() if m is not None]
    return {
        "dni": len(po_dnech),
        "median_vrchol": round(pystats.median(vrcholy), 1),
        "median_min": round(pystats.median(minuty)) if minuty else None,
    }


# ⭐⭐ B25.3 (3. 10. 2026, M-127 + dotaz majitele 11.9): RANNÍ VZESTUP —
# jedno okno pro detekci, korelaci i text. Okno od 03:00 do PROBUZENÍ (je-li
# známé z wearables, nejpozději 10:00), jinak do prvního jídla / dávky,
# nejpozději 07:00. Den se počítá jen bez jídla, rychlé dávky a záchrany
# v okně a bez nočního hypa 00:00–04:00 (B20.1 — vyloučí „odraz po hypu").
# 🪤 Dřív tři různá okna (04–08 × 02–04, 06–08 × 02–04, text ~05–08) a průměr
# VŠECH dní včetně snídaně a bolusu ⇒ „Dawn fenomén detekován" ze snídaně.
RANNI_VZESTUP_OD_HODINY = 3
#: Bez známého probuzení končí okno nejpozději v 07:00.
RANNI_VZESTUP_DO_BEZ_PROBUZENI = 7
#: Se známým probuzením nejpozději v 10:00.
RANNI_VZESTUP_DO_S_PROBUZENIM = 10
#: Okno kratší než 2 h ⇒ den se nepočítá.
RANNI_VZESTUP_MIN_OKNO_MIN = 120
#: Noční hypo (začátek epizody B20.1) 00:00–04:00 ⇒ den se nepočítá.
RANNI_VZESTUP_HYPO_DO_HODINY = 4
#: Hodnota na kraji okna = průměr CGM v prvních / posledních 15 min okna.
RANNI_VZESTUP_KRAJ_MIN = 15
#: „Od probuzení do prvního jídla" jen když jídlo přišlo ≥ 30 min po probuzení.
RANNI_VZESTUP_PO_PROBUZENI_MIN_MIN = 30
#: Do kdy se hledá první jídlo po probuzení (lokální hodina, exkluzivně).
RANNI_VZESTUP_PRVNI_JIDLO_DO_HODINY = 13
#: Příznak „opakovaný vzestup" (pro vzorec a souvislost TAR): medián nad
#: 1,5 mmol/l (beze změny proti dřívějšímu prahu) a aspoň 3 dny.
RANNI_VZESTUP_PRAH_MMOL = 1.5
RANNI_VZESTUP_MIN_DNI = 3


def vyber_cas_probuzeni(spanky: list, den, tz=None):
    """⭐ B25.3: čas probuzení pro lokální ``den`` z kandidátů spánku.

    ``spanky`` = ``[(začátek aware | None, konec aware, zdroj)]`` z libovolných
    wearables (univerzálně — podle dat, ne podle jména). Bere se spánek, který
    KONČÍ v daném dni mezi 03:00 a 12:00; víc kandidátů ⇒ přednost má ten,
    který pokrývá 03:00, pak delší. Nic ⇒ ``None`` (❔ neznámé).
    """
    tz = tz or _report_tz_var.get()
    t3 = datetime(den.year, den.month, den.day, RANNI_VZESTUP_OD_HODINY, tzinfo=tz)
    t12 = datetime(den.year, den.month, den.day, 12, tzinfo=tz)
    kandidati = []
    for zac, kon, _zdroj in spanky or []:
        if kon is None:
            continue
        if kon.tzinfo is None:
            kon = kon.replace(tzinfo=timezone.utc)
        if zac is not None and zac.tzinfo is None:
            zac = zac.replace(tzinfo=timezone.utc)
        if not (t3 < kon <= t12):
            continue
        pokryva = zac is not None and zac <= t3
        delka = (kon - zac).total_seconds() if zac is not None else 0.0
        kandidati.append((pokryva, delka, kon))
    if not kandidati:
        return None
    kandidati.sort(key=lambda k: (k[0], k[1]), reverse=True)
    return kandidati[0][2]


async def casy_probuzeni(db, user_id: int, od_den, do_den) -> dict:
    """⭐ B25.3: ``{lokální den: čas probuzení}`` z dostupných wearables.

    Zdroje podle toho, JAKÁ data jsou:
      * Oura: ``oura_daily_sleep.bedtime_start`` / ``bedtime_end`` (ukládá se);
      * Health Connect: dnes jen délky spánku, konec spánku se neukládá
        (sloupec ``health_connect_daily.sleep_end`` = migrace + mobil,
        NOC-PRESKOCENO B25-3) ⇒ zatím nic;
      * Garmin přes widget: spánek nejde (známé omezení).
    Budoucí wearable se jen přidá jako další kandidát do
    :func:`vyber_cas_probuzeni`. Chyba ⇒ ``{}`` (okno pak končí jídlem /
    dávkou / 07:00 — ⛔ nic se nevymýšlí).
    """
    from models.oura_daily_sleep import OuraDailySleep
    rows = (await db.execute(
        select(OuraDailySleep.date, OuraDailySleep.bedtime_start, OuraDailySleep.bedtime_end)
        .where(OuraDailySleep.user_id == user_id,
               OuraDailySleep.date >= od_den - timedelta(days=1),
               OuraDailySleep.date <= do_den + timedelta(days=1),
               OuraDailySleep.bedtime_end.isnot(None)))).fetchall()
    kandidati_po_dnech: dict = defaultdict(list)
    for _d, zac, kon in rows:
        kandidati_po_dnech[to_local(kon).date()].append((zac, kon, "oura"))
    out = {}
    for den, kand in kandidati_po_dnech.items():
        if od_den <= den <= do_den:
            t = vyber_cas_probuzeni(kand, den)
            if t is not None:
                out[den] = t
    return out


async def cas_probuzeni(db, user_id: int, den):
    """⭐ B25.3 (runbook: ``cas_probuzeni(user_id, den)``): čas konce nočního
    spánku v lokální ``den``, nebo ``None``."""
    return (await casy_probuzeni(db, user_id, den, den)).get(den)


def _aware_utc(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts


def ranni_vzestup(cgm_rows: list, udalosti: list, probuzeni: dict | None = None,
                  hypo_zacatky: list | None = None) -> dict:
    """⭐ B25.3 (M-127): ranní vzestup glykémie 3:00 → probuzení, jen dny bez jídla.

    ``cgm_rows`` = objekty s ``timestamp`` a ``value`` (vybraný senzor,
    B24.0 a); ``udalosti`` = časy jídel, RYCHLÝCH dávek a záchranných
    sacharidů; ``probuzeni`` = ``{lokální den: čas probuzení}``
    (:func:`casy_probuzeni`); ``hypo_zacatky`` = začátky epizod < 3,9 (B20.1).

    Výsledek: ``dni`` (počet započtených dní), ``median`` / ``min`` / ``max``
    vzestupu (mmol/l), ``po_dnech`` {ISO den: vzestup} (pro korelaci se
    spánkem — TÉŽ okno), ``konec_okna`` (kolikrát skončilo probuzením /
    jídlem či dávkou / limitem 07:00), ``vyrazeno`` (proč dny vypadly),
    ``od_probuzeni`` ({dni, median} — 🔬 popis od probuzení do prvního
    jídla). Zpětně kompatibilní klíče ``detected`` / ``avg_rise`` /
    ``baseline`` / ``dawn_avg`` (medián, ne průměr všech dní).
    """
    tz = _report_tz_var.get()
    probuzeni = probuzeni or {}
    ud = sorted(_aware_utc(t) for t in (udalosti or []) if t is not None)
    hypa = [_aware_utc(t) for t in (hypo_zacatky or []) if t is not None]
    po_dnech_cgm: dict = defaultdict(list)
    for r in cgm_rows or []:
        ts = _aware_utc(r.timestamp)
        po_dnech_cgm[ts.astimezone(tz).date()].append((ts, float(r.value)))

    def _prumer(body, od, do):
        v = [x for t, x in body if od <= t < do]
        return sum(v) / len(v) if v else None

    kraj = timedelta(minutes=RANNI_VZESTUP_KRAJ_MIN)
    vzestupy: dict = {}
    zacatky, konce, od_prob = [], [], []
    konec_okna = {"probuzeni": 0, "jidlo_davka": 0, "limit": 0}
    vyrazeno = {"jidlo_v_okne": 0, "nocni_hypo": 0, "kratke_okno": 0, "chybi_data": 0}
    for den in sorted(po_dnech_cgm):
        body = sorted(po_dnech_cgm[den])
        s = datetime(den.year, den.month, den.day, RANNI_VZESTUP_OD_HODINY, tzinfo=tz)
        pul = datetime(den.year, den.month, den.day, 0, tzinfo=tz)
        lim7 = datetime(den.year, den.month, den.day, RANNI_VZESTUP_DO_BEZ_PROBUZENI, tzinfo=tz)
        lim10 = datetime(den.year, den.month, den.day, RANNI_VZESTUP_DO_S_PROBUZENIM, tzinfo=tz)
        wake = probuzeni.get(den)
        wake = _aware_utc(wake) if wake is not None else None
        i0 = bisect.bisect_left(ud, s)
        if wake is not None and wake > s:
            konec, zdroj = min(wake, lim10), "probuzeni"
            if i0 < len(ud) and ud[i0] < konec:
                vyrazeno["jidlo_v_okne"] += 1
                continue
        else:
            wake = None
            prvni = ud[i0] if i0 < len(ud) and ud[i0] < lim7 else None
            konec, zdroj = (prvni, "jidlo_davka") if prvni is not None else (lim7, "limit")
        if any(pul <= h < pul + timedelta(hours=RANNI_VZESTUP_HYPO_DO_HODINY) for h in hypa):
            vyrazeno["nocni_hypo"] += 1
            continue
        if (konec - s).total_seconds() / 60.0 < RANNI_VZESTUP_MIN_OKNO_MIN:
            vyrazeno["kratke_okno"] += 1
            continue
        v0 = _prumer(body, s, s + kraj)
        v1 = _prumer(body, konec - kraj, konec)
        if v0 is None or v1 is None:
            vyrazeno["chybi_data"] += 1
            continue
        vzestupy[den.isoformat()] = round(v1 - v0, 2)
        zacatky.append(v0)
        konce.append(v1)
        konec_okna[zdroj] += 1
        # 🔬 Od probuzení do prvního jídla (popis, bez výkladu).
        if wake is not None:
            j = bisect.bisect_left(ud, wake)
            do13 = datetime(den.year, den.month, den.day,
                            RANNI_VZESTUP_PRVNI_JIDLO_DO_HODINY, tzinfo=tz)
            if j < len(ud) and ud[j] < do13 and (
                    ud[j] - wake).total_seconds() / 60.0 >= RANNI_VZESTUP_PO_PROBUZENI_MIN_MIN:
                w0 = _prumer(body, wake, wake + kraj)
                w1 = _prumer(body, ud[j] - kraj, ud[j])
                if w0 is not None and w1 is not None:
                    od_prob.append(w1 - w0)
    hodnoty = list(vzestupy.values())
    med = round(pystats.median(hodnoty), 2) if hodnoty else None
    return {
        "okno": "03:00-probuzeni",
        "dni": len(hodnoty),
        "median": med,
        "min": round(min(hodnoty), 2) if hodnoty else None,
        "max": round(max(hodnoty), 2) if hodnoty else None,
        "po_dnech": vzestupy,
        "konec_okna": konec_okna,
        "vyrazeno": vyrazeno,
        "od_probuzeni": {"dni": len(od_prob),
                         "median": round(pystats.median(od_prob), 2) if od_prob else None},
        # zpětná kompatibilita (vzorec, souvislost TAR, šablona)
        "detected": bool(med is not None and len(hodnoty) >= RANNI_VZESTUP_MIN_DNI
                         and med > RANNI_VZESTUP_PRAH_MMOL),
        "avg_rise": med if med is not None else 0.0,
        "baseline": round(pystats.median(zacatky), 2) if zacatky else 0.0,
        "dawn_avg": round(pystats.median(konce), 2) if konce else 0.0,
    }


def detect_dawn_phenomenon(readings: list) -> dict:
    """⚠️ ZASTARALÉ (⭐ B25.3, 3. 10. 2026): report počítá ranní vzestup přes
    :func:`ranni_vzestup` (jedno okno 3:00 → probuzení, jen dny bez jídla).
    Funkce zůstává jen kvůli testu časové zóny; ⛔ nepoužívat v reportu.

    Dawn phenomenon: CGM rise 04:00-08:00 vs baseline 02:00-04:00.
    AUDIT-FIX 2026-07 (kap. 1 timezone): okna z PRAZSKE hodiny, ne UTC —
    dawn efekt je vazany na lokalni biologicky cas pacienta.
    """
    dawn, base = [], []
    for r in readings:
        h = to_local(r.timestamp).hour if hasattr(r.timestamp, "hour") else 0
        if 4 <= h < 8:
            dawn.append(r.value)
        elif 2 <= h < 4:
            base.append(r.value)
    if not dawn or not base:
        return {"detected": False, "avg_rise": 0.0, "baseline": 0.0, "dawn_avg": 0.0}
    b = pystats.mean(base)
    d = pystats.mean(dawn)
    rise = d - b
    return {"detected": rise > 1.5, "avg_rise": round(rise, 2),
            "baseline": round(b, 2), "dawn_avg": round(d, 2)}


#: ⭐ D8-6 (6. 10. 2026, S5-85): karta „Hypoglykémie v noci" — aspoň 3 hypo,
#: aspoň 2 noční a podíl nočních ≥ 40 % (pravidlo GlucoBite, hodnoty beze změny).
NOCNI_HYPO_MIN_CELKEM_D86 = 3
NOCNI_HYPO_MIN_NOCNICH_D86 = 2
NOCNI_HYPO_PODIL_D86 = 0.4


def _detect_patterns(advanced: dict, *, age_group: str | None = None) -> list[dict]:
    """2026-07: Rozpozná opakující se vzorce v datech a vrátí je jako seznam
    vysvětlujících karet pro report (box "Vzorce v tvých datech"). Čte JEN z už
    spočítaného ``advanced`` dictu — čistá funkce volaná z obou builderů.
    Každý vzorec = {icon, title, text, tone}; tone: 'info' | 'good' | 'watch'.
    Prahy jsou orientační a box je POPISNÝ, ne diagnostický — cílem je vysvětlit
    lékaři, co za čísly stojí (např. proč je vysoký podíl 'korekcí').

    ⭐ D3-1 (4. 10. 2026): ``age_group`` = :func:`vekova_skupina` pacienta.
    Předává se parametrem, protože ``advanced["user_profile"]`` v době volání
    ještě neexistuje. ``None`` (starší volání) ⇒ standardní cíl.
    """
    out: list[dict] = []

    bb = advanced.get("basal_bolus") or {}
    corr_ratio = bb.get("correction_ratio") or 0
    corr_avg = bb.get("correction_avg_u") or 0
    corr_cnt = bb.get("correction_bolus_count") or 0
    corr_succ = bb.get("correction_success_rate")
    corr_over = bb.get("correction_overshoot_count") or 0

    # 1) Časté malé korekce — vysvětluje vysoký podíl "korekcí" (uživatelův styl).
    # ⭐ D8-5 (6. 10. 2026, S5-83 / T-22): ⛔ „— ne o chybu v datech ani
    # o nezaznamenaná jídla" (appka to neověřuje). S5-123 / T-29: k úspěšnosti
    # korekcí definice podle `vyhodnot_korekce_b241` (konec v 3,9–10,0 za
    # 30 min – 3 h; čísla z STD_TIR_* a KOREKCE_OKNO_*). Prahy beze změny.
    if corr_ratio >= 40 and 0 < corr_avg <= 3.5 and corr_cnt >= 15:
        _succ = (_tr("report.d8.korekce_uspesnost", rate=corr_succ,
                     low=_mmol_d85(STD_TIR_LOW), high=_mmol_d85(STD_TIR_HIGH),
                     od=int(KOREKCE_OKNO_OD.total_seconds() // 60),
                     do=int(KOREKCE_OKNO_DO.total_seconds() // 3600))
                 if isinstance(corr_succ, (int, float)) and corr_succ else "")
        out.append({
            "icon": "&#128137;", "tone": "info",
            "title": _tr("report.pattern.small_corrections.title"),
            "text": _tr(
                "report.d8.male_korekce_text", ratio=corr_ratio,
                average=corr_avg, count=corr_cnt, success=_succ),
        })

    # 2) Hypoglykemie v noci.
    # ⭐ D8-5 (6. 10. 2026, S5-85 / T-25): titulek „Hypoglykemie hlavně v noci"
    # → „N z M hypoglykémií v noci" (⛔ „hlavně" — práh 40 % to netvrdí).
    # Práh (≥ 3 hypo, ≥ 2 noční, ≥ 40 %) beze změny (štítek řeší D8-6).
    # ⭐ D8-6 (6. 10. 2026, rozhodnutí 4, S5-85): práh z konstant (hodnoty
    # beze změny) a za textem „Práh zjištění … (pravidlo GlucoBite)".
    hypo_cnt = advanced.get("hypo_count") or 0
    hypo_noc = advanced.get("hypo_nocturnal") or 0
    if (hypo_cnt >= NOCNI_HYPO_MIN_CELKEM_D86 and hypo_noc >= NOCNI_HYPO_MIN_NOCNICH_D86
            and hypo_noc / hypo_cnt >= NOCNI_HYPO_PODIL_D86):
        out.append({
            "icon": "&#127769;", "tone": "watch",
            "title": _tr("report.d8.nocni_hypo_titulek", night=hypo_noc, total=hypo_cnt),
            "text": _tr(
                "report.pattern.night_hypo.text", night=hypo_noc,
                total=hypo_cnt, percent=hypo_noc / hypo_cnt * 100)
            + _tr("report.d8.nocni_hypo_prah", share=round(NOCNI_HYPO_PODIL_D86 * 100),
                  night=NOCNI_HYPO_MIN_NOCNICH_D86, total=NOCNI_HYPO_MIN_CELKEM_D86),
        })

    # 2b) FB-F2: časově rozlišený bazál ↔ noční TBR (hypotéza H1). Bazál je
    # klinické dávkování → čistě informativní karta, „k diskusi s lékařem".
    # Ukáže se JEN když je noční TBR (00–06 h) na cíli nebo nad ním a je dost bazálu.
    # ⭐ D3-1 (4. 10. 2026, K-D2-1): cíl z JEDINÉ tabulky SEMAFOR_PRAHY_B207
    # (`pod_3_9` 4 %, od 65 let `pod_3_9_65` 1 %), porovnání ≥ cíl jako tabulka.
    # Dřív natvrdo `>= 4.0` i pro 65+ (text „cíl < 4 %").
    _bn_senior = age_group == "senior"
    _bn_cil = SEMAFOR_PRAHY_B207["pod_3_9_65" if _bn_senior else "pod_3_9"]
    _bn = advanced.get("basal_nocturnal") or {}
    _bn_tbr = _bn.get("noc_tbr")
    if _bn.get("has_basal") and isinstance(_bn_tbr, (int, float)) and _bn_tbr >= _bn_cil:
        _bn_mh = _bn.get("med_hour")
        _bn_cl = _bn.get("time_clusters") or []
        if isinstance(_bn_mh, (int, float)):
            _bn_hh = f"{int(_bn_mh) % 24:02d}:00"
        elif _bn_cl:
            # R06: bez jednoho typického času (např. 08:00 a 20:00) ⇒ vyjmenovat
            # časy, ⛔ ne vymýšlet průměr „ve 14:00".
            _bn_hh = " / ".join(f"{int(h):02d}:00" for h in _bn_cl)
        else:
            _bn_hh = "?"
        _bn_upd = _bn.get("units_per_day") or 0
        _bn_sp = _bn.get("spread_h")
        if _bn_sp is None:
            # R06: rozptyl kolem neexistujícího středu nemá smysl ⇒ bez věty
            # o (ne)pravidelnosti.
            _bn_consist = ""
        elif _bn_sp >= 3:
            # ⭐ D8-5 (6. 10. 2026, S5-82 / T-22): jen „Čas aplikace bazálu
            # kolísá ±X h." (⛔ „zvyšuje riziko nočních výkyvů"). Práh 3 h beze změny.
            _bn_consist = _tr("report.d8.bazal_cas_kolisa", spread=_bn_sp)
        else:
            _bn_consist = _tr("report.pattern.basal_regular")
        _bn_cil_txt = _tr(
            "report.d3.basal_hypo_cil_65" if _bn_senior else "report.d3.basal_hypo_cil",
            cil=_fmt_units(_bn_cil, locale=_report_locale_var.get()))
        out.append({
            "icon": "&#128137;", "tone": "watch",
            "title": _tr("report.pattern.basal_hypo.title"),
            # ⭐ D8-5 (6. 10. 2026, zbytek D6-4a): ⛔ „jestli s nočními hypo
            # souvisí načasování nebo dávka bazálu — sám dávku neupravuj"
            # (jmenuje dávku) → „Noční hypoglykémie probrat s lékařem."
            "text": _tr(
                "report.d8.bazal_hypo_text", tbr=_bn_tbr,
                hour=_bn_hh, units=_bn_upd, consistency=_bn_consist,
                cil=_bn_cil_txt),
        })

    # 3) Dawn fenomén — ranní vzestup bez jídla.
    # ⭐ B25.3 (3. 10. 2026, M-127): okno 3:00 → probuzení, jen dny bez jídla
    # (`ranni_vzestup`); medián a počet dní. Starší data bez `dni` ⇒ bez čísel.
    dawn = advanced.get("dawn") or {}
    if dawn.get("detected"):
        _amp = dawn.get("median", dawn.get("avg_rise"))
        _amp_dni = dawn.get("dni")
        _amp_txt = (_tr("report.pattern.dawn_amplitude", rise=_amp, days=_amp_dni)
                    if isinstance(_amp, (int, float)) and isinstance(_amp_dni, int) else "")
        out.append({
            "icon": "&#127749;", "tone": "watch",
            "title": _tr("report.pattern.dawn.title"),
            # ⭐ D8-6 (6. 10. 2026, rozhodnutí 4, S5-84): práh 1,5 mmol/L / 3 dny
            # beze změny (`RANNI_VZESTUP_*`), za textem štítek „pravidlo GlucoBite"
            # (L1-34 dokládá jev, ne číslo 1,5).
            "text": _tr("report.pattern.dawn.text", amplitude=_amp_txt)
            + _tr("report.d8.dawn_prah", threshold=_mmol_d85(RANNI_VZESTUP_PRAH_MMOL),
                  days=RANNI_VZESTUP_MIN_DNI),
        })

    # 4) Hypo po korekci.
    # ⭐ D6-4b (5. 10. 2026, S5-18): ⛔ „Překorigování vede k hypo" / „korekce
    # nejspíš skončila hypoglykemií (překorigování)" — tvrzení o příčině. Popis
    # dat (`correction_overshoot_count` = hypo epizoda 30 min – 3 h po korekci bez
    # jídla, `vyhodnot_korekce_b241`) + „probrat s lékařem". Práh ≥ 3 beze změny.
    if corr_over >= 3:
        out.append({
            "icon": "&#9888;", "tone": "watch",
            "title": _tr("report.pattern.hypo_po_korekci_d6.title"),
            "text": _tr("report.pattern.hypo_po_korekci_d6.text", count=corr_over,
                        hodin=int(KOREKCE_OKNO_DO.total_seconds() // 3600)),
        })

    # 5) FB-R9: inzulin ve dnech s nižším Wellness Score (dřív „reaktivní dávkování").
    # ⭐ D6-4b (5. 10. 2026, S5-17): ⛔ „Ve dnech s horší glykemií … nižší průměr to
    # nepřináší — spíš víc výkyvů. Typický vzorec honění výkyvů … Spíš popis stylu
    # než problém." (horší glykémie = ve skutečnosti Wellness < 60 vč. spánku a HRV;
    # „víc výkyvů" se nepočítá). Popis dat podle metody (`ir_method`, §14.2a):
    # `tdd_fallback` = průměrná DENNÍ dávka; `tdd_per_meal_auc` (i starší payload
    # bez `ir_method`) = TDD ÷ součet AUC čistých jídel dne ⇒ ⛔ „denní dávka",
    # jen „inzulin na jednotku plochy pod křivkou po jídlech". Práh ≥ 15 beze změny.
    ir = advanced.get("ir_modifier_data") or {}
    ir_mod = ir.get("ir_modifier")
    if isinstance(ir_mod, (int, float)) and ir_mod >= 15:
        _rd_corr = (_tr("report.pattern.reactive_suffix", ratio=corr_ratio)
                    if corr_ratio >= 40 else "")
        _rd_klic = ("report.pattern.wellness_davka_d6.text_tdd"
                    if ir.get("ir_method") == "tdd_fallback"
                    else "report.pattern.wellness_davka_d6.text_auc")
        out.append({
            "icon": "&#128200;", "tone": "info",
            "title": _tr("report.pattern.wellness_davka_d6.title"),
            # prah 60 = hranice skupin dnů v M181 (`score >= 60` / `< 60`).
            "text": _tr(_rd_klic, prah=60, modifier=ir_mod, suffix=_rd_corr),
        })

    # 6) FB-R6: ostrá hypo okna podle hodiny dne (noc + poledne) — 4h bloky je ředí.
    _hh = advanced.get("hypo_hours") or []
    if len(_hh) >= 2:
        _hh_txt = ", ".join(f"{h}:00 ({p:.0f}%)" for h, p in _hh[:3])
        out.append({
            "icon": "&#128347;", "tone": "watch",
            "title": _tr("report.pattern.hypo_hours.title"),
            # ⭐ D8-5 (6. 10. 2026, S5-126 / T-22): ⛔ „(typicky noc 00–02h
            # a poledne 12–13h)" — natvrdo, ne z dat pacienta.
            "text": _tr("report.d8.hypo_hodiny_text", hours=_hh_txt),
        })

    # 7–10) FB-R5/R7/R8/R10: den-na-den + týdenní korelace (Fable fáze 2).
    # ⭐ B25.2 (3. 10. 2026, M-126): KAŽDÁ spočítaná korelace se ukáže —
    # do hlavního boxu jen „jistá" (`korelace_s_nejistotou`: síla ≠ zatím
    # nejisté a n ≥ 30), ostatní s příznakem ``sledujeme`` (šablona je dá do
    # 🔬 „Sledujeme — zatím nejisté" s r, intervalem a n). ⛔ Dřív práh |r|
    # ≥ 0,2 a kauzální titulky („HRV předpovídá…", „opožděné po-výkonové
    # hypo", „Rozhoduje kvalita spánku", „čekej horší kontrolu").
    _fc = advanced.get("fable_corr") or {}
    for _klic, _icon, _tkey, _jednotka in (
            ("hrv_next_tbr", "&#10084;", "hrv", "days"),
            ("steps_next_tbr", "&#127939;", "steps", "days"),
            ("weekly_hrv_cv", "&#128202;", "weekly", "weeks"),
            ("sleepsc_cv", "&#128564;", "sleep", "days")):
        _k = _fc.get(_klic) or {}
        if not isinstance(_k.get("r"), (int, float)):
            continue
        _n = int(_k.get("n") or 0)
        _vals = {"r": _k["r"]}
        if _tkey in ("hrv", "steps"):
            _vals["days"] = _n
        elif _tkey == "weekly":
            _vals["weeks"] = _n
        _txt = _tr(f"report.pattern.{_tkey}.text", **_vals)
        if _k.get("ci_low") is not None and _k.get("ci_high") is not None:
            _txt += _tr("report.pattern.b25.interval",
                        lo=_k["ci_low"], hi=_k["ci_high"],
                        sila=_tr(f"report.pattern.b25.sila.{_k.get('sila', 'zatim_nejiste')}"))
        out.append({
            "icon": _icon, "tone": "info",
            "title": _tr(f"report.pattern.{_tkey}.title"),
            "text": _txt,
            # ⭐ B25.2: data pro 🔬 seznam „Sledujeme" (šablona).
            "sledujeme": not bool(_k.get("jiste")),
            "korelace": {"r": _k["r"], "n": _n, "jednotka": _jednotka,
                         "ci_low": _k.get("ci_low"), "ci_high": _k.get("ci_high"),
                         "sila": _k.get("sila", "zatim_nejiste")},
        })

    return out


# ⭐⭐ B21.3 (2. 10. 2026, M-138): KOLIK DAT STAČÍ NA „VZOREC" — všechny
# konstanty na jednom místě. Dřív prahy v POČTU ČTENÍ (≥ 20 čtení v hodině,
# ≥ 180 nočních čtení = 3 h Libre / 15 h Dexcom) ⇒ jediná noc s hypem
# 03:00–03:40 z minutového Libre dala „ostré hypo okno 3:00 (67 %)".
# ⚖️ 3 dny / polovina dní jsou PRAXE NAVRŽENÁ AUDITEM, ne konsenzus.
#: Vzorec = událost aspoň ve 3 RŮZNÝCH kalendářních dnech.
VZOREC_MIN_RUZNYCH_DNI = 3
#: … a v té hodině ≥ 70 % pokrytí (čas, `gs.pokryti_casem`) …
VZOREC_MIN_POKRYTI_HODINY_PCT = 70.0
#: … aspoň v polovině dní období.
VZOREC_PODIL_DNI_S_POKRYTIM = 0.5
#: Noční čas pod 3,9 u bazálu: aspoň 3 noci s ≥ 70 % pokrytím noci 00:00–05:59.
NOC_MIN_NOCI_S_DATY = 3
NOC_MIN_POKRYTI_PCT = 70.0
NOC_KONEC_HODINA = denni_okna.NOC[1]  # noc = 00:00–05:59 (B20.2, jedna konstanta)


def _pokryti_useku_pct(ts_list, od_local: datetime, do_local: datetime) -> float:
    """B21.3: % času úseku ``[od, do)`` (lokální aware) pokrytého CGM
    (`gs.pokryti_casem`, oříznuto na úsek)."""
    a = od_local.astimezone(timezone.utc)
    b = do_local.astimezone(timezone.utc)
    delka = (b - a).total_seconds() / 60.0
    if delka <= 0:
        return 0.0
    pokryto, _r = gs.pokryti_casem(ts_list, okno=(a, b))
    return 100.0 * pokryto / delka


def _hypo_hours_from_cgm(cgm_rows, to_local, period_days: int | None = None) -> list:
    """FB-R6: TBR (% <3.9) podle hodiny dne (Praha). Vrátí hodiny s TBR>=10 %,
    seřazené sestupně — odhalí ostrá hypo okna (noc, poledne),
    která 4hodinové bloky v reportu ředí.

    ⭐ B21.3 (2. 10. 2026, M-138): hodina je „vzorec" jen když (a) hodnota
    pod 3,9 v ní byla aspoň ve ``VZOREC_MIN_RUZNYCH_DNI`` (3) různých dnech a
    (b) hodina měla ≥ 70 % pokrytí aspoň v polovině dní období
    (``period_days``; ``None`` ⇒ počet dní s daty). TBR hodiny je vážený
    ČASEM (B21.1). Dřív stačilo ≥ 20 čtení (= 20 min Libre jediné noci).
    """
    rows = [r for r in cgm_rows if r.value is not None and r.timestamp is not None]
    vahy = gs.vahy_casem([r.timestamp for r in rows])
    by_hour: dict = {}
    hypo_dny: dict = {}
    ts_den_hodina: dict = {}
    for r, w in zip(rows, vahy):
        lt = to_local(r.timestamp)
        h = lt.hour
        c = by_hour.setdefault(h, [0.0, 0.0])
        c[1] += w
        if r.value < 3.9:
            c[0] += w
            hypo_dny.setdefault(h, set()).add(lt.date())
        klic = (lt.date(), h)
        if klic not in ts_den_hodina:
            ts_den_hodina[klic] = (lt.replace(minute=0, second=0, microsecond=0), [])
        ts_den_hodina[klic][1].append(r.timestamp)
    dny_s_pokrytim: dict = {}
    for (_d, h), (zac, ts_list) in ts_den_hodina.items():
        if _pokryti_useku_pct(ts_list, zac, zac + timedelta(hours=1)) >= VZOREC_MIN_POKRYTI_HODINY_PCT:
            dny_s_pokrytim[h] = dny_s_pokrytim.get(h, 0) + 1
    if period_days is None:
        period_days = len({d for (d, _h) in ts_den_hodina})
    min_dni_s_pokrytim = VZOREC_PODIL_DNI_S_POKRYTIM * max(0, period_days)
    hours = [(h, round(100.0 * c[0] / c[1], 1)) for h, c in by_hour.items()
             if c[1] > 0 and c[0] / c[1] >= 0.10
             and len(hypo_dny.get(h, ())) >= VZOREC_MIN_RUZNYCH_DNI
             and dny_s_pokrytim.get(h, 0) >= min_dni_s_pokrytim]
    return sorted(hours, key=lambda x: -x[1])[:5]


#: R06: minimální délka výsledného vektoru (0–1) časů dávek, aby šlo mluvit
#: o JEDNOM typickém čase. 0,5 ≈ dávky soustředěné zhruba do ±5 h; dvě stejně
#: velké skupiny 08:00 / 20:00 dají ~0.
BASAL_TYPICAL_MIN_R = 0.5


def _circular_typical_hour(hours: list) -> dict:
    """R06: typický čas (0–24 h) po kruhu + rozptyl + shluky.

    Vrací ``{"hour": float|None, "spread_h": float|None, "r": float,
    "clusters": [int, ...]}``. ``hour`` je v [0, 24); ``None`` = data nemají
    jeden převažující čas.
    """
    n = len(hours)
    if n == 0:
        return {"hour": None, "spread_h": None, "r": 0.0, "clusters": []}
    _ang = [h / 24.0 * 2 * math.pi for h in hours]
    _s = sum(math.sin(a) for a in _ang) / n
    _c = sum(math.cos(a) for a in _ang) / n
    r_len = math.hypot(_s, _c)
    # Shluky: celé hodiny (zaokrouhleno, 24 → 0) s ≥ 25 % dávek.
    _cnt: dict = {}
    for h in hours:
        k = int(round(h)) % 24
        _cnt[k] = _cnt.get(k, 0) + 1
    clusters = sorted(k for k, c in _cnt.items() if c / n >= 0.25)
    if r_len < BASAL_TYPICAL_MIN_R:
        return {"hour": None, "spread_h": None, "r": round(r_len, 3),
                "clusters": clusters}
    center = (math.atan2(_s, _c) / (2 * math.pi) * 24.0) % 24.0

    def _wrap(x: float) -> float:
        return (x + 12.0) % 24.0 - 12.0

    med_dev = pystats.median(_wrap(h - center) for h in hours)
    typical = (center + med_dev) % 24.0
    _dev = sorted(abs(_wrap(h - typical)) for h in hours)
    spread = round(_dev[int(0.9 * (len(_dev) - 1))], 1)
    return {"hour": typical, "spread_h": spread, "r": round(r_len, 3),
            "clusters": clusters}


def _basal_nocturnal_insight(slow_doses, cgm_rows, to_local) -> dict:
    """FB-F2: Časově rozlišený bazál (dlouhodobý inzulín) ↔ noční TBR.

    Spočítá typický čas + dávku bazálu (lokální hodina Praha) a noční TBR
    (podíl CGM < 3,9 mmol/L v 00–06 h). Vrací POPISNÉ metriky pro pattern box —
    hypotéza H1: souvisí timing/dávka bazálu s noční hypo? Bazál = klinické
    dávkování, proto výsledná karta zní čistě informativně, „k diskusi s lékařem".
    Čistá funkce (bez DB), volaná z obou builderů se stejnou signaturou.
    ``slow_doses`` = bazální dávky (is_basal_type, už bez is_prime a is_deleted).
    """
    out = {"has_basal": False}
    if not slow_doses:
        return out
    _hours: list = []
    _by_day: dict = {}
    for d in slow_doses:
        lt = to_local(d.timestamp)
        _hours.append(lt.hour + lt.minute / 60.0)
        _by_day[lt.date()] = _by_day.get(lt.date(), 0.0) + float(d.amount)
    n_doses = len(_hours)
    n_days = len(_by_day)
    if n_doses < 10 or n_days < 7:
        return out  # málo dat na jakýkoli závěr o bazálu
    # ⭐ R06 (audit 2026-09-23, vlna V3-A): typický čas je KRUHOVÁ veličina.
    # Dřív `pystats.median(_hours)` na přímce 0–24 ⇒ dávky 23:55 / 00:05 daly
    # „typicky ve 12:00, nepravidelně ±12 h" — přesně opak skutečnosti.
    # Teď: střed = kruhový průměr (atan2 přes sin/cos), typický čas = střed +
    # MEDIÁN odchylek zabalených do ±12 h; rozptyl = p90 |odchylky od něj|.
    # Když dávky nemají jeden převažující čas (délka výsledného vektoru
    # < BASAL_TYPICAL_MIN_R, např. 08:00 a 20:00 napůl), typický čas se
    # NEVYDÁ (`med_hour=None`, `typical_time=False`) a místo něj jdou
    # `time_clusters` = hodiny, ve kterých je ≥ 25 % dávek.
    _typ = _circular_typical_hour(_hours)
    med_hour = _typ["hour"]
    spread_h = _typ["spread_h"]
    units_per_day = round(sum(_by_day.values()) / n_days, 1)
    # ⭐ B21.3 (2. 10. 2026, M-138): noční čas pod 3,9 jen když je aspoň
    # NOC_MIN_NOCI_S_DATY (3) nocí s ≥ 70 % pokrytím 00:00–05:59 a vážený
    # ČASEM (B21.1). Dřív stačilo ≥ 180 nočních čtení = 3 h minutového Libre.
    # Váhy z CELÉ řady (čtení v 05:55 zastupuje jen do 05:57:30, ne 7,5 min
    # „do prázdna"), pak výběr nočních čtení.
    _vsechny = [r for r in cgm_rows if r.value is not None and r.timestamp is not None]
    _w_vsechny = gs.vahy_casem([r.timestamp for r in _vsechny])
    _noc_pary = [(r, w) for r, w in zip(_vsechny, _w_vsechny)
                 if 0 <= to_local(r.timestamp).hour < NOC_KONEC_HODINA]
    _noc_rows = [r for r, _w in _noc_pary]
    noc_tot = len(_noc_rows)
    _noc_vahy = [w for _r, w in _noc_pary]
    _noc_w = sum(_noc_vahy)
    _noc_w_low = sum(w for r, w in zip(_noc_rows, _noc_vahy) if r.value < 3.9)
    _noci: dict = {}
    for r in _noc_rows:
        lt = to_local(r.timestamp)
        _noci.setdefault(lt.date(), (lt.replace(hour=0, minute=0, second=0, microsecond=0), []))[1].append(r.timestamp)
    noci_s_daty = sum(
        1 for zac, ts_list in _noci.values()
        if _pokryti_useku_pct(ts_list, zac, zac + timedelta(hours=NOC_KONEC_HODINA)) >= NOC_MIN_POKRYTI_PCT)
    noc_tbr = (round(100.0 * _noc_w_low / _noc_w, 1)
               if noci_s_daty >= NOC_MIN_NOCI_S_DATY and _noc_w > 0 else None)
    out.update({
        "has_basal": True,
        "n_doses": n_doses,
        "n_days": n_days,
        # R06: None = bez jednoho typického času (viz `time_clusters`).
        "med_hour": (round(med_hour) % 24) if med_hour is not None else None,
        "spread_h": spread_h,
        "typical_time": med_hour is not None,
        "time_clusters": _typ["clusters"],
        "units_per_day": units_per_day,
        "noc_tbr": noc_tbr,
        "noc_n": noc_tot,
        "noc_noci_s_daty": noci_s_daty,  # B21.3
    })
    return out


async def _compute_fable_correlations(cgm_rows, db, user_id: int, to_local,
                                      user_prefs=None) -> dict:
    """FB-R5/R7/R8/R10: den-na-den + týdenní korelace pro pattern box (Fable fáze 2).
    HRV(D)→zítřejší TBR, kroky(D)→zítřejší TBR, spánkové skóre↔CV, týdenní HRV↔CV.
    Vrací {klíč: {r, n}}. Volá se defenzivně (try/except) — chyba report nerozbije."""
    import statistics as _st
    from datetime import timedelta as _td

    # ⭐ B21.3 (2. 10. 2026, M-138): denní TBR / CV pro korelace jen ze DNŮ
    # S DATY (≥ 70 % dne pokryto, B21.2) a vážené ČASEM (B21.1). Dřív stačilo
    # ≥ 20 čtení (= 20 minut minutového Libre). CV = výběrová SD (gs).
    _vals_by_day: dict = {}
    for r in cgm_rows:
        _lt = to_local(r.timestamp)
        _d = _vals_by_day.setdefault(
            _lt.date(), (_lt.replace(hour=0, minute=0, second=0, microsecond=0), [], []))
        _d[1].append(r.value)
        _d[2].append(r.timestamp)
    cgm_tbr: dict = {}
    cgm_cv: dict = {}
    for d, (_zac, vals, _ts) in _vals_by_day.items():
        if _pokryti_useku_pct(_ts, _zac, _zac + _td(days=1)) >= DEN_S_DATY_MIN_POKRYTI_PCT:
            _w = gs.vahy_casem(_ts, okno=(_zac.astimezone(timezone.utc),
                                         (_zac + _td(days=1)).astimezone(timezone.utc)))
            cgm_tbr[d] = gs.glucose_band_percentages(vals, vahy=_w)["tbr1"]
            _m, _sd, _cv = gs.mean_sd_cv(vals, vahy=_w)
            cgm_cv[d] = _cv if _m > 0 else 0.0

    # 2026-07: čti přes generický resolver (nejlepší zdroj per den) místo přímých
    # dotazů → kroky dostanou fallback Garmin→HC atd. Bounds z dnů s CGM daty.
    _dts = list(cgm_tbr.keys())
    if not _dts:
        return {}
    _fd, _td2 = min(_dts), max(_dts)
    hrv = {d: r["value"] for d, r in (await resolved_daily(user_id, db, "hrv", _fd, _td2, user_prefs=user_prefs)).items()}
    sleep_sc = {d: r["value"] for d, r in (await resolved_daily(user_id, db, "sleep_score", _fd, _td2, user_prefs=user_prefs)).items()}
    steps = {d: r["value"] for d, r in (await resolved_daily(user_id, db, "steps", _fd, _td2, user_prefs=user_prefs)).items()}

    # ⭐ B25.2 (3. 10. 2026, M-126): r + 95% interval + síla (jedna funkce
    # `korelace_s_nejistotou`); dřív holé r a práh |r| ≥ 0,2 v `_detect_patterns`.
    def _pearson(xs, ys):
        return korelace_s_nejistotou(xs, ys)

    def _lag(src, tgt):
        xs, ys = [], []
        for d, sv in src.items():
            nd = d + _td(days=1)
            if nd in tgt:
                xs.append(sv)
                ys.append(tgt[nd])
        return _pearson(xs, ys)

    def _same(a, b):
        xs, ys = [], []
        for d in a:
            if d in b:
                xs.append(a[d])
                ys.append(b[d])
        return _pearson(xs, ys)

    def _weekly(dmap):
        wk: dict = {}
        for d, v in dmap.items():
            wk.setdefault(d.isocalendar()[:2], []).append(v)
        return {k: _st.mean(vs) for k, vs in wk.items()}

    res: dict = {}
    res["hrv_next_tbr"] = _lag(hrv, cgm_tbr)
    res["steps_next_tbr"] = _lag(steps, cgm_tbr)
    res["sleepsc_cv"] = _same(sleep_sc, cgm_cv)
    res["weekly_hrv_cv"] = _same(_weekly(hrv), _weekly(cgm_cv))
    return res


#: ⭐ B25.2 (3. 10. 2026, M-126): minimum dní (stres i den s daty CGM) pro r.
STRES_KORELACE_MIN_DNI = KORELACE_MIN_N_VYPOCET


def stres_tir_po_dnech(garmin_body: list, cgm_body: list) -> dict:
    """⭐ B25.2 (M-126): stres × glykémie PO DNECH.

    Denní průměr stresu (Garmin) × denní čas v rozmezí MEZINÁRODNĚ 3,9–10
    (vážený časem, B21.1) jen ze DNŮ S DATY (pokrytí ≥ 70 %, B21.2);
    n = DNY. 🪤 Dřív páry sousedních bodů ±7,5 min — tisíce „párování",
    která nejsou nezávislá (sousední vzorky spolu souvisí) a jejich počet
    rostl s hustotou stresu z hodinek.
    ``garmin_body`` = [(čas aware, stres)], ``cgm_body`` = [(čas aware, mmol/l)].
    Vrací výstup :func:`korelace_s_nejistotou` + ``pairs`` (denní body
    ``{"date", "stress", "tir"}``) + ``jednotka = "dni"``.
    """
    stres_po_dnech: dict = defaultdict(list)
    for ts, st in garmin_body:
        if st is None:
            continue
        stres_po_dnech[to_local(ts).date()].append(float(st))
    cgm_po_dnech: dict = defaultdict(list)
    for ts, v in cgm_body:
        cgm_po_dnech[to_local(ts).date()].append((ts, float(v)))
    body = []
    for d in sorted(stres_po_dnech):
        _c = cgm_po_dnech.get(d)
        if not _c:
            continue
        _zac = datetime(d.year, d.month, d.day, tzinfo=_report_tz_var.get())
        _ts = [t for t, _v in _c]
        if _pokryti_useku_pct(_ts, _zac, _zac + timedelta(days=1)) < DEN_S_DATY_MIN_POKRYTI_PCT:
            continue
        _w = gs.vahy_casem(_ts, okno=(_zac.astimezone(timezone.utc),
                                     (_zac + timedelta(days=1)).astimezone(timezone.utc)))
        _tir = gs.glucose_band_percentages([v for _t, v in _c], vahy=_w)["tir"]
        body.append({"date": d.isoformat(),
                     "stress": round(pystats.mean(stres_po_dnech[d]), 1),
                     "tir": round(_tir, 1)})
    k = korelace_s_nejistotou([b["stress"] for b in body], [b["tir"] for b in body],
                              min_n=STRES_KORELACE_MIN_DNI)
    k["pairs"] = body
    k["jednotka"] = "dni"
    return k


async def calc_stress_cgm_corr(user_id: int, db, since: datetime) -> dict:
    """Stres (Garmin) × glykémie. ⭐ B25.2 (3. 10. 2026, M-126): PO DNECH
    (:func:`stres_tir_po_dnech`), r s 95% intervalem; n = dny."""
    from models.garmin_realtime_reading import GarminRealtimeReading
    gr = await db.execute(
        select(GarminRealtimeReading).where(
            GarminRealtimeReading.user_id == user_id,
            GarminRealtimeReading.timestamp >= since,
            GarminRealtimeReading.stress.isnot(None))
        .order_by(GarminRealtimeReading.timestamp))
    garmin = gr.scalars().all()
    if not garmin:
        return {"r": None, "n": 0, "interpretation": _tr("report.data.insufficient"),
                "pairs": [], "jednotka": "dni"}
    cr = await db.execute(
        select(GlucoseReading).where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.timestamp >= since,
            # ⭐ B24.1 (3. 10. 2026, M-118, pravidlo B24.0 a): stejný výběr
            # hodnot jako celý report — `*CGM_SENSOR_ONLY` (jeden senzor na
            # úsek, bez ručních / zkušebních / kalibračních / smazaných bodů
            # + filtr kvality). 🪤 Dřív jen filtr kvality ⇒ při souběhu
            # Libre a Dexcom se stres pároval s nejbližším bodem KTERÉHOKOLI
            # senzoru a se smazanou chybnou hodnotou. Arbitráž nastavuje
            # `_apply_cgm_sources` v buildu PŘED tímto dotazem.
            *CGM_SENSOR_ONLY)
        .order_by(GlucoseReading.timestamp))
    cgm_all = cr.scalars().all()
    out = stres_tir_po_dnech([(g.timestamp, g.stress) for g in garmin],
                             [(r.timestamp, r.value) for r in cgm_all])
    out["interpretation"] = (_tr("report.data.insufficient") if out["r"] is None
                             else _tr(f"report.pattern.b25.sila.{out['sila']}"))
    return out


def _pearson_r(pairs: list[tuple]) -> float:
    """M300: Simple Pearson r from list of (x, y) tuples."""
    n = len(pairs)
    if n < 3:
        return 0.0
    mx = sum(p[0] for p in pairs) / n
    my = sum(p[1] for p in pairs) / n
    num = sum((x - mx) * (y - my) for x, y in pairs)
    dx = math.sqrt(sum((x - mx) ** 2 for x, _ in pairs))
    dy = math.sqrt(sum((y - my) ** 2 for _, y in pairs))
    return round(num / (dx * dy), 3) if dx > 0 and dy > 0 else 0.0


#: R03 (rozhodnutí sekce 5): minimální pokrytí senzorem pro Wellness skóre (%).
WELLNESS_MIN_COVERAGE_PCT = 70.0


def wellness_min_measured_days(period_days: int) -> int:
    """R03: minimální počet změřených dnů = ⌈70 % dnů období⌉ (aspoň 1)."""
    return max(1, math.ceil(period_days * WELLNESS_MIN_COVERAGE_PCT / 100.0 - 1e-9))


def _calc_gbite_wellness(
    *,
    tir: float,
    period_days: int,
    hypo_events: list,
    oura_readiness: float | None,
    oura_sleep_score: float | None,
    oura_hrv_trend: str | None,
    cgm_readings: int | None = None,
    oura_state: str | None = None,
    measured_days: int | None = None,
    coverage_pct: float | None = None,
) -> dict:
    """
    M302: GlucoBite Wellness Score (0-100).

    ⭐⭐ R03 (audit 2026-09-23, vlna V3-A; rozhodnutí sekce 5 / DK11) —
    BRÁNA POKRYTÍ
    ─────────────────────────────────────────────────────────────────────────
    Skóre se vydá JEN když senzor pokryl ≥ :data:`WELLNESS_MIN_COVERAGE_PCT`
    (70 %) období A změřených dnů je aspoň ⌈70 % dnů období⌉ (práh dnů tedy
    roste s délkou reportu: 7 dní ⇒ 5, 14 ⇒ 10, 30 ⇒ 21, 90 ⇒ 63). Jinak
    ``score 0`` + ``unavailable True`` + ``unavailable_reason="low_coverage"``
    + ``coverage`` (čísla pro vysvětlení). Dřív stačilo JEDNO čtení:
    14 čtení za 14 dní ⇒ „100/100, 14 z 14 dnů bez hypo".
    ``coverage_pct=None`` = volající pokrytí nepředal ⇒ brána se neuplatní
    (chování i testy z 23. 9. BEZE ZMĚNY — stejný vzor jako ``cgm_readings``
    a ``measured_days``). Logika „bez hypo jen ze změřených dnů" (23. 9.)
    se NEMĚNÍ, brána je samostatný krok PŘED ní.

    ⭐⭐ 2026-09-23 (rozhodnutí majitele) — „BEZ HYPO" JEN ZE ZMĚŘENÝCH DNŮ
    ─────────────────────────────────────────────────────────────────────────
    ``measured_days`` = počet dnů období, ve kterých CGM ⭐ skutečně měřil.
    ⛔ Nevymýšlí se tu žádná nová definice: volající předává
    ``quality.valid_days`` (= ``len(cgm.daily_tir)``, tj. počet LOKÁLNÍCH
    kalendářních dnů s aspoň jedním čtením senzoru přes ``CGM_SENSOR_ONLY``;
    plní se ~ř. 6224). Tatáž hodnota, kterou report ukazuje jako
    „platné dny" v kvalitě dat — jeden pojem, jedno číslo.

      * ``measured_days`` předáno a > 0 ⇒ podíl = (změřené − dny s hypo) /
        změřené. Den, kdy senzor neměřil, ⛔ NENÍ „den bez hypoglykémie" —
        je to den, o kterém NEVÍME. (Dřív: jmenovatel ``period_days`` ⇒ výpadek
        senzoru report NADHODNOCOVAL.)
      * ``measured_days`` předáno a == 0 ⇒ složka je ❔ **nevíme**:
        ``hypo_norm = None`` ⇒ vynechá se ze skóre (status ``missing_data``,
        váhy se přeškálují — stejný mechanismus jako u chybějící složky
        z prstenu). ⛔ NE 0 % (to by tvrdilo hypo každý den), ⛔ NE 100 %
        (to by tvrdilo bezpečí, které nikdo neviděl).
      * ``measured_days=None`` ⇒ volající počet nepředal ⇒ chování beze změny
        (jmenovatel ``period_days``) — stejný vzor jako ``cgm_readings=None``.
      * Všechny dny změřené (``measured_days == period_days``) ⇒ výsledek je
        BIT-IDENTICKÝ se starým výpočtem (jmenovatel je totéž číslo).

    🔴 Je to klinické číslo, které vidí lékař ⇒ výstup složky nese
    ``measured_days`` + ``total`` a šablona (``report_html``) u ukazatele
    VŽDY píše „N z M dnů se změřilo". Údaj, který nikdo neuvidí, je totéž
    jako údaj, který neexistuje. 📌 Drží to
    ``tests/test_wellness_hypo_free_measured_days_2026_09_23.py``.
    Composite period-level metric combining DM1-specific data + wearable recovery.

    ⭐⭐⭐ `tir` JE VŽDY **MEZINÁRODNÍ** TIR 3,9–10,0 (``advanced["tir_std_pct"]``)
    ─────────────────────────────────────────────────────────────────────────
    ⛔ NIKDY sem nepředávej TIR za cílem pacienta (``cgm.tir_percent``).
    ❓ Rozhodnutí majitele 18. 9. 2026. Tři důvody, a všechny tři platí pořád:

      1. **Kalibrace.** ``tir_norm = min(tir / 70.0, 1.0)`` je normalizace na
         cíl ADA „≥ 70 % času v pásmu 3,9–10,0" (Battelino 2019). Ta sedmdesátka
         je práh MEZINÁRODNÍHO pásma. Dosadit do ní TIR za užším cílem
         (např. 3,8–7,8) znamená dělit číslo z jiné škály jmenovatelem z téhle —
         výsledek už nic neměří.
      2. **Vypadalo by to jako zhoršení pacienta.** Užší cíl dá VŽDY nižší TIR.
         Kdyby si pacient v appce přenastavil rozmezí, skóre by spadlo, aniž by
         se cokoli změnilo na jeho zdraví — a v sestavě pro lékařku by to
         vypadalo jako zhoršení kompenzace.
      3. **Porovnatelnost v čase.** Skóre je hodnota v řadě (snapshoty, trend).
         Řada musí mít neměnné měřítko, jinak se nedá číst.

    ⚠️ Cena tohohle rozhodnutí, ať je vidět: skóre pacienta s vlastním cílem
    NEODPOVÍDÁ headline TIR v jeho reportu. Proto to šablona (`report_html.py`,
    ``_tir_std_note`` + disclaimer u boxu skóre) musí ⛔ VŽDY napsat výslovně —
    jinak lékařka přečte dvě různá procenta jako rozpor.
    📌 Drží to test ``tests/test_wellness_tir_scale_2026_09_18.py``.

    ⭐⭐ 2026-09-09 (zadání majitele) — INDIVIDUÁLNÍ 100 %:
    ``oura_state`` = stav prstenu z registru zdrojů (``used`` /
    ``connected_no_data`` / ``not_used``; ``None`` = přehled chybí).
    Skóre se počítá ⛔ JEN ze zdrojů, které pacient MÁ:
      * CGM složky (TIR, Bez hypo) má každý → vždy v sestavě,
      * složky z prstenu (Recovery, Spánek, HRV trend) jsou v sestavě jen
        tomu, kdo prsten má. Bez prstenu je jeho 100 % = 50 bodů CGM
        přeškálovaných na 100 — ⛔ ne „2 z 5 složek", to je JEHO plná sestava.
    Složka v sestavě bez hodnoty (prsten má, data za období chybí; trend
    HRV < 5 dnů) se vynechá a ``computed_from.missing_data`` to řekne —
    to je ⭐ otázka KVALITY DAT, ne zdraví. Složka mimo sestavu je
    ``not_collected`` a ⛔ nikdy se za ni nic nedosazuje.

    ⛔ 2026-08-28 — „ZELENÁ NAD NULOU DAT". Skóre má u KAŽDÉ složky náhradní
    hodnotu (TIR 0.5, Readiness/Sleep 50, HRV neutrální 0.6) a dny bez hypo
    počítá jako `period_days − dny s hypo`. Nad obdobím BEZ JEDINÉHO CGM čtení
    z toho vycházelo **62/100, „Dobrý — prostor pro zlepšení"** a složka
    „Bez hypo: 100 %, 14 ze 14 dnů" — tedy report tvrdil lékařce 14 dnů bez
    hypoglykémie u pacienta, u kterého se 14 dnů neměřilo. (Dřív to bylo
    schované za pádem `hypo_ev`; jakmile se pád opravil, lež vylezla.)
    ⭐ `cgm_readings == 0` → skóre 0 + `unavailable`, což v šabloně
    (`report_html`: `if _gw_score > 0`) znamená, že se box VŮBEC nevykreslí.
    ⚠️ `cgm_readings=None` = volající počet nepředal → chování beze změny.

    ✅ 2026-09-23 — VYŘEŠENO (dřív „zbývající v backlogu"): při ŘÍDKÝCH datech
    se `hypo_free` počítal z `period_days`, takže den bez CGM se tvářil jako
    den bez hypoglykémie. Sjednoceno s `quality.valid_days` přes parametr
    ``measured_days`` — viz blok ⭐⭐ 2026-09-23 výš.

    Weights (plná sestava):
    - TIR (% of target 70%): 30
    - Hypo-free days ratio: 20
    - Oura Readiness: 20
    - Oura Sleep score: 15
    - HRV trend normalized: 15

    ⛔⛔ 2026-09-09 — KONEC FANTOMOVÉ OURY (rozbor tří stavů, nález B-11).
    Do téhle opravy měly složky z prstenu NÁHRADNÍ hodnoty (Readiness 50,
    Sleep 50, HRV trend 0,6) a šablona je kreslila jako naměřené sloupce.
    Pacient BEZ prstenu tak dostával 10 + 7,5 + 9 = **26,5 bodu ze 100 za
    zařízení, které nevlastní**, a lékařka to viděla jako měření.

    ⭐ NOVÉ PRAVIDLO: složka bez hodnoty se ⛔ NEDOSAZUJE, ale **VYNECHÁ** —
    skóre je vážený průměr jen přes dostupné složky, váhy se přeškálují na
    100, a výstup říká, z čeho se počítalo (``computed_from``). Šablona
    vynechané složky kreslí šedě jako „nehodnoceno", ne jako sloupec.
    ⚠️ MĚNÍ ČÍSLO SKÓRE pro každého, komu chybí aspoň jedna složka z prstenu
    (bez Oury; s Ourou, ale < 5 dnů HRV → trend se nepočítá; chybějící
    readiness scope). Souhlas majitele: „radši prázdno než vymyšlené číslo".
    ⛔ CGM složky (TIR, Bez hypo) se tímto NEMĚNÍ — jejich vlastní náhrady
    (``tir_norm = 0.5`` při TIR 0, ``hypo_free`` z ``period_days``) zůstávají
    jak byly; jsou to CGM otázky s vlastním rozhodnutím majitele.
    (Obě mezitím rozhodnuty: TIR 0 % ⇒ 0 bodů 16. 9. 2026; Bez hypo jen ze
    změřených dnů 23. 9. 2026 — viz bloky výš.)
    """
    if cgm_readings is not None and cgm_readings <= 0:
        # Bez glykemického základu skóre NEEXISTUJE. Score 0 = šablona box
        # neukáže (`if _gw_score > 0`), takže lékařka nedostane zelené číslo
        # nad prázdnem. Složky se vrací s None, ať je z JSONu vidět proč.
        return {
            "score": 0,
            "unavailable": True,
            "unavailable_reason": "no_cgm",  # R03: kontrakt pro renderer
            "interpretation": "Nedostatek dat — žádná CGM čtení v období",
            "components": {
                "tir": {"value": None, "weight": 30, "contribution": 0},
                "hypo_free": {"value": None, "days": None, "total": period_days,
                              "measured_days": measured_days,
                              "weight": 20, "contribution": 0},
                "readiness": {"value": oura_readiness, "weight": 20, "contribution": 0},
                "sleep": {"value": oura_sleep_score, "weight": 15, "contribution": 0},
                "hrv_trend": {"value": oura_hrv_trend, "weight": 15, "contribution": 0},
            },
            "computed_from": {"included": [], "excluded": [
                "tir", "hypo_free", "readiness", "sleep", "hrv_trend"],
                "weight_total": 0, "n_included": 0, "n_total": 5,
                "expected": [], "n_expected": 0, "not_collected": [],
                "missing_data": [], "sources": [], "basis": "none",
                "complete_for_setup": False},
            "partial": True,
        }

    # ── ⭐ SESTAVA PACIENTA: které složky tvoří JEHO 100 % ─────────────────
    # Prsten má → Recovery/Spánek/HRV jsou v sestavě (i když zrovna bez dat).
    # Prsten nemá → nejsou v sestavě vůbec (⛔ ne „chybí", prostě se nesbírají).
    # Přehled chybí (None) → nevíme; složka s hodnotou je v sestavě, bez
    # hodnoty se hlásí jako „unknown" (⛔ netvrdíme ani „nesbírá", ani „chybí").
    _OURA_COMPONENTS = ("readiness", "sleep", "hrv_trend")
    if oura_state in ("used", "connected_no_data"):
        _oura_in_setup: bool | None = True
    elif oura_state == "not_used":
        _oura_in_setup = False
    else:
        _oura_in_setup = None

    # TIR: normalize to 0-1 (cap at 1.0 when TIR >= 70%)
    #
    # ⛔ Jmenovatel 70.0 = cíl ADA pro MEZINÁRODNÍ pásmo 3,9–10,0. Proto sem
    # smí vstoupit jen mezinárodní TIR — viz ⭐⭐⭐ blok v docstringu funkce
    # (rozhodnutí majitele 18. 9. 2026). ⛔ Nesjednocovat s cílem pacienta.
    #
    # 🔴 OPRAVA 17. 9. 2026 — `if tir` → `if tir is not None`.
    #
    # 🪤 `if tir` je FALSY test: propadne mu `None` (nemáme data) **i `0`**
    # (pacient neměl v cíli ani minutu). Obojí dostávalo `0.5`, tedy
    # **15 z 30 bodů** — stejně jako TIR 35 %.
    # ⇒ Report u pacienta s TIR 0 % ukazoval skóre, které mu ⛔ nepatřilo,
    # a lékařka to neměla jak poznat.
    #
    # ⭐⭐ PRAVIDLO: *`0` a „nic" ⛔ NEJSOU totéž.* Táž třída chyby jako
    # `cgm_source_connected`, `monitoring_unknown` nebo „0 kroků".
    # Naměřená nula je **výsledek**; chybějící údaj je **neznalost**.
    #
    # ⇒ Nově: 0 % ⇒ `0.0` (žádné body, ⭐ pravda) · chybějící data ⇒ `0.5`
    # („nevíme", beze změny — a ⭐ úplná absence CGM má vlastní guard výš,
    # který vrací `score: 0, unavailable: True`).
    # ❓ Rozhodnutí majitele 16. 9. 2026.
    tir_norm = min(tir / 70.0, 1.0) if tir is not None else 0.5

    # Hypo-free days: unique dates with hypo events
    hypo_dates = set()
    for ev in hypo_events:
        d = ev.get("start_date_local") or ev.get("start", "")[:10]
        if d:
            hypo_dates.add(d)
    # ⭐⭐ 2026-09-23 (rozhodnutí majitele): jmenovatel = ZMĚŘENÉ dny, ⛔ ne
    # všechny dny období. Táž třída chyby jako `if tir` výš: *naměřená 0 je
    # VÝSLEDEK; chybějící údaj je NEZNALOST.* Den bez CGM čtení nebyl „bez
    # hypoglykémie" — nikdo ho neviděl. `measured_days` = `quality.valid_days`
    # (viz docstring, blok ⭐⭐ 2026-09-23); `None` = volající nepředal ⇒ staré
    # chování (period_days), stejný vzor jako `cgm_readings=None`.
    #
    # 🪤 `if measured_days` by byl FALSY test a smíchal by `0` (změřeno nic
    # ⇒ ❔ nevíme) s `None` (nepředáno ⇒ jako dřív). Proto `is not None`.
    if measured_days is not None and measured_days <= 0:
        # ❔ NEVÍME. ⛔ Ne 0 (= „hypo každý den"), ⛔ ne 100 % (= „bezpečno").
        # Složka se ze skóre VYNECHÁ (status `missing_data`, váhy přeškálovány)
        # — stejný mechanismus jako u chybějící složky z prstenu.
        _hypo_denom = 0
        hypo_free = None
        hypo_norm = None
    else:
        _hypo_denom = measured_days if measured_days is not None else period_days
        hypo_free = max(0, _hypo_denom - len(hypo_dates))
        hypo_norm = hypo_free / _hypo_denom if _hypo_denom > 0 else 0.5

    # ── Složky z prstenu: hodnota, nebo NIC. ⛔ Žádný fallback. ─────────
    # Oura Readiness (0-100 → 0-1); None = nehodnoceno
    readiness_norm = (oura_readiness / 100.0) if oura_readiness is not None else None
    # Oura Sleep score (0-100 → 0-1); None = nehodnoceno
    sleep_norm = (oura_sleep_score / 100.0) if oura_sleep_score is not None else None
    # HRV trend: stabilní=0.8, stoupající=1.0, klesající=0.4; neznámý/None =
    # nehodnoceno (dřív „neutrálních" 0,6 = 9 bodů z ničeho)
    _hrv_map = {"stoupajici": 1.0, "stabilni": 0.8, "klesajici": 0.4}
    hrv_norm = _hrv_map.get(oura_hrv_trend) if oura_hrv_trend else None

    # ⭐ Vážený průměr jen přes DOSTUPNÉ složky; váhy přeškálované na 100.
    _parts: list[tuple[str, float | None, int]] = [
        ("tir", tir_norm, 30),
        ("hypo_free", hypo_norm, 20),
        ("readiness", readiness_norm, 20),
        ("sleep", sleep_norm, 15),
        ("hrv_trend", hrv_norm, 15),
    ]
    included = [(k, v, w) for k, v, w in _parts if v is not None]
    excluded = [k for k, v, _w in _parts if v is None]
    weight_total = sum(w for _k, _v, w in included)
    raw = sum(v * w for _k, v, w in included)
    score = round(raw / weight_total * 100) if weight_total > 0 else 0
    score = max(0, min(100, score))

    # ⭐ Stav každé složky vůči SESTAVĚ pacienta:
    #   included      — v sestavě a spočítaná
    #   missing_data  — v sestavě, ale hodnota chybí (⛔ kvalita dat)
    #   not_collected — mimo sestavu (⚪ pacient zdroj nemá) — ⛔ nic se nedosazuje
    #   unknown       — přehled zdrojů chybí a hodnota taky (netvrdíme nic)
    def _status(key: str, value) -> str:
        if value is not None:
            return "included"
        if key not in _OURA_COMPONENTS:
            return "missing_data"          # CGM složky má každý
        if _oura_in_setup is True:
            return "missing_data"
        if _oura_in_setup is False:
            return "not_collected"
        return "unknown"

    statuses = {k: _status(k, v) for k, v, _w in _parts}
    expected = [k for k, _v, _w in _parts if statuses[k] in ("included", "missing_data")]
    not_collected = [k for k in statuses if statuses[k] == "not_collected"]
    missing_data = [k for k in statuses if statuses[k] == "missing_data"]
    # ⚠️ `partial` = „v sestavě něco chybí" (kvalita dat), ⛔ ne „nemá prsten".
    # Pacient bez prstenu se 2 složkami má pro SVOU sestavu skóre úplné.
    unknown = [k for k in statuses if statuses[k] == "unknown"]
    partial = bool(missing_data or unknown)
    sources = ["CGM"] + (["Oura Ring"] if _oura_in_setup is True or (
        _oura_in_setup is None and any(statuses[k] == "included" for k in _OURA_COMPONENTS)
    ) else [])
    basis = "cgm+oura" if "Oura Ring" in sources else "cgm"
    recovery_scored = any(statuses[k] == "included" for k in _OURA_COMPONENTS)

    # Interpretation — ⚠️ ⛔ nesmí tvrdit nic o „recovery", když se z prstenu
    # nic nehodnotilo (ať už proto, že ho nemá, nebo že data chybí).
    # ⭐ D6-7 (S5-15): šablona reportu pole `interpretation` nepoužívá (slovní
    # verdikt se lékaři nezobrazuje); hodnota beze změny, úklid po 31. 10.
    if score >= 80:
        interp = ("Výborný — kompenzace i recovery na dobré úrovni" if recovery_scored
                  else "Výborný — kompenzace na dobré úrovni")
    elif score >= 60:
        interp = "Dobrý — prostor pro zlepšení"
    elif score >= 40:
        interp = "Průměrný — sledujte trendy"
    else:
        interp = "Nízký — zvažte konzultaci s lékařem"

    def _contrib(norm: float | None, weight: int) -> int | None:
        # Příspěvek v NEpřeškálovaných bodech (jako dřív), None = nehodnoceno.
        return round(norm * weight) if norm is not None else None

    out = {
        "score": score,
        "interpretation": interp,
        # ⭐ Z čeho se skóre počítalo — šablona to MUSÍ říct lékařce.
        "partial": partial,
        "computed_from": {
            "included": [k for k, _v, _w in included],
            "excluded": excluded,
            "weight_total": weight_total,
            "n_included": len(included),
            "n_total": len(_parts),          # zpětná kompatibilita (vždy 5)
            # ⭐ SESTAVA PACIENTA (individuální 100 %):
            "expected": expected,            # složky, které tvoří JEHO 100 %
            "n_expected": len(expected),
            "not_collected": not_collected,  # ⚪ zdroj nemá → mimo sestavu
            "missing_data": missing_data,    # ⛔ v sestavě, data za období chybí
            "unknown": unknown,              # přehled zdrojů chyběl
            "sources": sources,              # ["CGM"] / ["CGM", "Oura Ring"]
            "basis": basis,                  # "cgm" / "cgm+oura"
            "complete_for_setup": not partial,
        },
        "components": {
            # 🔴 OPRAVA 17. 9. 2026 (druhá polovina) — `if tir` → `if tir is not None`.
            # ⚠️ Výš na řádku ~1809 jsme dnes opravili *výpočet* (`tir_norm`), ale
            # tenhle **výpis do sestavy** zůstal falsy. Důsledek: pacient s TIR 0 %
            # dostal správně 0 bodů, ale v rozpisu složek se ukázalo `value: null`
            # ⇒ lékařka viděla „TIR: — (nevíme)" u čísla, které jsme ⭐ znali.
            # ⭐ PRAVIDLO (potřetí): naměřená `0` je **výsledek**, `None` je **neznalost**.
            # 🪤 Když opravuješ falsy test, ⛔ neopravuj jen ten, na který ses díval —
            # `grep` si celou funkci. Tenhle ležel 104 řádků pod opraveným.
            "tir": {"value": round(tir, 1) if tir is not None else None, "weight": 30,
                    "contribution": _contrib(tir_norm, 30), "included": True,
                    "status": statuses["tir"]},
            # ⭐ 2026-09-23: `measured_days` = z kolika dnů se podíl počítal
            # (jmenovatel). `total` = dny období (zpětná kompatibilita — dřív
            # to byl i jmenovatel). Šablona z toho píše „N z M dnů se změřilo".
            # `value`/`days` None = ❔ nevíme (žádný změřený den), ⛔ ne 0.
            "hypo_free": {"value": round(hypo_norm * 100, 1) if hypo_norm is not None else None,
                          "days": hypo_free,
                          "total": period_days,
                          "measured_days": (measured_days if measured_days is not None
                                            else period_days),
                          "weight": 20,
                          "contribution": _contrib(hypo_norm, 20),
                          "included": hypo_norm is not None,
                          "status": statuses["hypo_free"]},
            "readiness": {"value": oura_readiness, "weight": 20,
                          "contribution": _contrib(readiness_norm, 20),
                          "included": readiness_norm is not None,
                          "status": statuses["readiness"]},
            "sleep": {"value": oura_sleep_score, "weight": 15,
                      "contribution": _contrib(sleep_norm, 15),
                      "included": sleep_norm is not None,
                      "status": statuses["sleep"]},
            "hrv_trend": {"value": oura_hrv_trend, "weight": 15,
                          "contribution": _contrib(hrv_norm, 15),
                          "included": hrv_norm is not None,
                          "status": statuses["hrv_trend"]},
        },
    }

    # ── ⭐ R03: BRÁNA POKRYTÍ (viz docstring). ⛔ Nad řídkými daty se skóre
    # NEVYDÁ — ani „dobré", ani „špatné": je to neznalost (DK11). Složky
    # (`components`) zůstávají v JSONu jen pro dohledatelnost; renderer je
    # při `unavailable` ⛔ nesmí ukázat jako výsledek.
    if coverage_pct is not None:
        _min_days = wellness_min_measured_days(period_days)
        _days_ok = measured_days is None or measured_days >= _min_days
        if coverage_pct < WELLNESS_MIN_COVERAGE_PCT or not _days_ok:
            out.update({
                "score": 0,
                "unavailable": True,
                "unavailable_reason": "low_coverage",
                "interpretation": "Nedostatek dat — nízké pokrytí senzorem",
                "coverage": {
                    "coverage_pct": round(float(coverage_pct), 1),
                    "min_coverage_pct": WELLNESS_MIN_COVERAGE_PCT,
                    "measured_days": measured_days,
                    "min_measured_days": _min_days,
                    "period_days": period_days,
                },
                "partial": True,
            })
    return out


async def calc_wellness_scores(user_id: int, db, period_from: datetime, period_to: datetime) -> list:
    """Daily Wellness Score 0-100: TIR 40% + hypo absence 30% + BB 20% + low stress 10%.

    AUDIT-FIX 2026-07 (kap. 2.6):
    - Hranice dni = PRAZSKA pulnoc (stejny lokalizacni vzor jako 1.1 / to_local).
      Drive UTC pulnoc -> cteni po 22:00/23:00 UTC padala do spatneho dne
      a denni TIR nesedelo na hlavicku reportu ani obrazovku Statistiky.
    - CGM dotaz filtruje *CGM_SENSOR_ONLY (bez source='manual' a kalibraci),
      konzistentne s hlavnim vypoctem TIR/TBR. Garmin dotaz beze zmeny.
    Cisla se timto MENI (zamer opravy) — viz tests/test_wellness_prague_2026_07.py.
    Denni okno je wall-clock (23/25 h v den zmeny DST); "date" = prazske datum,
    diky cemuz IR-modifier parovani s insulin.daily_tdd (lokalni dny) sedi 1:1.
    """
    from models.garmin_realtime_reading import GarminRealtimeReading
    scores = []
    cur = to_local(period_from).replace(hour=0, minute=0, second=0, microsecond=0)
    _end_local = to_local(period_to)
    # PERF-FIX 2026-07: N+1 odstranena — misto 2 dotazu PER DEN (CGM + Garmin)
    # jeden RANGE dotaz na kazdy zdroj pres [cur, _end_local) + bucketovani v pameti
    # podle prazskeho data. [cur, _end_local) je presne sjednoceni puvodnich dennich
    # oken [D 00:00, (D+1) 00:00) (period_to je prazska pulnoc == posledni nxt),
    # takze kazde cteni padne do stejne prazske dne D=to_local(ts).date() jako driv.
    # Filtr CGM_SENSOR_ONLY zachovan; Garmin dotaz beze zmeny predikatu. Poradi v
    # ramci dne je pro vypocet neutralni (jen count / pystats.mean). Iterace dnu i
    # skip prazdneho CGM dne (`if not dv`) beze zmeny — jen ctou se buckety.
    _ws_cgm_rows = (await db.execute(select(
        GlucoseReading.value, GlucoseReading.timestamp).where(
        GlucoseReading.user_id == user_id, GlucoseReading.timestamp >= cur,
        GlucoseReading.timestamp < _end_local, *CGM_SENSOR_ONLY))).fetchall()
    _ws_cgm_by_day: dict = defaultdict(list)
    # ⭐ CL-NEW-04: bucket drží i ČAS měření (dřív jen hodnotu) — bez času
    # nejde spočítat pokrytí dne.
    _ws_cgm_ts_by_day: dict = defaultdict(list)
    for _r in _ws_cgm_rows:
        _ws_cgm_by_day[to_local(_r.timestamp).date()].append(_r.value)
        _ws_cgm_ts_by_day[to_local(_r.timestamp).date()].append(_r.timestamp)
    _ws_gar_rows = (await db.execute(select(
        GarminRealtimeReading.body_battery, GarminRealtimeReading.stress,
        GarminRealtimeReading.timestamp).where(
        GarminRealtimeReading.user_id == user_id,
        GarminRealtimeReading.timestamp >= cur,
        GarminRealtimeReading.timestamp < _end_local))).fetchall()
    _ws_gar_by_day: dict = defaultdict(list)
    for _r in _ws_gar_rows:
        _ws_gar_by_day[to_local(_r.timestamp).date()].append(_r)
    while cur < _end_local:
        nxt = cur + timedelta(days=1)
        dv = _ws_cgm_by_day.get(cur.date(), [])
        if not dv:
            cur = nxt
            continue
        # REFACTOR 2026-06 (repoint glucose_stats): TIR/hypo pásma přes gs (default
        # prahy); tir == sum(3.9<=v<=10)/n*100, tbr1 == sum(v<3.9)/n*100. Identické.
        # AUD8-037: `n = len(dv)` tu zbylo po tomhle refaktoru jako mrtvé
        # přiřazení (ruff F841) — smazáno, `len()` nemá vedlejší efekt.
        _dband = gs.glucose_band_percentages(dv)
        tir_pct = _dband["tir"]
        hypo_pct = _dband["tbr1"]
        tir_sc = min(40, tir_pct / 70 * 40)
        hypo_sc = max(0, 30 - hypo_pct * 7.5)
        # Garmin data (PERF-FIX 2026-07: z predfetchnuteho bucketu, viz vyse)
        grows = _ws_gar_by_day.get(cur.date(), [])
        bbv = [r.body_battery for r in grows if r.body_battery is not None]
        stv = [r.stress for r in grows if r.stress is not None]
        # ⛔⛔ 2026-09-09 — KONEC FANTOMOVÉHO GARMINU (rozbor tří stavů, stejná
        # třída chyby jako B-11 u Oury). Do téhle opravy se za den BEZ dat
        # z hodinek dosazovalo BB = 10 b a stres = 5 b („neutrální" polovina),
        # takže pacient bez Garminu měl KAŽDÝ den 15 bodů ze 100 z hodinek,
        # které nevlastní — a šablona nad tím psala „Body Battery (20b) —
        # průměrná energetická rezerva z Garmin".
        # ⭐ Nově: složka bez dat se VYNECHÁ a skóre se přeškáluje na dostupné
        # maximum (TIR 40 + hypo 30 = 70 → ×100/70). `max_points` a
        # `has_wearable` říkají, z čeho se den počítal. ⚠️ MĚNÍ ČÍSLO u dnů bez
        # Garmin dat (bez hodinek, nebo hodinky mimo dosah) — a tím i rozdělení
        # dnů „dobré ≥ 60 / špatné < 60" pro IR modifikátor (M181) u těchto dnů.
        bb_sc = min(20, pystats.mean(bbv) / 100 * 20) if bbv else None
        st_sc = max(0, 10 - pystats.mean(stv) / 10) if stv else None
        _parts = [(tir_sc, 40), (hypo_sc, 30), (bb_sc, 20), (st_sc, 10)]
        _avail = [(v, w) for v, w in _parts if v is not None]
        _max_points = sum(w for _v, w in _avail)
        _raw = sum(v for v, _w in _avail)
        total = round(_raw / _max_points * 100) if _max_points > 0 else 0
        # ⭐⭐ CL-NEW-04 (audit 27. 9., rozhodnutí majitele 28. 9. 2026 — Q-D2 A).
        # Den se VYHODNOTÍ jen při pokrytí CGM ≥ 70 % dne — STEJNÁ kontrola jako
        # u denních profilů (`_calculate_cgm_coverage(ts, 1, window=(den, den+1))`)
        # a stejný práh jako hlavní skóre (WELLNESS_MIN_COVERAGE_PCT).
        # 🪤 CO TU BYLO: den s JEDINÝM měřením 6,0 dostal skóre 100/100 (zelený
        # sloupec), zvedl průměr a dělení dnů „dobré/špatné" pro IR modifikátor.
        # Pod prahem: záznam dne ZŮSTÁVÁ (graf ukáže „bez hodnocení"), ale
        # `score None` + `unavailable` ⇒ mimo průměr, mimo IR modifikátor.
        # Red flag se na nevyhodnoceném dni NEPOČÍTÁ z procent (pár bodů nic
        # neznamená) — ⭐ ALE hodnota < 3,0 mmol/L v datech se NESCHOVÁ:
        # den zůstane red flag s důvodem `severe_hypo_unevaluated_day`
        # (bezpečnější varianta, rozhodnutí majitele: nic neschovat).
        _day_cov = _calculate_cgm_coverage(
            _ws_cgm_ts_by_day.get(cur.date(), []), 1, window=(cur, nxt))
        _cov_pct = _day_cov["coverage_pct"]
        _evaluated = _cov_pct >= WELLNESS_MIN_COVERAGE_PCT
        _severe_in_data = any(v < 3.0 for v in dv)
        if _evaluated:
            # ⚠️ 2026-08-28: `bool(...)` — bez nej vracel vyraz pri CHYBEJICICH
            # Garmin datech prazdny SEZNAM (`bbv and ...` → `[]`), ktery se do
            # JSON serializoval jako `[]` misto `false`. Pravdivostne to sedelo,
            # typove ne. Hodnota se NEMENI, jen typ.
            _red = bool(tir_pct < 50 or hypo_pct > 5
                        or (bbv and pystats.mean(bbv) < 25))
            _red_reason = "score_components" if _red else None
        else:
            _red = _severe_in_data
            _red_reason = "severe_hypo_unevaluated_day" if _red else None
        scores.append({
            "date": cur.strftime("%Y-%m-%d"),
            "score": total if _evaluated else None,
            "tir_pct": round(tir_pct, 1),
            "is_red_flag": _red,
            "red_flag_reason": _red_reason,
            # ⭐ Z čeho se den počítal (100 = plná sestava; 70 = jen glykémie).
            "max_points": _max_points,
            "has_wearable": bool(bbv or stv),
            # ⭐ CL-NEW-04: pokrytí dne a (ne)vyhodnocení.
            "coverage_pct": _cov_pct,
            "unavailable": not _evaluated,
            "unavailable_reason": None if _evaluated else "low_coverage",
            "severe_hypo_in_data": _severe_in_data,
        })
        cur = nxt
    return scores


# ─── Priorita zdrojů wearables ────────────────────────────────────────────
# ⭐ JEDINÁ PRAVDA je `services/wearable_source_priority.py` (import nahoře).
# ⚠️ ZASTARALÉ aliasy — mapy se přestěhovaly do služby. Zůstávají, aby
# nespadl kód/test, který si je importoval jménem.
_WEAR_METRIC_TO_PREFKEY = _wear_prio.PREF_KEY_MAP
_WEAR_SOURCE_KEY_MAP = _wear_prio.SOURCE_KEY_MAP


def _wearable_source_registry() -> dict:
    """⚠️ ZASTARALÉ — registr se přestěhoval do
    ``services/wearable_source_priority``. Zůstává jen jako tenký převodník
    tvaru (dict metrika → list trojic) pro případné staré čtenáře a testy.
    ⛔ Novou metriku přidávat DO SLUŽBY, ne sem."""
    return {
        metric: [(s.source, s.model, s.column) for s in sources]
        for metric, sources in _wear_prio.metric_registry().items()
    }


async def resolved_daily(user_id: int, db, metric: str, from_date, to_date,
                         priority=None, user_prefs=None) -> dict:
    """⭐ „Vezmi nejlepší zdroj per den" — tenký obal nad
    ``services.wearable_source_priority.resolve_daily``.

    ⛔ ROZHODOVACÍ LOGIKA TADY UŽ NENÍ. Přestěhovala se do služby, protože
    tenhle router není místo, ze kterého by měly číst alerty, dashboard a
    pipeline modelu (dělaly to přes lazy import, aby obešly kruh) — a hlavně
    protože v reportu vedle sebe žily TŘI různé cesty ke stejné otázce
    „odkud je tahle hodnota" (viz AUD8-004: dvě definice TIR v jednom
    dokumentu). Funkce zůstává kvůli existujícím voláním a vrací
    nezměněný tvar ``{date: {"value", "source"}}``.
    """
    resolved = await _wear_prio.resolve_daily(
        db, user_id, metric, from_date, to_date,
        priority=priority, user_prefs=user_prefs,
    )
    return _wear_prio.to_legacy_dict(resolved)


async def _resolved_sleep_by_date(user_id: int, db, from_date, to_date,
                                  user_prefs=None) -> dict:
    """Spánek per noc včetně fází — obal nad
    ``services.wearable_source_priority.resolve_daily_sleep``.

    ⛔ POŘADÍ ZDROJŮ TADY UŽ NENÍ ZADRÁTOVANÉ. Do 2026-08-27 si tahle funkce
    držela vlastní „Oura → Garmin → Health Connect" a uživatelskou volbu
    zdroje ignorovala, zatímco ``resolved_daily`` pro tutéž metriku volbu
    respektovala. Dva čtenáři, dvě odpovědi — to je vzor nálezu AUD8-004.
    Teď obojí čte z jednoho registru.

    Vrací ``{date: {"duration", "deep", "rem", "light", "source"}}``,
    hodnoty v sekundách; ``source`` je vítěz DÉLKY a fáze pocházejí od
    TÉHOŽ zdroje (poskládat délku z Oury a hluboký spánek z Garminu by dalo
    součet fází, který nesedí na délku).
    """
    return await _wear_prio.resolve_daily_sleep(
        db, user_id, from_date, to_date, user_prefs=user_prefs
    )
# ─── /M330 ─────────────────────────────────────────────────────────────────


def _sleep_morning_window(wake_date) -> tuple:
    """AUDIT-FIX 2026-07 (kap. 2.8): "ranni" okno 06:00-10:00 je LOKALNI
    wall-clock cas (drive UTC -> v lete se realne merilo 08:00-12:00 lokalne).
    P-04: zona = report tz (per-user; default Prague). `wake_date` =
    kalendarni den probuzeni; vraci aware (start, end) instanty.
    Testy: tests/test_report_misc_2026_07.py (leto/zima offset)."""
    from datetime import time as dt_time
    ms = datetime.combine(wake_date, dt_time(6, 0), tzinfo=_report_tz())
    me = datetime.combine(wake_date, dt_time(10, 0), tzinfo=_report_tz())
    return ms, me


async def calc_sleep_cgm_corr(user_id: int, db, since: datetime, today_date,
                              user_prefs=None) -> dict:
    """Pearson r between sleep duration and next-morning CGM (06:00-10:00
    Europe/Prague — AUDIT-FIX 2026-07 kap. 2.8, viz _sleep_morning_window).
    M330: sleep duration = MERGED source (Oura → Garmin → HC) per night."""
    # M330: merged per-night duration replaces HC-only read. Upper bound
    # today_date shodne s ostatnimi sleep vypocty (zadne budouci noci → beze
    # zmeny mnoziny oproti puvodnimu HC-only bez horni meze).
    # TIMEZONE-FIX D4 2026-07: `since` = period_from (UTC instant pražské půlnoci)
    # → since.date() je v létě UTC datum PŘEDCHOZÍHO dne. to_local() → pražský
    # první den období (Oura/Garmin/HC sleep date-only). today_date už je pražský.
    _merged = await _resolved_sleep_by_date(user_id, db, to_local(since).date(),
                                            today_date, user_prefs)
    # srows: (date, duration_seconds) serazeno dle data — stejny tvar iterace
    srows = [type("_SN", (), {"date": d, "sleep_duration_seconds": v["duration"]})()
             for d, v in sorted(_merged.items())]
    if len(srows) < 5:
        return {"available": False, "reason": _tr("report.data.sleep_insufficient"),
                "pairs": [], "nights_with_data": len(srows)}
    # PERF-FIX 2026-07: N+1 odstranena — misto 1 func.avg dotazu PER NOC jeden
    # GROUP BY dotaz se server-side func.avg (stejny vzor jako denni TIR ~:3342),
    # klicovany PRAZSKYM datem rana (W = s.date+1). Puvodni okno rana W bylo
    # [W 06:00, W 10:00] Praha (>= ms AND <= me, inkluzivne oba konce). Grupujeme
    # podle prazskeho data naiveniho casu a omezime na pasmo casu-dne 06:00..10:00
    # (cast na Time): cas-dne >= 06:00:00 == `>= ms`, <= 10:00:00 == `<= me`
    # (me/ms maji nulove sub-sekundy → hranice presna). func.avg per skupina W
    # pocita nad PRESNE stejnou mnozinou radku jako puvodni okno → identicka
    # hodnota (round(.,2) beze zmeny). 06:00-10:00 lezi mimo DST prechod. Poradi
    # parovani zachovano (iterujeme srows ve stejnem poradi, klic = morning date).
    from datetime import time as _sc_time
    # P-04: zona = report tz (per-user; default 'Europe/Prague' → SQL beze zmeny)
    _sc_day = func.date(func.timezone(_report_tz_sql(), GlucoseReading.timestamp))
    _sc_tod = cast(func.timezone(_report_tz_sql(), GlucoseReading.timestamp), Time)
    # ⭐ R04 (audit 2026-09-23, vlna V3-A): `s.date` UŽ JE den probuzení.
    # Resolver spánku (`wearable_source_priority.resolve_daily_sleep`) klíčuje
    # všechny zdroje datem probuzení (HC/Garmin konvence; Oura `day` = den,
    # kdy spánek skončil) a `_compute_dawn_sleep_correlation` to tak čte
    # (`wakeup_date = row["date"]`). Dřívější `+ 1 den` párovalo noc s ránem
    # o DEN POZDĚJI (noc 1.→2. s ránem 3.) ⇒ korelace mohla vyjít i obráceně.
    _sc_morn_dates = [s.date for s in srows]
    _sc_rows = (await db.execute(
        select(_sc_day.label("d"), func.avg(GlucoseReading.value).label("avg"))
        .where(GlucoseReading.user_id == user_id,
               _sc_day.in_(_sc_morn_dates),
               _sc_tod >= _sc_time(6, 0),
               _sc_tod <= _sc_time(10, 0),
               # CGM GUARD 2026-08: „ranni glykemie po spanku" je CISLO
               # v reportu → nesmi ho tahnout hodnota ze senzoru mimo telo.
               # ⭐ B24.1 (3. 10. 2026, M-118, B24.0 a): + výběr senzoru,
               # bez ručních / kalibračních / smazaných bodů — `*CGM_SENSOR_ONLY`
               # (obsahuje i filtr kvality). Dřív průměr rána mísil dva senzory.
               *CGM_SENSOR_ONLY)
        .group_by(_sc_day))).fetchall()
    _sc_avg_by_morn = {r.d: r.avg for r in _sc_rows}
    pairs = []
    for s in srows:
        mavg = _sc_avg_by_morn.get(s.date)  # R04: den probuzení = s.date
        if mavg is None:
            continue
        sh = s.sleep_duration_seconds / 3600
        pairs.append({"date": str(s.date), "sleep_hours": round(sh, 1), "morning_cgm": round(float(mavg), 2)})
    if len(pairs) < 5:
        return {"available": False, "reason": _tr("report.data.pairing_insufficient"), "pairs": pairs}
    n = len(pairs)
    sx = [p["sleep_hours"] for p in pairs]
    sy = [p["morning_cgm"] for p in pairs]
    mx, my = sum(sx) / n, sum(sy) / n
    num = sum((x - mx) * (y - my) for x, y in zip(sx, sy))
    dsx = math.sqrt(sum((x - mx) ** 2 for x in sx))
    dsy = math.sqrt(sum((y - my) ** 2 for y in sy))
    r = round(num / (dsx * dsy), 3) if dsx > 0 and dsy > 0 else 0
    return {"available": True, "r": r, "n": n, "nights_with_data": n,
            "avg_sleep": round(sum(sx) / n, 1), "pairs": pairs,
            # ⭐ D6-3 (5. 10. 2026, S5-81): popis souvislosti v datech pacienta
            # (vzor interpretace_kroky_d32), ⛔ „Vice spanku = nizsi ranni glykem.".
            # Prahy |r| > 0,3 a barva r beze změny (D7).
            "interpretation": _tr("report.sleep.delsi_nizsi_d6") if r < -0.3
            else _tr("report.correlation.none") if abs(r) <= 0.3
            else _tr("report.sleep.delsi_vyssi_d6")}


# ─── M216b: Sleep phases (Deep / REM / Light) ─────────────────────

async def calc_sleep_phases(user_id: int, db, since: datetime, today_date,
                            user_prefs=None) -> dict:
    """Average Deep / REM / Light sleep composition. HC wakeup-date convention.
    M330: MERGED source (Oura → Garmin → HC) per night; phase columns z vitezneho
    zdroje (Oura/Garmin *_sleep_seconds, HC sleep_*_seconds — resi helper)."""
    # M330: merged per-night → normalizovano na klice sleep_*_seconds, ktere
    # zbytek funkce ocekava (deep/rem/light). Poradi dle data zachovano.
    # TIMEZONE-FIX D4 2026-07: pražský první den období, ne UTC since.date()
    # (viz calc_sleep_cgm_corr). today_date už je pražský.
    _merged = await _resolved_sleep_by_date(user_id, db, to_local(since).date(),
                                            today_date, user_prefs)
    rows = [
        {"date": d,
         "sleep_duration_seconds": v["duration"],
         "sleep_deep_seconds": v["deep"],
         "sleep_rem_seconds": v["rem"],
         "sleep_light_seconds": v["light"],
         "source": v.get("source")}
        for d, v in sorted(_merged.items())
    ]
    nights_total = len(rows)
    # Only count nights where at least one phase column is non-null
    phase_rows = [r for r in rows if r["sleep_deep_seconds"] is not None]
    nights_with_phases = len(phase_rows)
    # B31.4 (2. 10. 2026, M-155, majitel B34): report vypíše VŠECHNY použité
    # zdroje fází spánku (dřív natvrdo „Garmin nepřenáší …"). Zdroj = vítěz
    # noci z resolveru (fáze jsou od téhož zdroje jako délka). Bez nocí
    # s fázemi ⇒ zdroje nocí bez fází (aby report řekl, odkud spánek je).
    _src_rows = phase_rows or rows
    sources = sorted({r["source"] for r in _src_rows if r.get("source")})
    source_labels = [_wear_prio.SOURCE_LABELS.get(s, s) for s in sources]

    def _pct(part, total):
        if total and total > 0:
            return round(part / total * 100, 1)
        return None

    if nights_with_phases == 0:
        return {
            "has_enough_data": False,
            "nights_total": nights_total,
            "nights_with_phases": 0,
            "reason": "Žádná fázová data spánku",
            "sources": sources,
            "source_labels": source_labels,
        }

    deep_pcts, rem_pcts, light_pcts, sleep_hours = [], [], [], []
    for r in phase_rows:
        total_s = r["sleep_duration_seconds"] or 0
        deep_s = r["sleep_deep_seconds"] or 0
        rem_s = r["sleep_rem_seconds"] or 0
        light_s = r["sleep_light_seconds"] or 0
        if total_s > 0:
            deep_pcts.append(_pct(deep_s, total_s))
            rem_pcts.append(_pct(rem_s, total_s))
            light_pcts.append(_pct(light_s, total_s))
            sleep_hours.append(round(total_s / 3600, 1))

    def _avg(lst):
        lst2 = [v for v in lst if v is not None]
        return round(sum(lst2) / len(lst2), 1) if lst2 else None

    avg_deep_pct = _avg(deep_pcts)
    avg_rem_pct = _avg(rem_pcts)
    avg_light_pct = _avg(light_pcts)
    avg_sleep_hours = _avg(sleep_hours)

    return {
        "has_enough_data": nights_with_phases >= 3,
        "nights_total": nights_total,
        "nights_with_phases": nights_with_phases,
        "avg_deep_pct": avg_deep_pct,
        "avg_rem_pct": avg_rem_pct,
        "avg_light_pct": avg_light_pct,
        "avg_sleep_hours": avg_sleep_hours,
        "sources": sources,
        "source_labels": source_labels,
    }


# ─── M222: Dawn Phenomenon × Deep Sleep correlation ───────────────

async def _compute_dawn_sleep_correlation(user_id: int, db, cgm_rows: list,
                                          since: datetime, today_date,
                                          vzestup_po_dnech: dict | None = None) -> dict:
    """M222: hluboký spánek (%) × ranní vzestup glykémie.

    ⭐ B25.3 (3. 10. 2026, M-127): vzestup z TÉHOŽ okna jako ranní vzestup
    v reportu (:func:`ranni_vzestup`, 3:00 → probuzení, jen dny bez jídla
    a bez nočního hypa) — ``vzestup_po_dnech`` {ISO den: mmol/l}. 🪤 Dřív
    06–08 × 02–04 přes všechny dny včetně snídaně.
    ⭐ B25.2 (M-126): r s 95% intervalem (:func:`korelace_s_nejistotou`),
    interpretace = jen síla podle intervalu (⛔ „víc hlubokého spánku → menší
    vzestup" — příčina). HC/Oura konvence: datum spánku = den probuzení.
    Min 5 spárovaných nocí. ``cgm_rows`` zůstává v podpisu kvůli volajícím.
    """
    _ = cgm_rows
    # M330: merged per-night source (Oura → Garmin → HC). Filtrujeme noci s
    # non-null hlubokym spankem (deep) — stejny predikat jako puvodni HC dotaz
    # (sleep_deep_seconds IS NOT NULL). Klice sleep_*_seconds zachovany nize.
    # TIMEZONE-FIX D4 2026-07: pražský první den období, ne UTC since.date().
    _merged = await _resolved_sleep_by_date(user_id, db, to_local(since).date(), today_date)
    sleep_rows = [
        {"date": d,
         "sleep_duration_seconds": v["duration"],
         "sleep_deep_seconds": v["deep"]}
        for d, v in sorted(_merged.items())
        if v["deep"] is not None
    ]

    if not sleep_rows:
        return {"has_enough_data": False, "n_pairs": 0, "r": None,
                "avg_dawn_rise": None, "interpretation": "Žádná fázová data spánku"}

    _vz = {str(k): v for k, v in (vzestup_po_dnech or {}).items()}
    pairs_deep = []
    pairs_rise = []
    for row in sleep_rows:
        wakeup_date = row["date"]  # konvence: datum probuzení
        _rise = _vz.get(str(wakeup_date))
        if _rise is None:
            continue
        total_s = row["sleep_duration_seconds"] or 0
        deep_s = row["sleep_deep_seconds"] or 0
        if total_s <= 0:
            continue
        pairs_deep.append(deep_s / total_s * 100.0)
        pairs_rise.append(float(_rise))

    n = len(pairs_deep)
    if n < 5:
        avg_rise = round(sum(pairs_rise) / n, 2) if n > 0 else None
        return {"has_enough_data": False, "n_pairs": n, "r": None,
                "avg_dawn_rise": avg_rise, "interpretation": "Nedostatek párování"}

    k = korelace_s_nejistotou(pairs_deep, pairs_rise, min_n=5)
    return {
        "has_enough_data": k["r"] is not None,
        "n_pairs": n,
        "r": k["r"],
        "ci_low": k["ci_low"],
        "ci_high": k["ci_high"],
        "sila": k["sila"],
        "avg_dawn_rise": round(sum(pairs_rise) / n, 2),
        "interpretation": _tr(f"report.pattern.b25.sila.{k['sila']}"),
    }


# ─── M150o: Body Battery × Hypo + Activity × CGM ─────────────────

async def calculate_bb_hypo_correlation(user_id: int, db, since: datetime, hypo_events: list) -> dict:
    """For each hypo event, check Body Battery 2 hours before. Low BB may predict hypo."""
    if not hypo_events:
        # ⛔ NULA HYPO PRIHOD NENI DATOVA MEZERA (oprava 2026-08-27).
        # Report k `reason` pripojoval „Noste Garmin hodinky pravidelne." —
        # takze nejlepsi mozny vysledek (zadna hypoglykemie) vypadal jako
        # porucha sberu. `data_gap` ten dovetek rizne: False = analyza nema
        # CO korelovat, True = analyza nema CIM korelovat.
        return {"available": False, "reason": "Žádné hypo příhody v období — není co korelovat",
                "data_gap": False, "bb_before_hypo": [], "low_bb_hypo_pct": 0}

    from models.garmin_realtime_reading import GarminRealtimeReading
    bb_before_hypo = []
    for event in hypo_events:
        hypo_time = datetime.fromisoformat(event["start"])
        bb_window_start = hypo_time - timedelta(hours=2)
        bb_result = await db.execute(
            select(func.avg(GarminRealtimeReading.body_battery))
            .where(GarminRealtimeReading.user_id == user_id,
                   GarminRealtimeReading.timestamp >= bb_window_start,
                   GarminRealtimeReading.timestamp < hypo_time,
                   GarminRealtimeReading.body_battery.isnot(None)))
        avg_bb = bb_result.scalar()
        if avg_bb is not None:
            bb_before_hypo.append({
                "hypo_time": event["start"][11:16], "hypo_nadir": event["nadir"],
                "bb_before": round(float(avg_bb), 1), "low_bb": float(avg_bb) < 40})

    if not bb_before_hypo:
        # Tady datova mezera SKUTECNE je — hypo prihody existuji, ale
        # k zadne z nich neni Body Battery. Dovetek o noseni hodinek sedi.
        return {"available": False, "reason": "Nedostatek Garmin dat",
                "data_gap": True, "bb_before_hypo": [], "low_bb_hypo_pct": 0}

    low_bb_count = sum(1 for x in bb_before_hypo if x["low_bb"])
    low_bb_pct = round(low_bb_count / len(bb_before_hypo) * 100, 1)
    return {"available": True, "bb_before_hypo": bb_before_hypo, "low_bb_hypo_pct": low_bb_pct,
            "total_hypos_with_bb": len(bb_before_hypo), "low_bb_count": low_bb_count}


async def get_bb_timeline(user_id: int, db, since: datetime, period_to: datetime) -> list:
    """Body Battery timeline aggregated by hour."""
    from models.garmin_realtime_reading import GarminRealtimeReading
    hour_expr = func.date_trunc("hour", GarminRealtimeReading.timestamp)
    result = await db.execute(
        select(hour_expr.label("hour"),
               func.avg(GarminRealtimeReading.body_battery).label("avg_bb"))
        .where(GarminRealtimeReading.user_id == user_id,
               GarminRealtimeReading.timestamp >= since, GarminRealtimeReading.timestamp <= period_to,
               GarminRealtimeReading.body_battery.isnot(None))
        .group_by(hour_expr)
        .order_by(hour_expr))
    return [{"ts": row.hour.isoformat(), "bb": round(float(row.avg_bb), 1)} for row in result.fetchall()]


async def calculate_activity_cgm(user_id: int, db, since: datetime,
                                 user_prefs=None) -> dict:
    """Daily steps vs average CGM — more steps = lower glucose?

    ⭐⛔ JEDNA PRAVDA O KROCÍCH (2026-08-27)
    ---------------------------------------
    Kroky se berou přes SPOLEČNÝ resolver
    ``services.wearable_source_priority`` — stejně jako je bere report jinde,
    proaktivní alerty i dashboard. Do 2026-08-27 měla tahle funkce VLASTNÍ
    pravidlo („všechno z ``garmin_realtime_readings``, a když tam není NIC,
    tak celé období z ``health_connect_daily``"), takže na jedné stránce
    reportu mohly stát kroky z jiného zdroje než na druhé.

    ⛔ **Sčítání zdrojů nehrozí ani teoreticky**: resolver vybírá per den
    PRVNÍ zdroj s hodnotou a končí. Garmin je u kroků první schválně — jeho
    číslo pochází z jednoho zařízení, kdežto v Health Connectu už může být
    součet hodinek a telefonu.

    ⚠️ ZÁLOŽNÍ CESTA: resolver čte ``garmin_daily_data``, kterou plní denní
    rollup (běží co 6 h). Kdyby rollup ještě neproběhl, ale surová
    ``garmin_realtime_readings`` data měla, spadne se na ``MAX(steps)`` per
    den přímo z ní — jinak by čerstvě spárované hodinky vypadaly jako „žádná
    aktivita". Je to TÁŽ agregace, jakou dělá rollup, takže výsledek se neliší.

    ⚠️⭐ ČÍSLA SE 18. 9. 2026 ZMĚNILA — A JE TO OPRAVA, ⛔ NE REGRESE
    ----------------------------------------------------------------
    Dny s 0 kroky (doložené měřením — viz ``_ZERO_WITNESS`` v resolveru) se
    do párů nově DOSTANOU. Důsledky, které si někdo za měsíc může splést
    s chybou:
      * ``pairs`` je delší → korelace kroky × glykémie se počítá z jiné
        (úplnější) množiny a Pearsonovo *r* se **změní**. Dřív chyběl celý
        jeden konec rozsahu — dny bez pohybu —, takže korelace popisovala
        jen „aktivní pacient vs. hodně aktivní pacient".
      * ``steps_source`` se u některých dnů překlopí (doložená Garminova
        nula nově vyhrává nad číslem z Health Connectu).
      * Průměr kroků klesne, odznak pokrytí kroků vyroste.
    ⭐ Původ: rozhodnutí majitele „Nula kroků je NAMĚŘENÁ HODNOTA".
    """
    # P-04: lokalni den = report tz (per-user; default 'Europe/Prague')
    _ac_from = to_local(since).date()
    # ⭐ R-2 a (majitel 3. 11. 2026): jen UZAVŘENÉ dny — horní mez VČERA
    # (dřív i rozjetý dnešek s neúplnými kroky).
    _ac_to = to_local(datetime.now(timezone.utc)).date() - timedelta(days=1)

    _resolved_steps = await _wear_prio.resolve_daily(
        db, user_id, "steps", _ac_from, _ac_to, user_prefs=user_prefs
    )
    # {den: (kroky, zdroj)} — zdroj se drží PER DEN kvůli provenienci.
    # ⭐⛔ `p.value is not None`, ⛔ NE `if p.value` (oprava 18. 9. 2026).
    # Pravdivostní test zahazoval NULU — a den s 0 kroky (nemoc, postel,
    # hospitalizace) je klinicky nejzajímavější den v období. Resolver už
    # nulu bez doloženého měření odfiltroval sám (`_ZERO_WITNESS`), takže
    # cokoli sem dojde, JE naměřená hodnota. ⛔ Tady se nefiltruje znovu.
    _steps_by_day: dict = {
        d: (int(p.value), p.source) for d, p in _resolved_steps.items()
        if p.value is not None
    }
    steps_source = _wear_prio.primary_source(_resolved_steps) or "none"

    if not _steps_by_day:
        # Záložní cesta — rollup ještě neproběhl (viz docstring).
        # ⭐⛔ 18. 9. 2026: zmizelo `_GRR.steps > 0` i `if r.daily_steps`.
        # Tady je svědek NEJSILNĚJŠÍ, jaký může být: EXISTENCE ŘÁDKU
        # v `garmin_realtime_readings` znamená, že widget ten den vzorek
        # poslal ⇒ hodinky byly na ruce a měřily. MAX(kumulativní čítač) = 0
        # tedy znamená „za celý den nepřibyl ani krok", ⛔ ne „nevíme".
        # (Stejná úvaha jako `_ZERO_WITNESS` v resolveru, jen svědkem je
        # sám řádek, ne sousední sloupec.)
        from models.garmin_realtime_reading import GarminRealtimeReading as _GRR
        _day_expr = func.date(func.timezone(_report_tz_sql(), _GRR.timestamp))
        _gr_step_rows = (await db.execute(
            select(_day_expr.label("day"), func.max(_GRR.steps).label("daily_steps"))
            .where(_GRR.user_id == user_id,
                   _GRR.timestamp >= since,
                   _GRR.steps.isnot(None))
            .group_by(_day_expr)
            .order_by(_day_expr))).fetchall()
        _steps_by_day = {r.day: (int(r.daily_steps), "garmin")
                         for r in _gr_step_rows if r.daily_steps is not None
                         and r.day <= _ac_to}  # R-2 a: bez dneška
        if _steps_by_day:
            steps_source = "garmin"

    # PERF-FIX 2026-07: N+1 odstranena — misto 1 CGM func.avg dotazu PER DEN
    # jeden GROUP BY dotaz (server-side func.avg, stejny vzor jako denni TIR
    # ~:3342). Puvodni denni okno bylo [day_date 00:00 UTC, +1d) — tj. UTC
    # KALENDARNI datum (POZOR: NE prazske; day je sice prazske z kroku vyse,
    # ale CGM okno bylo UTC). Grupujeme proto podle UTC data
    # func.date(timezone('UTC', ts)); func.avg per skupina UTC-data D pocita
    # nad PRESNE stejnou mnozinou radku jako puvodni okno D → identicka
    # hodnota (round(.,2) beze zmeny). day_date se pouzije jako klic
    # do mapy UTC-dat stejne, jako puvodne indexovalo okno.
    pairs = []
    if _steps_by_day:
        # ⭐ R04 (audit 2026-09-23, vlna V3-A): CGM po LOKÁLNÍCH dnech pacienta
        # (report tz), stejně jako kroky z resolveru. Dřív UTC datum ⇒ glykémie
        # 00:30 lokálně (= 22:30 UTC předchozího dne v létě) se párovala
        # s kroky JINÉHO dne (a UTC komentář výš platí jen historicky).
        # + `*CGM_SENSOR_ONLY`
        # (arbitráž zdrojů, bez ručních/kalibračních/smazaných bodů; obsahuje
        # i filtr kvality) — dřív se do průměru míchaly ruční a duplicitní
        # body z druhého senzoru.
        _ac_day_loc = func.date(func.timezone(_report_tz_sql(), GlucoseReading.timestamp))
        _ac_cgm_rows = (await db.execute(
            select(_ac_day_loc.label("d"),
                   func.avg(GlucoseReading.value).label("avg"))
            .where(GlucoseReading.user_id == user_id,
                   _ac_day_loc.in_(list(_steps_by_day)),
                   *CGM_SENSOR_ONLY)
            .group_by(_ac_day_loc))).fetchall()
        _ac_avg_by_day = {r.d: r.avg for r in _ac_cgm_rows}
        for day_date in sorted(_steps_by_day):
            _steps, _src = _steps_by_day[day_date]
            avg_cgm = _ac_avg_by_day.get(day_date)
            # ⭐⛔ `_steps is not None`, ⛔ NE `_steps > 0` (18. 9. 2026).
            # Podmínka pro pár je „mám kroky A mám glykémii", ⛔ ne „mám
            # HODNĚ kroků". Vyřazením nul se z korelace kroky × glykémie
            # systematicky mazal jeden konec rozsahu — právě ten, který
            # by ukázal, co dělá glykémie ve dnech bez pohybu.
            if avg_cgm is not None and _steps is not None:
                pairs.append({"date": str(day_date), "steps": _steps,
                              "avg_cgm": round(float(avg_cgm), 2),
                              # ⭐ proveniencie per den — bez ní nejde vysvětlit
                              # skok v řadě při výměně zařízení.
                              "steps_source": _src})

    if len(pairs) < 5:
        # ⭐ `steps_source` i tady: tabulka „Zdroje dat" ho čte i když korelace
        # nevyšla — jinak by u málo dat spadla zpátky na natvrdo „Garmin".
        return {"available": False, "reason": "Nedostatek párování",
                "pairs": pairs, "steps_source": steps_source}

    n = len(pairs)
    if n < 5:
        return {"available": False, "reason": "Nedostatek dat kroků",
                "pairs": pairs, "n": n, "steps_source": steps_source}

    sx = [p["steps"] for p in pairs]
    sy = [p["avg_cgm"] for p in pairs]
    mx, my = sum(sx) / n, sum(sy) / n
    num = sum((x - mx) * (y - my) for x, y in zip(sx, sy))
    dsx = math.sqrt(sum((x - mx) ** 2 for x in sx))
    dsy = math.sqrt(sum((y - my) ** 2 for y in sy))
    r = round(num / (dsx * dsy), 3) if dsx > 0 and dsy > 0 else 0.0

    return {
        "available": True, "r": r, "n": n, "avg_steps": round(sum(sx) / n), "pairs": pairs,
        "steps_source": steps_source,
        "interpretation": interpretace_kroky_d32(r)}


def interpretace_kroky_d32(r: float) -> str:
    """⭐ D3-2 (4. 10. 2026, K-D2-3): text k Pearsonovu r kroky × denní
    průměr glykémie = POPIS SOUVISLOSTI v datech pacienta, ⛔ tvrzení o
    příčině (dřív „fyzická aktivita zlepšuje citlivost na inzulin" /
    „může být kompenzace hypo"). Prahy |r| > 0,3 beze změny. Pole
    ``interpretation`` čte jen report (mobil ani dohled ne — ověřil auditor);
    překlad ``report.p3b.more_steps_*`` v ``locales``."""
    if r < -0.3:
        return "Ve dnech s více kroky bývá glykemie ve vašich datech nižší (souvislost, ne příčina)"
    if abs(r) <= 0.3:
        return "Bez významné korelace"
    return "Ve dnech s více kroky bývá glykemie ve vašich datech vyšší (souvislost, ne příčina)"


#: Minimum dnů s respirací, aby mělo smysl cokoli tvrdit o trendu.
_BREATH_MIN_DAYS = 5
#: Minimum dnů v BASELINE (tj. mimo poslední tři porovnávané).
#: ⛔ Baseline se nesmí překrývat s okénkem, které se s ní porovnává — jinak se
#: rozdíl systematicky zmenší a vzestup se ztratí (viz komentář ve výpočtu).
_BREATH_BASELINE_MIN_DAYS = 3
#: Minimum měření SpO₂ za období. ⭐ Bez tohohle stropu by report ukázal
#: „průměrná saturace 94 %" ze tří nočních vzorků — číslo, které vypadá jako
#: měření, ale je to šum. Radši nic než tvářící se hodnota.
_SPO2_MIN_MEASUREMENTS = 30
#: O kolik dechů/min musí posledních pár dní přesáhnout vlastní baseline, aby
#: se to vůbec zmínilo. ~2 dechy/min je běžně citovaná mez pro „odchylka od
#: normy" u klidové dechové frekvence; ⛔ NENÍ to diagnóza ani doporučení.
_BREATH_ELEVATION_BRPM = 2.0


async def _calc_breathing_block(user_id: int, db, from_date, to_date,
                                user_prefs=None) -> Optional[dict]:
    """Klidová dechová frekvence + saturace za období, ⭐ VŽDY se zdrojem.

    Vrací ``None``, když nejsou data — volající pak sekci vůbec nevykreslí.
    ⛔ Nic z toho nesmí vést k doporučení dávky; je to popis stavu.
    """
    _resp_min = await _wear_prio.resolve_daily(
        db, user_id, "respiration_min", from_date, to_date, user_prefs=user_prefs)
    _resp_avg = await _wear_prio.resolve_daily(
        db, user_id, "respiration_avg", from_date, to_date, user_prefs=user_prefs)
    _spo2_avg = await _wear_prio.resolve_daily(
        db, user_id, "spo2_avg", from_date, to_date, user_prefs=user_prefs)
    _spo2_min = await _wear_prio.resolve_daily(
        db, user_id, "spo2_min", from_date, to_date, user_prefs=user_prefs)
    _spo2_n = await _wear_prio.resolve_daily(
        db, user_id, "spo2_measurements", from_date, to_date, user_prefs=user_prefs)

    out: dict = {"available": False}

    # ── klidová dechová frekvence ────────────────────────────────────────
    _rest_series = sorted((d, float(p.value)) for d, p in _resp_min.items())
    if len(_rest_series) >= _BREATH_MIN_DAYS:
        _vals = [v for _d, v in _rest_series]
        # ⛔ BASELINE NESMÍ OBSAHOVAT DNY, SE KTERÝMI SE POROVNÁVÁ
        # (oprava 2026-08-27). Původní kód při ≤ 6 dnech použil jako baseline
        # PRŮMĚR VŠECH hodnot — tedy včetně posledních tří. Rozdíl
        # `recent − baseline` se tím systematicky smrskl: při 5 dnech tvořily
        # porovnávané dny 60 % vlastní baseline, takže skutečný vzestup
        # o 3 dechy/min vyšel jako 1,2 a práh 2,0 nepřekročil.
        # Časný signál infekce tedy TICHE MIZEL právě u pacienta s málo daty.
        #
        # Nově: baseline = dny PŘED posledními třemi, a musí jich být aspoň
        # `_BREATH_BASELINE_MIN_DAYS`. Když nejsou, `elevated_vs_baseline`
        # je None („nevíme") — ⛔ NE False („je to v pořádku"). Report tvrzení
        # v tom případě vůbec nevypíše.
        _hist = _vals[:-3]
        if len(_hist) >= _BREATH_BASELINE_MIN_DAYS:
            _baseline = pystats.mean(_hist)
            _recent = pystats.mean(_vals[-3:])
            _elevated = bool(_recent - _baseline >= _BREATH_ELEVATION_BRPM)
        else:
            _baseline = None
            _recent = None
            _elevated = None
        out["respiration"] = {
            "resting_avg": round(pystats.mean(_vals), 1),
            "resting_min": round(min(_vals), 1),
            "daily_avg": (round(pystats.mean([float(p.value) for p in _resp_avg.values()]), 1)
                          if _resp_avg else None),
            "days": len(_vals),
            # ⚠️ Popis, ne diagnóza. Porovnává se s VLASTNÍ baseline pacienta,
            # protože klidová dechová frekvence je silně individuální.
            # ⚠️ None = nedá se rozhodnout (krátká řada), ne „v pořádku".
            "elevated_vs_baseline": _elevated,
            "baseline": round(_baseline, 1) if _baseline is not None else None,
            "baseline_days": len(_hist),
            "recent_3d": round(_recent, 1) if _recent is not None else None,
            "sources": _wear_prio.source_breakdown(_resp_min),
            "aggregation": _wear_prio.METRIC_AGGREGATION["respiration_min"],
        }
        out["available"] = True

    # ── saturace ─────────────────────────────────────────────────────────
    _n_total = sum(int(p.value) for p in _spo2_n.values()) if _spo2_n else 0
    _avg_vals = [float(p.value) for p in _spo2_avg.values()]
    if _avg_vals and (_n_total >= _SPO2_MIN_MEASUREMENTS or not _spo2_n):
        # `not _spo2_n` = zdrojem je Oura, která počet měření nedodává; její
        # noční průměr je souvislé měření, takže se nezahazuje.
        _min_vals = [float(p.value) for p in _spo2_min.values()]
        out["spo2"] = {
            "avg": round(pystats.mean(_avg_vals), 1),
            "lowest": round(min(_min_vals), 1) if _min_vals else None,
            "days": len(_avg_vals),
            # ⭐ POČET MĚŘENÍ SE ZOBRAZUJE VŽDY. Průměr bez n je nečitelný:
            # Venu Sq 2 měří SpO₂ jen občas (hlavně ve spánku).
            "measurements": _n_total or None,
            "low_days": sum(1 for v in _avg_vals if v < 95),
            "sources": _wear_prio.source_breakdown(_spo2_avg),
            "aggregation": _wear_prio.METRIC_AGGREGATION["spo2_avg"],
        }
        out["available"] = True
    elif _avg_vals:
        # Data jsou, ale je jich málo. ⭐ Řekni to — „málo měření" je jiná
        # informace než „nic nenaměřeno" a čtenář musí vidět rozdíl.
        out["spo2_insufficient"] = {"measurements": _n_total,
                                    "required": _SPO2_MIN_MEASUREMENTS}

    return out if out["available"] or "spo2_insufficient" in out else None


# ── ⭐ Klidový tep podle PRIORITY ZDROJŮ a jejich SKUTEČNÉ PŘÍTOMNOSTI ──────
# Rozhodnutí majitele 23. 9. 2026: *„když někdo nemá Oura ring, tak ať se
# kreslí Garmin a podobně → podle priorit zařízení!"* Do téhle opravy bral
# report tep JEN z Oury (``advanced["oura"]["avg_rhr"]``) — kdo měl jen
# Garmin, neviděl nic, přestože ``garmin_daily_data.resting_heart_rate`` data
# měl (backlog: „Garminův klidový tep se v reportu vůbec nekreslí").
#
# ⭐ Pořadí zdrojů se bere z ``services/wearable_source_priority`` (Oura →
# Garmin → Health Connect, + volba uživatele) — ⛔ tady se ŽÁDNÉ pořadí
# nezakládá. Přítomnost zdroje („má ho, ale mlčí" × „nemá ho") se bere
# z ``services/wearable_source_registry`` (přehled ``wearable_sources``).
#
# ⭐⭐ TŘI STAVY (⛔ prázdno není odpověď):
#   ``data``          ✅ hodnota JE a je u ní zdroj (``source``),
#   ``expected_no_data`` 🔴 pacient zdroj klidového tepu MÁ, ale za období
#                        nic nedorazilo,
#   ``not_collected`` ❔ žádný zdroj klidového tepu pacient nepoužívá,
#   ``unknown``       ❔ přehled zdrojů chybí — nevíme, ⛔ netvrdíme nic.
#   (``fallback``     ⚠️ resolver selhal → volající dosadí Ouřin údaj jako
#                        dřív a ŘEKNE to — viz místo volání.)
#
# ⛔ NEMÍCHAT ZDROJE V JEDNÉ ŘADĚ BEZ OZNAČENÍ: hlavní číslo (``avg``) je
# VŽDY jen z jednoho zdroje (``source`` = ten, který dodal nejvíc dnů);
# ostatní zdroje jsou v ``per_source`` zvlášť. Oura (nejnižší tep v noci) a
# Garmin (7denní klouzavý průměr) měří JINOU veličinu — průměr přes obojí by
# bylo číslo, které nikdo nenaměřil. Přepnutí zdroje uprostřed období je v
# ``segments`` a ``mixed=True`` — šablona ho musí PŘIZNAT.
#
# ⚠️ Zlom Garminovy řady 27. 8. 2026 (``RESTING_HR_GARMIN_METHOD_CHANGE``):
# když období obsahuje Garminovy dny na obou stranách zlomu (nebo jen před
# ním), je to v ``garmin_method_change`` a šablona to říká.
#
# ⛔ Nic odsud nevstupuje do alarmů glykémie ani do výpočtu dávky.
async def _calc_resting_hr_block(user_id: int, db, from_date, to_date,
                                 user_prefs=None,
                                 wearable_overview: Optional[dict] = None) -> dict:
    """Klidový tep za období — ⭐ VŽDY se stavem a se zdrojem, nikdy holé číslo.

    Vrací dict (⛔ nikdy None): i „nic" má stav a důvod. Výjimku NEchytá —
    fail-safe (stav ``fallback``) řeší volající, ať je vidět v
    ``degraded_sections``.
    """
    from services import wearable_source_registry as _wsr_rhr

    metric = "resting_hr"
    ordered = _wear_prio.priority_for(metric, user_prefs=user_prefs)
    resolved = await _wear_prio.resolve_daily(
        db, user_id, metric, from_date, to_date, user_prefs=user_prefs)

    out: dict = {
        "metric": metric,
        "priority": list(ordered),
        "aggregation": _wear_prio.METRIC_AGGREGATION[metric],
        "days": len(resolved),
        "sources": _wear_prio.source_breakdown(resolved),
    }

    if not resolved:
        has_source = _wsr_rhr.metric_has_source(metric, wearable_overview)
        if has_source is True:
            out["state"] = "expected_no_data"
        elif has_source is False:
            out["state"] = "not_collected"
        else:
            out["state"] = "unknown"
        # Co by to měřilo / co je připojené — lidsky, pro větu v reportu.
        states = _wsr_rhr.states_by_key(wearable_overview)
        out["expected_sources"] = [
            _wsr_rhr.label_for(k) for k in ordered
            if states.get(k) in (_wsr_rhr.PRESENCE_USED,
                                 _wsr_rhr.PRESENCE_CONNECTED_NO_DATA)]
        out["source"] = None
        out["source_label"] = None
        out["avg"] = None
        return out

    primary = _wear_prio.primary_source(resolved)
    per_source: dict[str, dict] = {}
    for src in out["sources"]:
        vals = [float(p.value) for p in resolved.values() if p.source == src]
        per_source[src] = {
            "days": len(vals),
            "avg": round(pystats.mean(vals), 1),
            "min": round(min(vals), 1),
            "max": round(max(vals), 1),
            "label": _wear_prio.SOURCE_LABELS.get(src, src),
        }
    segments = _wear_prio.source_segments(resolved)

    # ⚠️ Zlom Garminovy metody (do 27. 8. MIN(HR), od 28. 8. 7denní průměr).
    _brk = _wear_prio.RESTING_HR_GARMIN_METHOD_CHANGE
    _g_before = sum(1 for d, p in resolved.items() if p.source == "garmin" and d <= _brk)
    _g_after = sum(1 for d, p in resolved.items() if p.source == "garmin" and d > _brk)
    garmin_method_change = None
    if _g_before:
        garmin_method_change = {
            "date": _brk.isoformat(),
            "days_before": _g_before,
            "days_after": _g_after,
        }

    out.update({
        "state": "data",
        "source": primary,
        "source_label": _wear_prio.SOURCE_LABELS.get(primary, primary),
        "avg": per_source[primary]["avg"],
        "min": per_source[primary]["min"],
        "max": per_source[primary]["max"],
        "source_days": per_source[primary]["days"],
        "per_source": per_source,
        "mixed": len(out["sources"]) > 1,
        "switches": max(len(segments) - 1, 0),
        "segments": [
            {"from": s["from"].isoformat(), "to": s["to"].isoformat(),
             "source": s["source"],
             "source_label": _wear_prio.SOURCE_LABELS.get(s["source"], s["source"]),
             "days": s["days"]}
            for s in segments
        ],
        "garmin_method_change": garmin_method_change,
        "daily": [
            {"date": d.isoformat(), "value": round(float(p.value), 1), "source": p.source}
            for d, p in sorted(resolved.items())
        ],
    })
    return out


def _record_degraded(degraded: List[str], section: str, exc: BaseException) -> None:
    """O-05: zaznamena SELHANI nepovinne sekce reportu (ne "chybi data") do
    sberace, ktery se propise do ``quality.degraded_sections``. Sanitizovano —
    uklada jen "<sekce>: <TridaVyjimky>", BEZ PHI/hodnot/tokenu. Navic zaloguje
    strukturovany ``report.section_degraded`` warning (section + error_class).
    Nikdy nevyhodi — degradace zustava best-effort, jen se zviditelni v datech."""
    try:
        error_class = type(exc).__name__
        degraded.append(f"{section}: {error_class}")
        logger.warning("report.section_degraded", section=section, error_class=error_class)
    except Exception:
        pass


router = APIRouter(prefix="/export", tags=["export-report"])


class ReportCGMData(BaseModel):
    avg_glucose: float = 0
    sd_glucose: float = 0
    cv_percent: float = 0
    gmi_percent: float = 0
    gmi_mmolmol: float = 0
    tir_percent: float = 0
    #: ⚠️ U14 / F10: KUMULATIVNÍ pásma — `tbr1` = < 3,9 VČETNĚ < 3,0 (⊇ `tbr2`),
    #: `tar1` = > horní mez VČETNĚ > 13,9 (⊇ `tar2`). ⛔ Nesčítat tbr1 + tbr2
    #: ani tar1 + tar2. Rozdělení celku: below_target + tir + tar1 = 100 %.
    tbr1_percent: float = 0
    tbr2_percent: float = 0
    tar1_percent: float = 0
    tar2_percent: float = 0
    titr_percent: float = 0
    #: ⭐ 2026-08-27: % času POD CÍLEM PACIENTA (v < target_low).
    #: ⛔ Nezaměňovat s `tbr1_percent` (fixní klinický práh 3,9)! Jediná
    #: trojice, kterou lze nakreslit jako rozdělení celku, je
    #: `below_target_percent + tir_percent + tar1_percent` — ta dá 100 % vždy.
    #: `tbr1 + tir + tar1` se u cíle začínajícího pod 3,9 PŘEKRÝVÁ (nález
    #: 2026-08-27: hodinky ukázaly 17 + 88 + 0 = 105 %) a nad 3,9 má díru.
    #: Při target_low == 3,9 (výchozí) je shodné s `tbr1_percent`.
    below_target_percent: float = 0
    #: ⭐ B18.1 (2. 10. 2026, M-102): MEZINÁRODNÍ „nad cílem" — fixní prahy,
    #: ⛔ ne horní mez pacienta. `tar_std_percent` = > 10,0 kumulativně
    #: (cíl < 25 %), `tar_std_l1_percent` = 10,1–13,9 (rozpad, bez cíle).
    #: ⛔ `None` = nespočteno (starší data / ruční konstrukce) ≠ 0 % (DK11);
    #: report pak u standardního pásma vezme `tar1_percent` (je shodné),
    #: u vlastního pásma ukáže „—".
    tar_std_percent: Optional[float] = None
    tar_std_l1_percent: Optional[float] = None
    gri: float = 0
    gri_zone: str = "green"
    total_readings: int = 0
    sensor_active_percent: float = 0
    expected_readings_per_day: int = 288
    missing_hours: float = 0
    missing_days: float = 0
    #: ⭐ B21.2 (2. 10. 2026, M-117): % času období pokrytého JEN řídkými daty
    #: (čtení po 10 a více min) — „z toho {X} % času jen z řídkých dat".
    #: ⛔ `None` = nespočteno (starší cache) ≠ 0 % (DK11).
    sparse_time_percent: Optional[float] = None
    daily_tir: List[dict] = []


class ReportInsulinData(BaseModel):
    avg_tdd: float = 0
    avg_rapid_daily: float = 0
    avg_slow_daily: float = 0
    total_rapid_doses: int = 0
    total_slow_doses: int = 0
    daily_tdd: List[dict] = []
    avg_bolus_timing_min: Optional[float] = None
    meals_with_bolus: int = 0
    meals_without_bolus: int = 0
    isf_estimates: List[dict] = []


class ReportDataQuality(BaseModel):
    period_days: int = 0
    valid_days: int = 0
    #: ⭐ B21.2 (2. 10. 2026, M-117): dny s ≥ 70 % času pokrytým CGM
    #: (`_dny_s_daty`). Banner 14 dní, nejistota procent (B21.5), AGP (B21.4).
    #: ⚠️ `valid_days` (dny s ≥ 1 čtením) zatím beze změny — čte ho Wellness
    #: a mobil (NOC-PRESKOCENO B21-2). `None` = nespočteno (starší cache).
    days_with_data: Optional[int] = None
    completeness_pct: float = 0
    cgm_coverage_pct: float = 0
    has_insulin_data: bool = False
    has_slow_insulin: bool = False
    has_meal_data: bool = False
    has_iob_data: bool = False
    has_garmin_data: bool = False
    warnings: List[str] = []
    # O-05: nepovinne sekce reportu (Oura/HbA1c/weight/morning-strain/nutrition/
    # snapshot), ktere SELHALY vyjimkou (ne "chybi data"). Sanitizovane — jen
    # "<sekce>: <TridaVyjimky>" (BEZ PHI/hodnot). Prazdny seznam = vse OK.
    degraded_sections: List[str] = []
    data_from: str = ""
    data_to: str = ""
    generated_at: str = ""
    #: ⭐ R-2 c (majitel 3. 11. 2026): kvalita dat V LÉKAŘSKÉM REPORTU počítá
    #: jídla jen za UZAVŘENÉ dny (horní mez `< period_to` = do včerejška).
    #: ⛔ Pole výš (`warnings`, `completeness_pct`, `has_meal_data`) čte mobil
    #: (`report_data.dart`, náhled exportu) ⇒ zůstávají BEZE ZMĚNY (s dneškem).
    #: Tahle tři jsou ADITIVNÍ, čte je jen `report_html`. `None` = starší cache
    #: ⇒ report vezme dosavadní pole.
    report_meal_count_closed: Optional[int] = None
    report_completeness_pct: Optional[float] = None
    report_warnings: Optional[List[str]] = None


class ReportDataResponse(BaseModel):
    period_days: int
    period_from: str
    period_to: str
    generated_at: str
    patient_name: str = "Pacient"
    cgm: ReportCGMData
    insulin: ReportInsulinData
    quality: ReportDataQuality
    advanced: dict = {}  # M150h: MODD, LBGI/HBGI, hypo events, dawn (B21.6: bez MAGE)


class AGPDataPoint(BaseModel):
    hour_minute: float
    p5: float
    p25: float
    p50: float
    p75: float
    p95: float


# ⭐⭐ B21.4 (2. 10. 2026, M-116): AGP podle mezinárodního doporučení [L4-17].
# Dřív sloty 5 min a slotu stačily 2 hodnoty ⇒ u 7denního reportu 7 hodnot na
# slot a JEDNO noční hypo vytvořilo „pásmo 5 %" pod 3,9. Nově:
#   * sloty 15 min, percentily 5/25/50/75/95 VÁŽENÉ ČASEM (`gs.vahy_casem`,
#     `gs.percentile_vazeny` — při stejných vahách = dřívější interpolace);
#   * slot se kreslí jen s daty aspoň ze 7 RŮZNÝCH dní (jinak mezera v pásmu);
#   * kolik dní s daty má report (≥ 14 normálně, 10–13 „orientační",
#     < 10 se AGP nekreslí) rozhoduje šablona podle `quality.days_with_data`.
AGP_SLOT_MIN = 15
AGP_MIN_RUZNYCH_DNI_NA_SLOT = 7
AGP_PERCENTILY = (5, 25, 50, 75, 95)


def _agp_body(readings, okno, *, s_mezerami: bool = False) -> list:
    """⭐ B21.4: AGP body (dicty ``hour_minute``, ``p5``…``p95``) z čtení
    jednoho senzoru na úsek (po arbitráži). ``okno`` = (od, do) pro váhy.

    ``s_mezerami=True`` (report) ⇒ vrací všech 96 slotů a slot bez dat ze
    7 různých dní má percentily ``None`` (graf nakreslí MEZERU, ne spojnici
    přes chybějící čas). ``False`` (API pro appku) ⇒ takový slot vynechá.
    Žádný slot s daty ⇒ ``[]``. Slot = lokální čas v zóně reportu.
    """
    rows = [r for r in readings if r.value is not None and r.timestamp is not None]
    vahy = gs.vahy_casem([r.timestamp for r in rows], okno=okno)
    sloty: dict[int, list] = {}
    dny: dict[int, set] = {}
    for r, w in zip(rows, vahy):
        lt = to_local(r.timestamp)
        slot = (lt.hour * 60 + lt.minute) // AGP_SLOT_MIN
        sloty.setdefault(slot, []).append((r.value, w))
        dny.setdefault(slot, set()).add(lt.date())
    out = []
    ma_data = False
    for slot in range(1440 // AGP_SLOT_MIN):
        hm = round(slot * AGP_SLOT_MIN / 60, 3)
        pary = sloty.get(slot, [])
        if (len(dny.get(slot, ())) < AGP_MIN_RUZNYCH_DNI_NA_SLOT
                or not any(w > 0 for _v, w in pary)):
            if s_mezerami:
                out.append({"hour_minute": hm,
                            **{f"p{p}": None for p in AGP_PERCENTILY}})
            continue
        vals = [v for v, _w in pary]
        ws = [w for _v, w in pary]
        entry = {"hour_minute": hm}
        for p in AGP_PERCENTILY:
            entry[f"p{p}"] = round(gs.percentile_vazeny(vals, ws, p), 2)
        out.append(entry)
        ma_data = True
    return out if ma_data else []


def _calc_heatmap(cgm_rows, tir_high: float = 10.0) -> dict:
    """M162/M174: Build 7x24 heatmap grid from CGM readings. M174 adds sd_cgm + hypo_count.
    M237: tir_high param — patient-specific TAR threshold (default 10.0 mmol/L ADA).
    tar_count now counts readings > tir_high instead of hardcoded 10.0.
    tir_high stored in returned dict for downstream use in simplified heatmap coloring.
    """
    buckets = {}  # (weekday, hour) -> [values]
    # AUDIT-FIX 2026-07 (kap. 1 timezone): den v tydnu i hodina z PRAZSKEHO
    # casu, ne UTC — nocni cteni (00:00-02:00 leta) jinak padala do
    # predchoziho dne a posunute hodiny.
    for r in cgm_rows:
        _lt = to_local(r.timestamp)
        wd = _lt.weekday()  # 0=Mon
        h = _lt.hour
        buckets.setdefault((wd, h), []).append(r.value)
    grid = []
    cgm_min, cgm_max = 999.0, 0.0
    for wd in range(7):
        for h in range(24):
            vals = buckets.get((wd, h))
            if vals:
                avg = round(pystats.mean(vals), 1)
                cgm_min = min(cgm_min, avg)
                cgm_max = max(cgm_max, avg)
                sd = round(pystats.stdev(vals), 2) if len(vals) >= 2 else None
                hypo_cnt = sum(1 for v in vals if v < 3.9)
                tar_cnt = sum(1 for v in vals if v > tir_high)  # M237: patient-specific threshold
                grid.append({"weekday": wd, "hour": h, "avg_cgm": avg,
                             "sd_cgm": sd, "hypo_count": hypo_cnt,
                             "tar_count": tar_cnt, "count": len(vals)})
            else:
                grid.append({"weekday": wd, "hour": h, "avg_cgm": None,
                             "sd_cgm": None, "hypo_count": 0,
                             "tar_count": 0, "count": 0})
    # ⭐⛔ KOLIK ZE 168 BUNĚK VŮBEC ŠLO HODNOTIT (2026-08-27).
    #
    # `_calc_heatmap_patterns` i `_detect_tar_clusters` staví lookup jen
    # z buněk s `count >= 3`. Když jich je málo (řídké Libre skeny, senzor
    # nasazený tři dny), vrátí obě funkce PRÁZDNÝ seznam — a report to
    # vykreslil ZELENĚ: „✓ Zadne opakujici se vzorce ... detekovany
    # v poslednich 30 dnech." Prázdný výsledek detektoru není negativní nález;
    # je to informace o tom, že detektor neměl na čem běžet.
    # Report proto musí vědět, KOLIK buněk mělo dost dat.
    _cells_with_data = sum(1 for c in grid if (c.get("count") or 0) >= 3)
    return {"grid": grid, "cgm_min": cgm_min if cgm_min < 999 else 0,
            "cgm_max": cgm_max, "tir_high": tir_high,  # M237: pass threshold downstream
            "cells_with_data": _cells_with_data,
            "cells_total": len(grid),
            # P3b: zkratky dnů podle jazyka reportu (cs beze změny).
            "weekday_labels": _tr("report.weekdays_short").split(",")}


def _calc_heatmap_patterns(heatmap: dict, period_days: int = 0) -> list:
    """M182+M187: Detect recurring patterns from 7x24 heatmap grid.
    M187: Adds occurrence_count, total_possible, confidence per pattern.
    Returns up to 5 patterns sorted by severity (high > medium > low).
    Patterns with occurrence_count < 2 are filtered out.
    """
    grid = heatmap.get("grid", [])
    wd_labels = heatmap.get("weekday_labels", _tr("report.weekdays_short").split(","))
    if not grid:
        return []

    # Build lookup: only cells with enough data (count >= 3)
    lookup: dict[tuple, float] = {}
    sd_lookup: dict[tuple, float] = {}
    for cell in grid:
        if cell.get("avg_cgm") is not None and cell.get("count", 0) >= 3:
            lookup[(cell["weekday"], cell["hour"])] = cell["avg_cgm"]
            if cell.get("sd_cgm") is not None:
                sd_lookup[(cell["weekday"], cell["hour"])] = cell["sd_cgm"]

    if not lookup:
        return []

    def _confidence(occ: int) -> str:
        # M206: thresholds updated: ≥5 = high, 3-4 = medium, 2 = low, 1 = minimal
        if occ >= 5:
            return "high"
        if occ >= 3:
            return "medium"
        if occ == 2:
            return "low"
        return "minimal"  # occ == 1; shown with disclaimer

    patterns = []
    _sev_order = {"high": 0, "medium": 1, "low": 2, "minimal": 3}

    # --- Type A: Hypo cluster ---
    # Single-hour: avg_cgm < 3.9 for ≥2 different weekdays at hour h
    hypo_hours_done: set = set()
    for h in range(24):
        hypo_wds = [wd for wd in range(7) if lookup.get((wd, h), 99) < 3.9]
        if len(hypo_wds) >= 2:
            vals = [lookup[(wd, h)] for wd in hypo_wds]
            avg_cgm = round(pystats.mean(vals), 2)
            wd_names = [wd_labels[wd] for wd in hypo_wds]
            occ = len(hypo_wds)
            patterns.append({
                "type": "hypo_cluster",
                "description": _tr("report.hm_pattern.hypo_cluster", days=", ".join(wd_names), hours=f"{h}", avg=avg_cgm),
                "weekdays": wd_names,
                "hours": [h],
                "avg_cgm": avg_cgm,
                "severity": "high" if avg_cgm < 3.5 else "medium",
                "occurrence_count": occ,
                "total_possible": 7,
                "confidence": _confidence(occ),
            })
            hypo_hours_done.add(h)

    # Adjacent-hour check: ≥2 weekdays with hypo at h OR h+1
    for h in range(23):
        if h in hypo_hours_done or (h + 1) in hypo_hours_done:
            continue
        adj_wds = [wd for wd in range(7) if
                   lookup.get((wd, h), 99) < 3.9 or lookup.get((wd, h + 1), 99) < 3.9]
        if len(adj_wds) >= 2:
            vals = [lookup[(wd, hh)] for wd in adj_wds for hh in (h, h + 1)
                    if lookup.get((wd, hh), 99) < 3.9]
            if vals:
                avg_cgm = round(pystats.mean(vals), 2)
                wd_names = [wd_labels[wd] for wd in adj_wds]
                occ = len(adj_wds)
                patterns.append({
                    "type": "hypo_cluster",
                    "description": _tr("report.hm_pattern.hypo_cluster", days=", ".join(wd_names), hours=f"{h}-{h + 1}", avg=avg_cgm),
                    "weekdays": wd_names,
                    "hours": [h, h + 1],
                    "avg_cgm": avg_cgm,
                    "severity": "high" if avg_cgm < 3.5 else "medium",
                    "occurrence_count": occ,
                    "total_possible": 7,
                    "confidence": _confidence(occ),
                })
                hypo_hours_done.update([h, h + 1])

    # --- Type B: Hyper repeat ---
    # avg_cgm > 9.0 for ≥3 different weekdays at same hour
    for h in range(24):
        hyper_wds = [wd for wd in range(7) if lookup.get((wd, h), 0) > 9.0]
        if len(hyper_wds) >= 3:
            vals = [lookup[(wd, h)] for wd in hyper_wds]
            avg_cgm = round(pystats.mean(vals), 2)
            wd_names = [wd_labels[wd] for wd in hyper_wds]
            occ = len(hyper_wds)
            patterns.append({
                "type": "hyper_repeat",
                "description": _tr("report.hm_pattern.recurring_hyper", days=", ".join(wd_names), hours=f"{h}", avg=avg_cgm),
                "weekdays": wd_names,
                "hours": [h],
                "avg_cgm": avg_cgm,
                "severity": "high" if avg_cgm > 13.9 else "medium",
                "occurrence_count": occ,
                "total_possible": 7,
                "confidence": _confidence(occ),
            })

    # --- Type C: Out of range window ---
    # Average avg_cgm across all weekdays for a single hour is outside 3.9–10.0
    # Pick the worst (most extreme) hour only to avoid duplicates
    oor_candidates = []
    for h in range(24):
        vals = [lookup[(wd, h)] for wd in range(7) if (wd, h) in lookup]
        if len(vals) >= 3:
            avg_cgm = pystats.mean(vals)
            if avg_cgm < 3.9 or avg_cgm > 10.0:
                dist = max(3.9 - avg_cgm, avg_cgm - 10.0)
                oor_candidates.append((dist, h, avg_cgm, len(vals)))
    if oor_candidates:
        oor_candidates.sort(reverse=True)
        _, h, avg_cgm, occ = oor_candidates[0]
        avg_cgm = round(avg_cgm, 2)
        oor_dir = _tr("report.hm_pattern.dir_low") if avg_cgm < 3.9 else _tr("report.hm_pattern.dir_high")
        if occ >= 2:
            patterns.append({
                "type": "out_of_range",
                # ⭐ D8-5 (6. 10. 2026, S5-124 / T-29): „Stabilne mimo cil" →
                # „Prumer hodiny mimo 3,9–10,0" (pásmo z STD_TIR_*; výběr hodiny
                # i `severity` beze změny).
                "description": _tr("report.d8.hm_mimo_pasmo", hours=f"{h}", avg=avg_cgm, direction=oor_dir,
                                   low=_mmol_d85(STD_TIR_LOW), high=_mmol_d85(STD_TIR_HIGH)),
                "weekdays": wd_labels,
                "hours": [h],
                "avg_cgm": avg_cgm,
                "severity": "high" if avg_cgm < 3.5 or avg_cgm > 13.9 else "medium",
                "occurrence_count": occ,
                "total_possible": 7,
                "confidence": _confidence(occ),
            })

    # --- Type D: Stable window ---
    # Hour with lowest average SD across weekdays
    hour_sds = []
    for h in range(24):
        sds = [sd_lookup[(wd, h)] for wd in range(7) if (wd, h) in sd_lookup]
        if len(sds) >= 3:
            hour_sds.append((pystats.mean(sds), h, len(sds)))
    if hour_sds:
        hour_sds.sort()
        best_avg_sd, best_h, occ_d = hour_sds[0]
        vals_best = [lookup[(wd, best_h)] for wd in range(7) if (wd, best_h) in lookup]
        avg_cgm_best = round(pystats.mean(vals_best), 2) if vals_best else 0.0
        if occ_d >= 2:
            patterns.append({
                "type": "stable_window",
                "description": _tr("report.hm_pattern.most_stable", hours=f"{best_h}-{best_h + 1}", sd=best_avg_sd),
                "weekdays": wd_labels,
                "hours": [best_h],
                "avg_cgm": avg_cgm_best,
                "severity": "low",
                "occurrence_count": occ_d,
                "total_possible": 7,
                "confidence": _confidence(occ_d),
            })

    patterns.sort(key=lambda p: _sev_order.get(p["severity"], 3))
    return patterns[:5]


def _detect_tar_clusters(heatmap: dict, tir_high: float = 10.0) -> list:
    """M231: Detect recurring TAR (hyperglycemia) patterns from 7x24 heatmap grid.
    TAR cluster = day+hour cell where avg CGM > tir_high on ≥2 different weekdays.
    Analogous to hypo_cluster detection in _calc_heatmap_patterns().
    Severity: high = avg > 13.9 (TAR2), medium = avg > tir_high (TAR1).
    Confidence: Spolehlivy ≥5, Pravdepodobny 3-4, Predbezny 2.
    Returns up to 5 clusters sorted by severity desc, occurrence desc.
    """
    grid = heatmap.get("grid", [])
    wd_labels = heatmap.get("weekday_labels", _tr("report.weekdays_short").split(","))
    _TAR2_THRESH = 13.9
    if not grid:
        return []

    # Build lookup: only cells with enough data (count >= 3)
    lookup: dict[tuple, float] = {}
    for cell in grid:
        if cell.get("avg_cgm") is not None and cell.get("count", 0) >= 3:
            lookup[(cell["weekday"], cell["hour"])] = cell["avg_cgm"]

    if not lookup:
        return []

    def _confidence(occ: int) -> str:
        if occ >= 5:
            return "Spolehlivy"
        if occ >= 3:
            return "Pravdepodobny"
        return "Predbezny"  # occ == 2

    clusters = []
    tar_hours_done: set = set()

    # Single-hour: avg_cgm > tir_high for ≥2 different weekdays at hour h
    for h in range(24):
        tar_wds = [wd for wd in range(7) if lookup.get((wd, h), 0) > tir_high]
        if len(tar_wds) >= 2:
            vals = [lookup[(wd, h)] for wd in tar_wds]
            avg_cgm = round(pystats.mean(vals), 2)
            wd_names = [wd_labels[wd] for wd in tar_wds]
            occ = len(tar_wds)
            clusters.append({
                "type": "tar_cluster",
                "description": _tr("report.hm_pattern.tar_cluster", days=", ".join(wd_names), hours=f"{h}", avg=avg_cgm),
                "weekdays": wd_names,
                "hours": [h],
                "avg_cgm": avg_cgm,
                "severity": "high" if avg_cgm > _TAR2_THRESH else "medium",
                "occurrence_count": occ,
                "total_possible": 7,
                "confidence": _confidence(occ),
                "tir_high": tir_high,
            })
            tar_hours_done.add(h)

    # Adjacent-hour: ≥2 weekdays with TAR at h OR h+1 (catch multi-hour blocks)
    for h in range(23):
        if h in tar_hours_done or (h + 1) in tar_hours_done:
            continue
        adj_wds = [wd for wd in range(7) if
                   lookup.get((wd, h), 0) > tir_high or lookup.get((wd, h + 1), 0) > tir_high]
        if len(adj_wds) >= 2:
            vals = [lookup[(wd, hh)] for wd in adj_wds for hh in (h, h + 1)
                    if lookup.get((wd, hh), 0) > tir_high]
            if vals:
                avg_cgm = round(pystats.mean(vals), 2)
                wd_names = [wd_labels[wd] for wd in adj_wds]
                occ = len(adj_wds)
                clusters.append({
                    "type": "tar_cluster",
                    "description": _tr("report.hm_pattern.tar_cluster", days=", ".join(wd_names), hours=f"{h}-{h + 1}", avg=avg_cgm),
                    "weekdays": wd_names,
                    "hours": [h, h + 1],
                    "avg_cgm": avg_cgm,
                    "severity": "high" if avg_cgm > _TAR2_THRESH else "medium",
                    "occurrence_count": occ,
                    "total_possible": 7,
                    "confidence": _confidence(occ),
                    "tir_high": tir_high,
                })
                tar_hours_done.update([h, h + 1])

    _sev_order = {"high": 0, "medium": 1}
    clusters.sort(key=lambda c: (_sev_order.get(c["severity"], 2), -c["occurrence_count"]))
    return clusters[:5]


async def _detect_exercise_tar(
    activity_pairs: list,
    cgm_rows: list,
    tir_high: float = 10.0,
    days: int = 30,
    steps_threshold: int = 7500,
    db=None,
    user_id: int | None = None,
    period_from: datetime | None = None,
) -> dict:
    """M238/M246: Detekce post-cviceni hyperglykemie (Exercise-induced TAR).

    Riddell MC, Lancet Diabetes Endocrinol 2017:
    Replenishment glykogenu po cviceni zvysuje riziko TAR 2-6h po aktivite.

    M246 hybrid triggers (OR):
      a) Kroky > steps_threshold (7500, original M238)
      b) HR zona 4/5 (>150 bpm) po dobu >15 min v danem dni
      c) Kroky > 130% 30d prumeru

    M246 delayed window:
      Pokud aktivita 14-18h → kontroluj TAR v okne 20-02h (next day).
    """
    if not activity_pairs and db is None:
        return {"available": False, "reason": "no_step_data"}

    # ⚠️ Pozor: `db is None` výš je v produkci VŽDY False (volající předává
    # `db=db`, viz ~:6613), takže tenhle brzký návrat sám o sobě prázdná data
    # NEODCHYTÍ. Skutečné rozhodnutí „je z čeho hodnotit?" padá níž, u
    # `if not active_dates` — viz komentář tam. ⛔ Nemazat tuhle větev, drží
    # kontrakt pro volání bez DB (testy, dávkové přepočty).
    total_step_days = len(activity_pairs) if activity_pairs else 0
    step_days_pct = round(total_step_days / days * 100, 1) if days > 0 else 0.0

    # --- M246: Build per-date trigger map ---
    # trigger_map: date_str -> set of trigger types
    _trigger_map: dict[str, set] = {}

    # (a) Fixed threshold: kroky > 7500
    for p in activity_pairs:
        if p.get("steps", 0) > steps_threshold:
            _trigger_map.setdefault(p["date"], set()).add("kroky")

    # (c) Relative threshold: kroky > 130% of 30d avg
    # ⭐⛔ 18. 9. 2026: `is not None` místo `> 0`. Průměr, proti kterému se
    # poměřuje „neobvykle aktivní den", musí být průměr PACIENTA — a k tomu
    # patří i dny, kdy ležel. Vyřazením nul průměr systematicky rostl, práh
    # 130 % se posouval nahoru a po nemoci se skutečný návrat k pohybu
    # nezachytil jako aktivní den. ⚠️ Práh se tím u pacientů s klidovými dny
    # SNÍŽÍ → aktivních dnů bude víc. To je zamýšlené, ⛔ ne regrese.
    _all_steps = [p["steps"] for p in activity_pairs
                  if p.get("steps") is not None]
    _avg_steps_30d = pystats.mean(_all_steps) if _all_steps else 0
    _relative_thresh = round(_avg_steps_30d * 1.3) if _avg_steps_30d > 0 else steps_threshold
    for p in activity_pairs:
        if p.get("steps", 0) > _relative_thresh:
            _trigger_map.setdefault(p["date"], set()).add("relativni")

    # (b) HR trigger: HR >150 bpm for >15 min in a day
    _hr_active_dates: set = set()
    if db is not None and user_id is not None and period_from is not None:
        from models.health_connect_hr_reading import HealthConnectHRReading as _HCHR
        # P-04: lokalni den = report tz (per-user; default 'Europe/Prague')
        _day_col = func.date(func.timezone(_report_tz_sql(), _HCHR.timestamp)).label("day")
        _hr_q = await db.execute(
            select(_day_col,
                   func.count(_HCHR.id).label("cnt"),
                   func.min(_HCHR.timestamp).label("t_min"),
                   func.max(_HCHR.timestamp).label("t_max"))
            .where(_HCHR.user_id == user_id,
                   _HCHR.timestamp >= period_from,
                   _HCHR.heart_rate > 150)
            .group_by(_day_col)
        )
        for row in _hr_q.fetchall():
            # ⚠️⛔ POČET VZORKŮ NENÍ ČAS (oprava 2026-08-27).
            #
            # Původní podmínka byla `cnt >= 15` s komentářem „each HR reading
            # ≈ 1 min". Tenhle předpoklad platil pro jednu konkrétní kadenci —
            # a kadence se MĚNÍ: widget v2 posílá od 27. 8. 2026 tep zhruba
            # 1× za 1,7 min místo 1× za 5 min, Health Connect z hodinek umí
            # i 1× za 30 s. Se zahuštěním by tedy „15 minut v zóně 4/5"
            # nastalo klidně po 7 minutách běhu → z běžného dne by se stal
            # „aktivní den" a post-cvičební TAR by se počítal ze dnů, kdy se
            # netrénovalo. Je to TÁŽ třída chyby jako `MIN(HR)` jako klidový
            # tep (nález B2): metrika, jejíž hodnota závisí na hustotě
            # vzorkování, ne na pacientovi.
            #
            # Nově musí platit OBOJÍ: dost vzorků A rozpětí aspoň 15 minut
            # mezi prvním a posledním čtením nad 150 bpm v daném dni.
            # ⚠️ Rozpětí je horní odhad (mezi vzorky mohla být pauza), ale
            # oproti počtu vzorků je na kadenci NEZÁVISLÉ a chybuje na
            # bezpečnou stranu: den se označí jako aktivní jen tehdy, když
            # vysoký tep opravdu trval aspoň čtvrt hodiny kalendářního času.
            _span_min = 0.0
            if row.t_min is not None and row.t_max is not None:
                _span_min = (row.t_max - row.t_min).total_seconds() / 60.0
            if row.cnt >= 15 and _span_min >= 15.0:
                d_str = str(row.day)
                _hr_active_dates.add(d_str)
                _trigger_map.setdefault(d_str, set()).add("HR")

    active_dates = set(_trigger_map.keys())
    if not active_dates:
        # ⛔⭐ NULA AKTIVNÍCH DNÍ NENÍ NEGATIVNÍ NÁLEZ (oprava 2026-08-27).
        #
        # Do téhle opravy se tu vracelo natvrdo `"available": True`, a report
        # to vykreslil ZELENĚ: „✓ Žádná post-cvičební hyperglykémie
        # detekována (0 aktivních dní hodnoceno)." Uživatel bez hodinek tedy
        # v LÉKAŘSKÉM REPORTU dostal potvrzení nálezu, který se nikdy
        # nehodnotil. Správná větev (`if not _ex_tar_available` →
        # „nelze hodnotit") byla přitom v `report_html.py` napsaná —
        # jen se do ní nedalo dostat.
        #
        # Rozlišujeme proto DVA různé stavy (a report je vykresluje jinak):
        #   available=False → NEMÁME kroková data → nelze hodnotit
        #   available=True + exercise_day_count=0 → data máme, ale v období
        #       nebyl žádný aktivní den → není co hodnotit (⛔ ne „✓ v pořádku")
        #
        # ⚠️ `_hr_active_dates` se sem nedá zahrnout: kdyby bylo neprázdné,
        # bylo by neprázdné i `active_dates` a tahle větev by se nespustila.
        # Dostupnost tedy visí VÝHRADNĚ na krokových datech — a `step_days_pct`
        # níž říká, za kolik procent dní je vůbec máme.
        return {
            "available": bool(activity_pairs),
            "reason": None if activity_pairs else "no_step_data",
            "exercise_day_count": 0,
            "exercise_evaluable_days": 0,
            "exercise_tar_count": 0,
            "exercise_tar_pct": 0.0,
            "step_days_pct": step_days_pct,
            "steps_threshold": steps_threshold,
            "tir_high": tir_high,
            "post_window": "14-22h local",
            "hr_active_days": len(_hr_active_dates),
            "avg_steps_30d": round(_avg_steps_30d) if _avg_steps_30d else 0,
            "relative_threshold": _relative_thresh,
        }

    # Lookup: date_str -> list of (hour_local, cgm_value)
    _cgm_by_date: dict = {}
    for r in cgm_rows:
        ts = r.timestamp
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        local_ts = ts.astimezone(_report_tz())  # P-04: per-user report tz
        d_str = local_ts.date().isoformat()
        _cgm_by_date.setdefault(d_str, []).append((local_ts.hour, float(r.value)))

    # ⛔⭐ HODNOTITELNÉ DNY (oprava 2026-08-27, druhá vrstva téhož nálezu).
    #
    # Oprava z rána vyřešila „nula aktivních dní" (available/exercise_day_count).
    # O patro níž ale zůstal ÚPLNĚ TENTÝŽ vzor: aktivní den, ve kterém CGM
    # v oknech po aktivitě NEMĚŘILO, se počítal do jmenovatele
    # `exercise_day_count`, ale TAR v něm nikdy vzniknout nemohl. Report pak
    # napsal zeleně „✓ Zadna post-cviceni hyperglykemie detekovana
    # (5 aktivnich dni hodnoceno)" — a těch pět dní se nehodnotilo, jen se
    # spočítaly kroky.
    #
    # Hodnotitelný den = aktivní den, který má ALESPOŇ JEDNO CGM čtení
    # v primárním (14–22 h) NEBO v opožděném (20–02 h) okně. Jmenovatel
    # procenta i věta v reportu se opírají o něj.
    _evaluable_dates: set = set()
    for d_str in active_dates:
        _date_obj_e = datetime.fromisoformat(d_str).date()
        _next_e = (_date_obj_e + timedelta(days=1)).isoformat()
        _has_primary = any(14 <= h < 22 for h, _v in _cgm_by_date.get(d_str, []))
        _has_delayed = (
            any(h >= 20 for h, _v in _cgm_by_date.get(d_str, []))
            or any(h < 2 for h, _v in _cgm_by_date.get(_next_e, []))
        )
        if _has_primary or _has_delayed:
            _evaluable_dates.add(d_str)

    # Primary window: 14-22h local
    exercise_tar_days = 0
    _tar_details: list = []
    for d_str in active_dates:
        readings_post = [v for h, v in _cgm_by_date.get(d_str, []) if 14 <= h < 22]
        _triggers = sorted(_trigger_map[d_str])
        if readings_post and any(v > tir_high for v in readings_post):
            exercise_tar_days += 1
            _tar_details.append({
                "date": d_str, "window": "14-22h",
                "triggers": _triggers, "confidence": "standardni",
            })

    # M246: Delayed window 20-02h — for activity between 14-18h
    delayed_tar_days = 0
    for d_str in active_dates:
        # Check if activity likely happened 14-18h (heuristic: active day)
        # Delayed window: 20h same day to 02h next day
        _date_obj = datetime.fromisoformat(d_str).date()
        _next_date_str = (_date_obj + timedelta(days=1)).isoformat()
        readings_delayed = (
            [v for h, v in _cgm_by_date.get(d_str, []) if h >= 20]
            + [v for h, v in _cgm_by_date.get(_next_date_str, []) if h < 2]
        )
        if readings_delayed and any(v > tir_high for v in readings_delayed):
            # Don't double-count if already counted in primary window
            if not any(d["date"] == d_str and d["window"] == "14-22h" for d in _tar_details):
                delayed_tar_days += 1
                _tar_details.append({
                    "date": d_str, "window": "20-02h (delayed)",
                    "triggers": sorted(_trigger_map[d_str]),
                    "confidence": "predbezny",
                })

    _total_tar = exercise_tar_days + delayed_tar_days
    return {
        "available": True,
        "exercise_day_count": len(active_dates),
        # ⭐ Kolik z aktivních dní šlo VŮBEC hodnotit (CGM měřilo v okně).
        # Bez toho „0 post-cvičebních hyperglykémií" znamená jak „žádná
        # nebyla", tak „nikdy jsme se nedívali".
        "exercise_evaluable_days": len(_evaluable_dates),
        "exercise_tar_count": _total_tar,
        # ⚠️ Jmenovatel je HODNOTITELNÝCH dní, ne aktivních — jinak by
        # výpadek senzoru vypadal jako zlepšení kompenzace.
        "exercise_tar_pct": (round(_total_tar / len(_evaluable_dates) * 100, 1)
                             if _evaluable_dates else 0.0),
        "step_days_pct": step_days_pct,
        "steps_threshold": steps_threshold,
        "tir_high": tir_high,
        "post_window": "14-22h + 20-02h delayed (M246)",
        "hr_active_days": len(_hr_active_dates),
        "avg_steps_30d": round(_avg_steps_30d) if _avg_steps_30d else 0,
        "relative_threshold": _relative_thresh,
        "delayed_tar_count": delayed_tar_days,
        # AUDIT-FIX 2026-06 v6: pevné chronologické řazení (active_dates nemá
        # garantované pořadí → po restartu se epizody prohazovaly; jen kosmetika).
        "tar_details": sorted(_tar_details, key=lambda d: (d["date"], d["window"])),
    }


def _calc_weekday_weekend(cgm_rows, insulin_doses, days: int,
                          tir_low: float = 3.9, tir_high: float = 10.0) -> dict:
    """M172: Weekday vs weekend TIR/CGM/CV/TDD breakdown.

    🔴 OPRAVA 18. 9. 2026 — `tir_low`/`tir_high` z profilu pacienta.

    🪤 CO TU BYLO: pásma se počítala INLINE natvrdo (`3.9 <= v <= 10.0`,
    `v > 10.0`), zatímco headline TIR, denní karty, noc/den i graf TIR ve
    STEJNÉM dokumentu už od M217 počítají z ``user_profiles.target_low/high``.
    ⇒ Lékařka měla v jednom reportu dvě NESROVNATELNÁ čísla („TIR 62 %" nahoře,
    „pracovní dny 74 % / víkend 71 %" dole) a **neměla jak poznat**, že každé
    je za jiné rozmezí. Přesně nález **AUD8-004**, jen na jiném místě.

    ⛔ Proto se pásma nově počítají :func:`services.glucose_stats.
    glucose_band_percentages` — tatáž funkce a tytéž prahy jako zbytek reportu.
    ⚠️ `tbr1` (<3,9) a `tbr2` (<3,0) zůstávají na FIXNÍCH klinických prazích
    (ATTD/Battelino 2019) — stejně jako všude jinde v reportu.
    ⚠️ Výchozí hodnoty parametrů (3,9/10,0) drží chování starých/přímých volání
    beze změny; produkční volání předává prahy explicitně (~ř. 6137).
    """
    import math as _m
    # AUDIT-FIX 2026-07 (kap. 1 timezone): vsedni den/vikend + denni mnoziny
    # z PRAZSKEHO data, ne UTC (patecni pozdni vecer jinak padal do vikendu
    # obracene a nocni cteni do spatneho dne).
    _local_dates = [to_local(r.timestamp).date() for r in cgm_rows]
    wd_vals = [r.value for r, d in zip(cgm_rows, _local_dates) if d.weekday() < 5]
    we_vals = [r.value for r, d in zip(cgm_rows, _local_dates) if d.weekday() >= 5]
    wd_days_set = {d for d in _local_dates if d.weekday() < 5}
    we_days_set = {d for d in _local_dates if d.weekday() >= 5}

    def _block(vals, dose_list, day_set):
        n = len(vals)
        dc = len(day_set)
        if n == 0 or dc == 0:
            return {"tir_percent": 0, "tbr1_percent": 0, "tbr2_percent": 0, "tar1_percent": 0,
                    "avg_cgm": 0, "cv_percent": 0, "avg_tdd": 0, "day_count": 0,
                    # ⚠️ Prahy i v prázdné větvi — šablona z nich staví popisek
                    # a ten musí sedět, i když jsou procenta 0.
                    "tir_low": tir_low, "tir_high": tir_high}
        avg = pystats.mean(vals)
        sd = _m.sqrt(sum((v - avg)**2 for v in vals) / n) if n > 1 else 0
        cv = round(sd / avg * 100, 1) if avg > 0 else 0
        # AUDIT-FIX 2026-07 (kap. 1 timezone): davka do dne dle PRAZSKEHO data
        # (day_set je nyni mnozina prazskych dat — viz _local_dates vyse)
        total_ins = sum(d.amount for d in dose_list if to_local(d.timestamp).date() in day_set)
        # ⛔ ŽÁDNÉ vlastní `sum(1 for v ...)` — definice pásem je jedna a je v
        # `services/glucose_stats.py` (viz docstring funkce výše).
        _b = gs.glucose_band_percentages(vals, tir_low=tir_low, tir_high=tir_high)
        return {
            "tir_percent": round(_b["tir"], 1),
            "tbr1_percent": round(_b["tbr1"], 1),
            "tbr2_percent": round(_b["tbr2"], 1),
            "tar1_percent": round(_b["tar1"], 1),
            "avg_cgm": round(avg, 2), "cv_percent": cv,
            "avg_tdd": round(total_ins / dc, 1), "day_count": dc,
            # ⭐ Prahy jdou ven s čísly — šablona podle nich popisuje sekci,
            # ať se popisek nemůže rozejít s výpočtem (to byl celý ten bug).
            "tir_low": tir_low, "tir_high": tir_high,
        }
    wd = _block(wd_vals, insulin_doses, wd_days_set)
    we = _block(we_vals, insulin_doses, we_days_set)
    diff = {"tir_diff": round(we["tir_percent"] - wd["tir_percent"], 1),
            "cgm_diff": round(we["avg_cgm"] - wd["avg_cgm"], 2),
            "tdd_diff": round(we["avg_tdd"] - wd["avg_tdd"], 1)}
    return {"weekday_stats": wd, "weekend_stats": we, "weekday_weekend_diff": diff}


#: ⭐ D8-6 (6. 10. 2026, rozhodnutí majitele 4, S5-50): noční hyperglykémie
#: po pozdním jídle (box reportu) — průměr noci nad 10,0 mmol/L (L4-01, horní
#: mez rozmezí; dřív 9,0 bez zdroje) NEBO maximum nad 11,0 (pravidlo
#: GlucoBite, beze změny). Jen nové pole `late_meal_night_hyper_pct_d86`.
NOCNI_HYPER_PRUMER_D86 = STD_TIR_HIGH
NOCNI_HYPER_MAX_D86 = 11.0


def _calc_eating_window(meal_times: list, cgm_rows: list, rapid_doses: list | None = None) -> dict:
    """M195: Eating window analysis — first/last meal times, late eating correlation with nocturnal hyper.
    M197 KOMPLETNI PREPIS UTC fix: timestamps konvertovany na Europe/Prague IHNED po prijeti,
    hodiny ulozeny jako float (ne datetime objekty) — eliminuje potencialni chybu pri min/max porovnavani.
    Target: last meal <= 17:00 (default). TODO: per-patient config.
    """
    from collections import defaultdict
    _tz = _report_tz()  # P-04: per-user report tz (default Europe/Prague)

    if not meal_times:
        return {"days_with_data": 0}

    # Krok 1: Preved VSECHNY timestamps na lokalni cas IHNED — uloz jen hour_float
    # Tím se vyhneme any problémům s porovnáváním timezone-aware datetime objektů.
    day_hours: dict = defaultdict(list)  # date → list of hour_float (local time)
    for ts in meal_times:
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        local_ts = ts.astimezone(_tz)
        day_key = local_ts.date()  # Prague local date
        hour_float = local_ts.hour + local_ts.minute / 60.0
        day_hours[day_key].append(hour_float)

    if not day_hours:
        return {"days_with_data": 0}

    # PERF-FIX 2026-07: puvodni vnitrni smycka `for r in cgm_rows` (nize)
    # rescanovala CELE cgm pole + delala astimezone() per bod PRO KAZDY pozdni
    # den → O(pozdni_dny × N). Nyni predpocitame lokalni cas kazdeho CGM ctceni
    # JEDNOU a zaindexujeme NOCNI cteni do dictu klicovaneho prazskym datem noci,
    # takze per-den vyhledani je O(1). Vysledek IDENTICKY:
    #   Puvodni okno noci pro den D: [D 22:00, (D+1) 04:00) v Praze (inkl./excl.).
    #   Cteni s lokalni hodinou >= 22 patri noci sveho data D=lt.date();
    #   cteni s hodinou < 4 patri noci PREDCHOZIHO dne D=lt.date()-1;
    #   cteni 04:00-21:59 do zadne noci nepatri.
    #   Hranice 22:00/04:00 lezi mimo prazsky DST prechod (02:00-03:00), takze
    #   wall-clock hodinove pasmo == instantovemu porovnani i pres zmenu casu.
    #   to_local == puvodni inline (naive->UTC->Praha). Poradi hodnot v ramci
    #   noci zachovano (cgm_rows je vzestupne dle casu).
    _night_by_date: dict = defaultdict(list)
    for r in cgm_rows:
        _lt = to_local(r.timestamp)   # naive -> UTC -> Europe/Prague (jako driv)
        _h = _lt.hour
        if _h >= 22:
            _night_by_date[_lt.date()].append(r.value)
        elif _h < 4:
            _night_by_date[_lt.date() - timedelta(days=1)].append(r.value)

    # Krok 2: Per den: first = min(hour_floats), last = max(hour_floats)
    first_meal_hours = []
    last_meal_hours = []
    window_hours_list = []
    late_eating_days = 0
    early_eating_days = 0
    workday_last_hours = []
    weekend_last_hours = []
    daily_data = []
    late_day_hyper_results = []
    late_day_hyper_results_d86 = []  # ⭐ D8-6

    _sorted_dates = sorted(day_hours.keys())
    for date_key in _sorted_dates:
        hours = day_hours[date_key]
        first_h = min(hours)
        last_h = max(hours)
        window_h = last_h - first_h

        first_meal_hours.append(first_h)
        last_meal_hours.append(last_h)
        window_hours_list.append(window_h)

        # Weekday z Prague datumu (ne UTC datumu)
        is_weekend = date_key.weekday() >= 5  # 0=Po..4=Pa, 5=So, 6=Ne
        if is_weekend:
            weekend_last_hours.append(last_h)
        else:
            workday_last_hours.append(last_h)

        if last_h > 19.0:
            late_eating_days += 1
        if last_h <= 17.0:
            early_eating_days += 1

        daily_data.append({
            "date": date_key.strftime("%d.%m"),
            "last_meal_hour": round(last_h, 2),
        })

        # Nocni hyperglykemie korelace pro pozdni jidla
        if last_h > 19.0:
            # PERF-FIX 2026-07: O(1) lookup misto rescanu celeho cgm_rows.
            # _night_by_date[date_key] == puvodni [D 22:00, (D+1) 04:00) okno.
            night_vals = _night_by_date.get(date_key, [])
            if len(night_vals) >= 3:
                avg_night = sum(night_vals) / len(night_vals)
                max_night = max(night_vals)
                late_day_hyper_results.append(avg_night > 9.0 or max_night > 11.0)
                # ⭐ D8-6 (S5-50): totéž s průměrem > 10,0 (L4-01) pro box reportu.
                late_day_hyper_results_d86.append(
                    avg_night > NOCNI_HYPER_PRUMER_D86 or max_night > NOCNI_HYPER_MAX_D86)

    n = len(day_hours)

    # M199: Filtruj outlier dny pri vypoctu prumeru prvniho/posledniho jidla.
    # Den kde "prvni jidlo" >= 12:00 = pravdepodobne nesnidal nebo nezaznamenal snidani
    # → vyloucit z avg_first aby nedeformoval prumer (napr. den jen s veceri).
    # Den kde "posledni jidlo" <= 11:00 = pravdepodobne jen snidane zaznamenana
    # → vyloucit z avg_last.
    valid_first_hours = [h for h in first_meal_hours if h < 12.0]
    valid_last_hours = [h for h in last_meal_hours if h > 11.0]
    excluded_days_first = len(first_meal_hours) - len(valid_first_hours)
    excluded_days_last = len(last_meal_hours) - len(valid_last_hours)

    avg_first = sum(valid_first_hours) / len(valid_first_hours) if valid_first_hours else None
    avg_last = sum(valid_last_hours) / len(valid_last_hours) if valid_last_hours else None

    # Eating window pouze z dnu kde mame OBOJE (snidane + vecere)
    valid_window_hours = [
        last_meal_hours[i] - first_meal_hours[i]
        for i in range(n)
        if first_meal_hours[i] < 12.0 and last_meal_hours[i] > 11.0
    ]
    avg_window = sum(valid_window_hours) / len(valid_window_hours) if valid_window_hours else None

    workday_avg = sum(workday_last_hours) / len(workday_last_hours) if workday_last_hours else None
    weekend_avg = sum(weekend_last_hours) / len(weekend_last_hours) if weekend_last_hours else None
    hyper_pct = None
    if late_day_hyper_results:
        hyper_pct = round(sum(1 for x in late_day_hyper_results if x) / len(late_day_hyper_results) * 100, 1)
    hyper_pct_d86 = None  # ⭐ D8-6: stejný jmenovatel (pozdní dny s ≥ 3 nočními hodnotami)
    if late_day_hyper_results_d86:
        hyper_pct_d86 = round(sum(1 for x in late_day_hyper_results_d86 if x)
                              / len(late_day_hyper_results_d86) * 100, 1)

    # M199: Debug log (zachovano z M198, aktualizovano)
    def _hhmm(h):
        if h is None:
            return "—"
        return f"{int(h):02d}:{int((h % 1) * 60):02d}"

    # 2026-08-04: schovano za REPORT_DEBUG_LOGS (drive WARNING pri kazdem
    # renderu se seznamem az 90 hodnot — viz _REPORT_DEBUG_LOGS nahore).
    if _REPORT_DEBUG_LOGS:
        logger.debug(
            f"EATING_WINDOW_DEBUG v2: n={n} total days, "
            f"valid_first={[round(h, 2) for h in valid_first_hours]}, "
            f"avg_first={_hhmm(avg_first)} ({avg_first:.2f}h), "
            f"excluded_first={excluded_days_first} dnu (prvni jidlo >=12:00), "
            f"avg_last={_hhmm(avg_last)}, avg_window={round(avg_window, 2) if avg_window else None}h"
        )

    # M269: Korelace last_meal_hour vs nocni CGM (22-06h)
    _corr_pairs = []  # list of (last_meal_hour, night_avg_cgm)
    for dd in daily_data:
        _lm_h = dd["last_meal_hour"]
        if _lm_h <= 11.0:
            continue
        # Parse date back from dd (date_key was used earlier)
        _dd_date_str = dd.get("date", "")  # "DD.MM" format
        # Find matching date_key from the days list
        pass  # We'll compute inline below

    # Recompute properly: iterate days_data again with date_key
    # FIX 3: Build night correction exclusion windows (rapid bolus without meal ±30min, 22-06h)
    _night_excl_windows: list[tuple] = []
    _night_corr_count = 0
    if rapid_doses:
        _meal_ts_set = set(meal_times)
        for d in rapid_doses:
            dts = d.timestamp
            if dts.tzinfo is None:
                dts = dts.replace(tzinfo=timezone.utc)
            dts_local = dts.astimezone(_tz)
            h = dts_local.hour
            if not (h >= 22 or h < 6):
                continue
            # Check no meal within ±30 min
            has_meal = any(abs((dts - mt).total_seconds()) <= 1800 for mt in _meal_ts_set)
            if not has_meal:
                _night_excl_windows.append((dts, dts + timedelta(hours=2)))
                _night_corr_count += 1

    _night_corr_data = []
    _night_corr_data_clean = []
    # PERF-FIX AUD8-015 (2026-08): puvodne se pro KAZDY den skenoval cely
    # cgm_rows (90 dni x 129 600 cteni = 11,7 M iteraci -> 6,8 s ciste CPU na
    # jednom workeru). Timestampy se ted normalizuji JEDNOU a nocni okno se
    # vyrizne bisectem. Mnozina hodnot i jejich poradi jsou identicke: rez
    # [bisect_left(_ns_nc), bisect_right(_ne_nc)) == puvodni podminka
    # `_ns_nc <= rts <= _ne_nc` nad vzestupne serazenym seznamem.
    # Pojistka: kdyby vstup nebyl serazeny (bisect by pak lhal), spadne se na
    # puvodni linearni sken — chovani je za kazdych okolnosti stejne jako driv.
    _nc_ts = []
    for r in cgm_rows:
        _rts = r.timestamp
        if _rts.tzinfo is None:
            _rts = _rts.replace(tzinfo=timezone.utc)
        _nc_ts.append(_rts)
    _nc_sorted = all(_nc_ts[i] <= _nc_ts[i + 1] for i in range(len(_nc_ts) - 1))
    for i_nc, date_key_nc in enumerate(_sorted_dates):
        if i_nc >= len(daily_data):
            break
        _lmh_nc = daily_data[i_nc]["last_meal_hour"]
        if _lmh_nc <= 11.0:
            continue
        # Night CGM: 22:00 same day to 06:00 next day
        _next_day_nc = date_key_nc + timedelta(days=1)
        _ns_nc = datetime(date_key_nc.year, date_key_nc.month, date_key_nc.day, 22, 0, tzinfo=_tz)
        _ne_nc = datetime(_next_day_nc.year, _next_day_nc.month, _next_day_nc.day, 6, 0, tzinfo=_tz)
        _nv_all = []
        _nv_clean = []
        if _nc_sorted:
            _lo_nc = bisect.bisect_left(_nc_ts, _ns_nc)
            _hi_nc = bisect.bisect_right(_nc_ts, _ne_nc)
            _idx_nc = range(_lo_nc, _hi_nc)
        else:  # pragma: no cover — pojistka pro neserazeny vstup
            _idx_nc = range(len(cgm_rows))
        for _i_r in _idx_nc:
            rts = _nc_ts[_i_r]
            if _ns_nc <= rts <= _ne_nc:
                _nv_all.append(cgm_rows[_i_r].value)
                # Exclude 2h window after each night correction
                in_excl = any(ws <= rts <= we for ws, we in _night_excl_windows)
                if not in_excl:
                    _nv_clean.append(cgm_rows[_i_r].value)
        if len(_nv_all) >= 3:
            _night_corr_data.append((_lmh_nc, pystats.mean(_nv_all)))
        if len(_nv_clean) >= 3:
            _night_corr_data_clean.append((_lmh_nc, pystats.mean(_nv_clean)))

    _corr_r = None
    # Use clean data (without correction windows) for correlation if available
    _use_clean = _night_corr_data_clean if len(_night_corr_data_clean) >= 5 else _night_corr_data
    _corr_n = len(_use_clean)
    _early_night_avg = None
    _late_night_avg = None
    if _corr_n >= 5:
        _xs = [p[0] for p in _use_clean]
        _ys = [p[1] for p in _use_clean]
        # Pearson r
        _mx = pystats.mean(_xs)
        _my = pystats.mean(_ys)
        _num = sum((_xs[i] - _mx) * (_ys[i] - _my) for i in range(_corr_n))
        _dx = sum((_xs[i] - _mx) ** 2 for i in range(_corr_n))
        _dy = sum((_ys[i] - _my) ** 2 for i in range(_corr_n))
        if _dx > 0 and _dy > 0:
            _corr_r = round(_num / (_dx ** 0.5 * _dy ** 0.5), 2)
    # Early vs late night avg (from clean data)
    _early_nc = [p[1] for p in _use_clean if p[0] < 18.0]
    _late_nc = [p[1] for p in _use_clean if p[0] >= 18.0]
    if len(_early_nc) >= 2:
        _early_night_avg = round(pystats.mean(_early_nc), 1)
    if len(_late_nc) >= 2:
        _late_night_avg = round(pystats.mean(_late_nc), 1)

    return {
        "days_with_data": n,
        "avg_first_meal_hour": round(avg_first, 2) if avg_first is not None else None,
        "avg_last_meal_hour": round(avg_last, 2) if avg_last is not None else None,
        "avg_window_hours": round(avg_window, 1) if avg_window is not None else None,
        "late_eating_days": late_eating_days,
        "early_eating_days": early_eating_days,
        "late_meal_night_hyper_pct": hyper_pct,
        # ⭐ D8-6 (6. 10. 2026, rozhodnutí 4, S5-50): noc s průměrem > 10,0
        # (L4-01) nebo maximem > 11,0. Čte JEN box pozdního jídla v šabloně;
        # staré pole (9,0) beze změny (úklid po 31. 10.).
        "late_meal_night_hyper_pct_d86": hyper_pct_d86,
        "workday_last_meal_hour": round(workday_avg, 2) if workday_avg is not None else None,
        "weekend_last_meal_hour": round(weekend_avg, 2) if weekend_avg is not None else None,
        "daily_data": daily_data,
        "excluded_days_first": excluded_days_first,
        "excluded_days_last": excluded_days_last,
        # M269: korelace last_meal × nocni CGM
        "night_cgm_correlation_r": _corr_r,
        "night_cgm_correlation_n": _corr_n,
        "night_cgm_early_avg": _early_night_avg,
        "night_cgm_late_avg": _late_night_avg,
        "night_correction_count": _night_corr_count,
    }


def _calc_night_safety(cgm_rows, rapid_doses, okno: tuple = denni_okna.NOC,
                       hypo_events: list | None = None,
                       udalosti_l2: list | None = None) -> dict:
    """M169: bezpečnost nočního okna — ⭐ B20.2 (3. 10. 2026, M-107).

    ``okno`` = :data:`services.denni_okna.NOC` (00:00–05:59, výchozí) nebo
    :data:`services.denni_okna.POZDNI_VECER` (22:00–23:59). Dřív jedno okno
    „noc 22:00–06:00" s VLASTNÍ definicí hypo (shluky < 3,9 ≥ 15 min mezi
    čteními, slučování do 30 min) ⇒ karta „Noc 22–06: 1×" a tabulka „noční
    hypo 0" si odporovaly.

    Nově:
      * epizody = :func:`detect_hypo_events` (⭐ jediná definice
        `services.cgm_epizody`, B20.1) nad CELOU řadou; do okna patří epizoda,
        která v něm ZAČALA (přes půlnoc ⇒ okno začátku, ``hypo_pres_pulnoc``);
      * ``min_cgm`` = nejnižší čtení v okně (lokální hodina pacienta);
      * ``hypo_l2`` = ⭐ B20.8: UDÁLOSTI pod 3,0 (≥ 15 min souvisle,
        :func:`detect_hypo_events_uroven2`), které v okně ZAČALY — totéž číslo
        jako seznam událostí v reportu (dřív epizody pod 3,9 s úrovní 2 uvnitř);
      * ``post_late_bolus_hypo`` = epizody s rychlou dávkou 1–3 h před začátkem.
    ``hypo_events`` = už spočtený výstup :func:`detect_hypo_events` (ať se
    nepočítá dvakrát); ``None`` ⇒ spočítá se tady. Totéž ``udalosti_l2``.
    """
    # AUDIT-FIX 2026-07 (kap. 1 timezone): okno z LOKÁLNÍ hodiny, ne UTC.
    _ns_hours = [to_local(r.timestamp).hour for r in cgm_rows]
    win_rows = [r for r, h in zip(cgm_rows, _ns_hours) if denni_okna.v_okne(h, okno)]
    if not win_rows:
        return {"min_cgm": None, "hypo_clusters": 0, "hypo_l2": 0,
                "hypo_pres_pulnoc": 0, "max_hypo_duration_min": 0,
                "post_late_bolus_hypo": 0}
    min_cgm = min(r.value for r in win_rows)
    if hypo_events is None:
        hypo_events = detect_hypo_events(sorted(cgm_rows, key=lambda r: r.timestamp))
    eps = [e for e in hypo_events if denni_okna.v_okne(e["hour"], okno)]
    if udalosti_l2 is None:
        udalosti_l2 = detect_hypo_events_uroven2(cgm_rows)
    l2_okno = [u for u in udalosti_l2 if denni_okna.v_okne(u["hour"], okno)]
    max_dur = max((e["duration_min"] for e in eps), default=0)
    if max_dur > 240:
        import structlog as _sl
        _sl.get_logger().warning("night_safety.max_hypo_duration_suspicious",
                                 max_dur_min=round(max_dur), clusters=len(eps))
    # Post-late-bolus hypo: rapid bolus 1-3h before the episode start
    post_late = 0
    for e in eps:
        _st = datetime.fromisoformat(e["start"])
        for d in rapid_doses:
            try:
                gap = (_st - d.timestamp).total_seconds()
            except TypeError:  # pragma: no cover — naive × aware (obrana)
                continue
            if 3600 <= gap <= 10800:  # 1-3h before
                post_late += 1
                break
    return {"min_cgm": round(min_cgm, 1), "hypo_clusters": len(eps),
            "hypo_l2": len(l2_okno),  # ⭐ B20.8
            "hypo_pres_pulnoc": sum(1 for e in eps if e.get("pres_pulnoc")),
            "max_hypo_duration_min": round(max_dur), "post_late_bolus_hypo": post_late}


#: ⭐ D2-2 (3. 10. 2026, K-D1-2): minimum dávek se ZNÁMÝM aktivním inzulinem,
#: od kterého report ukáže procento „dávka na dávku" (stacking), insight
#: a pravidlo „Časté korekce". Pod ním (nebo bez klíče ``doses_with_iob``,
#: DK11) jen „málo dat". ⚠️ PRAGMATICKÉ minimum podle rozhodnutí majitele
#: 3. 10. 2026, ⛔ ne konsenzus. Týká se jen ZOBRAZENÍ — definice stackingu,
#: výpočet ``stacking_pct`` i pole v datech beze změny. Renderer
#: (``report_html``) konstantu importuje (jeden zdroj).
STACKING_MIN_ZNAMYCH_DAVEK = 20


async def _calc_stacking_stats(user_id: int, db, rapid_doses: list, avg_daily_rapid_tdd: float = 0.0) -> dict:
    """M180+M186: Stacking risk detector with dynamic threshold.
    M186: dynamic_threshold = max(1.5, avg_daily_rapid_tdd * 0.10)
    M197: IOB lookup ONLY from records BEFORE injection (not after).
    Window: [dose.timestamp - 20min, dose.timestamp - 1min], ORDER BY timestamp DESC LIMIT 1.
    Ensures we capture IOB state before new dose — not after it was added to IOB.
    """
    dynamic_threshold = max(1.5, avg_daily_rapid_tdd * 0.10)
    threshold_method = "dynamic_10pct_tdd" if avg_daily_rapid_tdd * 0.10 > 1.5 else "minimum_1.5u"
    empty = {
        "total_stacking_events": 0,
        "stacking_pct": 0.0,
        "avg_iob_at_stacking": 0.0,
        "max_combined_iob": 0.0,
        "stacking_events": [],
        "has_data": False,
        "threshold_used": round(dynamic_threshold, 2),
        "threshold_method": threshold_method,
        "doses_with_iob": 0,      # ⭐ D1-4 (B24.6)
        "doses_unknown_iob": 0,   # ⭐ D1-4 (B24.6)
    }
    if not rapid_doses:
        return empty

    stacking_events = []
    doses_with_iob = 0
    total = len(rapid_doses)

    for dose in rapid_doses:
        # M197: ONLY look up IOB BEFORE the injection (not after).
        # The IOB record at or after dose.timestamp already includes this new dose.
        # Window: [dose - 20min, dose - 1min] → nearest record BEFORE injection.
        iob_r = await db.execute(
            select(IOBTimeline.iob_value)
            .where(IOBTimeline.user_id == user_id,
                   IOBTimeline.timestamp <= dose.timestamp - timedelta(minutes=1),
                   IOBTimeline.timestamp >= dose.timestamp - timedelta(minutes=20))
            .order_by(IOBTimeline.timestamp.desc())
            .limit(1))
        iob_val = iob_r.scalar()
        if iob_val is None:
            continue
        doses_with_iob += 1
        iob_at = round(float(iob_val), 2)
        combined = round(iob_at + float(dose.amount), 2)
        if iob_at > dynamic_threshold:
            stacking_events.append({
                "timestamp_dt": dose.timestamp,          # M200: datetime objekt pro spravne razeni
                "timestamp": dose.timestamp.isoformat(), # zachovano pro API kompatibilitu
                "ts_local": fmt_datetime(dose.timestamp),
                "iob_at_injection": iob_at,
                "dose_u": round(float(dose.amount), 1),
                "combined_iob": combined,
            })

    # ⭐ D1-4 (3. 10. 2026, B24.6 / N3-B24-1): kolik dávek mělo ZNÁMÝ aktivní
    # inzulin před podáním a u kolika neznámý (⛔ chybějící ≠ 0, DK11).
    doses_unknown_iob = total - doses_with_iob
    if doses_with_iob == 0:
        return {**empty, "doses_with_iob": 0, "doses_unknown_iob": doses_unknown_iob}

    n_stacking = len(stacking_events)
    # M200: Chronologicke razeni dle datetime objektu (ne ISO string — riziko mixed tzinfo)
    sorted_events = sorted(stacking_events, key=lambda x: x["timestamp_dt"])
    # max_combined_iob z celeho listu (pred trunkacistejna na top 20)
    max_combined = round(max(e["combined_iob"] for e in stacking_events), 2) if stacking_events else 0.0
    shown = sorted_events[:20]
    return {
        "total_stacking_events": n_stacking,
        # ⭐ D1-4 (B24.6): jmenovatel = jen dávky se ZNÁMÝM aktivním inzulinem.
        # 🪤 Dřív `/ total` (všechny dávky) ⇒ dávky s neznámým IOB se tiše
        # počítaly jako „bez stackingu". Definice stackingu beze změny.
        # Model: 60 dávek, IOB známý u 30, stacking 12 ⇒ dřív 20 %, nově 40 %.
        "stacking_pct": round(n_stacking / doses_with_iob * 100, 1),
        "doses_with_iob": doses_with_iob,
        "doses_unknown_iob": doses_unknown_iob,
        "avg_iob_at_stacking": round(pystats.mean(
            e["iob_at_injection"] for e in stacking_events), 2) if stacking_events else 0.0,
        "max_combined_iob": max_combined,
        "stacking_events": shown,
        "stacking_events_shown": len(shown),
        "has_data": True,
        "threshold_used": round(dynamic_threshold, 2),
        "threshold_method": threshold_method,
    }


# AUDIT-FIX 2026-07 (kap. 5.1) → migrace 0071: FALLBACK prevod pseudojednotky
# na ODHAD gramu sacharidu.
#
# Od migrace 0071 nesou `rescue_events` skutecne `carbs_grams`, takze tahle
# konstanta uz NENI hlavni cesta — pouziva se jen pro radky, ktere gramaz
# nemaji (napr. dosynchronizovane starsim APK po migraci). Hodnota 5,0 g
# ZUSTAVA zamerne stejna: migrace jí dopocitala historii, takze kdyby se tady
# lisila, dva radky se stejnym obsahem by v reportu mely jinou gramaz.
# Zduvodneni faktoru (a proc je to ODHAD, ne merena hodnota):
# services/rescue_carbs.py.
RESCUE_GRAMS_PER_UNIT = 5.0

# Popisky typu sacharidu do reportu. ⭐ 20. 11. 2026 (1.56.3): s diakritikou — dřívější
# „ASCII-only (PDF pipeline)" byla jen zvyklost: PDF vzniká tiskem UTF-8 stránky z prohlížeče.
# PROC to v reportu vubec je: kostka cukru = sacharoza (telo ji musi nejdriv
# rozstepit), hroznovy cukr = glukoza (vstrebava se primo). Pri hypoglykemii
# je to rozdil v RYCHLOSTI NASTUPU, ne kosmetika — a lekar to potrebuje videt.
RESCUE_CARB_TYPE_LABELS = {
    "glucose": "glukóza",
    "sucrose": "sacharóza",
    "mixed": "směs",
    "other": "jiné",
}


async def _build_rescue_section(db, user_id: int, period_from: datetime,
                                period_to: datetime, cgm_rows: list) -> dict:
    """AUDIT-FIX 2026-07 (kap. 5.1): data pro samostatnou sekci reportu
    "Lecba hypoglykemie" (rescue_events souhrnne, ne jen parovani s hypo).

    Pro kazdou udalost: mnozstvi (pocet kusu + GRAMY), typ sacharidu, CGM pred
    podanim (posledni senzorove cteni <=20 min pred), zda byla +-2 h kolem
    jidla, a rebound = max CGM > 10.0 mmol/L do 2 h po lecbe (prestreleni do
    TAR; stejny prah jako M203 rebound_rate). rebound=None kdyz v okne neni
    zadne cteni (nehodnotitelne — nevstupuje do rebound rate).
    Rozlozeni dne dle PRAZSKEHO casu (lokalizacni vzor 1.1).
    Pri 0 udalostech vraci {"count": 0} a HTML sekce se skryva.
    Ciste vypocty testovatelne pres FakeDb — tests/test_report_misc_2026_07.py.

    MIGRACE 0071 — GRAMY A JEJICH PUVOD
    -----------------------------------
    Gramaz se bere z `carbs_grams` (skutecna hodnota). Kdyz chybi, dopocita se
    z pseudojednotky pres RESCUE_GRAMS_PER_UNIT a oznaci se jako odhad. Kazda
    udalost proto nese `grams_is_estimate` a souhrn `n_estimated` — lekar musi
    poznat, kolik z toho cisla je merene a kolik dopoctene.

    ⚠️ Ctenim `getattr(ev, ..., None)` (a ne `ev.carbs_grams`) je zamer: sekci
    testuji fake radky (SimpleNamespace) a report cte i radky, ktere prisly
    starsi cestou. Chybejici atribut nesmi shodit sestaveni reportu.
    """
    from models.rescue_event import RescueEvent
    r = await db.execute(
        select(RescueEvent)
        .where(RescueEvent.user_id == user_id,
               # M3-003 Vlna C: rescue má soft delete → smazané do reportu NE.
               RescueEvent.is_deleted == False,  # noqa: E712
               RescueEvent.timestamp >= period_from,
               RescueEvent.timestamp <= period_to)
        .order_by(RescueEvent.timestamp))
    rescue_rows = r.scalars().all()
    if not rescue_rows:
        return {"count": 0}

    m = await db.execute(
        select(MealEvent.timestamp)
        .where(MealEvent.user_id == user_id,
               MealEvent.deleted_at.is_(None),
               MealEvent.timestamp >= period_from - timedelta(hours=2),
               MealEvent.timestamp <= period_to + timedelta(hours=2))
        .order_by(MealEvent.timestamp))
    meal_ts = [row[0] for row in m.fetchall()]

    cgm_sorted = sorted(cgm_rows, key=lambda c: c.timestamp)
    cgm_ts = [c.timestamp for c in cgm_sorted]

    events = []
    tod = {"noc": 0, "rano": 0, "odpoledne": 0, "vecer": 0}
    total_units = 0.0
    n_with_amount = 0
    rebound_n = 0
    rebound_evaluable = 0
    # 0071: gramy zvlast od poctu kusu. Poctu kusu uz nejde verit jako
    # spolecnemu jmenovateli — "2 kostky" a "2 glukozove tablety" jsou jine
    # mnozstvi sacharidu. Souctem je od teto chvile GRAM.
    total_grams = 0.0
    n_with_grams = 0
    n_estimated = 0
    carb_type_counts: dict = {}

    for ev in rescue_rows:
        ts = ev.timestamp
        # CGM pred: posledni cteni <= ts, max 20 min stare
        i = bisect.bisect_right(cgm_ts, ts)
        cgm_before = None
        if i > 0 and (ts - cgm_ts[i - 1]).total_seconds() <= 20 * 60:
            cgm_before = round(cgm_sorted[i - 1].value, 1)
        # po jidle +-2 h (prvni jidlo >= ts-2h; je <= ts+2h?)
        j = bisect.bisect_left(meal_ts, ts - timedelta(hours=2))
        after_meal = j < len(meal_ts) and meal_ts[j] <= ts + timedelta(hours=2)
        # rebound: max CGM v (ts, ts+2h] > _REBOUND_THRESHOLD_MMOL (tentyz
        # prah jako M203 `_calc_rebound_rate` — jedna konstanta, ne dve kopie)
        lo = bisect.bisect_right(cgm_ts, ts)
        hi = bisect.bisect_right(cgm_ts, ts + timedelta(hours=2))
        post_vals = [c.value for c in cgm_sorted[lo:hi]]
        if post_vals:
            rebound_evaluable += 1
            is_rebound = max(post_vals) > _REBOUND_THRESHOLD_MMOL
            if is_rebound:
                rebound_n += 1
        else:
            is_rebound = None
        amount = float(ev.amount) if ev.amount is not None else None
        # 0071: skutecne gramy maji prednost; fallback = dopocet z jednotky.
        _stored_g = getattr(ev, "carbs_grams", None)
        _carbs_source = getattr(ev, "carbs_source", None)
        if _stored_g is not None:
            grams = round(float(_stored_g), 1)
            # `declared` = uzivatel gramaz potvrdil (opsal z obalu). Vsechno
            # ostatni VCETNE None je odhad — neznamy puvod se nesmi tvarit
            # jako overena hodnota.
            grams_is_estimate = _carbs_source != "declared"
        elif amount is not None:
            grams = round(amount * RESCUE_GRAMS_PER_UNIT, 1)
            grams_is_estimate = True
        else:
            grams = None
            grams_is_estimate = True

        _carb_type = getattr(ev, "carb_type", None)
        if grams is not None:
            total_grams += grams
            n_with_grams += 1
            if grams_is_estimate:
                n_estimated += 1
        if _carb_type:
            carb_type_counts[_carb_type] = carb_type_counts.get(_carb_type, 0) + 1
        if amount is not None:
            total_units += amount
            n_with_amount += 1
        _h_local = to_local(ts).hour
        _bucket = ("noc" if _h_local < 6 else "rano" if _h_local < 12
                   else "odpoledne" if _h_local < 18 else "vecer")
        tod[_bucket] += 1
        events.append({
            "datetime_local": fmt_datetime(ts),
            "amount": amount,
            "unit_type": ev.unit_type,
            # Klic `grams_est` zustava kvuli zpetne kompatibilite sablony;
            # `grams_is_estimate` rika, jestli je to fakt odhad.
            "grams_est": grams,
            "grams_is_estimate": grams_is_estimate,
            "carbs_source": _carbs_source,
            "carb_type": _carb_type,
            "carb_type_label": RESCUE_CARB_TYPE_LABELS.get(_carb_type or ""),
            "cgm_before": cgm_before,
            "after_meal_2h": after_meal,
            "rebound": is_rebound,
            "note": ev.note,
        })

    total_g = round(total_grams, 1) if n_with_grams else None
    return {
        "count": len(rescue_rows),
        "n_with_amount": n_with_amount,
        "total_units": round(total_units, 1) if n_with_amount else None,
        # `total_g_est` / `avg_g_est`: jmena zustavaji (sablona + testy), ale
        # obsah uz je soucet SKUTECNYCH gramu tam, kde jsou. Deli se poctem
        # udalosti S GRAMAZI, ne s poctem kusu — jinak by prumer skakal podle
        # toho, kolik radku ma vyplneny `amount`.
        "total_g_est": total_g,
        "avg_g_est": (round(total_g / n_with_grams, 1)
                      if total_g is not None and n_with_grams else None),
        "n_with_grams": n_with_grams,
        # Kolik z gramazi je ODHAD (dopocet z pseudojednotky nebo neoverena
        # katalogova gramaz). Lekar musi videt, jak moc cislu verit.
        "n_estimated": n_estimated,
        "all_estimated": n_with_grams > 0 and n_estimated == n_with_grams,
        "carb_type_counts": carb_type_counts,
        "grams_per_unit": RESCUE_GRAMS_PER_UNIT,
        "time_of_day": tod,
        "rebound_count": rebound_n,
        "rebound_evaluable": rebound_evaluable,
        "rebound_rate_pct": (round(rebound_n / rebound_evaluable * 100, 1)
                             if rebound_evaluable else None),
        "events": events,
    }


async def _enrich_hypo_with_rescue(hypo_events: list, db, user_id: int,
                                    period_from: datetime, period_to: datetime) -> dict:
    """M193: For each hypo event find nearest rescue_event within ±3h.
    Returns dict: {rescue_enriched_events_side_effect, rescue_stats}.
    Mutates hypo_events in-place (adds rescue_delta_min, rescue_amount, rescue_note, has_rescue).
    """
    from models.rescue_event import RescueEvent
    r = await db.execute(
        select(RescueEvent)
        .where(RescueEvent.user_id == user_id,
               # M3-003 Vlna C: rescue má soft delete → smazané do reportu NE.
               RescueEvent.is_deleted == False,  # noqa: E712
               RescueEvent.timestamp >= period_from - timedelta(hours=3),
               RescueEvent.timestamp <= period_to + timedelta(hours=1))
        .order_by(RescueEvent.timestamp))
    rescue_rows = r.scalars().all()

    # Build rescue amount strings
    def _rescue_amount_str(ev) -> str | None:
        if ev.amount is None and ev.unit_type is None:
            return None
        parts = []
        if ev.amount is not None:
            parts.append(f"{float(ev.amount):.1g}")
        if ev.unit_type is not None:
            parts.append(ev.unit_type)
        return " ".join(parts) if parts else None

    def _rescue_grams(ev) -> float | None:
        """0071: GRAMY udalosti. Skutecna hodnota, jinak dopocet z jednotky.

        `getattr` schvalne — funkci krmi i fake radky z testu a radky ulozene
        pred migraci; chybejici atribut nesmi shodit sestaveni reportu.
        """
        stored = getattr(ev, "carbs_grams", None)
        if stored is not None:
            return round(float(stored), 1)
        if ev.amount is not None and ev.unit_type in ("kostky", "lzicky"):
            return round(float(ev.amount) * RESCUE_GRAMS_PER_UNIT, 1)
        return None

    paired_rescue_ids: set = set()
    recovery_with_rescue = []
    recovery_without_rescue = []

    for ev in hypo_events:
        hypo_ts = datetime.fromisoformat(ev["start"])
        window_start = hypo_ts - timedelta(hours=3)
        window_end = hypo_ts + timedelta(hours=3)

        best = None
        best_delta = None
        for re in rescue_rows:
            if window_start <= re.timestamp <= window_end:
                delta_min = round((re.timestamp - hypo_ts).total_seconds() / 60, 0)
                if best is None or abs(delta_min) < abs(best_delta):
                    best = re
                    best_delta = delta_min

        if best is not None:
            ev["has_rescue"] = True
            ev["rescue_delta_min"] = int(best_delta)
            ev["rescue_amount"] = _rescue_amount_str(best)
            ev["rescue_amount_raw"] = float(best.amount) if best.amount is not None else None  # M212: raw float for efficacy
            ev["rescue_unit_type"] = best.unit_type  # popisek: "kostky" | "tableta" | ...
            # 0071: gramy + typ cukru. Gram je jediny spolecny jmenovatel —
            # pocet kusu uz neni srovnatelny napric polozkami katalogu.
            ev["rescue_grams"] = _rescue_grams(best)
            ev["rescue_carb_type"] = getattr(best, "carb_type", None)
            ev["rescue_note"] = best.note
            paired_rescue_ids.add(best.id)
            # ⭐ D1-1 (3. 10. 2026): „Vliv léčby s / bez" z `zotaveni_min`
            # (B20.6), ⛔ ne `recovery_time_min`; bez konce v datech ⇒ mimo průměr.
            if ev.get("zotaveni_min") is not None:
                recovery_with_rescue.append(ev["zotaveni_min"])
        else:
            ev["has_rescue"] = False
            ev["rescue_delta_min"] = None
            ev["rescue_amount"] = None
            ev["rescue_grams"] = None
            ev["rescue_carb_type"] = None
            ev["rescue_note"] = None
            if ev.get("zotaveni_min") is not None:  # ⭐ D1-1
                recovery_without_rescue.append(ev["zotaveni_min"])

    import statistics as _st
    return {
        "total_rescue_events": len(rescue_rows),
        "paired_with_hypo": len(paired_rescue_ids),
        "avg_recovery_with_rescue_min": round(_st.mean(recovery_with_rescue), 1) if recovery_with_rescue else None,
        "avg_recovery_without_rescue_min": round(_st.mean(recovery_without_rescue), 1) if recovery_without_rescue else None,
        "zotaveni_definice": "b206",  # ⭐ D1-1: průměry výš z `zotaveni_min`
    }


def _compute_rescue_efficacy(hypo_events: list) -> dict:
    """M212: Rescue carbs efficacy scatter data.
    For each hypo event with a paired rescue, compute:
    - recovery_from_rescue_min = zotaveni_min (B20.6, start → confirmed end)
      - time-delta from hypo start to rescue (⭐ D1-1: both anchors = start)
    Only includes rescues administered 0–60 min after hypo start (during active hypo).
    Returns scatter data + linear regression (R05: bez „optimální dávky").

    MIGRACE 0071 — OSA X JE V GRAMECH, KDYZ TO JDE
    ----------------------------------------------
    Puvodne se na osu X davalo `amount` = pocet kusu. To fungovalo, dokud byly
    jednotky jen dve a obe se pocitaly stejne (kostka i lzicka = 5 g). Jakmile
    ma uzivatel katalog, "2 kusy" muze byt 2 g (bonbon) i 10 g (kostky) —
    a graf by michal veliciny, ktere nejsou srovnatelne.

    Proto: kdyz gramaz zna KAZDY bod, osa je v gramech (`x_unit="g"`). Kdyz ji
    nezna aspon jeden, zustava se u poctu kusu (`x_unit="j"`), aby se
    nemichalo. Klic `x` je hodnota k vykresleni; `amount`/`unit_type` zustavaji
    pro popisek bodu.
    """
    scatter = []
    excluded_after_recovery = 0
    for ev in hypo_events:
        if not ev.get("has_rescue"):
            continue
        amount = ev.get("rescue_amount_raw")
        unit_type = ev.get("rescue_unit_type") or "pseudojednotky"
        delta_min = ev.get("rescue_delta_min")       # minutes from hypo_start to rescue
        # ⭐ D1-1 (3. 10. 2026, N3-B20.6-2): doba zotavení = `zotaveni_min`
        # (B20.6: od ZAČÁTKU epizody do POTVRZENÉHO konce). ⛔ Report nečte
        # starou `recovery_time_min` (od nadiru). Bez konce v datech ⇒ None ⇒
        # bod se nekreslí (⛔ nikdy krátké zotavení, DK11).
        recovery_total = ev.get("zotaveni_min")
        nadir = ev.get("nadir")
        if amount is None or delta_min is None or recovery_total is None:
            continue
        if delta_min < 0 or delta_min > 60:  # rescue must be administered during hypo
            continue
        # ⭐ R05 (audit 2026-09-23, vlna V3-A) + ⭐ D1-1: „od podání k zotavení"
        # má SPOLEČNOU kotvu = ZAČÁTEK epizody: podání = začátek + delta,
        # zotavení = začátek + `zotaveni_min` ⇒ od podání = zotaveni − delta.
        # Model: začátek 22:00, léčba 22:10, potvrzený konec 22:35 ⇒ 25 min.
        # Podání v okamžiku zotavení nebo po něm (≤ 0) = ⛔ bod VYŘAZEN
        # (léčba zotavení nezpůsobila) a počítá se v `excluded_after_recovery`.
        # 🪤 Dřív (R05 V3-A): `nadir_offset_min + recovery_time_min − delta`
        # (zotavení od nadiru ke 2 čtením ≥ 4,0 ⇒ konec závisel na senzoru).
        recovery_from_rescue = recovery_total - delta_min
        if recovery_from_rescue <= 0:
            excluded_after_recovery += 1
            continue
        _grams = ev.get("rescue_grams")
        scatter.append({
            "amount": round(float(amount), 2),
            "unit_type": unit_type,
            "grams": round(float(_grams), 1) if _grams is not None else None,
            "carb_type": ev.get("rescue_carb_type"),
            "recovery_from_rescue_min": round(recovery_from_rescue),
            "nadir": nadir,
            "rescue_delta_min": delta_min,
            "recovery_total_min": recovery_total,
        })

    # Gramy jen tehdy, kdyz je zna KAZDY bod — jinak by se na jedne ose sesly
    # gramy a kusy a regrese by nic neznamenala.
    use_grams = bool(scatter) and all(p["grams"] is not None for p in scatter)
    for p in scatter:
        p["x"] = p["grams"] if use_grams else p["amount"]
    x_unit = "g" if use_grams else "j"

    n = len(scatter)
    if n < 3:
        return {
            "scatter": scatter, "count": n, "has_sufficient_data": False,
            "optimal_amount": None, "optimal_unit": None, "optimal_recovery": None,
            "slope": None, "intercept": None, "bucket_avgs": {},
            "x_unit": x_unit,
            "x_min": None, "x_max": None, "y_min": None, "y_max": None,
            "excluded_after_recovery": excluded_after_recovery,  # R05
            "recovery_basis": "rescue_to_recovery",               # R05
        }

    xs = [p["x"] for p in scatter]
    ys = [p["recovery_from_rescue_min"] for p in scatter]
    mean_x = sum(xs) / n
    mean_y = sum(ys) / n
    cov = sum((x - mean_x) * (y - mean_y) for x, y in zip(xs, ys))
    var_x = sum((x - mean_x) ** 2 for x in xs)
    slope = round(cov / var_x, 2) if var_x > 0 else 0.0
    intercept = round(mean_y - slope * mean_x, 1)

    # ⛔ R05: žádný „nejlepší bod" / „optimum". Nejkratší zotavení v malém
    # vzorku je náhoda (a dřív to byl typicky artefakt „0 min"), ne doporučená
    # gramáž — `optimal_*` zůstávají v JSONu jako None (zpětná kompatibilita).

    # Hranice kosu v jednotkach osy. V gramech jsou zamerne kolem ADA 15-15
    # (<5 / 5-10 / 10-20 / >20 g), v kusech zustavaji puvodni.
    if use_grams:
        _edges = (5.0, 10.0, 20.0)
        _keys = ("<5 g", "5-10 g", "10-20 g", ">20 g")
    else:
        _edges = (0.5, 1.0, 2.0)
        _keys = ("<0.5", "0.5-1.0", "1.0-2.0", ">2.0")
    buckets: dict = {k: [] for k in _keys}
    for pt in scatter:
        a = pt["x"]
        if a < _edges[0]:
            buckets[_keys[0]].append(pt["recovery_from_rescue_min"])
        elif a < _edges[1]:
            buckets[_keys[1]].append(pt["recovery_from_rescue_min"])
        elif a <= _edges[2]:
            buckets[_keys[2]].append(pt["recovery_from_rescue_min"])
        else:
            buckets[_keys[3]].append(pt["recovery_from_rescue_min"])
    bucket_avgs = {k: round(sum(v) / len(v)) for k, v in buckets.items() if v}

    return {
        "scatter": scatter,
        "count": n,
        "has_sufficient_data": True,
        "slope": slope,
        "intercept": intercept,
        # ⛔ R05 (V3-A 2026-09): optimum se NEPOČÍTÁ — klíče zůstávají (None),
        # aby starší renderer nespadl. Popis dat = scatter + bucket_avgs.
        "optimal_amount": None,
        "optimal_unit": None,
        "optimal_grams": None,
        "optimal_recovery": None,
        "bucket_avgs": bucket_avgs,
        "excluded_after_recovery": excluded_after_recovery,
        "recovery_basis": "rescue_to_recovery",
        "x_unit": x_unit,
        "x_min": min(xs),
        "x_max": max(xs),
        "y_min": min(ys),
        "y_max": max(ys),
    }


# ⛔ B21.5 (2. 10. 2026, M-111): `_compute_tir_confidence` (Wilsonův interval
# z POČTU ČTENÍ) SMAZÁNO. Hodnoty senzoru na sobě závisí (hodnota teď ≈ před
# 5 min) ⇒ přesnost neroste s počtem čtení, ale s počtem DNÍ [LX3-04, LX3-05];
# u Libre vycházelo ± 0,6 % a report psal „spolehlivý odhad". Nově report ukazuje
# rámeček „Jak přesná jsou procenta času?" s ± podle dní s daty
# (`gs.nejistota_tir_body`).


#: ⭐ B20.5 (3. 10. 2026, M-123): MEZINÁRODNÍ hranice hyper epizod (úroveň 1)
#: — z ní je hodnocení; „nad cílem pacienta" je jen doplněk bez hodnocení.
TAR_EPIZODA_MEZINARODNI = 10.0


def _detect_tar_episodes(cgm_rows: list, tir_high: float = TAR_EPIZODA_MEZINARODNI,
                         min_dur_min: int = 15,
                         correction_bolus_ts: list | None = None,
                         meritko: str = "mezinarodni") -> list:
    """Hyper (TAR) epizody pro report — ⭐ B20.5 (3. 10. 2026, M-123):
    DEFINICE je jediná funkce :func:`services.cgm_epizody.epizody_hyper`
    (B20.1, Battelino 2023 tab. 4 [L4-03]): začátek ≥ 15 min souvisle nad
    hranicí, konec ≥ 15 min souvisle na/pod hranicí, trvání z ČASU (váhy
    B21.1), úroveň 2 = uvnitř ≥ 15 min souvisle nad 13,9, výpadek dat > 16 min
    ⇒ konec nepozorován (epizody se přes díru nespojují).

    * ``tir_high = 10,0`` (výchozí) = **mezinárodní** sada — hlavní, z ní je
      hodnocení (``meritko="mezinarodni"``);
    * jiná ``tir_high`` (horní mez pacienta) = doplněk **„nad cílem pacienta"**
      bez hodnocení (``meritko="cil"``) — stejné pravidlo 15 min.

    🪤 CO TU BYLO: vlastní definice „nad horní mezí PACIENTA ≥ 30 min"
    (první → poslední čtení), M245 „kontextový práh" 15 min po korekci
    a úroveň TAR2 podle jediného čtení nad 13,9. ``min_dur_min`` ani
    ``correction_bolus_ts`` se už nepoužívají (pevně 15 min podle definice);
    parametry zůstávají kvůli kompatibilitě volání.

    ⭐ V3-7 zůstává: data skončila v epizodě ⇒ ``ongoing_at_data_end = True``
    (``duration_min`` = dolní mez); výpadek senzoru epizodu rozdělí.
    """
    from services import cgm_epizody
    rows = cgm_epizody.serazena_cteni(cgm_rows)
    events = []
    for ep in cgm_epizody.epizody_hyper(rows, hranice=tir_high):
        ep_start = ep["zacatek"]
        h = to_local(ep_start).hour if hasattr(ep_start, "hour") else 0
        _okno_ep = (denni_okna.okno_epizody(to_local(ep_start), to_local(ep["konec"]))
                    if hasattr(ep_start, "hour") else {"pres_pulnoc": False})
        events.append({
            "start": ep_start.isoformat(),
            "start_local": fmt_time(ep_start),
            "start_date_local": to_local(ep_start).strftime("%d.%m"),
            "hour": h,
            "duration_min": round(ep["trvani_min"]),
            "peak": round(ep["nejvyssi"], 2),
            "tir_high": tir_high,
            # ⭐ B20.5: úroveň 2 jen po ≥ 15 min souvisle nad 13,9 (ne 1 čtení).
            "level": "TAR2" if ep["uroven"] == 2 else "TAR1",
            # ⭐ B20.2 (3. 10. 2026): noc = `denni_okna.NOC` (00:00–05:59;
            # dřív 22–06), pozdní večer 22:00–23:59 zvlášť.
            "nocturnal": denni_okna.je_noc(h),
            "pozdni_vecer": denni_okna.je_pozdni_vecer(h),
            "pres_pulnoc": _okno_ep["pres_pulnoc"],
            "root_cause": "Nezjistena",
            # ⭐ V3-7: True = konec epizody nepozorován (data skončila během
            # TAR) ⇒ `duration_min` je jen „aspoň tolik" (renderer: „≥ N min").
            "ongoing_at_data_end": ep["data_skoncila_v_epizode"],
            # ⭐ B20.5 (aditivně): konec, potvrzený konec, prodloužené hyper,
            # měřítko sady („mezinarodni" / „cil").
            "end": ep["konec"].isoformat(),
            "konec_pozorovan": ep["konec_pozorovan"],
            "prodlouzena": ep["prodlouzena"],
            "meritko": meritko,
        })
    return events


def hyper_epizody_dve_meritka(cgm_rows: list, target_high) -> tuple:
    """⭐ B20.5 (3. 10. 2026, M-123): hyper epizody DVĚMA měřítky.

    Vrací ``(mezinarodni, nad_cilem)``:

    * ``mezinarodni`` = > 10,0 ≥ 15 min (úroveň 1 a 2) — HLAVNÍ, z ní je
      hodnocení, počty, frekvence;
    * ``nad_cilem`` = > horní mez pacienta ≥ 15 min — doplněk BEZ hodnocení;
      ``None``, když pacient vlastní mez nemá nebo se s 10,0 shoduje (± 0,05)
      ⇒ při standardním pásmu 3,9–10,0 jen JEDNA sada (jako B18).
    """
    intl = _detect_tar_episodes(cgm_rows, tir_high=TAR_EPIZODA_MEZINARODNI,
                                meritko="mezinarodni")
    nad_cilem = None
    try:
        _th = float(target_high) if target_high is not None else None
    except (TypeError, ValueError):
        _th = None
    if _th is not None and abs(_th - TAR_EPIZODA_MEZINARODNI) >= 0.05:
        nad_cilem = _detect_tar_episodes(cgm_rows, tir_high=_th, meritko="cil")
    return intl, nad_cilem


# AUDIT-FIX 2026-07 (kap. 2.5): pomocnici pro batch root-cause klasifikaci.
# Per-event SQL dotazy nahrazeny prefetchem + bisect parovanim v pameti
# (stejny vzor jako fasting stats z 2026-06). `rows` serazene vzestupne dle
# timestampu, `ts_list = [r[0] for r in rows]` (nebo jiny ts sloupec).

def _rc_nearest(ts_list: list, rows: list, target, max_diff_s: float):
    """Nejblizsi zaznam k `target` do max_diff_s VCETNE, jinak None.
    Remiza -> DRIVEJSI zaznam. Pozn.: puvodni SQL `ORDER BY abs(...) LIMIT 1`
    ma poradi pri presne remize nedefinovane; drivejsi zaznam je jedina
    deterministicka volba (konzistentni s min() nad vzestupnym seznamem)."""
    i = bisect.bisect_left(ts_list, target)
    best = None
    best_diff = None
    for idx in (i - 1, i):
        if 0 <= idx < len(rows):
            diff = abs((ts_list[idx] - target).total_seconds())
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best = rows[idx]
    if best is None or best_diff > max_diff_s:
        return None
    return best


def _rc_count_between(ts_list: list, lo, hi) -> int:
    """Pocet timestampu v [lo, hi) — replika SQL `>= lo AND < hi`."""
    return bisect.bisect_left(ts_list, hi) - bisect.bisect_left(ts_list, lo)


def _rc_slice_incl(ts_list: list, rows: list, lo, hi) -> list:
    """Zaznamy s ts v [lo, hi] — replika SQL `>= lo AND <= hi` (asc poradi)."""
    return rows[bisect.bisect_left(ts_list, lo):bisect.bisect_right(ts_list, hi)]


def _rc_slice_left_incl(ts_list: list, rows: list, lo, hi) -> list:
    """Zaznamy s ts v [lo, hi) — replika SQL `>= lo AND < hi` (asc poradi)."""
    return rows[bisect.bisect_left(ts_list, lo):bisect.bisect_left(ts_list, hi)]


#: Práh „rebound hyperglykémie" po hypoglykémii (mmol/L) — M203 i sekce
#: „Léčba hypoglykémie" (``_build_rescue_section``) používají TENTÝŽ práh.
#: ⭐ Je to MEZINÁRODNÍ hranice TAR level 1 (> 10,0; Battelino 2019), ⛔ ne
#: ``tir_high`` pacienta: „rebound" je klinický pojem s pevnou hranicí a
#: číslo v řadě (trend) musí mít neměnné měřítko — táž úvaha jako u wellness
#: TIR (rozhodnutí majitele 18. 9. 2026).
#: ⭐ ROZHODNUTÍ MAJITELE 23. 9. 2026 (`GB-REP-REBOUND` část „práh"):
#: *„nechat 10 do reportu — a případně dát další metriku uživatelské prahy"*
#: ⇒ tahle konstanta ZŮSTÁVÁ hlavním číslem; VEDLE ní se počítá DRUHÉ číslo
#: za horní mezí PACIENTA (``patient_threshold`` v ``_calc_rebound_rate``).
#: Týž vzor jako TIR 18. 9. 2026: DVĚ MĚŘÍTKA, OBĚ VIDĚT, obě popsané.
_REBOUND_THRESHOLD_MMOL = 10.0
#: Okno po ukončení hypoglykémie, ve kterém se rebound hledá (minuty).
_REBOUND_WINDOW_MIN = 120


def _calc_rebound_rate(hypo_ev: list, cgm_rows: list, *,
                       threshold: float = _REBOUND_THRESHOLD_MMOL,
                       window_min: int = _REBOUND_WINDOW_MIN,
                       patient_threshold: float | None = None) -> dict:
    """M203 Post-hypo Rebound Rate — ⭐ jmenovatel = jen HODNOTITELNÉ příhody.

    ⭐⭐ DVĚ MĚŘÍTKA (rozhodnutí majitele 23. 9. 2026, týž vzor jako TIR
    18. 9. 2026 — viz ``report_html.build_tir_scale_note``):
      * **HLAVNÍ** číslo (``rebound_rate_pct``) = mezinárodní práh
        ``threshold`` (> 10,0). Z něj se v šabloně dělá verdikt
        („nízké/střední/vysoké riziko"). ⛔ Nemění se — BIT-IDENTICKÉ.
      * **VEDLEJŠÍ** číslo (``rebound_rate_patient_pct``) = táž data, týž
        jmenovatel, ale práh = horní mez PACIENTA (``patient_threshold`` =
        ``user_profiles.target_high``). Počítá se JEN když je zadaný:
        ``patient_threshold is None`` ⇒ ``rebound_rate_patient_pct = None``
        a ``patient_threshold_mmol = None``. ⭐⭐ *Chybějící údaj je
        NEZNALOST, ⛔ ne výchozí hodnota* — ⛔ NIKDY sem nedosazovat 10,0
        a tvářit se, že je to „jeho" práh (volající proto ⛔ nesmí posílat
        ``_tir_high`` s fallbackem ``or 10.0``, ale surové ``target_high``).
      * ``patient_threshold_is_intl`` = True, když se práh pacienta s 10,0
        shoduje (± 0,05) — šablona pak ⛔ nepíše dvakrát totéž, řekne, že
        se shodují.

    🔴 OPRAVA 23. 9. 2026 (`GB-REP-REBOUND`, část „jmenovatel"):
    do té doby se dělilo VŠEMI hypoglykémiemi — i těmi, po kterých CGM
    ``window_min`` minut ⛔ vůbec neměřil. Ty se tiše počítaly jako „bez
    reboundu" a stlačovaly procento dolů. ⭐⭐ *Naměřená 0 je VÝSLEDEK;
    chybějící údaj je NEZNALOST.* Táž třída chyby jako „dny bez hypo
    z nezměřených dnů" (23. 9.) a `if tir` (16. 9.).

    ⭐ Nově — stejný vzor, jaký už od 7/2026 má sesterská sekce
    „Léčba hypoglykémie" (``_build_rescue_section``: ``rebound_evaluable``):
      * příhoda s ≥ 1 čtením v okně ⇒ **hodnotitelná** (rebound ano/ne),
      * příhoda bez čtení v okně ⇒ ❔ **nehodnotitelná** — ⛔ nevstupuje
        do jmenovatele, ⛔ nepočítá se jako „bez reboundu".

    🔴 MĚNÍ KLINICKÉ ČÍSLO: u pacienta, kterému po některé hypoglykémii
    senzor vypadl, procento STOUPNE (menší jmenovatel) — a to je správně,
    dřív bylo podhodnocené. Proto výstup nese ``rebound_evaluable`` +
    ``rebound_unevaluable`` a šablona (``report_html``) u ukazatele VŽDY
    píše „N z M hodnotitelných příhod (K bez CGM dat v okně)". Pacient bez
    výpadků: výsledek BIT-IDENTICKÝ se starým výpočtem.

    ⚠️ ``total_hypos`` zůstává = VŠECHNY hypoglykémie (klíč čtou starší
    snapshoty i testy); ``rebound_rate_pct`` je nově z ``rebound_evaluable``.
    ``rebound_rate_pct = None`` když není hodnotitelná ani jedna.

    ⚠️ Práh je ``_REBOUND_THRESHOLD_MMOL`` (mezinárodní > 10,0) — viz
    komentář u konstanty; ⛔ nesahat bez rozhodnutí majitele.

    PERF (AUD8-015): bisect řez přes ``_rc_slice_incl``, INKLUZIVNÍ okno
    ``[konec příhody, konec + window_min]`` — beze změny.
    """
    rebound_count = 0
    rebound_count_patient = 0
    evaluable = 0
    ts_list = [r.timestamp for r in cgm_rows]
    for hev in hypo_ev:
        hev_start = datetime.fromisoformat(hev["start"])
        hev_end = hev_start + timedelta(minutes=hev.get("duration_min", 0))
        window_end = hev_end + timedelta(minutes=window_min)
        post_vals = [r.value for r in _rc_slice_incl(ts_list, cgm_rows, hev_end, window_end)]
        if not post_vals:
            continue  # ❔ nehodnotitelná — CGM v okně neměřil
        evaluable += 1
        _peak = max(post_vals)
        if _peak > threshold:
            rebound_count += 1
        # ⭐ 23. 9. 2026: druhé měřítko — táž příhoda, týž vrchol, práh pacienta.
        if patient_threshold is not None and _peak > patient_threshold:
            rebound_count_patient += 1
    total = len(hypo_ev)
    _has_patient = patient_threshold is not None
    return {
        "rebound_count": rebound_count,
        "total_hypos": total,
        "rebound_evaluable": evaluable,
        "rebound_unevaluable": total - evaluable,
        "rebound_rate_pct": (round(rebound_count / evaluable * 100, 1)
                             if evaluable > 0 else None),
        "threshold_mmol": threshold,
        "window_min": window_min,
        # ⭐ 23. 9. 2026 — VEDLEJŠÍ měřítko (horní mez pacienta). ADITIVNÍ
        # klíče; None = ❔ pacient vlastní mez nemá ⇒ nevíme, ⛔ ne 10,0.
        "patient_threshold_mmol": patient_threshold if _has_patient else None,
        "patient_threshold_is_intl": (abs(patient_threshold - threshold) < 0.05
                                      if _has_patient else None),
        "rebound_count_patient": rebound_count_patient if _has_patient else None,
        "rebound_rate_patient_pct": (round(rebound_count_patient / evaluable * 100, 1)
                                     if _has_patient and evaluable > 0 else None),
    }


#: ⭐ B31.2 (3. 10. 2026, M-153): jídlo pro souvislosti se hledá 0–4 h PŘED
#: začátkem epizody, nejbližší má přednost (dřív ±60 min ⇒ pravidlo 9
#: „> 120 min po jídle" nemohlo nastat a pravidlo 8 fungovalo jen 30–60 min).
TAR_JIDLO_OKNO_H = 4
#: ⭐ B20.5: „po hypu v {čas}" jen když epizodě předchází hypo (B20.1) do 3 h.
TAR_HYPO_PRED_H = 3
#: ⭐ B20.5: „menší dávka než obvykle" = U na 10 g < 0,8 × medián téhož jídla
#: (podíl 0,8 a minimum 3 jídel převzaty z původního pravidla 3).
TAR_MENSI_DAVKA_PODIL = 0.8
TAR_MENSI_DAVKA_MIN_JIDEL = 3
#: Okno dávky k jídlu (±90 min) — beze změny z původních pravidel 1–3.
TAR_DAVKA_OKNO_MIN = 90


def _tar_median_u_na_10g(rows: list):
    """⭐ B20.5: medián U na 10 g sacharidů z historie téhož jídla.

    ``rows`` = ``(meal_event_id, sacharidy_g, davka_u)`` — jedna dávka na
    řádek (join dávek ±90 min). Dávky jednoho jídla se sečtou; jídlo bez
    sacharidů (``None`` / ≤ 0) se ⛔ nepočítá (DK11). Méně než
    :data:`TAR_MENSI_DAVKA_MIN_JIDEL` jídel ⇒ ``None`` (nevíme).
    """
    jidla: dict = {}
    for _id, _g, _u in rows:
        if _g is None or _u is None:
            continue
        try:
            _g = float(_g)
            _u = float(_u)
        except (TypeError, ValueError):
            continue
        if _g <= 0:
            continue
        _rec = jidla.setdefault(_id, [_g, 0.0])
        _rec[1] += _u
    pomery = [u / g * 10.0 for g, u in jidla.values()]
    if len(pomery) < TAR_MENSI_DAVKA_MIN_JIDEL:
        return None
    return pystats.median(pomery)


def _tar_median_bez_vlastniho_d15(rows: list, vlastni_id=None, konec_obdobi=None):
    """⭐ D1-5 (3. 10. 2026, K-N3): medián „obvyklé dávky na 10 g" BEZ
    posuzovaného jídla a BEZ jídel po konci období reportu.

    ``rows`` = ``(meal_event_id, sacharidy_g, davka_u[, cas_jidla])`` z
    historie téhož názvu (cache podle názvu smí zůstat — vyloučení vlastního
    jídla proběhne až tady, při použití). Vyřadí se řádky s
    ``meal_event_id == vlastni_id`` a s ``cas_jidla >= konec_obdobi``
    (období je polootevřené ``[od, do)``, D2). Řádek bez času (starší tvar)
    zůstává. Pak beze změny :func:`_tar_median_u_na_10g` (≥ 3 jídla).
    🪤 Dřív medián zahrnoval i posuzované jídlo (porovnání se sebou samým)
    a jídla zapsaná po konci období (report se měnil podle budoucích dat).
    """
    vyber = []
    for r in rows or []:
        if vlastni_id is not None and r[0] == vlastni_id:
            continue
        _ts = r[3] if len(r) > 3 else None
        if konec_obdobi is not None and _ts is not None and _ts >= konec_obdobi:
            continue
        vyber.append((r[0], r[1], r[2]))
    return _tar_median_u_na_10g(vyber)


async def _add_tar_root_cause(events: list, db, user_id: int,
                               cgm_rows: list, dawn: dict,
                               tir_high: float = 10.0,
                               period_to: datetime | None = None) -> None:
    """Souvislosti hyper (TAR) epizod — ⭐ B20.5 + B31.2 (3. 10. 2026,
    M-123 / M-153): **popis, co se v datech stalo před epizodou, ⛔ ne
    verdikt o příčině** (in-place).

    Každá epizoda dostane:

    * ``root_cause`` = kategorie souvislosti (klíč pro barvu a počty):
      ``Bez zapsane davky`` · ``Davka po jidle`` · ``Mensi davka nez obvykle``
      · ``Nizky IOB pri jidle`` · ``Pozdni vzestup (pizza priznak)`` ·
      ``Rychly vzestup po jidle`` · ``Po jidle`` · ``Po hypu`` ·
      ``Stres (Garmin)`` · ``Ranni vzestup`` · ``Nezjistena``;
    * ``souvislost`` = dict s údaji pro text (renderer):
      ``jidlo_nazev``, ``jidlo_h_pred``, ``sacharidy_g`` (``None`` = nevíme),
      ``davka_u``, ``bez_davky``, ``davka_po_jidle_min``, ``u_na_10g``,
      ``obvykle_u_na_10g``, ``iob_pri_jidle``, ``vzestup_30min``, ``pizza``,
      ``po_hypu_cas``, ``stres_prumer``, ``rano``.

    Pravidla (první shoda určuje kategorii; text nese všechny údaje):

    * jídlo = NEJBLIŽŠÍ záznam 0–4 h PŘED začátkem (B31.2);
      text „{X} h po jídle {název} — {g} g sacharidů, dávka {U} U";
    * bez dávky ±90 min ⇒ ``Bez zapsane davky``;
    * první dávka víc než 15 min po jídle ⇒ ``Davka po jidle``;
    * ``Mensi davka nez obvykle`` ⛔ jen po přepočtu na sacharidy:
      U / 10 g < 0,8 × medián téhož jídla (≥ 3 jídla se sacharidy); jídlo bez
      sacharidů ⇒ o dávce se neříká nic (🪤 dřív „nedostatečná dávka" bez
      ohledu na porci — poloviční porce s poloviční dávkou = „podprůměr");
    * pravidlo 8: aktivní inzulin při jídle < 0,5 U a epizoda 30–120 min po
      jídle ⇒ ``Nizky IOB pri jidle``;
    * pravidlo 9: epizoda > 120 min po jídle ⛔ jen u jídla s pizza
      příznakem (``meals.second_rise_declared`` nebo návrh s
      ``delayed_absorption``) ⇒ ``Pozdni vzestup (pizza priznak)``; jinak
      jen čas („tučné jídlo" se bez příznaku neříká);
    * vzestup CGM > 3,0 za 30 min po jídle ⇒ ``Rychly vzestup po jidle``
      (⛔ bez „vysoký GI" — jídlo GI údaj nemá);
    * jinak ``Po jidle``;
    * bez jídla: hypo epizoda (B20.1) skončila do 3 h před začátkem ⇒
      ``Po hypu`` („po hypu v {čas}", 🪤 dřív „Rebound" ze 3 čtení < 3,9);
      Garmin stres > 60 v hodině před ⇒ ``Stres (Garmin)``; 04–08 h
      + ranní vzestup v období ⇒ ``Ranni vzestup``; jinak ``Nezjistena``.
      „Po hypu" se do textu přidá i u epizody s jídlem.

    Prefetch (pořadí dotazů): jídla, dávky, stres, IOB, pak pizza příznak
    (jen když jídla mají ``meal_id``) a historie U/10 g (max 1× na název
    jídla, jen když jídlo má sacharidy a dávku).
    """
    from models.bolus_suggestion import BolusSuggestion
    from models.garmin_realtime_reading import GarminRealtimeReading
    from services import cgm_epizody
    _cgm_ts_list = [r.timestamp for r in cgm_rows]

    if not events:
        return
    _ev_starts = [datetime.fromisoformat(ev["start"]) for ev in events]
    _min_s, _max_s = min(_ev_starts), max(_ev_starts)
    _okno = timedelta(hours=TAR_JIDLO_OKNO_H)
    _d_okno = timedelta(minutes=TAR_DAVKA_OKNO_MIN)

    # 1) Jídla 0–4 h před epizodami (B31.2)
    _meal_rows = (await db.execute(
        # ⭐ D1-5: + MealEvent.id (index 4) — posuzované jídlo se vyloučí z mediánu.
        select(MealEvent.timestamp, MealEvent.meal_name_snapshot,
               MealEvent.nutrition_carbs_g, MealEvent.meal_id, MealEvent.id)
        .where(MealEvent.user_id == user_id,
               MealEvent.deleted_at.is_(None),
               MealEvent.timestamp >= _min_s - _okno,
               MealEvent.timestamp <= _max_s)
        .order_by(MealEvent.timestamp.asc()))).fetchall()
    _meal_ts_list = [m[0] for m in _meal_rows]
    # 2) Rychlé dávky ±90 min kolem jídel
    _dose_rows = (await db.execute(
        select(InsulinDose.timestamp, InsulinDose.amount)
        .where(InsulinDose.user_id == user_id,
               InsulinDose.is_deleted == False,  # noqa: E712
               InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
               InsulinDose.insulin_type == "rapid",
               InsulinDose.timestamp >= _min_s - _okno - _d_okno,
               InsulinDose.timestamp <= _max_s + _d_okno)
        .order_by(InsulinDose.timestamp.asc()))).fetchall()
    _dose_ts_list = [d[0] for d in _dose_rows]
    # 3) Garmin stres -60 min před epizodami
    _stress_rows = (await db.execute(
        select(GarminRealtimeReading.timestamp, GarminRealtimeReading.stress)
        .where(GarminRealtimeReading.user_id == user_id,
               GarminRealtimeReading.stress.isnot(None),
               GarminRealtimeReading.timestamp >= _min_s - timedelta(minutes=60),
               GarminRealtimeReading.timestamp < _max_s)
        .order_by(GarminRealtimeReading.timestamp.asc()))).fetchall()
    _stress_ts_list = [s[0] for s in _stress_rows]
    # 4) IOB ±10 min kolem jídel (pravidlo 8)
    _iob_rows = (await db.execute(
        select(IOBTimeline.timestamp, IOBTimeline.iob_value)
        .where(IOBTimeline.user_id == user_id,
               IOBTimeline.timestamp >= _min_s - _okno - timedelta(minutes=10),
               IOBTimeline.timestamp <= _max_s + timedelta(minutes=10))
        .order_by(IOBTimeline.timestamp.asc()))).fetchall()
    _iob_ts_list = [i[0] for i in _iob_rows]
    # 5) Pizza příznak (B8 / B26) — jen jídla z katalogu (meal_id)
    _meal_ids = sorted({m[3] for m in _meal_rows if len(m) > 3 and m[3] is not None})
    _pizza_ids: set = set()
    if _meal_ids:
        _pizza_ids = {r[0] for r in (await db.execute(
            select(Meal.id)
            .where(Meal.user_id == user_id,
                   Meal.id.in_(_meal_ids),
                   or_(Meal.second_rise_declared.is_(True),
                       Meal.id.in_(
                           select(BolusSuggestion.meal_id)
                           .where(BolusSuggestion.user_id == user_id,
                                  BolusSuggestion.meal_id.isnot(None),
                                  BolusSuggestion.delayed_absorption.is_(True))))))
        ).fetchall()}
    # Hypo epizody B20.1 (jediná definice) — z téže řady CGM, bez dotazu.
    _hypo_ep = cgm_epizody.epizody_hypo(cgm_rows)
    _median_cache: dict = {}

    for ev, tar_start in zip(events, _ev_starts):
        h_local = ev.get("hour", to_local(tar_start).hour)
        cause = "Nezjistena"
        sv: dict = {}

        # „po hypu v {čas}": hypo epizoda skončila do 3 h před začátkem
        _po_hypu = [hp for hp in _hypo_ep
                    if timedelta(0) <= tar_start - hp["konec"]
                    <= timedelta(hours=TAR_HYPO_PRED_H)]
        if _po_hypu:
            sv["po_hypu_cas"] = fmt_time(_po_hypu[-1]["zacatek"])

        # Nejbližší jídlo 0–4 h PŘED začátkem (B31.2)
        _i = bisect.bisect_right(_meal_ts_list, tar_start) - 1
        _meal = (_meal_rows[_i]
                 if _i >= 0 and tar_start - _meal_ts_list[_i] <= _okno else None)

        if _meal is not None:
            meal_ts, meal_name = _meal[0], _meal[1]
            _carbs = _meal[2] if len(_meal) > 2 else None
            _meal_id = _meal[3] if len(_meal) > 3 else None
            _meal_event_id = _meal[4] if len(_meal) > 4 else None  # ⭐ D1-5
            _carbs = float(_carbs) if _carbs is not None and float(_carbs) > 0 else None
            _min_po = (tar_start - meal_ts).total_seconds() / 60
            sv["jidlo_nazev"] = meal_name
            sv["jidlo_h_pred"] = round(_min_po / 60, 1)
            sv["sacharidy_g"] = _carbs
            sv["pizza"] = _meal_id is not None and _meal_id in _pizza_ids
            _doses = _rc_slice_incl(_dose_ts_list, _dose_rows,
                                    meal_ts - _d_okno, meal_ts + _d_okno)
            if not _doses:
                cause = "Bez zapsane davky"
                sv["bez_davky"] = True
            else:
                _dose_ts = _doses[0][0]
                _dose_sum = sum(float(d[1]) for d in _doses if d[1] is not None)
                sv["davka_u"] = round(_dose_sum, 1)
                _timing_min = (_dose_ts - meal_ts).total_seconds() / 60
                ev["bolus_timing_min"] = round(_timing_min)
                if _timing_min > 15:
                    cause = "Davka po jidle"
                    sv["davka_po_jidle_min"] = int(_timing_min)
                # Menší dávka než obvykle — JEN po přepočtu na sacharidy.
                if cause == "Nezjistena" and _carbs is not None and _dose_sum > 0:
                    # ⭐ D1-5 (3. 10. 2026, K-N3): cache drží ŘÁDKY historie
                    # podle názvu; medián se počítá až tady BEZ posuzovaného
                    # jídla (`MealEvent.id`) a BEZ jídel po konci období.
                    if meal_name in _median_cache:
                        _hist = _median_cache[meal_name]
                    else:
                        _hist_where = [MealEvent.meal_name_snapshot == meal_name,
                                       MealEvent.user_id == user_id,
                                       MealEvent.deleted_at.is_(None),
                                       MealEvent.nutrition_carbs_g.isnot(None),
                                       InsulinDose.is_deleted == False,  # noqa: E712
                                       InsulinDose.is_prime.is_(False),
                                       InsulinDose.insulin_type == "rapid"]
                        if period_to is not None:
                            _hist_where.append(MealEvent.timestamp < period_to)
                        _hist = (await db.execute(
                            select(MealEvent.id, MealEvent.nutrition_carbs_g,
                                   InsulinDose.amount, MealEvent.timestamp)
                            .join(InsulinDose,
                                  (InsulinDose.user_id == user_id) &
                                  (InsulinDose.timestamp >= MealEvent.timestamp - _d_okno) &
                                  (InsulinDose.timestamp <= MealEvent.timestamp + _d_okno))
                            .where(*_hist_where)
                            .order_by(MealEvent.timestamp.desc())
                            .limit(300))).fetchall()
                        _median_cache[meal_name] = _hist
                    _med = _tar_median_bez_vlastniho_d15(
                        _hist, _meal_event_id, period_to)
                    _u10 = _dose_sum / _carbs * 10.0
                    if _med is not None and _u10 < _med * TAR_MENSI_DAVKA_PODIL:
                        cause = "Mensi davka nez obvykle"
                        sv["u_na_10g"] = round(_u10, 2)
                        sv["obvykle_u_na_10g"] = round(_med, 2)
                # Pravidlo 8 (B31.2: celé okno 30–120 min, jak říká docstring)
                if cause == "Nezjistena" and 30 <= _min_po <= 120:
                    _iob_near = _rc_nearest(_iob_ts_list, _iob_rows, meal_ts, 600.0)
                    _iob_at_meal = _iob_near[1] if _iob_near is not None else None
                    if _iob_at_meal is not None and float(_iob_at_meal) < 0.5:
                        cause = "Nizky IOB pri jidle"
                        sv["iob_pri_jidle"] = round(float(_iob_at_meal), 2)
            # Pravidlo 9: > 120 min po jídle ⛔ jen s pizza příznakem
            if cause == "Nezjistena" and _min_po > 120 and sv["pizza"]:
                cause = "Pozdni vzestup (pizza priznak)"
            # Rychlý vzestup po jídle (⛔ bez „vysoký GI" — GI údaj nemáme)
            if cause == "Nezjistena":
                _cgm_at_meal = [r.value for r in _rc_slice_incl(
                    _cgm_ts_list, cgm_rows,
                    meal_ts - timedelta(seconds=450),
                    meal_ts + timedelta(seconds=450))]
                _cgm_at_30 = [r.value for r in _rc_slice_incl(
                    _cgm_ts_list, cgm_rows,
                    meal_ts + timedelta(minutes=25),
                    meal_ts + timedelta(minutes=35))]
                if _cgm_at_meal and _cgm_at_30:
                    _rise_30 = max(_cgm_at_30) - min(_cgm_at_meal)
                    if _rise_30 > 3.0:
                        cause = "Rychly vzestup po jidle"
                        sv["vzestup_30min"] = round(_rise_30, 1)
            if cause == "Nezjistena":
                cause = "Po jidle"
        else:
            if _po_hypu:
                cause = "Po hypu"
            else:
                _stress_win = _rc_slice_left_incl(
                    _stress_ts_list, _stress_rows,
                    tar_start - timedelta(minutes=60), tar_start)
                _stress_vals = [s[1] for s in _stress_win]
                _avg_stress = (sum(_stress_vals) / len(_stress_vals)
                               if _stress_vals else None)
                if _avg_stress is not None and float(_avg_stress) > 60:
                    cause = "Stres (Garmin)"
                    sv["stres_prumer"] = round(float(_avg_stress))
                elif 4 <= h_local < 8 and dawn.get("detected", False):
                    cause = "Ranni vzestup"
                    sv["rano"] = True

        ev["root_cause"] = cause
        ev["souvislost"] = sv
        ev.setdefault("bolus_timing_min", None)


#: ⭐ D6-2 b (5. 10. 2026, S5-129; ⭐ D7-7 / K-D6-2: štítek dřív chybně S5-52): minimální dávka (U, ostře „větší než") pro
#: VŠECHNY čtyři úrovně detekce nezaznamenaných jídel (vysoká / střední / nízká /
#: opožděná). Hodnota beze změny (5,0 od 2026-07); text reportu ji čte odsud.
#: 🪤 Dřív text reportu psal u střední, nízké a opožděné „> 3U".
PHANTOM_MIN_DAVKA_U = 5.0


def _detect_phantom_meals(rapid_doses: list, cgm_rows: list, meal_times: list) -> dict:
    """M191/M194/M219: Detect rapid boluses that were likely meal boluses not recorded as meals.
    Four confidence tiers (2026-07: min dose raised 3U→5U — only clearly meal-sized
    boluses count; the user's frequent SMALL corrections ≤2-3U are NOT flagged as
    unrecorded meals, per confirmed dosing behaviour):
    - high:        dose>5U AND CGM rise>2.5 mmol/L in 45min window BEFORE bolus
    - medium:      dose>5U AND CGM rise>1.5 mmol/L in 60min window BEFORE bolus
    - low:         dose>5U AND CGM rise>1.0 mmol/L in 90min window BEFORE bolus
    - low-delayed: M219 — dose>5U AND CGM rise>1.5 mmol/L in 90-180min AFTER bolus
                   (CGM stable/declining before bolus; IOB>1U assumed for 3U+/DIA>=240min)
                   Typical for fatty foods: pizza, cheese, meat — delayed absorption.
    Returns dict with count, high_confidence, medium_confidence, low_confidence,
    low_delayed_confidence, boluses list.

    2026-07 SINGLE-SOURCE-OF-TRUTH FIX: "ate without logging" = rapid dose whose
    ``meal_event_id`` is NULL (not paired to any meal_event by auto_link) AND a
    post-bolus CGM rise (existing tiered rise heuristic below). The old ad-hoc
    "meal event within ±60 min" absence window is DROPPED — pairing is now the
    canonical ``meal_event_id`` link, so a dose with a NULL link is exactly a
    bolus with no recorded meal. ``meal_times`` is kept only for signature
    compatibility with the two call sites; it is no longer used for pairing.
    """
    _ = meal_times  # deprecated: pairing now via dose.meal_event_id link
    boluses = []

    # PERF-FIX AUD8-015 (2026-08): puvodni _nearest_cgm skenoval CELY cgm_rows
    # pro KAZDY hledany okamzik. Na jeden bolus pripada az 8 hledani, takze pri
    # 90dennim reportu (360 bolusu x 8 x 129 600 cteni) slo o ~370 M iteraci =
    # jednotky az desitky MINUT ciste CPU, ktere na jednom uvicorn workeru
    # zablokovaly event loop (a s nim mobil, dashboard i CGM/alarm cesty).
    # Namereno: 90 d @ 5 min = 9,4 s; 90 d @ 1 min = >5 min.
    #
    # Nove se okno [target-450 s, target+450 s] najde bisectem nad predpocitanym
    # `_pm_ts` a projde se JEN tech ~15 cteni uvnitr. Vysledek je IDENTICKY:
    # prochazi se stejna mnozina kandidatu (|diff| <= 450 s) ve stejnem
    # vzestupnem poradi a plati stejne ostre `<` porovnani, takze pri remize
    # vyhrava stejne jako driv PRVNI (nejstarsi) zaznam s minimalnim rozdilem.
    _pm_ts = [r.timestamp for r in cgm_rows]
    _PM_WIN = timedelta(seconds=450)

    def _nearest_cgm(target_ts):
        lo = bisect.bisect_left(_pm_ts, target_ts - _PM_WIN)
        hi = bisect.bisect_right(_pm_ts, target_ts + _PM_WIN)
        best = None
        best_diff = None
        for idx in range(lo, hi):
            diff = abs((_pm_ts[idx] - target_ts).total_seconds())
            if best_diff is None or diff < best_diff:
                best_diff = diff
                best = cgm_rows[idx]
        return best

    for dose in rapid_doses:
        ts = dose.timestamp
        # 2026-07 single-source-of-truth: a dose linked to a meal_event
        # (meal_event_id NOT NULL) is a recorded meal bolus — skip it.
        # NULL link = no recorded meal for this bolus → phantom candidate.
        if dose.meal_event_id is not None:
            continue
        cgm_at_t = _nearest_cgm(ts)
        if cgm_at_t is None:
            continue
        confidence = None
        cgm_rise = None
        # high: 45min window, >5U, rise>2.5
        cgm_45 = _nearest_cgm(ts - timedelta(minutes=45))
        if cgm_45 is not None:
            rise_45 = round(cgm_at_t.value - cgm_45.value, 2)
            if dose.amount > PHANTOM_MIN_DAVKA_U and rise_45 > 2.5:
                confidence = "high"
                cgm_rise = rise_45
        # medium: 60min window, >5U, rise>1.5
        if confidence is None:
            cgm_60 = _nearest_cgm(ts - timedelta(minutes=60))
            if cgm_60 is not None:
                rise_60 = round(cgm_at_t.value - cgm_60.value, 2)
                if dose.amount > PHANTOM_MIN_DAVKA_U and rise_60 > 1.5:
                    confidence = "medium"
                    cgm_rise = rise_60
        # low: 90min window, >5U, rise>1.0
        if confidence is None:
            cgm_90 = _nearest_cgm(ts - timedelta(minutes=90))
            if cgm_90 is not None:
                rise_90 = round(cgm_at_t.value - cgm_90.value, 2)
                if dose.amount > PHANTOM_MIN_DAVKA_U and rise_90 > 1.0:
                    confidence = "low"
                    cgm_rise = rise_90
        # M219: low-delayed — CGM rise 90-180min AFTER bolus (delayed fat absorption)
        # Pre-condition: CGM before bolus must be stable/declining (not already rising fast).
        # IOB >1U is assumed: for any 5U+ dose with DIA>=240min, IOB at 90-180min ≈ 1.2-2.1U.
        # 2026-07: min dose raised 3U→5U — only meal-sized boluses; the user's frequent
        # SMALL corrections (≤2-3U) must NOT be counted as unrecorded meals.
        if confidence is None and dose.amount > PHANTOM_MIN_DAVKA_U:
            _cgm_pre30 = _nearest_cgm(ts - timedelta(minutes=30))
            _pre_rise = round(
                cgm_at_t.value - (_cgm_pre30.value if _cgm_pre30 is not None else cgm_at_t.value),
                2)
            if _pre_rise <= 1.0:  # CGM stable or declining before bolus
                _cgm_90a = _nearest_cgm(ts + timedelta(minutes=90))
                _cgm_135a = _nearest_cgm(ts + timedelta(minutes=135))
                _cgm_180a = _nearest_cgm(ts + timedelta(minutes=180))
                _delayed_vals = [r.value for r in [_cgm_90a, _cgm_135a, _cgm_180a]
                                 if r is not None]
                if _delayed_vals:
                    _peak_d = max(_delayed_vals)
                    _rise_d = round(_peak_d - cgm_at_t.value, 2)
                    if _rise_d >= 1.5:
                        confidence = "low-delayed"
                        cgm_rise = _rise_d
        if confidence:
            boluses.append({
                "timestamp": ts.isoformat(),
                "amount": round(dose.amount, 1),
                "cgm_rise": cgm_rise,
                "confidence": confidence,
            })
    high_count = sum(1 for b in boluses if b["confidence"] == "high")
    medium_count = sum(1 for b in boluses if b["confidence"] == "medium")
    low_count = sum(1 for b in boluses if b["confidence"] == "low")
    low_delayed_count = sum(1 for b in boluses if b["confidence"] == "low-delayed")
    return {"count": len(boluses), "high_confidence": high_count,
            "medium_confidence": medium_count, "low_confidence": low_count,
            "low_delayed_confidence": low_delayed_count, "boluses": boluses}


def _isf_report_pro_udalost(odhad, ts, tz):
    """⭐ V3-2 (V3-B Předat 2, vlna V5-C): ISF pro klasifikaci příčiny hypa
    v reportu — z TÉHOŽ odhadu, se kterým počítá návrh dávky
    (``isf_service.odhad_isf``: medián čistých korekcí), ⛔ ne průměr starých
    denních snímků ``isf_estimates`` (UTC bloky, zdvojené vzorky — V2c-7).

    ⭐ Pořadí **„blok, jinak den"** (🧑 O132 → B, majitel 27. 9. 2026 — report
    a návrh dávky mluví stejnou řečí; dřív „den, jinak blok"): blok dne
    události v místním čase (≥ ``MIN_KOREKCI_BLOK`` korekcí), jinak celodenní
    odhad (≥ ``MIN_KOREKCI_DEN``), jinak ``None`` (= neznámé ⇒ volající použije
    dosavadní záložní hodnotu). Noční pravidlo návrhu dávky („noc jen snížit",
    K4-1) se tu ⛔ neuplatňuje — jde o text příčiny, ne o dávku. ⚠️ Mění jen
    TEXT příčiny hypa v reportu, ⛔ nikdy dávku."""
    if odhad is None:
        return None
    try:
        from services.isf_service import blok_dne

        uroven = odhad.pro_blok(blok_dne(ts, tz))
        if uroven.pouzitelny and uroven.isf:
            return float(uroven.isf)
        if odhad.den.pouzitelny and odhad.den.isf:
            return float(odhad.den.isf)
    except Exception:  # noqa: BLE001 — neznámé ≠ pád reportu
        logger.warning("report.isf_pro_udalost_failed", exc_info=True)
    return None


#: ⭐ B24.5 (3. 10. 2026, M-125): minimum dní v KAŽDÉ skupině (Wellness < 60
#: a ≥ 60), jinak „málo dat" místo čísla (praxe auditu; dřív 3).
IR_MIN_DNI_B245 = 5


def denni_auc_jidel_b245(rows) -> dict:
    """⭐ B24.5: součet AUC jídel po dnech v ZÓNĚ PACIENTA (``to_local``).

    ``rows`` = ``(auc_value, timestamp_jidla)``; klíč = ``"YYYY-MM-DD"``
    (stejný jako ``insulin.daily_tdd`` a Wellness skóre). 🪤 Dřív
    ``timestamp.date()`` = UTC datum ⇒ večeře 0:30 SELČ (22:30 UTC) patřila
    k předchozímu dni. ``None`` AUC se přeskočí (chybějící ≠ 0)."""
    out: dict = {}
    for _auc_val, _me_ts in rows:
        if _auc_val is None or _me_ts is None:
            continue
        _day_str = str(to_local(_me_ts).date())
        out[_day_str] = out.get(_day_str, 0.0) + float(_auc_val)
    return out


#: ⭐ B24.3: bloky ISF pro JSON reportu (klíč, popisek) — hodiny z
#: ``isf_service.TIME_BLOCKS`` (místní čas pacienta).
_ISF_BLOKY_B243 = (("noc", "Noc"), ("rano", "Ráno"),
                   ("odpoledne", "Odpoledne"), ("vecer", "Večer"))


def isf_z_odhadu_b243(odhad) -> tuple:
    """⭐ B24.3 (3. 10. 2026, M-120): ISF reportu JEN z ``isf_service``.

    ``odhad`` = ``isf_service.IsfOdhad`` nebo ``None`` (výpočet selhal).
    Vrací ``(isf_estimates, isf_timeline)`` — tvar polí zůstává (mobil čte
    ``insulin.isf_estimates`` jako seznam), obsah je nově z odhadu:

    * ``isf_estimates`` = bloky s hodnotou: ``isf_value`` = medián korekcí,
      ``samples`` = počet KOREKCÍ, ``confidence`` = ``high`` jen když blok
      splní minimum ``isf_service`` (5 korekcí), jinak ``low``;
    * ``isf_timeline.stav`` = ``ok`` / ``malo_korekci`` (odhad bez hodnoty)
      / ``nepodarilo_se`` (výjimka) — ⛔ v posledních dvou BEZ čísel
      (chybějící ≠ 0; 🪤 dřív průměr starých snímků ``isf_estimates``).
    """
    from services import isf_service

    if odhad is None:
        return [], {"by_block": [], "overall_avg": None, "note": None,
                    "stav": "nepodarilo_se", "zdroj": "isf_service",
                    "pocet_korekci": None,
                    "min_blok": isf_service.MIN_KOREKCI_BLOK,
                    "min_den": isf_service.MIN_KOREKCI_DEN}
    estimates: list = []
    by_block: list = []
    for key, label in _ISF_BLOKY_B243:
        u = odhad.bloky.get(key) if hasattr(odhad.bloky, "get") else None
        if u is None or u.isf is None:
            continue
        _conf = "high" if u.pouzitelny else "low"
        _rozsah = list(u.rozsah) if getattr(u, "rozsah", None) else [None, None]
        hs, he = isf_service.TIME_BLOCKS[key]
        estimates.append({"time_block": key, "isf_value": round(float(u.isf), 2),
                          "confidence": _conf, "samples": int(u.pocet_korekci or 0)})
        by_block.append({"block": label, "hour_start": hs, "hour_end": he,
                         "avg_isf": round(float(u.isf), 2),
                         "min_isf": _rozsah[0], "max_isf": _rozsah[1],
                         "sample_count": int(u.pocet_korekci or 0),
                         "confidence": _conf})
    den = odhad.den
    overall = round(float(den.isf), 2) if den is not None and den.isf is not None else None
    stav = "ok" if (by_block or overall is not None) else "malo_korekci"
    return estimates, {
        "by_block": by_block,
        "overall_avg": overall,
        "note": None,
        "stav": stav,
        "zdroj": "isf_service",
        "pocet_korekci": int(den.pocet_korekci or 0) if den is not None else 0,
        "min_blok": isf_service.MIN_KOREKCI_BLOK,
        "min_den": isf_service.MIN_KOREKCI_DEN,
    }


async def _add_hypo_root_cause(events: list, db, user_id: int, dynamic_threshold: float,
                                isf_pro_udalost=None) -> None:
    """Souvislosti u hyp (⛔ ne příčiny) — ⭐ B24.4 (3. 10. 2026, M-122).

    Kategorie ``root_cause`` (klíče beze změny kvůli barvám, počtům a starým
    datům) jsou nově **popis toho, co se v datech před hypem stalo**; report
    je vypisuje jako souvislost, ne jako příčinu. Každá událost dostane navíc
    ``ev["souvislost"]`` s údaji pro text:

    * ``iob_pri_zacatku`` — aktivní inzulin v OKAMŽIKU začátku hypa (hlavní;
      plní build, ``None`` = neznámý), ``iob_2h_pred`` — 2 h před (doplněk);
    * ``noc`` — začátek v noci (B20.2);
    * ``jidlo_h_pred`` — hodiny od posledního zapsaného jídla (``None`` = žádné);
    * ``davky_2h_u`` / ``korekce_2h_u`` — součet rychlých dávek / dávek bez
      jídla v 2 h před začátkem; ``glykemie_pri_korekci`` — CGM u první
      takové dávky (±7,5 min, výběr senzoru B24.0 a);
    * ``isf_pouzit`` — ISF z ``isf_service`` použitý pravidlem „korekce před
      hypem" (``None`` = pravidlo se nepoužilo).

    Pravidla (B24.4): IOB pravidel = ``iob_pri_zacatku`` (když ho build
    dodal), jinak ``iob_2h_before`` (starší data); pravidlo, které potřebuje
    ISF, se **bez ISF nepoužije** (🪤 dřív záloha 0,85); typ inzulinu přes
    ``RAPID_TYPES`` (= ``is_rapid_type``, B14.4); hypo = epizoda B20.1;
    CGM = ``*CGM_SENSOR_ONLY`` (B24.0 a). ⛔ Kontext pohybu z B14.8
    (``kontext_aktivity()``) zatím neexistuje (B14 se v noci 3. 10. nedělal)
    ⇒ k souvislosti se nepřidává.

    Původní popis pravidel (M186/M191/M192) níže platí, jen „IOB 2 h před"
    čti jako IOB pravidel výše.
    Adds ev["root_cause"], ev["cgm_2h_before"], ev["avg_hr_2h_before"] to each event.
    First match wins.
    AUDIT-FIX 2026-06 v2 (kap. 2.5): "Fyzicka zatez" presunuta z 5. na 2. misto.
    Duvod: cviceni potencuje ucinek inzulinu, takze cvicenim vyvolane hypo ma
    casto i zvyseny IOB / nedavne jidlo → drive ho "uchytila" IOB pravidla
    (Velky bolus / Tail efekt / Overcorrection) a exercise se nikdy nevyhodnotilo.
    Pri dolozenem setrvalem HR signalu (>=3 cteni nad 100 bpm, elevace zacala
    >20 min pred hypo) je fyzicka zatez klinicky nejpravdepodobnejsi pricina.
    Bez HR dat se pravidlo proste neaktivuje (zadna zmena pro eventy bez HR).
    Rules (first match wins):
    1. Stacking: iob_2h_before > threshold*2 AND >=1 rapid dose in 2h window
    2. Fyzicka zatez: >=3 HR cteni > 100 bpm AND elevace zacala >20 min pred hypo
    3. Velky bolus: iob_2h_before > threshold AND time_since_meal < 4h
    4. Bazalni preucinek: iob_2h_before < 0.5 AND nocturnal
    5. Tail efekt: 1.0 <= iob_2h_before <= threshold AND time_since_meal >= 3h
    5.5 Overcorrection: iob_2h_before > 1.0 AND iob * ISF > (cgm_2h_before - 3.9)
        ⭐ V3-2 (V5-C): ISF = ``isf_pro_udalost(ev)`` (odhad z ``isf_service``,
        viz ``_isf_report_pro_udalost``); ⭐ B24.4: ``None`` ⇒ pravidlo se
        NEPOUŽIJE (dřív záložní 0,85).
    6. Prodlouzene lacneni (IF): denni ranni hypo, nizky IOB, >10h od jidla (M214)
    7. Nezjistena: default (chybejici kontext — jidlo nebo aktivita nezaznameny)
    """
    # AUDIT-FIX 2026-07 (kap. 2.5): batch prefetch — 4 dotazy CELKEM misto
    # 4 dotazu PER UDALOST; parovani bisectem v pameti (vzor fasting stats
    # 2026-06). Vystup IDENTICKY: stejna okna vc. hranic, stejne poradi
    # pravidel; remiza "nejblizsiho cteni" viz _rc_nearest.
    if not events:
        return
    from models.health_connect_hr_reading import HealthConnectHRReading
    _ev_starts = [datetime.fromisoformat(ev["start"]) for ev in events]
    _min_s, _max_s = min(_ev_starts), max(_ev_starts)

    # 1) VSECHNA jidla pred posledni udalosti — "posledni jidlo pred hypo"
    #    nema spodni okno (muze byt dny zpet; rozhoduje pravidla <4h / >=3h /
    #    >10h vs. None), proto bez dolni meze. Jeden sloupec, jeden dotaz.
    _meal_ts_all = [m[0] for m in (await db.execute(
        select(MealEvent.timestamp)
        .where(MealEvent.user_id == user_id,
               MealEvent.deleted_at.is_(None),
               MealEvent.timestamp < _max_s)
        .order_by(MealEvent.timestamp.asc()))).fetchall()]
    # 2) Rapid davky 2h pred udalostmi
    #    ⭐ B24.4: typ přes `RAPID_TYPES` (= `is_rapid_type`, B14.4; dřív jen
    #    přesně "rapid" ⇒ Fiasp/NovoRapid zapsané typem chyběly) + množství
    #    a vazba na jídlo (text „korekce {X} U v 2 h před hypem").
    _rapid_rows = (await db.execute(
        select(InsulinDose.timestamp, InsulinDose.amount, InsulinDose.meal_event_id)
        .where(InsulinDose.user_id == user_id,
               InsulinDose.is_deleted == False,  # noqa: E712
               InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
               func.lower(InsulinDose.insulin_type).in_(sorted(RAPID_TYPES)),
               InsulinDose.timestamp >= _min_s - timedelta(hours=2),
               InsulinDose.timestamp < _max_s)
        .order_by(InsulinDose.timestamp.asc()))).fetchall()
    _rapid_ts_list = [r[0] for r in _rapid_rows]
    # 3) CGM kolem bodu (hypo_start - 2h) +-7,5 min.
    #    ⭐ B24.1 (3. 10. 2026, M-118, B24.0 a): `*CGM_SENSOR_ONLY` — stejný
    #    výběr jako epizoda hypa samotná. 🪤 Dřív VŠECHNY zdroje ⇒ při souběhu
    #    Libre 3,7 a Dexcom 6,5 rozhodoval o „glykémii 2 h před" náhodně
    #    bližší bod; smazaná chybná hodnota se taky počítala.
    _cgm2h_rows = (await db.execute(
        select(GlucoseReading.timestamp, GlucoseReading.value)
        .where(GlucoseReading.user_id == user_id,
               GlucoseReading.timestamp >= _min_s - timedelta(hours=2, minutes=7, seconds=30),
               GlucoseReading.timestamp <= _max_s,
               *CGM_SENSOR_ONLY)
        .order_by(GlucoseReading.timestamp.asc()))).fetchall()
    _cgm2h_ts_list = [c[0] for c in _cgm2h_rows]
    # 4) HR cteni 2h pred udalostmi (health_connect_hr_readings)
    _hr_rows = (await db.execute(
        select(HealthConnectHRReading.timestamp, HealthConnectHRReading.heart_rate)
        .where(HealthConnectHRReading.user_id == user_id,
               HealthConnectHRReading.timestamp >= _min_s - timedelta(hours=2),
               HealthConnectHRReading.timestamp < _max_s)
        .order_by(HealthConnectHRReading.timestamp.asc()))).fetchall()
    _hr_ts_list = [h[0] for h in _hr_rows]

    def _isf_ev(_e):
        # ⭐ V3-2: ISF z odhadu pro tuhle událost. ⭐ B24.4: bez odhadu ⇒ None
        # ⇒ pravidlo „korekce před hypem" se nepoužije (🪤 dřív záloha 0,85).
        _v = isf_pro_udalost(_e) if isf_pro_udalost is not None else None
        return float(_v) if _v else None

    for ev, hypo_start in zip(events, _ev_starts):
        iob_before = ev.get("iob_2h_before")
        # ⭐ B24.4: hlavní = aktivní inzulin v okamžiku začátku hypa (build ho
        # dodává vždy, i jako None = neznámý); starší data bez klíče ⇒ 2 h před.
        iob_hl = ev["iob_pri_zacatku"] if "iob_pri_zacatku" in ev else iob_before
        is_noc = ev.get("nocturnal", False)

        # Time since last meal before hypo (bisect: posledni ts < hypo_start)
        _mi = bisect.bisect_left(_meal_ts_all, hypo_start)
        last_meal_ts = _meal_ts_all[_mi - 1] if _mi > 0 else None
        time_since_meal_h = (
            (hypo_start - last_meal_ts).total_seconds() / 3600
            if last_meal_ts is not None else None
        )

        # Count rapid doses in 2h before hypo start (bisect count [lo, hi))
        corrections_2h = _rc_count_between(
            _rapid_ts_list, hypo_start - timedelta(hours=2), hypo_start)
        # ⭐ B24.4: dávky v 2 h před (pro text) — množství a dávky bez jídla.
        _davky_2h = _rc_slice_left_incl(
            _rapid_ts_list, _rapid_rows, hypo_start - timedelta(hours=2), hypo_start)
        _u_2h = [float(d[1]) for d in _davky_2h if len(d) > 1 and d[1] is not None]
        _kor_2h = [d for d in _davky_2h
                   if len(d) > 2 and d[2] is None and d[1] is not None]

        # M191: CGM 2h before hypo (for Overcorrection rule) — nejblizsi
        # cteni +-7,5 min vcetne; remiza -> drivejsi (viz _rc_nearest)
        _cgm_2h_t = hypo_start - timedelta(hours=2)
        _cgm_2h_row = _rc_nearest(_cgm2h_ts_list, _cgm2h_rows, _cgm_2h_t, 450.0)
        _cgm_2h_val = _cgm_2h_row[1] if _cgm_2h_row is not None else None
        ev["cgm_2h_before"] = round(float(_cgm_2h_val), 2) if _cgm_2h_val is not None else None

        # M192/M194: HR 2h before hypo (for Fyzicka zatez rule) — bisect
        # slice [lo, hi) v asc poradi; prefetch ma (ts, hr), downstream kod
        # ocekava (hr, ts) jako puvodni SELECT heart_rate, timestamp.
        _hr_win = _rc_slice_left_incl(_hr_ts_list, _hr_rows,
                                      hypo_start - timedelta(hours=2),
                                      hypo_start)
        _hr_data = [(r[1], r[0]) for r in _hr_win]
        _hr_readings = [hr for hr, _ in _hr_data]
        _avg_hr_2h = sum(_hr_readings) / len(_hr_readings) if _hr_readings else None
        # M194: find first timestamp when HR exceeded 100 bpm
        _hr_above_100_ts = [ts for hr, ts in _hr_data if hr > 100]
        _hr_elevation_start = min(_hr_above_100_ts) if _hr_above_100_ts else None
        ev["avg_hr_2h_before"] = round(_avg_hr_2h, 1) if _avg_hr_2h is not None else None
        ev["hr_elevation_start_min"] = (
            round((hypo_start - _hr_elevation_start).total_seconds() / 60, 0)
            if _hr_elevation_start is not None else None
        )

        # ⭐ B24.4: ISF jen z `isf_service`; bez něj se pravidlo nepoužije.
        _isf = _isf_ev(ev)

        # Apply rules — first match wins
        # AUDIT-FIX 2026-06 v2 (kap. 2.5): "Fyzicka zatez" presunuta pred IOB
        # pravidla (viz docstring). Podminka zprisnena o setrvalost (>=3 cteni
        # nad 100 bpm), aby jediny HR spike po presunu vys nezpusoboval falesne
        # klasifikace. Stacking zustava prvni (nejsilnejsi signal chyby davkovani).
        if (iob_hl is not None and iob_hl > dynamic_threshold * 2
                and corrections_2h >= 1):
            cause = "Stacking"
        elif (_hr_elevation_start is not None
              and len(_hr_above_100_ts) >= 3
              and (hypo_start - _hr_elevation_start).total_seconds() > 1200):  # >20 min before hypo
            cause = "Fyzicka zatez"
        elif (iob_hl is not None and iob_hl > dynamic_threshold
              and time_since_meal_h is not None and time_since_meal_h < 4):
            cause = "Velky bolus"
        elif iob_hl is not None and iob_hl < 0.5 and is_noc:
            # ⭐ B24.4: text „Noc, nízký rychlý aktivní inzulin — příčina
            # neurčena (bazál, pohyb, alkohol…)" — bazál se tu NEZKOUMÁ.
            cause = "Bazalni preucinek"
        elif (iob_hl is not None and 1.0 <= iob_hl <= dynamic_threshold
              and time_since_meal_h is not None and time_since_meal_h >= 3):
            cause = "Tail efekt"
        elif (_isf is not None
              and iob_before is not None and iob_before > 1.0
              and ev["cgm_2h_before"] is not None
              and iob_before * _isf > (ev["cgm_2h_before"] - 3.9)):
            # M191: IOB 2 h před × ISF vs. CGM 2 h před (oba údaje ze stejného
            # okamžiku — proto tu zůstává `iob_2h_before`).
            cause = "Overcorrection"
        elif (_hr_elevation_start is not None
              and (hypo_start - _hr_elevation_start).total_seconds() > 1200):
            # AUDIT-FIX 2026-06 v2 (kap. 2.5): fallback na puvodni pozici/podminku
            # (slaby HR signal, 1-2 cteni nad 100) — zadny event drive oznaceny
            # "Fyzicka zatez" o klasifikaci neprijde.
            cause = "Fyzicka zatez"
        elif (not is_noc
              and iob_hl is not None and iob_hl < 1.0
              and time_since_meal_h is not None and time_since_meal_h > 10.0
              and to_local(hypo_start).hour in (5, 6, 7, 8, 9, 10, 11)):
            # M214: Rule 3.5 — Prodlouzene lacneni (IF)
            # Denni ranni hypo s nizkym IOB a >10h od posledniho jidla → IF vzorec stravovani
            cause = "Prodlouzene lacneni (IF)"
        else:
            cause = "Nezjistena"

        ev["root_cause"] = cause
        # ⭐ B24.4: údaje pro popis souvislosti (renderer skládá text z dat).
        _glyk_kor = None
        if _kor_2h:
            _gk = _rc_nearest(_cgm2h_ts_list, _cgm2h_rows, _kor_2h[0][0], 450.0)
            _glyk_kor = round(float(_gk[1]), 1) if _gk is not None else None
        ev["souvislost"] = {
            "iob_pri_zacatku": ev.get("iob_pri_zacatku"),
            "iob_2h_pred": iob_before,
            "noc": bool(is_noc),
            "jidlo_h_pred": (round(time_since_meal_h, 1)
                             if time_since_meal_h is not None else None),
            "davky_2h_u": round(sum(_u_2h), 1) if _u_2h else None,
            "korekce_2h_u": (round(sum(float(d[1]) for d in _kor_2h), 1)
                             if _kor_2h else None),
            "glykemie_pri_korekci": _glyk_kor,
            "isf_pouzit": round(_isf, 2) if (_isf is not None and cause == "Overcorrection") else None,
        }


async def _m241_probabilistic_fallback(events: list, db, user_id: int,
                                        cgm_rows: list) -> None:
    """M241: Probabilistic root cause fallback — POST-PROCESSING step.
    Runs ONLY on events with root_cause == "Nezjistena".
    Does NOT modify existing first-match-wins rules 1–6.

    Algorithm:
    1. Check CGM 2–4h before hypo_start: find max 60-min rise in that window
       - rise >3.0 → "Pravdepodobne tail efekt (nezaznam. jidlo)" confidence="vysoka"
       - rise 2.0–3.0 → same cause, confidence="stredni"
       - rise <2.0 → keep "Nezjistena"
    2. Alternative: rapid bolus without meal ±90min, 1–3h before hypo
       → "Pravdepodobne korekce bez zaznamu jidla"
    """
    # Build in-memory CGM lookup: sorted list of (timestamp, value)
    _cgm_sorted = sorted([(r.timestamp, r.value) for r in cgm_rows], key=lambda x: x[0])

    for ev in events:
        if ev.get("root_cause") != "Nezjistena":
            continue

        hypo_start = datetime.fromisoformat(ev["start"])
        _window_start = hypo_start - timedelta(hours=4)
        _window_end = hypo_start - timedelta(hours=2)

        # 1. CGM rise detection in 2–4h window
        _window_readings = [(ts, val) for ts, val in _cgm_sorted
                            if _window_start <= ts <= _window_end]

        _max_rise = 0.0
        if len(_window_readings) >= 2:
            # Sliding window: find max rise in any 60-min sub-window
            for i, (ts_i, val_i) in enumerate(_window_readings):
                for j in range(i + 1, len(_window_readings)):
                    ts_j, val_j = _window_readings[j]
                    if (ts_j - ts_i).total_seconds() <= 3600:  # within 60 min
                        rise = val_j - val_i
                        if rise > _max_rise:
                            _max_rise = rise

        if _max_rise > 2.0:
            ev["root_cause"] = "Pravdepodobne tail efekt (nezaznam. jidlo)"
            ev["m241_confidence"] = "vysoka" if _max_rise > 3.0 else "stredni"
            ev["m241_cgm_rise"] = round(_max_rise, 1)
            continue

        # 2. Alternative: rapid bolus without meal ±90min, 1–3h before hypo
        _alt_start = hypo_start - timedelta(hours=3)
        _alt_end = hypo_start - timedelta(hours=1)
        _rapid_r = await db.execute(
            select(InsulinDose.timestamp)
            .where(InsulinDose.user_id == user_id,
                   InsulinDose.is_deleted == False,  # noqa: E712
                   InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                   InsulinDose.insulin_type == "rapid",
                   InsulinDose.timestamp >= _alt_start,
                   InsulinDose.timestamp <= _alt_end)
            .limit(5))
        _rapid_doses_alt = _rapid_r.fetchall()

        if _rapid_doses_alt:
            # Check if any of these doses has NO meal within ±90min
            for (_dose_ts,) in _rapid_doses_alt:
                _meal_check = await db.execute(
                    select(func.count(MealEvent.id))
                    .where(MealEvent.user_id == user_id,
                           MealEvent.deleted_at.is_(None),
                           MealEvent.timestamp >= _dose_ts - timedelta(minutes=90),
                           MealEvent.timestamp <= _dose_ts + timedelta(minutes=90)))
                _meal_cnt = _meal_check.scalar() or 0
                if _meal_cnt == 0:
                    ev["root_cause"] = "Pravdepodobne korekce bez zaznamu jidla"
                    ev["m241_confidence"] = "stredni"
                    break


#: ⭐ B20.3: odkud je limit párování (doba působení rychlého inzulinu, B7).
LIMIT_B203_NASTAVENI = "nastaveni"            # vlastní parametry uživatele (user_iob_settings)
LIMIT_B203_SABLONA = "sablona_bez_nastaveni"  # uživatel nemá řádek ⇒ šablona B7 (A7)
LIMIT_B203_VYCHOZI = "vychozi_nedostupne"     # parametry se nepodařilo načíst ⇒ výchozí v1 (B7.3)


def _utc_aware(ts: datetime) -> datetime:
    return ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts


def _limit_parovani_davky_min(dose, iob_params=None, pen_subtypes: Optional[dict] = None) -> int:
    """⭐ B20.3 (M-108, 3. 10. 2026): limit párování „večerní dávka → hypo" =
    doba působení (DIA, min) rychlého inzulinu TÉTO dávky z nastavení
    uživatele (B7, jen ČTENÍ — kolo 28 / B27.1).

    Subtyp dávky se určí stejným pořadím jako ``iob_service.calculate_iob_at_time``
    (per-dávka subtyp → mapování pera → název → Fiasp pojistka → NovoRapid)
    a bere se tabulka platná v čase dávky (NOC-OTAZKY A6).
    ``iob_params=None`` ⇒ výchozí šablona v1 z B7.3 (Loop, 6 h) — volající to
    v reportu ŘEKNE (DK11, :data:`LIMIT_B203_VYCHOZI`).
    """
    from services import iob_parametry, iob_service
    _ts = _utc_aware(dose.timestamp)
    if iob_params is None:
        tabulka = iob_parametry.SABLONA_V1
    else:
        tabulka = iob_service._tabulka_parametru(iob_params, _ts)
    _name = getattr(dose, "insulin_name", None)
    subtyp = getattr(dose, "insulin_subtype", None) or None
    if subtyp is None and pen_subtypes and _name and _name in pen_subtypes:
        subtyp = pen_subtypes[_name]
    if subtyp is None:
        subtyp = iob_service._detect_subtype_from_name(_name)
    if subtyp is None and iob_service._is_fiasp(_name):
        subtyp = "fiasp"
    return int(iob_service._get_iob_params_for_subtype(subtyp, tabulka)["dia"])


async def _nacti_parametry_parovani_b203(db, user_id: int) -> tuple:
    """⭐ B20.3: parametry pro limit párování — ``(iob_params | None,
    pen_subtypes, zdroj)``. Jen ČTENÍ (``efektivni_iob_parametry`` + mapování
    per). Selhání ⇒ ``(None, {}, LIMIT_B203_VYCHOZI)`` — report nespadne a řekne,
    že použil výchozí 6 h (nic potichu)."""
    try:
        from models.insulin_pen_subtype import InsulinPenSubtype as _IPS
        from services.iob_parametry import efektivni_iob_parametry
        par = await efektivni_iob_parametry(db, user_id)
        res = await db.execute(
            select(_IPS.insulin_name, _IPS.insulin_subtype)
            .where(_IPS.user_id == user_id))
        pens = {r.insulin_name: r.insulin_subtype for r in res}
        zdroj = LIMIT_B203_SABLONA if getattr(par, "bez_nastaveni", False) else LIMIT_B203_NASTAVENI
        return par, pens, zdroj
    except Exception:
        logger.warning("B20.3: parametry aktivniho inzulinu nedostupne - "
                       "limit parovani = vychozi v1 (6 h)", exc_info=True)
        return None, {}, LIMIT_B203_VYCHOZI


def _detect_evening_bolus_hypo_pattern(
    daily_profiles: list,
    hypo_events: list,
    rapid_doses: list,
    iob_params=None,
    pen_subtypes: Optional[dict] = None,
    limit_zdroj: Optional[str] = None,
) -> dict:
    """M249 + ⭐ B20.3 (M-108, 3. 10. 2026): vzorec „večerní bolus (18–22 h) →
    hypo v pozdním večeru / v noci". Čistá funkce (bez DB).

    B20.3 — co se změnilo:
    * rozdíl dávka → hypo z ČASOVÝCH RAZÍTEK v minutách (🪤 dřív z celých
      hodin ``hour * 60`` ⇒ chyba až 59 min);
    * hypo = epizody B20.1 (``detect_hypo_events`` → ``cgm_epizody``) v OBOU
      oknech B20.2 (``denni_okna``): pozdní večer 22:00–23:59 i noc
      00:00–05:59 (🪤 po B20.2 vzorec viděl jen noc ⇒ hypo ve 22–23 h ne);
      výstup říká okno (``okno`` = ``"pozdni_vecer"`` / ``"noc"``,
      ``pres_pulnoc``);
    * limit párování = doba působení rychlého inzulinu dávky z nastavení B7
      (:func:`_limit_parovani_davky_min`; 🪤 dřív pevně 180 min);
      ``iob_params=None`` ⇒ výchozí v1 (6 h) a ``limit_zdroj`` to řekne;
    * výběr večerních dávek beze změny (lokální hodina 18–21, P-04 tz reportu),
      párování beze změny: za den první dávka (v pořadí vstupu) s prvním
      spárovaným hypem.

    Modely runbooku: dávka 20:10, hypo 22:40 ⇒ 150 min, „pozdní večer"
    (dřív nespárováno); dávka 21:05, hypo 00:55 ⇒ 230 min (dřív „180 min"),
    spáruje se jen při limitu ≥ 230 min.

    Returns:
      pattern_count, occurrences (list), warning (≥ 2), per_day (date → occ);
      occ = {date, bolus_time, bolus_amount, hypo_time, hypo_nadir,
             minut_od_davky, okno, pres_pulnoc, limit_parovani_min};
      limit_parovani_min_od / _do (rozsah limitů večerních dávek, None bez
      dávek), limit_zdroj.
    """
    if limit_zdroj is None:
        limit_zdroj = LIMIT_B203_NASTAVENI if iob_params is not None else LIMIT_B203_VYCHOZI

    # Hypo epizody v nočních oknech B20.2 (okno podle ZAČÁTKU epizody).
    _hypos: list = []
    for ev in hypo_events:
        _ts = _utc_aware(datetime.fromisoformat(ev["start"]))
        _local = to_local(_ts)
        if ev.get("pozdni_vecer") or (ev.get("pozdni_vecer") is None
                                      and denni_okna.je_pozdni_vecer(_local.hour)):
            _okno = denni_okna.OKNO_POZDNI_VECER
        elif ev.get("nocturnal") or (ev.get("nocturnal") is None
                                     and denni_okna.je_noc(_local.hour)):
            _okno = denni_okna.OKNO_NOC
        else:
            continue
        _hypos.append({
            "ts": _ts, "nadir": ev["nadir"], "okno": _okno,
            "pres_pulnoc": bool(ev.get("pres_pulnoc", False)),
            "start_local": ev.get("start_local", _local.strftime("%H:%M")),
        })

    # Večerní dávky (výběr beze změny): date_str → list
    _evening_boluses_by_date: dict[str, list] = {}
    _limity: list[int] = []
    for d in rapid_doses:
        _ts = _utc_aware(d.timestamp)
        _local = _ts.astimezone(_report_tz())  # P-04: per-user report tz
        _h = _local.hour
        if 18 <= _h < 22:
            _limit = _limit_parovani_davky_min(d, iob_params, pen_subtypes)
            _limity.append(_limit)
            _d_str = _local.date().isoformat()
            _evening_boluses_by_date.setdefault(_d_str, []).append({
                "ts": _ts, "amount": round(d.amount, 1),
                "time_str": _local.strftime("%H:%M"), "limit": _limit,
            })

    occurrences = []
    per_day: dict = {}
    for d_str, boluses in _evening_boluses_by_date.items():
        for b in boluses:
            for hy in _hypos:
                _diff_min = round((hy["ts"] - b["ts"]).total_seconds() / 60)
                if 0 < _diff_min <= b["limit"]:
                    occ = {
                        "date": d_str,
                        "bolus_time": b["time_str"],
                        "bolus_amount": b["amount"],
                        "hypo_time": hy["start_local"],
                        "hypo_nadir": hy["nadir"],
                        "minut_od_davky": _diff_min,
                        "okno": hy["okno"],
                        "pres_pulnoc": hy["pres_pulnoc"],
                        "limit_parovani_min": b["limit"],
                    }
                    occurrences.append(occ)
                    per_day[d_str] = occ
                    break
            if d_str in per_day:
                break

    return {
        "pattern_count": len(occurrences),
        "occurrences": occurrences,
        "warning": len(occurrences) >= 2,
        "per_day": per_day,
        "limit_parovani_min_od": min(_limity) if _limity else None,
        "limit_parovani_min_do": max(_limity) if _limity else None,
        "limit_zdroj": limit_zdroj,
    }


#: ⭐ D7-7 (6. 10. 2026, K-D6-3): okno „ranní glykémie nalačno" v LOKÁLNÍCH
#: hodinách [od, do) — 02:00–05:00 (M189). Hodnoty beze změny; text reportu
#: („Ranni glykemie nalacno (02–05 h, median)") je čte odsud.
NALACNO_OKNO_HOD = (2, 5)


async def _calc_fasting_stats(user_id: int, db, cgm_rows, rapid_doses, period_from, period_to,
                              avg_tdd: float = 0.0) -> dict:
    """M176/M189/M194: Fasting glucose stats — CGM 02:00-05:00 (eliminuje dawn fenomen od ~05:00), no meal in last 2h, no rapid bolus in 2h / IOB<dynamic threshold.
    M194: IOB threshold = max(0.5, tdd*0.03) — scales with patient's TDD."""
    _fasting_iob_threshold = max(0.5, avg_tdd * 0.03)
    empty = {"median_fasting_cgm": None, "avg_fasting_cgm": None,
             "cv_fasting": None, "days_with_fasting_data": 0,
             "fasting_stability": "insufficient_data",
             "iob_threshold_used": round(_fasting_iob_threshold, 2)}
    # M189: Fasting window readings: 02:00-05:00 (bylo 04:00-08:00)
    # AUDIT-FIX 2026-07 (kap. 1 timezone): okno nalacno z PRAZSKE hodiny, ne
    # UTC — popisek slibuje 02-05 lokalniho casu (pred nastupem dawn efektu).
    # ⭐ D7-7 (K-D6-3): hodiny okna z NALACNO_OKNO_HOD (stejné 2 / 5, výpočet beze změny).
    fasting_rows = [r for r in cgm_rows
                    if NALACNO_OKNO_HOD[0] <= to_local(r.timestamp).hour < NALACNO_OKNO_HOD[1]]
    if not fasting_rows:
        return empty

    # Build meal event set for "no meal in last 2h" check
    meal_r = await db.execute(
        select(MealEvent.timestamp).where(
            MealEvent.user_id == user_id, MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= period_from, MealEvent.timestamp < period_to))  # D2: half-open
    meal_times = [r[0] for r in meal_r.fetchall()]

    # AUDIT-FIX 2026-06 v6 (B2 výkon): IOB pro fasting čtení se DŘÍV tahalo
    # JEDNÍM DB dotazem NA KAŽDÉ čtení (N+1 — klidně stovky dotazů). Teď IOB
    # timeline načteme JEDNÍM dotazem a nejbližší hodnotu (±15 min) najdeme
    # v paměti bisectem. Sémantika je IDENTICKÁ s původním order_by abs limit 1
    # (nejbližší do 15 min, jinak None → čtení se ponechá jako fasting).
    # use_iob se počítá z PŮVODNÍHO okna (beze změny).
    import bisect as _bisect
    _iob_all = (await db.execute(
        select(IOBTimeline.timestamp, IOBTimeline.iob_value)
        .where(IOBTimeline.user_id == user_id,
               IOBTimeline.timestamp >= period_from - timedelta(minutes=15),
               IOBTimeline.timestamp <= period_to + timedelta(minutes=15))
        .order_by(IOBTimeline.timestamp))).fetchall()
    _iob_ts = [r.timestamp for r in _iob_all]
    _iob_vals = [r.iob_value for r in _iob_all]
    # use_iob: existují IOB řádky v PŮVODNÍM okně [period_from, period_to]?
    use_iob = any(period_from <= _t <= period_to for _t in _iob_ts)

    def _nearest_iob(ts):
        # Nejblizsi IOB do +-15 min od ts (= puvodni order_by abs limit 1).
        if not _iob_ts:
            return None
        pos = _bisect.bisect_left(_iob_ts, ts)
        best_val = None
        best_d = None
        for k in (pos - 1, pos):
            if 0 <= k < len(_iob_ts):
                d = abs((_iob_ts[k] - ts).total_seconds())
                if d <= 900 and (best_d is None or d < best_d):
                    best_d = d
                    best_val = _iob_vals[k]
        return best_val

    # Build rapid doses set (for fallback when no IOB)
    rapid_set = {d.timestamp for d in rapid_doses}

    # PERF-FIX 2026-08-04: "bylo jidlo / rychly bolus v poslednich 2 h?" se
    # puvodne pocitalo `any(...)` pres CELY seznam jidel (resp. davek) pro KAZDE
    # nalacne cteni — na 90dennim reportu ~6,2 M + 4,3 M vyhodnoceni genexpr
    # (~5 s). Podminka `0 < (ts - mt).total_seconds() <= 7200` je presne
    # "existuje zaznam v intervalu [ts - 2 h, ts)" (horni mez vylucna, dolni
    # inkluzivni), coz nad SERAZENYM seznamem odpovi dvojice bisectu:
    # bisect_left(ts) > bisect_left(ts - 2h). Vysledek je bit-identicky.
    _fast_meals_sorted = sorted(meal_times)
    _fast_rapid_sorted = sorted(rapid_set)
    _fast_2h = timedelta(hours=2)

    def _within_last_2h(sorted_ts: list, ts) -> bool:
        if not sorted_ts:
            return False
        return (bisect.bisect_left(sorted_ts, ts)
                > bisect.bisect_left(sorted_ts, ts - _fast_2h))

    # Group fasting readings by calendar date; filter per-reading
    from collections import defaultdict
    day_vals: dict = defaultdict(list)
    for r in fasting_rows:
        ts = r.timestamp
        # Condition 1: no meal in last 2h
        meal_in_2h = _within_last_2h(_fast_meals_sorted, ts)
        if meal_in_2h:
            continue
        # Condition 2: low IOB (rapid bolus in last 2h as proxy when no iob_timeline)
        if use_iob:
            _iob_near = _nearest_iob(ts)
            if _iob_near is not None and _iob_near >= _fasting_iob_threshold:
                continue
        else:
            rapid_in_2h = _within_last_2h(_fast_rapid_sorted, ts)
            if rapid_in_2h:
                continue
        # AUDIT-FIX 2026-07 (kap. 1 timezone): denni klic dle PRAZSKEHO data
        date_key = to_local(ts).date()
        day_vals[date_key].append(r.value)

    # Aggregate: one value per day (median of that day's qualifying readings)
    daily_medians = []
    for date_key in sorted(day_vals.keys()):
        vals = day_vals[date_key]
        if vals:
            daily_medians.append(pystats.median(vals))

    n_days = len(daily_medians)
    if n_days < 3:
        return {**empty, "days_with_fasting_data": n_days}

    med = round(pystats.median(daily_medians), 1)
    avg = round(pystats.mean(daily_medians), 1)
    sd = pystats.stdev(daily_medians) if n_days >= 2 else 0
    cv = round(sd / avg * 100, 1) if avg > 0 else 0
    stability = "stable" if cv < 20 else "variable"
    return {"median_fasting_cgm": med, "avg_fasting_cgm": avg,
            "cv_fasting": cv, "days_with_fasting_data": n_days,
            "fasting_stability": stability,
            "iob_threshold_used": round(_fasting_iob_threshold, 2)}


#: C13 (audit 2026-09-23, vlna V3-A; export část): minimální pokrytí okna
#: jídla daty CGM (``MealResponse.cgm_coverage_pct``, %), aby jídlo vstoupilo
#: do SROVNÁNÍ / žebříčku jídel. Stejný práh 70 % jako „dostatek dat" historie
#: jídla (C03, ``meal_protocol_service.dostatek_dat_cgm``). ``NULL`` pokrytí =
#: neznámé ⇒ do srovnání ⛔ nejde (DK11). Výpočet samotného pokrytí (časem, ne
#: počtem bodů) opravuje V3-D v ``meal_auc_service``.
#: ⭐ V3-OPRAVY (26. 9. 2026, V3-REVIZE L4): ⛔ žádná vlastní kopie čísla —
#: JEDNA konstanta prahu v ``meal_auc_service`` (kontrakt V3-D). Jméno
#: zůstává kvůli čtenářům v tomhle modulu (import nahoře).


#: ⭐ B24.0 (a) (3. 10. 2026): zdroj ručního glukometru.
GLUKOMETR_ZDROJ = "manual"
#: ⭐ B24.1: okno vyhodnocení korekce (od dávky) — „do hypa" = epizoda B20.1
#: zasahující do [dávka + 30 min, dávka + 3 h]; konec = poslední měření v okně.
KOREKCE_OKNO_OD = timedelta(minutes=30)
KOREKCE_OKNO_DO = timedelta(hours=3)


def glukometr_pro_korekce_clause():
    """⭐ B24.0 (a) — **JEDINÁ povolená výjimka** z výběru ``*CGM_SENSOR_ONLY``
    v reportu (rozhodnutí majitele kolo 25, runbook B24.0 a).

    Nesmazané měření glukometrem (``source = 'manual'``) smí vstoupit do
    vyhodnocení korekcí jako platné měření: pacient si po korekci často změří
    prst a to je přesnější než CGM. ⛔ Do žádné jiné metriky (TIR, epizody,
    AGP, korelace…) glukometr nepatří — není kontinuální a zkreslil by váhy
    časem (B21.1). Strážní test
    ``test_report_vsechny_dotazy_na_glykemii_maji_filtr_2026_10_03`` hlídá,
    že každý jiný dotaz na glykémii v reportu má ``CGM_SENSOR_ONLY``.
    """
    return and_(GlucoseReading.source == GLUKOMETR_ZDROJ,
                GlucoseReading.is_deleted == False)  # noqa: E712


def vyhodnot_korekce_b241(korekce_ts: list, meal_times: list,
                          senzor_rows: list, glukometr_rows: list) -> dict:
    """⭐ B24.1 (3. 10. 2026, M-118): vyhodnocení korekcí nad JEDNÍM výběrem
    hodnot (B24.0 a). Čistá funkce (bez DB).

    * ``senzor_rows`` = řádky ``*CGM_SENSOR_ONLY`` (``.timestamp``, ``.value``),
      ``glukometr_rows`` = nesmazaný glukometr (jediná výjimka, viz
      :func:`glukometr_pro_korekce_clause`);
    * korekce, po které do 3 h následuje jídlo ⇒ vyřazená (M179, beze změny);
    * konec = POSLEDNÍ měření (senzor nebo glukometr) v [+30 min, +3 h];
      bez měření ⇒ nevyhodnocená (⛔ nepočítá se jako úspěch ani neúspěch);
    * „do hypa" = hypo epizoda podle B20.1 (``cgm_epizody.epizody_hypo`` nad
      řadou senzoru) zasahující do okna; ⛔ jedno čtení < 3,9 nestačí;
    * jinak úspěch při konci 3,9–10,0 (M185, beze změny).
    """
    from services import cgm_epizody

    epizody = cgm_epizody.epizody_hypo(senzor_rows) if senzor_rows else []
    mereni = sorted(
        [(r.timestamp, r.value) for r in list(senzor_rows) + list(glukometr_rows)
         if r.value is not None],
        key=lambda x: x[0])
    _ts = [m[0] for m in mereni]
    out = {"vyhodnocene": 0, "uspesne": 0, "vyrazene_jidlo": 0, "do_hypa": 0}
    for cts in korekce_ts:
        if any(0 <= (mt - cts).total_seconds() <= 10800 for mt in meal_times):
            out["vyrazene_jidlo"] += 1
            continue
        t_od = cts + KOREKCE_OKNO_OD
        t_do = cts + KOREKCE_OKNO_DO
        _w = mereni[bisect.bisect_left(_ts, t_od):bisect.bisect_right(_ts, t_do)]
        if not _w:
            continue
        out["vyhodnocene"] += 1
        konec = float(_w[-1][1])
        if any(ep["zacatek"] <= t_do and ep["konec"] >= t_od for ep in epizody):
            out["do_hypa"] += 1
        elif 3.9 <= konec <= 10.0:
            out["uspesne"] += 1
    return out


def _meal_coverage_ok() -> tuple:
    """C13: SQL podmínky „okno jídla má dost CGM dat pro srovnání"."""
    return (MealResponse.cgm_coverage_pct.isnot(None),
            MealResponse.cgm_coverage_pct >= MEAL_RANKING_MIN_COVERAGE_PCT)


async def _pocet_jidel_pod_pokrytim(db, user_id: int, od, do) -> int:
    """⭐ V3-1 (V3-B Předat 1, vlna V5-C): kolik čistých jídel s AUC v okně
    ``[od, do)`` (čas JÍDLA) NEVSTOUPILO do srovnání jídel, protože okno
    senzor nepokryl (``cgm_coverage_pct`` < prahu nebo NULL = neznámé).
    DK11: nic nezmizí potichu — renderer to napíše číslem."""
    r = await db.execute(
        select(func.count(MealResponse.id))
        .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
        .where(MealResponse.user_id == user_id,
               MealResponse.is_clean == True,  # noqa: E712
               MealResponse.auc_value.isnot(None),
               or_(MealResponse.cgm_coverage_pct.is_(None),
                   MealResponse.cgm_coverage_pct < MEAL_RANKING_MIN_COVERAGE_PCT),
               MealEvent.timestamp >= od,
               MealEvent.timestamp < do,
               MealEvent.deleted_at.is_(None)))
    return int(r.scalar() or 0)


async def _calc_meal_aggregates(user_id: int, db, reference_dt,
                                tir_high: float = 10.0) -> list:
    """M175/M223: Aggregate meal CGM responses per meal_name over last 90 days.
    Returns top 10 meals (occurrence_count >= 2) sorted by avg_auc desc.
    M223: adds success_rate_pct — % occurrences where peak_value <= tir_high (ADA 2024).
    """
    window_90 = reference_dt - timedelta(days=90)
    # Fetch all clean MealResponses with auc in 90d window
    # L-01 (AUDIT-CODEX 2026-07): 90d okno podle času ZDROJOVÉHO jídla
    # (MealEvent.timestamp), NE MealResponse.calculated_at — full historical
    # recalc přepíše calculated_at=now() i letitým jídlům, takže filtr na
    # calculated_at by do "posledních 90 dní" vtáhl celou historii.
    mr_r = await db.execute(
        select(MealResponse, MealEvent)
        .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
        .where(MealResponse.user_id == user_id,
               MealResponse.is_clean == True,  # noqa: E712
               MealResponse.auc_value.isnot(None),
               # ⭐ C13 (V3-A 2026-09): do srovnání jídel jen okna s dost daty.
               *_meal_coverage_ok(),
               MealEvent.timestamp >= window_90,
               MealEvent.timestamp < reference_dt,
               MealEvent.deleted_at.is_(None))
        .order_by(MealEvent.timestamp.asc()))
    rows = mr_r.fetchall()
    # M262c: Group by meal_id (preferred) with fallback to meal_name_snapshot
    # Key = (meal_id, display_name). meal_id may be None for old events.
    groups: dict[tuple, list] = {}
    for mr, me in rows:
        name = me.meal_name_snapshot or "Neuvedeno"
        # Prefer meal_id grouping; fallback to name for events without meal_id
        key = (me.meal_id, name) if me.meal_id else (None, name)
        groups.setdefault(key, []).append({
            "auc": mr.auc_value,
            "peak": mr.peak_value,
            "bolus_timing": mr.bolus_timing_min,
            "ts": me.timestamp,
        })
    # Fetch bolus data per meal_event for MIDI (avg bolus over 90d window)
    # Re-use existing bolus query approach: fetch separately per meal group
    result = []
    for (meal_id_key, name), items in groups.items():
        if len(items) < 2:
            continue
        aucs = [i["auc"] for i in items]
        peaks = [i["peak"] for i in items if i["peak"] is not None]
        avg_auc = round(pystats.mean(aucs), 1)
        median_auc = round(pystats.median(aucs), 1)
        avg_peak = round(pystats.mean(peaks), 1) if peaks else None
        last_seen = max(i["ts"] for i in items).strftime("%d.%m.%Y")
        # Trend: compare first-third avg_auc vs last-third avg_auc
        n = len(items)
        trend = "stable"
        if n >= 3:
            third = max(1, n // 3)
            first_avg = pystats.mean(aucs[:third])
            last_avg = pystats.mean(aucs[-third:])
            diff_pct = (last_avg - first_avg) / max(first_avg, 1) * 100
            if diff_pct <= -10:
                trend = "improving"
            elif diff_pct >= 10:
                trend = "worsening"
        # M223: success rate — % occurrences where peak_value <= tir_high (ADA 2024)
        _success_peaks = [i["peak"] for i in items if i["peak"] is not None]
        _success_count = sum(1 for p in _success_peaks if p <= tir_high)
        _success_total = len(_success_peaks)
        _success_rate = round(_success_count / _success_total * 100, 1) if _success_total > 0 else None
        # M229: TAR rate — % occurrences where peak_value > tir_high (complement of success rate)
        # tar_total == success_total (same subset: occurrences with peak data)
        _tar_count = sum(1 for p in _success_peaks if p > tir_high)
        _tar_total = _success_total
        _tar_rate = round(_tar_count / _tar_total * 100, 1) if _tar_total > 0 else None
        result.append({
            "meal_name": name,
            "meal_id": meal_id_key,  # M262c: meal_id for bolus calculator linking
            "occurrence_count": n,
            "avg_auc": avg_auc,
            "median_auc": median_auc,
            "avg_peak": avg_peak,
            "last_seen": last_seen,
            "trend": trend,
            "success_rate_pct": _success_rate,
            "success_count": _success_count,
            "success_total": _success_total,
            "tar_rate_pct": _tar_rate,      # M229
            "tar_count": _tar_count,         # M229
            "tar_total": _tar_total,         # M229
        })
    result.sort(key=lambda x: x["avg_auc"], reverse=True)
    top10 = result[:10]
    # M229: TAR contribution — % of total TAR meal occurrences attributed to each food
    _total_tar_count = sum(r["tar_count"] for r in top10)
    for r in top10:
        r["tar_contribution_pct"] = (
            round(r["tar_count"] / _total_tar_count * 100, 1)
            if _total_tar_count > 0 else 0.0
        )
    return top10


def _calc_ppg_stats(meal_responses: list) -> dict:
    """M173: Postprandial glycemia summary from clean MealResponse records."""
    clean = [mr for mr in meal_responses if mr.is_clean and mr.peak_value is not None]
    if not clean:
        return {"avg_peak_cgm": 0.0, "pct_meals_in_range_2h": 0.0,
                "avg_time_to_peak_min": 0.0, "meal_count_analyzed": 0,
                "pct_meals_above_10": 0.0}
    peaks = [mr.peak_value for mr in clean]
    avg_peak = round(sum(peaks) / len(peaks), 1)
    in_range = sum(1 for p in peaks if p < 10.0)
    above_10 = sum(1 for p in peaks if p >= 10.0)
    peak_times = [mr.peak_time_min for mr in clean if mr.peak_time_min is not None]
    avg_time = round(sum(peak_times) / len(peak_times), 0) if peak_times else 0.0
    n = len(clean)
    return {
        "avg_peak_cgm": avg_peak,
        "pct_meals_in_range_2h": round(in_range / n * 100, 1),
        "avg_time_to_peak_min": avg_time,
        "meal_count_analyzed": n,
        "pct_meals_above_10": round(above_10 / n * 100, 1),
    }


def _calc_block_stats(cgm_rows, hour_start: int, hour_end: int,
                      tir_low: float = 3.9, tir_high: float = 10.0,
                      vahy: list | None = None) -> dict:
    """M158: Calculate TIR/TBR/TAR for a time-of-day block (e.g. night 22-6, day 6-22).
    M217: tir_low/tir_high from patient profile (defaults ADA 2024: 3.9/10.0).
    TBR1/TBR2 remain fixed clinical thresholds (3.9/3.0 — not user-configurable).

    ⭐ B21.1 (2. 10. 2026): procenta a průměr vážené ČASEM. ``vahy`` = váhy
    celého období (``gs.vahy_casem`` nad ``cgm_rows``, stejné jako headline);
    ``None`` ⇒ spočítají se tady z ``cgm_rows``.
    """
    if vahy is None:
        vahy = gs.vahy_casem([r.timestamp for r in cgm_rows])
    # AUDIT-FIX 2026-07 (kap. 1 timezone): bloky noc/den z PRAZSKE hodiny, ne UTC
    _blk_hours = [to_local(r.timestamp).hour for r in cgm_rows]
    if hour_start < hour_end:
        _sel = [hour_start <= h < hour_end for h in _blk_hours]
    else:  # wraps midnight (e.g. 22-6)
        _sel = [h >= hour_start or h < hour_end for h in _blk_hours]
    block_vals = [r.value for r, ok in zip(cgm_rows, _sel) if ok]
    block_w = [w for w, ok in zip(vahy, _sel) if ok]
    bn = len(block_vals)
    if bn == 0:
        return {"tir_percent": 0, "tbr1_percent": 0, "tbr2_percent": 0, "tar1_percent": 0,
                "below_target_percent": 0, "avg_cgm": 0, "reading_count": 0}
    # REFACTOR 2026-06 (repoint glucose_stats): pásma přepojena na gs.
    # gs.glucose_band_percentages(block_vals, tir_low, tir_high) dává IDENTICKÉ
    # nerovnosti: tir tir_low<=v<=tir_high, tbr1 v<3.9, tbr2 v<3.0, tar1 v>tir_high.
    _b = gs.glucose_band_percentages(block_vals, tir_low=tir_low, tir_high=tir_high,
                                     vahy=block_w)  # B21.1
    _b_avg, _b_sd, _b_cv = gs.mean_sd_cv(block_vals, vahy=block_w)  # B21.1
    return {
        "tir_percent": round(_b["tir"], 1),
        "tbr1_percent": round(_b["tbr1"], 1),
        "tbr2_percent": round(_b["tbr2"], 1),
        "tar1_percent": round(_b["tar1"], 1),
        # ⭐ 2026-08-27: pod cílem pacienta (rozklad na 100 % s tir + tar1).
        # ⛔ NENÍ to TBR — TBR má fixní práh 3,9 (viz `tbr1_percent`).
        "below_target_percent": round(_b["below_target"], 1),
        "avg_cgm": round(_b_avg, 2),  # B21.1: vážený průměr
        "reading_count": bn,
    }


# ── M297: Data source transparency ──────────────────────────────
def _cgm_source_label(source: str | None) -> str:
    """Lidsky nazev CGM zdroje (SSOT — pouziva souhrn i vypis segmentu)."""
    _src = source or "libre"
    if _src.startswith("dexcom"):
        return "Dexcom"
    if _src.startswith("libre"):
        return "FreeStyle Libre 2+"
    if _src.startswith("syai"):
        # SYAI-1 (27. 10. 2026): `syai_app` (hodnota) i `syai` (ID z registru)
        # -> lekar v reportu ⛔ syrovy klic.
        return "Syai Tag"
    return _src


def _cgm_segments_payload(segments: list | None,
                          period_from: datetime | None,
                          period_to: datetime | None) -> list:
    """GB-CGM-PRIMARY: segmenty vlastnictvi CGM do dat reportu (zobrazitelne).

    Interne jsou hranice half-open [start, end) a krajni segmenty NEOMEZENE
    (viz _CgmSegment). Pro zobrazeni je orezavame na reportove okno a `to`
    uvadime jako POSLEDNI DEN VCETNE (lekar cte "od–do" inkluzivne).
    """
    if not segments or period_from is None or period_to is None:
        return []
    try:
        _tz = _report_tz()
        _win_start = period_from.astimezone(_tz)
        _win_end = period_to.astimezone(_tz)
        out = []
        for seg in segments:
            _s = _win_start if seg.start is None else max(seg.start.astimezone(_tz), _win_start)
            _e = _win_end if seg.end is None else min(seg.end.astimezone(_tz), _win_end)
            if _e <= _s:
                continue  # segment lezi mimo reportove okno → nezobrazovat
            _first_day = _s.date()
            # _e je EXKLUZIVNI hranice (lokalni pulnoc) → posledni den je _e - 1s.
            _last_day = (_e - timedelta(seconds=1)).date()
            # GB-CGM-COVERAGE: + kadence useku. Report tim rika nejen ZE KTEREHO
            # zdroje data jsou, ale i JAK HUSTA jsou — a zaroven je to jmenovatel
            # pokryti pro ten usek (1440/den = 1 min, 288/den = 5 min, ...).
            _epd = getattr(seg, "expected_per_day", None)
            out.append({
                "source": seg.source,
                "source_label": _cgm_source_label(seg.source),
                "from": _first_day.isoformat(),
                "to": _last_day.isoformat(),
                "days": (_last_day - _first_day).days + 1,
                "points": seg.points,
                "expected_per_day": _epd,
                "cadence_minutes": (round(1440.0 / _epd, 1) if _epd else None),
            })
        return out
    except Exception:
        # Transparentnost NESMI shodit report — radeji prazdny vypis.
        logger.exception("cgm_segments: sestaveni prehledu segmentu selhalo")
        return []


def _r19_uzavrene_dny_z_daily(daily, today_date, vychozi: int) -> int:
    """⭐ R-1.9 (7. 10. 2026, N-2 / DO-2): kolik položek ``daily`` (``{"date":
    "YYYY-MM-DD", …}``) má datum < ``today_date`` = jen UZAVŘENÉ dny období.

    Jen pro ZOBRAZENÝ počet (řádky „Zdroje dat"). Chybějící / nečitelný seznam
    ⇒ ``vychozi`` (dosavadní číslo — nic nezmizí potichu, DK11). Výsledek
    nikdy není větší než ``vychozi``. Čistá funkce (test bez DB).
    """
    if not isinstance(daily, list):
        return int(vychozi or 0)
    n = 0
    for polozka in daily:
        try:
            if date.fromisoformat(str(polozka.get("date"))[:10]) < today_date:
                n += 1
        except (AttributeError, TypeError, ValueError):
            return int(vychozi or 0)
    return min(n, int(vychozi or 0))


async def _r19_uzavrene_dny_zdroju(db, user_id: int, period_from: datetime,
                                   period_to: datetime, overview: dict | None,
                                   tz_name: str) -> None:
    """⭐ R-1.9 (7. 10. 2026, N-2 / DO-2): ZOBRAZENÉ „N dní s daty" u wearables
    jen za UZAVŘENÉ dny období.

    Proč tady a ne v registru: registr (``_local_dates``) bere horní mez
    LOKÁLNÍ datum ``period_to`` = DNEŠEK včetně ⇒ „prsten Oura (15 dní s daty)"
    ve 14denní zprávě. Tentýž počet ale v registru určuje STAV zdroje
    (``classify_presence`` → used / connected_no_data / not_used), a ten čte
    Wellness, faktor kompletnosti i řádky tabulky = vstup analýzy ⇒ ⛔ neměnit.
    Proto jen ADITIVNĚ: každý (nevynechaný) zdroj dostane ``days_closed_r19``
    a věta ``summary`` se složí znovu tímtéž ``summary_sentence`` s uzavřenými
    dny. ``days`` a ``state`` zůstávají beze změny.

    Uzavřené dny = tatáž funkce registru ``count_data_days`` s horní mezí
    ``period_to − 1 µs``: lokální datum = včerejšek (tabulky s ``date``) a
    ``timestamp < period_to − 1 µs`` (tabulky s časem) — ⛔ žádné vlastní
    pravidlo, co je „den s daty". Vynechaný zdroj (``excluded_by_patient``)
    si nechá dosavadní ``days`` (jeho tabulky jsou teď skryté ⇒ 0).
    FAIL-SAFE: chyba u zdroje ⇒ dosavadní ``days`` + log; nikdy nezvětší.
    """
    if not overview or not overview.get("sources"):
        return
    from services import wearable_source_registry as _wsr_r19
    _do_r19 = period_to - timedelta(microseconds=1)
    _zobrazene = []
    for _s in overview["sources"]:
        _dny = int(_s.get("days", 0) or 0)
        _spec = _wsr_r19.spec_for(_s.get("key"))
        if _spec is not None and not _s.get("excluded_by_patient"):
            try:
                _dny = min(_dny, int(await _spec.count_data_days(
                    db, user_id, period_from, _do_r19, tz_name) or 0))
            except Exception:  # noqa: BLE001 — popisný údaj, report nesmí spadnout
                logger.exception("r19_dny_zdroju: počet dnů %s selhal — beru dosavadní",
                                 _s.get("key"))
                try:
                    await db.rollback()
                except Exception:
                    logger.exception("r19_dny_zdroju: rollback po chybě selhal")
        _s["days_closed_r19"] = _dny
        _zobrazene.append({**_s, "days": _dny})
    overview["summary"] = _wsr_r19.summary_sentence(_zobrazene)


def _build_data_sources_used(
    *,
    has_garmin: bool,
    oura_avail: bool,
    oura_days: int,
    hr_days: int,
    stress_days: int,
    steps_days: int,
    sleep_nights: int,
    bp_count: int,
    has_insulin: bool,
    cgm_pct: float,
    meal_cnt: int,
    period_days: int,
    cgm_source: str | None = None,
    cgm_segments: list | None = None,
    period_from: datetime | None = None,
    period_to: datetime | None = None,
    sleep_source: str = "health_connect",
    steps_source: str | None = None,
    wearable_overview: dict | None = None,
) -> dict:
    """Build a dict describing which data source is used for each metric.

    ⭐ PROVENIENCE (2026-08-27): ``sleep_source`` a ``steps_source`` přicházejí
    ze společného resolveru (``services/wearable_source_priority``) — tabulka
    „Zdroje dat" tedy říká, kdo REÁLNĚ vyhrál, ne kdo je zadrátovaný.
    ⚠️ Zbytek řádků (tep / stres / body battery) má zdroj jediný, takže je
    dál konstantní; jakmile jich bude víc, musí i ony jít přes resolver.

    ⭐ TŘI STAVY (2026-09-09, rozbor B-12/B-13): u řádků z wearables je
    ``available`` ∈ {True, False, None}:
      * True  — data jsou,
      * False — ⛔ pacient zdroj MÁ (připojený), ale pro tenhle řádek nic
                nepřišlo → šablona smí říct „data chybí",
      * None  — ⚪ pacient ŽÁDNÝ zdroj téhle metriky nepoužívá → šablona řádek
                VYNECHÁ (dřív svítil červeně „Není k dispozici").
    Které zdroje metriku dodávají, se bere z registru priorit
    (``wearable_source_priority.default_priority``), ⛔ ne z natvrdo zapsaného
    seznamu tady. Bez ``wearable_overview`` (None) zůstává staré dvoustavové
    chování (zpětná kompatibilita pro volající bez přehledu).
    """
    from services import wearable_source_priority as _wsp
    from services import wearable_source_registry as _wsr

    def _entry(source: str, label: str, days: int, avail: bool | None, *, unit: str = "d") -> dict:
        return {"source": source, "source_label": label, "days": days, "available": avail, "unit": unit}

    def _wear_avail(days: int, metric: str) -> bool | None:
        """Třístavová dostupnost řádku podle zdrojů metriky v registru priorit."""
        return _wsr.row_availability(days, _wsp.default_priority(metric), wearable_overview)

    _wear_label = dict(_wsp.SOURCE_LABELS)
    # Zpětná kompatibilita: dřív se sem posílaly názvy TABULEK
    # ("garmin_realtime_readings" / "health_connect_daily").
    # „none" = resolver nic nenašel (žádná data) → zůstává výchozí zdroj,
    # ať v tabulce nesvítí neexistující jméno.
    _steps_raw = steps_source if steps_source not in (None, "", "none") else "garmin"
    _steps_src = {"garmin_realtime_readings": "garmin",
                  "health_connect_daily": "health_connect"}.get(
        _steps_raw, _steps_raw)
    _steps_label = _wear_label.get(_steps_src, "Garmin CIQ")

    # M330: sleep je slouceny per-noc (Oura → Garmin → HC). Label = primarni
    # (nejcastejsi) zdroj + " / sloučeno" pokud prispel i jiny zdroj nez primarni.
    _sleep_label = _wear_label.get(sleep_source, "Health Connect") + " / sloučeno"

    _cgm_source = cgm_source or "libre"
    _cgm_label = _cgm_source_label(_cgm_source)

    # GB-CGM-PRIMARY (2026-07-31) — TRANSPARENTNOST: report dosud NIKDE neuvadel,
    # ze ktereho CGM zdroje data pochazi (a po prechodu Libre→Dexcom uz data
    # pochazi z VICE zdroju v ruznych usecich). Zpetna kompatibilita je zamerna:
    # klice source/source_label/days/available/unit zustavaji, pri JEDINEM zdroji
    # je cely blok BYTE-IDENTICKY s puvodnim. Nove klice se pridavaji jen navic.
    _cgm_seg_out = _cgm_segments_payload(cgm_segments, period_from, period_to)
    cgm_days = round(period_days * cgm_pct / 100) if period_days > 0 else 0
    _cgm_entry = _entry(_cgm_source, _cgm_label, cgm_days, cgm_pct > 0)
    if len(_cgm_seg_out) > 1:
        # Vice useku → v souhrnne tabulce "Zdroje dat v tomto reportu" se ukaze
        # cely retezec prechodu (napr. "FreeStyle Libre 2+ → Dexcom"), aby lekar
        # videl, ze report michá dva senzory a kdy se prepnulo.
        _chain = []
        for _s in _cgm_seg_out:
            if not _chain or _chain[-1] != _s["source_label"]:
                _chain.append(_s["source_label"])
        _cgm_entry["source_label"] = " → ".join(_chain)
    _cgm_entry["multi_source"] = len(_cgm_seg_out) > 1
    _cgm_entry["segments"] = _cgm_seg_out
    return {
        "cgm": _cgm_entry,
        "insulin": _entry("novopen", "NovoPen 6 NFC", period_days if has_insulin else 0, has_insulin),
        "meals": _entry("manual", "Manuální zadání", meal_cnt, meal_cnt > 0, unit="x"),
        # ── řádky z wearables: třístavové `available` (viz docstring) ──────
        "sleep": _entry(sleep_source, _sleep_label, sleep_nights,
                        _wear_avail(sleep_nights, "sleep_duration"), unit="noci"),
        # Tep: řádek počítá dny z HC tepu (health_connect_hr_readings) — zdroj
        # je tedy HC; „nepoužívá" = HC nepoužívá (⚠️ Garmin posílá tep jinam,
        # ten tenhle řádek nikdy nepopisoval).
        "heart_rate": _entry("health_connect", "Health Connect", hr_days,
                             _wsr.row_availability(hr_days, ("health_connect",), wearable_overview)),
        "stress": _entry("garmin", "Garmin", stress_days, _wear_avail(stress_days, "stress")),
        "body_battery": _entry("garmin", "Garmin", stress_days,
                               _wear_avail(stress_days if has_garmin else 0, "body_battery_high")),
        "steps": _entry(_steps_src, _steps_label, steps_days, _wear_avail(steps_days, "steps")),
        "oura_hrv": _entry("oura", "Oura Ring", oura_days,
                           _wear_avail(oura_days if oura_avail else 0, "hrv")),
        # Teplota nemá metriku v registru priorit (jen Oura ji měří) → zdroj přímo.
        "oura_temperature": _entry("oura", "Oura Ring", oura_days,
                                   _wsr.row_availability(oura_days if oura_avail else 0, ("oura",), wearable_overview)),
        "oura_spo2": _entry("oura", "Oura Ring", oura_days,
                            _wsr.row_availability(oura_days if oura_avail else 0, ("oura",), wearable_overview)),
        "blood_pressure": _entry("manual", "Manuální měření", bp_count, bp_count > 0, unit="x"),
    }
# ── /M297 ────────────────────────────────────────────────────────


@router.get("/report-data", response_model=ReportDataResponse,
            summary="Complete data for PDF report (M150)")
async def get_report_data(
    request: Request,
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Returns all metrics needed for PDF report generation in Flutter.

    L-05 (AUDIT-CODEX-3 2026-07): tenky wrapper — kompletni vypocet zije ve
    sdilenem jadru build_report_data (drive zde ~1800 radku, ktere melo
    get_report_data_internal zduplikovane a obe kopie se rozjizdely).
    Chovani endpointu beze zmeny: zadny snapshot, zadny trend blok,
    kooperativni cancellation pres request.is_disconnected().

    2026-08-04: vysledek jde pres sdilenou cache jadra (viz
    ``build_report_data_cached``) — stejny nahled se uz nepocita dvakrat a
    nasledne otevreni odkazu na HTML report si tuhle praci prevezme.
    """
    return await build_report_data_cached(
        current_user, days, db, request=request)


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ EXPORT PRO LÉKAŘE: vědomé vynechání zdroje z JEDNOHO reportu (2026-09-09)
# ═══════════════════════════════════════════════════════════════════════════
# Majitel: „můžeme před exportem dát uživateli volbu a upozornění?" Mobil
# (APK 1.2.0+4) se před generováním zeptá na zdroje s ``intent`` dont_use /
# pause, které v období PŘESTO mají data, a při „Vynechat" pošle
# ``{"exclude_sources": [...]}`` do ``POST /export/generate``.
#
# ⭐ JEDNO MÍSTO, KDE SE VYNECHÁNÍ DĚJE — a proč zrovna takhle
# ----------------------------------------------------------------
# Jádro reportu má ~2 000 řádků a data z hodinek/prstenu do něj tečou
# desítkami vlastních dotazů (stres × CGM, Body Battery, kroky, spánek,
# wellness, dechová frekvence, aktivity…). ⛔ Přidávat ke každému z nich
# podmínku „pokud není vynechán" = sahat do klinických výpočtů (zakázáno)
# a stejně na některý zapomenout. Místo toho:
#
#   1. ``_hide_wearable_sources``: po dobu JEDNOHO buildu se na session
#      pověsí ORM háček (``do_orm_execute`` + ``with_loader_criteria``),
#      který KAŽDÝ SELECT nad tabulkami měření vynechaného zdroje
#      (``WearableSourceSpec.data_models``) doplní o ``WHERE false``. Každý
#      výpočet tak dostane přesně to, co by dostal u pacienta, který zdroj
#      nemá — ⛔ žádný vzorec se nemění, mění se jen vstup. Tokeny a
#      párování (``device_tokens``, ``oura_tokens``) se NEskrývají: fakt
#      „připojeno" má lékařka vidět dál.
#   2. ``build_report_overview(..., excluded=...)``: přehled zdrojů dostane
#      vynechaný zdroj jako ⚪ ``not_used`` + ``excluded_by_patient`` + počet
#      dnů dat (spočítaný PŘED skrytím). Z tohoto JEDNOHO objektu pak plyne
#      Wellness (``oura_state``), kvalita dat, řádky tabulky „Zdroje dat",
#      faktor kompletnosti i texty „Noste…" — přesně jako u pacienta bez
#      toho zdroje. ⛔ Žádný čtenář nemá vlastní pravidlo.
#   3. 🔴 Vynechání se ⛔ NEZAMLČÍ: ``summary`` přehledu končí větou
#      „Na přání pacienta byl z této zprávy vynechán zdroj: Hodinky Garmin
#      (12 dní s daty v období)." (``wearable_source_registry.excluded_note``)
#      a šablona ji vypisuje v sekci „Zdroje dat v tomto reportu".
#
# ⚠️ SERVER VOLBU NEUKLÁDÁ JAKO PREFERENCI. Trvalá volba je ``intent`` v
# ``user_data_sources`` a ⛔ nesmí vzniknout druhá pravda. Volba žije jen na
# tokenu jednoho reportu (``report_tokens.excluded_sources``) — protože
# report se staví až při otevření odkazu, ne při ``generate``.
#
# 🔴 PODMÍNKA BEZPEČNÉHO NASAZENÍ: bez těla / s prázdným seznamem je cesta
# byte-identická s dnešní (contextvar prázdný → háček se nepověsí, přehled
# dostane ``excluded=None``). Starší APK tělo neposílá ⇒ nic se mu nemění.
#
# ⛔ Nic z toho NIKDY nevstupuje do IOB, bolusu, COB ani alarmů glykémie —
# skrývají se jen tabulky wearables z registru, CGM/inzulin se nedotýká.

#: ``{key: dny s daty v období}`` zdrojů vynechaných z AKTUÁLNÍHO buildu
#: reportu. Prázdný dict = nic (default = dnešní chování). Nastavuje jen
#: ``build_report_data`` (wrapper) a po buildu ho zase vrací.
_excluded_wearables_var: contextvars.ContextVar = contextvars.ContextVar(
    "report_excluded_wearables", default={}
)


def _normalize_excluded_sources(raw) -> tuple[str, ...]:
    """Klíče z registru, bez duplicit, ve stabilním pořadí registru.

    Neznámé/neřetězcové položky se tu tiše vypouštějí — ⭐ validace s 422
    patří ROUTERU (``generate_report``); tady je to fail-safe pro volání z
    tokenu, aby nikdy nevznikl 500 při renderu reportu.
    """
    from services import wearable_source_registry as _wsr_n
    if not raw:
        return ()
    wanted = {k for k in raw if _wsr_n.is_valid_source_key(k)}
    return tuple(k for k in _wsr_n.source_keys() if k in wanted)


async def _export_period_bounds(db: AsyncSession, user_id: int, days: int):
    """Hranice reportového okna PŘESNĚ jako v jádru (``_build_report_data_core``).

    Vrací ``(tz, today_local, period_from, period_to)``. ⚠️ Zrcadlí řádky
    jádra (profil → ``safe_zoneinfo`` → dnešní lokální půlnoc → DST-safe
    ``prague_period_start``); jádro se ZÁMĚRNĚ nerefaktoruje (klinický
    dokument), proto tahle kopie — test
    ``test_pripravny_dotaz_pocita_stejne_okno_jako_report`` hlídá, že obě
    cesty dají totéž ``period_from`` / ``period_to``.
    """
    from models.user_profile import UserProfile as _UPB
    _prof = (await db.execute(
        select(_UPB).where(_UPB.user_id == user_id))).scalar_one_or_none()
    tz = safe_zoneinfo(_prof.timezone if _prof else None)
    today_local = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    period_to = today_local.astimezone(timezone.utc)
    period_from = prague_period_start(today_local, days)
    return tz, today_local, period_from, period_to


async def _count_excluded_days(db: AsyncSession, user_id: int, keys, period_from,
                               period_to, tz_name: str) -> dict[str, int]:
    """Kolik dnů dat má každý vynechaný zdroj v období — pro větu ve zprávě.

    Musí běžet PŘED ``_hide_wearable_sources`` (potom by vyšla nula).
    FAIL-SAFE per zdroj: chyba → 0 + log; zdroj se i tak vynechá (věta pak
    říká „0 dní", což je horší než přesné číslo, ale lepší než zamlčení).
    """
    from services import wearable_source_registry as _wsr_c
    out: dict[str, int] = {}
    for key in keys:
        spec = _wsr_c.spec_for(key)
        if spec is None:
            continue
        try:
            out[key] = int(await spec.count_data_days(
                db, user_id, period_from, period_to, tz_name) or 0)
        except Exception:  # noqa: BLE001 — popisná vrstva, report nesmí spadnout
            logger.exception("export_exclude: počet dnů %s selhal — beru 0", key)
            out[key] = 0
            try:
                await db.rollback()
            except Exception:
                logger.exception("export_exclude: rollback po chybě selhal")
    return out


class _hide_wearable_sources:
    """Async context manager: po dobu bloku každý ORM SELECT nad tabulkami
    měření daných zdrojů vrací 0 řádků (``with_loader_criteria`` → ``false``).

    Pověšeno na KONKRÉTNÍ session (``db.sync_session``), ⛔ ne globálně —
    jiné požadavky ani jiné uživatele to nemůže ovlivnit. Falešné DB v testech
    (bez ``sync_session``) → nic se nepověsí a jen se zaloguje. Ověřeno na
    tvarech dotazů z jádra: ``count``, ``count(distinct(date(...)))``,
    ``max``, výběr sloupců i celé entity, aliasy (``include_aliases``).
    ⛔ Skrývají se JEN modely z ``WearableSourceSpec.data_models`` — CGM,
    inzulin, jídla ani tokeny se nikdy nedotknou.
    """

    def __init__(self, db: AsyncSession, keys) -> None:
        from services import wearable_source_registry as _wsr_h
        self._session = getattr(db, "sync_session", None)
        self._models = _wsr_h.data_models_for(keys)
        self._handler = None

    async def __aenter__(self):
        if not self._models or self._session is None:
            if self._models:
                logger.warning("export_exclude: session bez sync_session — "
                               "vynechání zdrojů se NEDÁ vynutit na úrovni dotazů")
            return self
        models = self._models

        def _handler(orm_execute_state):
            if not orm_execute_state.is_select:
                return
            for model in models:
                orm_execute_state.statement = orm_execute_state.statement.options(
                    with_loader_criteria(model, lambda cls: sa_false(),
                                         include_aliases=True))

        sa_event.listen(self._session, "do_orm_execute", _handler)
        self._handler = _handler
        return self

    async def __aexit__(self, *_exc):
        if self._handler is not None:
            sa_event.remove(self._session, "do_orm_execute", self._handler)
            self._handler = None
        return False


async def build_report_data(
    user, days: int, db: AsyncSession, *,
    request: Request | None = None,
    save_snapshot: bool = False,
    include_trend: bool = False,
    locale: str | None = None,
    excluded_sources=None,
) -> ReportDataResponse:
    """Veřejný vstup do jádra reportu (viz ``_build_report_data_core``).

    ⭐ 2026-09-09: tenký obal, který řeší JEN vědomé vynechání wearable
    zdrojů z tohoto jednoho buildu (blok komentáře výš). Bez
    ``excluded_sources`` (None / prázdný / samé neznámé klíče) volá jádro
    přímo a výsledek je BYTE-IDENTICKÝ s dosavadním — to je podmínka
    bezpečného nasazení (starší APK tělo neposílá).

    S vynecháním: (1) spočítá dny dat vynechaných zdrojů PŘED skrytím,
    (2) nastaví ``_excluded_wearables_var`` (jádro ho předá do přehledu
    zdrojů), (3) pověsí na session háček, který tabulky měření těch zdrojů
    skryje, (4) pustí NEZMĚNĚNÉ jádro, (5) vždy uklidí (i při výjimce).
    """
    excluded = _normalize_excluded_sources(excluded_sources)
    if not excluded:
        return await _build_report_data_core(
            user, days, db, request=request, save_snapshot=save_snapshot,
            include_trend=include_trend, locale=locale)

    _tz_x, _today_x, _from_x, _to_x = await _export_period_bounds(db, user.id, days)
    excluded_days = await _count_excluded_days(
        db, user.id, excluded, _from_x, _to_x, _tz_x.key)
    _tok = _excluded_wearables_var.set(excluded_days)
    try:
        async with _hide_wearable_sources(db, excluded):
            return await _build_report_data_core(
                user, days, db, request=request, save_snapshot=save_snapshot,
                include_trend=include_trend, locale=locale)
    finally:
        _excluded_wearables_var.reset(_tok)


def _jmeno_pacienta_reportu(profil, email) -> str:
    """N6 (run5, 31. 10. 2026): jméno v hlavičce reportu.

    1. ``first_name`` + ``last_name`` z profilu (oříznuté, diakritika beze
       změny; stačí jedno z nich);
    2. jinak dosavadní chování — část e-mailu před ``@`` (tečky ⇒ mezery,
       ``.title()``);
    3. bez e-mailu ⇒ „Pacient" (výchozí hodnota pole ``patient_name``).
    ⛔ Nic se nevymýšlí ani neskládá jinak; HTML escapuje šablona."""
    casti = [
        str(getattr(profil, pole, None) or "").strip()
        for pole in ("first_name", "last_name")
    ] if profil is not None else []
    jmeno = " ".join(c for c in casti if c)
    if jmeno:
        return jmeno
    lokalni = str(email or "").split("@")[0].strip()
    if lokalni:
        return lokalni.replace(".", " ").title()
    return "Pacient"


async def _build_report_data_core(
    user, days: int, db: AsyncSession, *,
    request: Request | None = None,
    save_snapshot: bool = False,
    include_trend: bool = False,
    locale: str | None = None,
) -> ReportDataResponse:
    """L-05 (AUDIT-CODEX-3 2026-07): JEDNO sdilene jadro vypoctu report dat.

    2026-09-09: přejmenováno z ``build_report_data`` (to je teď tenký obal
    pro vynechání zdrojů, viz výš). Tělo je BEZE ZMĚNY až na jeden řádek:
    ``build_report_overview(..., excluded=_excluded_wearables_var.get())``.

    Drive existovaly DVA ~1500radkove near-duplicate buildery (API endpoint
    get_report_data + get_report_data_internal pro verejny HTML report),
    udrzovane kopirovanim — a rozjizdely se (sensor_active_percent fallback,
    30denni heatmap okno, chybejici sekce...). Toto jadro je KANONICKA verze
    vypoctu (== puvodni API builder; cisla API endpointu se refaktorem
    NEZMENILA) a oba buildery na nej jen deleguji → HTML report i aplikace
    dostavaji STEJNE DTO a STEJNA cisla.

    Parametry:
    - user: objekt s atributy .id a .email (User ORM instance / auth
      dependency). Jadro autentizaci NERESI — to je vec volajicich.
    - request: FastAPI Request pro kooperativni cancellation (API endpoint).
      None (interni/HTML cesta) = zadne is_disconnected kontroly.
    - save_snapshot: True = M320 denni snapshot metrik (UPSERT + commit).
      EXPLICITNI side-effect. 2026-08-04: produkcni cesty uz oba priznaky
      nechavaji na False (jadro je sdilene a cachovane — viz
      ``build_report_data_cached``) a snapshot i trend resi az
      ``get_report_data_internal``. Parametry zustavaji funkcni kvuli testum
      parity a pripadnym primym volanim.
    - include_trend: True = navic advanced["trend"] (M150q, 12mesicni
      historie) a advanced["prev_period_diff"] (M204). Dokumentovana vyjimka
      ze sjednoceni: pocita se jen pro HTML report (drahe dotazy pres ~12
      mesicu CGM/inzulinu); API endpoint tyto klice nikdy nevracel a kvuli
      latenci (nginx 504) je nadale nevraci.

    Vraci ReportDataResponse (stejny navratovy typ mely obe puvodni funkce).
    """
    current_user = user  # duck-typed: jadro potrebuje jen .id a .email

    # M217: Load user profile for patient target range (SSOT for TIR/TAR)
    # P-04 (2026-07): load presunut PRED vypocet hranic obdobi — profil nove
    # nese i per-user timezone, ktera pulnoci/hranice obdobi definuje.
    from models.user_profile import UserProfile as _UserProfileModel
    _up_res_rd = await db.execute(
        select(_UserProfileModel).where(_UserProfileModel.user_id == current_user.id))
    _up_rd = _up_res_rd.scalar_one_or_none()
    _tir_low = float(_up_rd.target_low) if _up_rd and _up_rd.target_low else 3.9
    _tir_high = float(_up_rd.target_high) if _up_rd and _up_rd.target_high else 10.0
    _dsp_prefs = (_up_rd.data_source_preferences or {}) if _up_rd else {}  # M297

    # P-05: profile locale (when the column is added) > Accept-Language > cs.
    # ``locale`` is supplied by the public token endpoint after applying the
    # same preference, so it remains explicit and cache-safe there.
    _selected_locale = resolve_locale(
        profile=_up_rd, request=request, explicit=locale)
    _report_locale_var.set(_selected_locale)

    # P-04 (2026-07): timezone tohoto buildu = zona uzivatele z profilu.
    # NULL/nevalidni → Europe/Prague (safe_zoneinfo) → pro soucasneho prazskeho
    # uzivatele se hranice ani vypocty NEMENI. Contextvar cte to_local() a
    # vsechna SQL func.timezone(_report_tz_sql(), ...) v tomto buildu.
    _report_tz_var.set(safe_zoneinfo(_up_rd.timezone if _up_rd else None))

    # ⭐ D3-1 (4. 10. 2026): věk pacienta — přesunuto sem z bloku M217
    # (user_profile), protože věkovou skupinu potřebuje už `_detect_patterns`.
    # Čistý výpočet z profilu a dnešního dne pacienta (zóna nastavená o řádek
    # výš), nic dalšího se nepřeskládalo.
    _up_age_rd = None
    if _up_rd and _up_rd.birth_date:
        # AUD8-037 OPRAVENO (TZ-PACIENT 2026-09-22): dřív tu bylo
        # `date.today()`, tedy zóna SERVERU (kontejner běží v UTC), ne zóna
        # PACIENTA. V okně 00:00-02:00 pražského času vycházel věk / roky DM1 /
        # dny od odběru o 1 den jinak než zbytek reportu — a report je papír,
        # který pacient nese lékaři.
        # ⭐ Zdroj zóny je JEDEN: `_report_tz()` (contextvar nastavený výš
        # z user_profiles.timezone). ⛔ Nezakládat druhý mechanismus.
        # Fail-safe: profil bez zóny → safe_zoneinfo → Europe/Prague.
        _today_rd = _local_today_report()
        _up_age_rd = (_today_rd.year - _up_rd.birth_date.year
                      - ((_today_rd.month, _today_rd.day) < (_up_rd.birth_date.month, _up_rd.birth_date.day)))

    now = datetime.now(timezone.utc)
    # M215: midnight cutoff — period_to = today 00:00 report-local = last closed full day
    _today_local = datetime.now(_report_tz()).replace(hour=0, minute=0, second=0, microsecond=0)
    period_to = _today_local.astimezone(timezone.utc)
    # TIMEZONE-FIX D2 2026-07: reportové okno je HALF-OPEN [period_from, period_to).
    # period_to = lokální půlnoc DNEŠKA (první okamžik rozdělaného dne) → všechny
    # klinické CGM/inzulin/jídlo filtry používají `< period_to` (ne `<=`), ať
    # záznam přesně o půlnoci (běžný CGM timestamp 00:00) nespadne do uzavřeného
    # období. Look-ahead okna (`period_to + timedelta`) zůstávají inkluzivní.
    # AUDIT-FIX 2026-07 (kap. 2.7): DST-safe zacatek — N dni zpet ve wall-clock
    # lokalnim case, ne pevnych N*24h (viz prague_period_start).
    period_from = prague_period_start(_today_local, days)

    # GB-023: nastav nejkvalitnejsi realny CGM zdroj pro tento build reportu;
    # CGM_SENSOR_ONLY dotazy pak nezdvoji body kdyz bezi Libre+Dexcom.
    # GB-CGM-PRIMARY (2026-07-31): + SEGMENTY vlastnictvi (jeden zdroj na kazdy
    # casovy usek misto jednoho na cele obdobi) → po prechodu Libre→Dexcom uz
    # report nezahodi novejsi usek dat. Musi byt nastaveno PRED prvnim
    # CGM_SENSOR_ONLY dotazem (filtr se cte az pri stavbe dotazu).
    _cgm_primary_rd, _cgm_segments_rd = await _apply_cgm_sources(
        db, current_user.id, period_from, period_to, where="report")

    # === CGM ===
    # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): jen senzorova cteni (viz CGM_SENSOR_ONLY)
    cgm_result = await db.execute(
        select(GlucoseReading.value, GlucoseReading.timestamp)
        .where(GlucoseReading.user_id == current_user.id,
               GlucoseReading.timestamp >= period_from,
               GlucoseReading.timestamp < period_to,  # D2: half-open [from, to)
               *CGM_SENSOR_ONLY)
        .order_by(GlucoseReading.timestamp.asc()))
    cgm_rows = cgm_result.fetchall()
    values = [r.value for r in cgm_rows]
    n = len(values)

    cgm = ReportCGMData()
    cgm.total_readings = n
    # GB-CGM-COVERAGE (2026-08): window= → pokryti se pocita PER SEGMENT, kazdy
    # svou kadenci. Bez toho mel po prechodu Libre→Dexcom cely report jmenovatel
    # 1440/den (median prevazujiciho Libre) a dokonale pokryte dexcomove dny
    # vysly na 20 % (report hlasil 69 % / 39 % misto ~100 %).
    _coverage = _calculate_cgm_coverage(
        [row.timestamp for row in cgm_rows], days,
        window=(period_from, period_to), segments=_cgm_segments_rd)
    cgm.sensor_active_percent = _coverage["coverage_pct"]
    cgm.expected_readings_per_day = _coverage["expected_per_day"]
    cgm.missing_hours = _coverage["missing_hours"]
    cgm.missing_days = _coverage["missing_days"]
    cgm.sparse_time_percent = _coverage.get("sparse_pct")  # B21.2
    # B21.2: dny s ≥ 70 % času pokrytým CGM (banner, nejistota procent, AGP).
    _dny_s_daty_rd = _dny_s_daty([row.timestamp for row in cgm_rows],
                                 period_from, period_to)
    # ⭐ B21.1 (2. 10. 2026, M-105): váhy ČASEM (každé čtení zastupuje ±7,5 min
    # k sousedům) — jedna funkce `gs.vahy_casem` pro procenta pásem, průměr,
    # SD, CV, GMI, GRI, `tir_std_pct` i bloky Noc / Den. `cgm_rows` už jsou po
    # výběru jednoho senzoru na úsek (segmenty, `CGM_SENSOR_ONLY`) ⇒ dva senzory
    # se nesčítají. Dexcom po 5 min ⇒ čísla shodná s dřívějším vážením počtem.
    _vahy_rd = gs.vahy_casem([row.timestamp for row in cgm_rows],
                             okno=(period_from, period_to))
    if n > 1:
        # REFACTOR 2026-06 (repoint glucose_stats): mean/SD/CV přepojeny na gs.
        # Ve větvi n>1 je gs.mean_sd_cv ekvivalentní: mean=sum/n (==pystats.mean),
        # sd=pystats.stdev (výběrová n-1), cv=sd/mean*100 pro mean truthy (glykémie
        # je vždy >0 → shodné s původním `avg > 0`).
        avg, sd, _cv = gs.mean_sd_cv(values, vahy=_vahy_rd)  # B21.1
        cgm.avg_glucose = round(avg, 2)
        cgm.sd_glucose = round(sd, 2)
        cgm.cv_percent = round(_cv, 1) if avg > 0 else 0
        # REFACTOR 2026-06 (repoint glucose_stats): GMI přepojen na gs.
        # gs.gmi_percent(avg) == 3.31 + 0.02392 * (avg * MGDL_PER_MMOL). KRITICKÉ:
        # gmi_mmolmol se (jako dříve) počítá ze ZAOKROUHLENÉHO gmi_percent (1 dp).
        cgm.gmi_percent = round(gs.gmi_percent(avg), 1)
        cgm.gmi_mmolmol = round(gs.gmi_percent_to_mmolmol(cgm.gmi_percent), 0)
        # M217: TIR/TAR use patient target range; TBR1/2 and TITR stay fixed
        # REFACTOR 2026-06 (repoint glucose_stats): pásma přepojena na gs.
        # gs.glucose_band_percentages(values, tir_low=_tir_low, tir_high=_tir_high)
        # dává IDENTICKÉ nerovnosti: tir _tir_low<=v<=_tir_high, tbr1 v<3.9,
        # tbr2 v<3.0, tar1 v>_tir_high, tar2 v>13.9, titr 3.9<=v<=7.8.
        _bands = gs.glucose_band_percentages(values, tir_low=_tir_low, tir_high=_tir_high,
                                             vahy=_vahy_rd)  # B21.1: časem
        cgm.tir_percent = round(_bands["tir"], 1)
        cgm.tbr1_percent = round(_bands["tbr1"], 1)
        # ⭐ 2026-08-27: pásmo pod cílem PACIENTA — jen pro pruh „Cas
        # v rozmezich" (rozklad na 100 %). ⛔ Do klinických pravidel, GRI ani
        # do TBR karet nevstupuje; tam zůstává tbr1 s fixním prahem 3,9.
        cgm.below_target_percent = round(_bands["below_target"], 1)
        cgm.tbr2_percent = round(_bands["tbr2"], 1)
        cgm.tar1_percent = round(_bands["tar1"], 1)
        cgm.tar2_percent = round(_bands["tar2"], 1)
        # ⭐ B18.1 (M-102): mezinárodní „nad 10,0" a rozpad 10,1–13,9 — fixní
        # prahy, nezávisle na horní mezi pacienta (ta zůstává v `tar1`).
        cgm.tar_std_percent = round(_bands["tar_std"], 1)
        cgm.tar_std_l1_percent = round(_bands["tar_std_l1"], 1)
        # M157: TITR + GRI
        cgm.titr_percent = round(_bands["titr"], 1)
        # REFACTOR 2026-06 (repoint glucose_stats): GRI přepojen na gs.
        # gs.glycemia_risk_index počítá z předaných (zde ZAOKROUHLENÝCH) procent
        # stejně: vlow=tbr2, low=tbr1-tbr2, vhigh=tar2, high=tar1-tar2,
        # 3*vlow+2.4*low+1.6*vhigh+0.8*high, cap 100 → pak round(.,1). Identické.
        #
        # ⭐ C07 (audit 2026-09-23, vlna V3-A): GRI = MEZINÁRODNÍ pásma.
        # Vzorec GRI (Klonoff 2023) má „high" = 10,0–13,9 mmol/L NATVRDO —
        # je to validovaný index, ne osobní cíl. Dřív sem šlo `tar1_percent`
        # podle HORNÍ MEZE PACIENTA ⇒ pacient, který si posunul cíl 10 → 13,
        # dostal jiné GRI nad TÝMIŽ glykémiemi (100× 12 mmol: GRI 80 vs. 0).
        # ⇒ tar1 pro GRI se počítá ze standardního pásma (> 10,0); osobní cíl
        # zůstává jen u TIR/TAR ukazatelů. Při cíli 3,9–10,0 je výsledek
        # BIT-IDENTICKÝ (tar1_std == tar1_percent).
        _tar1_std_gri = round(gs.glucose_band_percentages(
            values, tir_low=STD_TIR_LOW, tir_high=STD_TIR_HIGH,
            vahy=_vahy_rd)["tar1"], 1)  # B21.1
        cgm.gri = round(gs.glycemia_risk_index(
            tbr1_pct=cgm.tbr1_percent, tbr2_pct=cgm.tbr2_percent,
            tar1_pct=_tar1_std_gri, tar2_pct=cgm.tar2_percent), 1)
        # gs.gri_zone: stejné prahy (<=20/40/60/80). Identické.
        cgm.gri_zone = gs.gri_zone(cgm.gri)
        logger.info("export.cgm_stats", extra={"readings": n,
                    "expected_per_day": cgm.expected_readings_per_day,
                    "missing_hours": cgm.missing_hours,
                    "active_pct": cgm.sensor_active_percent})

    # Daily TIR
    # AUDIT-FIX 2026-06 v2 (kap. 3.3): N+1 odstranena — drive SELECT per den
    # (90denni report = 90+ dotazu). Nyni JEDEN dotaz pres func.date().in_(dny);
    # server-side func.date() je identicke s puvodnim per-den predikatem
    # `func.date(timestamp) == row.d`, takze denni hodnoty jsou shodne.
    # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): + filtr CGM_SENSOR_ONLY (denni TIR
    # je CGM metrika — konzistentni s hlavnim vypoctem TIR vyse).
    # AUDIT-FIX 2026-06 v6 (H „15/14"): denní TIR bucketovat podle PRAŽSKÉHO
    # data. timestamp je TIMESTAMPTZ → func.date() bralo UTC datum → 14denní
    # pražské okno přeteklo do 15 UTC kalendářních dat → valid_days=15 vs
    # period_days=14. Lokální datum = stejný vzorec jako jinde v reportu
    # (_day_expr výše). + exkluzivní horní hranice (< period_to).
    # P-04: lokalni den = report tz (per-user; default 'Europe/Prague')
    _dtir_day = func.date(func.timezone(_report_tz_sql(), GlucoseReading.timestamp))
    dtir_result = await db.execute(
        select(_dtir_day.label("d"),
               func.avg(GlucoseReading.value).label("avg"),
               func.count(GlucoseReading.id).label("cnt"))
        .where(GlucoseReading.user_id == current_user.id,
               GlucoseReading.timestamp >= period_from,
               GlucoseReading.timestamp < period_to,
               *CGM_SENSOR_ONLY)
        .group_by(_dtir_day)
        .order_by(_dtir_day))
    _dtir_rows = dtir_result.fetchall()
    _dtir_vals_map: dict = {}
    if _dtir_rows:
        _dtir_vals_r = await db.execute(
            select(_dtir_day.label("d"),
                   GlucoseReading.value, GlucoseReading.timestamp)  # B21.1: + čas
            .where(GlucoseReading.user_id == current_user.id,
                   _dtir_day.in_([r.d for r in _dtir_rows]),
                   *CGM_SENSOR_ONLY))
        for _dvr in _dtir_vals_r.fetchall():
            _dtir_vals_map.setdefault(_dvr.d, []).append((_dvr.value, _dvr.timestamp))
    for row in _dtir_rows:
        _dp = _dtir_vals_map.get(row.d, [])
        dv = [v for v, _t in _dp]
        # ⭐ B21.1 (2. 10. 2026): denní TIR a průměr vážené ČASEM (váhy oříznuté
        # na lokální den) — stejně jako denní profily. Dřív počtem čtení a SQL avg.
        _d_date = row.d if isinstance(row.d, date) else date.fromisoformat(str(row.d))
        _d_zac = datetime(_d_date.year, _d_date.month, _d_date.day, tzinfo=_report_tz())
        _d_w = gs.vahy_casem([t for _v, t in _dp],
                             okno=(_d_zac.astimezone(timezone.utc),
                                   (_d_zac + timedelta(days=1)).astimezone(timezone.utc)))
        tir_d = round(gs.glucose_band_percentages(
            dv, tir_low=_tir_low, tir_high=_tir_high, vahy=_d_w)["tir"], 1) if dv else 0
        _avg_d = gs.mean_sd_cv(dv, vahy=_d_w)[0] if dv else float(row.avg)
        cgm.daily_tir.append({"date": str(row.d), "tir_percent": tir_d,
                              "avg_glucose": round(float(_avg_d), 2),
                              # ⭐ B25.2 (3. 10. 2026, M-126): pro korelace
                              # MEZINÁRODNÍ čas v rozmezí 3,9–10 a pokrytí dne
                              # (den s daty ≥ 70 %, B21.2). Nová pole, stará beze změny.
                              "tir_std_percent": (round(gs.glucose_band_percentages(
                                  dv, vahy=_d_w)["tir"], 1) if dv else None),
                              "coverage_pct": round(_pokryti_useku_pct(
                                  [t for _v, t in _dp], _d_zac, _d_zac + timedelta(days=1)), 1)})

    # === INSULIN ===
    ins_result = await db.execute(
        select(InsulinDose)
        .where(InsulinDose.user_id == current_user.id,
               InsulinDose.is_deleted == False,  # noqa: E712
               InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
               InsulinDose.timestamp >= period_from,
               InsulinDose.timestamp < period_to))  # D2: half-open [from, to)
    doses = ins_result.scalars().all()
    # AUDIT-FIX 2026-06 2.3: kanonicke typy z utils/insulin_types.py
    # (drive: rapid == "rapid", slow in ("long","slow") — graf daily_tdd
    # pritom scital VSECHNY typy → tri ruzne TDD v jednom reportu).
    rapid = [d for d in doses if is_rapid_type(d.insulin_type)]
    slow = [d for d in doses if is_basal_type(d.insulin_type)]

    insulin = ReportInsulinData()
    insulin.total_rapid_doses = len(rapid)
    insulin.total_slow_doses = len(slow)
    # AUDIT-FIX 2026-06 2.3: JEDEN sdileny vypocet TDD (daily_tdd_local):
    # denni hodnoty per LOKALNI (Europe/Prague) datum, filtr TDD_TYPES,
    # avg_tdd = sum(dennich) / pocet dnu S DATY → z konstrukce plati
    # avg_tdd <= max(denni sloupec grafu). Drive se delilo fixnim `days`
    # a graf seskupoval per UTC datum (pulnocni davky padaly do spatneho
    # dne). avg_rapid/avg_slow sdileji stejny jmenovatel, takze nadale
    # plati avg_rapid_daily + avg_slow_daily ≈ avg_tdd (zaokrouhleni).
    _daily_tdd_map = daily_tdd_local(doses, tz=_report_tz())  # P-04: per-user den
    _tdd_day_count = max(1, len(_daily_tdd_map))
    insulin.avg_rapid_daily = round(sum(d.amount for d in rapid) / _tdd_day_count, 1) if rapid else 0
    insulin.avg_slow_daily = round(sum(d.amount for d in slow) / _tdd_day_count, 1) if slow else 0
    insulin.avg_tdd = avg_tdd_from_daily(_daily_tdd_map)

    # M168: Basal/Bolus ratio + Correction vs Meal bolus
    basal_ratio = round(insulin.avg_slow_daily / insulin.avg_tdd * 100, 1) if insulin.avg_tdd > 0 else 0
    bolus_ratio = round(insulin.avg_rapid_daily / insulin.avg_tdd * 100, 1) if insulin.avg_tdd > 0 else 0
    basal_status = "low" if basal_ratio < 30 else "ok" if basal_ratio <= 50 else "high"

    # Classify rapid doses as meal vs correction
    me_r = await db.execute(
        select(MealEvent.timestamp).where(
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= period_from, MealEvent.timestamp < period_to))  # D2: half-open
    meal_times = [r[0] for r in me_r.fetchall()]
    meal_bolus_count = 0
    correction_bolus_count = 0
    correction_amounts = []
    correction_doses_ts = []
    # 2026-07 single-source-of-truth: meal vs correction is decided by the
    # canonical meal_event_id link (set by auto_link), NOT an ad-hoc ±90-min
    # window. A rapid dose linked to a meal_event = meal bolus; a NULL link =
    # correction. meal_times is still fetched below for the M179 "meal follows
    # within 3h" success-rate exclusion (a separate confounder guard).
    for d in rapid:
        is_meal_bolus = d.meal_event_id is not None
        if is_meal_bolus:
            meal_bolus_count += 1
        else:
            correction_bolus_count += 1
            correction_amounts.append(d.amount)
            correction_doses_ts.append(d.timestamp)
    total_rapid = len(rapid)
    correction_ratio = round(correction_bolus_count / total_rapid * 100, 1) if total_rapid > 0 else 0
    correction_avg_u = round(pystats.mean(correction_amounts), 1) if correction_amounts else 0

    # Correction success rate: M185 fix — check end of 3h window + no hypo during window
    # M179: exclude corrections where a meal follows within 3h (would confound result)
    # AUDIT-FIX 2026-06 v2 (kap. 3.3): N+1 odstranena — drive 2 SELECTy na kazdou
    # korekci (end_cgm + min_cgm). Nyni JEDEN dotaz [period_from, period_to+3h]
    # (okno korekce muze presahnout period_to) + bisect nad serazenymi timestampy.
    # Vysledky IDENTICKE: end_cgm = posledni cteni v okne (== ORDER BY desc LIMIT 1),
    # min_cgm = min() okna (== func.min).
    # ⭐ B24.1 (3. 10. 2026, M-118, B24.0 a): hodnoty = `*CGM_SENSOR_ONLY`
    # (jeden senzor na úsek) + JEDINÁ výjimka reportu: nesmazaný glukometr
    # (`glukometr_pro_korekce_clause`). „Korekce do hypa" = epizoda < 3,9
    # podle B20.1 (`cgm_epizody.epizody_hypo`) v okně 30 min – 3 h, ⛔ ne jedno
    # čtení. 🪤 Dřív bez filtru: Libre 3,7 vedle Dexcomu 6,5 nebo smazaná
    # chybná 2,1 ⇒ „do hypa". Výpočet: `vyhodnot_korekce_b241` (čistá funkce).
    _korekce_senzor: list = []
    _korekce_glukometr: list = []
    if correction_doses_ts:
        _corr_cgm_r = await db.execute(
            select(GlucoseReading.value, GlucoseReading.timestamp,
                   GlucoseReading.source)
            .where(GlucoseReading.user_id == current_user.id,
                   GlucoseReading.timestamp >= period_from,
                   # + 15 min: konec epizody začaté těsně před koncem okna 3 h
                   GlucoseReading.timestamp <= period_to + timedelta(hours=3, minutes=15),
                   or_(and_(*CGM_SENSOR_ONLY), glukometr_pro_korekce_clause()))
            .order_by(GlucoseReading.timestamp.asc()))
        for _cr in _corr_cgm_r.fetchall():
            (_korekce_glukometr if _cr.source == GLUKOMETR_ZDROJ
             else _korekce_senzor).append(_cr)
    _korekce_b241 = vyhodnot_korekce_b241(
        correction_doses_ts, meal_times, _korekce_senzor, _korekce_glukometr)
    corr_success = _korekce_b241["uspesne"]
    corr_checked = _korekce_b241["vyhodnocene"]
    corr_excluded_meal = _korekce_b241["vyrazene_jidlo"]
    corr_overshoot = _korekce_b241["do_hypa"]  # M185 / B24.1: epizoda B20.1
    corr_success_rate = round(corr_success / corr_checked * 100, 1) if corr_checked > 0 else 0

    # Daily TDD
    # AUDIT-FIX 2026-06 2.3: graf sdili stejny vypocet jako avg_tdd vyse
    # (lokalni Prague datum + filtr TDD_TYPES). Puvodni SQL group-by
    # func.date(timestamp) sekal dny dle UTC a scital vsechny typy.
    insulin.daily_tdd = [{"date": str(day), "tdd": tdd}
                         for day, tdd in _daily_tdd_map.items()]

    # Bolus timing
    # L-01 (AUDIT-CODEX 2026-07): filtrovat podle času ZDROJOVÉHO jídla přes
    # join na MealEvent.timestamp, NE podle MealResponse.calculated_at. Full
    # historical recalc přepíše calculated_at=now() i dávným jídlům → jinak by
    # se do periody vtáhla VŠECHNA přepočítaná historická jídla (zkreslený
    # timing, počet jídel s/bez bolusu, denominator missed-bolus %).
    mr_r = await db.execute(
        select(MealResponse)
        .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
        .where(MealResponse.user_id == current_user.id,
               MealEvent.timestamp >= period_from,
               MealEvent.timestamp < period_to,
               MealEvent.deleted_at.is_(None)))
    mrs = mr_r.scalars().all()
    timings = [r.bolus_timing_min for r in mrs if r.bolus_timing_min is not None]
    insulin.avg_bolus_timing_min = round(pystats.mean(timings), 1) if timings else None
    insulin.meals_with_bolus = len(timings)
    insulin.meals_without_bolus = len(mrs) - len(timings)

    # ISF — ⭐ B24.3 (3. 10. 2026, M-120): JSON i HTML JEN z `isf_service`
    # (tentýž odhad jako návrh dávky, k okamžiku konce období). 🪤 Dřív
    # průměr VŠECH starých denních snímků `isf_estimates` a „spolehlivost
    # vysoká" při > 7 snímcích; selhání odhadu ⇒ čísla ze snímků. Nově
    # selhání ⇒ stav „nepodarilo_se" BEZ čísel (chybějící ≠ 0, DK11);
    # spolehlivost podle počtu KOREKCÍ z `isf_service` (min. 5 blok / 10 den).
    # Report jen ČTE — `isf_service` se nemění.
    _isf_odhad_rd = None
    try:
        from services import isf_service as _isf_svc_rd
        async with db.begin_nested():  # chyba dotazu neotráví transakci
            _isf_odhad_rd = await _isf_svc_rd.odhad_isf(
                db, current_user.id, k_okamziku=period_to)
    except Exception:
        logger.warning("report.isf_odhad_failed", exc_info=True)
    insulin.isf_estimates, isf_timeline_data = isf_z_odhadu_b243(_isf_odhad_rd)

    # M160: Missed bolus events
    from models.missed_bolus_event import MissedBolusEvent
    mb_r = await db.execute(
        select(MissedBolusEvent)
        .where(MissedBolusEvent.user_id == current_user.id,
               MissedBolusEvent.timestamp >= period_from,
               MissedBolusEvent.timestamp <= period_to)
        .order_by(MissedBolusEvent.timestamp.desc()))
    mb_events = mb_r.scalars().all()
    total_meals = len(mrs)  # from MealResponse query above
    missed_count = len(mb_events)
    missed_pct = round(missed_count / total_meals * 100, 1) if total_meals > 0 else 0
    missed_list = []
    for mb in mb_events[:10]:
        me_r = await db.execute(select(MealEvent).where(MealEvent.id == mb.meal_event_id))
        meal = me_r.scalar()
        missed_list.append({
            "timestamp": fmt_datetime(mb.timestamp),  # M184: local time
            "meal_name": meal.meal_name_snapshot if meal else "—",
            "cgm_rise": round(mb.cgm_rise_mmol, 1) if mb.cgm_rise_mmol else None,
            "severity": mb.severity,
        })

    # === QUALITY ===
    iob_cnt = (await db.execute(
        select(func.count(IOBTimeline.id))
        .where(IOBTimeline.user_id == current_user.id,
               IOBTimeline.timestamp >= period_from))).scalar() or 0

    from models.garmin_realtime_reading import GarminRealtimeReading
    garmin_cnt = (await db.execute(
        select(func.count(GarminRealtimeReading.id))
        .where(GarminRealtimeReading.user_id == current_user.id,
               GarminRealtimeReading.timestamp >= period_from))).scalar() or 0

    # ⭐ 2026-09-09 — KTERÉ WEARABLES TENHLE PACIENT MÁ (rozbor tří stavů).
    # Jediný zdroj pravdy: services/wearable_source_registry (Oura = token,
    # Garmin = aktivní device token, HC = z dat). Čte to sekce „Zdroje dat"
    # na začátku reportu, tabulka řádků, Wellness box, texty „Noste …" i
    # faktor kompletnosti. FAIL-SAFE: selhání → prázdný přehled = staré chování.
    _wearable_overview_exc: BaseException | None = None
    try:
        from services import wearable_source_registry as _wsr_rd
        # ⭐ 2026-09-09 (export pro lékaře): ``excluded`` = zdroje vynechané
        # z TOHOTO buildu na přání pacienta (viz ``build_report_data``);
        # prázdný dict (default) = beze změny.
        _wearable_overview = await _wsr_rd.build_report_overview(
            db, current_user.id, period_from, period_to, tz_name=_report_tz_sql(),
            excluded=(_excluded_wearables_var.get() or None))
    except Exception as _e_wsr:
        _wearable_overview = None
        _wearable_overview_exc = _e_wsr  # propíše se do degraded_sections níž
        logger.exception("wearable_sources: prehled zdroju selhal — report pokracuje")
        try:
            await db.rollback()
        except Exception:
            logger.exception("wearable_sources: rollback po chybe selhal")
    # ⭐ R-1.9 (7. 10. 2026, N-2 / DO-2): zobrazené „N dní s daty" jen za uzavřené
    # dny — ADITIVNÍ `days_closed_r19` + věta `summary`; `days` / `state` (vstup
    # Wellness, kompletnosti, řádků) beze změny. FAIL-SAFE uvnitř.
    try:
        await _r19_uzavrene_dny_zdroju(db, current_user.id, period_from, period_to,
                                       _wearable_overview, _report_tz_sql())
    except Exception:  # noqa: BLE001 — popisný údaj, report nesmí spadnout
        logger.exception("r19_dny_zdroju: selhalo — zůstává dosavadní věta")

    # M194: HR and Stress day coverage for data quality badges
    # REPORT-FIX 2026-07 (FIX2): HR bucketuj po prazskem lokalnim dni (jako kroky),
    # ne po UTC dni — jinak coverage umele nizka. + horni mez < period_to (period_to =
    # dnesni pulnoc Prague = konec posledniho uzavreneho dne), aby se dnesni rozdelany
    # den nezapocital → jinak (dni+1)/dni > 100 %.
    from models.health_connect_hr_reading import HealthConnectHRReading as _HRReading
    # P-04: lokalni den = report tz (per-user; default 'Europe/Prague')
    _hr_day_expr = func.date(func.timezone(_report_tz_sql(), _HRReading.timestamp))
    _hr_days = (await db.execute(
        select(func.count(func.distinct(_hr_day_expr)))
        .where(_HRReading.user_id == current_user.id,
               _HRReading.timestamp >= period_from,
               _HRReading.timestamp < period_to))).scalar() or 0
    # REPORT-FIX 2026-07 (FIX1): + horni mez < period_to (dnesni rozdelany den ven).
    _stress_days = (await db.execute(
        select(func.count(func.distinct(func.date(func.timezone(_report_tz_sql(), GarminRealtimeReading.timestamp)))))
        .where(GarminRealtimeReading.user_id == current_user.id,
               GarminRealtimeReading.timestamp >= period_from,
               GarminRealtimeReading.timestamp < period_to,
               GarminRealtimeReading.stress.isnot(None)))).scalar() or 0

    # M196: Steps day coverage — počet dní, pro které KROKY VŮBEC MÁME.
    #
    # ⭐⛔ JEDNA DEFINICE „DNE S KROKY" (oprava 18. 9. 2026)
    # -----------------------------------------------------
    # Do téhle opravy tu stál VLASTNÍ dotaz do `garmin_realtime_readings`
    # s podmínkou `steps > 0`. V jednom a tomtéž reportu tak existovaly
    # DVĚ různé definice „dne s kroky":
    #   * korelace kroky × glykémie brala dny přes resolver
    #     (`wearable_source_priority` → garmin_daily_data + health_connect_daily),
    #   * odznak pokrytí bral dny odsud (jen Garmin widget, a jen > 0).
    # Uživatel s Health Connectem měl pokrytí 0 % vedle grafu s třiceti body;
    # uživatel s dny v posteli měl v obou číslech jinou pravdu.
    # ⛔ Opravit jen korelaci a nechat tohle = dvě různá čísla v jedné sestavě.
    #
    # ⚠️ ČÍSLO SE ZMĚNÍ (a je to oprava, ⛔ ne regrese): pokrytí nově
    # započítá i Health Connect a i dny s doloženou nulou. U pacienta jen
    # s telefonem vyskočí z 0 % na reálnou hodnotu.
    #
    # ⚠️ Okno: resolver pracuje s LOKÁLNÍMI daty, ne s UTC časovými razítky.
    # `period_to` = dnešní půlnoc report-tz ⇒ poslední UZAVŘENÝ den je
    # včerejšek — proto `_today_local.date() - 1 den`, aby se dnešní
    # rozdělaný den nezapočítal (jinak (dni+1)/dni > 100 %, FIX1 z 2026-07).
    _steps_cov_from = to_local(period_from).date()
    _steps_cov_to = _today_local.date() - timedelta(days=1)
    _steps_days = 0
    _steps_cov_source = None
    _steps_cov_exc: Optional[BaseException] = None
    if _steps_cov_to >= _steps_cov_from:
        try:
            _steps_cov_resolved = await _wear_prio.resolve_daily(
                db, current_user.id, "steps",
                _steps_cov_from, _steps_cov_to, user_prefs=_dsp_prefs)
            _steps_days = len(_steps_cov_resolved)
            _steps_cov_source = _wear_prio.primary_source(_steps_cov_resolved)
        except Exception as _e_steps_cov:
            # FAIL-SAFE: pokrytí kroků je POPISNÝ údaj (odznak v sestavě).
            # ⛔ Nikdy kvůli němu nesmí spadnout celý report — raději 0
            # a záznam v logu, ať je poznat, že číslo chybí z poruchy.
            # ⚠️ `_degraded_sections` se zakládá až NÍŽ, proto se výjimka
            # odloží do proměnné (týž vzor jako `_wearable_overview_exc`).
            _steps_cov_exc = _e_steps_cov
            logger.exception("dq_steps_days: vypocet selhal — report pokracuje")
            try:
                await db.rollback()
            except Exception:
                logger.exception("dq_steps_days: rollback po chybe selhal")

    # M330: Sleep night coverage — MERGED source (Oura → Garmin → HC).
    # M216a: HC/Oura/Garmin vsechny zapisuji spanek pod datem PROBUZENI/spanku;
    # horni mez _today_local.date() (period_to.date() = vcera v UTC).
    # TIMEZONE-FIX D4 2026-07: dolní mez taky pražský den — period_from.date()
    # je UTC datum → v létě o den dřív (jedna noc navíc). to_local() to opraví.
    _merged_sleep = await _resolved_sleep_by_date(
        current_user.id, db, to_local(period_from).date(), _today_local.date(),
        _dsp_prefs)
    # ⭐ R-1.9 (7. 10. 2026, N-2 / DO-2): ZOBRAZENÝ počet nocí jen za UZAVŘENÉ
    # dny období — datum probuzení < dnešní lokální datum. Dřív `len(...)`
    # včetně dnešní noci ⇒ „Spánek (14 uzav. dní) 107 %" a „15 nocí" ve 14denní
    # zprávě. ⛔ `_merged_sleep` (okno do dneška) se NEMĚNÍ — čte ho kontrola
    # „spal jsem dnešní noc" (M215b) a popisek zdroje. `_sleep_nights` čtou jen
    # zobrazené počty (odznak kvality, řádek „Zdroje", `dq_sleep_nights`);
    # do žádné analýzy nevstupuje (grep).
    _sleep_nights = sum(1 for _d_r19 in _merged_sleep if _d_r19 < _today_local.date())
    # Rozpad zdroju pro label "Zdroje dat" (nejcastejsi zdroj = primarni).
    _sleep_src_counts = defaultdict(int)
    for _v in _merged_sleep.values():
        _sleep_src_counts[_v["source"]] += 1
    _sleep_primary_source = (max(_sleep_src_counts, key=_sleep_src_counts.get)
                             if _sleep_src_counts else "health_connect")
    # M215b: "spal jsem dnesni noc?" data-quality check — libovolny zdroj.
    _sleep_check_date = _today_local.date()
    _yesterday_sleep = 1 if _sleep_check_date in _merged_sleep else 0

    meal_cnt = (await db.execute(
        select(func.count(MealEvent.id))
        .where(MealEvent.user_id == current_user.id,
               MealEvent.deleted_at.is_(None),
               MealEvent.timestamp >= period_from))).scalar() or 0
    # ⭐ R-1.9 (7. 10. 2026, N-2 / DO-2): ZOBRAZENÝ počet jídel v řádku
    # „Zdroje dat" jen za UZAVŘENÉ dny období (+ horní mez `< period_to`).
    # Dřív „Jídla (45x)" = 3/den × 14 + dnešní 3. ⛔ `meal_cnt` výš se NEMĚNÍ —
    # vstupuje do kvality dat (varování „málo jídel", faktor `completeness_pct`,
    # `has_meal_data` — čte i mobil, `report_data.dart`). ❔ R-1.9: sjednotit
    # i tam = změna vstupu kvality dat ⇒ jen s rozhodnutím majitele.
    _meal_cnt_zobrazeny_r19 = (await db.execute(
        select(func.count(MealEvent.id))
        .where(MealEvent.user_id == current_user.id,
               MealEvent.deleted_at.is_(None),
               MealEvent.timestamp >= period_from,
               MealEvent.timestamp < period_to))).scalar() or 0

    def _varovani_kvality(_jidel: int) -> List[str]:
        # ⭐ R-2 c (3. 11. 2026): pravidla vytažena do jedné funkce, ať report
        # (jídla do včerejška) a mobil (jídla s dneškem) mají TÁŽ pravidla
        # i pořadí. Pro mobil výstup BIT PO BITU jako dřív.
        _w: List[str] = []
        if cgm.sensor_active_percent < 70:
            _w.append(_tr("report.quality.cgm", percent=cgm.sensor_active_percent))
        if not rapid:
            _w.append(_tr("report.quality.no_rapid"))
        if not slow:
            _w.append(_tr("report.quality.no_basal"))
        if _jidel < days * 0.3:
            _w.append(_tr("report.quality.few_meals", count=_jidel, days=days))
        if iob_cnt == 0:
            _w.append(_tr("report.quality.no_iob"))
        return _w

    warnings: List[str] = _varovani_kvality(meal_cnt)

    factors = [cgm.sensor_active_percent >= 70, len(rapid) > 0,
               meal_cnt >= days * 0.3, iob_cnt > 0]
    # ⭐ 2026-09-09: faktor „Garmin data" se počítá JEN pacientovi, který
    # Garmin má (spárované hodinky, nebo data v období). Dřív byl faktor pro
    # všechny → kdo hodinky nikdy neměl, měl „Kompletnost" navždy max. 80 %,
    # a to lékařka četla jako neúplný sběr. ⚠️ MĚNÍ ČÍSLO „Kompletnost" u
    # pacientů bez Garminu (jmenovatel 5 → 4). Bez přehledu (selhání
    # registru) zůstává staré chování.
    from services import wearable_source_registry as _wsr_q
    _garmin_state_rd = _wsr_q.states_by_key(_wearable_overview).get("garmin")
    if _wearable_overview is None or _garmin_state_rd != _wsr_q.PRESENCE_NOT_USED:
        factors.append(garmin_cnt > 0)
    completeness = sum(factors) / len(factors) * 100
    # ⭐ R-2 c (majitel 3. 11. 2026): tatáž pravidla, ale jídla jen za
    # UZAVŘENÉ dny (`_meal_cnt_zobrazeny_r19` = `< period_to`) — jen pro
    # lékařský report. ⛔ `warnings` / `completeness` / `has_meal_data` výš
    # (mobil) se nemění.
    _warn_report_r2c = _varovani_kvality(_meal_cnt_zobrazeny_r19)
    _factors_r2c = list(factors)
    _factors_r2c[2] = _meal_cnt_zobrazeny_r19 >= days * 0.3
    _completeness_r2c = sum(_factors_r2c) / len(_factors_r2c) * 100

    quality = ReportDataQuality(
        period_days=days, valid_days=len(cgm.daily_tir),
        days_with_data=_dny_s_daty_rd,  # B21.2
        completeness_pct=round(completeness, 1),
        cgm_coverage_pct=cgm.sensor_active_percent,
        has_insulin_data=len(rapid) > 0, has_slow_insulin=len(slow) > 0,
        has_meal_data=meal_cnt > 0, has_iob_data=iob_cnt > 0,
        has_garmin_data=garmin_cnt > 0, warnings=warnings,
        data_from=period_from.isoformat(), data_to=period_to.isoformat(),
        generated_at=now.isoformat(),
        report_meal_count_closed=_meal_cnt_zobrazeny_r19,  # R-2 c
        report_completeness_pct=round(_completeness_r2c, 1),
        report_warnings=_warn_report_r2c)

    # ⭐ N6 (run5, 31. 10. 2026; majitel *„oprav … N6“*): jméno pacienta
    # z profilu („Jméno a příjmení", `first_name` / `last_name`, s diakritikou).
    # Dřív VŽDY z e-mailu („jan.novak85@…" ⇒ „Jan Novak85"). Profil bez jména
    # ⇒ dosavadní chování (část e-mailu) — viz `_jmeno_pacienta_reportu`.
    patient_name = _jmeno_pacienta_reportu(_up_rd, current_user.email)

    # M158: Night vs Day stats (M217: pass patient target range)
    # B21.1: bloky Noc / Den se stejnými vahami časem jako headline.
    # ⭐ B20.2 (3. 10. 2026, M-107): JEDNA definice noci `denni_okna.NOC`
    # (00:00–05:59) + zvlášť `POZDNI_VECER` (22:00–23:59); den 06:00–21:59.
    # Dřív jedna karta „Noc 22:00–06:00". Cache reportu se NEzvedá (B35) ⇒
    # nové okno se projeví po vypršení cache.
    night_stats = _calc_block_stats(cgm_rows, *denni_okna.NOC, tir_low=_tir_low,
                                    tir_high=_tir_high, vahy=_vahy_rd)
    late_evening_stats = _calc_block_stats(cgm_rows, *denni_okna.POZDNI_VECER,
                                           tir_low=_tir_low, tir_high=_tir_high,
                                           vahy=_vahy_rd)
    day_stats = _calc_block_stats(cgm_rows, *denni_okna.DEN_BEZ_POZDNIHO_VECERA,
                                  tir_low=_tir_low, tir_high=_tir_high, vahy=_vahy_rd)
    # M169: Night safety — epizody z jediné definice (B20.1), okno podle začátku.
    _hypo_ev_okna = await _cpu(detect_hypo_events, cgm_rows)  # AUD8-015
    # ⭐ B20.8 (3. 10. 2026): události pod 3,0 (≥ 15 min) — jeden výpočet pro
    # noční okna, počet „L2" v reportu i seznam událostí (B18.3).
    _udalosti_l2 = await _cpu(detect_hypo_events_uroven2, cgm_rows)
    night_stats.update(await _cpu(_calc_night_safety, cgm_rows, rapid,
                                  denni_okna.NOC, _hypo_ev_okna, _udalosti_l2))
    late_evening_stats.update(await _cpu(_calc_night_safety, cgm_rows, rapid,
                                         denni_okna.POZDNI_VECER, _hypo_ev_okna,
                                         _udalosti_l2))
    # M176: Fasting glucose stats (M194: dynamic IOB threshold)
    night_stats["fasting_stats"] = await _calc_fasting_stats(
        current_user.id, db, cgm_rows, rapid, period_from, period_to,
        avg_tdd=insulin.avg_tdd)

    # M171: Engagement metrics
    # ⭐ R07 (audit 2026-09-23, vlna V3-A; rozhodnutí sekce 5 / DK11):
    #   * „Riziko burnoutu" se ODSTRAŇUJE — pravidlo nemělo validovaný podklad
    #     (počítalo dny bez dávky z NovoPenu: pero nenačtené / jiné pero ⇒
    #     „vysoké riziko burnoutu, konzultace"). Klíč `burnout_risk` (None)
    #     žil jednu nasazenou verzi — ⭐ P4 / V3-6 (⚖️ O154, po B2) pryč.
    #   * Metrika se jmenuje, čím je: DNY SE ZAZNAMENANOU DÁVKOU Z PERA
    #     (`InsulinDose.source == "novopen6"` podle času PODÁNÍ — ⛔ ne počet
    #     NFC načtení). Nové klíče `avg_recorded_pen_doses_per_day`,
    #     `days_with_recorded_pen_dose`, `days_without_recorded_pen_dose`.
    #     Staré aliasy (NFC názvy) žily jednu nasazenou verzi — ⭐ P4 / V3-6
    #     pryč (renderer je nečte, mobil ani dohled je nečtou — grep).
    #   * Dny = LOKÁLNÍ dny pacienta (dřív `period_from.replace(hour=0)` na
    #     UTC instantu = UTC půlnoc, posun 1–2 h).
    eng = {"avg_cgm_coverage_pct": 0, "avg_meal_logs_per_day": 0,
           "days_with_zero_meals": 0,
           "avg_recorded_pen_doses_per_day": 0,
           "days_with_recorded_pen_dose": 0, "days_without_recorded_pen_dose": 0,
           "engagement_trend": "insufficient_data"}
    _eng_day_local = to_local(period_from).replace(hour=0, minute=0, second=0, microsecond=0)
    cur_eng = _eng_day_local.astimezone(timezone.utc)
    w1_nfc, w2_nfc, w1_meals, w2_meals = [], [], [], []
    zero_nfc_days, zero_meal_days = 0, 0
    total_nfc, total_meals_eng, cov_days = 0, 0, 0
    half_point = period_from + timedelta(days=days / 2)
    while cur_eng < period_to:
        # R07: další LOKÁLNÍ půlnoc (DST-safe: wall-clock +1 den, pak do UTC).
        _eng_day_local = datetime.combine(
            _eng_day_local.date() + timedelta(days=1), datetime.min.time(),
            tzinfo=_report_tz())
        nxt_eng = min(_eng_day_local.astimezone(timezone.utc), period_to)
        # NFC scans (source=novopen6)
        nfc_cnt = (await db.execute(select(func.count(InsulinDose.id)).where(
            InsulinDose.user_id == current_user.id, InsulinDose.is_deleted == False,  # noqa: E712  # SQLAlchemy filtr: `Sloupec == False/True` se překládá do SQL; pravdivostní test by se vyhodnotil v Pythonu na vždy-True objektu
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.source == "novopen6",
            InsulinDose.timestamp >= cur_eng, InsulinDose.timestamp < nxt_eng))).scalar() or 0
        meal_cnt_day = (await db.execute(select(func.count(MealEvent.id)).where(
            MealEvent.user_id == current_user.id, MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= cur_eng, MealEvent.timestamp < nxt_eng))).scalar() or 0
        total_nfc += nfc_cnt
        total_meals_eng += meal_cnt_day
        cov_days += 1
        if nfc_cnt == 0:
            zero_nfc_days += 1
        if meal_cnt_day == 0:
            zero_meal_days += 1
        if cur_eng < half_point:
            w1_nfc.append(nfc_cnt)
            w1_meals.append(meal_cnt_day)
        else:
            w2_nfc.append(nfc_cnt)
            w2_meals.append(meal_cnt_day)
        cur_eng = nxt_eng
    if cov_days > 0:
        eng["avg_recorded_pen_doses_per_day"] = round(total_nfc / cov_days, 1)
        eng["days_without_recorded_pen_dose"] = zero_nfc_days
        eng["days_with_recorded_pen_dose"] = cov_days - zero_nfc_days
        eng["avg_meal_logs_per_day"] = round(total_meals_eng / cov_days, 1)
        eng["avg_cgm_coverage_pct"] = round(cgm.sensor_active_percent, 1)
        eng["days_with_zero_meals"] = zero_meal_days
    # Trend: compare first half vs second half
    declining_count = 0
    if w1_nfc and w2_nfc:
        avg1n = pystats.mean(w1_nfc) if w1_nfc else 0
        avg2n = pystats.mean(w2_nfc) if w2_nfc else 0
        if avg1n > 0 and (avg1n - avg2n) / avg1n > 0.2:
            declining_count += 1
    if w1_meals and w2_meals:
        avg1m = pystats.mean(w1_meals) if w1_meals else 0
        avg2m = pystats.mean(w2_meals) if w2_meals else 0
        if avg1m > 0 and (avg1m - avg2m) / avg1m > 0.2:
            declining_count += 1
    if cov_days >= 7:
        eng["engagement_trend"] = "declining" if declining_count >= 2 else "stable" if declining_count == 0 else "declining" if declining_count == 1 else "stable"
    # ⛔ R07: „Burnout risk" odstraněn (viz výš); klíč `burnout_risk` pryč (P4 / V3-6).

    # M172: Weekday vs Weekend
    # 🔴 18. 9. 2026: + prahy pacienta. Bez nich počítala tahle sekce TIR
    # z natvrdo psaných 3,9–10,0, zatímco zbytek TÉHOŽ reportu z profilu —
    # viz docstring `_calc_weekday_weekend`.
    ww = await _cpu(_calc_weekday_weekend, cgm_rows, doses, days,
                    _tir_low, _tir_high)  # AUD8-015

    # M198 DEBUG: log raw meal timestamps — overeni UTC vs lokalni cas
    # (L-05: puvodni labely zachovany — ep1 = API endpoint, ep2 = interni/HTML)
    # 2026-08-04: schovano za REPORT_DEBUG_LOGS — casy jidel jsou PHI a logovaly
    # se na WARNING pri kazdem renderu.
    if _REPORT_DEBUG_LOGS:
        _dbg_ep = "ep1" if request is not None else "ep2"
        for _i, _ts in enumerate(meal_times[:5]):
            _local = (_ts if _ts.tzinfo else _ts.replace(tzinfo=timezone.utc)).astimezone(_report_tz())
            logger.debug(
                f"MEAL_DEBUG {_dbg_ep} #{_i}: raw={_ts!s} tzinfo={_ts.tzinfo!s} "
                f"utc_hour={_ts.hour} local={_local.strftime('%H:%M CEST')}"
            )

    # M195: Eating window analysis
    ew = await _cpu(_calc_eating_window, meal_times, cgm_rows, rapid_doses=rapid)  # AUD8-015

    # M150h: Advanced metrics
    # M162: Heatmap (M237: pass patient-specific tir_high for correct tar_count)
    # L-05 SJEDNOCENI: interni builder mel pro days<30 vlastni 30denni rolling
    # okno heatmapy (M206) → HTML report ukazoval jina cisla (heatmapa/vzorce/
    # TAR clustery) nez aplikace. Nyni KANONICKE (API) chovani pro oba:
    # heatmapa VZDY z okna reportu.
    heatmap = await _cpu(_calc_heatmap, cgm_rows, tir_high=_tir_high)  # AUD8-015
    # Metadata okna pro popisky HTML sablony (drive jen v internim builderu);
    # format shodny s puvodnim "%-d.%-m.%Y" (dny/mesice bez uvodni nuly),
    # ale bez glibc-only strftime direktivy.
    heatmap["window_days"] = days
    heatmap["window_from"] = f"{period_from.day}.{period_from.month}.{period_from.year}"
    heatmap["window_to"] = f"{period_to.day}.{period_to.month}.{period_to.year}"
    # O-05: sber SELHALYCH nepovinnych sekci → nize se propise do quality.degraded_sections.
    _degraded_sections: List[str] = []
    # AUD8-015: dva 6hodinove blokove prehledy jsou ciste CPU nad celym cgm_rows
    # (~80 ms kazdy na 90dennim reportu). Puvodne se volaly primo uvnitr dict
    # literalu nize; ted se spocitaji predem mimo event loop. Vysledek stejny.
    _hypo_risk_blocks_v = await _cpu(_calc_hypo_risk_blocks, cgm_rows, days)
    _tar_risk_blocks_v = await _cpu(_calc_tar_risk_blocks, cgm_rows, tir_high=_tir_high,
                                    days=days)  # ⭐ B20.7: pokryti bloku za obdobi
    # ⭐ `tir_std_pct` = TIR za MEZINÁRODNÍM rozmezím (⛔ nikdy za cílem
    # pacienta). Vedlejší číslo v sestavě, vstup Wellness Score a jediné,
    # co lze srovnat s prahem ≥ 70 % a s literaturou. Viz STD_TIR_* nahoře.
    advanced = {"tir_std_pct": round(gs.glucose_band_percentages(
                    values, tir_low=STD_TIR_LOW, tir_high=STD_TIR_HIGH,
                    vahy=_vahy_rd)["tir"], 1),  # B21.1: časem
                "night_stats": night_stats, "day_stats": day_stats,
                "late_evening_stats": late_evening_stats,  # ⭐ B20.2
                "missed_bolus": {"total_meals": total_meals, "missed_count": missed_count,
                                 "missed_pct": missed_pct, "events": missed_list},
                "heatmap_data": heatmap, "heatmap_patterns": _calc_heatmap_patterns(heatmap),
                "tar_clusters": _detect_tar_clusters(heatmap, tir_high=_tir_high),  # M231
                "isf_timeline": isf_timeline_data,
                "basal_bolus": {"basal_ratio": basal_ratio, "bolus_ratio": bolus_ratio,
                                "status": basal_status,
                                "meal_bolus_count": meal_bolus_count,
                                "correction_bolus_count": correction_bolus_count,
                                "correction_ratio": correction_ratio,
                                "correction_avg_u": correction_avg_u,
                                "correction_success_rate": corr_success_rate,
                                "correction_excluded_due_to_meal": corr_excluded_meal,
                                "correction_overshoot_count": corr_overshoot},
                "engagement_stats": eng,
                "weekday_weekend": ww,
                "hypo_risk_blocks": _hypo_risk_blocks_v,  # AUD8-015 (spocteno vyse mimo loop)
                "tar_risk_blocks": _tar_risk_blocks_v,  # M228 (AUD8-015)
                # M235/M251: Meal data quality — 4-level system
                "meal_quality": {
                    "meal_days_pct": round((days - zero_meal_days) / days * 100, 1) if days > 0 else 0.0,
                    "meal_quality_low": (zero_meal_days / days) > 0.40 if days > 0 else False,
                    "quality_level": (
                        "critical" if days > 0 and (days - zero_meal_days) / days * 100 < 50 else
                        "low" if days > 0 and (days - zero_meal_days) / days * 100 < 60 else
                        "acceptable" if days > 0 and (days - zero_meal_days) / days * 100 < 80 else
                        "good"
                    ) if days > 0 else "critical",
                },
                # M194: data quality HR/Stress coverage
                "dq_hr_days_pct": round(_hr_days / days * 100, 1) if days > 0 else 0.0,
                "dq_stress_days_pct": round(_stress_days / days * 100, 1) if days > 0 else 0.0,
                # M196: data quality Steps/Sleep coverage
                "dq_steps_days": _steps_days,
                "dq_sleep_nights": _sleep_nights,
                "dq_yesterday_sleep_missing": _yesterday_sleep == 0,  # M215
                # ⭐ 18. 9. 2026: proveniencia odpovídá REALITĚ. Dřív tu stálo
                # natvrdo „garmin_realtime_readings" / „max_cumulative_per_day",
                # což po přechodu na resolver přestalo platit (dny umí dodat
                # i Health Connect). ⛔ Nepravdivá proveniencia je horší než
                # žádná — podle ní se hledá, odkud číslo je.
                "steps_source": _steps_cov_source or "none",
                "steps_method": "wearable_source_priority.resolve_daily",
                # M330: slouceny zdroj (Oura → Garmin → HC); primarni = nejcastejsi
                "sleep_source": _sleep_primary_source,
                "sleep_method": "merged_oura_garmin_hc",
                # M195: eating window
                "eating_window": ew}
    # PERF-FIX 2026-07: kooperativni cancellation — pokud klient (nginx za 504)
    # odpojil spojeni, nema smysl pocitat drahy advanced blok. Kontrola je mezi
    # hlavnimi sekcemi (nemeni zadny vystup — jen preskoci praci pro mrtve spojeni).
    # L-05: request=None (interni/HTML cesta) → kontrola se preskakuje.
    if request is not None and await request.is_disconnected():
        raise asyncio.CancelledError()
    # ⛔ GB-REP-HYPOEV (2026-08-28): `hypo_ev` se plni AZ v bloku nize
    # (`len(values) > 10`), ale cte se JESTE JEDNOU o ~1300 radku niz, MIMO
    # ten blok — M302 GlucoBite Wellness Score (`hypo_events=hypo_ev`).
    # Pri <= 10 senzorovych ctenich v obdobi tedy CELY builder padal na
    #     UnboundLocalError: cannot access local variable 'hypo_ev'
    # → HTTP 500 na /export/report-data i na verejne HTML strance reportu.
    # Nebyla to hypoteticka vetev: staci odhlaseny CGM zdroj po vymene
    # telefonu, prvni dny noveho uzivatele nebo 14 dni bez senzoru — a pacient
    # prijde k lekarce BEZ PODKLADU. Prazdny seznam = „zadna hypoglykemie
    # nedetekovana", coz je nad prazdnymi daty spravna (a bezpecna) odpoved:
    # Wellness Score si komponentu hypo dopocita jako „zadny den s hypo"
    # a zbytek reportu vidi stejne prazdno jako u vsech ostatnich sekci.
    # ⚠️ Kdyz sem pribude dalsi promenna z bloku nize, musi mit default TADY.
    hypo_ev: list = []
    if values and len(values) > 10:
        advanced["modd"] = await _cpu(calculate_modd, cgm_rows)  # AUD8-015
        # REFACTOR 2026-06 (repoint glucose_stats): LBGI/HBGI přes gs (ekvivalentní, viz pozn. u smazaného def).
        lbgi, hbgi = gs.calculate_lbgi_hbgi(values)
        advanced["lbgi"] = lbgi
        advanced["hbgi"] = hbgi
        # AUDIT-FIX 2026-07 (kap. 3): ADRR dle Kovatchev 2006 (průměr denních
        # max LR + max HR přes dny s >=3 čteními) — dřív chybně
        # LBGI+HBGI (nesrovnatelné s publikovanými prahy 0-19/20-40/>=40).
        # TZ-PACIENT (2026-09-22): dny se řežou v zóně PACIENTA, ne natvrdo
        # v Praze — stejný `_report_tz()` jako AGP, denní TIR i TDD v tomhle
        # buildu. ⛔ Report nesmí mít dvě různé definice dne.
        _adrr_res = gs.adrr(cgm_rows, tz=_report_tz())
        advanced["adrr"] = _adrr_res["adrr"] if _adrr_res["adrr"] is not None else 0.0
        advanced["adrr_n_days"] = _adrr_res["n_days"]
        advanced["adrr_category"] = _adrr_res["category"]
        # M188: CONGA(n) — intra-denní variabilita
        # PERF-FIX 2026-07: ts_list predpocitan jednou, sdilen 3 volanimi (bisect).
        _conga_ts = [r.timestamp for r in cgm_rows]
        # AUD8-015: vsechny tri CONGA v JEDNOM prechodu do vlakna (usetri dva
        # prehozeni kontextu; vysledek i poradi volani beze zmeny).
        _c1, _c2, _c4 = await _cpu(
            lambda: [_calc_conga(cgm_rows, _n, ts_list=_conga_ts) for _n in (1, 2, 4)])
        advanced["conga"] = {
            "conga_1": _c1["conga_value"],
            "conga_2": _c2["conga_value"],
            "conga_4": _c4["conga_value"],
            "n_pairs_1": _c1["n_pairs"],
            "n_pairs_2": _c2["n_pairs"],
            "n_pairs_4": _c4["n_pairs"],
        }
        # ⭐ B20.2: tentýž výstup jako noční okna výš (jedna definice, jeden výpočet).
        hypo_ev = _hypo_ev_okna  # AUD8-015
        advanced["hypo_events"] = hypo_ev
        advanced["hypo_count"] = len(hypo_ev)
        advanced["hypo_nocturnal"] = sum(1 for e in hypo_ev if e["nocturnal"])
        # ⭐ B20.8 (3. 10. 2026, B18.3, NOC-SKIP-02): „L2" = počet UDÁLOSTÍ
        # pod 3,0 (každá ≥ 15 min souvisle, `cgm_epizody.epizody_hypo_uroven2`)
        # — totéž číslo jako seznam událostí, frekvence L2 i noční karta.
        # 🪤 Dřív počet epizod pod 3,9 s úrovní 2 uvnitř (dvě události pod 3,0
        # v jedné epizodě = „1×", seznam událostí by ukázal 2).
        advanced["hypo_events_l2"] = _udalosti_l2
        advanced["hypo_level2"] = len(_udalosti_l2)
        advanced["avg_hypo_duration"] = round(pystats.mean(
            e["duration_min"] for e in hypo_ev), 1) if hypo_ev else 0.0
        advanced["hypo_nadir"] = min(e["nadir"] for e in hypo_ev) if hypo_ev else None
        # ⭐ B20.4 (M-109, 2. 10. 2026): „hypo za týden MĚŘENÍ" = epizody (B20.1)
        # ÷ ZMĚŘENÝ čas (pokrytí časem B21.2 × dny) × 7. Dřív ÷ celé období ⇒
        # při polovičním pokrytí poloviční frekvence. Cíle „ADA 2026 < 1/týden"
        # a „L2 < 0,1/týden" SMAZÁNY bez náhrady (ADA dává cíle v % času, ne
        # v počtu epizod) — klíče `rate_target` / `l2_rate_target` pryč.
        # Pod 70 % pokrytí ⇒ `orientacni` (report napíše „orientační").
        advanced["hypo_stats"] = hypo_frekvence_za_tyden_mereni(
            len(hypo_ev), advanced["hypo_level2"], days,
            float(cgm.sensor_active_percent or 0.0))
        # M177: hypo fall stats
        _fall_rates = [e["rate_of_fall"] for e in hypo_ev if e.get("rate_of_fall") is not None]
        advanced["hypo_fall_stats"] = {
            "rapid_fall_count": sum(1 for e in hypo_ev if e.get("fall_type") == "rapid"),
            "avg_rate_of_fall": round(pystats.mean(_fall_rates), 3) if _fall_rates else None,
            "has_rate_data": bool(_fall_rates),
        }
        # M183: Recovery time per hypo event — ⭐ D1-1 (3. 10. 2026): stará
        # `recovery_time_min` (od nadiru) se dál počítá JEN do dat (zpětná
        # kompatibilita API, `nadir_offset_min`); report ji ⛔ nečte.
        _add_recovery_times(hypo_ev, cgm_rows)
        # ⭐ D1-1 (N3-B20.6-2): průměr / max / rozložení z JEDNÉ definice
        # `zotaveni_min` (B20.6: začátek epizody → potvrzený konec);
        # „konec nepozorován" do průměru ⛔ nepatří, počítá se zvlášť.
        advanced["hypo_recovery_stats"] = statistika_zotaveni_d1(hypo_ev)
        # ⭐ K2: příhody, u kterých STARÁ metrika neznala dobu (mezera v CGM
        # > RECOVERY_MAX_GAP_MIN) — jen data (DB test K2), report nečte.
        advanced["hypo_recovery_stats"]["unknown_gap_count"] = sum(
            1 for e in hypo_ev if e.get("recovery_unknown_gap"))
        # M180: IOB 2h before each hypo event
        for _ev in hypo_ev:
            _hypo_start = datetime.fromisoformat(_ev["start"])
            _iob_check_t = _hypo_start - timedelta(hours=2)
            _iob_q = await db.execute(
                select(IOBTimeline.iob_value)
                .where(IOBTimeline.user_id == current_user.id,
                       IOBTimeline.timestamp >= _iob_check_t - timedelta(minutes=15),
                       IOBTimeline.timestamp <= _iob_check_t + timedelta(minutes=15))
                .order_by(func.abs(func.extract("epoch", IOBTimeline.timestamp - _iob_check_t)))
                .limit(1))
            _iob_val = _iob_q.scalar()
            _ev["iob_2h_before"] = round(float(_iob_val), 2) if _iob_val is not None else None
            # ⭐ B24.4 (3. 10. 2026, M-122): aktivní inzulin V OKAMŽIKU začátku
            # hypa (hlavní údaj souvislostí); 2 h před zůstává jako doplněk.
            # Nejbližší záznam ±15 min; žádný ⇒ None (neznámé ≠ 0, DK11).
            _iob_q0 = await db.execute(
                select(IOBTimeline.iob_value)
                .where(IOBTimeline.user_id == current_user.id,
                       IOBTimeline.timestamp >= _hypo_start - timedelta(minutes=15),
                       IOBTimeline.timestamp <= _hypo_start + timedelta(minutes=15))
                .order_by(func.abs(func.extract("epoch", IOBTimeline.timestamp - _hypo_start)))
                .limit(1))
            _iob_val0 = _iob_q0.scalar()
            _ev["iob_pri_zacatku"] = round(float(_iob_val0), 2) if _iob_val0 is not None else None
        # M180+M186: Stacking risk with dynamic threshold
        advanced["stacking_stats"] = await _calc_stacking_stats(
            current_user.id, db, rapid, insulin.avg_rapid_daily)
        # ⭐ V3-2 (V3-B Předat 2, V5-C): ISF pro Overcorrection
        # z `isf_service.odhad_isf` (tentýž odhad jako návrh dávky a ISF sekce
        # reportu, k okamžiku konce období), ⛔ ne průměr snímků
        # `isf_estimates` (`isf_timeline_data`). Chyba odhadu ⛔ neshodí report.
        # ⭐ B24.3/B24.4 (3. 10. 2026): TENTÝŽ odhad jako ISF sekce (počítá se
        # jednou výš) a bez ISF se pravidlo „korekce před hypem" ⛔ nepoužije
        # (🪤 dřív záloha 0,85).
        _isf_odhad_rc = _isf_odhad_rd
        _rc_tz = _report_tz_var.get()

        def _isf_rc(_e):
            try:
                _ts = datetime.fromisoformat(_e["start"])
            except (KeyError, TypeError, ValueError):
                return None
            return _isf_report_pro_udalost(_isf_odhad_rc, _ts, _rc_tz)

        # M186/M191: Root cause classification for each hypo event
        await _add_hypo_root_cause(
            hypo_ev, db, current_user.id,
            advanced["stacking_stats"]["threshold_used"],
            isf_pro_udalost=_isf_rc)
        # ⭐ B25.3 (3. 10. 2026, M-127): ranní vzestup 3:00 → probuzení, jen dny
        # bez jídla / rychlé dávky / záchrany v okně a bez nočního hypa (B20.1).
        # Jedno okno pro vzorec, souvislost TAR, korelaci se spánkem i text.
        # Chyba načtení událostí / probuzení ⛔ neshodí report: bez událostí by
        # se dny NEVYLOUČILY ⇒ při chybě se ranní vzestup nepočítá vůbec.
        try:
            from models.rescue_event import RescueEvent as _RE253
            _rv_meals = [r[0] for r in (await db.execute(
                select(MealEvent.timestamp).where(
                    MealEvent.user_id == current_user.id,
                    MealEvent.deleted_at.is_(None),
                    MealEvent.timestamp >= period_from - timedelta(days=1),
                    MealEvent.timestamp < period_to))).fetchall()]
            _rv_rescue = [r[0] for r in (await db.execute(
                select(_RE253.timestamp).where(
                    _RE253.user_id == current_user.id,
                    _RE253.is_deleted == False,  # noqa: E712
                    _RE253.timestamp >= period_from - timedelta(days=1),
                    _RE253.timestamp < period_to))).fetchall()]
            _rv_udalosti = _rv_meals + _rv_rescue + [d.timestamp for d in rapid]
            _rv_hypa = []
            for _e253 in hypo_ev:
                try:
                    _rv_hypa.append(datetime.fromisoformat(_e253["start"]))
                except (KeyError, TypeError, ValueError):
                    pass
            try:
                _rv_prob = await casy_probuzeni(
                    db, current_user.id, to_local(period_from).date(),
                    to_local(period_to).date())
            except Exception as _e253p:
                _rv_prob = {}
                _record_degraded(_degraded_sections, "cas_probuzeni", _e253p)
            advanced["dawn"] = await _cpu(
                ranni_vzestup, cgm_rows, _rv_udalosti, _rv_prob, _rv_hypa)
        except Exception as _e253:
            advanced["dawn"] = {}
            _record_degraded(_degraded_sections, "ranni_vzestup", _e253)
        # M230/M245: TAR episode detection + root cause (contextual threshold)
        # ⭐ B20.5 (3. 10. 2026, M-123): DVĚ měřítka — mezinárodní (> 10,0
        # ≥ 15 min, hlavní, z něj počty a hodnocení) + „nad cílem pacienta"
        # (> horní mez ≥ 15 min, doplněk bez hodnocení; při horní mezi 10,0
        # jen jedna sada). Souvislosti (B20.5 + B31.2) pro obě sady jedním
        # prefetchem.
        _tar_ep, _tar_ep_cil = hyper_epizody_dve_meritka(cgm_rows, _tir_high)
        await _add_tar_root_cause(_tar_ep + (_tar_ep_cil or []), db,
                                  current_user.id, cgm_rows,
                                  advanced["dawn"], tir_high=_tir_high,
                                  period_to=period_to)  # ⭐ D1-5
        advanced["tar_episodes"] = _tar_ep
        advanced["tar_episodes_cil"] = _tar_ep_cil
        advanced["tar_episodes_cil_hranice"] = (_tir_high if _tar_ep_cil is not None
                                                else None)
        # M222: Dawn phenomenon × deep sleep correlation
        # ⭐ B25.3: TÉŽ okno jako ranní vzestup (`po_dnech`), ne 06–08 × 02–04.
        # ⭐ R-2 a (majitel 3. 11. 2026): spánek jen za UZAVŘENÉ dny (včera).
        advanced["dawn_sleep_corr"] = await _compute_dawn_sleep_correlation(
            current_user.id, db, cgm_rows, period_from,
            _today_local.date() - timedelta(days=1),
            vzestup_po_dnech=(advanced.get("dawn") or {}).get("po_dnech") or {})
        # M150i: Stress×CGM + Wellness
        advanced["stress_cgm"] = await calc_stress_cgm_corr(current_user.id, db, period_from)
        ws = await calc_wellness_scores(current_user.id, db, period_from, period_to)
        advanced["wellness_scores"] = ws
        advanced["red_flag_count"] = sum(1 for w in ws if w["is_red_flag"])
        advanced["red_flag_days"] = [w["date"] for w in ws if w["is_red_flag"]]

        # ⭐ CL-NEW-04: nevyhodnocené dny (pokrytí CGM < 70 %) ⛔ nejsou ani
        # „dobré", ani „špatné" — do IR modifikátoru nevstupují.
        advanced["wellness_unavailable_days"] = [
            w["date"] for w in ws if w.get("score") is None]
        # M181: Insulin Resistance Modifier — TDD/MealAUC normalization
        good_days = [w for w in ws if w.get("score") is not None and w["score"] >= 60]
        bad_days = [w for w in ws if w.get("score") is not None and w["score"] < 60]
        # ⭐ B24.5 (3. 10. 2026, M-125, varianta B — rozhodnutí 11.5): zůstává
        # jako 🔬 PRŮZKUMNÝ ukazatel „Inzulin ve dnech s nižším Wellness skóre"
        # (interní ukazatel GlucoBite). Dny jídel v ZÓNĚ PACIENTA (`to_local`,
        # stejná zóna jako TDD a skóre; 🪤 dřív `_me_ts.date()` = UTC ⇒ pozdní
        # večeře 0:30 patřila k předchozímu dni). Skupina < IR_MIN_DNI_B245
        # dní ⇒ „málo dat" místo čísla. Jen dny s daty (≥ 70 %, skóre None se
        # nepočítá — CL-NEW-04). ⏭️ „Úplné dny inzulinu" (B14.1) zatím ne —
        # B14.1 v noci 3. 10. nesmí (strop G2), viz NOC-PRESKOCENO.
        ir_data = {"ir_modifier": None, "ir_modifier_note": None,
                   "good_days_avg_tdd": None, "bad_days_avg_tdd": None,
                   "good_days_count": len(good_days), "bad_days_count": len(bad_days),
                   "ir_method": None, "raw_tdd_good": None, "raw_tdd_bad": None,
                   "pruzkumne": True, "min_dni": IR_MIN_DNI_B245,
                   "good_days_used": None, "bad_days_used": None}
        if len(good_days) >= IR_MIN_DNI_B245 and len(bad_days) >= IR_MIN_DNI_B245:
            good_dates = {w["date"] for w in good_days}
            bad_dates = {w["date"] for w in bad_days}
            dtdd_all = {str(d["date"]): d["tdd"] for d in insulin.daily_tdd}
            good_tdds = [dtdd_all[d] for d in good_dates if d in dtdd_all]
            bad_tdds = [dtdd_all[d] for d in bad_dates if d in dtdd_all]
            # Query daily Meal AUC sums for normalization
            _mr_auc_r = await db.execute(
                select(MealResponse.auc_value, MealEvent.timestamp)
                .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
                .where(MealResponse.user_id == current_user.id,
                       MealResponse.is_clean == True,  # noqa: E712
                       MealResponse.auc_value.isnot(None),
                       # L-01: perioda podle času jídla, ne calculated_at
                       MealEvent.timestamp >= period_from,
                       MealEvent.timestamp < period_to,
                       MealEvent.deleted_at.is_(None))
            )
            # ⭐ B24.5: den jídla v zóně pacienta (dřív UTC datum).
            _daily_meal_auc = denni_auc_jidel_b245(_mr_auc_r.fetchall())
            # Try AUC-normalized efficiency: TDD / total_meal_auc per day
            _good_eff = [dtdd_all[d] / _daily_meal_auc[d]
                         for d in good_dates if d in dtdd_all and _daily_meal_auc.get(d, 0) > 0]
            _bad_eff = [dtdd_all[d] / _daily_meal_auc[d]
                        for d in bad_dates if d in dtdd_all and _daily_meal_auc.get(d, 0) > 0]
            if len(_good_eff) >= IR_MIN_DNI_B245 and len(_bad_eff) >= IR_MIN_DNI_B245:
                ir_data["good_days_used"] = len(_good_eff)
                ir_data["bad_days_used"] = len(_bad_eff)
                _g_eff_avg = pystats.mean(_good_eff)
                _b_eff_avg = pystats.mean(_bad_eff)
                if _g_eff_avg > 0:
                    ir_data["ir_modifier"] = round((_b_eff_avg / _g_eff_avg - 1) * 100, 1)
                ir_data["ir_method"] = "tdd_per_meal_auc"
                ir_data["raw_tdd_good"] = round(pystats.mean(good_tdds), 1) if good_tdds else None
                ir_data["raw_tdd_bad"] = round(pystats.mean(bad_tdds), 1) if bad_tdds else None
                ir_data["good_days_avg_tdd"] = ir_data["raw_tdd_good"]
                ir_data["bad_days_avg_tdd"] = ir_data["raw_tdd_bad"]
            elif len(good_tdds) >= IR_MIN_DNI_B245 and len(bad_tdds) >= IR_MIN_DNI_B245:
                # Fallback to TDD method (⭐ B24.5: i tady ≥ 5 dní v každé skupině)
                ir_data["good_days_used"] = len(good_tdds)
                ir_data["bad_days_used"] = len(bad_tdds)
                g_avg = pystats.mean(good_tdds)
                b_avg = pystats.mean(bad_tdds)
                ir_data["good_days_avg_tdd"] = round(g_avg, 1)
                ir_data["bad_days_avg_tdd"] = round(b_avg, 1)
                ir_data["raw_tdd_good"] = round(g_avg, 1)
                ir_data["raw_tdd_bad"] = round(b_avg, 1)
                if g_avg > 0:
                    ir_data["ir_modifier"] = round((b_avg / g_avg - 1) * 100, 1)
                ir_data["ir_method"] = "tdd_fallback"
                ir_data["ir_modifier_note"] = "Normalizace na Meal AUC není dostupná — použit TDD"
            else:
                # ⭐ B24.5: málo dní s dávkou / AUC ⇒ „málo dat", ⛔ žádné číslo.
                ir_data["ir_modifier_note"] = "malo_dat"
        else:
            ir_data["ir_modifier_note"] = "malo_dat"  # ⭐ B24.5: < 5 dní ve skupině
        advanced["ir_modifier_data"] = ir_data

        # M150j: Meal AUC ranking + M156: Effective ICR
        mar = await db.execute(
            select(MealResponse)
            .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
            .where(MealResponse.user_id == current_user.id,
                   # L-01: perioda podle času jídla, ne calculated_at
                   MealEvent.timestamp >= period_from,
                   MealEvent.timestamp < period_to,
                   MealEvent.deleted_at.is_(None),
                   MealResponse.is_clean == True,  # noqa: E712
                   MealResponse.auc_value.isnot(None),
                   # ⭐ C13 (V3-A 2026-09): žebříček jen z oken s pokrytím
                   # CGM ≥ prahu — jinak „vyhraje" jídlo, u kterého chybí data.
                   *_meal_coverage_ok())
            .order_by(MealResponse.auc_value.desc()).limit(10))
        # M179: MIDI fix — pre-fetch all relevant boluses, assign each dose to exactly
        # one meal event (nearest within ±60min; ties → earlier meal wins)
        mr_list = mar.scalars().all()
        meal_ev_pairs: list = []
        for mr in mr_list:
            me = await db.execute(select(MealEvent).where(MealEvent.id == mr.meal_event_id))
            meal = me.scalar()
            if meal:
                meal_ev_pairs.append((mr, meal))
        meal_bolus_map: dict[int, list] = {meal.id: [] for _, meal in meal_ev_pairs}
        meal_has_nearby: set[int] = set()
        if meal_ev_pairs:
            all_ts = [meal.timestamp for _, meal in meal_ev_pairs]
            dose_r = await db.execute(
                select(InsulinDose.id, InsulinDose.timestamp, InsulinDose.amount)
                .where(InsulinDose.user_id == current_user.id,
                       InsulinDose.is_deleted == False,  # noqa: E712
                       InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                       InsulinDose.insulin_type == "rapid",
                       InsulinDose.timestamp >= min(all_ts) - timedelta(hours=1),
                       InsulinDose.timestamp <= max(all_ts) + timedelta(hours=1))
                .order_by(InsulinDose.timestamp))
            for dose in dose_r.fetchall():
                best_mid = None
                best_secs = float("inf")
                best_meal_ts = None
                for _, meal in meal_ev_pairs:
                    diff_s = abs((dose.timestamp - meal.timestamp).total_seconds())
                    if diff_s <= 3600:
                        meal_has_nearby.add(meal.id)
                        if diff_s < best_secs or (diff_s == best_secs and meal.timestamp < best_meal_ts):
                            best_secs = diff_s
                            best_mid = meal.id
                            best_meal_ts = meal.timestamp
                if best_mid is not None:
                    meal_bolus_map[best_mid].append(dose.amount)
        # Sprint 10 E: for each meal_event, pull the concrete paired doses
        # (insulin_doses.meal_event_id) so the report can show the full
        # chain — e.g. "8U fiasp (pre-bolus 10min) + 12U fiasp (+60min)".
        # Proximity matching above still feeds bolus_u / effective_icr to
        # keep backward compatibility with pre-Sprint-10 reports.
        if meal_ev_pairs:
            _meal_ids = [meal.id for _, meal in meal_ev_pairs]
            linked_r = await db.execute(
                select(
                    InsulinDose.meal_event_id,
                    InsulinDose.amount,
                    InsulinDose.timestamp,
                    InsulinDose.insulin_subtype,
                ).where(
                    InsulinDose.user_id == current_user.id,
                    InsulinDose.is_deleted == False,  # noqa: E712
                    InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                    InsulinDose.insulin_type == "rapid",
                    InsulinDose.meal_event_id.in_(_meal_ids),
                ).order_by(InsulinDose.timestamp.asc())
            )
            linked_map: dict[int, list] = {mid: [] for mid in _meal_ids}
            for row in linked_r.fetchall():
                linked_map.setdefault(row.meal_event_id, []).append(row)
        else:
            linked_map = {}

        def _format_dose_chain(meal_ts, linked_rows) -> str:
            if not linked_rows:
                return "—"
            parts: list[str] = []
            for r in linked_rows:
                offset_min = round(
                    (r.timestamp - meal_ts).total_seconds() / 60
                )
                if offset_min < -5:
                    timing = f"pre-bolus {abs(offset_min)}min"
                elif offset_min <= 5:
                    timing = "p\u0159i j\u00EDdle"
                else:
                    timing = f"+{offset_min}min"
                subtype = r.insulin_subtype or "rapid"
                parts.append(f"{r.amount:.1f}U {subtype} ({timing})")
            return " + ".join(parts)

        ranking = []
        for mr, meal in meal_ev_pairs:
            assigned = meal_bolus_map.get(meal.id, [])
            bolus_u = round(sum(assigned), 1) if assigned else None
            bolus_count = len(assigned)
            # AUDIT-FIX 2026-06 2.3: metrika sjednocena na "inzulin na porci"
            # (bolus_u / portion_value, U na pseudojednotku porce). Puvodni
            # portion_value / bolus_u byla INVERZNI vuci footnote v reportu
            # (vysoke cislo ma znamenat vice inzulinu = hure kompenzovatelne).
            # Jidla s bolus_u == 0/None → None (vyrazena z rankingu).
            insulin_per_portion = (
                round(bolus_u / meal.portion_value, 2)
                if bolus_u and bolus_u > 0 and meal.portion_value and meal.portion_value > 0
                else None
            )
            effective_icr = insulin_per_portion  # alias pro zpetnou kompatibilitu klicu
            auc_val = mr.auc_value
            icr_quality = None
            if bolus_u and auc_val is not None:
                icr_quality = "good" if auc_val < 200 else "moderate" if auc_val <= 500 else "poor"
            shared_bolus = (meal.id in meal_has_nearby) and (not assigned)
            # Sprint 10 E: use the server-side pairing when available,
            # fall back to the proximity-computed bolus_u summary so
            # legacy data still renders something.
            linked_rows = linked_map.get(meal.id, [])
            doses_text = _format_dose_chain(meal.timestamp, linked_rows)
            linked_count = len(linked_rows)
            ranking.append({"meal_name": meal.meal_name_snapshot, "auc_value": round(auc_val, 1),
                            "peak_value": round(mr.peak_value, 2) if mr.peak_value else None,
                            "peak_time_min": mr.peak_time_min, "bolus_timing_min": mr.bolus_timing_min,
                            "timestamp": meal.timestamp.strftime("%d.%m.%Y"),
                            "bolus_u": bolus_u, "bolus_count": bolus_count,
                            "effective_icr": effective_icr, "icr_quality": icr_quality,
                            "insulin_per_portion": insulin_per_portion,  # AUDIT-FIX 2026-06 2.3
                            "shared_bolus": shared_bolus,
                            # Sprint 10 E
                            "doses_text": doses_text,
                            "linked_dose_count": linked_count})
        advanced["meal_auc_ranking"] = ranking
        # ⭐ V3-1 (V5-C): kolik jídel z období vypadlo ze žebříčku kvůli pokrytí.
        advanced["meal_auc_ranking_excluded_low_coverage"] = (
            await _pocet_jidel_pod_pokrytim(
                db, current_user.id, period_from, period_to))

        # Sprint 12: average rapid dose per meal category over the report
        # window. Uses Sprint 10 pairing (insulin_doses.meal_event_id) —
        # unpaired doses (corrections / free IOB) are naturally excluded.
        # Meals without a category fall under "Ostatní".
        # Sprint 14 FIX-1: same GROUP BY COALESCE crash as the
        # /statistics/meal-dose-stats endpoint — folded NULL → "Ostatní"
        # in Python instead of the SQL.
        meal_dose_r = await db.execute(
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
                MealEvent.timestamp >= period_from,
                MealEvent.timestamp < period_to,  # D2: half-open [from, to)
                InsulinDose.insulin_type == "rapid",
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            )
            .group_by(MealCategory.name)
            .order_by(func.avg(InsulinDose.amount).desc())
        )
        meal_dose_by_category = []
        for row in meal_dose_r.fetchall():
            meal_dose_by_category.append({
                "category": row.category or "Ostatn\u00ED",
                "meal_count": int(row.meal_count or 0),
                "avg_dose": round(float(row.avg_dose) if row.avg_dose is not None else 0.0, 1),
                "min_dose": round(float(row.min_dose) if row.min_dose is not None else 0.0, 1),
                "max_dose": round(float(row.max_dose) if row.max_dose is not None else 0.0, 1),
                "total_insulin": round(float(row.total_insulin) if row.total_insulin is not None else 0.0, 1),
            })
        advanced["meal_dose_by_category"] = meal_dose_by_category

        # M175/M223: Meal aggregates — 90-day historical per meal_name + success rate
        advanced["meal_aggregates"] = await _calc_meal_aggregates(
            current_user.id, db, period_to, tir_high=_tir_high)
        # ⭐ V3-1 (V5-C): totéž pro 90denní přehled (stejné okno jako agregace).
        # `meal_aggregates` je seznam ⇒ počet jako sourozenecký klíč.
        advanced["meal_aggregates_excluded_low_coverage"] = (
            await _pocet_jidel_pod_pokrytim(
                db, current_user.id, period_to - timedelta(days=90), period_to))

        # M173: PPG stats — all clean meal responses (not just top 10)
        ppg_mr_r = await db.execute(
            select(MealResponse)
            .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
            .where(MealResponse.user_id == current_user.id,
                   # L-01: perioda podle času jídla, ne calculated_at
                   MealEvent.timestamp >= period_from,
                   MealEvent.timestamp < period_to,
                   MealEvent.deleted_at.is_(None)))
        advanced["ppg_stats"] = _calc_ppg_stats(ppg_mr_r.scalars().all())

        # M150n: Bolus timing histogram
        timing_result = await db.execute(
            select(MealResponse.bolus_timing_min)
            .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
            .where(MealResponse.user_id == current_user.id,
                   # L-01: perioda podle času jídla, ne calculated_at
                   MealEvent.timestamp >= period_from,
                   MealEvent.timestamp < period_to,
                   MealEvent.deleted_at.is_(None),
                   MealResponse.bolus_timing_min.isnot(None)))
        timing_values = [r[0] for r in timing_result.fetchall()]
        if timing_values:
            buckets = {"very_early": 0, "early": 0, "optimal": 0, "with_meal": 0, "late": 0, "very_late": 0}
            for t in timing_values:
                if t < -30: buckets["very_early"] += 1
                elif t < -15: buckets["early"] += 1
                elif t < 0: buckets["optimal"] += 1
                elif t < 10: buckets["with_meal"] += 1
                elif t < 30: buckets["late"] += 1
                else: buckets["very_late"] += 1
            # ⭐ B25.4 (3. 10. 2026, M-129): jen časové koše, ⛔ „optimal_pct"
            # (hodnocení „X % ideálních"). Klíče košů zůstávají (JSON tvar);
            # `pred_jidlem_pct` = popis: podíl bolusů s časem < 0 (před jídlem).
            advanced["bolus_timing"] = {
                "buckets": buckets, "avg_min": round(sum(timing_values) / len(timing_values), 1),
                "count": len(timing_values),
                "pred_jidlem_pct": round(
                    sum(1 for t in timing_values if t < 0) / len(timing_values) * 100, 1),
            }

        # ⭐ B25.4 (3. 10. 2026, M-129): popis „po snídani" pro text TAR bloku
        # „Ráno" (místo „možné příčiny"). Čisté odezvy jídel s pokrytím CGM;
        # chyba ⛔ neshodí report (blok pak napíše jen „probrat s lékařem").
        try:
            _ps_r = await db.execute(
                select(MealEvent.timestamp, MealResponse.peak_value,
                       MealResponse.peak_time_min)
                .select_from(MealResponse)
                .join(MealEvent, MealResponse.meal_event_id == MealEvent.id)
                .where(MealResponse.user_id == current_user.id,
                       MealEvent.timestamp >= period_from,
                       MealEvent.timestamp < period_to,
                       MealEvent.deleted_at.is_(None),
                       MealResponse.is_clean == True,  # noqa: E712
                       *_meal_coverage_ok()))
            advanced["po_snidani"] = po_snidani_popis(
                [(r[0], r[1], r[2]) for r in _ps_r.fetchall()])
        except Exception as _e_b254:
            advanced["po_snidani"] = None
            _record_degraded(_degraded_sections, "po_snidani", _e_b254)

        # M265: Bolus Assistant stats (from meal_protocols + bolus_suggestions)
        try:
            from models.bolus_suggestion import BolusSuggestion
            from models.meal_protocol import MealProtocol as MP265
            # ⭐ R18 (V3-A 2026-09): + HORNÍ MEZ období (half-open jako celý
            # report). Dřív bez ní ⇒ do „období" padaly i dnešní návrhy/jídla.
            _bs_r = await db.execute(
                select(BolusSuggestion)
                .where(BolusSuggestion.user_id == current_user.id,
                       BolusSuggestion.created_at >= period_from,
                       BolusSuggestion.created_at < period_to)
            )
            _bs_all = _bs_r.scalars().all()
            # MealProtocol.created_at = čas JÍDLA (M261), ne čas vyhodnocení.
            _mp_r = await db.execute(
                select(MP265)
                .where(MP265.user_id == current_user.id,
                       MP265.outcome_evaluated == True,  # noqa: E712
                       MP265.created_at >= period_from,
                       MP265.created_at < period_to)
            )
            _mp_all = _mp_r.scalars().all()
            # ⭐ R18 / R17 + kontrakt V2c-6 (O52, MU03): „nelze posoudit" =
            # `outcome_evaluated True` + `success NULL` ⇒ ⛔ NENÍ neúspěch a
            # ⛔ nejde do jmenovatele. Úspěšnost = úspěšná / VYHODNOCENÁ
            # (success is not None); žádné vyhodnocené ⇒ None = „nevyhodnoceno"
            # (⛔ ne 0 %). Číslo je „úspěšnost vyhodnocených jídel v období"
            # (rozhodnutí sekce 5 / REPORT-FIX FIX4) — ⛔ BEZ vazby na asistenta:
            # protokoly se s návrhy nepárují, takže to NENÍ „úspěšnost návrhů".
            _mp_scored = [p for p in _mp_all if p.success is not None]
            _mp_ok = sum(1 for p in _mp_scored if p.success)
            _meal_rate = (round(_mp_ok / len(_mp_scored) * 100, 1)
                          if _mp_scored else None)
            _bs_with_actual = [b for b in _bs_all if b.actual_dose is not None]
            _overrides = [b.override_amount for b in _bs_with_actual if b.override_amount is not None]
            # Pizza efekt v reportu MUSÍ rozlišovat zdroj (2026-08-07):
            # „appka to naměřila" a „pacient to sám uvedl" jsou pro lékaře
            # dvě různá tvrzení. Historické řádky mají `..._source = NULL` —
            # čtou se jako 'detected', protože jiný zdroj tehdy neexistoval.
            _pizza_meals = set()
            _pizza_meals_declared = set()
            for b in _bs_all:
                if b.delayed_absorption and b.meal_id:
                    _pizza_meals.add(b.meal_id)
                    if getattr(b, "delayed_absorption_source", None) == "declared":
                        _pizza_meals_declared.add(b.meal_id)
            # Confidence breakdown
            _conf_counts = {}
            for b in _bs_all:
                c = b.confidence or "unknown"
                _conf_counts[c] = _conf_counts.get(c, 0) + 1
            advanced["bolus_assistant"] = {
                "total_suggestions": len(_bs_all),
                "confirmed": len(_bs_with_actual),
                "avg_override": round(pystats.mean(_overrides), 1) if _overrides else None,
                # ⭐ R18: nové, pravdivě pojmenované klíče (renderer V3-B):
                "meal_success_scope": "evaluated_meals_in_period",
                "meals_evaluated": len(_mp_scored),
                "meals_successful": _mp_ok,
                "meals_not_assessable": len(_mp_all) - len(_mp_scored),
                "meal_success_rate_pct": _meal_rate,
                # ⭐ P4 / V3-6 (⚖️ O154): aliasy `protocols_evaluated` /
                # `protocols_successful` / `success_rate_pct` žily jednu
                # nasazenou verzi (B2) ⇒ pryč. None = nevyhodnoceno.
                "pizza_meal_count": len(_pizza_meals),
                # Z toho jídla, kde příznak stojí VÝHRADNĚ na výroku pacienta
                # (žádný podklad v naměřených protokolech).
                "pizza_meal_count_declared": len(_pizza_meals_declared),
                "confidence_breakdown": _conf_counts,
                # ⭐ M18 / Q9 B (2026-09-25): „přijato 6 U, podáno 8 U (+2 U)“
                # — observed_count / observed_missing_count /
                # observed_differs_count / avg_observed_delta / observed_items.
                # Vykreslení v HTML je v routers/report_html.py (jiný balík).
                **_bolus_observed_summary(_bs_all),
            }
        except Exception as _e265:
            advanced["bolus_assistant"] = None
            logger.warning("bolus_assistant_stats_error", error=str(_e265))

        # M150l: Daily CGM profiles for mini-charts
        # AUDIT-FIX 2026-07 (kap. 2.6): hranice dni = PRAZSKA pulnoc (vzor 1.1).
        # cur_day je aware Europe/Prague; dotazy i x-souradnice (minuty od
        # lokalni pulnoci) pracuji s instanty, date/date_label/day_name jsou
        # prazske. Mini-grafy tak sedi na denni rytmus pacienta a klice "date"
        # odpovidaji M249 per_day (lokalni datum). AUD7-004 (audit Codex #7):
        # denni CGM data pouzivaji STEJNY CGM_SENSOR_ONLY filtr + zdrojovou
        # arbitraz jako headline (drive surova → denni TIR/prumer/coverage/krivka
        # mohly odporovat hlavnimu reportu a zmast lekare).
        daily_profiles = []
        # ⭐ B20.2 (3. 10. 2026, M-107): denní karta „⚠ hypo" podle EPIZODY
        # (`services.cgm_epizody` přes `detect_hypo_events`, B20.1), ne podle
        # jednoho čtení pod 3,9. Epizoda patří dni, kdy ZAČALA (přes půlnoc ⇒
        # den začátku — stejné pravidlo jako noční okna).
        _ep_po_dnech: dict = defaultdict(list)
        for _ev in _hypo_ev_okna:
            try:
                _ep_po_dnech[to_local(datetime.fromisoformat(_ev["start"])).date()].append(_ev)
            except (KeyError, ValueError, TypeError):  # pragma: no cover — obrana
                continue
        cur_day = to_local(period_from).replace(hour=0, minute=0, second=0, microsecond=0)
        _dp_end_local = to_local(period_to)
        # PERF-FIX 2026-07: N+1 odstranena — misto 3 dotazu PER DEN (CGM raw,
        # InsulinDose, IOBTimeline) jeden RANGE dotaz na kazdy zdroj pres
        # [cur_day, _dp_end_local) + bucketovani podle prazskeho data. Interval je
        # presne sjednoceni dennich oken [D 00:00, (D+1) 00:00) (period_to je
        # prazska pulnoc == posledni nxt), takze kazdy zaznam padne do stejne
        # prazske dne jako driv. Dotazy MAJI order_by(timestamp.asc()) a buckety se
        # plni ve stejnem poradi → ddoses/iob_rows per den jsou v IDENTICKEM
        # vzestupnem poradi jako puvodni per-den dotazy → dose_points a iob_points
        # zustavaji beze zmeny. AUD7-004 (audit Codex #7): CGM dotaz NYNI filtruje
        # *CGM_SENSOR_ONLY (source==primary / non-manual/mock, non-calibration,
        # non-deleted) — STEJNY dataset i okno [cur_day, _dp_end_local) jako
        # headline cgm_rows. Denni krivka (cgm_points) i denni metriky
        # (tir_percent/avg_glucose/has_hypo/coverage) tak sedi s hlavnim reportem
        # a nezdvoji body pri Libre+Dexcom (_cgm_primary_var nastaven v headline).
        # CGM GUARD 2026-08 (jediná výjimka z `*CGM_SENSOR_ONLY` v reportu):
        # tenhle dotaz TAHA I podezrele hodnoty (CGM_SENSOR_WITH_SUSPECT) a
        # priznak `quality_flag` si nese s sebou. Duvod:
        #   • VYPOCTY (tir_percent / avg_glucose / has_hypo / coverage) se dole
        #     pocitaji z `_dp_clean` = jen duveryhodne hodnoty → sedi s headline.
        #   • KRIVKA (cgm_points) podezrely usek NEZAHAZUJE, ale vykresli ho
        #     jako MEZERU (y=None → Chart.js s vychozim spanGaps=false caru
        #     prerusi). Kdybychom body jen smazali, Chart.js by pres nekolikahodinovy
        #     vypadek natahl PRIMOU CARU a lekarka by videla „hezky plochy" prubeh
        #     tam, kde ve skutecnosti senzor nemeril. Mezera je pravdiva.
        _dp_cgm_all = (await db.execute(
            select(GlucoseReading.timestamp, GlucoseReading.value,
                   GlucoseReading.quality_flag)
            .where(GlucoseReading.user_id == current_user.id,
                   GlucoseReading.timestamp >= cur_day,
                   GlucoseReading.timestamp < _dp_end_local,
                   *CGM_SENSOR_WITH_SUSPECT)
            .order_by(GlucoseReading.timestamp.asc()))).fetchall()
        _dp_cgm_by_day: dict = defaultdict(list)
        for _r in _dp_cgm_all:
            _dp_cgm_by_day[to_local(_r.timestamp).date()].append(_r)
        _dp_ins_all = (await db.execute(
            select(InsulinDose.timestamp, InsulinDose.amount, InsulinDose.insulin_type)
            .where(InsulinDose.user_id == current_user.id, InsulinDose.is_deleted == False,  # noqa: E712  # SQLAlchemy filtr (viz výše)
                   InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                   InsulinDose.timestamp >= cur_day,
                   InsulinDose.timestamp < _dp_end_local)
            .order_by(InsulinDose.timestamp.asc()))).fetchall()
        _dp_ins_by_day: dict = defaultdict(list)
        for _r in _dp_ins_all:
            _dp_ins_by_day[to_local(_r.timestamp).date()].append(_r)
        _dp_iob_all = (await db.execute(
            select(IOBTimeline.timestamp, IOBTimeline.iob_value)
            .where(IOBTimeline.user_id == current_user.id,
                   IOBTimeline.timestamp >= cur_day,
                   IOBTimeline.timestamp < _dp_end_local)
            .order_by(IOBTimeline.timestamp.asc()))).fetchall()
        _dp_iob_by_day: dict = defaultdict(list)
        for _r in _dp_iob_all:
            _dp_iob_by_day[to_local(_r.timestamp).date()].append(_r)
        while cur_day < _dp_end_local:
            nxt = cur_day + timedelta(days=1)
            drows = _dp_cgm_by_day.get(cur_day.date(), [])
            # CGM GUARD 2026-08: `drows` = VSE (i podezrele) → jen pro krivku.
            # `dclean` = duveryhodne → VSECHNY denni metriky (TIR/prumer/hypo/
            # coverage/presnost predikce). Den, ktery ma jen podezrele hodnoty,
            # se chova jako den bez dat (karta se nevykresli) — presne tak, jak
            # ho vidi headline report i /statistics.
            dclean = [r for r in drows if not cgm_reading_is_suspect(r.quality_flag)]
            if dclean:
                vals = [r.value for r in dclean]
                n = len(vals)
                _vahy_den = gs.vahy_casem([r.timestamp for r in dclean],
                                          okno=(cur_day, nxt))  # B21.1
                ddoses = _dp_ins_by_day.get(cur_day.date(), [])
                # M159: IOB timeline for this day (every 15min)
                iob_rows = _dp_iob_by_day.get(cur_day.date(), [])
                iob_pts = []
                if iob_rows:
                    prev_min = -999
                    for ir in iob_rows:
                        m = int((ir.timestamp - cur_day).total_seconds() / 60)
                        if m - prev_min >= 15:
                            iob_pts.append({"x": m, "y": round(ir.iob_value, 2)})
                            prev_min = m
                # M282: 30-min prediction from 5-min slope
                _cgm_srt = sorted(dclean, key=lambda r: r.timestamp)
                _pred30_pts = []
                _pred_errors = []
                _cgm_by_min = {int((r.timestamp - cur_day).total_seconds() / 60): r.value for r in _cgm_srt}
                for _ip in range(1, len(_cgm_srt)):
                    _rp = _cgm_srt[_ip - 1]
                    _rc = _cgm_srt[_ip]
                    _dtm = (_rc.timestamp - _rp.timestamp).total_seconds() / 60
                    if _dtm <= 0 or _dtm > 10:
                        continue
                    _slp = (_rc.value - _rp.value) / _dtm
                    _xc = int((_rc.timestamp - cur_day).total_seconds() / 60)
                    _pv = round(max(1.5, min(25.0, _rc.value + _slp * 30)), 1)
                    _pred30_pts.append({"x": _xc + 30, "y": _pv})
                    _act30 = _cgm_by_min.get(_xc + 30)
                    if _act30 is not None:
                        _pred_errors.append(abs(_pv - _act30))
                _pred_acc = {}
                if _pred_errors:
                    _pred_acc = {
                        "mean_error": round(pystats.mean(_pred_errors), 1),
                        "median_error": round(pystats.median(_pred_errors), 1),
                        "within_1_pct": round(sum(1 for e in _pred_errors if e <= 1.0) / len(_pred_errors) * 100, 0),
                        "n_predictions": len(_pred_errors),
                    }
                # GB-CGM-COVERAGE: "segmentem" je tady jeden den — kadence se
                # bere z vlastnika dne (a v den vymeny senzoru se den korektne
                # rozdeli na dva useky s ruznou kadenci).
                _daily_coverage = _calculate_cgm_coverage(
                    [r.timestamp for r in dclean], 1, window=(cur_day, nxt))
                daily_profiles.append({
                    "date": cur_day.strftime("%Y-%m-%d"),
                    "date_label": f"{cur_day.day}.{cur_day.month}.",
                    "day_name": _tr("report.weekdays_short").split(",")[cur_day.weekday()],
                    # CGM GUARD 2026-08: podezrela hodnota = y:None → Chart.js
                    # (spanGaps=false) preskoci a nakresli MEZERU misto vymyslene
                    # rovne cary. Bod v poli zustava, aby slo poznat, ze tam
                    # senzor „neco" hlasil — jen tomu neverime.
                    "cgm_points": [{"x": int((r.timestamp - cur_day).total_seconds() / 60),
                                    "y": (None if cgm_reading_is_suspect(r.quality_flag)
                                          else round(r.value, 1))} for r in drows],
                    # M283: prediction_30_points removed from report (moved to dashboard)
                    "prediction_accuracy": _pred_acc,  # M282
                    "dose_points": [{"x": int((r.timestamp - cur_day).total_seconds() / 60),
                                     "amount": round(r.amount, 1), "type": r.insulin_type} for r in ddoses],
                    "iob_points": iob_pts,
                    # AUD8-004 (Codex audit #8, oprava 2026-07-30): denní karta
                    # POČÍTALA TIR s DEFAULTNÍMI prahy 3.9/10.0, ale HTML ji
                    # POPISOVALO jako uživatelské cílové rozmezí (_tir_low_html /
                    # _tir_high_html) a podle toho kartu BARVILO. U cíle např.
                    # 4.0-8.0 tak mohl lékař dostat v JEDNOM reportu opačnou
                    # klasifikaci dne (daily 100 % vs. headline 0 %).
                    # Nyní používáme STEJNÉ prahy jako headline (řádek ~4088)
                    # → popis, barva i číslo si odpovídají.
                    # Pozn.: standardizovaný TIR 3.9-10.0 pro srovnání s
                    # literaturou zůstává zvlášť jako advanced["tir_std_pct"].
                    # ⭐ B21.1 (2. 10. 2026): denní TIR a průměr vážené ČASEM
                    # (váhy oříznuté na den — `_vahy_den` výše).
                    "tir_percent": round(gs.glucose_band_percentages(
                        vals, tir_low=_tir_low, tir_high=_tir_high,
                        vahy=_vahy_den)["tir"], 1),
                    "avg_glucose": round(gs.mean_sd_cv(vals, vahy=_vahy_den)[0], 1),
                    # ⭐ B20.2: „⚠ hypo" podle EPIZODY (B20.1), ne jednoho čtení
                    # (`has_hypo`, `has_severe_hypo`, `low_without_episode`).
                    **_denni_karta_hypo(_ep_po_dnech.get(cur_day.date(), []), vals),
                    "reading_count": n,
                    "expected_readings": _daily_coverage["expected_per_day"],
                    "coverage_pct": _daily_coverage["coverage_pct"],
                    "missing_hours": _daily_coverage["missing_hours"],
                    "low_coverage": _daily_coverage["coverage_pct"] < 70,
                })
            cur_day = nxt
        advanced["daily_profiles"] = daily_profiles

        # AUD7-004 (audit Codex #7): invariant — denni profily nyni cerpaji ze
        # STEJNEHO sensor-only/non-deleted/non-calibration + zdrojove arbitrovaneho
        # datasetu a stejneho okna [period_from, period_to) jako headline. Soucet
        # dennich reading_count proto ma odpovidat headline cgm.total_readings
        # (tentyz dataset rozdeleny podle lokalniho dne). Best-effort kontrola —
        # NIKDY neshodi report; rozdil jen zaloguje. (Rezidualni rozdil muze
        # vzniknout jen na DST hrane, kde denni krok cur_day+timedelta(days=1)
        # neni presne 1 wall-clock den — samostatny bod, mimo rozsah teto opravy.)
        try:
            _dp_reading_sum = sum(_dp.get("reading_count", 0) for _dp in daily_profiles)
            if _dp_reading_sum != cgm.total_readings:
                logger.warning(
                    "AUD7-004: daily_profiles vs headline CGM total mismatch",
                    extra={"daily_sum": _dp_reading_sum,
                           "headline_total": cgm.total_readings,
                           "period_days": days})
        except Exception:
            logger.warning("AUD7-004: daily/headline invariant check failed",
                           exc_info=True)

        # PERF-FIX 2026-07: kooperativni cancellation po dennim profilu (nejdrazsi
        # sekce). Pokud se klient odpojil, ukoncime misto pokracovani v korelacich.
        # L-05: request=None (interni/HTML cesta) → kontrola se preskakuje.
        if request is not None and await request.is_disconnected():
            raise asyncio.CancelledError()

        # M249: Evening bolus → night hypo pattern detection
        _hypo_ev_249 = advanced.get("hypo_events", [])
        # ⭐ B20.3 (3. 10. 2026): limit párování = doba působení rychlého
        # inzulinu z nastavení uživatele (B7, jen čtení); nedostupné ⇒ výchozí
        # v1 6 h a report to řekne (`limit_zdroj`).
        _iob_par_249, _pens_249, _limit_zdroj_249 = await _nacti_parametry_parovani_b203(
            db, current_user.id)
        _nbhp = _detect_evening_bolus_hypo_pattern(
            daily_profiles, _hypo_ev_249, rapid,
            iob_params=_iob_par_249, pen_subtypes=_pens_249,
            limit_zdroj=_limit_zdroj_249)
        advanced["night_bolus_hypo_pattern"] = _nbhp
        # Annotate daily profiles with M249 per-day warnings
        for _dp249 in daily_profiles:
            _dp249["m249_warning"] = _nbhp["per_day"].get(_dp249["date"])

        # M159: Average IOB by hour (0-23) across all days
        iob_all = await db.execute(
            select(IOBTimeline.timestamp, IOBTimeline.iob_value)
            .where(IOBTimeline.user_id == current_user.id,
                   IOBTimeline.timestamp >= period_from, IOBTimeline.timestamp <= period_to)
            .order_by(IOBTimeline.timestamp.asc()))
        iob_all_rows = iob_all.fetchall()
        # M250: Compute avg CGM per hour for IOB × CGM overlay
        # AUDIT-FIX 2026-07 (kap. 1 timezone): hodinovy profil IOB x CGM
        # z PRAZSKE hodiny, ne UTC.
        _cgm_hourly: dict[int, list] = {}
        for _cr250 in cgm_rows:
            _h250 = to_local(_cr250.timestamp).hour
            _cgm_hourly.setdefault(_h250, []).append(_cr250.value)
        if iob_all_rows:
            hourly_iob = {}
            for ir in iob_all_rows:
                h = to_local(ir.timestamp).hour
                hourly_iob.setdefault(h, []).append(ir.iob_value)
            advanced["avg_iob_hourly"] = [
                {"hour": h, "avg_iob": round(pystats.mean(hourly_iob[h]), 2),
                 "avg_cgm": round(pystats.mean(_cgm_hourly[h]), 1) if h in _cgm_hourly else None}
                for h in range(24) if h in hourly_iob]
        else:
            advanced["avg_iob_hourly"] = []

        # ⭐ R-2 a (majitel 3. 11. 2026): spánek / Oura / kroky jen za UZAVŘENÉ dny
        # (hlavička „Dnes není zahrnuto"; dřív „15 nocí s daty" vedle „14 nocí").
        _r2a_vcera = _today_local.date() - timedelta(days=1)
        advanced["sleep_cgm"] = await calc_sleep_cgm_corr(current_user.id, db, period_from, _r2a_vcera, _dsp_prefs)
        advanced["sleep_phases"] = await calc_sleep_phases(current_user.id, db, period_from, _r2a_vcera, _dsp_prefs)
        # M150o: BB × Hypo + Activity × CGM
        hypo_ev_list = advanced.get("hypo_events", [])
        advanced["bb_hypo"] = await calculate_bb_hypo_correlation(current_user.id, db, period_from, hypo_ev_list)
        advanced["bb_timeline"] = await get_bb_timeline(current_user.id, db, period_from, period_to)
        advanced["activity_cgm"] = await calculate_activity_cgm(
            current_user.id, db, period_from, _dsp_prefs)

        # ─── Dech + saturace (migrace 0078) ─────────────────────────────
        # ⚠️ ZÁMĚRNĚ JEDEN MALÝ BLOK, NE NOVÁ SEKCE. Doktorka má na report
        # minuty; kalorie, patra, vzdálenost ani aktivní minuty se sem
        # NEDÁVAJÍ — z hlediska léčby diabetu neříkají nic, co by kroky
        # neřekly líp. Jdou jen do dashboardu a do dat pro model.
        #
        # Co tu naopak klinický smysl MÁ:
        #   * klidová dechová frekvence — její vzestup proti VLASTNÍ baseline
        #     je časný znak infekce (sick-day → inzulínová rezistence →
        #     vyšší potřeba inzulínu). Absolutní číslo samo o sobě ne.
        #   * SpO₂ minimum — screening spánkové apnoe, která u diabetu
        #     1. typu zhoršuje kompenzaci. ⚠️ VŽDY s počtem měření, jinak je
        #     průměr z pár nočních vzorků nečitelný.
        try:
            advanced["breathing"] = await _calc_breathing_block(
                current_user.id, db, to_local(period_from).date(),
                _today_local.date(), _dsp_prefs)
        except Exception as _e_br:
            advanced["breathing"] = None
            _record_degraded(_degraded_sections, "breathing", _e_br)

        # M286: Oura Ring data (optional — only if connected)
        try:
            from models.oura_daily_sleep import OuraDailySleep as _ODS286
            from models.oura_daily_readiness import OuraDailyReadiness as _ODR286
            # TIMEZONE-FIX D4 2026-07: Oura date-only tabulky filtruj podle
            # PRAŽSKÉHO kalendářního dne. period_from je UTC instant pražské
            # půlnoci → v létě (CEST) má period_from.date() datum PŘEDCHOZÍHO dne
            # → report by přibral jednu noc/readiness navíc. to_local() to opraví;
            # horní mez = dnešní pražský den. Stejné hranice pro sleep i readiness.
            _oura_from_date = to_local(period_from).date()
            # ⭐ R-2 a (majitel 3. 11. 2026): horní mez = VČERA (uzavřené dny;
            # dřív dnešek ⇒ Oura analýza měla o noc víc než „Zdroje dat").
            _oura_to_date = _today_local.date() - timedelta(days=1)
            _oura_r = await db.execute(
                select(_ODS286)
                .where(_ODS286.user_id == current_user.id,
                       _ODS286.date >= _oura_from_date,
                       _ODS286.date <= _oura_to_date)
                .order_by(_ODS286.date.asc()))
            _oura_sleep = _oura_r.scalars().all()
            if _oura_sleep:
                _os_scores = [s.score for s in _oura_sleep if s.score]
                _os_hrvs = [s.average_hrv for s in _oura_sleep if s.average_hrv]
                _os_rhrs = [s.average_heart_rate for s in _oura_sleep if s.average_heart_rate]
                _os_temps = [s.temperature_deviation for s in _oura_sleep if s.temperature_deviation is not None]
                _os_spo2s = [s.spo2_average for s in _oura_sleep if s.spo2_average]
                _oura_daily = []
                for _os in _oura_sleep:
                    _deep_pct = round(_os.deep_sleep_seconds / _os.total_sleep_seconds * 100, 1) if _os.total_sleep_seconds and _os.deep_sleep_seconds else None
                    _oura_daily.append({
                        "date": _os.date.isoformat(),
                        "sleep_score": _os.score,
                        "hrv": round(_os.average_hrv, 1) if _os.average_hrv else None,
                        "rhr": round(_os.average_heart_rate, 1) if _os.average_heart_rate else None,
                        "temp_dev": round(_os.temperature_deviation, 2) if _os.temperature_deviation is not None else None,
                        "spo2": round(_os.spo2_average, 1) if _os.spo2_average else None,
                        "deep_pct": _deep_pct,
                    })
                _temp_alerts = [_os.date.isoformat() for _os in _oura_sleep
                                if _os.temperature_deviation is not None and _os.temperature_deviation > 0.5]

                # ── M300a → ⭐ B25.1: HRV trend z průměru 3 nocí ─────
                _hrv_trend_data = hrv_trend_3_noci(_os_hrvs)

                # ── M301a: SpO2 screening ────────────────────────────
                _spo2_screening = None
                if _os_spo2s:
                    _spo2_avg = pystats.mean(_os_spo2s)
                    _spo2_low = sum(1 for v in _os_spo2s if v < 95)
                    _spo2_crit = sum(1 for v in _os_spo2s if v < 93)
                    _spo2_cls = "critical" if _spo2_avg < 93 else "low" if _spo2_avg < 95 else "normal"
                    _spo2_screening = {
                        "avg": round(_spo2_avg, 1), "low_nights": _spo2_low,
                        "critical_nights": _spo2_crit, "classification": _spo2_cls,
                        "total_nights": len(_os_spo2s),
                        "osa_flag": _spo2_crit >= 3 or _spo2_avg < 93,
                    }

                # ── M300b → ⭐ B25.2: korelace Oura × CGM s pásmem nejistoty ──
                _mm_corr = oura_korelace(_oura_sleep, cgm.daily_tir, insulin.daily_tdd)

                # Readiness
                _oura_rd_r = await db.execute(
                    select(_ODR286)
                    .where(_ODR286.user_id == current_user.id,
                           _ODR286.date >= _oura_from_date,  # D4: pražský den, ne UTC
                           _ODR286.date <= _oura_to_date))
                _oura_rd = _oura_rd_r.scalars().all()
                _avg_readiness = round(pystats.mean([r.score for r in _oura_rd if r.score]), 0) if _oura_rd and any(r.score for r in _oura_rd) else None

                advanced["oura"] = {
                    "available": True,
                    "days": len(_oura_sleep),
                    "avg_sleep_score": round(pystats.mean(_os_scores), 0) if _os_scores else None,
                    "avg_hrv": round(pystats.mean(_os_hrvs), 1) if _os_hrvs else None,
                    "avg_rhr": round(pystats.mean(_os_rhrs), 1) if _os_rhrs else None,
                    "avg_temperature_deviation": round(pystats.mean(_os_temps), 2) if _os_temps else None,
                    "avg_spo2": round(pystats.mean(_os_spo2s), 1) if _os_spo2s else None,
                    "avg_readiness": _avg_readiness,
                    "temperature_alerts": _temp_alerts,
                    "daily": _oura_daily,
                    "hrv_trend": _hrv_trend_data,               # M300a
                    "spo2_screening": _spo2_screening,           # M301a
                    "correlations": _mm_corr,                    # M300b
                }
            else:
                advanced["oura"] = None
        except Exception as _oe286:
            advanced["oura"] = None
            logger.warning("oura_report_data_error", error=str(_oe286))
            _record_degraded(_degraded_sections, "oura", _oe286)

        # ── ⭐ Klidový tep podle priority zdrojů (rozhodnutí majitele 23. 9.) ──
        # Viz ``_calc_resting_hr_block``. ⚠️ Blok ``advanced["oura"]`` výš se
        # NEMĚNÍ (``avg_rhr`` tam zůstává byte-identické) — tohle je nový,
        # ADITIVNÍ blok, který bere zdroj z registru priorit.
        #
        # ⭐ FAIL-SAFE: když resolver selže, chová se to JAKO DŘÍV (jen Ouřin
        # údaj z bloku výš) a ⭐ ŘEKNE SE TO (``state="fallback"`` + degraded).
        # ⛔ Report nikdy nespadne kvůli klidovému tepu.
        try:
            advanced["resting_hr"] = await _calc_resting_hr_block(
                current_user.id, db, to_local(period_from).date(),
                _today_local.date(), _dsp_prefs, _wearable_overview)
        except Exception as _e_rhr:
            _oura_blk = advanced.get("oura") or {}
            advanced["resting_hr"] = {
                "metric": "resting_hr",
                "state": "fallback",
                "reason": type(_e_rhr).__name__,
                # jako dřív: Ouřin průměrný noční tep, nebo nic
                "source": "oura" if _oura_blk.get("avg_rhr") is not None else None,
                "source_label": (_wear_prio.SOURCE_LABELS.get("oura", "Oura")
                                 if _oura_blk.get("avg_rhr") is not None else None),
                "avg": _oura_blk.get("avg_rhr"),
                "days": _oura_blk.get("days", 0) if _oura_blk.get("avg_rhr") is not None else 0,
                "sources": {},
                "aggregation": "Oura = průměrný tep ve spánku (nouzová cesta, priorita zdrojů se neurčila)",
            }
            _record_degraded(_degraded_sections, "resting_hr", _e_rhr)

        # M299: Morning Strain Scores for report period
        try:
            if advanced.get("oura") and advanced["oura"].get("available") and len(_oura_sleep) >= 4:
                from services.morning_strain_service import strain_for_day_detail
                _rd_map: dict = {}
                if '_oura_rd' in dir():
                    _rd_map = {r.date: r.score for r in _oura_rd if r.score}
                _hrv_all = [s.average_hrv for s in _oura_sleep if s.average_hrv]
                _rhr_all = [s.average_heart_rate for s in _oura_sleep if s.average_heart_rate]
                _hrv_avg_strain = pystats.mean(_hrv_all) if _hrv_all else 0
                _hrv_sd_strain = pystats.stdev(_hrv_all) if len(_hrv_all) >= 3 else _hrv_avg_strain * 0.15
                _rhr_avg_strain = pystats.mean(_rhr_all) if _rhr_all else None
                _strain_daily = []
                _high_risk = 0
                _strain_unknown_days = 0
                for _sd in _oura_sleep:
                    # ⭐ V4-19 (V5-C): stejná pravidla jako ranní skóre (INT10)
                    # + které složky chyběly (neznámo ≠ 0).
                    _det = strain_for_day_detail(
                        _sd, _hrv_avg_strain, _hrv_sd_strain, _rhr_avg_strain,
                        readiness_score=_rd_map.get(_sd.date),
                    )
                    _sc = _det["score"]
                    _strain_daily.append({"date": _sd.date.isoformat(), "score": _sc,
                                          "unknown_components": _det["unknown_components"]})
                    if _det["unknown_components"]:
                        _strain_unknown_days += 1
                    if _sc >= 50:
                        _high_risk += 1
                _strain_scores = [d["score"] for d in _strain_daily]
                advanced["morning_strain"] = {
                    "available": True,
                    "avg_score": round(pystats.mean(_strain_scores)) if _strain_scores else 0,
                    "high_risk_days": _high_risk,
                    "total_days": len(_strain_daily),
                    "days_with_unknown_components": _strain_unknown_days,
                    "daily": _strain_daily,
                }
            else:
                advanced["morning_strain"] = None
        except Exception as _e299:
            advanced["morning_strain"] = None
            _record_degraded(_degraded_sections, "morning_strain", _e299)

        # M296: Blood pressure data for report
        # B31.1 (2. 10. 2026, M-152): dotaz POLOOTEVŘENÝ [period_from, period_to)
        # jako CGM — report za starší období nesmí přimíchat pozdější měření.
        # Výpočet souhrnu v čisté funkci `blood_pressure_summary` (test bez DB).
        try:
            _hsel = health_period_selects(current_user.id, period_from, period_to)
            _bp_r = await db.execute(_hsel["blood_pressure"])
            advanced["blood_pressure"] = blood_pressure_summary(_bp_r.scalars().all())
        except Exception:
            advanced["blood_pressure"] = None

        # M321: Historical HbA1c + weight/BMI trend (additive; mirrors BP block above).
        # Non-deleted manual readings in-period, ordered asc, with first-vs-second-half
        # trend arrow and a readings[] list for charting. BMI derived from constant
        # profile height paired with each weight reading. Absent when no readings.
        try:
            def _trend321(_vals):
                # "rising"/"falling"/"stable" via first-half vs second-half mean.
                # NOTE: interpretation is metric-specific; HTML maps arrow/label.
                if len(_vals) < 4:
                    return "stable"
                _h = len(_vals) // 2
                _fa = pystats.mean(_vals[:_h])
                _sa = pystats.mean(_vals[_h:])
                if _sa - _fa > 0.0001:
                    return "rising"
                if _fa - _sa > 0.0001:
                    return "falling"
                return "stable"

            # --- HbA1c ---
            # B31.1: polootevřené okno [period_from, period_to) (viz TK výše).
            _hsel321 = health_period_selects(current_user.id, period_from, period_to)
            _h1c_r = await db.execute(_hsel321["hba1c"])
            _h1c_all = _h1c_r.scalars().all()
            if _h1c_all:
                _h1c_vals = [r.value for r in _h1c_all]
                advanced["hba1c_trend"] = {
                    "available": True,
                    "count": len(_h1c_all),
                    "latest": _h1c_all[-1].value,
                    "min": min(_h1c_vals),
                    "max": max(_h1c_vals),
                    "trend": _trend321(_h1c_vals),
                    "readings": [{"date": r.measured_at.isoformat(), "value": r.value}
                                 for r in _h1c_all],
                }
            else:
                advanced["hba1c_trend"] = None

            # --- Weight + derived BMI ---
            _wt_r = await db.execute(_hsel321["weight"])
            _wt_all = _wt_r.scalars().all()
            if _wt_all:
                _wt_vals = [r.value for r in _wt_all]
                advanced["weight_trend"] = {
                    "available": True,
                    "count": len(_wt_all),
                    "latest": _wt_all[-1].value,
                    "min": min(_wt_vals),
                    "max": max(_wt_vals),
                    "trend": _trend321(_wt_vals),
                    "readings": [{"date": r.measured_at.isoformat(), "value": r.value}
                                 for r in _wt_all],
                }
                _h_cm321 = float(_up_rd.height_cm) if (_up_rd and _up_rd.height_cm) else None
                if _h_cm321 and _h_cm321 > 0:
                    _h_m321 = _h_cm321 / 100.0
                    _bmi_read = [{"date": r.measured_at.isoformat(),
                                  "value": round(r.value / (_h_m321 * _h_m321), 1)}
                                 for r in _wt_all]
                    _bmi_vals = [p["value"] for p in _bmi_read]
                    advanced["bmi_trend"] = {
                        "available": True,
                        "count": len(_bmi_read),
                        "latest": _bmi_read[-1]["value"],
                        "min": min(_bmi_vals),
                        "max": max(_bmi_vals),
                        "trend": _trend321(_bmi_vals),
                        "height_cm": _h_cm321,
                        "readings": _bmi_read,
                    }
                else:
                    advanced["bmi_trend"] = None
            else:
                advanced["weight_trend"] = None
                advanced["bmi_trend"] = None
        except Exception as _e321:
            advanced["hba1c_trend"] = None
            advanced["weight_trend"] = None
            advanced["bmi_trend"] = None
            _record_degraded(_degraded_sections, "hba1c_weight", _e321)

        # M238/M246: Exercise-induced TAR detection (hybrid triggers + delayed window)
        advanced["exercise_tar"] = await _detect_exercise_tar(
            activity_pairs=advanced["activity_cgm"].get("pairs", []),
            cgm_rows=cgm_rows,
            tir_high=_tir_high,
            days=days,
            db=db,
            user_id=current_user.id,
            period_from=period_from,
        )
        # ⭐ 2026-08-26: Glykemie behem aktivity a po ni (widget v2 + migrace
        # 0076). Vypocet je ZAMERNE v samostatne sluzbe, ne tady — tenhle
        # soubor ma ~7 900 radku a prochazelo jim uz nekolik agentu; dalsi
        # stovka radku klinicke logiky uvnitr by byla jen dalsi mina.
        # Sluzba drzi i vsechna "co se ZAMERNE nedela" (zadna doporuceni
        # k davkovani, zadne srovnani podle typu sportu, zadna statistika
        # pozdni hypo — na to nejsou data). Viz services/activity_glucose_service.
        try:
            from services.activity_glucose_service import (
                build_activity_glucose_section,
            )
            # _tir_low = uzivatelska spodni hranice cile (fallback 3,9). Predava
            # se ZAMERNE: sekce musi pocitat hypoglykemii PRESNE stejnou hranici
            # jako TIR o dva odstavce vys, jinak by v jednom reportu byly dve
            # ruzne definice hypa a nikdo by nevedel, ktera plati.
            advanced["activity_glucose"] = await build_activity_glucose_section(
                db, current_user.id, period_from, period_to, to_local=to_local,
                hypo_threshold=_tir_low)
        except Exception as _eag826:
            # Sekce se nezobrazi; zbytek reportu jede dal. Aktivity jsou
            # doplnek, ne duvod k tomu, aby lekarka nedostala TIR.
            advanced["activity_glucose"] = {
                "available": False, "count": 0, "watch_active": False}
            _record_degraded(_degraded_sections, "activity_glucose", _eag826)
        # M191: Phantom meal detection
        _pm_meal_r = await db.execute(
            select(MealEvent.timestamp).where(
                MealEvent.user_id == current_user.id, MealEvent.deleted_at.is_(None),
                MealEvent.timestamp >= period_from, MealEvent.timestamp < period_to))  # D2: half-open
        _pm_meal_times = [r[0] for r in _pm_meal_r.fetchall()]
        advanced["phantom_meals"] = await _cpu(
            _detect_phantom_meals, rapid, cgm_rows, _pm_meal_times)  # AUD8-015
        advanced["hypo_hours"] = _hypo_hours_from_cgm(cgm_rows, to_local, days)  # FB-R6, B21.3
        advanced["basal_nocturnal"] = _basal_nocturnal_insight(slow, cgm_rows, to_local)  # FB-F2
        try:
            advanced["fable_corr"] = await _compute_fable_correlations(cgm_rows, db, current_user.id, to_local, _dsp_prefs)
        except Exception:
            advanced["fable_corr"] = {}
        # ⭐ D3-1: věková skupina se kartě předává parametrem (user_profile
        # vzniká až níž); `_up_age_rd` je spočtený hned po načtení profilu.
        advanced["patterns"] = _detect_patterns(
            advanced, age_group=vekova_skupina(_up_age_rd))  # 2026-07: vzorce v datech
        # M219: Post-process hypo root cause — reclassify "Nezjistena" → "Pozdni tail efekt (tucne jidlo)"
        # if hypo occurs 3–6h after a delayed-absorption phantom meal and iob_2h_before < 1.5U
        _delayed_pm_boluses = [b for b in advanced["phantom_meals"].get("boluses", [])
                               if b["confidence"] == "low-delayed"]
        if _delayed_pm_boluses and hypo_ev:
            for _ev219 in hypo_ev:
                if _ev219.get("root_cause") == "Nezjistena":
                    _hypo219_ts = datetime.fromisoformat(_ev219["start"])
                    _iob219 = _ev219.get("iob_2h_before")
                    for _dp219 in _delayed_pm_boluses:
                        _phantom219_ts = datetime.fromisoformat(_dp219["timestamp"])
                        _diff219_h = (_hypo219_ts - _phantom219_ts).total_seconds() / 3600
                        if 3.0 <= _diff219_h <= 6.0 and (_iob219 is None or _iob219 < 1.5):
                            _ev219["root_cause"] = "Pozdni tail efekt (tucne jidlo)"
                            break
        # M241: Probabilistic fallback for remaining "Nezjistena" events
        await _m241_probabilistic_fallback(hypo_ev, db, current_user.id, cgm_rows)
        # M276 (odhad gramů na léčbu hypa `estimated_rescue_g`) ⛔ ODSTRANĚN —
        # 🧑 O133 → „Odstranit" (majitel 27. 9. 2026): terapeutické číslo
        # („≈ 17 g") v datech reportu; nikde se nevykreslovalo, mobil ani dohled
        # ho nečetly. Spolu s ním `isf_rescue_available`. Report dál ukazuje,
        # co pacient na léčbu hypa SKUTEČNĚ snědl (`rescue_section`, M193).
        # M193: Rescue events — enrich hypo events + rescue_stats (mutates hypo_ev in-place)
        advanced["rescue_stats"] = await _enrich_hypo_with_rescue(
            hypo_ev, db, current_user.id, period_from, period_to)
        # M212: Rescue carbs efficacy scatter (uses enriched hypo_ev)
        advanced["rescue_efficacy"] = _compute_rescue_efficacy(hypo_ev)
        # REPORT-FIX 2026-07 (FIX3): samostatna sekce "Lecba hypoglykemie" chybela
        # v tomto (live) builderu — pridano pro paritu s get_report_data_internal,
        # aby JSON /report-data obsahoval rescue_section stejne jako HTML report.
        advanced["rescue_section"] = await _build_rescue_section(
            db, current_user.id, period_from, period_to, cgm_rows)
        # M203: Post-hypo Rebound Rate — % hypo events followed by CGM >10.0 within 120 min of recovery
        # PERF-FIX AUD8-015 (2026-08): bisect rez pres sdileny _rc_slice_incl.
        # 🔴 23. 9. 2026 (`GB-REP-REBOUND`): jmenovatel = jen HODNOTITELNÉ
        # příhody (s CGM čtením v okně) — viz `_calc_rebound_rate`. Mění
        # klinické číslo u pacientů s výpadkem senzoru po hypoglykémii;
        # šablona to u ukazatele píše.
        # ⭐ 23. 9. 2026 (rozhodnutí majitele, část „práh"): hlavní číslo
        # ZŮSTÁVÁ za 10,0; VEDLE něj druhé za horní mezí pacienta. ⛔ Sem
        # NEPOSÍLAT `_tir_high` (má fallback `or 10.0`) — chybějící mez
        # v profilu je NEZNALOST (None), ne „jeho" 10,0.
        _rebound_patient_high = (float(_up_rd.target_high)
                                 if _up_rd is not None and _up_rd.target_high is not None
                                 else None)
        advanced["rebound_rate"] = _calc_rebound_rate(
            hypo_ev, cgm_rows, patient_threshold=_rebound_patient_high)
        if include_trend:
            # M150q: Historical trend + M204: prev-period diff — pocita se jen
            # pro HTML report (get_report_data_internal); viz docstring jadra.
            advanced["trend"] = await get_historical_trend(
                current_user.id, db, period_to, months_back=12)
            advanced["prev_period_diff"] = await _compute_prev_period_diff(
                current_user.id, db, period_from, days,
                tir_low=_tir_low, tir_high=_tir_high)  # R09

    # PERF-FIX 2026-07: kooperativni cancellation po advanced bloku, pred
    # sestavenim odpovedi. Nemeni vystup — jen zabrani serazeni osirelych
    # vypoctu po nginx 504.
    # L-05: request=None (interni/HTML cesta) → kontrola se preskakuje.
    if request is not None and await request.is_disconnected():
        raise asyncio.CancelledError()

    # M217: Include patient target range in user_profile for Flutter
    # ⭐ D3-1 (4. 10. 2026): věk `_up_age_rd` se počítá hned po načtení profilu
    # a nastavení zóny (výš, „D3-1: věk pacienta") — potřebuje ho už karta
    # vzorců `_detect_patterns`. Přesunut jen tenhle čistý výpočet, ⛔ pořadí
    # ostatních výpočtů beze změny.
    # M236b: Per-pero IOB params — načíst z insulin_pen_subtypes tabulky
    # ⭐ B7 (2. 10. 2026): DIA/peak už nejsou natvrdo — parametry aktivního
    # inzulinu TOHOTO uživatele (aktuálně platné, `user_iob_settings`). Dřívější
    # vlastní kopie tabulky tu byla třetí „pravdou" vedle serveru a mobilu.
    from services.iob_parametry import (
        efektivni_iob_parametry as _efektivni_iob_rd,
        nazev_subtypu as _nazev_subtypu_rd,
    )
    _iob_par_rd = await _efektivni_iob_rd(db, current_user.id)
    _IOB_PARAMS_BY_TYPE_RD = _iob_par_rd.aktualni()
    from models.insulin_pen_subtype import InsulinPenSubtype as _IPS_RD
    _pen_subtypes_res_rd = await db.execute(
        select(_IPS_RD.insulin_name, _IPS_RD.insulin_subtype)
        .where(_IPS_RD.user_id == current_user.id)
    )
    _pen_subtypes_rd: dict = {r.insulin_name: r.insulin_subtype for r in _pen_subtypes_res_rd}
    # Fallback: dose-name detekce (pro pera bez explicitního mapování)
    _dose_name_map_rd = {
        "novorapid": "novorapid", "novomix": "novorapid",
        "fiasp": "fiasp",
        "humalog": "humalog", "lispro": "humalog",
        "apidra": "apidra", "glulisine": "apidra",
        "lyumjev": "lyumjev",
    }
    if _pen_subtypes_rd:
        # Dominantní subtype z per-pero mapování (nejčastější)
        _pen_subtype_counts_rd: dict = {}
        for _st in _pen_subtypes_rd.values():
            _pen_subtype_counts_rd[_st] = _pen_subtype_counts_rd.get(_st, 0) + 1
        _detected_subtype_rd = max(_pen_subtype_counts_rd, key=_pen_subtype_counts_rd.get)
        _subtype_source_rd = "pen_table"
    else:
        # Fallback: dose-name detekce z rapid dávek
        _dose_type_counts_rd: dict = {}
        for _d in rapid:
            _rname_rd = (_d.insulin_name or "").lower()
            for _k, _m in _dose_name_map_rd.items():
                if _k in _rname_rd:
                    _dose_type_counts_rd[_m] = _dose_type_counts_rd.get(_m, 0) + 1
                    break
        if _dose_type_counts_rd:
            _detected_subtype_rd = max(_dose_type_counts_rd, key=_dose_type_counts_rd.get)
            _subtype_source_rd = "dose_name"
        else:
            _detected_subtype_rd = "novorapid"
            _subtype_source_rd = "default"
    _up_iob_params_rd = _IOB_PARAMS_BY_TYPE_RD.get(_detected_subtype_rd, _IOB_PARAMS_BY_TYPE_RD["novorapid"])
    # ⭐ B7.4 „Report pro lékaře": řádek „Aktivní inzulin: Fiasp 6 h / vrchol
    # 55 min (výchozí)" — strukturovaně (HTML ho skládá a lokalizuje).
    _iob_radek_rd = _iob_par_rd.aktualni_radek(
        _detected_subtype_rd if _detected_subtype_rd in _IOB_PARAMS_BY_TYPE_RD else "novorapid")
    _iob_aktivni_rd = {
        "insulin_subtype": _detected_subtype_rd,
        "nazev": _nazev_subtypu_rd(_detected_subtype_rd, "cs"),
        "dia_min": int(_up_iob_params_rd["dia"]),
        "peak_min": int(_up_iob_params_rd["peak"]),
        "zdroj": _iob_radek_rd.zdroj if _iob_radek_rd is not None else "sablona",
        "platne_od": (_iob_radek_rd.platne_od.isoformat()
                      if _iob_radek_rd is not None and _iob_radek_rd.platne_od else None),
    }
    # M213 (L-05: sjednoceno — drive pocital jen interni builder): TDD/kg +
    # interpretace. Cte ho snapshot_metrics_payload i HTML sablona; pro API
    # endpoint jde o ADITIVNI klice v advanced["user_profile"] (zadne
    # existujici cislo se nemeni).
    _up_tdd_kg_rd = None
    _up_tdd_kg_interp_rd = None
    if _up_rd is not None and _up_rd.weight_kg and insulin.avg_tdd > 0:
        _up_tdd_kg_rd = round(insulin.avg_tdd / float(_up_rd.weight_kg), 2)
        _up_tdd_kg_interp_rd = tdd_kg_interp(_up_tdd_kg_rd)
    # M234: DM1 duration (⭐ B25.5: bez kategorie rizika z let nemoci)
    _dm1_years_rd = None
    _dm1_unawareness_risk_rd = None
    if _up_rd and _up_rd.diabetes_onset_date:
        # AUD8-037 OPRAVENO (TZ-PACIENT 2026-09-22): zóna PACIENTA, ne serveru
        # — viz `_local_today_report()`.
        _today_onset_rd = _local_today_report()
        _onset_rd = _up_rd.diabetes_onset_date
        _dm1_years_rd = (_today_onset_rd.year - _onset_rd.year
                         - ((_today_onset_rd.month, _today_onset_rd.day)
                            < (_onset_rd.month, _onset_rd.day)))
        # ⭐ B25.5 (3. 10. 2026, M-131): z let nemoci se nic nevyvozuje ⇒
        # ⛔ žádná kategorie „rizika unawareness" (klíč zůstává None kvůli
        # tvaru JSON; šablona ho nečte).
    # M218: GMI vs. lab HbA1c delta (glycation gap)
    _gmi_hba1c_delta_rd = None
    if _up_rd and _up_rd.lab_hba1c is not None and _up_rd.lab_hba1c_date is not None and cgm.gmi_percent > 0:
        # AUD8-037 OPRAVENO (TZ-PACIENT 2026-09-22): zóna PACIENTA, ne serveru
        # — viz `_local_today_report()`. Ovlivňuje `days_since_lab` a s ním
        # příznak `reliable` (hranice 120 dní).
        _today_lab_rd = _local_today_report()
        _days_since_lab_rd = (_today_lab_rd - _up_rd.lab_hba1c_date).days
        _lab_val_rd = float(_up_rd.lab_hba1c)
        _delta_rd = round(cgm.gmi_percent - _lab_val_rd, 1)
        if abs(_delta_rd) <= 0.3:
            _interp_rd = "Dobrá shoda"
        elif _delta_rd > 0.3:
            _interp_rd = "GMI nadhodnocuje HbA1c"
        else:
            _interp_rd = "GMI podhodnocuje HbA1c"
        _gmi_hba1c_delta_rd = {
            "gmi_pct": cgm.gmi_percent,
            "lab_hba1c": _lab_val_rd,
            "delta": _delta_rd,
            "days_since_lab": _days_since_lab_rd,
            "interpretation": _interp_rd,
            "lab_date": _up_rd.lab_hba1c_date.strftime("%d.%m.%Y"),
            "reliable": _days_since_lab_rd <= 120,
        }
    advanced["gmi_hba1c_delta"] = _gmi_hba1c_delta_rd
    # M218: Age-based TIR/TBR goals (ADA Standards 2025)
    # ⭐ R10 / Q18 B2 (rozhodnutí majitele, ODPOVEDI §3): cíl TIR je VŽDY 70 %.
    # ⛔ Dřív se seniorům (tehdy věk > 65) tiše snížil na 50 % — ADA ho ale
    # váže na starší pacienty s KŘEHKÝM zdravím / komplikacemi, ne na věk sám
    # ⇒ zdravý 66letý s TIR 60 % „prošel" bez zvýraznění. Přísnější cíl
    # hypoglykémie < 1 % od 65 let zůstává (`tbr_goal`, `age_group="senior"`).
    # ⭐ D2-1 (3. 10. 2026, K-D1-1): text `tbr_goal` z JEDINÉ tabulky
    # SEMAFOR_PRAHY_B207 (dřív vlastní kopie „<1%" / „<4%"; hodnoty stejné).
    # ⭐ D3-1 (4. 10. 2026, K-D2-1): skupina z JEDINÉ funkce vekova_skupina()
    # — „od 65 let" = věk ≥ 65 včetně (dřív `> 65`, tedy až od 66 let).
    _tbr_goal_65_rd = f'<{SEMAFOR_PRAHY_B207["pod_3_9_65"]:g}%'
    _tbr_goal_std_rd = f'<{SEMAFOR_PRAHY_B207["pod_3_9"]:g}%'
    _age_group_rd = vekova_skupina(_up_age_rd)
    _tir_goal_rd = 70
    _tbr_goal_rd = _tbr_goal_65_rd if _age_group_rd == "senior" else _tbr_goal_std_rd
    advanced["user_profile"] = {
        "weight_kg": float(_up_rd.weight_kg) if _up_rd and _up_rd.weight_kg else None,
        "height_cm": float(_up_rd.height_cm) if _up_rd and _up_rd.height_cm else None,
        "birth_date": str(_up_rd.birth_date) if _up_rd and _up_rd.birth_date else None,
        "age": _up_age_rd,
        "diabetes_onset_date": str(_up_rd.diabetes_onset_date) if _up_rd and _up_rd.diabetes_onset_date else None,
        "dm1_years": _dm1_years_rd,  # M234
        "dm1_unawareness_risk": _dm1_unawareness_risk_rd,  # M234
        "lab_hba1c": float(_up_rd.lab_hba1c) if _up_rd and _up_rd.lab_hba1c else None,
        "lab_hba1c_date": str(_up_rd.lab_hba1c_date) if _up_rd and _up_rd.lab_hba1c_date else None,
        "tdd_per_kg": _up_tdd_kg_rd,                # M213 (L-05: sjednoceno)
        "tdd_per_kg_interp": _up_tdd_kg_interp_rd,  # M213 (L-05: sjednoceno)
        # ⭐ Cíl PACIENTA = měřítko HLAVNÍHO (headline) TIR v sestavě.
        # ⛔ Vedlejší, mezinárodní TIR je `advanced["tir_std_pct"]` a ⛔ NIKDY
        # se nepočítá odsud — viz STD_TIR_* na začátku modulu.
        "target_low": _tir_low,
        "target_high": _tir_high,
        "tir_goal": _tir_goal_rd,
        "tbr_goal": _tbr_goal_rd,
        "age_group": _age_group_rd,
        "iob_params": _up_iob_params_rd,               # M236b: dominant subtype params
        "iob_params_by_subtype": _IOB_PARAMS_BY_TYPE_RD,  # ⭐ B7: parametry uživatele
        "iob_aktivni_inzulin": _iob_aktivni_rd,           # ⭐ B7.4: řádek pro lékaře
        "insulin_subtype_detected": _detected_subtype_rd, # M236b: dominant subtype
        "insulin_subtype_source": _subtype_source_rd,     # M236b: "pen_table"|"dose_name"|"default"
        "pen_subtypes": _pen_subtypes_rd,                 # M236b: {insulin_name: subtype}
        # AUDIT-FIX 2026-06 v2 (kap. 2.5): stravovaci okno z profilu pacienta —
        # personalizace IF sekce reportu (profil ma prednost pred detekci z dat).
        # Pozn.: explicitni boolean flag "praktikuje IF" v profilu chybi; okno
        # start/end je nejblizsi dostupny udaj.
        "eating_window_start": float(_up_rd.eating_window_start) if _up_rd and _up_rd.eating_window_start is not None else None,
        "eating_window_end": float(_up_rd.eating_window_end) if _up_rd and _up_rd.eating_window_end is not None else None,
    }
    # ⭐ B20.7 (3. 10. 2026, M-133): od 65 let (Q18, B19.5 „(65+)") je cíl
    # pod 3,9 < 1 % i v semaforech bloků dne. Věk je známý až tady ⇒ semafor
    # se přehodnotí z už spočtených procent (⛔ nic se nepočítá znovu z dat).
    if _age_group_rd == "senior":
        for _blk207 in advanced.get("hypo_risk_blocks") or []:
            _blk207.update(hypo_semafor_b207(
                _blk207.get("tbr_pct"), _blk207.get("tbr2_pct"),
                _blk207.get("pokryti_pct"), senior=True, n=_blk207.get("n")))
            _blk207["senior"] = True

    # M302: GlucoBite Wellness Score
    _oura302 = advanced.get("oura") or {}
    _hrv_trend302 = (_oura302.get("hrv_trend") or {}).get("trend")
    # ⭐ 2026-09-09: sestava pacienta z registru zdrojů — bez prstenu je jeho
    # 100 % = CGM složky, ⛔ ne „2 z 5". Přehled chybí (None) → „nevíme".
    from services import wearable_source_registry as _wsr_gw
    # 🔴🔴 OPRAVA 18. 9. 2026 — skóre krmí MEZINÁRODNÍ TIR, ⛔ ne cíl pacienta.
    #
    # 🪤 CO TU BYLO: `tir=cgm.tir_percent`. To je TIR za cílem PACIENTA
    # (počítá se z `user_profiles.target_low/high`, ~ř. 5676). Dokud měl každý
    # výchozí 3,9–10,0, bylo to nerozeznatelné od mezinárodního čísla — a přesně
    # proto to nikdo neviděl. Jakmile si pacient nastaví vlastní (užší) cíl,
    # skóre by spadlo bez jakékoli změny jeho zdraví. To je ⛔ přesně ten stav,
    # který rozhodnutí majitele 18. 9. 2026 zakazuje (viz docstring
    # `_calc_gbite_wellness`, blok ⭐⭐⭐).
    #
    # ⚠️ ZMĚNA ČÍSLA: u pacienta s výchozím cílem 3,9–10,0 je výsledek
    # BIT-IDENTICKÝ (obě čísla vznikají z týchž `values` se stejnými prahy a
    # stejným zaokrouhlením na 1 des. místo). Liší se JEN tomu, kdo si cíl
    # přenastavil — a tam je nová hodnota ta správná.
    #
    # 🪤 Fallback pro n <= 1: `cgm.tir_percent` se plní až ve větvi `if n > 1`
    # (~ř. 5657), takže při jediném čtení v období zůstává na výchozí 0, kdežto
    # `tir_std_pct` by vrátil 0 nebo 100. ⛔ Tenhle degenerovaný případ vědomě
    # NEMĚNÍME — není součástí rozhodnutí a jedno čtení za období stejně nic
    # nevypovídá. (Úplná absence CGM má vlastní guard: `cgm_readings=0`
    # ⇒ `score: 0, unavailable: True`.)
    advanced["gbite_wellness"] = _calc_gbite_wellness(
        tir=advanced["tir_std_pct"] if n > 1 else cgm.tir_percent,
        period_days=days,
        hypo_events=hypo_ev,
        oura_readiness=_oura302.get("avg_readiness"),
        oura_sleep_score=_oura302.get("avg_sleep_score"),
        oura_hrv_trend=_hrv_trend302,
        cgm_readings=n,  # 2026-08-28: bez CGM ctení se skore NEPOCITA (viz fce)
        oura_state=_wsr_gw.states_by_key(_wearable_overview).get("oura"),
        # ⭐⭐ 2026-09-23 (rozhodnutí majitele): „Bez hypo" jen ze ZMĚŘENÝCH dnů.
        # ⛔ Žádná nová definice — `quality.valid_days` je existující počet
        # lokálních dnů s aspoň jedním čtením senzoru (`len(cgm.daily_tir)`).
        measured_days=quality.valid_days,
        # ⭐ R03 (V3-A 2026-09, rozhodnutí sekce 5): brána pokrytí ≥ 70 %.
        coverage_pct=cgm.sensor_active_percent,
    )

    # M309a: Nutrition source stats (jidla se ZNAMYMI sacharidy vs. bez nich)
    #
    # OPRAVA 2026-08-04: puvodni dotaz sahal na sloupec ``carbs_grams`` NA
    # UDALOSTI jidla, ktery NIKDY NEEXISTOVAL (viz models/meal_event.py — nese porci, ne
    # sacharidy). Kazdy render tedy skoncil na AttributeError, sekce spadla do
    # degraded_sections a v reportu TISE chybela. Sacharidy zijou v KATALOGU
    # (meals.carbs_grams) a prepocitavaji se na porci — viz
    # services/dose_enrichment.resolve_meal_carbs, jehoz podminky tady zrcadlime
    # (kladne carbs, kladna default porce, SHODNA jednotka porce). Okno je
    # [period_from, period_to) jako zbytek reportu (drive chybel horni limit,
    # takze by sekce michala i dnesni rozdelany den).
    try:
        _m309_where = [
            MealEvent.user_id == current_user.id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= period_from,
            MealEvent.timestamp < period_to,  # D2: half-open
        ]
        _m309_total = (await db.execute(
            select(func.count(MealEvent.id)).where(*_m309_where)
        )).scalar() or 0
        _m309_with_carbs = (await db.execute(
            select(func.count(MealEvent.id))
            .join(Meal, MealEvent.meal_id == Meal.id)
            .where(
                *_m309_where,
                Meal.carbs_grams.isnot(None),
                Meal.carbs_grams > 0,
                Meal.default_portion_value.isnot(None),
                Meal.default_portion_value > 0,
                Meal.default_portion_unit == MealEvent.portion_unit,
            )
        )).scalar() or 0
        advanced["nutrition_sources"] = {
            "total_meals": _m309_total,
            "with_carbs": _m309_with_carbs,
            "without_carbs": _m309_total - _m309_with_carbs,
            "carbs_pct": round(_m309_with_carbs / _m309_total * 100, 1) if _m309_total > 0 else 0,
        }
    except Exception as _e309:
        advanced["nutrition_sources"] = None
        _record_degraded(_degraded_sections, "nutrition", _e309)

    # ── 2026-07 (FB-R4 + Karta pacienta / Labs): GMI vs. MERENY (laboratorni)
    # HbA1c + posledni lab hodnoty per marker. ADITIVNI klice advanced[
    # "gmi_lab_hba1c"] a advanced["labs_latest"] — zadne EXISTUJICI cislo/text
    # reportu se nemeni (M218 gmi_hba1c_delta z profiloveho cache zustava beze
    # zmeny; tato sekce cte i novejsi zdroje). Tenant-scoped na current_user.id.
    # Zadna migrace — cte existujici tabulky lab_results (0050) a hba1c_readings
    # (0036). Kdyz data/tabulka chybi, klice jsou None a HTML sekce SKRYJE
    # (zadna chyba); vyjimka jde do degraded_sections + rollback (failnuty
    # SELECT nesmi otravit session pro dalsi dotazy reportu).
    try:
        from models.health_readings import Hba1cReading as _H1cLab
        from models.lab_result import LabResult as _LabResLb
        from utils.lab_catalog import LAB_CATALOG as _LAB_CAT_LB

        _lab_rows_lb = (await db.execute(
            select(_LabResLb)
            .where(_LabResLb.user_id == current_user.id)
            .order_by(_LabResLb.taken_at.desc(), _LabResLb.id.desc())
            # Ochrana reportu pred degenerovanym objemem; marker, jehoz NEJNOVEJSI
            # zaznam je az za 1000 novejsimi radky jinych markeru, se cely vynecha
            # (nikdy se nezobrazi starsi hodnota misto novejsi).
            .limit(1000)
        )).scalars().all()

        # Posledni hodnota per marker — radky jsou nejnovejsi-prvni, takze prvni
        # vyskyt test_code je jeho nejnovejsi zaznam.
        _latest_by_code_lb: dict = {}
        for _lr_lb in _lab_rows_lb:
            if _lr_lb.test_code not in _latest_by_code_lb:
                _latest_by_code_lb[_lr_lb.test_code] = _lr_lb

        _cat_by_code_lb = {_m_lb["code"]: _m_lb for _m_lb in _LAB_CAT_LB}
        _cat_order_lb = {_m_lb["code"]: _i_lb for _i_lb, _m_lb in enumerate(_LAB_CAT_LB)}
        _markers_lb = []
        for _code_lb, _lr_lb in _latest_by_code_lb.items():
            _cm_lb = _cat_by_code_lb.get(_code_lb)
            _ref_lo_lb, _ref_hi_lb, _ref_src_lb = _lr_lb.ref_low, _lr_lb.ref_high, "lab"
            if _ref_lo_lb is None and _ref_hi_lb is None:
                _ref_src_lb = None
                # Zaznam bez rozmezi → vychozi rozmezi katalogu (stejne jako UI),
                # ale JEN pri shodne jednotce — jinak by flag srovnaval jablka
                # s hruskami (napr. vit_d v ng/mL vs katalogove nmol/L).
                if _cm_lb is not None and ((_lr_lb.unit or "").strip().lower()
                                           == (_cm_lb["unit"] or "").strip().lower()):
                    _ref_lo_lb = _cm_lb["ref_low"]
                    _ref_hi_lb = _cm_lb["ref_high"]
                    if _ref_lo_lb is not None or _ref_hi_lb is not None:
                        _ref_src_lb = "catalog"
            if _ref_lo_lb is not None and _lr_lb.value < _ref_lo_lb:
                _flag_lb = "low"
            elif _ref_hi_lb is not None and _lr_lb.value > _ref_hi_lb:
                _flag_lb = "high"
            elif _ref_lo_lb is not None or _ref_hi_lb is not None:
                _flag_lb = "in"
            else:
                _flag_lb = None
            _markers_lb.append({
                "code": _code_lb,
                "label": _cm_lb["label"] if _cm_lb else _code_lb,
                "value": float(_lr_lb.value),
                "unit": _lr_lb.unit,
                "decimals": _cm_lb["decimals"] if _cm_lb else None,
                "ref_low": float(_ref_lo_lb) if _ref_lo_lb is not None else None,
                "ref_high": float(_ref_hi_lb) if _ref_hi_lb is not None else None,
                "ref_source": _ref_src_lb,  # "lab" | "catalog" | None
                "flag": _flag_lb,           # "low" | "high" | "in" | None
                "date": to_local(_lr_lb.taken_at).strftime("%d.%m.%Y"),
                "date_iso": to_local(_lr_lb.taken_at).date().isoformat(),
            })
        # Poradi = poradi katalogu (UI poradi, panely pohromade); nezname kody
        # na konec dle labelu.
        _markers_lb.sort(key=lambda _m_lb: (
            _cat_order_lb.get(_m_lb["code"], len(_cat_order_lb)), _m_lb["label"]))
        advanced["labs_latest"] = (
            {"count": len(_markers_lb), "markers": _markers_lb} if _markers_lb else None)

        # GMI vs. mereny HbA1c: nejnovejsi mereny HbA1c pres VSECHNY zdroje —
        # lab_results(test_code='hba1c') vs hba1c_readings (non-deleted) vs
        # profilovy cache (muze byt zapsan primo pres PUT /profile bez readingu).
        # Novejsi datum vyhrava; pri shode dne ma prednost strukturovanejsi
        # zdroj (lab_results > hba1c_readings > profile).
        _hb_cands_lb: list = []  # (datum, priorita, pct, zdroj, konverze, orig_val, orig_unit)
        _lab_hb_lb = _latest_by_code_lb.get("hba1c")
        if _lab_hb_lb is not None:
            _u_lb = (_lab_hb_lb.unit or "").strip().lower()
            if "mmol" in _u_lb:
                # IFCC (mmol/mol) → NGSP/DCCT (%): % = 0,0915×IFCC + 2,15
                _pct_lb = round(0.0915 * float(_lab_hb_lb.value) + 2.15, 1)
                _conv_lb = True
            else:
                # "%" / prazdna jednotka (katalogova jednotka hba1c je "%")
                _pct_lb = round(float(_lab_hb_lb.value), 1)
                _conv_lb = False
            # Sanity 3–20 % (stejny rozsah jako CHECK constraint hba1c_readings);
            # mimo rozsah = spatna jednotka/preklep → kandidat se NEpouzije.
            if 3.0 <= _pct_lb <= 20.0:
                _hb_cands_lb.append((
                    to_local(_lab_hb_lb.taken_at).date(), 2, _pct_lb, "lab_results",
                    _conv_lb, float(_lab_hb_lb.value), _lab_hb_lb.unit))
        _h1c_last_lb = (await db.execute(
            select(_H1cLab)
            .where(_H1cLab.user_id == current_user.id,
                   _H1cLab.is_deleted == False)  # noqa: E712
            .order_by(_H1cLab.measured_at.desc())
            .limit(1)
        )).scalars().first()
        if _h1c_last_lb is not None:
            _hb_cands_lb.append((
                to_local(_h1c_last_lb.measured_at).date(), 1,
                round(float(_h1c_last_lb.value), 1), "hba1c_readings",
                False, float(_h1c_last_lb.value), "%"))
        if _up_rd and _up_rd.lab_hba1c is not None and _up_rd.lab_hba1c_date is not None:
            _hb_cands_lb.append((
                _up_rd.lab_hba1c_date, 0,
                round(float(_up_rd.lab_hba1c), 1), "profile",
                False, float(_up_rd.lab_hba1c), "%"))

        if _hb_cands_lb and cgm.gmi_percent > 0:
            _best_lb = max(_hb_cands_lb, key=lambda _c_lb: (_c_lb[0], _c_lb[1]))
            (_hb_date_lb, _hb_prio_lb, _hb_pct_lb, _hb_src_lb,
             _hb_conv_lb, _hb_orig_lb, _hb_orig_u_lb) = _best_lb
            # Delta ze ZAOKROUHLENYCH (= zobrazenych) hodnot, aby si cisla v
            # sekci navzajem sedela (cgm.gmi_percent uz JE round na 1 dp).
            _hb_delta_lb = round(cgm.gmi_percent - _hb_pct_lb, 1)
            # TZ-PACIENT (2026-09-22): dnesek pres SPOLECNY helper, ⛔ ne dalsi
            # kopie vyrazu — dny od odberu musi sedet s `gmi_hba1c_delta` vyse.
            _days_lab_lb = (_local_today_report() - _hb_date_lb).days
            if abs(_hb_delta_lb) <= 0.3:
                _hb_agree_lb = "good"
            elif _hb_delta_lb > 0.3:
                _hb_agree_lb = "gmi_higher"
            else:
                _hb_agree_lb = "gmi_lower"
            advanced["gmi_lab_hba1c"] = {
                "gmi_pct": cgm.gmi_percent,
                "gmi_mmolmol": cgm.gmi_mmolmol,
                "lab_hba1c_pct": _hb_pct_lb,
                "delta_pct": _hb_delta_lb,
                # strojove citelna shoda; text mapuje HTML sablona (i18n)
                "agreement": _hb_agree_lb,  # "good" | "gmi_higher" | "gmi_lower"
                "lab_date": _hb_date_lb.strftime("%d.%m.%Y"),
                "lab_date_iso": _hb_date_lb.isoformat(),
                "days_since_lab": _days_lab_lb,
                "stale": _days_lab_lb > 120,  # stejny prah jako M218 "reliable"
                "source": _hb_src_lb,
                "converted_from_mmolmol": _hb_conv_lb,
                "original_value": _hb_orig_lb,
                "original_unit": _hb_orig_u_lb,
            }
        else:
            # Chybejici mereny HbA1c NEBO zadne CGM/GMI → sekce se skryje.
            advanced["gmi_lab_hba1c"] = None
    except Exception as _e_labs:
        advanced["labs_latest"] = None
        advanced["gmi_lab_hba1c"] = None
        _record_degraded(_degraded_sections, "labs", _e_labs)
        try:
            # Failnuty SELECT (napr. jeste nenasazena tabulka lab_results) by
            # jinak otravil transakci pro vsechny nasledujici dotazy reportu.
            await db.rollback()
        except Exception:
            logger.exception("labs: rollback po chybe sekce selhal")

    # M297: Data source transparency — inject into advanced
    _oura_av297 = _oura302.get("available", False)
    _oura_d297 = _oura302.get("days", 0)
    # ⭐ R-1.9 (7. 10. 2026, N-2 / DO-2): ZOBRAZENÝ počet dní Oury v řádcích
    # „Zdroje dat" jen za UZAVŘENÉ dny (datum < dnešní lokální datum).
    # ⛔ `advanced["oura"]["days"]` (= počet nocí Oura sekce, okno do dneška)
    # se NEMĚNÍ — je to n analýzy (korelace Oura × CGM, HRV trend, SpO2).
    # ✅ R-2 a (majitel 3. 11. 2026): okno samotné Oura analýzy už končí
    # včerejškem ⇒ obě čísla se shodují (filtr níž zůstává jako pojistka).
    _oura_d297 = _r19_uzavrene_dny_z_daily(_oura302.get("daily"), _today_local.date(),
                                           _oura_d297)
    _bp_c297 = (advanced.get("blood_pressure") or {}).get("count", 0)
    # ⭐ 2026-09-09: přehled wearables pacienta (registr) — čte ho šablona
    # (sekce „Zdroje dat" na začátku, Wellness box, texty o hodinkách).
    advanced["wearable_sources"] = _wearable_overview
    if _wearable_overview_exc is not None:
        _record_degraded(_degraded_sections, "wearable_sources", _wearable_overview_exc)
    # ⭐ 18. 9. 2026: pokrytí kroků se počítá mnohem výš (přes resolver),
    # kde `_degraded_sections` ještě neexistuje — proto se sem odložila
    # výjimka. ⛔ Aby se 0 z poruchy nedala splést s 0 z nedostatku dat.
    if _steps_cov_exc is not None:
        _record_degraded(_degraded_sections, "dq_steps_days", _steps_cov_exc)
    # ⭐⭐ 2026-09-09: KVALITA DAT z wearables — individuální 100 % = nejlepší
    # den pacienta v období, per zdroj, který MÁ (zadání majitele). Zdroj,
    # který nemá, do čísla nevstupuje. ⛔ Nesouvisí s CGM pokrytím
    # (`quality.cgm_coverage_pct`) ani s dávkováním. FAIL-SAFE: chyba → None.
    advanced["wearable_data_quality"] = None
    if _wearable_overview:
        try:
            advanced["wearable_data_quality"] = await _wsr_rd.build_report_data_quality(
                db, current_user.id, period_from, period_to, _wearable_overview,
                tz_name=_report_tz_sql())
        except Exception as _e_wdq:
            _record_degraded(_degraded_sections, "wearable_data_quality", _e_wdq)
            logger.exception("wearable_data_quality: vypocet selhal — report pokracuje")
            try:
                await db.rollback()
            except Exception:
                logger.exception("wearable_data_quality: rollback po chybe selhal")
    advanced["data_sources_used"] = _build_data_sources_used(
        has_garmin=garmin_cnt > 0,
        oura_avail=_oura_av297, oura_days=_oura_d297,
        hr_days=_hr_days, stress_days=_stress_days,
        steps_days=_steps_days, sleep_nights=_sleep_nights,
        bp_count=_bp_c297, has_insulin=len(rapid) > 0,
        cgm_pct=cgm.sensor_active_percent,
        cgm_source=_cgm_primary_var.get(),
        # GB-CGM-PRIMARY: + z jakych CGM zdroju a v jakych usecich report cerpal
        cgm_segments=_cgm_segments_var.get(),
        period_from=period_from, period_to=period_to,
        # ⭐ R-1.9: zobrazený počet jídel jen za uzavřené dny (viz výš)
        meal_cnt=_meal_cnt_zobrazeny_r19, period_days=days,
        sleep_source=_sleep_primary_source,  # M330: slouceny zdroj spanku
        # ⭐ 2026-08-27: zdroj kroku uz NENI zadratovany „Garmin CIQ" —
        # bere se z resolveru (kdo realne vyhral). Bez toho by report po
        # vymene zarizeni tvrdil neco jineho, nez odkud data opravdu jsou.
        steps_source=(advanced.get("activity_cgm") or {}).get("steps_source"),
        # ⭐ 2026-09-09: třístavové řádky (True / False / None = zdroj nepoužíván)
        wearable_overview=_wearable_overview,
    )

    # D4 (2026-08): porovnani DVOU CGM zdroju, ktere bezely SOUCASNE.
    # Cely vypocet zije v services/cgm_source_comparison.py — tenhle soubor uz
    # zadny dalsi monolit neunese. Sekce se sama vypne, kdyz nebezely dva
    # senzory naraz ({"available": False}), takze u bezneho uzivatele stoji
    # jeden agregacni dotaz bez prenosu radku.
    # ⚠️ ZAMERNE NEPOUZIVA zdrojovy predikat CGM_SENSOR_ONLY (segmenty) — ten
    # pri soubehu necha v kazdem okamziku vyhrat jen JEDEN zdroj, takze by
    # porovnani nemelo co porovnavat. Filtr kvality (quality_flag/kalibrace/
    # soft-delete) je shodny. Sekce je popisna a NEvstupuje do zadne metriky.
    try:
        advanced["cgm_source_comparison"] = await cgm_source_comparison.build_cgm_source_comparison(
            db, current_user.id, period_from, period_to, cpu=_cpu)
    except Exception as _ecmp:
        advanced["cgm_source_comparison"] = {"available": False, "reason": "error"}
        _record_degraded(_degraded_sections, "cgm_source_comparison", _ecmp)

    # M320 (Uloha 5.2): snapshot metrik pro dlouhodoby trend — L-05: EXPLICITNI
    # side-effect rizeny parametrem save_snapshot (dnes True jen z interni/HTML
    # cesty; API endpoint snapshot nikdy neukladal). UPSERT dle (user_id,
    # prazske datum, period_days); zabaleno v try/except: chyba zapisu
    # snapshotu NESMI shodit generovani reportu (jen log + degraded sekce).
    if save_snapshot:
        try:
            await _save_report_snapshot(db, current_user.id, days, cgm, insulin, advanced,
                                        days_with_data=_dny_s_daty_rd)  # NOC-REP-05
        except Exception as _e320:
            logger.exception("M320: ulozeni report snapshotu selhalo — report pokracuje")
            _record_degraded(_degraded_sections, "snapshot", _e320)
            try:
                await db.rollback()  # session musi zustat pouzitelna (AGP dotazy nasleduji)
            except Exception:
                logger.exception("M320: rollback po chybe snapshotu selhal")

    # O-05: propis SELHALYCH nepovinnych sekci do quality (viditelne v datech).
    quality.degraded_sections = _degraded_sections

    return ReportDataResponse(
        period_days=days, period_from=period_from.isoformat(),
        period_to=period_to.isoformat(), generated_at=now.isoformat(),
        patient_name=patient_name,
        cgm=cgm, insulin=insulin, quality=quality, advanced=advanced)


@router.get("/agp-data", response_model=List[AGPDataPoint],
            summary="AGP percentile data for chart (M150bc)")
async def get_agp_data(
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Calculates AGP percentiles (5/25/50/75/95) for each 15-min block over 24h
    (B21.4: time-weighted, slot only with data from >= 7 different days)."""
    # P-04 (2026-07): AGP sloty (to_local) jedou v zone
    # UZIVATELE z profilu; fallback Europe/Prague → beze zmeny pro Prahu.
    _report_tz_var.set(await resolve_user_timezone(db, current_user.id))
    # ⭐ B21.4 (R08): okno MÁ horní mez „teď" (dřív bez ní — budoucí /
    # chybně datovaná čtení by vstoupila do percentilů).
    _agp_now = datetime.now(timezone.utc)
    since = _agp_now - timedelta(days=days + 1)

    # NALEZ-4 (2026-07-31): arbitraz CGM zdroju i pro TENTO endpoint. Bez ni se
    # pri soubehu Libre+Dexcom scitaly body obou senzoru do stejneho 5min bloku
    # → zdvojene vzorky v percentilech AGP. Musi byt PRED dotazem nize (filtr
    # CGM_SENSOR_ONLY se vyhodnocuje az pri stavbe dotazu). Okno = presne okno
    # dotazu; horni mez `now` (dotaz sam horni mez nema — segmenty maji posledni
    # `end=None`, takze i cteni prichozi behem requestu spadne pod vlastnika).
    await _apply_cgm_sources(db, current_user.id, since, _agp_now, where="agp")

    # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): + CGM_SENSOR_ONLY (AGP percentily
    # jen ze senzorovych cteni — manualni body zkresluji pasma)
    result = await db.execute(
        select(GlucoseReading.value, GlucoseReading.timestamp)
        .where(GlucoseReading.user_id == current_user.id,
               GlucoseReading.timestamp >= since,
               GlucoseReading.timestamp < _agp_now,  # B21.4: horní mez
               *CGM_SENSOR_ONLY)
        .order_by(GlucoseReading.timestamp.asc()))
    readings = result.fetchall()

    if not readings:
        return []

    # AUDIT-FIX 2026-07 (kap. 1 timezone): AGP sloty z lokálního času, ne UTC.
    # ⭐ B21.4: sloty 15 min, vážené časem, slot jen ze ≥ 7 různých dní —
    # TATÁŽ funkce jako AGP v reportu (`_agp_body`). Appka dostane jen sloty
    # s daty (pole jsou float ⇒ zpětně kompatibilní, žádné `null`).
    points = _agp_body(readings, (since, _agp_now), s_mezerami=False)
    logger.info("agp.calc", readings=len(readings), filled_blocks=len(points), days=days)
    return [AGPDataPoint(**p) for p in points]


# ─── M150q: Historical trend analysis ────────────────────────────

def _calendar_month_windows(period_to: datetime, months_back: int = 12,
                            tz=None) -> list:
    """R02 (audit 2026-09-23, vlna V3-A): KALENDÁŘNÍ měsíce v zóně pacienta.

    Vrací ``[(start, end, days, year, month)]`` od nejstaršího, ``start``/``end``
    jsou UTC instanty, okno je HALF-OPEN ``[start, end)``:
    ``start`` = 1. den měsíce 00:00 LOKÁLNĚ, ``end`` = 1. den dalšího měsíce
    00:00 lokálně, u posledního (rozběhnutého) měsíce oříznuto na
    ``period_to`` (stejná konvence jako celý report — D2 half-open).
    ``days`` = počet kalendářních dnů v okně (jmenovatel pokrytí).

    Poslední měsíc = měsíc, do kterého patří POSLEDNÍ okamžik reportu
    (``period_to`` − 1 µs, lokálně) — report končící 1. 3. 00:00 má jako
    poslední únor, ne rozběhnutý březen s nula dny.

    Dřív: ``target = period_to − i × 30 dní`` a měsíc z UTC data ⇒ asi v šestině
    dnů v roce jeden měsíc dvakrát a jiný (typicky únor) vůbec.
    """
    tz = tz or _report_tz()
    end_local = period_to.astimezone(tz)
    last_instant = end_local - timedelta(microseconds=1)
    y, m = last_instant.year, last_instant.month
    out = []
    for i in range(months_back - 1, -1, -1):
        yy, mm = y, m - i
        while mm <= 0:
            mm += 12
            yy -= 1
        start_local = datetime(yy, mm, 1, tzinfo=tz)
        ny, nm = (yy + 1, 1) if mm == 12 else (yy, mm + 1)
        next_local = datetime(ny, nm, 1, tzinfo=tz)
        stop_local = min(next_local, end_local)
        days = max(0, (stop_local.date() - start_local.date()).days)
        out.append((start_local.astimezone(timezone.utc),
                    stop_local.astimezone(timezone.utc), days, yy, mm))
    return out


class _cgm_sources_for_window:
    """R01 (audit 2026-09-23, vlna V3-A): CGM arbitráž pro VLASTNÍ okno dotazu.

    ``get_historical_trend`` (12 měsíců) a ``_compute_prev_period_diff``
    (předchozí období) čtou data MIMO okno hlavního reportu. S arbitráží
    hlavního okna platil mimo něj „nejbližší známý vlastník" — po přechodu
    Libre → Dexcom tak byl vlastníkem celé minulosti Dexcom a všechny staré
    měsíce z Libre vypadaly jako „bez dat".

    Async context manager: na vstupu spočítá zdroje a segmenty pro
    ``[od, do)`` (``_load_cgm_sources`` — tatáž arbitráž jako hlavní report),
    nastaví contextvary a na výstupu VŽDY vrátí kontext hlavního reportu
    (i při výjimce). FAIL-SAFE: když výpočet zdrojů selže, kontext se nemění
    (= chování před opravou) a jen se zaloguje.
    """

    def __init__(self, db, user_id: int, window_from: datetime,
                 window_to: datetime, where: str):
        self._args = (db, user_id, window_from, window_to)
        self._where = where
        self._tokens = None

    async def __aenter__(self):
        try:
            primary, segments = await _load_cgm_sources(*self._args)
        except Exception:
            logger.exception("cgm_segments: arbitraz okna selhala — beru kontext reportu",
                             where=self._where)
            return self
        self._tokens = (_cgm_primary_var.set(primary), _cgm_segments_var.set(segments))
        return self

    async def __aexit__(self, *exc):
        if self._tokens is not None:
            _cgm_primary_var.reset(self._tokens[0])
            _cgm_segments_var.reset(self._tokens[1])
        return False


#: R01 (V3-OPRAVY): velikost dávky při čtení CGM trendu (viz get_historical_trend).
_TREND_CGM_CHUNK = 10000


async def get_historical_trend(user_id: int, db: AsyncSession, period_to: datetime, months_back: int = 12) -> dict:
    """Monthly trend of CGM + insulin metrics over last N months.
    M204: Added hypo_count per month (detect_hypo_events from timestamped CGM rows).

    ⭐ R02 (V3-A 2026-09): měsíce = KALENDÁŘNÍ měsíce v zóně pacienta, okna
    half-open ``[1. den 00:00, 1. den dalšího měsíce 00:00)``, poslední
    oříznutý na ``period_to`` — viz :func:`_calendar_month_windows`.
    ⭐ R01 (V3-A 2026-09): CGM arbitráž zdrojů pro CELÝ rozsah trendu
    (:class:`_cgm_sources_for_window`), po výpočtu se kontext hlavního reportu
    vrátí.

    PERF-FIX 2026-07: N+1 odstranena — misto ~2 dotazu PER MESIC (CGM +
    InsulinDose) jeden RANGE dotaz na kazdy zdroj pres sjednoceni vsech
    mesicnich oken + bucketovani v Pythonu (bisect na serazenych timestampech).
    Dotazy MAJI order_by(timestamp.asc()), takze cgm_rows_m i vstup do
    daily_tdd_local jsou vzestupne → detect_hypo_events (order-sensitive
    pre_buf) funguje stejne jako driv. Prazdny mesic (<100 CGM) → has_data False.
    """
    _months = _calendar_month_windows(period_to, months_back)
    _range_start = _months[0][0]
    _range_end = _months[-1][1]  # half-open: < _range_end (= period_to)

    # ⭐ V3-OPRAVY R01 (V3-REVIZE L1, 26. 9. 2026): JEDEN dotaz místo dvou
    # (dřív `_load_cgm_sources` (source, timestamp) + hodnoty s
    # `CGM_SENSOR_ONLY` nad stejnými 12 měsíci) a arbitráž + výběr řádků
    # MIMO event loop. Výsledek identický (parita:
    # `tests/test_v3_opravy_2026_09_26.py::test_r01_*`).
    # FAIL-SAFE: když rychlá cesta selže, jede původní (dva dotazy).
    # ⭐ Řádky se čtou PO DÁVKÁCH (`stream` + `partitions`): 12 měsíců
    # minutového Libre = ~0,5 mil. řádků a jejich převod na Row objekty
    # najednou (`fetchall`) držel loop ~1,3 s; po dávkách se loop mezi nimi
    # dostane ke slovu (měřeno max ~0,2 s — záznam V3-OPRAVY).
    try:
        _rows = []
        _res = await db.stream(
            select(GlucoseReading.source, GlucoseReading.value,
                   GlucoseReading.timestamp, GlucoseReading.quality_flag)
            .where(GlucoseReading.user_id == user_id,
                   # ⚠️ Základní filtr DOSLOVA z `_load_cgm_sources`.
                   GlucoseReading.source.notin_(("manual", "mock")),
                   GlucoseReading.is_calibration == False,  # noqa: E712
                   GlucoseReading.is_deleted == False,  # noqa: E712
                   GlucoseReading.timestamp >= _range_start,
                   GlucoseReading.timestamp < _range_end)  # half-open
            .order_by(GlucoseReading.timestamp.asc()))
        async for _part in _res.partitions(_TREND_CGM_CHUNK):
            _rows.extend(_part)
        _tz = _report_tz()
        _primary, _segments, _cgm_all = await _cpu(
            _trend_cgm_from_one_query, _rows,
            _tz, _cgm_window_period_days(_range_start, _range_end, _tz))
        del _rows
    except Exception:
        logger.exception("trend: jednodotazova arbitraz selhala — puvodni cesta")
        async with _cgm_sources_for_window(db, user_id, _range_start, _range_end,
                                           where="trend"):
            return await _historical_trend_rows(
                user_id, db, _months, _range_start, _range_end)

    _tokens = (_cgm_primary_var.set(_primary), _cgm_segments_var.set(_segments))
    try:
        return await _historical_trend_rows(
            user_id, db, _months, _range_start, _range_end, _cgm_all=_cgm_all)
    finally:
        _cgm_primary_var.reset(_tokens[0])
        _cgm_segments_var.reset(_tokens[1])


async def _historical_trend_rows(user_id: int, db: AsyncSession, _months: list,
                                 _range_start: datetime, _range_end: datetime,
                                 *, _cgm_all: list | None = None) -> dict:
    """Tělo :func:`get_historical_trend` (běží uvnitř arbitráže okna trendu).

    ``_cgm_all`` = už vybraná CGM čtení (R01 V3-OPRAVY, seřazená podle času);
    ``None`` ⇒ původní dotaz s ``CGM_SENSOR_ONLY`` (fail-safe cesta a
    referenční cesta paritního testu)."""
    # M204: fetch timestamp too for hypo detection
    # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): + CGM_SENSOR_ONLY (mesicni TIR/GMI/CV
    # konzistentni s hlavnim reportem)
    if _cgm_all is None:
        _cgm_all = (await db.execute(
            select(GlucoseReading.value, GlucoseReading.timestamp).where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.timestamp >= _range_start,
                GlucoseReading.timestamp < _range_end,  # R02: half-open
                *CGM_SENSOR_ONLY
            ).order_by(GlucoseReading.timestamp.asc()))).fetchall()
    _cgm_ts = [r.timestamp for r in _cgm_all]  # serazeno asc → bisect

    # AUDIT-FIX 2026-06 2.3: sjednoceno na sdileny vypocet daily_tdd_local
    # (filtr TDD_TYPES, lokalni Prague datum, prumer pres dny S DATY).
    # Drive: sum(VSECH typu) / pocet dnu v mesici → jiny jmenovatel i
    # jina mnozina nez hlavni report a graf.
    _tdd_all = (await db.execute(
        select(InsulinDose.timestamp, InsulinDose.amount, InsulinDose.insulin_type).where(
            InsulinDose.user_id == user_id, InsulinDose.is_deleted == False,  # noqa: E712  # SQLAlchemy filtr (viz výše)
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.timestamp >= _range_start,
            InsulinDose.timestamp < _range_end  # R02: half-open
        ).order_by(InsulinDose.timestamp.asc()))).fetchall()
    _tdd_ts = [d.timestamp for d in _tdd_all]  # serazeno asc → bisect

    monthly_data = []
    for month_start, month_end, last_day, _yy, _mm in _months:
        # R02: half-open [month_start, month_end) → bisect_left na obou koncích.
        # `last_day` = počet dnů v okně (u rozběhnutého měsíce oříznutý).
        _lo = bisect.bisect_left(_cgm_ts, month_start)
        _hi = bisect.bisect_left(_cgm_ts, month_end)
        cgm_rows_m = _cgm_all[_lo:_hi]
        cgm_vals = [r.value for r in cgm_rows_m]
        # R02: popisek z (rok, měsíc) LOKÁLNÍHO kalendáře; bez `%-m` (glibc-only).
        _month_key = f"{_yy:04d}-{_mm:02d}"
        _month_label = f"{_mm}/{_yy % 100:02d}"

        if len(cgm_vals) < 100:
            _empty_month_coverage = _calculate_cgm_coverage(
                [r.timestamp for r in cgm_rows_m], last_day,
                window=(month_start, month_end))
            monthly_data.append({"month": _month_key,
                                 "month_label": _month_label,
                                 "has_data": False,
                                 "coverage_pct": _empty_month_coverage["coverage_pct"],
                                 "missing_hours": _empty_month_coverage["missing_hours"]})
            continue

        n = len(cgm_vals)
        # ⭐ B21.1 (2. 10. 2026): měsíční trend vážený ČASEM (stejná funkce jako
        # headline). SD přes `gs.mean_sd_cv` (výběrová; dřív populační ÷ n —
        # při ≥ 100 čteních rozdíl pod 0,1 bodu CV).
        _vahy_m = gs.vahy_casem([r.timestamp for r in cgm_rows_m],
                                okno=(month_start, month_end))
        avg, sd, cv_val = gs.mean_sd_cv(cgm_vals, vahy=_vahy_m)
        _bands_m = gs.glucose_band_percentages(
            cgm_vals, tir_low=STD_TIR_LOW, tir_high=STD_TIR_HIGH, vahy=_vahy_m)
        # ⭐ 18. 9. 2026 — NÁLEZ A VĚDOMÉ ROZHODNUTÍ: 12měsíční trend počítá TIR
        # za MEZINÁRODNÍM rozmezím (STD_TIR_*), ⛔ NE za cílem pacienta.
        #
        # 🪤 Do 18. 9. 2026 to byl SKRYTÝ hardcode (`3.9 <= v <= 10.0` inline)
        # a nikde se nepsalo, že jde o jiné měřítko než headline TIR.
        # Chování se ⛔ NEMĚNÍ — mění se to, že je to pojmenované a olabelované:
        #   * trend je řada 12 čísel v čase. Cíl v profilu si pacient může
        #     kdykoli přenastavit, ale historická měsíční čísla by se tím
        #     PŘEPOČÍTALA CELÁ. V sestavě by to vypadalo jako skokové
        #     zlepšení/zhoršení pacienta, přitom by se změnilo jen měřítko.
        #     (Táž úvaha jako u Wellness Score — rozhodnutí majitele 18. 9. 2026.)
        #   * je to týž důvod, proč je nad grafem popisek s rozsahem 3,9–10,0
        #     (`report_html.py`, sekce „Dlouhodoby trend").
        # ⚠️ Kdyby se to někdy mělo sjednotit s cílem pacienta, musí se ZÁROVEŇ
        # změnit popisek v šabloně — jinak report zase tvrdí něco jiného, než
        # počítá.
        # B21.1: stejné nerovnosti (STD_TIR_LOW <= v <= STD_TIR_HIGH, v < 3,9),
        # jen vážené časem.
        tir_val = _bands_m["tir"]
        tbr_val = _bands_m["tbr1"]
        gmi_val = gs.gmi_percent(avg)

        _t_lo = bisect.bisect_left(_tdd_ts, month_start)
        _t_hi = bisect.bisect_left(_tdd_ts, month_end)  # R02: half-open
        # P-04: denni buckety v report tz (per-user; default Prague beze zmeny)
        avg_tdd = avg_tdd_from_daily(daily_tdd_local(_tdd_all[_t_lo:_t_hi], tz=_report_tz()))

        # M204: hypo count per month using detect_hypo_events
        _hypo_ev_m = await _cpu(detect_hypo_events, cgm_rows_m)  # AUD8-015

        # GB-CGM-COVERAGE: segmenty jsou na krajich NEOMEZENE, takze i mesice
        # mimo reportove okno maji vlastnika a kadenci (a kdyz mel tehdy zdroj
        # jinou kadenci, odhad z dat mesice jmenovatel jeste zvedne).
        _month_coverage = _calculate_cgm_coverage(
            [r.timestamp for r in cgm_rows_m], last_day,
            window=(month_start, month_end))
        coverage_pct = _month_coverage["coverage_pct"]
        # ⭐ NOC-REP-05 (3. 10. 2026, brána B19.1): měsíc se ≥ 100 čteními, ale
        # pod 10 dní s ≥ 70 % dat ⇒ GMI None (šablona „—", šipka „vs predchozi
        # mesic" se nepočítá). Dřív stačilo 100 čtení (~8 h) na „GMI 6,8 %".
        _dny_m = _dny_s_daty([r.timestamp for r in cgm_rows_m], month_start, month_end)
        _gmi_m = round(gmi_val, 1) if gs.gmi_stav(_dny_m) != "malo_dat" else None
        monthly_data.append({
            "month": _month_key, "month_label": _month_label,
            "has_data": True, "low_coverage": coverage_pct < 70,
            "coverage_pct": coverage_pct,
            "missing_hours": _month_coverage["missing_hours"],
            "tir": round(tir_val, 1), "tbr": round(tbr_val, 1),
            "gmi": _gmi_m, "days_with_data": _dny_m, "cv": round(cv_val, 1),
            "avg_glucose": round(avg, 2), "tdd": round(avg_tdd, 1), "readings": n,
            "hypo_count": len(_hypo_ev_m)})

    return {"monthly": monthly_data,
            "has_historical": any(d["has_data"] for d in monthly_data[:-1]),
            # ⭐ 18. 9. 2026: měřítko jde ven S DATY, ať si ho šablona nemusí
            # (a nemohla) vymyslet. Viz komentář u `tir_val` výše.
            "tir_scale": {"low": STD_TIR_LOW, "high": STD_TIR_HIGH,
                          "kind": "international"}}


async def _compute_prev_period_diff(user_id: int, db: AsyncSession,
                                    period_from: datetime, days: int,
                                    tir_low: float = STD_TIR_LOW,
                                    tir_high: float = STD_TIR_HIGH) -> dict:
    """M204: Compute key CGM/insulin metrics for the previous equivalent period.
    Previous period = [period_from - days, period_from)  (R09: half-open jako
    hlavní report — bod přesně o půlnoci patří AKTUÁLNÍMU období).
    Returns diff dict; available=False if <70% CGM coverage or <100 readings.

    ⭐ R09 (audit 2026-09-23, vlna V3-A): STEJNÁ MĚŘÍTKA jako hlavní report,
    jinak renderer odečítá nesouměřitelná čísla:
      * ``tir_pct`` za CÍLEM PACIENTA (``tir_low``–``tir_high``, volající
        předává meze z profilu — tytéž jako headline TIR; výchozí 3,9–10,0
        jen pro volání bez profilu). Dřív natvrdo 3,9–10,0 ⇒ pacient s cílem
        3,8–7,8 viděl „TIR ⬇ −25 %" i při stejných datech.
      * ``tbr1_pct`` = KUMULATIVNÍ < 3,9 (vč. < 3,0), jako
        ``cgm.tbr1_percent``. Dřív 3,0 ≤ v < 3,9.
      * výstup nese ``tir_scale`` a ``tbr1_definition``, ať je měřítko vidět.
    ⭐ R01: CGM arbitráž zdrojů pro okno PŘEDCHOZÍHO období
    (:class:`_cgm_sources_for_window`), pak návrat kontextu hlavního reportu.
    """
    prev_to = period_from
    # AUDIT-FIX 2026-07 (kap. 2.7): DST-safe i predchozi obdobi — stejny vzor
    # (prev_to je prazska pulnoc jako UTC instant; wall-clock krok N dni zpet).
    prev_from = prague_period_start(to_local(prev_to), days)

    async with _cgm_sources_for_window(db, user_id, prev_from, prev_to,
                                       where="prev_period"):
        # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): + CGM_SENSOR_ONLY (srovnani period
        # konzistentni s hlavnim vypoctem TIR/GMI/CV)
        cgm_q = await db.execute(
            select(GlucoseReading.value, GlucoseReading.timestamp).where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.timestamp >= prev_from,
                GlucoseReading.timestamp < prev_to,  # R09: half-open
                *CGM_SENSOR_ONLY
            ).order_by(GlucoseReading.timestamp.asc()))
        rows = cgm_q.fetchall()
        _prev_coverage = _calculate_cgm_coverage([r.timestamp for r in rows], days,
                                                 window=(prev_from, prev_to))
    vals = [r.value for r in rows]
    n = len(vals)
    _tir_scale = {"low": tir_low, "high": tir_high,
                  "kind": ("international"
                           if abs(tir_low - STD_TIR_LOW) < 0.05
                           and abs(tir_high - STD_TIR_HIGH) < 0.05
                           else "personal")}
    coverage_pct = _prev_coverage["coverage_pct"]
    prev_from_iso = prev_from.isoformat()
    prev_to_iso = prev_to.isoformat()

    if n < 100:
        return {"available": False, "reason": "insufficient_data",
                "period_from": prev_from_iso, "period_to": prev_to_iso,
                "coverage_pct": coverage_pct,
                "missing_hours": _prev_coverage["missing_hours"]}
    if coverage_pct < 70:
        return {"available": False, "reason": "low_coverage",
                "period_from": prev_from_iso, "period_to": prev_to_iso,
                "coverage_pct": coverage_pct,
                "missing_hours": _prev_coverage["missing_hours"]}

    # ⭐ B21.1 (2. 10. 2026): váhy ČASEM jako headline (R09: tatáž funkce).
    # Průměr a SD přes `gs.mean_sd_cv` — dřív tu byla populační SD (÷ n), headline
    # má výběrovou (÷ n − 1); při stovkách čtení je rozdíl pod 0,1 bodu CV.
    _vahy_prev = gs.vahy_casem([r.timestamp for r in rows], okno=(prev_from, prev_to))
    avg, sd, cv = gs.mean_sd_cv(vals, vahy=_vahy_prev)
    # R09: tatáž funkce a tytéž nerovnosti jako headline (gs.glucose_band_percentages).
    _pb = gs.glucose_band_percentages(vals, tir_low=tir_low, tir_high=tir_high,
                                      vahy=_vahy_prev)
    tir = _pb["tir"]
    tbr1 = _pb["tbr1"]   # kumulativní < 3,9 (vč. < 3,0)
    tbr2 = _pb["tbr2"]
    gmi = gs.gmi_percent(avg)
    # ⭐ NOC-REP-05 (3. 10. 2026, brána B19.1): předchozí období pod 10 dní
    # s ≥ 70 % dat ⇒ `gmi_pct` None (šablona „—"). Typicky 7denní report:
    # předchozí týden má nejvýš 7 dní ⇒ GMI se nesrovnává.
    _dny_prev = _dny_s_daty([r.timestamp for r in rows], prev_from, prev_to)
    hypo_ev = detect_hypo_events(rows)

    # AUDIT-FIX 2026-06 2.3: sjednoceno na sdileny vypocet daily_tdd_local
    # (filtr TDD_TYPES, lokalni Prague datum, prumer pres dny S DATY) —
    # stejny vzorec jako hlavni report a graf daily_tdd.
    ins_q = await db.execute(
        select(InsulinDose.timestamp, InsulinDose.amount, InsulinDose.insulin_type).where(
            InsulinDose.user_id == user_id, InsulinDose.is_deleted == False,  # noqa: E712  # SQLAlchemy filtr (viz výše)
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.timestamp >= prev_from, InsulinDose.timestamp < prev_to))
    # P-04: denni buckety v report tz (per-user; default Prague beze zmeny)
    avg_tdd = avg_tdd_from_daily(daily_tdd_local(ins_q.fetchall(), tz=_report_tz()))

    return {
        "available": True,
        "period_from": prev_from_iso, "period_to": prev_to_iso,
        # ⭐ R09: měřítka, ve kterých jsou čísla (= měřítka headline).
        "tir_scale": _tir_scale,
        "tbr1_definition": "lt_3_9_cumulative",
        "coverage_pct": coverage_pct,
        "missing_hours": _prev_coverage["missing_hours"],
        "tir_pct": round(tir, 1),
        "tbr1_pct": round(tbr1, 1),
        "tbr2_pct": round(tbr2, 1),
        "gmi_pct": (round(gmi, 1) if gs.gmi_stav(_dny_prev) != "malo_dat"
                    else None),
        "days_with_data": _dny_prev,
        "cv_pct": round(cv, 1),
        "avg_cgm": round(avg, 2),
        "tdd": round(avg_tdd, 1),
        "hypo_count": len(hypo_ev),
    }


# ─── B31.1 (2. 10. 2026): krevní tlak, HbA1c, hmotnost v reportu ─────

#: B31.1 (M-151): práh trendu systolického tlaku — rozdíl průměrů první a druhé
#: poloviny měření musí být VĚTŠÍ než 5 mmHg (rozhodnutí majitele B33: kód
#: `> 5` ponechat, text „> 5 mmHg"). Report popisuje data — ⛔ bez
#: „zlepšuje / zhoršuje" (B25.5).
BP_TREND_THRESHOLD_MMHG = 5


def health_period_selects(user_id: int, period_from, period_to) -> dict:
    """B31.1 (M-152): SELECTy TK, HbA1c a hmotnosti za okno reportu.

    ⭐ Okno je POLOOTEVŘENÉ ``[period_from, period_to)`` stejně jako CGM
    (TIMEZONE-FIX D2). Dřív chyběla horní mez ⇒ report za starší období
    přimíchal měření z pozdější doby. Řazení vzestupně (graf TK, trend).
    Čistá funkce — test bez DB porovná zkompilovaný WHERE.
    """
    from models.blood_pressure import BloodPressureReading as _BP
    from models.health_readings import Hba1cReading as _H1c, WeightReading as _Wt

    return {
        "blood_pressure": select(_BP).where(
            _BP.user_id == user_id,
            _BP.is_deleted == False,  # noqa: E712  # SQLAlchemy filtr
            _BP.timestamp >= period_from,
            _BP.timestamp < period_to,
        ).order_by(_BP.timestamp.asc()),
        "hba1c": select(_H1c).where(
            _H1c.user_id == user_id,
            _H1c.is_deleted == False,  # noqa: E712
            _H1c.measured_at >= period_from,
            _H1c.measured_at < period_to,
        ).order_by(_H1c.measured_at.asc()),
        "weight": select(_Wt).where(
            _Wt.user_id == user_id,
            _Wt.is_deleted == False,  # noqa: E712
            _Wt.measured_at >= period_from,
            _Wt.measured_at < period_to,
        ).order_by(_Wt.measured_at.asc()),
    }


def _classify_bp(s, d) -> str:
    if s >= 140 or d >= 90:
        return "stage2"
    if s >= 130 or d >= 80:
        return "stage1"
    if s >= 120:
        return "elevated"
    return "normal"


def blood_pressure_summary(rows) -> dict | None:
    """M296 + B31.1: souhrn měření TK za okno reportu (čistá funkce).

    ``rows`` = měření seřazená VZESTUPNĚ (graf). ``readings`` zůstávají
    vzestupně (graf TK); tabulka v HTML si je sama obrátí (nejnovější nahoře).
    Trend = rozdíl průměru systolického tlaku druhé a první poloviny
    (od 4 měření): ``> 5 mmHg`` ⇒ ``rising`` / ``falling``, jinak ``stable``;
    ``trend_delta_systolic`` = ten rozdíl (mmHg, 1 desetinné místo) nebo None.
    Bez měření ⇒ None.
    """
    rows = list(rows or [])
    if not rows:
        return None
    sys_v = [r.systolic for r in rows]
    dia_v = [r.diastolic for r in rows]
    pls_v = [r.pulse for r in rows if r.pulse]
    avg_sys = round(pystats.mean(sys_v))
    avg_dia = round(pystats.mean(dia_v))
    trend = "stable"
    delta = None
    if len(rows) >= 4:
        half = len(rows) // 2
        first_avg = pystats.mean(r.systolic for r in rows[:half])
        second_avg = pystats.mean(r.systolic for r in rows[half:])
        delta = round(second_avg - first_avg, 1)
        if second_avg - first_avg > BP_TREND_THRESHOLD_MMHG:
            trend = "rising"
        elif first_avg - second_avg > BP_TREND_THRESHOLD_MMHG:
            trend = "falling"
    return {
        "available": True,
        "count": len(rows),
        "avg_systolic": avg_sys,
        "avg_diastolic": avg_dia,
        "avg_pulse": round(pystats.mean(pls_v)) if pls_v else None,
        "max_systolic": max(sys_v),
        "min_systolic": min(sys_v),
        "classification": _classify_bp(avg_sys, avg_dia),
        "trend": trend,
        "trend_delta_systolic": delta,
        "readings": [{
            "date": r.timestamp.isoformat(),
            "systolic": r.systolic,
            "diastolic": r.diastolic,
            "pulse": r.pulse,
            "classification": _classify_bp(r.systolic, r.diastolic),
        } for r in rows],
    }


# ─── M320 (Uloha 5.2): Report snapshoty — dlouhodoby trend metrik ─

#: ⭐ OPR-3 N3-REP-1 (3. 10. 2026): metodika výpočtu procent ve snapshotu
#: (`report_snapshots.metrics["metodika"]`, bez migrace — šifrovaný JSON):
#:   1 = procenta z POČTU čtení (snapshoty do 1. 10. 2026),
#:   2 = z ČASU se senzorem (B21.1, backend 1.36.0 od 2. 10. 2026).
#: Novou hodnotu dostane snapshot jen při další změně metodiky. Tabulka
#: „Trend metrik mezi reporty" kreslí šipku jen mezi stejnými metodikami.
SNAPSHOT_METODIKA = 2


def snapshot_metrics_payload(cgm, insulin, advanced: dict,
                             days_with_data: int | None = None) -> dict:
    """M320: sestavi JSONB payload metrik pro tabulku report_snapshots.

    Uklada se JEN co je dostupne (chybejici metriky se vynechavaji):
    - None hodnoty ven (napr. tdd_per_kg bez vahy v profilu),
    - adrr==0.0 je sentinel "nespocitano" (viz get_report_data_internal,
      kde se None prepisuje na 0.0) → ven,
    - tdd<=0 znamena zadna inzulinova data v obdobi → ven (nula by
      v trendu vypadala jako realny pokles davek).
    Cista funkce bez DB — testy: tests/test_report_snapshots.py.

    ⭐ B31.3 (2. 10. 2026, M-154): `tir_pct` je TIR za CILEM PACIENTA (bez
    normy). Hodnotit proti 70 % se smi jen MEZINARODNI TIR 3,9–10,0 ⇒ snapshot
    uklada i `tir_std_pct` a meze cile pacienta (`target_low`/`target_high`),
    aby tabulka „Trend metrik mezi reporty" barvila jen mezinarodni cislo
    a sipku TIR za cilem ukazala jen mezi snapshoty se STEJNYM cilem.
    Chybi-li (stary report / chybejici profil) ⇒ klic se vynecha (DK11:
    chybejici ≠ 0; sablona napise „nelze hodnotit" / „—").

    ⭐ NOC-REP-05 (3. 10. 2026, brána B19.1): ``days_with_data`` = dny s ≥ 70 %
    dat (B21.2). Pod 10 dní (``gs.gmi_stav`` == "malo_dat") se ``gmi_pct``
    NEUKLÁDÁ — jinak by tabulka „Trend metrik mezi reporty" ukázala GMI, které
    report sám skryl. ``None`` (neznámo) ⇒ beze změny (jako ``gs.gmi_stav``).
    """
    _up_prof = (advanced.get("user_profile") or {}) if advanced else {}
    _adrr = (advanced.get("adrr") if advanced else None) or None  # 0.0 → None
    _tir_std = advanced.get("tir_std_pct") if advanced else None
    metrics = {
        "tir_pct": cgm.tir_percent,
        "tir_std_pct": _tir_std,
        "target_low": _up_prof.get("target_low"),
        "target_high": _up_prof.get("target_high"),
        "titr_pct": cgm.titr_percent,
        "tbr1_pct": cgm.tbr1_percent,
        "tbr2_pct": cgm.tbr2_percent,
        "tar1_pct": cgm.tar1_percent,
        "tar2_pct": cgm.tar2_percent,
        "gmi_pct": cgm.gmi_percent,
        "cv_pct": cgm.cv_percent,
        "mean_glucose": cgm.avg_glucose,
        "gri": cgm.gri,
        "adrr": _adrr,
        "tdd": insulin.avg_tdd if insulin.avg_tdd and insulin.avg_tdd > 0 else None,
        "tdd_per_kg": _up_prof.get("tdd_per_kg"),
        "sensor_active_pct": cgm.sensor_active_percent,
        "metodika": SNAPSHOT_METODIKA,  # OPR-3 N3-REP-1
    }
    if gs.gmi_stav(days_with_data) == "malo_dat":  # NOC-REP-05
        metrics["gmi_pct"] = None
    return {k: v for k, v in metrics.items() if v is not None}


async def _save_report_snapshot(db: AsyncSession, user_id: int, days: int,
                                cgm, insulin, advanced: dict,
                                days_with_data: int | None = None) -> None:
    """M320: UPSERT denniho snapshotu metrik reportu.

    Klic (user_id, generated_at=PRAZSKE datum, period_days) — opakovane
    generovani tehoz dne se stejnym obdobim jen prepise `metrics`
    (unikatni constraint uq_report_snapshots_user_date_period → zadne
    duplicity). Volajici MUSI obalit try/except: chyba zapisu snapshotu
    nesmi shodit generovani reportu.
    """
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    from models.report_snapshot import ReportSnapshot
    from utils.field_crypto import encrypt_json

    if not cgm.total_readings or cgm.total_readings < 2:
        return  # bez CGM dat by snapshot obsahoval jen nuly — neukladat
    # NOC-REP-05: dny s ≥ 70 % dat ⇒ brána GMI (B19.1) i ve snapshotu.
    metrics = snapshot_metrics_payload(cgm, insulin, advanced,
                                       days_with_data=days_with_data)
    if not metrics:
        return
    # D-02: metrics (JSONB) šifrujeme at-rest → {"_enc": token}. Čte se přes
    # decrypt_json (statistics.metric-trend + HTML report trend + GDPR export).
    metrics_enc = encrypt_json(metrics)
    # P-04: klic snapshotu = dnesni datum v report tz (per-user; default Prague)
    # TZ-PACIENT (2026-09-22): pres spolecny helper — snapshot se klicuje TYMZ
    # dnem, jaky report ukazuje pacientovi. ⛔ Zadna druha definice dneska.
    _today_local = _local_today_report()
    stmt = pg_insert(ReportSnapshot).values(
        user_id=user_id, generated_at=_today_local,
        period_days=days, metrics=metrics_enc)
    stmt = stmt.on_conflict_do_update(
        index_elements=["user_id", "generated_at", "period_days"],
        set_={"metrics": stmt.excluded.metrics})
    await db.execute(stmt)
    await db.commit()


# ─── 2026-08-04: SDILENA CACHE JADRA REPORTU ──────────────────────
#
# PROBLEM (nahlaseno jako "report se generuje trikrat"): jeden report se v praxi
# pocital az tri krat po sobe:
#   1. `GET /export/report-data` — nahled v aplikaci; NEMEL zadnou cache,
#   2. `GET /report/{token}` — HTML pro lekare; cache MISS, protoze klic
#      obsahoval identitu prave zalozeneho tokenu (opraveno v report_html.py),
#   3. dalsi otevreni tehoz odkazu — MISS pri jakekoli zmene dat.
# Kroky 1 a 2 pocitaji TOTEZ (viz L-05 sjednoceni na build_report_data); lisi se
# jen tim, ze HTML navic pripoji 12mesicni trend a ulozi snapshot.
#
# RESENI: drahe JADRO (build_report_data bez trendu) se uklada do stejne
# sifrovane per-user cache jako hotovy HTML artefakt a sdili ho OBE cesty.
#
# BEZPECNOST VUCI ZASTARALYM DATUM: klic obsahuje PLNY otisk dat
# (_report_data_revision — max(updated_at) + count + max(id) pres vsechny
# tabulky uzivatele) a lokalni den okna. Jakakoli zmena dat => jiny klic =>
# MISS. Cache tedy nemuze vratit report starsi nez posledni zmena dat.
# Vylucne CASOVE zavisle casti se do jadra ZAMERNE neukladaji a pocitaji se
# vzdy znovu: 12mesicni trend a prev_period_diff (ctou i za konec okna reportu)
# a denni snapshot metrik.
_CORE_CACHE_ENVELOPE_VERSION = 1
_CORE_CACHE_LOCKS: dict = {}


def _core_cache_dump(data: "ReportDataResponse") -> str:
    """Serializuj jadro + kontext buildu (zona, locale, CGM arbitraz)."""
    segments = _cgm_segments_var.get() or []
    return json.dumps({
        "v": _CORE_CACHE_ENVELOPE_VERSION,
        "tz": _report_tz_var.get().key,
        "locale": _report_locale_var.get(),
        "cgm_primary": _cgm_primary_var.get(),
        "cgm_segments": [
            [s.start.isoformat() if s.start else None,
             s.end.isoformat() if s.end else None,
             s.source, s.points, s.expected_per_day]
            for s in segments
        ],
        "data": data.model_dump(mode="json"),
    }, separators=(",", ":"))


def _core_cache_parse(raw: str):
    """CISTA cast obnovy: rozparsuj obalku. None = nepouzitelna (jina verze).

    Zamerne NENASTAVUJE contextvars — smi se poustet ve vlakne (``run_cpu``).
    Kontext dosazuje az ``_core_cache_apply_context`` u volajiciho.
    """
    envelope = json.loads(raw)
    if envelope.get("v") != _CORE_CACHE_ENVELOPE_VERSION:
        return None
    return envelope, ReportDataResponse.model_validate(envelope["data"])


def _core_cache_apply_context(envelope: dict) -> None:
    """Obnov KONTEXT buildu (zona, locale, CGM arbitraz) z obalky.

    POVINNE a POVINNE V AKTUALNIM VLAKNE: navazujici vypocty (12mesicni trend,
    snapshot, HTML sablona) ctou zonu reportu i CGM arbitraz z contextvars.
    Kdyby zustaly nenastavene, trend by se pocital z JINE mnoziny CGM radku
    (fallback "vse krome manual/mock") a cisla by se rozesla se zbytkem
    reportu — presne ta trida chyb, kvuli ktere contextvary vznikly.
    POZOR: ``run_cpu``/``asyncio.to_thread`` kontext jen KOPIRUJE, takze zapis
    provedeny ve vlakne by se k volajicimu NEVRATIL — proto se tahle funkce
    nikdy nesmi pustit pres ``_cpu``.
    """
    _report_tz_var.set(safe_zoneinfo(envelope.get("tz")))
    _report_locale_var.set(envelope.get("locale") or "cs")
    _cgm_primary_var.set(envelope.get("cgm_primary"))
    _cgm_segments_var.set([
        _CgmSegment(
            datetime.fromisoformat(s[0]) if s[0] else None,
            datetime.fromisoformat(s[1]) if s[1] else None,
            s[2], s[3], s[4],
        )
        for s in (envelope.get("cgm_segments") or [])
    ])


def _core_cache_load(raw: str):
    """Obnov jadro + kontext buildu z cache; None = nepouzitelne."""
    parsed = _core_cache_parse(raw)
    if parsed is None:
        return None
    envelope, data = parsed
    _core_cache_apply_context(envelope)
    return data


async def _ucet_existuje(db: AsyncSession, user_id: int) -> bool:
    """SECOPS13: existuje účet ještě (před zápisem cache reportu)?

    ⚠️ Selhání samotné kontroly (starší testovací session bez ``scalar``,
    výpadek DB) = chování jako dřív (zapsat) — jde jen o cache a TTL purge
    ji do 15 min stejně smaže; ⛔ nesmí to shodit report."""
    try:
        from models.user import User as _User
        return (await db.scalar(
            select(_User.id).where(_User.id == user_id))) is not None
    except AttributeError:
        return True


async def build_report_data_cached(
    user, days: int, db: AsyncSession, *,
    request: Request | None = None,
    locale: str | None = None,
    excluded_sources=None,
) -> "ReportDataResponse":
    """``build_report_data`` (jadro, bez trendu a snapshotu) pres sdilenou cache.

    Selhani cache NIKDY neshodi report — spadne se na primy vypocet.

    ⭐ 2026-09-09: ``excluded_sources`` (vynechání na přání pacienta) je
    SOUČÁSTÍ KLÍČE cache — jinak by náhled bez vynechání mohl servírovat
    jádro s vynecháním (nebo naopak). Bez vynechání je klíč beze změny.
    """
    from routers import report_html as _rh

    excluded_sources = _normalize_excluded_sources(excluded_sources)
    cache_key = None
    try:
        # Locale musi byt rozhodnute PRED klicem, jinak by nahled (locale=None)
        # a HTML (locale="cs") minuly stejny artefakt. resolve_locale je
        # idempotentni, takze predani uz rozhodnute hodnoty jako `explicit`
        # dava tentyz vysledek jako puvodni volani uvnitr jadra.
        from models.user_profile import UserProfile as _UP_CK
        _profile = (await db.execute(
            select(_UP_CK).where(_UP_CK.user_id == user.id))).scalar_one_or_none()
        locale = resolve_locale(profile=_profile, request=request, explicit=locale)
        revision = await _rh._report_data_revision(user.id, db)
        window_key = await _rh._report_window_key(user.id, db)
        cache_key = _rh._report_cache_key(
            user.id, days, locale, revision, window_key, kind="data",
            excluded=excluded_sources)
        cached = await _rh._read_cached_artifact(cache_key)
        if cached is not None:
            parsed = await _cpu(_core_cache_parse, cached)
            if parsed is not None:
                _core_cache_apply_context(parsed[0])
                logger.info("report.core_cache", extra={
                    "status": "HIT", "period_days": days})
                return parsed[1]
    except Exception:
        logger.warning("report.core_cache_key_failed", exc_info=True)
        cache_key = None

    if cache_key is None:
        return await build_report_data(
            user, days, db, request=request,
            save_snapshot=False, include_trend=False, locale=locale,
            excluded_sources=excluded_sources)

    lock = _CORE_CACHE_LOCKS.setdefault(cache_key, asyncio.Lock())
    async with lock:
        # Druhy zajemce o TOTEZ jadro (typicky nahled + otevreni odkazu) ceka
        # tady a pak uz jen cte hotovy vysledek — druhy vypocet nevznikne.
        try:
            cached = await _rh._read_cached_artifact(cache_key)
            if cached is not None:
                # Parsovani (json + pydantic nad ~2 MB) je ciste CPU → do
                # vlakna. Dosazeni contextvars uz MUSI byt tady u volajiciho.
                parsed = await _cpu(_core_cache_parse, cached)
                if parsed is not None:
                    _core_cache_apply_context(parsed[0])
                    logger.info("report.core_cache", extra={
                        "status": "HIT", "period_days": days})
                    return parsed[1]
        except Exception:
            logger.warning("report.core_cache_read_failed", exc_info=True)
        logger.info("report.core_cache", extra={
            "status": "MISS", "period_days": days})
        data = await build_report_data(
            user, days, db, request=request,
            save_snapshot=False, include_trend=False, locale=locale,
            excluded_sources=excluded_sources)
        try:
            # SECOPS13 (audit 2026-09-23, V5-C): výpočet trvá sekundy; když se
            # mezitím účet SMAZAL (hard-delete smaže `users` i `<uid>/`),
            # zápis cache by znovu založil `<upload_dir>/<uid>/report-cache`
            # s daty smazaného člověka. ⇒ Těsně před zápisem ověřit, že účet
            # pořád existuje (okno se zúží na milisekundy, zbytek dočistí TTL
            # purge). Report sám se vrátí vždy — cache je jen zrychlení.
            # (HTML artefakt má stejnou pojistku přes platnost tokenu.)
            if await _ucet_existuje(db, user.id):
                await _rh._write_cached_artifact(
                    cache_key, await _cpu(_core_cache_dump, data))
            else:
                logger.info("report.core_cache_skip_deleted_account")
        except Exception:
            logger.warning("report.core_cache_write_failed", exc_info=True)
    if len(_CORE_CACHE_LOCKS) > 256:
        for _k, _l in list(_CORE_CACHE_LOCKS.items()):
            if _k != cache_key and not _l.locked():
                _CORE_CACHE_LOCKS.pop(_k, None)
    return data


# ─── M150g: Internal helpers for HTML report ─────────────────────

async def get_report_data_internal(
    user_id: int, days: int, db: AsyncSession, locale: str | None = None,
    excluded_sources=None,
):
    """Same as get_report_data but accepts user_id directly (no auth).

    ⭐ 2026-09-09: ``excluded_sources`` = ``report_tokens.excluded_sources``
    (co pacient z TOHOTO exportu vynechal) — ``report_html`` ho sem předává
    z tokenu. ``None`` = beze změny. Trend ani snapshot (níže) wearables
    nečtou, takže vynechání stačí uplatnit v jádru.

    L-05 (AUDIT-CODEX-3 2026-07): drive ~1500radkova near-duplicate kopie API
    builderu s vlastnimi divergencemi (sensor_active_percent fallback natvrdo
    288, 30denni heatmap okno, chybejici doses_text / meal_dose_by_category /
    hypo_nadir / oura deep_pct + 5. korelace / BP trend, kratsi warnings...).
    Nyni deleguje na sdilene jadro build_report_data → verejny HTML report
    pocita STEJNA cisla jako API endpoint /export/report-data.

    Odlisnosti od API endpointu zustavaji jen EXPLICITNE:
    - denni snapshot metrik (M320) uklada vzdy jen tento builder (API ne),
    - advanced["trend"] + advanced["prev_period_diff"] jen pro HTML sablonu
      (API endpoint je nikdy nevracel — drahe dotazy),
    - request=None — zadna kooperativni cancellation (neni HTTP klient).

    2026-08-04: jadro (vse krome trendu a snapshotu) jde pres sdilenou cache
    ``build_report_data_cached``, kterou pouziva i API endpoint — takze nahled
    v aplikaci a nasledne otevreni odkazu uz TOTEZ nepocitaji dvakrat. Trend a
    snapshot se doplnuji tady a pocitaji se VZDY ZNOVU (ctou i data mimo okno
    reportu, resp. maji byt zapsane pri kazdem generovani).
    """
    from models.user import User
    user_result = await db.execute(select(User).where(User.id == user_id))
    user = user_result.scalar_one()
    data = await build_report_data_cached(
        user, days, db, request=None, locale=locale,
        excluded_sources=excluded_sources)

    # M150q + M204: 12mesicni trend a rozdil proti predchozimu obdobi. Drive se
    # pocitaly uvnitr jadra pod `include_trend=True`; vysledek je stejny (obe
    # funkce dostavaji tytez argumenty a ctou tytez contextvary), jen se ted
    # NECACHUJI — jako jedine ctou data i ZA koncem reportoveho okna.
    _period_from = datetime.fromisoformat(data.period_from)
    _period_to = datetime.fromisoformat(data.period_to)
    data.advanced["trend"] = await get_historical_trend(
        user_id, db, _period_to, months_back=12)
    # ⭐ R09: srovnání v TÉMŽE měřítku jako headline TIR (cíl pacienta
    # z profilu, tentýž, se kterým počítalo jádro — `user_profile.target_*`).
    _up_prev = (data.advanced or {}).get("user_profile") or {}
    data.advanced["prev_period_diff"] = await _compute_prev_period_diff(
        user_id, db, _period_from, days,
        tir_low=float(_up_prev.get("target_low") or STD_TIR_LOW),
        tir_high=float(_up_prev.get("target_high") or STD_TIR_HIGH))

    # M320: denni snapshot metrik — puvodne uvnitr jadra pod save_snapshot=True.
    # Cte uz jen hotova cisla, takze presun na konec nic nemeni; musi ale bezet
    # i pri cache HITu (jinak by se snapshot pri opakovanem generovani ztratil).
    try:
        await _save_report_snapshot(
            db, user_id, days, data.cgm, data.insulin, data.advanced,
            days_with_data=getattr(data.quality, "days_with_data", None))  # NOC-REP-05
    except Exception as _e320:
        logger.exception("M320: ulozeni report snapshotu selhalo — report pokracuje")
        _record_degraded(data.quality.degraded_sections, "snapshot", _e320)
        try:
            await db.rollback()  # session musi zustat pouzitelna (AGP dotazy nasleduji)
        except Exception:
            logger.exception("M320: rollback po chybe snapshotu selhal")
    return data


async def get_agp_data_internal(user_id: int, days: int, db: AsyncSession, *,
                                period_from: datetime | None = None,
                                period_to: datetime | None = None) -> list:
    """Same as get_agp_data but accepts user_id directly.

    ⭐ R08 (audit 2026-09-23, vlna V3-A): AGP v reportu má být PŘESNĚ období
    reportu. Bez mezí (staré volání ``(user_id, days, db)``) se chová jako
    dřív: ``teď − (days + 1)`` bez horní meze — tedy i dnešní rozběhnutý den
    a kus dne navíc, takže graf neseděl na TIR/GMI nad ním.
    ⇒ Report MÁ volat s ``period_from=`` / ``period_to=`` hlavního reportu
    (``datetime.fromisoformat(data.period_from / data.period_to)``) — pak je
    okno half-open ``[period_from, period_to)`` a CGM arbitráž se počítá pro
    totéž okno (= tatáž jako hlavní report); kontext volajícího se po
    výpočtu vrátí. Předat jen jednu mez je chyba (``ValueError``).
    ⚠️ Staré volání zůstává kvůli zpětné kompatibilitě (a testu
    ``test_agp_cgm_sources_2026_07``); přepnutí volání v ``report_html.py``
    je úkol V3-B (viz záznam V3-A).
    """
    # P-04: AGP sloty v zone uzivatele (fallback Prague) — viz get_agp_data.
    _report_tz_var.set(await resolve_user_timezone(db, user_id))
    if (period_from is None) != (period_to is None):
        raise ValueError("get_agp_data_internal: period_from a period_to jen spolu")
    if period_from is not None:
        # ⭐ R08: okno hlavního reportu.
        async with _cgm_sources_for_window(db, user_id, period_from, period_to,
                                           where="agp_internal"):
            result = await db.execute(
                select(GlucoseReading.value, GlucoseReading.timestamp)
                .where(GlucoseReading.user_id == user_id,
                       GlucoseReading.timestamp >= period_from,
                       GlucoseReading.timestamp < period_to,  # half-open
                       *CGM_SENSOR_ONLY)
                .order_by(GlucoseReading.timestamp.asc()))
            readings = result.fetchall()
    else:
        since = datetime.now(timezone.utc) - timedelta(days=days + 1)
        # NALEZ-4: stejna arbitraz jako v get_agp_data (jinak by AGP v HTML/PDF
        # reportu zdvojoval body pri soubehu dvou CGM zdroju). Pozn.: prepisuje
        # segmenty nastavene drive v build_report_data — to je zamer, okno AGP je
        # jine (days+1 zpet od TEDA) a musi mit vlastni arbitraz.
        await _apply_cgm_sources(db, user_id, since,
                                 datetime.now(timezone.utc), where="agp_internal")
        # AUDIT-FIX 2026-06 v2 (kap. 2.5/3.6): + CGM_SENSOR_ONLY (AGP percentily
        # jen ze senzorovych cteni)
        result = await db.execute(
            select(GlucoseReading.value, GlucoseReading.timestamp)
            .where(GlucoseReading.user_id == user_id, GlucoseReading.timestamp >= since,
                   GlucoseReading.timestamp < datetime.now(timezone.utc),  # B21.4
                   *CGM_SENSOR_ONLY)
            .order_by(GlucoseReading.timestamp.asc()))
        readings = result.fetchall()
    if not readings:
        return []

    # AUDIT-FIX 2026-07 (kap. 1 timezone): AGP sloty z lokálního času, ne UTC.
    # AUD8-015: bucketování + percentily jsou čisté CPU nad celým oknem ⇒ ve
    # vlákně (run_cpu kopíruje contextvars ⇒ sloty ve stejné zóně).
    # ⭐ B21.4 (2. 10. 2026): `_agp_body` — sloty 15 min, vážené časem, slot
    # jen ze ≥ 7 různých dní; report dostane všech 96 slotů, chybějící jako
    # `None` (mezera v pásmu, ne spojnice přes chybějící čas).
    if period_from is not None:
        _okno_agp = (period_from, period_to)
    else:
        _okno_agp = (since, datetime.now(timezone.utc))
    return await _cpu(lambda: _agp_body(readings, _okno_agp, s_mezerami=True))


# ─── M150g: Generate report token ────────────────────────────────

import hashlib
import secrets
from fastapi import HTTPException, Request
from sqlalchemy import delete as sa_delete
from config import settings  # D-05: konfigurovatelné TTL report tokenu
from models.report_token import ReportToken
from services.audit_service import AuditService  # D-05: audit report.revoked


def _verejna_adresa_reportu(request: Request | None) -> str:
    """Základ odkazu na zprávu pro lékaře (bez koncového ``/``).

    ⭐ U14 / F4 (zkušebna U11-A, 18. 10. 2026). Dřív natvrdo
    ``base.replace("http://", "https://")`` ⇒ na HTTP (zkušebna, emulátor,
    self-host bez TLS) nefunkční odkaz.

    * ``settings.public_base_url`` prázdné (default, produkce) ⇒ PŘESNĚ
      dosavadní chování: adresa z požadavku, ``http://`` → ``https://``;
      bez požadavku ⭐ VV-S2 (28. 10. 2026) ``""`` + varování v logu (⛔ žádná
      výchozí adresa majitele v kódu ⇒ odkaz je relativní ``/report/…``).
    * nastavené (env ``PUBLIC_BASE_URL``) ⇒ doslova, jen bez koncového ``/``
      (``http`` zůstane ``http``).
    """
    nastaveno = (settings.public_base_url or "").strip()
    if nastaveno:
        return nastaveno.rstrip("/")
    if request is None:
        logger.warning(
            "export_report.public_base_url_not_configured",
            hint="Set PUBLIC_BASE_URL - report link is relative",
        )
        return ""
    base = str(request.base_url).rstrip("/")
    return base.replace("http://", "https://")


class GenerateReportResponse(BaseModel):
    report_url: str
    # ⚠️ U14 / F5: `/report/{token}/pdf` vrací HTML návod „Jak uložit jako
    # PDF" (tisk z prohlížeče), ⛔ ne soubor PDF. Mobil pole nepoužívá.
    pdf_url: str
    expires_at: str
    token: str

    # ⭐ 19. 9. 2026 — PŘIDÁNO, ⛔ nic se nebere.
    #
    # 🔴 Bez `id` ⛔ nešlo odkaz zneplatnit: `POST /export/tokens/{id}/revoke`
    # existuje od července, ⛔ ale appka to číslo ⛔ neměla odkud vzít.
    # ⇒ Funkce byla postavená a ⛔ nedosažitelná.
    #
    # ⚠️ ⛔ NENÍ to tajemství: `id` je pořadové číslo řádku, ⛔ ne token.
    # Samotné `id` ⛔ neotevře report — na to je `token` (plaintext, který
    # jde ven ⭐ JEN tady a JEN jednou).
    id: int = 0


from schemas.export import (  # noqa: E402 — vedle ostatních importů této sekce
    ExportGenerateBody,
    UnusedSourcesWithDataResponse,
    UnusedSourceWithData,
)


@router.get("/unused-sources-with-data", response_model=UnusedSourcesWithDataResponse,
            summary="Přípravný dotaz exportu: nepoužívané zdroje, které mají data v období")
async def get_unused_sources_with_data(
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """⭐ Mobil se před ``POST /export/generate`` ptá: „Jsou v období data ze
    zařízení, která má uživatel nastavená jako nepoužívaná?"

    Vrací zdroje, které jsou SOUČASNĚ:
      * s ``intent`` ``dont_use`` / ``pause`` — tj. ``is_watched(own)`` je
        False (⭐ helper registru, pravidlo se tu ⛔ neopisuje), a zároveň
      * mají v exportovaném období (``days`` zpět, STEJNÉ okno jako report —
        ``_export_period_bounds``) aspoň jeden den s daty
        (``days_with_data`` = přesný počet dnů, ``count_data_days`` registru).

    ⭐ Prázdný seznam = „není se na co ptát" ⇒ mobil ⛔ neukáže dialog.
    🔴 FAIL-SAFE: selhání dotazu na jeden zdroj ⇒ ten zdroj se vynechá +
    ``logger.exception``; selhání okna/záměrů ⇒ prázdný seznam. ⛔ Nikdy 500
    (mobil je stejně fail-open s timeoutem 6 s — proto je dotaz LEVNÝ: jen
    záměry + pár ``count`` dotazů pro nehlídané zdroje, ⛔ žádný výpočet
    reportu).

    Kontrakt (opsaný z mobilu, ⛔ neměnit názvy):
    ``{"sources":[{"key":"garmin","label":"Hodinky Garmin","intent":"dont_use","days_with_data":12}]}``
    ``label`` = ``device_label`` registru — tímtéž jménem pak zpráva říká,
    co bylo vynecháno.
    """
    from services import wearable_source_registry as _wsr_u

    try:
        tz, _today_u, period_from, period_to = await _export_period_bounds(
            db, current_user.id, days)
        ownership = await _wsr_u.user_wearable_sources(db, current_user.id)
    except Exception:  # noqa: BLE001 — doplňková otázka nesmí bránit exportu
        logger.exception("export.unused_sources: okno/záměry selhaly — vracím prázdno")
        try:
            await db.rollback()
        except Exception:
            logger.exception("export.unused_sources: rollback selhal")
        return UnusedSourcesWithDataResponse(sources=[])

    out: list[UnusedSourceWithData] = []
    for spec in _wsr_u.all_sources():
        own = ownership.get(spec.key)
        if _wsr_u.is_watched(own):
            continue  # use / nevyjádřil se ⇒ ⛔ nikdy v seznamu
        try:
            n_days = int(await spec.count_data_days(
                db, current_user.id, period_from, period_to, tz.key) or 0)
        except Exception:  # noqa: BLE001 — fail-safe per zdroj
            logger.exception("export.unused_sources: počet dnů %s selhal — vynechávám",
                             spec.key)
            try:
                await db.rollback()
            except Exception:
                logger.exception("export.unused_sources: rollback selhal")
            continue
        if n_days <= 0:
            continue  # nepoužívá a nic v období není ⇒ není se na co ptát
        out.append(UnusedSourceWithData(
            key=spec.key,
            label=_wsr_u.device_label(spec.key),
            intent=str(own.intent or ""),
            days_with_data=n_days,
        ))
    return UnusedSourcesWithDataResponse(sources=out)


def export_period_payload(tz, today_local, period_from, days: int) -> dict:
    """B31.4 (2. 10. 2026, M-155, majitel B34): období reportu pro dialog
    v appce — ze ZÓNY PROFILU, stejně jako jádro reportu.

    Okno je ``[period_from, today_local)`` ⇒ poslední zahrnutý den je
    VČEREJŠEK v zóně profilu. Čistá funkce (test bez DB).
    """
    return {
        "days": int(days),
        "timezone": getattr(tz, "key", str(tz)),
        "date_from": period_from.astimezone(tz).date().isoformat(),
        "date_to": (today_local - timedelta(days=1)).date().isoformat(),
    }


@router.get("/period", summary="Období reportu podle zóny profilu (dialog před exportem)")
async def get_export_period(
    days: int = Query(default=14, ge=7, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """⭐ B31.4: dialog „Report pokryje období" dřív počítal dny z data
    TELEFONU, server ze zóny v PROFILU ⇒ u jiné zóny telefonu (cesta) se
    data lišila. Teď appka bere období odsud — tatáž funkce okna jako report
    (``_export_period_bounds``). Levné: jen profil, žádný výpočet reportu.
    """
    tz, today_local, period_from, _period_to = await _export_period_bounds(
        db, current_user.id, days)
    return export_period_payload(tz, today_local, period_from, days)


def _validate_exclude_sources(body: "ExportGenerateBody | None") -> list[str] | None:
    """Klíče z těla ``generate`` → validované, bez duplicit, v pořadí
    registru; ``None`` když se nic nevynechává.

    ⛔ Neznámý klíč = 422 s výčtem (⛔ ne tiché ignorování — pacient by
    věřil, že zdroj vynechal, a lékařka by ho ve zprávě měla).
    """
    from services import wearable_source_registry as _wsr_v
    if body is None or not body.exclude_sources:
        return None
    unknown = [k for k in body.exclude_sources if not _wsr_v.is_valid_source_key(k)]
    if unknown:
        raise HTTPException(
            status_code=422,
            detail=(f"Neznámý zdroj v exclude_sources: {', '.join(map(str, unknown))} "
                    f"(platné: {', '.join(_wsr_v.source_keys())})"))
    normalized = list(_normalize_excluded_sources(body.exclude_sources))
    return normalized or None


def _potvrzeni_sdileni(body: "ExportGenerateBody | None", now: datetime):
    """Potvrzení úkonu „vydávám veřejný odkaz ven" → čas, nebo ❔ ``None``.

    ⚖️ **18. 9. 2026 — ZMĚNA PRÁVNÍHO NÁSTROJE, ⛔ ne uvolnění brány.**
    Do dneška tu visel `Depends(require_consent(REPORT_SHARING))`. Majitel
    rozhodl (``docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md``, otázka 5), že
    sdílení se potvrzuje **pokaždé znovu** ⇒ ⛔ není to souhlas (trvalý stav),
    ⭐ je to potvrzení JEDNOHO úkonu. Účel proto z ``ConsentPurpose`` zmizel.

    ⭐⭐ PRAVIDLO, KTERÉ TÍM ⛔ NEPŘESTALO PLATIT:
    *Souhlas se zpracováním ⛔ NENÍ souhlas se sdílením.* Kdo zapnul
    statistiky v appce, tím ⛔ neřekl, že smí vzniknout odkaz, který data
    ukáže komukoli, kdo ho dostane.

    🔴 TŘI STAVY:
    * ``False`` ⇒ **422 a token se ⛔ VŮBEC NEZALOŽÍ.** ⭐ Odmítnutí musí
      zastavit úkon, ⛔ ne se jen poznamenat.
    * ``True``  ⇒ vrátí ``now`` (zapíše se na token, migrace 0084).
    * ``None``  ⇒ ❔ vrátí ``None`` + WARNING do logu. ⛔ NEBLOKUJE.

    🔴 PROČ ``None`` NEBLOKUJE — a proč to ⛔ není tichá díra:
    v telefonu majitele běží **APK 1.9.0+15**, které tohle pole ⛔ neumí
    poslat. Blokovat by znamenalo, že dnes nasazené appce **přestane fungovat
    vytvoření zprávy pro lékaře**. ⇒ Stabilita nasazené appky má přednost.
    ⚠️ ⛔ Nic se tím ale ⛔ nezelená: na tokenu zůstane NULL = ❔ *nevíme*,
    ⛔ ne „potvrzeno" — a WARNING je vidět. Překlopit ``None`` na 422 se smí
    ⛔ teprve až staré APK dožije, a ⛔ jen vědomě (backlog).

    ⭐ ⛔ NIKDY nezamykat ``/report/{token}`` (``routers/report_html.py``):
    ten odkaz už může mít lékař v ruce a zamknout ho zpětně by rozbilo něco,
    co člověk vědomě rozdal. Rozdané odkazy se ruší jmenovitě přes
    ``POST /export/tokens/{id}/revoke``.
    """
    potvrzeno = None if body is None else body.sharing_acknowledged
    if potvrzeno is False:
        # ⭐ 422 PŘED jakýmkoli zápisem — token ⛔ nesmí vzniknout ani na chvíli.
        raise HTTPException(
            status_code=422,
            # 🔴 HISTORIE TÉHLE VĚTY (⛔ nemazat)
            #
            # do 19. 9.   „Odkaz můžete kdykoli zneplatnit." ⛔ LEŽ — appka
            #             ⛔ neměla seznam vydaných odkazů ani tlačítko;
            #             `POST /export/tokens/{id}/revoke` sice existoval,
            #             ⛔ ale mobil ho nikdy nevolal a ⛔ neměl odkud vzít
            #             ID odkazu.
            # 19. 9. ráno věta se STÁHLA („zrušit dřív zatím nejde").
            # 19. 9. odp.  vznikl `GET /export/tokens` + `VydaneOdkazyPage`
            #             ⇒ slib je ⭐ pravda a vrací se sem.
            #
            # ⭐⭐ *Věta, kterou kód neumí splnit, je lež — a v potvrzení
            # úkonu je to horší než mlčení.* ⇒ Říká se ⛔ jen to, co platí.
            detail=(
                "Vytvoření odkazu na zprávu vyžaduje potvrzení. Vznikne veřejný "
                "odkaz, který po dobu své platnosti otevře kdokoli, kdo ho "
                "dostane, i bez přihlášení. Odkaz po čase sám vyprší a můžete "
                "ho kdykoli zneplatnit dřív v aplikaci (Export → Vydané "
                "odkazy)."
            ),
        )
    if potvrzeno is True:
        return now
    # ❔ NEVÍME. ⛔ Ne „nepotvrzeno" — starší APK pole neposílá vůbec.
    logger.warning(
        "export.generate_bez_potvrzeni",
        extra={"duvod": "klient_pole_neposlal", "dusledek": "token_bez_dokladu"},
    )
    return None


def _kdo_potvrdil(body: "ExportGenerateBody | None", potvrzeno_v) -> str | None:
    """🔎 KDO potvrzení tvrdí → verze klienta (``1.9.1+16``), nebo ❔ ``None``.

    🔎 **23. 9. 2026** (backlog *„Doplnit k potvrzení i to, KDO ho tvrdí"*).
    Čas z ``_potvrzeni_sdileni`` doloží *„někdo potvrdil tehdy"*; pro doložení
    *„potvrdil TOHLE ZNĚNÍ věty"* je třeba vědět, která verze appky potvrzení
    vydala — znění žije v ``.arb`` appky a mění se jen s verzí APK.

    ⭐ Hodnota = ``body.sharing_ack_client`` = ``DeviceContext.knownAppVersion``
    appky, tentýž řetězec jako ``app_version`` v heartbeatu dohledu a
    v telemetrii chyb. ⛔ Žádný nový mechanismus.

    🔴 DVĚ PRAVIDLA:
    * Zapíše se **JEN spolu s potvrzením** (``potvrzeno_v`` není ``None``).
      Verze bez potvrzení nemá co dokládat — a sloupec by pak tvrdil
      „tenhle klient něco potvrdil", což se ⛔ nestalo.
    * ❔ Chybí / prázdné ⇒ ``None`` = **NEVÍME** (APK ≤ 1.9.1+16 pole ⛔ neumí
      poslat; appka, která verzi ještě nezjistila, pole vynechá). ⛔ NIKDY
      se nedosazuje výchozí hodnota (``"unknown"``, verze serveru, ...) —
      *chybějící údaj je NEZNALOST, ⛔ ne nula.* ⛔ NEBLOKUJE: zpráva pro
      lékaře vznikne stejně jako dřív, jen bez tohohle údaje.
    """
    if potvrzeno_v is None or body is None:
        return None
    klient = getattr(body, "sharing_ack_client", None)
    if not isinstance(klient, str):
        return None
    klient = klient.strip()
    return klient or None


@router.post("/generate", response_model=GenerateReportResponse,
             summary="Generate report token (M150g)")
async def generate_report(
    days: int = Query(default=14, ge=7, le=90),
    body: ExportGenerateBody | None = None,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """Vytvoří unikátní token pro přístup k HTML/PDF reportu (bez přihlášení).

    D-05 + AUD7-005 (audit Codex #7, 2026-07): TTL je konfigurovatelné přes
    settings.report_token_ttl_hours (env REPORT_TOKEN_TTL_HOURS). Default zkrácen
    na 48 h (dřív 168 h / 7 dní) — bearer PHI odkaz žije kratší dobu. Token je
    bearer PHI: do DB jde JEN jeho SHA-256 hash (plaintext se vrací klientovi jen
    jednou zde v odpovědi), po revokaci (POST /export/tokens/{id}/revoke) vrací
    public read 404 a každé otevření se audituje ('report.viewed').
    Rate limit na /report/{token}: ✅ hotovo (S-02, ``middleware.rate_limit.
    public_report_rate_limit`` — 60/min na IP + 30/min na token).

    ⭐ 2026-09-09 — volitelné tělo ``{"exclude_sources": ["garmin"]}`` (mobil
    APK 1.2.0+4, dialog „Zahrnout / Vynechat"). ``days`` zůstává QUERY
    parametr (⛔ ne v těle), přesně jako dosud.

    🔴 PODMÍNKA BEZPEČNÉHO NASAZENÍ: chybějící tělo NEBO prázdný seznam =
    PŘESNĚ dnešní chování (``excluded_sources`` na tokenu zůstane NULL a
    report se staví beze změny). Starší APK tělo neposílá ⇒ ⛔ nic se mu
    nemění; nové APK při „Zahrnout" tělo taky neposílá.

    Neznámý klíč ⇒ 422 (⛔ ne tiché ignorování) a token se NEzaloží.

    ⚖️ **18. 9. 2026 — ``sharing_acknowledged`` v těle.** Vydání odkazu už
    ⛔ není za souhlasem ``report_sharing`` (ten účel byl odebrán), ⭐ ale za
    **potvrzením úkonu pokaždé znovu**. ``false`` ⇒ 422 a token ⛔ nevznikne;
    ``true`` ⇒ čas se zapíše na token; **chybí ⇒ ❔ nevíme, ⛔ NEBLOKUJE**
    (APK ≤ 1.9.0+15 pole neposílá a ⛔ nesmí přijít o zprávu pro lékaře).
    Podrobně: ``_potvrzeni_sdileni``.
    🔎 **23. 9. 2026 — ``sharing_ack_client`` v těle** (verze APK, tentýž
    řetězec jako ``app_version`` v heartbeatu): KDO potvrzení tvrdí ⇒ které
    znění věty člověk viděl. Zapíše se jen spolu s potvrzením; **chybí ⇒
    ❔ NULL = nevíme, ⛔ NEBLOKUJE, ⛔ žádný default**. Viz ``_kdo_potvrdil``.

    ⚠️ SERVER VOLBU ⛔ NEUKLÁDÁ jako preferenci — platí jen pro TENHLE JEDEN
    export. Zapisuje se POUZE na token (``report_tokens.excluded_sources``),
    protože report se staví až při otevření odkazu (``/report/{token}``), ne
    tady. ⭐ Trvalá volba je ``intent`` v ``user_data_sources`` (PUT
    /data-sources) a ⛔ nesmí vzniknout druhá pravda — proto se sem
    ``user_data_sources`` ani nečte, ani nepíše. Vynechání je pak ve zprávě
    NAPSANÉ (věta v sekci „Zdroje dat", viz ``build_report_data``).
    """
    now = datetime.now(timezone.utc)
    excluded_sources = _validate_exclude_sources(body)  # 422 před jakýmkoli zápisem
    # ⚖️ Potvrzení úkonu — taky 422 PŘED zápisem (odmítnutí ⇒ token nevznikne).
    potvrzeno_v = _potvrzeni_sdileni(body, now)
    # 🔎 KDO to tvrdí (verze klienta) — ❔ None = nevíme, ⛔ nikdy default.
    potvrdil_klient = _kdo_potvrdil(body, potvrzeno_v)

    # Clean expired tokens
    await db.execute(sa_delete(ReportToken).where(ReportToken.expires_at < now))

    # AUD7-005 (audit Codex #7): plaintext token se vrací volajícímu JEN JEDNOU
    # (v odpovědi níže). Do DB jde POUZE jeho SHA-256 hash → únik DB nedá
    # použitelné veřejné PHI odkazy. Sloupec `token` zůstává NULL.
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    # D-05 + AUD7-005: TTL konfigurovatelné, default zkrácen na 48 h (env
    # REPORT_TOKEN_TTL_HOURS umí prodloužit/zkrátit).
    expires = now + timedelta(hours=settings.report_token_ttl_hours)

    rt = ReportToken(token_hash=token_hash, user_id=current_user.id,
                     period_days=days, expires_at=expires,
                     # ⭐ jen pro tenhle jeden report; NULL = nic vynecháno
                     excluded_sources=excluded_sources,
                     # ⚖️ doklad o potvrzení úkonu; ❔ NULL = NEVÍME (staré APK)
                     sharing_acknowledged_at=potvrzeno_v,
                     # 🔎 kdo to tvrdí (verze APK); ❔ NULL = NEVÍME (migrace 0088)
                     sharing_ack_client=potvrdil_klient)
    db.add(rt)
    await db.commit()
    # ⭐ `id` přiřadí databáze až při commitu — bez refreshe by bylo `None`
    # a appka by odkaz ⛔ neuměla zneplatnit.
    await db.refresh(rt)

    base = _verejna_adresa_reportu(request)

    return GenerateReportResponse(
        report_url=f"{base}/report/{token}",
        pdf_url=f"{base}/report/{token}/pdf",
        expires_at=expires.isoformat(),
        token=token,
        id=rt.id)


# ─── 19. 9. 2026: SEZNAM VYDANÝCH ODKAZŮ ─────────────────────────

class VydanyOdkaz(BaseModel):
    """Jeden vydaný odkaz na zprávu — ⭐ **stav**, ⛔ ne samotný odkaz.

    🔒 ⛔ URL tady ⛔ NENÍ a být ⛔ NEMŮŽE. Plaintext token jde ven ⭐ JEN
    jednou, při vytvoření (`GenerateReportResponse.token`); v databázi je
    od migrace 0053 uložený ⛔ pouze jako **SHA-256 otisk**
    (`token_hash`, sloupec `token` je vždy `NULL`).

    ⭐ Je to **záměr, ⛔ ne nedodělek**: únik databáze tím ⛔ nedá použitelné
    veřejné odkazy na zdravotní data. ⇒ Kdo odkaz ztratil, ⛔ nedostane ho
    zpátky od serveru — ⭐ ale **zneplatnit ho může**, a to je to důležité.
    """

    id: int
    #: Kolik dní zprava pokrývá (14 / 30 / 90).
    period_days: int
    created_at: str
    expires_at: str
    #: `None` = nezneplatněný.
    revoked_at: str | None = None
    #: Kolikrát někdo odkaz otevřel. ⭐ `0` je VÝSLEDEK (nikdo neotevřel).
    access_count: int = 0
    last_accessed_at: str | None = None
    #: Klíče zdrojů, které pacient z TÉHLE zprávy vynechal.
    excluded_sources: list[str] = []
    #: ⭐ Spočítaný stav — ⛔ ať si ho appka neodvozuje sama a nerozejde se.
    #: `aktivni` · `vyprsel` · `zneplatnen`
    stav: str


class VydaneOdkazyResponse(BaseModel):
    odkazy: list[VydanyOdkaz]


@router.get("/tokens", response_model=VydaneOdkazyResponse,
            summary="Seznam vydaných odkazů na zprávu")
async def list_report_tokens(
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Odkazy, které tenhle uživatel vydal — ⭐ včetně těch mrtvých.

    🔴 **PROČ TENHLE ENDPOINT VZNIKL (19. 9. 2026):** `POST
    /export/tokens/{id}/revoke` existoval od července, ⛔ ale appka to `id`
    ⛔ neměla odkud vzít ⇒ **zneplatnit rozdaný odkaz nešlo**. A právě to
    je podle právního rozboru *„nejcitlivější věta celého souhlasu"*:
    odvolání souhlasu ⛔ samo nezneplatní odkazy, které už byly vydány —
    na to je **samostatná akce**. Ta akce ⛔ neměla UI.

    ⭐ **Vrací i vypršelé a zneplatněné.** ⛔ Nefiltruje se to, protože
    *„komu jsem co poslal"* je otázka na **historii**, ⛔ ne na aktuální
    stav. ⚠️ Vypršelé se ale z DB samy uklízejí při každém `generate`
    (`DELETE ... WHERE expires_at < now`) ⇒ seznam je krátký sám od sebe.

    ⛔ **Žádná zdravotní data**: čísla, časy a klíče zdrojů typu `garmin`.
    """
    now = datetime.now(timezone.utc)
    rows = (await db.execute(
        select(ReportToken)
        .where(ReportToken.user_id == current_user.id)
        .order_by(ReportToken.created_at.desc())
        .limit(100)
    )).scalars().all()

    def _kdy(hodnota) -> str | None:
        if hodnota is None:
            return None
        return (hodnota if hodnota.tzinfo
                else hodnota.replace(tzinfo=timezone.utc)).isoformat()

    out: list[VydanyOdkaz] = []
    for rt in rows:
        vyprsi = (rt.expires_at if rt.expires_at.tzinfo
                  else rt.expires_at.replace(tzinfo=timezone.utc))
        # ⭐ Pořadí rozhoduje: zneplatnění je SILNĚJŠÍ než vypršení.
        # 🪤 Kdyby se ptalo obráceně, zneplatněný a mezitím vypršelý odkaz
        # by se tvářil jako „prostě vypršel" — a zmizela by stopa, že ho
        # člověk **vědomě zrušil**.
        if rt.revoked_at is not None:
            stav = "zneplatnen"
        elif vyprsi <= now:
            stav = "vyprsel"
        else:
            stav = "aktivni"
        out.append(VydanyOdkaz(
            id=rt.id,
            period_days=rt.period_days,
            created_at=_kdy(rt.created_at) or "",
            expires_at=_kdy(rt.expires_at) or "",
            revoked_at=_kdy(rt.revoked_at),
            access_count=rt.access_count or 0,
            last_accessed_at=_kdy(rt.last_accessed_at),
            excluded_sources=[str(s) for s in (rt.excluded_sources or [])],
            stav=stav,
        ))
    return VydaneOdkazyResponse(odkazy=out)


# ─── D-05: Revoke report token ───────────────────────────────────

class RevokeReportTokenResponse(BaseModel):
    id: int
    revoked_at: str


@router.post("/tokens/{token_id}/revoke", response_model=RevokeReportTokenResponse,
             summary="Revoke public report token (D-05)")
async def revoke_report_token(
    token_id: int,
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
    request: Request = None,
):
    """D-05 (AUDIT-CODEX 2026-07): zneplatní public report token (bearer PHI).

    Auth = VLASTNÍK tokenu (token_id musí patřit current_user, jinak 404 —
    neprozrazujeme cizí id). Po revokaci vrací public read (/report/{token}) 404.
    Idempotentní: opětovná revokace nechá původní revoked_at a jen ho vrátí.
    Revokace + audit 'report.revoked' jsou v JEDNÉ transakci (atomicky).
    """
    now = datetime.now(timezone.utc)
    result = await db.execute(
        select(ReportToken).where(ReportToken.id == token_id,
                                  ReportToken.user_id == current_user.id))
    rt = result.scalar()
    if not rt:
        raise HTTPException(status_code=404, detail="Token nenalezen")
    if rt.revoked_at is None:
        rt.revoked_at = now
        _ip = getattr(getattr(request, "client", None), "host", None) if request else None
        _ua = request.headers.get("user-agent") if request else None
        # Audit bez PHI: jen token id (entity_id), perioda a IP/UA revokujícího.
        await AuditService(db).log(
            action="report.revoked",
            user_id=current_user.id,
            entity_type="report_token",
            entity_id=rt.id,
            new_value={"period_days": rt.period_days},
            ip_address=_ip,
            user_agent=(_ua[:500] if _ua else None),
        )
        await db.commit()
    # GB-024: revocation also removes encrypted PHI artifacts. Idempotent even
    # when the token had already been revoked.
    from routers.report_html import invalidate_report_cache
    await invalidate_report_cache(current_user.id)
    return RevokeReportTokenResponse(id=rt.id, revoked_at=rt.revoked_at.isoformat())


# ─── M150r: CSV export endpoints ─────────────────────────────────

@router.get("/csv/cgm", summary="Export CGM data as CSV (M150r)")
async def export_cgm_csv(
    days: int = Query(default=14, ge=1, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Export CGM readings as CSV file."""
    # P-04: timestamp_local v zone UZIVATELE z profilu (fallback Europe/Prague).
    _report_tz_var.set(await resolve_user_timezone(db, current_user.id))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        select(GlucoseReading).where(
            GlucoseReading.user_id == current_user.id,
            # ⭐ B11-F / K-U3-2 (majitel 3. 11. 2026): smazaná ruční hodnota
            # ⛔ do exportu nepatří (uživatel ji označil za chybnou). Jinak
            # surový export beze změny (ruční i senzorová měření).
            GlucoseReading.is_deleted.is_(False),
            GlucoseReading.timestamp >= since)
        .order_by(GlucoseReading.timestamp.asc()))
    readings = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["timestamp_utc", "timestamp_local", "glucose_mmol", "source"])
    for r in readings:
        # AUDIT-FIX 2026-07 (kap. 2.8): timestamp_local byl ve skutecnosti UTC
        # (jen preformatovany) — nyni realne Europe/Prague pres to_local().
        writer.writerow([r.timestamp.isoformat(),
                         to_local(r.timestamp).strftime("%Y-%m-%d %H:%M"),
                         round(r.value, 2),
                         getattr(r, "source", "cgm")])
    output.seek(0)
    fname = f"GlucoBite_CGM_{datetime.now().strftime('%Y-%m-%d')}_{days}d.csv"  # noqa: DTZ005  # jen datum v NÁZVU exportovaného CSV souboru, do dat ani do výpočtu nevstupuje
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})


@router.get("/csv/insulin", summary="Export insulin doses as CSV (M150r)")
async def export_insulin_csv(
    days: int = Query(default=14, ge=1, le=90),
    current_user=Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Export insulin doses as CSV file."""
    # P-04: timestamp_local v zone UZIVATELE z profilu (fallback Europe/Prague).
    _report_tz_var.set(await resolve_user_timezone(db, current_user.id))
    since = datetime.now(timezone.utc) - timedelta(days=days)
    result = await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == current_user.id,
            InsulinDose.is_deleted == False,  # noqa: E712  # SQLAlchemy filtr (viz výše)
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.timestamp >= since)
        .order_by(InsulinDose.timestamp.asc()))
    doses = result.scalars().all()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["timestamp_utc", "timestamp_local", "amount_units",
                     "insulin_type", "insulin_name", "source", "pen_serial"])
    for d in doses:
        # AUDIT-FIX 2026-07 (kap. 2.8): timestamp_local realne lokalizovan
        writer.writerow([d.timestamp.isoformat(),
                         to_local(d.timestamp).strftime("%Y-%m-%d %H:%M"),
                         d.amount, d.insulin_type, d.insulin_name,
                         d.source, getattr(d, "pen_serial", "")])
    output.seek(0)
    fname = f"GlucoBite_Insulin_{datetime.now().strftime('%Y-%m-%d')}_{days}d.csv"  # noqa: DTZ005  # jen datum v NÁZVU exportovaného CSV souboru, do dat ani do výpočtu nevstupuje
    return StreamingResponse(iter([output.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f'attachment; filename="{fname}"'})
