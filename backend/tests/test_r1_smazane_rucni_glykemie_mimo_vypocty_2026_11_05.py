"""RUN8 R1 (5. 11. 2026): smazaná ruční glykémie ⛔ není vstup skóre rizika
hypa, upozornění po jídle ani časové osy IOB.

🗣️ Majitel 5. 11. 2026 doslova: *„ano, R1 -> logicky muze se stat ze se nekdo
preklpene nebo podobne a zada rucni glykemii -> ale udela to spatne -> logicky
pokud smaze -> dela toto vedome -> tim padem neni spravne tu hodnotu dal
uvazovat ve vypoctech“*.

B11 (``85720ba5``) maže ruční glykémii MĚKCE (``is_deleted = True``, řádek
v DB zůstává) ⇒ dotaz bez filtru ji dál čte. B11-F (``b73f71c5``) ji vyřadil
z CSV a párování hypa; tři dotazy zůstaly na slovo majitele:

* ``routers/statistics.py::calculate_risk_score`` (skóre rizika hypa),
* ``tasks/post_meal_monitor.py::_get_latest_cgm`` (upozornění po jídle),
* ``services/iob_service.py::recalculate_iob_timeline`` (🔒 F9 — párování
  ``cgm_value`` k bodům časové osy IOB; hodnota IOB z glykémie nevychází).

Modelová situace: člověk se přepíše (správně 6,0, omylem 3,2 / 15,0), chybnou
hodnotu SMAŽE ⇒ výsledek výpočtu = jako by ji nikdy nezadal. Nesmazaná ruční
hodnota se počítá dál (DK11). ⛔ Vzorce, prahy ani zaokrouhlení se nemění;
uložené záznamy se zpětně nepřepočítávají.

„Dnes spadne“: všechny tři výpočty smazanou hodnotu použijí.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

UTC = timezone.utc


async def _glykemie(db, user_id, hodnota, kdy, *, zdroj="manual", smazana=False):
    from models.glucose_reading import GlucoseReading

    r = GlucoseReading(
        user_id=user_id, value=hodnota, timestamp=kdy, source=zdroj,
        is_calibration=False, is_deleted=smazana,
        idempotency_key=str(uuid.uuid4()),
    )
    db.add(r)
    await db.flush()
    return r


async def _nikdy_nezadana(db, radek):
    """Stav „hodnotu nikdy nezadal“ — řádek z DB úplně pryč."""
    await db.delete(radek)
    await db.flush()


def _skore(r):
    return (r.score, r.risk_level, r.cgm_value, r.cgm_trend,
            r.iob_value, list(r.contributing_factors))


# ── skóre rizika hypa ───────────────────────────────────────────────────────

@pytest.mark.db
async def test_r1_skore_hypa_bez_smazane_rucni_2026_11_05(db, test_user):
    from routers.statistics import calculate_risk_score

    uid = test_user.id
    ted = datetime.now(UTC)
    await _glykemie(db, uid, 6.0, ted - timedelta(minutes=10))
    omyl = await _glykemie(db, uid, 3.2, ted - timedelta(minutes=2), smazana=True)

    se_smazanou = await calculate_risk_score(db, uid)
    assert se_smazanou.cgm_value == 6.0, \
        "skóre rizika hypa počítá se smazanou (chybnou) ruční hodnotou 3,2"

    await _nikdy_nezadana(db, omyl)
    nikdy = await calculate_risk_score(db, uid)
    assert _skore(se_smazanou) == _skore(nikdy)


@pytest.mark.db
async def test_r1_skore_hypa_nesmazana_rucni_se_pocita_dal_2026_11_05(db, test_user):
    from routers.statistics import calculate_risk_score

    uid = test_user.id
    ted = datetime.now(UTC)
    await _glykemie(db, uid, 6.0, ted - timedelta(minutes=10))
    zaklad = await calculate_risk_score(db, uid)
    await _glykemie(db, uid, 3.2, ted - timedelta(minutes=2))
    r = await calculate_risk_score(db, uid)
    assert r.cgm_value == 3.2
    assert r.score > zaklad.score


# ── upozornění po jídle ─────────────────────────────────────────────────────

@pytest.mark.db
async def test_r1_upozorneni_po_jidle_bez_smazane_rucni_2026_11_05(db, test_user):
    from tasks.post_meal_monitor import _classify, _get_latest_cgm

    uid = test_user.id
    ted = datetime.now(UTC)
    await _glykemie(db, uid, 7.0, ted - timedelta(minutes=10))
    omyl = await _glykemie(db, uid, 15.0, ted - timedelta(minutes=1), smazana=True)

    se_smazanou = await _get_latest_cgm(db, uid)
    assert se_smazanou is not None and se_smazanou[0] == 7.0, \
        "upozornění po jídle bere smazanou (chybnou) ruční hodnotu 15,0"

    await _nikdy_nezadana(db, omyl)
    nikdy = await _get_latest_cgm(db, uid)
    assert se_smazanou == nikdy
    assert _classify(se_smazanou[0], 10.0) == _classify(nikdy[0], 10.0)


@pytest.mark.db
async def test_r1_upozorneni_po_jidle_nesmazana_rucni_se_pocita_dal_2026_11_05(db, test_user):
    from tasks.post_meal_monitor import _get_latest_cgm

    uid = test_user.id
    ted = datetime.now(UTC)
    await _glykemie(db, uid, 7.0, ted - timedelta(minutes=10))
    await _glykemie(db, uid, 15.0, ted - timedelta(minutes=1))
    nejnovejsi = await _get_latest_cgm(db, uid)
    assert nejnovejsi is not None and nejnovejsi[0] == 15.0


# ── časová osa IOB (🔒 F9) ──────────────────────────────────────────────────

async def _davka(db, uid, kdy):
    from models.insulin_dose import InsulinDose

    d = InsulinDose(
        user_id=uid, amount=4.0, insulin_type="rapid", insulin_name="Fiasp",
        insulin_subtype="fiasp", timestamp=kdy, source="novopen6",
        idempotency_key=str(uuid.uuid4()),
    )
    db.add(d)
    await db.flush()
    return d


async def _osa(db, uid, od, do):
    from models.iob_timeline import IOBTimeline
    from services.iob_service import recalculate_iob_timeline

    await recalculate_iob_timeline(db, uid, from_time=od, to_time=do)
    rows = (await db.execute(
        select(IOBTimeline).where(IOBTimeline.user_id == uid)
        .order_by(IOBTimeline.timestamp)
        .execution_options(populate_existing=True))).scalars().all()
    return [(r.timestamp, r.iob_value, r.cgm_value, r.active_doses) for r in rows]


@pytest.mark.db
async def test_r1_iob_osa_bez_smazane_rucni_2026_11_05(db, test_user):
    uid = test_user.id
    ted = datetime.now(UTC).replace(second=0, microsecond=0)
    od = ted - timedelta(minutes=30)
    await _davka(db, uid, ted - timedelta(minutes=60))
    await _glykemie(db, uid, 6.0, od + timedelta(minutes=20), zdroj="dexcom_share")
    omyl = await _glykemie(db, uid, 3.2, od + timedelta(minutes=10), smazana=True)

    se_smazanou = await _osa(db, uid, od, ted)
    bod = {t: cgm for t, _i, cgm, _a in se_smazanou}
    assert bod[od + timedelta(minutes=10)] is None, \
        "časová osa IOB páruje smazanou (chybnou) ruční hodnotu 3,2"
    assert bod[od + timedelta(minutes=20)] == 6.0

    await _nikdy_nezadana(db, omyl)
    assert se_smazanou == await _osa(db, uid, od, ted)


@pytest.mark.db
async def test_r1_iob_osa_nesmazana_rucni_se_pocita_dal_2026_11_05(db, test_user):
    uid = test_user.id
    ted = datetime.now(UTC).replace(second=0, microsecond=0)
    od = ted - timedelta(minutes=30)
    await _davka(db, uid, ted - timedelta(minutes=60))
    await _glykemie(db, uid, 3.2, od + timedelta(minutes=10))
    bod = {t: cgm for t, _i, cgm, _a in await _osa(db, uid, od, ted)}
    assert bod[od + timedelta(minutes=10)] == 3.2
