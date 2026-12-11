"""Porovnání DVOU CGM zdrojů, které běžely SOUČASNĚ (D4, 2026-08).

PROČ TENHLE MODUL EXISTUJE
--------------------------
Majitel nosí na těle Libre i Dexcom naráz a chce vědět, **jak moc se ty dva
senzory liší**. Report o tom do teď neuměl říct nic: všechny klinické metriky
(TIR/GMI/CV/AGP) jedou přes ``export_report.CGM_SENSOR_ONLY``, které při souběhu
dvou senzorů ZÁMĚRNĚ nechá v každém okamžiku vyhrát jen jeden zdroj (jinak by se
body počítaly 2× a nafoukly TIR/GMI/CV). Pro porovnání zdrojů je to ale přesně
ta informace, která se tím zahodí.

    ╔══════════════════════════════════════════════════════════════════════╗
    ║  Tenhle modul je JEDINÉ místo v reportu, které vidí OBA zdroje       ║
    ║  naráz. Nikam jinam takový dotaz nepatří.                            ║
    ╚══════════════════════════════════════════════════════════════════════╝

⛔ CO TENHLE MODUL NENÍ
-----------------------
* **Není to validace senzoru proti krvi.** Nemáme referenční laboratorní
  hodnotu, takže se nedá říct, který senzor „má pravdu". Počítáme jen rozdíl
  MEZI DVĚMA senzory. Proto je relativní číslo pojmenované ``rel_diff_pct``
  a NE „MARD" — MARD se z definice počítá proti referenci, ne proti druhému
  senzoru (dva senzory s MARD 9 % proti krvi můžou mít mezi sebou klidně 13 %).
* **Nevstupuje do výpočtu dávky ani do alarmů.** Je to popisná statistika do
  reportu pro lékařku. Arbitráž „která hodnota je ta aktuální" zůstává výhradně
  ve ``services/cgm_source_priority.py``.

PRÁH „ROZPOR" — PŘEBÍRÁ SE, NEVYMÝŠLÍ SE
----------------------------------------
Práh je DOSLOVA ten ze ``services/cgm_source_priority.py`` (viz
:func:`discordance_threshold`)::

    max(DISCREPANCY_FLOOR_MMOL = 1,7 mmol/L, DISCREPANCY_RELATIVE = 15 % z nižší)

Rozdíl 0,5–1,5 mmol/L mezi dvěma CGM je NORMÁLNÍ provoz (každý má MARD ~9 %,
každý jde s jiným zpožděním proti krvi a z jiného místa vpichu). Podlaha
1,7 mmol/L ≈ 2σ kombinované nejistoty dvou takových senzorů — pod tím se rozpor
od šumu odlišit nedá. Kdyby si report zavedl vlastní číslo, měl by projekt dvě
různé definice „rozporu" (živá hláška vs. report) a jedna z nich by lhala.

PÁROVÁNÍ V ČASE — NEJBLIŽŠÍ SOUSED, KOTVA NA ŘIDŠÍM ZDROJI
----------------------------------------------------------
Dva senzory neměří ve stejnou vteřinu (Libre ~1/min, Dexcom ~1/5 min).
Rozhodnutí a **proč**:

1. **Kotva = ŘIDŠÍ zdroj** (typicky Dexcom), partner se hledá v hustším.
   Kdyby se kotvilo na hustším, každý bod řidšího zdroje by se použil ~5× →
   (a) ``n`` by bylo pětkrát nafouklé a statistika falešně „jistá",
   (b) do rozdílu by se systematicky přimíchal pohyb glykémie mezi vzorky,
   který se senzory nemá co dělat.
   Kotva se určuje Z DAT (kdo má v okně míň bodů), ne natvrdo „Dexcom".

2. **Nejbližší soused, ne interpolace.** Interpolace hustšího zdroje na časy
   řidšího by vyrobila hodnotu, kterou senzor NIKDY neukázal, a vyhladila by
   právě ten šum, který měříme. Pro popisnou statistiku rozdílu chceme
   porovnávat jen SKUTEČNĚ NAMĚŘENÉ dvojice.

3. **Okno ±2,5 min** (:data:`PAIR_WINDOW`) = polovina kadence Dexcomu, tzn.
   ke každému bodu řidšího zdroje existuje nejvýš jeden „jeho" interval.
   Při typickém |Δt| do 30 s (Libre 1/min) a běžné rychlosti změny glykémie
   0,1 mmol/L/min přidá časový posun do rozdílu ~0,05 mmol/L, v nejhorším
   případě (Δt = 2,5 min) ~0,25 mmol/L — obojí hluboko pod podlahou 1,7.
   Skutečný medián |Δt| se vrací jako ``median_pair_gap_s``, ať je to
   kontrolovatelné, ne jen tvrzené.

   ⚠️ ZÁMĚRNĚ PŘÍSNĚJŠÍ NEŽ ``cgm_source_priority.DISCREPANCY_PAIR_WINDOW``
   (10 min). Tam jde o ŽIVÉ rozhodnutí, kde je k dispozici jen poslední hodnota
   od každého zdroje a širší okno je nutné zlo. Tady se díváme zpětně na celé
   období, partnerů je dost — a širší okno by vyrobilo falešné „rozpory"
   z pohybu glykémie.

4. **Žádný bod hustšího zdroje se nepoužije dvakrát** (viz ``_used`` v
   :func:`_pair_nearest`). Jinak by dvě sousední kotvy mohly sdílet partnera
   a jeden odchýlený bod by se do statistiky započítal dvakrát.

FILTR KVALITY
-------------
Bere se ``cgm_ingest_guard.stats_exclusion_clause`` — tedy DOSLOVA to samé, co
je uvnitř ``export_report.CGM_SENSOR_ONLY`` (``cgm_quality_clause()`` na nic
jiného nedeleguje) — plus ``is_calibration``/``is_deleted``.

⚠️ NEPOUŽÍVÁ se zdrojový predikát ``CGM_SENSOR_ONLY`` (segmenty / primary).
Ten při souběhu dvou senzorů nechá v každém okamžiku vyhrát JEDEN zdroj, takže
by porovnání nemělo co porovnávat (druhý zdroj by z dotazu úplně vypadl).
Je to jediná výjimka a je tady vědomá: NEklinická, popisná sekce, která
nevstupuje do žádné metriky (TIR/GMI/CV/AGP), takže riziko zdvojení bodů
neexistuje.
"""
from __future__ import annotations

import bisect
import statistics as pystats
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Optional, Sequence

from sqlalchemy import func, select

from models.glucose_reading import GlucoseReading
from services import cgm_ingest_guard as cgm_guard
from services import cgm_source_priority as csp
from utils.logging import get_logger

logger = get_logger(__name__)

# ── Prahy a meze ────────────────────────────────────────────────────────────

#: Maximální časová vzdálenost dvojice. Polovina kadence Dexcomu (5 min) — viz
#: bod 3 v docstringu. NEZVYŠOVAT bez přepočtu artefaktu z pohybu glykémie.
PAIR_WINDOW = timedelta(seconds=150)

#: Minimální počet dvojic, aby mělo smysl cokoli tvrdit. 30 dvojic ≈ 2,5 hodiny
#: souběhu při 5min kadenci; pod tím je SD rozdílu čirý šum.
MIN_PAIRS = 30

#: Minimální překryv obou zdrojů, aby se detailní dotaz vůbec pouštěl. Kratší
#: překryv = uživatel jen na chvíli přepnul senzor, ne „nosím dva naráz".
MIN_OVERLAP = timedelta(hours=6)

#: Strop analyzovaného okna. Shoda senzorů je vlastnost SENZORŮ, ne historie —
#: 30 dní × 288 dvojic/den je řádově víc, než statistika potřebuje, a drží to
#: cenu dotazu i při 90denním reportu konstantní.
MAX_COMPARE_DAYS = 30

#: Hranice hypoglykémie — stejné číslo jako TBR1 v reportu (``v < 3.9``).
HYPO_MMOL = 3.9


def discordance_threshold(lower_value: float) -> float:
    """Práh „tohle už je rozpor" pro dvojici, jejíž NIŽŠÍ hodnota je ``lower_value``.

    Doslova stejné pravidlo jako :func:`cgm_source_priority.detect_discrepancy`
    (viz komentář u ``DISCREPANCY_FLOOR_MMOL``). Jediné místo, kde se v projektu
    definuje — kdyby se změnilo tam, změní se automaticky i tady.
    """
    return max(
        csp.DISCREPANCY_FLOOR_MMOL,
        csp.DISCREPANCY_RELATIVE * float(lower_value),
    )


def sensor_source_values() -> tuple[str, ...]:
    """Všechny hodnoty ``glucose_readings.source``, které patří nějakému CGM.

    Bere se z registru v ``cgm_ingest_guard`` — nový CGM zdroj se do porovnání
    zapojí sám, ``manual``/``mock`` se do něj nikdy nedostanou.
    """
    out: list[str] = []
    for guard in cgm_guard.known_guards():
        out.extend(guard.source_values)
    return tuple(dict.fromkeys(out))


def _aware(ts: Optional[datetime]) -> Optional[datetime]:
    """Naivní razítko ber jako UTC (jinak by porovnání spadlo na TypeError)."""
    if not isinstance(ts, datetime):
        return None
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)


def _label(source_id: str) -> str:
    guard = cgm_guard.get_guard_by_id(source_id)
    return guard.label if guard is not None else source_id


# ═══════════════════════════════════════════════════════════════════════════
#  ČISTÝ VÝPOČET (bez DB — testovatelný na syntetických datech)
# ═══════════════════════════════════════════════════════════════════════════

def _pair_nearest(
    anchors: Sequence[tuple[datetime, float]],
    dense: Sequence[tuple[datetime, float]],
    window: timedelta = PAIR_WINDOW,
) -> list[tuple[datetime, float, float, float]]:
    """Nejbližší soused: ke každé kotvě najdi bod ``dense`` do ``window``.

    Oba seznamy musí být setříděné podle času. Vrací
    ``[(cas_kotvy, hodnota_kotvy, hodnota_partnera, delta_t_s), ...]``.
    Každý bod ``dense`` se použije NEJVÝŠ JEDNOU (viz bod 4 v docstringu modulu).
    """
    if not anchors or not dense:
        return []
    dense_ts = [ts for ts, _ in dense]
    limit = window.total_seconds()
    used: set[int] = set()
    out: list[tuple[datetime, float, float, float]] = []
    for a_ts, a_val in anchors:
        idx = bisect.bisect_left(dense_ts, a_ts)
        best: Optional[tuple[float, int]] = None
        # Kandidáti jsou jen dva sousedi kolem vloženého místa; při obsazeném
        # sousedovi se sáhne o jeden dál (víc není potřeba — hustší zdroj má
        # v okně nanejvýš pár bodů).
        for j in (idx - 2, idx - 1, idx, idx + 1):
            if j < 0 or j >= len(dense_ts) or j in used:
                continue
            gap = abs((dense_ts[j] - a_ts).total_seconds())
            if best is None or gap < best[0]:
                best = (gap, j)
        if best is not None and best[0] <= limit:
            used.add(best[1])
            out.append((a_ts, a_val, dense[best[1]][1], best[0]))
    return out


def _source_summary(source_id: str, points: Sequence[tuple[datetime, float]]) -> dict:
    """Pokrytí jednoho zdroje: kolik dodal a v jakém rozsahu."""
    first, last = points[0][0], points[-1][0]
    span_h = max((last - first).total_seconds() / 3600.0, 0.0)
    # Čtení/den se počítá přes VLASTNÍ aktivní rozsah zdroje, ne přes celé
    # reportové okno — jinak by senzor nasazený v půlce období vypadal na
    # polovinu své skutečné kadence.
    per_day = round(len(points) / (span_h / 24.0), 1) if span_h >= 1.0 else None
    return {
        "source_id": source_id,
        "label": _label(source_id),
        "readings": len(points),
        "first": first.isoformat(),
        "last": last.isoformat(),
        "span_hours": round(span_h, 1),
        "readings_per_day": per_day,
    }


def _compare_one_pair(
    a_id: str,
    a_points: Sequence[tuple[datetime, float]],
    b_id: str,
    b_points: Sequence[tuple[datetime, float]],
) -> Optional[dict]:
    """Statistika rozdílu pro JEDNU dvojici zdrojů, nebo ``None`` (málo dvojic).

    ``mean_diff`` je ZNAMÉNKOVÝ rozdíl ``A − B``; kladné číslo = zdroj A čte výš.
    Pořadí A/B určuje volající podle registru zdrojů, ať je stabilní.
    """
    # Kotva = řidší zdroj (viz bod 1 v docstringu modulu).
    if len(a_points) <= len(b_points):
        anchor_id, anchor_pts, dense_id, dense_pts = a_id, a_points, b_id, b_points
    else:
        anchor_id, anchor_pts, dense_id, dense_pts = b_id, b_points, a_id, a_points

    matched = _pair_nearest(anchor_pts, dense_pts)
    if len(matched) < MIN_PAIRS:
        return None

    # Přepočet zpět na orientaci A − B (kotva mohla být B).
    anchor_is_a = anchor_id == a_id
    diffs: list[float] = []
    abs_diffs: list[float] = []
    rel_diffs: list[float] = []
    gaps: list[float] = []
    discordant = 0
    hypo_disagreement = 0
    for ts, anchor_val, partner_val, gap in matched:
        a_val = anchor_val if anchor_is_a else partner_val
        b_val = partner_val if anchor_is_a else anchor_val
        d = a_val - b_val
        diffs.append(d)
        abs_diffs.append(abs(d))
        gaps.append(gap)
        mean_v = (a_val + b_val) / 2.0
        if mean_v > 0:
            rel_diffs.append(abs(d) / mean_v * 100.0)
        if abs(d) >= discordance_threshold(min(a_val, b_val)):
            discordant += 1
        # Klinicky nejdůležitější neshoda: jeden zdroj hlásí hypo, druhý ne.
        # 🔁 K2-1 (25. 9. 2026): alarmy už NEvyhodnocují každý zdroj zvlášť —
        # jedou podle prioritního senzoru (cgm_source_priority.select_for_alarm),
        # takže hypo jen z neprioritního alarm nespustí (DK2). O to důležitější
        # je tuhle neshodu počítat a ukázat.
        if (a_val < HYPO_MMOL) != (b_val < HYPO_MMOL):
            hypo_disagreement += 1

    n = len(diffs)
    sorted_abs = sorted(abs_diffs)
    p90 = sorted_abs[min(n - 1, int(round(0.9 * (n - 1))))]
    first_ts, last_ts = matched[0][0], matched[-1][0]
    return {
        "a": {"source_id": a_id, "label": _label(a_id)},
        "b": {"source_id": b_id, "label": _label(b_id)},
        "anchor_source_id": anchor_id,
        "dense_source_id": dense_id,
        "n_pairs": n,
        "analyzed_from": first_ts.isoformat(),
        "analyzed_to": last_ts.isoformat(),
        "analyzed_hours": round(
            max((last_ts - first_ts).total_seconds() / 3600.0, 0.0), 1),
        # Znaménkový průměr = systematický posun mezi senzory (bias).
        "mean_diff": round(pystats.fmean(diffs), 2),
        # SD ZNAMÉNKOVÝCH rozdílů = rozptyl neshody kolem toho posunu.
        "sd_diff": round(pystats.stdev(diffs), 2) if n > 1 else 0.0,
        "median_abs_diff": round(pystats.median(abs_diffs), 2),
        "p90_abs_diff": round(p90, 2),
        "max_abs_diff": round(sorted_abs[-1], 2),
        # ⚠️ NENÍ to MARD (ta je proti referenci, ne proti druhému senzoru).
        "rel_diff_pct": round(pystats.fmean(rel_diffs), 1) if rel_diffs else None,
        "discordant": discordant,
        "discordant_pct": round(discordant / n * 100.0, 1),
        "hypo_disagreement": hypo_disagreement,
        "hypo_disagreement_pct": round(hypo_disagreement / n * 100.0, 1),
        "median_pair_gap_s": int(round(pystats.median(gaps))),
        # Prahy se vezou s daty, ať se report dá číst i za rok bez znalosti kódu.
        "threshold_floor_mmol": csp.DISCREPANCY_FLOOR_MMOL,
        "threshold_relative_pct": round(csp.DISCREPANCY_RELATIVE * 100, 0),
        "pair_window_s": int(PAIR_WINDOW.total_seconds()),
    }


def compare_rows(rows: Sequence[Any]) -> dict:
    """Hlavní čistý výpočet. ``rows`` = řádky s ``.timestamp``/``.value``/``.source``.

    Vrací ``{"available": False, "reason": ...}``, když se nemá co porovnávat —
    volající sekci prostě nevykreslí. Nikdy nevyhazuje kvůli tvaru dat.
    """
    by_source: dict[str, list[tuple[datetime, float]]] = {}
    for r in rows or ():
        source_id = csp.source_id_for_reading(getattr(r, "source", None))
        if source_id is None:          # manual / mock / neznámý → není senzor
            continue
        ts = _aware(getattr(r, "timestamp", None))
        if ts is None:
            continue
        try:
            value = float(r.value)
        except (TypeError, ValueError):
            continue
        by_source.setdefault(source_id, []).append((ts, value))

    for pts in by_source.values():
        pts.sort(key=lambda p: p[0])

    order = {sid: i for i, sid in enumerate(csp.known_source_ids())}
    source_ids = sorted(by_source, key=lambda s: order.get(s, 99))
    sources = [_source_summary(sid, by_source[sid]) for sid in source_ids]

    if len(source_ids) < 2:
        return {"available": False, "reason": "single_source", "sources": sources}

    pairs: list[dict] = []
    for i in range(len(source_ids)):
        for j in range(i + 1, len(source_ids)):
            a_id, b_id = source_ids[i], source_ids[j]
            result = _compare_one_pair(
                a_id, by_source[a_id], b_id, by_source[b_id])
            if result is not None:
                pairs.append(result)

    if not pairs:
        # Dva zdroje v období JSOU, ale nepřekrývají se dost na to, aby vzniklo
        # aspoň MIN_PAIRS dvojic → typicky přechod Libre→Dexcom, ne souběh.
        return {"available": False, "reason": "not_enough_pairs", "sources": sources}

    return {"available": True, "sources": sources, "pairs": pairs}


# ═══════════════════════════════════════════════════════════════════════════
#  DB VRSTVA
# ═══════════════════════════════════════════════════════════════════════════

def _base_filters(user_id: int, start: datetime, end: datetime) -> list:
    """Filtr kvality — shodný s ``export_report.CGM_SENSOR_ONLY`` MINUS zdrojový
    predikát (viz sekce FILTR KVALITY v docstringu modulu)."""
    return [
        GlucoseReading.user_id == user_id,
        GlucoseReading.timestamp >= start,
        GlucoseReading.timestamp < end,           # D2: half-open [from, to)
        GlucoseReading.is_calibration == False,   # noqa: E712
        GlucoseReading.is_deleted == False,       # noqa: E712
        cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag),
        GlucoseReading.source.in_(sensor_source_values()),
    ]


async def build_cgm_source_comparison(
    db,
    user_id: int,
    period_from: datetime,
    period_to: datetime,
    *,
    cpu: Optional[Callable] = None,
) -> dict:
    """Sekce reportu „porovnání CGM zdrojů". ``cpu`` = ``report_jobs.run_cpu``.

    DVA dotazy, a to schválně:

    1. **Agregační** (``GROUP BY source``) — zjistí, jestli vůbec běžely dva
       zdroje a kdy se překrývaly. Nepřenáší ANI JEDEN řádek; u uživatele
       s jedním senzorem (drtivá většina) tím celá sekce skončí.
    2. **Detailní** — teprve když je překryv aspoň :data:`MIN_OVERLAP`, a jen
       na oknu překryvu ořezaném na :data:`MAX_COMPARE_DAYS`. Bez toho by
       90denní report tahal ~150 tis. řádků navíc.
    """
    agg = await db.execute(
        select(
            GlucoseReading.source,
            func.count(GlucoseReading.id).label("cnt"),
            func.min(GlucoseReading.timestamp).label("first_ts"),
            func.max(GlucoseReading.timestamp).label("last_ts"),
        )
        .where(*_base_filters(user_id, period_from, period_to))
        .group_by(GlucoseReading.source)
    )

    per_id: dict[str, dict] = {}
    for row in agg.fetchall():
        source_id = csp.source_id_for_reading(row.source)
        first_ts, last_ts = _aware(row.first_ts), _aware(row.last_ts)
        if source_id is None or first_ts is None or last_ts is None:
            continue
        # Jeden zdroj může psát víc hodnot `source` (libre_api/libre2/libre3/
        # libre_ble) → sloučit pod ID zdroje z registru.
        cur = per_id.setdefault(
            source_id, {"cnt": 0, "first": first_ts, "last": last_ts})
        cur["cnt"] += int(row.cnt or 0)
        cur["first"] = min(cur["first"], first_ts)
        cur["last"] = max(cur["last"], last_ts)

    if len(per_id) < 2:
        return {"available": False, "reason": "single_source"}

    overlap_from = max(v["first"] for v in per_id.values())
    overlap_to = min(v["last"] for v in per_id.values())
    if overlap_to - overlap_from < MIN_OVERLAP:
        # Přechod mezi senzory, ne souběh → sekce se nezobrazí.
        return {"available": False, "reason": "no_overlap"}

    window_from = max(overlap_from, overlap_to - timedelta(days=MAX_COMPARE_DAYS))
    detail = await db.execute(
        select(
            GlucoseReading.timestamp,
            GlucoseReading.value,
            GlucoseReading.source,
        )
        .where(*_base_filters(user_id, window_from, overlap_to))
        .order_by(GlucoseReading.timestamp.asc())
    )
    rows = detail.fetchall()

    result = await cpu(compare_rows, rows) if cpu else compare_rows(rows)
    if result.get("available"):
        result["window_capped_days"] = (
            MAX_COMPARE_DAYS
            if (overlap_to - overlap_from) > timedelta(days=MAX_COMPARE_DAYS)
            else None
        )
        logger.info(
            "report.cgm_source_comparison",
            sources=len(result.get("sources") or []),
            pairs=[p["n_pairs"] for p in result.get("pairs") or []],
        )
    return result
