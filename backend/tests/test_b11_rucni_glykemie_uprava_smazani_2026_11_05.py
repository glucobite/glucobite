"""RUN8 B11 (5. 11. 2026, majitel *„udělej rovnou v run8“*): ruční glykémie
— ÚPRAVA a SMAZÁNÍ (Deník v mobilu).

Kontrakt (mobil posílá klíč záznamu = ``idempotency_key`` = ``localUuid``,
protože ``serverId`` bývá v telefonu 0):

* ``PATCH  /api/v1/glucose/readings/manual/{klic}`` ``{"value": 7.4}``
  (volitelně ``timestamp``) ⇒ 200 + uložený záznam;
* ``DELETE /api/v1/glucose/readings/manual/{klic}`` ⇒ 204 (měkké smazání
  ``is_deleted``; opakované smazání = 204, idempotentní);
* jen ``source == 'manual'`` (⛔ CGM ze senzoru ⇒ 403 ``not_manual`` v poli ``error``),
  jen vlastní záznam (cizí ⇒ 404), neznámý ⇒ 404, úprava smazaného ⇒ 409
  ``reading_deleted`` (⛔ vzkříšení), hodnota mimo 0,5–40 ⇒ 422;
* audit (``audit_logs``): kdo (``user_id``), kdy (``created_at``), původní
  a nová hodnota — vzor ``AuditService.log``;
* smazaná ruční hodnota se ⛔ nepoužije jako „glykémie před jídlem“
  protokolu (K-U3-2, filtr ``is_deleted`` u ``cgm_before`` z ``9c177df0``);
* ⛔ nic se zpětně nepřepočítává (uložené návrhy dávek, protokoly jídel);
* ⛔ výpočet dávky beze změny — stejné vstupy ⇒ stejná dávka (golden #1).

„Dnes spadne“: endpointy neexistují (405 / 404 na PATCH / DELETE).
"""
from __future__ import annotations

import ast
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select

BACKEND = Path(__file__).resolve().parents[1]
UTC = timezone.utc
URL = "/api/v1/glucose/readings/manual/"


async def _rucni(db, user_id, hodnota=6.2, *, zdroj="manual", kdy=None, klic=None,
                 smazana=False):
    from models.glucose_reading import GlucoseReading

    r = GlucoseReading(
        user_id=user_id, value=hodnota,
        timestamp=kdy or (datetime.now(UTC) - timedelta(hours=1)),
        source=zdroj, is_calibration=False, is_deleted=smazana,
        idempotency_key=klic or str(uuid.uuid4()),
    )
    db.add(r)
    await db.flush()
    return r


async def _nacti(db, rid):
    from models.glucose_reading import GlucoseReading

    return (await db.execute(
        select(GlucoseReading).where(GlucoseReading.id == rid)
        .execution_options(populate_existing=True))).scalar_one()


async def _audity(db, user_id, akce):
    from models.audit_log import AuditLog

    return (await db.execute(
        select(AuditLog).where(AuditLog.user_id == user_id, AuditLog.action == akce)
        .order_by(AuditLog.id))).scalars().all()


# ── bez DB ──────────────────────────────────────────────────────────────────

def test_b11_audit_akce_jsou_v_seznamu_2026_11_05():
    from models.audit_log import AUDIT_ACTIONS

    assert "glucose.manual_updated" in AUDIT_ACTIONS
    assert "glucose.manual_deleted" in AUDIT_ACTIONS


def test_b11_router_ani_sluzba_nesahaji_na_vypocet_davky_2026_11_05():
    """⛔ Úprava / smazání ruční glykémie nevolá kalkulačku, IOB ani
    přestavbu protokolů (nic se zpětně nepřepočítává)."""
    for rel in ("routers/glucose.py", "services/glucose_service.py"):
        strom = ast.parse((BACKEND / rel).read_text(encoding="utf-8"))
        jmena = set()
        for uzel in ast.walk(strom):
            if isinstance(uzel, ast.ImportFrom) and uzel.module:
                jmena.add(uzel.module)
                jmena.update(a.name for a in uzel.names)
            elif isinstance(uzel, ast.Import):
                jmena.update(a.name for a in uzel.names)
        for zakazane in ("bolus_calculator_service", "iob_service",
                         "meal_protocol_service", "recalc_invalidation",
                         "prestav_po_zmene_jidla", "prestav_po_zmene_davky"):
            assert not any(zakazane in j for j in jmena), (rel, zakazane)


async def test_b11_davka_pro_stejne_vstupy_stejna_2026_11_05(monkeypatch):
    """⛔ Vzorec dávky beze změny: golden #1 (5,5 U) z FakeDb zlaté sady
    vyjde stejně i s načteným routerem úprav glykémie."""
    import routers.glucose  # noqa: F401 — nové endpointy načtené
    import services.meal_protocol_service as mps
    from services import bolus_calculator_service as bcs
    from tests.test_bolus_golden import (FakeDb, FakeResult, _fresh_cgm_ts,
                                         _no_pizza, _profile_row, _proto,
                                         _server_iob)

    monkeypatch.setattr(mps, "detect_delayed_absorption", _no_pizza)
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.0))

    async def _bez_atribuce(db, user_id):
        return 0.0, []
    monkeypatch.setattr(bcs, "_compute_matched_iob_with_detail", _bez_atribuce)

    async def _bez_bplus(*a, **k):
        return None
    monkeypatch.setattr(bcs, "_bplus_nanecisto", _bez_bplus)

    async def jednou():
        db = FakeDb([
            FakeResult(scalar=0),
            FakeResult(scalars_all=[_proto(6.0)] * 5),
            FakeResult(fetchone=_profile_row()),
            FakeResult(scalars_all=[]),
            FakeResult(scalar=0),
            FakeResult(scalars_all=[]),
        ])
        return await bcs.suggest_dose(
            db=db, user_id=1, meal_id=10, portions=1.0,
            current_cgm=8.0, current_iob=0.0,
            current_trend="stable", current_trend_rate=0.0,
            current_cgm_timestamp=_fresh_cgm_ts(), cgm_fresh=True,
        )

    a = await jednou()
    b = await jednou()
    assert a == b
    assert a["suggested_dose"] == b["suggested_dose"]


# ── s DB ────────────────────────────────────────────────────────────────────

@pytest.mark.db
async def test_b11_uprava_rucni_hodnoty_s_auditem_2026_11_05(client, auth_headers, db, test_user):
    r = await _rucni(db, test_user.id, 6.2, klic="rucni-1")
    resp = await client.patch(f"{URL}rucni-1", json={"value": 7.4}, headers=auth_headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()["value"] == 7.4
    assert resp.json()["idempotency_key"] == "rucni-1"
    assert (await _nacti(db, r.id)).value == 7.4
    a = await _audity(db, test_user.id, "glucose.manual_updated")
    assert len(a) == 1
    assert a[0].entity_type == "glucose_reading" and a[0].entity_id == r.id
    assert a[0].old_value["value"] == 6.2
    assert a[0].new_value["value"] == 7.4
    assert a[0].created_at is not None


@pytest.mark.db
async def test_b11_uprava_casu_jen_ne_do_budoucna_2026_11_05(client, auth_headers, db, test_user):
    await _rucni(db, test_user.id, 6.2, klic="rucni-cas")
    novy = (datetime.now(UTC) - timedelta(hours=3)).replace(microsecond=0)
    resp = await client.patch(f"{URL}rucni-cas", json={"timestamp": novy.isoformat()},
                              headers=auth_headers)
    assert resp.status_code == 200, resp.text
    budoucnost = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    resp = await client.patch(f"{URL}rucni-cas", json={"timestamp": budoucnost},
                              headers=auth_headers)
    assert resp.status_code == 422


@pytest.mark.db
async def test_b11_smazani_mekke_idempotentni_s_auditem_2026_11_05(client, auth_headers, db, test_user):
    r = await _rucni(db, test_user.id, 5.1, klic="rucni-2")
    resp = await client.delete(f"{URL}rucni-2", headers=auth_headers)
    assert resp.status_code == 204, resp.text
    radek = await _nacti(db, r.id)
    assert radek.is_deleted is True
    assert radek.value == 5.1, "měkké smazání — hodnota zůstává (audit, DK11)"
    resp = await client.delete(f"{URL}rucni-2", headers=auth_headers)
    assert resp.status_code == 204, "opakované smazání (fronta mobilu) = OK"
    a = await _audity(db, test_user.id, "glucose.manual_deleted")
    assert len(a) == 1, "audit jen u skutečného smazání"
    assert a[0].old_value["value"] == 5.1


@pytest.mark.db
async def test_b11_cgm_ze_senzoru_upravit_ani_smazat_nejde_2026_11_05(client, auth_headers, db, test_user):
    r = await _rucni(db, test_user.id, 9.9, zdroj="libre_api", klic="cgm-1")
    resp = await client.patch(f"{URL}cgm-1", json={"value": 5.0}, headers=auth_headers)
    assert resp.status_code == 403
    assert resp.json()["error"] == "not_manual"
    resp = await client.delete(f"{URL}cgm-1", headers=auth_headers)
    assert resp.status_code == 403
    radek = await _nacti(db, r.id)
    assert radek.value == 9.9 and radek.is_deleted is False


@pytest.mark.db
async def test_b11_neznamy_cizi_smazany_a_mimo_rozsah_2026_11_05(client, auth_headers, db, test_user):
    from models.user import User

    resp = await client.patch(f"{URL}neexistuje", json={"value": 5.0}, headers=auth_headers)
    assert resp.status_code == 404
    resp = await client.delete(f"{URL}neexistuje", headers=auth_headers)
    assert resp.status_code == 404
    cizi = User(email="cizi-b11@glucobite.local", username="cizi_b11",
                hashed_password="x", is_active=True)
    db.add(cizi)
    await db.flush()
    await _rucni(db, cizi.id, 6.0, klic="cizi-1")
    resp = await client.patch(f"{URL}cizi-1", json={"value": 5.0}, headers=auth_headers)
    assert resp.status_code == 404, "cizí záznam = jako neexistující"
    await _rucni(db, test_user.id, 6.0, klic="smazana-1", smazana=True)
    resp = await client.patch(f"{URL}smazana-1", json={"value": 5.0}, headers=auth_headers)
    assert resp.status_code == 409
    assert resp.json()["error"] == "reading_deleted"
    await _rucni(db, test_user.id, 6.0, klic="rozsah-1")
    for spatne in (0.4, 40.1, None):
        resp = await client.patch(f"{URL}rozsah-1", json={"value": spatne}, headers=auth_headers)
        assert resp.status_code == 422, spatne
    resp = await client.patch(f"{URL}rozsah-1", json={}, headers=auth_headers)
    assert resp.status_code == 422, "prázdná úprava ⛔"


@pytest.mark.db
async def test_b11_smazana_neni_v_seznamu_ani_jako_cgm_before_2026_11_05(
        client, auth_headers, db, test_user, test_meal):
    """K-U3-2 (9c177df0): po smazání přes endpoint se ruční hodnota ⛔
    použije jako „glykémie před jídlem“; ⛔ ani v `GET /glucose/readings/`."""
    import services.meal_protocol_service as mps
    from models.meal_event import MealEvent
    from models.meal_protocol import MealProtocol

    t = (datetime.now(UTC) - timedelta(days=1)).replace(hour=11, minute=0,
                                                        second=0, microsecond=0)
    await _rucni(db, test_user.id, 4.0, kdy=t, klic="pred-jidlem")
    await _rucni(db, test_user.id, 8.0, zdroj="dexcom",
                 kdy=t + timedelta(minutes=5))
    resp = await client.delete(f"{URL}pred-jidlem", headers=auth_headers)
    assert resp.status_code == 204
    seznam = await client.get("/api/v1/glucose/readings/",
                              params={"since": (t - timedelta(hours=1)).isoformat()},
                              headers=auth_headers)
    assert seznam.status_code == 200
    assert "pred-jidlem" not in {i["idempotency_key"] for i in seznam.json()["items"]}
    me = MealEvent(user_id=test_user.id, meal_id=test_meal.id,
                   meal_name_snapshot=test_meal.name,
                   idempotency_key=str(uuid.uuid4()), timestamp=t,
                   portion_value=1.0, portion_unit="porce", source="mobile")
    db.add(me)
    await db.flush()
    await mps.build_protocol(db, test_user.id, me.id)
    p = (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me.id)
        .execution_options(populate_existing=True))).scalars().first()
    assert p is not None
    assert p.cgm_before == 8.0


@pytest.mark.db
async def test_b11_nic_se_zpetne_neprepocita_2026_11_05(
        client, auth_headers, db, test_user, test_meal):
    """Úprava ruční hodnoty, která už vstoupila do uloženého návrhu dávky,
    ⛔ návrh nemění (jen se zapíše audit)."""
    from models.bolus_suggestion import BolusSuggestion

    await _rucni(db, test_user.id, 6.2, klic="v-navrhu")
    navrh = BolusSuggestion(
        user_id=test_user.id, meal_id=test_meal.id,
        current_cgm=6.2, current_iob=0.0, current_trend="stable",
        suggested_dose=4.0,
    )
    db.add(navrh)
    await db.flush()
    pred = {c.name: getattr(navrh, c.name) for c in BolusSuggestion.__table__.columns}
    resp = await client.patch(f"{URL}v-navrhu", json={"value": 9.0}, headers=auth_headers)
    assert resp.status_code == 200
    resp = await client.delete(f"{URL}v-navrhu", headers=auth_headers)
    assert resp.status_code == 204
    po = (await db.execute(
        select(BolusSuggestion).where(BolusSuggestion.id == navrh.id)
        .execution_options(populate_existing=True))).scalar_one()
    assert {c.name: getattr(po, c.name) for c in BolusSuggestion.__table__.columns} == pred
