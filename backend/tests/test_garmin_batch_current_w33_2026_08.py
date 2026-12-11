"""⭐ W33 — ``POST /garmin-ciq/batch`` přikládá tělo ``GET /garmin-ciq/current``.

CO SE TÍMHLE HLÍDÁ (a proč to vzniklo)
--------------------------------------
Widget dělal na jeden pětiminutový cyklus **dva** HTTP požadavky: nahrát vzorky
(``/batch``) a stáhnout glykémii (``/current``). Rádiové okno je zdaleka
nejdražší položka spotřeby hodinek — **576 požadavků denně** místo 288.
Od widgetu 1.10.0 stačí, když server přiloží aktuální stav rovnou do odpovědi
na dávku (klíč ``current``); druhý požadavek pak ⛔ vůbec nevznikne.

⭐⭐ **NEJDŮLEŽITĚJŠÍ TEST SOUBORU**
   ``test_batch_attaches_exactly_what_current_would_return`` — přiložené tělo
   musí být **BAJT ZA BAJT** to, co nad týmiž daty vrátí ``GET /current``.
   ⛔ Dvě cesty ke stejnému číslu se dřív nebo později rozejdou a nikdo pak
   neví, které z nich lže. Tenhle typ chyby v projektu **už byl** — nález
   **AUD8-004** (TIR spočtený v jednom dokumentu dvakrát a pokaždé jinak).
   Proto obě místa volají jedinou :func:`routers.garmin_ciq.build_current_payload`
   a tenhle test to hlídá výsledkem, ne dobrou vůlí.

DALŠÍ TŘI VĚCI, KTERÉ SE TU HLÍDAJÍ
   * ⛔ **selhání výpočtu glykémie nesmí shodit uložení vzorků** — vzorky jsou
     ta práce, glykémie je bonus; odpověď smí přijít bez ``current``,
     ⛔ ale NIKDY jako 500 (hodinky by dávku poslaly znovu, zase by spadla
     a data by se zasekla natrvalo),
   * uživatel **bez CGM dat** → ``current`` je ``null`` a nic nespadne,
     hodinky si 204 dotáhnou samy,
   * **starý widget** (< 1.10.0) klíč neumí → musí dál fungovat beze změny.

📌 Změna se v changelogu jmenuje **W34** (serverová půlka); **W33** je půlka
widgetová (1.10.0), po které je pojmenovaný tenhle soubor. Kontrakt: **v2.4**,
`garmin-widget/docs/API-KONTRAKT-WIDGET-V2.md`, **sekce 3c**.

DB: in-memory **SQLite** (aiosqlite), PostgreSQL se nevyžaduje.

Spuštění (z adresáře backend/):
    pytest tests/test_garmin_batch_current_w33_2026_08.py -q --noconftest
"""
from __future__ import annotations

import inspect
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
import pytest_asyncio

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    async_sessionmaker,
    create_async_engine,
)

from models.base import Base  # noqa: E402
from models.garmin_ciq_sample import GarminCiqSample  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402
from models.glucose_reading import GlucoseReading  # noqa: E402
from routers import garmin_ciq  # noqa: E402
from services import cgm_window_stats as cws  # noqa: E402

NOW = datetime(2026, 8, 28, 12, 0, tzinfo=timezone.utc)
USER = 1
DEVICE = "ciq-8f3k1qz0m7ubx2rd9av5tc6new4p0s"


# ── override: tenhle modul nepotřebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest.fixture(autouse=True)
def _no_stats_cache():
    """⚠️ Cache statistik je per proces — mezi testy MUSÍ pryč, jinak by
    druhý test dostal odpověď na data prvního."""
    cws.clear_cache()
    yield
    cws.clear_cache()


@pytest.fixture(autouse=True)
def _frozen_now(monkeypatch):
    """Zafixuje ``datetime.now`` na :data:`NOW`.

    ⭐ Bez tohohle by se ⭐ hlavní test souboru (shoda těl) nedal napsat
    poctivě: ``/batch`` a ``/current`` běží každý ve svém okamžiku a pole
    ``server_time`` / ``measured_ago_s`` by se lišila o jednotky sekund.
    S tolerancí by test přestal hlídat právě to, na čem záleží — proto se
    fixuje čas, ne porovnání.
    """
    class _FixedDatetime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW

    monkeypatch.setattr(garmin_ciq, "datetime", _FixedDatetime)


@pytest.fixture(autouse=True)
def _stub_iob(monkeypatch):
    """IOB je samostatná (těžká) větev sdíleného výpočtu — tady se nahrazuje.

    ⚠️ **PROČ, a proč to test neoslabuje.** ``insulin_doses`` se v SQLite
    nedá založit z ORM: má ``CHECK (char_length(note) <= 1000)``, což je
    funkce, kterou SQLite nezná, a cizí klíče na ``meal_events`` /
    ``bolus_suggestions``. Sám výpočet IOB testuje bolusová sada; tady jde
    o to, že OBĚ cesty berou tutéž hodnotu z TÉŽE funkce — a to se stubem
    platí úplně stejně (kdyby si ``/batch`` počítal IOB po svém, stub by se
    v jeho odpovědi neprojevil a test spadne).
    """
    from services import bolus_calculator_service as bcs

    async def _fake_iob(_db, _user_id):
        return 1.5

    async def _fake_age(_db, _user_id, _now):
        return 600

    monkeypatch.setattr(bcs, "_compute_server_iob", _fake_iob)
    monkeypatch.setattr(garmin_ciq, "_newest_dose_age_seconds", _fake_age)


@pytest.fixture(autouse=True)
def _sqlite_dialect(monkeypatch):
    """Podstrč SQLite variantu ``INSERT ... ON CONFLICT`` (produkce = PostgreSQL).

    Mění se jen generované SQL, ne chování, na kterém testy stojí — stejné
    odůvodnění jako v ``test_garmin_widget_v2_2026_08.py``.
    """
    monkeypatch.setattr(garmin_ciq, "pg_insert", sqlite_insert)


@pytest_asyncio.fixture
async def db():
    """Čerstvá in-memory SQLite session se schématem, které W33 potřebuje.

    ``user_profiles`` a ``user_app_settings`` se zakládají RUČNĚ: mají sloupce
    typu PostgreSQL ``JSONB``, který SQLite z ORM modelu vyrobit neumí.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                GarminCiqSample.__table__,
                GarminRealtimeReading.__table__,
                GlucoseReading.__table__,
            ],
        )
        await conn.exec_driver_sql(
            "CREATE TABLE user_profiles ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_id INTEGER NOT NULL,"
            " target_low REAL, target_high REAL,"
            " timezone TEXT,"
            " data_source_preferences TEXT DEFAULT '{}')"
        )
        await conn.exec_driver_sql(
            "CREATE TABLE user_app_settings ("
            " id INTEGER PRIMARY KEY AUTOINCREMENT,"
            " user_id INTEGER NOT NULL,"
            " settings TEXT NOT NULL DEFAULT '{}',"
            " created_at TIMESTAMP, updated_at TIMESTAMP)"
        )
    session = async_sessionmaker(engine, expire_on_commit=False)()
    try:
        yield session
    finally:
        await session.close()
        await engine.dispose()


class _Ctx:
    """Ověřené hodinky bez toho, aby test musel razit JWT."""

    def __init__(self, user_id: int = USER, device_id: str = DEVICE):
        self.user = type("U", (), {"id": user_id})()
        self.jti = None  # bez `jti` → `touch_last_seen` se přeskočí
        self.token_device_id = device_id


async def _seed_cgm(db, *, newest_minutes_ago: int = 2, count: int = 40) -> None:
    """Řada CGM čtení po 5 minutách, končící ``newest_minutes_ago`` před NOW."""
    values = [7.0, 7.4, 7.8] + [6.5] * (count - 3)
    for i, value in enumerate(values):
        db.add(
            GlucoseReading(
                user_id=USER,
                value=value,
                timestamp=NOW - timedelta(minutes=newest_minutes_ago + i * 5),
                source="libre3",
                is_calibration=False,
                is_deleted=False,
                idempotency_key=f"w33-{i}",
            )
        )
    await db.commit()


def _metrics(offset_min: int = 0) -> dict:
    base = int((NOW - timedelta(minutes=10 - offset_min)).timestamp())
    return {"heart_rate": [[base, 72], [base + 60, 73]], "stress": [[base, 25]]}


async def _post_batch(db, metrics=None):
    return await garmin_ciq.receive_batch(
        garmin_ciq.BatchRequest(device_id=DEVICE, metrics=metrics or _metrics()),
        ctx=_Ctx(),
        db=db,
    )


async def _get_current(db):
    return await garmin_ciq.get_current(ctx=_Ctx(), db=db)


# ═══════════════════════════════════════════════════════════════════════════
#  1. ⭐⭐ JEDNO TĚLO, DVĚ CESTY — jádro celé změny
# ═══════════════════════════════════════════════════════════════════════════

async def test_batch_attaches_exactly_what_current_would_return(db) -> None:
    """⭐⭐ **NEJDŮLEŽITĚJŠÍ TEST SOUBORU.**

    Nad TÝMIŽ daty musí přiložené ``current`` sedět s odpovědí ``GET /current``
    **do posledního pole** — glykémie, jednotka, trend, šipka, IOB, prahy
    i celý blok ``stats``.

    ⛔ Kdyby si ``/batch`` skládal odpověď po svém, ukázaly by hodinky po dávce
    jiné číslo než po samostatném dotazu (nález **AUD8-004**).
    """
    await _seed_cgm(db)

    batch = await _post_batch(db)
    current = await _get_current(db)

    assert batch.current is not None, "glykémie se k dávce nepřiložila vůbec"
    assert batch.current.model_dump() == current.model_dump()


async def test_the_attached_body_carries_the_real_numbers_not_placeholders(
    db,
) -> None:
    """Pojistka k předchozímu testu: shoda dvou prázdných objektů by taky
    „prošla". Tady se ověřuje, že to jsou opravdová data."""
    await _seed_cgm(db)

    batch = await _post_batch(db)

    cur = batch.current
    assert cur.glucose == 7.0            # nejnovější čtení
    assert cur.unit == "mmol/L"
    assert cur.stale is False            # 2 min < 15 min
    assert cur.measured_ago_s == 120
    assert (cur.iob_u, cur.iob_measured_ago_s) == (1.5, 600)
    assert cur.stats is not None and cur.stats.count == 40


async def test_both_paths_go_through_the_one_shared_builder() -> None:
    """⛔ REGRESE: druhá cesta k témuž číslu.

    Hlídá se to na zdrojáku, protože rozejít se dá i tak, že někdo do
    ``/batch`` doplní „jen rychlou glykémii bez statistik" — a chvíli by to
    dokonce vypadalo, že to funguje.
    """
    batch_src = inspect.getsource(garmin_ciq.receive_batch)
    current_src = inspect.getsource(garmin_ciq.get_current)

    assert "build_current_payload" in batch_src
    assert "build_current_payload" in current_src

    # ⛔ Ani jeden endpoint nesmí sahat na stavební kameny odpovědi sám.
    for name, src in (("receive_batch", batch_src), ("get_current", current_src)):
        for forbidden in (
            "select_current",
            "_compute_server_iob",
            "compute_window_stats",
            "_trend_from_series",
            "_resolve_glucose_unit",
        ):
            assert forbidden not in src, (
                f"{name} si skládá odpověď sám ({forbidden}) — "
                "to je přesně ta cesta k AUD8-004"
            )


def test_the_shared_body_is_never_cached() -> None:
    """⛔ Hotové tělo se NESMÍ odkládat.

    Kdyby ano, ``/batch`` by mohl přiložit STARŠÍ hodnotu, než jakou by o pár
    sekund později vrátil samostatný ``/current`` — a widget by kvůli té
    přiložené ten čerstvý dotaz vynechal. Zastaralá glykémie „zadarmo" je
    horší než žádná. (60s cache uvnitř `cgm_window_stats` je něco jiného:
    je uvnitř SDÍLENÉHO výpočtu, takže obě cesty vidí totéž.)
    """
    src = inspect.getsource(garmin_ciq.build_current_payload)
    assert "lru_cache" not in src
    assert "_current_cache" not in src
    # Funkce nesmí být obalená žádným memoizérem.
    assert not hasattr(garmin_ciq.build_current_payload, "cache_info")


async def test_the_stats_query_runs_once_per_batch_not_twice(db, monkeypatch):
    """⚠️ ``/batch`` nesmí zdražit víc, než kolik dělal samostatný ``/current``.

    Statistiky za 24 h jsou z přidané práce ta největší položka po IOB —
    tenhle test hlídá, že se počítají **jednou** za dávku.
    """
    await _seed_cgm(db)
    calls = {"n": 0}
    real = cws.compute_window_stats

    async def _counted(*args, **kwargs):
        calls["n"] += 1
        return await real(*args, **kwargs)

    monkeypatch.setattr(cws, "compute_window_stats", _counted)

    await _post_batch(db)

    assert calls["n"] == 1


# ═══════════════════════════════════════════════════════════════════════════
#  2. ⛔ VZORKY JSOU TA PRÁCE — glykémie je bonus
# ═══════════════════════════════════════════════════════════════════════════

async def test_a_failing_glucose_computation_never_loses_the_samples(
    db, monkeypatch
) -> None:
    """⛔⛔ Selhání výpočtu glykémie NESMÍ shodit uložení dávky.

    Kdyby probublalo ven, hodinky by dostaly 500, dávku poslaly znovu, zase by
    spadla — a data ze senzorů by se zasekla NATRVALO. Správné chování:
    vzorky uložené, odpověď 200 **bez** ``current``, widget si ho dotáhne sám.
    """
    await _seed_cgm(db)

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("IOB se rozsypalo")

    monkeypatch.setattr(garmin_ciq, "build_current_payload", _boom)

    result = await _post_batch(db)

    assert result.accepted == 3, "vzorky se musí uložit i tak"
    assert result.current is None, "při selhání se nesmí přiložit nic"

    stored = (
        await db.execute(
            select(func.count()).select_from(GarminCiqSample).where(
                GarminCiqSample.user_id == USER
            )
        )
    ).scalar()
    assert stored == 3, "vzorky musí být v databázi TRVALE (po commitu)"


async def test_the_session_is_usable_again_after_a_failed_current(
    db, monkeypatch
) -> None:
    """⚠️ Po chybě na úrovni DB je transakce neplatná — bez ``rollback()`` by
    session odcházela rozbitá do poolu a další požadavek by spadl na něčem
    úplně jiném."""
    await _seed_cgm(db)

    async def _boom(*_args, **_kwargs):
        raise RuntimeError("rozbitá transakce")

    monkeypatch.setattr(garmin_ciq, "build_current_payload", _boom)
    await _post_batch(db)

    # Session musí být dál použitelná.
    again = (
        await db.execute(
            select(func.count()).select_from(GarminCiqSample)
        )
    ).scalar()
    assert again == 3


def test_the_failure_branch_rolls_back_and_does_not_reraise() -> None:
    """Regrese na tvar ošetření — ⛔ žádné `raise` v té větvi."""
    src = inspect.getsource(garmin_ciq.receive_batch)
    tail = src.split("build_current_payload", 1)[1]
    assert "rollback" in tail
    assert "raise" not in tail.split("return BatchResponse", 1)[0]


# ═══════════════════════════════════════════════════════════════════════════
#  3. Uživatel bez CGM dat + zastaralá hodnota
# ═══════════════════════════════════════════════════════════════════════════

async def test_user_without_cgm_data_gets_no_current_and_nothing_crashes(db):
    """Server nemá co ukázat → klíč zůstane ``null`` a hodinky si to dotáhnou.

    ⛔ Nesmí se přiložit „prázdná" glykémie ani nula — nula se dá přečíst jako
    těžká hypoglykémie. V odpovědi na dávku nejde poslat 204, takže jediný
    poctivý překlad je „nic tu není, zeptej se zvlášť".
    """
    result = await _post_batch(db)

    assert result.accepted == 3
    assert result.current is None

    # A samostatný dotaz nad týmiž daty vrátí 204 — obě cesty říkají totéž.
    resp = await _get_current(db)
    assert getattr(resp, "status_code", None) == 204


async def test_a_stale_reading_is_still_attached(db) -> None:
    """⚠️ ROZHODNUTÍ, které se nemá tiše otočit.

    Přiložení se **nepodmiňuje čerstvostí**. Tělo se skládá v tomhle
    požadavku, ne z cache — samostatný ``/current`` o pár sekund později by nad
    týmiž daty vrátil doslova totéž včetně ``stale=true``. Vynechat přiložení
    u zastaralé hodnoty by tedy nezískalo čerstvější číslo, jen by to stálo to
    rádiové okno, kvůli kterému se celá změna dělá. Widget si se ``stale``
    poradí sám (⛔ ukázat zastaralé číslo jako aktuální nesmí — kontrakt,
    sekce „Bezpečnostní pravidla pro zobrazení").
    """
    await _seed_cgm(db, newest_minutes_ago=45)

    result = await _post_batch(db)

    assert result.current is not None
    assert result.current.stale is True
    assert result.current.measured_ago_s == 45 * 60


# ═══════════════════════════════════════════════════════════════════════════
#  4. Zpětná kompatibilita — starý widget se nesmí rozbít
# ═══════════════════════════════════════════════════════════════════════════

async def test_old_client_still_gets_every_field_it_knows(db) -> None:
    """Widget < 1.10.0 klíč ``current`` neumí — a nesmí ho to zajímat.

    Monkey C neznámý klíč v JSON slovníku ignoruje, takže změna je čistě
    aditivní. Hlídá se, že se nic ze staré odpovědi neztratilo ani nepřejmenovalo.
    """
    await _seed_cgm(db)

    body = (await _post_batch(db)).model_dump()

    for key in (
        "accepted", "duplicates", "cursor", "rejected",
        "activities_accepted", "activities_duplicates",
    ):
        assert key in body, f"stará odpověď přišla o klíč {key!r}"
    assert body["accepted"] == 3
    assert body["cursor"]["heart_rate"] > 0


def test_the_attached_key_is_optional_on_the_model() -> None:
    """Odpověď musí jít sestavit i bez ``current`` — starý kód, starý test,
    fallback po selhání."""
    resp = garmin_ciq.BatchResponse(accepted=1, duplicates=0, cursor={})
    assert resp.current is None


def test_the_key_is_sent_as_null_not_omitted() -> None:
    """⚠️ ZÁMĚRNĚ **bez** ``exclude_none``.

    Kdyby ``/batch`` vynechával prázdná pole a ``/current`` je posílal jako
    ``null``, byla by to dvě různá těla — a přesně tomu se tu má zabránit.
    Widget si s ``null`` poradí: ``null instanceof Lang.Dictionary`` je
    v Monkey C ``false`` (na tomtéž stojí i jeho ošetření prázdné odpovědi).
    """
    dumped = garmin_ciq.BatchResponse(
        accepted=0, duplicates=0, cursor={}
    ).model_dump()
    assert "current" in dumped and dumped["current"] is None


# ═══════════════════════════════════════════════════════════════════════════
#  5. Druhá strana kontraktu — co doopravdy čte widget
# ═══════════════════════════════════════════════════════════════════════════

_WIDGET_BG = (
    Path(__file__).resolve().parents[2]
    / "garmin-widget" / "GlucoBiteWidget" / "source" / "GlucoBiteBackground.mc"
)


@pytest.mark.skipif(
    not _WIDGET_BG.exists(), reason="zdrojáky widgetu nejsou v tomhle checkoutu"
)
def test_the_widget_really_reads_the_key_we_send() -> None:
    """⭐ Kontrakt má dvě strany a **obě jsou v tomhle repu** — tak ať se
    nerozejdou mlčky.

    Kontrakt už jednou tvrdil opak toho, co obě strany dělaly
    (``resting_heart_rate``, oprava v2.0), a nikde to neproblesklo.
    """
    src = _WIDGET_BG.read_text(encoding="utf-8", errors="replace")
    assert 'hasKey("current")' in src, (
        "widget klíč `current` nečte — server by ho posílal do prázdna"
    )
    # ⛔ Widget na přiložené tělo NESMÍ mít vlastní rozbor; používá tutéž
    # `GlucoBiteCurrent.store()` jako u opravdového `/current`.
    #
    # ⚠️ Chráněná vlastnost je „přiložené tělo jde přes `store()` jako HTTP 200",
    # ⛔ NE přesný tvar volání. Doslovné `"GlucoBiteCurrent.store(200"` přestalo
    # sedět, jakmile `store()` dostalo první parametr `_gen` (generace requestu)
    # — kód byl v pořádku, jen se test tvářil jako zrcadlo podpisu funkce.
    assert re.search(r"GlucoBiteCurrent\.store\([^)]*\b200\b", src), (
        "přiložené `current` se neukládá přes `GlucoBiteCurrent.store(..., 200, ...)`"
    )
