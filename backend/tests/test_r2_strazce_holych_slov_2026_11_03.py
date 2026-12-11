"""⭐ R-2 / R-1.4 (3. 11. 2026, KONTROLA-R-1 §5 + R1-a): strážce češtiny
v anglickém reportu (`_czech_hits`) nechytal holá česká slova bez diakritiky
(„14 noci“, „4 z 20“). Dnes spadne (strážce je nevidí) → po rozšíření projde.
"""
from tests.test_report_en_p3b_2026_09_28 import _czech_hits


def _html(text: str) -> str:
    return f"<html><body><p>{text}</p></body></html>"


def test_r2_strazce_chyti_hola_ceska_slova_2026_11_03():
    assert _czech_hits(_html("Oura Ring / merged (14 noci)"))
    assert _czech_hits(_html("4 z 20 episodes"))
    assert _czech_hits(_html("one noc only"))


def test_r2_strazce_nechyta_anglictinu_2026_11_03():
    for ok in ("z-score of glucose", "sampling 50 Hz", "14 nights, 4 of 20",
               "Zone 2 training", "size", "ZIP"):
        assert _czech_hits(_html(ok)) == [], ok
