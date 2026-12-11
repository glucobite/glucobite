"""Denní rollup nových metrik + priorita zdrojů NAD REÁLNÝM PostgreSQL.

⚠️ Tenhle soubor potřebuje testovou databázi (agregace je v SQL — FILTER,
FULL OUTER JOIN a `timezone('Europe/Prague', …)` se nedají otestovat
staticky). Statické pojistky jsou v
``test_garmin_daily_metrics_0078_2026_08.py``.

Co se hlídá:
  1. ⭐ Každá metrika dostane SVOU agregaci (čítač → MAX, respirace →
     AVG + MIN, SpO₂ → AVG + MIN + POČET).
  2. ⭐ Den, ve kterém přišla JEN respirace/SpO₂ (tj. nic zrcadleného),
     se nesmí ztratit — FULL OUTER JOIN.
  3. ⚠️ **Historická data nezmizí.** Reagregace nesmí přepsat spánek ani
     starý `resting_heart_rate` (dny do 27. 8. 2026 v něm mají hodnotu
     `MIN(HR)` — je to jiná veličina, ale je to historie a maže se ručně,
     ne mimochodem).
  4. ⛔ **Žádné dvojí započtení kroků**, když je hlásí Garmin i telefon.
  5. Nové metriky se objeví u konzumentů (endpoint dashboardu).
"""
from datetime import date, datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from models.garmin_ciq_sample import GarminCiqSample
from models.garmin_daily_data import GarminDailyData
from models.garmin_realtime_reading import GarminRealtimeReading
from models.health_connect_daily import HealthConnectDaily
from services import wearable_source_priority as wp
from services.garmin_service import GarminService

pytestmark = pytest.mark.db

#: 10:00 UTC = 12:00 v Praze → pražské datum je stejné jako UTC datum,
#: takže test neměří letní/zimní čas, ale agregaci.
#:
#: 🪤 2026-09-21 („zamrzlé dnes“): bývalo `date(2026, 8, 20)` natvrdo, jenže
#: `aggregate_realtime_to_daily(days=30)` počítá okno od SKUTEČNÉHO teď
#: (`services/garmin_service.py` — `cutoff = now - days`). Od 19. 9. 2026 den
#: vypadl z okna a tři testy tu spadly ⛔ beze změny kódu. ⇒ Kotva na now():
#: den před týdnem je v 30denním okně vždy, a datum samo tu nic neznamená.
_DAY = (datetime.now(timezone.utc) - timedelta(days=7)).date()


def _ts(day: date, hour: int) -> datetime:
    return datetime(day.year, day.month, day.day, hour, 0, tzinfo=timezone.utc)


def _svc(db) -> GarminService:
    return GarminService(db, Fernet.generate_key().decode())


async def _sample(db, user_id: int, metric: str, day: date, hour: int,
                  value: float) -> None:
    db.add(GarminCiqSample(user_id=user_id, device_id="devA", metric=metric,
                           timestamp=_ts(day, hour), value=value))


async def test_each_metric_gets_its_own_aggregation(db, test_user):
    """⭐ Průměr NEDÁVÁ SMYSL U VŠEHO — tenhle test je pojistka proti tomu,
    aby se všechno neagregovalo stejně (přesně tak vznikl nález B2)."""
    uid = test_user.id
    # kumulativní čítače: hodnota v průběhu dne roste
    for hour, cal, floors in ((8, 500, 2), (14, 1400, 7), (21, 2300, 11)):
        await _sample(db, uid, "calories", _DAY, hour, cal)
        await _sample(db, uid, "floors", _DAY, hour, floors)
    # respirace: okamžikové hodnoty
    for hour, brpm in ((3, 12.0), (12, 18.0), (20, 15.0)):
        await _sample(db, uid, "respiration", _DAY, hour, brpm)
    # SpO2: měří se jen občas (v noci)
    for hour, spo2 in ((2, 96.0), (3, 92.0), (4, 94.0)):
        await _sample(db, uid, "spo2", _DAY, hour, spo2)
    await db.flush()

    await _svc(db).aggregate_realtime_to_daily(uid, days=30)

    row = (await db.execute(
        GarminDailyData.__table__.select().where(
            GarminDailyData.user_id == uid, GarminDailyData.date == _DAY)
    )).mappings().one()

    # ⛔ MAX, ne průměr — jinak by report tvrdil ~1400 kcal místo 2300.
    assert row["calories"] == 2300
    assert row["floors_climbed"] == 11
    # respirace: průměr (15,0) a minimum (12,0) — ⛔ nikdy maximum
    assert row["avg_respiration_rate"] == pytest.approx(15.0, abs=0.05)
    assert row["min_respiration_rate"] == pytest.approx(12.0)
    # SpO2: průměr, nejnižší A POČET MĚŘENÍ
    assert row["avg_spo2"] == pytest.approx(94.0, abs=0.05)
    assert row["min_spo2"] == pytest.approx(92.0)
    assert row["spo2_measurements"] == 3, "bez počtu měření je průměr nečitelný"


async def test_day_with_only_ciq_exclusive_metrics_is_not_lost(db, test_user):
    """⭐ Respirace a SpO₂ se do `garmin_realtime_readings` NEZRCADLÍ (ta pro
    ně sloupec nemá). Den, ve kterém přišly jen ony, by při LEFT JOINu
    z výsledku vypadl — data v DB, v reportu díra, nikde chyba."""
    uid = test_user.id
    await _sample(db, uid, "respiration", _DAY, 4, 13.0)
    await _sample(db, uid, "spo2", _DAY, 4, 95.0)
    await db.flush()

    await _svc(db).aggregate_realtime_to_daily(uid, days=30)

    row = (await db.execute(
        GarminDailyData.__table__.select().where(
            GarminDailyData.user_id == uid, GarminDailyData.date == _DAY)
    )).mappings().one_or_none()
    assert row is not None, "den bez zrcadlených metrik se ztratil"
    assert row["min_respiration_rate"] == pytest.approx(13.0)
    assert row["steps"] is None  # nic nepředstíráme


async def test_reaggregation_never_erases_history(db, test_user):
    """⚠️ HISTORICKÁ DATA NEZMIZÍ.

    Starý řádek nese spánek (z Oury/HC — CIQ ho neumí) a `resting_heart_rate`
    z doby, kdy se počítal jako `MIN(HR)`. Ani jedno se nesmí ztratit,
    když se den přepočítá.
    """
    uid = test_user.id
    db.add(GarminDailyData(
        user_id=uid, date=_DAY, sleep_duration_seconds=25200, sleep_score=81,
        deep_sleep_seconds=5400, resting_heart_rate=48, steps=9000,
        source="flutter_direct",
    ))
    await _sample(db, uid, "calories", _DAY, 20, 2100)
    await db.flush()

    await _svc(db).aggregate_realtime_to_daily(uid, days=30)

    row = (await db.execute(
        GarminDailyData.__table__.select().where(
            GarminDailyData.user_id == uid, GarminDailyData.date == _DAY)
    )).mappings().one()
    assert row["sleep_duration_seconds"] == 25200, "spánek se ztratil"
    assert row["sleep_score"] == 81
    assert row["deep_sleep_seconds"] == 5400
    assert row["resting_heart_rate"] == 48, "historický klidový tep se přepsal"
    assert row["steps"] == 9000, "kroky se přepsaly na NULL"
    assert row["calories"] == 2100, "nová metrika nedorazila"


async def test_incremental_run_reaggregates_a_ciq_only_batch(db, test_user):
    """⚠️ Dávka, ve které přišla POUZE respirace, musí posunout watermark
    a přepočítat svůj den. Kdyby se watermark opíral jen o zrcadlenou
    tabulku, tenhle den by se nikdy nepřepočítal."""
    uid = test_user.id
    # 1) první běh nad zrcadlenými daty → watermark se založí
    db.add(GarminRealtimeReading(user_id=uid, timestamp=_ts(_DAY, 9),
                                 steps=4000, source="garmin_ciq"))
    await db.flush()
    await _svc(db).aggregate_realtime_to_daily(uid)

    # 2) přijde dávka JEN s respirací
    await _sample(db, uid, "respiration", _DAY, 12, 16.0)
    await db.flush()
    result = await _svc(db).aggregate_realtime_to_daily(uid)
    assert result["days_written"] >= 1, "den se nepřepočítal"

    row = (await db.execute(
        GarminDailyData.__table__.select().where(
            GarminDailyData.user_id == uid, GarminDailyData.date == _DAY)
    )).mappings().one()
    assert row["avg_respiration_rate"] == pytest.approx(16.0, abs=0.05)
    assert row["steps"] == 4000


# ═══════════════════════════════════════════════════════════════════════════
#  ⭐⛔ DVOJÍ ZAPOČTENÍ KROKŮ NAD REÁLNOU DB
# ═══════════════════════════════════════════════════════════════════════════
async def test_steps_from_two_sources_are_never_summed(db, test_user):
    uid = test_user.id
    db.add(GarminDailyData(user_id=uid, date=_DAY, steps=8000,
                           source="ciq_aggregate"))
    db.add(HealthConnectDaily(user_id=uid, date=_DAY, steps=7600,
                              source="health_connect"))
    await db.flush()

    resolved = await wp.resolve_daily(db, uid, "steps", _DAY, _DAY)
    assert resolved[_DAY].value == 8000
    assert resolved[_DAY].source == "garmin"
    assert resolved[_DAY].value != 15600, "kroky se sečetly"


async def test_health_connect_fills_only_days_garmin_lacks(db, test_user):
    uid = test_user.id
    other = _DAY + timedelta(days=1)
    db.add(GarminDailyData(user_id=uid, date=_DAY, steps=8000,
                           source="ciq_aggregate"))
    db.add(HealthConnectDaily(user_id=uid, date=_DAY, steps=7600,
                              source="health_connect"))
    db.add(HealthConnectDaily(user_id=uid, date=other, steps=5100,
                              source="health_connect"))
    await db.flush()

    resolved = await wp.resolve_daily(db, uid, "steps", _DAY, other)
    assert resolved[_DAY].source == "garmin"
    assert resolved[other].source == "health_connect"
    assert wp.source_breakdown(resolved) == {"garmin": 1, "health_connect": 1}


# ═══════════════════════════════════════════════════════════════════════════
#  KONZUMENTI
# ═══════════════════════════════════════════════════════════════════════════
async def test_dashboard_endpoint_returns_new_metrics_with_source(
    db, client, test_user, auth_headers
):
    """⭐ Nové metriky se OBJEVÍ u konzumenta a nesou zdroj."""
    db.add(GarminDailyData(
        user_id=test_user.id, date=wp_today(), steps=7000, calories=2400,
        floors_climbed=9, avg_respiration_rate=14.2, min_respiration_rate=11.8,
        avg_spo2=95.4, min_spo2=91.0, spo2_measurements=42,
        source="ciq_aggregate",
    ))
    await db.flush()

    resp = await client.get("/api/v1/wearables/daily?days=3", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    day = body["days"][-1]["metrics"]
    assert day["calories"]["value"] == 2400
    assert day["floors"]["value"] == 9
    assert day["respiration_avg"]["value"] == pytest.approx(14.2)
    assert day["spo2_measurements"]["value"] == 42
    # ⭐ Zdroj u každé hodnoty — bez něj nejde vysvětlit skok při výměně
    # zařízení.
    assert day["calories"]["source"] == "garmin"
    assert body["sources"]["calories"] == {"garmin": 1}
    # ⭐ Popis agregace putuje s daty (číslo bez něj umí lhát).
    assert "MAX" in body["aggregation"]["calories"].upper() or \
        "maximum" in body["aggregation"]["calories"]
    # ⭐ Pozitivní detekce: co žádný zdroj nedodává, je vyjmenované.
    # ⭐ 2026-09-09 (rozbor B-06): HRV měří jen Oura a tenhle uživatel Ouru
    # NEMÁ (žádný token) → patří do `not_configured` (⚪ nesbírá), ⛔ ne do
    # `missing` (to by appka kreslila „vaše připojená zařízení to neposílají").
    assert "hrv" in body["not_configured"]
    assert "hrv" not in body["missing"]


async def test_garmin_daily_data_endpoint_exposes_new_columns(
    db, client, test_user, auth_headers
):
    db.add(GarminDailyData(
        user_id=test_user.id, date=wp_today(), calories=1900,
        spo2_measurements=17, min_spo2=93.0, source="ciq_aggregate",
    ))
    await db.flush()
    resp = await client.get("/api/v1/garmin/daily-data", headers=auth_headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["calories"] == 1900
    assert body["spo2_measurements"] == 17
    assert body["min_spo2"] == pytest.approx(93.0)
    # ⚠️ Widget je neposílá → NULL, ne dopočet.
    assert body["active_minutes"] is None
    assert body["distance_meters"] is None


def wp_today():
    from utils.time_utils import today_prague
    return today_prague()
