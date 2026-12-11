"""⭐ Z-1 D7-D8 (úklid run6, 3. 11. 2026): odznak „Exploratorni“ v reportu byl
ve dvou barvách — zeleně (`_badge_expl`, `_isf_badge`) a žlutě
(`.badge-exploratory`, `_eff_badge`). Zelená v reportu znamená „v pořádku“ ⇒
všechny odznaky žlutě. Dnes spadne (zelený odznak ve zdrojáku) → po opravě projde.
"""
import inspect
import re

import routers.report_html as rh

_SRC = inspect.getsource(rh)


def test_z1_zadny_zeleny_odznak_exploratorni_2026_11_03():
    odznaky = re.findall(r'<span style="([^"]*)">&#9685; Exploratorní</span>', _SRC)
    assert len(odznaky) >= 3
    for styl in odznaky:
        assert "#2E7D32" not in styl and "#E8F5E9" not in styl, styl
        assert "#F57F17" in styl, styl
