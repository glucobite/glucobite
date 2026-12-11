"""WELLNESS SCORE KRMÍ MEZINÁRODNÍ TIR — a ⛔ nikdo to příště „nesjednotí".

ROZHODNUTÍ MAJITELE 18. 9. 2026
-------------------------------
GlucoBite Wellness Score bere ``tir`` z ``advanced["tir_std_pct"]``, tedy TIR
za MEZINÁRODNÍM pásmem 3,9–10,0 (ADA/ATTD, Battelino 2019).
⛔ NE z ``cgm.tir_percent``, což je TIR za cílem PACIENTA.

Tři důvody, a všechny tři jsou trvalé:

  1. **Kalibrace.** ``tir_norm = min(tir / 70.0, 1.0)``. Ta sedmdesátka je
     cíl ADA pro pásmo 3,9–10,0. Dosadit do ní TIR za užším cílem (např.
     3,8–7,8) = dělit číslo z jedné škály jmenovatelem z jiné.
  2. **Vypadalo by to jako zhoršení pacienta.** Užší cíl dá vždy nižší TIR.
     Kdyby si pacient rozmezí přenastavil, skóre by spadlo bez jakékoli změny
     zdravotního stavu — a v sestavě pro lékařku by to vypadalo jako zhoršení
     kompenzace.
  3. **Porovnatelnost v čase.** Skóre je hodnota v řadě (snapshoty, trend);
     řada musí mít neměnné měřítko.

🪤 PROČ TENHLE TEST VZNIKL: do 18. 9. 2026 předával ``build_report_data``
do skóre ``tir=cgm.tir_percent``. Dokud měl každý pacient výchozí cíl
3,9–10,0, byla obě čísla nerozeznatelná — a přesně proto si toho nikdo
nevšiml. Jakmile se meze pacienta promítly do celého reportu (18. 9. 2026),
začalo by to skóre tiše posouvat.

⚠️ Cena rozhodnutí, kterou test taky drží: skóre NEODPOVÍDÁ headline TIR
v reportu, a sestava to proto musí říct výslovně — na to je
``tests/test_report_labels.py``.

Testy NEVYŽADUJÍ PostgreSQL:
    cd backend && python -m pytest tests/test_wellness_tir_scale_2026_09_18.py -q --noconftest
"""
import inspect
import re

import pytest

from routers import export_report as er


# ── override: vypnout PostgreSQL setup z conftest.py pro tento modul ─────────
@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — testy v tomto modulu nepotrebuji DB."""
    yield


def _score(tir, **kw):
    """Skóre jen z CGM složek (pacient bez prstenu) — ať do výsledku mluví
    jenom TIR a „bez hypo"."""
    params = dict(period_days=10, hypo_events=[], oura_readiness=None,
                  oura_sleep_score=None, oura_hrv_trend=None,
                  cgm_readings=1000, oura_state="not_used")
    params.update(kw)
    return er._calc_gbite_wellness(tir=tir, **params)


# ═══════════════════════════════════════════════════════════════════════════
# 1. ⛔ WIRING: co se do skóre POSÍLÁ
# ═══════════════════════════════════════════════════════════════════════════
def test_report_feeds_wellness_with_international_tir():
    """Jádro buildu reportu musí do skóre poslat ``advanced["tir_std_pct"]``.

    ⚠️ Tenhle jediný test je stráž nad ZDROJEM, ne nad chováním — zavolat
    ``_build_report_data_core`` vyžaduje živou PostgreSQL session a kompletní
    profil, což je integrační test. Zato hlídá přesně to místo, kde chyba
    18. 9. 2026 seděla: jeden argument v jednom volání.
    """
    src = inspect.getsource(er._build_report_data_core)
    call = src[src.index("_calc_gbite_wellness("):]
    call = call[:call.index(")\n")]

    assert 'advanced["tir_std_pct"]' in call, (
        "Wellness Score prestal krmit MEZINARODNI TIR — viz rozhodnuti "
        "majitele 18. 9. 2026 v docstringu tohoto modulu a v docstringu "
        "_calc_gbite_wellness. ⛔ Nesjednocovat s cilem pacienta.")
    assert not re.search(r"tir\s*=\s*cgm\.tir_percent\b", call), (
        "do skore se zase posila TIR za CILEM PACIENTA (cgm.tir_percent). "
        "Pacientovi s vlastnim cilem by skore kleslo bez zmeny zdravi.")


def test_wellness_docstring_names_the_owner_decision():
    """Za rok musi byt z kodu jasne PROC to tak je, ne jen ZE to tak je."""
    doc = er._calc_gbite_wellness.__doc__ or ""
    assert "tir_std_pct" in doc
    assert "18. 9. 2026" in doc


# ═══════════════════════════════════════════════════════════════════════════
# 2. Kalibrace /70 podle ADA — jmenovatel patri k meritku 3,9–10,0
# ═══════════════════════════════════════════════════════════════════════════
@pytest.mark.parametrize("tir,expected_contrib", [
    (0.0, 0),     # 0 % v cili → 0 bodu z 30
    (35.0, 15),   # polovina ADA cile → polovina bodu
    (70.0, 30),   # ADA cil → plny pocet
    (95.0, 30),   # nad cilem → strop (cap 1.0), ⛔ ne vic nez 30
])
def test_tir_component_is_normalized_to_ada_target_70(tir, expected_contrib):
    """``tir_norm = min(tir / 70.0, 1.0)`` — jmenovatel je cil ADA pro pasmo
    3,9–10,0. Kdyby nekdo zmenil skalu vstupu, tahle tabulka prestane sedet."""
    comp = _score(tir)["components"]["tir"]
    assert comp["weight"] == 30
    assert comp["contribution"] == expected_contrib


def test_narrower_target_would_lower_the_score_which_is_why_we_dont_use_it():
    """📌 Cislo, ktere rozhodnuti majitele zduvodnuje.

    Uzsi cil da nad stejnymi daty VZDY nizsi TIR. Kdyby skore krmil TIR za
    cilem pacienta, klesne — bez jakekoli zmeny zdravotniho stavu. Test to
    ukazuje na cislech, at je ta cena videt, ne jen tvrzena.
    """
    intl = _score(78.0)["score"]      # TIR za 3,9–10,0
    narrow = _score(52.0)["score"]    # tataz data za cilem 3,8–7,8
    assert narrow < intl - 10, (
        "zmena meritka by skore posunula o vic nez 10 bodu — presne proto "
        "smi do skore vstupovat jen mezinarodni TIR")


# ═══════════════════════════════════════════════════════════════════════════
# 3. ⛔ NEROZBÍT opravu ze 17. 9. 2026: `0` je výsledek, `None` je neznalost
# ═══════════════════════════════════════════════════════════════════════════
def test_zero_tir_is_a_result_not_a_missing_value():
    """TIR 0 % ⇒ 0 bodu a hodnota 0 v rozpisu. ⛔ Ne 0.5 („nevime")."""
    comp = _score(0.0)["components"]["tir"]
    assert comp["contribution"] == 0
    assert comp["value"] == 0.0, "nula se v sestave vypsala jako „nevime\""
    assert comp["status"] == "included"


def test_missing_tir_is_not_the_same_as_zero():
    """Chybejici TIR (`None`) ⇒ 0.5 = 15 z 30 bodu a `value: None`.

    ⛔ Tohle NENI totez co TIR 0 % — a presne to se 17. 9. 2026 opravovalo
    (falsy `if tir` propadl jak None, tak nule).
    """
    comp = _score(None)["components"]["tir"]
    assert comp["contribution"] == 15
    assert comp["value"] is None
    assert comp["contribution"] != _score(0.0)["components"]["tir"]["contribution"]


def test_no_cgm_readings_still_disables_the_score_entirely():
    """Uplna absence CGM ⇒ `score: 0, unavailable: True` (guard z 28. 8. 2026).
    Sablona pak box vubec nevykresli. ⛔ Zadna zelena nad prazdnem."""
    res = _score(None, cgm_readings=0)
    assert res["score"] == 0
    assert res["unavailable"] is True
