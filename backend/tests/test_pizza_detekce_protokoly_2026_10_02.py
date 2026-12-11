"""B8.1 + B8.1b + B8.2 s databází (medicínský audit 2026-10, 2. 10. 2026).

⚠️ Potřebuje PostgreSQL (fixtures ``db``, ``test_user``, ``test_meal``) —
lokálně v nočním běhu neběží, pustí se na serveru celou sadou při nasazení.
Čisté části B8 jsou v ``test_pizza_b8_2026_10_02.py``.

* B8.1b (M-049): nápoj se ``shared_bolus=True`` ⇒ bez pizza efektu; dva
  protokoly téhož jídla ⇒ počítá se jen nejnovější.
* B8.1 (M-040): jediná dávka v +47 min ⇒ není druhá dávka.
* B8.2 (M-041): ``pizza_label='ne'`` ⇒ po přestavbě protokolu se dávka
  nepočítá; dotaz „Byla to pizza dávka?" jen u druhé dávky.

⭐ = na kódu před B8 spadne. Čísla jsou testovací, ne doporučení dávky.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import services.meal_protocol_service as mps
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol


def _den(dni_zpet: int, hodina: int = 18) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=hodina, minute=0, second=0, microsecond=0)


async def _jidlo(db, uid, meal, ts, portion=1.0) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=portion, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


def _davka(db, uid, amount, ts, meal_event_id=None, pizza_label=None) -> InsulinDose:
    d = InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=False, pizza_label=pizza_label,
    )
    db.add(d)
    return d


async def _protokol(db, me_id) -> MealProtocol:
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .order_by(MealProtocol.id.desc()).limit(1)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def _vecer(db, uid, meal, t, *, prvni=(0, 5.0), druha=(90, 2.0), label=None):
    me = await _jidlo(db, uid, meal, t)
    if prvni:
        _davka(db, uid, prvni[1], t + timedelta(minutes=prvni[0]), meal_event_id=me.id)
    if druha:
        _davka(db, uid, druha[1], t + timedelta(minutes=druha[0]), pizza_label=label)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    await db.flush()
    return me, p


@pytest.mark.asyncio
async def test_b81_jedina_davka_plus47_se_nepocita_jako_druha_2026_10_02(
    db, test_user, test_meal,
):
    """⭐ 3 zpětně zapsané večeře, pokaždé jediná dávka v +47 min ⇒ 0 druhých
    dávek (dřív 3/3 ⇒ „pizza efekt" s druhou dávkou = první dávkou)."""
    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), prvni=None, druha=(47, 6.0))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 0, r
    assert r["avg_second_dose"] is None


@pytest.mark.asyncio
async def test_b81b_napoj_se_sdilenym_bolusem_bez_pizza_efektu_2026_10_02(
    db, test_user, test_meal,
):
    """⭐ Nápoj zapsaný 5 min po pizze (shared_bolus) ⇒ jeho protokoly se do
    detekce nepočítají. Dřív zdědil pizza efekt i číslo druhé dávky."""
    uid = test_user.id
    for den in (2, 3, 4):
        t = _den(den)
        # „Pizza" bez katalogu (meal_id NULL); nápoj = test_meal (cíl dotazu).
        pizza = MealEvent(
            user_id=uid, meal_id=None, meal_name_snapshot="Pizza",
            idempotency_key=str(uuid.uuid4()), timestamp=t,
            portion_value=1.0, portion_unit="porce", source="mobile",
        )
        db.add(pizza)
        await db.flush()
        _davka(db, uid, 6.0, t, meal_event_id=pizza.id)
        _davka(db, uid, 2.0, t + timedelta(minutes=90))
        napoj = await _jidlo(db, uid, test_meal, t + timedelta(minutes=5))
        await db.flush()
        await mps.build_protocol(db, uid, napoj.id)
        p = await _protokol(db, napoj.id)
        assert p.shared_bolus is True
        p.outcome_evaluated = True
        await db.flush()
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 0, r
    assert r["detected"] is False


@pytest.mark.asyncio
async def test_b81b_dva_protokoly_tehoz_jidla_jen_nejnovejsi_2026_10_02(
    db, test_user, test_meal,
):
    """⭐ Souběh přestaveb založil jídlu dva protokoly ⇒ do detekce jen
    nejnovější (dřív se večer započetl 2×: 4 protokoly místo 3)."""
    uid = test_user.id
    jidla = []
    for den in (2, 3, 4):
        me, p = await _vecer(db, uid, test_meal, _den(den))
        jidla.append((me, p))
    me0, p0 = jidla[0]
    db.add(MealProtocol(
        user_id=uid, meal_id=test_meal.id, meal_event_id=me0.id,
        outcome_evaluated=True, shared_bolus=False, actions=list(p0.actions),
        created_at=me0.timestamp - timedelta(seconds=1),
    ))
    await db.flush()
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 3, r


@pytest.mark.asyncio
async def test_b82_label_ne_vyradi_davku_po_prestavbe_2026_10_02(
    db, test_user, test_meal,
):
    """⭐ 3 večery s 2 U v +90; u všech „Ne, korekce" ⇒ akce nese
    `pizza_label` a do velikosti druhé dávky nic nevstoupí."""
    uid = test_user.id
    for den in (2, 3, 4):
        _, p = await _vecer(db, uid, test_meal, _den(den), label="ne")
        assert any(a.get("pizza_label") == "ne" for a in p.actions), p.actions
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 0, r


@pytest.mark.asyncio
async def test_b82_dotaz_jen_u_druhe_davky_2026_10_02(db, test_user, test_meal):
    uid = test_user.id
    t = datetime.now(timezone.utc) - timedelta(hours=2)
    me = await _jidlo(db, uid, test_meal, t)
    prvni = _davka(db, uid, 6.0, t, meal_event_id=me.id)
    druha = _davka(db, uid, 3.0, t + timedelta(minutes=90))
    await db.flush()
    assert await mps.pizza_dotaz_k_davce(db, uid, prvni) is None
    dotaz = await mps.pizza_dotaz_k_davce(db, uid, druha)
    assert dotaz is not None and dotaz["meal_event_id"] == me.id
    polozky = await mps.pizza_dotazy(db, uid)
    assert [p["dose_id"] for p in polozky] == [druha.id]
    druha.pizza_label = "ano"
    await db.flush()
    assert await mps.pizza_dotazy(db, uid) == []
