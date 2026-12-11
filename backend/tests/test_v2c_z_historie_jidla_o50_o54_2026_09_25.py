"""V2c-Z — historie jídla: pizza efekt, zamrzlý senzor, prioritní senzor,
IOB před jídlem (rozhodnutí majitele O50, O51, O53, O54).

ROZHODNUTÍ MAJITELE (docs/audit-realizace-2026-09-25/PRUBEH.md → „Rozhodnutí
majitele na konci V2b", 25. 9. 2026: *„O49–O54 dle doporučení"*)
------------------------------------------------------------------------------
* **O50 (c):** druhá dávka pizza efektu ⛔ nebere dávky přiřazené k **jinému**
  jídlu (``other_meal``) ani prostřik (DK3); nepřiřazené dávky dál ano
  (striktní K2-2 B by detekci pizzy vypnulo).
* **O51 (b):** body s ``quality_flag`` (frozen / warmup / sensor_expired /
  sensor_inactive) se nepočítají do pokrytí ani metrik ⇒ jídlo pak vyjde
  „nelze posoudit" (DK11: zamrzlá hodnota je neznalost, ne výsledek).
* **O53 (b):** úspěch jídla jen z **prioritního senzoru** (DK2); druhý senzor
  **celý**, jen když prioritní okno nepokryje (⛔ nemíchat body obou); bez
  nastavené priority senzor s větším pokrytím, při shodě hustší.
* **O54 (b):** vlastní dávka jídla se do „IOB před jídlem" (``iob_before``,
  IOB skupina) ⛔ nepočítá — v obou cestách (časová osa IOB i výpočet
  z dávek).

Modelové situace = PRUBEH.md „🍽️ V2b — otázky" (O50, O51, O53, O54). Čísla
jsou testovací, ne doporučení dávky. ⭐ = na kódu před opravou SPADL (záznam
``docs/audit-realizace-2026-09-25/vlny/zaznamy/V2c-Z.md``).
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
from models.meal import Meal
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile
from services.iob_service import calculate_iob_at_time


# ── pomůcky ────────────────────────────────────────────────────────────────

def _ted() -> datetime:
    return datetime.now(timezone.utc)


def _den(dni_zpet: int, hodina: int, minuta: int = 0) -> datetime:
    d = _ted() - timedelta(days=dni_zpet)
    return d.replace(hour=hodina, minute=minuta, second=0, microsecond=0)


async def _jidlo(db, uid, meal, ts) -> MealEvent:
    me = MealEvent(
        user_id=uid, meal_id=meal.id, meal_name_snapshot=meal.name,
        idempotency_key=str(uuid.uuid4()), timestamp=ts,
        portion_value=1.0, portion_unit="porce", source="mobile",
    )
    db.add(me)
    await db.flush()
    return me


async def _jine_jidlo(db, uid, test_meal, key="dezert", name="Dezert") -> Meal:
    m = Meal(
        user_id=uid, category_id=test_meal.category_id,
        category_snapshot=test_meal.category_snapshot, key=key, name=name,
        name_normalized=name.lower(), default_portion_unit="porce",
        default_portion_value=1.0, is_favorite=False, is_active=True,
    )
    db.add(m)
    await db.flush()
    return m


async def _davka(db, uid, amount, ts, meal_event_id=None, is_prime=False) -> InsulinDose:
    d = InsulinDose(
        user_id=uid, amount=amount, insulin_type="rapid", insulin_name="NovoRapid",
        timestamp=ts, source="novopen6", idempotency_key=str(uuid.uuid4()),
        meal_event_id=meal_event_id, is_prime=is_prime,
    )
    db.add(d)
    await db.flush()
    return d


def _cgm(db, uid, ts, value, source="dexcom_g7", **kw):
    db.add(GlucoseReading(
        user_id=uid, value=round(value, 2), timestamp=ts, source=source,
        idempotency_key=str(uuid.uuid4()), **kw,
    ))


async def _protokol(db, me_id) -> MealProtocol:
    return (await db.execute(
        select(MealProtocol).where(MealProtocol.meal_event_id == me_id)
        .execution_options(populate_existing=True)
    )).scalar_one()


async def _priorita(db, uid, preferred: str | None):
    """Priorita CGM v profilu (``data_source_preferences["cgm"]``)."""
    prefs = (
        {"cgm": {"mode": "prefer", "preferred": preferred}} if preferred
        else {"cgm": {"mode": "latest"}}
    )
    db.add(UserProfile(user_id=uid, icr=10.0, isf_manual=2.0,
                       target_postmeal=6.0, data_source_preferences=prefs))
    await db.flush()


# ═══════════════════════════════════════════════════════════════════════════
# O50 — pizza efekt ⛔ nebere dávky k jinému jídlu (other_meal) ani prostřik
# ═══════════════════════════════════════════════════════════════════════════

def _krivka_dva_vzestupy(m: int) -> float:
    """6 → 9 (40 min) → 6,3 (100 min) → 9 (180 min) → klesá."""
    if m <= 40:
        return 6.0 + 3.0 * m / 40
    if m <= 100:
        return 9.0 - 2.7 * (m - 40) / 60
    if m <= 180:
        return 6.3 + 2.7 * (m - 100) / 80
    return 9.0 - (m - 180) / 60


async def _vecere(db, uid, meal, den, krivka):
    t = _den(den, 18)
    me = await _jidlo(db, uid, meal, t)
    await _davka(db, uid, 5.0, t, meal_event_id=me.id)          # 5 U k večeři
    for m in range(0, 241, 10):
        _cgm(db, uid, t + timedelta(minutes=m), krivka(m))
    await db.flush()
    return me, t


async def _postav_a_oznac(db, uid, me):
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    p.outcome_evaluated = True
    p.cgm_before = 6.0
    await db.flush()
    return p


@pytest.mark.asyncio
async def test_o50_dezert_jako_jine_jidlo_neni_pizza(db, test_user, test_meal):
    """⭐ O50 (PRUBEH): večeře 18:00, 5 U přiřazené. V 19:15 dezert zapsaný
    jako JINÉ jídlo a k němu 2 U (``other_meal``). Glykémie po dezertu
    podruhé vystoupá. Tři takové večery.

    Dnes: 2 U v 19:15 (other_meal) se berou jako „MIDI druhá dávka" ⇒ druhý
    vzestup od dezertu se nepotlačí ⇒ večeře „má pizza efekt" (3/3) ⇒ appka
    příště nabídne druhou dávku navíc (riziko hypa).
    Po opravě: dávka k jinému jídlu není druhou dávkou tohohle jídla ⇒
    vzestup od dezertu se potlačí ⇒ nedetekováno."""
    uid = test_user.id
    dezert = await _jine_jidlo(db, uid, test_meal)
    for den in (2, 3, 4):
        me, t = await _vecere(db, uid, test_meal, den, _krivka_dva_vzestupy)
        me_d = await _jidlo(db, uid, dezert, t + timedelta(minutes=75))
        await _davka(db, uid, 2.0, t + timedelta(minutes=75), meal_event_id=me_d.id)
        p = await _postav_a_oznac(db, uid, me)
        assert any(a.get("linked_to") == "other_meal" for a in p.actions)

    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocol_count"] == 3
    assert r["detected"] is False, (
        f"dezert (other_meal) se tváří jako pizza efekt: {r['frequency']}, "
        f"druhé dávky {r['protocols_with_second_dose']}"
    )


@pytest.mark.asyncio
async def test_o50_davka_k_jinemu_jidlu_neni_druha_davka(db, test_user, test_meal):
    """⭐ O50: dávka 2 U v 19:15 přiřazená k JINÉMU jídlu (svačina 17:30,
    tedy mimo kontrolu „jiné jídlo v okně druhé dávky"), glykémie rovná.

    Dnes: 3/3 protokoly „mají druhou dávku" 2 U ⇒ ``detected`` True a
    ``avg_second_dose`` 2 U. Po opravě: other_meal se do druhé dávky nebere."""
    uid = test_user.id
    svacina = await _jine_jidlo(db, uid, test_meal, key="svacina", name="Svačina")
    for den in (2, 3, 4):
        me, t = await _vecere(db, uid, test_meal, den, lambda m: 6.5)
        me_s = await _jidlo(db, uid, svacina, t - timedelta(minutes=30))
        await _davka(db, uid, 2.0, t + timedelta(minutes=75), meal_event_id=me_s.id)
        await _postav_a_oznac(db, uid, me)

    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 0, r
    assert r["detected"] is False
    assert r["avg_second_dose"] is None


@pytest.mark.asyncio
async def test_o50_nepriazena_druha_davka_se_dal_bere(db, test_user, test_meal):
    """Stráž O50 (c): NEpřiřazená dávka 2 U v 19:15 (typická druhá dávka
    pizzy — auto-párování „1 jídlo = 1 dávka" ji k jídlu nepřiřadí) se do
    druhé dávky bere dál ⇒ detekce pizzy nezmizí."""
    uid = test_user.id
    for den in (2, 3, 4):
        me, t = await _vecere(db, uid, test_meal, den, lambda m: 6.5)
        await _davka(db, uid, 2.0, t + timedelta(minutes=75))       # unlinked
        await _postav_a_oznac(db, uid, me)

    r = await mps._detect_from_protocols(db, uid, test_meal.id)
    assert r["protocols_with_second_dose"] == 3, r
    assert r["detected"] is True
    assert r["avg_second_dose"] == 2.0


def test_o50_pravidlo_druhe_davky_je_jedna_funkce():
    """⭐ Pravidlo „co smí být druhou dávkou pizzy" je jedna čistá funkce."""
    assert mps.je_druha_davka_pizzy(
        {"type": "bolus", "time_offset_min": 75, "linked_to": "unlinked"})
    assert mps.je_druha_davka_pizzy(
        {"type": "bolus", "time_offset_min": 75, "linked_to": "this_meal"})
    # starý protokol bez značky (před Sprint 10) ⇒ jako dosud
    assert mps.je_druha_davka_pizzy({"type": "bolus", "time_offset_min": 75})
    assert not mps.je_druha_davka_pizzy(
        {"type": "bolus", "time_offset_min": 75, "linked_to": "other_meal"})
    assert not mps.je_druha_davka_pizzy(
        {"type": "bolus", "time_offset_min": 20, "linked_to": "unlinked"})
    assert not mps.je_druha_davka_pizzy(
        {"type": "bolus", "time_offset_min": 75, "linked_to": "unlinked",
         "is_prime": True})
    assert not mps.je_druha_davka_pizzy({"type": "meal", "time_offset_min": 75})


# ═══════════════════════════════════════════════════════════════════════════
# O51 — zamrzlý senzor (quality_flag) se nepočítá do pokrytí ani metrik
# ═══════════════════════════════════════════════════════════════════════════

async def _obed_zamrzly(db, uid, meal, flag):
    """O51: oběd 12:00, 6 U. Senzor ve 12:40 zamrzne a do 15:00 posílá
    každých 5 min 6,2 s příznakem ``flag``; od 15:00 zase čisté hodnoty."""
    t = _den(2, 12)
    me = await _jidlo(db, uid, meal, t)
    await _davka(db, uid, 6.0, t, meal_event_id=me.id)
    for m in range(0, 241, 5):
        if 40 <= m < 180:
            _cgm(db, uid, t + timedelta(minutes=m), 6.2, quality_flag=flag)
        else:
            _cgm(db, uid, t + timedelta(minutes=m), 6.5 + m / 200)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    return await _protokol(db, me.id)


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", ["frozen", "warmup", "sensor_expired", "sensor_inactive"])
async def test_o51_zamrzly_senzor_nelze_posoudit(db, test_user, test_meal, flag):
    """⭐ O51 (PRUBEH): zamrzlé 6,2 od 12:40 do 15:00 ⇒ díra 140 min ⇒
    „nelze posoudit" (``success`` NULL, vyhodnoceno, metriky NULL).
    Dnes: pokrytí 100 %, TIR 100 %, nadir 6,2 ⇒ „úspěch" (6 U „osvědčená")."""
    uid = test_user.id
    p = await _obed_zamrzly(db, uid, test_meal, flag)
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert stav == mps.NELZE_POSOUDIT, f"{stav}: success={p.success}, TIR={p.time_in_range_pct}"
    assert p.success is None
    assert p.outcome_evaluated is True
    assert p.time_in_range_pct is None


@pytest.mark.asyncio
async def test_o51_trend_unreliable_se_pocita(db, test_user, test_meal):
    """Stráž: ``trend_unreliable`` (jen chybí šipka, hodnota je platná) se
    do pokrytí počítá dál — stejně jako ve statistikách
    (``cgm_ingest_guard.STATS_EXCLUDED_FLAGS``)."""
    uid = test_user.id
    p = await _obed_zamrzly(db, uid, test_meal, "trend_unreliable")
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert stav == mps.USPECH
    assert p.success is True


# ═══════════════════════════════════════════════════════════════════════════
# O53 — úspěch jídla jen z prioritního senzoru (⛔ nemíchat body obou)
# ═══════════════════════════════════════════════════════════════════════════

DEXCOM = "dexcom_g7"      # zdroj dexcom_share (bod à 5 min)
LIBRE = "libre3"          # zdroj libre_linkup (bod à 1 min)


async def _obed_dva_senzory(db, uid, meal, dexcom, libre, *, dexcom_do=240):
    """``dexcom(m)`` / ``libre(m)`` = hodnota v minutě m (None = bez bodu)."""
    t = _den(2, 12)
    me = await _jidlo(db, uid, meal, t)
    await _davka(db, uid, 6.0, t, meal_event_id=me.id)
    for m in range(0, min(dexcom_do, 240), 5):
        _cgm(db, uid, t + timedelta(minutes=m), dexcom(m), source=DEXCOM)
    if libre is not None:
        for m in range(0, 240):
            _cgm(db, uid, t + timedelta(minutes=m), libre(m), source=LIBRE)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    return await _protokol(db, me.id)


def _dexcom_85(m):
    """Dexcom 48 bodů, 7 nad rozmezím (50.–80. min) ⇒ TIR 41/48 = 85,4 %."""
    return 8.5 if 50 <= m < 85 else 6.5


def _libre_62(m):
    """Libre 240 bodů, 90 min nad rozmezím ⇒ TIR 150/240 = 62,5 %."""
    return 9.0 if 40 <= m < 130 else 7.0


@pytest.mark.asyncio
async def test_o53_prioritni_dexcom_rozhoduje(db, test_user, test_meal):
    """⭐ O53 (PRUBEH): prioritní Dexcom ukazuje TIR 85 % ⇒ úspěch. Libre
    (5× hustší) je výš. Dnes směs 191/288 bodů ⇒ TIR ~66 % ⇒ neúspěch —
    o výsledku rozhodl neprioritní senzor jen proto, že posílá hustěji."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    p = await _obed_dva_senzory(db, uid, test_meal, _dexcom_85, _libre_62)
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert p.time_in_range_pct == pytest.approx(85.4, abs=0.1), p.time_in_range_pct
    assert stav == mps.USPECH and p.success is True


@pytest.mark.asyncio
async def test_o53_nadir_druheho_senzoru_nerozhoduje(db, test_user, test_meal):
    """⭐ O53: prioritní Dexcom celou dobu 6,5; Libre má krátký propad 3,5
    ⇒ podle prioritního senzoru úspěch. Dnes nadir 3,5 ze směsi ⇒ neúspěch."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    p = await _obed_dva_senzory(
        db, uid, test_meal, lambda m: 6.5,
        lambda m: 3.5 if 100 <= m < 105 else 6.8,
    )
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert p.nadir_cgm == 6.5, p.nadir_cgm
    assert stav == mps.USPECH


@pytest.mark.asyncio
async def test_o53_prioritni_nepokryje_bere_se_druhy_cely(db, test_user, test_meal):
    """⭐ O53: prioritní Dexcom měřil jen do 100. min (pokrytí < 70 %) ⇒
    vezme se Libre CELÝ (⛔ nemíchat): 175/240 v rozmezí = 72,9 % ⇒ úspěch.
    Dnes směs (20 bodů Dexcomu nad rozmezím + Libre) ⇒ 175/260 = 67 % ⇒
    neúspěch."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    p = await _obed_dva_senzory(
        db, uid, test_meal, lambda m: 9.0,
        lambda m: 9.0 if 40 <= m < 105 else 7.0,
        dexcom_do=100,
    )
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert p.time_in_range_pct == pytest.approx(72.9, abs=0.1), p.time_in_range_pct
    assert stav == mps.USPECH


@pytest.mark.asyncio
async def test_o53_bez_priority_nejhustsi_senzor(db, test_user, test_meal):
    """⭐ O53: priorita nenastavená, oba senzory pokrývají celé okno ⇒
    rozhoduje hustší zdroj (Libre, 1 min) CELÝ: TIR 160/240 = 66,7 % ⇒
    neúspěch. Dnes směs s Dexcomem (48 bodů v rozmezí) 208/288 = 72 % ⇒
    „úspěch" jen díky smíchání dvou senzorů."""
    uid = test_user.id
    await _priorita(db, uid, None)
    p = await _obed_dva_senzory(
        db, uid, test_meal, lambda m: 6.5,
        lambda m: 9.0 if 40 <= m < 120 else 7.0,
    )
    stav = await mps.vyhodnot_protokol(db, uid, p)
    assert p.time_in_range_pct == pytest.approx(66.7, abs=0.1), p.time_in_range_pct
    assert stav == mps.NEUSPECH


@pytest.mark.asyncio
async def test_o53_jeden_senzor_bez_ohledu_na_prioritu(db, test_user, test_meal):
    """Stráž (DK2): data jen z jednoho senzoru (neprioritní Libre) ⇒ ten
    jeden, bez ohledu na prioritu."""
    uid = test_user.id
    await _priorita(db, uid, "dexcom_share")
    t = _den(2, 12)
    me = await _jidlo(db, uid, test_meal, t)
    await _davka(db, uid, 6.0, t, meal_event_id=me.id)
    for m in range(0, 240, 1):
        _cgm(db, uid, t + timedelta(minutes=m), 7.0, source=LIBRE)
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    assert await mps.vyhodnot_protokol(db, uid, p) == mps.USPECH


def test_o53_vyber_senzoru_cista_funkce():
    """⭐ Výběr řady je jedna čistá funkce (kvůli přestavbě i testům)."""
    t = datetime(2026, 9, 20, 12, 0, tzinfo=timezone.utc)
    dex = [(t + timedelta(minutes=m), "dexcom_share") for m in range(0, 240, 5)]
    lib = [(t + timedelta(minutes=m), "libre_linkup") for m in range(0, 240)]
    # prioritní pokrývá ⇒ prioritní
    assert mps.vyber_zdroj_cgm(dex + lib, t, "dexcom_share")[0] == "dexcom_share"
    # bez priority ⇒ hustší
    assert mps.vyber_zdroj_cgm(dex + lib, t, None)[0] == "libre_linkup"
    # prioritní nepokrývá ⇒ druhý celý
    assert mps.vyber_zdroj_cgm(dex[:20] + lib, t, "dexcom_share")[0] == "libre_linkup"
    # nikdo nepokrývá ⇒ None (⛔ nemíchat) — i když by sjednocení stačilo
    pul_a = [(t + timedelta(minutes=m), "dexcom_share") for m in range(0, 125, 5)]
    pul_b = [(t + timedelta(minutes=m), "libre_linkup") for m in range(120, 240, 5)]
    assert mps.vyber_zdroj_cgm(pul_a + pul_b, t, "dexcom_share")[0] is None
    # jeden zdroj ⇒ ten jeden
    assert mps.vyber_zdroj_cgm(lib, t, "dexcom_share")[0] == "libre_linkup"


# ═══════════════════════════════════════════════════════════════════════════
# O54 — vlastní dávka jídla ⛔ do „IOB před jídlem" (obě cesty)
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o54_predstrik_z_casove_osy_se_nepocita(db, test_user, test_meal):
    """⭐ O54 (PRUBEH): oběd zapsaný ve 12:00, 6 U píchnuto v 11:45
    (předstřik). Časová osa IOB ve 12:00 ≈ 5,8 U.
    Dnes: ``iob_before`` 5,8 ⇒ skupina high (kdo píchá předem, nemá historii
    ve skupině low, se kterou se pak navrhuje).
    Po opravě: vlastní dávka se odečte ⇒ 0 ⇒ skupina low."""
    uid = test_user.id
    t = _den(3, 12)
    me = await _jidlo(db, uid, test_meal, t)
    vlastni = await _davka(db, uid, 6.0, t - timedelta(minutes=15), meal_event_id=me.id)
    osa, _ = calculate_iob_at_time([vlastni], t)
    assert osa > 5.0
    db.add(IOBTimeline(user_id=uid, timestamp=t, iob_value=round(osa, 3),
                       calculation_basis="pen_scan"))
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    assert p.iob_before == 0.0, f"iob_before={p.iob_before} (dnes ≈ 5,8 z vlastní dávky)"
    assert p.iob_cluster_bucket == "low"


@pytest.mark.asyncio
async def test_o54_obe_cesty_davaji_stejne_iob(db, test_user, test_meal):
    """⭐ O54 (b) — sjednocení: korekce 3 U v 10:45 + vlastní předstřik 6 U
    v 11:45. S časovou osou (obsahuje obě dávky) i bez ní (výpočet z dávek)
    vyjde stejné ``iob_before`` = jen korekce. Dnes: osa ≈ 7,6 vs. dávky ≈ 1,8."""
    uid = test_user.id
    t1, t2 = _den(3, 12), _den(4, 12)
    me1 = await _jidlo(db, uid, test_meal, t1)
    me2 = await _jidlo(db, uid, test_meal, t2)
    for t, me in ((t1, me1), (t2, me2)):
        kor = await _davka(db, uid, 3.0, t - timedelta(minutes=75))
        vl = await _davka(db, uid, 6.0, t - timedelta(minutes=15), meal_event_id=me.id)
        if me is me1:   # jen jídlo 1 má časovou osu
            osa, _ = calculate_iob_at_time([kor, vl], t)
            db.add(IOBTimeline(user_id=uid, timestamp=t, iob_value=round(osa, 3),
                               calculation_basis="pen_scan"))
        ocekavane, _ = calculate_iob_at_time([kor], t)
    await db.flush()
    await mps.build_protocol(db, uid, me1.id)
    await mps.build_protocol(db, uid, me2.id)
    p1, p2 = await _protokol(db, me1.id), await _protokol(db, me2.id)
    assert p1.iob_before == pytest.approx(round(ocekavane, 2), abs=0.02), (
        f"osa: {p1.iob_before}, z dávek: {p2.iob_before}")
    assert p1.iob_before == pytest.approx(p2.iob_before, abs=0.02)
    assert p1.iob_cluster_bucket == p2.iob_cluster_bucket


@pytest.mark.asyncio
async def test_o54_cizi_iob_z_osy_zustava(db, test_user, test_meal):
    """Stráž: bez vlastní dávky před jídlem se časová osa bere beze změny
    (``test_new13_timeline_ma_prednost``) a cizí IOB se neodečítá."""
    uid = test_user.id
    t = _den(3, 12)
    me = await _jidlo(db, uid, test_meal, t)
    await _davka(db, uid, 3.0, t - timedelta(hours=1))
    await _davka(db, uid, 6.0, t + timedelta(minutes=10), meal_event_id=me.id)  # po osy
    db.add(IOBTimeline(user_id=uid, timestamp=t, iob_value=2.5,
                       calculation_basis="pen_scan"))
    await db.flush()
    await mps.build_protocol(db, uid, me.id)
    p = await _protokol(db, me.id)
    assert p.iob_before == 2.5
    assert p.iob_cluster_bucket == "high"
