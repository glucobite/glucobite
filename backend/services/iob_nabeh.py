"""⭐ B30.2 fáze 1 (medicínský audit 2026-10, O6 kola 32–33; 2. 10. 2026):
doba náběhu (vrchol účinku) rychlého inzulinu z VLASTNÍCH dat uživatele —
NANEČISTO.

═══ CO SE DĚJE ═══
1. **Čisté korekce přesně podle dotazu 2b** (NOC-OTAZKY B29,
   ``docs/audit-medicinsky-2026-10/sql/dotaz2b_krivka_korekci_volnejsi.sql``):
   rychlá dávka bez prostřiku, NEpřiřazená k jídlu, 0,5–20 U; 3 h před bez
   jídla, 4 h před bez jiné rychlé dávky, 3 h před bez záchrany; start
   (průměr CGM −15…0 min) ≥ 7,0; čistý úsek do prvního jídla / jiné dávky /
   záchrany (max. 6 h) — v čase *t* se korekce použije, jen když je do *t*
   čistá. Pokles na 1 U v čase *t* = (start − průměr CGM *t*±10 min) ÷ U.
2. **Jeden senzor na korekci** (⚠️ ZNÁMÉ OMEZENÍ: B24.0 ještě není hotové):
   prioritní senzor uživatele, má-li bod ve startovním okně; jinak senzor
   s nejvíc body v okně korekce. Body dvou senzorů se ⛔ nemíchají.
   (Dotaz 2b senzory nerozlišuje — jinak beze změny.)
3. **Fit** (NOC-OTAZKY B30): medián poklesu v 30/60/90/120/150 min jako podíl
   mediánu ve 150 min („% maxima") × model (1 − IOB) oref0 normalizovaný na
   150 min; DIA pevně podle uživatele (B7); nejmenší čtverce na mřížce 5 min.
4. **Bootstrap po dnech** 1000× ⇒ 95% interval odhadu.
5. **„Co by se navrhlo"** podle runbooku (meze oref0, krok ≤ 10 min, jen když
   interval nepokrývá dnešní hodnotu) — ⛔ jen se ULOŽÍ a UKÁŽE (🔬).

⛔ NIC SE NEAPLIKUJE: modul nic nezapisuje, ``user_iob_settings`` ani výpočet
IOB / dávky se nemění (pravidlo 0.1 a 0.7). Chybějící údaj = ``None`` +
důvod (DK11), nikdy 0.

Čisté funkce (bez DB) — DB vrstva je v ``scripts/prepocet_nabehu_inzulinu.py``.
"""
from __future__ import annotations

import random
import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from services.iob_parametry import PEAK_KROK, PEAK_REZERVA_OD_POLOVINY_DIA, meze_peak
from services.iob_service import _iob_fraction_biexp

VERZE_VYPOCTU = "b30.2-f1-v1"

# ── kritéria čisté korekce = dotaz 2b (NOC-OTAZKY B29) ─────────────────────────
MIN_START_MMOL = 7.0
DAVKA_MIN_U = 0.5
DAVKA_MAX_U = 20.0
JIDLO_PRED = timedelta(hours=3)
DAVKA_PRED = timedelta(hours=4)
ZACHRANA_PRED = timedelta(hours=3)
CISTY_MAX_MIN = 360
START_OKNO = timedelta(minutes=15)
OKNO_BODU = timedelta(minutes=10)  # průměr CGM v t ± 10 min
#: Názvy rychlého inzulinu v ``insulin_doses.insulin_type`` — opsané z dotazu 2b.
RYCHLE_TYPY_2B = frozenset({
    "rapid", "novorapid", "humalog", "apidra", "fiasp", "lispro", "aspart", "lyumjev",
})

# ── fit (NOC-OTAZKY B30) ───────────────────────────────────────────────────────
CASY_FITU: Tuple[int, ...] = (30, 60, 90, 120, 150)
CAS_NORMY = 150
FIT_MIN_PEAK = 25          # mřížka fitu je ŠIRŠÍ než meze oref0 (ukáže i „mimo")
FIT_MAX_PEAK = 150
BOOTSTRAP_ITERACI = 1000
BOOTSTRAP_SEED = 20261002  # deterministické (stejná data ⇒ stejný interval)
BOOTSTRAP_MIN_PLATNYCH = 0.5  # < 50 % použitelných opakování ⇒ „nevím"

# ── minimum dat a pravidla návrhu (runbook B30.2) ─────────────────────────────
MIN_KOREKCI = 15
MIN_DNI = 10
KROK_NAVRHU_MAX_MIN = 10   # nejvýš o 10 min (za 4 týdny — fáze 2)
# ⭐ R6 (OPR-2, NOC-B30.2-01, 3. 10. 2026): `migrace` = hodnoty, které měl
# uživatel PŘED B7 (migrace 0101 je jen zkopírovala) ⇒ jeho dnešní volba, ⛔ ne
# výchozí šablona ⇒ návrh se mu nesmí nabízet jako „automatická úprava".
RUCNI_ZDROJE = frozenset({"uzivatel", "spravce", "migrace"})

STAV_MALO_DAT = "malo_dat"
STAV_NEVIM = "nevim"
STAV_BEZE_ZMENY = "beze_zmeny"
STAV_NAVRH = "navrh"


# ═════════════════════════════════════════════════════════════════════════════
# Vstupy (odpojené od ORM)
# ═════════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class Davka:
    id: int
    ts: datetime
    amount: float
    subtyp: str
    meal_event_id: Optional[int] = None


@dataclass(frozen=True)
class BodCgm:
    ts: datetime
    value: float
    senzor: str


@dataclass(frozen=True)
class Kandidat:
    """Korekce, která prošla kritérii 2b BEZ CGM (CGM se posoudí zvlášť)."""

    davka: Davka
    cisty_min: float


@dataclass(frozen=True)
class Korekce:
    """Čistá korekce s poklesem na 1 U v časech :data:`CASY_FITU`."""

    davka_id: int
    ts: datetime
    den: date
    subtyp: str
    amount: float
    start: float
    senzor: str
    cisty_min: float
    poklesy: Dict[int, Optional[float]] = field(default_factory=dict)


# ═════════════════════════════════════════════════════════════════════════════
# 1) Čisté korekce (dotaz 2b)
# ═════════════════════════════════════════════════════════════════════════════

def je_rychla_2b(insulin_type: Optional[str]) -> bool:
    return bool(insulin_type) and insulin_type.lower() in RYCHLE_TYPY_2B


def kandidati_korekci(
    davky: Sequence[Davka],
    jidla: Sequence[datetime],
    zachrany: Sequence[datetime],
    od: Optional[datetime] = None,
) -> Tuple[List[Kandidat], Dict[str, int]]:
    """Korekce podle 2b (část bez CGM); ``od`` = korekce jen od tohoto
    okamžiku (starší dávky slouží jen jako „jiná dávka před"). ``davky`` = VŠECHNY rychlé dávky bez
    prostřiku a smazaných (i ty k jídlu — počítají se jako „jiná dávka").

    Vrací ``(kandidati, pocty)``; ``pocty`` = proč korekce vypadly (jako část
    A dotazu 2b — jedna korekce může mít víc důvodů)."""
    pocty = {"kandidatu": 0, "jidlo_3h_pred": 0, "jina_davka_4h_pred": 0,
             "zachrana_3h_pred": 0}
    vysledek: List[Kandidat] = []
    for d in davky:
        if d.meal_event_id is not None or not (DAVKA_MIN_U <= d.amount <= DAVKA_MAX_U):
            continue
        if od is not None and d.ts < od:
            continue
        pocty["kandidatu"] += 1
        jidlo_pred = any(d.ts - JIDLO_PRED <= j <= d.ts for j in jidla)
        davka_pred = any(
            d2.id != d.id and d.ts - DAVKA_PRED <= d2.ts <= d.ts for d2 in davky
        )
        zachrana_pred = any(d.ts - ZACHRANA_PRED <= z <= d.ts for z in zachrany)
        pocty["jidlo_3h_pred"] += int(jidlo_pred)
        pocty["jina_davka_4h_pred"] += int(davka_pred)
        pocty["zachrana_3h_pred"] += int(zachrana_pred)
        if jidlo_pred or davka_pred or zachrana_pred:
            continue
        konec = d.ts + timedelta(minutes=CISTY_MAX_MIN)
        dalsi = [j for j in jidla if d.ts < j <= konec]
        dalsi += [d2.ts for d2 in davky if d2.id != d.id and d.ts < d2.ts <= konec]
        dalsi += [z for z in zachrany if d.ts < z <= konec]
        cisty = min(
            [float(CISTY_MAX_MIN)] + [(t - d.ts).total_seconds() / 60 for t in dalsi]
        )
        vysledek.append(Kandidat(davka=d, cisty_min=cisty))
    return vysledek, pocty


def okno_cgm(kandidat: Kandidat) -> Tuple[datetime, datetime]:
    """Časové okno CGM, které korekce potřebuje (pro načítání z DB)."""
    ts = kandidat.davka.ts
    return ts - START_OKNO, ts + timedelta(minutes=max(CASY_FITU)) + OKNO_BODU


def vyber_senzor(
    body: Sequence[BodCgm], ts: datetime, prioritni: Optional[str],
) -> Optional[str]:
    """JEDEN senzor pro korekci (⚠️ náhrada za B24.0, které ještě není):
    prioritní, má-li bod ve startovním okně; jinak senzor s bodem ve
    startovním okně a s nejvíc body v celém okně (shoda ⇒ podle ID)."""
    od, do = ts - START_OKNO, ts + timedelta(minutes=max(CASY_FITU)) + OKNO_BODU
    pocet: Dict[str, int] = {}
    se_startem: set = set()
    for b in body:
        if od <= b.ts <= do:
            pocet[b.senzor] = pocet.get(b.senzor, 0) + 1
            if b.ts <= ts:
                se_startem.add(b.senzor)
    if not se_startem:
        return None
    if prioritni is not None and prioritni in se_startem:
        return prioritni
    return max(se_startem, key=lambda s: (pocet[s], s))


def _prumer(body: Iterable[BodCgm], od: datetime, do: datetime) -> Optional[float]:
    hodnoty = [b.value for b in body if od <= b.ts <= do]
    return sum(hodnoty) / len(hodnoty) if hodnoty else None


def vyhodnot_korekci(
    kandidat: Kandidat, body: Sequence[BodCgm], prioritni: Optional[str],
) -> Tuple[Optional[Korekce], Optional[str]]:
    """CGM část 2b. Vrací ``(Korekce, None)`` nebo ``(None, důvod)``:
    ``bez_cgm_pred`` | ``start_pod_limitem``."""
    d = kandidat.davka
    senzor = vyber_senzor(body, d.ts, prioritni)
    if senzor is None:
        return None, "bez_cgm_pred"
    moje = [b for b in body if b.senzor == senzor]
    start = _prumer(moje, d.ts - START_OKNO, d.ts)
    if start is None:
        return None, "bez_cgm_pred"
    if start < MIN_START_MMOL:
        return None, "start_pod_limitem"
    poklesy: Dict[int, Optional[float]] = {}
    for t in CASY_FITU:
        if kandidat.cisty_min < t:
            poklesy[t] = None  # úsek už není čistý ⇒ v čase t se nepoužije
            continue
        stred = d.ts + timedelta(minutes=t)
        g = _prumer(moje, stred - OKNO_BODU, stred + OKNO_BODU)
        poklesy[t] = None if g is None else (start - g) / d.amount
    return Korekce(
        davka_id=d.id, ts=d.ts, den=d.ts.date(), subtyp=d.subtyp,
        amount=d.amount, start=start, senzor=senzor,
        cisty_min=kandidat.cisty_min, poklesy=poklesy,
    ), None


def ciste_korekce(
    davky: Sequence[Davka],
    jidla: Sequence[datetime],
    zachrany: Sequence[datetime],
    body: Sequence[BodCgm],
    prioritni: Optional[str] = None,
) -> Tuple[List[Korekce], Dict[str, int]]:
    """Celý výběr 2b najednou (testy, malá data). Vrací korekce a počty
    vyřazených (jako část A dotazu 2b)."""
    kandidati, pocty = kandidati_korekci(davky, jidla, zachrany)
    pocty.update({"bez_cgm_pred": 0, "start_pod_limitem": 0})
    vysledek: List[Korekce] = []
    for k in kandidati:
        kor, duvod = vyhodnot_korekci(k, body, prioritni)
        if kor is None:
            pocty[duvod] = pocty.get(duvod, 0) + 1
        else:
            vysledek.append(kor)
    pocty["pouzitelnych"] = len(vysledek)
    return vysledek, pocty


def podle_subtypu(korekce: Iterable[Korekce]) -> Dict[str, List[Korekce]]:
    """Runbook: „zvlášť pro každý rychlý inzulin"."""
    out: Dict[str, List[Korekce]] = {}
    for k in korekce:
        out.setdefault(k.subtyp, []).append(k)
    return out


# ═════════════════════════════════════════════════════════════════════════════
# 2) Křivka a fit
# ═════════════════════════════════════════════════════════════════════════════

def mediany(korekce: Sequence[Korekce]) -> Dict[int, Tuple[Optional[float], int]]:
    """``{t: (medián poklesu na 1 U | None, počet korekcí)}`` — v čase *t*
    jen korekce, které mají v *t* hodnotu (2b, část B)."""
    out: Dict[int, Tuple[Optional[float], int]] = {}
    for t in CASY_FITU:
        hodnoty = [k.poklesy.get(t) for k in korekce]
        hodnoty = [h for h in hodnoty if h is not None]
        out[t] = (statistics.median(hodnoty) if hodnoty else None, len(hodnoty))
    return out


def podily_maxima(med: Dict[int, Tuple[Optional[float], int]]) -> Optional[Dict[int, float]]:
    """Medián v *t* ÷ medián ve 150 min. ``None`` = nejde (chybí čas nebo
    ve 150 min není pokles)."""
    norma = med.get(CAS_NORMY, (None, 0))[0]
    if norma is None or norma <= 0:
        return None
    if any(med[t][0] is None for t in CASY_FITU):
        return None
    return {t: med[t][0] / norma for t in CASY_FITU}


def model_podil(t: float, dia: int, peak: int) -> float:
    """(1 − IOB(t)) ÷ (1 − IOB(150)) — STEJNÁ funkce jako výpočet IOB
    (``iob_service._iob_fraction_biexp``), jen se čte."""
    jmenovatel = 1.0 - _iob_fraction_biexp(CAS_NORMY, dia, peak)
    return (1.0 - _iob_fraction_biexp(t, dia, peak)) / jmenovatel


def mrizka_peaku(dia: int) -> List[int]:
    """5min mřížka fitu; vrchol ≤ DIA/2 − 5 (A5, jinak vzorec dělí nulou)."""
    horni = min(FIT_MAX_PEAK, dia // 2 - PEAK_REZERVA_OD_POLOVINY_DIA)
    horni -= horni % PEAK_KROK
    return list(range(FIT_MIN_PEAK, horni + 1, PEAK_KROK))


def _krivky_modelu(dia: int) -> Dict[int, Dict[int, float]]:
    return {p: {t: model_podil(t, dia, p) for t in CASY_FITU} for p in mrizka_peaku(dia)}


def fit_peak(
    podily: Dict[int, float], dia: int, *,
    krivky: Optional[Dict[int, Dict[int, float]]] = None,
    preferovany: Optional[int] = None,
) -> Tuple[int, float]:
    """Nejmenší čtverce na mřížce. Shoda ⇒ blíž ``preferovany`` (dnešní)."""
    krivky = krivky if krivky is not None else _krivky_modelu(dia)
    nejlepsi: Optional[Tuple[float, int, int]] = None
    for p, m in krivky.items():
        sse = sum((podily[t] - m[t]) ** 2 for t in CASY_FITU)
        klic = (round(sse, 12), abs(p - (preferovany or p)), p)
        if nejlepsi is None or klic < nejlepsi:
            nejlepsi = klic
    assert nejlepsi is not None
    return nejlepsi[2], nejlepsi[0]


def _percentil_rank(serazene: List[int], q: float, *, nahoru: bool) -> int:
    import math

    i = q * (len(serazene) - 1)
    return serazene[math.ceil(i) if nahoru else math.floor(i)]


def bootstrap_po_dnech(
    korekce: Sequence[Korekce], dia: int, *,
    iteraci: int = BOOTSTRAP_ITERACI, seed: int = BOOTSTRAP_SEED,
    krivky: Optional[Dict[int, Dict[int, float]]] = None,
    preferovany: Optional[int] = None,
) -> Tuple[Optional[int], Optional[int], int]:
    """Bootstrap po DNECH (dny se losují s opakováním, berou se všechny
    korekce dne). Vrací ``(od, do, platnych)`` 95% intervalu; opakování, kde
    fit nejde (chybí čas / bez poklesu), se nepočítá."""
    krivky = krivky if krivky is not None else _krivky_modelu(dia)
    po_dnech: Dict[date, List[Korekce]] = {}
    for k in korekce:
        po_dnech.setdefault(k.den, []).append(k)
    dny = sorted(po_dnech)
    if not dny:
        return None, None, 0
    rng = random.Random(seed)
    fity: List[int] = []
    for _ in range(iteraci):
        vzorek: List[Korekce] = []
        for _d in range(len(dny)):
            vzorek.extend(po_dnech[dny[rng.randrange(len(dny))]])
        podily = podily_maxima(mediany(vzorek))
        if podily is None:
            continue
        fity.append(fit_peak(podily, dia, krivky=krivky, preferovany=preferovany)[0])
    if len(fity) < BOOTSTRAP_MIN_PLATNYCH * iteraci:
        return None, None, len(fity)
    fity.sort()
    return (_percentil_rank(fity, 0.025, nahoru=False),
            _percentil_rank(fity, 0.975, nahoru=True), len(fity))


# ═════════════════════════════════════════════════════════════════════════════
# 3) Odhad pro jeden subtyp + „co by se navrhlo" (nic se neaplikuje)
# ═════════════════════════════════════════════════════════════════════════════

@dataclass
class OdhadNabehu:
    subtyp: str
    stav: str
    duvod: Optional[str]
    dia_min: int
    peak_aktualni_min: int
    zdroj_nastaveni: Optional[str]
    n_korekci: int
    n_dni: int
    nabeh_fit_min: Optional[int] = None
    interval_od_min: Optional[int] = None
    interval_do_min: Optional[int] = None
    navrh_min: Optional[int] = None
    na_hrane_mrizky: Optional[bool] = None
    sse: Optional[float] = None
    bootstrap_platnych: Optional[int] = None
    krivka: Dict[str, dict] = field(default_factory=dict)
    detail: dict = field(default_factory=dict)
    verze_vypoctu: str = VERZE_VYPOCTU

    def to_dict(self) -> dict:
        return {
            "insulin_subtype": self.subtyp, "stav": self.stav, "duvod": self.duvod,
            "dia_min": self.dia_min, "peak_aktualni_min": self.peak_aktualni_min,
            "zdroj_nastaveni": self.zdroj_nastaveni,
            "n_korekci": self.n_korekci, "n_dni": self.n_dni,
            "nabeh_fit_min": self.nabeh_fit_min,
            "interval_od_min": self.interval_od_min,
            "interval_do_min": self.interval_do_min,
            "navrh_min": self.navrh_min, "na_hrane_mrizky": self.na_hrane_mrizky,
            "sse": self.sse, "bootstrap_platnych": self.bootstrap_platnych,
            "krivka": self.krivka, "detail": self.detail,
            "verze_vypoctu": self.verze_vypoctu,
        }


def _krivka_json(med, podily, dia, peak_fit, peak_dnes) -> Dict[str, dict]:
    out: Dict[str, dict] = {}
    for t in CASY_FITU:
        m, n = med[t]
        out[str(t)] = {
            "median_pokles_na_u": None if m is None else round(m, 3),
            "korekci": n,
            "podil_dat": None if podily is None else round(podily[t], 3),
            "podil_model_fit": (None if peak_fit is None
                                else round(model_podil(t, dia, peak_fit), 3)),
            "podil_model_dnes": round(model_podil(t, dia, peak_dnes), 3),
        }
    return out


def navrh_podle_runbooku(
    subtyp: str, dia: int, peak_dnes: int, fit: int,
    interval: Tuple[Optional[int], Optional[int]],
) -> Tuple[Optional[int], str, str]:
    """Co by fáze 2 NABÍDLA (⛔ teď se nic neaplikuje). Vrací
    ``(navrh | None, stav, důvod)``:
    * interval nepokrývá dnešní hodnotu (jistě jinde), jinak beze změny;
    * cíl = fit v mezích oref0 (rapid 50–120, ultra-rapid 35–100) a A5;
    * krok nejvýš :data:`KROK_NAVRHU_MAX_MIN` min od dnešní hodnoty."""
    od, do = interval
    if od is None or do is None:
        return None, STAV_NEVIM, "bez_intervalu"
    if od <= peak_dnes <= do:
        return None, STAV_BEZE_ZMENY, "interval_pokryva_dnesni"
    lo, hi = meze_peak(subtyp)
    a5 = dia // 2 - PEAK_REZERVA_OD_POLOVINY_DIA
    hi = min(hi, a5 - a5 % PEAK_KROK)
    cil = max(lo, min(hi, fit))
    if cil == peak_dnes:
        return None, STAV_BEZE_ZMENY, "mez_oref0"
    krok = min(KROK_NAVRHU_MAX_MIN, abs(cil - peak_dnes))
    navrh = peak_dnes + (krok if cil > peak_dnes else -krok)
    return navrh, STAV_NAVRH, ("rychlejsi_nabeh" if navrh < peak_dnes else "pomalejsi_nabeh")


def odhad_nabehu(
    korekce: Sequence[Korekce], *,
    subtyp: str, dia: int, peak_dnes: int,
    zdroj_nastaveni: Optional[str] = None,
    iteraci: int = BOOTSTRAP_ITERACI, seed: int = BOOTSTRAP_SEED,
) -> OdhadNabehu:
    """Odhad náběhu pro JEDEN subtyp. ⛔ Čistá funkce — nic nezapisuje."""
    med = mediany(korekce)
    s_normou = [k for k in korekce if k.poklesy.get(CAS_NORMY) is not None]
    n = len(s_normou)
    n_dni = len({k.den for k in s_normou})
    senzory: Dict[str, int] = {}
    for k in korekce:
        senzory[k.senzor] = senzory.get(k.senzor, 0) + 1
    detail = {
        "senzory": senzory,
        "rucni_nastaveni": (zdroj_nastaveni in RUCNI_ZDROJE),
        "min_korekci": MIN_KOREKCI, "min_dni": MIN_DNI,
        "bootstrap_iteraci": iteraci, "seed": seed,
        "mrizka": [FIT_MIN_PEAK, mrizka_peaku(dia)[-1] if mrizka_peaku(dia) else None,
                   PEAK_KROK],
        "korekci_celkem": len(korekce),
    }
    zaklad = dict(subtyp=subtyp, dia_min=dia, peak_aktualni_min=peak_dnes,
                  zdroj_nastaveni=zdroj_nastaveni, n_korekci=n, n_dni=n_dni,
                  detail=detail)
    if n < MIN_KOREKCI or n_dni < MIN_DNI:
        return OdhadNabehu(stav=STAV_MALO_DAT, duvod="malo_korekci" if n < MIN_KOREKCI
                           else "malo_dni",
                           krivka=_krivka_json(med, None, dia, None, peak_dnes), **zaklad)
    podily = podily_maxima(med)
    if podily is None:
        duvod = ("bez_poklesu" if (med[CAS_NORMY][0] is not None and med[CAS_NORMY][0] <= 0)
                 else "chybi_cas")
        return OdhadNabehu(stav=STAV_NEVIM, duvod=duvod,
                           krivka=_krivka_json(med, None, dia, None, peak_dnes), **zaklad)
    krivky = _krivky_modelu(dia)
    peak_fit, sse = fit_peak(podily, dia, krivky=krivky, preferovany=peak_dnes)
    mrizka = mrizka_peaku(dia)
    od, do, platnych = bootstrap_po_dnech(
        korekce, dia, iteraci=iteraci, seed=seed, krivky=krivky, preferovany=peak_dnes)
    odhad = OdhadNabehu(
        stav=STAV_NEVIM, duvod=None, nabeh_fit_min=peak_fit,
        interval_od_min=od, interval_do_min=do, sse=round(sse, 6),
        na_hrane_mrizky=peak_fit in (mrizka[0], mrizka[-1]),
        bootstrap_platnych=platnych,
        krivka=_krivka_json(med, podily, dia, peak_fit, peak_dnes), **zaklad,
    )
    if od is None:
        odhad.duvod = "bootstrap_nestabilni"
        return odhad
    navrh, stav, duvod = navrh_podle_runbooku(subtyp, dia, peak_dnes, peak_fit, (od, do))
    odhad.stav, odhad.duvod, odhad.navrh_min = stav, duvod, navrh
    return odhad


# ═════════════════════════════════════════════════════════════════════════════
# 4) Popis pro API (GET /iob/nabeh-nanecisto)
# ═════════════════════════════════════════════════════════════════════════════

def popis_radku(r) -> dict:
    """Řádek ``iob_nabeh_odhady`` (ORM nebo cokoli se stejnými atributy) →
    JSON pro mobil. Chybějící = ``None`` (DK11)."""
    vytvoreno = getattr(r, "created_at", None)
    detail = getattr(r, "detail", None) or {}
    return {
        "insulin_subtype": r.insulin_subtype,
        "stav": r.stav,
        "duvod": r.duvod,
        "dia_min": r.dia_min,
        "peak_aktualni_min": r.peak_aktualni_min,
        "zdroj_nastaveni": r.zdroj_nastaveni,
        "n_korekci": r.n_korekci,
        "n_dni": r.n_dni,
        "nabeh_fit_min": r.nabeh_fit_min,
        "interval_od_min": r.interval_od_min,
        "interval_do_min": r.interval_do_min,
        "navrh_min": r.navrh_min,
        "na_hrane_mrizky": r.na_hrane_mrizky,
        "rucni_nastaveni": bool(detail.get("rucni_nastaveni", False)),
        "min_korekci": detail.get("min_korekci", MIN_KOREKCI),
        "min_dni": detail.get("min_dni", MIN_DNI),
        "spocitano": vytvoreno.isoformat() if vytvoreno is not None else None,
        "verze_vypoctu": r.verze_vypoctu,
    }
