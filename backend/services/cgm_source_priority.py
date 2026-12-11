"""Která CGM hodnota je „ta aktuální", když měří dva senzory naráz (2026-08-25).

PROČ TENHLE MODUL EXISTUJE
--------------------------
Uživatel má na těle Libre (~64 měření/h) i Dexcom (~12 měření/h). Dosavadní
pravidlo bylo natvrdo „platí nejaktuálnější hodnota" — jenže při té kadenci
vyhraje Libre prakticky vždy a Dexcom se uplatní jen v mezerách. Protože se ty
dva senzory reálně liší, zobrazená glykémie **poskakuje** podle toho, které
měření dorazilo poslední. To není šum, to je pila.

Tenhle modul je JEDINÉ místo, kde se rozhoduje, KTERÁ hodnota je „aktuální".

    ╔══════════════════════════════════════════════════════════════════════╗
    ║  PŘIDÁVÁŠ NOVÝ CGM ZDROJ (Medtronic, Eversense, Nightscout, …)?      ║
    ║  Nesahej sem. Přidej záznam do `services/cgm_ingest_guard.py`        ║
    ║  (`_BUILTIN_GUARDS`) — seznam zdrojů se bere ODTAMTUD.               ║
    ╚══════════════════════════════════════════════════════════════════════╝

⛔ NEPŘEKROČITELNÉ #1: TOHLE NENÍ VÝPOČET DÁVKY
-----------------------------------------------
Modul rozhoduje **KTERÁ hodnota** vstoupí do výpočtu, nikdy **JAK** se z ní
dávka počítá. Bolus kalkulačka (`services/bolus_calculator_service.py`) je
klinické jádro projektu a její matematika se tímhle nemění —
golden sada `tests/test_bolus_golden.py` musí projít beze změny.

🔁 PRAVIDLO #2 ZRUŠENO (25. 9. 2026, rozhodnutí majitele K2-1 / K3-1 / DK2)
--------------------------------------------------------------------------
Do 25. 9. 2026 tu stálo „⛔ NEPŘEKROČITELNÉ #2: ALARMY PREFERENCI NEPOUŽÍVAJÍ"
— hypo alarm bral nejnižší hodnotu napříč VŠEMI senzory
(:func:`worst_case_per_source`). Majitel to vědomě zrušil:

    K2-1: *„dal bych to tak, že si člověk prostě vybere senzor a ten má
    prioritu, druhý tam je ‚jen do počtu'"*
    DK2:  *„pokud mám data ze dvou CGM → beru ten s prioritou na všechno
    včetně alarmů"* · K3-1 *„ANO"*
    DK1:  *„my jsme nadstavba … případné alarmy musí zajistit aplikace
    senzoru, pokud naše vypadne!"*

PLATÍ TEĎ (pravidlo #2 v novém znění):
  * Alarmy (hypo-risk skóre na serveru, …) berou hodnotu ze STEJNÉHO výběru
    jako obrazovka — :func:`select_for_alarm` (= :func:`select_current` +
    podmínka čerstvosti ≤ 15 min).
  * Data ze dvou CGM ⇒ prioritní. Prioritní mlčí > 15 min (K3-1) ⇒ druhý.
    Data jen z jednoho ⇒ ten jeden, bez ohledu na prioritu.
  * ⚠️ VĚDOMÝ DŮSLEDEK (DK2): prioritní Dexcom 5,5 a Libre 3,2 ⇒ alarm
    GlucoBite **nepřijde**. Hlavní alarmy zajišťuje aplikace senzoru (DK1).
  * 🆕 O1 → c (25. 9. 2026, *„jednoznačně C"*): priorita NENASTAVENÁ
    (``latest``) + ≥ 2 čerstvé senzory ⇒ alarm bere NEJHORŠÍ (nejnižší)
    z čerstvých zdrojů, jako před V1. DK2 platí jen pro nastavenou prioritu.
  * :func:`worst_case_per_source` zůstává pro STATISTIKU/diagnostiku
    (nejhorší hodnota napříč senzory), ⛔ ne jako vstup alarmu.
Testy: ``tests/test_cgm_source_priority.py``,
``tests/test_hypo_risk_priorita_2026_09_25.py``.

TVAR PREFERENCE
---------------
``user_profiles.data_source_preferences`` (JSONB, migrace 0024) je sdílená mapa;
wearables (Garmin/Oura/HC) v ní mají PLOCHÉ klíče (``steps``, ``hr``, …).
CGM preference proto žije ve VLASTNÍM podklíči, aby se ty dvě věci nepřepisovaly::

    {"steps": "garmin", ..., "cgm": {"mode": "prefer", "preferred": "dexcom_share"}}

``mode``:
  * ``"latest"``  — nejnovější hodnota vyhrává (DNEŠNÍ chování, výchozí),
  * ``"prefer"``  — vyhrává ``preferred`` zdroj, dokud dodává čerstvá data.

Migrace není potřeba — sloupec existuje od 0024.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable, Mapping, Optional, Protocol, Sequence

from services import cgm_ingest_guard
from utils.logging import get_logger

logger = get_logger(__name__)

# ── Klíče v data_source_preferences ────────────────────────────────────────
#: Podklíč, pod kterým žije CGM preference. Vlastní jmenný prostor, aby se
#: nemíchal s plochými wearable klíči (steps/hr/…) ve stejné JSONB mapě.
PREF_KEY = "cgm"

MODE_LATEST = "latest"
MODE_PREFER = "prefer"
VALID_MODES = frozenset({MODE_LATEST, MODE_PREFER})

#: Jak dlouho se preferovanému zdroji „věří". Když od něj nepřišlo nic novějšího,
#: sáhne se na druhý zdroj. 15 min = shodný práh, jaký používá zbytek appky pro
#: „zastaralá CGM" (mobil `_isDataStale`, bolus freshness guard) — jedno číslo,
#: jeden význam. Preferovaný zdroj tím nesmí ZDRŽET zobrazení ani alarm.
PREFERRED_STALE_AFTER = timedelta(minutes=15)

# ── Práh „senzory si odporují" ─────────────────────────────────────────────
#
# PROČ TYHLE HODNOTY (a proč ne přísnější):
# Dva CGM se legitimně liší. Každý má MARD ~9–10 %, k tomu jde každý s jiným
# zpožděním proti krvi (filtrace, jiné místo vpichu). Rozdíl 0,5–1,5 mmol/L
# mezi Libre a Dexcomem je NORMÁLNÍ provoz, ne porucha — kdybychom na něj
# upozorňovali, uživatel se naučí hlášku ignorovat a přehlédne tu skutečnou.
#
# Práh je proto „relativní s absolutní podlahou":
#   * PODLAHA 1.7 mmol/L (≈ 30 mg/dL). Kombinovaná nejistota dvou nezávislých
#     senzorů s MARD ~9 % je při 7 mmol/L zhruba 0,9 mmol/L (1σ) → ~1,8 mmol/L
#     na hladině 2σ. Pod tímhle číslem se prostě nedá odlišit rozpor od šumu.
#   * RELATIVNĚ 15 % z nižší z obou hodnot (ISO 15197 dovoluje jednomu přístroji
#     ±15 %). Nad ~11,3 mmol/L přebírá vedení relativní část, aby se hláška
#     nespouštěla na 16,0 vs 18,2 — to je pořád v mezích obou přístrojů,
#     přestože absolutní rozdíl 2,2 mmol/L je nad podlahou.
#
# ⚠️ ZÁMĚRNĚ JINÉ ČÍSLO NEŽ `cgm_data_contract.conflict_delta_mmol` (1.0).
# Tam jde o to, jestli se MODEL zdrží predikce — zdržet se je zadarmo, takže
# může být přísnější. Tady jde o hlášku, kterou vidí pacient; falešně poplašná
# hláška má reálnou cenu (ztráta důvěry v upozornění).
DISCREPANCY_FLOOR_MMOL = 1.7
DISCREPANCY_RELATIVE = 0.15

#: Porovnávat jde jen měření, která jsou z ZHRUBA stejné chvíle. Dva senzory se
#: 10 min od sebe se můžou lišit legitimně, protože glykémie se mezitím pohnula
#: (při 0,1 mmol/L/min to je celý 1 mmol/L). Přísnější okno = méně falešných.
DISCREPANCY_PAIR_WINDOW = timedelta(minutes=10)

#: Obě hodnoty musí být čerstvé — starý senzor „neodporuje", ten jen nechodí.
DISCREPANCY_FRESHNESS = timedelta(minutes=15)


class _ReadingLike(Protocol):
    """Minimum, které tenhle modul od čtení potřebuje.

    Záměrně Protocol (jako v ``cgm_ingest_guard``) — modul tak nezávisí na ORM
    a jde testovat na obyčejném objektu.
    """

    value: float          # mmol/L
    timestamp: datetime   # aware UTC
    source: str           # hodnota `glucose_readings.source`


# ═══════════════════════════════════════════════════════════════════════════
#  PREFERENCE — čtení / validace
# ═══════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class CgmSourcePreference:
    """Uživatelská volba priority CGM zdroje.

    ``mode == "latest"`` (výchozí) = dnešní chování, ``preferred`` se ignoruje.
    """

    mode: str = MODE_LATEST
    preferred: Optional[str] = None

    @property
    def is_latest(self) -> bool:
        return self.mode != MODE_PREFER or not self.preferred

    def to_json(self) -> dict:
        out: dict[str, Any] = {"mode": self.mode}
        if self.preferred:
            out["preferred"] = self.preferred
        return out


#: Výchozí = přesně dnešní chování. Používej místo ``None``.
DEFAULT_PREFERENCE = CgmSourcePreference()


def known_source_ids() -> tuple[str, ...]:
    """ID všech známých CGM zdrojů — BEZ natvrdo zapsaného „libre vs dexcom".

    Zdroj pravdy je registr v :mod:`services.cgm_ingest_guard`; nový CGM zdroj
    se tak objeví v nabídce priority automaticky.
    """
    return tuple(g.id for g in cgm_ingest_guard.known_guards())


def source_catalog() -> list[dict]:
    """Nabídka zdrojů pro UI: ``[{"id": …, "label": …, "source_values": [...]}]``."""
    return [
        {"id": g.id, "label": g.label, "source_values": list(g.source_values)}
        for g in cgm_ingest_guard.known_guards()
    ]


def source_id_for_reading(source_value: Optional[str]) -> Optional[str]:
    """``glucose_readings.source`` → ID zdroje z registru (``'dexcom_share'`` → ``'dexcom_share'``).

    Vrací ``None`` pro ruční zadání / neznámé zdroje — ty do arbitráže mezi
    senzory nepatří (viz :func:`latest_per_source`).
    """
    if not source_value:
        return None
    guard = cgm_ingest_guard.get_guard_for_source(source_value)
    return guard.id if guard is not None else None


def preferred_source_values(
    preference: Optional[CgmSourcePreference],
) -> Optional[tuple[str, ...]]:
    """Hodnoty ``glucose_readings.source`` preferovaného zdroje, nebo ``None``.

    ``None`` znamená „žádné omezení" (režim ``latest`` = dnešní chování).
    Používá se tam, kde je potřeba SQL filtr místo výběru v Pythonu — dnes
    bolusová revalidace (`bolus_calculator_service.confirm_suggestion`).
    """
    if preference is None or preference.is_latest:
        return None
    guard = cgm_ingest_guard.get_guard_by_id(preference.preferred or "")
    if guard is None or not guard.source_values:
        return None
    return tuple(guard.source_values)


def parse_preference(prefs: Optional[Mapping]) -> CgmSourcePreference:
    """Vytáhne CGM preferenci z ``user_profiles.data_source_preferences``.

    FAIL-SAFE: cokoli nečekaného (None, nesprávný typ, neznámé ID zdroje,
    neznámý režim) → :data:`DEFAULT_PREFERENCE`, tedy DNEŠNÍ chování. Špatně
    uložená preference nesmí nikdy shodit ani změnit CGM cestu.
    """
    if not isinstance(prefs, Mapping):
        return DEFAULT_PREFERENCE
    raw = prefs.get(PREF_KEY)
    if not isinstance(raw, Mapping):
        return DEFAULT_PREFERENCE

    mode = raw.get("mode")
    mode = mode.strip().lower() if isinstance(mode, str) else MODE_LATEST
    if mode not in VALID_MODES:
        mode = MODE_LATEST

    preferred = raw.get("preferred")
    preferred = preferred.strip() if isinstance(preferred, str) else None
    if preferred and preferred not in known_source_ids():
        # Zdroj, který už neexistuje (odinstalovaný integrace / překlep) →
        # nespadnout, jen se vrátit k „nejnovější vyhrává".
        logger.info("cgm_priority.unknown_preferred_source", preferred=preferred)
        preferred = None

    if mode == MODE_PREFER and not preferred:
        mode = MODE_LATEST
    return CgmSourcePreference(mode=mode, preferred=preferred)


def normalize_preference_payload(raw: Any) -> Optional[dict]:
    """Validace toho, co pošle mobil do ``data_source_preferences["cgm"]``.

    Vrací normalizovaný dict, nebo ``None`` když payload nedává smysl (volající
    ho pak neuloží). Používá `routers/profile.py`.
    """
    if not isinstance(raw, Mapping):
        return None
    mode = raw.get("mode")
    mode = mode.strip().lower() if isinstance(mode, str) else MODE_LATEST
    if mode not in VALID_MODES:
        return None
    preferred = raw.get("preferred")
    preferred = preferred.strip() if isinstance(preferred, str) else None
    if preferred and preferred not in known_source_ids():
        return None
    if mode == MODE_PREFER and not preferred:
        return None
    out: dict[str, Any] = {"mode": mode}
    if preferred:
        out["preferred"] = preferred
    return out


# ═══════════════════════════════════════════════════════════════════════════
#  VÝBĚR HODNOTY
# ═══════════════════════════════════════════════════════════════════════════

@dataclass(frozen=True)
class SourceReading:
    """Nejnovější čtení jednoho zdroje."""

    source_id: str
    label: str
    value: float
    timestamp: datetime
    reading: Any = None  # původní objekt (ORM řádek), když ho volající chce


@dataclass(frozen=True)
class Discrepancy:
    """Dva senzory tvrdí výrazně jiné číslo (viz prahy nahoře)."""

    higher: SourceReading
    lower: SourceReading

    @property
    def delta(self) -> float:
        return round(self.higher.value - self.lower.value, 2)

    def to_json(self) -> dict:
        return {
            "delta_mmol": self.delta,
            "higher": {"source_id": self.higher.source_id, "label": self.higher.label,
                       "value": round(self.higher.value, 1)},
            "lower": {"source_id": self.lower.source_id, "label": self.lower.label,
                      "value": round(self.lower.value, 1)},
        }


@dataclass(frozen=True)
class Selection:
    """Výsledek arbitráže."""

    chosen: Optional[SourceReading]
    #: Všechna nejnovější čtení per zdroj (i ta nevybraná) — pro UI/diagnostiku.
    per_source: tuple[SourceReading, ...] = ()
    #: True = preferovaný zdroj nedodával čerstvá data a sáhli jsme na jiný.
    fell_back: bool = False
    #: ID preferovaného zdroje, ze kterého se ustoupilo (jen když ``fell_back``).
    fell_back_from: Optional[str] = None
    discrepancy: Optional[Discrepancy] = None

    @property
    def value(self) -> Optional[float]:
        return self.chosen.value if self.chosen else None


def _aware(ts: Optional[datetime]) -> Optional[datetime]:
    """Naivní razítko považuj za UTC — jinak by porovnání spadlo na TypeError."""
    if not isinstance(ts, datetime):
        return None
    return ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)


def latest_per_source(readings: Iterable[_ReadingLike]) -> list[SourceReading]:
    """Nejnovější čtení KAŽDÉHO zdroje z registru.

    Ruční zadání (``manual``) a neznámé zdroje se vynechávají — nejsou to
    senzory a nemá smysl mezi nimi a CGM arbitrovat.
    """
    best: dict[str, SourceReading] = {}
    for r in readings or ():
        source_id = source_id_for_reading(getattr(r, "source", None))
        if source_id is None:
            continue
        ts = _aware(getattr(r, "timestamp", None))
        if ts is None:
            continue
        try:
            value = float(r.value)
        except (TypeError, ValueError):
            continue
        guard = cgm_ingest_guard.get_guard_by_id(source_id)
        cur = best.get(source_id)
        if cur is None or ts > cur.timestamp:
            best[source_id] = SourceReading(
                source_id=source_id,
                label=guard.label if guard else source_id,
                value=value,
                timestamp=ts,
                reading=r,
            )
    # Stabilní pořadí (podle registru), ať UI neposkakuje.
    order = {sid: i for i, sid in enumerate(known_source_ids())}
    return sorted(best.values(), key=lambda s: order.get(s.source_id, 99))


def detect_discrepancy(
    per_source: Sequence[SourceReading], *, now: Optional[datetime] = None
) -> Optional[Discrepancy]:
    """Odporují si dva ČERSTVÉ zdroje víc, než se dá vysvětlit šumem?

    Vrací nejvýraznější rozpor, nebo ``None``. Podmínky (všechny musí platit):
      1. obě hodnoty čerstvé (≤ :data:`DISCREPANCY_FRESHNESS`),
      2. měřené blízko sebe (≤ :data:`DISCREPANCY_PAIR_WINDOW`) — jinak rozdíl
         vysvětluje pohyb glykémie, ne neshoda senzorů,
      3. rozdíl ≥ max(:data:`DISCREPANCY_FLOOR_MMOL`,
         :data:`DISCREPANCY_RELATIVE` × nižší hodnota).
    """
    now = _aware(now) or datetime.now(timezone.utc)
    fresh = [s for s in per_source if (now - s.timestamp) <= DISCREPANCY_FRESHNESS
             and s.timestamp <= now + timedelta(minutes=1)]
    if len(fresh) < 2:
        return None

    worst: Optional[Discrepancy] = None
    for i in range(len(fresh)):
        for j in range(i + 1, len(fresh)):
            a, b = fresh[i], fresh[j]
            if abs((a.timestamp - b.timestamp).total_seconds()) > DISCREPANCY_PAIR_WINDOW.total_seconds():
                continue
            higher, lower = (a, b) if a.value >= b.value else (b, a)
            delta = higher.value - lower.value
            threshold = max(DISCREPANCY_FLOOR_MMOL, DISCREPANCY_RELATIVE * lower.value)
            if delta >= threshold and (worst is None or delta > worst.delta):
                worst = Discrepancy(higher=higher, lower=lower)
    return worst


def select_current(
    readings: Iterable[_ReadingLike],
    preference: Optional[CgmSourcePreference] = None,
    *,
    now: Optional[datetime] = None,
) -> Selection:
    """JEDINÉ místo, kde se rozhoduje „která hodnota je ta aktuální".

    * ``mode="latest"`` (výchozí) → nejnovější razítko vyhrává = **beze změny
      oproti dnešku**.
    * ``mode="prefer"`` → vyhrává ``preferred`` zdroj, i když má STARŠÍ hodnotu.
      Když od preferovaného zdroje nepřišlo nic za :data:`PREFERRED_STALE_AFTER`
      (senzor sundaný, integrace odhlášená, výpadek), spadne se na nejnovější
      dostupnou hodnotu a nastaví se ``fell_back`` — uživatel se nikdy nedostane
      do stavu „nemám žádnou hodnotu, protože preferovaný zdroj mlčí".

    🔁 K2-1 (25. 9. 2026): alarmy používají TENHLE výběr (přes
    :func:`select_for_alarm`, který navíc hlídá čerstvost). Dřívější zákaz
    „NESMÍ volat alarmová cesta" je zrušen — viz hlavička modulu.
    """
    pref = preference or DEFAULT_PREFERENCE
    now = _aware(now) or datetime.now(timezone.utc)
    per_source = latest_per_source(readings)
    if not per_source:
        return Selection(chosen=None)

    freshest = max(per_source, key=lambda s: s.timestamp)
    chosen, fell_back, fell_back_from = freshest, False, None

    if not pref.is_latest:
        wanted = next((s for s in per_source if s.source_id == pref.preferred), None)
        if wanted is not None and (now - wanted.timestamp) <= PREFERRED_STALE_AFTER:
            chosen = wanted
        else:
            # Preferovaný zdroj chybí nebo je zastaralý → NEBLOKUJ, vezmi druhý.
            fell_back = True
            fell_back_from = pref.preferred

    return Selection(
        chosen=chosen,
        per_source=tuple(per_source),
        fell_back=fell_back,
        fell_back_from=fell_back_from,
        discrepancy=detect_discrepancy(per_source, now=now),
    )


# ═══════════════════════════════════════════════════════════════════════════
#  🚨 ALARMOVÁ CESTA — stejný výběr jako obrazovka (K2-1, 25. 9. 2026)
# ═══════════════════════════════════════════════════════════════════════════

#: „Mám data" = poslední bod senzoru ≤ 15 min (DK2). Záměrně TOTÉŽ číslo jako
#: :data:`PREFERRED_STALE_AFTER` — výpadek prioritního a čerstvost vybrané
#: hodnoty musí znamenat totéž, jinak by vznikla díra mezi dvěma prahy.
ALARM_FRESHNESS = PREFERRED_STALE_AFTER


def select_for_alarm(
    readings: Iterable[_ReadingLike],
    preference: Optional[CgmSourcePreference] = None,
    *,
    now: Optional[datetime] = None,
) -> Optional[SourceReading]:
    """Hodnota, podle které jedou ALARMY — K2-1 / K3-1 / DK2.

    * Stejný výběr jako obrazovka (:func:`select_current`): data ze dvou CGM ⇒
      prioritní; prioritní mlčí > 15 min ⇒ druhý (K3-1); jen jeden senzor ⇒
      ten jeden bez ohledu na prioritu.
    * Navíc ČERSTVOST: vybraná hodnota musí být ≤ :data:`ALARM_FRESHNESS`.
      Starší ⇒ ``None`` = „nevím" (DK11: chybějící údaj je neznalost). O tom,
      že data nechodí, informuje detekce ztráty signálu.

    ⚠️ Vědomý důsledek (DK2): prioritní Dexcom 5,5 a Libre 3,2 ⇒ vrátí 5,5.

    🆕 O1 → c (25. 9. 2026, majitel *„jednoznačně C"*): priorita NENÍ
    nastavená (režim „latest", výchozí) a čerstvá data (≤ :data:`ALARM_FRESHNESS`)
    mají ≥ 2 známé senzory ⇒ NEJHORŠÍ (nejnižší) z čerstvých zdrojů, jako
    před V1. Výjimka DK2 platí jen pro NASTAVENOU prioritu — bez ní by se
    hypo viditelná jen na Dexcomu ztratila za novějším Libre (ztišení mimo
    DK2). Jen jeden čerstvý ⇒ ten jeden (beze změny). S nastavenou prioritou
    beze změny.
    """
    now = _aware(now) or datetime.now(timezone.utc)
    # Vstup může být jednorázový iterátor a čte se až dvakrát.
    readings = list(readings or ())
    pref = preference or DEFAULT_PREFERENCE
    if pref.is_latest:
        fresh = [
            s for s in latest_per_source(readings)
            if (now - s.timestamp) <= ALARM_FRESHNESS
        ]
        if len(fresh) >= 2:
            return min(fresh, key=lambda s: (s.value, -s.timestamp.timestamp()))
    sel = select_current(readings, preference, now=now)
    chosen = sel.chosen
    if chosen is None:
        return None
    if (now - chosen.timestamp) > ALARM_FRESHNESS:
        return None
    return chosen


# ═══════════════════════════════════════════════════════════════════════════
#  📊 STATISTIKA — nejhorší hodnota napříč senzory (⛔ ne vstup alarmu)
# ═══════════════════════════════════════════════════════════════════════════

def worst_case_per_source(
    readings: Iterable[_ReadingLike], *, now: Optional[datetime] = None
) -> Optional[SourceReading]:
    """NEJNIŽŠÍ čerstvá hodnota napříč VŠEMI zdroji — pro statistiku/diagnostiku.

    🔁 K2-1 (25. 9. 2026): do té doby to byl vstup hypo alarmů („pravidlo #2").
    Majitel rozhodl, že alarmy jedou podle prioritního senzoru — alarmová cesta
    používá :func:`select_for_alarm`. Tahle funkce zůstává pro statistiku
    (např. „kolikrát by nejhorší senzor ukázal hypo") a nemá parametr
    s preferencí, protože ho z definice nepotřebuje.

    „Čerstvá" = ≤ :data:`DISCREPANCY_FRESHNESS` (15 min). Zastaralý senzor
    nesmí držet starou nízkou hodnotu a spouštět alarm napořád; o tom, že data
    nechodí, informuje detekce ztráty signálu.
    """
    now = _aware(now) or datetime.now(timezone.utc)
    fresh = [
        s for s in latest_per_source(readings)
        if (now - s.timestamp) <= DISCREPANCY_FRESHNESS
    ]
    if not fresh:
        return None
    return min(fresh, key=lambda s: (s.value, -s.timestamp.timestamp()))
