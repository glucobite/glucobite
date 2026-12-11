"""V2a-Z (koordinační balík, 2026-09-25) — dorovnání „Předat" z V2a-A1 a V2a-A3.

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md)
-------------------------------------------------------------------------
* **Q13 A (C21):** spolehlivý přepočet IOB po uložení dávky, ale jeho chyba
  ⛔ NIKDY nezablokuje uložení dávky. Dřív ho spouštěl jen ``/sync/push/`` —
  skutečná cesta mobilu ``POST /api/v1/insulin/doses/`` (create_batch) ne.
* **DK3 / Q3b A / K2-6 (C18):** prostřik se tvrdě označí a nikdy nevstupuje
  NIKAM. ``create_batch`` to už dělá (V2a-A1); starší cesta ``/sync/push/``
  při označení měnila jen příznak a nový prostřik si ukládal
  ``bolus_suggestion_id``.

Čísla jsou testovací (prostřik 2 U v 11:58 + 6 U ve 12:02 k obědu ve 12:00),
ne doporučení dávky. ⛔ Vzorec IOB se nemění — výpočet nahrazuje atrapa.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import services.meal_protocol_service as mps
from models.bolus_suggestion import BolusSuggestion
from models.insulin_dose import InsulinDose
from tests.test_iob_prepocet_neblokuje_2026_09_25 import (  # noqa: F401
    _cisty_mutex,  # autouse: čistý mutex/fronta přepočtu IOB
    _FakeIob,
    _install_fake,
    _mutex,
    _wait_for,
)
from tests.test_prostrik_nikam_2026_09_25 import (
    _bolusy,
    _davka,
    _jidlo,
    _obed,
    _protokol,
)

URL_DOSES = "/api/v1/insulin/doses/"
URL_PUSH = "/api/v1/sync/push/"


def _polozka(amount, ts, key=None, **kw) -> dict:
    return {
        "amount": amount, "insulin_type": "rapid", "insulin_name": "NovoRapid",
        "timestamp": ts.isoformat(), "source": "novopen6",
        "idempotency_key": key or str(uuid.uuid4()), **kw,
    }


# ═══════════════════════════════════════════════════════════════════════════
# C21 / Q13 A — POST /insulin/doses/ spustí přepočet IOB; chyba ⇒ dávka uložena
# ═══════════════════════════════════════════════════════════════════════════

async def test_c21_insulin_doses_spusti_prepocet_a_chyba_prepoctu_davku_neblokuje(
    client, auth_headers, test_user, db, fresh_engine_pool, monkeypatch
):
    """⭐ Dnes: create_batch přepočet vůbec neplánuje ⇒ `fake.calls` prázdné."""
    fake = _FakeIob(block_first=False, always_fail=True)
    _install_fake(monkeypatch, fake)

    ts = datetime.now(timezone.utc) - timedelta(minutes=30)
    resp = await client.post(URL_DOSES, json={"doses": [_polozka(6.0, ts)]},
                             headers=auth_headers)
    assert resp.status_code == 201, resp.text
    assert resp.json()["accepted_count"] == 1

    await _wait_for(lambda: len(fake.calls) >= 1)
    assert fake.calls, (
        "po uložení dávky přes POST /insulin/doses/ (skutečná cesta mobilu) "
        "server přepočet IOB vůbec nespustil"
    )
    assert fake.calls[0]["from_time"] <= ts

    # Q13 A: dávka je uložená, i když přepočet pokaždé spadne.
    rows = (await db.execute(select(InsulinDose).where(
        InsulinDose.user_id == test_user.id))).scalars().all()
    assert len(rows) == 1 and rows[0].amount == 6.0
    await _wait_for(lambda: test_user.id not in _mutex())
    assert test_user.id not in _mutex()


async def test_c21_insulin_doses_selhani_naplanovani_davku_neblokuje(
    client, auth_headers, test_user, db, fresh_engine_pool, monkeypatch
):
    from services import recalc_invalidation

    volano: list = []

    def _boom(*a, **kw):
        volano.append(a)
        raise RuntimeError("simulovaná chyba fronty přepočtu")

    monkeypatch.setattr(recalc_invalidation, "schedule_iob_recalc_after_dose_save",
                        _boom)

    ts = datetime.now(timezone.utc) - timedelta(minutes=10)
    resp = await client.post(URL_DOSES, json={"doses": [_polozka(4.0, ts)]},
                             headers=auth_headers)
    assert resp.status_code == 201, resp.text
    assert volano, "create_batch naplánování přepočtu vůbec nezkusil"
    rows = (await db.execute(select(InsulinDose).where(
        InsulinDose.user_id == test_user.id))).scalars().all()
    assert len(rows) == 1


# ═══════════════════════════════════════════════════════════════════════════
# C18 / DK3 — /sync/push/: prostřik nevstupuje nikam (stejně jako create_batch)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def bez_prepoctu(monkeypatch):
    """Přepočty na pozadí se tu netestují (a nesmí sahat do testovací DB)."""
    from services import recalc_invalidation as ri

    invalidace: list[tuple] = []

    async def _inv(user_id, old_ts, new_ts=None, recompute_iob=True):
        invalidace.append((user_id, old_ts, new_ts, recompute_iob))

    monkeypatch.setattr(ri, "invalidate_after_dose_mutation", _inv)
    monkeypatch.setattr(ri, "schedule_iob_recalc_after_dose_save",
                        lambda *a, **k: None)
    return invalidace


@pytest.mark.asyncio
async def test_c18_sync_push_oznaceni_prostriku_odpoji_a_prestavi_protokol(
    client, auth_headers, db, test_user, test_meal, bez_prepoctu
):
    """⭐ 2 U (zatím běžná dávka) se přes /sync/push/ naváže na oběd i návrh;
    re-push s is_prime=true ⇒ odpojit od jídla i návrhu, protokol oběda jen 6 U.
    Dnes se v /sync/push/ změní jen příznak."""
    t = _obed(1)
    me = await _jidlo(db, test_user.id, test_meal, t)
    s = BolusSuggestion(user_id=test_user.id, suggested_dose=6.0, current_cgm=7.0)
    db.add(s)
    await db.flush()
    k2 = str(uuid.uuid4())
    r = await client.post(URL_PUSH, json={"insulin_doses": [
        _polozka(2.0, t - timedelta(minutes=2), k2, bolus_suggestion_id=s.id),
        _polozka(6.0, t + timedelta(minutes=2)),
    ]}, headers=auth_headers)
    assert 200 <= r.status_code < 300, r.text
    d2 = await _davka(db, test_user.id, k2)
    assert d2.meal_event_id == me.id and d2.bolus_suggestion_id == s.id
    await mps.build_protocol(db, test_user.id, me.id)
    assert sorted(_bolusy(await _protokol(db, me.id))) == [2.0, 6.0]

    r = await client.post(URL_PUSH, json={"insulin_doses": [_polozka(
        2.0, t - timedelta(minutes=2), k2, is_prime=True, bolus_suggestion_id=s.id,
    )]}, headers=auth_headers)
    assert 200 <= r.status_code < 300, r.text

    d2 = await _davka(db, test_user.id, k2)
    assert d2.is_prime is True
    assert d2.meal_event_id is None, "prostřik musí být odpojen od jídla"
    assert d2.meal_carbs_snapshot is None
    assert d2.bolus_suggestion_id is None, "prostřik musí být odpojen od návrhu"
    assert _bolusy(await _protokol(db, me.id)) == [6.0], "protokol se musí přestavět"


@pytest.mark.asyncio
async def test_c18_sync_push_novy_prostrik_si_neulozi_navrh(
    client, auth_headers, db, test_user, test_meal, bez_prepoctu
):
    """⭐ Nový prostřik přes /sync/push/ s poslaným bolus_suggestion_id ⇒ NULL.
    Dnes se id návrhu uloží (resolve bez ohledu na is_prime)."""
    t = _obed(1)
    await _jidlo(db, test_user.id, test_meal, t)
    s = BolusSuggestion(user_id=test_user.id, suggested_dose=6.0, current_cgm=7.0)
    db.add(s)
    await db.flush()
    key = str(uuid.uuid4())
    r = await client.post(URL_PUSH, json={"insulin_doses": [_polozka(
        2.0, t - timedelta(minutes=2), key, is_prime=True, bolus_suggestion_id=s.id,
    )]}, headers=auth_headers)
    assert 200 <= r.status_code < 300, r.text
    d = await _davka(db, test_user.id, key)
    assert d.is_prime is True
    assert d.meal_event_id is None
    assert d.bolus_suggestion_id is None, "prostřik se na návrh nesmí navázat"
