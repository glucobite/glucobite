"""⚖️🔴 DOHLED MUSÍ UKÁZAT, ŽE ÚČEL SOUHLASU ⛔ NEMÁ TEXT (#107) — a ⛔ nelhat zeleně.

🔴 **Nález 17. 9. 2026.** Účel ``report_sharing`` je ve výčtu
``ConsentPurpose`` od 14. 9., ⛔ ale v ``backend/consent_texts.json`` pro něj
⛔ **není ani řádka**. ⛔ A nebylo to vidět **nikde**: ani v appce, ani
v dohledu. ⇒ Jediná stopa byl **červený test**, který nikdo nemusí pustit.

⭐⭐ *Souhlas se zástupným textem je právně **HORŠÍ** než žádný souhlas.*
⇒ Účel bez textu se ⛔ **nenabízí** (backend odmítne grant 409
``consent_text_missing``) a dohled to musí ⭐ **přiznat nahlas**.

═══════════════════════════════════════════════════════════════════════════
⭐ CO TENHLE SOUBOR HLÍDÁ — a proč to není zdvojení backendového testu
═══════════════════════════════════════════════════════════════════════════

Backend hlídá, že se to **spočítá** správně
(``backend/tests/test_souhlas_bez_textu_se_nenabizi_2026_09_18.py``).
⭐ Tenhle soubor hlídá, že se to **DOSTANE NA OBRAZOVKU** — protože přesně
tady vznikla 🪤 past, kvůli které se v tomhle projektu už třikrát psal
zelený test nad větví, kam se kód nikdy nedostal.

🔴 A jedna věc navíc, kterou backend uhlídat ⛔ nemůže: **starší backend
to pole neposílá vůbec**. ⇒ Šablona ⛔ nesmí chybějící klíč vyhodnotit jako
„všechno v pořádku" — ⭐ ani spadnout (šablony běží se `StrictUndefined`).

    cd admin-dashboard && python3 -m pytest tests/test_souhlas_bez_textu_je_videt_2026_09_18.py -q
"""
from __future__ import annotations

from tests.conftest import envelope

#: ⭐ Řetězce, na které se test dívá. ⛔ Nejsou to popisky pro krásu —
#: jsou to **jediná** místa, kde se člověk dozví, že něco chybí.
NADPIS_CHYBI = "Účel bez znění souhlasu"
NADPIS_OK = "Každý účel má znění"
NADPIS_NEVIME = "Stav znění souhlasů neznáme"
NADPIS_LHUTA_NEVIME = "Stav obnovení souhlasu neznáme"


def _accounts(**extra):
    """Karta ``/accounts-consents`` v podobě, jakou posílá dnešní backend."""
    data = {
        "accounts": {"total": 1, "active": 1, "inactive": 0, "admin": 1},
        "consents": [
            {"purpose": "care_analytics", "granted": 1, "revoked": 0, "unknown": 0},
        ],
        "consent_enforcement": "disabled",
        "anonymization": {"single_subject": True, "cohort_size": 1},
    }
    data.update(extra)
    return envelope(data=data)


# ═══════════════════════════════════════════════════════════════════════════
# A — 🔴 DNEŠNÍ STAV: chybí text ⇒ ⛔ musí to být na obrazovce
# ═══════════════════════════════════════════════════════════════════════════

def test_ucel_bez_textu_je_na_obrazovce_i_s_duvodem(admin_client, fake_api):
    """🔴 Jméno účelu **i důvod** — ⛔ ne obecné „něco je špatně".

    ⚠️ Kdo to čte, musí hned vědět, jestli text ⛔ nikdo nenapsal, nebo
    jestli tam někdo dal 🪤 „TBD". ⭐ Jsou to ⛔ různé problémy pro ⛔ různé
    lidi (právnička × ten, kdo to odbyl).
    """
    fake_api.responses["/accounts-consents"] = _accounts(
        consent_texty={
            "uplny": False,
            "s_textem": ["care_analytics", "crash_reports"],
            "bez_textu": [{"purpose": "report_sharing", "duvod": "chybi_uplne"}],
            "locale": "cs",
        }
    )
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_CHYBI in text
    assert "report_sharing" in text
    assert "chybi_uplne" in text
    assert NADPIS_OK not in text, (
        "🔴 Obrazovka ukazuje zelenou hlášku a zároveň chybějící text. "
        "⛔ Dvě protichůdná tvrzení na jedné stránce."
    )


def test_obrazovka_rekne_ze_se_ten_ucel_nenabizi(admin_client, fake_api):
    """⭐ ⛔ Nestačí říct „chybí text". Musí být jasný **důsledek**.

    ⚠️ Bez toho to čtenář přečte jako kosmetický nedodělek. ⇒ Na obrazovce
    musí stát, že se ten účel ⛔ **nenabízí** a že grant končí 409.
    """
    fake_api.responses["/accounts-consents"] = _accounts(
        consent_texty={
            "uplny": False,
            "s_textem": [],
            "bez_textu": [{"purpose": "report_sharing", "duvod": "chybi_uplne"}],
            "locale": "cs",
        }
    )
    text = admin_client.get("/accounts-consents").text
    assert "NENABÍZÍ SE" in text
    assert "consent_text_missing" in text


def test_zastupny_text_ma_vlastni_duvod_na_obrazovce(admin_client, fake_api):
    """🪤 ⭐⭐ Nejhorší varianta — ⛔ a proto musí jít poznat.

    Zástupné znění (``TBD``) **vypadá hotově**: projde seedem, dostane
    ``text_hash``, uživatel na to kývne. ⇒ V dohledu ⛔ nesmí splynout
    s „text chybí".
    """
    fake_api.responses["/accounts-consents"] = _accounts(
        consent_texty={
            "uplny": False,
            "s_textem": [],
            "bez_textu": [{"purpose": "report_sharing", "duvod": "zastupny_text"}],
            "locale": "cs",
        }
    )
    text = admin_client.get("/accounts-consents").text
    assert "zastupny_text" in text


# ═══════════════════════════════════════════════════════════════════════════
# B — 🪤 MĚŘIDLO MĚŘÍ: zelená se ukáže JEN když je opravdu zeleno
# ═══════════════════════════════════════════════════════════════════════════

def test_kdyz_maji_text_vsichni_je_zeleno(admin_client, fake_api):
    """⭐ ⛔ Jinak by šly testy výš splnit tím, že se ta hláška ukáže vždycky."""
    fake_api.responses["/accounts-consents"] = _accounts(
        consent_texty={
            "uplny": True,
            "s_textem": ["care_analytics", "report_sharing"],
            "bez_textu": [],
            "locale": "cs",
        }
    )
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_OK in text
    assert NADPIS_CHYBI not in text


def test_starsi_backend_je_nevime_a_nevime_neni_zelena(admin_client, fake_api):
    """🔴🔴 ⭐⭐ *Dohled ⛔ nesmí lhát zeleně.*

    Backend bez téhle úpravy pole ``consent_texty`` ⛔ **neposílá vůbec**.
    🪤 Naivní šablona by chybějící klíč vyhodnotila jako „nic nechybí" —
    a dohled by tvrdil, že je všechno v pořádku, nad stavem, který ⛔ nikdo
    nezměřil. ⇒ ❔ **nevíme** je vlastní stav.

    ⚠️ A zároveň to ⛔ nesmí stránku shodit: šablony běží se `StrictUndefined`.
    """
    fake_api.responses["/accounts-consents"] = _accounts()  # ⛔ bez consent_texty
    odpoved = admin_client.get("/accounts-consents")
    assert odpoved.status_code == 200, "⛔ Chybějící pole ⛔ nesmí shodit stránku."
    assert NADPIS_NEVIME in odpoved.text
    assert NADPIS_OK not in odpoved.text


def test_porucha_katalogu_taky_neni_zelena(admin_client, fake_api):
    """❔ ``uplny: null`` (backend katalog nepřečetl) ⇒ ⛔ ne zelená."""
    fake_api.responses["/accounts-consents"] = _accounts(
        consent_texty={
            "uplny": None, "s_textem": None, "bez_textu": None, "locale": "cs",
        }
    )
    text = admin_client.get("/accounts-consents").text
    assert NADPIS_NEVIME in text
    assert NADPIS_OK not in text


# ═══════════════════════════════════════════════════════════════════════════
# C — ⚖️ #95 OBNOVENÍ SOUHLASU: lhůta, dokud ji člověk nestanoví, ⛔ nezvoní
# ═══════════════════════════════════════════════════════════════════════════

def test_bez_stanovene_lhuty_se_ukaze_nestanovena_a_zadny_poplach(admin_client, fake_api):
    """⭐⭐ MECHANIKA JE **INERTNÍ**, DOKUD LHŮTU NĚKDO NESTANOVÍ.

    ⛔ ``po_lhute`` ⛔ NESMÍ být vidět jako **0** — nula je tvrzení
    („nikdo ji nepřekročil"), ⭐ a to se bez lhůty ⛔ říct nedá.
    ⚠️ To číslo je **právní rozhodnutí** (``RECONSENT_LHUTA_DNU``), ⛔ ne
    default v kódu.
    """
    fake_api.responses["/accounts-consents"] = _accounts(
        reconsent={
            "lhuta_dnu": None, "ceka": 1, "po_lhute": None, "nejdele_ceka_dnu": 12,
        }
    )
    text = admin_client.get("/accounts-consents").text
    # ⭐ Hledá se HODNOTA v řádku, ⛔ ne slovo v nápovědě — ta tam je
    # vždycky a test by pak procházel nad čímkoli.
    assert "❔ nestanovená" in text
    assert "❔ nelze určit" in text
    assert "12 dní" in text, (
        "⭐ Nevíme, kdy je pozdě ⛔ neznamená nevíme, jak dlouho to trvá — "
        "délka čekání se ukazuje i bez lhůty."
    )


def test_se_stanovenou_lhutou_uz_poplach_zvoni(admin_client, fake_api):
    """🪤 ⭐ POJISTKA POD TESTEM VÝŠ.

    ⛔ Kdyby se `po_lhute` nevykreslovalo **nikdy**, test výš by procházel
    a poplach by neexistoval. ⇒ Se stanovenou lhůtou se číslo ⭐ **musí**
    objevit — a stav musí být `critical`, ⛔ ne tichý řádek.
    """
    fake_api.responses["/accounts-consents"] = _accounts(
        reconsent={
            "lhuta_dnu": 30, "ceka": 4, "po_lhute": 2, "nejdele_ceka_dnu": 61,
        }
    )
    text = admin_client.get("/accounts-consents").text
    assert "30 dní" in text
    assert "❔ nestanovená" not in text
    assert "state-critical" in text, (
        "🔴 Lidé po lhůtě ⛔ nesmí být jen další řádek v tabulce — "
        "⭐ musí to být vidět jako poplach."
    )


def test_starsi_backend_bez_reconsent_je_nevime(admin_client, fake_api):
    """❔ Chybějící pole ⇒ ⛔ nezelenat a ⛔ neshodit stránku."""
    odpoved = admin_client.get("/accounts-consents")  # výchozí fixture bez `reconsent`
    assert odpoved.status_code == 200
    assert NADPIS_LHUTA_NEVIME in odpoved.text
