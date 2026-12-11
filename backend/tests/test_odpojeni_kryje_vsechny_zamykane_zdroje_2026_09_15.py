"""🛡️ Co je za zámkem souhlasu, to musí odvolání umět i VYPNOUT.

PROČ TENHLE TEST EXISTUJE
-------------------------
🔎 **Nález 15. 9. 2026.** Majitel se podíval na dialog v appce a zeptal se:
*„proč je v té hlášce jen Dexcom a ne i Libre nebo něco dalšího?"*

Odpověď byla nepříjemná. Účel ``third_party_integrations`` zamykal
**čtyři** routery (``dexcom``, ``libre``, ``oura``, ``garmin``), ale
``services/integrations_disconnect.py`` odpojoval **dva**. ⇒ Člověk odvolal
souhlas, appka mu slíbila *„zastaví se sběr dat z: Dexcom"* — a Garmin
s Ourou **sbíraly dál**.

⭐⭐ PRAVIDLO: *Co slíbím, že vypnu, musím umět i vyjmenovat — a co neumím
vyjmenovat, ⛔ nesmím slíbit.*

🪤 A hlavně: **nic to nehlídalo.** Zámek se přidával v jednom souboru,
odpojení v druhém, a že jich není stejně, si nikdo nevšiml. Tenhle test je
ta chybějící rovnice.

CO TENHLE TEST **NE**DĚLÁ
-------------------------
⛔ Netvrdí, že každý zamykaný router musí mít tabulku s ``is_active``.
Některé zdroje se serverově **netahají** — telefon je sám posílá
(``health_connect``) — a tam ⛔ není co vypínat. Takové případy patří do
[`BEZ_SERVEROVEHO_SBERU`] **i s důvodem**, ⭐ ⛔ ne do ticha.

⚠️ Měřidlo je TEXTOVÉ, ⛔ ne přes ``ast.parse``. Důvod je zapsaný
v ``docs/CLAUDE-KNOWLEDGE-GOTCHAS.md``: sandbox má Python 3.10, produkce
3.12, a ``routers/report_html.py`` používá PEP 701 ⇒ ``ast.parse`` tam
spadne na syntaxi, která je v produkci naprosto v pořádku.
⭐⭐ *Náhradní prostředí umí vyrobit ČERVENOU, která nikde jinde není.*
"""
from __future__ import annotations

from pathlib import Path

import pytest

ROUTERS = Path(__file__).resolve().parents[1] / "routers"
SERVICES = Path(__file__).resolve().parents[1] / "services"

#: Routery, které účel ``third_party_integrations`` zamyká, ale ⛔ NENÍ u nich
#: co na serveru vypínat — i s důvodem. ⚠️ Přidat sem něco smí jen člověk,
#: který ten důvod umí napsat.
BEZ_SERVEROVEHO_SBERU: dict[str, str] = {
    "health_connect": (
        "Data posila TELEFON sam (POST z Health Connect). Server nic netaha, "
        "takze neexistuje radek, ktery by sel deaktivovat. Zastavit to umi "
        "jen aplikace na telefonu — a ta se ridi souhlasem primo."
    ),
}

#: Klíč v ``INTEGRACE`` ⇒ jméno routeru, který tentýž zdroj zamyká.
#: ⭐ Explicitně, ⛔ ne odvozeně z názvu — ``oura`` a ``oura_token`` by se
#: automatickým párováním minuly.
ROUTER_PRO_KLIC: dict[str, str] = {
    "dexcom": "dexcom",
    "libre": "libre",
    "garmin": "garmin",
    "oura": "oura",
}


def _zamykane_routery() -> set[str]:
    """Jména routerů, které mají zámek ``THIRD_PARTY_INTEGRATIONS``."""
    nalezene: set[str] = set()
    for soubor in ROUTERS.glob("*.py"):
        text = soubor.read_text(encoding="utf-8")
        if "THIRD_PARTY_INTEGRATIONS" in text and "require_consent" in text:
            nalezene.add(soubor.stem)
    return nalezene


def _integrace():
    from services.integrations_disconnect import INTEGRACE

    return INTEGRACE


# ─────────────────────────────────────────────────────── měřidlo samo o sobě
def test_mericko_opravdu_naslo_routery():
    """⭐ Pozitivní kontrola: kdyby glob nic nenašel, všechny testy níž by
    prošly naprázdno a tvářily se zeleně. To je ta nejhorší varianta."""
    zamykane = _zamykane_routery()
    assert zamykane, "⛔ Nenasel jsem ZADNY router se zamkem — merid­lo je slepe."
    # Dexcom je za zámkem prokazatelně od 14. 9. — kdyby zmizel, něco je špatně.
    assert "dexcom" in zamykane


def test_mericko_pozna_ze_neco_chybi():
    """⭐ Negativní kontrola: rovnice musí umět i zčervenat."""
    zamykane = {"dexcom", "vymysleny_router"}
    kryte = {ROUTER_PRO_KLIC[i.klic] for i in _integrace()}
    kryte |= set(BEZ_SERVEROVEHO_SBERU)
    assert zamykane - kryte == {"vymysleny_router"}


# ───────────────────────────────────────────────────────────── vlastní rovnice
def test_kazdy_zamykany_zdroj_jde_i_odpojit():
    """🔴 TA ROVNICE. Co je za zámkem ⇒ musí jít vypnout (nebo mít důvod)."""
    zamykane = _zamykane_routery()
    kryte = {ROUTER_PRO_KLIC[i.klic] for i in _integrace()}
    chybi = zamykane - kryte - set(BEZ_SERVEROVEHO_SBERU)
    assert not chybi, (
        f"⛔ Tyhle zdroje jsou za zamkem souhlasu, ale odvolani je NEVYPNE: "
        f"{sorted(chybi)}. Bud je dopis do INTEGRACE v "
        f"services/integrations_disconnect.py, nebo do BEZ_SERVEROVEHO_SBERU "
        f"v tomhle souboru — ⛔ ale s duvodem, ⛔ ne mlcky."
    )


def test_kazda_integrace_ma_svuj_router():
    """⭐ A obráceně: odpojovat něco, co nikdo nezamyká, je taky rozejití."""
    zamykane = _zamykane_routery()
    for integrace in _integrace():
        router = ROUTER_PRO_KLIC.get(integrace.klic)
        assert router is not None, (
            f"⛔ Klic '{integrace.klic}' nema v ROUTER_PRO_KLIC zaznam."
        )
        assert router in zamykane, (
            f"⛔ Odpojujeme '{integrace.klic}', ale router '{router}' nema "
            f"zamek THIRD_PARTY_INTEGRATIONS. Jedna z tech dvou veci je spatne."
        )


def test_duvody_u_vyjimek_nejsou_prazdne():
    """⛔ Výjimka bez důvodu je ticho s razítkem."""
    for router, duvod in BEZ_SERVEROVEHO_SBERU.items():
        assert len(duvod.strip()) >= 40, (
            f"⛔ Vyjimka '{router}' nema poradny duvod."
        )


# ─────────────────────────────────────────── modely opravdu umí, co slibujeme
@pytest.mark.parametrize("klic", ["dexcom", "libre", "garmin", "oura"])
def test_model_ma_vypinac(klic: str):
    """🔴 Bez ``is_active`` je odpojení jen přání.

    ⚠️ Oura ho do 15. 9. NEMĚLA — proto migrace 0083. Tenhle test je ta
    pojistka, aby se sloupec nedal potichu odstranit.
    """
    from services.integrations_disconnect import INTEGRACE, _nacti_model

    integrace = next(i for i in INTEGRACE if i.klic == klic)
    model = _nacti_model(integrace)
    assert hasattr(model, "is_active"), (
        f"⛔ Model '{integrace.trida}' nema sloupec is_active ⇒ odvolani "
        f"souhlasu ho NEUMI zastavit."
    )
    assert hasattr(model, "user_id")


# ────────────────────────────────────────────── věta pro člověka je pravdivá
def test_popis_dopadu_nikdy_neprezdi_neznamy_zdroj():
    """🪤 Ta konkrétní chyba, kterou to opravuje.

    Mobil měl ``klic == 'dexcom' ? 'Dexcom' : 'FreeStyle Libre'`` ⇒ **Garmin
    by se uživateli ukázal jako „FreeStyle Libre"**.
    """
    from services.integrations_disconnect import popis_dopadu

    dopad = popis_dopadu({"dexcom": 0, "libre": 0, "garmin": 2, "oura": 0})
    assert dopad["zastavi_se"] == ["Garmin Connect"]
    assert "FreeStyle Libre" not in dopad["zastavi_se"]
    assert dopad["nejiste"] == []


def test_popis_dopadu_odlisi_nulu_od_neznama():
    """⭐⭐ „Nic tam není" a „nevíme" jsou dvě různé odpovědi."""
    from services.integrations_disconnect import popis_dopadu

    dopad = popis_dopadu({"dexcom": 1, "libre": 0, "garmin": -1, "oura": -1})
    assert dopad["zastavi_se"] == ["Dexcom"]
    # ⛔ Libre (nula) do varování NEPATRI — varovat pred necim, co nenastane,
    # je vycvik varovani prehlizet.
    assert "FreeStyle Libre" not in dopad["nejiste"]
    assert set(dopad["nejiste"]) == {"Garmin Connect", "Oura Ring"}


def test_popis_dopadu_nezamlci_klic_ktery_nezna():
    """⭐ Neznámý klíč ze serveru se ukáže tak, jak přišel, ⛔ nezmizí."""
    from services.integrations_disconnect import popis_dopadu

    dopad = popis_dopadu({"dexcom": 0, "novy_senzor": 3})
    assert "novy_senzor" in dopad["nejiste"]


def test_popis_dopadu_prazdny_vstup_nic_netvrdi():
    from services.integrations_disconnect import popis_dopadu

    dopad = popis_dopadu({})
    # Klíče vůbec nedorazily ⇒ ❔ NEVÍME u všech známých zdrojů.
    assert dopad["zastavi_se"] == []
    assert len(dopad["nejiste"]) == 4


# EOF buffer for OneDrive integrity.
# ..............................................
