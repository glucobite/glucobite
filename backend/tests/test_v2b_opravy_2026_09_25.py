"""V2b-OPRAVY — opravy logických problémů z nezávislé revize vlny V2b.

Zdroj: ``docs/audit-realizace-2026-09-25/vlny/zaznamy/V2b-REVIZE.md``
(body 1, 10, 11, 14 revize = body 1, 5, 6, 8 zadání V2b-OPRAVY).

ROZHODNUTÍ MAJITELE, která se tu jen PROVÁDĚJÍ (⛔ žádná změna výpočtu):
* **K2-2 B (C01):** historie jídla bere jen dávky přiřazené k jídlu
  (``davky_k_jidlu``). Oprava bodu 5 jen zajistí, že strop 30 protokolů
  nevytlačí platná podání.
* **K5-3 (C02):** počítají se ÚSPĚŠNÁ PODÁNÍ (jídla), ne řádky. Oprava bodu 1
  jen zajistí, že jedno jídlo se dvěma protokoly (souběh) je jedno podání.
* **DK11 / „nic natvrdo":** duplicitní aliasy tvarohu se nemažou; duplicitní
  protokoly se před odstraněním přesunou do archivní tabulky.

Čísla jsou testovací, ne doporučení dávky. ⭐ = na kódu před opravou SPADL
(viz záznam ``vlny/zaznamy/V2b-OPRAVY.md``).
"""
from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, func, select, text

import services.meal_protocol_service as mps
from models.bolus_suggestion import BolusSuggestion
from models.meal import Meal
from models.meal_alias import MealAlias
from models.meal_event import MealEvent
from models.meal_protocol import MealProtocol
from models.user import User
from models.user_profile import UserProfile
from services import bolus_calculator_service as bcs


# ── pomůcky ────────────────────────────────────────────────────────────────

def _ted() -> datetime:
    return datetime.now(timezone.utc)


def _vlastni(u):
    return {"type": "bolus", "amount": u, "linked_to": "this_meal", "time_offset_min": 5}


def _cizi(u):
    return {"type": "bolus", "amount": u, "linked_to": "unlinked", "time_offset_min": -60}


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


async def _protokol_primo(db, uid, meal_id, me_id, bolusy, dni_zpet, **kw) -> MealProtocol:
    p = MealProtocol(
        user_id=uid, meal_id=meal_id, meal_event_id=me_id,
        actions=bolusy + [{"type": "meal", "time_offset_min": 0, "portions": 1.0}],
        success=kw.pop("success", True), outcome_evaluated=kw.pop("outcome_evaluated", True),
        shared_bolus=False, iob_cluster_bucket="low",
        created_at=_ted() - timedelta(days=dni_zpet), **kw,
    )
    db.add(p)
    await db.flush()
    return p


async def _navrh(db, uid, meal_id, carbs=None):
    """Skutečný suggest_dose nad skutečnou DB. CGM 6,0 = cíl, IOB 0."""
    return await bcs.suggest_dose(
        db=db, user_id=uid, meal_id=meal_id, portions=1.0,
        current_cgm=6.0, current_iob=0.0,
        current_trend="stable", current_trend_rate=0.0,
        carbs_grams=carbs,
        current_cgm_timestamp=_ted() - timedelta(minutes=2), cgm_fresh=True,
        portion_unit="porce", catalog_portion_unit="porce", catalog_portion_value=1.0,
    )


async def _pocet(db, me_id) -> int:
    return int((await db.execute(
        select(func.count(MealProtocol.id)).where(MealProtocol.meal_event_id == me_id)
    )).scalar() or 0)


# ═══════════════════════════════════════════════════════════════════════════
# Bod 1 — dva protokoly k jednomu jídlu
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_bod1_soubeh_dvou_prestaveb_zalozi_jeden_protokol(committed_db, monkeypatch):
    """⭐ Dvě přestavby téhož jídla najednou (inline po jídle × po dávce z NFC,
    pozadí × požadavek) ⇒ jídlo má PRÁVĚ JEDEN protokol.

    Dnes: obě uvidí „protokol neexistuje" (SELECT) a obě ho založí (INSERT).
    Okno mezi SELECT a INSERT se tu jen rozšíří (0,3 s spánek ve výpočtu IOB
    z dávek, který běží mezi nimi) — souběh je skutečný, dvě DB spojení."""
    from sqlalchemy.ext.asyncio import async_sessionmaker

    _TestSessionLocal = async_sessionmaker(committed_db.bind, expire_on_commit=False)
    puvodni = mps._iob_pred_jidlem_z_davek

    async def _pomalu(*a, **k):
        await asyncio.sleep(0.3)
        return await puvodni(*a, **k)

    monkeypatch.setattr(mps, "_iob_pred_jidlem_z_davek", _pomalu)

    znacka = uuid.uuid4().hex[:10]
    async with _TestSessionLocal() as s:
        u = User(email=f"soubeh_{znacka}@glucobite.local", username=f"soubeh_{znacka}",
                 hashed_password="x", is_active=True)
        s.add(u)
        await s.flush()
        m = Meal(user_id=u.id, key=f"soubeh_{znacka}", name="Svíčková",
                 name_normalized="svickova", default_portion_unit="porce",
                 default_portion_value=1.0)
        s.add(m)
        await s.flush()
        me = MealEvent(user_id=u.id, meal_id=m.id, meal_name_snapshot="Svíčková",
                       idempotency_key=str(uuid.uuid4()),
                       timestamp=_ted() - timedelta(days=1),
                       portion_value=1.0, portion_unit="porce", source="mobile")
        s.add(me)
        await s.commit()
        uid, mid, me_id = u.id, m.id, me.id

    async def _prestav():
        async with _TestSessionLocal() as s:
            return await mps.build_protocol(s, uid, me_id)

    try:
        a, b = await asyncio.gather(_prestav(), _prestav())
        async with _TestSessionLocal() as s:
            pocet = await _pocet(s, me_id)
        assert pocet == 1, f"souběh založil {pocet} protokoly k jednomu jídlu"
        assert a == b
    finally:
        async with _TestSessionLocal() as s:
            await s.execute(delete(MealProtocol).where(MealProtocol.user_id == uid))
            await s.execute(delete(MealEvent).where(MealEvent.user_id == uid))
            await s.execute(delete(Meal).where(Meal.id == mid))
            await s.execute(delete(User).where(User.id == uid))
            await s.commit()


@pytest.mark.asyncio
async def test_bod1_build_aktualizuje_nejnovejsi_z_duplicit(db, test_user, test_meal):
    """Stará duplicita (z doby před zámkem): ``build_protocol`` aktualizuje
    NEJNOVĚJŠÍ protokol (ten, který počítá návrh) a žádný nový nezaloží."""
    uid = test_user.id
    me = await _jidlo(db, uid, test_meal, _ted() - timedelta(days=2))
    stary = await _protokol_primo(db, uid, test_meal.id, me.id, [_vlastni(6.0)], 2)
    novy = await _protokol_primo(db, uid, test_meal.id, me.id, [_vlastni(6.0)], 2)
    pid = await mps.build_protocol(db, uid, me.id)
    assert pid == novy.id and pid != stary.id
    assert await _pocet(db, me.id) == 2  # builder sám nic nemaže (to dělá skript)


@pytest.mark.asyncio
async def test_bod1_duplicitni_protokol_je_jedno_podani(db, test_user, test_meal):
    """⭐ K5-3: jídlo A (4 U) + jídlo B se DVĚMA protokoly (starší zastaralý
    6 U z doby před opravou dávky na 4 U, novější 4 U) ⇒ 2 podání ⇒ hlavní
    „Z gramů" (60 g / ICR 10 = 6 U), historie 4 U informativně.

    Dnes: 3 „podání" ⇒ hlavní historie a průměr ovlivněný zastaralými 6 U."""
    uid = test_user.id
    await _profil(db, uid)
    a = await _jidlo(db, uid, test_meal, _ted() - timedelta(days=2))
    b = await _jidlo(db, uid, test_meal, _ted() - timedelta(days=3))
    await _protokol_primo(db, uid, test_meal.id, a.id, [_vlastni(4.0)], 2)
    await _protokol_primo(db, uid, test_meal.id, b.id, [_vlastni(6.0)], 3)   # zastaralý
    await _protokol_primo(db, uid, test_meal.id, b.id, [_vlastni(4.0)], 3)   # nejnovější

    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["midi_suggestion"]["count"] == 2, r["midi_suggestion"]
    assert r["primary_source"] == "icr"
    assert r["suggested_dose"] == 6.0
    assert r["midi_suggestion"]["dose"] == 4.0
    assert r["midi_suggestion"]["informativni"] is True


@pytest.mark.asyncio
async def test_bod1_zastarala_duplicita_nepropadne_filtrem(db, test_user, test_meal):
    """Nejnovější protokol jídla ještě NENÍ vyhodnocený (po přestavbě), starší
    zastaralá kopie je „úspěšná" ⇒ ⛔ zastaralá se nesmí použít místo něj."""
    uid = test_user.id
    await _profil(db, uid)
    jidla = [await _jidlo(db, uid, test_meal, _ted() - timedelta(days=d)) for d in (2, 3, 4)]
    for me in jidla[:2]:
        await _protokol_primo(db, uid, test_meal.id, me.id, [_vlastni(4.0)], 2)
    await _protokol_primo(db, uid, test_meal.id, jidla[2].id, [_vlastni(6.0)], 4)  # zastaralý úspěch
    await _protokol_primo(db, uid, test_meal.id, jidla[2].id, [_vlastni(4.0)], 4,
                          success=None, outcome_evaluated=False)                     # čeká
    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["midi_suggestion"]["count"] == 2
    assert r["midi_suggestion"]["dose"] == 4.0


async def _duplicity_scenar(db, uid, meal):
    me = await _jidlo(db, uid, meal, _ted() - timedelta(days=2))
    stary = await _protokol_primo(db, uid, meal.id, me.id, [_vlastni(6.0)], 2)
    novy = await _protokol_primo(db, uid, meal.id, me.id, [_vlastni(4.0)], 2)
    bs = BolusSuggestion(user_id=uid, meal_id=meal.id, suggested_dose=6.0,
                         meal_protocol_id=stary.id)
    db.add(bs)
    await db.flush()
    return me, stary, novy, bs


@pytest.mark.asyncio
async def test_bod1_skript_nanecisto_duplicity_vypise_a_nezmeni(db, test_user, test_meal):
    """⭐ Skript ``prestavba_historie_jidel`` nanečisto duplicity VYPÍŠE
    (které jídlo, který protokol zůstane) a ⛔ nic nezmění.
    Dnes: jen počet ``jidel_s_vice_protokoly``, bez seznamu a bez sloučení."""
    from scripts import prestavba_historie_jidel as skript

    me, stary, novy, _ = await _duplicity_scenar(db, test_user.id, test_meal)
    vystup: list[str] = []
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=False, zaloha=False,
                                    user_ids=[test_user.id], vypis=vystup.append)
    u = souhrn["uzivatele"][test_user.id]
    assert u["duplicity"] == [{"meal_event_id": me.id, "ponechano": novy.id,
                               "odstraneno": [stary.id]}]
    assert u["pred"]["jidel_s_vice_protokoly"] == 1
    assert any("duplicita" in r and str(novy.id) in r for r in vystup)
    assert await _pocet(db, me.id) == 2, "nanečisto nesmí nic odstranit"
    assert souhrn["archiv_duplicit"] is None


@pytest.mark.asyncio
async def test_bod1_skript_ostre_slouci_do_nejnovejsiho_s_archivem(db, test_user, test_meal):
    """⭐ Ostře: zůstane nejnovější protokol; starší je CELÝ v archivní tabulce
    (i s tím, kam se sloučil a který návrh dávky na něj ukazoval), návrh
    dávky je přepojený; druhý běh už nic nenajde (idempotence)."""
    from scripts import prestavba_historie_jidel as skript

    me, stary, novy, bs = await _duplicity_scenar(db, test_user.id, test_meal)
    stary_id, novy_id, bs_id = stary.id, novy.id, bs.id
    conn = await db.connection()
    souhrn = await skript.prestavba(conn, ostre=True, zaloha=True,
                                    user_ids=[test_user.id], vypis=lambda *_: None)
    assert await _pocet(db, me.id) == 1
    zbyly = (await db.execute(
        select(MealProtocol.id).where(MealProtocol.meal_event_id == me.id)
    )).scalar_one()
    assert zbyly == novy_id
    archiv = souhrn["archiv_duplicit"]
    assert archiv and archiv.startswith("meal_protocols_duplicity_")
    radek = (await db.execute(text(
        f'SELECT id, meal_event_id, sloucen_do, bolus_suggestions_ids, actions '
        f'FROM "{archiv}"'
    ))).one()
    assert radek[0] == stary_id and radek[1] == me.id and radek[2] == novy_id
    assert list(radek[3]) == [bs_id]
    assert radek[4][0]["amount"] == 6.0          # celý původní řádek
    bs_po = (await db.execute(text(
        "SELECT meal_protocol_id FROM bolus_suggestions WHERE id = :i"), {"i": bs_id}
    )).scalar_one()
    assert bs_po == novy_id
    u = souhrn["uzivatele"][test_user.id]
    assert u["po"]["jidel_s_vice_protokoly"] == 0

    souhrn2 = await skript.prestavba(conn, ostre=True, zaloha=True,
                                     user_ids=[test_user.id], vypis=lambda *_: None)
    assert souhrn2["uzivatele"][test_user.id]["duplicity"] == []
    assert souhrn2["archiv_duplicit"] is None


# ═══════════════════════════════════════════════════════════════════════════
# Bod 5 — LIMIT 30 až po filtru „vlastní dávka"
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_bod5_30_protokolu_bez_davky_nevytlaci_podani(db, test_user, test_meal):
    """⭐ 35 úspěšných protokolů: 30 nejnovějších BEZ vlastní dávky (jen
    korekce), 5 starších s vlastní dávkou 9 U ⇒ 5 podání ⇒ hlavní „Z historie"
    9 U (60 g / ICR 10 by bylo 6 U).

    Dnes: ``LIMIT 30`` vybere jen těch 30 bez dávky, filtr je pak vyřadí
    ⇒ 0 podání, historie zmizí (``midi_suggestion`` None)."""
    uid = test_user.id
    await _profil(db, uid)
    for i in range(30):
        await _protokol_primo(db, uid, test_meal.id, None, [_cizi(2.0)], i + 1)
    for i in range(5):
        await _protokol_primo(db, uid, test_meal.id, None, [_vlastni(9.0)], 40 + i)
    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["midi_suggestion"] is not None, "platná podání vytlačil LIMIT 30"
    assert r["midi_suggestion"]["count"] == 5
    assert r["primary_source"] == "midi"
    assert r["suggested_dose"] == 9.0


@pytest.mark.asyncio
async def test_bod5_strop_30_podani_zustava(db, test_user, test_meal):
    """Strop se nemění: 35 podání ⇒ počítá se 30 nejnovějších (count 30)."""
    uid = test_user.id
    await _profil(db, uid)
    for i in range(35):
        await _protokol_primo(db, uid, test_meal.id, None, [_vlastni(9.0)], i + 1)
    r = await _navrh(db, uid, test_meal.id, carbs=60.0)
    assert r["midi_suggestion"]["count"] == 30


# ═══════════════════════════════════════════════════════════════════════════
# Bod 8 — smazané jídlo
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_bod8_smazane_jidlo_protokol_nezalozi(db, test_user, test_meal):
    """⭐ Souběh se smazáním: přestavba dorazí po smazání jídla ⇒ ⛔ protokol
    nevznikne. Dnes ``build_protocol`` ``deleted_at`` nekontroluje a založí ho."""
    me = await _jidlo(db, test_user.id, test_meal, _ted() - timedelta(days=1))
    me.deleted_at = _ted()
    await db.flush()
    assert await mps.build_protocol(db, test_user.id, me.id) is None
    assert await _pocet(db, me.id) == 0


@pytest.mark.asyncio
async def test_bod8_prestavba_zneplatni_protokol_smazaneho_jidla(db, test_user, test_meal):
    """⭐ Protokol, který smazanému jídlu vznikl v okně souběhu, přestavba
    (týdenní úloha / skript) ZNEPLATNÍ: nevidí ho historie návrhu ani
    statistiky katalogu (``meal_id`` NULL), vyhodnocení zahozené — ⛔ ale
    nesmaže se. Dnes zůstane „úspěšný" u položky katalogu."""
    from services.meal_protocol_rebuild import prestav_okno

    uid = test_user.id
    me = await _jidlo(db, uid, test_meal, _ted() - timedelta(days=1))
    p = await _protokol_primo(db, uid, test_meal.id, me.id, [_vlastni(6.0)], 1,
                              time_in_range_pct=100.0)
    pid = p.id
    me.deleted_at = _ted()
    await db.flush()

    v = await prestav_okno(db, uid, None, None)
    assert v.zneplatneno == 1
    p = (await db.execute(
        select(MealProtocol).where(MealProtocol.id == pid)
        .execution_options(populate_existing=True)
    )).scalar_one()                                            # ⛔ nesmazán
    assert p.meal_id is None
    assert p.success is None and p.outcome_evaluated is True
    assert p.time_in_range_pct is None

    v2 = await prestav_okno(db, uid, None, None)               # idempotentní
    assert v2.zneplatneno == 0


# ═══════════════════════════════════════════════════════════════════════════
# Bod 6 — tvaroh: duplicitní aliasy se nemažou
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_bod6_tvaroh_duplicitni_alias_se_nemaze(db, test_user, tmp_path, capsys):
    """⭐ Cíl už alias „tvaroh" má ⇒ alias zdroje se ⛔ nesmaže, jen přeskočí
    (zůstane u neaktivní položky) a vypíše; ostatní aliasy se přesunou.
    Druhý běh nic nezmění. Dnes: ``DELETE FROM meal_aliases``."""
    from scripts import sloucit_tvaroh_34_do_11 as skript

    nazev = "Tvaroh + semínka - bez přídavku"
    cil = Meal(user_id=test_user.id, key="tv_cil", name=nazev, name_normalized="t",
               default_portion_unit="porce", default_portion_value=1.0)
    zdroj = Meal(user_id=test_user.id, key="tv_zdroj", name=nazev, name_normalized="t",
                 default_portion_unit="porce", default_portion_value=1.0)
    db.add_all([cil, zdroj])
    await db.flush()
    dup = MealAlias(meal_id=zdroj.id, alias="tvaroh", alias_normalized="tvaroh")
    db.add_all([
        dup,
        MealAlias(meal_id=cil.id, alias="tvaroh", alias_normalized="tvaroh"),
        MealAlias(meal_id=zdroj.id, alias="snídaně tvaroh", alias_normalized="snidane tvaroh"),
    ])
    await db.flush()
    dup_id = dup.id

    r = await skript.proved(db, rezim="ostre", z_id=zdroj.id, do_id=cil.id, zaloha_dir=tmp_path)
    assert r["aliasy_duplicitni"] == [dup_id]
    stav = (await db.execute(text(
        "SELECT meal_id FROM meal_aliases WHERE id = :i"), {"i": dup_id})).scalar()
    assert stav == zdroj.id, "duplicitní alias se nesmí smazat (zůstává u zdroje)"
    u_cile = sorted((await db.execute(
        select(MealAlias.alias_normalized).where(MealAlias.meal_id == cil.id)
    )).scalars().all())
    assert u_cile == ["snidane tvaroh", "tvaroh"]
    skript._vypis(r)
    assert "PŘESKOČENY" in capsys.readouterr().out

    r2 = await skript.proved(db, rezim="ostre", z_id=zdroj.id, do_id=cil.id, zaloha_dir=tmp_path)
    assert r2["zmeneno"] == 0
    assert r2["zaloha"] is None                                # nic dalšího k zálohování
