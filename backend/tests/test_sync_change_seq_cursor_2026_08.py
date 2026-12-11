"""Kurzor v2 change-feedu na POŘADÍ ZÁPISU (migrace 0070) — testy proti tiché ztrátě.

PROČ TENHLE SOUBOR VZNIKL (2026-08-05)
--------------------------------------
Feed se řadil podle ``updated_at``, což je v PostgreSQL ``transaction_timestamp()``
= razítko ZAČÁTKU transakce. Dlouhý push glykémií z mobilu tak commitl POZDĚJI
než krátký zápis serverového polleru, ale se STARŠÍM razítkem. Klient, který se
zeptal mezi těmi dvěma commity, posunul kurzor za poller — a řádky dlouhé
transakce **už nikdy nedostal**. Bez zvuku, bez chybové hlášky; projeví se to
až tím, že na novém telefonu (nebo v reportu pro lékařku) kus dat chybí.

Testy níž odpovídají na otázku „co by pacient viděl, kdyby test neexistoval?":
* ``test_dlouha_transakce_neztrati_ani_radek`` — přesně ten scénář, kvůli
  kterému celá změna vznikla. Tohle je hlavní test souboru.
* ``test_prechod_ze_stareho_kurzoru_*`` — update APK/serveru nesmí ani ztratit
  data, ani spustit plný re-sync celé historie každému uživateli.
* zbytek = kurzor jako datový formát (rozbitý kurzor → 400 → klient se
  restartuje od nuly, což je bezpečné, ale drahé — nesmí se dít omylem).

Pozn. k běhu: testy označené ``@pytest.mark.asyncio`` s vlastními spojeními
potřebují reálný PostgreSQL (CI). Čistě funkční část na konci souboru DB
nepotřebuje a běží i s ``--noconftest``.
"""
import base64
import json
import os
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from models.glucose_reading import GlucoseReading
from models.user import User
from repositories.change_feed_keyset import (
    MAX_BIGINT,
    ChangeWatermark,
    clamp_position_to_watermark,
)
from services.sync_service import SyncService
from utils.security import hash_password

_TEST_DB = os.getenv(
    "TEST_DATABASE_URL",
    "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test",
)


def _decode(cursor: str) -> dict:
    padding = "=" * (-len(cursor) % 4)
    return json.loads(base64.urlsafe_b64decode(cursor + padding))


def _glucose(user_id: int, *, updated: datetime) -> GlucoseReading:
    return GlucoseReading(
        user_id=user_id,
        value=6.1,
        timestamp=updated,
        source="mock",
        idempotency_key=str(uuid.uuid4()),
        updated_at=updated,
    )


# ── 1) JÁDRO: souběh dlouhé a krátké transakce ──────────────────────────────

@pytest_asyncio.fixture
async def committed_user(setup_schema):
    """Uživatel zapsaný SKUTEČNÝM commitem.

    Testy souběhu potřebují víc nezávislých spojení, takže se nedají udělat
    uvnitř savepointu sdílené fixtury ``db`` — data z ní by druhé spojení
    nevidělo. Úklid je proto ruční.
    """
    engine = create_async_engine(_TEST_DB, poolclass=NullPool)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        user = User(
            email=f"seq-{uuid.uuid4().hex[:8]}@glucobite.local",
            username=f"seq-{uuid.uuid4().hex[:8]}",
            hashed_password=hash_password("TestPassword123!"),
            is_active=True,
        )
        session.add(user)
        await session.commit()
        user_id = user.id
    try:
        yield user_id
    finally:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(
                delete(GlucoseReading).where(GlucoseReading.user_id == user_id)
            )
            await session.execute(delete(User).where(User.id == user_id))
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_dlouha_transakce_neztrati_ani_radek(committed_user):
    """Krátká transakce commitne PŘED dlouhou → feed nesmí dlouhou přeskočit.

    Přesná reprodukce původní chyby:
      1. dlouhá transakce (dávkový push z mobilu) zapíše řádek a JEŠTĚ NEcommitne,
      2. krátká transakce (serverový poller) zapíše svůj řádek a commitne,
      3. klient si mezitím sáhne pro změny,
      4. dlouhá transakce commitne — se starším ``updated_at``.

    Se starým (časovým) řazením klient ve 3. kroku dostal poller-řádek, posunul
    kurzor za jeho razítko a řádek z dlouhé transakce **už nikdy nedostal**:
    pacientovi tiše zmizel celý dávkový import glykémií.

    Nová logika ve 3. kroku radši nevydá NIC (poller-řádek zadrží za vodoznakem)
    a v dalším pullu doručí OBA — v pořadí zápisu.
    """
    engine = create_async_engine(_TEST_DB, poolclass=NullPool)
    user_id = committed_user
    older = datetime.now(timezone.utc) - timedelta(minutes=5)
    newer = datetime.now(timezone.utc)

    long_session = AsyncSession(engine, expire_on_commit=False)
    short_session = AsyncSession(engine, expire_on_commit=False)
    reader = AsyncSession(engine, expire_on_commit=False)
    try:
        # 1) dlouhá transakce zapíše (starší updated_at) a NEcommitne
        long_row = _glucose(user_id, updated=older)
        long_session.add(long_row)
        await long_session.flush()
        long_id = long_row.id

        # 2) krátká transakce zapíše (novější updated_at) a commitne
        short_row = _glucose(user_id, updated=newer)
        short_session.add(short_row)
        await short_session.commit()
        short_id = short_row.id

        # 3) klient si sáhne pro změny MEZI commity
        service = SyncService(reader)
        page = await service.pull_change_feed(user_id, cursor=None, limit=500)
        cursor = page["next_cursor"]
        served_now = [r.id for r in page["glucose_readings"]]
        assert short_id not in served_now, (
            "feed vydal řádek krátké transakce, i když ještě běží starší "
            "transakce → kurzor by se posunul a její řádky by se ztratily"
        )
        await reader.rollback()

        # 4) dlouhá transakce commitne (se STARŠÍM updated_at)
        await long_session.commit()

        # → další pull musí doručit OBA řádky, v pořadí zápisu
        page2 = await service.pull_change_feed(user_id, cursor=cursor, limit=500)
        got = [r.id for r in page2["glucose_readings"]]
        assert got == [long_id, short_id], (
            f"po commitu dlouhé transakce chybí řádky (dostal {got}, "
            f"čekal [{long_id}, {short_id}]) → tichá ztráta zdravotních dat"
        )
        await reader.rollback()

        # a potřetí už nic (jinak by klient data donekonečna duplikoval)
        page3 = await service.pull_change_feed(
            user_id, cursor=page2["next_cursor"], limit=500
        )
        assert [r.id for r in page3["glucose_readings"]] == []
    finally:
        await long_session.close()
        await short_session.close()
        await reader.close()
        await engine.dispose()


@pytest.mark.asyncio
async def test_editace_starsiho_radku_ho_vrati_na_konec_feedu(committed_user):
    """Editace řádku ho MUSÍ vrátit do feedu, i když je klinicky starý.

    Kdyby tenhle test neexistoval: oprava dávky/glykémie na jednom telefonu by
    se na druhý nikdy nedostala (a IOB by tam počítalo z původní hodnoty).
    Hlídá, že trigger stampuje i UPDATE, nejen INSERT.
    """
    engine = create_async_engine(_TEST_DB, poolclass=NullPool)
    user_id = committed_user
    try:
        async with AsyncSession(engine, expire_on_commit=False) as writer:
            row = _glucose(user_id, updated=datetime.now(timezone.utc))
            writer.add(row)
            await writer.commit()
            row_id = row.id

        async with AsyncSession(engine, expire_on_commit=False) as reader:
            service = SyncService(reader)
            page = await service.pull_change_feed(user_id, cursor=None, limit=500)
            assert row_id in [r.id for r in page["glucose_readings"]]
            cursor = page["next_cursor"]

        async with AsyncSession(engine, expire_on_commit=False) as writer:
            edited = await writer.get(GlucoseReading, row_id)
            edited.value = 9.9
            await writer.commit()

        async with AsyncSession(engine, expire_on_commit=False) as reader:
            service = SyncService(reader)
            page2 = await service.pull_change_feed(user_id, cursor=cursor, limit=500)
            assert [r.id for r in page2["glucose_readings"]] == [row_id], (
                "editovaný řádek se do feedu nevrátil → oprava se na druhé "
                "zařízení nikdy nepropíše"
            )
    finally:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(
                delete(GlucoseReading).where(GlucoseReading.user_id == user_id)
            )
            await session.commit()
        await engine.dispose()


# ── 2) PŘECHOD ZE STARÉHO (ČASOVÉHO) KURZORU ────────────────────────────────

@pytest.mark.asyncio
async def test_prechod_ze_stareho_kurzoru_neztrati_data(committed_user):
    """Kurzor vydaný STARÝM serverem musí server přijmout a nic nezahodit.

    Klient kurzor jen vrací zpátky (je pro něj neprůhledný), takže po nasazení
    dorazí časový kurzor od KAŽDÉHO zařízení. Kdyby ho server odmítl (400),
    klient by se restartoval od nuly a stáhl celou historii; kdyby ho přepočetl
    špatně, tiše by přeskočil kus dat.
    """
    engine = create_async_engine(_TEST_DB, poolclass=NullPool)
    user_id = committed_user
    base = datetime.now(timezone.utc) - timedelta(hours=1)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as writer:
            old_row = _glucose(user_id, updated=base)
            new_row = _glucose(user_id, updated=base + timedelta(minutes=30))
            writer.add(old_row)
            await writer.flush()
            writer.add(new_row)
            await writer.commit()
            old_id, new_id = old_row.id, new_row.id

        # Kurzor v TVARU, jaký vydával starý server: [ISO čas, id].
        legacy = SyncService._encode_change_cursor({
            "meal_events": (None, 0),
            "glucose_readings": (base, old_id),
            "insulin_doses": (None, 0),
            "blood_pressure": (None, 0),
            "hba1c_readings": (None, 0),
            "weight_readings": (None, 0),
            "rescue_events": (None, 0),
        })
        payload = _decode(legacy)
        assert isinstance(payload["glucose_readings"][0], str), "fixtura není časová"

        async with AsyncSession(engine, expire_on_commit=False) as reader:
            service = SyncService(reader)
            page = await service.pull_change_feed(user_id, cursor=legacy, limit=500)
            got = [r.id for r in page["glucose_readings"]]
            assert new_id in got, "novější řádek se po přechodu ztratil"

            # Kurzor je po přechodu SEKVENČNÍ → další zařízení už nepřepočítává.
            converted = _decode(page["next_cursor"])["glucose_readings"]
            assert isinstance(converted[0], int), (
                "server vrátil zase časový kurzor → hojivé okno by se posílalo "
                "při každém pullu znovu"
            )

        # A druhý pull s přepočteným kurzorem už nic nevrací (žádná smyčka).
        async with AsyncSession(engine, expire_on_commit=False) as reader:
            service = SyncService(reader)
            page2 = await service.pull_change_feed(
                user_id, cursor=page["next_cursor"], limit=500
            )
            assert [r.id for r in page2["glucose_readings"]] == []
    finally:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(
                delete(GlucoseReading).where(GlucoseReading.user_id == user_id)
            )
            await session.commit()
        await engine.dispose()


@pytest.mark.asyncio
async def test_prechod_nesmi_stahnout_celou_historii(committed_user):
    """Po přechodu se smí zopakovat nanejvýš HOJIVÉ OKNO, ne celá historie.

    Kdyby tenhle test neexistoval: každý uživatel by po nasazení stáhl roky
    CGM dat (desítky tisíc řádků, data + baterie) — a hlavně by se to nikde
    neprojevilo jako chyba, jen jako „appka po updatu dlouho syncuje".

    Překryv je ZÁMĚRNÝ a ohraničený 48 hodinami: právě v něm se dotáhnou
    řádky, které stará (časová) logika stihla přeskočit. Test hlídá, že
    zůstane ohraničený — historie mimo okno se znovu neposílá.
    """
    engine = create_async_engine(_TEST_DB, poolclass=NullPool)
    user_id = committed_user
    ancient = datetime.now(timezone.utc) - timedelta(days=30)
    recent = datetime.now(timezone.utc) - timedelta(minutes=5)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as writer:
            old_rows = [_glucose(user_id, updated=ancient + timedelta(minutes=i))
                        for i in range(5)]
            new_rows = [_glucose(user_id, updated=recent + timedelta(seconds=i))
                        for i in range(2)]
            for row in old_rows + new_rows:
                writer.add(row)
                await writer.flush()
            await writer.commit()
            ancient_ids = {r.id for r in old_rows}
            recent_ids = [r.id for r in new_rows]
            last_at = recent + timedelta(seconds=1)

        legacy = SyncService._encode_change_cursor({
            "meal_events": (None, 0),
            "glucose_readings": (last_at, recent_ids[-1]),
            "insulin_doses": (None, 0),
            "blood_pressure": (None, 0),
            "hba1c_readings": (None, 0),
            "weight_readings": (None, 0),
            "rescue_events": (None, 0),
        })

        async with AsyncSession(engine, expire_on_commit=False) as reader:
            service = SyncService(reader)
            page = await service.pull_change_feed(user_id, cursor=legacy, limit=500)
            got = {r.id for r in page["glucose_readings"]}
            assert not (got & ancient_ids), (
                "přechod poslal i 30 dní starou historii → plný re-sync všem "
                f"uživatelům (dostal {sorted(got)})"
            )
            assert got <= set(recent_ids), sorted(got)
    finally:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            await session.execute(
                delete(GlucoseReading).where(GlucoseReading.user_id == user_id)
            )
            await session.commit()
        await engine.dispose()


# ── 3) Čistě funkční část (BEZ DB — spustitelné i v sandboxu) ───────────────

def test_sekvencni_kurzor_prezije_round_trip():
    """Zakódovaná sekvenční pozice se dekóduje na TOTÉŽ (jinak se pozice ztratí)."""
    positions = {
        "meal_events": (912345, 5001),
        "glucose_readings": (912346, 5002),
        "insulin_doses": (None, 0),
        "blood_pressure": (912347, 5003),
        "hba1c_readings": (None, 0),
        "weight_readings": (None, 0),
        # Časová pozice vedle sekvenčních. Od migrace 0071 jedou sekvenčně
        # VŠECHNY streamy, ale kurzor musí obě formy pořád umět přenést —
        # klient echuje zpátky to, co dostal před nasazením.
        "rescue_events": (datetime(2026, 8, 1, 6, 7, tzinfo=timezone.utc), 1),
    }
    decoded = SyncService._decode_change_cursor(
        SyncService._encode_change_cursor(positions)
    )
    assert decoded == positions


def test_server_vydava_kurzor_verze_2():
    """Nový kurzor je v2 — ať je v datech vidět, na čem feed jede."""
    cursor = SyncService._encode_change_cursor(
        {"glucose_readings": (42, 7), "meal_events": (None, 0)}
    )
    assert _decode(cursor)["v"] == SyncService.CURSOR_VERSION == 2


def test_stary_v1_kurzor_projde():
    """Kurzor od PŘEDCHOZÍHO serveru musí projít — jinak plný re-sync všem.

    Klient kurzor jen echuje; po nasazení dorazí v1 tvar od každého zařízení.
    Odmítnutí = 400 = restart od nuly = stažení celé historie.
    """
    raw = json.dumps({
        "v": 1,
        "glucose_readings": ["2026-08-01T06:00:00+00:00", 5],
    })
    cursor = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    decoded = SyncService._decode_change_cursor(cursor)
    assert decoded["glucose_readings"] == (
        datetime(2026, 8, 1, 6, 0, tzinfo=timezone.utc), 5
    )
    assert decoded["insulin_doses"] == (None, 0)


@pytest.mark.parametrize("bad_head", [True, False, None, {}, [1]])
def test_nesmyslna_pozice_v_kurzoru_je_odmitnuta(bad_head):
    """Nečíselná/logická pozice → ValueError (router 400), NIKDY tichý posun.

    ``True`` je v Pythonu podtyp ``int``: bez explicitní kontroly by se z něj
    stala pozice 1 a klient by tiše přeskočil historii až k ní.
    """
    raw = json.dumps({"v": 2, "glucose_readings": [bad_head, 5]})
    cursor = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    with pytest.raises(ValueError):
        SyncService._decode_change_cursor(cursor)


def test_neznama_verze_kurzoru_je_odmitnuta():
    """Kurzor z budoucí verze serveru → 400 → klient se restartuje (bezpečně)."""
    raw = json.dumps({"v": 3, "glucose_readings": [1, 2]})
    cursor = base64.urlsafe_b64encode(raw.encode()).decode().rstrip("=")
    with pytest.raises(ValueError):
        SyncService._decode_change_cursor(cursor)


def test_orez_na_vodoznak_nepusti_kurzor_pred_bezici_transakci():
    """Pozice nad vodoznakem se ořízne — jinak ji podběhne běžící transakce.

    Kdyby tenhle test neexistoval: jednorázový přepočet starého kurzoru by mohl
    kurzor posadit nad rozepsanou transakci a její řádky by se po commitu
    ocitly „za kurzorem" — tedy přesně ta tichá ztráta, kterou opravujeme.
    """
    watermark = ChangeWatermark(xmin=1000, own_txid=None)
    assert clamp_position_to_watermark((999, 5), watermark) == (999, 5)
    assert clamp_position_to_watermark((1000, 5), watermark) == (999, MAX_BIGINT)
    assert clamp_position_to_watermark((5000, 5), watermark) == (999, MAX_BIGINT)
    # Bez vodoznaku (fail-open) se pozice nemění.
    assert clamp_position_to_watermark((5000, 5), None) == (5000, 5)
    assert clamp_position_to_watermark(
        (5000, 5), ChangeWatermark(None, None)
    ) == (5000, 5)


def test_orez_pusti_vlastni_transakci():
    """Co zapsala moje vlastní transakce, smím i odkurzorovat (týká se testů)."""
    watermark = ChangeWatermark(xmin=1000, own_txid=1500)
    assert clamp_position_to_watermark((1500, 9), watermark) == (1500, 9)


def test_watermark_sql_je_na_jednom_miste():
    """Vodoznak se čte přes ``pg_snapshot_xmin`` — ne přes čas, ne přes id.

    Pojistka proti tomu, aby někdo bránu „zjednodušil" na časové okno; tím by
    se tiše vrátila původní chyba.
    """
    from repositories import change_feed_keyset

    sql = str(change_feed_keyset._WATERMARK_SQL)
    assert "pg_snapshot_xmin(pg_current_snapshot())" in sql
    assert "pg_current_xact_id_if_assigned()" in sql
