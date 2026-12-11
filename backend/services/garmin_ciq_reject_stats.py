"""⌚ CO SERVER ODMÍTL Z HODINEK — počítadlo pro dohled (2026-09-24, `GB-CIQ-REJECTED`).

═══════════════════════════════════════════════════════════════════════════
PROČ TENHLE MODUL EXISTUJE
═══════════════════════════════════════════════════════════════════════════
``POST /garmin-ciq/batch`` vzorek, kterému nerozumí (neznámá metrika, vadný
tvar, hodnota mimo rozsah, čas z budoucnosti…), **tiše zahodí**
(``routers.garmin_ciq.parse_batch_metrics`` → ``rejected``). Je to správně —
jeden vadný vzorek ⛔ nesmí shodit dávku. Jenže rozpad ``rejected`` šel jen
zpátky do hodinek (které ho ignorují) a do jednoho řádku logu jako SOUČET.
⇒ Novější widget mohl posílat metriku, kterou server nezná, a **nikdo by se to
nedozvěděl** — data by prostě nebyla (grep 23. 9. 2026: ``unknown_metric`` se
v dohledu nikde nečetl).

⭐⭐ *Údaj, který nikdo neuvidí, je totéž jako údaj, který neexistuje.*

⭐ TŘI STAVY (pravidlo projektu — ⛔ nikdy nevydávat neznalost za OK):
  ✅ ``ok``        — od startu procesu přišla aspoň jedna dávka a ⛔ nic
                    se neodmítlo;
  🔴 ``rejecting`` — něco se odmítlo; **co** = ``by_reason`` a u neznámých
                    metrik i **jejich jména** (``unknown_metrics``);
  ❔ ``unknown``   — od startu procesu ⛔ nepřišla žádná dávka ⇒ NEVÍME
                    (⛔ není to ✅ — nic jsme neviděli).

⚠️ PAMĚŤ PROCESU, ⛔ NE DATABÁZE
  Počítá se od startu backendu (``since``). Po restartu se začíná znovu
  a stav je ❔, dokud nepřijde první dávka — to je pravda a dohled to
  ukazuje (``since`` + ``batches``). Stejný vzor jako ``task_registry``
  (snapshot plánovače). Backend běží s ``--workers 1`` (``docker/Dockerfile``),
  takže je jedno počítadlo za celý server. Tabulka + migrace by tu byly
  přesnější, ale ⛔ ne za cenu dalšího zápisu při každém cyklu hodinek
  (per minutu) kvůli údaji, který se čte jednou za pět minut.

⛔ HRANICE: je to POPIS pro obrazovku ``/system``. ⛔ Nevstupuje do stavu
řádku Garminu, ⛔ nevstupuje do alarmové cesty (``alerting``) — *připomínka je
tlak, oznámení o stavu je informace.* Nic tu nerozhoduje o datech pacienta.

🪤 ``activity_dup_in_batch`` je dedup, ⛔ ne ztráta (vyhrává pozdější záznam
téže aktivity) ⇒ počítá se do ``by_reason`` (aby byl vidět), ⛔ ale ne do
``total`` a ⛔ nebarví stav (``INFORMATIONAL_REASONS``).
"""
from __future__ import annotations

import threading
from datetime import datetime, timezone
from typing import Mapping, Optional

STATE_OK = "ok"
STATE_REJECTING = "rejecting"
STATE_UNKNOWN = "unknown"

#: Důvody, které ⛔ nejsou ztráta dat — vidět ano, barvit ne.
INFORMATIONAL_REASONS: frozenset[str] = frozenset({"activity_dup_in_batch"})

#: Strop na počet RŮZNÝCH jmen neznámých metrik, která si pamatujeme.
#: Hodinky (nebo kdokoli s tokenem) by jinak mohly nafouknout paměť procesu
#: tisíci náhodných klíčů. Co se nevejde, jde do ``_other``.
MAX_UNKNOWN_NAMES = 50
#: Jméno metriky se ořízne — jde na obrazovku dohledu.
MAX_NAME_LEN = 40
_OTHER = "_other"


class _Counter:
    def __init__(self, now: Optional[datetime] = None) -> None:
        self.reset(now)

    def reset(self, now: Optional[datetime] = None) -> None:
        self.since: datetime = now or _utcnow()
        self.batches: int = 0
        self.last_batch_at: Optional[datetime] = None
        self.last_rejected_at: Optional[datetime] = None
        self.by_reason: dict[str, int] = {}
        self.unknown_metrics: dict[str, int] = {}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


_lock = threading.Lock()
# 🪤 OPRAVA 24. 9. 2026: instance se vyráběla JEŠTĚ PŘED definicí `_utcnow`,
# kterou `_Counter.reset()` volá ⇒ `NameError` při IMPORTU modulu. Protože
# modul importuje `routers/garmin_ciq.py` na úrovni souboru, **neimportoval se
# celý backend** (`main.py`) — ⛔ ani testy, ⛔ ani aplikace.
# ⭐ Pořadí definic je tu jediné, co to drží pohromadě: instanciace až POTOM.
_counter = _Counter()


def _iso(dt: Optional[datetime]) -> Optional[str]:
    return dt.isoformat() if dt else None


def _clean_name(name: object) -> str:
    s = name if isinstance(name, str) else repr(name)
    s = s.strip() or "?"
    return s[:MAX_NAME_LEN]


def record(
    rejected: Mapping[str, int],
    *,
    unknown_metrics: Optional[Mapping[object, int]] = None,
    now: Optional[datetime] = None,
) -> None:
    """Zapiš výsledek jedné dávky. ⛔ Nikdy nevyhazuje smysluplnou výjimku
    ven — volající v routeru to stejně balí do ``try``; dávka hodinek se
    kvůli počítadlu ⛔ nesmí rozbít.

    ``rejected`` — rozpad z ``parse_batch_metrics`` + ``parse_batch_activities``
    (``{důvod: počet}``); ``unknown_metrics`` — ``{jméno_metriky: počet
    vzorků}`` pro důvod ``unknown_metric``.
    """
    ts = now or _utcnow()
    with _lock:
        c = _counter
        c.batches += 1
        c.last_batch_at = ts
        lossy = 0
        for reason, n in (rejected or {}).items():
            try:
                n = int(n)
            except (TypeError, ValueError):
                continue
            if n <= 0:
                continue
            key = _clean_name(reason)
            c.by_reason[key] = c.by_reason.get(key, 0) + n
            if key not in INFORMATIONAL_REASONS:
                lossy += n
        for name, n in (unknown_metrics or {}).items():
            try:
                n = int(n)
            except (TypeError, ValueError):
                continue
            if n <= 0:
                continue
            key = _clean_name(name)
            if key not in c.unknown_metrics and len(c.unknown_metrics) >= MAX_UNKNOWN_NAMES:
                key = _OTHER
            c.unknown_metrics[key] = c.unknown_metrics.get(key, 0) + n
        if lossy:
            c.last_rejected_at = ts


def total_lossy(by_reason: Mapping[str, int]) -> int:
    """Součet odmítnutých bez informativních důvodů (viz ``INFORMATIONAL_REASONS``)."""
    return sum(n for r, n in by_reason.items() if r not in INFORMATIONAL_REASONS)


def snapshot(now: Optional[datetime] = None) -> dict:
    """Stav pro ``/system → data.ingest[garmin].rejected`` (aditivní pole).

    Klíče: ``state`` (viz nahoře), ``since``, ``batches``, ``last_batch_at``,
    ``total`` (bez informativních), ``by_reason`` (``{důvod: počet}``, včetně
    informativních), ``unknown_metrics`` (``{jméno: počet vzorků}``),
    ``last_rejected_at``. Vše serializovatelné do JSON.
    """
    with _lock:
        c = _counter
        by_reason = dict(sorted(c.by_reason.items()))
        unknown = dict(sorted(c.unknown_metrics.items(), key=lambda kv: (-kv[1], kv[0])))
        total = total_lossy(by_reason)
        if c.batches == 0:
            state = STATE_UNKNOWN
        elif total > 0:
            state = STATE_REJECTING
        else:
            state = STATE_OK
        return {
            "state": state,
            "since": _iso(c.since),
            "batches": c.batches,
            "last_batch_at": _iso(c.last_batch_at),
            "total": total,
            "by_reason": by_reason,
            "unknown_metrics": unknown,
            "last_rejected_at": _iso(c.last_rejected_at),
        }


def reset(now: Optional[datetime] = None) -> None:
    """Jen pro testy (a start procesu)."""
    with _lock:
        _counter.reset(now)
