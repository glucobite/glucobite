"""Deduplikace dat z Health Connect (AUD8-042).

PROC TENHLE MODUL EXISTUJE
--------------------------
Health Connect je *agregator*: cte data ze VSECH pripojenych aplikaci naraz
(Garmin Connect, Samsung Health, Fitbit, Google Fit, hodinky i telefon).
Kdyz ma uzivatel dva zdroje, ktere meri totez, prijde tataz fyzicka aktivita
DVAKRAT — jednou od hodinek, jednou od telefonu.

Hlavni oprava je na mobilu (``mobile/lib/core/services/health_connect_service.dart``),
kde se agreguje pres casove intervaly. Server ma druhou obrannou linii: batch
tepove krivky (``POST /health-connect/heart-rate-batch``) musi byt **idempotentni**
a musi se chovat **deterministicky**, i kdyz mu klient posle dva body na tutez
minutu.

KLIC DEDUPLIKACE: ``(user_id, timestamp)`` — a NE ``(user_id, timestamp, source)``
---------------------------------------------------------------------------------
Vypada to jako ztrata provenience, ale zdroj do klice patrit NESMI, a to ze dvou
duvodu:

1. **Report a model ctou pocet radku jako minuty.** ``export_report`` pocita
   "HR readings > 150 bpm, kazdy ~ 1 minuta; >= 15 radku = >= 15 min v zone 4/5".
   Kdyby stejna minuta lezela v tabulce dvakrat (hodinky + telefon), tenhle
   prah by se prekracoval pri polovicni skutecne zatezi → report by uzivateli
   lhal a model by dostal zdvojenou zatezovou feature.
2. **NULL v Postgres unique indexu neni rovno NULL.** ``source`` je nullable;
   unique ``(user_id, timestamp, source)`` by u bodu bez zdroje duplicity
   NEZACHYTIL vubec — dedup by tise prestal fungovat presne tam, kde chybi
   metadata.

CO SE SMI ZAHODIT A CO UZ NE
----------------------------
Zahazujeme **jen druhou hodnotu pro TUTEZ minutu**. Tep je v jednom okamziku
jedno cislo; dve ruzna cisla na tutez sekundu jsou dva odhady tehoz jevu, ne
dve mereni. Nezahazujeme nic, co ma jiny cas.

A i tuhle ztratu **hlasime nahoru** (``conflicts`` ve statistice → odpoved API
+ log), aby nebyla ticha. Pravidlo projektu: pri pochybnosti radeji zaznam
nechat nez tise ztratit; kde to schema fyzicky neumoznuje, musi byt ztrata
alespon videt.

VYBER VITEZE JE DETERMINISTICKY
-------------------------------
Drive vyhraval "prvni v poli", coz je poradi, jak ho zrovna poslal mobil →
stejny import mohl podruhe ulozit jinou hodnotu. Ted vyhrava:

1. zdroj s NEJVICE body v davce (= hlavni zarizeni, ktere meri souvisle;
   telefon posila jen obcasne vzorky),
2. pri shode abecedne podle jmena zdroje,
3. pri shode poradi v davce.

Diky tomu je opakovany import bitove stejny bez ohledu na poradi bodu.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable, NamedTuple

from utils.time_utils import ensure_utc


class DedupedHRPoint(NamedTuple):
    """Jeden bod tepove krivky po deduplikaci (cas uz je v UTC)."""

    timestamp: datetime
    heart_rate: int
    source: str | None


class HRDedupStats(NamedTuple):
    """Co se v davce stalo — vraci se klientovi i do logu."""

    total: int
    kept: int
    exact_duplicates: int  # tentyz cas, TATAZ hodnota → bezpecne zahozeno
    conflicts: int  # tentyz cas, JINA hodnota → zahozeno, ale hlasime to

    def as_dict(self) -> dict[str, int]:
        return {
            "total": self.total,
            "kept": self.kept,
            "exact_duplicates": self.exact_duplicates,
            "conflicts": self.conflicts,
        }


def _normalized_source(raw: Any) -> str | None:
    """Prazdny retezec != zdroj. Sjednotime na None, at se neuklada ''."""
    if raw is None:
        return None
    text = str(raw).strip()
    return text or None


def dedup_hr_points(points: Iterable[Any]) -> tuple[list[DedupedHRPoint], HRDedupStats]:
    """Deduplikuje body tepove krivky v ramci jedne davky.

    Vstup: cokoli s atributy ``timestamp`` (aware datetime), ``heart_rate``
    a ``source`` — tj. ``schemas.health_connect.HRPoint`` i prosty NamedTuple
    v testech.

    Vystup: body serazene podle casu + statistika. Casy jsou normalizovane na
    UTC (``ensure_utc``) JESTE PRED porovnanim — jinak by tentyz okamzik
    poslany s ruznym offsetem prosel jako dva ruzne body.

    Naivni (bez timezone) datum vyhodi ``ValueError`` — to je zamerne, schema
    (``AwareDatetime``) ho stejne nepusti dal a tise ho "domyslet" by znamenalo
    posunout data o offset.
    """
    indexed: list[tuple[int, datetime, int, str | None]] = []
    source_counts: dict[str, int] = {}

    for idx, point in enumerate(points):
        ts_utc = ensure_utc(point.timestamp)
        source = _normalized_source(getattr(point, "source", None))
        indexed.append((idx, ts_utc, int(point.heart_rate), source))
        # Cetnost zdroju v davce = jak urcime "hlavni zarizeni" (viz docstring
        # modulu). Body bez zdroje se do souboje o prioritu nepocitaji, ale
        # samozrejme se ukladaji.
        if source is not None:
            source_counts[source] = source_counts.get(source, 0) + 1

    def priority(entry: tuple[int, datetime, int, str | None]) -> tuple[int, str, int]:
        idx, _ts, _hr, source = entry
        # Vice bodu = vyssi priorita → radime podle -count (vzestupne).
        count = source_counts.get(source, 0) if source is not None else -1
        return (-count, source or "", idx)

    kept: dict[datetime, DedupedHRPoint] = {}
    exact_duplicates = 0
    conflicts = 0

    for entry in sorted(indexed, key=priority):
        _idx, ts_utc, heart_rate, source = entry
        winner = kept.get(ts_utc)
        if winner is None:
            kept[ts_utc] = DedupedHRPoint(ts_utc, heart_rate, source)
            continue
        if winner.heart_rate == heart_rate:
            exact_duplicates += 1
        else:
            conflicts += 1

    rows = sorted(kept.values(), key=lambda p: p.timestamp)
    stats = HRDedupStats(
        total=len(indexed),
        kept=len(rows),
        exact_duplicates=exact_duplicates,
        conflicts=conflicts,
    )
    return rows, stats
