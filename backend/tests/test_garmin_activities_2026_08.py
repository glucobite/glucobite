"""Aktivity z Garmin widgetu — ingest, idempotence, kurzor, sekce reportu.

CO SE TÍMHLE HLÍDÁ (a proč to vzniklo)
--------------------------------------
* **Aktivita je osa, ne ozdoba.** Aerobní zátěž glykémii sráží (hypo umí přijít
  i hodiny po skončení), anaerobní ji zvedá. Bez intervalu se to z CGM křivky
  oddělit nedá. Když se sběr aktivit tiše rozbije, sekce v reportu prostě
  zmizí a nikdo se to nedozví — proto ty testy.
* **``sub_sport`` se nesmí přepsat na NULL.** Chodí JEN z události
  ``onActivityCompleted``; ve zpětné historii ``UserActivity`` vůbec není.
  Doslání z historie by bez ochrany smazalo jediný rozdíl mezi „posilovna"
  a „běh na pásu".
* **Jedna pokažená aktivita nesmí shodit dávku.** Jinak by se kvůli jednomu
  tréninku zasekla i data ze senzorů — natrvalo.
* **Chyba u aktivit nesmí shodit vzorky.** Železné pravidlo zadání č. 3.
* **⛔ Žádná doporučení k dávkování.** Ani v reportu, ani nikde.

DB: in-memory **SQLite** (aiosqlite), PostgreSQL se nevyžaduje — stejný vzor
jako ``test_garmin_widget_v2_2026_08.py`` (včetně podstrčení SQLite dialektu
pro ``INSERT ... ON CONFLICT``).

Spuštění (z adresáře backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_garmin_activities_2026_08.py -q --noconftest
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
import pytest_asyncio

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    async_sessionmaker,
    create_async_engine,
)

from models.base import Base  # noqa: E402
from models.garmin_activity import GarminActivity  # noqa: E402
from models.garmin_ciq_sample import GarminCiqSample  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402
from models.iob_timeline import IOBTimeline  # noqa: E402
from routers import garmin_ciq  # noqa: E402
from services import activity_glucose_service as ags  # noqa: E402
from services import sport_taxonomy as tax  # noqa: E402

#: ⭐ Referenční „teď" pro celý modul — ZÁMĚRNĚ RELATIVNÍ ke skutečnému času.
#:
#: 🕰️ PROČ: ``receive_batch`` počítá okno platnosti proti
#: ``datetime.now(timezone.utc)`` (vzorky max 48 h staré, aktivity 30 dní).
#: S pevným ``NOW`` (bylo ``datetime(2026, 8, 26, 12, 0)``) proto testy, které
#: jdou přes endpoint, od 28. 8. 2026 padaly na ``rejected={'stale_sample': …}``
#: — a padaly by navždy. ⛔ Přepsat datum „na dnešek" NENÍ oprava, jen odklad.
#:
#: Proč −30 min: musí to být v minulosti (dopředu se toleruje jen
#: ``MAX_CLOCK_SKEW`` = 10 min), ale s rezervou na vzorky razítkované
#: ``NOW + 60 s``. ``microsecond=0`` kvůli ``int(NOW.timestamp())``.
NOW = (datetime.now(timezone.utc) - timedelta(minutes=30)).replace(microsecond=0)


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest_asyncio.fixture
async def db():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                GarminActivity.__table__,
                GarminCiqSample.__table__,
                GarminRealtimeReading.__table__,
                # 2026-08-27: IOB na startu aktivity se ČTE z hotové časové
                # řady (⛔ nepočítá se znovu — druhá pravda vedle té, kterou
                # vidí uživatel v aplikaci, je v tomhle projektu zakázaná).
                IOBTimeline.__table__,
            ],
        )
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


@pytest.fixture
def _sqlite_dialect(monkeypatch):
    """Podstrč SQLite variantu ``INSERT ... ON CONFLICT``.

    Produkce jede PostgreSQL. SQLite umí ``ON CONFLICT DO UPDATE`` se stejnou
    sémantikou, jen je to jiný konstruktor. Testuje se tím SKUTEČNÁ cesta kódu
    proti skutečné databázi: unikátní index, sloučení sloupců, ``COALESCE``.
    """
    monkeypatch.setattr(garmin_ciq, "pg_insert", sqlite_insert)


class _Ctx:
    """Ověřené hodinky bez toho, aby test musel razit JWT."""

    def __init__(self, user_id: int = 1, device_id: str = "venusq2-a1b2"):
        self.user = type("U", (), {"id": user_id})()
        self.jti = None  # bez `jti` → `touch_last_seen` se přeskočí
        self.token_device_id = device_id


def _act(minutes_ago: int = 90, duration_s: int = 2700, **over):
    """Aktivita ve tvaru, v jakém ji posílají hodinky."""
    start = int((NOW - timedelta(minutes=minutes_ago)).timestamp())
    payload = {
        "start_ts": start,
        "end_ts": start + duration_s,
        "duration_s": duration_s,
        "sport": 1,
        "src": "history",
    }
    payload.update(over)
    return payload


def _bounds():
    return {
        "oldest_allowed": NOW - garmin_ciq.MAX_ACTIVITY_AGE,
        "newest_allowed": NOW + garmin_ciq.MAX_CLOCK_SKEW,
    }


async def _post(db, *, activities=None, metrics=None, device_id="venusq2-a1b2"):
    return await garmin_ciq.receive_batch(
        garmin_ciq.BatchRequest(
            device_id=device_id, metrics=metrics or {}, activities=activities
        ),
        ctx=_Ctx(device_id=device_id),
        db=db,
    )


# ═══════════════════════════════════════════════════════════════════════════
#  1. VALIDACE — jedna pokažená aktivita nesmí shodit dávku
# ═══════════════════════════════════════════════════════════════════════════

def test_a_good_activity_parses() -> None:
    parsed, rejected = garmin_ciq.parse_batch_activities(
        [_act(sub_sport=3, distance_m=6120)], **_bounds()
    )
    assert rejected == {}
    assert len(parsed) == 1
    a = parsed[0]
    assert a["sport"] == 1 and a["sub_sport"] == 3
    assert a["duration_s"] == 2700
    assert a["distance_m"] == 6120
    # `ended_at` se dopočítá z trvání, ne z `end_ts` — konec je na hodinkách
    # odvozený od začátku, takže je to jedno číslo, ne dvě měření.
    assert (a["ended_at"] - a["started_at"]).total_seconds() == 2700


@pytest.mark.parametrize(
    "bad",
    [
        "tohle není slovnik",
        None,
        {},                                    # bez start_ts
        {"start_ts": "kdovi", "sport": 1},     # nečitelný čas
        {"start_ts": 1756200000},              # bez sportu
    ],
)
def test_malformed_activity_is_counted_not_fatal(bad) -> None:
    """⚠️ Kdyby jedna pokažená aktivita odmítla celou dávku, hodinky by ji
    poslaly znovu, zase by spadla — a se vzorky uvnitř téže dávky by se
    zasekly i ony. Natrvalo."""
    parsed, rejected = garmin_ciq.parse_batch_activities(
        [bad, _act()], **_bounds()
    )
    assert len(parsed) == 1, "dobrá aktivita musí projít i s pokaženou vedle"
    assert rejected.get("activity_malformed") == 1


@pytest.mark.parametrize(
    "duration,ok",
    [(59, False), (60, True), (2700, True), (86_400, True), (86_401, False)],
)
def test_duration_limits_match_the_contract(duration, ok) -> None:
    """Pod minutu to není trénink (spíš omylem spuštěné měření), nad den je to
    pokažený záznam."""
    parsed, rejected = garmin_ciq.parse_batch_activities(
        [_act(duration_s=duration)], **_bounds()
    )
    assert bool(parsed) is ok
    assert ("activity_bad_duration" in rejected) is (not ok)


def test_activity_from_the_future_is_rejected() -> None:
    """Hodinky se špatně nastaveným časem by jinak posunuly kurzor daleko
    dopředu a utnuly tím všechny další aktivity."""
    future = int((NOW + timedelta(hours=5)).timestamp())
    _p, rejected = garmin_ciq.parse_batch_activities(
        [_act(start_ts=future)], **_bounds()
    )
    assert rejected == {"activity_future": 1}


def test_very_old_activity_is_rejected_but_the_window_is_generous() -> None:
    """⚠️ Strop stáří je u aktivit ZÁMĚRNĚ 30 dní, ne 48 h jako u vzorků.

    Chybějící vzorek tepu z minulého týdne nikoho nezajímá; chybějící trénink
    z minulého týdne je v korelaci sport↔glykémie díra.
    """
    assert garmin_ciq.MAX_ACTIVITY_AGE == timedelta(days=30)
    week_old = _act(minutes_ago=7 * 24 * 60)
    parsed, rejected = garmin_ciq.parse_batch_activities([week_old], **_bounds())
    assert len(parsed) == 1 and rejected == {}

    ancient = _act(minutes_ago=40 * 24 * 60)
    _p2, rejected2 = garmin_ciq.parse_batch_activities([ancient], **_bounds())
    assert rejected2 == {"activity_stale": 1}


def test_implausible_distance_is_dropped_but_the_activity_survives() -> None:
    """🪤 JEDNOTKOVÁ POJISTKA.

    ``UserActivity.distance`` má NEOVĚŘENOU jednotku a
    ``ActivityMonitor.Info.distance`` je v Connect IQ v CENTIMETRECH. Kdyby to
    byly centimetry i tady, 6 km by dorazilo jako 612 000 — pořád „rozumná
    vzdálenost", ale 100× nesmyslná rychlost. Radši chybějící údaj než tichá
    lež v lékařském reportu.
    """
    parsed, rejected = garmin_ciq.parse_batch_activities(
        [_act(duration_s=2700, distance_m=612_000)], **_bounds()
    )
    assert len(parsed) == 1, "aktivita se kvůli vzdálenosti zahazovat nesmí"
    assert parsed[0]["distance_m"] is None
    assert rejected == {"activity_distance_dropped": 1}


def test_plausible_distance_passes() -> None:
    parsed, _r = garmin_ciq.parse_batch_activities(
        [_act(duration_s=2700, distance_m=6120)], **_bounds()
    )
    assert parsed[0]["distance_m"] == 6120


@pytest.mark.parametrize("value", [-1, 256, 1000, "beh", None, True])
def test_enum_values_outside_the_byte_range_never_reach_the_column(value) -> None:
    """``SmallInteger`` by přeteklo a v reportu by z toho vznikl nesmyslný
    sport. Neplatný ``sub_sport`` se zahodí, aktivita zůstane."""
    parsed, _r = garmin_ciq.parse_batch_activities(
        [_act(sub_sport=value)], **_bounds()
    )
    assert parsed[0]["sub_sport"] is None


def test_duplicate_start_inside_one_batch_keeps_the_richer_record() -> None:
    """Vyhrává POZDĚJŠÍ záznam — bývá to ten obohacený o ``sub_sport``
    z ``onActivityCompleted``."""
    start = int((NOW - timedelta(hours=2)).timestamp())
    parsed, rejected = garmin_ciq.parse_batch_activities(
        [_act(start_ts=start), _act(start_ts=start, sub_sport=20)], **_bounds()
    )
    assert len(parsed) == 1
    assert parsed[0]["sub_sport"] == 20
    assert rejected == {"activity_dup_in_batch": 1}


def test_activities_block_can_be_missing_entirely() -> None:
    """Běžný cyklus žádnou aktivitu nemá — nesmí to nic hlásit."""
    parsed, rejected = garmin_ciq.parse_batch_activities(None, **_bounds())
    assert parsed == [] and rejected == {}


# ═══════════════════════════════════════════════════════════════════════════
#  2. IDEMPOTENCE A SLUČOVÁNÍ
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.usefixtures("_sqlite_dialect")
async def test_resending_the_same_activity_creates_no_duplicate_row(db) -> None:
    """⭐ Jádro kontraktu: když se odpověď ztratí cestou, hodinky pošlou
    aktivitu znovu. Druhé odeslání nesmí vyrobit druhý řádek."""
    activity = _act()
    first = await _post(db, activities=[activity])
    assert (first.activities_accepted, first.activities_duplicates) == (1, 0)

    second = await _post(db, activities=[activity])
    assert (second.activities_accepted, second.activities_duplicates) == (0, 1)

    total = await db.scalar(select(func.count()).select_from(GarminActivity))
    assert total == 1, "opakovaná aktivita vytvořila duplicitní řádek"


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_sub_sport_from_the_event_is_never_erased_by_history(db) -> None:
    """⭐ NEJDŮLEŽITĚJŠÍ TEST TOHOHLE SOUBORU.

    ``sub_sport`` chodí JEN z ``onActivityCompleted``; ve zpětné historii
    ``UserActivity`` vůbec není. Když hodinky tutéž aktivitu doslaly z historie
    (např. po restartu, kdy se událost ztratila), naivní ``DO UPDATE`` by
    ``sub_sport`` přepsal na ``NULL`` — a tím zmizel jediný rozdíl mezi
    „posilovna" a „běh na pásu".
    """
    start = int((NOW - timedelta(hours=3)).timestamp())
    # 1) přišlo i se subsportem (posilovna)
    await _post(db, activities=[_act(start_ts=start, sport=10, sub_sport=20)])
    # 2) později doslání z historie — bez subsportu
    await _post(db, activities=[_act(start_ts=start, sport=10)])

    row = await db.scalar(select(GarminActivity))
    assert row.sub_sport == 20, "subsport z události se přepsal na NULL"


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_sub_sport_arriving_later_fills_a_null(db) -> None:
    """Opačný pořádek: nejdřív historie (bez subsportu), pak událost."""
    start = int((NOW - timedelta(hours=3)).timestamp())
    await _post(db, activities=[_act(start_ts=start, sport=1)])
    await _post(db, activities=[_act(start_ts=start, sport=1, sub_sport=3)])

    row = await db.scalar(select(GarminActivity))
    assert row.sub_sport == 3
    assert await db.scalar(select(func.count()).select_from(GarminActivity)) == 1


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_known_distance_is_not_erased_by_a_later_null(db) -> None:
    """Stejná ochrana jako u subsportu — ``COALESCE(nové, staré)``."""
    start = int((NOW - timedelta(hours=3)).timestamp())
    await _post(db, activities=[_act(start_ts=start, distance_m=6120)])
    await _post(db, activities=[_act(start_ts=start)])
    row = await db.scalar(select(GarminActivity))
    assert row.distance_m == 6120


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_two_watches_do_not_overwrite_each_other(db) -> None:
    """``device_id`` je v idempotenčním klíči: dvoje hodinky jednoho uživatele
    mohou nahrát tutéž aktivitu a nesmí si přepisovat řádky."""
    activity = _act()
    await _post(db, activities=[activity], device_id="watch-A")
    await _post(db, activities=[activity], device_id="watch-B")
    assert await db.scalar(select(func.count()).select_from(GarminActivity)) == 2


# ═══════════════════════════════════════════════════════════════════════════
#  3. KURZOR
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.usefixtures("_sqlite_dialect")
async def test_cursor_reports_the_newest_activity_the_server_has(db) -> None:
    """Na kurzoru stojí celá logika hodinek — posouvají ho až podle něj."""
    newest = int((NOW - timedelta(hours=1)).timestamp())
    result = await _post(
        db,
        activities=[
            _act(minutes_ago=600),
            _act(start_ts=newest),
            _act(minutes_ago=300),
        ],
    )
    assert result.activities_accepted == 3
    assert result.cursor[garmin_ciq.ACTIVITY_CURSOR_KEY] == newest


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_activity_cursor_is_scoped_per_device(db) -> None:
    """Kdyby byl kurzor společný pro účet, druhé hodinky by ho posunuly dopředu
    a ty první by přeskočily svoje vlastní aktivity."""
    await _post(db, activities=[_act(minutes_ago=60)], device_id="watch-A")
    older = int((NOW - timedelta(hours=10)).timestamp())
    result = await _post(
        db, activities=[_act(start_ts=older)], device_id="watch-B"
    )
    assert result.cursor[garmin_ciq.ACTIVITY_CURSOR_KEY] == older


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_cursor_has_no_activity_key_when_nothing_was_sent(db) -> None:
    """⚠️ Vrátit u prázdna nulu by hodinkám řeklo „jsi na začátku epochy"
    a ony by poslaly celou historii znovu. Chybějící klíč = „nech si svůj"."""
    result = await _post(db, metrics={"heart_rate": [[int(NOW.timestamp()), 70]]})
    assert garmin_ciq.ACTIVITY_CURSOR_KEY not in result.cursor


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_rejected_activity_does_not_move_the_cursor(db) -> None:
    """Zahozená aktivita nesmí posunout kurzor přes sebe — jinak by se ztratila
    natrvalo a nikdo by se to nedozvěděl."""
    # ⚠️ Proti SKUTEČNÉMU času, ne proti modulovému `NOW`: endpoint porovnává
    # s `datetime.now()`, takže s pevným datem test „z budoucnosti" jednou
    # zestárne do minulosti a začne selhávat sám od sebe (stalo se 27. 8. 2026).
    future = int(
        (datetime.now(timezone.utc) + timedelta(days=1)).timestamp()
    )
    result = await _post(db, activities=[_act(start_ts=future)])
    assert result.activities_accepted == 0
    assert result.rejected == {"activity_future": 1}
    assert garmin_ciq.ACTIVITY_CURSOR_KEY not in result.cursor


# ═══════════════════════════════════════════════════════════════════════════
#  4. AKTIVITY NESMÍ OHROZIT VZORKY (železné pravidlo č. 3)
# ═══════════════════════════════════════════════════════════════════════════

async def test_oversized_activity_block_is_refused(db) -> None:
    """Hodinky mají dávku dělit samy (strop 20 dle kontraktu)."""
    too_many = [_act(minutes_ago=100 + i * 60) for i in range(21)]
    with pytest.raises(HTTPException) as exc:
        await _post(db, activities=too_many)
    assert (exc.value.status_code, exc.value.detail) == (
        400, "too_many_activities"
    )


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_a_failure_in_activity_storage_never_loses_the_samples(
    db, monkeypatch
) -> None:
    """⭐ ŽELEZNÉ PRAVIDLO Č. 3.

    Kdyby výjimka ze zápisu aktivit (chybějící tabulka před migrací 0076,
    pokažený řádek) probublala ven, celá dávka by dostala 500, hodinky by ji
    poslaly znovu, zase by spadla — a data ze senzorů by se zasekla natrvalo
    kvůli jednomu tréninku.
    """
    async def _boom(*_a, **_kw):
        raise RuntimeError('relation "garmin_activities" does not exist')

    monkeypatch.setattr(garmin_ciq, "_store_activities", _boom)

    base = int(NOW.timestamp())
    result = await _post(
        db,
        metrics={"heart_rate": [[base, 72], [base + 60, 73]]},
        activities=[_act()],
    )
    assert result.accepted == 2, "vzorky se ztratily kvůli chybě u aktivit"
    assert result.cursor["heart_rate"] == base + 60
    assert result.activities_accepted == 0
    assert result.rejected.get("activity_write_failed") == 1


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_activity_only_batch_is_accepted(db) -> None:
    """Cyklus bez nových vzorků (vypnuté měření tepu) musí aktivitu poslat."""
    result = await _post(db, activities=[_act()])
    assert result.activities_accepted == 1
    assert (result.accepted, result.duplicates) == (0, 0)


def test_activity_is_not_smuggled_in_as_a_metric() -> None:
    """Regrese: aktivita je interval, ne vzorek. Kdyby se objevila mezi
    metrikami, dostala by 48hodinový strop stáří a idempotenci podle času
    vzorku — obojí je pro ni špatně."""
    assert "activity" not in garmin_ciq.BATCH_METRICS
    assert garmin_ciq.ACTIVITY_CURSOR_KEY not in garmin_ciq.BATCH_METRICS


def test_activity_write_uses_the_contract_key_and_coalesce() -> None:
    """Regrese: idempotence stojí na PŘESNÉM klíči z kontraktu a slučování
    na ``COALESCE`` (jinak se ``sub_sport`` přepíše na NULL)."""
    import inspect

    source = inspect.getsource(garmin_ciq._store_activities)
    assert '"user_id", "device_id", "started_at"' in source
    assert "coalesce" in source
    assert "db.add(" not in source, "slepý INSERT se nesmí vrátit"


def test_idempotency_key_is_unique_in_the_schema() -> None:
    """Kdyby unikátní index zmizel, ``ON CONFLICT`` by neměl o co se opřít."""
    idx = {i.name: i for i in GarminActivity.__table__.indexes}
    key = idx["ux_garmin_activities_key"]
    assert key.unique is True
    assert [c.name for c in key.columns] == ["user_id", "device_id", "started_at"]
    # NULL se v unikátním indexu „nikdy nerovná" → idempotence by tiše zmizela.
    assert GarminActivity.__table__.c.device_id.nullable is False
    assert GarminActivity.__table__.c.started_at.nullable is False


def test_timestamps_are_timezone_aware() -> None:
    """⚠️ V projektu už jednou byl timezone bug v reportu a v auditu #8 visí
    ``tz CGM dedup``. Naivní čas se do téhle tabulky nedostane."""
    for column in ("started_at", "ended_at", "created_at", "updated_at"):
        assert GarminActivity.__table__.c[column].type.timezone is True


# ═══════════════════════════════════════════════════════════════════════════
#  5. SEKCE REPORTU — jednotlivé aktivity, žádné závěry
# ═══════════════════════════════════════════════════════════════════════════

def _fake_activity(start=NOW, duration_s=1800, sport=1, sub_sport=None,
                   distance_m=None, act_id=1):
    return SimpleNamespace(
        id=act_id,
        device_id="venusq2-a1b2",
        started_at=start,
        ended_at=start + timedelta(seconds=duration_s),
        duration_s=duration_s,
        sport=sport,
        sub_sport=sub_sport,
        distance_m=distance_m,
    )


def _cgm_series(start, minutes, values, step_min=5):
    return [
        (start + timedelta(minutes=minutes + i * step_min), v)
        for i, v in enumerate(values)
    ]


def test_section_is_hidden_when_there_are_no_activities() -> None:
    """Prázdný rámeček s vysvětlivkou by v lékařském reportu jen zabíral místo."""
    empty = {"available": False, "count": 0}
    assert empty["available"] is False


async def test_section_returns_unavailable_without_activities(db) -> None:
    """Sekce se nesmí pokusit ani sáhnout na CGM, když není co krájet.

    ⭐ ``watch_active`` musí jít ven i tady: rozdíl mezi „nesportoval"
    a „sběr aktivit se tiše rozbil" je celý smysl té sondy.
    """
    result = await ags.build_activity_glucose_section(
        db, user_id=1,
        period_from=NOW - timedelta(days=14), period_to=NOW,
    )
    assert result == {"available": False, "count": 0, "watch_active": False}


async def test_no_activities_but_the_watch_was_sending(db) -> None:
    """⭐ POZITIVNÍ DETEKCE (pravidlo z KB: pojistka hlídá STAV, ne příznak).

    Hodinky vzorky posílaly, ale žádná dokončená aktivita nedorazila. Sekce
    v reportu na to musí umět napsat jednu poctivou větu — mlčení by tenhle
    stav nešlo odlišit od „uživatel prostě netrénoval".
    """
    db.add(
        GarminCiqSample(
            user_id=1, device_id="w", metric="heart_rate",
            timestamp=NOW - timedelta(days=1), value=72,
        )
    )
    await db.commit()

    result = await ags.build_activity_glucose_section(
        db, user_id=1,
        period_from=NOW - timedelta(days=14), period_to=NOW,
    )
    assert result["available"] is False
    assert result["watch_active"] is True


async def test_only_activities_starting_inside_the_period_are_taken(db) -> None:
    """⚠️ Kritérium je ZAČÁTEK, ne překryv — jinak by se tentýž trénink objevil
    ve dvou po sobě jdoucích reportech."""
    period_from = NOW - timedelta(days=7)
    for offset_days, act_id in ((-1, 1), (1, 2), (3, 3)):
        db.add(
            GarminActivity(
                id=act_id, user_id=1, device_id="w",
                started_at=period_from + timedelta(days=offset_days),
                ended_at=period_from + timedelta(days=offset_days, minutes=30),
                duration_s=1800, sport=1, source="ciq_widget",
            )
        )
    await db.commit()

    rows = await ags._load_activities(db, 1, period_from, NOW)
    assert [r.id for r in rows] == [2, 3]


def test_glucose_during_and_after_is_split_at_the_end_of_the_activity() -> None:
    start = NOW
    cgm = (
        _cgm_series(start, -30, [7.0, 7.2])          # před
        + _cgm_series(start, 0, [7.4, 6.8, 6.1, 5.6])  # během (0–15 min)
        + _cgm_series(start, 40, [4.9, 4.2])          # po
    )
    item = ags._build_item(_fake_activity(start=start), cgm, None)

    assert item["cgm_start"] == 7.4
    assert item["cgm_end"] == 5.6
    assert item["delta"] == pytest.approx(-1.8)
    assert item["min_during"] == 5.6
    assert item["min_after"] == 4.2
    assert item["cgm_points_during"] == 4
    assert item["cgm_points_after"] == 2


def test_cgm_point_count_is_always_reported() -> None:
    """⭐ Bez tohohle čísla se plynulá křivka postavená na dvou měřeních tváří
    jako spolehlivá. Libre má díry (KB) — report to musí přiznat."""
    start = NOW
    sparse = _cgm_series(start, 1, [8.0, 5.0], step_min=20)
    item = ags._build_item(_fake_activity(start=start), sparse, None)

    assert item["cgm_points_during"] == 2
    assert item["low_confidence"] is True, "dva body se nesmí tvářit jako křivka"


def test_a_well_covered_activity_is_not_flagged_as_low_confidence() -> None:
    start = NOW
    dense = _cgm_series(start, 0, [7.0, 6.8, 6.5, 6.4, 6.2, 6.0], step_min=5)
    item = ags._build_item(_fake_activity(start=start), dense, None)
    assert item["low_confidence"] is False


def test_delta_needs_two_points_not_one() -> None:
    """Jeden bod uvnitř aktivity nedává změnu — počítat ji z něj by byla
    vymyšlená nula."""
    start = NOW
    item = ags._build_item(
        _fake_activity(start=start), _cgm_series(start, 5, [6.0]), None
    )
    assert item["cgm_points_during"] == 1
    assert item["delta"] is None


def test_activity_without_any_cgm_data_does_not_crash() -> None:
    """Aktivita v díře senzoru je běžný stav, ne chyba."""
    item = ags._build_item(_fake_activity(), [], None)
    assert item["cgm_points_during"] == 0
    assert item["cgm_start"] is None and item["delta"] is None
    assert item["curve"] == []
    assert item["low_confidence"] is True


def test_curve_thinning_never_averages_away_a_hypo() -> None:
    """⚠️⚠️ TENHLE TEST UŽ JEDNOU ZABRAL.

    První verze ``_curve`` prořeďovala krokováním (``window[::3]``) a zářez
    3,2 mmol/L uprostřed sedmihodinové libreovské stopy z grafu **zmizel beze
    stopy**. Průměrování by ho zahladilo úplně stejně. Nadir se z křivky
    ztratit nesmí, ať je jakkoli dlouhá.
    """
    start = NOW
    values = [7.0] * 200
    values[100] = 3.2  # zářez
    series = _cgm_series(start, 0, values, step_min=1)
    curve = ags._curve(series, start)

    assert len(series) > ags.MAX_CURVE_POINTS, "test by jinak nic netestoval"
    assert len(curve) <= ags.MAX_CURVE_POINTS
    assert 3.2 in [v for _m, v in curve], "prořeďování zahodilo hypoglykémii"


def test_curve_thinning_keeps_the_peak_too() -> None:
    """Špička (TAR) se ztratit nesmí ze stejného důvodu jako nadir — obojí je
    to informace o tom, co zátěž s glykémií udělala."""
    start = NOW
    values = [7.0] * 200
    values[50] = 14.8
    curve = ags._curve(_cgm_series(start, 0, values, step_min=1), start)
    assert 14.8 in [v for _m, v in curve]


def test_short_curves_are_not_thinned_at_all() -> None:
    start = NOW
    series = _cgm_series(start, 0, [7.0, 6.5, 6.0], step_min=5)
    assert len(ags._curve(series, start)) == 3


def test_curve_is_relative_to_the_start_and_keeps_the_pre_window() -> None:
    start = NOW
    series = _cgm_series(start, -30, [7.0]) + _cgm_series(start, 10, [6.0])
    curve = ags._curve(series, start)
    assert curve[0][0] == pytest.approx(-30.0)
    assert curve[-1][0] == pytest.approx(10.0)


def test_hr_average_always_travels_with_its_sample_count() -> None:
    """„110 bpm ze 2 vzorků" je úplně jiná informace než „110 bpm ze 40"."""
    item = ags._build_item(
        _fake_activity(), [], {"hr_samples": 2, "hr_avg": 110.0, "hr_max": 118.0}
    )
    assert item["hr_samples"] == 2 and item["hr_avg"] == 110.0

    bare = ags._build_item(_fake_activity(), [], None)
    assert bare["hr_samples"] == 0 and bare["hr_avg"] is None


@pytest.mark.parametrize(
    "sport,sub,expected",
    [
        (1, None, "Běh"),
        (1, 1, "Běh — běžecký pás"),
        (10, 20, "Trénink — silový trénink"),
        (2, None, "Kolo"),
        (37, None, "Paddleboard"),   # 2026-08-27: mapa je nově KOMPLETNÍ
        (1, 250, "Běh"),             # neznámý subsport se prostě vynechá
        (1, 0, "Běh"),               # „obecné" nenese informaci → vynechá se
        (1, 255, "Běh"),             # „neplatný" totéž
        (None, None, "Neznámá aktivita"),
    ],
)
def test_sport_labels(sport, sub, expected) -> None:
    assert ags.sport_label(sport, sub) == expected


def test_window_matches_the_clinical_reason_for_the_section() -> None:
    """Pozdní pokles po aerobní zátěži se typicky projeví v řádu hodin —
    proto 6 h po konci, ne 1 h; a okno pozdní hypo sahá do 12 h."""
    assert ags.POST_MIN == 360
    assert ags.PRE_MIN == 60
    assert (ags.LATE_FROM_MIN, ags.LATE_MIN) == (240, 720)


# ═══════════════════════════════════════════════════════════════════════════
#  6. ⛔ ŽÁDNÁ DOPORUČENÍ K DÁVKOVÁNÍ
# ═══════════════════════════════════════════════════════════════════════════

def test_the_section_never_recommends_a_dose() -> None:
    """⛔ Železné pravidlo č. 2. Sekce popisuje data — rozhodnutí o inzulínu
    je věcí lékaře. MDR i zdravý rozum."""
    import inspect

    source = inspect.getsource(ags)
    for forbidden in (
        "suggest_bolus", "calculate_bolus", "bolus_calculator",
        "recommended_dose", "doporucena_davka", "snizit_davku",
    ):
        assert forbidden not in source, f"do sekce se dostalo {forbidden!r}"


def test_the_section_does_not_compare_sports_or_predict_late_hypos() -> None:
    """Research: srovnání podle typu chce ~20 aktivit v KAŽDÉ kategorii,
    statistika pozdní hypo ~10–15. Do té doby by to byl šum vydávaný za
    zjištění — a v lékařském reportu je to horší než mlčet."""
    result = ags._build_item(_fake_activity(), [], None)
    assert "by_sport" not in result
    assert "late_hypo_risk" not in result
    assert "recommendation" not in result


def test_activity_ingest_never_touches_alarms_or_the_bolus_calculator() -> None:
    """⛔ Hodinky jsou displej, ne budík — a aktivita už vůbec nesmí nic spustit."""
    import inspect

    source = inspect.getsource(garmin_ciq)
    for forbidden in (
        "worst_case_per_source", "notification_service",
        "send_notification", "suggest_bolus", "calculate_bolus",
    ):
        assert forbidden not in source, f"do widgetu se dostalo {forbidden!r}"


def test_dose_calculation_is_isolated_from_the_activity_modules() -> None:
    """⛔⛔ ŽELEZNÉ: výpočet dávky se sportem NESMÍ mít nic společného.

    Kalkulačka bolusu je klinické jádro projektu. Kdyby si
    z ní někdo sáhl na typ zátěže („po aerobní aktivitě uber"), byla by to
    nedeklarovaná změna klinické funkce — a v kódu by to vypadalo jako drobné
    vylepšení. Test je oboustranný: ani kalkulačka nesmí znát aktivity, ani
    aktivity nesmí sahat do kalkulačky.
    """
    from pathlib import Path

    backend = Path(__file__).resolve().parents[1]
    calculator = (backend / "services" / "bolus_calculator_service.py").read_text(
        encoding="utf-8"
    )
    for forbidden in (
        "activity_glucose_service", "sport_taxonomy",
        "garmin_activity", "GarminActivity", "load_type",
    ):
        assert forbidden not in calculator, (
            f"kalkulačka bolusu začala znát {forbidden!r} — to se stát nesmí"
        )

    for module in ("activity_glucose_service.py", "sport_taxonomy.py"):
        source = (backend / "services" / module).read_text(encoding="utf-8")
        for forbidden in ("bolus_calculator", "suggest_bolus", "calculate_bolus"):
            assert forbidden not in source, f"{module} sahá na {forbidden!r}"


# ═══════════════════════════════════════════════════════════════════════════
#  7. ⭐ ČÍSELNÍK SPORTŮ (services/sport_taxonomy.py)
# ═══════════════════════════════════════════════════════════════════════════

def test_the_map_no_longer_lies_about_golf() -> None:
    """🪤 REGRESE, KTERÁ UŽ V PRODUKCI BYLA.

    Zkrácená mapa uvnitř ``activity_glucose_service`` měla u 25/26/27 jména
    „Vnitřní kolo / Stepper / Eliptical" — což jsou hodnoty ze **SubSport**
    enumu. Garmin má na těch číslech golf, závěsné létání a jízdu na koni.
    Do reportu pro lékařku by tedy šlo „Vnitřní kolo" u partie golfu.
    """
    assert tax.SPORT_LABELS[25] == "Golf"
    assert tax.SPORT_LABELS[26] == "Závěsné létání"
    assert tax.SPORT_LABELS[27] == "Jízda na koni"


def test_the_sport_map_is_complete_against_the_garmin_enum() -> None:
    """Mapa musí pokrývat CELÝ ``Activity.Sport`` (API 3.2.0 + 4.1.6).

    Kdyby v ní chyběly hodnoty, tichý fallback „Aktivita (kód N)" by je
    schoval a nikdo by si nevšiml, že mapu nikdo neudržuje.
    """
    expected = set(range(0, 52)) | {56, 57} | set(range(58, 78)) | {255}
    expected -= {52, 53, 54, 55}  # ⚠️ 52–55 Garmin v enumu NEMÁ (díra)
    assert set(tax.SPORT_LABELS) == expected
    assert all(v and v.strip() for v in tax.SPORT_LABELS.values())


def test_the_sub_sport_map_is_complete_against_the_garmin_enum() -> None:
    expected = set(range(0, 98)) | {255}
    assert set(tax.SUB_SPORT_LABELS) == expected
    assert all(v and v.strip() for v in tax.SUB_SPORT_LABELS.values())


@pytest.mark.parametrize("code", [78, 100, 199, 254])
def test_an_unknown_sport_code_is_shown_not_swallowed(code) -> None:
    """⚠️ Garmin enum ROZŠIŘUJE (58–77 přibylo v API 4.1.6). Neznámé číslo
    nesmí spadnout, nesmí zmizet a nesmí se schovat pod „Jiné" — jinak
    přijdeme o záznam jen proto, že neznáme jméno."""
    label = tax.sport_label(code)
    assert label == f"Aktivita (kód {code})"
    assert str(code) in label, "číslo musí zůstat dohledatelné"
    assert tax.load_type(code) == tax.LOAD_UNKNOWN
    assert tax.load_label(tax.load_type(code)) == "neurčeno"


def test_labels_never_return_empty_or_raise_on_junk() -> None:
    """Report nesmí spadnout na tom, co mu z DB nebo z JSONu přijde."""
    for junk in (None, "x", object(), float("nan")):
        assert tax.sport_label(junk).strip()
        assert tax.load_type(junk) in tax.LOAD_LABELS
        assert tax.sport_label(1, junk).strip()


def test_every_classified_sport_has_a_name_and_vice_versa() -> None:
    """Dvě mapy, jeden číselník — nesmí se rozejít."""
    assert set(tax.SPORT_LOAD) == set(tax.SPORT_LABELS)
    assert set(tax.SUB_SPORT_LOAD) <= set(tax.SUB_SPORT_LABELS)
    assert set(tax.SPORT_LOAD.values()) <= set(tax.LOAD_LABELS)
    assert set(tax.SUB_SPORT_LOAD.values()) <= set(tax.LOAD_LABELS)


def test_the_sport_map_lives_in_exactly_one_place() -> None:
    """⚠️ Duplikát číselníku je záruka, že se ty dvě kopie jednou rozejdou
    (přesně to se v projektu stalo u ``resting_heart_rate``: widget posílal,
    server zahazoval, kontrakt tvrdil třetí věc a nic nespadlo)."""
    from pathlib import Path

    service = (
        Path(__file__).resolve().parents[1]
        / "services" / "activity_glucose_service.py"
    ).read_text(encoding="utf-8")
    assert "SPORT_LABELS: Dict" not in service
    assert "SUB_SPORT_LABELS: Dict" not in service
    assert "from services.sport_taxonomy import" in service


# ═══════════════════════════════════════════════════════════════════════════
#  8. ⭐⭐ TYP ZÁTĚŽE — aerobní vs. anaerobní působí na glykémii OPAČNĚ
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "sport,sub,expected",
    [
        (1, None, tax.LOAD_AEROBIC),      # běh
        (2, None, tax.LOAD_AEROBIC),      # kolo
        (5, None, tax.LOAD_AEROBIC),      # plavání
        (11, None, tax.LOAD_AEROBIC),     # chůze
        (62, None, tax.LOAD_ANAEROBIC),   # HIIT
        (47, None, tax.LOAD_ANAEROBIC),   # box
        (31, None, tax.LOAD_ANAEROBIC),   # lezení
        (7, None, tax.LOAD_MIXED),        # fotbal
        (8, None, tax.LOAD_MIXED),        # tenis
        (67, None, tax.LOAD_REST),        # meditace
        (24, None, tax.LOAD_REST),        # řízení auta
        (0, None, tax.LOAD_UNKNOWN),      # GENERIC = sběrný koš, hádat nebudeme
        (255, None, tax.LOAD_UNKNOWN),    # INVALID
    ],
)
def test_load_type_of_the_common_sports(sport, sub, expected) -> None:
    assert tax.load_type(sport, sub) == expected


@pytest.mark.parametrize(
    "sport,sub,expected,why",
    [
        (10, 20, tax.LOAD_ANAEROBIC,
         "TRAINING + STRENGTH_TRAINING = posilovna, ne 'smíšená'"),
        (2, 70, tax.LOAD_ANAEROBIC,
         "intervaly na kole jsou anaerobní, i když sport říká 'kolo'"),
        (1, 70, tax.LOAD_ANAEROBIC,
         "totéž u běhu"),
        (10, 43, tax.LOAD_REST,
         "jóga pod hlavičkou 'trénink' není zátěž"),
        (4, 26, tax.LOAD_AEROBIC,
         "stroje + kardio = aerobní"),
        (4, 20, tax.LOAD_ANAEROBIC,
         "stroje + činky = anaerobní"),
    ],
)
def test_sub_sport_overrides_the_sport(sport, sub, expected, why) -> None:
    """⭐ ``sub_sport`` je konkrétnější a je to JEDINÉ, čím se posilovna pozná
    od kruhového tréninku a intervaly na kole od vyjížďky."""
    assert tax.load_type(sport, sub) == expected, why


def test_the_classification_is_documented_as_a_rough_simplification() -> None:
    """⚠️ Zjednodušení, které není napsané, se za pár měsíců čte jako fakt.
    ⛔ A hlavně: nesmí samo o sobě ovlivnit dávku inzulínu."""
    doc = tax.__doc__ or ""
    body = tax.load_type.__doc__ or ""
    import inspect
    source = inspect.getsource(tax)
    assert "zjednodušení" in source.lower()
    assert "intenzita" in source.lower()
    assert "dávk" in (doc + body + source).lower()


# ═══════════════════════════════════════════════════════════════════════════
#  9. ⭐⭐ POZDNÍ (OPOŽDĚNÁ) HYPOGLYKEMIE — 4–12 h po zátěži
# ═══════════════════════════════════════════════════════════════════════════

def test_a_delayed_hypo_eight_hours_after_the_activity_is_detected() -> None:
    """⭐ TOHLE JE DŮVOD, PROČ SEKCE VZNIKLA.

    🪤 Zároveň regrese na past, která tu skutečně hrozila: kdyby se pozdní
    okno filtrovalo přes ``window`` (které končí na ``POST_MIN`` = 6 h),
    hypoglykémie v 8 h po tréninku by prostě NEEXISTOVALA.
    """
    start = NOW
    cgm = (
        _cgm_series(start, 0, [7.0, 6.4, 5.9])            # během
        + _cgm_series(start, 60, [6.5, 6.6])              # brzy po
        + _cgm_series(start, 8 * 60, [3.6, 3.4, 3.5])     # 8 h po konci → hypo
    )
    item = ags._build_item(_fake_activity(start=start, duration_s=1800), cgm, None)

    assert item["hypo_late"] is True
    assert item["hypo_late_min"] == 3.4
    assert item["late_evaluable"] is True
    # Bezprostřední okno (0–6 h) o té hypo nic neví — a nemá vědět.
    assert item["hypo_after"] is False


def test_a_single_low_reading_is_not_called_a_hypo() -> None:
    """⚠️ Jeden osamocený bod pod hranicí bývá kompresní artefakt (spaní na
    senzoru). Vymyšlená noční hypo v lékařském reportu je horší než chybějící
    řádek — ale minimum se přesto vypíše, ať je vidět, jak nízko to bylo."""
    start = NOW
    cgm = _cgm_series(start, 8 * 60, [6.0, 3.5, 6.1])
    item = ags._build_item(_fake_activity(start=start, duration_s=1800), cgm, None)

    assert item["hypo_late"] is False
    assert item["hypo_late_min"] == 3.5, "hodnota se schovat nesmí"
    assert item["hypo_late_points"] == 1


def test_a_gap_in_the_sensor_is_not_the_same_as_no_hypo() -> None:
    """⭐ „0 pozdních hypoglykemií" musí jít odlišit od „senzor tou dobou
    neměřil". Bez ``late_evaluable`` jsou to v reportu dvě opačná zjištění
    schovaná pod jedním číslem."""
    start = NOW
    only_during = _cgm_series(start, 0, [7.0, 6.8, 6.5])
    item = ags._build_item(_fake_activity(start=start), only_during, None)

    assert item["hypo_late"] is False
    assert item["late_evaluable"] is False
    assert item["cgm_points_late"] == 0


def test_a_nocturnal_delayed_hypo_is_flagged_in_local_time() -> None:
    """⭐ Noční pozdní hypo je klinicky nejhorší varianta — člověk spí.
    ⚠️ Rozhoduje LOKÁLNÍ čas: v létě je Praha UTC+2 a v UTC by 01:30 vyšlo
    na 23:30 předchozího dne. Timezone bug v reportu tu už jednou byl."""
    start = datetime(2026, 8, 26, 16, 0, tzinfo=timezone.utc)  # 18:00 lokálně
    cgm = _cgm_series(start, 8 * 60, [3.5, 3.3])  # nadir 00:05 UTC → 02:05 lokálně

    def to_local(dt):
        return dt + timedelta(hours=2)

    item = ags._build_item(
        _fake_activity(start=start, duration_s=1800), cgm, None, to_local
    )
    assert item["hypo_late"] is True
    assert item["hypo_late_nocturnal"] is True
    # Čas se hlásí u NADIRU, ne u prvního bodu pod hranicí — v reportu je
    # zajímavé, kde to bylo nejníž.
    assert item["hypo_late_at_local"].endswith("02:05")


def test_an_evening_delayed_hypo_is_not_flagged_as_nocturnal() -> None:
    start = datetime(2026, 8, 26, 8, 0, tzinfo=timezone.utc)  # 10:00 lokálně
    cgm = _cgm_series(start, 5 * 60, [3.5, 3.3])  # ~15:30 lokálně

    item = ags._build_item(
        _fake_activity(start=start, duration_s=1800), cgm, None,
        lambda dt: dt + timedelta(hours=2),
    )
    assert item["hypo_late"] is True
    assert item["hypo_late_nocturnal"] is False


def test_hypo_during_the_activity_is_reported_separately() -> None:
    start = NOW
    cgm = _cgm_series(start, 0, [5.0, 4.2, 3.6, 3.4])
    item = ags._build_item(_fake_activity(start=start), cgm, None)
    assert item["hypo_during"] is True
    assert item["hypo_during_min"] == 3.4
    assert item["hypo_after"] is False


def test_the_hypo_threshold_follows_the_users_target_not_a_hardcoded_value() -> None:
    """⚠️ Kdyby sekce počítala s 3,9 a TIR nad ní s uživatelskými 4,0, byly by
    v jednom reportu dvě definice hypa a nikdo by nevěděl, která platí."""
    start = NOW
    cgm = _cgm_series(start, 0, [3.95, 3.92])
    strict = ags._build_item(_fake_activity(start=start), cgm, None,
                             hypo_threshold=3.9)
    loose = ags._build_item(_fake_activity(start=start), cgm, None,
                            hypo_threshold=4.2)
    assert strict["hypo_during"] is False
    assert loose["hypo_during"] is True


# ═══════════════════════════════════════════════════════════════════════════
#  10. KONTEXT — IOB, sacharidy, rescue, směr
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "delta_values,expected",
    [
        ([8.0, 5.0], "down"),
        ([5.0, 8.0], "up"),
        ([7.0, 7.2], "flat"),    # 0,2 mmol/L je v šumu CGM (MARD ~10 %)
        ([7.0, 7.4], "flat"),
        ([7.0], None),           # jeden bod nedává směr
    ],
)
def test_direction_has_a_dead_band(delta_values, expected) -> None:
    """⚠️ Tvrdit „klesala" z rozdílu 0,3 mmol/L je čtení šumu — v lékařském
    reportu obzvlášť."""
    start = NOW
    item = ags._build_item(
        _fake_activity(start=start), _cgm_series(start, 0, delta_values), None
    )
    assert item["direction"] == expected
    assert item["direction_label"]  # nikdy prázdno


async def test_iob_at_start_is_read_from_the_timeline_not_recomputed(db) -> None:
    """⭐ „Glykémie klesla o 3" znamená něco jiného se 4 U na palubě a něco
    jiného s nulou. ⛔ IOB se ale NEPOČÍTÁ znovu — druhá pravda vedle té,
    kterou vidí uživatel v aplikaci, je v tomhle projektu zakázaná."""
    start = NOW
    for minutes, value in ((-3, 2.4), (-40, 9.9)):
        db.add(
            IOBTimeline(
                user_id=1, timestamp=start + timedelta(minutes=minutes),
                iob_value=value, calculation_basis="pen_scan",
            )
        )
    await db.commit()

    act = _fake_activity(start=start)
    out = await ags._load_iob_at_start(db, 1, [act])
    assert out[act.id] == 2.4, "vzít se má nejbližší záznam, ne kterýkoli"


async def test_iob_far_from_the_start_is_not_used(db) -> None:
    """Hodnota hodinu stará není IOB na startu. ``None`` je poctivější."""
    start = NOW
    db.add(
        IOBTimeline(
            user_id=1, timestamp=start - timedelta(minutes=60),
            iob_value=3.0, calculation_basis="pen_scan",
        )
    )
    await db.commit()
    assert await ags._load_iob_at_start(db, 1, [_fake_activity(start=start)]) == {}


def test_carbs_around_the_activity_distinguish_zero_from_unknown() -> None:
    """⚠️ „0 g" tvrdí, že se nejedlo. ``None`` říká „nevíme kolik". V reportu
    je to rozdíl, který se ztratit nesmí."""
    start = NOW
    end = start + timedelta(minutes=30)
    known = [(start - timedelta(minutes=30), 40.0), (end + timedelta(minutes=20), 15.0)]
    assert ags._carbs_around(known, start, end) == (55.0, 2, 0)

    unknown = [(start - timedelta(minutes=10), None)]
    assert ags._carbs_around(unknown, start, end) == (None, 1, 1)

    assert ags._carbs_around([], start, end) == (None, 0, 0)


def test_food_far_from_the_activity_is_not_counted() -> None:
    start = NOW
    end = start + timedelta(minutes=30)
    far = [(start - timedelta(hours=3), 60.0), (end + timedelta(hours=3), 60.0)]
    assert ags._carbs_around(far, start, end) == (None, 0, 0)


def test_rescue_is_never_merged_into_the_food_carbs() -> None:
    """⛔ Rescue je LÉČBA hypoglykemie, ne svačina. Sečíst je dohromady by
    znamenalo, že záchranné dojídání vypadá v reportu jako plánovaná svačina —
    a v KB je oddělení rescue zapsané jako trvalé pravidlo."""
    start = NOW
    item = ags._build_item(
        _fake_activity(start=start), [], None,
        carbs=[(start - timedelta(minutes=20), 30.0)],
        rescues=[(start + timedelta(hours=7), 16.0)],
    )
    assert item["carbs_around_g"] == 30.0
    assert item["rescue_g"] == 16.0 and item["rescue_n"] == 1
    assert item["carbs_around_n"] == 1, "rescue se nesmí započítat mezi jídla"


# ═══════════════════════════════════════════════════════════════════════════
#  11. BĚŽNÝ PŘÍPAD ZE ZPĚTNÉ HISTORIE + SOUHRN
# ═══════════════════════════════════════════════════════════════════════════

def test_an_activity_without_sub_sport_and_without_distance_is_normal() -> None:
    """⚠️ NEJBĚŽNĚJŠÍ PŘÍPAD, ne okrajový. ``UserProfile.UserActivity`` má
    přesně čtyři pole (start, trvání, vzdálenost, sport) — ``sub_sport`` tam
    vůbec není a ``distance`` je u posilovny/jógy ``null``."""
    item = ags._build_item(
        _fake_activity(sport=10, sub_sport=None, distance_m=None), [], None
    )
    assert item["sub_sport"] is None
    assert item["distance_m"] is None
    assert item["label"] == "Trénink"       # bez upřesnění, ale čitelně
    assert item["load"] == tax.LOAD_MIXED   # bez sub_sportu se posilovna nepozná
    assert item["load_label"] == "smíšená"


def test_the_summary_counts_but_never_averages() -> None:
    """⭐ Lékařka má na report minuty. Nahoře musí být „3 ze 7", ne výpis.
    ⛔ Ale POČET, ne průměr a ne srovnání sportů — na to je potřeba ~20
    aktivit v každé kategorii."""
    start = NOW
    run = ags._build_item(
        _fake_activity(start=start, sport=1, act_id=1),
        _cgm_series(start, 8 * 60, [3.5, 3.3]), None,
    )
    gym = ags._build_item(
        _fake_activity(start=start, sport=10, sub_sport=20, act_id=2), [], None
    )
    summary = ags._summarize([run, gym])

    assert summary["hypo_late_count"] == 1
    assert summary["late_evaluable_count"] == 1
    assert summary["by_load"]["aerobic"]["n"] == 1
    assert summary["by_load"]["aerobic"]["hypo_late"] == 1
    assert summary["by_load"]["anaerobic"]["n"] == 1
    assert summary["by_load"]["anaerobic"]["label"] == "anaerobní"
    # Aerobní vždycky před anaerobní — ať to v reportu nepřeskakuje.
    assert list(summary["by_load"]) == ["aerobic", "anaerobic"]
    for key in summary:
        assert "avg" not in key and "mean" not in key, "průměry se sem nesmí"


# ═══════════════════════════════════════════════════════════════════════════
#  12. VYKRESLENÍ SEKCE V REPORTU — všechny tři stavy
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️ HTML reportu se staví uvnitř routy (~7 600 řádků f-stringů) a nemá žádnou
#    volatelnou funkci, přes kterou by se dal vyrobit celý dokument bez DB.
#    Tenhle helper proto vyřízne PRÁVĚ tenhle blok podle textových kotev
#    a spustí ho nad podstrčeným ``adv``. Je to méně, než vykreslit report
#    celý — ale je to VÍC než kontrola zdrojáku očima: sekce se opravdu složí
#    a chyba ve f-stringu (nebo klíč, který služba přestala posílat) se
#    projeví jako pád testu.

def _render_activity_section(activity_glucose) -> str:
    import textwrap
    from pathlib import Path
    from types import SimpleNamespace

    src = (
        Path(__file__).resolve().parents[1] / "routers" / "report_html.py"
    ).read_text(encoding="utf-8")
    start = src.index('    _ag = adv.get("activity_glucose") or {}')
    end = src.index("    # M208: ISF always visible")
    block = textwrap.dedent(src[start:end])
    from services.report_zdroje import cit
    ns = {
        "_esc": lambda v: str(v),
        "EB": "<b>EB</b>",
        # ⭐ D4-2 (5. 10. 2026): věta o typu zátěže nese citaci L4-27.
        "cit": cit,
        "data": SimpleNamespace(period_days=14),
        "adv": ({} if activity_glucose is None
                else {"activity_glucose": activity_glucose}),
    }
    # ⭐ BE-4 (29. 10. 2026): formát čísel podle jazyka (cs čárka) — helpery modulu.
    import routers.report_html as _rh
    for _k in ("_cislo_cz_d73", "_cislo_cz_znam_be4", "_cislo_cz_raw_be4", "_text_cz_be4", "_carka_d89"):
        ns[_k] = getattr(_rh, _k)
    exec(compile(block, "report_html:activity_section", "exec"), ns)  # noqa: S102
    return ns["_sport_glucose_html"]


def _rendered_activity(**over):
    base = {
        "id": 1, "date_local": "26.08.", "time_local": "17:00",
        "end_time_local": "17:45", "label": "Běh — terén", "load": "aerobic",
        "load_label": "aerobní", "duration_min": 45, "distance_m": 6120,
        "cgm_start": 7.4, "cgm_end": 4.9, "delta": -2.5, "min_during": 4.9,
        "min_after": 5.2, "hypo_during": False, "hypo_after": False,
        "hypo_late": True, "hypo_late_min": 3.2,
        "hypo_late_at_local": "27.08. 02:05", "hypo_late_nocturnal": True,
        "late_evaluable": True, "iob_start": 1.8, "carbs_around_g": 30.0,
        "carbs_around_n": 1, "carbs_unknown_n": 0, "rescue_g": 16.0,
        "rescue_n": 1, "cgm_points_during": 9, "cgm_points_after": 40,
        "cgm_points_late": 55, "low_confidence": False,
        "hr_samples": 12, "hr_avg": 142.0,
    }
    base.update(over)
    return base


def test_the_report_section_survives_a_period_without_a_single_activity() -> None:
    """⚠️ ŽELEZNÉ: aktivity jsou doplněk. Report bez jediné aktivity se musí
    vykreslit — ne prázdný rámeček a hlavně ne pád."""
    assert _render_activity_section(None) == ""
    assert _render_activity_section(
        {"available": False, "count": 0, "watch_active": False}
    ) == ""


def test_a_silent_activity_feed_gets_one_honest_sentence() -> None:
    """⭐ Hodinky posílaly, ale aktivita nedorazila → jedna věta, žádná
    tabulka. Bez toho by „nesportoval" a „sběr se rozbil" vypadaly stejně."""
    html = _render_activity_section(
        {"available": False, "count": 0, "watch_active": True}
    )
    assert "<table>" not in html
    assert "nedorazila žádná dokončená aktivita" in html


def test_the_section_renders_and_puts_the_pattern_first() -> None:
    """⭐ Lékařka má na report MINUTY. Nahoře musí být počty, ne výpis."""
    html = _render_activity_section({
        "available": True, "count": 2, "post_min": 360, "late_from_min": 240,
        "late_min": 720, "hypo_threshold": 3.9, "low_confidence_count": 1,
        "hypo_during_count": 0, "hypo_after_count": 0, "hypo_late_count": 1,
        "hypo_late_nocturnal_count": 1, "late_evaluable_count": 1,
        "by_load": {
            "aerobic": {"label": "aerobní", "n": 1, "hypo_during": 0,
                        "hypo_after": 0, "hypo_late": 1},
            "anaerobic": {"label": "anaerobní", "n": 1, "hypo_during": 0,
                          "hypo_after": 0, "hypo_late": 0},
        },
        "activities": [
            _rendered_activity(),
            # ⚠️ Běžný případ ze zpětné historie: bez sub_sportu, bez
            #    vzdálenosti, bez CGM. Nesmí rozbít řádek.
            _rendered_activity(
                id=2, label="Trénink", load="anaerobic", load_label="anaerobní",
                distance_m=None, cgm_start=None, cgm_end=None, delta=None,
                min_during=None, min_after=None, hypo_late=False,
                hypo_late_min=None, hypo_late_at_local=None,
                hypo_late_nocturnal=False, late_evaluable=False, iob_start=None,
                carbs_around_g=None, carbs_around_n=2, carbs_unknown_n=2,
                rescue_g=None, rescue_n=0, cgm_points_during=0,
                cgm_points_after=0, cgm_points_late=0, low_confidence=True,
                hr_samples=0, hr_avg=None,
            ),
        ],
    })
    # Karty (přehled) jsou PŘED tabulkou.
    assert html.index("Pozdní hypo (4&#8211;12&#160;h po)") < html.index("<table>")
    assert html.count("<tr>") == 3          # hlavička + dvě aktivity
    assert "27.08. 02:05" in html           # kdy pozdní hypo nastala
    assert "&#127769;" in html              # měsíc = lokální noc
    assert "bez dat" in html                # aktivita bez CGM v pozdním okně
    assert "rescue" in html                 # léčba hypa vedle jídla
    assert "aerobní" in html and "anaerobní" in html
    # ⛔ Ani stopa po doporučení k dávkování.
    for forbidden in ("uber", "sniz dávku", "doporucujeme", "před sportem si"):
        assert forbidden not in html.lower()
