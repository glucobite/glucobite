"""🔴🔴 VARIANTA C ⛔ NESMÍ UMLČET POPLACH — a ⛔ nesmí být zapnutá potichu.

═══════════════════════════════════════════════════════════════════════════
⚖️ CO SE ROZHODLO A CO SE PŘI STAVBĚ UKÁZALO
═══════════════════════════════════════════════════════════════════════════

Majitel 18. 9. 2026 zvolil **variantu C** — *po lhůtě (10 dní) zastavit
zpracování pro ten účel* — ⭐ **s výjimkou pro alarmy**. Důvod výjimky:
⭐⭐ *trestat se má odmítnutí, ⛔ ne mlčení.* Kdo neodpověděl (dovolená,
rozbitý telefon, přehlédnutý dialog), ⛔ nesmí kvůli tomu v noci přijít
o hypo alarm.

⚠️⚠️ Při stavbě se ukázalo, že „výjimka pro alarmy" ⛔ nestačí **napsat** —
dva účely alarm doopravdy **nesou**:
  * ``care_analytics`` zamyká ``POST /glucose/readings/`` (příjem glykémií),
  * ``third_party_integrations`` zamyká připojení a čtení CGM.
⇒ Zastavit kterýkoli z nich = ⛔ **alarm nemá z čeho vzniknout.**

⚖️ A je to i právně vratké: souhlas podmíněný ztrátou **bezpečnostní**
funkce nemusí být „svobodně udělený" (GDPR čl. 7 odst. 4) ⇒ ⚠️ neplatný.

═══════════════════════════════════════════════════════════════════════════
⭐ CO TENHLE SOUBOR HLÍDÁ
═══════════════════════════════════════════════════════════════════════════
1. Seznam zastavitelných účelů ⛔ **neobsahuje** ani jeden alarmový.
2. Je to **pozitivní výčet** — neznámý/nový účel je ⭐ automaticky
   nezastavitelný. 🪤 Obrácený zápis („všechno kromě…") by nový účel
   začal zastavovat sám.
3. Celé je to ⛔ **vypnuté**, dokud to člověk nezapne.
4. Lhůta je **10 dní** — ⛔ ne `None`, ⛔ ne výmysl.
"""
from pathlib import Path

import pytest

from models.consent_purpose import CONSENT_PURPOSE_SET
from services import reconsent_policy as politika

_BACKEND = Path(__file__).resolve().parents[1]

#: 🔴 Účely, kterými teče glykémie k alarmu. ⭐ Jmenovitě — ⛔ ne odvozeně:
#: kdyby se to počítalo z kódu, rozešel by se test s tím, co má hlídat.
_ALARMOVA_CESTA = ("care_analytics", "third_party_integrations")


@pytest.mark.parametrize("ucel", _ALARMOVA_CESTA)
def test_alarmovy_ucel_se_nikdy_nesmi_zastavit(ucel):
    """🔴🔴 NEJDŮLEŽITĚJŠÍ TEST SOUBORU.

    ⚠️ Kdyby se sem někdo pokusil „dodělat variantu C pořádně", spadne to
    tady — a v hlášce se dozví **proč**, ⛔ ne jen že to nesmí.
    """
    assert not politika.smi_se_zastavit(ucel), (
        f"🔴🔴 `{ucel}` je v seznamu ZASTAVITELNÝCH. ⇒ Po 10 dnech mlčení by "
        "uživateli ⛔ PŘESTALY CHODIT NOČNÍ HYPO ALARMY.\n"
        f"⭐ Důvod: {politika.NIKDY_NEZASTAVOVAT.get(ucel)}\n"
        "⚖️ A souhlas podmíněný ztrátou bezpečnostní funkce nemusí být "
        "svobodně udělený (GDPR čl. 7 odst. 4) ⇒ ⛔ mohl by být neplatný."
    )
    assert ucel in politika.NIKDY_NEZASTAVOVAT, (
        f"⛔ `{ucel}` sice není zastavitelný, ⛔ ale ⛔ není ani jmenovitě "
        "vyloučený. ⭐ Mlčení ⛔ není pojistka — důvod musí být napsaný."
    )


def test_seznam_je_pozitivni_vycet_a_neznamy_ucel_se_nezastavi():
    """🪤 *Co není jmenovitě povolené, je zakázané.*

    ⚠️ Obrácený zápis („zastav všechno kromě alarmových") by **nový účel,
    na který si nikdo nevzpomene, začal zastavovat sám** — a kdyby ležel na
    cestě dat, umlčel by poplach.
    """
    assert politika.smi_se_zastavit("ucel_ktery_nikdy_neexistoval") is False
    assert politika.smi_se_zastavit("") is False


def test_kazdy_zastavitelny_ucel_opravdu_existuje():
    """🪤 Překlep v seznamu = pravidlo, které ⛔ nikdy nic neudělá.

    ⭐⭐ *Zelený test, který neumí spadnout, netvrdí nic* — a seznam s
    překlepem je přesně to: vypadá jako rozhodnutí, ⛔ ale je mrtvý.
    """
    nezname = sorted(set(politika.ZASTAVITELNE_PO_LHUTE) - CONSENT_PURPOSE_SET)
    assert not nezname, (
        f"⛔ Tyhle „zastavitelné“ účely ⛔ v `ConsentPurpose` neexistují: "
        f"{nezname}. ⇒ Buď překlep, ⛔ nebo účel mezitím zmizel."
    )
    nezname_2 = sorted(set(politika.NIKDY_NEZASTAVOVAT) - CONSENT_PURPOSE_SET)
    assert not nezname_2, f"⛔ Neexistující účely v seznamu zákazů: {nezname_2}"


def test_kazdy_ucel_ma_rozhodnuti_a_duvod():
    """⭐ ❔ *Nikdo o tom nerozhodl* je stav, který má být **vidět**.

    ⚠️ Nový účel se v přehledu objeví sám a rovnou jako nezastavitelný —
    ⭐ ale bez důvodu. ⇒ Tenhle test říká nahlas, o kterých se ještě
    nerozhodlo, ⛔ místo aby to mlčky prošlo.
    """
    prehled = politika.prehled()
    assert set(prehled) == CONSENT_PURPOSE_SET, (
        "⛔ Přehled ⛔ neprochází kanonický výčet ⇒ nový účel v něm chybí."
    )
    bez_rozhodnuti = sorted(
        u for u, z in prehled.items() if "nikdo o tomhle účelu nerozhodl" in str(z["duvod"])
    )
    assert not bez_rozhodnuti, (
        f"❔ O těchhle účelech ⛔ nikdo nerozhodl, jestli se smějí po lhůtě "
        f"zastavit: {bez_rozhodnuti}.\n"
        "⭐ Zapiš je do `services/reconsent_policy.py` — buď mezi "
        "ZASTAVITELNE_PO_LHUTE, ⛔ nebo mezi NIKDY_NEZASTAVOVAT, vždy "
        "s důvodem. ⛔ Mlčení je nejhorší ze tří možností."
    )


def test_lhuta_je_deset_dni_protoze_to_nekdo_rozhodl():
    """⚖️ 10 dní = rozhodnutí majitele, ⛔ ne přednastavení od kódu.

    ⚠️ Kdyby bylo `None`, dohled by ⛔ neuměl říct „po lhůtě" a varianta C
    by ⛔ neměla od čeho počítat. ⭐ Kdyby to bylo jiné číslo, změnil ho
    někdo bez zápisu.
    """
    from config import settings

    assert settings.reconsent_lhuta_dnu == 10, (
        "⚖️ Lhůta pro obnovení souhlasu už ⛔ není 10 dní. To je ROZHODNUTÍ "
        "(docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md, otázka 2) ⇒ změna patří "
        "nejdřív do toho dokumentu, ⛔ teprve pak do kódu."
    )


def test_varianta_c_je_vypnuta_dokud_ji_clovek_nezapne():
    """🔴 ⛔ Nasazení tohohle kódu samo o sobě ⛔ nesmí změnit chování.

    ⚠️ Zapnutí (`RECONSENT_ZASTAVIT_PO_LHUTE=true`) je **rozhodnutí o
    bezpečnosti**: teprve tehdy se někomu doopravdy něco zastaví. ⇒ Default
    musí být `False` a smí ho přepnout ⛔ jen člověk, vědomě.
    """
    from config import Settings

    assert Settings.model_fields["reconsent_zastavit_po_lhute"].default is False, (
        "🔴 Varianta C je zapnutá ve výchozím stavu ⇒ nasazení by uživatelům "
        "začalo zastavovat zpracování, aniž by to kdokoli zapnul."
    )


def test_politika_nesaha_na_alarmovou_cestu_ani_importem():
    """⭐ Pojistka pod pojistkou: modul je ⭐ **čistý seznam**.

    🪤 Kdyby si sám sahal na routery nebo na službu odpojování integrací,
    mohl by při importu něco vypnout — a testy výš by pořád svítily zeleně.
    """
    zdroj = (_BACKEND / "services" / "reconsent_policy.py").read_text(
        encoding="utf-8"
    )
    for zakazane in ("integrations_disconnect", "require_consent", "db.", "await "):
        assert zakazane not in zdroj.split('"""', 2)[-1], (
            f"⛔ `reconsent_policy.py` obsahuje `{zakazane}` mimo dokumentaci. "
            "⭐ Tenhle modul má být JEN seznam a dvě funkce nad ním."
        )
