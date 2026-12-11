"""Glykémie během aktivity a po ní — data pro sekci doktorského reportu.

PROČ TO EXISTUJE
----------------
Cílový uživatel s DM1 sportuje. Klinicky: aerobní zátěž glykémii
typicky sráží a hypo umí přijít i **hodiny** po skončení; anaerobní ji naopak
zvedá; citlivost na inzulín zůstává zvýšená dlouho po cvičení. Z holé CGM
křivky se to od sebe oddělit nedá — chybí osa, podle které ji nakrájet.
Tu osu dodává ``garmin_activities`` (widget v2, migrace 0076).

⛔ CO TENHLE MODUL VĚDOMĚ NEDĚLÁ
--------------------------------
1. **Žádná doporučení k dávkování.** Ani náznakem, ani „u této aktivity bývá".
   Modul popisuje, co se stalo. Rozhodnutí o inzulínu je mimo něj.
2. **Žádné srovnání podle typu sportu** („po kole klesáš víc než po běhu").
   Research to zakazuje, dokud nebude ~20 aktivit v KAŽDÉ kategorii — tedy
   měsíce dat. Do té doby by to byl šum vydávaný za zjištění.
3. **Žádná statistika ani predikce pozdní hypoglykemie.** Pozdní hypo se
   **pozoruje a vypíše** (viz níž), ale nepočítá se z ní žádná
   pravděpodobnost ani „riziko" — na to chce ~10–15 aktivit.
4. **Žádné průměry napříč aktivitami.** Jeden aktivní člověk udělá 3–8 aktivit
   týdně; průměr ze čtyř tréninků není trend.

Ukazují se **jednotlivé aktivity** plus **prostý součet** (kolikrát z kolika
se něco stalo). Součet není statistika — je to sčítání, které si lékařka umí
ověřit v tabulce pod ním. Tohle jde poctivě hned od první aktivity.

⭐ POČET CGM BODŮ SE UKAZUJE VŽDY
---------------------------------
U každé aktivity jde ven ``cgm_points_during`` / ``cgm_points_after`` /
``cgm_points_late``. Bez toho nejde odlišit „klidný běh bez výkyvů" od „měli
jsme dva vzorky a nevíme nic". Křivka, která vypadá plynule, ale stojí na
třech bodech, je horší než žádná — a z KB víme, že Libre má díry.

⭐⭐ POZDNÍ (OPOŽDĚNÁ) HYPOGLYKÉMIE — DRUHÝ DŮVOD, PROČ TENHLE MODUL VZNIKL
--------------------------------------------------------------------------
Nejnebezpečnější jev u sportujícího diabetika 1. typu není pokles *během*
tréninku (ten člověk cítí a řeší), ale pokles **4–12 h po** aerobní zátěži —
typicky v noci, ve spánku, kdy ho nikdo nezachytí. Svaly doplňují glykogen
a citlivost na inzulín je zvýšená ještě dlouho po cvičení.

Proto se okno po aktivitě sleduje ve **dvou vrstvách**:
* ``POST_MIN`` (6 h) — „bezprostředně po", kreslí se do křivky v reportu;
* ``LATE_FROM_MIN``–``LATE_MIN`` (4–12 h) — okno pozdní hypoglykemie.
  Vrstvy se **překrývají** (4–6 h je v obou) a je to schválně: hranice 4 h
  není fyziologický přepínač, jen dohodnutý začátek okna, ve kterém se to
  obvykle projeví. Kdyby se okna nepřekrývala, hypo v 5:30 po tréninku by
  spadlo mimo obě definice.

⚠️ **Nesouvislost s bdělostí se nehlídá** — pozdní hypo se počítá stejně, ať
člověk spí, nebo ne. Navíc se ale označí příznakem ``hypo_late_nocturnal``,
když padne do lokální noci (00:00–05:59, ⭐ B20.2 — jedna definice noci
`services.denni_okna.NOC`; dřív 23:00–06:00). To je ta klinicky nejhorší varianta.

FILTR CGM
---------
Používá se ``export_report.CGM_SENSOR_ONLY`` (import je líný, kvůli cyklu —
stejný vzor jako ``proactive_alerts_service``). Tím je zaručeno, že tahle
sekce počítá nad **přesně stejnou množinou čtení** jako TIR, GMI a AGP vedle
ní: segmenty vlastnictví zdroje (Libre vs. Dexcom), bez kalibrací, bez ručních
zadání, bez smazaných a bez hodnot označených ``quality_flag`` jako
nedůvěryhodné.

⚠️ Filtr se vyhodnocuje AŽ PŘI STAVBĚ DOTAZU a čte contextvary, které nastaví
``_apply_cgm_sources`` na začátku buildu reportu. Volat tenhle modul tedy jde
jen **zevnitř** sestavování reportu, ne samostatně.

ODVOZENÉ HODNOTY SE POČÍTAJÍ TADY, NE PŘI INGESTU
--------------------------------------------------
Tep i CGM dorazí na server POZDĚJI než samotná aktivita (Libre/Dexcom poller
má odstup minut až hodin). Snímek pořízený při ingestu by byl systematicky
nejhorší u té nejčerstvější aktivity — a hodinky ji po potvrzení znovu
nepošlou, takže by se nikdy neopravil. Viz docstring ``models/garmin_activity``.

NÁZVY SPORTŮ A TYP ZÁTĚŽE ŽIJÍ JINDE
------------------------------------
``services/sport_taxonomy.py`` — jedna kompletní mapa pro celý projekt.
Do 27. 8. 2026 tu byla zkrácená kopie, která měla u tří čísel **špatná jména**
(25/26/27 = golf / závěsné létání / jízda na koni, ne „vnitřní kolo /
stepper / eliptical"). Duplikát se sem už nesmí vrátit.
"""
from __future__ import annotations

import bisect
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.garmin_activity import GarminActivity
from models.garmin_ciq_sample import GarminCiqSample
from models.glucose_reading import GlucoseReading
from services import denni_okna  # ⭐ B20.2: jedna definice noci
from services.sport_taxonomy import (
    LOAD_LABELS,
    load_label,
    load_type,
    sport_label,
)

__all__ = [
    "build_activity_glucose_section",
    "sport_label",
    "load_type",
    "load_label",
    "PRE_MIN",
    "POST_MIN",
    "LATE_FROM_MIN",
    "LATE_MIN",
]

#: Kolik minut PŘED začátkem aktivity se kreslí. Slouží jako výchozí stav —
#: bez něj nejde poznat, jestli člověk do zátěže šel vysoko, nebo nízko.
PRE_MIN = 60

#: Kolik minut PO konci se považuje za „bezprostředně po". Šest hodin je
#: zvolených klinicky: první vlna poklesu po aerobní zátěži se projeví tady.
POST_MIN = 360

#: ⭐ Okno POZDNÍ (opožděné) hypoglykemie: 4–12 h po skončení aktivity.
#: Překrývá se s ``POST_MIN`` schválně — viz docstring modulu.
LATE_FROM_MIN = 240
LATE_MIN = 720

#: Hranice hypoglykemie, když ji volající nepředá. Report ji předává
#: z uživatelského profilu (``target_low``), aby sekce nepočítala s jinou
#: hranicí než TIR o dva odstavce výš.
DEFAULT_HYPO_THRESHOLD = 3.9

#: ⚠️ Jedno osamocené čtení pod hranicí se za hypoglykemii NEPOVAŽUJE.
#: Bývá to kompresní artefakt (spaní na senzoru) nebo šum, a v lékařském
#: reportu je vymyšlená noční hypo horší než chybějící řádek. Počet bodů pod
#: hranicí jde ven vždy (``hypo_*_points``), takže se to dá přečíst i tak.
MIN_HYPO_POINTS = 2

#: Lokální noc pro příznak ``hypo_late_nocturnal``. ⭐ B20.2 (3. 10. 2026,
#: M-107): JEDNA definice noci pro celý server — `services.denni_okna.NOC`
#: (00:00–05:59). Dřív vlastní okno 23:00–06:00 („spánek"); runbook B20.2
#: okno 23–06 ruší (nic jiného se nesmí jmenovat „noc").
NIGHT_FROM_H, NIGHT_TO_H = denni_okna.NOC

#: Pásmo, ve kterém se změna glykémie během aktivity považuje za „beze změny".
#: CGM má MARD kolem 10 %, takže ±0,6 mmol/L je u typických hodnot pořád
#: v šumu měření a tvrdit z toho směr by bylo přehánění.
FLAT_DELTA = 0.6

#: Sacharidy se sbírají hodinu před startem až hodinu po konci. „Kolem
#: aktivity" znamená přesně tohle — svačina před během i doplnění po něm.
CARB_PRE_MIN = 60
CARB_POST_MIN = 60

#: Pod tímhle počtem bodů uvnitř aktivity je křivka spíš dojem než měření.
#: Report to musí označit, ne to skrýt.
LOW_CONFIDENCE_POINTS = 3

#: Strop bodů křivky posílaných do reportu. Při libreovské kadenci 1/min by
#: jedna sedmihodinová stopa měla 420 bodů; v HTML reportu je to zbytečný
#: objem, na obrázku se to stejně neprojeví.
MAX_CURVE_POINTS = 90

#: IOB se bere z ``iob_timeline`` — stejným způsobem jako u hypoglykemických
#: událostí v reportu (nejbližší záznam v ±15 min). ⛔ Záměrně se tu IOB
#: NEPOČÍTÁ znovu: druhá implementace by dala jiné číslo než zbytek reportu
#: a byla by to přesně ta „dvojí pravda", kterou v projektu už jednou řešil
#: CGM GUARD.
IOB_MATCH_MIN = 15


async def build_activity_glucose_section(
    db: AsyncSession,
    user_id: int,
    period_from: datetime,
    period_to: datetime,
    to_local: Optional[Callable[[datetime], datetime]] = None,
    hypo_threshold: float = DEFAULT_HYPO_THRESHOLD,
) -> Dict[str, Any]:
    """Sekce „Glykémie během aktivity a po ní".

    Když v období nejsou žádné aktivity, vrací ``available=False`` — ale
    **ne mlčky**. Přidá ``watch_active``: jestli od hodinek v témže období
    dorazil aspoň jeden vzorek. Rozdíl mezi „nesportoval" a „sběr aktivit se
    tiše rozbil" je pro nás zásadní a je to přesně ten druh mezery, kvůli
    které v KB visí pravidlo *pozitivní detekce* (pojistka má hlídat STAV,
    ne příznak selhání).

    ⚠️ Nikdy nevyhazuje výjimku ven kvůli chybějícím datům; volající to má
    stejně v ``try/except``, ale sekce navíc nemá právo shodit report.
    """
    activities = await _load_activities(db, user_id, period_from, period_to)
    if not activities:
        return {
            "available": False,
            "count": 0,
            "watch_active": await _watch_sent_anything(
                db, user_id, period_from, period_to
            ),
        }

    window_from = min(a.started_at for a in activities) - timedelta(
        minutes=max(PRE_MIN, CARB_PRE_MIN)
    )
    window_to = max(a.ended_at for a in activities) + timedelta(minutes=LATE_MIN)

    cgm = await _load_cgm(db, user_id, window_from, window_to)
    hr_by_activity = await _load_hr(db, user_id, activities)
    iob_by_activity = await _load_iob_at_start(db, user_id, activities)
    carbs = await _load_carbs(db, user_id, window_from, window_to)
    rescues = await _load_rescues(db, user_id, window_from, window_to)

    items = [
        _build_item(
            activity,
            cgm,
            hr_by_activity.get(activity.id),
            to_local=to_local,
            hypo_threshold=hypo_threshold,
            iob_start=iob_by_activity.get(activity.id),
            carbs=carbs,
            rescues=rescues,
        )
        for activity in activities
    ]

    return {
        "available": True,
        "count": len(items),
        "activities": items,
        "pre_min": PRE_MIN,
        "post_min": POST_MIN,
        "late_from_min": LATE_FROM_MIN,
        "late_min": LATE_MIN,
        "hypo_threshold": hypo_threshold,
        "watch_active": True,
        **_summarize(items),
    }


# ── souhrn (jen sčítání, žádná statistika) ──────────────────────────────────

def _summarize(items: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    """⭐ Přehled na jeden pohled — lékařka má na report minuty, ne hodiny.

    ⚠️ Jsou to **prosté počty**, ne průměry a ne podíly mezi sporty. „3 ze 7
    aktivit skončily pozdní hypoglykemií" je sčítání, které se dá ověřit
    v tabulce pod tím. „Po kole klesáš o 1,4 mmol/L víc než po běhu" by byla
    statistika ze čtyř tréninků — a ta se tu dělat nesmí (viz docstring).

    ⭐ ``late_evaluable`` je stejně důležité jako ``hypo_late``: bez něj by
    „0 pozdních hypoglykemií" znamenalo jak „žádná nebyla", tak „senzor tou
    dobou neměřil". To jsou dvě opačná zjištění.
    """
    by_load: Dict[str, Dict[str, int]] = {}
    for item in items:
        bucket = by_load.setdefault(
            item["load"],
            {
                # České jméno cestuje S daty, aby si ho report nemusel skládat
                # z druhé mapy — duplikát číselníku se sem už vrátit nesmí.
                "label": load_label(item["load"]),
                "n": 0,
                "hypo_during": 0,
                "hypo_after": 0,
                "hypo_late": 0,
            },
        )
        bucket["n"] += 1
        for key in ("hypo_during", "hypo_after", "hypo_late"):
            if item[key]:
                bucket[key] += 1

    return {
        "low_confidence_count": sum(1 for i in items if i["low_confidence"]),
        "hypo_during_count": sum(1 for i in items if i["hypo_during"]),
        "hypo_after_count": sum(1 for i in items if i["hypo_after"]),
        "hypo_late_count": sum(1 for i in items if i["hypo_late"]),
        "hypo_late_nocturnal_count": sum(
            1 for i in items if i["hypo_late_nocturnal"]
        ),
        "late_evaluable_count": sum(1 for i in items if i["late_evaluable"]),
        # ⭐ Jmenovatele pro karty „Hypo behem zateze" a „Hypo do 6 h po".
        #    ⛔ Bez nich se zelená nula nedá odlišit od nezměřeno.
        "during_evaluable_count": sum(1 for i in items if i.get("during_evaluable")),
        "after_evaluable_count": sum(1 for i in items if i.get("after_evaluable")),
        "rescue_count": sum(1 for i in items if i["rescue_n"]),
        # Pořadí: aerobní, anaerobní, smíšená, klidová, neurčeno — ať to
        # v reportu nepřeskakuje podle toho, co uživatel zrovna dělal.
        "by_load": {k: by_load[k] for k in LOAD_LABELS if k in by_load},
    }


# ── načítání ────────────────────────────────────────────────────────────────

async def _load_activities(
    db: AsyncSession, user_id: int, period_from: datetime, period_to: datetime
) -> List[GarminActivity]:
    """Aktivity, které v období ZAČALY.

    ⚠️ Kritérium je ZAČÁTEK, ne překryv. Aktivita začínající před obdobím by
    do reportu vnesla okno, jehož větší část leží mimo — a hlavně by se
    objevila ve dvou po sobě jdoucích reportech.
    Interval je half-open ``[from, to)``, stejně jako zbytek reportu.
    """
    rows = await db.execute(
        select(GarminActivity)
        .where(
            GarminActivity.user_id == user_id,
            GarminActivity.started_at >= period_from,
            GarminActivity.started_at < period_to,
        )
        .order_by(GarminActivity.started_at.asc())
    )
    return list(rows.scalars().all())


async def _watch_sent_anything(
    db: AsyncSession, user_id: int, period_from: datetime, period_to: datetime
) -> bool:
    """Poslaly hodinky v období aspoň jeden vzorek?

    ⭐ Pozitivní detekce: odpověď „ne" znamená, že mlčení sekce vysvětluje
    rozbitý sběr, ne absence tréninků. Bez tohohle je „žádné aktivity"
    nerozlišitelné od tiché poruchy — a přesně na to jsme v projektu už jednou
    naletěli (CGM banner mlčel na novém telefonu).

    Dotaz je ``EXISTS``-like (``LIMIT 1``), ne ``COUNT`` — tabulka vzorků má
    statisíce řádků a přesné číslo tu k ničemu není.
    """
    try:
        row = await db.execute(
            select(GarminCiqSample.id)
            .where(
                GarminCiqSample.user_id == user_id,
                GarminCiqSample.timestamp >= period_from,
                GarminCiqSample.timestamp < period_to,
            )
            .limit(1)
        )
        return row.first() is not None
    except Exception:
        # Sonda nesmí být důvodem, proč sekce spadne. „Nevíme" = False.
        return False


async def _load_cgm(
    db: AsyncSession, user_id: int, window_from: datetime, window_to: datetime
) -> List[Tuple[datetime, float]]:
    """CGM čtení v okně, přes ``CGM_SENSOR_ONLY``.

    Import je líný ZÁMĚRNĚ: ``routers.export_report`` importuje services, takže
    opačný import na úrovni modulu by udělal cyklus. Stejný vzor používá
    ``proactive_alerts_service``.

    ⚠️ Okno sahá ZA konec reportovaného období (o ``LATE_MIN``, tedy 12 h).
    To je v pořádku a dělají to i jiné části reportu (look-ahead okna) — bez
    toho by u aktivity z posledního dne chyběl přesně ten úsek, kvůli kterému
    sekce vznikla (noční pokles po odpoledním tréninku).
    """
    from routers.export_report import CGM_SENSOR_ONLY

    rows = await db.execute(
        select(GlucoseReading.timestamp, GlucoseReading.value)
        .where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.timestamp >= window_from,
            GlucoseReading.timestamp <= window_to,
            *CGM_SENSOR_ONLY,
        )
        .order_by(GlucoseReading.timestamp.asc())
    )
    return [(_utc(r.timestamp), float(r.value)) for r in rows.fetchall()]


async def _load_hr(
    db: AsyncSession, user_id: int, activities: Sequence[GarminActivity]
) -> Dict[int, Dict[str, Any]]:
    """Průměrný a maximální tep uvnitř každé aktivity + POČET VZORKŮ.

    ⭐ Počet vzorků jde ven vždy a report ho musí ukázat vedle průměru.
    Research to zdůrazňuje: bez něj nepoznáme rozdíl mezi „klidný běh na 110
    tepech" a „měli jsme dva vzorky a jeden byl blbě".

    ⛔ ZÓNA TEPU SE ZÁMĚRNĚ NEPOČÍTÁ. Hodinky ``getHeartRateZones()``
    neposílají a research sám říká, že zóna z řídkých vzorků je hrubý odhad —
    anaerobní špička uvnitř jinak klidného tréninku (přesně to, co glykémii
    zvedne) se v takovém průměru ztratí. Až se na zařízení změří, jak husté
    HR vzorky reálně jsou, dá se to doplnit; do té doby by to bylo číslo
    tvářící se přesněji, než jaké je.

    ⚠️ Dotaz je ZÁMĚRNĚ jeden na aktivitu, ne jeden na všechny: intervaly se
    můžou překrývat a ``GROUP BY`` přes ``OR`` by byl horší než pár malých
    dotazů (aktivit jsou jednotky, ne tisíce).
    """
    out: Dict[int, Dict[str, Any]] = {}
    for activity in activities:
        row = (
            await db.execute(
                select(
                    func.count(GarminCiqSample.value),
                    func.avg(GarminCiqSample.value),
                    func.max(GarminCiqSample.value),
                ).where(
                    GarminCiqSample.user_id == user_id,
                    GarminCiqSample.device_id == activity.device_id,
                    GarminCiqSample.metric == "heart_rate",
                    GarminCiqSample.timestamp >= activity.started_at,
                    GarminCiqSample.timestamp <= activity.ended_at,
                )
            )
        ).first()
        count = int(row[0] or 0)
        if count == 0:
            continue
        out[activity.id] = {
            "hr_samples": count,
            "hr_avg": round(float(row[1]), 0) if row[1] is not None else None,
            "hr_max": round(float(row[2]), 0) if row[2] is not None else None,
        }
    return out


async def _load_iob_at_start(
    db: AsyncSession, user_id: int, activities: Sequence[GarminActivity]
) -> Dict[int, float]:
    """IOB v okamžiku STARTU každé aktivity, z ``iob_timeline``.

    ⭐ Proč to v sekci je: „glykémie klesla o 3 mmol/L" znamená něco úplně
    jiného, když člověk vyrazil na kolo s 4 U aktivního inzulínu na palubě,
    a něco jiného, když měl nulu. Bez IOB se to nedá číst.

    ⛔ IOB se tu **nepočítá**, jen se čte hotová hodnota — přesně jako
    u hypoglykemických událostí v reportu (nejbližší záznam v ±15 min).
    Vlastní výpočet by byl druhá pravda vedle té, kterou vidí uživatel
    v aplikaci. ``None`` (žádný záznam v okně) je poctivá odpověď.

    Jeden dotaz na celý rozsah + přiřazení bisectem v paměti — vzor převzatý
    z ``_classify_hypo_root_cause`` v reportu, kde se tím řešilo N+1.
    """
    if not activities:
        return {}
    from models.iob_timeline import IOBTimeline

    starts = [_utc(a.started_at) for a in activities]
    lo = min(starts) - timedelta(minutes=IOB_MATCH_MIN)
    hi = max(starts) + timedelta(minutes=IOB_MATCH_MIN)
    try:
        rows = (
            await db.execute(
                select(IOBTimeline.timestamp, IOBTimeline.iob_value)
                .where(
                    IOBTimeline.user_id == user_id,
                    IOBTimeline.timestamp >= lo,
                    IOBTimeline.timestamp <= hi,
                )
                .order_by(IOBTimeline.timestamp.asc())
            )
        ).fetchall()
    except Exception:
        # Chybějící IOB nesmí sundat celou sekci — o aktivitách a CGM je
        # tenhle modul především.
        return {}

    times = [_utc(r[0]) for r in rows]
    values = [float(r[1]) for r in rows]
    out: Dict[int, float] = {}
    tolerance = timedelta(minutes=IOB_MATCH_MIN)
    for activity, start in zip(activities, starts):
        idx = bisect.bisect_left(times, start)
        best: Optional[int] = None
        for cand in (idx - 1, idx):
            if 0 <= cand < len(times) and abs(times[cand] - start) <= tolerance:
                if best is None or abs(times[cand] - start) < abs(
                    times[best] - start
                ):
                    best = cand
        if best is not None:
            out[activity.id] = round(values[best], 2)
    return out


async def _load_carbs(
    db: AsyncSession, user_id: int, window_from: datetime, window_to: datetime
) -> List[Tuple[datetime, Optional[float]]]:
    """Jídla v okně jako ``(čas, gramy sacharidů nebo None)``.

    Gramáž se bere **z katalogu** přes ``resolve_meal_carbs`` — tedy stejnou
    cestou jako Model B a jako link dávka↔jídlo. ``meal_events.estimated_carbs``
    je mrtvý stub (v DB vždy NULL) a použít ho by znamenalo tiše nulové
    sacharidy u všeho.

    ``None`` u položky = jídlo víme, gramy ne (položka mimo katalog nebo
    nesouhlas jednotek). Do součtu se nepočítá, ale **počítá se zvlášť**, aby
    v reportu nevzniklo „snědl 0 g", když ve skutečnosti jen neznáme kolik.

    Import ``resolve_meal_carbs`` je líný ze stejného důvodu jako u CGM filtru
    — ``services.dose_enrichment`` táhne půl modelové vrstvy a tenhle modul má
    zůstat importovatelný samostatně (testy sekce běží nad holou SQLite).
    """
    from models.meal import Meal
    from models.meal_event import MealEvent
    from services.dose_enrichment import resolve_meal_carbs

    try:
        rows = (
            await db.execute(
                select(MealEvent, Meal)
                # ⚠️ Podmínka na ``user_id`` je v joinu ZÁMĚRNĚ, ne jen na
                # ``meal_id``: katalog je per-uživatel a bez ní by šlo cizím
                # ``meal_id`` vytáhnout cizí gramáž. Stejně to dělá i export
                # pro Model B.
                .outerjoin(
                    Meal,
                    (Meal.id == MealEvent.meal_id)
                    & (Meal.user_id == MealEvent.user_id),
                )
                .where(
                    MealEvent.user_id == user_id,
                    MealEvent.deleted_at.is_(None),
                    MealEvent.timestamp >= window_from,
                    MealEvent.timestamp <= window_to,
                )
                .order_by(MealEvent.timestamp.asc())
            )
        ).all()
    except Exception:
        return []
    return [(_utc(ev.timestamp), resolve_meal_carbs(ev, catalog))
            for ev, catalog in rows]


async def _load_rescues(
    db: AsyncSession, user_id: int, window_from: datetime, window_to: datetime
) -> List[Tuple[datetime, Optional[float]]]:
    """Léčby hypoglykemie (rescue) v okně — ``(čas, gramy)``.

    ⛔⛔ **Vedou se ODDĚLENĚ od jídla a nikdy se s ním nesčítají.** Rescue je
    léčba, ne strava; smíchat je by znamenalo, že „snědl 60 g sacharidů" vedle
    tréninku vypadá jako svačina, i když to bylo záchranné dojídání hypa.
    V KB je to zapsané jako trvalé pravidlo (rescue nikdy do výpočtu dávky).

    Zároveň je to **nejcennější kontext k pozdní hypoglykemii**: hypo, které
    člověk zaléčil, se v CGM křivce ukáže jako mělčí — bez rescue záznamu by
    to vypadalo, že se skoro nic nestalo.
    """
    from models.rescue_event import RescueEvent

    try:
        rows = (
            await db.execute(
                select(RescueEvent.timestamp, RescueEvent.carbs_grams)
                .where(
                    RescueEvent.user_id == user_id,
                    RescueEvent.is_deleted.is_(False),
                    RescueEvent.timestamp >= window_from,
                    RescueEvent.timestamp <= window_to,
                )
                .order_by(RescueEvent.timestamp.asc())
            )
        ).fetchall()
    except Exception:
        return []
    return [
        (_utc(ts), float(g) if g is not None else None) for ts, g in rows
    ]


# ── výpočet (čisté funkce — testovatelné bez DB) ────────────────────────────

def _build_item(
    activity: GarminActivity,
    cgm: Sequence[Tuple[datetime, float]],
    hr: Optional[Dict[str, Any]],
    to_local: Optional[Callable[[datetime], datetime]] = None,
    *,
    hypo_threshold: float = DEFAULT_HYPO_THRESHOLD,
    iob_start: Optional[float] = None,
    carbs: Sequence[Tuple[datetime, Optional[float]]] = (),
    rescues: Sequence[Tuple[datetime, Optional[float]]] = (),
) -> Dict[str, Any]:
    """Jedna aktivita → jeden řádek sekce.

    ⚠️ Pozice prvních tří argumentů je stabilní (volají je testy i sekce);
    všechno nové je keyword-only s výchozí hodnotou, aby aktivita bez IOB,
    bez sacharidů a bez rescue prošla úplně stejně jako dřív.
    """
    start = _utc(activity.started_at)
    end = _utc(activity.ended_at)
    curve_from = start - timedelta(minutes=PRE_MIN)
    curve_to = end + timedelta(minutes=POST_MIN)
    late_from = end + timedelta(minutes=LATE_FROM_MIN)
    late_to = end + timedelta(minutes=LATE_MIN)

    window = [(ts, val) for ts, val in cgm if curve_from <= ts <= curve_to]
    during = [(ts, val) for ts, val in window if start <= ts <= end]
    after = [(ts, val) for ts, val in window if end < ts <= curve_to]
    # ⚠️ Pozdní okno se bere z PLNÉ řady, ne z ``window`` — ``window`` končí
    #    na ``POST_MIN`` (6 h) a pozdní okno sahá do 12 h. Kdyby se filtrovalo
    #    přes ``window``, hypo v 8 h po tréninku by prostě neexistovalo.
    late = [(ts, val) for ts, val in cgm if late_from <= ts <= late_to]

    cgm_start = during[0][1] if during else None
    cgm_end = during[-1][1] if during else None
    delta = (
        round(cgm_end - cgm_start, 1)
        if cgm_start is not None and cgm_end is not None and len(during) >= 2
        else None
    )

    local_start = to_local(start) if to_local else start
    local_end = to_local(end) if to_local else end

    hypo_during = _hypo_episode(during, hypo_threshold)
    hypo_after = _hypo_episode(after, hypo_threshold)
    hypo_late = _hypo_episode(late, hypo_threshold)

    load = load_type(activity.sport, activity.sub_sport)
    direction = _direction(delta)

    carbs_g, carbs_n, carbs_unknown_n = _carbs_around(carbs, start, end)
    rescue_g, rescue_n = _rescues_around(rescues, start, late_to)

    item: Dict[str, Any] = {
        "id": activity.id,
        "start_iso": start.isoformat(),
        "date_local": local_start.strftime("%d.%m."),
        "time_local": local_start.strftime("%H:%M"),
        "end_time_local": local_end.strftime("%H:%M"),
        "sport": activity.sport,
        "sub_sport": activity.sub_sport,
        "label": sport_label(activity.sport, activity.sub_sport),
        # ⭐ Typ zátěže — aerobní a anaerobní působí na glykémii OPAČNĚ.
        #    ⚠️ Hrubé zjednodušení (rozhoduje intenzita, ne druh sportu);
        #    slouží k řazení dat, ⛔ nikdy k úpravě dávky. Viz sport_taxonomy.
        "load": load,
        "load_label": load_label(load),
        "duration_min": int(round((activity.duration_s or 0) / 60)),
        "distance_m": activity.distance_m,
        # ── glykémie během ──────────────────────────────────────────────────
        "cgm_start": cgm_start,
        "cgm_end": cgm_end,
        "delta": delta,
        "direction": direction,
        "direction_label": _DIRECTION_LABELS[direction],
        "min_during": round(min(v for _, v in during), 1) if during else None,
        "max_during": round(max(v for _, v in during), 1) if during else None,
        "hypo_during": hypo_during["hypo"],
        "hypo_during_min": hypo_during["min"],
        "hypo_during_points": hypo_during["points"],
        # ── bezprostředně po (0–6 h) ────────────────────────────────────────
        "min_after": round(min(v for _, v in after), 1) if after else None,
        "hypo_after": hypo_after["hypo"],
        "hypo_after_points": hypo_after["points"],
        # ── ⭐ pozdní okno (4–12 h) — klinicky nejnebezpečnější ─────────────
        "min_late": round(min(v for _, v in late), 1) if late else None,
        "hypo_late": hypo_late["hypo"],
        "hypo_late_min": hypo_late["min"],
        "hypo_late_points": hypo_late["points"],
        "hypo_late_at_local": (
            (to_local(hypo_late["at"]) if to_local else hypo_late["at"])
            .strftime("%d.%m. %H:%M")
            if hypo_late["at"] is not None else None
        ),
        "hypo_late_nocturnal": _is_nocturnal(hypo_late["at"], to_local),
        # ⭐ Bez tohohle znamená „hypo_late = False" jak „nic nebylo", tak
        #    „senzor tou dobou neměřil". To jsou dvě opačná zjištění.
        "late_evaluable": len(late) >= MIN_HYPO_POINTS,
        # ⭐ TÁŽ ÚVAHA I PRO ZBYLÁ DVĚ OKNA (2026-08-27). Karta „Hypo behem
        #    zateze: 0×" svítila ZELENĚ i tehdy, když CGM během ani jedné
        #    aktivity neměřilo — u sportu je to častý případ (senzor pod
        #    pásem, ztráta Bluetooth při běhu). Zelená nula nad nulou dat je
        #    ten nejnebezpečnější druh nepravdy: uklidní.
        "during_evaluable": len(during) >= MIN_HYPO_POINTS,
        "after_evaluable": len(after) >= MIN_HYPO_POINTS,
        # ── kontext ─────────────────────────────────────────────────────────
        # IOB na startu: „klesla o 3" s 4 U na palubě je jiný příběh než s 0 U.
        "iob_start": iob_start,
        "carbs_around_g": carbs_g,
        "carbs_around_n": carbs_n,
        "carbs_unknown_n": carbs_unknown_n,
        # ⛔ Rescue se se sacharidy z jídla NIKDY nesčítá — je to léčba, ne jídlo.
        "rescue_g": rescue_g,
        "rescue_n": rescue_n,
        # ── kolik to opravdu stojí bodů ─────────────────────────────────────
        "cgm_points_during": len(during),
        "cgm_points_after": len(after),
        "cgm_points_late": len(late),
        "low_confidence": len(during) < LOW_CONFIDENCE_POINTS,
        # Křivka v minutách RELATIVNĚ ke startu (záporné = před aktivitou).
        # Relativní osa je tu proto, aby se dvě aktivity daly položit vedle
        # sebe bez přepočtu a bez timezone pastí.
        "curve": _curve(window, start),
        # ── tep ─────────────────────────────────────────────────────────────
        **(hr or {"hr_samples": 0, "hr_avg": None, "hr_max": None}),
    }
    return item


#: Slovní popis směru. Prázdný řetězec by v tabulce vypadal jako chyba.
_DIRECTION_LABELS: Dict[Optional[str], str] = {
    "down": "klesala",
    "up": "stoupala",
    "flat": "beze změny",
    None: "neznámý",
}


def _direction(delta: Optional[float]) -> Optional[str]:
    """Směr glykémie během aktivity, s pásmem necitlivosti ``FLAT_DELTA``.

    ⚠️ CGM má MARD kolem 10 %. Tvrdit „klesala" z rozdílu 0,3 mmol/L by bylo
    čtení šumu — v lékařském reportu obzvlášť.
    """
    if delta is None:
        return None
    if delta <= -FLAT_DELTA:
        return "down"
    if delta >= FLAT_DELTA:
        return "up"
    return "flat"


def _hypo_episode(
    series: Sequence[Tuple[datetime, float]], threshold: float
) -> Dict[str, Any]:
    """Byla v úseku hypoglykemie? Vrací ``{hypo, min, at, points}``.

    ⚠️ Vyžadují se **aspoň dvě po sobě jdoucí** čtení pod hranicí
    (``MIN_HYPO_POINTS``). Jeden osamocený bod bývá kompresní artefakt nebo
    šum a vymyšlená noční hypo v lékařském reportu je horší než chybějící
    řádek. Počet bodů pod hranicí (``points``) jde ven **vždy**, takže
    hraniční případ se dá z reportu přečíst i tak.

    ``at`` = čas **nejnižší** hodnoty uvnitř kvalifikované epizody (ne první
    hodnoty pod hranicí) — v reportu je zajímavé nadir, ne okamžik překročení.
    """
    below = [(ts, val) for ts, val in series if val < threshold]
    if not below:
        return {"hypo": False, "min": None, "at": None, "points": 0}

    # Nejdelší souvislý běh pod hranicí (souvislý = po sobě jdoucí vzorky
    # v původní řadě, ne „do 15 minut" — díry v Libre by jinak slepily dvě
    # nesouvisející epizody).
    best_run: List[Tuple[datetime, float]] = []
    run: List[Tuple[datetime, float]] = []
    for ts, val in series:
        if val < threshold:
            run.append((ts, val))
            if len(run) > len(best_run):
                best_run = run
        else:
            run = []

    if len(best_run) < MIN_HYPO_POINTS:
        # Nekvalifikovaná epizoda: minimum se hlásí (ať je vidět, jak nízko
        # to bylo), ale ``hypo`` zůstává False.
        nadir = min(below, key=lambda p: p[1])
        return {
            "hypo": False,
            "min": round(nadir[1], 1),
            "at": nadir[0],
            "points": len(below),
        }

    nadir = min(best_run, key=lambda p: p[1])
    return {
        "hypo": True,
        "min": round(nadir[1], 1),
        "at": nadir[0],
        "points": len(below),
    }


def _is_nocturnal(
    at: Optional[datetime],
    to_local: Optional[Callable[[datetime], datetime]] = None,
) -> bool:
    """Padla hypoglykemie do lokální noci (00:00–05:59, `denni_okna.NOC`)?

    ⭐ Tohle je ta klinicky nejhorší varianta — člověk spí a nezachytí ji.
    ⚠️ Rozhoduje **lokální** čas, ne UTC: v létě je Praha UTC+2 a půlka noci
    by v UTC vyšla na „večer". V projektu už jednou timezone bug v reportu byl.
    """
    if at is None:
        return False
    local = to_local(at) if to_local else at
    return denni_okna.je_noc(local.hour)  # ⭐ B20.2


def _carbs_around(
    carbs: Sequence[Tuple[datetime, Optional[float]]],
    start: datetime,
    end: datetime,
) -> Tuple[Optional[float], int, int]:
    """Sacharidy z jídla kolem aktivity → ``(gramy, počet jídel, počet bez gramáže)``.

    Okno je ``start − CARB_PRE_MIN`` až ``end + CARB_POST_MIN`` — svačina před
    během i doplnění po něm.

    ⚠️ Gramy jsou ``None``, když ani jedno jídlo nemá určitelnou gramáž.
    „0 g" by tvrdilo, že se nejedlo; ``None`` říká „nevíme". V reportu je to
    rozdíl, který se nesmí ztratit.
    """
    lo = start - timedelta(minutes=CARB_PRE_MIN)
    hi = end + timedelta(minutes=CARB_POST_MIN)
    picked = [g for ts, g in carbs if lo <= ts <= hi]
    if not picked:
        return None, 0, 0
    known = [g for g in picked if g is not None]
    total = round(sum(known), 1) if known else None
    return total, len(picked), len(picked) - len(known)


def _rescues_around(
    rescues: Sequence[Tuple[datetime, Optional[float]]],
    start: datetime,
    late_to: datetime,
) -> Tuple[Optional[float], int]:
    """Léčby hypoglykemie od startu aktivity do konce pozdního okna.

    ⛔ Odděleně od jídla — viz ``_load_rescues``.
    """
    picked = [g for ts, g in rescues if start <= ts <= late_to]
    if not picked:
        return None, 0
    known = [g for g in picked if g is not None]
    return (round(sum(known), 1) if known else None), len(picked)


def _curve(
    window: Sequence[Tuple[datetime, float]], start: datetime
) -> List[List[float]]:
    """``[[minuty_od_startu, mmol/L], ...]``, prořídlé na ``MAX_CURVE_POINTS``.

    ⚠️⚠️ TADY SE NESMÍ PROŘEĎOVAT ANI PRŮMĚREM, ANI KROKEM.
    Průměr hypoglykemický zářez **zahladí**. Krokování (``window[::3]``) ho
    **přeskočí** — a to není teoretická obava: první verze téhle funkce
    krokovala a test ``test_curve_thinning_never_averages_away_a_hypo``
    ji na sedmihodinové libreovské stopě rovnou usvědčil. Hodnota 3,2 mmol/L
    uprostřed jinak rovné křivky z grafu zmizela beze stopy.

    Správně: okno se rozdělí na koše a z každého se berou **oba extrémy**
    (minimum i maximum) v časovém pořadí. Nadir ani peak se tak ztratit nemůže,
    ať je křivka jakkoli dlouhá. Cena je nepřesnost ve tvaru mezi extrémy —
    ta je klinicky bezvýznamná, ztracená hypoglykémie ne.
    """
    if not window:
        return []
    if len(window) <= MAX_CURVE_POINTS:
        picked = list(window)
    else:
        # Dva body na koš (min + max) → koše je poloviční počet, aby výsledek
        # zůstal pod stropem.
        buckets = max(1, MAX_CURVE_POINTS // 2)
        size = (len(window) + buckets - 1) // buckets
        picked = []
        for i in range(0, len(window), size):
            chunk = window[i:i + size]
            lo = min(chunk, key=lambda p: p[1])
            hi = max(chunk, key=lambda p: p[1])
            # V časovém pořadí, ať křivka nekmitá tam a zpět.
            pair = sorted({lo, hi}, key=lambda p: p[0])
            picked.extend(pair)
    return [
        [round((ts - start).total_seconds() / 60.0, 1), round(val, 1)]
        for ts, val in picked
    ]


def _utc(value: datetime) -> datetime:
    """Pojistka pro naivní hodnotu z DB. V ``garmin_activities`` je vždy UTC,
    ale SQLite (testy) zónu neuchová a bez tohohle by porovnání spadlo."""
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value
