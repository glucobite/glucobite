"""V2c-OPRAVY-2 — nálezy nezávislé revize V2c-OPRAVY (S1, S2).

ROZHODNUTÍ MAJITELE (26. 9. 2026, citace)
-----------------------------------------
* 🗣️ „souhlasim pokracuj" (na návrh V2c-OPRAVY-REVIZE S1 + S2):
  - S1: výzva „sněz sacharidy" — ``carb_factor = max(5, ISF × 3)`` se v noci
    počítá z VĚTŠÍHO z porovnaných ISF kandidátů (noční blok × další úroveň).
    Noční oprava (V2c-OPRAVY, pod cílem menší ISF) tak radu k jídlu nesníží.
    ⛔ Dávka inzulinu (odečet, excess) se NEMĚNÍ ani o setinu.
  - S2: text ``bolus.dose_limited.iob_strop`` bere „z X U" z události G2
    (``from_u``), ne z dávky před G4.

* 🗣️ „ano dle tveho doporuceni" (26. 9. 2026, S1 varianta a)): rada „sněz
  sacharidy" v noci pod cílem PŘESNĚ jako před noční opravou — OBA kroky
  (přebytek inzulinu pro výpočet gramů I ``carb_factor``) z VĚTŠÍHO ISF
  kandidáta ⇒ 13 g (dřív 16 g / 18 g = smíšené ISF). Přebytek pro gramy se
  přepočítá zvlášť jen pro výzvu; ⛔ dávka, korekce ani to, KDY výzva vzniká,
  se nemění.

Testy S1/S2 (kromě „kontrol") na kódu před V2c-OPRAVY-2 SPADNOU; testy S1
13 g na kódu se smíšeným ISF (16 g / 18 g) SPADNOU.

    GB_PGDATA=/tmp/pg_v2co2 bash scripts/dev-sandbox-postgres.sh tests/test_v2c_opravy_2_2026_09_26.py
"""
from __future__ import annotations

from services import bolus_calculator_service as bcs
from tests.test_isf_vyber_blok_2026_09_2x import (
    _iob, _korekce, _navrh, _profil,
)

# „Jídlo 0": ICR větev potřebuje carbs > 0 ⇒ 0,4 g / ICR 10 = 0,04 ⇒ round 0,0 U.
_JIDLO_0 = 0.4


async def _vyzva(db, user, monkeypatch, *, blok, blok_isf, dalsi_blok, dalsi_isf):
    """CGM 4,8, cíl 6, IOB 1,0 U, jídlo 0 U ⇒ výzva „sněz sacharidy"."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(1.0))
    await _profil(db, user, blok=blok)
    await _korekce(db, user, blok, [blok_isf] * 5)
    await _korekce(db, user, dalsi_blok, [dalsi_isf] * 10)
    r = await _navrh(db, user, cgm=4.8, carbs=_JIDLO_0, iob=1.0)
    assert r["eat_carbs_instead"] is True, r
    assert r["suggested_dose"] == 0
    return r


# ═════════════════════════════════════════════════════════════════════════════
# S1 — rada k jídlu z většího ISF kandidáta (jen noc), dávka beze změny
# ═════════════════════════════════════════════════════════════════════════════

async def test_s1_noc_3_0_den_1_5_rada_k_jidlu_z_vetsiho_isf(db, test_user, monkeypatch):
    """Noc 3,0 / den 1,5, pod cílem ⇒ dávka s ISF 1,5 (−0,8 U, V2c-OPRAVY,
    beze změny). Varianta a): gramy celé z ISF 3,0 — korekce −0,4 U ⇒
    přebytek 1,4 U × 9 g/U = 12,6 ⇒ 13 g (= před noční opravou; smíšené
    ISF dávalo 1,8 × 9 = 16 g, před S1 1,8 × 5 = 9 g)."""
    r = await _vyzva(db, test_user, monkeypatch,
                     blok="noc", blok_isf=3.0, dalsi_blok="vecer", dalsi_isf=1.5)
    # ⛔ dávka / odečet beze změny (V2c-OPRAVY)
    assert r["breakdown"]["correction"] == -0.8
    assert r["isf_evidence"]["hodnota"] == 1.5
    assert r["recommended_carbs_g"] >= 13, "rada k jídlu nižší než před noční opravou"
    assert r["recommended_carbs_g"] == 13


async def test_s1_noc_1_2_den_3_0_rada_k_jidlu_z_vetsiho_isf(db, test_user, monkeypatch):
    """Noc 1,2 / den 3,0, pod cílem ⇒ použije se noční 1,2 (−1,0 U, beze
    změny). Varianta a): gramy celé z ISF 3,0 ⇒ (0,4 + 1,0) × 9 = 12,6 ⇒
    13 g (smíšené ISF 2,0 × 9 = 18 g; před S1 2,0 × 5 = 10 g)."""
    r = await _vyzva(db, test_user, monkeypatch,
                     blok="noc", blok_isf=1.2, dalsi_blok="vecer", dalsi_isf=3.0)
    assert r["breakdown"]["correction"] == -1.0
    ev = r["isf_evidence"]
    assert (ev["hodnota"], ev["zdroj"]) == (1.2, "blok")
    assert r["recommended_carbs_g"] >= 13
    assert r["recommended_carbs_g"] == 13


async def test_s1_kontrola_mimo_noc_beze_zmeny(db, test_user, monkeypatch):
    """Kontrola: večer blok 1,5 / den 3,0 ⇒ ISF 1,5 i pro gramy (1,8 × 5 = 9 g)."""
    r = await _vyzva(db, test_user, monkeypatch,
                     blok="vecer", blok_isf=1.5, dalsi_blok="odpoledne", dalsi_isf=3.0)
    assert r["isf_evidence"]["hodnota"] == 1.5
    assert r["breakdown"]["correction"] == -0.8
    assert r["recommended_carbs_g"] == 9


def test_s1a_prebytek_pro_gramy_cista_funkce():
    """Varianta a): přebytek pro gramy = celý výpočet s větším ISF; jiné
    vstupy ⇒ přebytek beze změny (mimo noc, nad cílem, bez ISF)."""
    f = bcs._prebytek_pro_radu_k_jidlu
    kw = dict(current_cgm=4.8, target_cgm=6.0, meal_dose=0.0,
              iob_adj=-1.0, trend_adj=0.0)
    # noc: použitý 1,5 (−0,8 U), větší 3,0 ⇒ −0,4 − 1,0 = −1,4 ⇒ 1,4 U
    assert f(excess_insulin=1.8, isf_value=1.5, isf_rada=3.0,
             correction=-0.8, **kw) == 1.4
    # mimo noc (isf_rada == isf_value) ⇒ beze změny
    assert f(excess_insulin=1.8, isf_value=1.5, isf_rada=1.5,
             correction=-0.8, **kw) == 1.8
    # nad cílem / nečerstvá CGM (korekce 0) ⇒ beze změny
    assert f(excess_insulin=1.0, isf_value=1.5, isf_rada=3.0,
             correction=0.0, **kw) == 1.0
    assert f(excess_insulin=1.8, isf_value=None, isf_rada=None,
             correction=0.0, **kw) == 1.8
    # G4 (CGM < 4,5 ⇒ ×0,8) i v přepočtu: 4,2 / cíl 6 / ISF 3 ⇒ −0,6 − 1,0
    # = −1,6 ⇒ ×0,8 = −1,3 ⇒ 1,3 U
    kw4 = dict(kw, current_cgm=4.2)
    assert f(excess_insulin=2.0, isf_value=1.5, isf_rada=3.0,
             correction=-1.2, **kw4) == 1.3
    # s větším ISF by dávka vyšla ≥ 0 ⇒ přebytek 0 (výzva zůstává — o ní
    # rozhoduje dávka; gramy spadnou na podlahu 5 g): 1,5 − 0,8 − 1,0 = −0,3
    # (dávka ⇒ výzva), s ISF 3,0: 1,5 − 0,4 − 1,0 = +0,1 ⇒ přebytek 0
    kw0 = dict(kw, meal_dose=1.5)
    assert f(excess_insulin=0.3, isf_value=1.5, isf_rada=3.0,
             correction=-0.8, **kw0) == 0.0


async def test_s1a_davka_bez_vyzvy_beze_zmeny(db, test_user, monkeypatch):
    """⛔ Kontrola dávky: noc 3,0 / den 1,5, CGM 4,8, IOB 0,5, jídlo 20 g
    (ICR 10 ⇒ 2,0 U) ⇒ 2,0 − 0,8 − 0,5 = 0,7 U (ISF 1,5, V2c-OPRAVY) —
    varianta a) na dávku nesahá, výzva nevzniká."""
    monkeypatch.setattr(bcs, "_compute_server_iob", _iob(0.5))
    await _profil(db, test_user, blok="noc")
    await _korekce(db, test_user, "noc", [3.0] * 5)
    await _korekce(db, test_user, "vecer", [1.5] * 10)
    r = await _navrh(db, test_user, cgm=4.8, carbs=20.0, iob=0.5)
    assert not r.get("eat_carbs_instead"), r
    assert r["isf_evidence"]["hodnota"] == 1.5
    assert r["breakdown"]["correction"] == -0.8
    assert r["suggested_dose"] == 0.7


# ═════════════════════════════════════════════════════════════════════════════
# S2 — G4 + G2: „z X U" = vstup do stropu G2, ne dávka před G4
# ═════════════════════════════════════════════════════════════════════════════

def test_s2_g4_a_g2_text_z_2_4_na_1_0():
    """CGM 4,3: 3,0 U → G4 (×0,8) 2,4 U → strop G2 (IOB 7 + dávka ≤ 8) 1,0 U.
    Strop stáhl dávku z 2,4 U, ne z 3,0 U (to udělala úprava G4)."""
    limits = []
    out = bcs._apply_shared_guardrails(
        3.0, relative_cap=None, cap_label="x", current_cgm=4.3,
        current_iob=7.0, tdd=20.0, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    assert out == 1.0
    assert [e["guardrail"] for e in limits] == [
        "G4_low_glucose_warning", "G2_kombiob_limit"]
    payload, warning = bcs._build_dose_limited(
        limits, original=3.0, final=out, locale="cs")
    assert "strop aktivního inzulinu" in warning
    # B2.1 (O7, 2. 10. 2026): věta stropu už „z X U" nemá (číslo bez stropu
    # až po klepnutí) ⇒ dřív „z 2.4 U na 1.0 U", teď jen „… na 1.0 U.".
    assert "na 1,0 U" in warning, warning
    assert "2,4 U" not in warning.split("\n\n")[0]
    strop_veta = warning.split("\n\n")[0]
    assert "3,0 U" not in strop_veta, "3,0 → 2,4 patří úpravě G4 (druhý odstavec)"
    # OPR-1 bod 5 (NOC-B2-01, 2. 10. 2026, ⏳ k potvrzení majitelem): dřív
    # `assert "3.0 U → 2.4 U" in warning` (věta G4 s čísly). Dokud zasahuje
    # G2, věta G4 mezivýsledek před stropem neukáže — jen důvod a „−20 %".
    assert "3,0 U → 2,4 U" not in warning
    assert "−20 %" in warning.split("\n\n")[1]  # G4 věta dál vidět (2. odstavec)
    # Čísla v payloadu beze změny (original = před vším).
    assert payload["original_dose"] == 3.0 and payload["final_dose"] == 1.0


def test_s2_kontrola_samotny_g2_beze_zmeny():
    limits = []
    out = bcs._apply_shared_guardrails(
        6.0, relative_cap=None, cap_label="x", current_cgm=8.0,
        current_iob=12.0, tdd=40.0, guardrails=[], warnings=[],
        locale="cs", limits=limits,
    )
    _payload, warning = bcs._build_dose_limited(
        limits, original=6.0, final=out, locale="cs")
    # B2.1 (O7, 2. 10. 2026): dřív „z 6.0 U na 4.0 U"; číslo bez stropu
    # (6,0 U) je teď jen za tlačítkem ⇒ text „… na 4.0 U." bez „z 6.0 U".
    assert "na 4,0 U" in warning and "6,0 U" not in warning
