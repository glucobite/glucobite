"""🛡️ `GET /predict-hypo` ⛔ ani služba za ním se nesmí vrátit bez opravy.

## Proč byl smazán (AUD-05, rozhodnutí majitele 16. 9. 2026)

Endpoint **neměl v celém repu jediného volajícího** (⛔ ani mobil,
⛔ ani widget), ale počítal klinická čísla, která byla **prokazatelně
rozbitá**:

* 30minutové okno ⛔ bez kontroly stáří nejnovějšího bodu,
* ⛔ bez filtru ``is_deleted`` / ``is_calibration``,
* výsledek ⛔ bez ořezu ⇒ predikce mohla vyjít **záporně**,
* a z té predikce se počítaly **gramy sacharidů** (až 40 g) i ``urgent``.

⭐⭐ Byla to **neopravená kopie chyby, která už jednou opravená byla**:
mobilní ``hypo_prediction_alert.dart`` dostal po incidentu **7. 9. 2026**
(14 g doporučených při 10,0 mmol/L) podlahu 2,2 mmol/L, potlačení gramáže
a druhou bránu „vysoká glykémie".

⭐⭐ PRAVIDLO: *Mrtvý kód s klinickými čísly ⛔ není neškodný — je to nabitá
zbraň, která čeká na volajícího.*

## Co tenhle test dovolí

⭐ Vrátit endpoint **jde** — ⛔ ale ⛔ ne mimochodem. Až ho někdo bude
potřebovat (Model C?), musí:

1. opravit matematiku podle mobilního vzoru (⚠️ ⛔ není to copy-paste —
   serverový model přičítá IOB člen navíc),
2. dělat kontrolu čerstvosti **per zdroj** (alarmová cesta záměrně bere
   nejhorší predikci per senzor; jednotná kontrola by to tiše zrušila),
3. **a smazat tenhle test** — ⭐ což je ten vědomý krok, o který jde.

## 23. 9. 2026 — pryč je i SLUŽBA, ⛔ nejen routa

Do 23. 9. tu stálo: *„Služba ``services/hypo_prediction_service.py``
ZŮSTÁVÁ (volá ji ``tasks/risk_monitor.py``)"*. ⛔ **Nebyla to pravda** —
ověřeno grepem 17. 9.: risk monitor počítá Hypo Risk Score (M153),
``predict_hypo`` nevolá. Služba tedy od 16. 9. neměla volajícího **žádného**.

23. 9. 2026 rozhodl majitel: *„pokud se to na serveru nepoužívá, tak bych
to smazal!"* ⇒ ``backend/services/hypo_prediction_service.py`` je smazaný
a s ním i ``backend/tests/test_trend_3_proti_3_2026_09_23.py``.

⇒ ⭐ Tenhle test od 23. 9. hlídá **rozhraní I službu**. Vrátit se smí
obojí, ⛔ ale ⛔ ne zkopírováním z historie gitu — napřed oprava podle
mobilního vzoru (podlaha 2,2 mmol/L, potlačení gramáže, brána „vysoká
glykémie") a kontrola čerstvosti **per zdroj**.
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
ROUTER = REPO / "backend" / "routers" / "bolus_calculator.py"
SERVICES = REPO / "backend" / "services"
SLUZBA = SERVICES / "hypo_prediction_service.py"


def test_router_existuje():
    """⭐ Pozitivní kontrola — bez ní by testy níž prošly naprázdno."""
    assert ROUTER.exists(), f"⛔ Nenasel jsem {ROUTER}"
    assert "bolus-calculator" in ROUTER.read_text(encoding="utf-8")


def test_routa_predict_hypo_je_pryc():
    """🔴 Sem se vrací jen s opravenou matematikou (viz docstring)."""
    text = ROUTER.read_text(encoding="utf-8")
    # ⚠️ Hledá se REGISTRACE routy, ⛔ ne zmínka — komentář, který vysvětluje,
    # proč je pryč, je ⭐ žádoucí a ⛔ nesmí test shodit.
    assert '"/predict-hypo"' not in text, (
        "⛔ Routa /predict-hypo je zpatky. Byla smazana 16. 9. 2026, protoze "
        "pocitala gramy sacharidu ze ZAPORNE predikce a nemela volajiciho. "
        "Kdyz ji opravdu potrebujes: oprav matematiku podle "
        "mobile/lib/core/services/hypo_prediction_alert.dart (podlaha 2,2 "
        "mmol/L, potlaceni gramaze, brana 'vysoka glykemie'), delej kontrolu "
        "cerstvosti PER ZDROJ — a teprve pak smaz tenhle test."
    )


def test_duvod_smazani_zustal_v_kodu():
    """⭐⭐ *Smazaný kód beze stopy je ztracené rozhodnutí.*

    Kdo sem přijde za rok, musí se z místa samotného dozvědět, proč tam
    ta routa není — ⛔ ne to dolovat z historie gitu.
    """
    text = ROUTER.read_text(encoding="utf-8")
    assert "AUD-05" in text, "⛔ V routeru chybi zdůvodneni smazani."
    assert "predict-hypo" in text, (
        "⛔ Chybi jmeno smazane routy ⇒ nikdo ten komentar nenajde."
    )


def test_adresar_sluzeb_existuje_a_neni_prazdny():
    """⭐ MĚŘIDLO pro testy níž — bez něj by prošly naprázdno.

    🪤 „Soubor neexistuje" a „nemám kam se dívat" vypadají v testu ÚPLNĚ
    STEJNĚ. Než začnu tvrdit, že něco chybí, musím doložit, že se dívám
    do něčeho neprázdného.
    """
    assert SERVICES.is_dir(), f"⛔ Nenasel jsem {SERVICES}"
    ostatni = [f.name for f in SERVICES.glob("*.py")]
    assert len(ostatni) > 5, (
        f"⛔ V {SERVICES} je jen {len(ostatni)} souboru ⇒ nejspis bezim nad "
        "neuplnou kopii repa a testy niz nic neprokazuji."
    )
    assert "bolus_calculator_service.py" in ostatni, (
        "⛔ Chybi i bolus_calculator_service.py ⇒ tohle neni cely backend."
    )


def test_soubor_sluzby_je_pryc():
    """🔴 Služba smazána 23. 9. 2026 (rozhodnutí majitele) — ⛔ ne zpět."""
    assert not SLUZBA.exists(), (
        "⛔ Sluzba hypo_prediction_service.py je zpatky. Byla smazana "
        "23. 9. 2026: od 16. 9. nemela ZADNEHO volajiciho (text o tom, ze ji "
        "vola risk_monitor, byl nepravdivy — overeno 17. 9.), ale porad "
        "umela vyrobit ZAPORNOU predikci a z ni gramy sacharidu. "
        "Kdyz ji opravdu potrebujes: oprav matematiku podle "
        "mobile/lib/core/services/hypo_prediction_alert.dart (podlaha 2,2 "
        "mmol/L, potlaceni gramaze, brana 'vysoka glykemie'), delej kontrolu "
        "cerstvosti PER ZDROJ — a teprve pak smaz tenhle test."
    )


def _backend_py_soubory(koren: Path):
    """Všechny ``*.py`` pod ``koren`` — ⛔ BEZ virtuálních prostředí.

    🪤 (V1-G2 → V1-Z, 25. 9. 2026): ``rglob`` sestupoval i do
    ``.venv-py312-broken-20260716`` (a dalších ``.venv*``) a filtr ``".venv" in
    f.parts`` ho nechytil (jiné jméno složky) ⇒ test prohledával tisíce
    souborů knihoven a v sandboxu nedoběhl v limitu. ``os.walk`` s ořezem
    adresářů do nich vůbec nevleze.
    """
    import os
    for dirpath, dirnames, filenames in os.walk(koren):
        dirnames[:] = [
            d for d in dirnames
            if not d.startswith(".venv") and d not in ("__pycache__", "node_modules")
        ]
        for name in filenames:
            if name.endswith(".py"):
                yield Path(dirpath) / name


def test_zadny_backend_soubor_sluzbu_neimportuje():
    """🪤 Pojistka: mrtvý import by shodil celý backend při startu.

    ⭐ Prochází se celé ``backend/`` ⇒ kdyby někde zůstal
    ``from services import hypo_prediction_service``, chytne se to tady,
    ⛔ ne až na serveru.
    """
    hledane = ("hypo_prediction_service", "predict_hypo")
    nalezy: list[str] = []
    prohledano = 0
    for f in _backend_py_soubory(REPO / "backend"):
        if not f.is_file() or f.resolve() == Path(__file__).resolve():
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        prohledano += 1
        # ⚠️ Hledá se KÓD, ⛔ ne zmínka — komentář vysvětlující, proč je
        # služba pryč, je ⭐ žádoucí a ⛔ nesmí test shodit.
        kod = "\n".join(
            r for r in text.split("\n") if not r.lstrip().startswith("#")
        )
        if any(h in kod for h in hledane):
            nalezy.append(str(f.relative_to(REPO)))

    assert prohledano > 50, (
        f"⛔ Prohledano jen {prohledano} souboru ⇒ tenhle test NIC "
        "neprokazuje. Nejspis bezi nad neuplnou kopii repa."
    )
    assert not nalezy, (
        f"⛔ Tyhle soubory jeste sahaji na smazanou sluzbu: {nalezy}. "
        "Bud je to mrtvy import (rozbije start backendu), nebo se nekdo "
        "pokusil sluzbu vratit bez opravy matematiky."
    )


def _bez_komentaru(zdroj: str) -> str:
    """Zahodí `//` a `///` řádky (Dart, Monkey C) a `<!-- -->` bloky (XML).

    🪤 PROČ (17. 9. 2026): test níž hlásil jako „volajícího"
    `mobile/lib/core/services/background_cgm_service.dart` — a byl to
    **KOMENTÁŘ**, který vysvětluje, že ten endpoint byl smazán.
    ⇒ Test trestal přesně tu dokumentaci, kterou jeho vlastní docstring
    označuje za žádoucí.
    ⭐⭐ *Hledáš-li v kódu VOLÁNÍ, komentáře musíš zahodit — jinak zaměníš
    „někdo to používá" za „někdo o tom píše".*

    ⭐ Ořez je BEZPEČNÝ SMĚR: po něm zbude MÍŇ textu, takže test může leda
    přehlédnout, ⛔ nikdy ne obvinit nevinného.
    """
    import re
    zdroj = re.sub(r"<!--.*?-->", "", zdroj, flags=re.S)
    return "\n".join(
        r for r in zdroj.split("\n") if not r.lstrip().startswith("//")
    )


def test_nikdo_endpoint_nevola():
    """🪤 Pojistka: kdyby ho někdo mezitím zapojil, smazání by ho rozbilo.

    ⭐ Prochází mobil i widget. ⛔ `docs/` se ZÁMĚRNĚ vynechává —
    dokumentace o zrušeném endpointu psát smí (a má).
    ⭐ Od 17. 9. platí totéž pro **komentáře v kódu** — viz `_bez_komentaru`.
    """
    hledane = "predict-hypo"
    volajici: list[str] = []
    prohledano = 0
    for koren in ("mobile/lib", "garmin-widget"):
        base = REPO / koren
        if not base.exists():
            continue
        for f in base.rglob("*"):
            if not f.is_file() or f.suffix not in (".dart", ".mc", ".xml"):
                continue
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            prohledano += 1
            if hledane in _bez_komentaru(text):
                volajici.append(str(f.relative_to(REPO)))

    # 🔴🔴 POJISTKA POD TÍMHLE TESTEM (17. 9. 2026).
    # 🪤 Tenhle test **prošel zeleně, aniž kdy něco prohledal.** Pouštěl se
    # v kontejneru, kam se kopíroval jen `backend/` ⇒ `mobile/lib` neexistovalo
    # ⇒ `continue` ⇒ prázdný seznam ⇒ ✅. Půl roku.
    # ⭐⭐ *„Nenašel jsem nic" a „neměl jsem kde hledat" vypadají v testu
    # ÚPLNĚ STEJNĚ — a je to rozdíl mezi důkazem a ničím.*
    assert prohledano > 50, (
        f"⛔ Prohledáno jen {prohledano} souborů ⇒ tenhle test NIC neprokazuje. "
        "Nejspíš běží nad neúplnou kopií repa (chybí mobile/lib nebo "
        "garmin-widget). Viz docker/run-k2-gate.sh — kopíruje se CELÉ repo."
    )
    assert not volajici, (
        f"⛔ Nekdo /predict-hypo vola: {volajici}. Endpoint byl smazan "
        f"⇒ tohle je rozbita cesta."
    )


if __name__ == "__main__":
    # ⭐ SPUSTITELNÉ I BEZ PYTESTU.
    #
    # 🪤 16. 9. 2026: na majitelově Windows (`C:\\Python314`) pytest nainstalovaný
    # není a Claudův sandbox toho dne ztratil přístup k souborům (aktualizace
    # Windows z 8. 9.). ⇒ Test, který nejde spustit, je **jen dobrý úmysl**.
    #
    # ⭐⭐ PRAVIDLO: *Pojistka, kterou nemá čím spustit ten, kdo ji má číst,
    # ⛔ není pojistka.*
    #
    # Spusť:  python backend\\tests\\test_predict_hypo_zustava_smazany_2026_09_16.py
    import sys

    _testy = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    _spadlo = 0
    for _t in _testy:
        try:
            _t()
            print(f"  OK   {_t.__name__}")
        except AssertionError as _e:
            _spadlo += 1
            print(f"  CHYBA {_t.__name__}\n        {_e}")
    print(f"\n{len(_testy) - _spadlo}/{len(_testy)} proslo.")
    sys.exit(1 if _spadlo else 0)


# EOF buffer for OneDrive integrity.
# ..............................................
