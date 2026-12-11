"""⚖️ Katalog textů souhlasu — ⭐ POZITIVNÍ DETEKCE „má tenhle účel text?"

🔴 **Nález 17. 9. 2026** (`test_e_every_purpose_has_a_text`): účel
``report_sharing`` přibyl 14. 9. ve vlně AUD-07/2, ⛔ ale v
``backend/consent_texts.json`` pro něj ⛔ **není ani řádka**.

⭐⭐ **PRAVIDLO, KTERÉ Z TOHO PLYNE A KTERÉ TENHLE SOUBOR VYNUCUJE:**

> *Souhlas se **zástupným** textem je právně **HORŠÍ** než žádný souhlas.*

Žádný souhlas = díra, o které se ví. Souhlas se zástupným textem = **záznam
v databázi, který tvrdí, že člověk něco odsouhlasil** — a u zdravotních dat
(zvláštní kategorie podle GDPR) je to doklad, který před etickou komisí
i před advokátem ⛔ neobstojí a ⛔ nejde vzít zpět.

⇒ ⛔ **Proto tenhle modul ⛔ ŽÁDNÝ text nevymýšlí ani nedoplňuje.** Umí jen
jedinou věc: **říct pravdu o tom, jestli text existuje.**

═══════════════════════════════════════════════════════════════════════════
⭐ PROČ POZITIVNÍ DETEKCE (a ⛔ ne hledání příznaků selhání)
═══════════════════════════════════════════════════════════════════════════

📎 ``docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md``

⛔ Špatně by bylo: *„účel nemá text, když v JSON chybí klíč"*. To je hledání
**příznaku**. Nepokryje to prázdný řetězec, ``null``, rozbitý soubor, chybnou
lokalizaci ani „TBD, doplní právnička".

⭐ Správně je obráceně: **zelené je jen to, co má PROKAZATELNĚ text.**
Všechno ostatní — ⛔ včetně ❔ *„nevíme, soubor nejde přečíst"* — je
`nenabízet`. ⇒ Jediná cesta k zelené vede přes skutečný text od člověka.

═══════════════════════════════════════════════════════════════════════════
🪤 PASTI, KTERÉ TO MÁ CHYTIT — a proč každá z nich není teorie
═══════════════════════════════════════════════════════════════════════════

1. **Chybějící klíč** — dnešní `report_sharing`.
2. **Prázdný / bílý text** — někdo založí klíč „ať to nepadá".
3. **Zástupné znění** — ``"TBD"``, ``"doplní právnička"``, ``"TODO"``,
   ``lorem ipsum``. ⚠️ Tohle je ta ⛔ NEJHORŠÍ varianta: vypadá zeleně,
   projde seedem, dostane `text_hash` a uživatel na to kývne.
4. **Rozbitý JSON** — soubor nejde přečíst ⇒ ❔ *nevíme* ⇒ ⛔ nenabízet.
   ⛔ Ne „všechno je v pořádku, protože chyba se spolkla".

⚠️ **Co tenhle modul ⛔ NEDĚLÁ a dělat nemá:** ⛔ neposuzuje, jestli je text
právně správný, úplný ani pravdivý. To ⛔ **neumí stroj**. Hlídá jen, že
tam **něco skutečného je** — a tím otevírá dveře, kterými musí projít člověk.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from models.consent_purpose import CONSENT_PURPOSES
from utils.logging import get_logger

logger = get_logger(__name__)

#: ⚠️ backend/ root, ⛔ NE backend/data/ — ``/app/data`` je v containeru
#: překryté volume mountem model registry. Stejná cesta jako
#: ``routers/consents.py`` a ``scripts/seed_consent_versions.py``.
#: ⛔ Nerozcházet ty tři.
CESTA_JSON: Path = Path(__file__).resolve().parents[1] / "consent_texts.json"

#: ⭐ Dolní mez délky těla souhlasu ve znacích.
#: ⛔ **NENÍ to soud o kvalitě** — je to jen síto na „něco jsem tam napsal,
#: ať to nepadá". Nejkratší SKUTEČNÝ text v repu (`crash_reports`) má přes
#: 250 znaků; nejdelší (`analytics_diagnostics`) přes 1 800.
#: ⇒ 120 znaků ⛔ neodmítne nic z toho, co právnička napíše, ⭐ ale odmítne
#: jednovětý odbyt. Hlídá to `test_prah_neodmita_zadny_dnesni_text`.
MIN_DELKA_TELA: int = 120

#: 🪤 Zástupná znění. ⛔ Text, který obsahuje kterýkoli z těchhle úlomků,
#: se ⛔ **NEPOČÍTÁ jako text** — i kdyby byl jakkoli dlouhý.
#: ⭐ Důvod je v hlavičce: zástupný text je horší než žádný, protože
#: **vypadá hotově**. ⇒ Musí být poznat na první pohled, ⛔ ne až u soudu.
#: ⚠️ Rozšiřovat ano, ⛔ zužovat jen s důvodem.
ZASTUPNA_ZNENI: tuple[str, ...] = (
    "tbd",
    "todo",
    "to-do",
    "doplnit",
    "doplní právnička",
    "doplni pravnicka",
    "zástupný text",
    "zastupny text",
    "placeholder",
    "lorem ipsum",
    "xxx",
    "###",
    "<<",
)

#: Důvody, proč účel ⛔ nemá použitelný text. ⭐ Rozlišené schválně:
#: *„nikdo to nenapsal"* a *„někdo tam dal TBD"* jsou ⛔ různé problémy
#: pro ⛔ různé lidi.
CHYBI_UPLNE = "chybi_uplne"
CHYBI_NADPIS = "chybi_nadpis"
TELO_PRAZDNE = "telo_prazdne"
TELO_PRILIS_KRATKE = "telo_prilis_kratke"
ZASTUPNY_TEXT = "zastupny_text"
KATALOG_NECITELNY = "katalog_necitelny"


class StavTextu:
    """Verdikt o JEDNOM účelu. ⭐ Vždycky nese **důvod**, ⛔ ne jen ano/ne."""

    __slots__ = ("ucel", "locale", "ma_text", "duvod")

    def __init__(
        self, ucel: str, locale: str, ma_text: bool, duvod: str | None
    ) -> None:
        self.ucel = ucel
        self.locale = locale
        #: ⭐ True **jen** když je text prokazatelně přítomný a použitelný.
        self.ma_text = ma_text
        #: ``None`` když ``ma_text`` — jinak jedna z konstant výš.
        self.duvod = duvod

    def __repr__(self) -> str:  # pragma: no cover — jen pro logy a ladění
        return f"StavTextu({self.ucel}, ma_text={self.ma_text}, duvod={self.duvod})"


def nacti_katalog() -> dict[str, Any] | None:
    """Načte ``consent_texts.json``. ⭐ Při jakémkoli problému vrátí ``None``.

    ⛔ Prázdný dict by se dál choval jako *„katalog je v pořádku, jen prázdný"*.
    ❔ ``None`` znamená **nevíme** — a nevíme se v pozitivní detekci počítá
    jako ⛔ nenabízet.
    """
    try:
        data = json.loads(CESTA_JSON.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        logger.error(
            "consent.katalog_necitelny",
            cesta=str(CESTA_JSON),
            error=type(exc).__name__,
        )
        return None
    if not isinstance(data, dict):
        logger.error("consent.katalog_ma_spatny_tvar", cesta=str(CESTA_JSON))
        return None
    return data


def _polozka(data: dict[str, Any] | None, ucel: str, locale: str) -> Any:
    """Položka účelu pro daný jazyk, s fallbackem na ``cs``.

    ⭐ Fallback je **týž**, jaký dělá ``routers/consents.py`` — ⛔ jinak by
    tenhle modul tvrdil něco jiného, než co uživatel doopravdy uvidí.
    """
    if data is None:
        return None
    locales = data.get("locales")
    if not isinstance(locales, dict):
        return None
    slovnik = locales.get(locale)
    if not isinstance(slovnik, dict):
        slovnik = locales.get("cs")
    if not isinstance(slovnik, dict):
        return None
    return slovnik.get(ucel)


def pouzity_locale(
    locale: str | None, data: dict[str, Any] | None = ...  # type: ignore[assignment]
) -> str:
    """⚖️🔴 Jazyk, ve kterém člověk text ⭐ **SKUTEČNĚ uvidí** — ⛔ ne ten, o který požádal.

    ═══════════════════════════════════════════════════════════════════════
    ⭐⭐ *Doklad o souhlasu musí říct, CO ČLOVĚK VIDĚL, ⛔ ne co si přál vidět.*
    ═══════════════════════════════════════════════════════════════════════

    🔴 **Nález 22. 9. 2026.** ``consent_texts.json`` má dnes ⛔ jen
    ``locales.cs``. Appka umí tři jazyky ⇒ Slovák dostal **český** text
    (fallback se od 18. 9. poctivě přiznává přes ``fallback_locale``
    v ``/consents/texts``), ⛔ jenže ``grant()`` pak uložil řádek
    *„souhlas udělen v ``sk``"* nad **českým** zněním. ⇒ Doklad v databázi
    tvrdil něco, co se ⛔ **nestalo**.

    ⭐ Fallback je **týž**, jaký dělá ``_polozka`` — ⛔ jinak by tahle
    funkce tvrdila jeden jazyk a text by přišel v jiném.
    ⚠️ ❔ Nečitelný katalog ⇒ vrací ``"cs"``: ⛔ nic se totiž nevydá
    (``ma_text`` je ``False`` a grant skončí 409), takže se hodnota ⛔ nikam
    neuloží — ⭐ a kdyby přece, ⛔ ať to ⛔ není cizí jazyk.
    """
    if data is ...:
        data = nacti_katalog()
    zadany = (locale or "cs").strip() or "cs"
    if data is None:
        return "cs"
    locales = data.get("locales")
    if not isinstance(locales, dict):
        return "cs"
    if isinstance(locales.get(zadany), dict):
        return zadany
    return "cs"


def _je_zastupne(text: str) -> bool:
    """🪤 Vypadá to jako výplň místo textu?

    ⚠️ Hledá se v **malých písmenech bez diakritiky-necitlivě** jako prostý
    podřetězec. ⭐ ``xxx`` a ``###`` schválně: obojí se v repech objevuje
    jako „sem něco přijde".
    """
    nizke = text.lower()
    return any(z in nizke for z in ZASTUPNA_ZNENI)


def stav_textu(ucel: str, locale: str = "cs", data: dict[str, Any] | None = ...) -> StavTextu:  # type: ignore[assignment]
    """⭐ JEDINÉ místo, kde se rozhoduje „má tenhle účel text?".

    ⛔ Nikdo jiný ať si to nepočítá sám — přesně tak se rozejdou dvě odpovědi
    a jedna z nich začne tiše lhát.

    ``data`` se dá předat (ušetří opakované čtení souboru při procházení
    všech účelů); ⭐ ``...`` znamená „načti si to sám".
    """
    if data is ...:
        data = nacti_katalog()
    if data is None:
        # ❔ Nevíme ⇒ ⛔ nenabízet. To ⛔ NENÍ totéž co „chybí text",
        # a proto to má vlastní důvod — jinak by se porucha souboru
        # hlásila jako právní nedodělek a hledal by se špatný člověk.
        return StavTextu(ucel, locale, False, KATALOG_NECITELNY)

    polozka = _polozka(data, ucel, locale)
    if not isinstance(polozka, dict):
        return StavTextu(ucel, locale, False, CHYBI_UPLNE)

    nadpis = polozka.get("title")
    telo = polozka.get("body")
    if not isinstance(nadpis, str) or not nadpis.strip():
        return StavTextu(ucel, locale, False, CHYBI_NADPIS)
    if not isinstance(telo, str) or not telo.strip():
        return StavTextu(ucel, locale, False, TELO_PRAZDNE)
    if _je_zastupne(nadpis) or _je_zastupne(telo):
        return StavTextu(ucel, locale, False, ZASTUPNY_TEXT)
    if len(telo.strip()) < MIN_DELKA_TELA:
        return StavTextu(ucel, locale, False, TELO_PRILIS_KRATKE)

    return StavTextu(ucel, locale, True, None)


def ma_text(ucel: str, locale: str = "cs") -> bool:
    """⭐ Zkratka pro ``stav_textu(...).ma_text``. Používá ji `ConsentService`."""
    return stav_textu(ucel, locale).ma_text


def verze_ucelu(
    ucel: str, locale: str = "cs", data: dict[str, Any] | None = ...  # type: ignore[assignment]
) -> int | None:
    """⚖️ Verze znění **TOHOHLE JEDNOHO účelu**. ❔ ``None`` = nevíme.

    ⭐⭐ **ROZHODNUTÍ MAJITELE 18. 9. 2026** (otázka 4 v
    ``docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md``): verze souhlasu je
    **per účel**, ⛔ ne jedna globální.

    🔴 PROČ — a není to kosmetika:
    s jednou globální verzí by oprava překlepu v **jednom** textu zvedla
    verzi **všem šesti** ⇒ server by označil všechny udělené souhlasy za
    `needs_reconsent` a appka by se člověka zeptala **na všechno znovu**.
    ⚠️ U studijních pacientů to ⛔ nezvyšuje kvalitu souhlasu — ⭐ snižuje ji:
    lidi to začnou odklikávat naslepo. ⇒ Ptát se má ⛔ jen na to, co se
    doopravdy změnilo.

    ⭐ TVAR V ``consent_texts.json`` (⭐ zpětně kompatibilní):
    ``version`` u položky účelu přebíjí globální ``version``; kdo ji nemá,
    **zdědí globální**. ⇒ Starší podoba souboru (⛔ bez verzí u položek)
    se chová **přesně jako dosud**.

    ⚠️ ❔ ``None`` ⛔ NENÍ ``1``. Nečitelný katalog, chybějící účel nebo
    nesmyslná hodnota (řetězec, nula, záporné číslo) znamenají *nevíme* —
    a kdo neví, ⛔ nesmí seedovat ani rozhodovat o re-consentu.
    ⭐⭐ *Naměřená 0 je VÝSLEDEK; chybějící údaj je NEZNALOST.*
    """
    if data is ...:
        data = nacti_katalog()
    if data is None:
        return None

    polozka = _polozka(data, ucel, locale)
    if isinstance(polozka, dict):
        vlastni = polozka.get("version")
        # ⚠️ `bool` je podtřída `int` — ⛔ `True` ⛔ není verze 1.
        if isinstance(vlastni, int) and not isinstance(vlastni, bool) and vlastni >= 1:
            return vlastni

    globalni = data.get("version")
    if isinstance(globalni, int) and not isinstance(globalni, bool) and globalni >= 1:
        return globalni
    return None


def verze_ucelu_prehled(locale: str = "cs") -> dict[str, int | None]:
    """Verze pro **všechny** účely z ``ConsentPurpose`` — ⭐ jedním čtením.

    ⛔ Nepřeskakuje účely bez textu: ten, kdo se ptá na verzi, ⛔ nemusí
    vědět, jestli text existuje. ❔ Chybějící údaj je ``None``.
    """
    data = nacti_katalog()
    return {u: verze_ucelu(u, locale, data) for u in CONSENT_PURPOSES}


def prehled(locale: str = "cs") -> dict[str, StavTextu]:
    """Verdikt pro **všechny** účely z ``ConsentPurpose`` — v jejich pořadí.

    ⭐ Prochází se kanonický výčet, ⛔ ne klíče v JSON. ⇒ Nový účel se tu
    objeví **sám** a bez textu je rovnou ❔ červený; ⛔ nemusí si na něj
    nikdo vzpomenout.
    """
    data = nacti_katalog()
    return {u: stav_textu(u, locale, data) for u in CONSENT_PURPOSES}


def ucely_s_textem(locale: str = "cs") -> frozenset[str]:
    """⭐ ZELENÁ MNOŽINA: účely, které se ⭐ **smějí** nabídnout."""
    return frozenset(u for u, s in prehled(locale).items() if s.ma_text)


def ucely_bez_textu(locale: str = "cs") -> list[dict[str, str]]:
    """⛔ Účely, které se ⛔ **nesmějí** nabídnout — i s důvodem.

    Tvar je schválně serializovatelný (jde rovnou do ``/consents/texts``
    a do dohledu): ``[{"purpose": ..., "duvod": ...}, ...]``.
    ⛔ Žádný identifikátor osoby — jsou to jména účelů, ⛔ ne lidí.
    """
    return [
        {"purpose": u, "duvod": s.duvod or CHYBI_UPLNE}
        for u, s in prehled(locale).items()
        if not s.ma_text
    ]


def zkontroluj_a_zaloguj(locale: str = "cs") -> list[dict[str, str]]:
    """🔊 HLASITÝ STAV do logu — volá se při startu backendu.

    ⭐ FAIL-LOUD, ⛔ ne fail-stop: chybějící text souhlasu ⛔ **nesmí** shodit
    backend. Alarmy a CGM cesta jsou důležitější než souhlas — a souhlas
    se stejně nesmí nabízet, takže z toho nemůže vzniknout škoda.
    ⇒ Zaloguje se ERROR (přes structlog telemetrii i řádek, který vidí
    dohledové centrum) a jede se dál.

    ⚠️ Hodnoty v logu MUSÍ být ``str`` — ``redact_log_context`` zahazuje
    ``list``/``dict`` (``utils/log_redaction.py``). 🪤 Tohle už jednou
    sežralo celý poplach o vendorovaných assetech.
    """
    chybi = ucely_bez_textu(locale)
    if not chybi:
        logger.info(
            "consent.katalog_uplny",
            locale=locale,
            ucelu=str(len(CONSENT_PURPOSES)),
        )
        return []
    logger.error(
        "consent.ucel_bez_textu",
        locale=locale,
        ucely=", ".join(f"{c['purpose']}({c['duvod']})" for c in chybi),
        dopad=(
            "tyhle ucely se NENABIZEJI: grant je odmitnut 409 "
            "consent_text_missing, /consents/texts je nevydava"
        ),
    )
    return chybi
