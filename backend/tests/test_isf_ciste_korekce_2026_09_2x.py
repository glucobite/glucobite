"""V2c-A — odhad ISF jen z ČISTÝCH korekcí (K5-1, K3-3, K2-5, C08/C09/C10/NEW07).

⭐ Každý test popisuje schválené chování a na kódu před V2c-A SPADNE
(výjimky jsou výslovně označené „kontrola" — ty hlídají, že se nic nerozbilo).

ROZHODNUTÍ MAJITELE (citace, `docs/audit-realizace-2026-09-25/`)
-----------------------------------------------------------------
* K5-1 (KOLO-4): okno měření **3 h** po korekci, pokles se dělí jen **tím
  inzulinem, který za ty 3 h opravdu zapůsobil** (z křivky IOB, i jiný rychlý
  inzulin v okně); poslední jídlo **≥ 3 h** před (s pizza efektem **≥ 5 h**);
  během 3 h **žádné jídlo ani záchranné sacharidy**; pokrytí CGM **≥ 80 %**;
  medián; **každá korekce jen jednou**; blok ≥ 5 / den ≥ 10 korekcí.
* K2-5 (KOLO-2): *„další dodatečnou dávku umíme skrze IOB výpočet zahrnout"*.
* K3-3 (KOLO-3/4): modelové situace — večeře 18:00, korekce 22:30 ⇒ započte
  se; oběd 12:00, korekce 14:00, večeře 17:00 ⇒ nezapočte se.
* K3-2 / NEW07: bloky dne v **místním** čase pacienta.
* PRUBEH bod 3: „tučné jídlo" = jídlo s detekovaným nebo ručně deklarovaným
  pizza efektem.

JAK SE MĚŘÍ „DNES × PO OPRAVĚ"
------------------------------
Odhad se čte přes snímek ``isf_estimates`` (existuje před i po opravě) nebo přes
kontrakt ``isf_service.odhad_isf`` (nový, V2c-A → V2c-B). Kde kontrakt ještě
neexistuje, test změří to, co z dat dnes skutečně bere návrh dávky (počet řádků
``isf_estimates`` — ``bolus_calculator_service._get_correction_params``), aby
chyba byla vidět číslem, ne jen ``AttributeError``.

Čas se zmrazí podmětením ``isf_service.datetime`` (dnešní i nový kód berou
„teď" přes ``datetime.now(timezone.utc)`` z modulu).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import func, select

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.isf_estimate import ISFEstimate
from models.meal_event import MealEvent
from models.rescue_event import RescueEvent
from models.user_profile import UserProfile
from services import isf_service
from services.iob_service import calculate_iob_at_time

PRAHA = ZoneInfo("Europe/Prague")


# ─── pomocníci ────────────────────────────────────────────────────────────────

def _zmraz(monkeypatch, okamzik: datetime) -> None:
    """``datetime.now()`` v isf_service vrátí ``okamzik`` (UTC)."""

    class _Pevny(datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: D401
            return okamzik if tz is None else okamzik.astimezone(tz)

    monkeypatch.setattr(isf_service, "datetime", _Pevny)


def _mistni(rok, mesic, den, hod, minuta=0) -> datetime:
    return datetime(rok, mesic, den, hod, minuta, tzinfo=PRAHA).astimezone(timezone.utc)


async def _profil(db, uid, tz="Europe/Prague"):
    db.add(UserProfile(user_id=uid, timezone=tz))
    await db.flush()


async def _davka(db, uid, kdy, jednotek, **kw) -> InsulinDose:
    d = InsulinDose(
        user_id=uid, amount=jednotek, insulin_type="rapid",
        insulin_name="NovoRapid", timestamp=kdy, source="novopen6",
        idempotency_key=str(uuid.uuid4()), **kw,
    )
    db.add(d)
    await db.flush()
    return d


async def _jidlo(db, uid, kdy, meal_id=None) -> MealEvent:
    m = MealEvent(
        user_id=uid, meal_id=meal_id, meal_name_snapshot="Jídlo",
        idempotency_key=str(uuid.uuid4()), timestamp=kdy,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(m)
    await db.flush()
    return m


async def _cgm(db, uid, od, do, hodnota, *, krok_min=5, source="dexcom_g7"):
    """CGM řada: ``hodnota(minuty_od_od)`` každých ``krok_min`` minut v [od, do]."""
    t = od
    while t <= do:
        db.add(GlucoseReading(
            user_id=uid, value=round(hodnota((t - od).total_seconds() / 60), 3),
            timestamp=t, source=source, idempotency_key=str(uuid.uuid4()),
        ))
        t += timedelta(minutes=krok_min)
    await db.flush()


def _pokles_3h(start=11.0, konec=7.0):
    """Hodnota v čase ``m`` (min od korekce + 30 min předstih):
    30 min rovně ``start``, pak lineárně na ``konec`` za 3 h, pak rovně."""
    def f(m):
        m = m - 30
        if m <= 0:
            return start
        if m >= 180:
            return konec
        return start - (start - konec) * m / 180
    return f


def _ocekavany_pokles(t0, f, od):
    """K5-1 „pokles po 3 h": průměr CGM ±15 min kolem korekce − průměr CGM
    v posledních 15 min 3h okna (5min řada začínající v ``od``)."""
    def body(a, b):
        out, t = [], od
        while t <= b + timedelta(minutes=30):
            if a <= t <= b:
                out.append(f((t - od).total_seconds() / 60))
            t += timedelta(minutes=5)
        return out
    zac = body(t0 - timedelta(minutes=15), t0 + timedelta(minutes=15))
    kon = body(t0 + timedelta(minutes=165), t0 + timedelta(minutes=180))
    return sum(zac) / len(zac) - sum(kon) / len(kon)


async def _snimky(db, uid):
    return (await db.execute(
        select(ISFEstimate).where(ISFEstimate.user_id == uid)
        .order_by(ISFEstimate.date.desc())
    )).scalars().all()


async def _korekci_pro_navrh(db, uid, blok=None) -> int:
    """Kolik korekcí vidí výběr ISF pro návrh dávky.

    Po V2c-A: kontrakt ``odhad_isf`` (každá korekce jednou). Před V2c-A:
    přesně dotaz, kterým dnes počítá kalkulačka (COUNT řádků isf_estimates)."""
    odhad_fn = getattr(isf_service, "odhad_isf", None)
    if odhad_fn is None:
        q = select(func.count(ISFEstimate.id)).where(ISFEstimate.user_id == uid)
        if blok:
            q = q.where(ISFEstimate.time_block == blok)
        return int((await db.execute(q)).scalar() or 0)
    odhad = await odhad_fn(db, uid)
    return (odhad.bloky[blok] if blok else odhad.den).pocet_korekci


# ─── ⭐ C08 / K3-3 ✅: večeře 18:00, korekce 22:30 ⇒ započte se, jmenovatel = zapůsobený inzulin

@pytest.mark.asyncio
async def test_c08_vecere_1800_korekce_2230_zapocte_se_a_deli_zapusobenym_inzulinem(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    vecere = _mistni(2026, 3, 10, 18, 0)
    t0 = _mistni(2026, 3, 10, 22, 30)
    _zmraz(monkeypatch, t0 + timedelta(days=5))

    await _jidlo(db, uid, vecere)
    d_vecere = await _davka(db, uid, vecere, 5.0)
    d_kor = await _davka(db, uid, t0, 2.0)
    od = t0 - timedelta(minutes=30)
    f = _pokles_3h(11.0, 7.0)
    await _cgm(db, uid, od, t0 + timedelta(hours=4), f)

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)

    konec = t0 + timedelta(hours=3)
    zapusobilo = (calculate_iob_at_time([d_vecere, d_kor], t0)[0]
                  - calculate_iob_at_time([d_vecere, d_kor], konec)[0])
    assert zapusobilo < 2.0, "sanity: za 3 h nezapůsobí celé 2 U"
    ocekavany = _ocekavany_pokles(t0, f, od) / zapusobilo

    snimky = [s for s in await _snimky(db, uid) if s.time_block == "vecer"]
    assert snimky, "korekce 22:30 po večeři 18:00 se má započítat (K3-3 ✅)"
    assert snimky[0].sample_count == 1
    assert snimky[0].isf_value == pytest.approx(ocekavany, abs=0.02), (
        f"ISF = pokles po 3 h ÷ zapůsobený inzulin ({zapusobilo:.2f} U, vč. zbytku "
        f"večeře) = {ocekavany:.2f}; dnes pokles ÷ celé 2 U = {snimky[0].isf_value}"
    )


# ─── ⭐ K5-1 krátké okno: pokles po 3 h dělený jen zapůsobivší částí (bez jiného inzulinu)

@pytest.mark.asyncio
async def test_kratke_okno_deli_jen_zapusobivsi_casti_davky(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 11, 15, 30)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    d = await _davka(db, uid, t0, 2.0)
    od = t0 - timedelta(minutes=30)
    f = _pokles_3h(12.0, 8.0)
    await _cgm(db, uid, od, t0 + timedelta(hours=4), f)

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)

    zapusobilo = 2.0 - calculate_iob_at_time([d], t0 + timedelta(hours=3))[0]
    ocekavany = _ocekavany_pokles(t0, f, od) / zapusobilo
    snimky = [s for s in await _snimky(db, uid) if s.time_block == "odpoledne"]
    assert snimky and snimky[0].isf_value == pytest.approx(ocekavany, abs=0.02), (
        "dělit celou dávkou vychází ISF menší ⇒ větší korekce (K5-1 bod 1)"
    )
    assert snimky[0].isf_value > _ocekavany_pokles(t0, f, od) / 2.0


# ─── K3-3 ⛔: oběd 12:00, korekce 14:00, večeře 17:00 ⇒ nezapočte se (kontrola — modelová situace)

@pytest.mark.asyncio
async def test_k33_obed_1200_korekce_1400_vecere_1700_nezapocte_se(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 12, 14, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _jidlo(db, uid, _mistni(2026, 3, 12, 12, 0))
    await _jidlo(db, uid, _mistni(2026, 3, 12, 17, 0))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _snimky(db, uid) == []


# ─── ⭐ K5-1 bod 2+3: jídlo 2,5 h před a 2,5 h po ⇒ nezapočte se (dnešní ±2 h ji pustí)

@pytest.mark.asyncio
async def test_jidlo_2_5h_pred_a_2_5h_po_nezapocte_se(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 13, 14, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _jidlo(db, uid, _mistni(2026, 3, 13, 11, 30))
    await _jidlo(db, uid, _mistni(2026, 3, 13, 16, 30))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _snimky(db, uid) == [], (
        "jídlo < 3 h před i během 3h okna ⇒ pokles je smíchaný s jídlem (K3-3 ⛔)"
    )


# ─── ⭐ K5-1 bod 3: záchranné sacharidy v okně ⇒ nezapočte se

@pytest.mark.asyncio
async def test_zachranne_sacharidy_v_okne_nezapocte_se(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 14, 22, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    db.add(RescueEvent(user_id=uid, timestamp=t0 + timedelta(minutes=100),
                       carbs_grams=15, carbs_source="declared"))
    await db.flush()
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _snimky(db, uid) == []


# ─── ⭐ K5-1 bod 2 + PRUBEH bod 3: jídlo s pizza efektem 4 h před ⇒ nezapočte se (≥ 5 h)

@pytest.mark.asyncio
async def test_pizza_efekt_4h_pred_nezapocte_se_bezne_jidlo_ano(db, test_user, test_meal, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    test_meal.second_rise_declared = True        # ručně deklarovaný pizza efekt
    test_meal.second_rise_delay_min = 90
    test_meal.second_rise_source = "declared"
    await db.flush()

    t_pizza = _mistni(2026, 3, 15, 22, 0)
    await _jidlo(db, uid, t_pizza - timedelta(hours=4), meal_id=test_meal.id)
    await _davka(db, uid, t_pizza, 2.0)
    await _cgm(db, uid, t_pizza - timedelta(minutes=30), t_pizza + timedelta(hours=4), _pokles_3h(12, 8))

    # kontrola: stejné načasování s běžným jídlem (bez pizza efektu) se započte
    t_bezne = _mistni(2026, 3, 17, 22, 0)
    await _jidlo(db, uid, t_bezne - timedelta(hours=4))
    await _davka(db, uid, t_bezne, 2.0)
    await _cgm(db, uid, t_bezne - timedelta(minutes=30), t_bezne + timedelta(hours=4), _pokles_3h(12, 8))

    _zmraz(monkeypatch, t_bezne + timedelta(days=3))
    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    snimky = [s for s in await _snimky(db, uid) if s.time_block == "vecer"]
    assert snimky and snimky[0].sample_count == 1, (
        "pizza 4 h před ⇒ vyřadit (≥ 5 h); běžné jídlo 4 h před ⇒ započítat (≥ 3 h)"
    )


# ─── ⭐ C09: pokrytí CGM ≥ 80 % ČASU 3h okna (45 min minutových dat nestačí)

@pytest.mark.asyncio
async def test_c09_45_minut_dat_nestaci(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 16, 22, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=15), t0 + timedelta(minutes=45),
               lambda m: 11.0 if m <= 15 else 11.0 - (m - 15) * 0.05,
               krok_min=1, source="libre3")

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _snimky(db, uid) == [], (
        "46 minutových bodů = 45 min ze 180 (25 %) — dnes stačí 34 bodů ⇒ ISF 1,0"
    )


# ─── ⭐ C10: jedna korekce přes 5 denních přepočtů ⇒ návrh vidí 1 korekci

@pytest.mark.asyncio
async def test_c10_jedna_korekce_pres_5_prepoctu_se_pocita_jednou(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 18, 22, 30)
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(11, 7))

    for den in range(5):
        _zmraz(monkeypatch, t0 + timedelta(days=1 + den, hours=3))
        await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)

    assert await _korekci_pro_navrh(db, uid) == 1
    assert await _korekci_pro_navrh(db, uid, "vecer") == 1


# ─── ⭐ NEW07: korekce 7:30 SELČ ⇒ blok „ráno" (dnes UTC 5:30 ⇒ „noc")

@pytest.mark.asyncio
async def test_new07_letni_cas_730_je_rano(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = datetime(2026, 7, 15, 5, 30, tzinfo=timezone.utc)   # 7:30 Praha (SELČ)
    _zmraz(monkeypatch, t0 + timedelta(days=5))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    bloky = {s.time_block for s in await _snimky(db, uid)}
    assert bloky == {"rano"}, f"7:30 místního času je ráno, ne {bloky}"


@pytest.mark.asyncio
async def test_new07_zimni_cas_730_je_rano(db, test_user, monkeypatch):
    """Kontrola: v zimě 06:30 UTC = 7:30 SEČ ⇒ ráno (dnes shodou okolností taky)."""
    uid = test_user.id
    await _profil(db, uid)
    t0 = datetime(2026, 1, 15, 6, 30, tzinfo=timezone.utc)
    _zmraz(monkeypatch, t0 + timedelta(days=5))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert {s.time_block for s in await _snimky(db, uid)} == {"rano"}


# ─── ⭐ Kontrakt pro V2c-B: počet korekcí + použitelnost blok ≥ 5 / den ≥ 10, medián

@pytest.mark.asyncio
async def test_kontrakt_odhad_isf_median_pocty_a_pouzitelnost(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    # 6 večerních korekcí (≥ 5 ⇒ blok použitelný), 4 ranní (< 5) ⇒ den 10 (≥ 10)
    zacatek = _mistni(2026, 4, 1, 21, 0)
    casy = [zacatek + timedelta(days=i) for i in range(6)]
    casy += [_mistni(2026, 4, 10 + i, 9, 0) for i in range(4)]
    konce = [7.0, 7.5, 8.0, 6.5, 7.0, 8.5, 8.0, 8.0, 8.0, 8.0]
    for t0, konec in zip(casy, konce):
        await _davka(db, uid, t0, 2.0)
        await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(11, konec))
    ted = _mistni(2026, 4, 20, 12, 0)
    _zmraz(monkeypatch, ted)
    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)

    odhad = await isf_service.odhad_isf(db, uid)
    assert odhad.bloky["vecer"].pocet_korekci == 6 and odhad.bloky["vecer"].pouzitelny
    assert odhad.bloky["rano"].pocet_korekci == 4 and not odhad.bloky["rano"].pouzitelny
    assert odhad.bloky["noc"].pocet_korekci == 0 and odhad.bloky["noc"].isf is None
    assert odhad.den.pocet_korekci == 10 and odhad.den.pouzitelny
    # medián (ne průměr) — jedna ujetá korekce ho nepřevrátí
    vecer = sorted(k.isf for k in odhad.korekce if k.blok == "vecer")
    assert odhad.bloky["vecer"].isf == pytest.approx((vecer[2] + vecer[3]) / 2, abs=0.01)
    # blok pro okamžik návrhu v místním čase (22:30 SELČ = 20:30 UTC ⇒ večer)
    assert isf_service.blok_dne(datetime(2026, 7, 1, 20, 30, tzinfo=timezone.utc), PRAHA) == "vecer"
    # snímek k okamžiku týden zpět (NEW12): korekce po tom okamžiku se nepočítají
    tyden = await isf_service.odhad_isf(db, uid, k_okamziku=_mistni(2026, 4, 9, 12, 0))
    assert tyden.den.pocet_korekci == 6


# ─── iob_service.insulin_acted_in_window (čistá funkce, bez DB) ─────────────

def test_zapusobeny_inzulin_je_rozdil_krivky_iob():
    """zapůsobilo = IOB(start) + dávky v okně − IOB(konec); prostřik ⛔ (DK3)."""
    from services.iob_service import insulin_acted_in_window

    t0 = datetime(2026, 3, 1, 21, 0, tzinfo=timezone.utc)
    k = InsulinDose(amount=2.0, insulin_type="rapid", insulin_name="NovoRapid", timestamp=t0)
    vecere = InsulinDose(amount=5.0, insulin_type="rapid", insulin_name="NovoRapid",
                         timestamp=t0 - timedelta(hours=2))
    uvnitr = InsulinDose(amount=1.0, insulin_type="rapid", insulin_name="NovoRapid",
                         timestamp=t0 + timedelta(hours=1))
    prostrik = InsulinDose(amount=2.0, insulin_type="rapid", insulin_name="NovoRapid",
                           timestamp=t0 + timedelta(minutes=10), is_prime=True)
    konec = t0 + timedelta(hours=3)

    jen_k = insulin_acted_in_window([k], t0, konec)
    assert jen_k == pytest.approx(2.0 - calculate_iob_at_time([k], konec)[0], abs=1e-3)
    assert 1.0 < jen_k < 2.0

    vse = insulin_acted_in_window([k, vecere, uvnitr, prostrik], t0, konec)
    ocek = (calculate_iob_at_time([k, vecere], t0)[0] + 1.0
            - calculate_iob_at_time([k, vecere, uvnitr], konec)[0])
    assert vse == pytest.approx(ocek, abs=1e-3)
    assert vse > jen_k, "zbytek večeře i dávka v okně se započtou (K2-5)"


# ─── prostřik v okně ⛔ nevstupuje do jmenovatele ani jako korekce (DK3)

@pytest.mark.asyncio
async def test_prostrik_nevstupuje_do_jmenovatele(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 20, 22, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    d = await _davka(db, uid, t0, 2.0)
    await _davka(db, uid, t0 + timedelta(minutes=20), 2.0, is_prime=True)
    od = t0 - timedelta(minutes=30)
    f = _pokles_3h(12.0, 8.0)
    await _cgm(db, uid, od, t0 + timedelta(hours=4), f)

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    odhad = await isf_service.odhad_isf(db, uid)
    assert odhad.den.pocet_korekci == 1
    zapusobilo = 2.0 - calculate_iob_at_time([d], t0 + timedelta(hours=3))[0]
    assert odhad.korekce[0].zapusobilo_u == pytest.approx(zapusobilo, abs=1e-3)


# ─── negativní idempotence: smazaná dávka z odhadu zmizí

@pytest.mark.asyncio
async def test_smazana_korekce_z_odhadu_zmizi(db, test_user, monkeypatch):
    uid = test_user.id
    await _profil(db, uid)
    t0 = _mistni(2026, 3, 21, 22, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    d = await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))
    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert (await isf_service.odhad_isf(db, uid)).den.pocet_korekci == 1

    d.is_deleted = True
    await db.flush()
    assert (await isf_service.odhad_isf(db, uid)).den.pocet_korekci == 0, "join na dávku"
    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    zbylo = (await db.execute(select(func.count()).select_from(
        isf_service.ISFKorekce).where(isf_service.ISFKorekce.user_id == uid))).scalar()
    assert zbylo == 0
    assert await _snimky(db, uid) == []


# ─── migrace 0090: navazuje na 0089, jen přidává, idempotentní oběma směry

def _migrace_0090():
    import importlib.util
    import pathlib
    p = (pathlib.Path(__file__).resolve().parents[1] / "migrations" / "versions"
         / "0090_isf_korekce.py")
    spec = importlib.util.spec_from_file_location("mig0090", p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_migrace_0090_navazuje_na_0089():
    m = _migrace_0090()
    assert (m.revision, m.down_revision) == ("0090", "0089")


@pytest.mark.asyncio
async def test_migrace_0090_upgrade_downgrade_idempotentni(db, test_user):
    """Na skutečné PostgreSQL uvnitř transakce testu (DDL se na konci vrátí).
    Schéma testu vzniká z modelu (tabulka už je) ⇒ downgrade ×2 → upgrade ×2."""
    import sqlalchemy as sa
    from alembic.operations import Operations
    from alembic.runtime.migration import MigrationContext

    m = _migrace_0090()
    conn = await db.connection()

    def _beh(sync_conn, kroky):
        ctx = MigrationContext.configure(sync_conn)
        with Operations.context(ctx):
            for k in kroky:
                getattr(m, k)()

    def _stav(sync_conn):
        insp = sa.inspect(sync_conn)
        if not insp.has_table("isf_korekce"):
            return None
        return ({c["name"] for c in insp.get_columns("isf_korekce")},
                {u["name"] for u in insp.get_unique_constraints("isf_korekce")},
                {i["name"] for i in insp.get_indexes("isf_korekce")})

    tabulky_pred = await conn.run_sync(lambda c: set(sa.inspect(c).get_table_names()))
    await conn.run_sync(_beh, ["downgrade", "downgrade"])
    assert await conn.run_sync(_stav) is None
    await conn.run_sync(_beh, ["upgrade", "upgrade"])
    sloupce, unikatni, indexy = await conn.run_sync(_stav)
    model = {c.name for c in isf_service.ISFKorekce.__table__.columns}
    assert sloupce == model, "migrace = model"
    assert "uq_isf_korekce_dose" in unikatni and "ix_isf_korekce_user_ts" in indexy
    assert await conn.run_sync(lambda c: set(sa.inspect(c).get_table_names())) == tabulky_pred
