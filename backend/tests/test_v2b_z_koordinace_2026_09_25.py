"""V2b-Z — koordinační (technické) úpravy po V2b-A1, V2b-A2 a V2b-B.

⛔ Pravidla historie jídla ani výpočet dávky se tu NEMĚNÍ. Jen propojení:

1. ``utils/db_locks.SCHEDULER_LOCK_IDS``: týdenní přestavba historie
   (``meal_protocol_rebuild_monitor``, NEW16) dostala zámek č. 12 a smyčka ho
   použije (předání V2b-A2 bod 1).
2. ``POST /bolus-calculator/reevaluate-protocols`` jde přes jednotný modul
   (``meal_protocol_rebuild.prehodnot_protokoly`` → ``vyhodnot_protokol``,
   pravidla C03 / Q3 c A): ``reset_all`` už nepřepočítá úspěch z uložených
   metrik bez kontroly pokrytí CGM a „nelze posoudit" se nevrací do fronty
   (otázka V2b-A2 č. 1, upozornění V2b-A1).
3. ``meal_protocol_service.backfill_protocols`` (nikdo ho nevolá) je tenká
   delegace na modul přestavby (předání V2b-A2 bod 2).
4. ``recalc_invalidation``: po přepočtu IOB timeline se historie jídel
   přestaví znovu, aby ``iob_before`` nebyl ze staré timeline (předání
   V2b-A2 bod 3). ⛔ Q13 A: chyba přestavby nic neshodí.
5. ``GET /foods/{id}`` nese příznaky katalogu (předání V2b-B bod 1).
6. ``evaluate_pending_outcomes``: stabilní řazení + posun ⇒ neopakuje se
   pořád stejná dvacítka (upozornění V2b-A1).

⭐ Testy s ⭐ na kódu před úpravou SPADLY (záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V2b-Z.md``).
"""
from __future__ import annotations

import asyncio
import types
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import func, select

import services.meal_protocol_service as mps
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.iob_timeline import IOBTimeline
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.public_food import PublicFood


# ── pomůcky ────────────────────────────────────────────────────────────────

def _ted() -> datetime:
    return datetime.now(timezone.utc)


def _obed(dni_zpet: int = 2) -> datetime:
    return (_ted() - timedelta(days=dni_zpet)).replace(
        hour=12, minute=0, second=0, microsecond=0)


async def _jidlo(db, uid, meal, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _davka(db, uid, amount, ts, meal_event_id=None) -> InsulinDose:
    d = InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id,
    )
    db.add(d)
    await db.flush()
    return d


def _cgm(db, uid, t, od_min=0, do_min=240, hodnota=6.5):
    for m in range(od_min, do_min + 1, 5):
        db.add(GlucoseReading(
            user_id=uid, value=hodnota, timestamp=t + timedelta(minutes=m),
            source="dexcom_g7", idempotency_key=str(uuid.uuid4()),
        ))


async def _protokol(db, me_id) -> MealProtocol | None:
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .execution_options(populate_existing=True)
    )).scalars().first()


class _Tovarna:
    """Náhrada ``AsyncSessionLocal`` — vrací testovací session (nezavírá ji)."""

    def __init__(self, db):
        self.db = db

    def __call__(self):
        return self

    async def __aenter__(self):
        return self.db

    async def __aexit__(self, *a):
        return False


@pytest.fixture(autouse=True)
def _cisty_posun():
    """Posun fronty (úkol 6) je stav procesu ⇒ mezi testy vynulovat."""
    posun = getattr(mps, "_posun_cekajicich", None)
    if posun is not None:
        posun.clear()
    yield
    if posun is not None:
        posun.clear()


# ═══════════════════════════════════════════════════════════════════════════
# 1) Zámek týdenní přestavby
# ═══════════════════════════════════════════════════════════════════════════

def test_zamek_tydenni_prestavby_ma_cislo_12_a_je_jedinecny():
    """⭐ Předání V2b-A2 bod 1: číslo 12 (další volné), čísla unikátní."""
    from tasks.task_registry import TASK_MEAL_PROTOCOL_REBUILD
    from utils.db_locks import SCHEDULER_LOCK_IDS

    assert SCHEDULER_LOCK_IDS.get(TASK_MEAL_PROTOCOL_REBUILD) == 12
    assert len(set(SCHEDULER_LOCK_IDS.values())) == len(SCHEDULER_LOCK_IDS)


@pytest.mark.asyncio
async def test_smycka_tydenni_prestavby_bere_zamek(monkeypatch):
    """⭐ Smyčka úlohy si před tikem vezme ``scheduler_lock`` (S-01).
    Před úpravou úloha číslo neměla ⇒ běžela bez zámku."""
    import utils.db_locks as locks
    from tasks import meal_protocol_rebuild_monitor as mon

    zamky: list[str] = []
    tiky: list[int] = []

    @asynccontextmanager
    async def _zamek(name):
        zamky.append(name)
        yield True

    async def _tik(*a, **k):
        tiky.append(1)
        return 0

    async def _spi(*a, **k):
        return None

    stop = iter([False, True])
    monkeypatch.setattr(locks, "scheduler_lock", _zamek)
    monkeypatch.setattr(mon, "jeden_tik", _tik)
    monkeypatch.setattr(mon, "scheduler_sleep", _spi)
    monkeypatch.setattr(mon, "scheduler_stopping", lambda: next(stop))

    await mon.schedule_meal_protocol_rebuild_monitor()
    assert zamky == [mon.TASK_NAME]
    assert tiky == [1]


# ═══════════════════════════════════════════════════════════════════════════
# 2) POST /bolus-calculator/reevaluate-protocols — pravidla C03
# ═══════════════════════════════════════════════════════════════════════════

URL_PREHODNOTIT = "/api/v1/bolus-calculator/reevaluate-protocols"


async def _stary_uspech_z_20_minut(db, uid, meal):
    """Protokol vyhodnocený STARÝMI pravidly: pizza 19:00, senzor vypadl
    19:20 (jen 20 min dat), přesto „úspěch" s metrikami (TIR 100 %).
    Podle C03 (≥ 70 % okna, díra ≤ 30 min) ⇒ „nelze posoudit"."""
    t = _obed(3).replace(hour=19)
    me = await _jidlo(db, uid, meal, t)
    await _davka(db, uid, 5.0, t, meal_event_id=me.id)
    await mps.build_protocol(db, uid, me.id)
    _cgm(db, uid, t, 0, 20, 6.2)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    p.success = True
    p.success_score = 95.0
    p.peak_cgm = 6.2
    p.nadir_cgm = 6.2
    p.time_in_range_pct = 100.0
    p.rescue_needed = False
    p.tar_episode = False
    p.tbr_episode = False
    await db.flush()
    return me


@pytest.mark.asyncio
async def test_reevaluate_reset_all_vyhodnoti_podle_c03(
    client, auth_headers, db, test_user, test_meal,
):
    """⭐ ``reset_all`` dřív přepočítal úspěch z uložených metrik (TIR 100 %
    ⇒ „úspěch") ⛔ bez kontroly pokrytí CGM. Teď „nelze posoudit"."""
    me = await _stary_uspech_z_20_minut(db, test_user.id, test_meal)

    r = await client.post(URL_PREHODNOTIT, params={"reset_all": "true"},
                          headers=auth_headers)
    assert r.status_code == 200, r.text
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True
    assert p.success is None, f"success={p.success} (20 min dat ⇒ nelze posoudit)"
    assert p.time_in_range_pct is None
    body = r.json()
    assert {"reset", "recalculated", "reevaluated", "mode"} <= body.keys()
    assert body["mode"] == "smart_all"


@pytest.mark.asyncio
async def test_reevaluate_reset_all_plna_krivka_zustane_uspech(
    client, auth_headers, db, test_user, test_meal,
):
    """Stráž: s plnou křivkou vyjde úspěch (kritéria M313c beze změny)."""
    t = _obed(3)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await _davka(db, test_user.id, 5.0, t, meal_event_id=me.id)
    await mps.build_protocol(db, test_user.id, me.id)
    _cgm(db, test_user.id, t)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    p.success = False  # staré vyhodnocení
    await db.flush()

    r = await client.post(URL_PREHODNOTIT, params={"reset_all": "true"},
                          headers=auth_headers)
    assert r.status_code == 200, r.text
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True and p.success is True


@pytest.mark.asyncio
async def test_reevaluate_nelze_posoudit_nevraci_do_fronty(
    client, auth_headers, db, test_user, test_meal, monkeypatch,
):
    """⭐ Výchozí ``reset_null`` dřív vrátil „nelze posoudit" (success NULL,
    vyhodnoceno) do fronty (``outcome_evaluated = False``). Teď se posoudí
    přímo a bez dat zůstane „nelze posoudit" — ve frontě nic nepřibude."""
    t = _obed(3)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await _davka(db, test_user.id, 5.0, t, meal_event_id=me.id)
    await mps.build_protocol(db, test_user.id, me.id)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    p.success = None
    await db.flush()

    ve_fronte: list[int] = []
    puvodni = mps.evaluate_pending_outcomes

    async def _spion(db_, uid):
        ve_fronte.append(int((await db_.execute(
            select(func.count(MealProtocol.id)).where(
                MealProtocol.user_id == uid,
                MealProtocol.outcome_evaluated == False,  # noqa: E712
            )
        )).scalar() or 0))
        return await puvodni(db_, uid)

    monkeypatch.setattr(mps, "evaluate_pending_outcomes", _spion)

    r = await client.post(URL_PREHODNOTIT, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert ve_fronte == [0], f"do fronty se vrátilo {ve_fronte}"
    assert r.json()["reset"] == 0
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True and p.success is None


@pytest.mark.asyncio
async def test_reevaluate_nelze_posoudit_s_dorazenymi_daty_se_vyhodnoti(
    client, auth_headers, db, test_user, test_meal,
):
    """Stráž: data dorazila později (Libre historie) ⇒ přímé posouzení
    „nelze posoudit" změní na výsledek."""
    t = _obed(3)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await _davka(db, test_user.id, 5.0, t, meal_event_id=me.id)
    await mps.build_protocol(db, test_user.id, me.id)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    p.success = None
    _cgm(db, test_user.id, t)
    await db.flush()

    r = await client.post(URL_PREHODNOTIT, headers=auth_headers)
    assert r.status_code == 200, r.text
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True and p.success is True


# ═══════════════════════════════════════════════════════════════════════════
# 3) backfill_protocols = delegace na modul přestavby
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_backfill_protocols_jde_pres_prestavbu(db, test_user, test_meal):
    """⭐ Dřív ``backfill_protocols`` nechal staré vyhodnocení (neresetoval
    ``outcome_evaluated``). Teď jde přes modul přestavby ⇒ přehodnotí."""
    t = _obed(5)
    me = await _jidlo(db, test_user.id, test_meal, t)
    await mps.build_protocol(db, test_user.id, me.id)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    p.success = False  # staré vyhodnocení
    await _davka(db, test_user.id, 6.0, t + timedelta(minutes=10), meal_event_id=me.id)
    _cgm(db, test_user.id, t)
    await db.flush()

    v = await mps.backfill_protocols(db, test_user.id, days=30)
    assert v["status"] == "completed"
    assert v["protocols_created"] >= 1
    p = await _protokol(db, me.id)
    assert [a["amount"] for a in p.actions
            if a.get("type") == "bolus" and a.get("linked_to") == "this_meal"] == [6.0]
    assert p.outcome_evaluated is True and p.success is True, (
        f"staré vyhodnocení zůstalo: success={p.success}")
    assert "errors" in v


# ═══════════════════════════════════════════════════════════════════════════
# 4) Přestavba historie PO přepočtu IOB timeline
# ═══════════════════════════════════════════════════════════════════════════

async def _scenar_predstrik(db, uid, meal):
    """Oběd 12:00, korekce 3 U v 11:30 (NEpřiřazená). Protokol vznikl, když
    timeline v 12:00 ještě dávku neznala (IOB 0,0) ⇒ ``iob_before`` 0,0.
    Druhé jídlo 13:00 protokol nemá (zakládá ho jen inline cesta).

    🔁 V2c-Z (O54 b, majitel *„O49–O54 dle doporučení"*): původně tu byl
    PŘEDSTŘIK 3 U přiřazený k obědu. Podle O54 se vlastní dávka jídla do
    „IOB před jídlem" nepočítá ani z časové osy ⇒ s ní by ``iob_before``
    zůstal 0,0 i po přepočtu a test by neměřil, co má (přestavbu PO přepočtu
    IOB). Proto cizí (nepřiřazená) dávka — záměr testu beze změny."""
    t = _obed(2)
    me = await _jidlo(db, uid, meal, t)
    davka_ts = t - timedelta(minutes=30)
    await _davka(db, uid, 3.0, davka_ts)
    bod = IOBTimeline(user_id=uid, timestamp=t, iob_value=0.0,
                      calculation_basis="pen_scan")
    db.add(bod)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    assert (await _protokol(db, me.id)).iob_before == 0.0
    druhe = await _jidlo(db, uid, meal, t + timedelta(hours=1))
    return me, druhe, davka_ts, bod


def _podvrhni_prepocet(monkeypatch, db, bod, poradi):
    """Přepočet IOB = timeline v 12:00 nově 2,5 U (dávka 11:30)."""
    from services import recalc_invalidation as ri

    async def _prepocet(user_id, **kw):
        poradi.append("iob")
        bod.iob_value = 2.5
        await db.flush()
        return True

    monkeypatch.setattr(ri, "_execute_iob_job", _prepocet)
    monkeypatch.setattr("database.AsyncSessionLocal", _Tovarna(db))


@pytest.mark.asyncio
async def test_po_prepoctu_iob_se_historie_prestavi_ulozeni_davky(
    db, test_user, test_meal, monkeypatch,
):
    """⭐ Uložení dávky (``schedule_iob_recalc_after_dose_save``): po
    přepočtu IOB má protokol oběda ``iob_before`` z NOVÉ timeline (2,5).
    Dřív zůstal 0,0 až do týdenní úlohy. Jídlo bez protokolu se na pozadí
    ⛔ nezakládá (souběh ⇒ duplicitní protokol)."""
    from services import recalc_invalidation as ri

    me, druhe, davka_ts, bod = await _scenar_predstrik(db, test_user.id, test_meal)
    poradi: list[str] = []
    _podvrhni_prepocet(monkeypatch, db, bod, poradi)

    ulohy = []

    def _create_task(coro):
        ulohy.append(coro)
        return None

    monkeypatch.setattr(ri, "asyncio", types.SimpleNamespace(
        create_task=_create_task, sleep=asyncio.sleep,
        CancelledError=asyncio.CancelledError,
    ))
    ri.schedule_iob_recalc_after_dose_save(test_user.id, [davka_ts])
    assert len(ulohy) == 1
    await ulohy[0]

    assert poradi == ["iob"]
    p = await _protokol(db, me.id)
    assert p.iob_before == 2.5, f"iob_before={p.iob_before} (stará timeline)"
    assert p.iob_cluster_bucket == "high"
    assert await _protokol(db, druhe.id) is None


@pytest.mark.asyncio
async def test_po_prepoctu_iob_se_historie_prestavi_oprava_davky(
    db, test_user, test_meal, monkeypatch,
):
    """⭐ Oprava / smazání dávky (``invalidate_after_dose_mutation``)."""
    from services import recalc_invalidation as ri

    me, _druhe, davka_ts, bod = await _scenar_predstrik(db, test_user.id, test_meal)
    poradi: list[str] = []
    _podvrhni_prepocet(monkeypatch, db, bod, poradi)

    async def _jidla(uid):
        poradi.append("jidla")

    async def _isf(uid):
        poradi.append("isf")

    monkeypatch.setattr(ri, "_recalc_meals", _jidla)
    monkeypatch.setattr(ri, "_recalc_isf", _isf)

    await ri.invalidate_after_dose_mutation(test_user.id, davka_ts, None, recompute_iob=True)
    assert poradi == ["iob", "jidla", "isf"]
    assert (await _protokol(db, me.id)).iob_before == 2.5


@pytest.mark.asyncio
async def test_chyba_prestavby_po_iob_nic_neshodi(db, test_user, monkeypatch):
    """Q13 A: chyba přestavby (např. DB pryč) ⛔ neshodí přepočet ani
    navazné kroky; stav přepočtu zůstává „done"."""
    from services import recalc_invalidation as ri

    async def _prepocet(user_id, **kw):
        return True

    class _Rozbita:
        def __call__(self):
            raise RuntimeError("DB pryč")

    kroky: list[str] = []

    async def _jidla(uid):
        kroky.append("jidla")

    async def _isf(uid):
        kroky.append("isf")

    monkeypatch.setattr(ri, "_execute_iob_job", _prepocet)
    monkeypatch.setattr("database.AsyncSessionLocal", _Rozbita())
    monkeypatch.setattr(ri, "_recalc_meals", _jidla)
    monkeypatch.setattr(ri, "_recalc_isf", _isf)

    ts = _ted() - timedelta(hours=1)
    prepocet = getattr(ri, "_prepocet_po_ulozeni_davek", None)
    if prepocet is not None:
        assert await prepocet(test_user.id, [ts]) == "done"
    await ri.invalidate_after_dose_mutation(test_user.id, ts, None, recompute_iob=True)
    assert kroky == ["jidla", "isf"]


# ═══════════════════════════════════════════════════════════════════════════
# 5) GET /foods/{id} nese příznaky katalogu
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_food_by_id_nese_priznaky_katalogu(client, db):
    """⭐ Předání V2b-B bod 1: stejný výstup jako hledání a sken."""
    food = PublicFood(name="Rice, white (V2b-Z)", source="usda", source_id="v2bz-1",
                      carbs_per_100g=28.0, last_fetched_at=_ted())
    db.add(food)
    await db.flush()

    r = await client.get(f"/api/v1/foods/{food.id}")
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["carbs_per_100g"] == 28.0  # číslo beze změny
    assert d["carbs_include_fiber"] is True
    assert d["carbs_note"]
    assert d["needs_refresh"] is False


# ═══════════════════════════════════════════════════════════════════════════
# 6) evaluate_pending_outcomes — řazení a posun
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_evaluate_pending_neopakuje_stejnou_dvacitku(db, test_user, test_meal):
    """⭐ 20 starších protokolů (10–16 h) čeká na data (< 24 h, bez CGM),
    2 novější (5 a 6 h) mají plnou křivku. Dřív (bez ``ORDER BY``) se
    vybírala pořád stejná dvacítka ⇒ ty dva se nevyhodnotily nikdy.
    Teď nejstarší první + posun ⇒ druhé volání vyhodnotí zbylé dva."""
    uid = test_user.id
    cekajici = []
    for i in range(20):
        t = (_ted() - timedelta(hours=16) + timedelta(minutes=20 * i)).replace(microsecond=0)
        me = await _jidlo(db, uid, test_meal, t)
        await mps.build_protocol(db, uid, me.id)
        cekajici.append(me)
    s_daty = []
    for h in (6, 5):
        t = (_ted() - timedelta(hours=h)).replace(microsecond=0)
        me = await _jidlo(db, uid, test_meal, t)
        await mps.build_protocol(db, uid, me.id)
        _cgm(db, uid, t)
        s_daty.append(me)
    await db.flush()

    await mps.evaluate_pending_outcomes(db, uid)
    await mps.evaluate_pending_outcomes(db, uid)

    for me in s_daty:
        p = await _protokol(db, me.id)
        assert p.outcome_evaluated is True and p.success is True, (
            f"protokol {me.timestamp} se nevyhodnotil (stejná dvacítka)")
    for me in cekajici:
        assert (await _protokol(db, me.id)).outcome_evaluated is False  # čeká dál


@pytest.mark.asyncio
async def test_evaluate_pending_nejstarsi_prvni(db, test_user, test_meal):
    """⭐ Stabilní řazení: při víc než 20 čekajících se vyhodnotí nejdřív
    nejstarší (starší než 24 h ⇒ „nelze posoudit" nebo výsledek)."""
    uid = test_user.id
    novejsi = []
    for i in range(20):
        t = (_ted() - timedelta(hours=10) + timedelta(minutes=10 * i)).replace(microsecond=0)
        me = await _jidlo(db, uid, test_meal, t)
        await mps.build_protocol(db, uid, me.id)
        novejsi.append(me)
    t_stare = _obed(3)
    stare = await _jidlo(db, uid, test_meal, t_stare)
    await mps.build_protocol(db, uid, stare.id)
    _cgm(db, uid, t_stare)
    await db.flush()

    await mps.evaluate_pending_outcomes(db, uid)
    p = await _protokol(db, stare.id)
    assert p.outcome_evaluated is True and p.success is True
