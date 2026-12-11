"""⚖️🔴 ÚČEL BEZ TEXTU SE ⛔ NENABÍZÍ — a ⛔ nejde na něj udělit souhlas.

🔴 **Nález 17. 9. 2026** (`test_e_every_purpose_has_a_text`, backlog #107):
účel ``report_sharing`` přibyl 14. 9. ve vlně AUD-07/2 (vydání odkazu na
report ven), ⛔ ale v ``backend/consent_texts.json`` pro něj ⛔ **není ani
řádka**.

═══════════════════════════════════════════════════════════════════════════
⭐⭐ PRAVIDLO, KTERÉ TENHLE SOUBOR HLÍDÁ
═══════════════════════════════════════════════════════════════════════════

> *Souhlas se **ZÁSTUPNÝM** textem je právně **HORŠÍ** než žádný souhlas.*

Žádný souhlas = díra, o které se ví, a nikdo se na ni neodvolává.
Souhlas se zástupným textem = **záznam v databázi, který tvrdí, že člověk
něco odsouhlasil**. U zdravotních dat (zvláštní kategorie podle GDPR) je to
doklad, který před etickou komisí ⛔ neobstojí — ⛔ a nejde vzít zpět.

⇒ Proto je mechanika postavená tak, aby byla **INERTNÍ, dokud text
neexistuje**: ⛔ nic se nenabídne, ⛔ nic se neuloží, ⛔ nic se nebumpne.

═══════════════════════════════════════════════════════════════════════════
🪤 CO KONKRÉTNĚ SE DĚLO DO 18. 9. 2026 — a proč to nikdo neviděl
═══════════════════════════════════════════════════════════════════════════

``ConsentService.grant()`` ověřuje ``version``/``text_hash`` ⛔ **jen když
pro účel existuje aktivní řádek v ``consent_versions``**. Pro účel bez textu
ho ``seed_consent_versions.py`` nikdy nezaložil (přeskočí ho s varováním
do konzole) ⇒ ``_active_version()`` vrátí ``None`` ⇒ ⛔ **ověření se
přeskočilo úplně** a ``grant()`` klidně uložil ``status='granted'``.

⇒ 🔴 **Odpověď na otázku „může uživatel udělit souhlas, který nikdy
neviděl?" zněla ANO.** Stačilo poslat ``POST /api/v1/consents`` s
``{"purpose": "report_sharing"}``. ⛔ Žádná chyba, ⛔ žádný log, ⛔ žádná
stopa v dohledu — jen řádek v DB, který tvrdí souhlas s neexistujícím textem.

⭐ Od 18. 9. to končí **409 ``consent_text_missing``**.

═══════════════════════════════════════════════════════════════════════════
⛔ CO TENHLE SOUBOR ⛔ NEDĚLÁ
═══════════════════════════════════════════════════════════════════════════

⛔ **Neposuzuje, jestli je text právně správný.** To ⛔ neumí stroj.
⛔ **Nevymýšlí znění.** Ani zástupné, ani přibližné — to je věc právničky
a majitele. Hlídá jen, že prázdno ⛔ neprojde jako souhlas.

📎 ``docs/BACKLOG.md`` #107 · ``docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md``
"""
from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path

import pytest

from models.consent_purpose import CONSENT_PURPOSES, ConsentPurpose
from services import consent_katalog as katalog

_BACKEND = Path(__file__).resolve().parents[1]
_JSON = _BACKEND / "consent_texts.json"

#: 🕓 Účel z nálezu — ⚠️ **od 18. 9. 2026 už ⛔ NENÍ v `ConsentPurpose`**.
#: ⭐ Řetězec tu zůstává schválně: používá se v testech, které zkoušejí, co
#: se stane s účelem, který systém ⛔ nezná (a to je přesně on).
#: ⛔ Nemazat — a ⛔ nepoužívat jako „nějaký účel bez textu", na to je
#: `UCEL_PRO_ZKOUSKU` níž.
UCEL_Z_NALEZU = "report_sharing"

#: ⭐ Účel, na kterém se zkouší větev „**existující** účel ⛔ bez textu".
#:
#: 🪤🪤 PROČ TO ⛔ NESMÍ BÝT `UCEL_Z_NALEZU`: přesně tahle past už tenhle
#: soubor jednou chytila (viz `test_katalog_se_zastupnym_textem_...`).
#: Účel, který ⛔ není v `ConsentPurpose`, se do cyklu `prehled()`
#: ⛔ nikdy nedostane ⇒ testy nad ním by měřily **mrtvou větev** a byly by
#: zeleně nepravdivé. ⇒ Musí to být **skutečný** člen výčtu, kterému se
#: text v testu jen podstrčí (monkeypatch), ⛔ ne kterému chybí doopravdy.
#:
#: ⚠️ `model_training` v produkci text ⭐ MÁ — ⛔ tenhle soubor mu ho nikde
#: nebere; jen v izolovaném falešném katalogu předstírá, že ho nemá.
UCEL_PRO_ZKOUSKU = "model_training"

#: ⭐ Poslední verze textů **vydaná před nálezem**. Zámek proti bumpu níž
#: se o ni opírá. ⛔ Zvýšit smí ⛔ jen člověk, a ⛔ jen když má text KAŽDÝ účel.
VERZE_PRED_NALEZEM = 4


def _data() -> dict:
    return json.loads(_JSON.read_text(encoding="utf-8"))


# ═══════════════════════════════════════════════════════════════════════════
# A — ⭐ MĚŘIDLO MĚŘÍ (⛔ jinak je všechno níž jen tapeta)
# ═══════════════════════════════════════════════════════════════════════════

def test_kazdy_dnesni_text_projde_pozitivni_detekci():
    """🪤 ⭐⭐ NEJDŮLEŽITĚJŠÍ TEST V SOUBORU — a je to test **měřidla**.

    Detektor, který by prohlásil za „bez textu" úplně všechno, by byl
    dokonale bezpečný a ⛔ dokonale k ničemu: zablokoval by i souhlasy,
    které dávno fungují.

    ⇒ Tady se ověřuje **opačný směr**: všech pět (šest) účelů, které text
    ⭐ **mají**, jím ⭐ musí projít. Kdyby prahy nebo seznam zástupných
    znění někdo utáhl moc, spadne to **tady**, ⛔ ne v provozu.
    """
    ma = katalog.ucely_s_textem("cs")
    # ⭐ 18. 9. 2026: dřív se tu odečítal `UCEL_Z_NALEZU`, protože v JSON
    # ⛔ nebyl. Účel je pryč z výčtu ⇒ ⭐ výjimka ⛔ už není potřeba a KAŽDÝ
    # zápis v katalogu musí detektorem projít. ⛔ Výjimku sem nevracet.
    ocekavane = set(_data()["locales"]["cs"])
    chybi = sorted(ocekavane - ma)
    assert not chybi, (
        f"⛔ Tyhle účely MAJÍ v katalogu text, ⛔ ale detektor je zamítl: {chybi}.\n"
        "⭐ To ⛔ není nález — to je **rozbité měřidlo**. Zkontroluj "
        "`MIN_DELKA_TELA` a `ZASTUPNA_ZNENI` v `services/consent_katalog.py`."
    )


def test_prah_neodmita_zadny_dnesni_text():
    """⭐ Dolní mez délky ⛔ nesmí být blízko nejkratšímu skutečnému textu.

    ⚠️ Kdyby byla těsně pod ním, stačila by drobná stylistická úprava od
    právničky a souhlas by se přestal nabízet — ⛔ tiše a v provozu.
    """
    delky = [
        len(e["body"].strip())
        for u, e in _data()["locales"]["cs"].items()
        if isinstance(e, dict) and isinstance(e.get("body"), str)
    ]
    assert delky, "⛔ V katalogu nejsou žádná těla textů — testy níž netvrdí nic."
    assert katalog.MIN_DELKA_TELA < min(delky), (
        f"⛔ `MIN_DELKA_TELA={katalog.MIN_DELKA_TELA}` je nad nejkratším "
        f"skutečným textem ({min(delky)} znaků). ⭐ Práh má chytat odbytí, "
        "⛔ ne skutečné texty."
    )


# ═══════════════════════════════════════════════════════════════════════════
# B — ⭐ POZITIVNÍ DETEKCE: zelené je JEN to, co má prokazatelně text
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize(
    "polozka,ocekavany_duvod",
    [
        (None, katalog.CHYBI_UPLNE),
        ({}, katalog.CHYBI_NADPIS),
        ({"title": "   ", "body": "x" * 500}, katalog.CHYBI_NADPIS),
        ({"title": "Nadpis", "body": ""}, katalog.TELO_PRAZDNE),
        ({"title": "Nadpis", "body": "Krátká věta."}, katalog.TELO_PRILIS_KRATKE),
        ({"title": "Nadpis", "body": "TBD " + "x" * 500}, katalog.ZASTUPNY_TEXT),
        ({"title": "Nadpis", "body": "TODO: " + "x" * 500}, katalog.ZASTUPNY_TEXT),
        ({"title": "Nadpis", "body": "lorem ipsum " + "x" * 500}, katalog.ZASTUPNY_TEXT),
        ({"title": "Nadpis", "body": "doplní právnička, " + "x" * 500}, katalog.ZASTUPNY_TEXT),
        ({"title": "TBD", "body": "x" * 500}, katalog.ZASTUPNY_TEXT),
    ],
)
def test_co_neni_text_se_nepocita_jako_text(polozka, ocekavany_duvod, monkeypatch):
    """🪤 Všechny podoby „skoro textu", které se v repech objevují.

    ⭐⭐ Ta nejhorší z nich je ``TBD``: **vypadá hotově**, projde seedem,
    dostane ``text_hash`` a uživatel na to kývne. ⇒ Proto se zástupná znění
    zamítají ⛔ bez ohledu na délku.
    """
    falesny = {"locales": {"cs": ({"ucel": polozka} if polozka is not None else {})}}
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: falesny)
    stav = katalog.stav_textu("ucel", "cs")
    assert stav.ma_text is False
    assert stav.duvod == ocekavany_duvod


def test_rozbity_katalog_je_nevime_a_nevime_neni_zelena(monkeypatch):
    """❔ *Nevíme* ⇒ ⛔ **nenabízet**. ⭐ To je jádro pozitivní detekce.

    🪤 Naivní implementace by na nečitelný soubor odpověděla „no tak tam ten
    účel není" (= `chybi_uplne`) nebo ještě hůř prázdným katalogem, který se
    tváří jako v pořádku. ⇒ Rozbitý soubor má **vlastní důvod**, aby se
    nehledal špatný člověk: ⛔ tohle není právní nedodělek, ⛔ je to porucha.
    """
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: None)
    stav = katalog.stav_textu("care_analytics", "cs")
    assert stav.ma_text is False
    assert stav.duvod == katalog.KATALOG_NECITELNY


def test_novy_ucel_propadne_do_prehledu_sam():
    """⭐ Prochází se kanonický výčet `ConsentPurpose`, ⛔ ne klíče v JSON.

    ⇒ Nový účel se v přehledu objeví **sám** a bez textu je rovnou červený.
    ⛔ Nikdo si na něj nemusí vzpomenout — přesně to selhalo 14. 9.
    """
    prehled = katalog.prehled("cs")
    assert set(prehled) == set(CONSENT_PURPOSES)


# ═══════════════════════════════════════════════════════════════════════════
# C — ✅ NÁLEZ #107 UZAVŘEN 18. 9. 2026 — ⛔ ale JINAK, než se čekalo
# ═══════════════════════════════════════════════════════════════════════════
#
# ⚠️⚠️ ČEKALO SE: právnička napíše text `report_sharing` ⇒ katalog se doplní.
# ⭐ STALO SE: majitel rozhodl, že sdílení ⛔ **není souhlas** — je to
# **potvrzení úkonu**, které se dává POKAŽDÉ znovu při vytvoření odkazu
# (`docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md`, otázka 5).
# ⇒ Účel byl z `ConsentPurpose` **odebrán** a text se ⛔ psát nebude.
#
# ⭐⭐ ROZDÍL, NA KTERÉM ZÁLEŽÍ: souhlas je **stav**, který trvá a jde
# odvolat. Potvrzení je **úkon** — platí pro tu jednu zprávu a „ruší se"
# zneplatněním toho odkazu. ⇒ Pro potvrzení ⛔ není co seedovat a ⛔ není
# co verzovat; proto ⛔ nemá v katalogu souhlasů co dělat.
#
# ⛔ TENHLE BLOK SE ⛔ NESMAZAL. Testy níž hlídají, že se nález uzavřel
# **doopravdy**, ⛔ ne tím, že se přestalo měřit.

def test_nalez_107_je_uzavren_katalog_je_uplny():
    """✅ ⭐ Test **uzavření** — a zároveň pojistka proti tichému návratu.

    ⚠️ Kdyby sem kdokoli přidal účel ⛔ bez textu, spadne to **tady** a
    ⛔ ne až v provozu. ⭐ To je celý smysl: nález se nezavřel škrtnutím
    položky v backlogu, ⛔ ale tím, že měřidlo hlásí ✅.
    """
    bez = katalog.ucely_bez_textu("cs")
    assert not bez, (
        f"🔴 Účel ⛔ bez textu je zpátky: {[c['purpose'] for c in bez]}.\n"
        "⭐⭐ Souhlas se zástupným textem je právně HORŠÍ než žádný souhlas — "
        "vyrobí v DB doklad „uživatel souhlasil“, který ⛔ nejde vzít zpět.\n"
        "⇒ Buď text doplň (⛔ píše ho člověk), nebo účel ⛔ vůbec nezakládej."
    )


def test_ucel_z_nalezu_uz_ve_vyctu_neni():
    """⛔ `report_sharing` je pryč z `ConsentPurpose` — ⭐ a má být.

    🪤 PAST, PROTI KTERÉ TO STOJÍ: účel se dá „omylem" vrátit jedním řádkem
    (copy-paste ze staré revize, merge starší větve). ⇒ Tím by se **beze
    slova** vrátila i díra ze 17. 9.: `POST /api/v1/consents` s tímhle
    účelem uloží `granted` k textu, který uživatel ⛔ NIKDY neviděl.
    """
    assert not hasattr(ConsentPurpose, "REPORT_SHARING"), (
        "🔴 `REPORT_SHARING` se vrátil do `ConsentPurpose`.\n"
        "⇒ Pokud je to ZÁMĚR, musí s ním současně přijít text v "
        "`consent_texts.json` — ⛔ jinak je to díra ze 17. 9. 2026 zpátky."
    )
    assert UCEL_Z_NALEZU not in CONSENT_PURPOSES


def test_cesta_ven_zustala_za_branou_i_bez_souhlasu():
    """⭐⭐ NEJDŮLEŽITĚJŠÍ TEST BLOKU C: ⛔ odebráním účelu se ⛔ NIC neuvolnilo.

    ⚠️ Tady je ta past, kvůli které tenhle test existuje: „účel zmizel" se
    dá provést dvěma způsoby, které v gitu vypadají skoro stejně —
    ⭐ **vyměnit bránu**, nebo ⛔ **bránu zahodit**. Ten druhý by prošel
    všemi ostatními testy v souboru a ⛔ nechal `POST /export/generate`
    úplně bez ptaní.

    ⇒ `_potvrzeni_sdileni` je nová brána. Podrobné pojistky na její
    chování (tři stavy, 422, ❔ NULL) jsou v
    `tests/test_sdileni_ven_je_za_potvrzenim_2026_09_18.py`.
    """
    export = (_BACKEND / "routers" / "export_report.py").read_text(encoding="utf-8")
    assert "_potvrzeni_sdileni" in export, (
        "🔴🔴 Vydání veřejného odkazu na report ⛔ NENÍ ZA NIČÍM. Je to jediné "
        "místo v GlucoBite, kde vzniká cesta k datům VEN (odkaz bez "
        "přihlášení). ⛔ Souhlas se odebral, ⛔ ale nic ho nenahradilo."
    )


# ═══════════════════════════════════════════════════════════════════════════
# D — 🔴 ZÁMEK: grant účelu bez textu ⛔ NEPROJDE
# ═══════════════════════════════════════════════════════════════════════════

class _DbKteraSeNesmiDotknout:
    """⛔ Jakýkoli dotyk databáze = zámek se neaktivoval včas.

    ⭐ Chráněná vlastnost ⛔ není jen „vyhodí to výjimku", ⛔ ale **kde**:
    zámek musí být PŘED vším, co sahá na DB. 🪤 Kdyby stál až za
    `_active_version()`, fungoval by — ⛔ ale při výpadku DB by se změnil
    v 500 místo srozumitelného 409.
    """

    def __getattr__(self, jmeno):  # pragma: no cover — má se nikdy nezavolat
        raise AssertionError(
            f"🔴 `grant()` sáhl na databázi (`db.{jmeno}`) DŘÍV, než odmítl "
            "účel bez textu. ⭐ Zámek patří na začátek."
        )


def test_grant_ucelu_bez_textu_je_odmitnut_jeste_pred_databazi(monkeypatch):
    """🔴🔴 JÁDRO NÁLEZU: souhlas bez textu se ⛔ NEULOŽÍ.

    🪤 Do 18. 9. tudy prošel, protože ověření `text_hash` se dělá ⛔ jen
    když existuje aktivní `consent_versions` — a ta pro účel bez textu
    ⛔ neexistuje. ⇒ Kontrola se **přeskočila** a `granted` se zapsalo.

    ⚠️⚠️ **18. 9. odpoledne — a tady jsem se spletl, tak ať je to zapsané.**
    Když `report_sharing` zmizel z `ConsentPurpose`, napsal jsem si, že test
    tím „zesílí", protože bude zkoušet ⛔ neznámý účel. ⭐ **Neplatí.**
    `grant()` má ⛔ ještě PŘED zámkem textu kontrolu `is_valid_purpose()`,
    která na neznámý účel vyhodí `ValueError`. ⇒ Zámek textu by se
    ⛔ vůbec nezavolal a test by měřil **úplně jinou** pojistku — přitom by
    svítil zeleně. 🪤 Přesně ta past, kterou tenhle soubor jinde popisuje.

    ⇒ Zkouší se **skutečný** účel z výčtu, kterému se text jen podstrčí
    (monkeypatch). ⭐ Tím je větev živá: účel ⭐ existuje, projde
    `is_valid_purpose`, a musí ho ⛔ zastavit ⭐ až zámek textu.
    """
    from services.consent_service import ConsentService, SouhlasBezTextu

    # ⭐ Katalog, ve kterém zkušební účel ⛔ NENÍ (ostatní ať tam klidně jsou).
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: {"locales": {"cs": {}}})
    service = ConsentService(_DbKteraSeNesmiDotknout())
    with pytest.raises(SouhlasBezTextu) as exc:
        asyncio.run(service.grant(user_id=1, purpose=UCEL_PRO_ZKOUSKU, locale="cs"))
    assert exc.value.purpose == UCEL_PRO_ZKOUSKU
    assert exc.value.duvod == katalog.CHYBI_UPLNE


def test_neznamy_ucel_skonci_uz_na_validaci_ucelu():
    """⭐ Druhá brána, ⭐ **jiná** než zámek textu — ⛔ a nesmí se splést.

    ⚠️ Rozdíl je praktický: `ValueError` je *„takový účel neexistuje"*
    (chyba volajícího), `SouhlasBezTextu` je *„účel existuje, ⛔ ale nikdo mu
    nenapsal znění"* (⛔ chybějící dokument). ⇒ Router z nich dělá **různé**
    odpovědi a uživatel různé hlášky. ⛔ Slít je do jedné by znamenalo
    poslat člověka hledat právníka kvůli překlepu v názvu účelu.

    ⭐ A zároveň to dokládá, že `report_sharing` je ⛔ opravdu pryč.
    """
    from services.consent_service import ConsentService

    service = ConsentService(_DbKteraSeNesmiDotknout())
    with pytest.raises(ValueError, match="neznámý účel"):
        asyncio.run(service.grant(user_id=1, purpose=UCEL_Z_NALEZU, locale="cs"))


def test_zamek_neblokuje_ucel_ktery_text_ma():
    """🪤 ⭐ POJISTKA POD ZÁMKEM: kdyby odmítal **všechno**, testy výš by

    procházely a zároveň by byl rozbitý celý souhlasový tok.
    ⇒ Účel, který text **má**, musí zámkem projít — ⛔ a spadnout až na
    databázi (`_DbKteraSeNesmiDotknout`). ⭐ Právě ten pád je důkaz,
    že se zámek neaktivoval.
    """
    from services.consent_service import ConsentService, SouhlasBezTextu

    service = ConsentService(_DbKteraSeNesmiDotknout())
    with pytest.raises((AssertionError, AttributeError, TypeError)) as exc:
        asyncio.run(service.grant(user_id=1, purpose="care_analytics", locale="cs"))
    assert not isinstance(exc.value, SouhlasBezTextu)


def test_odvolani_zamek_nema_protoze_cestu_ven_nezamykame():
    """⭐⭐ *Cestu VEN nikdy nezamykej.*

    ⚠️ Kdyby v DB z minulosti ležel `granted` řádek pro účel bez textu
    (⛔ a ležet může — do 18. 9. to šlo uložit), ⛔ **musí jít odvolat**.
    ⇒ `revoke()` se na text ⛔ neptá a ⛔ ptát nesmí.
    """
    from services.consent_service import ConsentService

    zdroj_revoke = inspect.getsource(ConsentService.revoke)
    assert "stav_textu" not in zdroj_revoke and "SouhlasBezTextu" not in zdroj_revoke, (
        "🔴 `revoke()` se ptá na text souhlasu. ⛔ Tím by se zamkla cesta VEN: "
        "kdo má v DB starý `granted` pro účel bez textu, ⛔ nemohl by ho odvolat."
    )
    zdroj_grant = inspect.getsource(ConsentService.grant)
    assert "stav_textu" in zdroj_grant, (
        "⛔ Zámek zmizel z `grant()` — testy výš by pak měřily nad ničím."
    )


# ═══════════════════════════════════════════════════════════════════════════
# E — ⭐ ENDPOINT `/consents/texts` ⛔ nevydává, co nemá text — a říká to
# ═══════════════════════════════════════════════════════════════════════════

def _texts(locale: str = "cs") -> dict:
    from routers.consents import get_consent_texts

    return asyncio.run(get_consent_texts(locale=locale))


def test_endpoint_nevydava_ucel_bez_textu():
    """⛔ Účel, který systém nezná, se ⛔ nesmí objevit mezi nabízenými."""
    data = _texts()
    assert UCEL_Z_NALEZU not in data["purposes"]


def test_endpoint_rekne_nahlas_ze_je_katalog_uplny():
    """❔➜✅ **Hlasitý stav** místo mlčení — a dnes je ten stav ✅.

    🪤 Do 18. 9. endpoint chybějící klíč prostě nevydal a tvářil se v pořádku
    (`available: true`). ⇒ Klient ⛔ neměl jak poznat rozdíl mezi „účel
    neexistuje" a „účel existuje, ⛔ ale nikdo mu nenapsal text".

    ⭐ Po uzavření nálezu #107 (viz blok C) je katalog **úplný** ⇒ `uplny`
    je `True`. ⚠️ ⛔ To ⛔ není důvod sem přestat sahat: kdyby `uplny`
    spadlo na `False`, znamená to, že někdo přidal účel ⛔ bez textu —
    a ⭐ endpoint to má říct **nahlas**, ⛔ ne ho tiše vynechat.

    ⚠️ ⛔ `uplny` ⭐ NIKDY ⛔ nesmí být `None`, dokud je katalog čitelný —
    `None` je ❔ *nevíme* (rozbitý soubor) a zachází se s ním jako s poruchou.
    """
    data = _texts()
    assert data["uplny"] is True, (
        f"🔴 Katalog ⛔ není úplný: {data.get('ucely_bez_textu')}.\n"
        "⇒ Někdo přidal účel bez textu, nebo se text rozbil. ⛔ Neignorovat."
    )
    assert not data["ucely_bez_textu"]
    # ⭐ A zároveň ⛔ nesmí zmizet to, co funguje.
    assert data["available"] is True
    assert "care_analytics" in data["purposes"]


def test_endpoint_vydava_presne_zelenou_mnozinu():
    """⭐ `purposes` == účely s prokazatelným textem. ⛔ Ani o jeden víc."""
    data = _texts()
    assert set(data["purposes"]) == set(katalog.ucely_s_textem("cs"))


def test_endpoint_nevyda_ani_zastupny_text(monkeypatch):
    """🪤🪤 ⭐⭐ TENHLE TEST VZNIKL Z **MUTACE**, ⛔ ne z nápadu.

    Při ověřování jsem filtr `if not ma_text(...)` z endpointu **odstranil**
    a ⛔ **nespadlo nic**. Důvod: tehdejší `report_sharing` v JSON ⛔ vůbec
    nebyl, takže se do cyklu ⛔ nikdy nedostal ⇒ filtr hlídal větev, kam se
    kód ⛔ **nikdy nedostane**.

    ⭐⭐ *Přesně ta past, která v tomhle projektu už třikrát vyrobila zelený
    test nad mrtvou větví.* ⇒ Větev se tu **oživuje**: katalog, ve kterém
    klíč ⭐ **je**, ⛔ ale je v něm „TBD".

    ⚠️⚠️ **18. 9. odpoledne — a podruhé do té samé pasti.** Účel z nálezu
    byl odebrán z `ConsentPurpose` ⇒ `prehled()` ho ⛔ přestal procházet a
    tenhle test by od té chvíle měřil **znovu mrtvou větev**. ⇒ Zkouší se
    proto na `UCEL_PRO_ZKOUSKU` — ⭐ **skutečném** členu výčtu, kterému se
    text jen podstrčí. ⛔ Sem už ⛔ nikdy nedosazovat účel, který ve výčtu
    ⛔ není: ⭐ *zelený test, který neumí spadnout, netvrdí nic.*
    """
    import routers.consents as rc
    from routers.consents import get_consent_texts

    falesny = {
        "version": 4,
        "locales": {
            "cs": {
                "care_analytics": {
                    "title": "Skutečný nadpis",
                    "body": "Skutečné a dostatečně dlouhé tělo souhlasu. " * 6,
                },
                UCEL_PRO_ZKOUSKU: {
                    "title": "Nadpis, který vypadá hotově",
                    # 🪤 Vypadá hotově — ⛔ a právě proto je to nejhorší varianta.
                    "body": "TBD — doplní právnička. " * 20,
                },
            }
        },
    }
    # ⚠️ 🪤 DVĚ MÍSTA, ⛔ ne jedno. `routers/consents.py` si `nacti_katalog`
    # importuje **do svého jmenného prostoru** (`from … import nacti_katalog`),
    # takže záplata jen na modulu katalogu by endpoint ⛔ **minula** — a test
    # by tiše četl skutečný soubor. ⭐ Přesně na tohle jsem naletěl při mutaci.
    monkeypatch.setattr(katalog, "nacti_katalog", lambda: falesny)
    monkeypatch.setattr(rc, "nacti_katalog", lambda: falesny)
    data = asyncio.run(get_consent_texts(locale="cs"))

    assert UCEL_PRO_ZKOUSKU not in data["purposes"], (
        "🔴 Endpoint vydal ZÁSTUPNÝ text jako plnohodnotné znění souhlasu. "
        "⭐⭐ Souhlas se zástupným textem je právně HORŠÍ než žádný souhlas."
    )
    assert data["uplny"] is False
    assert UCEL_PRO_ZKOUSKU in {c["purpose"] for c in data["ucely_bez_textu"]}
    assert "care_analytics" in data["purposes"], (
        "⛔ A zároveň ⛔ nesmí spadnout pod stůl to, co text opravdu má."
    )


# ═══════════════════════════════════════════════════════════════════════════
# F — 🔴 ZÁMEK PROTI BUMPU VERZE (#95 × #107)
# ═══════════════════════════════════════════════════════════════════════════

def test_verze_souhlasu_se_nesmi_bumpnout_dokud_ucel_nema_text():
    """🔴🔴 ⛔ NEZVYŠOVAT `version` v `consent_texts.json`, dokud tohle svítí.

    ⚠️ Plánuje se bump **4 → 5** (právní kolečko, #95). ⛔ Jenže bump verze
    znamená, že server označí dosud udělené souhlasy jako `needs_reconsent`
    a **appka se lidí zeptá znovu**.

    ⇒ Bumpnout verzi ve chvíli, kdy jeden z nabízených účelů ⛔ nemá text,
    znamená rozjet **re-consent vlnu nad neúplným balíkem souhlasů**:
    člověk znovu odklikne pět textů a o šestém účelu se ⛔ nedozví nic.
    ⭐ Auditní stopa pak říká „souhlasil s verzí 5", ⛔ aniž by verze 5 byla
    úplná. ⛔ To se ⛔ nedá vzít zpět.

    ⭐ **Až budou mít text všechny účely, tenhle test zezelená sám** a zámek
    povolí — ⛔ nemusí se nikde mazat.
    """
    chybi = katalog.ucely_bez_textu("cs")
    verze = int(_data()["version"])
    if not chybi:
        return  # ⭐ zámek povolen — katalog je úplný, bump je na majiteli
    assert verze <= VERZE_PRED_NALEZEM, (
        f"🔴 `consent_texts.json` je na verzi {verze}, ⛔ ale tyhle účely "
        f"nemají text: {[c['purpose'] for c in chybi]}.\n"
        "⇒ Bump by rozjel re-consent vlnu nad **neúplným** balíkem souhlasů.\n"
        "⭐ Nejdřív doplň znění (⛔ text píše právnička, ⛔ ne kód), teprve "
        "pak zvyšuj verzi. 📎 docs/BACKLOG.md #107 + #95"
    )


def test_seed_skript_ucel_bez_textu_preskoci_a_rekne_to():
    """⭐ Seed ⛔ nesmí založit `consent_versions` řádek bez textu.

    🪤 Kdyby ho založil, vznikla by **aktivní verze s `text_hash = null`** —
    a `_active_version()` by ji vrátila. ⇒ `grant()` by začal ověřovat
    proti prázdnu a `needs_reconsent` by se rozsvítilo nad ❔ ničím.
    ⭐ Skript to dnes dělá správně (`if not entry: continue`); tenhle test
    hlídá, ⛔ aby to někdo „nezjednodušil".
    """
    zdroj = (_BACKEND / "scripts" / "seed_consent_versions.py").read_text(
        encoding="utf-8"
    )
    assert "if not entry:" in zdroj and "continue" in zdroj, (
        "⛔ Ze `seed_consent_versions.py` zmizelo přeskočení účelu bez textu. "
        "⭐ Bez něj by vznikl aktivní `consent_versions` řádek s prázdným "
        "`text_hash` — a souhlas by se začal ověřovat proti ničemu."
    )


# ═══════════════════════════════════════════════════════════════════════════
# G — ⭐ MOBIL: nenabízí účel bez textu (⛔ a nabízí všechny ostatní)
# ═══════════════════════════════════════════════════════════════════════════

def _consents_page() -> str:
    page = (
        _BACKEND.parent / "mobile" / "lib" / "presentation" / "pages"
        / "consents" / "consents_page.dart"
    )
    if not page.exists():  # backend se testuje i bez mobilního stromu
        pytest.skip("mobilní strom není v tomto checkoutu")
    return page.read_text(encoding="utf-8")


def test_mobil_nenabizi_ucel_bez_textu():
    """⛔ Přepínač, ke kterému neexistuje text, ⛔ nesmí být v appce vidět.

    ⚠️ Kdyby byl, uživatel by na něj klikl a dostal 409 — ⭐ srozumitelné to
    ⛔ není a vypadá to jako porucha appky, ⛔ ne jako chybějící dokument.

    ⚠️⚠️ **PŘIZNÁNÍ:** od 18. 9. odpoledne je `ucely_bez_textu` prázdný ⇒
    cyklus ⛔ neproběhne ani jednou a tenhle test je **zeleně němý**.
    ⭐ Nechává se tu jako **past na budoucnost** (přidá-li někdo účel bez
    textu, rozsvítí se). ⛔ Co tvrdí NĚCO i dnes, je test hned pod ním —
    a proto ta dvojice ⛔ nesmí být rozdělena.
    """
    src = _consents_page()
    for polozka in katalog.ucely_bez_textu("cs"):
        assert f"key: '{polozka['purpose']}'" not in src, (
            f"🔴 Appka nabízí účel `{polozka['purpose']}`, ⛔ pro který "
            f"⛔ neexistuje text ({polozka['duvod']}). ⭐ Buď doplň znění, "
            "⛔ nebo ten přepínač z appky pryč."
        )


def test_mobil_nabizi_kazdy_ucel_ktery_text_ma():
    """🪤 Druhá strana téhož — ⭐ ⛔ jinak by šlo test výš „splnit" tím,

    že se z appky vyhází úplně všechno.
    ⚠️ ⛔ Přepínač, který v appce chybí, je ⛔ souhlas, který nejde odvolat.
    """
    src = _consents_page()
    chybi = [u for u in katalog.ucely_s_textem("cs") if f"key: '{u}'" not in src]
    assert not chybi, (
        f"⛔ Tyhle účely MAJÍ text, ⛔ ale appka je nenabízí: {sorted(chybi)}. "
        "⇒ Uživatel je ⛔ nemůže udělit ⛔ ani odvolat."
    )


# ═══════════════════════════════════════════════════════════════════════════
# H — ⭐ DOHLED: stav jde ven a ❔ „nevíme" se ⛔ nezelená
# ═══════════════════════════════════════════════════════════════════════════

def test_dohled_dostane_stav_katalogu():
    """⭐ Dohled dostane **vyplněný** stav — ⛔ ne prázdno, ⛔ ne ❔ `None`.

    ⚠️ 18. 9. odpoledne: `uplny` se překlopilo `False` ➜ `True`, protože
    nález #107 se uzavřel odebráním účelu (blok C). ⭐ Test dál měří tutéž
    vlastnost — *dohled ví, jak na tom katalog je* — ⛔ jen se změnila
    odpověď. ⛔ `None` by tu znamenalo **poruchu** a je chyba vždycky.
    """
    from services.admin_dashboard_service import _consent_texty_stav

    stav = _consent_texty_stav("cs")
    assert stav["uplny"] is True, (
        f"🔴 Dohled hlásí neúplný katalog: {stav.get('bez_textu')}. "
        "⭐ `None` = porucha modulu katalogu, `False` = účel bez textu."
    )
    assert stav["bez_textu"] == []
    assert "care_analytics" in stav["s_textem"]
    assert UCEL_Z_NALEZU not in stav["s_textem"]


def test_dohled_pri_poruse_katalogu_nezelena(monkeypatch):
    """⭐⭐ *Dohled ⛔ nesmí lhát zeleně.* ❔ Porucha ⇒ `uplny = None`."""
    import services.admin_dashboard_service as ads

    def _vybuchni(*_a, **_k):
        raise RuntimeError("katalog mimo")

    monkeypatch.setattr(katalog, "ucely_bez_textu", _vybuchni)
    stav = ads._consent_texty_stav("cs")
    assert stav["uplny"] is None, (
        "🔴 Při poruše katalogu dohled ⛔ NESMÍ tvrdit `uplny=True` ani "
        "`False` — ⭐ ❔ `None` = „nevíme“."
    )


def test_dohled_bez_stanovene_lhuty_nehlasi_po_lhute(monkeypatch):
    """⚖️ #95 — ⭐⭐ MECHANIKA JE INERTNÍ, DOKUD LHŮTU NĚKDO NESTANOVÍ.

    ⛔ `po_lhute` ⛔ NESMÍ být 0, když lhůta není stanovená. Nula je
    **tvrzení** („nikdo ji nepřekročil"), ⭐ a to se bez lhůty ⛔ říct nedá.
    ⇒ ❔ `None`.

    ⚠️⚠️ **18. 9. 2026 — TENHLE TEST SE MUSEL ZMĚNIT, a je to poučné.**
    Původně se opíral o to, že `settings.reconsent_lhuta_dnu` je ve výchozím
    stavu `None`, a hlásil: *„lhůta je stanovená ⇒ ověř, že ji stanovil
    ČLOVĚK a uprav tenhle test."* ⭐ Přesně to se stalo: majitel zvolil
    **10 dní** (otázka 2). ⇒ Test byl **kompas, ⛔ ne překážka** — udělal
    svoji práci a teď se upravuje, jak si sám řekl.

    🪤 ⛔ Co se ⛔ NESMÍ udělat: smazat ho, nebo přepsat na „lhůta je 10".
    Chráněná vlastnost ⛔ **není** hodnota nastavení — ⭐ je to chování
    dohledu **ve chvíli, kdy lhůta stanovená není**. Ta chvíle může nastat
    kdykoli (někdo ji v `.env` vyprázdní) a ⛔ tehdy se ⛔ nesmí lhát nulou.
    ⇒ Stav se proto **podstrčí**, ⛔ místo aby se na něj spoléhalo.

    ⭐ Že je dnešní default doopravdy 10, hlídá
    `tests/test_reconsent_varianta_c_neumlci_alarm_2026_09_18.py`.
    """
    from config import settings
    from services.admin_dashboard_service import _reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", None)
    # Prázdná kohorta: ⛔ ani tehdy se ⛔ nesmí tvrdit „nikdo není po lhůtě".
    stav = asyncio.run(_reconsent_stav(None, []))
    assert stav["lhuta_dnu"] is None
    assert stav["ceka"] == 0
    assert stav["po_lhute"] is None


def test_dohled_se_stanovenou_lhutou_uz_po_lhute_rici_umi(monkeypatch):
    """🪤 ⭐ POJISTKA POD TESTEM VÝŠ — ⛔ jinak by šlo „splnit" ho tím, že
    `po_lhute` bude `None` **vždycky**.

    ⭐ Se stanovenou lhůtou (dnes 10 dní) a prázdnou kohortou je správná
    odpověď **0**: ⛔ nikdo není po lhůtě, protože není nikdo. ⇒ Tady se
    `0` říct ⭐ smí — je to **výsledek**, ⛔ ne výmluva.
    """
    from config import settings
    from services.admin_dashboard_service import _reconsent_stav

    monkeypatch.setattr(settings, "reconsent_lhuta_dnu", 10)
    stav = asyncio.run(_reconsent_stav(None, []))
    assert stav["lhuta_dnu"] == 10
    assert stav["ceka"] == 0
    assert stav["po_lhute"] == 0, (
        "⛔ Se stanovenou lhůtou a prázdnou kohortou musí být `po_lhute` "
        "**0**, ⛔ ne ❔ `None`. Jinak dohled nikdy nic neřekne."
    )


def test_dohled_kdyz_neznam_ucty_nerika_nulu():
    """❔ Seznam účtů se nezjistil ⇒ ⛔ **nezelenat**.

    🪤 Naivní `if not active_ids` by `None` i `[]` spolklo stejně a vrátilo
    uklidňující nuly. ⭐ „Nevíme, kolik lidí čeká" ⛔ není „nečeká nikdo".
    """
    from services.admin_dashboard_service import _reconsent_stav

    stav = asyncio.run(_reconsent_stav(None, None))
    assert stav["ceka"] is None
    assert stav["po_lhute"] is None
