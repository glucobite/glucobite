"""Sdílená vrstva kvality CGM při ingestu — „je to ze senzoru na těle?" (2026-08-05).

PROČ TENHLE MODUL EXISTUJE
--------------------------
Libre poller měl vlastní SENSOR-ACTIVE GUARD (``libre_link_up_poller._sensor_active``),
Dexcom neměl NIC — a Dexcom je dnes primární zdroj CGM. Fantomové hodnoty ze
senzoru, který není na těle (senzor po expiraci, warm-up, sundaný senzor, který
dál vysílá „ploché" hodnoty), se tím dostávaly do statistik, do kontextu IOB, do
reportu pro lékařku i do datasetu pro model.

Tenhle registr to sjednocuje. Vzor je mobilní ``cgm_source_liveness.dart``:

    ╔══════════════════════════════════════════════════════════════════════╗
    ║  PŘIDÁVÁŠ NOVÝ CGM ZDROJ (Medtronic, Eversense, Nightscout, …)?      ║
    ║  Přidej JEDEN záznam do `_BUILTIN_GUARDS` (nebo zavolej              ║
    ║  `register_guard()`) a hotovo. V jádru (`evaluate`) neměň NIC.       ║
    ║  Postup krok za krokem: `docs/CGM-GUARD-pridani-noveho-zdroje.md`.   ║
    ╚══════════════════════════════════════════════════════════════════════╝

⛔ ROZHODNUTÍ: OZNAČUJEME, NEZAHAZUJEME
--------------------------------------
Tenhle modul **nemá jedinou cestu, která by hodnotu zahodila**. Umí jen vrátit
*příznak* (``quality_flag``) ke každé hodnotě; hodnota se vždy uloží.

  * Projekt má pravidlo „ukládáme VŠE" — zahozená hodnota je nenávratně pryč
    a heuristika, která ji zahodila, se nedá zpětně přehodnotit.
  * Model se potřebuje učit i na „špinavých" úsecích (a vědět, že jsou špinavé).
  * Statistiky/report si označené hodnoty vyloučit MŮŽOU (viz
    :data:`STATS_EXCLUDED_FLAGS`), a to zpětně a bez ztráty dat.

Konstanta :data:`POLICY_DROP_SUSPECT` je natvrdo ``False`` a je tu hlavně proto,
aby šlo greppat, že se to rozhodovalo vědomě.

⛔ NEPŘEKROČITELNÉ: HYPO MÁ PŘEDNOST PŘED ČISTOTOU DAT
-----------------------------------------------------
Dvě nezávislé pojistky, obě testované (``tests/test_cgm_ingest_guard.py``):

1. **Guard nikdy nic nezahazuje.** Neexistuje větev, která by vrátila méně
    příznaků než kolik dostala hodnot — ``evaluate()`` vrací seznam PŘESNĚ
    stejné délky jako vstup a volající ukládá VŠECHNY položky. Zpožděná nebo
    zahozená noční hypoglykémie tudy vzniknout nemůže.
2. **Hypo hodnoty se ani neoznačují.** Poslední krok ``evaluate()`` smaže
    příznak u všeho ``<= HYPO_FAIL_OPEN_MMOL``. Kdyby tedy někdo v budoucnu
    napsal alarmovou cestu, která označené hodnoty filtruje (což dnes ZÁMĚRNĚ
    nikdo nedělá), hypo hodnota mu i tak projde. Cena: pár fantomových nízkých
    hodnot ve statistikách. Vědomě zaplacená — radši falešný alarm než zmeškaná
    noční hypoglykémie.

KDO PŘÍZNAK ČTE (stav 2026-08-05)
---------------------------------
* ``routers/statistics.py`` — ``/statistics/cgm-stats`` a ``/statistics/daily-tir``
  vylučují :data:`STATS_EXCLUDED_FLAGS` (TIR/GMI/CV se nepočítá z fantomů).
* ``services/deid_dataset.py`` — dataset pro model exportuje příznak v poli
  ``"q"``; řádky NEMAŽE (model si filtruje sám a ví, co je špinavé).
* Pollery logují ``flagged=N`` a vrací ho v návratovém dictu (→ scheduler log).
* ``routers/export_report.py`` — **DOPLNĚNO 2026-08-26.** Jediné místo je
  ``export_report.cgm_quality_clause()``; ta je součástí ``CGM_SENSOR_ONLY``,
  takže ji dědí všech ~13 reportových dotazů (TIR/GMI/CV/AGP/denní/měsíční/
  srovnání period/wellness). PDF i HTML report (``routers/report_html.py``)
  z toho čerpají — ``report_html`` NEMÁ vlastní dotaz do ``glucose_readings``,
  je to čistý renderer nad ``export_report.get_report_data_internal``.
  Výjimka: denní **křivka** používá ``CGM_SENSOR_WITH_SUSPECT`` a podezřelý
  úsek kreslí jako MEZERU (y=None) — výpočty jsou ale i tam čisté.
* ZÁMĚRNĚ NEČTE: hypo predikce, proaktivní alarmy, bolus kalkulačka a IOB.
  Alarmy filtrovat NESMÍ (viz výše). Bolus kalkulačka je klinické jádro projektu —
  do jejího vstupu se tímhle nesahá.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Mapping, Optional, Protocol, Sequence

from sqlalchemy import or_

from utils.logging import get_logger

logger = get_logger(__name__)

# ── Příznaky kvality ────────────────────────────────────────────────────────
# Krátké stabilní řetězce; ukládají se do `glucose_readings.quality_flag`
# (String(32)). NIKDY je nepřejmenovávej — jsou v datech.

#: Poskytovatel říká, že senzor NENÍ (Libre: v /connections chybí objekt `sensor`).
FLAG_SENSOR_INACTIVE = "sensor_inactive"
#: Hodnota je z doby po konci životnosti senzoru.
FLAG_SENSOR_EXPIRED = "sensor_expired"
#: Hodnota spadá do zahřívací fáze senzoru (první hodiny bývají nepřesné).
FLAG_WARMUP = "warmup"
#: Dlouhá řada naprosto identických hodnot = „zamrzlá" poslední hodnota / senzor
#: mimo tělo. Heuristika, ne signál z API.
FLAG_FROZEN = "frozen"
#: Poskytovatel sám hlásí, že trend neumí spočítat (Dexcom: NotComputable /
#: RateOutOfRange). Slabší signál — do statistik se NEvylučuje.
FLAG_TREND_UNRELIABLE = "trend_unreliable"

ALL_FLAGS = frozenset({
    FLAG_SENSOR_INACTIVE,
    FLAG_SENSOR_EXPIRED,
    FLAG_WARMUP,
    FLAG_FROZEN,
    FLAG_TREND_UNRELIABLE,
})

#: Příznaky, které se vylučují ze STATISTIK (TIR/GMI/CV/průměr). Vědomě tu NENÍ
#: `trend_unreliable` — chybějící trend neznamená špatnou hodnotu, jen chybějící
#: šipku; vyloučit ho by ubralo legitimní data hned po startu každé session.
STATS_EXCLUDED_FLAGS = frozenset({
    FLAG_SENSOR_INACTIVE,
    FLAG_SENSOR_EXPIRED,
    FLAG_WARMUP,
    FLAG_FROZEN,
})

#: Hodnoty <= tohoto prahu (mmol/L) se NIKDY neoznačují (viz „HYPO MÁ PŘEDNOST").
#: 4.0 = konzervativně nad klinickým prahem hypoglykémie 3.9, aby se do fail-open
#: vešly i hodnoty těsně nad prahem s klesajícím trendem.
HYPO_FAIL_OPEN_MMOL = 4.0

#: Tenhle modul NIKDY nezahazuje data. Konstanta existuje, aby to šlo greppat.
POLICY_DROP_SUSPECT = False


class _ReadingLike(Protocol):
    """Minimum, které guard od položky potřebuje.

    Záměrně Protocol a ne ``GlucoseReadingItem`` — guard tak nezávisí na
    schématu API a jde testovat na obyčejném objektu.
    """

    value: float          # mmol/L
    timestamp: datetime   # aware UTC


@dataclass(frozen=True)
class SensorState:
    """Co zdroj reálně ví o senzoru. Sjednocený tvar napříč všemi CGM.

    ``known=False`` (default) znamená „poskytovatel o senzoru neříká nic" —
    typicky Dexcom Share. To NENÍ důvod cokoli označovat; guard v takovém
    případě spoléhá jen na heuristiky nad samotnými hodnotami.
    """

    known: bool = False
    present: Optional[bool] = None      # None = nevíme
    expired: Optional[bool] = None      # None = nevíme
    serial: Optional[str] = None
    activated_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    #: O112 B (V4-20, 2026-09-26): kdy zdroj POPRVÉ hlásil „senzor není"
    #: (u Libre `libre_connections.sensor_absent_since`, drží poller).
    #: `present=False` označí jen měření OD tohoto okamžiku; `None` = „od teď"
    #: (⛔ nikdy zpětně). Pro `present != False` se nepoužívá.
    absent_since: Optional[datetime] = None

    @classmethod
    def unknown(cls) -> "SensorState":
        return cls()


@dataclass(frozen=True)
class CgmSourceGuard:
    """Adaptér jednoho CGM zdroje. Jen konfigurace — logika je v `evaluate()`.

    :param id: stabilní identifikátor zdroje (do logů; shodný s mobilním registrem).
    :param label: jméno pro člověka.
    :param source_values: hodnoty ``glucose_readings.source``, které tenhle zdroj píše.
    :param provider_reports_sensor_state: umí API říct, jestli je senzor nalepený?
    :param sensor_lifetime_days: životnost senzoru (jen když ji umíme spočítat).
    :param warmup_minutes: zahřívací fáze; 0 = nekontrolovat.
    :param frozen_span_minutes: jak dlouho musí trvat řada identických hodnot,
        aby se označila jako „zamrzlá"; 0 = detekci vypnout.
    :param frozen_min_points: kolik bodů ta řada musí mít (ochrana proti řídkým datům).
    :param unreliable_trends: hodnoty trendu, které poskytovatel označuje jako
        nespolehlivé (malými písmeny).
    """

    id: str
    label: str
    source_values: tuple[str, ...]
    provider_reports_sensor_state: bool = False
    sensor_lifetime_days: Optional[int] = None
    warmup_minutes: int = 0
    frozen_span_minutes: int = 0
    frozen_min_points: int = 0
    unreliable_trends: frozenset = frozenset()
    #: ⭐ B-3 (28. 10. 2026): má zdroj na serveru vlastní poller, který guard
    #: pouští sám (Libre / Dexcom)? ``False`` (default) = hodnoty zapisuje jen
    #: telefon ⇒ guard se pustí při příjmu z telefonu
    #: (:func:`phone_ingest_guards`, ``GlucoseService.prijmi_z_mobilu``) nad
    #: kontextem posledních ``frozen_span_minutes`` z DB. Nový výrobce senzoru
    #: bez serverového polleru tak dostane kontrolu automaticky.
    server_poller: bool = False


@dataclass(frozen=True)
class GuardResult:
    """Výsledek vyhodnocení batche.

    ``flags`` má VŽDY stejnou délku jako vstupní seznam položek (index k indexu);
    ``None`` = čistá hodnota. Nic se nezahazuje.
    """

    flags: list[Optional[str]]
    counts: dict[str, int]

    @property
    def flagged(self) -> int:
        return sum(1 for f in self.flags if f is not None)


# ═══════════════════════════════════════════════════════════════════════════
#  REGISTR ZDROJŮ — přidání nového CGM = jeden záznam níž
# ═══════════════════════════════════════════════════════════════════════════

# Libre: max životnost senzoru (dny). Permisivní hodnota (Libre 2 / 2 Plus / 3 /
# 3 Plus = 14–15 d) → označíme až JASNĚ po konci životnosti, nikdy ne platný
# senzor. Pole ``sensor.w`` z /connections ZÁMĚRNĚ nebereme (mobil ho pozoroval
# jako w=60, tj. minuty warm-upu, ne dny — a taky ho ignoruje).
LIBRE_SENSOR_LIFETIME_DAYS = 15
# Libre warm-up po aktivaci (Libre 2 Plus / 3 = 60 min).
LIBRE_WARMUP_MINUTES = 60

_BUILTIN_GUARDS: tuple[CgmSourceGuard, ...] = (
    # ── Libre (LibreLinkUp) ────────────────────────────────────────────────
    # Jediný zdroj, který o senzoru něco říká: /llu/connections vrací objekt
    # `sensor` s aktivací `a`. Přeneseno 1:1 z libre_link_up_poller._sensor_active.
    CgmSourceGuard(
        id="libre_linkup",
        label="Libre",
        source_values=("libre_api", "libre2", "libre3", "libre_ble"),
        provider_reports_sensor_state=True,
        sensor_lifetime_days=LIBRE_SENSOR_LIFETIME_DAYS,
        warmup_minutes=LIBRE_WARMUP_MINUTES,
        # 1min „current" + 15min graphData → 90 min identické hodnoty na mmol/L
        # přesnost je fyziologicky velmi nepravděpodobné.
        frozen_span_minutes=90,
        frozen_min_points=5,
        # Guard pouští `libre_link_up_poller` (B-3: ⛔ ne při příjmu z telefonu).
        server_poller=True,
    ),
    # ── Dexcom (Share) ─────────────────────────────────────────────────────
    # ⚠️ Share API o stavu senzoru NEŘÍKÁ NIC (žádná session, žádný warm-up,
    # žádná expirace — jen Value + WT/ST/DT + Trend). Proto `provider_reports_
    # sensor_state=False` a spoléháme na heuristiku „zamrzlá řada" + na jediný
    # kvalitativní signál, který API dává: Trend.
    CgmSourceGuard(
        id="dexcom_share",
        label="Dexcom",
        source_values=("dexcom_share", "dexcom_g7"),
        provider_reports_sensor_state=False,
        frozen_span_minutes=90,   # 5min kadence → ~19 bodů
        frozen_min_points=8,
        unreliable_trends=frozenset({"notcomputable", "rateoutofrange"}),
        # Guard pouští `dexcom_share_service` (B-3: ⛔ ne při příjmu z telefonu).
        server_poller=True,
    ),
    # ── Syai Tag (oficiální appka Syai → broadcast → telefon) ─────────────
    # ⭐ SYAI-1 (27. 10. 2026, runbook vlny §3.4): plnohodnotný další zdroj
    # vedle Libre / Dexcom. Hodnoty zapisuje JEN telefon (``source='syai_app'``),
    # server Syai cloud nečte (žádné partnerské API). Broadcast o senzoru nic
    # neříká (jen ``date`` + ``sgv`` + ``direction``) ⇒ jako u Dexcomu jen
    # heuristika „zamrzlá řada" na 5min kadenci. Životnost senzoru (14 d)
    # řeší ``services/sensor_lifetime.py`` (``syai_tag``), ⛔ ne guard —
    # bez stavu senzoru od výrobce by označování po 14 dnech jen hádalo.
    # ⛔ Hypo hodnoty se ani tady neoznačují nikdy (platí pro celý guard).
    CgmSourceGuard(
        id="syai",
        label="Syai",
        source_values=("syai_app",),
        provider_reports_sensor_state=False,
        frozen_span_minutes=90,   # 5min kadence → ~19 bodů (jako Dexcom)
        frozen_min_points=8,
        # ⭐ B-3 (majitel 28. 10. 2026: „ohledne tech 90 minut a zamrzle rady
        # -> jednoznacne dodelat i na syai"): poller na serveru NENÍ ⇒ guard
        # se pouští při příjmu z telefonu nad kontextem 90 min z DB.
        server_poller=False,
    ),
    # ── MÍSTO PRO DALŠÍ ZDROJ ──────────────────────────────────────────────
    # Např. Medtronic CareLink, Eversense, Nightscout bridge, přímé BLE (#197).
    # Vzor: id + label + source_values + co o senzoru zdroj umí říct.
    # Když zdroj neumí nic, nech default (jen heuristiky) — to je pořád víc,
    # než měl Dexcom do 8/2026.
)

_REGISTRY: dict[str, CgmSourceGuard] = {g.id: g for g in _BUILTIN_GUARDS}


def register_guard(guard: CgmSourceGuard, *, replace: bool = False) -> None:
    """Zaregistruje CGM zdroj za běhu (testy, pluginy, experimentální zdroje).

    Běžná cesta pro nový zdroj je přidat ho do :data:`_BUILTIN_GUARDS`; tahle
    funkce existuje, aby šlo doplnit zdroj BEZ zásahu do jádra.
    """
    if not replace and guard.id in _REGISTRY:
        raise ValueError(f"CGM guard '{guard.id}' už je zaregistrovaný")
    _REGISTRY[guard.id] = guard


def get_guard_by_id(source_id: str) -> Optional[CgmSourceGuard]:
    return _REGISTRY.get(source_id)


def get_guard_for_source(source_value: str) -> Optional[CgmSourceGuard]:
    """Najde adaptér podle hodnoty ``glucose_readings.source`` (např. 'dexcom_share')."""
    for guard in _REGISTRY.values():
        if source_value in guard.source_values:
            return guard
    return None


def known_guards() -> tuple[CgmSourceGuard, ...]:
    """Všechny zaregistrované zdroje (diagnostika / dokumentace)."""
    return tuple(_REGISTRY.values())


def phone_ingest_guards() -> tuple[CgmSourceGuard, ...]:
    """⭐ B-3 (28. 10. 2026): zdroje, jejichž guard se pouští při příjmu z TELEFONU.

    = všechny zdroje z registru BEZ serverového polleru (``server_poller=False``;
    dnes jen Syai). Libre / Dexcom guard pouští jejich poller ⇒ tady ne
    (chování beze změny). Majitel 28. 10. 2026: *„je vysoce pravdepodobne, ze
    budeme pridavat dalsi vyrobce senzoru"* ⇒ nový zdroj bez polleru dostane
    kontrolu automaticky, jen přidáním do registru.
    """
    return tuple(g for g in _REGISTRY.values() if not g.server_poller)


# ═══════════════════════════════════════════════════════════════════════════
#  JÁDRO — vyhodnocení batche. Při přidání zdroje se tady NIC nemění.
# ═══════════════════════════════════════════════════════════════════════════

def evaluate(
    guard: CgmSourceGuard,
    items: Sequence[_ReadingLike],
    *,
    sensor_state: Optional[SensorState] = None,
    extras: Optional[Sequence[Optional[Mapping]]] = None,
    now: Optional[datetime] = None,
) -> GuardResult:
    """Ke každé položce vrátí příznak kvality (nebo ``None``).

    NIKDY nic nezahazuje ani nepřerovnává — výstupní seznam má stejnou délku
    i pořadí jako ``items``.

    :param sensor_state: co zdroj ví o senzoru (viz :class:`SensorState`).
    :param extras: volitelná per-položková metadata od poskytovatele
        (dnes jen ``{"trend": "Flat"}`` u Dexcomu), index k indexu.
    """
    n = len(items)
    flags: list[Optional[str]] = [None] * n
    if n == 0:
        return GuardResult(flags=flags, counts={})

    state = sensor_state or SensorState.unknown()

    # 1) Stav senzoru od poskytovatele.
    #    * „senzor NENÍ" (present=False) — ⭐ O112 → B (rozhodnutí majitele
    #      26. 9. 2026, V4-20): ⛔ NEplošuje se na celý batch. Kdy byl senzor
    #      sundán, API neříká; Libre /graph ale nese ~12 h reálné historie, a ta
    #      by plošným příznakem zmizela ze statistik (čas v cíli, průměr) —
    #      proti DK11. Značí se jen měření OD okamžiku, kdy server „není"
    #      POPRVÉ uviděl (`state.absent_since`, drží ho poller). Neznámý
    #      okamžik = „od teď" (`now`), ⛔ nikdy zpětně. Zamrzlé řady dál chytá
    #      heuristika `frozen` (krok 4), hypo se neoznačí nikdy (krok 5).
    #    * GAP04 (V4-H 2026-09-26): „senzor PROŠLÝ" (expired=True) se ⛔ NEplošuje
    #      na celý batch. Libre /graph nese ~12 h historie ⇒ plošný příznak
    #      zpětně označil i platná měření z doby PŘED koncem životnosti (a
    #      `glucose_service` ho u existujících řádků trvale doplní). Když známe
    #      `expires_at`, rozhodne čas měření v kroku 2; jen když ho neznáme,
    #      zůstává plošný příznak jako dřív.
    if state.known:
        if state.present is False:
            since = state.absent_since or now or datetime.now(timezone.utc)
            for i, item in enumerate(items):
                ts = _ts(item)
                if ts is not None and ts >= since:
                    flags[i] = FLAG_SENSOR_INACTIVE
        elif state.expired is True and state.expires_at is None:
            flags = [FLAG_SENSOR_EXPIRED] * n

    # 2) Per-položkové okno životnosti / warm-upu (když ho umíme spočítat).
    for i, item in enumerate(items):
        if flags[i] is not None:
            continue
        ts = _ts(item)
        if ts is None:
            continue
        if state.expires_at is not None and ts > state.expires_at:
            flags[i] = FLAG_SENSOR_EXPIRED
        elif (
            state.activated_at is not None
            and guard.warmup_minutes > 0
            # GAP04: warm-up jen OD aktivace — měření před aktivací je ze
            # STARÉHO senzoru a zahřívání nového se ho netýká.
            and state.activated_at <= ts
            and ts < state.activated_at + timedelta(minutes=guard.warmup_minutes)
        ):
            flags[i] = FLAG_WARMUP

    # 3) Trend hlášený poskytovatelem jako nespolehlivý.
    if guard.unreliable_trends and extras:
        for i in range(min(n, len(extras))):
            if flags[i] is not None:
                continue
            meta = extras[i] or {}
            trend = meta.get("trend")
            if isinstance(trend, str) and trend.strip().lower() in guard.unreliable_trends:
                flags[i] = FLAG_TREND_UNRELIABLE

    # 4) Heuristika „zamrzlá řada" (senzor mimo tělo / opakovaná poslední hodnota).
    if guard.frozen_span_minutes > 0 and guard.frozen_min_points > 0:
        _mark_frozen_runs(guard, items, flags)

    # 5) ⛔ HYPO FAIL-OPEN — přebíjí VŠECHNO výše. Musí být poslední.
    for i, item in enumerate(items):
        try:
            if float(item.value) <= HYPO_FAIL_OPEN_MMOL:
                flags[i] = None
        except (TypeError, ValueError):
            flags[i] = None  # nečitelná hodnota → radši nic neoznačuj

    counts: dict[str, int] = {}
    for f in flags:
        if f is not None:
            counts[f] = counts.get(f, 0) + 1
    return GuardResult(flags=flags, counts=counts)


def evaluate_with_context(
    guard: CgmSourceGuard,
    items: Sequence[_ReadingLike],
    context: Sequence[_ReadingLike],
    *,
    now: Optional[datetime] = None,
) -> list[Optional[str]]:
    """⭐ B-3 (28. 10. 2026): guard nad ``context + items``, příznaky JEN pro ``items``.

    Telefon posílá po pár bodech (5min kadence) ⇒ samotný batch 90 min
    „zamrzlé řady" nikdy nepokryje. ``context`` = už uložené body téhož
    uživatele a zdroje z posledních ``frozen_span_minutes`` (načte volající
    z DB). Vrací seznam PŘESNĚ délky ``items`` (index k indexu); kontextové
    body se NEoznačují (jsou už uložené — ⛔ zpětně se nic nemění).
    Stav senzoru telefon nehlásí ⇒ :meth:`SensorState.unknown` (jen heuristiky).
    ⛔ Hypo hodnoty se neoznačí nikdy (krok 5 v :func:`evaluate` platí i tady).
    ⛔ Nic se nezahazuje — jen příznak.
    """
    vse = list(context) + list(items)
    verdict = evaluate(
        guard, vse, sensor_state=SensorState.unknown(), now=now,
    )
    return list(verdict.flags[len(context):])


def _ts(item: _ReadingLike) -> Optional[datetime]:
    ts = getattr(item, "timestamp", None)
    return ts if isinstance(ts, datetime) else None


def _key(item: _ReadingLike):
    """Hodnota pro porovnání „je to pořád totéž číslo?".

    Primárně ``raw_value`` (celé mg/dL — tak to senzor reálně měří); fallback
    na mmol/L zaokrouhlené na desetinu.
    """
    raw = getattr(item, "raw_value", None)
    if isinstance(raw, int):
        return ("mgdl", raw)
    try:
        return ("mmol", round(float(item.value), 1))
    except (TypeError, ValueError):
        return ("na", None)


def _mark_frozen_runs(
    guard: CgmSourceGuard,
    items: Sequence[_ReadingLike],
    flags: list[Optional[str]],
) -> None:
    """Označí souvislé řady identických hodnot delší než práh zdroje.

    Pracuje jen nad tímhle batchem (žádný dotaz do DB — CGM cesta se nesmí
    zpozdit). Krátkodobě plochá glykémie tím nepropadne: práh je 90 minut
    a hypo hodnoty se stejně v kroku 5 odznačí.
    """
    order = [i for i in range(len(items)) if _ts(items[i]) is not None]
    order.sort(key=lambda i: _ts(items[i]))  # type: ignore[arg-type,return-value]
    if len(order) < guard.frozen_min_points:
        return

    run: list[int] = []
    run_key = None
    span = timedelta(minutes=guard.frozen_span_minutes)

    def flush() -> None:
        if len(run) < guard.frozen_min_points:
            return
        first, last = _ts(items[run[0]]), _ts(items[run[-1]])
        if first is None or last is None or (last - first) < span:
            return
        for idx in run:
            if flags[idx] is None:
                flags[idx] = FLAG_FROZEN

    for i in order:
        k = _key(items[i])
        if k[1] is None:
            flush()
            run, run_key = [], None
            continue
        if run_key is not None and k == run_key:
            run.append(i)
        else:
            flush()
            run, run_key = [i], k
    flush()


# ═══════════════════════════════════════════════════════════════════════════
#  ADAPTÉRY ZDROJŮ — jediné místo, kde se řeší formát konkrétního API
# ═══════════════════════════════════════════════════════════════════════════

def _is_num(x: object) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def libre_sensor_state(connection: Mapping, now: datetime) -> SensorState:
    """Stav Libre senzoru z ``GET /llu/connections`` (objekt ``sensor``).

    Přeneseno z ``libre_link_up_poller._sensor_active`` (2026-07), aby existovala
    JEDNA pravda. Sémantika beze změny:

      * žádný objekt ``sensor``          → senzor NENÍ (``present=False``;
        okamžik prvního „není" ``absent_since`` doplní poller z DB — O112 B),
      * ``sensor.a`` (aktivace, epoch s) → spočítáme aktivaci i expiraci,
      * ``sensor`` bez ``a``             → senzor JE, expiraci neumíme ověřit.

    Fail-open směr: „nevíme" nikdy neznamená „označ".
    """
    sensor = connection.get("sensor") if isinstance(connection, Mapping) else None
    if not isinstance(sensor, Mapping):
        return SensorState(known=True, present=False)

    serial = sensor.get("sn") or sensor.get("s")
    serial = serial if isinstance(serial, str) and serial else None

    a = sensor.get("a")
    if not _is_num(a):
        # Přítomný senzor bez aktivace → nelze spočítat expiraci → považuj za OK.
        return SensorState(known=True, present=True, serial=serial)

    try:
        activated = datetime.fromtimestamp(float(a), tz=timezone.utc)
    except (OverflowError, OSError, ValueError):
        return SensorState(known=True, present=True, serial=serial)

    expires = activated + timedelta(days=LIBRE_SENSOR_LIFETIME_DAYS)
    return SensorState(
        known=True,
        present=True,
        expired=now > expires,
        serial=serial,
        activated_at=activated,
        expires_at=expires,
    )


def dexcom_reading_extras(raw_reading: object) -> dict:
    """Per-položková metadata z pydexcom ``GlucoseReading``.

    ⚠️ CO DEXCOM SHARE REÁLNĚ DÁVÁ: endpoint
    ``ReadPublisherLatestGlucoseValues`` vrací na hodnotu jen ``Value`` (mg/dL),
    razítka ``WT``/``ST``/``DT`` a ``Trend``. **Žádný stav senzoru, žádnou
    session, žádný warm-up ani expiraci.** pydexcom z toho vystaví
    ``value / mg_dl / mmol_l / datetime / trend / trend_direction /
    trend_description / trend_arrow`` — nic víc tam není.

    Trend proto bereme jako jediný kvalitativní signál od poskytovatele:
    ``NotComputable`` / ``RateOutOfRange`` = senzor si sám není jistý.
    Hodnota ``None`` (trend 0) se ZÁMĚRNĚ nepoužívá — vyskytuje se běžně po
    startu session i po každé díře v datech, označovat by to znamenalo šum.
    """
    trend = getattr(raw_reading, "trend_direction", None)
    if not isinstance(trend, str):
        trend = getattr(raw_reading, "trend_description", None)
    return {"trend": trend} if isinstance(trend, str) else {}


# ═══════════════════════════════════════════════════════════════════════════
#  ČTENÁŘI PŘÍZNAKU — pomocník pro dotazy
# ═══════════════════════════════════════════════════════════════════════════

def stats_exclusion_clause(column):
    """SQL podmínka „tuhle hodnotu pusť do statistik".

    Použití::

        from services import cgm_ingest_guard as cgm_guard
        ...
        .where(cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag))

    Historické řádky mají ``quality_flag IS NULL`` → projdou (žádná ztráta dat
    zpětně). ``trend_unreliable`` taky projde (viz :data:`STATS_EXCLUDED_FLAGS`).
    """
    return or_(
        column.is_(None),
        column.notin_(tuple(sorted(STATS_EXCLUDED_FLAGS))),
    )
