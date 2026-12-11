"""Garmin widget v2 — párování, revokace device tokenů, dávkový ingest, displej.

CO SE TÍMHLE HLÍDÁ (a proč to vzniklo)
--------------------------------------
* **M146 — párovací kód.** Device token se vkládal do zdrojáku widgetu. Tester
  tím neprojde a rotace ``JWT_SECRET_KEY`` majiteli zabije hodinky.
* **B1 — device token bez revokace.** 365denní JWT bez ``jti`` a bez záznamu
  v DB nešel odvolat ani změnou hesla. Pro publikaci v obchodě blokátor.
* **B2 — ingest bez idempotence.** Opakovaná dávka dělala duplicity.
* **Kurzor.** Na ``cursor`` z odpovědi stojí celá logika hodinek — posouvají
  ho až podle toho, co server potvrdí.
* **Jednotka.** Hodinky glykémii NEPŘEPOČÍTÁVAJÍ. Tester s mg/dL nesmí na
  zápěstí uvidět mmol/L (a naopak).

DB: in-memory **SQLite** (aiosqlite), PostgreSQL se nevyžaduje.
⚠️ Dva testy si kvůli tomu podstrkují SQLite dialekt místo PostgreSQL —
   viz ``_sqlite_dialect`` níž, včetně odůvodnění, proč je to poctivý test.

Spuštění (z adresáře backend/):
    DATABASE_URL=... JWT_SECRET_KEY=... ADMIN_PASSWORD=... \
        pytest tests/test_garmin_widget_v2_2026_08.py -q --noconftest
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio

os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://x:x@localhost/x")
os.environ.setdefault("JWT_SECRET_KEY", "Qx7vLmPz3RtWnKdY8sJfHb2Ge5AcVu9M")
os.environ.setdefault("ADMIN_PASSWORD", "Zk9Wm3Qx7vLmPz3RtWnKdY8sJf")

from fastapi import HTTPException  # noqa: E402
from sqlalchemy import func, select, text  # noqa: E402
from sqlalchemy.dialects.sqlite import insert as sqlite_insert  # noqa: E402
from sqlalchemy.ext.asyncio import (  # noqa: E402
    async_sessionmaker,
    create_async_engine,
)

from middleware import rate_limit  # noqa: E402
from models.base import Base  # noqa: E402
from models.device_token import DeviceToken  # noqa: E402
from models.garmin_ciq_sample import GarminCiqSample  # noqa: E402
from models.garmin_pair_code import GarminPairCode  # noqa: E402
from models.garmin_realtime_reading import GarminRealtimeReading  # noqa: E402
from routers import garmin_ciq  # noqa: E402
from services import device_token_service as dts  # noqa: E402
from services import garmin_pair_service as gps  # noqa: E402

#: ⭐ Referenční „teď" pro celý modul — ZÁMĚRNĚ RELATIVNÍ ke skutečnému času.
#:
#: 🕰️ PROČ (a proč tu nesmí být pevné datum):
#: ``receive_batch`` si okno platnosti počítá proti ``datetime.now(timezone.utc)``
#: a odmítá vzorky starší než ``MAX_SAMPLE_AGE`` (48 h). S pevným ``NOW``
#: (bylo ``datetime(2026, 8, 26, 12, 0)``) tedy testy prošly jen do 28. 8. 2026
#: a od té chvíle padaly navždy na ``rejected={'stale_sample': …}``.
#: ⛔ Posunout to datum „na dnešek" NENÍ oprava — je to táž bomba s delší
#: roznětkou. Jediná odolná varianta je odvodit ``NOW`` od ``now()``.
#:
#: Proč zrovna −30 min: musí to být v minulosti (ingest povoluje jen
#: ``MAX_CLOCK_SKEW`` = 10 min dopředu), ale s takovou rezervou, aby se do okna
#: vešly i vzorky, které si testy razítkují ``NOW + 120 s``.
#: ``microsecond=0`` proto, že testy pracují s ``int(NOW.timestamp())``.
NOW = (datetime.now(timezone.utc) - timedelta(minutes=30)).replace(microsecond=0)


# ── override: tenhle modul nepotřebuje PostgreSQL ────────────────────────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu si vozí vlastní SQLite."""
    yield


@pytest_asyncio.fixture
async def db():
    """Čerstvá in-memory SQLite session jen s tabulkami, které testy potřebují.

    FK na ``users`` se nevynucuje (SQLite ho má ve výchozím stavu vypnutý),
    takže není potřeba tahat celé schéma.
    """
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    async with engine.begin() as conn:
        await conn.run_sync(
            Base.metadata.create_all,
            tables=[
                GarminPairCode.__table__,
                DeviceToken.__table__,
                GarminCiqSample.__table__,
                GarminRealtimeReading.__table__,
            ],
        )
        # `user_app_settings.settings` je PostgreSQL JSONB, který SQLite neumí
        # vyrobit z modelu → tabulka se zakládá ručně jako TEXT. Čtení přes
        # ORM funguje: JSONB dědí z JSON a deserializaci dělá dialekt.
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


@pytest.fixture
def _sqlite_dialect(monkeypatch):
    """Podstrč SQLite variantu ``INSERT ... ON CONFLICT``.

    Produkce jede PostgreSQL a kód používá ``postgresql.insert``. SQLite umí
    ``ON CONFLICT DO NOTHING/UPDATE ... RETURNING`` se stejnou sémantikou, jen
    to je jiný SQLAlchemy konstruktor — a ten se na cizím dialektu nezkompiluje.

    Podstrčením dialektu se testuje **skutečná cesta kódu proti skutečné
    databázi** (ne mock): vloží se řádky, zafunguje unikátní index, ``RETURNING``
    vrátí jen ty opravdu vložené. To, že produkce má PostgreSQL, mění jen
    generované SQL, ne chování, na kterém test stojí.
    """
    monkeypatch.setattr(garmin_ciq, "pg_insert", sqlite_insert)


# ═══════════════════════════════════════════════════════════════════════════
#  1. PÁROVACÍ KÓD — jedna hláška, jednorázovost, jen hash v DB
# ═══════════════════════════════════════════════════════════════════════════

def test_code_alphabet_has_no_confusable_characters() -> None:
    """Kód se opisuje z displeje telefonu do Garmin Connectu — ``0/O`` ani
    ``1/I/L`` v něm nesmí být (kontrakt v2, sekce 1)."""
    for bad in "0O1IL":
        assert bad not in gps.CODE_ALPHABET, f"matoucí znak {bad!r} v abecedě"
    # 31 znaků × 8 pozic ≈ 8,5·10¹¹ — kontrakt počítá s ~10¹².
    assert len(gps.CODE_ALPHABET) == 31
    assert gps.CODE_LENGTH == 8
    assert len(set(gps.CODE_ALPHABET)) == len(gps.CODE_ALPHABET)


def test_generated_codes_are_unpredictable() -> None:
    """Dva kódy za sebou musí být různé a jen z povolené abecedy."""
    codes = {gps.generate_code() for _ in range(50)}
    assert len(codes) > 45, "kódy se opakují — generátor není náhodný"
    for code in codes:
        assert len(code) == gps.CODE_LENGTH
        assert set(code) <= set(gps.CODE_ALPHABET)


@pytest.mark.parametrize("typed", ["k7m4-p2xq", "K7M4 P2XQ", " K7M4P2XQ ", "K7M4_P2XQ"])
def test_code_normalization_forgives_how_the_user_typed_it(typed) -> None:
    """Uživatel kód přepisuje ručně — malá písmena, mezera i oddělovač musí projít."""
    assert gps.normalize_code(typed) == "K7M4P2XQ"
    assert gps.hash_code(typed) == gps.hash_code("K7M4P2XQ")


async def test_plaintext_code_is_never_stored(db) -> None:
    """V DB smí být jen SHA-256 hash. Kód projde rukama i Garmin Connectem."""
    code, ttl = await gps.create_code(db, user_id=7)
    stored = await db.scalar(select(GarminPairCode.code_hash))
    assert stored != code
    assert stored == gps.hash_code(code)
    assert len(stored) == 64
    assert ttl == 600  # 10 minut dle kontraktu


async def test_code_is_single_use(db) -> None:
    """Jednorázovost: druhé uplatnění téhož kódu musí selhat."""
    code, _ = await gps.create_code(db, user_id=42)
    assert await gps.consume_code(db, code) == 42
    assert await gps.consume_code(db, code) is None


async def test_expired_code_is_rejected_and_removed(db) -> None:
    """Prošlý kód → odmítnut, a řádek zmizí (nejde „zkusit znovu")."""
    code, _ = await gps.create_code(db, user_id=5)
    row = await db.scalar(select(GarminPairCode))
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()

    assert await gps.consume_code(db, code) is None
    assert await db.scalar(select(func.count()).select_from(GarminPairCode)) == 0


@pytest.mark.parametrize("bogus", ["", "   ", "SHORT", "K7M4P2XQEXTRA", "????????"])
async def test_unknown_or_malformed_codes_are_rejected(db, bogus) -> None:
    """Podvržený nebo pokažený kód nesmí projít — a existuje přitom platný jiný."""
    await gps.create_code(db, user_id=1)
    assert await gps.consume_code(db, bogus) is None


async def test_issuing_a_new_code_invalidates_the_previous_one(db) -> None:
    """Na displeji dává smysl jen poslední kód; víc platných = větší plocha."""
    first, _ = await gps.create_code(db, user_id=9)
    second, _ = await gps.create_code(db, user_id=9)

    assert await gps.consume_code(db, first) is None
    assert await gps.consume_code(db, second) == 9


async def test_one_error_message_for_every_bad_code_reason(db) -> None:
    """⛔ NEEXISTUJE / POUŽITÝ / PROŠLÝ musí být venku NEROZLIŠITELNÉ.

    Kdyby se hlášky lišily, dalo by se hádáním zjišťovat, který kód existuje —
    a tím zúžit prostor pro hrubou sílu. Endpoint proto pro všechny tři případy
    vyhodí `400 invalid_code`.
    """
    from routers.garmin_ciq import PairRequest, pair_device

    # 1) neexistující
    never_issued = "AAAA-BBBB"
    # 2) už použitý
    used, _ = await gps.create_code(db, user_id=3)
    await gps.consume_code(db, used)
    # 3) prošlý
    expired, _ = await gps.create_code(db, user_id=3)
    row = await db.scalar(
        select(GarminPairCode).where(
            GarminPairCode.code_hash == gps.hash_code(expired)
        )
    )
    row.expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
    await db.commit()

    details = []
    for code in (never_issued, used, expired):
        with pytest.raises(HTTPException) as exc:
            await pair_device(
                PairRequest(code=code, device_id="venusq2-test"), db=db
            )
        details.append((exc.value.status_code, exc.value.detail))

    assert details == [(400, "invalid_code")] * 3, (
        "chybové odpovědi se liší → jde zjišťovat, který kód existuje"
    )


@pytest.mark.parametrize(
    "email,expected",
    [
        ("pacient-a@example.test", "p***@example.test"),
        ("p@example.org", "p***@example.org"),
        ("", "***"),
        (None, "***"),
        ("bez-zavinace", "***"),
        ("@nic", "***"),
    ],
)
def test_user_hint_never_leaks_the_whole_email(email, expected) -> None:
    """``user_hint`` chodí BEZ autentizace (drží ho jen znalost kódu) —
    lokální část e-mailu se z něj nesmí dát přečíst."""
    hint = gps.mask_email(email)
    assert hint == expected
    local = (email or "").split("@")[0]
    if len(local) > 1:
        assert local not in hint, "lokální část e-mailu se dá přečíst z hintu"


# ═══════════════════════════════════════════════════════════════════════════
#  2. RATE LIMIT NA /pair — bez něj je osmiznakový kód k ničemu
# ═══════════════════════════════════════════════════════════════════════════

class _FakeRequest:
    """Minimum, které ``middleware.rate_limit._client_ip`` potřebuje."""

    def __init__(self, ip: str = "203.0.113.7") -> None:
        self.headers = {"x-real-ip": ip}
        self.client = None


@pytest.fixture
def _limiter_on(monkeypatch):
    """Zapni limiter a vyprázdni kbelíky.

    ⚠️ Limiter se v ``ENVIRONMENT=test`` VYPÍNÁ (``_ENABLED``), aby nerozhazoval
    ostatní testy. Tenhle modul ho proto zapíná explicitně — jinak by test
    „limit funguje" byl zeleně nefunkční jak přes conftest, tak bez něj.
    """
    monkeypatch.setattr(rate_limit, "_ENABLED", True)
    monkeypatch.setattr(rate_limit, "_buckets", {})
    yield


def test_pair_endpoint_is_rate_limited(_limiter_on) -> None:
    """5 pokusů / 15 min na IP. Šestý dostane 429.

    Bez tohohle limitu se prostor 31⁸ dá projít hrubou silou; s ním by útok
    z jedné IP trval řádově statisíce let.
    """
    request = _FakeRequest()
    for attempt in range(5):
        rate_limit.garmin_pair_rate_limit(request)  # nesmí vyhodit

    with pytest.raises(HTTPException) as exc:
        rate_limit.garmin_pair_rate_limit(request)
    assert exc.value.status_code == 429


def test_rate_limit_is_per_ip_not_global(_limiter_on) -> None:
    """Vyčerpaný limit jednoho útočníka nesmí zablokovat párování ostatním."""
    attacker = _FakeRequest("198.51.100.9")
    for _ in range(5):
        rate_limit.garmin_pair_rate_limit(attacker)
    with pytest.raises(HTTPException):
        rate_limit.garmin_pair_rate_limit(attacker)

    rate_limit.garmin_pair_rate_limit(_FakeRequest("192.0.2.5"))  # projde


def test_pair_endpoint_declares_the_rate_limit_dependency() -> None:
    """Regrese: limit musí být ZADRÁTOVANÝ v endpointu, ne jen „doporučený".

    Bez téhle kontroly by šlo `dependencies=[...]` při refaktoru vypustit
    a nic by se nerozsvítilo — endpoint by dál fungoval, jen bez ochrany.
    """
    import inspect

    source = inspect.getsource(garmin_ciq)
    assert "garmin_pair_rate_limit" in source
    route = next(
        r for r in garmin_ciq.router.routes
        if getattr(r, "path", None) == "/garmin-ciq/pair"
    )
    names = [d.call.__name__ for d in route.dependant.dependencies if d.call]
    assert "garmin_pair_rate_limit" in names


# ═══════════════════════════════════════════════════════════════════════════
#  3. B1 — evidence device tokenů a jejich ODVOLÁNÍ
# ═══════════════════════════════════════════════════════════════════════════

async def test_revoked_token_is_rejected(db) -> None:
    """Hlavní důvod existence B1: odvolaný token musí přestat fungovat."""
    jti = dts.new_jti()
    await dts.register_issued_token(db, user_id=1, jti=jti, device_id="w1")
    await db.commit()

    payload = {"sub": "1", "device_type": "garmin_ciq", "jti": jti}
    await dts.assert_not_revoked(db, payload)  # zatím platný

    assert await dts.revoke(db, user_id=1, token_id=1) is True
    await db.commit()

    with pytest.raises(dts.DeviceTokenRevoked):
        await dts.assert_not_revoked(db, payload)


async def test_unknown_jti_is_rejected(db) -> None:
    """`jti` bez evidence = token, o kterém nic nevíme → 401.

    Fail-open platí JEN pro tokeny bez `jti`, ne pro neznámé `jti`.
    """
    with pytest.raises(dts.DeviceTokenRevoked):
        await dts.assert_not_revoked(
            db, {"device_type": "garmin_ciq", "jti": "nikdy-nevydany"}
        )


async def test_legacy_token_without_jti_still_works(db) -> None:
    """⛔ ZPĚTNÁ KOMPATIBILITA: majitelovy hodinky běží na tokenu vydaném před
    touhle změnou. Nasazení je nesmí odstřihnout."""
    await dts.assert_not_revoked(db, {"sub": "1", "device_type": "garmin_ciq"})


async def test_missing_table_fails_open(db) -> None:
    """Kód nasazený PŘED migrací 0075 nesmí zastavit ingest z hodinek."""

    class _BrokenDb:
        async def execute(self, *_a, **_kw):
            raise RuntimeError('relation "device_tokens" does not exist')

    await dts.assert_not_revoked(
        _BrokenDb(), {"device_type": "garmin_ciq", "jti": "cokoliv"}
    )


async def test_cannot_revoke_someone_elses_device(db) -> None:
    """Znalost cizího ``id`` nesmí stačit k odpojení cizích hodinek."""
    await dts.register_issued_token(db, user_id=1, jti=dts.new_jti())
    await db.commit()

    assert await dts.revoke(db, user_id=999, token_id=1) is False
    row = await db.scalar(select(DeviceToken))
    assert row.revoked_at is None


async def test_device_token_row_stores_no_secret(db) -> None:
    """V tabulce nesmí být token ani jeho hash — jen ``jti`` (není tajemství)."""
    jti = dts.new_jti()
    await dts.register_issued_token(
        db, user_id=1, jti=jti, device_id="venusq2-a1b2", device_model="venusq2"
    )
    await db.commit()

    columns = {c.name for c in DeviceToken.__table__.columns}
    assert not columns & {"token", "token_hash", "secret", "jwt"}
    row = await db.scalar(select(DeviceToken))
    assert row.jti == jti and row.revoked_at is None


async def test_revoke_all_for_user(db) -> None:
    """Hromadné odvolání (příprava na napojení na změnu hesla)."""
    for _ in range(3):
        await dts.register_issued_token(db, user_id=4, jti=dts.new_jti())
    await dts.register_issued_token(db, user_id=5, jti=dts.new_jti())
    await db.commit()

    assert await dts.revoke_all_for_user(db, 4) == 3
    await db.commit()

    others = await db.scalars(
        select(DeviceToken).where(DeviceToken.user_id == 5)
    )
    assert all(r.revoked_at is None for r in others)


def test_auth_service_checks_revocation_for_device_tokens() -> None:
    """Regrese: kontrola revokace musí být na ověřovací cestě, ne bokem."""
    import inspect

    from services.auth_service import AuthService

    source = inspect.getsource(AuthService.get_current_user_from_token)
    assert "assert_not_revoked" in source
    assert "DeviceTokenRevoked" in source


def test_issued_device_token_carries_a_jti() -> None:
    """Bez ``jti`` v tokenu není co odvolat — to byl přesně nález B1."""
    import inspect

    from routers import auth

    source = inspect.getsource(auth.create_device_token)
    assert '"jti": jti' in source
    assert "register_issued_token" in source


# ═══════════════════════════════════════════════════════════════════════════
#  4. DÁVKOVÝ INGEST — validace, idempotence, kurzor
# ═══════════════════════════════════════════════════════════════════════════

def _bounds():
    return {
        "oldest_allowed": NOW - garmin_ciq.MAX_SAMPLE_AGE,
        "newest_allowed": NOW + garmin_ciq.MAX_CLOCK_SKEW,
    }


def test_resting_heart_rate_is_accepted_but_never_mirrored() -> None:
    """⭐ Nález B2, druhá půlka (2026-08-27).

    Widget v2 posílá ``resting_heart_rate`` = Garminův sedmidenní průměr.
    Server ho do 27. 8. neměl v ``BATCH_METRICS``, takže ho každý cyklus tiše
    zahodil jako ``unknown_metric`` — a denní rollup mezitím dál plnil
    ``garmin_daily_data.resting_heart_rate`` hodnotou ``MIN(HR)``, která
    s hustšími daty klesala. Doktorka viděla trend, který neexistoval.

    ⛔ Do ``garmin_realtime_readings`` se zrcadlit NESMÍ — není to okamžikové
    měření a tabulka pro něj sloupec nemá.
    """
    assert "resting_heart_rate" in garmin_ciq.BATCH_METRICS
    assert "resting_heart_rate" not in garmin_ciq._MIRROR_COLUMNS


def test_accepted_metrics_match_the_contract() -> None:
    """Seznam metrik je smlouva s UŽ PŘELOŽENÝM kódem hodinek — nezužovat.

    Kdyby server odmítl metriku, kterou widget posílá, hodinky by na ni
    nedostaly kurzor a data by se u ní zasekla. (Přesně to se stalo
    ``resting_heart_rate`` mezi 26. a 27. 8. 2026.)
    """
    assert set(garmin_ciq.BATCH_METRICS) == {
        "heart_rate", "stress", "body_battery", "steps", "calories",
        "distance", "floors", "active_minutes", "respiration", "spo2",
        "resting_heart_rate",
    }
    # ⛔ Connect IQ tyhle tři nevystavuje — na ně je jediná cesta Oura.
    assert not set(garmin_ciq.BATCH_METRICS) & {"sleep", "skin_temp", "hrv"}


def test_server_accepts_every_metric_the_watch_can_send() -> None:
    """⭐ Kontrakt se čte z OBOU stran — ze zdrojáku hodinek, ne z dokumentace.

    Rozejití těch dvou seznamů je tichá porucha: hodinky metriku posílají,
    server ji zahodí jako ``unknown_metric``, nic nespadne a data prostě nejsou.
    Tenhle test je jediné místo, kde to praskne.
    """
    import os
    import re

    watch = os.path.join(
        os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
        "garmin-widget", "GlucoBiteWidget", "source", "GlucoBiteCursors.mc",
    )
    if not os.path.exists(watch):  # pragma: no cover — repo bez widgetu
        pytest.skip("zdrojáky widgetu nejsou v tomhle checkoutu")
    src = open(watch, encoding="utf-8").read()
    block = src[src.index("const METRICS = ["):]
    block = block[: block.index("]")]
    watch_metrics = set(re.findall(r'"([a-z_0-9]+)"', block))

    assert watch_metrics, "seznam metrik hodinek se nepodařilo přečíst"
    missing = watch_metrics - set(garmin_ciq.BATCH_METRICS)
    assert not missing, (
        f"hodinky posílají metriky, které server zahazuje: {sorted(missing)}"
    )


def test_mirrored_columns_exist_on_the_legacy_table() -> None:
    """Zrcadlit se dá jen do sloupce, který existuje — a jen do těch, které
    ``/latest`` skládá zpátky. Dva rozcházející se seznamy = metrika, která
    se zapisuje, ale nikde není vidět."""
    assert set(garmin_ciq._MIRROR_COLUMNS.values()) <= set(
        garmin_ciq.REALTIME_COLUMNS
    )
    columns = set(GarminRealtimeReading.__table__.c.keys())
    assert set(garmin_ciq.REALTIME_COLUMNS) <= columns


def test_batch_limits_match_the_contract() -> None:
    assert garmin_ciq.MAX_SAMPLES_PER_BATCH == 200
    assert garmin_ciq.MAX_SAMPLE_AGE == timedelta(hours=48)


def test_samples_older_than_48h_are_rejected_as_stale() -> None:
    """🕰️ Tenhle test stojí na STÁŘÍ vzorku ZÁMĚRNĚ — 49 h musí propadnout.

    Proto se ten „starý" čas odvozuje od ``NOW`` (= relativně k teď), ne od
    pevného data: chráněná vlastnost je „o hodinu za hranicí", ne „26. 8. 2026".
    """
    parsed, _dupes, rejected = garmin_ciq.parse_batch_metrics(
        {
            "heart_rate": [
                # ⭐ ZÁMĚRNĚ za hranicí 48 h → musí být odmítnut.
                [int((NOW - timedelta(hours=49)).timestamp()), 70],
                # ⭐ ZÁMĚRNĚ těsně uvnitř okna → musí projít.
                [int((NOW - timedelta(hours=47)).timestamp()), 71],
            ]
        },
        **_bounds(),
    )
    assert rejected == {"stale_sample": 1}
    assert len(parsed) == 1


def test_samples_from_the_future_are_rejected() -> None:
    """Hodinky se špatně nastaveným časem by jinak posunuly kurzor daleko
    dopředu a utnuly tím všechna další data.

    🕰️ ZÁMĚRNĚ budoucí čas — odvozený od ``NOW``, ne od pevného data.
    """
    _parsed, _dupes, rejected = garmin_ciq.parse_batch_metrics(
        {"heart_rate": [[int((NOW + timedelta(hours=2)).timestamp()), 70]]},
        **_bounds(),
    )
    assert rejected == {"future_sample": 1}


def test_unknown_metric_does_not_break_the_whole_batch() -> None:
    """Novější widget smí posílat metriky, o kterých tenhle server neví.

    Kdyby na tom celá dávka spadla, hodinky by ji poslaly znovu, zase by
    spadla — a data by se zasekla natrvalo.
    """
    parsed, _dupes, rejected = garmin_ciq.parse_batch_metrics(
        {
            "heart_rate": [[int(NOW.timestamp()), 70]],
            "teleportation": [[int(NOW.timestamp()), 1]],
        },
        **_bounds(),
    )
    assert parsed and rejected == {"unknown_metric": 1}


@pytest.mark.parametrize(
    "metric,value,ok",
    [
        ("heart_rate", 70, True), ("heart_rate", 400, False),
        ("spo2", 97, True), ("spo2", 5, False),
        ("stress", 40, True), ("stress", 900, False),
    ],
)
def test_implausible_values_are_dropped(metric, value, ok) -> None:
    parsed, _d, rejected = garmin_ciq.parse_batch_metrics(
        {metric: [[int(NOW.timestamp()), value]]}, **_bounds()
    )
    assert bool(parsed) is ok
    assert ("out_of_range" in rejected) is (not ok)


@pytest.mark.parametrize(
    "sample", [[1756200000], [1756200000, 70, 3], "nesmysl", ["x", "y"], None]
)
def test_malformed_samples_are_counted_not_fatal(sample) -> None:
    _parsed, _dupes, rejected = garmin_ciq.parse_batch_metrics(
        {"heart_rate": [sample]}, **_bounds()
    )
    assert rejected == {"malformed": 1}


def test_metric_that_is_not_a_list_is_survivable() -> None:
    """``{"heart_rate": 72}`` místo seznamu nesmí shodit dávku."""
    _p, _d, rejected = garmin_ciq.parse_batch_metrics(
        {"heart_rate": 72}, **_bounds()
    )
    assert rejected == {"malformed": 1}


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_one_bad_sample_never_kills_the_whole_batch(db) -> None:
    """⚠️ REGRESE, kterou tenhle test hlídá.

    Kdyby `BatchRequest.metrics` mělo přísný typ (``List[List[float]]``),
    Pydantic by celou dávku odmítl **422 dřív, než se spustí naše validace** —
    kvůli jedinému pokaženému vzorku. Hodinky by ji poslaly znovu, zase by
    spadla, a data té metriky by se zasekla NATRVALO.

    Test proto jde přes SKUTEČNOU validaci modelu (``BatchRequest(**payload)``),
    ne přes už roztříděná data.
    """
    base = int(NOW.timestamp())
    payload = {
        "device_id": "venusq2-a1b2",
        "metrics": {
            "heart_rate": [[base, 72], "rozbito", [base + 60, 73]],
            "stress": "tohle vůbec není seznam",
            "spo2": [[base, 97]],
        },
    }
    result = await garmin_ciq.receive_batch(
        garmin_ciq.BatchRequest(**payload), ctx=_Ctx(), db=db
    )
    assert result.accepted == 3, "dobré vzorky musí projít i s pokaženými v dávce"
    assert result.rejected == {"malformed": 2}
    assert result.cursor["heart_rate"] == base + 60


def test_duplicates_inside_one_batch_are_collapsed() -> None:
    """Tentýž vzorek dvakrát v jedné dávce se počítá jako duplicita, ne jako
    dva zápisy — jinak by ``accepted``/``duplicates`` přestaly sedět."""
    ts = int(NOW.timestamp())
    parsed, in_batch_dupes, _rejected = garmin_ciq.parse_batch_metrics(
        {"heart_rate": [[ts, 70], [ts, 71], [ts + 60, 72]]}, **_bounds()
    )
    assert len(parsed) == 2
    assert in_batch_dupes == 1


# ── idempotence + kurzor proti skutečné DB ──────────────────────────────────

class _Ctx:
    """Ověřené hodinky bez toho, aby test musel razit JWT."""

    def __init__(self, user_id: int = 1, device_id: str = "venusq2-a1b2"):
        self.user = type("U", (), {"id": user_id})()
        self.jti = None  # bez `jti` → `touch_last_seen` se přeskočí
        self.token_device_id = device_id


async def _post_batch(db, metrics, *, device_id="venusq2-a1b2"):
    return await garmin_ciq.receive_batch(
        garmin_ciq.BatchRequest(device_id=device_id, metrics=metrics),
        ctx=_Ctx(device_id=device_id),
        db=db,
    )


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_resending_the_same_batch_creates_no_duplicate_rows(db) -> None:
    """⭐ Jádro kontraktu: když se dávka ztratí cestou, hodinky ji pošlou znovu.

    Druhé odeslání musí vrátit 200, započítat se do ``duplicates`` a NIKDY
    nevytvořit druhý řádek.
    """
    base = int(NOW.timestamp())
    metrics = {
        "heart_rate": [[base, 72], [base + 60, 73], [base + 120, 71]],
        "stress": [[base, 25]],
    }

    first = await _post_batch(db, metrics)
    assert (first.accepted, first.duplicates) == (4, 0)

    second = await _post_batch(db, metrics)
    assert (second.accepted, second.duplicates) == (0, 4)

    total = await db.scalar(select(func.count()).select_from(GarminCiqSample))
    assert total == 4, "opakovaná dávka vytvořila duplicitní řádky"


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_cursor_reports_what_the_server_actually_has(db) -> None:
    """⭐ Na kurzoru stojí celá logika hodinek — posouvají ho až podle něj."""
    base = int(NOW.timestamp())
    result = await _post_batch(
        db,
        {
            "heart_rate": [[base, 72], [base + 120, 71], [base + 60, 73]],
            "stress": [[base, 25]],
            "body_battery": [[base, 68]],
        },
    )
    assert result.cursor == {
        "heart_rate": base + 120,   # NEJNOVĚJŠÍ, bez ohledu na pořadí v dávce
        "stress": base,
        "body_battery": base,
    }


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_cursor_does_not_move_backwards_on_an_older_batch(db) -> None:
    """Doslaná stará dávka nesmí kurzor stáhnout zpět — hodinky by pak
    poslaly znovu i to, co server dávno má."""
    base = int(NOW.timestamp())
    await _post_batch(db, {"heart_rate": [[base, 70]]})
    late = await _post_batch(db, {"heart_rate": [[base - 600, 68]]})
    assert late.accepted == 1
    assert late.cursor["heart_rate"] == base


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_cursor_omits_metrics_the_server_has_nothing_for(db) -> None:
    """⚠️ Vrátit u prázdné metriky nulu by hodinkám řeklo „jsi na začátku
    epochy" a ony by poslaly úplně všechno znovu. Chybějící klíč naopak
    znamená „nech si svůj kurzor".

    🕰️ ZÁMĚRNĚ starý vzorek (72 h) — odvozený od ``NOW``, ne od pevného data.
    """
    old = int((NOW - timedelta(hours=72)).timestamp())
    result = await _post_batch(db, {"heart_rate": [[old, 70]]})
    assert result.accepted == 0
    assert result.rejected == {"stale_sample": 1}
    assert "heart_rate" not in result.cursor


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_cursor_is_scoped_per_device(db) -> None:
    """Dvoje hodinky téhož uživatele si nesmí navzájem posouvat kurzor."""
    base = int(NOW.timestamp())
    await _post_batch(db, {"heart_rate": [[base, 70]]}, device_id="watch-A")
    result = await _post_batch(
        db, {"heart_rate": [[base - 3600, 65]]}, device_id="watch-B"
    )
    assert result.cursor["heart_rate"] == base - 3600, (
        "kurzor druhých hodinek se řídí cizími daty"
    )


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_batch_mirrors_legacy_metrics_to_realtime_readings(db) -> None:
    """Bez zrcadlení by přechod widgetu na /batch tiše odřízl denní rollup,
    dashboard i doktorský report (visí na ``garmin_realtime_readings``)."""
    base = int(NOW.timestamp())
    await _post_batch(
        db,
        {
            "heart_rate": [[base, 72]],
            "stress": [[base, 25]],
            "spo2": [[base, 97]],  # v legacy tabulce nemá sloupec
        },
    )
    row = await db.scalar(select(GarminRealtimeReading))
    assert row is not None
    assert row.heart_rate == 72 and row.stress == 25
    assert row.body_battery is None and row.steps is None


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_mirroring_is_idempotent_too(db) -> None:
    """Opakovaná dávka nesmí nafouknout ani legacy tabulku (AUD8-028)."""
    base = int(NOW.timestamp())
    for _ in range(3):
        await _post_batch(db, {"heart_rate": [[base, 72]]})
    count = await db.scalar(
        select(func.count()).select_from(GarminRealtimeReading)
    )
    assert count == 1


async def test_oversized_batch_is_refused(db) -> None:
    """Přijmout jen část by tiše ztratilo data: kurzor by se posunul přes
    vzorky, které server nemá."""
    base = int(NOW.timestamp())
    too_many = {
        "heart_rate": [[base + i * 60, 70] for i in range(201)]
    }
    with pytest.raises(HTTPException) as exc:
        await _post_batch(db, too_many)
    assert (exc.value.status_code, exc.value.detail) == (400, "batch_too_large")


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_empty_batch_is_harmless(db) -> None:
    """Hodinky bez nových dat se stejně ozvou — nesmí to skončit chybou."""
    result = await _post_batch(db, {})
    assert (result.accepted, result.duplicates, result.cursor) == (0, 0, {})


def test_batch_write_uses_do_nothing_on_the_contract_key() -> None:
    """Regrese: idempotence stojí na ``DO NOTHING`` nad PŘESNÝM klíčem
    z kontraktu. ``DO UPDATE`` by rozbil počítání duplicit."""
    import inspect

    source = inspect.getsource(garmin_ciq.receive_batch)
    assert "on_conflict_do_nothing" in source
    assert '"user_id", "device_id", "metric", "timestamp"' in source
    assert "db.add(" not in source, "slepý INSERT se nesmí vrátit"


def test_idempotency_key_is_unique_in_the_schema() -> None:
    """Kdyby unikátní index zmizel, ``ON CONFLICT`` by neměl o co se opřít."""
    idx = {i.name: i for i in GarminCiqSample.__table__.indexes}
    key = idx["ux_garmin_ciq_samples_key"]
    assert key.unique is True
    assert [c.name for c in key.columns] == [
        "user_id", "device_id", "metric", "timestamp"
    ]
    # device_id musí být NOT NULL — NULL se v unikátním indexu „nikdy nerovná",
    # takže by idempotence tiše zmizela.
    assert GarminCiqSample.__table__.c.device_id.nullable is False


def test_device_id_comes_from_the_token_when_available() -> None:
    """Identita zařízení se nesmí brát z těla requestu, když ji nese token."""
    ctx = _Ctx(device_id="z-tokenu")
    assert garmin_ciq._resolve_device_id(ctx, "podvrzene") == "z-tokenu"


# ═══════════════════════════════════════════════════════════════════════════
#  4b. ⭐ /latest — REGRESE WIDGETU v2: „na dashboardu zůstaly jen KROKY"
# ═══════════════════════════════════════════════════════════════════════════
#
# CO SE STALO (2026-08-27, hlášení z provozu)
# -------------------------------------------
# `/latest` vracelo `ORDER BY timestamp DESC LIMIT 1`, tedy jeden ŘÁDEK.
# Widget v1 posílal všechny metriky jedním pushem, takže ten řádek nesl
# všechny čtyři hodnoty. Widget v2 posílá vzorky PER METRIKU s vlastními časy,
# takže zrcadlený řádek nese právě JEDNU hodnotu — a nejnovější řádek je
# DETERMINISTICKY ten se `steps`, protože kroky/kalorie/dech razítkuje widget
# časem `now`, kdežto tep/stres/body battery mají čas měření ze `SensorHistory`,
# tedy vždy v minulosti.
#
# Karta na dashboardu proto ukazovala kroky a u zbytku „—", i když data v DB
# byla. Tyhle testy hlídají, aby se to nevrátilo.


class _LatestUser:
    def __init__(self, user_id: int = 1):
        self.id = user_id


#: ⚠️ ZÁMĚRNĚ skutečný čas, ne modulové ``NOW``. ``/latest`` počítá okno proti
#: ``datetime.now()``, takže s pevným datem by testy podle kalendáře jednou
#: procházely a jindy ne — a to je horší než žádný test.
def _ago(**delta) -> datetime:
    return datetime.now(timezone.utc) - timedelta(**delta)


def _rt(ts: datetime, **values):
    return GarminRealtimeReading(
        user_id=1, timestamp=ts, source="garmin_ciq", **values
    )


async def _latest(db, user_id: int = 1):
    return await garmin_ciq.get_latest_ciq(
        current_user=_LatestUser(user_id), db=db
    )


async def test_latest_assembles_every_metric_even_when_steps_are_newest(db):
    """⭐ JÁDRO REGRESE. Kroky mají nejnovější čas (widget je razítkuje `now`),
    tep/BB/stres jsou starší — všechny čtyři se musí vrátit."""
    db.add_all([
        _rt(_ago(minutes=9), heart_rate=72),
        _rt(_ago(minutes=7), body_battery=55),
        _rt(_ago(minutes=5), stress=25),
        _rt(_ago(minutes=1), steps=8123),   # nejnovější ŘÁDEK
    ])
    await db.commit()

    out = await _latest(db)
    assert out["steps"] == 8123
    assert out["heart_rate"] == 72
    assert out["body_battery"] == 55
    assert out["stress"] == 25


async def test_latest_reports_the_age_of_each_metric_separately(db):
    """Aditivní blok `metrics` nese ČAS KAŽDÉ metriky — ploché klíče mají jen
    jeden a nový klient nemá jak poznat, že je tep starší než kroky."""
    db.add_all([
        _rt(_ago(minutes=20), heart_rate=64),
        _rt(_ago(minutes=1), steps=8123),
    ])
    await db.commit()

    out = await _latest(db)
    assert set(out["metrics"]) == {"heart_rate", "steps"}
    assert out["metrics"]["heart_rate"]["value"] == 64
    assert out["metrics"]["heart_rate"]["timestamp"] < (
        out["metrics"]["steps"]["timestamp"]
    )


async def test_latest_never_presents_a_much_older_value_as_current(db):
    """⛔ Ploché klíče čte VYDANÁ appka a zobrazuje k nim JEDEN čas.

    Tep starý den vedle kroků starých minutu by se na kartě tvářil jako
    z téže chvíle. Do plochých klíčů se proto pouští jen okno kolem nejnovější
    hodnoty; pravdu si nový klient přečte v `metrics`.
    """
    db.add_all([
        _rt(_ago(hours=20), heart_rate=64),   # mimo okno plochých klíčů
        _rt(_ago(minutes=1), steps=8123),
    ])
    await db.commit()

    out = await _latest(db)
    assert out["steps"] == 8123
    assert out["heart_rate"] is None, "starý tep se nesmí tvářit jako aktuální"
    # ⭐ ale ztratit se taky nesmí — jen se musí přiznat, jak je starý.
    assert out["metrics"]["heart_rate"]["value"] == 64


async def test_latest_still_works_for_data_from_the_old_widget(db):
    """⛔ Historie se nesmí ztratit: widget v1 psal všechny metriky do JEDNOHO
    řádku a takový řádek musí projít úplně stejně."""
    db.add(_rt(_ago(minutes=2), heart_rate=70, body_battery=60,
               stress=30, steps=5000))
    await db.commit()

    out = await _latest(db)
    assert (out["heart_rate"], out["body_battery"], out["stress"],
            out["steps"]) == (70, 60, 30, 5000)


async def test_latest_falls_back_to_the_last_known_row_for_a_dormant_user(db):
    """Uživatel, který hodinky pár dní nenosil, nesmí přijít o kartu — ukáže
    se poslední známý stav s POCTIVĚ starým časem (jako před opravou)."""
    old = _ago(days=6)
    db.add(_rt(old, heart_rate=70, steps=4000))
    await db.commit()

    out = await _latest(db)
    assert out["heart_rate"] == 70 and out["steps"] == 4000
    assert out["timestamp"].startswith(old.strftime("%Y-%m-%d"))


async def test_latest_still_404s_when_there_is_nothing_at_all(db):
    with pytest.raises(HTTPException) as exc:
        await _latest(db)
    assert exc.value.status_code == 404


def test_latest_does_not_read_a_single_row_anymore() -> None:
    """Regrese na úrovni kódu: kdyby se `/latest` vrátilo k „nejnovější řádek",
    testy výš by prošly jen náhodou (podle toho, co přišlo poslední)."""
    import inspect

    src = inspect.getsource(garmin_ciq._latest_per_metric)
    assert "isnot(None)" in src, "metrika se musí hledat po sloupcích"
    assert "REALTIME_COLUMNS" in src
    # Okno je povinné — bez něj by dotaz u metriky, kterou uživatel nikdy
    # neměl, doskenoval celou jeho historii.
    assert "since" in src

    legacy = _Ctx()
    legacy.token_device_id = None
    assert garmin_ciq._resolve_device_id(legacy, "z-tela") == "z-tela"
    assert garmin_ciq._resolve_device_id(legacy, None) == "legacy"


# ═══════════════════════════════════════════════════════════════════════════
#  5. /current — jednotka, trend, čerstvost
# ═══════════════════════════════════════════════════════════════════════════

async def test_unit_defaults_to_mmol_when_nothing_is_stored(db) -> None:
    """FAIL-SAFE: chybějící nastavení nesmí shodit displej hodinek."""
    assert await garmin_ciq._resolve_glucose_unit(db, 1) == "mmol/L"


@pytest.mark.parametrize(
    "stored,expected",
    [
        ({"glucose_unit": "mg/dL"}, "mg/dL"),
        ({"glucose_unit": "mgdl"}, "mg/dL"),
        ({"glucose_unit": "MG/DL"}, "mg/dL"),
        ({"glucose_unit": "mmol/L"}, "mmol/L"),
        ({"glucose_unit": "nesmysl"}, "mmol/L"),
        ({"glucose_unit": None}, "mmol/L"),
        ({}, "mmol/L"),
    ],
)
async def test_unit_follows_the_user_profile(db, stored, expected) -> None:
    """⚠️ Hodinky jednotku NEPŘEPOČÍTÁVAJÍ — jen zobrazí, co přijde.

    Tester s mg/dL nesmí na zápěstí vidět mmol/L. Čte se z TÉHOŽ místa, které
    naplňuje telefon (``user_app_settings.settings['glucose_unit']``).
    """
    await db.execute(
        text(
            "INSERT INTO user_app_settings (user_id, settings)"
            " VALUES (1, :s)"
        ),
        {"s": json.dumps(stored)},
    )
    await db.commit()
    assert await garmin_ciq._resolve_glucose_unit(db, 1) == expected


def test_mgdl_conversion_uses_the_canonical_factor() -> None:
    """V DB je vždy mmol/L; mg/dL je čistě zobrazovací (×18)."""
    assert garmin_ciq._MGDL_PER_MMOL == 18.0
    assert round(6.4 * garmin_ciq._MGDL_PER_MMOL) == 115


#: ID zdroje z registru ``cgm_ingest_guard``. ⚠️ NENÍ to hodnota
#: ``glucose_readings.source`` — „libre3" je jedna ze source_values, kterou
#: registr mapuje právě na tohle ID.
LIBRE = "libre_linkup"
DEXCOM = "dexcom_share"


class _R:
    """Čtení ve tvaru, jaký arbitráž i klasifikace trendu očekávají."""

    def __init__(self, minutes_ago: float, value: float, source="libre3"):
        self.timestamp = NOW - timedelta(minutes=minutes_ago)
        self.value = value
        self.source = source


@pytest.mark.parametrize(
    # Tři čtení po 5 minutách = rozpětí 10 min, tedy rate = (poslední − první)/10.
    "values,expected",
    [
        ([6.0, 6.2, 6.4], "flat"),          # +0,04 mmol/L/min
        ([6.0, 6.5, 7.0], "rising"),        # +0,10
        ([6.0, 7.0, 8.5], "rising_fast"),   # +0,25
        ([8.0, 7.5, 7.0], "falling"),       # −0,10
        ([9.0, 8.0, 6.5], "falling_fast"),  # −0,25
        ([6.0, 6.0, 6.0], "flat"),          # 0,00 — rovina
        ([6.0, 6.3, 6.6], "flat"),          # +0,06 = PŘESNĚ na prahu → ještě flat
        ([6.0, 6.9, 7.7], "rising"),        # +0,17 = přesně na prahu → ještě rising
    ],
)
def test_trend_thresholds_match_the_phone(values, expected) -> None:
    """Šipka na zápěstí musí odpovídat šipce na telefonu (±0,17 / ±0,06).

    Prahy jsou včetně chování NA hranici: mobil používá ostré `>` / `<`,
    takže hodnota přesně na prahu spadá do mírnější kategorie.
    """
    readings = [_R(10 - i * 5, v) for i, v in enumerate(values)]
    assert garmin_ciq._trend_from_series(readings, LIBRE) == expected


def test_trend_is_unknown_without_enough_readings() -> None:
    """Dvě čtení na trend nestačí — radši „?" než vymyšlená šipka."""
    assert garmin_ciq._trend_from_series([_R(10, 6.0), _R(5, 6.5)], LIBRE) == (
        "unknown"
    )
    assert garmin_ciq._trend_from_series([], LIBRE) == "unknown"
    assert garmin_ciq._trend_from_series([_R(5, 6.0)], None) == "unknown"
    # Ruční zadání není senzor — arbitráž ho vynechává a trend z něj nevzniká.
    manual = [_R(20, 6.0, "manual"), _R(15, 7.0, "manual"), _R(10, 8.0, "manual")]
    assert garmin_ciq._trend_from_series(manual, LIBRE) == "unknown"


def test_trend_ignores_readings_from_the_other_sensor() -> None:
    """Míchat dva senzory dělá trend prakticky náhodným (viz hypo_prediction)."""
    readings = [
        _R(20, 6.0, "libre3"), _R(15, 6.1, "libre3"), _R(10, 6.2, "libre3"),
        _R(12, 12.0, "dexcom_g7"), _R(2, 3.0, "dexcom_g7"),
    ]
    assert garmin_ciq._trend_from_series(readings, LIBRE) == "flat"


def test_every_trend_value_has_an_arrow() -> None:
    """Kontrakt vypisuje šest hodnot; každá musí mít co zobrazit."""
    assert set(garmin_ciq._TREND_ARROWS) == {
        "rising_fast", "rising", "flat", "falling", "falling_fast", "unknown",
    }


def test_freshness_threshold_is_the_one_the_rest_of_the_app_uses() -> None:
    """⚠️ Jedno číslo, jeden význam. Hodinky nesmí označit za čerstvé to, co
    telefon označí za staré — zastaralá glykémie tvářící se jako čerstvá je
    nebezpečnější než žádná."""
    from services import cgm_source_priority as csp

    assert garmin_ciq.CURRENT_STALE_AFTER == csp.PREFERRED_STALE_AFTER
    assert garmin_ciq.CURRENT_STALE_AFTER == timedelta(minutes=15)


def test_current_uses_the_same_cgm_path_as_the_dashboard() -> None:
    """Regrese: hodinky nesmí mít vlastní výběr hodnoty ani vlastní IOB.

    Vlastní kopie výpočtu by dřív nebo později ukázala na zápěstí jiné číslo
    než telefon a kalkulačka.

    ⚠️ Od W33 (2026-08-28) se tělo neskládá v endpointu, ale ve sdílené
    ``build_current_payload`` — protože totéž tělo přikládá i ``/batch``.
    Hlídá se proto ta funkce; že ji endpoint opravdu používá, hlídají testy
    v ``test_garmin_batch_current_w33_2026_08.py``.
    """
    import inspect

    source = inspect.getsource(garmin_ciq.build_current_payload)
    assert "list_recent_for_arbitration" in source
    assert "cgm_source_priority.select_current" in source
    assert "parse_preference" in source
    assert "_compute_server_iob" in source


def test_current_returns_204_when_there_is_nothing_to_show() -> None:
    """⛔ Ne nula — ta se dá přečíst jako těžká hypoglykémie. Pomlčka."""
    import inspect

    source = inspect.getsource(garmin_ciq.get_current)
    assert "HTTP_204_NO_CONTENT" in source
    # ⚠️ „není co ukázat" signalizuje sdílená funkce jako `None`; překlad na
    # HTTP status je jediná věc, kterou endpoint dělá sám.
    assert "payload is None" in source


def test_watch_endpoints_never_trigger_alarms_or_doses() -> None:
    """⛔ Hodinky jsou displej, ne budík.

    Alarmy zůstávají na telefonu (spolehlivé doručení, dedup, per-source
    brána) a IOB je informativní. Tenhle test hlídá, že se do modulu
    nepřipletlo nic, co by alarmovalo nebo doporučovalo dávku.
    """
    import inspect

    source = inspect.getsource(garmin_ciq)
    for forbidden in (
        "worst_case_per_source",   # alarmová cesta
        "notification_service",
        "send_notification",
        "suggest_bolus",
        "calculate_bolus",
    ):
        assert forbidden not in source, f"do widgetu se dostalo {forbidden!r}"


# ═══════════════════════════════════════════════════════════════════════════
#  6. LEGACY — /data nesmí zmizet
# ═══════════════════════════════════════════════════════════════════════════

def test_legacy_data_endpoint_still_exists() -> None:
    """Widget v2 na ``/data`` padal zpátky, když ``/batch`` vrátí 404 — a hlavně
    na něm běží staré widgety, které se samy neaktualizují.

    ⚠️ 30. 9. 2026: widget **1.28.1** fallback na ``/data`` i starou cestu
    ``/pair`` SMAZAL (paměť pozadí, ``docs/tester1/zaznamy/W1281.md``). Serverové
    endpointy tenhle test hlídá DÁL — rozhodnutí o jejich odstranění je
    serverové (widgety < 1.28.1 je pořád umí volat), ⛔ ne důsledek widgetu."""
    paths = {getattr(r, "path", None) for r in garmin_ciq.router.routes}
    assert "/garmin-ciq/data" in paths
    for new in ("/garmin-ciq/pair-code", "/garmin-ciq/pair",
                "/garmin-ciq/batch", "/garmin-ciq/current"):
        assert new in paths


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_legacy_data_endpoint_is_still_idempotent(db) -> None:
    """AUD8-028 nesmí padnout při refaktoru na sdílený UPSERT."""
    ts = int(NOW.timestamp())
    user = type("U", (), {"id": 1})()
    payload = garmin_ciq.GarminCIQDataRequest(
        heart_rate=72, stress=25, timestamp=ts
    )
    for _ in range(3):
        await garmin_ciq.receive_ciq_data(payload, current_user=user, db=db)

    count = await db.scalar(
        select(func.count()).select_from(GarminRealtimeReading)
    )
    assert count == 1
    row = await db.scalar(select(GarminRealtimeReading))
    assert row.heart_rate == 72 and row.stress == 25


@pytest.mark.usefixtures("_sqlite_dialect")
async def test_partial_legacy_push_never_overwrites_with_null(db) -> None:
    """``COALESCE(EXCLUDED.x, current)``: pozdější, částečný push nesmí smazat
    už uloženou hodnotu."""
    ts = int(NOW.timestamp())
    user = type("U", (), {"id": 1})()
    await garmin_ciq.receive_ciq_data(
        garmin_ciq.GarminCIQDataRequest(heart_rate=72, steps=4210, timestamp=ts),
        current_user=user, db=db,
    )
    await garmin_ciq.receive_ciq_data(
        garmin_ciq.GarminCIQDataRequest(stress=25, timestamp=ts),
        current_user=user, db=db,
    )
    row = await db.scalar(select(GarminRealtimeReading))
    assert (row.heart_rate, row.steps, row.stress) == (72, 4210, 25)
