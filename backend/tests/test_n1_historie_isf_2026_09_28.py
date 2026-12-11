"""N1 (28. 9. 2026) — konzistence historie jídel a ISF.

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/overeni-nezavisle/PLAN.md,
sekce 2b): 🗣️ *„Ano, vše dle doporučení“* ⇒
* **Q-A1 B** (CL-NEW-01) — přestavba po dávce zasáhne jídla v celé době
  působení inzulinu (max DIA), ne jen +90 min;
* **Q-A2 A** (CL-NEW-02) — po zápisu / opravě / smazání léčby hypa hned
  přepočet ISF (úzké okno) + přestavba jídel v okně;
* **Q-A3 A** (SO-CL-01) — reset vyhodnocení uložit spolu s novými vstupy;
* **Q-A4 A** (SO-CL-02 + K4) — po založení jídla (create, duplicate,
  /sync/push) přestavět sousedy ±4 h a přepočítat ISF (úzké okno);
* **Q-A5 A** (CL-NEW-05) — pokrytí ISF = sjednocení ±2,5 min kolem bodů;
  **Q-A5b B** — žádné nové pravidlo díry;
* **Q-A6 A** (K1) — přepočet ISF/jídel při obsazeném zámku se ⛔ nezahodí,
  zapamatuje se a provede po uvolnění (jako IOB C21);
* **Q-A8 A** (K3) — po přiřazení dávky v ``confirm_suggestion`` přestavba.

⚖️ Doktrína: vzorec návrhu, prahy ani ISF matematika se ⛔ nemění — testy
hlídají JEN to, KDY/CO se přepočítá, a metodu pokrytí (schváleno Q-A5 A).

⭐ Každý test označený ⭐ na kódu PŘED opravou SPADL (viz záznam N1).
Čísla jsou testovací, ne doporučení dávky.
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import func, select

import services.insulin_service as insulin_service_mod
import services.meal_event_service as meal_event_service_mod
import services.meal_protocol_service as mps
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.isf_estimate import ISFKorekce
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile
from services import isf_service
from services import meal_protocol_rebuild as mpr
from services import recalc_invalidation as ri

URL_DAVKY = "/api/v1/insulin/doses/"
URL_JIDLA = "/api/v1/meal-events/"
URL_ZACHRANA = "/api/v1/rescue"


# ── pomůcky ────────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def _bez_prepoctu_na_pozadi(monkeypatch):
    """Přepočty IOB/AUC/ISF na pozadí (vlastní session) testovací transakci
    nevidí ⇒ ztlumit (jako test_prestavba_historie). Testy, které hook
    ověřují, si ho samy nahradí zapisovačem."""
    import routers.insulin as rins

    async def _nic(*a, **k):
        return None

    monkeypatch.setattr(rins, "invalidate_after_dose_mutation", _nic, raising=False)
    monkeypatch.setattr(insulin_service_mod, "invalidate_after_dose_mutation", _nic,
                        raising=False)
    monkeypatch.setattr(meal_event_service_mod, "invalidate_after_meal_change", _nic,
                        raising=False)
    monkeypatch.setattr(ri, "schedule_iob_recalc_after_dose_save",
                        lambda *a, **k: None, raising=False)
    monkeypatch.setattr(ri, "invalidate_after_meal_change", _nic, raising=False)
    monkeypatch.setattr(ri, "naplanuj_po_zmene_zachrany", lambda *a, **k: None,
                        raising=False)
    # K1: čisté stavy fronty mezi testy
    for jmeno in ("_pending_isf", "_pending_meals", "_isf_worker", "_meals_worker"):
        stav = getattr(ri, jmeno, None)
        if stav is not None:
            stav.clear()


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


def _obed(dni_zpet: int = 1) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=12, minute=0, second=0, microsecond=0)


def _polozka(amount, ts, key=None, **kw) -> dict:
    return {
        "amount": amount, "insulin_type": "rapid", "insulin_name": "NovoRapid",
        "timestamp": ts.isoformat(), "source": "novopen6",
        "idempotency_key": key or str(uuid.uuid4()), **kw,
    }


async def _jidlo(db, uid, meal, ts, porce=1.0) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id if meal else None,
        meal_name_snapshot=meal.name if meal else "Jídlo",
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=porce, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _davka(db, uid, ts, jednotek, **kw) -> InsulinDose:
    d = InsulinDose(
        user_id=uid, amount=jednotek, insulin_type="rapid",
        insulin_name="NovoRapid", timestamp=ts, source="novopen6",
        idempotency_key=str(uuid.uuid4()), **kw,
    )
    db.add(d)
    await db.flush()
    return d


async def _protokol(db, me_id):
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .order_by(MealProtocol.id.desc())
        .execution_options(populate_existing=True)
    )).scalars().first()


def _vlastni(p) -> list[float]:
    return [a["amount"] for a in (p.actions or [])
            if a.get("type") == "bolus" and a.get("linked_to") == "this_meal"]


async def _cgm_v_cili(db, uid, t, hodnota=6.5):
    """Plná 5min křivka 0–240 min v cíli ⇒ vyhodnotitelné a úspěšné jídlo."""
    for m in range(0, 241, 5):
        db.add(GlucoseReading(
            user_id=uid, value=hodnota, timestamp=t + timedelta(minutes=m),
            source="dexcom_share", idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()


def _pokles_3h(start=12.0, konec=8.0):
    """Hodnota v minutě ``m`` od začátku řady (30 min před korekcí):
    30 min rovně, pak lineárně na ``konec`` za 3 h, pak rovně."""
    def f(m):
        m = m - 30
        if m <= 0:
            return start
        if m >= 180:
            return konec
        return start - (start - konec) * m / 180
    return f


async def _cgm_rada(db, uid, od, do, f, *, krok_s=300, jitter_s=0, source="dexcom_g7"):
    """CGM řada po ``krok_s`` sekundách; ``jitter_s`` = střídavě +/− sekundy
    (sudý bod +, lichý −) — sekundový posun měření Dexcomu (CL-NEW-05)."""
    k = 0
    t = od
    while t <= do:
        posun = timedelta(seconds=(jitter_s if k % 2 == 0 else -jitter_s))
        ts = t + posun
        db.add(GlucoseReading(
            user_id=uid, value=round(f((t - od).total_seconds() / 60), 3),
            timestamp=ts, source=source, idempotency_key=str(uuid.uuid4()),
        ))
        k += 1
        t += timedelta(seconds=krok_s)
    await db.flush()


async def _profil(db, uid, tz="Europe/Prague"):
    existuje = (await db.execute(
        select(UserProfile).where(UserProfile.user_id == uid))).scalar_one_or_none()
    if existuje is None:
        db.add(UserProfile(user_id=uid, timezone=tz))
        await db.flush()


async def _korekci_v_tabulce(db, uid) -> int:
    return int((await db.execute(select(func.count()).select_from(ISFKorekce).where(
        ISFKorekce.user_id == uid))).scalar() or 0)


async def _cista_korekce(db, uid) -> datetime:
    """Čistá korekce 3 U před 2 dny (žádné jídlo, plný Dexcom, pokles 12 → 8)
    ⇒ po přepočtu je v ``isf_korekce``."""
    await _profil(db, uid)
    t0 = (datetime.now(timezone.utc) - timedelta(days=2)).replace(second=0, microsecond=0)
    await _davka(db, uid, t0, 3.0)
    await _cgm_rada(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4),
                    _pokles_3h(12.0, 8.0))
    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _korekci_v_tabulce(db, uid) == 1, "sanity: čistá korekce se započte"
    return t0


# ═══════════════════════════════════════════════════════════════════════════
# SO-CL-01 (Q-A3 A) — chyba vyhodnocení nenechá novou dávku se starým úspěchem
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_so_cl_01_chyba_vyhodnoceni_necha_jidlo_cekat(db, test_user, test_meal, monkeypatch):
    """⭐ Oběd 4 U vyhodnocený jako úspěšný; dávka opravena na 8 U; přestavba
    sestaví nový protokol, ale vyhodnocení spadne (přechodná chyba DB).
    Po opravě: protokol má 8 U A je „nevyhodnoceno“ (mimo historii, hodinová
    úloha ho dožene). Dnes: 8 U + starý úspěch ⇒ nevyhodnocená dávka v historii."""
    uid = test_user.id
    t = _obed(1)
    me = await _jidlo(db, uid, test_meal, t)
    me_id = me.id
    await _cgm_v_cili(db, uid, t)
    d = await _davka(db, uid, t + timedelta(minutes=5), 4.0, meal_event_id=me_id)
    await mps.build_protocol(db, uid, me_id)
    p = await _protokol(db, me_id)
    assert await mps.vyhodnot_protokol(db, uid, p) == mps.USPECH
    await db.commit()
    assert mps.je_uspesne_podani(await _protokol(db, me_id))

    d.amount = 8.0
    await db.commit()

    puvodni = mps.vyhodnot_protokol

    async def _boom(*a, **k):
        raise RuntimeError("přechodná chyba DB při vyhodnocení")

    monkeypatch.setattr(mps, "vyhodnot_protokol", _boom)
    v = await mpr.prestav_jidla(db, uid, [me_id])
    assert v.chyb == 1

    p = await _protokol(db, me_id)
    assert _vlastni(p) == [8.0], "nové vstupy (8 U) jsou uložené"
    assert p.outcome_evaluated is False and p.success is None, (
        "nová dávka nesmí zůstat se starým „úspěšné“ — dnes True/True"
    )
    assert not mps.je_uspesne_podani(p)

    # Po odeznění chyby ho vyhodnocení dožene.
    monkeypatch.setattr(mps, "vyhodnot_protokol", puvodni)
    assert await mpr.vyhodnot_cekajici(db, uid) >= 1
    p = await _protokol(db, me_id)
    assert p.outcome_evaluated is True and p.success is True


@pytest.mark.asyncio
async def test_so_cl_01_bez_chyby_prestavba_vyhodnoti_jako_driv(db, test_user, test_meal):
    """Kontrola: bez chyby přestavba dál sestaví A vyhodnotí (beze změny)."""
    uid = test_user.id
    t = _obed(1)
    me = await _jidlo(db, uid, test_meal, t)
    await _cgm_v_cili(db, uid, t)
    await _davka(db, uid, t + timedelta(minutes=5), 6.0, meal_event_id=me.id)
    v = await mpr.prestav_jidla(db, uid, [me.id])
    assert v.prestaveno == 1 and v.vyhodnoceno == 1 and v.chyb == 0
    p = await _protokol(db, me.id)
    assert _vlastni(p) == [6.0] and p.outcome_evaluated is True and p.success is True


# ═══════════════════════════════════════════════════════════════════════════
# K1 (Q-A6 A) — přepočet ISF / jídel při obsazeném zámku se nezahodí
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_k1_isf_pri_obsazenem_zamku_probehne_po_uvolneni(db, fresh_engine_pool, monkeypatch):
    """⭐ Zámek ISF drží jiný běh (12h úloha / ruční přepočet). Požadavek po
    změně dat se dnes jen zaloguje „skip_locked“ a ZAHODÍ. Po opravě počká
    a po uvolnění zámku přepočet provede (právě jednou)."""
    import database
    from utils.db_locks import LOCK_CLASS_ISF_RECALC, user_recalc_lock

    volano = []

    async def _calc(db=None, user_id=None, from_time=None, to_time=None):
        volano.append((user_id, from_time, to_time))
        return 0

    monkeypatch.setattr(isf_service, "calculate_isf_from_corrections", _calc)
    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(None))
    monkeypatch.setattr(ri, "ZAMEK_KROK_S", 0.05, raising=False)
    uid = 912_345

    async with user_recalc_lock(uid, LOCK_CLASS_ISF_RECALC) as got:
        assert got
        task = asyncio.create_task(ri._recalc_isf(uid))
        await asyncio.sleep(0.3)
        assert volano == [], "dokud zámek drží jiný běh, nepočítá se"
    await asyncio.wait_for(task, 10)
    assert len(volano) == 1, "po uvolnění zámku se přepočet provede (dnes 0)"


@pytest.mark.asyncio
async def test_k1_jidla_pri_obsazenem_zamku_probehnou_po_uvolneni(db, fresh_engine_pool, monkeypatch):
    """⭐ Totéž pro přepočet AUC jídel (meal advisory lock)."""
    import database
    from services import meal_auc_service
    from utils.db_locks import LOCK_CLASS_MEAL_RECALC, user_recalc_lock

    volano = []

    async def _full(db, user_id):
        volano.append(user_id)
        return 0, 0

    monkeypatch.setattr(meal_auc_service, "run_full_historical", _full)
    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(None))
    monkeypatch.setattr(ri, "ZAMEK_KROK_S", 0.05, raising=False)
    uid = 912_346

    async with user_recalc_lock(uid, LOCK_CLASS_MEAL_RECALC) as got:
        assert got
        task = asyncio.create_task(ri._recalc_meals(uid))
        await asyncio.sleep(0.3)
        assert volano == []
    await asyncio.wait_for(task, 10)
    assert volano == [uid]


@pytest.mark.asyncio
async def test_k1_pozadavky_behem_behu_se_slouci_do_jednoho(db, fresh_engine_pool, monkeypatch):
    """⭐ Během běžícího přepočtu přijdou dva požadavky (úzká okna) ⇒ provede
    se ještě JEDEN další běh se sloučeným oknem (ne dva, ne žádný)."""
    import database

    volano = []
    pust = asyncio.Event()

    async def _calc(db=None, user_id=None, from_time=None, to_time=None):
        volano.append((from_time, to_time))
        if len(volano) == 1:
            await pust.wait()
        return 0

    monkeypatch.setattr(isf_service, "calculate_isf_from_corrections", _calc)
    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(None))
    monkeypatch.setattr(ri, "ZAMEK_KROK_S", 0.05, raising=False)
    uid = 912_347
    now = datetime.now(timezone.utc)
    a1, a2 = now - timedelta(days=5), now - timedelta(days=5, hours=-2)
    b1, b2 = now - timedelta(days=3), now - timedelta(days=3, hours=-1)

    prvni = asyncio.create_task(ri._recalc_isf(uid))
    await asyncio.sleep(0.2)
    await asyncio.wait_for(ri._recalc_isf(uid, a1, a2), 2)   # jen zařadí
    await asyncio.wait_for(ri._recalc_isf(uid, b1, b2), 2)   # jen zařadí
    pust.set()
    await asyncio.wait_for(prvni, 10)
    assert len(volano) == 2, volano
    assert volano[0] == (None, None)
    assert volano[1] == (a1, b2), "sloučené okno = nejdřívější začátek, nejpozdější konec"


# ═══════════════════════════════════════════════════════════════════════════
# CL-NEW-01 (Q-A1 B) — dávka zasáhne jídla v celé době působení inzulinu
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_cl_new_01_meze_okna_davky(db, test_user):
    """⭐ Dávka v T: jídla v [T − 240 min, T + max DIA (300 min)]. Dnes jen do
    T + 90 min ⇒ jídlo T + 120 min nevybráno."""
    uid = test_user.id
    t = _obed(1)
    pred = await _jidlo(db, uid, None, t - timedelta(minutes=240))
    za_2h = await _jidlo(db, uid, None, t + timedelta(minutes=120))
    za_5h = await _jidlo(db, uid, None, t + timedelta(minutes=300))
    moc = await _jidlo(db, uid, None, t + timedelta(minutes=301))
    ids = await mpr.jidla_zasazena_davkou(db, uid, [t])
    assert pred.id in ids
    assert za_2h.id in ids, "IOB dávky v čase svačiny mění její IOB skupinu"
    assert za_5h.id in ids
    assert moc.id not in ids


@pytest.mark.asyncio
async def test_cl_new_01_obed_8u_svacina_14_00_skupina_iob(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Modelová situace Q-A1: oběd 12:00, svačina 14:00 zapsaná dřív, pero
    (8 U ve 12:00) naskenované až potom. Svačina má v historii IOB skupinu
    „high“ (~3,3 U v těle). Dnes zůstane „low“ až do týdenní přestavby.
    Zrcadlově: smazání dávky ⇒ zpět „low“."""
    uid = test_user.id
    t = _obed(1)
    await _jidlo(db, uid, test_meal, t)
    svacina = await _jidlo(db, uid, test_meal, t + timedelta(hours=2))
    sv_id = svacina.id
    await mps.build_protocol(db, uid, sv_id)
    assert (await _protokol(db, sv_id)).iob_cluster_bucket == "low"

    k = str(uuid.uuid4())
    r = await client.post(URL_DAVKY, json={"doses": [_polozka(8.0, t, k)]},
                          headers=auth_headers)
    assert r.status_code == 201, r.text
    p = await _protokol(db, sv_id)
    assert p.iob_cluster_bucket == "high", (
        f"svačina 2 h po 8 U má IOB ~3 U ⇒ high (dnes {p.iob_cluster_bucket})"
    )

    d_id = (await db.execute(select(InsulinDose.id).where(
        InsulinDose.idempotency_key == k))).scalar_one()
    r = await client.delete(f"{URL_DAVKY}{d_id}", headers=auth_headers)
    assert r.status_code == 204, r.text
    assert (await _protokol(db, sv_id)).iob_cluster_bucket == "low"


# ═══════════════════════════════════════════════════════════════════════════
# SO-CL-02 + K4 (Q-A4 A) — nové jídlo přestaví sousedy a přepočítá ISF
# ═══════════════════════════════════════════════════════════════════════════

async def _uspesny_obed(db, uid, meal, t):
    """Oběd v t s vlastní dávkou 6 U, vyhodnocený úspěšný (samostatný)."""
    a = await _jidlo(db, uid, meal, t)
    await _cgm_v_cili(db, uid, t)
    await _davka(db, uid, t + timedelta(minutes=5), 6.0, meal_event_id=a.id)
    await mpr.prestav_jidla(db, uid, [a.id])
    p = await _protokol(db, a.id)
    assert mps.je_uspesne_podani(p) and p.shared_bolus is False
    return a.id


@pytest.mark.asyncio
async def test_so_cl_02_dezert_12_10_vyradi_obed_ze_samostatnych(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Modelová situace Q-A4: oběd 12:00 + dávka, dezert 12:10 dopsaný
    později (POST /meal-events). Jedna dávka pokryla obě ⇒ oběd je sdílený
    bolus a do „úspěšných samostatných“ nepatří. Dnes zůstane samostatný."""
    uid = test_user.id
    t = _obed(1)
    a_id = await _uspesny_obed(db, uid, test_meal, t)
    r = await client.post(URL_JIDLA, json={
        "meal_id": test_meal.id, "timestamp": (t + timedelta(minutes=10)).isoformat(),
        "portion_value": 1.0, "portion_unit": "porce", "source": "mobile",
    }, headers=auth_headers)
    assert r.status_code == 201, r.text
    p = await _protokol(db, a_id)
    assert p.shared_bolus is True, "oběd musí vidět dezert (±15 min)"
    assert not mps.je_uspesne_podani(p)


@pytest.mark.asyncio
async def test_so_cl_02_sync_push_dezertu_vyradi_obed(
    client, auth_headers, db, test_user, test_meal
):
    """⭐ Totéž přes /sync/push (mobil posílá jídla dávkově)."""
    uid = test_user.id
    t = _obed(1)
    a_id = await _uspesny_obed(db, uid, test_meal, t)
    r = await client.post("/api/v1/sync/push/", json={
        "meal_events": [{
            "meal_id": test_meal.id, "idempotency_key": str(uuid.uuid4()),
            "timestamp": (t + timedelta(minutes=10)).isoformat(), "portion_value": 1.0,
            "portion_unit": "porce", "source": "mobile",
        }],
    }, headers=auth_headers)
    assert r.status_code in (200, 201), r.text
    p = await _protokol(db, a_id)
    assert p.shared_bolus is True and not mps.je_uspesne_podani(p)


@pytest.mark.asyncio
async def test_so_cl_02_duplicate_prestavi_souseda(client, auth_headers, db, test_user, test_meal):
    """⭐ „Zopakovat jídlo“ (čas = teď) vedle jídla před 5 min ⇒ starší jídlo
    má sdílený bolus. Dnes se přestaví jen duplikát."""
    uid = test_user.id
    a = await _jidlo(db, uid, test_meal, datetime.now(timezone.utc) - timedelta(minutes=5))
    a_id = a.id
    await mps.build_protocol(db, uid, a_id)
    assert (await _protokol(db, a_id)).shared_bolus is False
    r = await client.post(f"{URL_JIDLA}{a_id}/duplicate", headers=auth_headers)
    assert r.status_code == 201, r.text
    assert (await _protokol(db, a_id)).shared_bolus is True


@pytest.mark.asyncio
async def test_k4_create_duplicate_a_push_spusti_prepocet_isf(
    client, auth_headers, db, test_user, test_meal, monkeypatch
):
    """⭐ Založení jídla (create, duplicate, /sync/push) spustí po commitu
    invalidaci meal AUC + ISF s časem jídla (úzké okno ISF). Dnes ji volá
    jen úprava a smazání jídla."""
    volani = []

    async def _zapis(user_id, *a, **k):
        volani.append((user_id, a, k))

    monkeypatch.setattr(meal_event_service_mod, "invalidate_after_meal_change", _zapis)
    monkeypatch.setattr(ri, "invalidate_after_meal_change", _zapis)
    uid = test_user.id
    t = _obed(1)

    r = await client.post(URL_JIDLA, json={
        "meal_id": test_meal.id, "timestamp": t.isoformat(),
        "portion_value": 1.0, "portion_unit": "porce", "source": "mobile",
    }, headers=auth_headers)
    assert r.status_code == 201, r.text
    r = await client.post(f"{URL_JIDLA}{r.json()['id']}/duplicate", headers=auth_headers)
    assert r.status_code == 201, r.text
    t_push = t + timedelta(hours=6)
    r = await client.post("/api/v1/sync/push/", json={
        "meal_events": [{
            "meal_id": test_meal.id, "idempotency_key": str(uuid.uuid4()),
            "timestamp": t_push.isoformat(), "portion_value": 1.0,
            "portion_unit": "porce", "source": "mobile",
        }],
    }, headers=auth_headers)
    assert r.status_code in (200, 201), r.text
    for _ in range(20):  # fire_and_forget ⇒ nechat tasky doběhnout
        await asyncio.sleep(0)

    assert len(volani) == 3, volani
    assert all(u == uid for u, _, _ in volani)
    casy = [k.get("casy_jidel") for _, _, k in volani]
    assert t in casy[0]
    assert t_push in casy[2]


@pytest.mark.asyncio
async def test_k4_nove_jidlo_hodinu_po_korekci_vyradi_ji_z_isf(
    db, test_user, fresh_engine_pool, monkeypatch
):
    """⭐ Korekce 3 U (čistá, v ``isf_korekce``); dodatečně zapsané jídlo 60 min
    po ní ⇒ invalidace s časem jídla korekci z ISF vyřadí (K5-1 bod 3)."""
    import database
    from services import recalc_invalidation as skutecna

    uid = test_user.id
    t0 = await _cista_korekce(db, uid)
    await _jidlo(db, uid, None, t0 + timedelta(minutes=60))
    await db.commit()

    monkeypatch.undo()  # skutečná invalidace (fixture ji ztlumila)
    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(db))

    async def _nic(*a, **k):
        return None

    monkeypatch.setattr(skutecna, "_recalc_meals", _nic)
    await skutecna.invalidate_after_meal_change(uid, casy_jidel=[t0 + timedelta(minutes=60)])
    assert await _korekci_v_tabulce(db, uid) == 0


# ═══════════════════════════════════════════════════════════════════════════
# CL-NEW-02 (Q-A2 A) — léčba hypa zapsaná pozdě / opravená / smazaná
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def _zachyt_zachrany(monkeypatch):
    volani = []
    monkeypatch.setattr(ri, "naplanuj_po_zmene_zachrany",
                        lambda uid, casy: volani.append((uid, list(casy))), raising=False)
    return volani


async def _spust_hook(db, monkeypatch, uid, casy):
    """Provede skutečný hook (to, co by běželo na pozadí) nad testovací session."""
    import database

    monkeypatch.setattr(database, "AsyncSessionLocal", _Tovarna(db))
    await ri.invalidate_after_rescue_change(uid, casy)


@pytest.mark.asyncio
async def test_cl_new_02_pozde_zapsana_lecba_vyradi_korekci_z_isf(
    client, auth_headers, db, test_user, fresh_engine_pool, monkeypatch, _zachyt_zachrany
):
    """⭐ Modelová situace Q-A2: korekce, za 45 min cukr, zapsaný až později.
    Po POST /rescue/log se naplánuje přepočet (starý = žádný, nový čas) a ten
    korekci z ISF vyřadí. Dnes POST nic nespustí (ISF ≤ 12 h se špatným vzorkem)."""
    uid = test_user.id
    t0 = await _cista_korekce(db, uid)
    await db.commit()
    kdy = t0 + timedelta(minutes=45)
    r = await client.post(f"{URL_ZACHRANA}/log", json={
        "timestamp": kdy.isoformat(), "carbs_grams": 15,
    }, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _zachyt_zachrany == [(uid, [kdy])], _zachyt_zachrany

    await _spust_hook(db, monkeypatch, uid, _zachyt_zachrany[0][1])
    assert await _korekci_v_tabulce(db, uid) == 0
    assert (await isf_service.odhad_isf(db, uid)).den.pocet_korekci == 0


@pytest.mark.asyncio
async def test_cl_new_02_oprava_casu_a_smazani_lecby_vrati_korekci(
    client, auth_headers, db, test_user, fresh_engine_pool, monkeypatch, _zachyt_zachrany
):
    """⭐ PATCH léčby mimo okno korekce ⇒ korekce zpět; nový POST a DELETE ⇒
    zpět. Hook dostane starý i nový čas."""
    uid = test_user.id
    t0 = await _cista_korekce(db, uid)
    await db.commit()
    kdy = t0 + timedelta(minutes=45)
    r = await client.post(f"{URL_ZACHRANA}/log", json={
        "timestamp": kdy.isoformat(), "carbs_grams": 15,
    }, headers=auth_headers)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    await _spust_hook(db, monkeypatch, uid, [kdy])
    assert await _korekci_v_tabulce(db, uid) == 0

    posun = t0 + timedelta(hours=5)
    r = await client.patch(f"{URL_ZACHRANA}/{rid}", json={"timestamp": posun.isoformat()},
                           headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _zachyt_zachrany[-1] == (uid, [kdy, posun]), _zachyt_zachrany
    await _spust_hook(db, monkeypatch, uid, _zachyt_zachrany[-1][1])
    assert await _korekci_v_tabulce(db, uid) == 1, "léčba mimo okno ⇒ korekce zpět"

    r = await client.patch(f"{URL_ZACHRANA}/{rid}", json={"timestamp": kdy.isoformat()},
                           headers=auth_headers)
    assert r.status_code == 200, r.text
    await _spust_hook(db, monkeypatch, uid, _zachyt_zachrany[-1][1])
    assert await _korekci_v_tabulce(db, uid) == 0

    r = await client.delete(f"{URL_ZACHRANA}/{rid}", headers=auth_headers)
    assert r.status_code == 204, r.text
    assert _zachyt_zachrany[-1] == (uid, [kdy]), _zachyt_zachrany
    await _spust_hook(db, monkeypatch, uid, _zachyt_zachrany[-1][1])
    assert await _korekci_v_tabulce(db, uid) == 1, "smazaná léčba ⇒ korekce zpět"


@pytest.mark.asyncio
async def test_cl_new_02_lecba_po_jidle_prepise_uspech_jidla(
    client, auth_headers, db, test_user, test_meal, fresh_engine_pool, monkeypatch,
    _zachyt_zachrany
):
    """⭐ Úspěšné vyhodnocené jídlo 12:00; léčba hypa 13:30 zapsaná pozdě ⇒
    jídlo „nutná záchrana“, neúspěšné (Q3c A). Dnes zůstane úspěšné ≤ 7 dní."""
    uid = test_user.id
    t = _obed(1)
    a_id = await _uspesny_obed(db, uid, test_meal, t)
    await db.commit()
    kdy = t + timedelta(minutes=90)
    r = await client.post(f"{URL_ZACHRANA}/log", json={
        "timestamp": kdy.isoformat(), "carbs_grams": 15,
    }, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert _zachyt_zachrany, "POST /rescue/log musí naplánovat přepočet"
    await _spust_hook(db, monkeypatch, uid, _zachyt_zachrany[-1][1])
    p = await _protokol(db, a_id)
    assert p.rescue_needed is True and p.success is False
    assert not mps.je_uspesne_podani(p)


@pytest.mark.asyncio
async def test_cl_new_02_idempotentni_opakovani_hook_nespousti(
    client, auth_headers, db, test_user, _zachyt_zachrany
):
    """Kontrola: opakovaný POST se stejným klíčem (replay) nic nemění ⇒ bez hooku."""
    klic = str(uuid.uuid4())
    kdy = datetime.now(timezone.utc) - timedelta(hours=1)
    telo = {"timestamp": kdy.isoformat(), "carbs_grams": 15, "idempotency_key": klic}
    r = await client.post(f"{URL_ZACHRANA}/log", json=telo, headers=auth_headers)
    assert r.status_code == 200, r.text
    r = await client.post(f"{URL_ZACHRANA}/log", json=telo, headers=auth_headers)
    assert r.status_code == 200, r.text
    assert len(_zachyt_zachrany) == 1


@pytest.mark.asyncio
async def test_cl_new_02_chyba_naplanovani_neshodi_ulozeni(
    client, auth_headers, db, test_user, monkeypatch
):
    """Q13 A / DK10: chyba hooku ⛔ nesmí shodit uložení léčby hypa."""
    def _boom(*a, **k):
        raise RuntimeError("plánovač spadl")

    monkeypatch.setattr(ri, "naplanuj_po_zmene_zachrany", _boom, raising=False)
    r = await client.post(f"{URL_ZACHRANA}/log", json={"carbs_grams": 15},
                          headers=auth_headers)
    assert r.status_code == 200, r.text
    rid = r.json()["id"]
    r = await client.patch(f"{URL_ZACHRANA}/{rid}", json={"carbs_grams": 20},
                           headers=auth_headers)
    assert r.status_code == 200, r.text
    r = await client.delete(f"{URL_ZACHRANA}/{rid}", headers=auth_headers)
    assert r.status_code == 204, r.text


# ═══════════════════════════════════════════════════════════════════════════
# CL-NEW-05 (Q-A5 A, Q-A5b B) — pokrytí ISF nezávislé na sekundách
# ═══════════════════════════════════════════════════════════════════════════

def _body(t0, casy_s):
    return [(t0 + timedelta(seconds=s), 8.0) for s in casy_s]


def test_cl_new_05_jitter_1s_neznici_pokryti():
    """⭐ Dexcom 5 min se sekundovým posunem ±1 s: senzor měřil celou dobu.
    Dnes „šuplíky“ ⇒ 50 % ⇒ korekce zahozena. Po opravě ≥ 95 %."""
    t0 = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
    konec = t0 + timedelta(hours=3)
    casy = [k * 300 + (1 if k % 2 == 0 else -1) for k in range(37)]
    assert isf_service._pokryti(_body(t0, casy), t0, konec) >= 0.95


def test_cl_new_05_strazni_pripady_beze_zmeny():
    """Kontrola (Q-A5 A, Q-A5b B): pravidelných 5 min = 100 %; 15min data
    (Libre historie) dál NEprojdou; díra 72 min neprojde; díra 40 min projde
    (nové pravidlo díry se nezavádí)."""
    t0 = datetime(2026, 3, 10, 12, 0, tzinfo=timezone.utc)
    konec = t0 + timedelta(hours=3)
    p = isf_service._pokryti
    assert p(_body(t0, [k * 300 for k in range(37)]), t0, konec) == pytest.approx(1.0)
    assert p(_body(t0, [k * 900 for k in range(13)]), t0, konec) < isf_service.CGM_COVERAGE_MIN
    dira72 = [k * 300 for k in range(37) if not (60 * 60 < k * 300 < 60 * 60 + 72 * 60)]
    assert p(_body(t0, dira72), t0, konec) < isf_service.CGM_COVERAGE_MIN
    dira40 = [k * 300 for k in range(37) if not (60 * 60 < k * 300 < 60 * 60 + 40 * 60)]
    assert p(_body(t0, dira40), t0, konec) >= isf_service.CGM_COVERAGE_MIN
    # 45 min dat (C09) dál nestačí
    assert p(_body(t0, [k * 300 for k in range(10)]), t0, konec) < isf_service.CGM_COVERAGE_MIN
    assert p([], t0, konec) == 0.0


@pytest.mark.asyncio
async def test_cl_new_05_korekce_s_jitterem_se_zapocte(db, test_user):
    """⭐ Celý přepočet: čistá korekce z Dexcomu se sekundovým posunem bodů
    se započte (dnes vypadne na 50% pokrytí)."""
    uid = test_user.id
    await _profil(db, uid)
    t0 = (datetime.now(timezone.utc) - timedelta(days=2)).replace(second=0, microsecond=0)
    await _davka(db, uid, t0, 3.0)
    await _cgm_rada(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4),
                    _pokles_3h(12.0, 8.0), jitter_s=1)
    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert (await isf_service.odhad_isf(db, uid)).den.pocet_korekci == 1


# ═══════════════════════════════════════════════════════════════════════════
# K3 (Q-A8 A) — přiřazení dávky v confirm_suggestion ⇒ přestavba
# ═══════════════════════════════════════════════════════════════════════════

class _FakeResult:
    def __init__(self, scalar=None, scalar_one_or_none=None):
        self._s, self._s1 = scalar, scalar_one_or_none

    def scalar(self):
        return self._s

    def scalar_one_or_none(self):
        return self._s1


class _FakeDb:
    def __init__(self, results):
        self._r = list(results)
        self.committed = False

    async def execute(self, *a, **k):
        return self._r.pop(0)

    async def commit(self):
        self.committed = True


@pytest.mark.asyncio
async def test_k3_confirm_s_prirazenim_davky_prestavi_historii(monkeypatch):
    """⭐ Starší/jiný klient pošle ``meal_event_id`` do /confirm ⇒ dávka se
    přiřadí k jídlu a PO commitu se přestaví historie (čas dávky + jídlo).
    Dnes se přiřadí bez přestavby (protokol má dávku jako „unlinked“)."""
    import services.bolus_calculator_service as bcs
    from services import dose_enrichment

    async def _iob(db, user_id):
        return 1.5

    monkeypatch.setattr(bcs, "_compute_server_iob", _iob)
    linky = []

    async def _link(db, dose, meal_event):
        linky.append(dose.id)

    monkeypatch.setattr(dose_enrichment, "set_dose_meal_link", _link)
    prestavby = []

    async def _prestav(db, user_id, casy, ids=(), **k):
        prestavby.append((user_id, list(casy), list(ids), db.committed))

    monkeypatch.setattr(mpr, "prestav_po_zmene_davky", _prestav)

    kdy_davky = datetime.now(timezone.utc) - timedelta(minutes=2)
    s = SimpleNamespace(
        id=42, created_at=datetime.now(timezone.utc), actual_dose=None,
        override_amount=None, suggested_dose=5.5, current_cgm=8.0, current_iob=1.5,
        meal_protocol_id=None, observed_dose=None,
    )
    db = _FakeDb([
        _FakeResult(scalar=s), _FakeResult(scalar=0), _FakeResult(scalar=None),
        _FakeResult(scalar_one_or_none=SimpleNamespace(id=77, user_id=1)),
        _FakeResult(scalar=SimpleNamespace(id=555, meal_event_id=None,
                                           timestamp=kdy_davky)),
    ])
    r = await bcs.confirm_suggestion(
        db=db, user_id=1, suggestion_id=42, actual_dose=6.0, meal_event_id=77,
        current_cgm=8.0, current_cgm_timestamp=datetime.now(timezone.utc),
        current_iob=1.5,
    )
    assert r["status"] == "confirmed"
    assert linky == [555]
    assert prestavby == [(1, [kdy_davky], [77], True)], (
        "po commitu přestavět jídla v okně dávky + přiřazené jídlo"
    )


# ═══════════════════════════════════════════════════════════════════════════
# Q-A1 B — jednorázová přestavba: nanečisto ukáže počet změněných skupin
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_q_a1_b_nanecisto_vypise_zmeny_iob_skupiny(db, test_user, test_meal):
    """⭐ Skript ``prestavba_historie_jidel`` nanečisto vypíše, u kolika
    uložených protokolů se změní IOB skupina / sdílený bolus / úspěch
    (DK11: nic potichu) — a ⛔ nic nezapíše."""
    from scripts import prestavba_historie_jidel as skript

    uid = test_user.id
    t = _obed(1)
    sv = await _jidlo(db, uid, test_meal, t + timedelta(hours=2))
    await mps.build_protocol(db, uid, sv.id)
    assert (await _protokol(db, sv.id)).iob_cluster_bucket == "low"
    await _davka(db, uid, t, 8.0)   # „pozdě naskenovaná“ dávka, protokol zastaralý
    await db.commit()

    vypis = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=False, zaloha=False, user_ids=[uid],
                                    vypis=vypis.append)
    zmeny = souhrn["uzivatele"][uid]["zmeny_protokolu"]
    assert zmeny["iob_skupina"] == 1, zmeny
    assert any("IOB skupin" in radek for radek in vypis), vypis
    assert (await _protokol(db, sv.id)).iob_cluster_bucket == "low", "nanečisto nic nezapíše"
