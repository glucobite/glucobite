"""B1 (medicinsky audit M-013, 2. 10. 2026): korekcni cil — prejmenovat a vysvetlit.

PROC EXISTUJE
-------------
Sloupec ``user_profiles.target_postmeal`` se v profilu jmenoval „Cil po jidle
(2-3h po)", ale kalkulacka (``bolus_calculator_service._vyber_korekce``) na nej
pocita KAZDOU korekci — po jidle, nalacno i v noci. B1 je JEN nazev, vysvetleni
a text: sloupec se NEprejmenovava, hodnota ani vypocet se NEMENI.

PRED ZMENOU PADAJI (dnes spadne → po oprave projde):
  * test_text_rucniho_vypoctu_cs_rika_korekcni_cil_2026_10_02
  * test_text_rucniho_vypoctu_en_rika_correction_target_2026_10_02
  * test_docstring_vyber_korekce_rika_korekcni_cil_2026_10_02
  * test_komentar_modelu_rika_korekcni_cil_2026_10_02

PROCHAZI PRED I PO (pribiti vypoctu — B1 nesmi pohnout ani o setinu):
  * test_nastaveny_korekcni_cil_se_pouzije_beze_zmeny_2026_10_02
  * test_bez_korekcniho_cile_stred_rozmezi_2026_10_02
  (plus cela golden sada ``tests/test_bolus_golden.py``)

    cd backend && python -m pytest tests/test_korekcni_cil_b1_2026_10_02.py -q
"""
from pathlib import Path

import pytest

from services import bolus_calculator_service as bcs
from utils.i18n import translator

# Fake DB vrstva sdilena s golden sadou (kontrakt poctu dotazu na jednom miste).
from tests.test_bolus_golden import (  # noqa: E402
    FakeDb,
    FakeResult,
    _profile_row,
    bez_vypocteneho_isf,  # noqa: F401 — autouse, vypocteny ISF mimo FakeDb
)

_BACKEND = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="session")
def setup_schema():
    """No-op override — test nepotrebuje realnou DB."""
    yield


# ── texty ────────────────────────────────────────────────────────────────────

def test_text_rucniho_vypoctu_cs_rika_korekcni_cil_2026_10_02():
    """Blok „NEDOPORUCUJI DAVKU" radi rucni vypocet — stejne slovo jako profil."""
    text = translator("cs")("bolus.history_block.v1", history=5.0, computed=50.0,
                            limit=10.0)
    assert "(glykémie − korekční cíl) ÷ ISF" in text


def test_text_rucniho_vypoctu_en_rika_correction_target_2026_10_02():
    text = translator("en")("bolus.history_block.v1", history=5.0, computed=50.0,
                            limit=10.0)
    assert "(glucose − correction target) ÷ ISF" in text


def test_docstring_vyber_korekce_rika_korekcni_cil_2026_10_02():
    doc = bcs._vyber_korekce.__doc__ or ""
    assert "Korekční cíl" in doc
    assert "target_postmeal" in doc  # historicky nazev sloupce zustava vysvetlen


def test_komentar_modelu_rika_korekcni_cil_2026_10_02():
    src = (_BACKEND / "models" / "user_profile.py").read_text(encoding="utf-8")
    assert "KOREKČNÍ CÍL" in src
    assert "Post-meal target CGM (2-3h after meal)" not in src
    # sloupec se NEprejmenovava (zadna migrace, zadne riziko pro sync)
    assert "target_postmeal: Mapped[Optional[float]]" in src


# ── vypocet beze zmeny ───────────────────────────────────────────────────────

async def test_nastaveny_korekcni_cil_se_pouzije_beze_zmeny_2026_10_02():
    """Modelovy uzivatel: korekcni cil 5,8 v rozmezi 3,8–7,8 ⇒ cil korekce presne 5,8."""
    db = FakeDb([FakeResult(fetchone=_profile_row(
        isf_manual=1.0, target_postmeal=5.8, target_low=3.8, target_high=7.8))])
    target, isf, _warning, _src, _ev = await bcs._vyber_korekce(db, 1)
    assert target == 5.8
    assert isf == 1.0
    assert db.remaining == 0


async def test_bez_korekcniho_cile_stred_rozmezi_2026_10_02():
    """Nenastaveny korekcni cil ⇒ stred rozmezi (3,9 + 10,0) / 2 = 6,95 → 7,0."""
    db = FakeDb([FakeResult(fetchone=_profile_row(
        isf_manual=2.0, target_postmeal=None, target_low=3.9, target_high=10.0))])
    target, _isf, _w, _s, _e = await bcs._vyber_korekce(db, 1)
    assert target == round((3.9 + 10.0) / 2, 1)
    assert db.remaining == 0
