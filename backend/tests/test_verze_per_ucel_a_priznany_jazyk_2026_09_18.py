"""⚖️ VERZE PER ÚČEL + ❔ PŘIZNANÝ JAZYK — dvě rozhodnutí z 18. 9. 2026.

═══════════════════════════════════════════════════════════════════════════
B — VERZE SOUHLASU JE PER ÚČEL (otázka 4)
═══════════════════════════════════════════════════════════════════════════
🔴 S jednou globální verzí by oprava překlepu v **jednom** textu zvedla verzi
**všem** ⇒ server označí všechny udělené souhlasy za `needs_reconsent` a
appka se člověka zeptá **na všechno znovu**. ⚠️ U studijních pacientů to
kvalitu souhlasu ⛔ nezvyšuje — ⭐ snižuje: lidi to začnou odklikávat naslepo.

⭐ ZPĚTNÁ KOMPATIBILITA JE TU TA PODSTATA: účel bez vlastní verze **dědí
globální** ⇒ dnešní `consent_texts.json` se chová ⭐ přesně jako dosud, a
dnes nasazené **APK 1.9.0+15** dál čte globální `version` z odpovědi.

═══════════════════════════════════════════════════════════════════════════
D — ❔ JAZYK SE PŘIZNÁVÁ (otázka 7)
═══════════════════════════════════════════════════════════════════════════
🔴 NÁLEZ: appka umí tři jazyky, server má jen `cs` — a **mlčky** na něj
padal. ⇒ Slovák nebo Angličan dostal **český právní text** a ⛔ nikde se to
neukázalo. ⭐⭐ *Souhlas v jazyce, kterému člověk nerozumí, ⛔ není
informovaný souhlas.*

⚠️ Server ⛔ nic neblokuje — ⭐ jen přestává mlčet. Co s tím udělá appka, je
na appce (⇒ APK 1.9.1+16). ⛔ Blokovat by znamenalo vzít souhlasy i tomu,
kdo česky umí.
"""
import asyncio

import pytest

from models.consent_purpose import CONSENT_PURPOSES
from services import consent_katalog as katalog


def _texts(locale: str = "cs") -> dict:
    from routers.consents import get_consent_texts

    return asyncio.run(get_consent_texts(locale=locale))


# ═══════════════════════════════════════════════════════════════════════════
# B1 — ⭐ MĚŘIDLO: dnešní katalog vrátí pro každý účel skutečné číslo
# ═══════════════════════════════════════════════════════════════════════════

def test_kazdy_ucel_ma_dnes_ctitelnou_verzi():
    """🪤 Kdyby `verze_ucelu` vracela `None` všude, testy níž by „procházely"
    a přitom by se ⛔ nedalo seedovat vůbec nic.
    """
    prehled = katalog.verze_ucelu_prehled("cs")
    assert set(prehled) == set(CONSENT_PURPOSES)
    chybi = sorted(u for u, v in prehled.items() if v is None)
    assert not chybi, f"❔ Verze je nečitelná u: {chybi}"
    assert all(v >= 1 for v in prehled.values())


def test_ucel_bez_vlastni_verze_dedi_globalni(monkeypatch):
    """⭐ ZPĚTNÁ KOMPATIBILITA — ⛔ tohle je ta věc, která nesmí prasknout.

    ⚠️ Dnešní `consent_texts.json` ⛔ nemá u položek žádnou verzi. Kdyby
    dědění nefungovalo, seed by přestal zakládat řádky a `needs_reconsent`
    by se počítal proti ❔ ničemu.
    """
    falesny = {
        "version": 7,
        "locales": {"cs": {"care_analytics": {"title": "T", "body": "B"}}},
    }
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: falesny)
    assert katalog.verze_ucelu("care_analytics", "cs") == 7


def test_vlastni_verze_prebije_globalni(monkeypatch):
    """⭐ Jádro rozhodnutí B: jeden účel jde zvednout **sám**."""
    falesny = {
        "version": 4,
        "locales": {
            "cs": {
                "care_analytics": {"title": "T", "body": "B", "version": 9},
                "model_training": {"title": "T", "body": "B"},
            }
        },
    }
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: falesny)
    assert katalog.verze_ucelu("care_analytics", "cs") == 9
    assert katalog.verze_ucelu("model_training", "cs") == 4, (
        "🔴 Zvednutí verze JEDNOHO účelu strhlo i ostatní ⇒ re-consent vlna "
        "nad texty, které se ⛔ vůbec nezměnily."
    )


@pytest.mark.parametrize(
    "hodnota", [0, -1, "4", 4.0, True, False, None, [], {}],
)
def test_nesmyslna_verze_je_nevime_a_nezaokrouhli_se_na_jednicku(hodnota, monkeypatch):
    """🪤 ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*

    ⚠️ ``True`` je v Pythonu podtřída ``int`` a rovná se 1 ⇒ naivní
    ``isinstance(x, int)`` by z ``"version": true`` udělal **verzi 1**.
    ⭐ Taková verze by se zaseedovala a auditní stopa by tvrdila, že člověk
    kývl na „verzi 1" textu, který je dávno jinde.
    """
    falesny = {
        "locales": {"cs": {"care_analytics": {"title": "T", "body": "B",
                                             "version": hodnota}}},
    }
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: falesny)
    # ⛔ Bez globální verze a s nesmyslnou vlastní ⇒ ❔ NEVÍME.
    assert katalog.verze_ucelu("care_analytics", "cs") is None


def test_necitelny_katalog_je_nevime_a_ne_jednicka(monkeypatch):
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: None)
    assert katalog.verze_ucelu("care_analytics", "cs") is None


def test_seed_ucel_s_necitelnou_verzi_preskoci(monkeypatch):
    """🔴 Seed ⛔ NESMÍ dosadit vymyšlené číslo.

    🪤 Kdyby při ❔ *nevíme* použil `1`, vznikl by **aktivní řádek s verzí,
    kterou nikdo nezvolil** — a `needs_reconsent` by se počítal proti němu.
    ⭐ Hlídá se text skriptu, protože spustit ho proti DB tu ⛔ nejde.
    """
    from pathlib import Path

    zdroj = (
        Path(__file__).resolve().parents[1] / "scripts" / "seed_consent_versions.py"
    ).read_text(encoding="utf-8")
    assert "verze_ucelu" in zdroj, (
        "⛔ Seed ⛔ nepoužívá `verze_ucelu` ⇒ verzování per účel je jen "
        "v endpointu a v DB by dál vznikala jedna globální verze."
    )
    assert "if version is None:" in zdroj and "continue" in zdroj, (
        "🔴 Ze seedu zmizelo přeskočení účelu s NEČITELNOU verzí."
    )


# ═══════════════════════════════════════════════════════════════════════════
# B2 — ⭐ ENDPOINT: verze per účel PŘIBYLA, globální ⛔ NEZMIZELA
# ═══════════════════════════════════════════════════════════════════════════

def test_endpoint_vraci_verzi_u_kazdeho_ucelu():
    data = _texts("cs")
    assert data["purposes"], "⛔ Endpoint nevydal žádný účel — měřidlo měří nad ničím."
    for ucel, polozka in data["purposes"].items():
        assert isinstance(polozka.get("version"), int), (
            f"⛔ `{ucel}` ⛔ nemá vlastní verzi v odpovědi ⇒ novější appka by "
            "ji ⛔ neměla odkud vzít."
        )


def test_globalni_verze_z_odpovedi_nezmizela():
    """🔴🔴 STABILITA NASAZENÉ APPKY — ⭐ tenhle test chrání telefon majitele.

    APK 1.9.0+15 čte z odpovědi **globální** ``version`` a posílá ji zpátky
    v ``POST /consents``. Kdyby zmizela, appka by poslala ``null`` a server
    by souhlas ⛔ neuložil ⇒ v telefonu by ⛔ přestaly jít měnit souhlasy.
    """
    data = _texts("cs")
    assert isinstance(data.get("version"), int), (
        "🔴 Globální `version` zmizela z /consents/texts. ⛔ To rozbije "
        "APK 1.9.0+15, které z ní žije."
    )


# ═══════════════════════════════════════════════════════════════════════════
# D — ❔ PŘIZNANÝ JAZYK
# ═══════════════════════════════════════════════════════════════════════════

def test_cestina_neni_fallback():
    data = _texts("cs")
    assert data["fallback_locale"] is False
    assert data["pozadovany_locale"] == "cs"
    assert data["locale"] == "cs"


@pytest.mark.parametrize("jazyk", ["en", "sk", "de"])
def test_chybejici_jazyk_se_prizna_a_texty_prijdou_dal(jazyk):
    """⭐ Dvě věci najednou — a ⛔ ani jedna z nich sama nestačí.

    1. ⭐ **Přizná se to**: `fallback_locale` je `True` a je vidět, oč
       klient žádal. ⛔ Do 18. 9. se vracel jen `locale: "cs"` a nikdo
       nepoznal rozdíl mezi „chtěl jsem cs" a „dostal jsem cs místo en".
    2. ⛔ **Neblokuje to**: texty přijdou. ⭐ Kdyby server mlčel nebo vracel
       prázdno, přišel by o souhlasy i ten, kdo česky umí.
    """
    data = _texts(jazyk)
    assert data["pozadovany_locale"] == jazyk
    assert data["locale"] == "cs"
    assert data["fallback_locale"] is True, (
        f"🔴 Klient požádal o `{jazyk}`, dostal český PRÁVNÍ text a server "
        "o tom ⛔ mlčí. ⭐ Souhlas v nesrozumitelném jazyce není informovaný."
    )
    assert data["purposes"], "⛔ Fallback nesmí znamenat prázdno."
    assert data["available"] is True


def test_az_pribude_jazyk_prestane_byt_fallbackem():
    """🪤 ⭐ POJISTKA POD TESTEM VÝŠ: kdyby `fallback_locale` bylo natvrdo
    `True` pro všechno kromě `cs`, test výš by procházel ⛔ i tehdy, až
    `en` doopravdy přibude.
    """
    from routers.consents import get_consent_texts
    import routers.consents as rc

    falesny = {
        "version": 4,
        "locales": {
            "cs": {"care_analytics": {"title": "T", "body": "x" * 300}},
            "en": {"care_analytics": {"title": "T", "body": "y" * 300}},
        },
    }
    # ⚠️ 🪤 DVĚ MÍSTA: `routers/consents` si `nacti_katalog` importuje do
    # svého jmenného prostoru — záplata jen na modulu katalogu by endpoint
    # minula a test by tiše četl skutečný soubor.
    puvodni_rc = rc.nacti_katalog
    puvodni_k = katalog.nacti_katalog
    try:
        rc.nacti_katalog = lambda: falesny
        katalog.nacti_katalog = lambda: falesny
        data = asyncio.run(get_consent_texts(locale="en"))
        assert data["locale"] == "en"
        assert data["fallback_locale"] is False, (
            "🔴 Jazyk v katalogu JE, a server ho přesto hlásí jako fallback."
        )
    finally:
        rc.nacti_katalog = puvodni_rc
        katalog.nacti_katalog = puvodni_k
