"""V2b-A1 — co smí do historie jídla, kdy je jídlo „úspěšné", předvýběr
záložky a IOB skupina.

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md)
-------------------------------------------------------------------------
* **K2-2 B (C01):** historie jídla bere **jen dávky přiřazené k tomuto jídlu**
  (``linked_to == "this_meal"``, vazba ``insulin_doses.meal_event_id``);
  korekce ani dávky k jiným jídlům **nikdy** (⛔ žádná „první dávka v okně").
* **Q3 c A (C03):** „úspěch" jen s daty CGM z **≥ 70 %** čtyřhodinového okna
  a **žádnou dírou > 30 min**; jinak „nelze posoudit" (``success = NULL``)
  a do historie nevstoupí.
* **K5-3 (C02, nahrazuje D004):** při **≥ 3 úspěšných podáních** (jídla
  s vlastní dávkou, ne protokoly) je předvybraná záložka „Z historie",
  jinak „Z gramů"; **obě záložky zůstávají** (MIDI se posílá i pod 3,
  jen ``informativni = True``).
* **K4-2 (NEW13):** chybí-li IOB timeline, ``iob_before`` a IOB skupina se
  spočítají přímo z dávek (bez prostřiků, DK3).
* **C22:** jiný text, když historii nelze použít kvůli neznámému poměru porce.

Modelové situace (OTAZKY.md Q3, R2 A/B, V2b.md). Čísla jsou testovací, ne
doporučení dávky. ⭐ Testy s ⭐ na kódu před opravou SPADLY (viz záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V2b-A1.md``).

Výpočet návrhu jde přes SKUTEČNÉ ``suggest_dose`` nad skutečnou DB
(PostgreSQL sandbox) — ⛔ výběr historie se nemonkeypatchuje.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

import services.meal_protocol_service as mps
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.iob_timeline import IOBTimeline
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile
from services import bolus_calculator_service as bcs
from services.iob_service import calculate_iob_at_time


# ── pomůcky ────────────────────────────────────────────────────────────────

def _ted() -> datetime:
    return datetime.now(timezone.utc)


def _den(dni_zpet: int, hodina: int, minuta: int = 0) -> datetime:
    d = _ted() - timedelta(days=dni_zpet)
    return d.replace(hour=hodina, minute=minuta, second=0, microsecond=0)


async def _profil(db, uid, icr=10.0):
    """ICR 10 g/U, ISF 2, cíl 6 ⇒ při CGM 6,0 je korekce 0."""
    db.add(UserProfile(user_id=uid, icr=icr, isf_manual=2.0, target_postmeal=6.0))
    await db.flush()


async def _jidlo(db, uid, meal, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _davka(db, uid, amount, ts, meal_event_id=None, is_prime=False) -> InsulinDose:
    d = InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=is_prime,
    )
    db.add(d)
    await db.flush()
    return d


async def _bazal(db, uid, jednotek=30.0, dni=10):
    """Bazál 30 U/den ⇒ realistické TDD, ať strop G2 (40 % TDD) netvoří
    jen testovací bolusy."""
    for i in range(1, dni + 1):
        db.add(InsulinDose(
            user_id=uid, amount=jednotek, insulin_type="long", insulin_name="Tresiba",
            timestamp=_den(i, 7), source="novopen6", idempotency_key=str(uuid.uuid4()),
        ))
    await db.flush()


async def _protokol(db, me_id) -> MealProtocol:
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def _uspesny(db, p: MealProtocol):
    """Úspěch se tu NEtestuje (to je C03 níž) — jen se nastaví."""
    p.success = True
    p.outcome_evaluated = True
    p.shared_bolus = False
    await db.flush()


async def _historie(db, uid, meal_id, davky: list[list[dict]], bucket="low"):
    """Úspěšné protokoly zapsané přímo (bez builderu) — pro C02/K5-3."""
    for i, bolusy in enumerate(davky):
        db.add(MealProtocol(
            user_id=uid, meal_id=meal_id, meal_event_id=None,
            actions=bolusy + [{"type": "meal", "time_offset_min": 0,
                               "portions": 1.0, "meal_name": "Burrito"}],
            success=True, outcome_evaluated=True, shared_bolus=False,
            iob_cluster_bucket=bucket,
            created_at=_ted() - timedelta(days=i + 1),
        ))
    await db.flush()


def _vlastni(u):
    return {"type": "bolus", "amount": u, "linked_to": "this_meal", "time_offset_min": 5}


async def _navrh(db, uid, meal_id, carbs=None, **kw):
    """Skutečný suggest_dose nad skutečnou DB. CGM 6,0 = cíl, IOB 0."""
    return await bcs.suggest_dose(
        db=db, user_id=uid, meal_id=meal_id, portions=kw.pop("portions", 1.0),
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=carbs,
        current_cgm_timestamp=_ted() - timedelta(minutes=2), cgm_fresh=True,
        portion_unit=kw.pop("portion_unit", "porce"),
        catalog_portion_unit=kw.pop("catalog_portion_unit", "porce"),
        catalog_portion_value=kw.pop("catalog_portion_value", 1.0),
        **kw,
    )


def _cgm(db, uid, ts, value=6.0, **kw):
    db.add(GlucoseReading(
        user_id=uid, value=value, timestamp=ts,
        source=kw.pop("source", "dexcom_g7"),
        idempotency_key=str(uuid.uuid4()), **kw,
    ))


# ═══════════════════════════════════════════════════════════════════════════
# C01 · K2-2 B — do historie jen dávky přiřazené k jídlu
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_c01_korekce_v_10_45_neni_davka_k_obedu(db, test_user, test_meal):
    """⭐ OTAZKY Q3 / R2 B(2b): 10:45 korekce 2 U (nepřiřazená), 12:00 oběd
    zapsán (protokol vzniká HNED), 12:10 sken 6 U. Tři takové obědy.

    Dnes: protokol vidí jen korekci ⇒ historie „oběd = 2 U" ⇒ návrh 2 U.
    Po opravě: bez přiřazené dávky se protokol NEPOUŽIJE (bez sacharidů ⇒
    G7 „nedostatek dat"); po přestavbě protokolu (sken dávky přiřazené
    k obědu) je historie oběda 6 U."""
    uid = test_user.id
    await _profil(db, uid)
    await _bazal(db, uid)
    obedy = []
    for den in (2, 3, 4):
        t = _den(den, 12)
        await _davka(db, uid, 2.0, t - timedelta(minutes=75))       # korekce 10:45
        me = await _jidlo(db, uid, test_meal, t)
        await mps.build_protocol(db, uid, me.id)                    # zapsáno ve 12:00
        await _uspesny(db, await _protokol(db, me.id))
        obedy.append((me, t))

    r = await _navrh(db, uid, test_meal.id)
    assert r["suggested_dose"] is None, (
        f"návrh {r['suggested_dose']} U, meal_dose {r['breakdown']['meal_dose']} U "
        f"z cizí dávky (dnes 2 U = korekce 10:45)"
    )
    assert "G7_insufficient_data" in r["breakdown"]["guardrails_applied"]

    # 12:10 sken 6 U přiřazený k obědu + přestavba protokolu (V2b-A2 volá
    # build_protocol se stejnou signaturou) ⇒ historie oběda = 6 U.
    for me, t in obedy:
        await _davka(db, uid, 6.0, t + timedelta(minutes=10), meal_event_id=me.id)
        await mps.build_protocol(db, uid, me.id)
        await _uspesny(db, await _protokol(db, me.id))
    r = await _navrh(db, uid, test_meal.id)
    assert r["primary_source"] == "midi"
    assert r["suggested_dose"] == 6.0
    assert r["breakdown"]["meal_dose"] == 6.0      # historie oběda = 6 U
    assert r["midi_avg"] == 6.0
    assert r["midi_suggestion"]["count"] == 3


@pytest.mark.asyncio
async def test_c01_davka_k_jinemu_jidlu_se_nikdy_nepouzije(db, test_user, test_meal):
    """⭐ STAV C01: protokoly jen s ``other_meal`` 8 U, sacharidy 50 g, ICR 10
    ⇒ primary ``icr`` 5 U a žádný návrh z historie (dnes 8 U z cizí dávky)."""
    uid = test_user.id
    await _profil(db, uid)
    await _historie(db, uid, test_meal.id, [
        [{"type": "bolus", "amount": 8.0, "linked_to": "other_meal", "time_offset_min": -60}],
    ] * 3)
    r = await _navrh(db, uid, test_meal.id, carbs=50.0)
    assert r["primary_source"] == "icr", r["primary_source"]
    assert r["suggested_dose"] == 5.0
    assert r["midi_suggestion"] is None


@pytest.mark.asyncio
async def test_c01_stary_protokol_bez_znacky_se_nepouzije(db, test_user, test_meal):
    """⭐ Starý protokol (před Sprint 10, bez ``linked_to``) ⇒ dnes „první
    bolus v okně" (fallback). Po K2-2 B se nepoužije — přestavba (V2b-A2)
    ho přepíše se značkami."""
    uid = test_user.id
    await _profil(db, uid)
    await _historie(db, uid, test_meal.id, [
        [{"type": "bolus", "amount": 4.0, "time_offset_min": 0}],
    ] * 3)
    r = await _navrh(db, uid, test_meal.id)
    assert r["suggested_dose"] is None
    assert "G7_insufficient_data" in r["breakdown"]["guardrails_applied"]


def test_c01_pravidlo_davky_k_jidlu_je_jedna_funkce():
    """Kontrakt pro V2b-A2: pravidlo „co smí do historie" je jedna funkce."""
    p = type("P", (), {})()
    p.actions = [
        {"type": "bolus", "amount": 2.0, "linked_to": "unlinked"},
        {"type": "bolus", "amount": 8.0, "linked_to": "other_meal"},
        {"type": "bolus", "amount": 6.0, "linked_to": "this_meal"},
        {"type": "bolus", "amount": 1.0},
        {"type": "meal", "portions": 1.0},
        {"type": "bolus", "amount": 2.5, "linked_to": "this_meal"},
    ]
    assert mps.davky_k_jidlu(p) == [6.0, 2.5]
    p.actions = [{"type": "bolus", "amount": 2.0, "linked_to": "unlinked"}]
    assert mps.davky_k_jidlu(p) == []


# ═══════════════════════════════════════════════════════════════════════════
# C03 · Q3 c A — úspěch jen s ≥ 70 % dat a dírou ≤ 30 min
# ═══════════════════════════════════════════════════════════════════════════

async def _pizza(db, uid, meal, dni=2):
    t = _den(dni, 19)
    me = await _jidlo(db, uid, meal, t)
    await _davka(db, uid, 5.0, t, meal_event_id=me.id)
    await mps.build_protocol(db, uid, me.id)
    return me, t


@pytest.mark.asyncio
async def test_c03_pizza_a_vypadek_senzoru_nelze_posoudit(db, test_user, test_meal):
    """⭐ OTAZKY Q3 c: pizza 19:00, 5 U, senzor vypadne 19:20 (5 hodnot kolem
    6) ⇒ „nelze posoudit" (``success`` NULL, vyhodnoceno) a do historie
    nevstoupí; 80 g, ICR 10 ⇒ návrh 8 U ze sacharidů.
    Dnes: 5 hodnot stačí ⇒ TIR 100 % ⇒ „úspěch" a historie „pizza = 5 U"."""
    uid = test_user.id
    await _profil(db, uid)
    await _bazal(db, uid)
    me, t = await _pizza(db, uid, test_meal)
    for m in range(0, 21, 5):
        _cgm(db, uid, t + timedelta(minutes=m), 6.0 + m / 100)
    await db.flush()

    await mps.evaluate_pending_outcomes(db, uid)
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True
    assert p.success is None, f"success={p.success} (dnes True z 20 min dat)"

    r = await _navrh(db, uid, test_meal.id, carbs=80.0)
    assert r["primary_source"] == "icr"
    assert r["suggested_dose"] == 8.0
    assert r["midi_suggestion"] is None


@pytest.mark.asyncio
async def test_c03_mlady_protokol_s_malo_daty_ceka(db, test_user, test_meal):
    """⭐ Jídlo před 5 h, zatím jen 20 min dat ⇒ ještě se NEvyhodnotí (data
    mohou dorazit synchronizací). Dnes: 5 hodnot ⇒ vyhodnoceno hned."""
    uid = test_user.id
    t = (_ted() - timedelta(hours=5)).replace(second=0, microsecond=0)
    me = await _jidlo(db, uid, test_meal, t)
    await _davka(db, uid, 5.0, t, meal_event_id=me.id)
    await mps.build_protocol(db, uid, me.id)
    for m in range(0, 21, 5):
        _cgm(db, uid, t + timedelta(minutes=m))
    await db.flush()
    await mps.evaluate_pending_outcomes(db, uid)
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is False
    assert p.success is None


@pytest.mark.asyncio
@pytest.mark.parametrize("kadence", [1, 5, 15])
async def test_c03_plna_krivka_je_uspech_pri_kazde_kadenci(db, test_user, test_meal, kadence):
    """Plná křivka 1 min, 5 min i 15 min (Libre historie) ⇒ stejný výsledek
    (úspěch). Pokrytí se měří ČASEM, ne počtem bodů."""
    uid = test_user.id
    me, t = await _pizza(db, uid, test_meal)
    for m in range(0, 241, kadence):
        _cgm(db, uid, t + timedelta(minutes=m), 6.5)
    await db.flush()
    await mps.evaluate_pending_outcomes(db, uid)
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True
    assert p.success is True


@pytest.mark.asyncio
@pytest.mark.parametrize("dira_min,ocekavano", [(25, True), (35, None)])
async def test_c03_dira_nad_30_min_nelze_posoudit(db, test_user, test_meal, dira_min, ocekavano):
    """⭐ (35 min) Díra v datech: 25 min ⇒ úspěch, 35 min ⇒ nelze posoudit
    (pokrytí přitom ~85 %). Dnes: obojí „úspěch"."""
    uid = test_user.id
    me, t = await _pizza(db, uid, test_meal)
    for m in range(0, 241, 5):
        if 100 < m < 100 + dira_min:
            continue
        _cgm(db, uid, t + timedelta(minutes=m), 6.5)
    await db.flush()
    await mps.evaluate_pending_outcomes(db, uid)
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True
    assert p.success is ocekavano


@pytest.mark.asyncio
@pytest.mark.parametrize("druh", ["smazane", "kalibrace", "rucni"])
async def test_c03_smazana_kalibracni_a_rucni_hodnota_se_nepocita(db, test_user, test_meal, druh):
    """⭐ CGM jen v 0–60 min; zbytek okna „vyplní" smazané / kalibrační /
    ruční hodnoty ⇒ reálný CGM pokrývá ~27 % ⇒ nelze posoudit.
    Dnes: dotaz bere všechny řádky ⇒ „úspěch"."""
    uid = test_user.id
    me, t = await _pizza(db, uid, test_meal)
    for m in range(0, 241, 5):
        kw = {}
        if m > 60:
            kw = {"smazane": {"is_deleted": True},
                  "kalibrace": {"is_calibration": True},
                  "rucni": {"source": "manual"}}[druh]
        _cgm(db, uid, t + timedelta(minutes=m), 6.5, **kw)
    await db.flush()
    await mps.evaluate_pending_outcomes(db, uid)
    p = await _protokol(db, me.id)
    assert p.outcome_evaluated is True
    assert p.success is None, f"success={p.success}"


def test_c03_pokryti_a_dira_cista_funkce():
    """Kontrakt pro V2b-A2: pravidlo dostatku dat je jedna čistá funkce."""
    t0 = datetime(2026, 9, 1, 19, 0, tzinfo=timezone.utc)
    plna = [t0 + timedelta(minutes=m) for m in range(0, 241, 5)]
    ok, pokryti, dira = mps.dostatek_dat_cgm(plna, t0)
    assert ok and pokryti == pytest.approx(1.0) and dira == pytest.approx(5.0)
    kratka = [t0 + timedelta(minutes=m) for m in range(0, 21, 5)]
    ok, pokryti, dira = mps.dostatek_dat_cgm(kratka, t0)
    assert not ok and pokryti < 0.7 and dira > 30
    assert mps.dostatek_dat_cgm([], t0)[0] is False


# ═══════════════════════════════════════════════════════════════════════════
# C02 · K5-3 — předvýběr záložky podle počtu úspěšných PODÁNÍ
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
@pytest.mark.parametrize("podani", [0, 1, 2])
async def test_k5_3_pod_3_podani_je_predvybrano_z_gramu(db, test_user, test_meal, podani):
    """⭐ R2 A: burrito 60 g, ICR 10, úspěšně 9 U ⇒ pod 3 podání hlavní
    „Z gramů" 6 U; záložka „Z historie" 9 U ZŮSTÁVÁ (informativní).
    Dnes: od 1 podání je hlavní historie 9 U."""
    uid = test_user.id
    await _profil(db, uid)
    await _historie(db, uid, test_meal.id, [[_vlastni(9.0)]] * podani)
    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["primary_source"] == "icr", r["primary_source"]
    assert r["suggested_dose"] == 6.0
    assert r["icr_suggestion"]["dose"] == 6.0
    if podani == 0:
        assert r["midi_suggestion"] is None
    else:
        assert r["midi_suggestion"]["dose"] == 9.0          # záložka zůstává
        assert r["midi_suggestion"]["informativni"] is True
        assert r["midi_suggestion"]["count"] == podani
        assert r["midi_suggestion"]["min_podani"] == 3


@pytest.mark.asyncio
async def test_k5_3_od_3_podani_je_predvybrana_historie(db, test_user, test_meal):
    """3 úspěšná podání ⇒ hlavní „Z historie" 9 U, „Z gramů" 6 U zůstává."""
    uid = test_user.id
    await _profil(db, uid)
    await _historie(db, uid, test_meal.id, [[_vlastni(9.0)]] * 3)
    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["primary_source"] == "midi"
    assert r["suggested_dose"] == 9.0
    assert r["midi_suggestion"]["informativni"] is False
    assert r["icr_suggestion"]["dose"] == 6.0


@pytest.mark.asyncio
async def test_k5_3_pocitaji_se_podani_ne_protokoly(db, test_user, test_meal):
    """⭐ 3 úspěšné protokoly, ale jen 2 s vlastní dávkou (třetí má jen
    korekci) ⇒ 2 podání ⇒ hlavní „Z gramů"; bez sacharidů G7.
    Dnes: 3 protokoly ⇒ hlavní historie."""
    uid = test_user.id
    await _profil(db, uid)
    await _historie(db, uid, test_meal.id, [
        [_vlastni(9.0)], [_vlastni(9.0)],
        [{"type": "bolus", "amount": 2.0, "linked_to": "unlinked", "time_offset_min": -60}],
    ])
    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["primary_source"] == "icr"
    assert r["midi_suggestion"]["count"] == 2
    assert r["confidence"] == "low"

    r = await _navrh(db, uid, test_meal.id)                   # bez sacharidů
    assert r["suggested_dose"] is None
    assert "G7_insufficient_data" in r["breakdown"]["guardrails_applied"]


@pytest.mark.asyncio
async def test_k5_3_icr_zaporne_pod_3_podani_je_vyzva_k_jidlu(db, test_user, test_meal):
    """Hlavní je „Z gramů" a čistá potřeba ze sacharidů je záporná ⇒ stejná
    odpověď jako dnes, když je ICR jediný zdroj (výzva k jídlu), ⛔ ne tichá
    nula s informativní historií. (Směr: méně inzulinu.)"""
    uid = test_user.id
    await _profil(db, uid)
    await _historie(db, uid, test_meal.id, [[_vlastni(9.0)]])
    r = await bcs.suggest_dose(
        db=db, user_id=uid, meal_id=test_meal.id, portions=1.0,
        current_cgm=4.2, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=5.0,
        current_cgm_timestamp=_ted() - timedelta(minutes=2), cgm_fresh=True,
        portion_unit="porce", catalog_portion_unit="porce", catalog_portion_value=1.0,
    )
    # ICR: 0,5 U + korekce (4,2 − 6)/2 = −0,9 ⇒ −0,4 < 0 ⇒ výzva k jídlu;
    # historie (9 − 0,9 = 8,1 U, 1 podání) je jen informativní.
    assert r.get("eat_carbs_instead") is True, r


# ═══════════════════════════════════════════════════════════════════════════
# NEW13 · K4-2 — IOB skupina z dávek, když timeline chybí
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_new13_stare_jidlo_bez_timeline_dostane_iob_skupinu(db, test_user, test_meal):
    """⭐ Jídlo 200 dní staré, IOB timeline prázdná, korekce 3 U 1 h před
    ⇒ ``iob_before`` > 0 a skupina vyplněná (dnes NULL ⇒ se sacharidy se
    záznam nepoužije nikdy). Vlastní dávka jídla a prostřik se nepočítají."""
    uid = test_user.id
    t = _den(200, 12)
    me = await _jidlo(db, uid, test_meal, t)
    korekce = await _davka(db, uid, 3.0, t - timedelta(hours=1))
    await _davka(db, uid, 4.0, t - timedelta(minutes=10), meal_event_id=me.id)  # vlastní
    await _davka(db, uid, 2.0, t - timedelta(minutes=5), is_prime=True)         # prostřik
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)

    ocekavane, _ = calculate_iob_at_time([korekce], t)
    assert p.iob_before is not None, "dnes NULL (timeline chybí)"
    assert p.iob_before == pytest.approx(round(ocekavane, 2), abs=0.01)
    assert p.iob_before > 0
    assert p.iob_cluster_bucket in ("medium", "high")


@pytest.mark.asyncio
async def test_new13_bez_davek_je_skupina_low(db, test_user, test_meal):
    """⭐ Žádná dávka v okně DIA ⇒ IOB 0 ⇒ skupina „low" (dnes NULL)."""
    uid = test_user.id
    t = _den(200, 12)
    me = await _jidlo(db, uid, test_meal, t)
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    assert p.iob_before == 0.0
    assert p.iob_cluster_bucket == "low"


@pytest.mark.asyncio
async def test_new13_timeline_ma_prednost(db, test_user, test_meal):
    """Když timeline v čase jídla existuje, bere se jako dosud (beze změny)."""
    uid = test_user.id
    t = _den(3, 12)
    me = await _jidlo(db, uid, test_meal, t)
    await _davka(db, uid, 3.0, t - timedelta(hours=1))
    db.add(IOBTimeline(user_id=uid, timestamp=t, iob_value=0.3,
                       calculation_basis="pen_scan"))
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    assert p.iob_before == 0.3
    assert p.iob_cluster_bucket == "low"


# ═══════════════════════════════════════════════════════════════════════════
# C22 — text, když historii nelze použít (neznámý poměr porce)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_c22_neznamy_pomer_porce_se_sacharidy_nerika_nedoporucuji(db, test_user):
    """⭐ meal_id 0, 100 g bez katalogu, sacharidy 30 g, ICR 10 ⇒ 3 U a text
    „historii nelze použít … spočítaný ze sacharidů" — ⛔ ne „Nedoporučuji
    dávku" (dnes první varování říká, že dávku nedoporučuje, a vedle je 3 U)."""
    uid = test_user.id
    await _profil(db, uid)
    r = await bcs.suggest_dose(
        db=db, user_id=uid, meal_id=0, portions=100.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=30.0,
        current_cgm_timestamp=_ted() - timedelta(minutes=2), cgm_fresh=True,
        portion_unit="g",
    )
    assert r["suggested_dose"] == 3.0
    assert r["primary_source"] == "icr"
    texty = " ".join(r["warnings"])
    assert "Nedoporučuji" not in texty, r["warnings"][0]
    assert "Historii tohoto jídla nelze použít" in texty
    assert "G_portion_unresolved" in r["breakdown"]["guardrails_applied"]
