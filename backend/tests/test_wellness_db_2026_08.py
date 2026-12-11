"""Wellness Score proti REALNE PostgreSQL — pojistka, ktera chybela.

PROC
----
``tests/test_wellness_prague_2026_07.py`` byl pul roku cerveny
(``AttributeError: 'tuple' object has no attribute 'timestamp'``) a v backlogu
u nej stalo „produkce je v poradku, rozbita je jen pojistka". Tvrzeni bylo
pravdive, ale **nikdo ho nemel cim overit**: cely wellness blok byl pokryty
POUZE testy s falesnou DB, takze kdyz se falesna DB rozesla s produkcnim
dotazem, sada zcervenala — a nikdo neumel odlisit „test je stary" od
„produkce je rozbita". Presne tim se z cervene sady stava sum.

Tenhle modul je ta chybejici pojistka: SQLAlchemy si radky sklada sam, takze
kdyz se rozejde ``select(...)`` s tim, co kod nad radky cte, spadne to TADY.

⛔ Neprepisovat na falesnou DB. To uz tu bylo.
"""
from datetime import datetime, timedelta, timezone

import pytest

from models.glucose_reading import GlucoseReading
from routers.export_report import REPORT_TZ, calc_wellness_scores

pytestmark = pytest.mark.db


def _add(db, user_id, ts, value, key, *, source="dexcom_share",
         is_calibration=False):
    db.add(GlucoseReading(
        user_id=user_id, value=value, timestamp=ts, source=source,
        is_calibration=is_calibration, is_deleted=False, idempotency_key=key))


async def test_wellness_scores_run_against_real_rows(db, test_user):
    """Zakladni chod nad skutecnymi radky + prazske bucketovani dnu.

    Fixni datum (14.–16. 7. 2026, letni cas) — nezavisle na tom, kdy test
    bezi. Kriticky bod: cteni ve 23:30 UTC patri do NASLEDUJICIHO prazskeho
    dne (01:30 SELC).
    """
    period_from = datetime(2026, 7, 14, tzinfo=REPORT_TZ).astimezone(timezone.utc)
    period_to = datetime(2026, 7, 16, tzinfo=REPORT_TZ).astimezone(timezone.utc)

    # 14. 7. — 10 cteni v cili
    _d14 = datetime(2026, 7, 14, 8, tzinfo=timezone.utc)
    for i in range(10):
        _add(db, test_user.id, _d14 + timedelta(minutes=5 * i), 6.0, f"w14-{i}")
    # 14. 7. 23:30 UTC = 15. 7. 01:30 Praha → musi spadnout do 15. 7.
    _add(db, test_user.id, datetime(2026, 7, 14, 23, 30, tzinfo=timezone.utc),
         3.2, "w-boundary")
    # 15. 7. — 9 dalsich cteni v cili
    _d15 = datetime(2026, 7, 15, 8, tzinfo=timezone.utc)
    for i in range(9):
        _add(db, test_user.id, _d15 + timedelta(minutes=5 * i), 6.0, f"w15-{i}")
    await db.flush()

    scores = await calc_wellness_scores(
        test_user.id, db, period_from, period_to)

    assert [s["date"] for s in scores] == ["2026-07-14", "2026-07-15"]
    assert scores[0]["tir_pct"] == 100.0          # 14. 7.: 10/10 v cili
    assert scores[1]["tir_pct"] == 90.0           # 15. 7.: 9/10 (+ hypo z 23:30)
    for s in scores:
        assert isinstance(s["is_red_flag"], bool)  # ⛔ ne prazdny seznam
        # ⭐ N3 / CL-NEW-04 (28. 9. 2026): 10 měření za den = pokrytí ~3 % ⇒
        # den se NEVYHODNOTÍ (dřív tu bylo skóre až 100 z pár bodů).
        assert s["score"] is None and s["unavailable"] is True
        assert s["unavailable_reason"] == "low_coverage"


async def test_wellness_excludes_manual_and_calibration(db, test_user):
    """CGM_SENSOR_ONLY: manualni glukometr a kalibrace do denniho TIR nesmi."""
    period_from = datetime(2026, 7, 14, tzinfo=REPORT_TZ).astimezone(timezone.utc)
    period_to = datetime(2026, 7, 15, tzinfo=REPORT_TZ).astimezone(timezone.utc)
    _d = datetime(2026, 7, 14, 8, tzinfo=timezone.utc)
    for i in range(10):
        _add(db, test_user.id, _d + timedelta(minutes=5 * i), 6.0, f"ok-{i}")
    # 10x hypo, ale z manualniho mereni / kalibrace → nesmi TIR shodit
    for i in range(5):
        _add(db, test_user.id, _d + timedelta(minutes=5 * (20 + i)), 3.0,
             f"man-{i}", source="manual")
    for i in range(5):
        _add(db, test_user.id, _d + timedelta(minutes=5 * (30 + i)), 3.0,
             f"cal-{i}", is_calibration=True)
    await db.flush()

    scores = await calc_wellness_scores(
        test_user.id, db, period_from, period_to)

    assert len(scores) == 1
    assert scores[0]["tir_pct"] == 100.0


async def test_wellness_empty_period_returns_empty_list(db, test_user):
    """Zadna data → prazdny seznam, ⛔ zadny pad a zadne skore z niceho."""
    period_from = datetime(2026, 7, 14, tzinfo=REPORT_TZ).astimezone(timezone.utc)
    period_to = datetime(2026, 7, 16, tzinfo=REPORT_TZ).astimezone(timezone.utc)
    assert await calc_wellness_scores(
        test_user.id, db, period_from, period_to) == []
