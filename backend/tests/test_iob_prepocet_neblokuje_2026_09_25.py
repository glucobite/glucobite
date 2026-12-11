"""V2a-A3 (C20 + C21, rozhodnutí Q13 A, 2026-09-25) — přepočet grafu IOB je
SPOLEHLIVÝ, ale ⛔ NIKDY neblokuje uložení dávky.

Q13 A (majitel): spolehlivý přepočet IOB (po uložení dávky + pravidelná
kontrola), ale jeho chyba nikdy nezablokuje uložení dávky.
⛔ Balík 22 (PG triggery, které při chybě fronty odmítnou INSERT dávky) je
zamítnutý (DK10). ⛔ Vzorec IOB se nemění — testy nahrazují výpočet atrapou
a hlídají jen KDY a PRO JAKÉ OKNO se přepočet zavolá.

Co tu hlídáme:
  C21-a  Souběžný přepočet (mutex obsazený) ⇒ nový požadavek se dřív ZAHODIL
         („already_running"). Po opravě se zapamatuje a po doběhnutí
         prvního se provede (sloučené okno).
  C21-b  Totéž pro invalidační hook po editaci/smazání dávky
         (``recalc_invalidation._recompute_iob_window`` dřív „skip_mutex").
  C21-c  Chyba prvního přepočtu ⇒ čekající požadavek se přesto provede
         a mutex se uvolní.
  C21-d  ``POST /sync/push/`` s dávkou ⇒ server sám spustí přepočet IOB
         (dřív vůbec) — a když přepočet spadne, dávka je PŘESTO uložená (2xx).
  C21-e  I kdyby selhalo samotné NAPLÁNOVÁNÍ přepočtu, dávka se uloží.
  C21-f  Pravidelná kontrola (``tasks.recalc_monitor``) přepočítá IOB za 24 h;
         chyba se počítá do ``failed`` (SECOPS15 zachováno).
  C20    ``new_dose_timestamps=[1900-01-01]`` ⇒ okno přepočtu ≥ now − 90 d
         (dřív 1900-01-01 − 24 h ⇒ miliony iterací na jediném workeru).
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from models.insulin_dose import InsulinDose


# ── Atrapa výpočtu IOB ───────────────────────────────────────────────────────

class _FakeIob:
    """Nahrazuje ``recalculate_iob_timeline`` (vzorec se netestuje ani nemění).

    První volání volitelně čeká na ``gate`` (simuluje dlouhý běžící přepočet)
    a volitelně pak spadne (``fail_first``)."""

    def __init__(self, *, block_first: bool = True, fail_first: bool = False,
                 always_fail: bool = False):
        self.calls: list[dict] = []
        self.started = asyncio.Event()
        self.gate = asyncio.Event()
        self.block_first = block_first
        self.fail_first = fail_first
        self.always_fail = always_fail
        if not block_first:
            self.gate.set()

    async def __call__(self, db=None, user_id=None, from_time=None, to_time=None,
                       calculation_basis="pen_scan", pen_subtypes=None, **kw):
        self.calls.append({"user_id": user_id, "from_time": from_time,
                           "to_time": to_time, "basis": calculation_basis})
        first = len(self.calls) == 1
        if first:
            self.started.set()
            await self.gate.wait()
        if self.always_fail or (first and self.fail_first):
            raise RuntimeError("simulovaná chyba přepočtu IOB")
        return 1


def _install_fake(monkeypatch, fake: _FakeIob) -> None:
    import routers.iob as iob_router
    import services.iob_service as iob_service

    monkeypatch.setattr(iob_service, "recalculate_iob_timeline", fake)
    # Staré (dnešní) volání z routeru používá přímo importované jméno.
    monkeypatch.setattr(iob_router, "recalculate_iob_timeline", fake, raising=False)

    async def _no_anchor(**kw):
        return None

    monkeypatch.setattr(iob_service, "_find_anchor_point", _no_anchor)


async def _wait_for(pred, timeout: float = 5.0) -> None:
    konec = asyncio.get_event_loop().time() + timeout
    while not pred():
        if asyncio.get_event_loop().time() > konec:
            return
        await asyncio.sleep(0.02)


def _mutex():
    """Sdílený mutex přepočtu IOB (routers.iob ho re-exportuje)."""
    import routers.iob as iob_router

    return iob_router._running_recalculations


@pytest.fixture(autouse=True)
def _cisty_mutex():
    _mutex().clear()
    try:
        from services import recalc_invalidation as ri
        getattr(ri, "_pending_recalculations", {}).clear()
    except Exception:
        pass
    yield
    _mutex().clear()
    try:
        from services import recalc_invalidation as ri
        getattr(ri, "_pending_recalculations", {}).clear()
    except Exception:
        pass


# ── C21-a: druhý požadavek během běžícího přepočtu se nezahodí ───────────────

async def test_c21_druhy_pozadavek_behem_prepoctu_se_provede_po_dobehnuti(
    client, auth_headers, test_user, fresh_engine_pool, monkeypatch
):
    fake = _FakeIob()
    _install_fake(monkeypatch, fake)
    import routers.iob as iob_router

    now = datetime.now(timezone.utc)
    prvni_od = now - timedelta(hours=2)
    druhy_od = now - timedelta(hours=6)  # dávka zapsaná dřív (pozdní sken pera)

    # 1) Běží přepočet (např. po skenu pera) — drží mutex.
    t1 = asyncio.create_task(iob_router._bg_recalculate(
        test_user.id, {"from_timestamp": prvni_od.isoformat()}))
    await asyncio.wait_for(fake.started.wait(), 5)
    assert test_user.id in _mutex()

    # 2) Mezitím přijde druhý požadavek (sync appky / druhý sken).
    resp = await client.post(
        "/api/v1/iob/recalculate",
        json={"from_timestamp": druhy_od.isoformat()},
        headers=auth_headers,
    )
    assert 200 <= resp.status_code < 300, resp.text

    # 3) První doběhne.
    fake.gate.set()
    await asyncio.wait_for(t1, 5)
    await _wait_for(lambda: len(fake.calls) >= 2)

    assert len(fake.calls) == 2, (
        "druhý požadavek během běžícího přepočtu se ZAHODIL "
        f"(odpověď {resp.json()}) — graf IOB zůstane bez pozdě zapsané dávky"
    )
    # Sloučené okno pokrývá i dřívější začátek druhého požadavku.
    assert fake.calls[1]["from_time"] <= druhy_od + timedelta(minutes=5)
    assert test_user.id not in _mutex(), "mutex musí být po doběhnutí volný"


# ── C21-b: invalidační hook (editace / smazání dávky) ────────────────────────

async def test_c21_hook_po_editaci_davky_se_behem_prepoctu_nezahodi(
    test_user, fresh_engine_pool, monkeypatch
):
    fake = _FakeIob()
    _install_fake(monkeypatch, fake)
    import routers.iob as iob_router
    from services import recalc_invalidation

    now = datetime.now(timezone.utc)
    t1 = asyncio.create_task(iob_router._bg_recalculate(
        test_user.id, {"from_timestamp": (now - timedelta(hours=1)).isoformat()}))
    await asyncio.wait_for(fake.started.wait(), 5)

    # Uživatel mezitím smaže/opraví dávku z 8:00 ⇒ hook chce přepočet od 3:00.
    hook_od = now - timedelta(hours=10)
    await asyncio.wait_for(
        recalc_invalidation._recompute_iob_window(test_user.id, hook_od), 5)

    fake.gate.set()
    await asyncio.wait_for(t1, 5)
    await _wait_for(lambda: len(fake.calls) >= 2)

    assert len(fake.calls) == 2, "přepočet po editaci dávky se zahodil (skip_mutex)"
    assert fake.calls[1]["from_time"] <= hook_od + timedelta(minutes=5)
    assert test_user.id not in _mutex()


# ── C21-c: chyba prvního přepočtu ⇒ čekající se přesto provede ───────────────

async def test_c21_chyba_prvniho_prepoctu_neblokuje_cekajici(
    client, auth_headers, test_user, fresh_engine_pool, monkeypatch
):
    fake = _FakeIob(fail_first=True)
    _install_fake(monkeypatch, fake)
    import routers.iob as iob_router

    now = datetime.now(timezone.utc)
    t1 = asyncio.create_task(iob_router._bg_recalculate(
        test_user.id, {"from_timestamp": (now - timedelta(hours=1)).isoformat()}))
    await asyncio.wait_for(fake.started.wait(), 5)

    resp = await client.post(
        "/api/v1/iob/recalculate",
        json={"from_timestamp": (now - timedelta(hours=3)).isoformat()},
        headers=auth_headers,
    )
    assert 200 <= resp.status_code < 300

    fake.gate.set()
    await asyncio.wait_for(t1, 5)  # výjimka nesmí propadnout ven
    await _wait_for(lambda: len(fake.calls) >= 2)
    assert len(fake.calls) == 2
    assert test_user.id not in _mutex()


# ── C21-d: /sync/push/ ⇒ server přepočítá IOB; chyba přepočtu ⇒ dávka uložená

def _push_body(ts: datetime) -> dict:
    return {
        "insulin_doses": [{
            "amount": 6.0,
            "insulin_type": "rapid",
            "insulin_name": "NovoRapid",
            "timestamp": ts.isoformat(),
            "source": "nfc_pen",
            "idempotency_key": str(uuid.uuid4()),
        }]
    }


async def test_c21_push_davky_spusti_prepocet_a_chyba_prepoctu_davku_neblokuje(
    client, auth_headers, test_user, db, fresh_engine_pool, monkeypatch
):
    fake = _FakeIob(block_first=False, always_fail=True)
    _install_fake(monkeypatch, fake)

    ts = datetime.now(timezone.utc) - timedelta(minutes=30)
    resp = await client.post("/api/v1/sync/push/", json=_push_body(ts),
                             headers=auth_headers)
    assert 200 <= resp.status_code < 300, resp.text
    assert resp.json()["insulin_doses"]["accepted"] == 1

    await _wait_for(lambda: len(fake.calls) >= 1)
    assert fake.calls, (
        "po uložení dávky přes /sync/push/ server přepočet IOB vůbec nespustil "
        "(graf IOB závisí jen na tom, jestli appka stihne poslat /iob/recalculate)"
    )
    # Okno přepočtu začíná nejpozději u nové dávky.
    assert fake.calls[0]["from_time"] <= ts

    # Dávka je uložená, i když přepočet spadl.
    rows = (await db.execute(select(InsulinDose).where(
        InsulinDose.user_id == test_user.id))).scalars().all()
    assert len(rows) == 1 and rows[0].amount == 6.0
    await _wait_for(lambda: test_user.id not in _mutex())
    assert test_user.id not in _mutex()


async def test_c21_selhani_naplanovani_prepoctu_davku_neblokuje(
    client, auth_headers, test_user, db, fresh_engine_pool, monkeypatch
):
    from services import recalc_invalidation

    def _boom(*a, **kw):
        raise RuntimeError("simulovaná chyba fronty přepočtu")

    monkeypatch.setattr(recalc_invalidation, "schedule_iob_recalc_after_dose_save",
                        _boom)

    ts = datetime.now(timezone.utc) - timedelta(minutes=10)
    resp = await client.post("/api/v1/sync/push/", json=_push_body(ts),
                             headers=auth_headers)
    assert 200 <= resp.status_code < 300, resp.text
    rows = (await db.execute(select(InsulinDose).where(
        InsulinDose.user_id == test_user.id))).scalars().all()
    assert len(rows) == 1


# ── C21-f: pravidelná kontrola IOB za 24 h (recalc_monitor) ─────────────────

async def _nic(*a, **kw):
    return (0, 0)


async def _nic_isf(*a, **kw):
    return 0


async def test_c21_pravidelna_kontrola_prepocita_iob_za_24h(
    test_user, fresh_engine_pool, monkeypatch
):
    fake = _FakeIob(block_first=False)
    _install_fake(monkeypatch, fake)
    import services.isf_service as isf_service
    import services.meal_auc_service as meal_auc_service
    from tasks import recalc_monitor

    monkeypatch.setattr(meal_auc_service, "run_full_historical", _nic)
    monkeypatch.setattr(isf_service, "calculate_isf_from_corrections", _nic_isf)

    pred = datetime.now(timezone.utc)
    failed = await recalc_monitor._recalc_user(test_user.id)
    assert failed == 0
    assert fake.calls, "pravidelná kontrola IOB neexistuje"
    assert fake.calls[0]["user_id"] == test_user.id
    od = fake.calls[0]["from_time"]
    assert pred - timedelta(hours=24, minutes=10) <= od <= pred - timedelta(hours=23)


async def test_c21_chyba_pravidelne_kontroly_iob_se_pocita_do_failed(
    test_user, fresh_engine_pool, monkeypatch
):
    """SECOPS15 (V1-G2) zachováno: polknutá chyba ⛔ není úspěch."""
    fake = _FakeIob(block_first=False, always_fail=True)
    _install_fake(monkeypatch, fake)
    import services.isf_service as isf_service
    import services.meal_auc_service as meal_auc_service
    from tasks import recalc_monitor

    monkeypatch.setattr(meal_auc_service, "run_full_historical", _nic)
    monkeypatch.setattr(isf_service, "calculate_isf_from_corrections", _nic_isf)

    failed = await recalc_monitor._recalc_user(test_user.id)
    assert fake.calls
    assert failed == 1


# ── C20: okno přepočtu po nových dávkách max 90 dní zpět, nikdy do budoucna ──

async def test_c20_stara_davka_1900_orizne_okno_na_90_dni(monkeypatch):
    import services.iob_service as iob_service

    fake = _FakeIob(block_first=False)
    _install_fake(monkeypatch, fake)

    pred = datetime.now(timezone.utc)
    await iob_service.recalculate_iob_since_new_doses(
        db=None, user_id=1,
        new_dose_timestamps=[datetime(1900, 1, 1, tzinfo=timezone.utc)],
    )
    assert fake.calls
    od = fake.calls[0]["from_time"]
    assert od >= pred - timedelta(days=90, minutes=10), (
        f"okno začíná {od.isoformat()} — miliony iterací na jediném workeru"
    )
    assert fake.calls[0]["to_time"] <= datetime.now(timezone.utc)


async def test_c20_davka_z_budoucnosti_neposune_okno_za_ted(monkeypatch):
    import services.iob_service as iob_service

    fake = _FakeIob(block_first=False)
    _install_fake(monkeypatch, fake)

    await iob_service.recalculate_iob_since_new_doses(
        db=None, user_id=1,
        new_dose_timestamps=[datetime.now(timezone.utc) + timedelta(days=400)],
    )
    assert fake.calls
    assert fake.calls[0]["from_time"] <= datetime.now(timezone.utc)
    assert fake.calls[0]["to_time"] <= datetime.now(timezone.utc)
