"""⭐ NOC-REP-09 (noc 3. 10. 2026): citace LX3-05 má v `ZDROJE.md` zkrácený
název („…") — registr ho přebírá přesně, aby nevypadal jako úplný.

Dnes spadne: registr měl „… time in range. Diabet Med" (tečka, bez „…").
Bez DB.
"""
from __future__ import annotations

from services.report_zdroje import ZDROJE


def test_lx3_05_zkraceny_nazev_s_vypustkou_2026_10_03():
    assert "time in range… Diabet Med" in ZDROJE["LX3-05"]


# G-2 (19. 11. 2026): test_lx3_05_sedi_se_zdroje_md_2026_10_03 -> test_noc_rep_09_soukrome_2026_11_19.py
# (čte soukromý docs/audit-medicinsky-2026-10/ZDROJE.md, veřejný export ho nenese).
