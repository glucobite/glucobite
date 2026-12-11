"""⭐ JEDINÉ místo, kde se rozhoduje, ZE KTERÉHO NÁRAMKU je denní hodnota.

═══════════════════════════════════════════════════════════════════════════
PROČ TENHLE MODUL VŮBEC JE
═══════════════════════════════════════════════════════════════════════════
Uživatel může mít Garmin, Ouru i telefon (Health Connect) **současně**, a
každý z nich hlásí část týchž veličin. Bez pravidla „kdo vyhrává" se odpověď
liší podle toho, KDO se ptá — a přesně to se v projektu už stalo: nález
**AUD8-004** byl TIR spočítaný v jednom reportu dvakrát jinak.

Pro CGM tuhle roli hraje ``services/cgm_source_priority.py``. Pro nárameky
existovala jen funkce ``resolved_daily`` **uvnitř routeru** ``export_report``,
takže:
  * ``services/proactive_alerts_service`` si ji musel tahat lazy importem,
    aby obešel kruh,
  * ``_resolved_sleep_by_date`` měla pořadí zdrojů zadrátované ZVLÁŠŤ
    a per-user volbu ignorovala,
  * ``calculate_activity_cgm`` si kroky brala úplně jinou cestou,
  * tabulka „Zdroje dat" v reportu měla zdroje **natvrdo** (`heart_rate →
    Health Connect`) bez ohledu na to, kdo reálně vyhrál.
Čtyři cesty, čtyři možné odpovědi. Tenhle modul je sjednocuje.

⛔ HRANICE (co tenhle modul NESMÍ)
----------------------------------
1. **Nevstupuje do výpočtu dávky.** Rozhoduje, KTERÁ hodnota se zobrazí, ne
   jak se z ní počítá inzulín. Do kalkulačky bolusu se odsud nic nevolá.
2. **Nevstupuje do alarmů.** Hypo/hyper alarmy jedou z CGM a mají vlastní
   cestu (``cgm_source_priority.select_for_alarm`` — 🔁 K2-1, 25. 9. 2026:
   prioritní CGM senzor platí i pro alarmy; do té doby „každý zdroj zvlášť").
   Nárameková priorita je pro POPIS, ne pro poplach.
3. **Nesčítá.** Viz „DVOJÍ ZAPOČTENÍ" níž.

⭐ PRAVIDLO PRIORIT — PER METRIKA, NE PER ZAŘÍZENÍ
═══════════════════════════════════════════════════════════════════════════
Priorita se rozhoduje **u každé veličiny zvlášť**, protože žádné zařízení není
lepší ve všem:

| veličina                     | pořadí                                  | proč                                                                   |
|------------------------------|-----------------------------------------|------------------------------------------------------------------------|
| spánek (délka i fáze)        | Oura → Garmin → Health Connect          | ⛔ Connect IQ spánek NEVYSTAVUJE (ověřeno, nezkoušet). Garmin sem hlásí jen když je připojený účet; Oura ho měří primárně. |
| HRV, readiness, sleep score  | **jen Oura**                            | ⛔ Connect IQ HRV nevystavuje. Jiný zdroj neexistuje.                   |
| klidový tep                  | Oura → Garmin → Health Connect          | Oura ho měří ve spánku (nejčistší podmínky); Garmin dodává vlastní 7denní průměr. |
| tep (okamžitý), stres, body battery | **Garmin**                       | ⭐ Widget v2 posílá celou `SensorHistory` (~1440 vzorků/den místo ~288). Stres a body battery jiný zdroj nemá. |
| kroky                        | Garmin → Health Connect                 | ⚠️ oba je hlásí → riziko dvojího započtení, viz níž.                    |
| SpO₂ (průměr)                | Oura → Garmin → Health Connect          | Oura měří celou noc souvisle; Garmin jen občas (viz `spo2_measurements`). |
| SpO₂ (minimum, počet měření) | **jen Garmin**                          | Oura ani HC tyhle dvě hodnoty nedodávají.                              |
| respirace                    | **jen Garmin**                          | Oura ji do naší tabulky neukládá (je jen v `raw_json`), HC ji nemá.    |
| kalorie                      | Garmin → Health Connect                 | oba kumulativní denní čítač                                            |
| patra, aktivní minuty, vzdálenost | **jen Garmin**                     | jiný zdroj je nedodává                                                 |

Uživatel může výchozí pořadí **přepsat** (``user_profiles.
data_source_preferences``, plochý klíč per rodina metrik). Přepsání jen
posune zvolený zdroj na první místo — **ostatní zůstávají jako záloha**, aby
volba „Oura" neznamenala díru v datech ve dnech, kdy prstýnek nebyl nabitý.

⭐⛔ DVOJÍ ZAPOČTENÍ KROKŮ
═══════════════════════════════════════════════════════════════════════════
Garmin i telefon (Health Connect) hlásí kroky za týž den. ⛔ **NIKDY se
nesčítají.** Rozhodování je „první zdroj s hodnotou vyhrává a KONČÍ SE"
(``break`` v ``resolve_daily``) — per den, ne per období, takže se ani nemíchá
polovina dne z jednoho a polovina z druhého zdroje.

⚠️ Zbytkové riziko, které tenhle modul NEUMÍ odstranit: uvnitř JEDNOHO
``health_connect_daily.steps`` už může být hodnota zdvojená samotným Health
Connectem (hodinky + telefon jako dva přispěvatelé). To se řeší na mobilu při
čtení z HC; server nemá jak to poznat (``data_sources`` je volný text).
Právě proto je Garmin u kroků **první** — jeho číslo je z jednoho zařízení.

⭐⛔ NULA KROKŮ JE NAMĚŘENÁ HODNOTA (18. 9. 2026)
═══════════════════════════════════════════════════════════════════════════
``steps = 0`` se **nezahazuje**, pokud je ve stejném řádku *svědek* (sloupec
z realtime vzorků — stres, body battery, průměrný tep), který dokládá, že
zdroj ten den měřil. Celé odůvodnění, seznam svědků a známá rizika jsou
u ``_ZERO_WITNESS`` níž. ⛔ ``calories`` se to NETÝKÁ — viz ``_ZERO_IS_REAL``.

⭐ PROVENIENCE — MUSÍ BÝT POZNAT, ODKUD HODNOTA JE
═══════════════════════════════════════════════════════════════════════════
Každá vrácená hodnota nese ``source``. Bez toho nejde vysvětlit skok v datech
při výměně zařízení (Oura → Garmin má u klidového tepu jinou definici i jiné
podmínky měření) a model by se učil na řadě, která je uprostřed slepená ze
dvou různých veličin. ⛔ Nikdy nevracet holé číslo bez zdroje.

⚠️ Známé zlomy v řadách (kdo interpretuje, musí o nich vědět):
  * ``resting_hr``: dny do 27. 8. 2026 z Garminu = ``MIN(HR)`` za den (chybný
    dopočet, nález B2), od 28. 8. = Garminův **sedmidenní klouzavý průměr**.
  * ``resting_hr`` z Oury = **nejnižší tep v noci**, což je zase jiná veličina
    než Garminův sedmidenní průměr. Přepnutí zdroje = skok v řadě.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date as _date
from typing import Any, Mapping, Optional, Sequence

from models.garmin_daily_data import GarminDailyData
from models.health_connect_daily import HealthConnectDaily
from models.oura_daily_readiness import OuraDailyReadiness
from models.oura_daily_sleep import OuraDailySleep

# ── zdroje ────────────────────────────────────────────────────────────────
# ⭐ 2026-09-09: klíče i názvy zdrojů bydlí v JEDINÉM registru
# ``services/wearable_source_registry.py`` (tam je i detekce „uživatel to MÁ"
# a texty pro report). Tady se jen zrcadlí, ať čtenáři, kteří importují
# ``SOURCE_LABELS`` / ``SOURCE_IDS`` jménem, dál fungují. ⛔ Nový zdroj se
# NEPŘIDÁVÁ sem — přidává se do registru (a jeho metriky do ``_REGISTRY`` níž).
from services.wearable_source_registry import REGISTRY as _SOURCE_REGISTRY

SOURCE_LABELS: dict[str, str] = {s.key: s.label for s in _SOURCE_REGISTRY}
SOURCE_IDS: tuple[str, ...] = tuple(SOURCE_LABELS)

#: Mapování hodnot, které posílá mobilní appka, na ID zdroje. „auto"
#: a cokoli neznámého = žádná preference (výchozí pořadí registru).
SOURCE_KEY_MAP: dict[str, str] = {
    "oura_ring": "oura",
    "oura": "oura",
    "garmin_ciq": "garmin",
    "garmin": "garmin",
    "health_connect": "health_connect",
}

#: Metrika → plochý klíč v ``user_profiles.data_source_preferences``.
#: ⚠️ Klíčů je ZÁMĚRNĚ míň než metrik: uživatel volí RODINU („kroky a ostatní
#: čítače pohybu"), ne každý sloupec zvlášť. Jinak by nastavení mělo dvacet
#: přepínačů, kterým nikdo nerozumí.
PREF_KEY_MAP: dict[str, str] = {
    "sleep_duration": "sleep", "sleep_score": "sleep", "readiness": "sleep",
    "hrv": "hrv",
    "resting_hr": "hr",
    "steps": "steps", "calories": "steps", "floors": "steps",
    "active_minutes": "steps", "distance": "steps",
    "stress": "stress",
    "body_battery_high": "bb", "body_battery_low": "bb",
    "spo2_avg": "spo2", "spo2_min": "spo2", "spo2_measurements": "spo2",
    "respiration_avg": "respiration", "respiration_min": "respiration",
}


@dataclass(frozen=True)
class MetricSource:
    """Jeden zdroj jedné metriky: odkud (tabulka) a čím (sloupec)."""
    source: str
    model: Any
    column: str


@dataclass(frozen=True)
class ResolvedPoint:
    """Hodnota pro jeden den — ⭐ VŽDY se zdrojem, nikdy holé číslo."""
    value: Any
    source: str

    def to_json(self) -> dict:
        return {"value": self.value, "source": self.source,
                "source_label": SOURCE_LABELS.get(self.source, self.source)}


#: ⭐ Registr priorit. Pořadí v tuple = pořadí priority. Přidání dalšího
#: náramku = přidání položky sem, čtenáři se nemění.
_REGISTRY: dict[str, tuple[MetricSource, ...]] = {
    # ── spánek: Connect IQ ho NEVYSTAVUJE (ověřeno) → Oura je primární ────
    "sleep_duration": (
        MetricSource("oura", OuraDailySleep, "total_sleep_seconds"),
        MetricSource("garmin", GarminDailyData, "sleep_duration_seconds"),
        MetricSource("health_connect", HealthConnectDaily, "sleep_duration_seconds"),
    ),
    "sleep_score": (MetricSource("oura", OuraDailySleep, "score"),),
    # ⛔ HRV umí JEN Oura. Connect IQ ji nevystavuje — nezkoušet znovu.
    "hrv": (MetricSource("oura", OuraDailySleep, "average_hrv"),),
    "readiness": (MetricSource("oura", OuraDailyReadiness, "score"),),
    "resting_hr": (
        MetricSource("oura", OuraDailySleep, "lowest_heart_rate"),
        MetricSource("garmin", GarminDailyData, "resting_heart_rate"),
        MetricSource("health_connect", HealthConnectDaily, "resting_heart_rate"),
    ),
    # ── stres a body battery: jiný zdroj je nemá ─────────────────────────
    "stress": (MetricSource("garmin", GarminDailyData, "avg_stress"),),
    "body_battery_high": (MetricSource("garmin", GarminDailyData, "body_battery_high"),),
    "body_battery_low": (MetricSource("garmin", GarminDailyData, "body_battery_low"),),
    # ── pohybové čítače ⚠️ dva zdroje → viz „DVOJÍ ZAPOČTENÍ" v hlavičce ──
    "steps": (
        MetricSource("garmin", GarminDailyData, "steps"),
        MetricSource("health_connect", HealthConnectDaily, "steps"),
    ),
    "calories": (
        MetricSource("garmin", GarminDailyData, "calories"),
        MetricSource("health_connect", HealthConnectDaily, "calories"),
    ),
    "floors": (MetricSource("garmin", GarminDailyData, "floors_climbed"),),
    "active_minutes": (MetricSource("garmin", GarminDailyData, "active_minutes"),),
    "distance": (MetricSource("garmin", GarminDailyData, "distance_meters"),),
    # ── dýchání a saturace (migrace 0078) ────────────────────────────────
    "spo2_avg": (
        MetricSource("oura", OuraDailySleep, "spo2_average"),
        MetricSource("garmin", GarminDailyData, "avg_spo2"),
        MetricSource("health_connect", HealthConnectDaily, "avg_spo2"),
    ),
    # Minimum a počet měření dodává jen Garmin — Oura ani HC je nemají.
    "spo2_min": (MetricSource("garmin", GarminDailyData, "min_spo2"),),
    "spo2_measurements": (MetricSource("garmin", GarminDailyData, "spo2_measurements"),),
    "respiration_avg": (MetricSource("garmin", GarminDailyData, "avg_respiration_rate"),),
    "respiration_min": (MetricSource("garmin", GarminDailyData, "min_respiration_rate"),),
}

#: Popis agregace pro čtenáře (report, dashboard, dokumentace). ⭐ Existuje
#: proto, aby se nikde nezobrazilo číslo, u kterého není jasné, jak vzniklo —
#: přesně tím se lišil chybný `MIN(HR)` od klidového tepu (nález B2).
METRIC_AGGREGATION: dict[str, str] = {
    "sleep_duration": "součet spánku za noc (s)",
    "sleep_score": "skóre zdroje (0–100)",
    "hrv": "průměr HRV přes noc (ms)",
    "readiness": "skóre zdroje (0–100)",
    "resting_hr": (
        "Garmin = jeho vlastní SEDMIDENNÍ klouzavý průměr; "
        "Oura = nejnižší tep v noci ⚠️ dvě různé veličiny"
    ),
    "stress": "průměr stresu za den (vzorky > 0)",
    "body_battery_high": "maximum za den",
    "body_battery_low": "minimum za den",
    "steps": "maximum kumulativního čítače za den (= denní součet)",
    "calories": "maximum kumulativního čítače za den",
    "floors": "maximum kumulativního čítače za den",
    "active_minutes": "maximum kumulativního čítače za den",
    "distance": "maximum kumulativního čítače za den (m)",
    "spo2_avg": "průměr měření za den ⚠️ čtěte spolu se spo2_measurements",
    "spo2_min": "nejnižší měření za den",
    "spo2_measurements": "počet měření za den",
    "respiration_avg": "průměr dechů/min za den",
    "respiration_min": "minimum dechů/min za den (≈ klidová frekvence)",
}

#: ⚠️ ZLOM V ŘADĚ ``resting_hr`` Z GARMINU (viz hlavička modulu, „Známé zlomy").
#: Dny ≤ tohoto data = ``MIN(HR)`` za den (chybný dopočet, nález B2); dny od
#: následujícího dne = Garminův sedmidenní klouzavý průměr. ⭐ Kdo Garminův
#: klidový tep kreslí (report, dashboard), musí tenhle zlom čtenáři PŘIZNAT —
#: konstanta je tu proto, aby datum nebylo opsané na třech místech.
#: ⛔ Oury se netýká (Oura = nejnižší tep v noci, bez zlomu).
RESTING_HR_GARMIN_METHOD_CHANGE: _date = _date(2026, 8, 27)

#: Metriky, u kterých je **nula legitimní hodnota** (nevylezl žádné patro, ale
#: měřeno bylo). U ostatních 0 znamená „zdroj nic nedodal" a jde se dál na
#: další zdroj — to je chování zděděné z původního ``resolved_daily``
#: a záměrně se NEMĚNÍ (spánek 0 s ani HRV 0 ms nejsou data).
#:
#: ⛔⛔ ``calories`` SEM NIKDY NEPŘIDÁVAT. 0 kcal za den je fyzicky nemožná —
#: bazální metabolismus běží i ve spánku —, takže nula v ``calories`` je
#: VŽDYCKY artefakt (řádek založený dřív, než dorazil první vzorek), tam
#: nula ⭐ opravdu JE chybějící údaj. ⚠️ Kroky se od 18. 9. 2026 chovají
#: jinak (viz ``_ZERO_WITNESS`` níž) — ⛔ to NENÍ nedůslednost, kterou by
#: měl někdo „sjednotit". Fyzika obou veličin je jiná.
_ZERO_IS_REAL: frozenset[str] = frozenset(
    {"floors", "active_minutes", "distance", "spo2_measurements"}
)

#: ⭐⭐ NAMĚŘENÁ NULA vs. CHYBĚJÍCÍ ÚDAJ — metriky, kde 0 JE výsledek, ale
#: jen tehdy, když se dá doložit, že zařízení ten den vůbec měřilo.
#:
#: Rozhodnutí majitele 18. 9. 2026: *„Nula kroků je NAMĚŘENÁ HODNOTA,
#: ⛔ ne chybějící údaj."* Den strávený v posteli (nemoc, hospitalizace,
#: chřipka) je klinicky nejzajímavější den v období — a do téhle opravy
#: z reportu MIZEL BEZE STOPY, protože ho každá brána cestou zahodila.
#:
#: ⛔ PROČ NESTAČÍ PŘIDAT ``steps`` DO ``_ZERO_IS_REAL``
#: ----------------------------------------------------
#: Denní řádek zakládá rollup (``garmin_service.aggregate_realtime_to_daily``,
#: běží co 6 h) i upsert z mobilu — existuje tedy i pro den, kdy hodinky
#: ležely v šuplíku. ``steps = 0`` v takovém řádku není nehybnost pacienta,
#: ale ⛔ mlčení přístroje. Bezpodmínečná nula by z mlčení vyrobila tvrzení
#: o pacientovi — přesně ta třída chyby jako ``MIN(HR)`` vydávaný za klidový
#: tep (nález B2).
#:
#: ⭐ SVĚDEK = JINÝ SLOUPEC TÉHOŽ ŘÁDKU, který vzniká z realtime vzorků.
#: Když je vyplněný, zařízení ten den měřilo ⇒ 0 kroků je naměřený výsledek.
#:   * ``garmin``: ``avg_stress`` / ``body_battery_high`` / ``body_battery_low``
#:     — Garmin je počítá průběžně z nošení; bez hodinek na ruce zůstanou NULL.
#:   * ``health_connect``: ``avg_heart_rate`` — průměr HR vzorků dne; bez
#:     zařízení, které do HC sype, je NULL.
#:
#: ⚠️⛔ SVĚDEK MUSÍ BÝT ZE STEJNÉHO ZDROJE — stejný řádek, stejná tabulka.
#: Garminovu nulu ⛔ NESMÍ potvrzovat Oura ani telefon: to by bylo tvrzení
#: o zařízení, které u toho vůbec nebylo.
#:
#: ⚠️ Zbytkové riziko, které tohle NEODSTRAŇUJE: hodinky na ruce s vypnutým
#: počítáním kroků. Chybuje se tu na stranu „0 je měření" záměrně — opačná
#: volba mazala celé dny a to je horší (viz brána B v průzkumu z 17. 9. 2026).
#:
#: 🪤 ZNÁMÁ PAST u ``health_connect``: když má uživatel pro TEP preferovaný
#: Garmin CIQ, mobil ``avg_heart_rate`` do HC souhrnu ⛔ vůbec nepočítá
#: (``health_connect_service._parseData``) ⇒ svědek je NULL a HC nula tudy
#: neprojde. Chyba je na bezpečné straně (jde se na další zdroj, ⛔ nic se
#: nevymyslí), ale ⚠️ kdo bude řešit „proč mi HC nula nedošla", ať začne tady.
_ZERO_WITNESS: dict[str, dict[str, tuple[str, ...]]] = {
    "steps": {
        "garmin": ("avg_stress", "body_battery_high", "body_battery_low"),
        "health_connect": ("avg_heart_rate",),
    },
}


def known_metrics() -> tuple[str, ...]:
    """Metriky, které resolver umí. Stabilní pořadí."""
    return tuple(_REGISTRY)


def metric_registry() -> dict[str, tuple[MetricSource, ...]]:
    """Kopie registru (pro testy, dokumentaci a introspekci)."""
    return dict(_REGISTRY)


def sources_for(metric: str) -> tuple[MetricSource, ...]:
    return _REGISTRY.get(metric, ())


def default_priority(metric: str) -> tuple[str, ...]:
    """Výchozí pořadí zdrojů pro metriku (bez uživatelské volby)."""
    return tuple(s.source for s in _REGISTRY.get(metric, ()))


def parse_preferences(raw: Any) -> dict[str, str]:
    """FAIL-SAFE převod ``data_source_preferences`` na ``{pref_key: source_id}``.

    ⚠️ Špatně uložená preference nesmí NIKDY shodit report ani změnit cestu —
    cokoli nečekaného (None, špatný typ, neznámý zdroj, vnořený dict ``cgm``,
    hodnota ``auto``) se prostě ignoruje. Stejný princip jako
    ``cgm_source_priority.parse_preference``.
    """
    if not isinstance(raw, Mapping):
        return {}
    out: dict[str, str] = {}
    for key, value in raw.items():
        if not isinstance(key, str) or not isinstance(value, str):
            # ⛔ `cgm` je vnořený dict (vlastní podklíč CGM preferencí) —
            # sem nepatří a tímhle se přeskočí.
            continue
        source = SOURCE_KEY_MAP.get(value)
        if source:
            out[key] = source
    return out


def priority_for(
    metric: str,
    *,
    priority: Optional[Sequence[str]] = None,
    user_prefs: Optional[Mapping[str, Any]] = None,
) -> tuple[str, ...]:
    """Výsledné pořadí zdrojů pro metriku.

    ``priority`` (explicitní seznam) > uživatelská volba > výchozí registr.
    ⭐ Volba zdroj jen POSUNE NA ZAČÁTEK; ostatní zůstávají jako záloha, aby
    volba „Oura" neznamenala díru ve dnech, kdy prstýnek nebyl nabitý.
    """
    base = default_priority(metric)
    chosen: Optional[Sequence[str]] = priority
    if chosen is None and user_prefs:
        pref_key = PREF_KEY_MAP.get(metric)
        parsed = parse_preferences(user_prefs)
        picked = parsed.get(pref_key) if pref_key else None
        if picked:
            chosen = [picked]
    if not chosen:
        return base
    rank = {name: i for i, name in enumerate(chosen)}
    return tuple(sorted(base, key=lambda s: rank.get(s, 99)))


async def resolve_daily(
    db,
    user_id: int,
    metric: str,
    from_date,
    to_date,
    *,
    priority: Optional[Sequence[str]] = None,
    user_prefs: Optional[Mapping[str, Any]] = None,
) -> dict[_date, ResolvedPoint]:
    """Denní hodnoty metriky, per den vybrané z NEJLEPŠÍHO dostupného zdroje.

    ⛔ **Nesčítá.** Pro každý den se projdou zdroje v pořadí priority a první
    s hodnotou vyhraje (``break``) — proto nehrozí dvojí započtení kroků.
    """
    from sqlalchemy import select  # lokálně: modul má být použitelný i v testech bez DB

    ordered = priority_for(metric, priority=priority, user_prefs=user_prefs)
    by_source = {s.source: s for s in _REGISTRY.get(metric, ())}
    zero_is_real = metric in _ZERO_IS_REAL
    witness_map = _ZERO_WITNESS.get(metric, {})

    per_source: list[tuple[str, dict]] = []
    for name in ordered:
        spec = by_source.get(name)
        if spec is None:
            continue
        # ⭐ Svědci nuly — sloupce TÉHOŽ řádku, které dokládají, že zdroj ten
        # den měřil (viz ``_ZERO_WITNESS``). Načítají se rovnou v témž SELECTu,
        # ⛔ žádný dotaz navíc per den.
        # ⚠️ FAIL-SAFE: ``getattr(..., None)`` — kdyby se sloupec přejmenoval,
        # svědek prostě odpadne a nula se zahodí jako před 18. 9. 2026.
        # ⛔ Report nesmí spadnout kvůli tomu, že svědek zmizel.
        witness_cols = tuple(
            col for col in (
                getattr(spec.model, w, None) for w in witness_map.get(name, ())
            )
            if col is not None
        )
        rows = (
            await db.execute(
                select(
                    spec.model.date,
                    getattr(spec.model, spec.column),
                    *witness_cols,
                ).where(
                    spec.model.user_id == user_id,
                    spec.model.date >= from_date,
                    spec.model.date <= to_date,
                )
            )
        ).all()
        values: dict = {}
        for r in rows:
            value = r[1]
            if value is None:
                continue
            if value == 0 and not zero_is_real:
                # ⛔ Nula BEZ svědka = mlčení přístroje, ne nehybnost
                # pacienta → jde se na další zdroj (chování do 18. 9. 2026).
                # ⭐ Nula SE svědkem projde dál jako plnohodnotná hodnota.
                if not any(w is not None for w in r[2:]):
                    continue
            values[r[0]] = value
        per_source.append((name, values))

    all_dates: set = set()
    for _name, values in per_source:
        all_dates |= set(values)

    # ⚠️⭐ ZMĚNA POŘADÍ ZDROJŮ U KROKŮ (18. 9. 2026) — vědomá a doložená.
    #
    # Do téhle opravy Garminova 0 nikdy neexistovala (spadla o patro výš),
    # takže den obsloužil Health Connect a v reportu stálo např. 8000 kroků.
    # Nově DOLOŽENÁ nula z Garminu (má svědka — stres / body battery ze
    # stejného řádku) ⭐ VYHRÁVÁ nad 8000 z Health Connectu, protože:
    #   1. Garmin je u kroků první ZÁMĚRNĚ — jeho číslo je z JEDNOHO
    #      zařízení, kdežto v HC už může být součet hodinek a telefonu
    #      (viz „DVOJÍ ZAPOČTENÍ" v hlavičce modulu).
    #   2. Pravidlo zní „první zdroj s HODNOTOU vyhrává". Doložená 0 JE
    #      hodnota. Kdyby prohrávala, znamenalo by to, že priorita platí
    #      jen pro čísla, která se nám líbí — ⛔ a to už není priorita.
    #   3. Míchat zdroje podle velikosti čísla by z řady udělalo „maximum
    #      přes zařízení", ne měření. Přesně tomu tenhle modul brání.
    #
    # ⚠️ Důsledek, se kterým se počítá: u pacienta, který nosí hodinky, ale
    # má vypnuté počítání kroků, a přitom telefon kroky hlásí, bude nově
    # v reportu 0. Je to poznat podle ``source`` (⭐ proto se vrací VŽDY)
    # a je to menší zlo než mazání celých dnů v posteli.
    merged: dict[_date, ResolvedPoint] = {}
    for day in all_dates:
        for name, values in per_source:
            value = values.get(day)
            if value is not None:
                merged[day] = ResolvedPoint(value=value, source=name)
                break  # ⛔ PRVNÍ zdroj vyhrává a KONČÍ SE. Nikdy se nesčítá.
    return merged


#: Sloupce fází spánku per zdroj. ⚠️ Health Connect má ``sleep_*_seconds``,
#: Oura i Garmin ``*_sleep_seconds`` — proto explicitní mapa, ne odvozování.
_SLEEP_COLUMNS: dict[str, tuple[str, str, str, str]] = {
    "oura": ("total_sleep_seconds", "deep_sleep_seconds", "rem_sleep_seconds", "light_sleep_seconds"),
    "garmin": ("sleep_duration_seconds", "deep_sleep_seconds", "rem_sleep_seconds", "light_sleep_seconds"),
    "health_connect": ("sleep_duration_seconds", "sleep_deep_seconds", "sleep_rem_seconds", "sleep_light_seconds"),
}


async def resolve_daily_sleep(
    db,
    user_id: int,
    from_date,
    to_date,
    *,
    priority: Optional[Sequence[str]] = None,
    user_prefs: Optional[Mapping[str, Any]] = None,
) -> dict[_date, dict]:
    """Spánek per noc včetně FÁZÍ — ``{date: {duration, deep, rem, light, source}}``.

    Proč zvláštní funkce a ne ``resolve_daily``: fáze musí pocházet ze **stejné
    noci od stejného zdroje** jako délka. Poskládat délku z Oury a hluboký
    spánek z Garminu by dalo součet fází, který nesedí na délku.

    ⭐ Pořadí zdrojů se bere ze **stejného registru** jako u ostatních metrik
    (``sleep_duration``) a respektuje uživatelskou volbu — do 2026-08-27 tady
    bylo pořadí zadrátované zvlášť a volba se ignorovala, což je přesně ten
    typ druhé definice, kvůli kterému tenhle modul vznikl.

    DATUM: klíč je sloupec ``date`` každé tabulky. Oura ``date`` = den spánku,
    Health Connect i Garmin používají konvenci data probuzení — všechny tři
    sdílejí týž kalendářní klíč, takže se noci neposouvají.
    """
    from sqlalchemy import select

    ordered = priority_for("sleep_duration", priority=priority, user_prefs=user_prefs)
    by_source = {s.source: s for s in _REGISTRY["sleep_duration"]}

    loaded: list[tuple[str, dict]] = []
    for name in ordered:
        spec = by_source.get(name)
        if spec is None:
            continue
        cols = _SLEEP_COLUMNS[name]
        model = spec.model
        rows = (
            await db.execute(
                select(model.date, *(getattr(model, c) for c in cols)).where(
                    model.user_id == user_id,
                    model.date >= from_date,
                    model.date <= to_date,
                )
            )
        ).all()
        loaded.append((name, {r[0]: r for r in rows}))

    all_dates: set = set()
    for _name, rows_by_date in loaded:
        all_dates |= set(rows_by_date)

    merged: dict[_date, dict] = {}
    for day in all_dates:
        for name, rows_by_date in loaded:
            row = rows_by_date.get(day)
            # Nepoužitelná délka (None / ≤ 0) = tenhle zdroj tu noc nezměřil.
            if row is None or row[1] is None or row[1] <= 0:
                continue
            merged[day] = {
                "duration": row[1], "deep": row[2], "rem": row[3],
                "light": row[4], "source": name,
            }
            break
    return merged


def source_breakdown(resolved: Mapping[_date, ResolvedPoint]) -> dict[str, int]:
    """Kolik dnů dodal který zdroj — proveniencie pro report a model.

    ⭐ Bez tohohle nejde vysvětlit skok v řadě při výměně zařízení.
    """
    counts: dict[str, int] = {}
    for point in resolved.values():
        counts[point.source] = counts.get(point.source, 0) + 1
    return counts


def primary_source(resolved: Mapping[_date, ResolvedPoint]) -> Optional[str]:
    """Zdroj, který dodal nejvíc dnů (None, když nejsou data)."""
    counts = source_breakdown(resolved)
    if not counts:
        return None
    # Tie-break podle pořadí v SOURCE_IDS, ať výsledek neposkakuje.
    return max(counts, key=lambda s: (counts[s], -SOURCE_IDS.index(s)
                                      if s in SOURCE_IDS else 0))


def source_segments(resolved: Mapping[_date, ResolvedPoint]) -> list[dict]:
    """Souvislé úseky (v pořadí dnů) dodané jedním zdrojem — ⭐ PŘIZNÁNÍ PŘEPNUTÍ.

    ``[{"from": date, "to": date, "source": str, "days": int}, ...]`` — jeden
    prvek = jeden zdroj po celé období; víc prvků = zdroj se v období měnil
    (výměna zařízení, nebo prstýnek pár nocí nenabitý a zaskočil Garmin).
    ⛔ Kdo kreslí řadu ze dvou zdrojů bez tohohle seznamu, kreslí řadu
    slepenou ze dvou veličin (u ``resting_hr`` doslova, viz hlavička).
    Úsek počítá jen dny S hodnotou — díra mezi dvěma dny téhož zdroje úsek
    NEROZDĚLÍ (pro čtenáře je podstatné, KDO měřil, ne že jednu noc nikdo).
    """
    segments: list[dict] = []
    for day in sorted(resolved):
        src = resolved[day].source
        if segments and segments[-1]["source"] == src:
            segments[-1]["to"] = day
            segments[-1]["days"] += 1
        else:
            segments.append({"from": day, "to": day, "source": src, "days": 1})
    return segments


def to_legacy_dict(resolved: Mapping[_date, ResolvedPoint]) -> dict:
    """Tvar ``{date: {"value", "source"}}`` — kvůli existujícím čtenářům."""
    return {day: {"value": p.value, "source": p.source}
            for day, p in resolved.items()}
