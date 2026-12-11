"""🔴 Brána na CELOU backendovou sadu — a její pojistky (22. 9. 2026).

⭐⭐ PROČ TENHLE SOUBOR EXISTUJE
Sada byla **červená od 19. do 21. 9. 2026** (3× rollup „zamrzlé dnes“
+ chybějící ``id`` v ``/export/generate``) a ⛔ **nikdo o tom nevěděl**,
protože se celá nikde nepouštěla:

* ``docker/run-k2-gate.sh`` pouští **10 souborů** (201 testů),
* ``scripts/deploy-backend.ps1`` sadu **nepouštěl vůbec**,
* CI ji pouští celou — ale 17. 9. se zjistilo, že je červené už dlouho
  a nikdo se tam nedívá.

⇒ Vznikla ``docker/run-full-gate.sh`` a deploy ji volá jako bránu **G5**.

⭐⭐ A TEĎ TO PODSTATNÉ: *brána, která se dá tiše oslabit, je jen zdržení.*
Tenhle soubor čte oba skripty **jako text** a tvrdí o nich čtyři věci:

1. brána pouští ``tests`` **celé** — ⛔ ne výčet souborů a ⛔ nic nevypíná;
2. ⛔ **neobchází pojistku proti odchozí poště** (21. 9. 2026 poslaly testy
   majiteli **4 skutečné e-maily** z produkčního kontejneru);
3. deploy ji **opravdu volá** a při červené se **zastaví**, a to **dřív**,
   než na serveru cokoli změní;
4. obě brány mají **společnou přípravu** — ⛔ aby se nerozešly.

🪤 POZOR NA FALEŠNOU ČERVENOU: vypínací přepínače (``--noconftest``…) jsou
ve skriptu **zmíněné v komentáři**, kde se vysvětluje, proč se ⛔ nepoužívají.
Proto se všude čte ``_bez_komentaru()`` — ⭐⭐ *detektor, který křičí na
správný kód, se za měsíc vypne, a s ním i ta pravá kontrola.*
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

# `parents[2]` = kořen repa. ⭐ Funguje i uvnitř brány: kopie v kontejneru má
# ZÁMĚRNĚ tvar mini-repa (`/tmp/k2src/backend/tests/…`) — viz
# `docker/_brana-spolecne.sh`, past „5 falešně červených testů“ ze 17. 9. 2026.
_KOREN = Path(__file__).resolve().parents[2]
_PLNA = _KOREN / "docker" / "run-full-gate.sh"
_K2 = _KOREN / "docker" / "run-k2-gate.sh"
_SPOLECNE = _KOREN / "docker" / "_brana-spolecne.sh"
# G-2 (19. 11. 2026): testy nad scripts/deploy-backend.ps1 (6) + _blok_testu -> test_brana_cela_sada_soukrome_2026_11_19.py
# (čtou soukromý scripts/deploy-backend.ps1, veřejný export je nenese).


def _text(p: Path) -> str:
    if not p.exists():
        pytest.fail(f"⛔ Chybí {p.relative_to(_KOREN)} — brána na celou sadu neexistuje.")
    return p.read_text(encoding="utf-8")


def _bez_komentaru(zdroj: str) -> str:
    """Řádky, které se OPRAVDU vykonají (⛔ bez komentářů).

    🪤 Bez tohohle by test padal na vlastní dokumentaci: ve skriptu je
    napsané, proč se `--noconftest` ⛔ nepoužívá — a ta věta ten řetězec
    obsahuje.
    """
    return "\n".join(
        r for r in zdroj.splitlines() if not r.lstrip().startswith(("#", "//"))
    )


# ═══════════════════════════════════════════════════════════════════════════
# 1 · BRÁNA POUŠTÍ CELOU SADU — ⛔ ne výběr
# ═══════════════════════════════════════════════════════════════════════════


def test_brana_na_celou_sadu_existuje() -> None:
    assert _PLNA.exists(), "⛔ docker/run-full-gate.sh neexistuje"
    assert _SPOLECNE.exists(), "⛔ docker/_brana-spolecne.sh neexistuje"


def test_plna_brana_pousti_cely_adresar_tests() -> None:
    """⭐ `pytest tests`, ⛔ ne `pytest tests/test_neco.py …`.

    ⚠️ Brána volá pytest přes pomocnou funkci `_pytest "<argumenty>"`, takže
    se čtou **argumenty všech jejích volání** — každé musí začínat celým
    adresářem `tests`.
    """
    kod = _bez_komentaru(_text(_PLNA))
    assert re.search(r"python -m pytest\s+\$\*", kod), (
        "⛔ Brána nespouští `python -m pytest` přes `_pytest` — zkontroluj ji ručně"
    )
    volani = re.findall(r'_pytest\s+"([^"]+)"', kod)
    assert volani, "⛔ Brána pytest vůbec nevolá"
    for arg in volani:
        assert arg.split()[0] == "tests", (
            f"⛔ Brána pouští `pytest {arg.split()[0]}` ⇒ to není CELÁ sada"
        )
    # ⛔ Žádný výčet souborů. Přesně tím se K2 brána liší — a přesně proto
    # 19.–21. 9. svítila zeleně nad červenou sadou.
    assert "tests/test_" not in kod, (
        "⛔ V plné bráně je jmenovitý výčet testovacích souborů ⇒ pouští VÝBĚR"
    )


@pytest.mark.parametrize(
    "vypinac",
    ["--noconftest", "--ignore", "--deselect", '-m "not ', "-k "],
)
def test_plna_brana_nic_nevypina(vypinac: str) -> None:
    """⛔⛔ Bránu nikdy neopravuj tím, že test přeskočíš.

    ⚠️ `--noconftest` je navíc přímo bezpečnostní vada: vyřadil by
    **vrstvu 1** pojistky proti odchozí poště (conftest maže `SMTP_*`).
    """
    kod = _bez_komentaru(_text(_PLNA))
    assert vypinac not in kod, (
        f"⛔ Plná brána používá `{vypinac}` ⇒ část sady tiše neběží"
    )


def test_plna_brana_ma_casovy_strop_a_spravnou_metodu() -> None:
    """🪤 Výchozí `signal` neumí přerušit čekání v céčkovém ovladači DB.

    17. 9. 2026 se na tom sada zasekla na 10+ minut a ⛔ nebylo poznat,
    jestli běží, nebo visí.
    """
    kod = _bez_komentaru(_text(_PLNA))
    assert "--timeout=" in kod, "⛔ Sada běží bez časového stropu — zásek nepůjde poznat"
    assert "--timeout-method=thread" in kod, (
        "⛔ Bez `thread` neumí timeout přerušit právě ten případ, kvůli kterému je tam"
    )


def test_plna_brana_hlasi_jmena_cervenych() -> None:
    """⚠️ Backlog to žádá výslovně: **počet a jména**, ⛔ ne jen exit kód."""
    kod = _bez_komentaru(_text(_PLNA))
    assert "-rf" in kod, "⛔ Bez `-rf` pytest nevypíše souhrn FAILED řádků"
    assert "CERVENE=" in kod, "⛔ Brána si jména červených nikam neukládá"
    assert "JMENOVITĚ" in _text(_PLNA), "⛔ Brána jména červených nevypisuje"


# ═══════════════════════════════════════════════════════════════════════════
# 2 · 🔴🔴 POJISTKA PROTI ODCHOZÍ POŠTĚ — brána ji ⛔ NESMÍ obejít
# ═══════════════════════════════════════════════════════════════════════════
# 21. 9. 2026 ve 13:12 přišly majiteli 4 skutečné e-maily („Error: boom“),
# protože K2 brána běží UVNITŘ produkčního kontejneru se skutečným `.env`.
# Vrstvy: 1) conftest maže SMTP_*, 2) crash_report.bezi_testy(),
#         3) brána sama posílá prázdné SMTP_* do prostředí `docker exec`.


@pytest.mark.parametrize(
    "promenna", ["SMTP_USER", "SMTP_PASSWORD", "SMTP_HOST", "CRASH_REPORT_EMAIL_TO"]
)
def test_brana_posila_prazdne_smtp_do_kontejneru(promenna: str) -> None:
    """⭐ Vrstva 3 — nezávislá na tom, co je zrovna v repu."""
    kod = _bez_komentaru(_text(_SPOLECNE))
    assert re.search(rf"{promenna}=\s", kod + " "), (
        f"⛔ Brána nepředává prázdnou {promenna} ⇒ testy uvidí skutečnou poštu z .env"
    )


def test_brana_overuje_ze_pojistka_v_kopii_je() -> None:
    """⭐ Pozitivní detekce: ⛔ neptáme se „nespadlo to?“, ale „je to tam?“."""
    spolecne = _text(_SPOLECNE)
    assert "brana_over_postovni_pojistku" in spolecne
    assert 'os.environ\\[_promenna\\] = ""' in spolecne, (
        "⛔ Brána neověřuje, že conftest v KOPII maže SMTP_* natvrdo"
    )
    assert "def bezi_testy" in spolecne, (
        "⛔ Brána neověřuje druhou vrstvu (crash_report.bezi_testy)"
    )


@pytest.mark.parametrize("skript", [_PLNA, _K2], ids=["plna", "k2"])
def test_obe_brany_pojistku_volaji(skript: Path) -> None:
    """⛔ Ani jedna brána nesmí pustit testy bez ověřené pojistky."""
    kod = _bez_komentaru(_text(skript))
    assert "brana_over_postovni_pojistku" in kod, (
        f"⛔ {skript.name} pouští testy, aniž by ověřila pojistku proti poště"
    )


def test_pojistka_se_overuje_pred_spustenim_testu() -> None:
    """🪤 Ověření PO běhu by bylo k ničemu — e-mail už by byl odeslaný."""
    kod = _bez_komentaru(_text(_PLNA))
    assert kod.index("brana_over_postovni_pojistku") < kod.index("python -m pytest"), (
        "⛔ Pojistka se ověřuje až PO spuštění testů ⇒ pošta by stihla odejít"
    )


# ═══════════════════════════════════════════════════════════════════════════
# 3 · DEPLOY BRÁNU OPRAVDU VOLÁ — a při červené se ZASTAVÍ
# ═══════════════════════════════════════════════════════════════════════════


# ═══════════════════════════════════════════════════════════════════════════
# 4 · DVĚ BRÁNY, JEDNA PŘÍPRAVA — ⛔ aby se nerozešly
# ═══════════════════════════════════════════════════════════════════════════
# ⭐⭐ *Dva seznamy téhož se vždycky rozejdou — a ten, do kterého se sahá míň,
# prohraje.* 17. 9. 2026 se ruční výčet balíků opravoval 4× za dopoledne.


@pytest.mark.parametrize("skript", [_PLNA, _K2], ids=["plna", "k2"])
def test_obe_brany_sdili_pripravu(skript: Path) -> None:
    kod = _bez_komentaru(_text(skript))
    assert "_brana-spolecne.sh" in kod, (
        f"⛔ {skript.name} si přípravu drží vlastní ⇒ oprava v jedné bráně "
        "tu druhou NEOPRAVÍ"
    )
    for funkce in ("brana_zaloz_testdb", "brana_zkopiruj_repo", "brana_over_cerstvost"):
        assert funkce in kod, f"⛔ {skript.name} nevolá {funkce}"


def test_potvrzenka_plati_jen_na_tyz_commit() -> None:
    """⭐ Potvrzenka šetří čas, ⛔ nesmí ale oslabit bránu.

    Zelená potvrzenka se uzná JEN když sedí **commit** (= otisk obsahu),
    je **zelená** a je z **plného** režimu. Sběr (`--jen-sber`) potvrzenku
    ⛔ nepíše vůbec — o výsledcích testů netvrdí nic.
    """
    kod = _bez_komentaru(_text(_PLNA))
    podminka = kod[kod.index("POTVRZENKA") :]
    podminka = podminka[: podminka.index("brana_zaloz_testdb")]
    assert '"commit": \\"${COMMIT}\\"' in podminka or "${COMMIT}" in podminka, (
        "⛔ Potvrzenka se nekontroluje proti commitu ⇒ uznala by se i po změně kódu"
    )
    assert '"zelena": true' in podminka, "⛔ Uznala by se i ČERVENÁ potvrzenka"
    assert '"rezim": "plna"' in podminka, "⛔ Uznal by se i pouhý sběr testů"


def test_brana_a_overi_jsonschema_v_kontejneru_2026_10_28() -> None:
    """⭐ Brána (a), 28. 10. 2026: testy darování dat berou ``jsonschema``
    přes ``pytest.importorskip`` ⇒ bez balíku by se ⛔ TIŠE přeskočily.

    Balík je v ``requirements-dev.txt`` (instaluje se celý) — pozitivní
    detekce v ``_brana-spolecne.sh`` ho ale neověřovala. Dnes spadne
    (import bez ``jsonschema``) → po opravě projde.
    """
    kod = _bez_komentaru(_text(_SPOLECNE))
    radek = next((r for r in kod.splitlines() if "import pytest, pytest_timeout" in r), "")
    assert radek, "⛔ _brana-spolecne.sh nemá pozitivní detekci testovacích balíků"
    assert "jsonschema" in radek, "⛔ pozitivní detekce neověřuje jsonschema"
    assert re.search(
        r"(?m)^jsonschema==", _text(_KOREN / "backend" / "requirements-dev.txt")
    ), "⛔ jsonschema chybí v requirements-dev.txt"
