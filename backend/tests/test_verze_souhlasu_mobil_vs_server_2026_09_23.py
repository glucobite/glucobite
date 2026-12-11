"""🔒 Verze souhlasu žije na DVOU místech — tenhle test hlídá, ať se nerozejdou.

## Proč tenhle test existuje

23. 9. 2026 se `backend/consent_texts.json` zvedl ze 4 na 5, protože do textu
přibyla **lhůta** (po 10 dnech bez potvrzení se u čtyř účelů zastaví sběr).
Do té doby text o lhůtě ⛔ neříkal nic, ačkoli pravidlo na serveru běželo
od 21. 9.

⭐⭐ *Text, který neodpovídá chování kódu, je horší než chybějící text —
vypadá jako doložený souhlas.*

## 🪤 A past, kterou tenhle soubor hlídá

Mobil má vlastní konstantu `kConsentVersion` (`consents_page.dart`). Tou
říká *„souhlasím s verzí N"*. Kdyby zůstala na 4, zatímco server má 5:

  • uživatel udělí souhlas ke **staré** verzi,
  • server ho okamžitě vrátí do „potřebuje potvrdit",
  • uživatel klikne znovu … a znovu … ⛔ **donekonečna**.

⭐⭐ *Tlačítko, které nikdy nic nepotvrdí, je horší než chybějící tlačítko —
člověk si myslí, že to udělal.*

⇒ Tohle **není** kosmetická kontrola. Je to jediné místo, které ty dvě
čísla vidí zároveň.

## ⭐ Proč se to hlídá ze SERVERU, a ne v mobilních testech

Mobilní testy soubor `consent_texts.json` ⛔ nevidí — je v `backend/`.
Serverová sada vidí obojí (brána kopíruje celé repo). ⭐⭐ *Kontrolu dvou
míst musí dělat ten, kdo vidí obě.*
"""

from __future__ import annotations

import json
import re
from pathlib import Path


REPO = Path(__file__).resolve().parents[2]
TEXTY = REPO / "backend" / "consent_texts.json"
MOBIL = (
    REPO
    / "mobile"
    / "lib"
    / "presentation"
    / "pages"
    / "consents"
    / "consents_page.dart"
)


# ═══════════════════════════════════════════════════════════════════════════
# 0 · MĚŘIDLO — ⭐ napřed důkaz, že se dívám na něco NEPRÁZDNÉHO
# ═══════════════════════════════════════════════════════════════════════════


def test_oba_soubory_existuji_a_nejsou_prazdne() -> None:
    """⭐⭐ *Každé tvrzení o NEPŘÍTOMNOSTI potřebuje napřed důkaz, že se
    dívalo na něco neprázdného.*

    Bez tohohle testu by se dal celý soubor „splnit" tím, že by některý
    ze souborů zmizel — a všechny kontroly níž by mlčky prošly.
    """
    assert TEXTY.exists(), f"⛔ {TEXTY} neexistuje — kontrola níž netvrdí nic."
    assert MOBIL.exists(), f"⛔ {MOBIL} neexistuje — kontrola níž netvrdí nic."
    assert TEXTY.stat().st_size > 500, "⛔ katalog textů je podezřele malý."
    assert MOBIL.stat().st_size > 500, "⛔ obrazovka souhlasů je podezřele malá."


# ═══════════════════════════════════════════════════════════════════════════
# 1 · TA HLAVNÍ VĚTA
# ═══════════════════════════════════════════════════════════════════════════


def _verze_serveru() -> int:
    data = json.loads(TEXTY.read_text(encoding="utf-8"))
    verze = data.get("version")
    assert isinstance(verze, int), (
        f"⛔ `version` v consent_texts.json není celé číslo, ale {verze!r}."
    )
    return verze


def _verze_mobilu() -> str:
    zdroj = MOBIL.read_text(encoding="utf-8")
    # Komentáře vyhazuju: v tomhle souboru se o starých verzích PÍŠE
    # (historie bumpů), takže naivní regex by našel i '4.0' v komentáři.
    # ⭐⭐ "Než označím něco za vadu, přečtu si komentář vedle." — a když
    # ho čtu strojově, musím ho napřed umět odlišit.
    bez_komentaru = "\n".join(
        r for r in zdroj.splitlines() if not r.lstrip().startswith("//")
    )
    nalez = re.search(
        r"""const\s+String\s+kConsentVersion\s*=\s*['"]([^'"]+)['"]""",
        bez_komentaru,
    )
    assert nalez, (
        "⛔ `kConsentVersion` se v consents_page.dart nenašla. Buď se "
        "přejmenovala, nebo se přestěhovala — v obou případech tenhle test "
        "přestal hlídat to, kvůli čemu vznikl."
    )
    return nalez.group(1)


def test_verze_v_mobilu_a_na_serveru_SEDI() -> None:
    """🔴🔴 TOHLE je ta věta z celého souboru.

    Mobil posílá `kConsentVersion`, server porovnává s `version`. Když se
    rozejdou, uživatel se ⛔ NIKDY nedostane z „potřebuje potvrdit".
    """
    server = _verze_serveru()
    mobil = _verze_mobilu()

    # Mobil má tvar "5.0", server 5 — porovnává se hlavní číslo.
    hlavni = mobil.split(".", 1)[0]
    assert hlavni.isdigit(), f"⛔ `kConsentVersion` = {mobil!r} nezačíná číslem."

    assert int(hlavni) == server, (
        f"🔴🔴 ROZEŠLY SE: mobil posílá verzi {mobil!r}, server má {server}.\n"
        f"⛔ Dusledek pro pacienta: udeli souhlas, server ho odmitne jako "
        f"zastaraly a vrati ho do „potrebuje potvrdit“ "
        f"— a tak porad dokola.\n"
        f"⭐ Oprava: srovnat `kConsentVersion` v\n"
        f"   mobile/lib/presentation/pages/consents/consents_page.dart\n"
        f"   s `version` v backend/consent_texts.json.\n"
        f"⚠️ A po nasazení backendu spustit "
        f"`python scripts/seed_consent_versions.py`, jinak nesedí `text_hash`."
    )


# ═══════════════════════════════════════════════════════════════════════════
# 2 · ⛔ VERZE SE ⛔ NESMÍ SNÍŽIT
# ═══════════════════════════════════════════════════════════════════════════


def test_verze_je_aspon_5_a_nikdy_neklesne() -> None:
    """⭐ Auditní stopa „granted v4 = tenhle text" musí platit navždy.

    Snížením verze by se u téhož čísla změnil text ⇒ souhlasy udělené dřív
    by najednou odkazovaly na jiné znění. ⛔ To je přepsání historie.
    """
    assert _verze_serveru() >= 5, (
        "⛔ Verze souhlasu klesla pod 5. Verze se ⛔ NIKDY nesnižuje — "
        "u téhož čísla by se změnil text a doložené souhlasy by přestaly "
        "odkazovat na to, co člověk opravdu četl."
    )


# ═══════════════════════════════════════════════════════════════════════════
# 3 · 🪤 POJISTKA POD TESTY VÝŠ
# ═══════════════════════════════════════════════════════════════════════════


def test_regex_na_verzi_opravdu_neco_meri() -> None:
    """🪤 Kdyby regex výš přestal sedět, testy by spadly na assertu uvnitř
    pomocníka — ⭐ ale jen díky tomu, že tam ten assert je. Tenhle test to
    hlídá jmenovitě: pomocník musí vrátit NEPRÁZDNÝ řetězec ve tvaru čísla.

    ⭐⭐ *Test pomocníka netestuje větev, která ho volá* — a naopak:
    kontrola výš netestuje, že měřidlo měří.
    """
    mobil = _verze_mobilu()
    assert mobil, "⛔ pomocník vrátil prázdno"
    assert re.fullmatch(r"\d+(\.\d+)*", mobil), (
        f"⛔ `kConsentVersion` = {mobil!r} nemá tvar čísla — regex nejspíš "
        f"chytil něco jiného než tu konstantu."
    )


def test_komentare_se_do_mereni_nepocitaji() -> None:
    """🪤 V `consents_page.dart` je dlouhý komentář o historii bumpů, kde
    čísla '4.0' i '3' padají v textu. Tenhle test dokládá, že pomocník čte
    **konstantu**, ⛔ ne vyprávění o ní.
    """
    zdroj = MOBIL.read_text(encoding="utf-8")
    assert "// " in zdroj, "⛔ v souboru nejsou komentáře — test netvrdí nic."
    assert "4.0" in zdroj, (
        "⛔ Historie bumpů z komentáře zmizela. Test tím ztratil smysl: "
        "právě na ní se dokládá, že se čte konstanta, ⛔ ne komentář."
    )
    # A přesto pomocník vrací aktuální (⛔ ne historickou) hodnotu:
    assert _verze_mobilu().split(".", 1)[0] == str(_verze_serveru())
