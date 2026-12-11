"""V4-PIZZA — O102 B + O103 B (pizza efekt, před nasazením B2).

ROZHODNUTÍ (docs/audit-realizace-2026-09-25/PRUBEH.md, „🔌 V4 — otázky")
------------------------------------------------------------------------------
* **O102 → B** (26. 9. 2026 večer): 🗣️ *„O102 ok dle tveho doporuceni"* ⇒
  cesta „z tvých druhých dávek" je **bez závislosti na křivce CGM**: do
  vzorku druhých dávek se počítá každý večer (vyhodnocený protokol jídla),
  kdy sis druhou dávku píchl — bez ohledu na tvar křivky (dosavadní „brána"
  ≥ 10 bodů / první vrchol / údolí u výchozí hodnoty / něco po údolí pro
  cestu z dávek zrušena). Cesta „z druhého vzestupu" (O94 B) beze změny.
* **O103 → B** (26. 9. 2026 večer, dočasně do projektu „🍕🧠 Učení pizza
  efektu" po auditu): 🗣️ *„ok udelejme to jako dalsi projekt po auditu"* ⇒
  čas připomínky = **medián času tvých druhých dávek** (tvůj obvyklý čas,
  ⛔ bez dosavadních −15 min — je to čas, kdy sis skutečně píchl) má
  přednost; **vrchol CGM − 15 jen když druhé dávky nemáš** (beze změny).
* ⛔ Beze změny: velikost druhé dávky (``second_doses`` = první „druhá dávka"
  večera, ``_normalize_second_dose``, meze), prahy detekce, návrh dávky
  (``bolus_calculator_service``), uložené ``cgm_before``, cesta z čisté
  křivky (O94 B). Mění se jen KTERÉ večery se počítají do cesty z dávek
  a PRIORITA času.
* **DK11** — výpis přestavby historie ukáže PŘED / PO a příčinu
  („O94" / „O102" / „O103" / „přestavba dat"); změna čísla druhé dávky se
  označí (smí ji způsobit jen jiný počet večerů v průměru).

⭐ = na kódu před V4-PIZZA SPADL (záznam ``vlny/zaznamy/V4-PIZZA.md``).
Čísla jsou testovací, ne doporučení dávky.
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

DEXCOM = "dexcom_g7"


# ── pomůcky (stejné jako test_o94_pizza_krivka_2026_09_26) ──────────────────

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


def _davka(db, uid, amount, ts, meal_event_id=None) -> None:
    db.add(InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=False,
    ))


def _cgm(db, uid, ts, value, source=DEXCOM):
    db.add(GlucoseReading(
        user_id=uid, value=round(value, 2), timestamp=ts, source=source,
        idempotency_key=str(uuid.uuid4()),
    ))


def _lin(m, body):
    for (m0, v0), (m1, v1) in zip(body, body[1:]):
        if m0 <= m <= m1:
            return v0 + (v1 - v0) * (m - m0) / (m1 - m0)
    return body[-1][1]


async def _vecer(db, uid, meal, t, *, krivka, minuty=range(3, 241, 5),
                 druha_davka=None, portion=1.0):
    """Večeře v ``t`` + 5 U k jídlu; Dexcom podle ``krivka``; volitelně druhá
    dávka ``(minuta, U)`` (nepřiřazená — typická druhá dávka pizzy)."""
    me = await _jidlo(db, uid, meal, t, portion)
    _davka(db, uid, 5.0, t, meal_event_id=me.id)
    if druha_davka:
        _davka(db, uid, druha_davka[1], t + timedelta(minutes=druha_davka[0]))
    _cgm(db, uid, t - timedelta(minutes=2), krivka(0))
    for m in minuty:
        _cgm(db, uid, t + timedelta(minutes=m), krivka(m))
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me.id)
        .execution_options(populate_existing=True)
    )).scalar_one()
    p.outcome_evaluated = True
    await db.flush()
    return p


# Večer, kdy se glykémie po první dávce VRÁTILA k výchozí (údolí 6,5 < 6,0 + 1,0),
# druhý vzestup žádný (7,0 − 6,5 < 1,5).
def _vratila_se(m):
    return _lin(m, [(0, 6.0), (60, 10.0), (120, 6.5), (240, 7.0)])


# Večer, kdy glykémie po první dávce NEKLESLA zpátky (údolí 8,5 při výchozí 6,0).
def _nevratila_se(m):
    return _lin(m, [(0, 6.0), (60, 10.0), (120, 8.5), (240, 8.0)])


# Čistá pizza: 6,0 → 9,0 (40.) → 6,3 (100.) → druhý vrchol 9,0 ve 150. min → 8,0.
def _pizza_vrchol_150(m):
    return _lin(m, [(0, 6.0), (40, 9.0), (100, 6.3), (150, 9.0), (240, 8.0)])


# ═══════════════════════════════════════════════════════════════════════════
# O102 B — cesta „z tvých druhých dávek" bez CGM
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o102_pet_vecheru_tri_bez_navratu_nabidka_2u(db, test_user, test_meal):
    """⭐ Modelová situace O102: 5 večerů s pizzou, pokaždé 2 U v 19:30
    (90 min po jídle). 3 večery se glykémie po první dávce nevrátila
    k výchozí (údolí 8,5 při 6,0). Dnes: ty 3 se do druhých dávek nepočítají
    ⇒ 2/5 ⇒ appka NENABÍDNE NIC. Po B: 5/5 ⇒ nabídka ~2 U v tvém čase 90 min."""
    uid = test_user.id
    for den in (2, 3):
        await _vecer(db, uid, test_meal, _den(den), krivka=_vratila_se, druha_davka=(90, 2.0))
    for den in (4, 5, 6):
        await _vecer(db, uid, test_meal, _den(den), krivka=_nevratila_se, druha_davka=(90, 2.0))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 5
    assert r["protocols_with_second_dose"] == 5, r
    assert r["frequency"] == "5/5", r
    assert r["detected"] is True
    assert r["avg_second_dose"] == 2.0
    assert r["second_dose_sample_count"] == 5
    # druhý vzestup (O94 B, čistá křivka) nikde ⇒ čas z dávek, ⭐ O103 B bez −15
    assert r["avg_second_rise_time_min"] is None
    assert r["avg_second_delay_min"] == 90
    assert r["suggested_notification_delay_min"] == 90, r


@pytest.mark.asyncio
async def test_o102_vecer_bez_cgm_se_do_davek_pocita(db, test_user, test_meal):
    """⭐ O102 B: večery, kdy senzor vůbec neměřil (výpadek, telefon doma),
    ale druhou dávku sis píchl ⇒ do cesty z dávek se počítají. Dnes: bez
    CGM (< 10 bodů) se večer přeskočí celý ⇒ 0/3."""
    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=_vratila_se, minuty=(),
                     druha_davka=(75, 1.5))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 3, r
    assert r["detected"] is True
    assert r["avg_second_dose"] == 1.5
    assert r["suggested_notification_delay_min"] == 75


@pytest.mark.asyncio
async def test_o102_straz_velikost_prumer_a_porce(db, test_user, test_meal):
    """Stráž velikosti (⛔ vzorec beze změny): druhé dávky 2 / 3 / 1 U na
    večerech, které projdou i dnešní branou ⇒ průměr 2,0 U; porce 1,5×
    (katalog 1 porce) ⇒ 3,0 U. Prošlo před i po."""
    uid = test_user.id
    for den, u in ((2, 2.0), (3, 3.0), (4, 1.0)):
        await _vecer(db, uid, test_meal, _den(den), krivka=_vratila_se, druha_davka=(90, u))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 3
    assert r["avg_second_dose"] == 2.0
    r2 = await mps._detect_from_protocols(db, uid, test_meal.id, portion_multiplier=1.5,
                                          catalog_portion_value=1.0)
    assert r2["avg_second_dose"] == 3.0
    assert r2["second_dose_basis"] == "scaled_to_portion"


@pytest.mark.asyncio
async def test_o102_straz_jine_jidlo_v_okne_davky_dal_vyradi(db, test_user, test_meal):
    """Stráž: pravidla, CO je druhá dávka, se nemění — jiné jídlo v okně
    druhé dávky (svačina 60. min, dávka 75. min) večer z cesty dávek dál
    vyřadí, i když je křivka „bez návratu" (tedy ani po B to není pizza)."""
    uid = test_user.id
    for den in (2, 3, 4):
        t = _den(den)
        await _jidlo(db, uid, test_meal, t + timedelta(minutes=60))
        await _vecer(db, uid, test_meal, t, krivka=_nevratila_se, druha_davka=(75, 2.0))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    # 6 jídel test_meal (3 večeře + 3 „svačiny"), vyhodnocené jsou jen večeře
    assert r["protocols_with_second_dose"] == 0, r
    assert r["avg_second_dose"] is None


# ═══════════════════════════════════════════════════════════════════════════
# O103 B — čas připomínky: tvůj obvyklý čas má přednost
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o103_obvykly_cas_60_ma_prednost_pred_vrcholem_150(db, test_user, test_meal):
    """⭐ Modelová situace O103: druhou dávku si obvykle píchneš 60 min po
    pizze, druhý vrchol glykémie bývá ve 150 min. Dnes: vrchol má přednost ⇒
    připomínka ve 150 − 15 = 135 min. Po B: tvůj obvyklý čas = 60 min."""
    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=_pizza_vrchol_150,
                     minuty=range(0, 241, 10), druha_davka=(60, 2.0))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    # rozpoznání vzestupu (O94 B) beze změny — vrchol je dál vidět
    assert r["avg_second_rise_time_min"] == 150, r
    assert r["avg_second_delay_min"] == 60
    assert r["avg_second_dose"] == 2.0
    assert r["suggested_notification_delay_min"] == 60, r


@pytest.mark.asyncio
async def test_o103_straz_bez_druhych_davek_vrchol_minus_15(db, test_user, test_meal):
    """Stráž O103 B: druhé dávky nemáš ⇒ čas z vrcholu CGM − 15 BEZE ZMĚNY
    (150 − 15 = 135). Rozpoznání vzestupu z čisté křivky beze změny."""
    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=_pizza_vrchol_150,
                     minuty=range(0, 241, 10))
    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["detected"] is True
    assert r["frequency"] == "3/3"
    assert r["avg_second_rise_time_min"] == 150
    assert r["avg_second_rise_magnitude"] == 2.7
    assert r["protocols_with_second_dose"] == 0
    assert r["avg_second_dose"] is None
    assert r["suggested_notification_delay_min"] == 135


# ═══════════════════════════════════════════════════════════════════════════
# Režimy „před" (jen pro výpis přestavby) = přesně dnešní čísla
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_rezim_pred_v4_pizza_je_dnesni(db, test_user, test_meal):
    """Stráž výpisu: režim „O94 B bez O102/O103" (``_brana_davek_z_krivky``
    + ``_cas_z_vrcholu_prednost``) dá PŘESNĚ čísla kódu před V4-PIZZA:
    model O102 ⇒ 2/5, nic; model O103 ⇒ 135."""
    uid = test_user.id
    for den in (2, 3):
        await _vecer(db, uid, test_meal, _den(den), krivka=_vratila_se, druha_davka=(90, 2.0))
    for den in (4, 5, 6):
        await _vecer(db, uid, test_meal, _den(den), krivka=_nevratila_se, druha_davka=(90, 2.0))
    r = await mps._detect_from_protocols(db, uid, test_meal.id, _brana_davek_z_krivky=True,
                                         _cas_z_vrcholu_prednost=True)
    assert r["frequency"] == "2/5"
    assert r["detected"] is False
    assert r["protocols_with_second_dose"] == 2
    assert r["suggested_notification_delay_min"] == 75  # 90 − 15 (dnešní vzorec)


# ═══════════════════════════════════════════════════════════════════════════
# DK11 — výpis přestavby historie
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_prestavba_vypise_o102_o103_a_zmenu_cisla(db, test_user, test_meal):
    """⭐ Přestavba nanečisto: model O102 se dvěma velikostmi — 2 večery
    „vrátila se" s 2 U, 3 večery „bez návratu" s 3 U (vše v 90. min).
    PŘED (dnešní aplikace): 2/5 ⇒ nabídka NE. PO: 5/5 ⇒ ANO, ~2,6 U
    (průměr 2+2+3+3+3 = 13/5), čas 90 min. Příčina O102 (+ O103 u času);
    číslo druhé dávky se změnilo jen počtem večerů ⇒ označeno, ne ⛔."""
    from scripts import prestavba_historie_jidel as skript

    uid = test_user.id
    for den in (2, 3):
        await _vecer(db, uid, test_meal, _den(den), krivka=_vratila_se, druha_davka=(90, 2.0))
    for den in (4, 5, 6):
        await _vecer(db, uid, test_meal, _den(den), krivka=_nevratila_se, druha_davka=(90, 3.0))
    await db.commit()
    vystup: list[str] = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=False, zaloha=False, user_ids=[uid],
                                    vypis=vystup.append)
    zmeny = souhrn["uzivatele"][uid]["o94"]
    assert len(zmeny) == 1, zmeny
    z = zmeny[0]
    assert z["pred"]["detected"] is False and z["po"]["detected"] is True
    assert z["po"]["dose"] == 2.6
    assert z["po"]["delay"] == 90
    assert "O102" in z["priciny"], z
    assert z["pricina_o94"] is False
    assert z["zmena_cisla"] is not None and z["zmena_cisla"]["chyba"] is False, z
    text = "\n".join(vystup)
    assert "O102" in text and "NE → ANO" in text
    assert "⛔" not in text, text


@pytest.mark.asyncio
async def test_prestavba_zmena_cisla_pri_stejne_nabidce_se_vypise(db, test_user, test_meal):
    """⭐ DK11: nabídka i čas stejné, ale O102 přidá večery s jinou dávkou ⇒
    číslo se posune (3 večery s 2 U projdou dnešní branou, 2 „bez návratu"
    s 4 U ne): PŘED 3/5 ~2,0 U → PO 5/5 ~2,8 U. Dnes by ve výpisu nebylo
    (klíč jen nabídka + čas) ⇒ musí se vypsat s označením čísla."""
    from scripts import prestavba_historie_jidel as skript

    uid = test_user.id
    for den in (2, 3, 4):
        await _vecer(db, uid, test_meal, _den(den), krivka=_vratila_se, druha_davka=(90, 2.0))
    for den in (5, 6):
        await _vecer(db, uid, test_meal, _den(den), krivka=_nevratila_se, druha_davka=(90, 4.0))
    await db.commit()
    vystup: list[str] = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=False, zaloha=False, user_ids=[uid],
                                    vypis=vystup.append)
    zmeny = souhrn["uzivatele"][uid]["o94"]
    assert len(zmeny) == 1, zmeny
    z = zmeny[0]
    assert z["pred"]["dose"] == 2.0 and z["po"]["dose"] == 2.8, z
    assert z["pred"]["delay"] == 75 and z["po"]["delay"] == 90
    assert set(z["priciny"]) >= {"O102", "O103"}, z
    assert z["zmena_cisla"]["chyba"] is False
    assert "3 → 5" in z["zmena_cisla"]["text"], z
    text = "\n".join(vystup)
    assert "číslo druhé dávky" in text and "O102" in text


def test_vypis_nevysvetlena_zmena_cisla_je_chyba():
    """Stráž výpisu (čistá funkce): když se číslo druhé dávky pohne na vrstvě,
    která ho měnit nesmí (O103 = jen čas; O102 při stejném počtu večerů),
    výpis to označí ⛔ (signál chyby, NESPOUŠTĚT ostře)."""
    from scripts import prestavba_historie_jidel as skript

    def z(dose, n, detected=True, delay=90):
        return {"nazev": "X", "detected": detected, "delay": delay, "dose": dose,
                "vzorku": n, "frequency": f"{n}/5", "rucni": False}

    pred = z(2.0, 3, delay=75)
    ok = skript._zmena_cisla(pred, {"produkce": z(2.0, 3, delay=75), "o94": z(2.0, 3, delay=75),
                                    "o102": z(2.8, 5, delay=75), "nove": z(2.8, 5)})
    assert ok["chyba"] is False and "3 → 5" in ok["text"]
    spatne = skript._zmena_cisla(pred, {"produkce": z(2.0, 3, delay=75),
                                        "o94": z(2.0, 3, delay=75),
                                        "o102": z(2.0, 3, delay=75), "nove": z(2.5, 3)})
    assert spatne["chyba"] is True and "O103" in spatne["text"]
    spatne2 = skript._zmena_cisla(pred, {"produkce": z(2.0, 3, delay=75),
                                         "o94": z(2.0, 3, delay=75),
                                         "o102": z(2.4, 3, delay=75), "nove": z(2.4, 3)})
    assert spatne2["chyba"] is True and "O102" in spatne2["text"]
    assert skript._zmena_cisla(pred, {r: z(2.0, 3) for r in skript._REZIMY_PIZZY}) is None
