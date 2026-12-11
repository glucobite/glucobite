"""
IOB (Insulin On Board) calculation service.

Calculates historical IOB timeline retroactively after NFC pen scan.
Algorithm: exponenciální model OpenAPS oref0 (křivka aktivity s vrcholem;
odvozeno od Walsh 2014). ⭐ B31.5 (2. 10. 2026): dřívější označení
„biexponential" bylo nepřesné — vzorec je JEDNA exponenciála oref0 [L2-35].
Hodnota ``IOB_MODEL="biexponential"`` (konfigurace) a název featury Modelu A
zůstávají ⛔ beze změny (přejmenování by rozbilo .env/Compose a bundle).
Only rapid insulin counted (Novorapid, Humalog, Fiasp, etc.).

⭐ B7 (2. 10. 2026): parametry DIA/peak jsou NASTAVITELNÉ PRO KAŽDÉHO
UŽIVATELE (``services/iob_parametry.py``, tabulka ``user_iob_settings``).
``INSULIN_SUBTYPE_PARAMS`` níž = hodnoty PŘED B7 = co migrace 0101 zapsala
všem stávajícím uživatelům; čisté funkce je použijí, když volající
``iob_params`` nepředá (bit po bitu jako dřív).
Pre-B7 params: DIA=300 min (5h), peak=75 min (Novorapid/Aspart);
Fiasp DIA=240 min, peak=55 min.

M236: INSULIN_SUBTYPE_PARAMS lookup table — DIA/peak per subtype.
M236b: Per-pero IOB subtype — pen_subtypes dict (insulin_name → subtype)
       načtený z insulin_pen_subtypes tabulky.
M236c: Per-dose IOB subtype — insulin_doses.insulin_subtype (uloženo při sync).
       Priorita pro každou dávku:
         1. dose.insulin_subtype  ← uloženo per-dávka (nejvyšší priorita)
         2. pen_subtypes[dose.insulin_name]  ← aktuální nastavení pera (fallback)
         3. _detect_subtype_from_name(insulin_name)  ← substring detekce
         4. FIASP_NAMES check  ← legacy pojistka (zachováno per zadání)
         5. DIA=300/peak=75 default (NovoRapid)
       ⭐ B7: DIA/peak subtypu se bere z tabulky uživatele (``iob_params``).
"""
import asyncio
import math
import os
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.iob_timeline import IOBTimeline
from utils.logging import get_logger

logger = get_logger(__name__)

# M170: parametry modelu IOB (overridable via env). ⭐ B31.5: hodnota
# "biexponential" je historický NÁZEV konfigurace — vzorec je exponenciála
# oref0 (viz `_iob_fraction_biexp`); hodnota se ⛔ nepřejmenovává.
# AUD8-048 (Codex audit #8, oprava 2026-07-30): DRIV byl fail-OPEN — hodnota se
# porovnavala presne (`== "biexponential"`), takze preklep / velke pismeno /
# whitespace v env TISE spadl na legacy `linear`, zatimco MOBIL je natvrdo
# biexponencialni → server a telefon by pocitaly JINY IOB (a tedy jinou
# korekci) BEZ jakekoli chyby pri startu. Klinicky nepripustne.
# Nyni: normalizace (strip+lower) + allowlist + hard-fail na neznamou hodnotu.
_ALLOWED_IOB_MODELS = ("biexponential", "linear")
_IOB_MODEL_RAW = os.environ.get("IOB_MODEL", "biexponential")
# PRAZDNA hodnota (`IOB_MODEL=` v .env / Compose) = "nenastaveno" → default.
# Zamerne: prazdny string je bezna nehoda v env vrstve a shodit kvuli nemu
# server by porusilo pravidlo "stabilita ma vzdy prednost". Fix miri na
# PREKLEP (neznama neprazdna hodnota), ktery tise menil klinicky vypocet.
IOB_MODEL = (_IOB_MODEL_RAW.strip().lower() or "biexponential")
if IOB_MODEL not in _ALLOWED_IOB_MODELS:
    raise RuntimeError(
        "IOB_MODEL ma neplatnou hodnotu "
        f"{_IOB_MODEL_RAW!r} — povoleno je pouze {_ALLOWED_IOB_MODELS}. "
        "Server se ZAMERNE nespusti: tichy fallback na 'linear' by rozjel "
        "serverovy IOB proti mobilnimu (biexponencialni) a zkreslil korekcni "
        "davky. Oprav hodnotu v .env a spust znovu."
    )
DIA_MINUTES = int(os.environ.get("IOB_DIA", "300"))
IOB_PEAK = int(os.environ.get("IOB_PEAK", "75"))
# AUDIT-FIX 2026-07 (kap. 5, jen dokumentace): Fiasp DIA=240 je VEDOMA
# odchylka od oref0 defaultu (300 min pro vsechny rapid analogy) — faster
# aspart ma rychlejsi onset i odezneni, kratsi DIA lepe sedi na realny
# ucinek a je klinicky obhajitelna (Heise 2017, PK/PD faster aspart).
# CISLO NEMENIT bez klinicke revize — zmena DIA meni cely IOB timeline.
FIASP_DIA = 240
FIASP_PEAK = 55

GRANULARITY_MINUTES = 5  # 1 record per 5 minutes (= CGM interval)

# ⭐ C20 (V2a-A3, 2026-09-25): přepočet po nových dávkách nikdy dál než 90 dní
# zpět (= `routers.iob.MAX_RECALC_WINDOW_DAYS`). Jen okno, ⛔ ne vzorec.
SINCE_NEW_DOSES_MAX_WINDOW_DAYS = 90

# Insulin types that count as rapid (contribute to IOB).
# AUDIT-FIX 2026-06 2.3: RAPID_TYPES presunuto do utils/insulin_types.py
# (kanonicky, sdileny s TDD reportem a meal_auc) — mnozina je identicka,
# zadna zmena chovani IOB.
from utils.insulin_types import RAPID_TYPES  # noqa: E402

FIASP_NAMES = {"fiasp"}

# M236: IOB parametry dle subtypů inzulínu (Walsh 2014 / OpenAPS oref0)
# ⭐ B7 (2. 10. 2026): = parametry PŘED B7 (mají je uživatelé zmigrovaní 0101
# v `user_iob_settings`, source='migrace'). Noví uživatelé dostanou šablonu v1
# (Loop, 6 h) — `services/iob_parametry.SABLONA_V1`. Tabulka je zároveň
# výchozí hodnota čistých funkcí níž (`iob_params=None`). ⛔ NEMĚNIT — změnila
# by výpočet migrovaných uživatelů (test_iob_model.py ji pinuje).
# DIA = Duration of Insulin Action (min), peak = čas peak efektu (min)
# AUDIT-FIX 2026-07 (kap. 5): Fiasp dia=240 = VĚDOMÁ odchylka od oref0
# defaultu 300 (viz komentář u FIASP_DIA výše) — číslo NEMĚNIT.
# Aspart 300/75 odpovídá oref0 přesně; Humalog 270/65 je novější model.
INSULIN_SUBTYPE_PARAMS: Dict[str, Dict[str, int]] = {
    "fiasp":     {"dia": 240, "peak": 55},   # Faster Aspart (NovoNordisk) — dia 240: vědomě kratší než oref0 default 300
    "novorapid": {"dia": 300, "peak": 75},   # Aspart (NovoNordisk)
    "humalog":   {"dia": 270, "peak": 65},   # Lispro (Eli Lilly)
    "apidra":    {"dia": 255, "peak": 60},   # Glulisine (Sanofi)
    "lyumjev":   {"dia": 240, "peak": 50},   # Ultra-rapid Lispro (Eli Lilly)
    "other":     {"dia": 300, "peak": 75},   # Neznámý rychlý inzulín — default
}
# Default (fallback) when subtype unknown
_DEFAULT_SUBTYPE = "novorapid"

# M236: Detekce subtypů z insulin_doses.insulin_name (lower-case substring match)
_DOSE_NAME_TO_SUBTYPE: Dict[str, str] = {
    "fiasp":     "fiasp",
    "novorapid": "novorapid",
    "novomix":   "novorapid",
    "humalog":   "humalog",
    "lispro":    "humalog",
    "apidra":    "apidra",
    "glulisine": "apidra",
    "lyumjev":   "lyumjev",
}


def _get_iob_params_for_subtype(
    subtype: Optional[str],
    tabulka: Optional[Dict[str, Dict[str, int]]] = None,
) -> Dict[str, int]:
    """M236: Vrátí DIA + peak pro daný subtype.
    Fallback na novorapid (konzervativní default — delší DIA = méně stacking).

    ⭐ B7: ``tabulka`` = parametry uživatele platné v daném okamžiku
    (``EfektivniIobParametry.k_casu``); ``None`` = :data:`INSULIN_SUBTYPE_PARAMS`
    (hodnoty před B7 — výzkumné moduly je používají vědomě jako „globální verzi").
    """
    tab = tabulka if tabulka is not None else INSULIN_SUBTYPE_PARAMS
    if subtype and subtype.lower() in tab:
        return tab[subtype.lower()]
    if _DEFAULT_SUBTYPE in tab:
        return tab[_DEFAULT_SUBTYPE]
    return INSULIN_SUBTYPE_PARAMS[_DEFAULT_SUBTYPE]


def _tabulka_parametru(iob_params, t: Optional[datetime]) -> Dict[str, Dict[str, int]]:
    """⭐ B7: ``iob_params`` → tabulka ``{subtyp: {"dia", "peak"}}`` platná v ``t``.

    * ``None`` ⇒ :data:`INSULIN_SUBTYPE_PARAMS` (chování před B7, bit po bitu);
    * objekt s ``k_casu(t)`` (``services.iob_parametry.EfektivniIobParametry``)
      ⇒ parametry platné v okamžiku ``t`` (NOC-OTAZKY A6);
    * hotový dict ⇒ použije se přímo.
    """
    if iob_params is None:
        return INSULIN_SUBTYPE_PARAMS
    k_casu = getattr(iob_params, "k_casu", None)
    if k_casu is not None:
        return k_casu(t)
    return iob_params


def max_dia(iob_params=None) -> int:
    """⭐ B7: okno dávek pro IOB = nejdelší DIA (min) v ``iob_params``
    (u uživatele i v historii jeho nastavení); ``None`` ⇒ max dnešní tabulky
    (300 min, beze změny)."""
    if iob_params is None:
        return max(p["dia"] for p in INSULIN_SUBTYPE_PARAMS.values())
    fn = getattr(iob_params, "max_dia", None)
    if fn is not None:
        return int(fn())
    return max(p["dia"] for p in iob_params.values())


def _detect_subtype_from_name(insulin_name: Optional[str]) -> Optional[str]:
    """M236: Detekuje subtype z názvu dávky (substring match, lowercase).
    Vrátí None pokud nedetekováno (fallback na profil nebo default).
    """
    if not insulin_name:
        return None
    name_lower = insulin_name.lower()
    for key, subtype in _DOSE_NAME_TO_SUBTYPE.items():
        if key in name_lower:
            return subtype
    return None


def _is_rapid(insulin_type: Optional[str]) -> bool:
    """Check if insulin type is rapid (counts for IOB)."""
    if insulin_type is None:
        return True  # Unknown type = assume rapid (conservative)
    return insulin_type.lower() in RAPID_TYPES


def _is_fiasp(insulin_name: Optional[str]) -> bool:
    """Check if insulin is Fiasp (faster onset). Legacy — kept for compatibility."""
    if insulin_name is None:
        return False
    return insulin_name.lower().strip() in FIASP_NAMES


def _iob_fraction_biexp(t: float, dia: float, peak: float) -> float:
    """Podíl dávky (0–1), který v čase t (min) po dávce ještě působí.

    ⭐ B31.5: exponenciální model OpenAPS oref0 (odvozený od Walsh 2014) —
    JEDNA exponenciála s vrcholem aktivity v ``peak``; dřívější popis
    „biexponential" byl nepřesný. Název funkce zůstává (volají ho výzkumné
    moduly; mobilní replika `insulinActivityFractionBiexp`).
    ⚠️ peak = dia/2 dělí nulou ⇒ B7 (A5) validuje peak ≤ dia/2 − 5."""
    if t <= 0:
        return 1.0
    if t >= dia:
        return 0.0
    tau = peak * (1 - peak / dia) / (1 - 2 * peak / dia)
    a = 2 * tau / dia
    S = 1.0 / (1 - a + (1 + a) * math.exp(-dia / tau))
    frac = 1 - S * (1 - a) * (
        (t * t / (tau * dia * (1 - a)) - t / tau - 1) * math.exp(-t / tau) + 1
    )
    return max(0.0, min(1.0, frac))


def _iob_fraction_linear(t: float, dia: float) -> float:
    """Simple linear decay (legacy)."""
    if t <= 0:
        return 1.0
    if t >= dia:
        return 0.0
    return 1.0 - t / dia


def calculate_iob_at_time(
    doses: List[InsulinDose],
    timestamp: datetime,
    pen_subtypes: Optional[Dict[str, str]] = None,
    iob_params=None,
) -> Tuple[float, int]:
    """
    Calculate IOB at a specific point in time.
    Returns (iob_value, active_doses_count).

    M236b: pen_subtypes — dict {insulin_name: subtype} z insulin_pen_subtypes tabulky.
    M236c: dose.insulin_subtype — uloženo per-dávka při sync (nejvyšší priorita).
    Priorita per dávku:
      1. dose.insulin_subtype  ← uloženo per-dávka (M236c)
      2. pen_subtypes[dose.insulin_name]  ← z DB (M236b fallback)
      3. _detect_subtype_from_name(insulin_name)  ← substring detekce
      4. FIASP_NAMES check  ← legacy pojistka (zachována per zadání)
      5. DIA=300/peak=75 default (NovoRapid)

    ⭐ B7: ``iob_params`` = parametry uživatele (``EfektivniIobParametry`` —
    bere se tabulka platná v ``timestamp``, A6 — nebo hotový dict). ``None`` ⇒
    hodnoty před B7 (``INSULIN_SUBTYPE_PARAMS``), výsledek bit po bitu jako dřív.
    """
    iob = 0.0
    active_count = 0
    tabulka = _tabulka_parametru(iob_params, timestamp)

    for dose in doses:
        if not _is_rapid(dose.insulin_type):
            continue

        minutes_since = (timestamp - dose.timestamp).total_seconds() / 60

        if minutes_since < 0:
            continue

        # M236b+M236c: Per-dose subtype resolution
        dose_name = getattr(dose, "insulin_name", None)
        subtype: Optional[str] = None

        # 1) Per-dávka subtype z insulin_doses.insulin_subtype (M236c — nejvyšší priorita)
        dose_subtype = getattr(dose, "insulin_subtype", None)
        if dose_subtype:
            subtype = dose_subtype

        # 2) Per-pero mapování z insulin_pen_subtypes (M236b fallback)
        if subtype is None and pen_subtypes and dose_name and dose_name in pen_subtypes:
            subtype = pen_subtypes[dose_name]

        # 3) Detekce z názvu dávky (substring match)
        if subtype is None:
            subtype = _detect_subtype_from_name(dose_name)

        # 4) Legacy FIASP_NAMES pojistka (zachována per zadání — nemazat)
        if subtype is None and _is_fiasp(dose_name):
            subtype = "fiasp"

        # 5) _get_iob_params_for_subtype vrátí default (novorapid) pokud subtype=None
        params = _get_iob_params_for_subtype(subtype, tabulka)
        dia = params["dia"]
        peak = params["peak"]

        if minutes_since >= dia:
            continue

        if IOB_MODEL == "biexponential":
            remaining = _iob_fraction_biexp(minutes_since, dia, peak)
        else:
            remaining = _iob_fraction_linear(minutes_since, dia)

        iob += dose.amount * remaining
        active_count += 1

    return round(iob, 3), active_count


def insulin_acted_in_window(
    doses: List[InsulinDose],
    start: datetime,
    end: datetime,
    pen_subtypes: Optional[Dict[str, str]] = None,
    iob_params=None,
) -> float:
    """⭐ V2c-A (K5-1, 25. 9. 2026): kolik rychlého inzulinu (U) v okně
    ``[start, end]`` OPRAVDU ZAPŮSOBILO — jmenovatel ISF.

    Postavené výhradně na :func:`calculate_iob_at_time` (⛔ žádná druhá kopie
    modelu, ⛔ žádná změna IOB výpočtu)::

        zapůsobilo = IOB(start) + Σ dávky v (start, end] − IOB(end)

    * ``IOB(start)`` = vše, co v okamžiku ``start`` ještě působí — **vč. dávky
      podané přesně v ``start``** (ta má podíl 1,0) a zbytku dřívějších dávek
      (např. večeře; K2-5 *„další dávku umíme skrze IOB zahrnout"*).
    * dávky podané UVNITŘ okna ``IOB(start)`` nezná (začnou až po něm) ⇒ se
      přičtou celé a jejich zbytek na konci okna odečte ``IOB(end)``.
    * ne-rychlý inzulin se nepočítá (stejné ``_is_rapid`` jako IOB).

    ⛔ Prostřik (``is_prime``) sem **nepatří** (DK3) — volající ho do ``doses``
    nedává; funkce ho pro jistotu vyřadí sama.

    ⭐ B7: ``iob_params`` jako u :func:`calculate_iob_at_time`; pro CELÉ okno se
    vezme JEDNA tabulka platná v ``start`` (IOB na začátku i na konci téhož
    okna musí být z téže křivky). ``None`` ⇒ hodnoty před B7.
    """
    usable = [d for d in doses if not getattr(d, "is_prime", False)]
    tabulka = None if iob_params is None else _tabulka_parametru(iob_params, start)
    iob_start, _ = calculate_iob_at_time(usable, start, pen_subtypes=pen_subtypes,
                                         iob_params=tabulka)
    iob_end, _ = calculate_iob_at_time(usable, end, pen_subtypes=pen_subtypes,
                                       iob_params=tabulka)
    given_inside = sum(
        d.amount for d in usable
        if _is_rapid(d.insulin_type) and start < d.timestamp <= end
    )
    return max(0.0, round(iob_start + given_inside - iob_end, 3))


async def recalculate_iob_timeline(
    db: AsyncSession,
    user_id: int,
    from_time: Optional[datetime] = None,
    to_time: Optional[datetime] = None,
    calculation_basis: str = "pen_scan",
    pen_subtypes: Optional[Dict[str, str]] = None,
    iob_params=None,
) -> int:
    """
    Retroactively calculate and store IOB timeline.
    Returns number of saved records.

    M236b: pen_subtypes — dict {insulin_name: subtype} z insulin_pen_subtypes tabulky.
    Předáno do calculate_iob_at_time pro per-pero IOB parametry.

    ⭐ B7: ``iob_params`` = parametry uživatele; ``None`` ⇒ načtou se z
    ``user_iob_settings`` (:func:`services.iob_parametry.efektivni_iob_parametry`).
    Každý bod časové osy se počítá s parametry platnými v jeho čase (A6) ⇒
    přepočet starší historie ji novými hodnotami nepřepíše.
    """
    now = datetime.now(timezone.utc)

    if to_time is None:
        to_time = now
    else:
        # GB-002: an explicit future upper bound must never make future doses
        # eligible for an IOB timeline.
        to_time = min(to_time, now)
    if from_time is None:
        from_time = now - timedelta(hours=24)

    # Fetch doses — include DIA window before from_time
    # (doses from before the window may still be active)
    # M236: Use max DIA for lookback window (safety — longer window never hurts)
    # ⭐ B7: max DIA uživatele (vč. historie jeho nastavení).
    if iob_params is None:
        from services.iob_parametry import efektivni_iob_parametry
        iob_params = await efektivni_iob_parametry(db, user_id)
    _max_dia = max_dia(iob_params)
    doses_from = from_time - timedelta(minutes=_max_dia)

    doses_result = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.timestamp >= doses_from,
            InsulinDose.timestamp <= to_time,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
        )
        .order_by(InsulinDose.timestamp.asc())
    )
    doses = doses_result.scalars().all()

    # Fetch CGM readings for pairing
    cgm_result = await db.execute(
        select(GlucoseReading)
        .where(
            GlucoseReading.user_id == user_id,
            # R1 (RUN8, majitel 5. 11. 2026): smazaná ruční glykémie není vstup.
            GlucoseReading.is_deleted.is_(False),
            GlucoseReading.timestamp >= from_time,
            GlucoseReading.timestamp <= to_time,
        )
        .order_by(GlucoseReading.timestamp.asc())
    )
    cgm_readings = list(cgm_result.scalars().all())

    # Generate time points (every 5 minutes)
    time_points = []
    current = from_time
    while current <= to_time:
        time_points.append(current)
        current += timedelta(minutes=GRANULARITY_MINUTES)

    # Delete existing records for this window
    await db.execute(
        delete(IOBTimeline).where(
            IOBTimeline.user_id == user_id,
            IOBTimeline.timestamp >= from_time,
            IOBTimeline.timestamp <= to_time,
        )
    )

    # Calculate IOB for each time point.
    # AUDIT 2026-06-17: CGM párování dříve O(time_points × cgm) přes min() na
    # každý bod → u plného přepočtu (měsíce dat, volá se při přidání pera /
    # změně subtypu) KVADRATICKY → CPU 100 %, držená transakce a zablokovaný
    # event loop. Projevovalo se jako "padání serveru" (oura/subtype/statistiky
    # timeout 15 s, app se nenačítala). Teď O(n+m) postupujícím ukazatelem —
    # cgm_readings i time_points jsou seřazené vzestupně → stejný výsledek.
    records = []
    _ci = 0
    _ncgm = len(cgm_readings)
    for t in time_points:
        iob_value, active_count = calculate_iob_at_time(
            doses, t, pen_subtypes=pen_subtypes, iob_params=iob_params,  # M236b, B7
        )

        # Find closest CGM value (within ±7.5 minutes) — dvojitý ukazatel.
        cgm_value = None
        if _ncgm > 0:
            while (
                _ci + 1 < _ncgm
                and abs((cgm_readings[_ci + 1].timestamp - t).total_seconds())
                < abs((cgm_readings[_ci].timestamp - t).total_seconds())
            ):
                _ci += 1
            diff_min = abs((cgm_readings[_ci].timestamp - t).total_seconds() / 60)
            if diff_min <= 7.5:
                cgm_value = cgm_readings[_ci].value

        records.append(IOBTimeline(
            user_id=user_id,
            timestamp=t,
            iob_value=iob_value,
            cgm_value=cgm_value,
            active_doses=active_count,
            calculation_basis=calculation_basis,
        ))

        # AUDIT 2026-06-17: u plného přepočtu (až ~800 dávek / měsíce dat) je
        # smyčka dlouhá. Po každých 200 bodech pustíme event loop, ať backend
        # (1 worker) mezitím obsluhuje ostatní requesty (oura/subtype/statistiky)
        # a NEZASEKNE se. Přepočet trvá o chlup déle, server zůstává responzivní.
        # IOB VZOREC ANI VÝSLEDEK SE TÍM NEMĚNÍ — jen kooperace s event loopem.
        if len(records) % 200 == 0:
            await asyncio.sleep(0)

    db.add_all(records)
    await db.commit()

    logger.info(
        "iob.recalculated",
        user_id=user_id,
        points=len(records),
        doses_count=len(doses),
        from_time=from_time.isoformat(),
        to_time=to_time.isoformat(),
    )

    return len(records)


def _round_to_5min(dt: datetime) -> datetime:
    """Round datetime DOWN to nearest 5 minutes."""
    return dt.replace(
        minute=(dt.minute // 5) * 5,
        second=0,
        microsecond=0,
    )


async def recalculate_iob_full(
    db: AsyncSession,
    user_id: int,
    from_time: Optional[datetime] = None,
    pen_subtypes: Optional[Dict[str, str]] = None,
) -> int:
    """
    Full retroactive IOB calculation from oldest dose to now.
    Used when adding a pen for the first time (wizard).
    May cover months of history — that's OK.

    M236b: pen_subtypes propagated to recalculate_iob_timeline.
    """
    now = datetime.now(timezone.utc)

    if from_time is None:
        # Find oldest dose for this user
        oldest_result = await db.execute(
            select(InsulinDose.timestamp)
            .where(
                InsulinDose.user_id == user_id,
                InsulinDose.timestamp <= now,
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            )
            .order_by(InsulinDose.timestamp.asc())
            .limit(1)
        )
        oldest = oldest_result.scalar()

        if oldest is None:
            return 0  # No doses → nothing to calculate

        from_time = oldest

    from_time = _round_to_5min(from_time)

    logger.info(
        "iob.full_recalculate.start",
        user_id=user_id,
        from_time=from_time.isoformat(),
        days=(now - from_time).days,
    )

    return await recalculate_iob_timeline(
        db=db,
        user_id=user_id,
        from_time=from_time,
        to_time=now,
        calculation_basis="pen_scan",
        pen_subtypes=pen_subtypes,  # M236b
    )


async def recalculate_iob_since_new_doses(
    db: AsyncSession,
    user_id: int,
    new_dose_timestamps: List[datetime],
    pen_subtypes: Optional[Dict[str, str]] = None,
) -> int:
    """
    Recalculate IOB from the oldest new dose, looking back
    until we find an anchor (5 consecutive existing IOB records).
    Used after regular NFC pen scan.

    M236b: pen_subtypes propagated to recalculate_iob_timeline.
    """
    if not new_dose_timestamps:
        return 0

    now = datetime.now(timezone.utc)
    # ⭐ C20 (V2a-A3, 2026-09-25): okno přepočtu jen now − 90 d … now.
    # `from_timestamp` routeru clamp měl (DoS strop 2026-08-28), ale
    # `new_dose_timestamps` ne ⇒ `[1900-01-01]` = přepočet od 1899-12-31
    # (miliony iterací na JEDINÉM workeru). Dávka „z budoucnosti" (rozbité
    # hodinky) zase posunula začátek okna za `now` ⇒ přepočet nic neudělal.
    # Naivní čas bereme jako UTC. ⛔ Vzorec IOB se nemění — jen okno.
    floor = now - timedelta(days=SINCE_NEW_DOSES_MAX_WINDOW_DAYS)
    normalized = [
        (t.replace(tzinfo=timezone.utc) if t.tzinfo is None else t)
        for t in new_dose_timestamps
    ]
    oldest_new = min(normalized)
    if oldest_new > now:
        oldest_new = now
    if oldest_new < floor:
        logger.warning(
            "iob.since_new_doses.clamped",
            user_id=user_id,
            requested=oldest_new.isoformat(),
            floor=floor.isoformat(),
        )
        oldest_new = floor

    # Find anchor point — 5 consecutive existing IOB records
    anchor = await _find_anchor_point(
        db=db,
        user_id=user_id,
        before_time=oldest_new,
    )

    from_time = anchor or (oldest_new - timedelta(hours=24))
    from_time = min(max(from_time, floor), now)  # C20: nikdy < now − 90 d, nikdy > now
    from_time = _round_to_5min(from_time)

    logger.info(
        "iob.since_new_doses",
        user_id=user_id,
        new_doses=len(new_dose_timestamps),
        oldest_new=oldest_new.isoformat(),
        anchor=anchor.isoformat() if anchor else "none",
        from_time=from_time.isoformat(),
    )

    return await recalculate_iob_timeline(
        db=db,
        user_id=user_id,
        from_time=from_time,
        to_time=now,
        calculation_basis="pen_scan",
        pen_subtypes=pen_subtypes,  # M236b
    )


async def _find_anchor_point(
    db: AsyncSession,
    user_id: int,
    before_time: datetime,
    required_consecutive: int = 5,
    step_minutes: int = 5,
    max_lookback_hours: int = 72,
) -> Optional[datetime]:
    """
    Look backwards from before_time for N consecutive
    existing IOB records. If found → data before that
    point is reliable, no need to recalculate.
    """
    check_time = _round_to_5min(before_time)
    limit = check_time - timedelta(hours=max_lookback_hours)
    consecutive = 0

    while check_time > limit:
        check_time -= timedelta(minutes=step_minutes)

        exists = await db.execute(
            select(IOBTimeline.id)
            .where(
                IOBTimeline.user_id == user_id,
                IOBTimeline.timestamp == check_time,
            )
            .limit(1)
        )

        if exists.scalar():
            consecutive += 1
            if consecutive >= required_consecutive:
                return check_time
        else:
            consecutive = 0

    return None
