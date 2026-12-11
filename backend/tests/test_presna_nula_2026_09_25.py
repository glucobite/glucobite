"""C05 — PŘESNÁ NULA = „0 U, další inzulin není potřeba“, ⛔ ne „sněz 5 g“.

ROZHODNUTÍ MAJITELE (Q5 A, `docs/audit-realizace-2026-09-25/ROZHODNUTI-FINAL.md`)
---------------------------------------------------------------------------------
    „přesná nula = ‚0 U, další inzulin není potřeba‘ v obou výpočtech, bez
     výzvy k jídlu; záporný výsledek ⇒ výzva jako dnes. Test i hranice
     IOB = 40 % TDD a −0,0.“

CO BYLO ŠPATNĚ (dnešní kód před opravou)
----------------------------------------
ICR větev (`suggest_dose`, „cista potreba <= 0“) posílala i PŘESNOU NULU do
`_save_eat_carbs_response` s `excess_insulin = 0` — a ta má podlahu
`max(5, …)` ⇒ člověk, kterému aktivní inzulin přesně pokrývá jídlo, dostal
„Vysoký IOB — zvažte sníst ~5 g sacharidů“. MIDI větev přitom měla `< 0`
(nula = 0 U). Dvě dříve schválené verze (AUDIT-FIX C4 vs. §60.2) si
odporovaly; majitel vybral `< 0` pro obě.

„PŘESNÁ NULA“ = −0,05 < x < +0,05 (včetně −0,0)
------------------------------------------------
Všechny složky dávky jsou zaokrouhlené na 0,1 U, takže nula tu není vzácná.
🪤 `round(2.0 + -1.1 + -0.9, 1)` je v Pythonu **−0,0** a `-0.0 < 0` je False,
ale `-0.0 <= 0` je True ⇒ o výsledku by rozhodoval znak plovoucí nuly.

⭐ Modelové situace z otázek (oběd 30 g, ICR 10, glykémie na cíli):
    IOB 3,0 U ⇒ 0 U, ⛔ bez výzvy k jídlu
    IOB 3,5 U ⇒ −0,5 U ⇒ výzva k jídlu ZŮSTÁVÁ (jako dnes)
    hranice G2: IOB přesně 40 % TDD ⇒ strop stáhne dávku na 0,0 ⇒ 0 U
    −0,0 (ICR i MIDI větev) ⇒ 0 U, v odpovědi kladná nula

JAK SPOUŠTĚT (sandbox, skutečná PostgreSQL — nic se nepřeskakuje)
------------------------------------------------------------------
    GB_PGDATA=/tmp/pg_x bash scripts/dev-sandbox-postgres.sh tests/test_presna_nula_2026_09_25.py

⛔ Z výpočtu se mockuje JEN serverový IOB (`_compute_server_iob`, jinak by se
musel skládat z dávek s biexponenciálním útlumem) a u testu G2 průměrný TDD
(`_get_avg_tdd`, jinak 14 dní dávek). Všechno ostatní — profil, ICR, ISF,
protokoly jídla, guardraily, uložení návrhu — jede přes skutečnou DB.
"""
import math

from sqlalchemy import select

from models.bolus_suggestion import BolusSuggestion
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile
from services import bolus_calculator_service as bcs


def _server_iob(value: float):
    async def _inner(db, user_id):
        return value
    return _inner


def _tdd(value):
    async def _inner(db, user_id):
        return value
    return _inner


async def _profil(db, user, *, icr=10.0, isf=2.0, cil=6.0):
    db.add(UserProfile(
        user_id=user.id, target_low=4.0, target_high=8.0,
        target_postmeal=cil, isf_manual=isf, icr=icr,
    ))
    await db.flush()


async def _navrh(db, user, *, carbs, iob, cgm=6.0, meal_id=0, trend="stable"):
    return await bcs.suggest_dose(
        db=db, user_id=user.id, meal_id=meal_id, portions=1.0,
        current_cgm=cgm, current_iob=iob,
        current_trend=trend, current_trend_rate=0.0,
        carbs_grams=carbs, cgm_fresh=True, locale="cs",
    )


def _kladna_nula(x) -> bool:
    return x == 0 and math.copysign(1.0, float(x)) == 1.0


# ── modelová situace z otázky Q5 ────────────────────────────────────────────

async def test_obed_30g_iob_3u_na_cili_je_0u_bez_vyzvy_k_jidlu(db, test_user, monkeypatch):
    """30 g / ICR 10 = 3,0 U; IOB 3,0 U; glykémie = cíl ⇒ čistá potřeba 0,0.
    Dnes: „sněz ~5 g“ (eat_carbs_instead True). Po opravě: 0 U, bez výzvy."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(3.0))
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=30, iob=3.0)
    assert r.get("eat_carbs_instead", False) is False, r.get("reason")
    assert r.get("recommended_carbs_g") is None
    assert r["suggested_dose"] == 0
    assert _kladna_nula(r["suggested_dose"])
    assert r["icr_suggestion"]["dose"] == 0
    assert "M279_eat_carbs" not in r["breakdown"]["guardrails_applied"]
    # Odpověď říká POZITIVNĚ, že další inzulin není potřeba (ne „nedostatek dat").
    assert r.get("no_more_insulin_needed") is True
    assert "není potřeba" in r["reason"]
    # I uložený návrh (audit) je 0 U a nenese příznak výzvy k jídlu.
    row = (await db.execute(
        select(BolusSuggestion).where(BolusSuggestion.id == r["suggestion_id"])
    )).scalar_one()
    assert row.suggested_dose == 0
    assert "M279_eat_carbs" not in (row.guardrails_triggered or [])


async def test_obed_30g_iob_3_5u_zaporne_vyzva_k_jidlu_zustava(db, test_user, monkeypatch):
    """Záporná potřeba (−0,5 U) ⇒ výzva k jídlu JAKO DNES (Q5 A)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(3.5))
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=30, iob=3.5)
    assert r["eat_carbs_instead"] is True
    assert r["suggested_dose"] == 0
    assert r["recommended_carbs_g"] >= 5
    assert r.get("no_more_insulin_needed") is not True


async def test_kladna_potreba_se_nemeni(db, test_user, monkeypatch):
    """Kontrola, že se výpočet mimo nulu NEZMĚNIL: IOB 2,0 ⇒ 1,0 U."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(2.0))
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=30, iob=2.0)
    assert r["suggested_dose"] == 1.0
    assert r.get("eat_carbs_instead", False) is False
    assert r.get("no_more_insulin_needed") is not True


# ── −0,0 ────────────────────────────────────────────────────────────────────

async def test_minus_nula_v_icr_vetvi_je_0u_bez_vyzvy(db, test_user, monkeypatch):
    """20 g / ICR 10 = 2,0; korekce (4,9−6,0)/1,0 = −1,1; IOB 0,9
    ⇒ round(2.0 + −1.1 + −0.9, 1) = −0,0. Dnes `-0.0 <= 0` ⇒ „sněz 5 g“."""
    assert str(round(2.0 + -1.1 + -0.9 + 0.0, 1)) == "-0.0"  # past existuje
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.9))
    await _profil(db, test_user, isf=1.0)
    r = await _navrh(db, test_user, carbs=20, iob=0.9, cgm=4.9)
    assert r.get("eat_carbs_instead", False) is False, r.get("reason")
    assert _kladna_nula(r["suggested_dose"])
    assert _kladna_nula(r["icr_suggestion"]["dose"])
    assert r.get("no_more_insulin_needed") is True


async def test_minus_nula_v_midi_vetvi_je_kladna_nula(db, test_user, test_meal, monkeypatch):
    """MIDI (historie jídla): 3× 2,0 U ⇒ meal_dose 2,0; korekce −1,1; IOB 0,9
    ⇒ −0,0. Dnes projde jako „0 U“, ale do odpovědi i do JSON jde `-0.0`."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(0.9))
    await _profil(db, test_user, isf=1.0)
    for _ in range(3):
        db.add(MealProtocol(
            user_id=test_user.id, meal_id=test_meal.id,
            actions=[{"type": "bolus", "amount": 2.0, "linked_to": "this_meal"}],
            outcome_evaluated=True, success=True, shared_bolus=False,
            iob_cluster_bucket="medium",
        ))
    await db.flush()
    r = await _navrh(db, test_user, carbs=None, iob=0.9, cgm=4.9, meal_id=test_meal.id)
    assert r["primary_source"] == "midi"
    assert r.get("eat_carbs_instead", False) is False
    assert _kladna_nula(r["suggested_dose"]), r["suggested_dose"]
    assert _kladna_nula(r["midi_suggestion"]["dose"])
    assert r.get("no_more_insulin_needed") is True


def test_pasmo_presne_nuly_je_od_minus_do_plus_0_05():
    """Zadání: −0,05 < x < +0,05 (včetně −0,0) = přesná nula."""
    f = bcs._je_presna_nula
    for x in (0.0, -0.0, -0.04, 0.04, -1e-16, 1e-16):
        assert f(x) is True, x
    for x in (-0.05, 0.05, -0.1, 0.1, -1.0, None):
        assert f(x) is False, x


async def test_minus_0_04_pred_zaokrouhlenim_je_0u(db, test_user, monkeypatch):
    """−0,04 (hodnota, která by dnes prošla jako „záporná“) ⇒ 0 U bez výzvy.
    Ze vstupů zaokrouhlených na 0,1 U takové číslo nevznikne, proto se
    dosazuje přímo za výstup stropů — testuje se ROZHODNUTÍ větve."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(3.0))
    monkeypatch.setattr(bcs, "_apply_shared_guardrails", lambda dose, **kw: -0.04)
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=30, iob=3.0)
    assert r.get("eat_carbs_instead", False) is False
    assert _kladna_nula(r["suggested_dose"])


async def test_minus_1u_vyzva_k_jidlu_zustava(db, test_user, monkeypatch):
    """−1,0 ⇒ výzva k jídlu (beze změny)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(4.0))
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=30, iob=4.0)
    assert r["eat_carbs_instead"] is True
    assert r["recommended_carbs_g"] >= 5


# ── hranice G2: IOB = 40 % TDD ──────────────────────────────────────────────

async def test_hranice_g2_iob_presne_40_procent_tdd_je_0u_bez_vyzvy(db, test_user, monkeypatch):
    """TDD 40 ⇒ strop kombIOB 16 U. IOB 16 U, jídlo 200 g / ICR 10 = 20 U
    ⇒ čistá potřeba +4 U, strop G2 ji stáhne na 16 − 16 = 0,0.
    Dnes (C4: „≤ 0 ⇒ eat-carbs“) „sněz 5 g“; po Q5 A: 0 U, strop zůstává
    VIDĚT (G2 v guardrailech i v dose_limited)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(16.0))
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd(40.0))
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=200, iob=16.0)
    assert r.get("eat_carbs_instead", False) is False, r.get("reason")
    assert _kladna_nula(r["suggested_dose"])
    assert "G2_kombiob_limit" in r["breakdown"]["guardrails_applied"]
    assert r["dose_limited"]["limited"] is True
    # ⭐ O30 → A (rozhodnutí majitele na konci V2a, PRUBEH.md; V2c-B): nula
    # tady vznikla JEN stropem (čistá potřeba +4 U) ⇒ „0 U — aktivní inzulin
    # je na stropu", ⛔ ne „další inzulin není potřeba". Dřív
    # `no_more_insulin_needed is True` (C05) — vědomě změněno.
    assert r.get("no_more_insulin_needed") is False
    assert r["iob_strop"]["na_strope"] is True
    assert "na stropu" in r["reason"]


async def test_nad_hranici_g2_je_0u_na_strope_bez_vyzvy(db, test_user, monkeypatch):
    """IOB 16,5 U > 40 % TDD, čistá potřeba +3,5 U ⇒ strop dá −0,5.

    ⭐ O30 → A (PRUBEH.md „Rozhodnutí majitele na konci V2a", V2c-B): záporné
    JEN kvůli stropu ⇒ „0 U — aktivní inzulin je na stropu" + varování,
    ⛔ BEZ výzvy k jídlu. Dřív (Q5 A doslova) „výzva jako dnes" —
    `test_nad_hranici_g2_zustava_vyzva_jako_dnes`, vědomě změněno."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _server_iob(16.5))
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd(40.0))
    await _profil(db, test_user)
    r = await _navrh(db, test_user, carbs=200, iob=16.5)
    assert r.get("eat_carbs_instead", False) is False
    assert _kladna_nula(r["suggested_dose"])
    assert r["iob_strop"]["na_strope"] is True
    assert r["iob_strop"]["davka_bez_stropu"] == 3.5
