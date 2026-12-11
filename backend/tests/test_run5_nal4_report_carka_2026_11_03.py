"""⭐ RUN5-NAL-4 (3. 11. 2026): české texty reportu `report.*` s ``:.1f`` /
``:.2f`` (vzorce heatmapy „{avg:.1f} mmol/L“, souvislosti „r={r:.2f}“, malé
korekce „{average:.1f} U“) psaly desetinnou TEČKU. Teď čárku jako
``korekce.*`` / ``bolus.*`` (N10). Jen zápis čísla v textu; angličtina beze změny.

Dnes spadne („6.4 mmol/L“) → po opravě projde („6,4 mmol/L“).
"""
from utils.i18n import translator


def test_nal4_vzorec_heatmapy_cesky_carkou_2026_11_03():
    t = translator("cs")("report.hm_pattern.hypo_cluster", avg=3.42, hours="02–04",
                         count=3, days=3, cnt=3, n=3, hodiny="02–04")
    assert "3,4" in t and "3.4" not in t


def test_nal4_souvislost_r_cesky_carkou_2026_11_03():
    t = translator("cs")("report.pattern.steps.text", r=-0.45, days=20)
    assert "0,45" in t and "0.45" not in t


def test_nal4_male_korekce_cesky_carkou_2026_11_03():
    t = translator("cs")("report.d8.male_korekce_text", ratio=40.0, average=1.25,
                         count=12, success="")
    assert "1,2" in t or "1,3" in t
    assert "1.2" not in t and "1.3" not in t


def test_nal4_anglicky_dal_teckou_2026_11_03():
    t = translator("en")("report.pattern.steps.text", r=-0.45, days=20)
    assert "0.45" in t
