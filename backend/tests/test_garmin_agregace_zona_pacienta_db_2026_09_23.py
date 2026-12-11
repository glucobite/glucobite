"""🗣️ „Zóna pacienta na VŠE" (22. 9. 2026) — denní agregace Garminu NAD REÁLNÝM PostgreSQL.

Sesterský soubor k ``test_garmin_agregace_zona_pacienta_2026_09_23.py`` (ten
hlídá SQL a parametry bez DB). Tady se hlídá, co se dá ověřit JEN v databázi:
že `timezone(CAST(:tz AS text), ts)` s parametrem opravdu rozřízne den
podle zóny PACIENTA, že bez zóny je výsledek bit-identický s původní Prahou,
že přes DST přechod se den láme správně a že sesterský cleanup maže podle
TÉHOŽ dne jako agregace.

Ke každému testu je napsáno, CO by se rozbilo, kdyby zmizel.

Spuštění (sandbox):  bash scripts/dev-sandbox-postgres.sh tests/test_garmin_agregace_zona_pacienta_db_2026_09_23.py
"""
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select, text

import cleanup_tasks
from models.garmin_ciq_sample import GarminCiqSample
from models.garmin_daily_data import GarminDailyData
from models.garmin_realtime_reading import GarminRealtimeReading
from models.user_profile import UserProfile
from services.garmin_service import GarminService

pytestmark = pytest.mark.db

NEW_YORK = "America/New_York"
PRAGUE = "Europe/Prague"


def _svc(db) -> GarminService:
    return GarminService(db, Fernet.generate_key().decode())


async def _profile(db, uid: int, tz):
    db.add(UserProfile(user_id=uid, timezone=tz))
    await db.flush()


async def _reading(db, uid: int, ts: datetime, steps: int):
    db.add(GarminRealtimeReading(user_id=uid, timestamp=ts, steps=steps))


async def _daily_rows(db, uid: int) -> dict[date, int | None]:
    rows = (await db.execute(
        select(GarminDailyData.date, GarminDailyData.steps)
        .where(GarminDailyData.user_id == uid)
    )).all()
    return {d: s for d, s in rows}


#: Okamžik, který v New Yorku a v Praze padne do RŮZNÝCH kalendářních dnů
#: nezávisle na DST: 02:00 UTC = 21/22:00 předchozího dne v NY, 03/04:00
#: téhož dne v Praze. Kotva na now() (viz „zamrzlé dnes“, 21. 9. 2026).
_BASE = (datetime.now(timezone.utc) - timedelta(days=7)).replace(
    hour=2, minute=0, second=0, microsecond=0
)


async def test_pacient_v_new_yorku_ma_den_rozriznuty_podle_new_yorku(db, test_user):
    """Kdyby zmizel: večerní kroky newyorského pacienta (jeho 21:00 = 02:00 UTC
    = 04:00 Praha) by spadly do pražského ZÍTŘKA. Čítač kroků je kumulativní
    (MAX), takže by se navíc zdálo, že „zítra" začal den na 8000 krocích."""
    uid = test_user.id
    await _profile(db, uid, NEW_YORK)
    await _reading(db, uid, _BASE, steps=8000)          # NY: včera 21/22:00
    await _reading(db, uid, _BASE + timedelta(hours=12), steps=300)  # NY: dnes ráno
    await db.flush()

    out = await _svc(db).aggregate_realtime_to_daily(uid, days=30)

    assert out["tz"] == NEW_YORK and out["tz_source"] == "patient"
    ny_day_of_base = _BASE.astimezone(ZoneInfo(NEW_YORK)).date()
    prague_day_of_base = _BASE.astimezone(ZoneInfo(PRAGUE)).date()
    assert ny_day_of_base != prague_day_of_base, "kotva testu neleží na hranici dne"
    rows = await _daily_rows(db, uid)
    assert rows[ny_day_of_base] == 8000
    assert rows[ny_day_of_base + timedelta(days=1)] == 300


async def test_bez_zony_je_vysledek_bit_identicky_s_prahou(db, test_user):
    """Kdyby zmizel: dnešní pražský uživatel (NULL v profilu) by mohl dostat
    jiný rozřez dne než před 23. 9. — a to je přesně to, co se NESMÍ stát."""
    uid = test_user.id
    await _profile(db, uid, None)
    await _reading(db, uid, _BASE, steps=8000)
    await db.flush()

    out = await _svc(db).aggregate_realtime_to_daily(uid, days=30)

    assert out["tz"] == PRAGUE and out["tz_source"] == "fallback_prague"
    # Referenční hodnota = původní literál (jak SQL vypadalo do 22. 9. 2026).
    ref = (await db.execute(text(
        "SELECT (timezone('Europe/Prague', CAST(:ts AS timestamptz)))::date"
    ), {"ts": _BASE})).scalar_one()
    rows = await _daily_rows(db, uid)
    assert rows == {ref: 8000}


async def test_dst_prechod_se_lame_podle_lokalni_pulnoci(db, test_user):
    """Kdyby zmizel: den by se mohl lámat pevným offsetem — v zimě by pražská
    „půlnoc" byla ve 23:00 UTC, v létě ve 22:00 UTC, a pevný offset trefí jen
    jednu z nich. Dva vzorky vždy 30 min PO lokální půlnoci, jeden v zimě
    a jeden v létě, musí oba padnout do NOVÉHO dne."""
    uid = test_user.id
    await _profile(db, uid, PRAGUE)
    tz = ZoneInfo(PRAGUE)
    zima = datetime(2026, 1, 15, 0, 30, tzinfo=tz).astimezone(timezone.utc)   # 23:30 UTC 14. 1.
    leto = datetime(2026, 7, 15, 0, 30, tzinfo=tz).astimezone(timezone.utc)   # 22:30 UTC 14. 7.
    assert zima.date() == date(2026, 1, 14) and leto.date() == date(2026, 7, 14)
    await _reading(db, uid, zima, steps=10)
    await _reading(db, uid, leto, steps=20)
    await db.flush()

    await _svc(db).aggregate_realtime_to_daily(uid, full=True)

    rows = await _daily_rows(db, uid)
    assert rows[date(2026, 1, 15)] == 10, "zimní vzorek po půlnoci patří do 15. 1."
    assert rows[date(2026, 7, 15)] == 20, "letní vzorek po půlnoci patří do 15. 7."
    assert date(2026, 1, 14) not in rows and date(2026, 7, 14) not in rows


async def test_ciq_samples_se_lamou_touz_zonou_jako_zrcadlene_metriky(db, test_user):
    """Kdyby zmizel: FULL OUTER JOIN spojuje obě strany přes `c.d = r.d` —
    kdyby jedna strana lámala den v NY a druhá v Praze, respirace by se
    přilepila k jinému dni než kroky."""
    uid = test_user.id
    await _profile(db, uid, NEW_YORK)
    await _reading(db, uid, _BASE, steps=8000)
    db.add(GarminCiqSample(user_id=uid, device_id="devA", metric="respiration",
                           timestamp=_BASE, value=14.0))
    await db.flush()

    await _svc(db).aggregate_realtime_to_daily(uid, days=30)

    ny_day = _BASE.astimezone(ZoneInfo(NEW_YORK)).date()
    row = (await db.execute(
        GarminDailyData.__table__.select().where(
            GarminDailyData.user_id == uid, GarminDailyData.date == ny_day)
    )).mappings().one()
    assert row["steps"] == 8000
    assert row["avg_respiration_rate"] == pytest.approx(14.0)


async def test_cleanup_maze_jen_dny_ktere_rollup_v_zone_pacienta_uz_ma(db, test_user, monkeypatch):
    """⚠️ SVÁZANÁ DVOJICE. Kdyby zmizel: cleanup by v Praze viděl vzorek
    v jiném dni než agregace v NY → buď by smazal, co rollup nespočítal,
    nebo by nikdy nesmazal nic."""
    uid = test_user.id
    await _profile(db, uid, NEW_YORK)
    await _reading(db, uid, _BASE, steps=8000)
    await db.flush()
    await _svc(db).aggregate_realtime_to_daily(uid, days=30)  # rollup v NY dni

    class _Ctx:
        async def __aenter__(self):
            return db

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: _Ctx())

    smazano = await cleanup_tasks.cleanup_garmin_realtime_readings(days=1)

    assert smazano == 1, "rollup pro NY den existuje → syrový vzorek se smí smazat"
    zbyva = (await db.execute(
        select(GarminRealtimeReading).where(GarminRealtimeReading.user_id == uid)
    )).scalars().all()
    assert zbyva == []


async def test_cleanup_nesmaze_kdyz_rollup_existuje_jen_pro_jiny_den(db, test_user, monkeypatch):
    """Kdyby zmizel: cleanup by mazal podle Prahy, i když rollup je v NY
    (nebo naopak) — data pryč, rollup prázdný, nikde chyba."""
    uid = test_user.id
    await _profile(db, uid, NEW_YORK)
    await _reading(db, uid, _BASE, steps=8000)
    # rollup existuje POUZE pro pražský den vzorku (= jiný než NY den)
    prague_day = _BASE.astimezone(ZoneInfo(PRAGUE)).date()
    db.add(GarminDailyData(user_id=uid, date=prague_day, steps=1, source="test"))
    await db.flush()

    class _Ctx:
        async def __aenter__(self):
            return db

        async def __aexit__(self, *exc):
            return False

    monkeypatch.setattr(cleanup_tasks, "AsyncSessionLocal", lambda: _Ctx())

    smazano = await cleanup_tasks.cleanup_garmin_realtime_readings(days=1)

    assert smazano == 0, "NY den rollup nemá → syrový vzorek zůstává"
