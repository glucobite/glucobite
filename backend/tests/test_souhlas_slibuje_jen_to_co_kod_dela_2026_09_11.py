"""⚖️ BRÁNA 2: souhlas ⛔ nesmí slibovat víc, než kód umí (2026-09-11).

🔴 **Nález 10.–11. 9. 2026, ověřený proti kódu.** V nabídce souhlasů je účel
``third_party_integrations`` — *„Propojení se službami třetích stran"*.
Uživatel ho může udělit i **odvolat**. ⛔ Jenže ten řetězec se v backendu
vyskytuje **na jediném místě**: ve výčtu ``models/consent_purpose.py``.

⛔ V `routers/`, `services/` ani `utils/` se **na nic neptá**. ⇒ Když ho
uživatel **odvolá**, Dexcom, Libre, Oura i Garmin ⭐ **čtou dál**.

> ⭐⭐ **PRAVIDLO (sourozenec věty o alarmech z 11. 9.):** *Přepínač, který
> nic nevypíná, je horší než žádný přepínač — člověk si myslí, že to zastavil.*

🪤 **A pozor na záměnu, která se už jednou stala.** Do 17. 9. 2026 existovala
`services/integrations/gate.py` (HA + InfluxDB) a byla **fail-closed** — ⛔ jenže
se ptala na `INTEGRATIONS_USER_ID`, tedy *„jsi provozovatel?"*, ⛔ **ne na
souhlas**. Byla to brána **vlastnická**, ⛔ ne **souhlasová**.
⭐⭐ Poučení, které platí dál, i když ten soubor už neexistuje:
*„Fail-closed" samo o sobě neříká, NA CO se brána ptá.* Zavřená brána před
špatnou otázkou nechrání nic. (Smazáno i s integracemi — viz
`docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md`.)

═══════════════════════════════════════════════════════════════════════════
⭐⭐ CO TENHLE SOUBOR DOOPRAVDY HLÍDÁ — a proč je to POJISTKA, ne poznámka
═══════════════════════════════════════════════════════════════════════════

Nález sám o sobě nikomu nezabrání zapnout `CONSENT_ENFORCED=true` a spustit
registrace. ⇒ Tenhle test dělá z nálezu **zámek**:

1. **Registr účelů musí být úplný.** Přibude-li do `ConsentPurpose` nový
   účel, test ⛔ spadne, dokud se u něj nerozhodne, jestli ho kód vynucuje.
   ⭐ Nový přepínač tedy nejde přidat **mlčky**.
2. **Účel označený „vynucený" to musí být doopravdy** — hledá se v kódu.
3. **Účel označený „nevynucený" tam naopak být nesmí** — jinak je registr
   zastaralý a ⭐ *lže opačným směrem* (tvrdí menší schopnost, než kód má).
4. 🔴 **ZÁMEK:** dokud je **jakýkoli** účel nevynucený,
   `settings.consent_enforced` ⛔ **musí zůstat False**.
   ⇒ Kdyby to někdo přepnul, ⛔ **neprojde to tiše** — spadne test.

⛔ **CO TENHLE TEST NEDĚLÁ:** ⛔ neříká, jestli je `third_party_integrations`
právně potřeba, ⛔ ani jak se má vynucovat. To je rozhodnutí majitele
a advokáta. ⭐ Hlídá jen, aby **stav byl přiznaný**.

📎 `docs/pravni/PODKLAD-PRO-PRAVNIKA-2026-09-10.md` · `docs/severka/`
"""
from __future__ import annotations

from pathlib import Path

import pytest

from config import settings
from models.consent_purpose import CONSENT_PURPOSES

_BACKEND = Path(__file__).resolve().parents[1]

# ═══════════════════════════════════════════════════════════════════════════
# 🔴 OPRAVA 14. 9. 2026 — LOGIKA OBRÁCENA (nález externího auditu Codex)
# ═══════════════════════════════════════════════════════════════════════════
# ⛔ PŘEDTÍM tu stálo:
#       _PROHLEDAVANE = ("routers", "services", "utils", "middleware")
#
# 🪤 A `tasks/` v tom seznamu CHYBĚLO. Přitom `tasks/dexcom_sync.py:73`,
# `tasks/libre_sync.py:147` a `tasks/wearables_sync.py:291` **pravidelně
# sbírají data z integrací** a ptají se jen na `is_active == True`.
# ⇒ Kdyby někdo souhlas zapojil do routerů a přepnul registr na `True`,
# **tenhle test by zezelenal** — a úlohy by sbíraly dál, ⛔ aniž by
# cokoli hlásilo.
#
# ⭐⭐ PRAVIDLO: *pojistka chrání přesně to, co jmenuje — a seznam adresářů
# JE jmenování.* Vyjmenovaný seznam cest je tichý předpoklad „jinde se to
# dít nemůže", který ⛔ nikdo neověřil.
#
# ⭐ PROTO JE TO TEĎ OBRÁCENĚ: prohledává se **všechno**, a co se
# neprohledává, musí být **jmenovitě vyjmenované i s důvodem**. ⇒ Nový
# adresář v `backend/` propadne do prohledávání sám, ⛔ a když to bude
# adresář, kam se dívat nemá, test **spadne** a donutí to přiznat.
#
# 🪤 A JEŠTĚ JEDNA PAST, KTEROU TO ODHALILO: `backend/.venv` (skrytý,
# tisíce souborů) — naivní `rglob("*.py")` přes celý `backend/` se v něm
# zasekne na desítky sekund. ⇒ Vylučuje se i z čistě praktického důvodu,
# ⛔ a je to tu napsané, aby to někdo „nezjednodušil" zpátky.

#: Co se ZÁMĚRNĚ neprohledává — ⛔ každá položka MUSÍ mít důvod.
#: ⚠️ Přidat sem něco znamená říct „tady se souhlas vynucovat nemusí".
#: To je rozhodnutí, ⛔ ne úklid.
_NEPROHLEDAVA_SE: dict[str, str] = {
    "tests": "testy o kódu MLUVÍ, ⛔ nejsou kód — jinak by se test našel sám",
    "migrations": "historie schématu; ⛔ vynucení souhlasu se v migraci nedělá",
    "scripts": "jednorázové nástroje pouštěné ručně, ⛔ ne produkční cesta",
    "static": "obrázky a CSS",
    "locales": "překlady",
    "venv": "cizí knihovny (jméno bez tečky)",
    "__pycache__": "generované",
    "htmlcov": "výstup pokrytí",
}

#: ⚠️ SKRYTÉ adresáře (`.něco`) se přeskakují **pravidlem**, ⛔ ne výčtem.
#: ⭐ Důvod je konkrétní a naměřený (14. 9. 2026): v `backend/` leží
#: `.venv` **a navíc `.venv-py312-broken-20260716`** — mrtvý virtuální
#: prostředek z 16. 7. s tisíci souborů. Prohledávání s nimi trvalo
#: **120 s**, bez nich **2,4 s**.
#: 🪤 A kdyby se vyjmenovávaly, další venv s jiným datem v názvu by
#: propadl dovnitř — ⇒ tichý návrat téhož problému, jen z druhé strany.
#: ⛔ Náš vlastní kód ⛔ **nikdy** neleží ve skrytém adresáři; hlídá to
#: `test_zadny_potrebny_adresar_neni_skryty`.
_PRESKOCIT_SKRYTE = True

#: 📄 Soubory, které účel jen **DEKLARUJÍ** — ⛔ nevynucují ho.
#: ⭐ Rozšířením záběru na `models/` (14. 9.) se najednou našel sám výčet
#: `ConsentPurpose`, kde ty řetězce **musí** být. ⇒ Bez téhle výjimky by
#: test tvrdil „účel je v kódu vynucený", protože je tam **definovaný**.
#: 🪤 A to je jemná, ale zásadní past: *výskyt jména ⛔ NENÍ vynucení.*
#: ⚠️ Seznam je ZÁMĚRNĚ krátký a jmenovitý — ⛔ ne vzor. Každý další
#: soubor sem patří jen tehdy, když je **prokazatelně jen deklarace**.
_JEN_DEKLARACE: dict[str, str] = {
    "models/consent_purpose.py": (
        "výčet `ConsentPurpose` — jména účelů tu MUSÍ být, ⛔ nic nevynucuje"
    ),
}


def _prohledavane_adresare() -> list[Path]:
    """Adresáře v `backend/`, které se opravdu prohledávají.

    ⭐ Vrací **vše**, co není skryté a není v `_NEPROHLEDAVA_SE`.
    ⇒ Nový adresář se zahrne **sám**, ⛔ nemusí se na něj nikdo rozpomenout.
    """
    return sorted(
        d for d in _BACKEND.iterdir()
        if d.is_dir()
        and not (_PRESKOCIT_SKRYTE and d.name.startswith("."))
        and d.name not in _NEPROHLEDAVA_SE
    )

#: ⭐ Registr: účel → vynucuje ho kód?
#: ⛔ Tenhle slovník je JEDINÉ místo, kde se to přiznává. Musí být úplný.
VYNUCUJE_KOD: dict[str, bool] = {
    "care_analytics": True,           # require_consent na glucose/insulin/meal_events
    "model_training": True,           # consent_data_gate → jen granted účty
    "labs_docs_processing": True,     # routers/labs.py
    # ✅ 14. 9. 2026 (AUD-07 část 2): dexcom/libre `connect`, oura `login-url`
    # + obojí `sync`, garmin `connect`/`sync`/`backfill`/`aggregate-daily`/
    # `push-data`, health_connect `daily` + `heart-rate-batch`.
    # ⭐ A hlavně: odvolání teď opravdu ZASTAVÍ sběr
    # (`services/integrations_disconnect.py`) — zámek na routeru by
    # nestačil, protože úlohy v `tasks/` žádný HTTP požadavek nemají.
    "third_party_integrations": True,
    "crash_reports": True,            # routers/crash_report.py
    "analytics_diagnostics": True,    # utils/diagnostics_consent (fail-closed)
    "data_donation": True,            # services/donation/souhlas.py (fail-closed, F9 23. 10. 2026)
    "data_donation_cycle": True,      # services/donation/souhlas.ma_souhlas_cyklu (F9-M 25. 10. 2026)
    # ⚖️ 18. 9. 2026: `report_sharing` tu byl od 14. 9. a ⛔ UŽ TU NENÍ.
    # ⛔ Nesmazal se proto, že by se přestalo hlídat vydání odkazu ven —
    # ⭐ hlídá se dál, jen ⛔ už ne souhlasem: majitel rozhodl, že se sdílení
    # potvrzuje POKAŽDÉ znovu (potvrzení úkonu), ⛔ ne trvalým přepínačem.
    # ⇒ Účel zmizel z `ConsentPurpose`, brána je `_potvrzeni_sdileni`
    # v `routers/export_report.py`. Pojistky na ni:
    #   tests/test_sdileni_ven_je_za_potvrzenim_2026_09_18.py
    #   tests/test_alarmova_cesta_neni_za_zamkem_2026_09_14.py
    # ⛔ Vrátit sem řádek smí JEN ten, kdo současně vrátí účel DO výčtu
    # A napíše mu text — jinak vznikne souhlas, který nikdo neviděl.
}


def _vyskyty_v_kodu(ucel: str) -> list[str]:
    """Soubory (mimo výčet a testy), které ten řetězec zmiňují.

    ⚠️ Hledá se **kdekoli v souboru včetně komentářů** — schválně. Účel
    zmíněný jen v komentáři *„sem se to jednou dodělá"* ⛔ není vynucení,
    ale ⭐ je to stopa, že o tom někdo ví; test proto komentáře nefiltruje
    a případný falešně pozitivní nález se řeší **rozhodnutím**, ⛔ ne tichem.

    🪤 **Díra nalezená 14. 9. 2026:** hledal se JEN doslovný řetězec
    (``"report_sharing"``). Jenže doporučený zápis je
    ``ConsentPurpose.REPORT_SHARING.value`` — ⛔ a ten ten řetězec
    neobsahuje. ⇒ Účel použitý **správně** vypadal jako nevynucený,
    zatímco účel nalepený jako magický string by prošel.
    ⭐⭐ *Měřidlo nesmí trestat za to, že se kód píše čistě.*
    ⇒ Hledá se obojí: hodnota i jméno členu výčtu.
    """
    nalezy: list[str] = []
    varianty = (ucel, ucel.upper())
    soubory = [p for d in _prohledavane_adresare() for p in sorted(d.rglob("*.py"))]
    # ⭐ A taky `.py` přímo v kořeni `backend/` (`main.py`, `config.py`) —
    # ⛔ ty by procházení po adresářích jinak minulo.
    soubory += sorted(_BACKEND.glob("*.py"))
    for soubor in soubory:
        rel = soubor.relative_to(_BACKEND).as_posix()
        if rel in _JEN_DEKLARACE:
            continue  # ⭐ deklarace ⛔ není vynucení — viz `_JEN_DEKLARACE`
        try:
            obsah = soubor.read_text(encoding="utf-8")
            if any(v in obsah for v in varianty):
                nalezy.append(rel)
        except (OSError, UnicodeDecodeError):  # pragma: no cover
            # ⚠️ Nečitelný soubor se ⛔ NEIGNORUJE potichu — hlídá ho
            # `test_vsechny_soubory_jdou_precist` níž.
            continue
    return nalezy


def test_kazde_vynechani_adresare_ma_duvod():
    """⭐⭐ SEZNAM VÝJIMEK NESMÍ ZESTÁRNOUT — a tohle je ta pojistka.

    🪤 Přesně tohle chybělo do 14. 9. 2026: seznam prohledávaných adresářů
    byl **vyjmenovaný kladně** a `tasks/` v něm nebylo. Nikdo se o tom
    nedozvěděl, protože ⛔ **chybějící položka v seznamu nikde nespadne**.

    ⭐ Teď je to obráceně: prohledává se všechno a **vynechání je rozhodnutí**.
    Tenhle test hlídá, že každé vynechání má u sebe **napsaný důvod**,
    a že se do `_NEPROHLEDAVA_SE` nedostane adresář, který **neexistuje**
    (⛔ ten by jen předstíral, že se něco řeší).
    """
    for jmeno, duvod in _NEPROHLEDAVA_SE.items():
        assert duvod.strip(), (
            f"⛔ Adresář `{jmeno}` se neprohledává, ale ⛔ **není napsáno proč**. "
            "⭐ Vynechání je rozhodnutí — musí u něj stát důvod."
        )

    # ⚠️ Vynechání neexistujícího adresáře ⛔ není neviňátko: vypadá to, že
    # se na něco myslelo, a přitom se to jen nikdy nesmazalo po refaktoru.
    # ⭐ Generované a volitelné adresáře (`__pycache__`, `.venv`, cache)
    # nemusí existovat vždy — ty se odpouštějí jmenovitě.
    nepovinne = {"__pycache__", "venv", "htmlcov"}
    mrtve = [
        j for j in _NEPROHLEDAVA_SE
        if j not in nepovinne and not (_BACKEND / j).exists()
    ]
    assert not mrtve, (
        f"⛔ Ve výjimkách jsou adresáře, které v `backend/` neexistují: {mrtve}. "
        "⭐ Smaž je — jinak seznam předstírá, že něco řeší."
    )


def test_vyjimky_jen_deklarace_jsou_male_a_dolozitelne():
    """🪤 „Deklarace ⛔ není vynucení“ je pravda — ⛔ ale je to i výmluva.

    ⭐ Tenhle seznam je jediné místo, kde se dá pojistka **oslabit**
    (soubor, který se přeskočí). ⇒ Musí být **krátký**, každý řádek
    s důvodem a každý soubor musí **existovat**.
    ⚠️ Kdyby někdo do seznamu přidal `services/…` nebo `routers/…`,
    zmizelo by vynucení z dohledu — proto ten strop.
    """
    assert len(_JEN_DEKLARACE) <= 3, (
        f"⛔ Výjimek „jen deklarace“ je {len(_JEN_DEKLARACE)}. ⭐ Tenhle seznam "
        "má být výjimkou, ⛔ ne způsobem, jak pojistku obejít."
    )
    for cesta, duvod in _JEN_DEKLARACE.items():
        assert duvod.strip(), f"⛔ `{cesta}` bez důvodu."
        assert (_BACKEND / cesta).exists(), (
            f"⛔ `{cesta}` neexistuje — ⭐ smaž ho ze seznamu, jinak jen "
            "předstírá, že něco řeší."
        )
        assert not cesta.startswith(("routers/", "services/", "tasks/")), (
            f"🔴 `{cesta}` je v cestě, KDE SE VYNUCUJE. ⛔ Tam se výjimka "
            "„jen deklarace“ dávat nesmí — přesně tím by se pojistka umlčela."
        )


def test_zadny_potrebny_adresar_neni_skryty():
    """⭐ Pojistka pod pravidlem „skryté se přeskakuje".

    🪤 To pravidlo je pohodlné a proto nebezpečné: kdyby někdo náš kód
    přesunul do adresáře začínajícího tečkou, ⛔ **přestal by se
    prohledávat a nic by se nestalo**.
    ⇒ Tady se ověřuje, že žádný ze **jmenovitě potřebných** adresářů
    skrytý není.
    """
    for jmeno in ("routers", "services", "utils", "tasks", "models",
                  "repositories", "middleware", "schemas"):
        assert (_BACKEND / jmeno).is_dir(), (
            f"⛔ `{jmeno}/` v `backend/` neexistuje — buď se přejmenoval, "
            "nebo se přesunul. ⭐ Uprav tenhle seznam vědomě."
        )
        assert not jmeno.startswith("."), (
            f"⛔ `{jmeno}` je skrytý ⇒ pravidlo `_PRESKOCIT_SKRYTE` by ho "
            "vynechalo a pojistka by mlčela."
        )


def test_prohledava_se_i_tasks_a_kazdy_novy_adresar():
    """🔴 JMENOVITÁ POJISTKA NA TO, CO CHYBĚLO — `tasks/`.

    ⭐ Obecná mechanika výš by tenhle případ pokryla i bez tohohle testu.
    ⛔ Ale nález z auditu byl konkrétní a stál nás důvěru v tu pojistku,
    takže má mít **jmenovitý** test: *ten adresář, který propadl, se
    prohledává.*

    ⚠️ `tasks/` je zvlášť důležitý: běží tam **pravidelný sběr dat
    z integrací** (`dexcom_sync`, `libre_sync`, `wearables_sync`) — tedy
    přesně to zpracování, kterého se souhlas `third_party_integrations`
    týká. ⇒ Pojistka, která se do `tasks/` nedívá, ⛔ nehlídá nic
    podstatného.
    """
    jmena = {d.name for d in _prohledavane_adresare()}
    assert "tasks" in jmena, (
        "🔴 `tasks/` se neprohledává — přesně ta díra, kterou 11. 9. 2026 "
        "našel externí audit. ⛔ Nevracet do `_NEPROHLEDAVA_SE`."
    )
    for povinny in ("routers", "services", "utils", "models", "repositories"):
        assert povinny in jmena, f"⛔ `{povinny}/` se neprohledává."


def test_vsechny_soubory_jdou_precist():
    """🪤 Nečitelný soubor ⛔ NESMÍ zmizet v `except`.

    `_vyskyty_v_kodu` polyká `UnicodeDecodeError`, aby jeden rozbitý soubor
    neshodil celou sadu. ⭐ Jenže tichý `continue` znamená, že se v tom
    souboru ⛔ **nehledalo** — a test by pak tvrdil „účel se nevyskytuje"
    nad souborem, který nikdo nepřečetl.
    ⇒ Tady se to měří zvlášť: ⭐ kolik souborů se přečíst **nedá**.
    """
    necitelne: list[str] = []
    soubory = [p for d in _prohledavane_adresare() for p in d.rglob("*.py")]
    soubory += list(_BACKEND.glob("*.py"))
    for s in soubory:
        try:
            s.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            necitelne.append(f"{s.relative_to(_BACKEND)} ({type(exc).__name__})")
    assert not necitelne, (
        "⛔ Tyhle soubory nejdou přečíst, takže se v nich ⛔ NEHLEDALO:\n"
        + "\n".join(f"   {x}" for x in necitelne)
        + "\n⭐ Dokud to platí, jsou verdikty testů výš neúplné."
    )


def test_registr_zna_vsechny_ucely_a_zadny_navic():
    """⭐ Nový přepínač ⛔ nesmí jít přidat mlčky.

    Když někdo doplní účel do `ConsentPurpose` a zapomene na registr,
    ⛔ nikde jinde se to nepozná — nabídka souhlasů se prostě rozšíří
    o položku, o které se neví, jestli něco dělá.
    """
    v_kodu = set(CONSENT_PURPOSES)
    v_registru = set(VYNUCUJE_KOD)
    chybi = v_kodu - v_registru
    navic = v_registru - v_kodu
    assert not chybi, (
        f"⛔ Nové účely souhlasu bez rozhodnutí: {sorted(chybi)}. "
        "⭐ Doplň je do `VYNUCUJE_KOD` v tomhle souboru — `True` jen tehdy, "
        "když se na ně kód **opravdu ptá**, jinak `False`."
    )
    assert not navic, (
        f"⛔ V registru jsou účely, které v `ConsentPurpose` už nejsou: "
        f"{sorted(navic)}. ⭐ Smaž je — jinak registr hlídá neexistující věc."
    )


@pytest.mark.parametrize("ucel", sorted(u for u, v in VYNUCUJE_KOD.items() if v))
def test_ucel_oznaceny_jako_vynuceny_je_v_kodu(ucel: str):
    """⭐ „Vynucený" musí být doložitelné, ⛔ ne slíbené."""
    nalezy = _vyskyty_v_kodu(ucel)
    assert nalezy, (
        f"⛔ Účel „{ucel}“ je v registru veden jako **vynucovaný kódem**, "
        f"ale v {[d.name for d in _prohledavane_adresare()]} se nevyskytuje "
        "ani jednou.\n"
        "⭐ Buď se vynucení ztratilo při refaktoru (**to je porucha**), "
        "nebo je registr příliš optimistický — přepiš ho na `False` "
        "a doplň to do podkladu pro advokáta."
    )


@pytest.mark.parametrize("ucel", sorted(u for u, v in VYNUCUJE_KOD.items() if not v))
def test_ucel_oznaceny_jako_nevynuceny_v_kodu_opravdu_neni(ucel: str):
    """🪤 Registr musí lhát ⛔ ani jedním směrem.

    Kdyby někdo vynucení **doplnil** a registr nechal na `False`, zůstal by
    zbytečně zamčený `consent_enforced` (test níž) a ⭐ nikdo by nevěděl proč.
    """
    nalezy = _vyskyty_v_kodu(ucel)
    assert not nalezy, (
        f"⭐ Dobrá zpráva: účel „{ucel}“ se v kódu objevil — {nalezy}.\n"
        "⇒ Zkontroluj, že je to **opravdu vynucení** (ne jen komentář), "
        "a přepiš `VYNUCUJE_KOD[\"" + ucel + "\"] = True`. "
        "⛔ Dokud to tam zůstane `False`, drží zámek `consent_enforced`."
    )


def test_zamek_consent_enforced_dokud_neco_neni_vynucene():
    """🔴🔴 ZÁMEK — ⛔ nepřepínat `CONSENT_ENFORCED`, dokud tenhle test svítí.

    Zapnout vynucování souhlasů ve chvíli, kdy jeden z přepínačů nic nevypíná,
    znamená ⛔ **postavit právní záruku na přepínači, který je ozdoba**.
    U appky, která zpracovává zdravotní data, je to ta nejhorší kombinace:
    navenek „máme souhlasy vynucené", uvnitř ⛔ jeden z nich neplatí.

    ⭐ Až bude `third_party_integrations` buď **vynucený**, nebo **zrušený**,
    tenhle test zezelená sám a zámek povolí.
    """
    nevynucene = sorted(u for u, v in VYNUCUJE_KOD.items() if not v)
    if not nevynucene:
        return  # ⭐ zámek povolen — všechno, co se nabízí, kód i vynucuje
    assert settings.consent_enforced is False, (
        "🔴 `CONSENT_ENFORCED=true`, ⛔ ale tyhle účely kód nevynucuje: "
        f"{nevynucene}.\n"
        "⇒ Uživatel by je mohl odvolat a ⛔ nic by se nestalo — přepínač, "
        "který nic nevypíná.\n"
        "⭐ Nejdřív je vynuť (nebo zruš z nabídky), teprve pak zapni vynucování. "
        "📎 docs/pravni/PODKLAD-PRO-PRAVNIKA-2026-09-10.md"
    )


# ⚖️ Dvě tvrzení v Zásadách (test_zasady_netvrdi_*) — G-2 (19. 11. 2026) přesunuty do
# test_souhlas_slibuje_jen_to_co_kod_dela_soukrome_2026_11_19.py: čtou právní balíček docs/pravni,
# který veřejný export nenese. Registr účelů a zámek CONSENT_ENFORCED (veřejný kód) zůstaly tady.
