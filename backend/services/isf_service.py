"""
ISF (Insulin Sensitivity Factor) — odhad z ČISTÝCH korekcí.

⭐ V2c-A (25. 9. 2026) — pravidlo K5-1 schválené majitelem
(`docs/audit-realizace-2026-09-25/KOLO-4.md`, K5-1; K2-5, K3-2, K3-3):

1. **Okno měření 3 h** po korekci. Pokles = CGM na začátku (průměr ±15 min
   kolem dávky) − CGM na konci okna (průměr posledních 15 min 3h okna).
   ISF = pokles ÷ **inzulin, který za ty 3 h opravdu zapůsobil** — z křivky
   IOB (``iob_service.insulin_acted_in_window``), vč. zbytku jiného rychlého
   inzulinu (např. večeře) a dávek podaných v okně (K2-5: *„další dodatečnou
   dávku umíme skrze IOB výpočet zahrnout"*). Prostřik ⛔ nikam (DK3).
   ⛔ Korekce se NEvyřazuje kvůli IOB > 0,5 U (původní Q6-2 A nahrazeno).
2. **Před korekcí:** poslední jídlo ≥ **3 h** (jídlo s pizza efektem ≥ **5 h**;
   „pizza efekt" = detekovaný nebo ručně deklarovaný, PRUBEH výchozí bod 3).
3. **Během 3 h měření** žádné jídlo ani záchranné sacharidy (``RescueEvent``).
   ⭐ O70 b (V2c-OPRAVY): záchranné sacharidy se berou jako jídlo — musí být
   ≥ **3 h PŘED** korekcí (odraz po hypu by pokles zmenšil ⇒ ISF menší).
4. Pokrytí CGM ≥ **80 % ČASU** 3h okna (ne počet bodů — C09; ⭐ N1 CL-NEW-05:
   sjednocení ±2,5 min kolem bodů, ne pevné 5min sloty),
   **jeden senzor** (preferovaný podle DK2; ⭐ O73 b: když prioritní 80 %
   nepokryje, vezme se druhý senzor CELÝ, pokud sám pokryje ≥ 80 % — jako
   O53, ⛔ nemíchat), filtry kvality (``cgm_ingest_guard.stats_exclusion_clause``,
   bez kalibrací a ručních glukometrů).
5. **Každá korekce jen jednou** (C10): tabulka ``isf_korekce`` s klíčem
   ``insulin_dose_id``; odhad = **medián** za 90 dní; použitelnost blok ≥ 5,
   celý den ≥ 10 korekcí.
6. **Bloky dne v MÍSTNÍM čase pacienta** (``user_profiles.timezone`` přes
   ``utils.time_utils.resolve_user_timezone``; NEW07 — dřív UTC).

Zůstávají dřívější pojistky: dávka 0,5–20 U, start ≥ 6,0 mmol/l, vzestup
> 2 mmol/l v prvních 90 min = pravděpodobně nezapsané jídlo, pokles 0,5–15,
ISF 0,5–10. ⭐ O71 c (V2c-OPRAVY): pokles se dál měří na KONCI okna, ale
když glykémie po minimu v okně zase stoupne o > 2 mmol/l (nezapsané jídlo),
korekce se nezapočte.

Rozhodnutí V2c-OPRAVY: majitel 26. 9. 2026 „otazky V2c dle doporuceni"
(PRUBEH.md „📐 V2c — otázky", O70 b, O71 c, O73 b).

⭐ KONTRAKT PRO V2c-B (výběr ISF do návrhu): :func:`odhad_isf` →
:class:`IsfOdhad` (``bloky[blok]`` / ``den`` = :class:`IsfUroven` s ``isf``,
``pocet_korekci``, ``pouzitelny``) a :func:`blok_dne` / :func:`blok_dne_pacienta`.
⛔ Výběr ISF, noční strop ani zobrazení tady NEJSOU (V2c-B/M).

``isf_estimates`` zůstává jako DENNÍ SNÍMEK po blocích (medián + počet RŮZNÝCH
korekcí) pro report/statistiku. ⛔ Snímky se nesmí sčítat napříč dny (C10).

Trigger: ``tasks/recalc_monitor`` (denně), ``POST /statistics/recalculate-isf``,
``recalc_invalidation``.
"""
from __future__ import annotations

import bisect
import statistics
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Sequence, Tuple
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.isf_estimate import ISFEstimate, ISFKorekce
from models.meal_event import MealEvent
from models.rescue_event import RescueEvent
from utils.logging import get_logger

logger = get_logger(__name__)

# ── K5-1 ─────────────────────────────────────────────────────────────────────
CGM_WINDOW_H = 3            # K5-1 bod 1: okno měření 3 h (dřív 4 h)
MEAL_BEFORE_H = 3           # K5-1 bod 2: poslední jídlo ≥ 3 h před korekcí
MEAL_BEFORE_PIZZA_H = 5     # K5-1 bod 2: jídlo s pizza efektem ≥ 5 h před
CGM_COVERAGE_MIN = 0.8      # K5-1 bod 4: ≥ 80 % ČASU okna
CGM_SLOT_MIN = 5            # jmenovitá kadence CGM (Dexcom 5 min) — základ poloměru pokrytí
POKRYTI_POLOMER_MIN = CGM_SLOT_MIN / 2  # ⭐ CL-NEW-05 (N1, Q-A5 A): bod pokryje ±2,5 min
BASELINE_HALF_MIN = 15      # start = průměr CGM ±15 min kolem dávky (jako dřív)
END_TAIL_MIN = 15           # konec = průměr CGM v posledních 15 min okna
ODHAD_OKNO_DNI = 90         # K5-1 / Q6-1: korekce za posledních 90 dní
PREPOCET_OKNO_DNI = ODHAD_OKNO_DNI + 7   # +7 dní ⇒ i snímek „před týdnem" (NEW12) má celé okno
MIN_KOREKCI_BLOK = 5        # K5-1 bod 5 / K5-2: blok použitelný od 5 korekcí
MIN_KOREKCI_DEN = 10        # K5-1 bod 5 / K5-2: celodenní použitelný od 10 korekcí

# ── dřívější pojistky (beze změny) ──────────────────────────────────────────
MIN_CGM_DROP = 0.5         # min drop mmol/L
MAX_CGM_DROP = 15.0        # max drop mmol/L (outlier filter)
MIN_DOSE = 0.5             # min dose U
MAX_DOSE = 20.0            # max dose U
MIN_BASELINE_CGM = 6.0     # correction = baseline must be above target (~5.5)
RISE_WINDOW_MIN = 90       # vzestup > RISE_MAX v prvních 90 min ⇒ nezapsané jídlo
RISE_MAX = 2.0
NAVRAT_OD_MINIMA_MAX = 2.0  # ⭐ O71 c: po minimu v okně vzestup > 2 mmol/l ⇒ nečistá korekce
ZACHRANA_PRED_H = MEAL_BEFORE_H  # ⭐ O70 b: záchrana jako jídlo ⇒ ≥ 3 h před korekcí
MIN_ISF = 0.5
MAX_ISF = 10.0
IOB_LOOKBACK_H = 6         # dávky až 6 h před oknem pro IOB (⭐ B7: aspoň max DIA uživatele)

#: Zdroje glykémie, které NEJSOU CGM (ruční glukometr) — do okna nepatří.
_NE_CGM_ZDROJE = frozenset({"manual"})

TIME_BLOCKS = {
    "rano": (6, 12),
    "odpoledne": (12, 18),
    "vecer": (18, 24),
    "noc": (0, 6),
}
BLOKY: Tuple[str, ...] = ("noc", "rano", "odpoledne", "vecer")


def _get_time_block(hour: int) -> str:
    """Blok podle HODINY (0–23). ⚠️ Hodina musí být MÍSTNÍ — viz :func:`blok_dne`."""
    for block, (start, end) in TIME_BLOCKS.items():
        if start <= hour < end:
            return block
    return "noc"


def blok_dne(ts: datetime, tz: ZoneInfo) -> str:
    """⭐ KONTRAKT (NEW07): blok dne okamžiku ``ts`` v MÍSTNÍM čase zóny ``tz``.

    ``ts`` musí být aware (UTC z DB). 7:30 SELČ (5:30 UTC) ⇒ ``"rano"``."""
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return _get_time_block(ts.astimezone(tz).hour)


async def blok_dne_pacienta(db: AsyncSession, user_id: int, ts: datetime) -> str:
    """⭐ KONTRAKT: :func:`blok_dne` se zónou pacienta z ``user_profiles.timezone``."""
    from utils.time_utils import resolve_user_timezone

    return blok_dne(ts, await resolve_user_timezone(db, user_id))


def _get_confidence(n: int) -> str:
    if n >= 10:
        return "high"
    if n >= 3:
        return "medium"
    return "low"


# ─── KONTRAKT pro V2c-B ─────────────────────────────────────────────────────

@dataclass(frozen=True)
class IsfKorekceVzorek:
    """Jedna čistá korekce (řádek ``isf_korekce``)."""
    insulin_dose_id: int
    cas: datetime
    blok: str
    isf: float
    pokles: float
    zapusobilo_u: float
    davka_u: float


@dataclass(frozen=True)
class IsfUroven:
    """Odhad pro jeden blok dne nebo pro celý den.

    * ``isf`` — MEDIÁN korekcí (``None``, když žádná není). ⛔ Když
      ``pouzitelny`` je False, hodnota se do návrhu dávky NEPOUŽIJE (V2c-B).
    * ``pocet_korekci`` — počet RŮZNÝCH korekcí (každá jednou).
    * ``pouzitelny`` — ``pocet_korekci >= min_korekci`` (blok 5, den 10).
    * ``rozsah`` — (min, max) ISF korekcí, pro text na kartě.
    """
    isf: Optional[float]
    pocet_korekci: int
    min_korekci: int
    pouzitelny: bool
    rozsah: Optional[Tuple[float, float]] = None


@dataclass(frozen=True)
class IsfOdhad:
    """⭐ Výstup :func:`odhad_isf`. ``bloky`` má vždy všechny 4 klíče z :data:`BLOKY`."""
    bloky: Dict[str, IsfUroven]
    den: IsfUroven
    k_okamziku: datetime
    okno_dni: int
    korekce: Tuple[IsfKorekceVzorek, ...] = field(default_factory=tuple)

    def pro_blok(self, blok: str) -> IsfUroven:
        return self.bloky[blok]


def _uroven(hodnoty: Sequence[float], min_korekci: int) -> IsfUroven:
    n = len(hodnoty)
    if n == 0:
        return IsfUroven(isf=None, pocet_korekci=0, min_korekci=min_korekci,
                         pouzitelny=False, rozsah=None)
    return IsfUroven(
        isf=round(statistics.median(hodnoty), 2),
        pocet_korekci=n,
        min_korekci=min_korekci,
        pouzitelny=n >= min_korekci,
        rozsah=(round(min(hodnoty), 2), round(max(hodnoty), 2)),
    )


async def odhad_isf(
    db: AsyncSession,
    user_id: int,
    *,
    k_okamziku: Optional[datetime] = None,
    okno_dni: int = ODHAD_OKNO_DNI,
) -> IsfOdhad:
    """⭐ KONTRAKT V2c-A → V2c-B: vypočtený ISF po blocích a celodenní.

    Čte ``isf_korekce`` (každá korekce jednou) za ``okno_dni`` před
    ``k_okamziku`` (výchozí = teď) — započte se korekce, jejíž 3h okno do
    ``k_okamziku`` skončilo. Dávka, která byla mezitím smazána nebo označena
    jako prostřik, se nepočítá (join na ``insulin_doses``).

    ``k_okamziku = teď − 7 dní`` dá **snímek „před týdnem"** pro NEW12
    (porovnání z týchž uložených korekcí).

    Levné: jeden dotaz nad indexem ``(user_id, dose_timestamp)``, jednotky až
    stovky řádků. Nic nezapisuje, necommituje.
    """
    ted = k_okamziku or datetime.now(timezone.utc)
    konec = ted - timedelta(hours=CGM_WINDOW_H)
    zacatek = ted - timedelta(days=okno_dni)
    rows = (await db.execute(
        select(ISFKorekce)
        .join(InsulinDose, InsulinDose.id == ISFKorekce.insulin_dose_id)
        .where(
            ISFKorekce.user_id == user_id,
            ISFKorekce.dose_timestamp >= zacatek,
            ISFKorekce.dose_timestamp <= konec,
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
        )
        .order_by(ISFKorekce.dose_timestamp.asc())
    )).scalars().all()

    vzorky = tuple(
        IsfKorekceVzorek(
            insulin_dose_id=r.insulin_dose_id, cas=r.dose_timestamp,
            blok=r.time_block, isf=r.isf_value, pokles=r.cgm_drop,
            zapusobilo_u=r.insulin_acted, davka_u=r.dose_amount,
        )
        for r in rows
    )
    bloky = {
        b: _uroven([v.isf for v in vzorky if v.blok == b], MIN_KOREKCI_BLOK)
        for b in BLOKY
    }
    return IsfOdhad(
        bloky=bloky,
        den=_uroven([v.isf for v in vzorky], MIN_KOREKCI_DEN),
        k_okamziku=ted,
        okno_dni=okno_dni,
        korekce=vzorky,
    )


# ─── výpočet jedné korekce ──────────────────────────────────────────────────

@dataclass
class _Rada:
    """CGM řada jednoho zdroje, seřazená podle času."""
    casy: List[datetime]
    hodnoty: List[float]

    def mezi(self, a: datetime, b: datetime) -> List[Tuple[datetime, float]]:
        i = bisect.bisect_left(self.casy, a)
        j = bisect.bisect_right(self.casy, b)
        return list(zip(self.casy[i:j], self.hodnoty[i:j]))


def _pokryti(body: List[Tuple[datetime, float]], t0: datetime, konec: datetime) -> float:
    """Podíl ČASU [t0, konec] pokrytý CGM.

    ⭐ CL-NEW-05 (N1, rozhodnutí Q-A5 A, 28. 9. 2026): každé měření pokryje
    ±2,5 min kolem sebe (½ jmenovité 5min kadence); pokrytí = délka
    SJEDNOCENÍ těchto intervalů oříznutých na okno ÷ délka okna. Stejný princip
    jako vyhodnocení jídla (``meal_protocol_service.dostatek_dat_cgm``), jen
    s poloměrem ½ kadence.

    Dřív: počet neprázdných pevných 5min „šuplíků" od času dávky ⇒ Dexcom,
    jehož body „sedí" pár sekund kolem hranice šuplíku (±1 s), vyšel na 50 %
    a jinak dobrá korekce vypadla (bezpečný směr, ale ISF z méně dat / na
    druhém senzoru). Teď vyjde ~99 %.

    ⛔ Beze změny: práh 80 % (``CGM_COVERAGE_MIN``); 15min data (Libre
    historie) dál NEprojdou (33 %); díra 72 min neprojde. Q-A5b B: nové
    pravidlo „díra ≤ 30 min" se ⛔ nezavádí (40min díra projde jako dřív)."""
    delka = (konec - t0).total_seconds()
    if delka <= 0:
        return 0.0
    r = POKRYTI_POLOMER_MIN * 60
    intervaly = sorted(
        (max(0.0, (ts - t0).total_seconds() - r), min(delka, (ts - t0).total_seconds() + r))
        for ts, _ in body
    )
    pokryto = 0.0
    kraj = 0.0
    for a, b in intervaly:
        if b <= a or b <= kraj:  # mimo okno / už pokryto
            continue
        pokryto += b - max(a, kraj)
        kraj = b
    return pokryto / delka


def _vyber_zdroj(
    rady: Dict[str, _Rada], t0: datetime, konec: datetime,
    preferovane: Optional[Tuple[str, ...]],
) -> Optional[Tuple[str, List[Tuple[datetime, float]], float]]:
    """Jeden senzor pro okno (⛔ nemíchat dva).

    DK2: preferovaný zdroj, pokud v okně nějaká data má; jinak zdroj s
    nejlepším pokrytím. ⭐ O73 b (V2c-OPRAVY, stejně jako O53 u jídel):
    preferovaný má data, ale okno nepokryje (< 80 %) ⇒ vezme se jiný senzor
    CELÝ, pokud SÁM pokryje ≥ 80 % (nejlepší pokrytí); jinak zůstane
    preferovaný (a korekce pak na pokrytí vypadne). Body se ⛔ nemíchají.
    Vrací (zdroj, body od t0−15 min do konce, pokrytí)."""
    od = t0 - timedelta(minutes=BASELINE_HALF_MIN)
    kandidati = []
    for zdroj, rada in rady.items():
        body = rada.mezi(od, konec)
        if not body:
            continue
        kandidati.append((zdroj, body, _pokryti(body, t0, konec)))
    if not kandidati:
        return None
    if preferovane:
        pref = [k for k in kandidati if k[0] in preferovane]
        if pref:
            nejlepsi_pref = max(pref, key=lambda k: (k[2], k[0]))
            if nejlepsi_pref[2] >= CGM_COVERAGE_MIN:
                return nejlepsi_pref
            druhe = [k for k in kandidati
                     if k[0] not in preferovane and k[2] >= CGM_COVERAGE_MIN]
            if druhe:
                return max(druhe, key=lambda k: (k[2], k[0]))
            return nejlepsi_pref
    return max(kandidati, key=lambda k: (k[2], k[0]))


async def _je_pizza(db: AsyncSession, user_id: int, meal_id: Optional[int],
                    cache: Dict[int, bool]) -> bool:
    """PRUBEH bod 3: jídlo s detekovaným NEBO ručně deklarovaným pizza efektem
    (výsledná hodnota ``detect_delayed_absorption`` — sladění měření + deklarace).

    FAIL-SAFE: když detekce selže, bere se jídlo jako pizza (⇒ přísnější 5 h,
    korekce spíš vypadne, než aby do ISF vstoupil pokles smíchaný s jídlem).
    ⭐ V2c-REVIZE L4: detekce běží v SAVEPOINTu (``begin_nested``) — bez něj
    by chyba SQL nechala transakci PostgreSQL „aborted" a spadl by celý
    přepočet uživatele (upsert do ``isf_korekce``)."""
    if not meal_id:
        return False
    if meal_id in cache:
        return cache[meal_id]
    try:
        from services.meal_protocol_service import detect_delayed_absorption

        async with db.begin_nested():
            vysledek = bool(
                (await detect_delayed_absorption(db, user_id, meal_id)).get("detected"))
    except Exception as exc:  # noqa: BLE001
        logger.warning("isf.pizza_detect_failed", user_id=user_id, meal_id=meal_id,
                       error=str(exc)[:200])
        vysledek = True
    cache[meal_id] = vysledek
    return vysledek


async def _vyhodnot_korekci(
    db: AsyncSession,
    user_id: int,
    dose: InsulinDose,
    *,
    tz: ZoneInfo,
    jidla: List[Tuple[datetime, Optional[int]]],
    zachrany: List[datetime],
    rady: Dict[str, _Rada],
    preferovane: Optional[Tuple[str, ...]],
    iob_davky: List[InsulinDose],
    pen_subtypes: Optional[Dict[str, str]],
    pizza_cache: Dict[int, bool],
    iob_params=None,
) -> Optional[dict]:
    """Vrátí hodnoty řádku ``isf_korekce``, nebo ``None`` (korekce není čistá)."""
    from services.iob_service import insulin_acted_in_window

    t0 = dose.timestamp
    konec = t0 + timedelta(hours=CGM_WINDOW_H)

    # K5-1 bod 2 + 3: jídlo < 3 h před (pizza < 5 h) nebo během 3h okna ⇒ ven
    for mt, meal_id in jidla:
        if t0 < mt <= konec:
            return None
        if t0 - timedelta(hours=MEAL_BEFORE_H) < mt <= t0:
            return None
        if (t0 - timedelta(hours=MEAL_BEFORE_PIZZA_H) < mt <= t0
                and await _je_pizza(db, user_id, meal_id, pizza_cache)):
            return None
    # K5-1 bod 3: záchranné sacharidy během okna ⇒ ven
    # ⭐ O70 b: … a stejně jako jídlo i < 3 h PŘED korekcí ⇒ ven
    if any(t0 - timedelta(hours=ZACHRANA_PRED_H) < rt <= konec for rt in zachrany):
        return None

    # K5-1 bod 4: jeden senzor, ≥ 80 % času okna
    vyber = _vyber_zdroj(rady, t0, konec, preferovane)
    if vyber is None:
        return None
    zdroj, body, pokryti = vyber
    if pokryti < CGM_COVERAGE_MIN:
        return None

    start_vals = [v for ts, v in body
                  if abs((ts - t0).total_seconds()) <= BASELINE_HALF_MIN * 60]
    if not start_vals:
        return None
    baseline = sum(start_vals) / len(start_vals)
    if baseline < MIN_BASELINE_CGM:
        return None

    # vzestup > 2 mmol/l v prvních 90 min ⇒ pravděpodobně nezapsané jídlo
    rise = [v for ts, v in body
            if t0 <= ts <= t0 + timedelta(minutes=RISE_WINDOW_MIN)]
    if rise and max(rise) > baseline + RISE_MAX:
        return None

    # K5-1 bod 1: pokles PO 3 h (ne nadir kdekoli ve 4 h)
    end_vals = [v for ts, v in body
                if konec - timedelta(minutes=END_TAIL_MIN) <= ts <= konec]
    if not end_vals:
        return None
    end_cgm = sum(end_vals) / len(end_vals)
    drop = baseline - end_cgm

    # ⭐ O71 c: po minimu v okně vzestup > 2 mmol/l ⇒ nezapsané jídlo ⇒ ven
    # (zrcadlo pojistky „vzestup v prvních 90 min"; konec okna by jinak
    # pokles zmenšil ⇒ ISF menší ⇒ větší dávky = směr k hypu).
    v_okne = [(ts, v) for ts, v in body if t0 <= ts <= konec]
    if v_okne:
        i_min = min(range(len(v_okne)), key=lambda i: v_okne[i][1])
        minimum = v_okne[i_min][1]
        po_minimu = max(v for _, v in v_okne[i_min:])
        if po_minimu - minimum > NAVRAT_OD_MINIMA_MAX:
            return None
    if drop < MIN_CGM_DROP or drop > MAX_CGM_DROP:
        return None

    # K5-1 bod 1 + K2-5: jmenovatel = inzulin, který za 3 h opravdu zapůsobil
    # ⭐ B7: parametry uživatele platné v čase korekce (A6); None = před B7.
    zapusobilo = insulin_acted_in_window(iob_davky, t0, konec, pen_subtypes=pen_subtypes,
                                         iob_params=iob_params)
    if zapusobilo <= 0.0:
        return None
    isf = drop / zapusobilo
    if isf < MIN_ISF or isf > MAX_ISF:
        return None

    return {
        "user_id": user_id,
        "insulin_dose_id": dose.id,
        "dose_timestamp": t0,
        "time_block": blok_dne(t0, tz),
        "isf_value": round(isf, 3),
        "cgm_drop": round(drop, 3),
        "insulin_acted": round(zapusobilo, 3),
        "dose_amount": dose.amount,
        "baseline_cgm": round(baseline, 2),
        "end_cgm": round(end_cgm, 2),
        "cgm_coverage": round(pokryti, 3),
        "cgm_source": zdroj,
    }


async def _preferovane_zdroje(db: AsyncSession, user_id: int) -> Optional[Tuple[str, ...]]:
    """DK2: hodnoty ``glucose_readings.source`` prioritního senzoru (nebo None).

    ⭐ V2c-REVIZE L4: čtení v SAVEPOINTu — chyba SQL nesmí nechat transakci
    „aborted" (jinak spadne celý přepočet); při chybě bez priority."""
    try:
        from models.user_profile import UserProfile
        from services import cgm_source_priority

        async with db.begin_nested():
            prefs = (await db.execute(
                select(UserProfile.data_source_preferences)
                .where(UserProfile.user_id == user_id)
            )).scalar_one_or_none()
        return cgm_source_priority.preferred_source_values(
            cgm_source_priority.parse_preference(prefs))
    except Exception as exc:  # noqa: BLE001
        logger.warning("isf.cgm_preference_failed", user_id=user_id, error=str(exc)[:200])
        return None


async def calculate_isf_from_corrections(
    db: AsyncSession,
    user_id: int,
    from_time: Optional[datetime] = None,
    to_time: Optional[datetime] = None,
) -> int:
    """Přepočet čistých korekcí (K5-1) + denní snímek po blocích.

    1. korekce v [from_time, to_time] vyhodnotí podle K5-1 a čisté upsertuje do
       ``isf_korekce`` (klíč ``insulin_dose_id``); řádky z téhož okna, které už
       neprojdou (smazaná dávka, přibylo jídlo, …), smaže;
    2. zapíše snímek dne (místní datum) do ``isf_estimates``: po blocích MEDIÁN
       a počet RŮZNÝCH korekcí za 90 dní (z :func:`odhad_isf`).

    Vrací počet uložených bloků snímku (jako dřív — volající to jen logují).
    """
    from services.cgm_ingest_guard import stats_exclusion_clause
    from services.dose_enrichment import load_pen_subtypes
    from utils.time_utils import resolve_user_timezone

    now = datetime.now(timezone.utc)
    if from_time is None:
        from_time = now - timedelta(days=PREPOCET_OKNO_DNI)
    if to_time is None:
        to_time = now - timedelta(hours=CGM_WINDOW_H)
    tz = await resolve_user_timezone(db, user_id)
    # ⭐ B7: parametry aktivního inzulinu uživatele (jmenovatel ISF) a okno
    # dávek před korekcí = aspoň jeho nejdelší DIA (u migrovaných 300 min <
    # 6 h ⇒ okno beze změny).
    from services.iob_parametry import efektivni_iob_parametry
    iob_par = await efektivni_iob_parametry(db, user_id)
    lookback = max(timedelta(hours=IOB_LOOKBACK_H), timedelta(minutes=iob_par.max_dia()))

    # Kandidáti: rychlé dávky 0,5–20 U, ⛔ bez prostřiku (A4 / DK3)
    doses = (await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.insulin_type == "rapid",
            InsulinDose.timestamp >= from_time,
            InsulinDose.timestamp <= to_time,
            InsulinDose.amount >= MIN_DOSE,
            InsulinDose.amount <= MAX_DOSE,
        ).order_by(InsulinDose.timestamp.asc())
    )).scalars().all()

    # Všechny dávky, které mohou v oknech působit (IOB) — ⛔ bez prostřiku
    iob_davky = list((await db.execute(
        select(InsulinDose).where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.timestamp >= from_time - lookback,
            InsulinDose.timestamp <= to_time + timedelta(hours=CGM_WINDOW_H),
        ).order_by(InsulinDose.timestamp.asc())
    )).scalars().all())

    jidla = [(r[0], r[1]) for r in (await db.execute(
        select(MealEvent.timestamp, MealEvent.meal_id).where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= from_time - timedelta(hours=MEAL_BEFORE_PIZZA_H),
            MealEvent.timestamp <= to_time + timedelta(hours=CGM_WINDOW_H),
        )
    )).fetchall()]

    zachrany = [r[0] for r in (await db.execute(
        select(RescueEvent.timestamp).where(
            RescueEvent.user_id == user_id,
            RescueEvent.is_deleted == False,  # noqa: E712
            RescueEvent.timestamp >= from_time - timedelta(hours=ZACHRANA_PRED_H),
            RescueEvent.timestamp <= to_time + timedelta(hours=CGM_WINDOW_H),
        )
    )).fetchall()]

    # CGM: jen 3 sloupce (Libre ~1 bod/min × 97 dní), bez kalibrací, ručních
    # glukometrů, smazaných a kvalitou vyloučených hodnot
    rady: Dict[str, _Rada] = {}
    for ts, value, source in (await db.execute(
        select(GlucoseReading.timestamp, GlucoseReading.value, GlucoseReading.source)
        .where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.is_deleted == False,  # noqa: E712
            GlucoseReading.is_calibration == False,  # noqa: E712
            GlucoseReading.source.notin_(tuple(_NE_CGM_ZDROJE)),
            stats_exclusion_clause(GlucoseReading.quality_flag),
            GlucoseReading.timestamp >= from_time - timedelta(minutes=BASELINE_HALF_MIN),
            GlucoseReading.timestamp <= to_time + timedelta(hours=CGM_WINDOW_H),
        )
        .order_by(GlucoseReading.timestamp.asc())
    )).fetchall():
        rada = rady.setdefault(source, _Rada([], []))
        rada.casy.append(ts)
        rada.hodnoty.append(value)

    preferovane = await _preferovane_zdroje(db, user_id)
    pen_subtypes = await load_pen_subtypes(db, user_id)
    pizza_cache: Dict[int, bool] = {}

    ciste: List[dict] = []
    for dose in doses:
        radek = await _vyhodnot_korekci(
            db, user_id, dose, tz=tz, jidla=jidla, zachrany=zachrany, rady=rady,
            preferovane=preferovane, iob_davky=iob_davky,
            pen_subtypes=pen_subtypes, pizza_cache=pizza_cache, iob_params=iob_par,
        )
        if radek is not None:
            ciste.append(radek)

    # 1) isf_korekce: upsert čistých (každá dávka jednou) …
    for radek in ciste:
        stmt = pg_insert(ISFKorekce).values(**radek)
        stmt = stmt.on_conflict_do_update(
            index_elements=["insulin_dose_id"],
            set_={k: stmt.excluded[k] for k in radek if k != "insulin_dose_id"}
            | {"calculated_at": func.now()},
        )
        await db.execute(stmt)
    # … a negativní idempotence v přepočítaném okně (L-02 styl): korekce, která
    # pravidly už neprojde, z odhadu zmizí. Mimo okno se nic nemaže.
    ciste_ids = [r["insulin_dose_id"] for r in ciste]
    smaz = delete(ISFKorekce).where(
        ISFKorekce.user_id == user_id,
        ISFKorekce.dose_timestamp >= from_time,
        ISFKorekce.dose_timestamp <= to_time,
    )
    if ciste_ids:
        smaz = smaz.where(ISFKorekce.insulin_dose_id.notin_(ciste_ids))
    await db.execute(smaz)
    await db.flush()

    # 2) denní snímek (místní datum) po blocích: medián + počet RŮZNÝCH korekcí
    odhad = await odhad_isf(db, user_id, k_okamziku=now)
    today = now.astimezone(tz).date()
    saved = 0
    saved_blocks: set = set()
    for block in BLOKY:
        uroven = odhad.bloky[block]
        if uroven.pocet_korekci == 0:
            continue
        vzorky = [v for v in odhad.korekce if v.blok == block]
        avg_dose = sum(v.davka_u for v in vzorky) / len(vzorky)
        avg_drop = sum(v.pokles for v in vzorky) / len(vzorky)

        # C2 (AUDIT-CODEX-2 2026-07): idempotentní upsert (klíč user+date+block).
        _isf_stmt = pg_insert(ISFEstimate).values(
            user_id=user_id, date=today, time_block=block,
            isf_value=uroven.isf,
            confidence_score=_get_confidence(uroven.pocet_korekci),
            sample_count=uroven.pocet_korekci,
            avg_cgm_drop=round(avg_drop, 2),
            avg_dose=round(avg_dose, 1),
        )
        _isf_stmt = _isf_stmt.on_conflict_do_update(
            index_elements=["user_id", "date", "time_block"],
            set_={
                "isf_value": _isf_stmt.excluded.isf_value,
                "confidence_score": _isf_stmt.excluded.confidence_score,
                "sample_count": _isf_stmt.excluded.sample_count,
                "avg_cgm_drop": _isf_stmt.excluded.avg_cgm_drop,
                "avg_dose": _isf_stmt.excluded.avg_dose,
                "calculated_at": func.now(),
            },
        )
        await db.execute(_isf_stmt)
        saved += 1
        saved_blocks.add(block)
        logger.info("isf.block.saved", block=block, isf=uroven.isf,
                    samples=uroven.pocet_korekci,
                    confidence=_get_confidence(uroven.pocet_korekci))

    # L-02 (AUDIT-CODEX 2026-07): NEGATIVNÍ idempotence dnešního snímku — blok
    # bez korekcí nesmí nechat žít dnešní řádek z dřívějšího běhu. Historické
    # snímky (dřívější `date`) zůstávají. Tenant-scoped.
    stale_blocks = [b for b in TIME_BLOCKS if b not in saved_blocks]
    if stale_blocks:
        await db.execute(
            delete(ISFEstimate).where(
                ISFEstimate.user_id == user_id,
                ISFEstimate.date == today,
                ISFEstimate.time_block.in_(stale_blocks),
            )
        )

    await db.commit()
    logger.info("isf.calc.done", user_id=user_id, blocks_saved=saved,
                corrections=len(ciste), den_korekci=odhad.den.pocet_korekci)
    return saved
