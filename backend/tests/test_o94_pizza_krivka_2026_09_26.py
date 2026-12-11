"""V3-5 / O94 B — rozpoznání „druhého vzestupu" (pizza efekt) z ČISTÉ křivky.

ROZHODNUTÍ (docs/audit-realizace-2026-09-25/)
------------------------------------------------------------------------------
* **O94 → B** (PRUBEH.md, 26. 9. 2026 odpoledne, po vyjasnění
  ``vyjasneni/O94-pizza-efekt.md``): 🗣️ *„ok diky za vysvetleni te otazky ok
  necham na tvem doporuceni"* ⇒ rozpoznání druhého vzestupu čte křivku
  STEJNĚ jako vyhodnocení jídla: jeden vybraný senzor (``vyber_zdroj_cgm``),
  bez ručních měření, kalibrací, smazaných a budoucích bodů, filtr kvality
  (``stats_exclusion_clause``), „málo dat" podle času (``dostatek_dat_cgm``),
  výchozí hodnota ze senzoru (``hodnota_pri_jidle``; když chybí, jako dosud
  ``cgm_before`` / 6,0).
* ⛔ **Beze změny:** velikost druhé dávky (``second_doses``,
  ``_normalize_second_dose``), cesta „z tvých druhých dávek" (50 %) — včetně
  toho, KTERÉ večery do ní vstupují —, prahy (údolí < výchozí + 1,0, vzestup
  > 1,5, 50 %), výpočet času připomínky (medián vrcholu − 15, jinak medián
  druhých dávek − 15). Majitel předtím: *„davka pizza efektu … musi vychazet
  z historie"*.
* **DK11** — nic nezmizí potichu: přestavba historie vypíše (nanečisto
  i ostře), u kterých jídel se změní rozpoznání nebo čas připomínky.
* ⭐ **V4-PIZZA (26. 9. 2026 večer) — O103 → B** (🗣️ *„ok udelejme to jako
  dalsi projekt po auditu"*): čas připomínky = medián tvých druhých dávek
  (⛔ bez −15) má přednost, vrchol − 15 jen bez druhých dávek; **O102 → B**
  (🗣️ *„O102 ok dle tveho doporuceni"*): cesta z dávek bez brány křivky.
  Upraveny (vědomě, s citací) jen dva testy níž: čas 75 → 90 a „PŘED"
  výpisu volá režim dnešní aplikace i pro O102/O103.

Modelové situace jsou z rozboru (``vyjasneni/O94-pizza-efekt.md`` bod 4).
Čísla jsou testovací, ne doporučení dávky. ⭐ = na kódu před O94 B SPADL
(záznam ``docs/audit-realizace-2026-09-25/vlny/zaznamy/V3-O94.md``).
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import services.meal_protocol_service as mps
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile

DEXCOM = "dexcom_g7"      # senzor dexcom_share
LIBRE = "libre3"          # senzor libre_linkup


# ── pomůcky ────────────────────────────────────────────────────────────────

def _den(dni_zpet: int, hodina: int = 18) -> datetime:
    d = datetime.now(timezone.utc) - timedelta(days=dni_zpet)
    return d.replace(hour=hodina, minute=0, second=0, microsecond=0)


async def _jidlo(db, uid, meal, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


def _davka(db, uid, amount, ts, meal_event_id=None) -> None:
    db.add(InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=False,
    ))


def _cgm(db, uid, ts, value, source=DEXCOM, **kw):
    db.add(GlucoseReading(
        user_id=uid, value=round(value, 2), timestamp=ts, source=source,
        idempotency_key=str(uuid.uuid4()), **kw,
    ))


async def _priorita(db, uid, preferred: str):
    db.add(UserProfile(user_id=uid, icr=10.0, isf_manual=2.0, target_postmeal=6.0,
                       data_source_preferences={"cgm": {"mode": "prefer",
                                                        "preferred": preferred}}))
    await db.flush()


def _lin(m, body):
    """Po částech lineární křivka: ``body`` = [(minuta, hodnota), …]."""
    for (m0, v0), (m1, v1) in zip(body, body[1:]):
        if m0 <= m <= m1:
            return v0 + (v1 - v0) * (m - m0) / (m1 - m0)
    return body[-1][1]


async def _vecer(db, uid, meal, t, *, krivka, minuty=range(3, 241, 5),
                 druha_davka=None, navic=()):
    """Večeře v ``t`` + 5 U k jídlu; Dexcom podle ``krivka`` v ``minuty``;
    volitelně druhá dávka ``(minuta, U)`` a body ``navic`` =
    ``[(čas, hodnota, zdroj, kwargs)]``. Protokol se sestaví a označí jako
    vyhodnocený (detekce čte jen vyhodnocené)."""
    me = await _jidlo(db, uid, meal, t)
    _davka(db, uid, 5.0, t, meal_event_id=me.id)
    if druha_davka:
        _davka(db, uid, druha_davka[1], t + timedelta(minutes=druha_davka[0]))
    _cgm(db, uid, t - timedelta(minutes=2), krivka(0))
    for m in minuty:
        _cgm(db, uid, t + timedelta(minutes=m), krivka(m))
    for ts, v, z, kw in navic:
        _cgm(db, uid, ts, v, source=z, **kw)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me.id)
        .execution_options(populate_existing=True)
    )).scalar_one()
    p.outcome_evaluated = True
    await db.flush()
    return p


# Model z rozboru: Dexcom 6,0 v 18:00 → vrchol 10,5 → údolí 7,5 → 10,0 ve 20:50.
def _pizza_dexcom(m):
    return _lin(m, [(0, 6.0), (60, 10.5), (110, 7.5), (170, 10.0), (240, 8.0)])


# ═══════════════════════════════════════════════════════════════════════════
# Modelové situace — rozpoznání vzestupu z čisté křivky
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o94_prst_9_dexcom_6_vzestup_se_nezapocte(db, test_user, test_meal):
    """⭐ Pizza v 18:00, prst 9,0, Dexcom 6,0; vrchol 10,5 → údolí ~7,6 →
    ~9,9. Druhou dávku si NEpícháš. Dnes: výchozí = prst 9,0 ⇒ údolí „zpátky
    u výchozí" ⇒ 3/3 vzestupy ⇒ nabídka (bez čísla). Po B: výchozí = Dexcom
    6,0 ⇒ 7,6 ≥ 7,0 ⇒ nezapočte ⇒ 0/3, nabídka se neukáže."""
    uid = test_user.id
    for den in (2, 3, 4):
        t = _den(den)
        p = await _vecer(db, uid, test_meal, t, krivka=_pizza_dexcom,
                         navic=[(t, 9.0, "manual", {})])
        assert p.cgm_before == 9.0, "🔒 uložené cgm_before (prst) se nemění"
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 3
    assert r["frequency"] == "0/3", r
    assert r["detected"] is False, r
    assert r["avg_second_dose"] is None


@pytest.mark.asyncio
async def test_o94_prst_s_druhou_davkou_cislo_i_nabidka_zustanou(db, test_user, test_meal):
    """⭐ Totéž, ale ve 19:30 (90 min) si pícháš 2 U. Dnes: vzestup 3/3 i dávka
    3/3, čas připomínky z vrcholu CGM (~168 − 15). Po B: vzestup 0/3, ale
    nabídka DÁL ANO (cesta z dávek) a DÁL ~2 U; čas z tvých dávek 90 − 15 = 75.
    (Rozbor bod 4, řádek 1 tabulky.)

    ⭐ UPRAVENO V4-PIZZA — O103 → B (PRUBEH.md 26. 9. večer, 🗣️ *„ok udelejme
    to jako dalsi projekt po auditu"*): tvůj obvyklý čas druhé dávky se bere
    BEZ −15 ⇒ 90 (dřív 75). Rozpoznání a číslo beze změny."""
    uid = test_user.id
    for den in (2, 3, 4):
        t = _den(den)
        await _vecer(db, uid, test_meal, t, krivka=_pizza_dexcom, druha_davka=(90, 2.0),
                     navic=[(t, 9.0, "manual", {})])
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    # ⛔ beze změny: cesta z dávek i velikost
    assert r["protocols_with_second_dose"] == 3
    assert r["avg_second_dose"] == 2.0
    assert r["detected"] is True
    # změna O94 B: vzestup se nezapočte ⇒ čas z dávek
    assert r["avg_second_rise_time_min"] is None, r
    assert r["avg_second_delay_min"] == 90
    assert r["suggested_notification_delay_min"] == 90, r  # O103 B (dřív 90 − 15 = 75)


@pytest.mark.asyncio
async def test_o94_dva_senzory_libre_nevyrobi_vzestup(db, test_user, test_meal):
    """⭐ Prioritní Dexcom: 6,0 → 9,5 → údolí 6,5 → 7,0 (žádný druhý vzestup).
    Neprioritní Libre posílá od 116. min o ~1,8 výš. Dnes: údolí z Dexcomu,
    „vrchol" z Libre ⇒ umělý vzestup 3/3 ⇒ falešná pizza. Po B: jen Dexcom."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")

    def dexcom(m):
        return _lin(m, [(0, 6.0), (60, 9.5), (110, 6.5), (240, 7.0)])

    for den in (2, 3, 4):
        t = _den(den)
        libre = [(t + timedelta(minutes=m), dexcom(m) + 1.8, LIBRE, {})
                 for m in range(116, 241, 5)]
        await _vecer(db, uid, test_meal, t, krivka=dexcom, navic=libre)
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["frequency"] == "0/3", r
    assert r["detected"] is False


@pytest.mark.asyncio
async def test_o94_smazany_bod_neni_udoli(db, test_user, test_meal):
    """⭐ Chybný bod 3,2 po nasazení senzoru, uživatel ho SMAZAL. Křivka
    6,0 → 10,0 → 8,5 → 9,2 se k výchozí hodnotě nevrací. Dnes: smazaný bod
    je „údolí" ⇒ vzestup 3/3. Po B: smazané body se nečtou ⇒ 0/3."""
    uid = test_user.id

    def dexcom(m):
        return _lin(m, [(0, 6.0), (60, 10.0), (100, 8.5), (240, 9.2)])

    for den in (2, 3, 4):
        t = _den(den)
        await _vecer(db, uid, test_meal, t, krivka=dexcom,
                     navic=[(t + timedelta(minutes=101), 3.2, DEXCOM, {"is_deleted": True})])
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["frequency"] == "0/3", r
    assert r["detected"] is False


@pytest.mark.asyncio
async def test_o94_rucni_glukometr_neni_druhy_vrchol(db, test_user, test_meal):
    """⭐ Ve 20:30 (150 min) ruční glukometr 12,0, senzor ukazuje 6,6.
    Dnes: ruční bod je „2. vrchol" (vzestup 5,5) ⇒ 3/3. Po B: rozhoduje senzor."""
    uid = test_user.id

    def dexcom(m):
        return _lin(m, [(0, 6.0), (60, 9.5), (110, 6.5), (240, 6.6)])

    for den in (2, 3, 4):
        t = _den(den)
        await _vecer(db, uid, test_meal, t, krivka=dexcom,
                     navic=[(t + timedelta(minutes=150), 12.0, "manual", {})])
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["frequency"] == "0/3", r
    assert r["detected"] is False


@pytest.mark.asyncio
async def test_o94_body_z_budoucnosti_se_nectou(db, test_user, test_meal):
    """⭐ Jídlo před 3,5 h; senzor rovně 6,6 po údolí, ale 5 bodů 10,0
    s časem „z budoucnosti" (chyba hodin). Dnes: vzestup u toho večera
    (1/3). Po B: body z budoucnosti se nečtou ⇒ 0/3."""
    uid = test_user.id

    def dexcom(m):
        return _lin(m, [(0, 6.0), (60, 9.5), (110, 6.5), (240, 6.6)])

    for den in (2, 3):
        await _vecer(db, uid, test_meal, _den(den), krivka=dexcom)
    ted = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    t = ted - timedelta(minutes=210)
    budouci = [(ted + timedelta(minutes=m), 10.0, DEXCOM, {}) for m in (5, 10, 15, 20, 25)]
    await _vecer(db, uid, test_meal, t, krivka=dexcom, minuty=range(0, 211, 5),
                 navic=budouci)
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 3
    assert r["frequency"] == "0/3", r


@pytest.mark.asyncio
async def test_o94_malo_dat_podle_casu(db, test_user, test_meal):
    """⭐ Senzor vypadl po 130. min (27 bodů — dnes stačí „≥ 10 bodů").
    Dnes: vzestup 6,5 → 8,5 v prvních 130 min ⇒ 3/3. Po B: díra 110 min
    ⇒ „málo dat" (≥ 70 % času, díra ≤ 30 min — jako vyhodnocení jídla) ⇒
    večer se do cesty vzestupu nezapočte (ve jmenovateli zůstává)."""
    uid = test_user.id

    def dexcom(m):
        return _lin(m, [(0, 6.0), (60, 9.5), (100, 6.5), (130, 8.5)])

    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=dexcom, minuty=range(0, 131, 5))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 3
    assert r["frequency"] == "0/3", r


# ═══════════════════════════════════════════════════════════════════════════
# Stráže — co se měnit NESMÍ (projdou před i po O94 B)
# ═══════════════════════════════════════════════════════════════════════════

def _cista_pizza(m):
    """Čistý jeden senzor: 6,0 → 9,0 (40.) → 6,3 (100.) → 9,0 (180.) → 8,0."""
    return _lin(m, [(0, 6.0), (40, 9.0), (100, 6.3), (180, 9.0), (240, 8.0)])


@pytest.mark.asyncio
async def test_o94_straz_cas_pri_nezmenenem_rozpoznani(db, test_user, test_meal):
    """Stráž: čistá křivka jednoho senzoru, bez druhé dávky ⇒ rozpoznání
    i čas připomínky beze změny (druhý vrchol 180. min ⇒ 180 − 15 = 165)."""
    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=_cista_pizza,
                     minuty=range(0, 241, 10))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["detected"] is True
    assert r["frequency"] == "3/3"
    assert r["avg_second_rise_time_min"] == 180
    assert r["avg_second_rise_magnitude"] == 2.7
    assert r["suggested_notification_delay_min"] == 165
    assert r["protocols_with_second_dose"] == 0
    assert r["avg_second_dose"] is None


@pytest.mark.asyncio
async def test_o94_straz_velikost_druhe_davky_a_prepocet_na_porci(db, test_user, test_meal):
    """Stráž: velikost druhé dávky jde jen z tvých dávek — průměr 2 / 3 / 1 U
    = 2,0 U; s porcí 1,5× (katalog 1 porce) ⇒ 3,0 U. Ruční glukometr i druhý
    senzor v křivce na čísle nic nemění (O94 B mění jen cestu vzestupu)."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    for den, u in ((2, 2.0), (3, 3.0), (4, 1.0)):
        t = _den(den)
        navic = [(t, 9.0, "manual", {}), (t + timedelta(minutes=150), 12.0, "manual", {})]
        navic += [(t + timedelta(minutes=m), _pizza_dexcom(m) + 1.0, LIBRE, {})
                  for m in range(1, 241, 5)]
        await _vecer(db, uid, test_meal, t, krivka=_pizza_dexcom, druha_davka=(90, u),
                     navic=navic)
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 3
    assert r["avg_second_dose"] == 2.0
    assert r["second_dose_sample_count"] == 3
    assert r["detected"] is True
    r2 = await mps._detect_from_protocols(db, uid, test_meal.id, portion_multiplier=1.5,
                                          catalog_portion_value=1.0)
    assert r2["avg_second_dose"] == 3.0
    assert r2["protocols_with_second_dose"] == 3


@pytest.mark.asyncio
async def test_o94_straz_cesta_z_davek_nezavisi_na_ciste_krivce(db, test_user, test_meal):
    """Stráž: večery, které dnes vstupují do cesty „z tvých druhých dávek",
    vstupují i po O94 B — i když čistá křivka „málo dat" (senzor po 130. min
    vypadl) nebo výchozí hodnota ze senzoru vzestup nezapočte. 3/3 dávky
    ⇒ nabídka ANO, ~2 U, čas 75 − 15 = 60."""
    uid = test_user.id

    def dexcom(m):
        return _lin(m, [(0, 6.0), (60, 9.5), (100, 6.5), (130, 8.5)])

    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=dexcom, minuty=range(0, 131, 5),
                     druha_davka=(75, 2.0))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 3
    assert r["avg_second_dose"] == 2.0
    assert r["detected"] is True
    assert r["avg_second_delay_min"] == 75


# ═══════════════════════════════════════════════════════════════════════════
# DK11 — výpis v přestavbě historie (nanečisto i ostře)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o94_prestavba_vypise_zmenu_rozpoznani(db, test_user, test_meal):
    """⭐ Přestavba nanečisto vypíše sekci O94: jídlo „prst 9,0 + Dexcom 6,0"
    bez druhé dávky — dnes nabídka ANO (čas ~153 min), po B NE; příčina O94.
    ⚠️ Změna rozpoznání mění i pravidlo 5 h pro výběr korekcí ISF."""
    from scripts import prestavba_historie_jidel as skript

    uid = test_user.id
    for den in (2, 3, 4):
        t = _den(den)
        await _vecer(db, uid, test_meal, t, krivka=_pizza_dexcom,
                     navic=[(t, 9.0, "manual", {})])
    await db.commit()
    vystup: list[str] = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=False, zaloha=False, user_ids=[uid],
                                    vypis=vystup.append)
    zmeny = souhrn["uzivatele"][uid]["o94"]
    assert len(zmeny) == 1, zmeny
    z = zmeny[0]
    assert z["meal_id"] == test_meal.id
    assert z["pred"]["detected"] is True and z["po"]["detected"] is False
    assert z["pred"]["delay"] is not None and z["po"]["delay"] is None
    assert z["pricina_o94"] is True
    text = "\n".join(vystup)
    assert "O94" in text and test_meal.name in text
    assert "ANO → NE" in text
    assert "ISF" in text


@pytest.mark.asyncio
async def test_o94_prestavba_ciste_jidlo_ve_vypisu_neni(db, test_user, test_meal):
    """Stráž DK11: čisté jídlo (stejné rozpoznání i čas) se do sekce O94
    nevypisuje; ostrý běh sekci vypíše taky (0 jídel) a druhý běh je
    idempotentní."""
    from scripts import prestavba_historie_jidel as skript

    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=_cista_pizza,
                     minuty=range(0, 241, 10))
    await db.commit()
    vystup: list[str] = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=True, zaloha=True, user_ids=[uid],
                                    vypis=vystup.append)
    assert souhrn["uzivatele"][uid]["o94"] == []
    assert any("O94" in r and ": 0" in r for r in vystup), vystup


@pytest.mark.asyncio
async def test_o94_puvodni_detekce_pro_vypis_je_dnesni(db, test_user, test_meal):
    """Stráž výpisu: „PŘED" ve výpisu přestavby (``_krivka_pizzy_puvodni``)
    dává PŘESNĚ čísla dnešní aplikace — naměřeno na kódu před O94 B pro
    „prst 9,0 + Dexcom 6,0 + 2 U v 90. min": vzestup 3/3, vrchol 168. min,
    velikost vzestupu 2,3, čas 153, dávka 2,0 U.

    ⭐ UPRAVENO V4-PIZZA (O102 B + O103 B, PRUBEH.md 26. 9. večer): „PŘED"
    = dnešní aplikace ⇒ volá se i s ``_brana_davek_z_krivky`` a
    ``_cas_z_vrcholu_prednost`` (bez nich by to byl nový čas 90). Čísla
    beze změny."""
    uid = test_user.id
    for den in (2, 3, 4):
        t = _den(den)
        await _vecer(db, uid, test_meal, t, krivka=_pizza_dexcom, druha_davka=(90, 2.0),
                     navic=[(t, 9.0, "manual", {})])
    r = await mps._detect_from_protocols(db, uid, test_meal.id,
                                         _krivka_vzestupu=mps._krivka_pizzy_puvodni,
                                         _brana_davek_z_krivky=True,
                                         _cas_z_vrcholu_prednost=True)
    assert r["frequency"] == "3/3"
    assert r["avg_second_rise_time_min"] == 168
    assert r["avg_second_rise_magnitude"] == 2.3
    assert r["suggested_notification_delay_min"] == 153
    assert r["avg_second_dose"] == 2.0
    assert r["protocols_with_second_dose"] == 3
