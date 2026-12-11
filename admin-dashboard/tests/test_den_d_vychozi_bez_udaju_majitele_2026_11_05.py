"""Den D (5. 11. 2026, majitel 4. 11. „Ano, kód + test, krok na serveru až před nasazením“).

Výchozí `DEFAULT_SERVER_PROJECT_DIR` / `DEFAULT_SERVER_OPS_USER` v `app/config.py` byly hodnoty
serveru majitele (tripwire T4 / T7 ⇒ export STOP). Po opravě: neutrální výchozí (`/opt/glucobite`,
`$USER`), konkrétní server je dá v `dashboard.env` — `deploy/redeploy.sh` ty dva klíče čte
(`DASH_ENV_KEYS`) a předá kontejneru; chybí-li, jen POZOR (nasazení nezastaví).

dnes spadne (výchozí = hodnoty majitele, klíče v DASH_ENV_KEYS chybí) → po opravě projde.
"""
from __future__ import annotations

from pathlib import Path

import _otisky_majitele as om
from app import config as cfg

# G-2 (19. 11. 2026): test_redeploy_cte_klice_* a test_cteni_dashboard_env_v_bash_* -> test_den_d_vychozi_bez_udaju_majitele_soukrome_2026_11_19.py
# (čte soukromý deploy/redeploy.sh, veřejný export ho nenese).


def test_vychozi_bez_udaju_majitele_2026_11_05():
    assert cfg.DEFAULT_SERVER_PROJECT_DIR == "/opt/glucobite"
    assert cfg.DEFAULT_SERVER_OPS_USER == "$USER"
    zdroj = (Path(cfg.__file__)).read_text(encoding="utf-8")
    nalezene = om.najdi(zdroj, {om.PROJEKT_NA_SERVERU, om.PROVOZNI_UZIVATEL})
    assert not nalezene, om.popis(nalezene)


