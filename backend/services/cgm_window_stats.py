"""CGM statistiky za POSUVNÉ okno (výchozí 24 h) — podklad pro displej hodinek.

PROČ TENHLE MODUL VZNIKL
------------------------
Garmin widget má obrazovku „Statistiky", ale ``GET /garmin-ciq/current``
statistiky neposílal, takže widget poctivě psal „nedostupne". Doplnit je jde
snadno — a přesně proto je tenhle modul samostatný a takhle upovídaný:

⛔⛔ **STATISTIKY NA ZÁPĚSTÍ SE NESMÍ ROZEJÍT S REPORTEM PRO LÉKAŘE.**
Kdyby hodinky ukázaly jiný TIR než dokument, který jde doktorce, je to HORŠÍ,
než kdyby hodinky neukazovaly nic: pacient by přišel na kontrolu s číslem,
které v kartě není, a nikdo by nevěděl, které z nich lže.

Tenhle přesný typ chyby v projektu **už jednou byl** — nález **AUD8-004**:
denní karta reportu počítala TIR z FIXNÍCH prahů 3,9–10,0, zatímco headline
z prahů pacienta. Dvě čísla, jeden dokument. Opraveno 2026-07-30 tím, že se
oboje přepojilo na ``glucose_stats.glucose_band_percentages`` se **stejnými**
prahy. Tenhle modul do téhle jediné cesty vstupuje taky.

⛔ DVĚ TROJICE ČÍSEL — A JEN JEDNA JE „ROZDĚLENÍ CELKU" (2026-08-27)
-------------------------------------------------------------------
Hodinky ukázaly na stránce „Statistiky" **17 % nízko / 88 % v cíli / 0 %
vysoko = 105 %**. Nebyla to chyba výpočtu: ``tbr`` má fixní klinický práh
3,9, kdežto ``tir`` začíná na prahu pacienta — a ten měl cíl začínající POD
3,9, takže se pásma překrývala. Tři čísla pod popisky „nízko / v cíli /
vysoko" ale každý čte jako rozdělení celku.

Proto :class:`WindowStats` od té doby nese i :attr:`WindowStats.below`
(% pod prahem pacienta). ``below + tir + tar`` je **rozklad** a sečte se na
100 % vždy — to je trojice pro displej. Klinické ``tbr`` (< 3,9) zůstává,
ale patří vedle jako **samostatný, jinak popsaný údaj** („z toho pod 3,9"),
ne do trojice. Stejně to od 2026-08-27 kreslí i report (stohovaný pruh
„Cas v rozmezich" v ``routers/report_html.py``).

TŘI VĚCI, KTERÉ SE SDÍLÍ (a ⛔ NIKDY se nekopírují)
---------------------------------------------------
1. **Definice pásem** = :func:`services.glucose_stats.glucose_band_percentages`.
   Tatáž funkce, kterou volá ``routers/export_report.py`` (headline i denní
   karty) i ``routers/statistics.py``. ⛔ Žádné vlastní ``sum(1 for v ...)``.
2. **Filtr kvality** = :func:`services.cgm_ingest_guard.stats_exclusion_clause`.
   Tentýž objekt, na který deleguje ``export_report.cgm_quality_clause()``.
   Fantomové hodnoty ze senzoru mimo tělo (``frozen``), po expiraci, ve
   warm-upu a z neaktivního senzoru se do statistik NEPOČÍTAJÍ.
   ⚠️ ``trend_unreliable`` se ZÁMĚRNĚ nevylučuje (chybějící šipka ≠ špatná
   hodnota) — a hypoglykémie se neztratí nikdy, guard hodnoty ≤ 4,0 mmol/L
   vůbec neoznačuje (``HYPO_FAIL_OPEN_MMOL``).
3. **Prahy** = ``user_profiles.target_low`` / ``target_high``, výchozí
   3,9 / 10,0 — viz :func:`resolve_targets`, doslova tatáž větev jako
   ``export_report.build_report_data`` (řádky ~4943).
   ⚠️ Bod 1 říká „tatáž funkce" — to o ``routers/statistics.py`` platilo
   vždy, **prahy** ale ⛔ ne: do 18. 9. 2026 volal ``/cgm-stats`` i
   ``/daily-tir`` ``glucose_band_percentages(values)`` BEZ prahů (fixní
   3,9–10,0), takže obrazovka „Statistiky" v appce ukazovala jiný TIR než
   report (`GB-REP-TIR-STATS`). ✅ Od 18. 9. 2026 bere ``statistics.py``
   prahy přes ``_resolve_user_targets`` → :func:`resolve_targets` z TOHOTO
   modulu ⇒ hodinky, appka i report jedou stejnou cestou **i v prazích**
   (`GB-REP-CGMWINDOW-DOC` uzavřeno 23. 9. 2026).

ČASOVÉ PÁSMO — proč tu žádné není
---------------------------------
Report bucketuje po **kalendářních dnech**, a proto musí řešit zónu uživatele
(nález AUDIT-FIX 2026-07 kap. 1: ``func.date()`` nad UTC posouvalo noční čtení
o den). Tady je okno **posuvné** — „posledních 24 h od teď" — takže žádná
půlnoc ani kalendářní den do výpočtu nevstupuje a zóna ho nemůže ovlivnit.
Je to tentýž způsob, jakým okno počítá ``/garmin-ciq/history``
i ``/statistics/cgm-stats`` (``datetime.now(timezone.utc) - timedelta(...)``).
Zóna se tu používá **jediné k jedné věci**: k arbitráži CGM zdrojů, kde ji
chce report (viz :func:`_primary_source`).

⛔ NENÍ TO KLINICKÝ DOKUMENT
----------------------------
Displej na zápěstí. Z ničeho tady nesmí vzniknout alarm ani dávka; klinický
výstup zůstává report. Proto je i práh „dost dat" (:data:`MIN_READINGS`)
záměrně mnohem nižší než ATTD (≥ 70 % ze 14 dnů) — viz komentář u konstanty.
"""
from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from services import cgm_ingest_guard as cgm_guard
from services import glucose_stats as gs
from utils.logging import get_logger

logger = get_logger(__name__)

#: Výchozí okno. 24 h = kompromis mezi „vidím dnešek" a „jedna špatná hodina
#: to nerozhodí". Posílá se v odpovědi jako ``window_h`` — ⛔ TIR bez uvedeného
#: okna je nesdělitelné číslo.
DEFAULT_WINDOW = timedelta(hours=24)

#: Minimální počet čtení, ze kterých má smysl procenta vůbec spočítat.
#:
#: ⛔ POD TÍMHLE PRAHEM SE VRACÍ ``None``, NE NULA. Nula je tvrzení „byl jsi
#: 0 % času v cíli" — u nového uživatele je to lež a na hodinkách vypadá
#: identicky jako katastrofa. Widget umí zobrazit „nedostupne".
#:
#: PROČ 12: dvanáct čtení ≈ 1 hodina pětiminutového CGM. Pod tím má jedno
#: jediné čtení váhu > 8 procentních bodů, takže „TIR 33 %" znamená jen
#: „jedna hodnota ze tří byla mimo". Zároveň je to ZÁMĚRNĚ mnohem měkčí
#: kritérium než klinické (ATTD/Battelino 2019 chce ≥ 70 % pokrytí ze 14 dnů) —
#: tohle je informativní displej, ne dokument pro lékaře, a po výměně senzoru
#: by tvrdý práh nechal hodinky němé půl dne. Poctivost zajišťuje ``count``,
#: který jde v odpovědi s sebou.
MIN_READINGS = 12

#: Výchozí cílové rozmezí (ADA/ATTD). ⚠️ Musí sedět s ``export_report``
#: (``_tir_low``/``_tir_high``) i s ``user_profiles`` server_default.
DEFAULT_TIR_LOW = 3.9
DEFAULT_TIR_HIGH = 10.0

#: ⚠️ Zdroje, které nejsou senzor. Shodné s reportem
#: (``export_report._load_cgm_sources``): ruční zadání a mock zkreslují
#: TIR/CV/průměr, protože se měří v jiných okamžicích než senzor
#: (typicky když si člověk sáhne na pásek — tedy nereprezentativně).
NON_SENSOR_SOURCES = ("manual", "mock")

# ── Krátká cache ────────────────────────────────────────────────────────────
#: TTL cache výsledku. ⚠️ NENÍ to optimalizace běžné kadence — hodinky se ptají
#: po 5 minutách, takže do 60 s se běžný cyklus netrefí. Chrání to jiné věci:
#:   * background service volá ``/current`` hned po dávce a otevřený widget
#:     si o něj řekne znovu (kontrakt v2, sekce 4 + NAVRH-UI),
#:   * retry po timeoutu BLE,
#:   * druhé zařízení téhož uživatele.
#: PROČ PRÁVĚ 60 s: nejhustší zdroj (Libre, ~1 čtení/min) stihne za tu dobu
#: přidat NEJVÝŠ jedno čtení. Při ~288 čteních v okně to posune TIR o ≤ 0,35
#: procentního bodu — pod zaokrouhlení na desetiny by to bylo vidět, ale
#: klinicky ani zobrazovacím způsobem to nic nemění. Delší TTL už by dokázalo
#: zamlčet, že pacient půl hodiny stoupá.
CACHE_TTL_S = 60.0

#: Strop cache. Per proces (gunicorn worker), takže jde jen o paměť; při
#: přetečení se cache celá zahodí — je to jen zrychlovač, ne zdroj pravdy.
CACHE_MAX_ENTRIES = 512

#: ``{(user_id, tir_low, tir_high, window_s): (expires_monotonic, výsledek)}``
#: ⚠️ Prahy JSOU součástí klíče — když si uživatel změní cílové rozmezí,
#: nesmí mu hodinky ještě minutu ukazovat procenta ze starých prahů.
#: Cachuje se i ``None`` (nový uživatel bez dat by jinak platil dotaz každých
#: 5 minut donekonečna).
_cache: dict[tuple, tuple[float, Optional["WindowStats"]]] = {}


@dataclass(frozen=True)
class WindowStats:
    """Statistiky za okno. Všechny glykemické hodnoty jsou v **mmol/L**.

    ⚠️ Převod na mg/dL je čistě ZOBRAZOVACÍ a dělá ho až volající (kanonická
    jednotka v DB i ve výpočtech je mmol/L — viz ``glucose_readings.value``).
    """

    #: Délka okna v hodinách — musí jít ven s procenty (viz docstring modulu).
    window_h: int
    #: % času v cíli. Pásmo ``tir_low ≤ v ≤ tir_high`` (prahy pacienta).
    tir: float
    #: % času nízko. ⚠️ Pásmo ``v < 3,9`` — **FIXNÍ klinický práh**, ne
    #: ``tir_low``. Tak to má report (``gs.glucose_band_percentages``: tbr1)
    #: i konsenzus ATTD 2019: „nízko" je klinická událost, ne osobní preference.
    #: ⛔ NEPATŘÍ do trojice zobrazené jako rozdělení celku — na to je
    #: :attr:`below` (viz :attr:`bands_sum_to_100`).
    tbr: float
    #: ⭐ % času **pod cílem pacienta** (``v < tir_low``) — 2026-08-27.
    #: Spolu s ``tir`` a ``tar`` tvoří ROZKLAD, který se sečte na 100 %.
    #: Při ``tir_low`` == 3,9 je shodné s :attr:`tbr`.
    below: float
    #: % času vysoko. Pásmo ``v > tir_high`` (práh pacienta), kumulativně
    #: včetně TAR2 — v reportu tar1.
    tar: float
    #: Průměrná glykémie (mmol/L), 2 desetinná místa jako v reportu.
    avg: float
    #: Kolik čtení se do výpočtu SKUTEČNĚ započítalo (po filtru kvality
    #: i po výběru zdroje). ⚠️ Bez tohohle čísla se procentům nedá věřit.
    count: int
    #: Prahy, ze kterých pásma vznikla — ať je odpověď sebepopisná a widget
    #: nemusí nic hádat ani dopočítávat.
    tir_low: float
    tir_high: float

    @property
    def sums_to_100(self) -> bool:
        """⚠️ ``tir + tbr + tar`` **nemusí** dát 100 (a je to správně).

        ``tbr`` má fixní práh 3,9, zatímco ``tir`` začíná na ``tir_low``.
        Když má pacient cíl třeba 4,5–9,0, hodnoty mezi 3,9 a 4,5 nejsou ani
        „v cíli", ani klinicky „nízko" — v součtu tedy chybí. A když má cíl
        začínající POD 3,9 (např. 3,5–10,0), pásma se naopak překrývají a
        součet přeleze 100 % (reálný nález 2026-08-27: 17 + 88 + 0 = 105 %).
        Report se chová stejně.
        ⛔ Widget proto NESMÍ jedno pásmo dopočítávat z ostatních — a hlavně
        NESMÍ tuhle trojici ukázat jako rozdělení celku. Na to je
        :attr:`bands_sum_to_100`.
        """
        return round(self.tir + self.tbr + self.tar, 1) == 100.0

    @property
    def bands_sum_to_100(self) -> bool:
        """⭐ ``below + tir + tar`` dá 100 **vždycky** — je to rozklad.

        Všechna tři pásma vycházejí z prahů pacienta a jsou disjunktní
        (``v < tir_low`` / ``tir_low ≤ v ≤ tir_high`` / ``v > tir_high``),
        takže tuhle trojici JE možné zobrazit jako rozdělení celku.
        ⚠️ Tolerance 0,1 je jen na zaokrouhlení jednotlivých pásem na desetiny
        (např. 33,3 + 33,3 + 33,3), ne na chybu v definici.
        """
        return abs(self.below + self.tir + self.tar - 100.0) <= 0.1


def resolve_targets(target_low, target_high) -> tuple[float, float]:
    """Cílové rozmezí z profilu → (tir_low, tir_high).

    ⛔ **Doslova tatáž větev jako report** (``export_report.build_report_data``,
    ~ř. 4943)::

        _tir_low = float(up.target_low) if up and up.target_low else 3.9

    Včetně toho, že ``0`` propadne na výchozí hodnotu (``if ... else``, ne
    ``is None``) — nula jako cílová mez nedává smysl a report to řeší takhle.

    ⚠️ ZÁMĚRNĚ se tu **nekontroluje**, že ``low < high``. Kdyby si uživatel
    prohodil meze, report ukáže TIR 0 % — a hodinky musí ukázat TOTÉŽ.
    „Chytřejší" fail-safe jen tady by obě čísla rozešel, což je přesně to,
    čemu celý tenhle modul brání.
    """
    low = float(target_low) if target_low else DEFAULT_TIR_LOW
    high = float(target_high) if target_high else DEFAULT_TIR_HIGH
    return low, high


def _primary_source(rows, tz) -> Optional[str]:
    """Ze kterého CGM zdroje se počítá, když jich v okně běželo víc.

    ⛔ MÍCHAT DVA SENZORY NELZE. Libre dává ~1 čtení/min, Dexcom ~1/5 min —
    slitý proud by vážil Libre pětinásobně a TIR by nebyl ani jednoho z nich.
    Report to řeší arbitráží (``export_report._resolve_cgm_sources``), a tak
    ji tu **voláme, ne kopírujeme**: ta funkce normalizuje na kadenci zdroje,
    takže hustší senzor nevyhraje jen počtem bodů.

    Import je LÍNÝ: ``export_report`` je obří router a tenhle modul se
    importuje z ``garmin_ciq`` při startu (kruh přes routery).

    FAIL-SAFE: kdyby arbitráž jakkoli selhala, vezme se zdroj s NEJVÍC čteními.
    ⛔ Nikdy „všechny dohromady" — jeden zdroj je vždycky lepší než slitina.
    """
    sources = {r.source for r in rows}
    if len(sources) <= 1:
        return next(iter(sources), None)
    try:
        from routers.export_report import _resolve_cgm_sources

        # period_days=1: okno je 24 h. Segmenty (druhá půlka návratu) tady
        # nepoužíváme — na 24h okně by přinesly nanejvýš jedno přepnutí
        # senzoru, ale zato vlastní kopii `_cgm_segment_clause` v Pythonu.
        primary, _segments = _resolve_cgm_sources(rows, tz, 1)
        if primary:
            return primary
    except Exception as exc:  # noqa: BLE001
        logger.warning("cgm_window_stats.arbitration_failed", error=str(exc)[:200])
    counts: dict[str, int] = {}
    for r in rows:
        counts[r.source] = counts.get(r.source, 0) + 1
    return max(counts.items(), key=lambda item: (item[1], item[0]))[0]


async def compute_window_stats(
    db: AsyncSession,
    user_id: int,
    *,
    now: datetime,
    tir_low: float,
    tir_high: float,
    tz=None,
    window: timedelta = DEFAULT_WINDOW,
    min_readings: int = MIN_READINGS,
    use_cache: bool = True,
) -> Optional[WindowStats]:
    """Statistiky za posledních ``window`` — nebo ``None``, když není z čeho.

    ⛔ ``None`` znamená „nemám co říct". NIKDY se nevrací vynulovaný objekt;
    „0 % v cíli" je tvrzení, a to nepravdivé.

    VÝKON (``/current`` volají hodinky každých 5 minut)
    ---------------------------------------------------
    * **Jeden** dotaz, krytý indexem ``ix_glucose_readings_user_timestamp``
      (``user_id, timestamp``) — přesně ten tvar predikátu, který používáme.
    * Vybírají se tři sloupce, ne ORM entity: za 24 h je to 288 řádků
      (Dexcom) až 1440 (Libre), tedy jednotky až desítky kB.
    * Proti tomu, co ``/current`` dělá stejně (``_compute_server_iob``
      prochází inzulinový ledger a počítá model IOB — exponenciála oref0), je tohle
      levnější položka odpovědi.
    * ⛔ **Vědomě to NENÍ jeden agregační SQL dotaz** (``COUNT(*) FILTER
      (WHERE value BETWEEN ...)``). Bylo by to o něco levnější, ale znamenalo
      by to **napsat definici TIR podruhé, v SQL** — a druhá definice je
      přesně ta vada (AUD8-004), které se celý modul vyhýbá. Ušetřených pár
      milisekund nestojí za riziko, že se report a hodinky rozejdou.
    * Nad tím ještě :data:`CACHE_TTL_S` (60 s) — viz komentář u konstanty.
    """
    window_h = max(1, int(round(window.total_seconds() / 3600)))
    key = (user_id, tir_low, tir_high, window.total_seconds())
    if use_cache:
        hit = _cache.get(key)
        if hit is not None and hit[0] > time.monotonic():
            return hit[1]

    since = now - window
    rows = (
        await db.execute(
            select(
                GlucoseReading.source,
                GlucoseReading.timestamp,
                GlucoseReading.value,
            ).where(
                GlucoseReading.user_id == user_id,
                GlucoseReading.timestamp >= since,
                # ⚠️ Nic z budoucnosti — stejně jako
                # `GlucoseReadingRepository.list_recent_for_arbitration`.
                # Hodinky/telefon s rozhozenými hodinami by jinak dostaly do
                # okna hodnotu, která se ještě „nestala".
                GlucoseReading.timestamp <= now,
                # ── Základní filtr, SHODNÝ s reportem (CGM_SENSOR_ONLY) ──
                GlucoseReading.source.notin_(NON_SENSOR_SOURCES),
                GlucoseReading.is_calibration == False,  # noqa: E712
                GlucoseReading.is_deleted == False,  # noqa: E712
                # ⭐ FILTR KVALITY — tentýž objekt, na který deleguje
                # `export_report.cgm_quality_clause()`. Fantomové hodnoty
                # (senzor mimo tělo / po expiraci / warm-up) se do statistik
                # NEPOČÍTAJÍ. ⛔ Nikdy to nepřepisovat ručně.
                cgm_guard.stats_exclusion_clause(GlucoseReading.quality_flag),
            )
        )
    ).fetchall()

    stats = _summarize(
        rows,
        tz=tz,
        tir_low=tir_low,
        tir_high=tir_high,
        window_h=window_h,
        min_readings=min_readings,
    )
    if use_cache:
        _remember(key, stats)
    return stats


def _summarize(
    rows,
    *,
    tz,
    tir_low: float,
    tir_high: float,
    window_h: int,
    min_readings: int,
) -> Optional[WindowStats]:
    """Čistá část výpočtu (bez DB) — tady se sdílené funkce opravdu volají."""
    if len(rows) < min_readings:
        return None

    primary = _primary_source(rows, tz)
    values = [
        r.value for r in rows if r.source == primary and r.value is not None
    ]
    # Druhá kontrola po výběru zdroje: v okně mohlo být 200 čtení, ale
    # z vítězného senzoru jen pět (právě se nasadil).
    if len(values) < min_readings:
        return None

    # ⭐⭐ JEDINÉ MÍSTO, KDE VZNIKÁ TIR. Tatáž funkce a tytáž pásma jako
    # v reportu (`export_report`, ~ř. 5027) i v `/statistics/cgm-stats`.
    bands = gs.glucose_band_percentages(values, tir_low=tir_low, tir_high=tir_high)
    # Průměr taky sdílenou funkcí — report dělá `gs.mean_sd_cv(values)` a
    # `round(avg, 2)` (ř. 5013–5014).
    avg, _sd, _cv = gs.mean_sd_cv(values)

    return WindowStats(
        window_h=window_h,
        # Zaokrouhlení na 1 desetinu = shodně s reportem
        # (`cgm.tir_percent = round(_bands["tir"], 1)`).
        tir=round(bands["tir"], 1),
        tbr=round(bands["tbr1"], 1),
        # ⭐ Rozklad dle prahů pacienta (2026-08-27) — jediná trojice, kterou
        # smí widget ukázat jako „pod cílem / v cíli / nad cílem".
        below=round(bands["below_target"], 1),
        tar=round(bands["tar1"], 1),
        avg=round(avg, 2),
        count=len(values),
        tir_low=tir_low,
        tir_high=tir_high,
    )


def _remember(key: tuple, stats: Optional[WindowStats]) -> None:
    """Ulož do cache; při přetečení zahoď propadlé, případně celou."""
    if len(_cache) >= CACHE_MAX_ENTRIES:
        now_m = time.monotonic()
        for k in [k for k, v in _cache.items() if v[0] <= now_m]:
            _cache.pop(k, None)
        if len(_cache) >= CACHE_MAX_ENTRIES:
            _cache.clear()
    _cache[key] = (time.monotonic() + CACHE_TTL_S, stats)


def clear_cache() -> None:
    """Zahoď cache. Pro testy a pro případ, kdy je potřeba čerstvý výsledek."""
    _cache.clear()
