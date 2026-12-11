"""⚖️ TEXT SOUHLASU MUSÍ ŘÍKAT TO, CO KÓD DOOPRAVDY DĚLÁ (verze 5, 23. 9. 2026).

═══════════════════════════════════════════════════════════════════════════
🔴 NÁLEZ, KVŮLI KTERÉMU TENHLE SOUBOR VZNIKL
═══════════════════════════════════════════════════════════════════════════

Od 21. 9. 2026 běží na serveru **varianta C3**
(``RECONSENT_ZASTAVIT_PO_LHUTE=true``): kdo nepotvrdí nové znění souhlasu
do ``settings.reconsent_lhuta_dnu`` dnů, tomu se u **zastavitelných** účelů
zastaví sběr nových dat.

⛔ Texty souhlasu ve verzi 4 o té lhůtě ⛔ **neřekly ani slovo.**

⭐⭐ *Text, který neodpovídá chování kódu, je HORŠÍ než chybějící text —
vypadá jako doložený souhlas.* Je to táž třída vady, kterou hlídá
``services/consent_katalog`` u zástupných textů: záznam v databázi tvrdí,
že člověk kývl na něco, co se chová jinak.

═══════════════════════════════════════════════════════════════════════════
⭐ CO TENHLE SOUBOR HLÍDÁ
═══════════════════════════════════════════════════════════════════════════
1. Verze v ``consent_texts.json`` je **5**.
2. **Každý** účel ze seznamu ``ZASTAVITELNE_PO_LHUTE`` má v textu větu
   o lhůtě — a **číslo v textu se čte z ``config.py``**, ⛔ ne natvrdo
   odsud. 🪤 *Číslo, které žije na dvou místech, se dřív nebo později
   rozejde;* tenhle test je ta pojistka.
3. ⛔ **Žádný** účel ze seznamu ``NIKDY_NEZASTAVOVAT`` tu větu nemá —
   u něj by byla **nepravdivá** (alarmová cesta se nezastavuje).
4. Text v tom odstavci ⛔ **netvrdí, že se data smažou** — nemažou se.
5. ⭐ Alarmová cesta je v textu **zmíněná jako nezávislá na tom, jestli
   člověk mlčí** — je to to nejdůležitější, co pacient potřebuje vědět.

⚠️ ⛔ Tenhle test ⛔ **neposuzuje právní správnost textu.** To ⛔ neumí
stroj. Hlídá jen **shodu textu s chováním kódu**. Otevřené otázky pro
právníka jsou v ``consent_texts.json`` → ``_meta.k_overeni_pravnikem_2026_09_23``.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from config import settings
from services import reconsent_policy as politika

_BACKEND = Path(__file__).resolve().parents[1]
#: ⚠️ backend/ root, ⛔ NE backend/data/ — stejná cesta jako
#: ``services/consent_katalog.CESTA_JSON``. ⛔ Nerozcházet.
_JSON = _BACKEND / "consent_texts.json"

#: ⭐ Očekávaná verze znění. Bump 4 → 5 = rozhodnutí majitele 23. 9. 2026.
OCEKAVANA_VERZE = 5

#: ⭐ Jazyk, ve kterém texty existují. ⚠️ ``en``/``sk`` v souboru ⛔ nejsou —
#: právní překlad se ⛔ nedělá strojově (viz otázka 7 pro právníka).
LOCALE = "cs"

#: 🪤 Jádro věty o lhůtě. ⭐ Bez čísla — číslo se dosazuje z configu níž,
#: aby test ⛔ nevěděl vlastní pravdu o lhůtě.
_VETA_TVAR = "Když potvrzení nedáte do {dnu} dnů, přestaneme k tomuhle účelu sbírat nová data."

#: ⭐ Nadpis odstavce o lhůtě — podle něj se odstavec z těla vyřízne.
_NADPIS_ODSTAVCE = "Co se stane, když nepotvrdíte nové znění:"

#: ⛔ Tvrzení o mazání, která v odstavci o lhůtě ⛔ NESMÍ být — po lhůtě
#: se ⛔ nic nemaže, jen se zastaví sběr nových dat.
#: ⚠️ ⛔ Ne prosté „smaž": text schválně říká *„nic se NESMAŽE"* a
#: u ``analytics_diagnostics`` popisuje mazání po 30 dnech, které
#: s lhůtou ⛔ nesouvisí.
_ZAKAZANA_TVRZENI_O_MAZANI = (
    "smažeme",
    "vymažeme",
    "budou smazána",
    "budou smazaná",
    "data se smažou",
    "dojde ke smazání",
    "smažou se",
)


def _katalog() -> dict:
    return json.loads(_JSON.read_text(encoding="utf-8"))


def _telo(ucel: str) -> str:
    polozka = _katalog()["locales"][LOCALE][ucel]
    return polozka["body"]


def _lhuta_dnu() -> int:
    """⏱️ Lhůta **z configu** — ⛔ ne natvrdo z testu.

    ❔ ``None`` = lhůta není stanovená ⇒ ⛔ nedá se ověřit, jestli text
    mluví pravdu. Test se v tom případě přeskočí, ⛔ nepadá: *nevím
    ⛔ není chyba textu.*
    """
    dnu = settings.reconsent_lhuta_dnu
    if dnu is None:
        pytest.skip(
            "❔ `settings.reconsent_lhuta_dnu` je None (lhůta není stanovená) ⇒ "
            "⛔ nedá se ověřit, jestli číslo v textu souhlasu odpovídá configu."
        )
    return int(dnu)


# ─────────────────────────────────────────────────────────── 1. verze ──
def test_verze_katalogu_je_5():
    """⭐ Bump 4 → 5. ⛔ Bez něj by seed u téhož čísla přepsal `text_hash`
    a auditní stopa *„granted v4 = tenhle text"* by přestala platit."""
    verze = _katalog()["version"]
    assert verze == OCEKAVANA_VERZE, (
        f"⛔ Globální verze v consent_texts.json je {verze}, čekalo se "
        f"{OCEKAVANA_VERZE}. ⚠️ Texty se 23. 9. 2026 změnily VŠEM šesti účelům "
        "(doplnění věty o lhůtě) ⇒ bump je globální. Po změně spustit "
        "`python scripts/seed_consent_versions.py`."
    )


def test_texty_existuji_pro_vsechny_ucely_z_obou_seznamu():
    """⭐ Pojistka na překlep v názvu účelu — ⛔ ať testy níž nehlídají prázdno."""
    cs = _katalog()["locales"][LOCALE]
    chybi = [
        u
        for u in (*politika.ZASTAVITELNE_PO_LHUTE, *politika.NIKDY_NEZASTAVOVAT)
        if u not in cs
    ]
    assert not chybi, f"⛔ Účely ze seznamu politiky nemají text v katalogu: {chybi}"


# ────────────────────────────────── 2. zastavitelné MLUVÍ o lhůtě ──
@pytest.mark.parametrize("ucel", sorted(politika.ZASTAVITELNE_PO_LHUTE))
def test_zastavitelny_ucel_rika_co_se_po_lhute_stane(ucel):
    """⭐⭐ JÁDRO SOUBORU: účel, který kód po lhůtě zastaví, to musí říct."""
    dnu = _lhuta_dnu()
    telo = _telo(ucel)
    veta = _VETA_TVAR.format(dnu=dnu)
    assert veta in telo, (
        f"🔴 `{ucel}` se podle `reconsent_policy.ZASTAVITELNE_PO_LHUTE` po lhůtě "
        f"ZASTAVUJE, ale text souhlasu to ⛔ neříká.\n"
        f"⭐ Očekávaná věta (číslo pochází z `settings.reconsent_lhuta_dnu`):\n"
        f"    {veta}\n"
        "⭐⭐ Text, který neodpovídá chování kódu, je horší než chybějící text."
    )
    assert _NADPIS_ODSTAVCE in telo, (
        f"⛔ `{ucel}`: chybí odstavec `{_NADPIS_ODSTAVCE}`"
    )


@pytest.mark.parametrize("ucel", sorted(politika.ZASTAVITELNE_PO_LHUTE))
def test_v_textu_neni_jine_cislo_lhuty_nez_v_configu(ucel):
    """🪤 Číslo žije na dvou místech (config × text) ⇒ **musí se hlídat**."""
    dnu = _lhuta_dnu()
    nalezena = set(re.findall(r"do (\d+) dn", _telo(ucel)))
    assert nalezena == {str(dnu)}, (
        f"🔴 `{ucel}`: text mluví o lhůtě {sorted(nalezena) or '⛔ žádné'}, "
        f"ale `settings.reconsent_lhuta_dnu` je {dnu}. ⇒ Buď se změnil config "
        "a nepřepsal text, nebo naopak. ⚠️ Po opravě textu ZVÝŠIT `version` "
        "a spustit seed."
    )


@pytest.mark.parametrize("ucel", sorted(politika.ZASTAVITELNE_PO_LHUTE))
def test_odstavec_o_lhute_netvrdi_ze_se_data_smazou(ucel):
    """⛔ Po lhůtě se ⛔ **nic nemaže** — jen se zastaví sběr nových dat.

    ⭐ A text to má říct **nahlas**: lidi se nejvíc bojí toho, co si domyslí.
    """
    telo = _telo(ucel)
    odstavec = telo.split(_NADPIS_ODSTAVCE, 1)[1].lower()
    lzi = [f for f in _ZAKAZANA_TVRZENI_O_MAZANI if f in odstavec]
    assert not lzi, (
        f"🔴 `{ucel}`: odstavec o lhůtě tvrdí mazání ({lzi}), ⛔ ale kód po "
        "lhůtě ⛔ NEMAŽE — `reconsent_stav` jen vrátí verdikt „zastaveno“ "
        "a přestane se sbírat. ⇒ Text by strašil něčím, co se nestane."
    )
    assert "nic se nesmaže" in odstavec, (
        f"⛔ `{ucel}`: v odstavci o lhůtě chybí ujištění „nic se nesmaže“. "
        "⭐ Říct, co se NESTANE, je u téhle věty důležitější než sám zákaz."
    )


# ───────────────────────── 3. nezastavitelné o lhůtě MLČÍ ──
@pytest.mark.parametrize("ucel", sorted(politika.NIKDY_NEZASTAVOVAT))
def test_nezastavitelny_ucel_vetu_o_lhute_nema(ucel):
    """🔴🔴 U alarmové cesty by ta věta byla **NEPRAVDIVÁ**.

    ``care_analytics`` a ``third_party_integrations`` se po lhůtě
    ⛔ nezastavují **jmenovitě** — protože jimi teče glykémie k alarmu.
    """
    dnu = _lhuta_dnu()
    telo = _telo(ucel)
    veta = _VETA_TVAR.format(dnu=dnu)
    assert veta not in telo, (
        f"🔴🔴 `{ucel}` je v `reconsent_policy.NIKDY_NEZASTAVOVAT`, ale text "
        "souhlasu slibuje zastavení po lhůtě. ⇒ ⛔ NEPRAVDA: kód ho nikdy "
        "nezastaví.\n"
        f"⭐ Důvod: {politika.NIKDY_NEZASTAVOVAT.get(ucel)}"
    )
    assert _NADPIS_ODSTAVCE not in telo, (
        f"🔴 `{ucel}`: odstavec `{_NADPIS_ODSTAVCE}` sem ⛔ nepatří."
    )
    assert f"do {dnu} dn" not in telo, (
        f"🔴 `{ucel}`: text zmiňuje lhůtu „do {dnu} dnů“, ⛔ ale tenhle účel "
        "se po lhůtě ⛔ nezastavuje."
    )


# ──────────────────────────────────────── 4. alarmy ──
@pytest.mark.parametrize(
    "ucel",
    sorted({*politika.ZASTAVITELNE_PO_LHUTE, *politika.NIKDY_NEZASTAVOVAT}),
)
def test_text_rika_ze_alarmy_na_mlceni_nezavisi(ucel):
    """⚠️⚠️ Alarmy glykémie se kvůli nepotvrzenému souhlasu ⛔ NIKDY nezastaví.

    ⭐ Je to to **nejdůležitější**, co pacient o téhle mechanice potřebuje
    vědět — a proto to musí být v textu **každého** dotčeného účelu,
    ⛔ ne jen v tom, kde se to zrovna hodilo.
    """
    telo = _telo(ucel).lower()
    assert "alarm" in telo, (
        f"🔴🔴 `{ucel}`: text ⛔ vůbec nezmiňuje alarmy. ⇒ Člověk se ⛔ nedozví, "
        "že upozornění na nízkou glykémii běží dál, ať na souhlas odpoví, "
        "nebo mlčí."
    )
    assert "nezastav" in telo, (
        f"🔴 `{ucel}`: text ⛔ neříká, že se alarmy kvůli nepotvrzenému "
        "souhlasu nezastaví."
    )


def test_otazky_na_pravnika_jsou_v_souboru_zapsane():
    """⭐ Kde si kód není jistý, ⛔ nehádá — **ptá se člověka, písemně.**

    ⚠️ Otázky schválně žijí v ``_meta`` (⛔ ne v těle souhlasu):
    ``consent_katalog.ZASTUPNA_ZNENI`` by slovo *„doplní právnička“*
    v těle vyhodnotilo jako zástupný text a účel by přestal jít nabídnout.
    """
    otazky = _katalog()["_meta"].get("k_overeni_pravnikem_2026_09_23")
    assert isinstance(otazky, list) and otazky, (
        "⛔ V `_meta` chybí seznam `k_overeni_pravnikem_2026_09_23`."
    )


def test_texty_zatim_existuji_jen_cesky():
    """❔ ``en``/``sk`` ⛔ nejsou — a je to **vědomé**, ⛔ ne opomenutí.

    ⭐⭐ *Právní překlad ⛔ není strojový.* Až ho dodá člověk, tenhle test
    se upraví **spolu** s doplněním jazyků — ⛔ ne dřív.
    """
    assert set(_katalog()["locales"]) == {"cs"}, (
        "⭐ Přibyl jazyk? Pak ověřit, že věta o lhůtě je i tam — a že "
        "u nezastavitelných účelů tam ⛔ NENÍ. Tenhle test upravit vědomě."
    )


# EOF buffer for OneDrive integrity.
# ..............................................
