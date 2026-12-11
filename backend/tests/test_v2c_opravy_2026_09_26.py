"""V2c-OPRAVY — rozhodnutí majitele k otázkám V2c (O70–O86) + noc podle znaménka.

ROZHODNUTÍ MAJITELE (26. 9. 2026, citace)
-----------------------------------------
* 🗣️ „s tim navrhem opravy na nocni matiku souhlasim" ⇒ V2c-REVIZE L1:
  K4-1 B („v noci nikdy víc než s celodenním") platí i pro ZÁPORNOU korekci.
  Glykémie nad cílem ⇒ v noci větší ISF (menší korekce); pod cílem ⇒ menší
  ISF (větší odečet) ⇒ výsledná dávka v noci vždy ≤ dávka s další úrovní.
* 🗣️ „otazky V2c dle doporuceni" (PRUBEH.md „📐 V2c — otázky"):
  - O70 b: záchranné sacharidy se berou jako jídlo — musí být ≥ 3 h před
    korekcí, jinak se korekce do ISF nezapočte.
  - O71 c: pokles = konec 3h okna (beze změny) + pojistka: glykémie po
    minimu v okně stoupne o > 2 mmol/l ⇒ korekce „nečistá" ⇒ nezapočítat.
  - O73 b: prioritní senzor nepokryje 80 % okna ⇒ vezmi druhý senzor CELÝ,
    když sám pokryje ≥ 80 % (jako O53, ⛔ nemíchat); jinak vyřadit.
  - O80 b: u samotného stropu G2 text červeného boxu „Dávku stáhl strop
    aktivního inzulinu (40 % denní dávky)" bez věty o porci / jednotce.
* V2c-REVIZE L4: chyba SQL v `_je_pizza` / `_preferovane_zdroje` nesmí
  shodit celý přepočet ISF (SAVEPOINT).

Každý test (kromě „kontrol") na kódu před V2c-OPRAVY SPADNE.

    GB_PGDATA=/tmp/pg_v2co bash scripts/dev-sandbox-postgres.sh tests/test_v2c_opravy_2026_09_26.py
"""
from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select, text

from models.isf_estimate import ISFKorekce
from models.rescue_event import RescueEvent
from models.user_profile import UserProfile
from services import bolus_calculator_service as bcs
from services import isf_service
from utils.i18n import translator
from tests.test_bolus_golden import _odhad_isf
from tests.test_isf_ciste_korekce_2026_09_2x import (
    _cgm, _davka, _jidlo, _mistni, _pokles_3h, _profil as _profil_tz, _zmraz,
)
from tests.test_isf_vyber_blok_2026_09_2x import (
    _iob, _korekce, _navrh, _profil as _profil_navrh,
)

_TR = translator("cs")


async def _ulozene_korekce(db, uid):
    return (await db.execute(
        select(ISFKorekce).where(ISFKorekce.user_id == uid)
        .order_by(ISFKorekce.dose_timestamp.asc())
    )).scalars().all()


# ═════════════════════════════════════════════════════════════════════════════
# 🔴 Noc podle znaménka korekce (V2c-REVIZE L1, K4-1 B)
# ═════════════════════════════════════════════════════════════════════════════

async def test_noc_pod_cilem_4_8_noc_3_0_den_1_5_korekce_minus_0_8(db, test_user, monkeypatch):
    """V noci jídlo při 4,8, cíl 6. Noční ISF 3,0 by dal −0,4 U, celodenní 1,5
    dá −0,8 U ⇒ v noci se smí jen snížit ⇒ −0,8 U (dnes −0,4 ⇒ dávka +0,4 U)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil_navrh(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [3.0] * 5)
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=4.8, carbs=20.0)
    assert r["breakdown"]["correction"] == -0.8, "noc pod cílem nesmí odečet zmenšit"
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"], ev["duvod"]) == (1.5, "den", "noc_jen_snizit")
    assert ev["noc_isf_nepouzit"] == 3.0


async def test_noc_pod_cilem_nizsi_nocni_isf_se_pouzije(db, test_user, monkeypatch):
    """Pod cílem: noční 1,2 < celodenní 1,5 ⇒ noční dá větší odečet
    (−1,0 U místo −0,8 U) = menší dávka ⇒ noční se POUŽIJE."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil_navrh(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [1.2] * 5)
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=4.8, carbs=20.0)
    assert r["breakdown"]["correction"] == -1.0
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"], ev["duvod"]) == (1.2, "blok", "blok")


async def test_kontrola_noc_nad_cilem_12_je_4_0_ne_4_9(db, test_user, monkeypatch):
    """Kontrola (beze změny): 12 → 6, noc 1,23, den 1,5 ⇒ 4,0 U (ne 4,9)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil_navrh(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [1.23] * 5)
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 4.0
    assert r["isf_evidence"]["duvod"] == "noc_jen_snizit"


def test_vyber_isf_noc_podle_znamenka_cista_funkce():
    """Čistá funkce: výsledná dávka v noci ≤ dávka s další úrovní, obě znaménka."""
    o = _odhad_isf(blok="noc", blok_isf=3.0, blok_n=5, den_isf=1.5, den_n=10)
    nad = bcs.vyber_isf(o, "noc", isf_manual=None, isf_100=None, korekce_smer=6.0)
    pod = bcs.vyber_isf(o, "noc", isf_manual=None, isf_100=None, korekce_smer=-1.2)
    assert (nad["hodnota"], nad["zdroj"]) == (3.0, "blok")        # 6/3 < 6/1,5
    assert (pod["hodnota"], pod["zdroj"]) == (1.5, "den")         # −1,2/1,5 < −1,2/3
    o = _odhad_isf(blok="noc", blok_isf=1.2, blok_n=5, den_isf=1.5, den_n=10)
    nad = bcs.vyber_isf(o, "noc", isf_manual=None, isf_100=None, korekce_smer=6.0)
    pod = bcs.vyber_isf(o, "noc", isf_manual=None, isf_100=None, korekce_smer=-1.2)
    assert (nad["hodnota"], nad["zdroj"]) == (1.5, "den")
    assert (pod["hodnota"], pod["zdroj"]) == (1.2, "blok")
    # Denní blok (ne noc) se znaménkem neřídí (K4-1 B omezuje jen noc).
    o = _odhad_isf(blok="vecer", blok_isf=3.0, blok_n=5, den_isf=1.5, den_n=10)
    assert bcs.vyber_isf(o, "vecer", isf_manual=None, isf_100=None,
                         korekce_smer=-1.2)["hodnota"] == 3.0


# ═════════════════════════════════════════════════════════════════════════════
# O70 b — záchranné sacharidy < 3 h PŘED korekcí ⇒ nezapočítat
# ═════════════════════════════════════════════════════════════════════════════

@pytest.mark.asyncio
async def test_o70_zachrana_1_5h_pred_korekci_nezapocte_se(db, test_user, monkeypatch):
    """19:30 hypo + 15 g, 21:00 korekce ⇒ odraz po hypu zkreslí pokles ⇒ ven."""
    uid = test_user.id
    await _profil_tz(db, uid)
    t0 = _mistni(2026, 3, 20, 21, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    db.add(RescueEvent(user_id=uid, timestamp=t0 - timedelta(minutes=90),
                       carbs_grams=15, carbs_source="declared"))
    await db.flush()
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(11, 7))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _ulozene_korekce(db, uid) == [], (
        "záchrana 1,5 h před korekcí = jako jídlo < 3 h před ⇒ korekce se nezapočte (O70 b)"
    )


@pytest.mark.asyncio
async def test_o70_kontrola_zachrana_3_5h_pred_korekci_zapocte_se(db, test_user, monkeypatch):
    """Kontrola: záchrana ≥ 3 h před korekcí ⇒ korekce se započte."""
    uid = test_user.id
    await _profil_tz(db, uid)
    t0 = _mistni(2026, 3, 21, 21, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    db.add(RescueEvent(user_id=uid, timestamp=t0 - timedelta(hours=3, minutes=30),
                       carbs_grams=15, carbs_source="declared"))
    await db.flush()
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(11, 7))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert len(await _ulozene_korekce(db, uid)) == 1


# ═════════════════════════════════════════════════════════════════════════════
# O71 c — návrat od minima > 2 mmol/l ⇒ nezapočítat
# ═════════════════════════════════════════════════════════════════════════════

def _pad_a_navrat(start: float, minimum: float, konec: float):
    """Minuty od (t0 − 30 min): 30 min rovně ``start``, za 120 min lineárně na
    ``minimum``, pak do konce 3h okna (60 min) lineárně na ``konec``, pak rovně.
    Vzestup v prvních 90 min žádný (stará pojistka nezasáhne)."""
    def f(m):
        m = m - 30
        if m <= 0:
            return start
        if m <= 120:
            return start - (start - minimum) * m / 120
        if m <= 180:
            return minimum + (konec - minimum) * (m - 120) / 60
        return konec
    return f


@pytest.mark.asyncio
async def test_o71_navrat_od_minima_2_5_nezapocte_se(db, test_user, monkeypatch):
    """22:30 korekce při 11, minimum 6, pak nezapsaná sušenka ⇒ na konci 8,5.
    Konec okna by dal menší ISF (⇒ větší dávky) ⇒ vyřadit (O71 c)."""
    uid = test_user.id
    await _profil_tz(db, uid)
    t0 = _mistni(2026, 3, 22, 22, 30)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4),
               _pad_a_navrat(11.0, 6.0, 8.5))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _ulozene_korekce(db, uid) == [], (
        "glykémie po minimu stoupla o 2,5 mmol/l ⇒ nečistá korekce (O71 c)"
    )


@pytest.mark.asyncio
async def test_o71_kontrola_navrat_1_5_zapocte_se(db, test_user, monkeypatch):
    """Kontrola: návrat od minima jen o 1,5 mmol/l ⇒ korekce se započte
    a pokles se dál měří na KONCI okna (ne minimum)."""
    uid = test_user.id
    await _profil_tz(db, uid)
    t0 = _mistni(2026, 3, 23, 22, 30)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4),
               _pad_a_navrat(11.0, 6.0, 7.5))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    ulozene = await _ulozene_korekce(db, uid)
    assert len(ulozene) == 1
    assert ulozene[0].end_cgm > 7.0, "pokles z konce okna, ne z minima 6,0"


# ═════════════════════════════════════════════════════════════════════════════
# O73 b — prioritní < 80 %, druhý senzor celý ⇒ vzít druhý (jako O53)
# ═════════════════════════════════════════════════════════════════════════════

_PREF_DEXCOM = {"cgm": {"mode": "prefer", "preferred": "dexcom_share"}}


async def _profil_prioritni(db, uid):
    db.add(UserProfile(user_id=uid, timezone="Europe/Prague",
                       data_source_preferences=_PREF_DEXCOM))
    await db.flush()


@pytest.mark.asyncio
async def test_o73_prioritni_58_procent_libre_cele_bere_libre(db, test_user, monkeypatch):
    """Dexcom (prioritní) ve 0:00–1:15 ztratí signál (58 %), Libre měří celé
    3 h ⇒ korekce se započte z Libre (celé, ⛔ bez míchání)."""
    uid = test_user.id
    await _profil_prioritni(db, uid)
    t0 = _mistni(2026, 3, 24, 23, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    od = t0 - timedelta(minutes=30)
    f = _pokles_3h(11, 7)
    # Dexcom: do 0:00 a od 1:15 (výpadek 75 min z 180)
    await _cgm(db, uid, od, t0 + timedelta(hours=1) - timedelta(minutes=5), f,
               source="dexcom_g7")
    await _cgm(db, uid, t0 + timedelta(hours=2, minutes=15), t0 + timedelta(hours=4),
               lambda m: f(m + 165), source="dexcom_g7")
    # Libre: celé okno, o 1 mmol/l výš (rozdíl senzorů se v poklesu odečte)
    await _cgm(db, uid, od, t0 + timedelta(hours=4), lambda m: f(m) + 1.0,
               source="libre3")

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    ulozene = await _ulozene_korekce(db, uid)
    assert len(ulozene) == 1, "prioritní nepokryl ⇒ druhý senzor celý (O73 b = O53)"
    assert ulozene[0].cgm_source == "libre3"
    assert ulozene[0].cgm_coverage >= 0.8


@pytest.mark.asyncio
async def test_o73_kontrola_oba_pod_80_procent_nezapocte_se(db, test_user, monkeypatch):
    """Kontrola: prioritní 58 % a druhý taky < 80 % ⇒ vyřadit (⛔ nemíchat)."""
    uid = test_user.id
    await _profil_prioritni(db, uid)
    t0 = _mistni(2026, 3, 25, 23, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    od = t0 - timedelta(minutes=30)
    f = _pokles_3h(11, 7)
    await _cgm(db, uid, od, t0 + timedelta(hours=1) - timedelta(minutes=5), f,
               source="dexcom_g7")
    await _cgm(db, uid, t0 + timedelta(hours=2, minutes=15), t0 + timedelta(hours=4),
               lambda m: f(m + 165), source="dexcom_g7")
    # Libre jen druhá půlka okna (sjednocení by 80 % pokrylo — ⛔ nemíchat)
    await _cgm(db, uid, t0 + timedelta(minutes=55), t0 + timedelta(hours=4),
               lambda m: f(m + 85), source="libre3")

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert await _ulozene_korekce(db, uid) == []


# ═════════════════════════════════════════════════════════════════════════════
# O80 b — samotný strop G2 ⇒ text „strop aktivního inzulinu", bez věty o porci
# ═════════════════════════════════════════════════════════════════════════════

def test_o80_samotny_g2_text_strop_aktivniho_inzulinu():
    """Dezert: aktivní 12 U, potřeba 6 U, strop 16 U ⇒ 4 U. Box nesmí tvrdit
    „špatně zadaná porce" — důvodem je aktivní inzulin (O80 b)."""
    limits = []
    out = bcs._apply_shared_guardrails(
        6.0, relative_cap=None, cap_label="x", current_cgm=8.0,
        current_iob=12.0, tdd=40.0, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    assert out == 4.0
    assert [e["guardrail"] for e in limits] == ["G2_kombiob_limit"]
    payload, warning = bcs._build_dose_limited(
        limits, original=6.0, final=out, locale="cs")
    # Box zůstává (⛔ nic neztišit), stejná závažnost.
    assert payload["severity"] == "critical" and payload["limited"] is True
    assert "strop aktivního inzulinu" in warning
    assert "40 % denní dávky" in warning
    # B2.1 (O7, 2. 10. 2026): číslo BEZ stropu (6,0 U) z výchozího textu
    # pryč — uživatel ho uvidí jen po klepnutí „Ukázat spočtenou dávku".
    # Dřív: „z 6.0 U na 4.0 U". Payload `original_dose` beze změny.
    assert "4,0 U" in warning and "6,0 U" not in warning
    assert payload["original_dose"] == 6.0
    assert "porci" not in warning and "jednotk" not in warning
    assert payload["message"] == warning


def test_o80_kontrola_g1_a_g2_zustava_puvodni_text():
    """Kontrola: G1 + G2 (strop z historie) ⇒ původní text se „zkontroluj porci"."""
    limits = []
    out = bcs._apply_shared_guardrails(
        50.0, relative_cap=30.0, cap_label="x", current_cgm=8.0,
        current_iob=5.0, tdd=40.0, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    payload, warning = bcs._build_dose_limited(
        limits, original=50.0, final=out, locale="cs")
    assert "porci nebo jednotku" in warning


def test_o80_anglicky_text_existuje():
    limits = []
    bcs._apply_shared_guardrails(
        6.0, relative_cap=None, cap_label="x", current_cgm=8.0,
        current_iob=12.0, tdd=40.0, guardrails=[], warnings=[],
        locale="en", limits=limits,
    )
    _payload, warning = bcs._build_dose_limited(
        limits, original=6.0, final=4.0, locale="en")
    assert "active-insulin cap" in warning and "portion" not in warning


# ═════════════════════════════════════════════════════════════════════════════
# V2c-REVIZE L4 — chyba SQL v pomocných dotazech nesmí shodit přepočet
# ═════════════════════════════════════════════════════════════════════════════

async def _spatny_dotaz(db, *args, **kwargs):
    """Chyba SQL ⇒ bez SAVEPOINTu zůstane transakce PostgreSQL „aborted"."""
    await db.execute(text("SELECT * FROM tabulka_ktera_neexistuje_v2co"))
    return {"detected": False}


@pytest.mark.asyncio
async def test_l4_chyba_detekce_pizzy_neshodi_prepocet(db, test_user, test_meal, monkeypatch):
    """Korekce A: jídlo 4 h před (volá se detekce pizzy — spadne na SQL).
    Korekce B (jiný den, bez jídla) se MUSÍ uložit; A fail-safe ⇒ vyřadit."""
    import services.meal_protocol_service as mps

    uid = test_user.id
    await _profil_tz(db, uid)
    monkeypatch.setattr(mps, "detect_delayed_absorption", _spatny_dotaz)
    t_a = _mistni(2026, 3, 26, 22, 0)
    await _jidlo(db, uid, t_a - timedelta(hours=4), meal_id=test_meal.id)
    await _davka(db, uid, t_a, 2.0)
    await _cgm(db, uid, t_a - timedelta(minutes=30), t_a + timedelta(hours=4), _pokles_3h(12, 8))
    t_b = _mistni(2026, 3, 28, 22, 0)
    await _davka(db, uid, t_b, 2.0)
    await _cgm(db, uid, t_b - timedelta(minutes=30), t_b + timedelta(hours=4), _pokles_3h(12, 8))
    _zmraz(monkeypatch, t_b + timedelta(days=3))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    ulozene = await _ulozene_korekce(db, uid)
    assert [k.dose_timestamp for k in ulozene] == [t_b], (
        "chyba detekce ⇒ jídlo jako pizza (A ven), přepočet pokračuje (B uložena)"
    )


@pytest.mark.asyncio
async def test_l4_chyba_cteni_priority_neshodi_prepocet(db, test_user, monkeypatch):
    """Čtení priority senzoru spadne na SQL ⇒ bez priority (nejlepší pokrytí),
    přepočet doběhne a korekce se uloží."""
    uid = test_user.id
    await _profil_tz(db, uid)
    t0 = _mistni(2026, 3, 29, 22, 0)
    _zmraz(monkeypatch, t0 + timedelta(days=3))
    await _davka(db, uid, t0, 2.0)
    await _cgm(db, uid, t0 - timedelta(minutes=30), t0 + timedelta(hours=4), _pokles_3h(12, 8))

    # Chyba SQL uvnitř `_preferovane_zdroje`: sloupec dočasně přejmenovaný
    # (DDL je v PostgreSQL transakční ⇒ fixture `db` ho na konci vrátí).
    # Ostatní dotazy přepočtu tenhle sloupec nečtou (zóna = jen `timezone`).
    await db.execute(text(
        "ALTER TABLE user_profiles RENAME COLUMN data_source_preferences "
        "TO dsp_v2co_docasne"))

    await isf_service.calculate_isf_from_corrections(db=db, user_id=uid)
    assert len(await _ulozene_korekce(db, uid)) == 1
