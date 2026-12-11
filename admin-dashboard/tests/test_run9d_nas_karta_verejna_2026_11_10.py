"""RUN9d (10. 11. 2026) -- DOH-06: karta „Kopie záloh na NAS“ jen u majitele.

Nález RUN9c u veřejného snímku DOH-06: karta NAS na `/system` ukazovala na
čisté instalaci ❔ nad něčím, co tam vůbec není (NAS, cron 4:20), interní cestu
serveru (`/opt/glucobite/data/`) a odkazy do interní příručky
(`docs/prirucka/30-SERVER-A-DOHLED.md`).

Řešení (čistší ze dvou): karta NAS jen s `DASHBOARD_NAS_COPY_CARD=true`
(produkce majitele, `deploy/redeploy.sh`); bez něj obecná karta „Denní záloha“
jen s hlavní zálohou. Proč ne „automaticky podle toho, jestli potvrzenka
existuje“: u majitele by zmizení potvrzenky (= porucha kopie) kartu potichu
schovalo — poplach, který zmizí, je horší než žádný (DK11).

⛔ Logika záloh, čtení potvrzenek ani poplachy se nemění — jen zobrazení.
"""
from __future__ import annotations

from tests.test_u14_dohled_konfigurace_2026_10_18 import bez_env, selfhost_client  # noqa: F401

from app.config import DashboardSettings

# G-2 (19. 11. 2026): soukromá část testu je v sousedním souboru se jménem „..._soukrome_2026_11_19.py“
# (čte soukromý deploy/redeploy.sh, veřejný export ho nenese).


def _karta(html: str, label: str) -> str:
    return html.split(f'aria-label="{label}"', 1)[1].split("</section>", 1)[0]


def test_vychozi_konfigurace_karta_nas_vypnuta(bez_env):
    bez_env.delenv("DASHBOARD_NAS_COPY_CARD", raising=False)
    assert DashboardSettings().nas_copy_card is False


def test_env_kartu_zapne(bez_env):
    bez_env.setenv("DASHBOARD_NAS_COPY_CARD", "true")
    assert DashboardSettings().nas_copy_card is True


def test_verejna_instalace_bez_nas_a_bez_internich_cest(selfhost_client):
    text = selfhost_client.get("/system").text
    assert "Kopie záloh na NAS" not in text
    assert 'aria-label="Denní záloha"' in text
    karta = _karta(text, "Denní záloha")
    assert "🗄️ Hlavní záloha" in karta  # hlavní záloha zůstává vidět
    for interni in ("/opt/glucobite/data", "docs/prirucka", "na NAS", "4:20",
                    "nas_copy_status", "/mnt/nas"):
        assert interni not in karta, interni
    # vyká
    assert "zařiďte" in karta


def test_produkce_majitele_karta_nas_zustava(admin_client):
    text = admin_client.get("/system").text
    assert "💾 Kopie záloh na NAS" in text
    assert 'aria-label="Denní záloha"' not in text
    karta = _karta(text, "Kopie záloh na NAS")
    assert "🗄️ Hlavní záloha (zdroj té kopie)" in karta


