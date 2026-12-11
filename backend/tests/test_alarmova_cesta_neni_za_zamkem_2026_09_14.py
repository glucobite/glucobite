# -*- coding: utf-8 -*-
"""🔴🔴 POJISTKA: alarmová cesta glykémie ⛔ NIKDY za zámkem souhlasu.

## Proč tenhle test vznikl (AUD-07 část 2, 14. 9. 2026)

Audit navrhl doplnit ``require_consent`` na deset routerů, které kontrolu
souhlasu nemají. ⭐ Návrh je správný — ⛔ ale doslovné provedení by bylo
nebezpečné, protože dva z těch endpointů leží na cestě, po které se
vyhodnocují **hypo alarmy**.

Mobilní kód si to sám píše:

    „pro uživatele bez Libre creds (jen Dexcom) je `GET /glucose/readings/`
     JEDINÝM zdrojem nočních alarmů"
    — mobile/lib/core/services/background_cgm_service.dart

⇒ Zámek na tom endpointu = **403 místo glykémie = noc bez alarmů**, a to
u člověka, který si souhlas jen zapomněl obnovit po reinstalaci.

## ⭐⭐ Pravidlo, které tenhle test zamyká

*Bezpečnostní cestu zavírá jen VÝSLOVNÉ rozhodnutí člověka, ⛔ nikdy tichý
zámek.*

Odvolat souhlas jde — a od 14. 9. to sběr opravdu zastaví
(``services/integrations_disconnect.py``), ⭐ **ale až po výslovném
potvrzení**, že o dopadu na alarmy člověk ví.

⚠️ Táž myšlenka už v projektu existuje pro **entitlements** (dnes
``services/safety_gates.py`` po D11, dřív ``config.py``:
„bezpečnostní funkce (hypo alarm, Model C varování, základní CGM) NIKDY
nejsou za entitlement"). Pro souhlasy do 14. 9. obdoba ⛔ chyběla — a tenhle
test ji doplňuje.

## ⛔ Co tenhle test ZÁMĚRNĚ nedělá

⛔ Netvrdí, že zámky jsou špatně. Osmnáct jich 14. 9. přibylo. Hlídá
**jmenovitě ty cesty, které vedou k alarmu**.
"""
from __future__ import annotations


from pathlib import Path

import pytest

_BACKEND = Path(__file__).resolve().parents[1]


# ── Jmenovitý seznam toho, co ⛔ NESMÍ být za zámkem ────────────────────────
#
# ⭐ Formát: (soubor, jméno funkce, PROČ). Ten třetí sloupec je povinný —
# ⭐⭐ *seznam bez důvodů se za rok čte jako svévole a někdo ho „uklidí".*
_ALARMOVA_CESTA: list[tuple[str, str, str]] = [
    (
        "routers/glucose.py",
        "list_readings",
        "GET /glucose/readings/ — pro uživatele jen s Dexcomem JEDINÝ zdroj "
        "nočních alarmů (background_cgm_service.dart). 403 = ticho místo hypo.",
    ),
    (
        "routers/garmin_ciq.py",
        "get_current",
        "GET /garmin-ciq/current — hodinky si tudy berou glykémii. Prázdno se "
        "překládá na 204, NIKDY na nulu (nula = těžká hypoglykémie).",
    ),
    (
        "routers/consents.py",
        "revoke_consent",
        "Odvolání souhlasu je CESTA VEN. Zamknout ji znamená uvěznit člověka "
        "v souhlasu, který odvolat chce.",
    ),
    (
        "routers/report_html.py",
        "get_html_report",
        "GET /report/{token} — veřejný odkaz, který už může mít lékař v ruce. "
        "Zámek by zpětně rozbil něco, co člověk vědomě rozdal; ruší se "
        "jmenovitě přes POST /export/tokens/{id}/revoke.",
    ),
    (
        "routers/report_html.py",
        "get_pdf_report",
        "GET /report/{token}/pdf — tentýž odkaz, jen jiný formát. ⛔ Zamknout "
        "jen jednu ze dvou variant by znamenalo, že lékař uvidí HTML, ale "
        "PDF mu spadne na 403.",
    ),
]


# 🪤 PROČ TEXTOVĚ A ⛔ NE PŘES `ast.parse`
#
# `routers/report_html.py` používá syntaxi Pythonu **3.12** (PEP 701 —
# uvozovky uvnitř f-stringu). Produkce na 3.12 běží, ⛔ ale sandbox má 3.10
# a `ast.parse` tam spadne na `SyntaxError`.
#
# ⭐⭐ PRAVIDLO: *Náhradní prostředí umí vyrobit ČERVENOU, která nikde jinde
# není.* Pojistka, která svítí podle verze Pythonu, ⛔ neměří kód.
#
# ⇒ Čte se text. Komentáře se strhávají — ⭐ *pojistka, kterou uspokojí
# komentář, neměří kód.* A že to měřidlo opravdu měří, dokazuje
# `test_pojistka_opravdu_umi_zamek_najit` na skutečném zamčeném endpointu.


def _bez_komentaru(radek: str) -> str:
    return radek.split("#", 1)[0]


def _blok_dekoratoru(cesta: Path, funkce: str) -> str | None:
    """Vrátí text dekorátorů nad ``async def <funkce>``, ⛔ nebo None."""
    radky = cesta.read_text(encoding="utf-8").split("\n")
    for i, radek in enumerate(radky):
        holy = _bez_komentaru(radek)
        if f"def {funkce}(" not in holy:
            continue
        # Nad definicí posbírej všechno až po první prázdný řádek /
        # konec předchozího bloku. Dekorátory bývají víceřádkové.
        blok: list[str] = []
        j = i - 1
        while j >= 0:
            predchozi = _bez_komentaru(radky[j]).rstrip()
            if not predchozi.strip():
                break
            blok.append(predchozi)
            # `@router.post(` na začátku řádku = vrchol dekorátoru
            if predchozi.lstrip().startswith("@"):
                break
            j -= 1
        return "\n".join(reversed(blok))
    return None


def _ma_zamek(cesta: Path, funkce: str) -> bool:
    """Má funkce v dekorátoru ``require_consent`` (přímo, nebo přes konstantu)?"""
    blok = _blok_dekoratoru(cesta, funkce)
    if blok is None:
        raise AssertionError(f"⛔ funkce `{funkce}` v `{cesta.name}` nenalezena")
    return "require_consent" in blok or "_CONSENT_GATE" in blok


def _existuje_funkce(cesta: Path, funkce: str) -> bool:
    return _blok_dekoratoru(cesta, funkce) is not None


@pytest.mark.parametrize(
    "soubor,funkce,duvod",
    [(s, f, d) for s, f, d in _ALARMOVA_CESTA],
    ids=[f"{s.split('/')[-1]}::{f}" for s, f, _ in _ALARMOVA_CESTA],
)
def test_alarmova_cesta_nema_zamek_souhlasu(soubor: str, funkce: str, duvod: str):
    cesta = _BACKEND / soubor
    assert cesta.exists(), (
        f"⛔ `{soubor}` neexistuje. Když se soubor přejmenoval, tahle pojistka "
        f"přestala hlídat — ⭐ oprav SEZNAM, ⛔ nemaž test."
    )
    assert _existuje_funkce(cesta, funkce), (
        f"⛔ `{funkce}` v `{soubor}` není. Přejmenování = pojistka mlčí. "
        f"⭐ Oprav seznam v tomhle testu.\n🔒 Proč se to hlídá: {duvod}"
    )
    assert not _ma_zamek(cesta, funkce), (
        f"🔴🔴 `{soubor}::{funkce}` má zámek souhlasu.\n"
        f"🔒 {duvod}\n"
        f"⭐⭐ PRAVIDLO: Bezpečnostní cestu zavírá jen VÝSLOVNÉ rozhodnutí "
        f"člověka, ⛔ nikdy tichý zámek.\n"
        f"⚠️ Když to tam patří, musí se nejdřív změnit tenhle seznam — "
        f"a to je přesně ten okamžik, kdy o tom má někdo přemýšlet."
    )


def test_seznam_ma_u_kazde_polozky_duvod():
    """⭐⭐ Seznam bez důvodů se za rok čte jako svévole."""
    for soubor, funkce, duvod in _ALARMOVA_CESTA:
        assert len(duvod) > 40, (
            f"⛔ `{soubor}::{funkce}` nemá pořádný důvod. Napiš, CO se stane, "
            f"když se tam zámek dá."
        )


def test_pojistka_opravdu_umi_zamek_najit():
    """🪤 Kdyby `_ma_zamek` vracelo vždycky False, testy výš netvrdí NIC.

    ⭐ Měří se na skutečném kódu: `POST /glucose/readings/` zámek **má**
    (od D-01) a je ve stejném souboru jako `list_readings`, který ho mít
    ⛔ nesmí. ⇒ Jeden soubor, dvě různé odpovědi — právě to dokazuje,
    že měřidlo měří.
    """
    glucose = _BACKEND / "routers/glucose.py"
    assert _existuje_funkce(glucose, "create_readings_batch"), (
        "⛔ `create_readings_batch` zmizel — tahle kontrola měřidla neplatí."
    )
    assert _ma_zamek(glucose, "create_readings_batch"), (
        "⛔ `POST /glucose/readings/` má mít zámek (care_analytics, D-01). "
        "Když ho nemá, `_ma_zamek` nefunguje a testy výš procházejí naslepo."
    )
    assert not _ma_zamek(glucose, "list_readings"), (
        "🔴 A zároveň `GET` ho mít NESMÍ — viz testy výš."
    )


def test_sdileni_ven_je_za_branou_byt_uz_ne_za_souhlasem():
    """🔒 Sdílení ven má **vlastní bránu** — ⛔ nesmí se schovat pod care_analytics.

    ⭐⭐ *Souhlas se zpracováním ⛔ NENÍ souhlas se sdílením.* Text souhlasu
    `care_analytics` sliboval „nesdílíme je s třetími stranami", zatímco
    `/report/{token}` je veřejná cesta ven — a ⛔ žádný účel to nepokrýval.

    ⚖️ **18. 9. 2026 — TENHLE TEST SE ZMĚNIL, protože se změnil NÁSTROJ.**
    Do 18. 9. byla branou `require_consent(REPORT_SHARING)`. Majitel rozhodl
    (`docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md`, otázka 5), že se sdílení
    potvrzuje **pokaždé znovu** ⇒ ⛔ to není souhlas, ⭐ je to potvrzení úkonu.
    Účel byl z `ConsentPurpose` odebrán.

    ⚠️⚠️ Původní znění testu ⛔ nezmizelo — je nahoře v docstringu, aby za rok
    šlo přečíst, **co se hlídalo dřív a proč se to změnilo**. ⭐ Co se
    ⛔ NEZMĚNILO ani o písmeno: **vydání odkazu ven musí být za něčím.**
    ⇒ Tenhle test to drží dál, jen měří jinou bránu.

    🪤 A drží i to, že účel je ⛔ opravdu pryč — ⛔ ne půlkou pryč. Kdyby se
    vrátil do výčtu a ⛔ nedostal text, vrátí se i díra ze 17. 9.: souhlas,
    který uživatel ⛔ nikdy neviděl, ⭐ uložitelný do DB bez chyby a bez logu.
    """
    from models.consent_purpose import CONSENT_PURPOSE_SET, ConsentPurpose

    assert not hasattr(ConsentPurpose, "REPORT_SHARING"), (
        "🔴 `REPORT_SHARING` se vrátil do `ConsentPurpose`. To smí ⛔ JEN "
        "současně s napsaným textem v `consent_texts.json` — jinak jde znovu "
        "udělit souhlas, který uživatel NIKDY neviděl (nález 17. 9. 2026)."
    )
    assert "report_sharing" not in CONSENT_PURPOSE_SET

    cesta = _BACKEND / "routers/export_report.py"
    export = cesta.read_text(encoding="utf-8")
    assert _existuje_funkce(cesta, "generate_report"), "⛔ `generate_report` zmizel."
    assert not _ma_zamek(cesta, "generate_report"), (
        "⚠️ `generate_report` má zase `Depends(require_consent(...))`. Pokud to "
        "je vědomý návrat k souhlasu, je potřeba přepsat tenhle test A doplnit "
        "text účelu — ⛔ ne jen přidat zámek."
    )
    assert "_potvrzeni_sdileni" in export, (
        "🔴🔴 VYDÁNÍ odkazu na report ⛔ NENÍ ZA NIČÍM. Je to jediné místo, kde "
        "v GlucoBite vzniká cesta k datům VEN (veřejný odkaz bez přihlášení). "
        "⇒ Brána tam musí být vždycky — ať už souhlas, nebo potvrzení úkonu."
    )
    assert "sharing_acknowledged" in export, (
        "⛔ `_potvrzeni_sdileni` sice existuje, ale ⛔ nečte pole "
        "`sharing_acknowledged` z těla ⇒ potvrzení by nebylo z čeho odvodit."
    )
