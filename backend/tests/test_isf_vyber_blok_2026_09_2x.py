"""V2c-B — výběr ISF pro návrh dávky, noc jen snížit, strop IOB (O30 A), O49, O52.

ROZHODNUTÍ MAJITELE (citace)
----------------------------
* K5-2 (KOLO-4.md): „pořadí **vypočtený (blok → den) → ruční → 100/TDD**; při
  rozdílu ruční × vypočtený > 25 % dialog ‚smazat / upravit / nechat'; změna
  vypočteného ISF o > 25 % týdně ⇒ appka to řekne".
* KOLO-4 E / DK4: 🗣️ „když ruční ISF není zadaný, tak se přeskočí".
* K4-1 B (KOLO-4 A: „ano B"): noční blok smí dávku jen **snížit** proti
  celodennímu. PRUBEH výchozí rozhodnutí 2: bez celodenního ⇒ proti další
  použitelné úrovni (ruční, jinak 100/TDD).
* K5-1 bod 7: na kartě vždy, s čím appka počítá („ISF 1,7 (večer, z 22 korekcí)").
* PRUBEH výchozí rozhodnutí 4: týdenní změna po blocích, jen informace.
* O30 → A (PRUBEH „Rozhodnutí majitele na konci V2a"): předvyplnit se stropem +
  výrazné varování s čísly; se stropem ≤ 0 jen kvůli stropu ⇒ „0 U — aktivní
  inzulin je na stropu", ⛔ bez výzvy k jídlu.
* O49 → b, O52 → b (PRUBEH „Rozhodnutí majitele na konci V2b").

JAK SPOUŠTĚT (sandbox, skutečná PostgreSQL — nic se nepřeskakuje)
------------------------------------------------------------------
    GB_PGDATA=/tmp/pg_x bash scripts/dev-sandbox-postgres.sh tests/test_isf_vyber_blok_2026_09_2x.py

⛔ Mockuje se jen serverový IOB (`_compute_server_iob`) a u některých testů
TDD (`_get_tdd_stats` / `_get_avg_tdd`), aby se nemusely skládat dávky za
14 dní. Korekce (tabulka `isf_korekce`, kontrakt V2c-A `odhad_isf`), profil,
protokoly jídla, stropy a uložení návrhu jedou přes skutečnou DB.
Blok dne „teď" se nastaví zónou pacienta (`user_profiles.timezone`,
`Etc/GMT±N`) — výběr běží přes skutečné `blok_dne_pacienta`.
"""
from __future__ import annotations

import re
import uuid
from datetime import datetime, timedelta, timezone

from models.insulin_dose import InsulinDose
from models.isf_estimate import ISFKorekce
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile
from services import bolus_calculator_service as bcs

_CIL_HODINA = {"noc": 2, "rano": 9, "odpoledne": 15, "vecer": 20}


def _tz_pro_blok(blok: str) -> str:
    """IANA zóna, ve které je TEĎ místní hodina uprostřed bloku ``blok``."""
    h = datetime.now(timezone.utc).hour
    posun = ((_CIL_HODINA[blok] - h + 12) % 24) - 12      # −12 … +11
    # Etc/GMT má obrácené znaménko: UTC+2 = "Etc/GMT-2".
    return "Etc/GMT" + ("-" if posun > 0 else "+") + str(abs(posun)) if posun else "Etc/GMT"


async def _profil(db, user, *, blok="vecer", isf=None, icr=10.0, cil=6.0, prefs=None):
    db.add(UserProfile(
        user_id=user.id, target_low=4.0, target_high=8.0, target_postmeal=cil,
        isf_manual=isf, icr=icr, timezone=_tz_pro_blok(blok),
        data_source_preferences=prefs or {},
    ))
    await db.flush()


async def _korekce(db, user, blok: str, hodnoty, *, dni_zpet=20):
    """Čisté korekce (výstup V2c-A) — ⛔ dávky starší 14 dní, ať nevstoupí do TDD."""
    for i, isf in enumerate(hodnoty):
        kdy = datetime.now(timezone.utc) - timedelta(days=dni_zpet, hours=i)
        d = InsulinDose(
            user_id=user.id, amount=2.0, insulin_type="rapid", insulin_name="NovoRapid",
            timestamp=kdy, source="novopen6", idempotency_key=str(uuid.uuid4()),
        )
        db.add(d)
        await db.flush()
        db.add(ISFKorekce(
            user_id=user.id, insulin_dose_id=d.id, dose_timestamp=kdy,
            time_block=blok, isf_value=isf, cgm_drop=isf * 2.0,
            insulin_acted=2.0, dose_amount=2.0, baseline_cgm=11.0,
            end_cgm=11.0 - isf * 2.0, cgm_coverage=1.0, cgm_source="dexcom_g7",
        ))
    await db.flush()


def _iob(value):
    async def _f(db, user_id):
        return value
    return _f


def _tdd_stats(tdd, dni=14):
    async def _f(db, user_id):
        return tdd, dni
    return _f


def _tdd(value):
    async def _f(db, user_id):
        return value
    return _f


async def _navrh(db, user, *, cgm, carbs=10.0, iob=0.0, meal_id=0):
    return await bcs.suggest_dose(
        db=db, user_id=user.id, meal_id=meal_id, portions=1.0,
        current_cgm=cgm, current_iob=iob, current_trend="stable",
        current_trend_rate=0.0, carbs_grams=carbs, cgm_fresh=True, locale="cs",
    )


VECER_7 = [1.6, 1.62, 1.65, 1.68, 1.7, 1.72, 1.75]          # medián 1,68


# ═════════════════════════════════════════════════════════════════════════════
# NEW08 — pořadí blok → den → ruční (jen zadaný) → 100/TDD
# ═════════════════════════════════════════════════════════════════════════════

async def test_new08_vecer_blok_7_korekci_ma_prednost(db, test_user, monkeypatch):
    """Večer, blok 7 korekcí (medián 1,68), den 22 (1,5), ruční nezadaný
    ⇒ ISF 1,68; korekce 12 → 6 = 3,6 U (K3-2). Dnes: AVG `isf_estimates`
    (prázdné) ⇒ vypočtený ISF návrh vůbec nevidí."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="vecer")
    await _korekce(db, test_user, "vecer", VECER_7)
    await _korekce(db, test_user, "odpoledne", [1.5] * 15)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 3.6
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"], ev["blok"], ev["pocet_korekci"]) == (1.68, "blok", "vecer", 7)
    assert r["breakdown"]["isf"] == 1.68
    assert ev["text"] == "ISF 1,68 (večer, z 7 korekcí)"


async def test_new08_rano_2_korekce_bere_celodenni(db, test_user, monkeypatch):
    """Ráno jen 2 korekce ⇒ celodenní 1,5 (22 korekcí), i když je zadaný ruční
    3,0 — vypočtený má před ručním přednost (K5-2, nahrazuje D-BOLUS-002)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="rano", isf=3.0)
    await _korekce(db, test_user, "rano", [1.9, 2.0])
    await _korekce(db, test_user, "odpoledne", [1.5] * 20)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 4.0
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"], ev["pocet_korekci"]) == (1.5, "den", 22)
    assert ev["duvod"] == "blok_malo_korekci"
    assert ev["blok_pocet_korekci"] == 2
    assert r["breakdown"]["isf_source"] == "computed"   # starý klient


async def test_new08_den_8_rucni_nezadany_bere_100_tdd(db, test_user, monkeypatch):
    """Den 8 korekcí (< 10), ruční nezadaný ⇒ PŘESKOČIT (DK4) ⇒ 100/40 = 2,5."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    monkeypatch.setattr(bcs, "_get_tdd_stats", _tdd_stats(40.0))
    await _profil(db, test_user, blok="odpoledne")
    await _korekce(db, test_user, "odpoledne", [1.2] * 4)
    await _korekce(db, test_user, "vecer", [1.2] * 4)
    r = await _navrh(db, test_user, cgm=11.0)
    assert r["breakdown"]["correction"] == 2.0
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"]) == (2.5, "rule_100")
    assert ev["den_pocet_korekci"] == 8


async def test_new08_rucni_3_den_8_bere_rucni(db, test_user, monkeypatch):
    """Ruční 3,0 zadaný, den 8 korekcí (nepoužitelný) ⇒ 3,0 (ruční)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="odpoledne", isf=3.0)
    await _korekce(db, test_user, "vecer", [1.2] * 8)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 2.0
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"]) == (3.0, "rucni")
    assert ev["text"] == "ISF 3,0 (ruční)"


# ═════════════════════════════════════════════════════════════════════════════
# NEW09 — K4-1 B: noc smí dávku jen snížit
# ═════════════════════════════════════════════════════════════════════════════

async def test_new09_noc_1_23_den_1_5_korekce_4_0_ne_4_9(db, test_user, monkeypatch):
    """V noci 12 → 6: noc 1,23 by dal 4,9 U, celodenní 1,5 ⇒ 4,0 U (K4-1 B)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [1.23] * 5)
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 4.0, "noc nesmí korekci zvýšit (4,9 U)"
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"], ev["duvod"]) == (1.5, "den", "noc_jen_snizit")
    assert ev["noc_isf_nepouzit"] == 1.23


async def test_new09_noc_1_8_den_1_5_snizeni_povoleno(db, test_user, monkeypatch):
    """Noc 1,8 ≥ den 1,5 ⇒ noční se použije (menší korekce) ⇒ 6/1,8 = 3,3 U."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [1.8] * 5)
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 3.3
    assert r["isf_evidence"]["zdroj"] == "blok"


async def test_new09_noc_bez_celodenniho_porovna_s_100_tdd(db, test_user, monkeypatch):
    """Výchozí rozhodnutí 2: noc 1,23 (5 korekcí), den jen 5 (< 10), ruční
    nezadaný ⇒ porovnat se 100/TDD (40 ⇒ 2,5) ⇒ 2,5 ⇒ 6/2,5 = 2,4 U."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    monkeypatch.setattr(bcs, "_get_tdd_stats", _tdd_stats(40.0))
    await _profil(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [1.23] * 5)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 2.4
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"], ev["duvod"]) == (2.5, "rule_100", "noc_jen_snizit")


async def test_new09_noc_bez_celodenniho_porovna_s_rucnim(db, test_user, monkeypatch):
    """Výchozí rozhodnutí 2: noc 1,23, den < 10, ruční 1,5 ⇒ ruční ⇒ 4,0 U."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="noc", isf=1.5)
    await _korekce(db, test_user, "noc", [1.23] * 5)
    r = await _navrh(db, test_user, cgm=12.0)
    assert r["breakdown"]["correction"] == 4.0
    assert r["isf_evidence"]["zdroj"] == "rucni"


def test_vyber_isf_je_cista_funkce_poradi_k5_2():
    """Čistá výběrová funkce: celé pořadí bez DB."""
    from tests.test_bolus_golden import _odhad_isf

    o = _odhad_isf(blok="vecer", blok_isf=1.68, blok_n=7, den_isf=1.5, den_n=22)
    assert bcs.vyber_isf(o, "vecer", isf_manual=3.0, isf_100=2.5)["hodnota"] == 1.68
    assert bcs.vyber_isf(o, "rano", isf_manual=3.0, isf_100=2.5)["hodnota"] == 1.5
    o = _odhad_isf(den_isf=1.5, den_n=8)
    assert bcs.vyber_isf(o, "rano", isf_manual=None, isf_100=2.5)["zdroj"] == "rule_100"
    assert bcs.vyber_isf(o, "rano", isf_manual=3.0, isf_100=2.5)["zdroj"] == "rucni"
    assert bcs.vyber_isf(o, "rano", isf_manual=None, isf_100=None)["hodnota"] is None


# ═════════════════════════════════════════════════════════════════════════════
# NEW10 — původ ISF v odpovědi vždy
# ═════════════════════════════════════════════════════════════════════════════

async def test_new10_korekce_0_u_isf_evidence_pritomne(db, test_user, monkeypatch):
    """Glykémie na cíli ⇒ korekce 0 U, karta přesto ukáže, s čím počítá."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="vecer")
    await _korekce(db, test_user, "vecer", [1.7] * 22)
    r = await _navrh(db, test_user, cgm=6.0)
    assert r["breakdown"]["correction"] == 0.0
    ev = r["isf_evidence"]
    assert ev["hodnota"] == 1.7 and ev["zdroj"] == "blok" and ev["pocet_korekci"] == 22
    assert ev["text"] == "ISF 1,7 (večer, z 22 korekcí)"


async def test_new10_vyzva_k_jidlu_nese_isf_evidence(db, test_user, monkeypatch):
    """I výzva k jídlu (záporná potřeba bez stropu) nese původ ISF."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(4.0))
    await _profil(db, test_user, blok="vecer", isf=2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=30.0, iob=4.0)
    assert r["eat_carbs_instead"] is True
    assert r["isf_evidence"]["zdroj"] == "rucni"


# ═════════════════════════════════════════════════════════════════════════════
# NEW11 — ruční × vypočtený celodenní > 25 %
# ═════════════════════════════════════════════════════════════════════════════

async def test_new11_rucni_3_vypocteny_2_1_prizak(db, test_user, monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="odpoledne", isf=3.0)
    await _korekce(db, test_user, "vecer", [2.1] * 10)
    r = await _navrh(db, test_user, cgm=6.0)
    n = r["isf_evidence"]["isf_manual_nesouhlas"]
    assert n is not None, "ruční 3,0 × vypočtený 2,1 (−30 %) ⇒ dialog"
    assert (n["rucni"], n["vypocteny"], n["rozdil_pct"]) == (3.0, 2.1, -30.0)
    assert n["zobrazit_dialog"] is True
    assert "Smazat" in n["text"]


async def test_new11_rucni_3_vypocteny_2_4_nic(db, test_user, monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="odpoledne", isf=3.0)
    await _korekce(db, test_user, "vecer", [2.4] * 10)
    r = await _navrh(db, test_user, cgm=6.0)
    assert r["isf_evidence"]["isf_manual_nesouhlas"] is None


async def test_new11_po_nechat_se_dialog_neopakuje(db, test_user, monkeypatch):
    """Volba „nechat" (uložená dvojice 3,0 / 2,1) ⇒ dialog znovu až při další
    změně vypočteného o > 25 %."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="odpoledne", isf=3.0,
                  prefs={bcs.ISF_NECHAT_PREF_KEY: {"rucni": 3.0, "vypocteny": 2.1}})
    await _korekce(db, test_user, "vecer", [2.1] * 10)
    r = await _navrh(db, test_user, cgm=6.0)
    assert r["isf_evidence"]["isf_manual_nesouhlas"]["zobrazit_dialog"] is False


async def test_new11_po_nechat_dalsi_zmena_nad_25_ukaze_znovu(db, test_user, monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="odpoledne", isf=3.0,
                  prefs={bcs.ISF_NECHAT_PREF_KEY: {"rucni": 3.0, "vypocteny": 2.1}})
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=6.0)
    assert r["isf_evidence"]["isf_manual_nesouhlas"]["zobrazit_dialog"] is True


# ═════════════════════════════════════════════════════════════════════════════
# NEW12 — týdenní změna vypočteného ISF > 25 % (informace)
# ═════════════════════════════════════════════════════════════════════════════

async def test_new12_1_5_na_1_1_je_zmena(db, test_user, monkeypatch):
    """Před týdnem celodenní 1,5 (10 korekcí), teď přibylo 12 korekcí po 1,1
    ⇒ medián 1,1 (−27 %) ⇒ `isf_zmena_tydne`."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, blok="rano")
    await _korekce(db, test_user, "odpoledne", [1.5] * 10, dni_zpet=20)
    await _korekce(db, test_user, "odpoledne", [1.1] * 12, dni_zpet=2)
    _t, isf, _w, _s, ev = await bcs._vyber_korekce(db, test_user.id, locale="cs")
    assert isf == 1.1
    z = ev["isf_zmena_tydne"]
    assert z is not None
    assert (z["predtim"], z["ted"], z["zmena_pct"], z["blok"]) == (1.5, 1.1, -26.7, "rano")


async def test_new12_1_5_na_1_3_nic(db, test_user, monkeypatch):
    await _profil(db, test_user, blok="rano")
    await _korekce(db, test_user, "odpoledne", [1.5] * 10, dni_zpet=20)
    await _korekce(db, test_user, "odpoledne", [1.3] * 12, dni_zpet=2)
    _t, isf, _w, _s, ev = await bcs._vyber_korekce(db, test_user.id, locale="cs")
    assert isf == 1.3
    assert ev["isf_zmena_tydne"] is None


# ═════════════════════════════════════════════════════════════════════════════
# O30 → A — strop G2 výrazně; „0 U na stropu" bez výzvy k jídlu
# ═════════════════════════════════════════════════════════════════════════════

async def test_o30_tdd_40_iob_12_potreba_6_predvyplni_4_s_varovanim(db, test_user, monkeypatch):
    """TDD 40 ⇒ strop 16 U. IOB 12, jídlo 180 g / ICR 10 = 18 ⇒ čistá potřeba 6 U
    ⇒ předvyplněno 4 U + varování „bez stropu 6 U"."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(12.0))
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd(40.0))
    await _profil(db, test_user, isf=2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=180.0, iob=12.0)
    assert r["suggested_dose"] == 4.0
    s = r["iob_strop"]
    assert s is not None
    assert (s["iob"], s["davka_bez_stropu"], s["davka_se_stropem"], s["na_strope"]) == (12.0, 6.0, 4.0, False)
    assert r["warnings"][0] == s["text"]
    # B2.1 (O7, 2. 10. 2026): výchozí text vysvětluje strop BEZ čísla „bez
    # stropu" (dřív „Bez stropu by vyšlo 6.0 U"); číslo je jen v
    # `text_odkryti` (tlačítko „Ukázat spočtenou dávku") a v payloadu.
    assert "Strop aktivního inzulinu: 4,0 U" in s["text"]
    assert "12,0 U" in s["text"] and "(16,0 U)" in s["text"]
    # 🪤 OPR-1b (2. 10. 2026, brána G5): text SPRÁVNĚ obsahuje „(16.0 U)"
    # (strop 40 % TDD), a ten má v sobě podřetězec „6.0 U" ⇒ hledat číslo
    # 6.0 U jen jako samostatné (ne jako konec „16.0 U").
    assert re.search(r"(?<![\d.,])6[.,]0 U", s["text"]) is None
    assert "Bez stropu appka spočítala 6,0 U" in s["text_odkryti"]
    assert r.get("no_more_insulin_needed") is False


async def test_o30_iob_17_jidlo_je_0u_na_strope_bez_vyzvy(db, test_user, monkeypatch):
    """IOB 17 > 16 (40 % TDD), jídlo 200 g ⇒ čistá potřeba +3 U, strop −1 U.
    Dnes: výzva „sněz sacharidy". Po O30 A: 0 U — aktivní inzulin je na stropu."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(17.0))
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd(40.0))
    await _profil(db, test_user, isf=2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=200.0, iob=17.0)
    assert r.get("eat_carbs_instead", False) is False, r.get("reason")
    assert r.get("recommended_carbs_g") is None
    assert r["suggested_dose"] == 0
    assert r["iob_strop"]["na_strope"] is True
    assert r["iob_strop"]["davka_bez_stropu"] == 3.0
    assert r["reason"] == "0 U — aktivní inzulin je na stropu."
    assert r["no_more_insulin_needed"] is False
    assert r["warnings"][0] == r["iob_strop"]["text"]


async def test_o30_zaporne_bez_stropu_vyzva_k_jidlu_zustava(db, test_user, monkeypatch):
    """Záporná potřeba už BEZ stropu (30 g, IOB 4 ⇒ −1 U) ⇒ výzva jako dřív (C05/Q5 A)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(4.0))
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd(40.0))
    await _profil(db, test_user, isf=2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=30.0, iob=4.0)
    assert r["eat_carbs_instead"] is True


async def test_o30_bez_zasahu_stropu_zadne_iob_strop(db, test_user, monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(2.0))
    monkeypatch.setattr(bcs, "_get_avg_tdd", _tdd(40.0))
    await _profil(db, test_user, isf=2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=50.0, iob=2.0)
    assert r["suggested_dose"] == 3.0
    assert r["iob_strop"] is None


# ═════════════════════════════════════════════════════════════════════════════
# O49 — pod 3 podáními rozhoduje o výzvě k jídlu jen ICR
# ═════════════════════════════════════════════════════════════════════════════

async def _podani(db, user, meal, pocet, davka):
    for _ in range(pocet):
        db.add(MealProtocol(
            user_id=user.id, meal_id=meal.id,
            actions=[{"type": "bolus", "amount": davka, "linked_to": "this_meal"}],
            outcome_evaluated=True, success=True, shared_bolus=False,
            iob_cluster_bucket="high",
        ))
    await db.flush()


async def test_o49_burrito_1_podani_zaporna_historie_nevyzve_k_jidlu(db, test_user, test_meal, monkeypatch):
    """Burrito 60 g, ICR 10, 1 podání 2 U, IOB 3 U: historie 2 − 3 = −1 U,
    ICR 6 − 3 = +3 U. Dnes: „sněz sacharidy". Po O49: 3 U z gramů (hlavní),
    historie jen informativně „−1 U", bez výzvy."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(3.0))
    await _profil(db, test_user, isf=2.0)
    await _podani(db, test_user, test_meal, 1, 2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=60.0, iob=3.0, meal_id=test_meal.id)
    assert r.get("eat_carbs_instead", False) is False, r.get("reason")
    assert r["primary_source"] == "icr"
    assert r["suggested_dose"] == 3.0
    assert r["midi_suggestion"]["informativni"] is True
    assert r["midi_suggestion"]["zaporna_potreba_u"] == -1.0
    assert r["midi_suggestion"]["dose"] == 0.0


async def test_o49_hranice_3_podani_vyzva_zustava(db, test_user, test_meal, monkeypatch):
    """Od 3 podání je historie hlavní ⇒ záporná historie = výzva (beze změny)."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(3.0))
    await _profil(db, test_user, isf=2.0)
    await _podani(db, test_user, test_meal, 3, 2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=60.0, iob=3.0, meal_id=test_meal.id)
    assert r["eat_carbs_instead"] is True


async def test_o49_bez_icr_zustava_historie_jediny_zdroj(db, test_user, test_meal, monkeypatch):
    """Pod 3 podáními, ale ICR nejde spočítat (není ICR ani TDD) ⇒ historie je
    jediný zdroj ⇒ záporná ⇒ výzva k jídlu jako dřív."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(3.0))
    await _profil(db, test_user, isf=2.0, icr=None)
    await _podani(db, test_user, test_meal, 1, 2.0)
    r = await _navrh(db, test_user, cgm=6.0, carbs=60.0, iob=3.0, meal_id=test_meal.id)
    assert r["eat_carbs_instead"] is True


# ═════════════════════════════════════════════════════════════════════════════
# O52 — úspěšnost na kartě jen z vyhodnocených
# ═════════════════════════════════════════════════════════════════════════════

async def test_o52_tvaroh_8_uspech_2_neuspech_5_nelze_posoudit_je_80(db, test_user, test_meal, monkeypatch):
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.0))
    await _profil(db, test_user, isf=2.0)
    for success in [True] * 8 + [False] * 2 + [None] * 5:
        db.add(MealProtocol(
            user_id=test_user.id, meal_id=test_meal.id,
            actions=[{"type": "bolus", "amount": 4.0, "linked_to": "this_meal"}],
            outcome_evaluated=True, success=success, shared_bolus=False,
            iob_cluster_bucket="low",
        ))
    await db.flush()
    r = await _navrh(db, test_user, cgm=6.0, carbs=40.0, meal_id=test_meal.id)
    h = r["history"]
    assert h["total_occurrences"] == 15
    assert h["successful"] == 8
    assert h["success_rate_pct"] == 80.0, "dnes 53,3 % (8/15)"
    assert h["evaluated"] == 10 and h["nelze_posoudit"] == 5

    hist = await bcs.get_meal_history(db, test_user.id, test_meal.id)
    assert hist["success_rate_pct"] == 80.0


# ═════════════════════════════════════════════════════════════════════════════
# NEW11 — uložení volby „nechat" přes PUT /profile (data_source_preferences)
# ═════════════════════════════════════════════════════════════════════════════

async def test_new11_nechat_se_ulozi_pres_profil(client, auth_headers):
    from routers import profile as profile_router

    assert profile_router.ISF_NECHAT_PREF_KEY == bcs.ISF_NECHAT_PREF_KEY
    klic = bcs.ISF_NECHAT_PREF_KEY
    r = await client.put("/api/v1/profile", headers=auth_headers, json={
        "data_source_preferences": {"steps": "garmin", klic: {"rucni": 3, "vypocteny": 2.1}}})
    assert r.status_code == 200, r.text
    assert r.json()["data_source_preferences"][klic] == {"rucni": 3.0, "vypocteny": 2.1}
    # nesmysl se zahodí, předchozí volba zůstane
    r = await client.put("/api/v1/profile", headers=auth_headers, json={
        "data_source_preferences": {klic: {"rucni": "x"}}})
    assert r.json()["data_source_preferences"][klic] == {"rucni": 3.0, "vypocteny": 2.1}
    # null = zapomenout (ostatní klíče zůstanou)
    r = await client.put("/api/v1/profile", headers=auth_headers, json={
        "data_source_preferences": {klic: None}})
    prefs = r.json()["data_source_preferences"]
    assert klic not in prefs and prefs["steps"] == "garmin"
