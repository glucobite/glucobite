"""⌚ ČERSTVOST GARMIN CIQ **PER METRIKA** — ⛔ ne jedno číslo za celé hodinky.

═══════════════════════════════════════════════════════════════════════════
PROČ TENHLE MODUL EXISTUJE (2026-09-23, backlog `GB-CIQ-FRESH`)
═══════════════════════════════════════════════════════════════════════════
Dohled měřil zdraví Garminu jako ``MAX(garmin_realtime_readings.timestamp)``.
Jenže widget v2 razítkuje **kroky** (a ostatní denní počítadla) časem ``now``,
kdežto tep / stres / Body Battery mají čas MĚŘENÍ ze ``SensorHistory``, tedy
vždy v minulosti (``routers/garmin_ciq._latest_per_metric`` to popisuje).
⇒ Nejnovější řádek je **vždycky ten s kroky** ⇒ *dokud chodí kroky, dohled
svítí zeleně — i kdyby tep, stres i SpO₂ přestaly chodit úplně.* Přesně to
se 27. 8. 2026 stalo a dohled mlčel.

⭐⭐ *Zelená, která měří něco jiného, než co tvrdí, je horší než červená.*

⭐ TŘI STAVY METRIKY (pravidlo projektu — ⛔ nikdy nevydávat neznalost za OK):
  ✅ ``ok`` / ⚠️ ``degraded`` / ⏳ ``stale``  — metrika někdy přišla a víme,
                                             jak je stará (prahy níž);
  ❔ ``unknown_metric``                     — ⭐ **NIKDO ji zatím NEPOSLAL**.
     ⛔ Není to ✅ (nic jsme nezměřili) a ⛔ není to 🔴 (nevíme o poruše —
     hodinky ji třeba neumějí, nebo má pacient SpO₂ vypnuté). Do stavu ŘÁDKU
     zdroje ⛔ nevstupuje (viz ``row_state``), ⭐ ale na obrazovce je vidět.

⭐ ODKUD SE ČTE (dvě tabulky, ⛔ ne jedna):
  * ``garmin_ciq_samples`` — widget v2, ⭐ metrika = sloupec ``metric``, čas
    = čas MĚŘENÍ. Umí i SpO₂, dech, kalorie, … (``BATCH_METRICS`` v routeru).
  * ``garmin_realtime_readings`` — widget v1 (a zrcadlo v2 pro čtyři
    historické sloupce). Bez ní by v1 uživatel vypadal jako ❔ ``unknown_metric``
    u tepu, který ve skutečnosti posílá. ⭐ *Každé tvrzení o NEPŘÍTOMNOSTI
    potřebuje napřed důkaz, že se dívalo na něco neprázdného.*

⚠️ CENA DOTAZU — proč to není jedno ``GROUP BY metric``:
  ``garmin_ciq_samples`` má ~2 mil. řádků / uživatele / rok a jediný index
  ``(user_id, device_id, metric, timestamp)``. ``GROUP BY metric`` přes celou
  tabulku = plný sken každých 5 minut z hlídače. ⭐ ``MAX(timestamp)`` s
  rovností na **všech třech** prefixových sloupcích je naopak jeden krok
  zpětného skenu indexu — proto se nejdřív zjistí dvojice ``(user, device)``
  (z ``device_tokens`` + z nedávných zápisů) a pak se ptá per metrika.

⛔ HRANICE: ⛔ nesahá na alarmovou cestu ani na bolus. Je to dohledový
   POPIS stavu; nic tady nerozhoduje o inzulínu ani o notifikaci pacientovi.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Iterable, Mapping, Optional

from sqlalchemy import func, select

# ── stavy (kopie hodnot z admin_dashboard_service — ⛔ import odtud by byl
#    cyklický: ta služba importuje tenhle modul) ─────────────────────────────
STATE_OK = "ok"
STATE_DEGRADED = "degraded"
STATE_STALE = "stale"
STATE_NOT_INSTRUMENTED = "not_instrumented"
#: ❔ Metrika, kterou zatím NIKDO neposlal. ⭐ NOVÝ stav ⇒ dohled pro něj MUSÍ
#: mít popisek (`admin-dashboard/app/policy.py` → `GARMIN_METRIC_STATE_LABELS`).
STATE_UNKNOWN_METRIC = "unknown_metric"

FRESH_FRESH = "fresh"
FRESH_AGING = "aging"
FRESH_STALE = "stale"
FRESH_UNKNOWN = "unknown"

# ── prahy ──────────────────────────────────────────────────────────────────
#: Realtime metriky: push per minutu, běžné mezery (nabíječka, mimo dosah)
#: → 90 / 180 min. Shodné s `admin_dashboard_service._GARMIN_THRESH`.
THRESH_REALTIME = (90 * 60, 180 * 60)
#: SpO₂ měří Garmin typicky jen v noci (a jen když je zapnuté) → denní kadence,
#: prahy 36 / 72 h jako u ostatních denních wearables (`_DAILY_THRESH`).
THRESH_DAILY = (36 * 3600, 72 * 3600)

#: ⭐ Metriky, které widget umí poslat, a jejich kadence. ⚠️ Klíče MUSÍ být
#: totožné s `routers.garmin_ciq.BATCH_METRICS` — hlídá test
#: `test_garmin_cerstvost_per_metriku_2026_09_23`. (⛔ Neimportuje se odtud:
#: router táhne auth i DB a tenhle modul má zůstat čistý.)
#: Denní počítadla (kroky, kalorie, patra, …) posílá widget každý cyklus
#: s razítkem `now` (`GlucoBiteSamples._addDaily`) ⇒ kadence realtime.
METRIC_KIND: dict[str, str] = {
    "heart_rate": "realtime",
    "stress": "realtime",
    "body_battery": "realtime",
    "steps": "realtime",
    "calories": "realtime",
    "distance": "realtime",
    "floors": "realtime",
    "active_minutes": "realtime",
    "respiration": "realtime",
    "resting_heart_rate": "realtime",
    "spo2": "daily",
}
KIND_THRESH = {"realtime": THRESH_REALTIME, "daily": THRESH_DAILY}

#: Čtyři historické metriky, které leží (i) v `garmin_realtime_readings`
#: jako sloupce — widget v1 je posílal JEN tam. Klíč = metrika, hodnota = sloupec.
LEGACY_COLUMNS: dict[str, str] = {
    "heart_rate": "heart_rate",
    "body_battery": "body_battery",
    "stress": "stress",
    "steps": "steps",
}

#: Zástupné `device_id` pro vzorky bez identity zařízení
#: (`routers.garmin_ciq._resolve_device_id`).
LEGACY_DEVICE_ID = "legacy"

#: Jak daleko zpět se hledají „nedávno píšící" dvojice (user, device), které
#: nejsou v `device_tokens` (starý token bez claimu + `device_id` z těla).
RECENT_WRITERS_WINDOW = timedelta(days=30)

# Severita pro nejhorší stav řádku (⛔ `unknown_metric` tu ZÁMĚRNĚ NENÍ —
# „nevíme" ⛔ není porucha a řádek zdroje kvůli němu nesmí zčervenat;
# `not_instrumented` se do řádku dostane jen tehdy, když NENÍ známá ŽÁDNÁ).
_SEVERITY = {STATE_OK: 0, STATE_DEGRADED: 2, STATE_STALE: 3}


def _as_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _iso(dt: Optional[datetime]) -> Optional[str]:
    dt = _as_utc(dt)
    return None if dt is None else dt.astimezone(timezone.utc).isoformat()


def metric_keys() -> tuple[str, ...]:
    return tuple(METRIC_KIND)


# ═══════════════════════════════════════════════════════════════════════════
# ČISTÉ FUNKCE (bez DB)
# ═══════════════════════════════════════════════════════════════════════════

def classify_metric(age_sec: Optional[float], kind: str) -> tuple[str, str]:
    """(freshness, state) jedné metriky. ``None`` věk = ❔ nikdo neposlal."""
    if age_sec is None:
        return FRESH_UNKNOWN, STATE_UNKNOWN_METRIC
    aging, stale = KIND_THRESH[kind]
    if age_sec > stale:
        return FRESH_STALE, STATE_STALE
    if age_sec > aging:
        return FRESH_AGING, STATE_DEGRADED
    return FRESH_FRESH, STATE_OK


def metric_rows(last_by_metric: Mapping[str, Optional[datetime]], now: datetime) -> list[dict]:
    """Řádky per metrika v pevném pořadí registru ``METRIC_KIND``.

    Metrika, která v ``last_by_metric`` chybí nebo má ``None``, je
    ❔ ``unknown_metric`` — ⭐ **naměřená nepřítomnost**, ⛔ ne vynechaný řádek
    (vynechaný řádek by se nedal odlišit od rozbité sondy).
    """
    now = _as_utc(now)
    rows: list[dict] = []
    for metric, kind in METRIC_KIND.items():
        last = _as_utc(last_by_metric.get(metric))
        age = None if last is None else max(0.0, (now - last).total_seconds())
        fresh, state = classify_metric(age, kind)
        rows.append({
            "key": metric,
            "kind": kind,
            "age_seconds": None if age is None else round(age, 1),
            "state": state,
            "freshness": fresh,
            "last_ingest_at": _iso(last),
        })
    return rows


def row_state(metrics: Iterable[Mapping]) -> tuple[str, str, Optional[float], Optional[str]]:
    """Souhrn ŘÁDKU zdroje z per-metrik: ``(state, freshness, age_seconds, last_ingest_at)``.

    ⭐ ``state`` = **NEJHORŠÍ ze ZNÁMÝCH** metrik (⛔ ne z nejnovější): tep
    3 dny starý vedle kroků starých minutu = ⏳ ``stale``. To je celý smysl
    modulu.
    ❔ ``unknown_metric`` do nejhoršího ⛔ nevstupuje — „nikdo neposlal" není
    porucha. Když není známá ŽÁDNÁ metrika ⇒ ``not_instrumented`` (zdroj sem
    nikdy nic nedodal — totéž, co říkal starý řádek při ``age None``).
    ⚠️ ``age_seconds`` / ``last_ingest_at`` = NEJNOVĚJŠÍ známá metrika:
    zůstává to poctivé „kdy naposledy COKOLI přiteklo" (kontext pro obrazovku
    a pro západku „očekávané zdroje" v hlídači), ⛔ ale stav se z toho nebere.
    """
    known = [m for m in metrics if m.get("state") != STATE_UNKNOWN_METRIC and m.get("age_seconds") is not None]
    if not known:
        return STATE_NOT_INSTRUMENTED, FRESH_UNKNOWN, None, None
    worst = max(known, key=lambda m: _SEVERITY.get(m.get("state"), 0))
    newest = min(known, key=lambda m: m["age_seconds"])
    return worst["state"], worst["freshness"], newest["age_seconds"], newest.get("last_ingest_at")


def stale_metric_keys(metrics: Iterable[Mapping]) -> tuple[str, ...]:
    """Klíče metrik, které jsou ⏳ ``stale`` — pro text poplachu / obrazovky."""
    return tuple(m["key"] for m in metrics if m.get("state") == STATE_STALE)


# ═══════════════════════════════════════════════════════════════════════════
# DB VRSTVA
# ═══════════════════════════════════════════════════════════════════════════

async def _device_pairs(db, user_ids: Optional[list[int]], now: datetime) -> set[tuple[int, str]]:
    """Dvojice ``(user_id, device_id)``, pod kterými mohou ležet vzorky.

    1. VŠECHNY tokeny ``garmin_ciq`` (⭐ i odvolané — data po nich v DB zůstala;
       jde o „poslal někdy někdo", ⛔ ne o „má dnes"),
    2. ``legacy`` pro každého uživatele s tokenem (vzorky bez identity),
    3. ⭐ kdo do ``garmin_ciq_samples`` psal v posledních 30 dnech (starý token
       bez claimu + ``device_id`` z těla, který v ``device_tokens`` není).
       Index ``ix_garmin_ciq_samples_timestamp`` to ohraničuje.
    """
    from models.device_token import DeviceToken
    from models.garmin_ciq_sample import GarminCiqSample

    pairs: set[tuple[int, str]] = set()
    stmt = select(DeviceToken.user_id, DeviceToken.device_id).where(
        DeviceToken.device_type == "garmin_ciq"
    )
    if user_ids is not None:
        stmt = stmt.where(DeviceToken.user_id.in_(user_ids))
    for uid, dev in (await db.execute(stmt.distinct())).all():
        if uid is None:
            continue
        pairs.add((int(uid), LEGACY_DEVICE_ID))
        if dev:
            pairs.add((int(uid), str(dev)[:64]))

    since = _as_utc(now) - RECENT_WRITERS_WINDOW
    recent = select(GarminCiqSample.user_id, GarminCiqSample.device_id).where(
        GarminCiqSample.timestamp >= since
    )
    if user_ids is not None:
        recent = recent.where(GarminCiqSample.user_id.in_(user_ids))
    for uid, dev in (await db.execute(recent.distinct())).all():
        if uid is not None and dev:
            pairs.add((int(uid), str(dev)))
    return pairs


async def last_by_metric(db, *, user_ids: Optional[Iterable[int]] = None,
                         now: Optional[datetime] = None) -> dict[str, Optional[datetime]]:
    """``{metrika: kdy naposledy VZNIKLA}`` — ⛔ ne kdy jsme řádek vložili.

    ``user_ids=None`` = celá platforma (sonda `/system`), jinak jen daní
    uživatelé (řádek pacienta). Metrika bez jediného vzorku = ``None``.
    ⚠️ Volající si sám dá SAVEPOINT (`_probe`), když nesmí shodit transakci.
    """
    from models.garmin_ciq_sample import GarminCiqSample
    from models.garmin_realtime_reading import GarminRealtimeReading

    stamp = _as_utc(now) or datetime.now(timezone.utc)
    ids = None if user_ids is None else [int(u) for u in user_ids]
    out: dict[str, Optional[datetime]] = {m: None for m in METRIC_KIND}
    if ids is not None and not ids:
        return out

    # 1) garmin_ciq_samples — per (user, device, metric) po prefixu unikátního indexu.
    for uid, dev in await _device_pairs(db, ids, stamp):
        for metric in METRIC_KIND:
            last = (await db.execute(
                select(func.max(GarminCiqSample.timestamp)).where(
                    GarminCiqSample.user_id == uid,
                    GarminCiqSample.device_id == dev,
                    GarminCiqSample.metric == metric,
                )
            )).scalar()
            last = _as_utc(last)
            if last is not None and (out[metric] is None or last > out[metric]):
                out[metric] = last

    # 2) garmin_realtime_readings — widget v1 (a zrcadlo v2). Zpětný sken po
    #    indexu timestamp se zastaví u prvního řádku s neprázdným sloupcem.
    for metric, column in LEGACY_COLUMNS.items():
        col = getattr(GarminRealtimeReading, column)
        stmt = select(func.max(GarminRealtimeReading.timestamp)).where(col.isnot(None))
        if ids is not None:
            stmt = stmt.where(GarminRealtimeReading.user_id.in_(ids))
        last = _as_utc((await db.execute(stmt)).scalar())
        if last is not None and (out[metric] is None or last > out[metric]):
            out[metric] = last
    return out


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
