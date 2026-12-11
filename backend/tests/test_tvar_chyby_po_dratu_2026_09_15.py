"""🔴🔴 KONTRAKT: v jakém OBALU chodí chyby na telefon.

## Co se 15. 9. 2026 stalo

Router vyhodí ``HTTPException(detail={"code": "revoke_stops_data_collection", …})``.
Mobil pak hledal ``telo["detail"]["code"]``. **Nenašel nic** a odvolání
souhlasu s integracemi skončilo hláškou „Změnu se nepodařilo uložit" —
místo dialogu, který má člověka varovat, že si vypíná noční hypo alarmy.

Příčina: ``backend/main.py`` má **globální obslužnou rutinu**, která KAŽDOU
``HTTPException`` přebalí::

    content = {"error": detail, "status_code": exc.status_code}

⇒ Po drátě jde ``{"error": {…}, "status_code": 409}``. Klíč ``detail``
⛔ **neexistuje**.

## 🪤 Proč to žádný test nechytil

Testy na obou stranách si tvar **vymyslely**:

* mobilní testy posílaly ``{"detail": {…}}`` — tvar, který jsem předpokládal,
* backendové testy kontrolovaly, co router **vyhazuje**, ⛔ ne co odchází
  po síti.

⇒ Obě strany byly zelené a dohromady nefungovaly.
⭐⭐ PRAVIDLO: *Test proti tvaru, který si vymyslím, neověřuje protistranu —
ověřuje moji domněnku o ní.*
⭐⭐ A druhé: *Mezi dvěma stranami musí existovat JEDEN test, který se dívá
na OBĚ.* Tenhle soubor je ten test.

## Co tenhle test hlídá

1. Obslužná rutina v ``main.py`` pořád balí do ``error`` (kdyby se to
   změnilo, mobil to musí vědět — a tenhle test zčervená).
2. Mobil ten klíč ⭐ **opravdu čte**.
3. Mobil zvládne i ⭐ **holý FastAPI tvar** (``detail``) — aby ho případné
   odstranění rutiny nerozbilo.

⚠️ Měřidlo je TEXTOVÉ (viz ``docs/CLAUDE-KNOWLEDGE-GOTCHAS.md``: sandbox má
Python 3.10, produkce 3.12, a ``ast.parse`` na některých souborech padá na
syntaxi, která je v produkci v pořádku).
"""
from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MAIN = REPO / "backend" / "main.py"
MOBIL = (
    REPO
    / "mobile"
    / "lib"
    / "presentation"
    / "pages"
    / "consents"
    / "odvolani_s_potvrzenim.dart"
)

#: Soubor, kde rozbalování 409 SKUTEČNĚ žije (od 22. 9. 2026).
ROZBALOVAC = REPO / "mobile" / "lib" / "core" / "utils" / "server_error_message.dart"

#: Klíč, do kterého `main.py` balí `detail` každé HTTPException.
OBAL = "error"


def test_soubory_existuji():
    """⭐ Pozitivní kontrola — bez ní by testy níž prošly naprázdno."""
    assert MAIN.exists(), f"⛔ Nenasel jsem {MAIN}"
    assert MOBIL.exists(), (
        f"⛔ Nenasel jsem {MOBIL}. Kdyz se ten soubor prejmenuje, tenhle "
        f"test MUSI zcervenat — jinak by kontrakt prestal byt hlidany."
    )


def test_backend_porad_bali_do_error():
    """🔴 Kdyby se obal změnil, mobil přestane 409 poznávat."""
    text = MAIN.read_text(encoding="utf-8")
    assert '{"error": detail, "status_code": exc.status_code}' in text, (
        "⛔ Obsluzna rutina HTTPException v main.py uz nebali do 'error'. "
        "To je ZMENA KONTRAKTU vuci telefonu: mobil hleda telo chyby v "
        "klici 'error' (odvolani_s_potvrzenim.dart). Bud vrat obal, nebo "
        "uprav mobil A tenhle test — ⛔ ale vedome, ⛔ ne mimochodem."
    )


def _rozbalovac() -> str:
    """Text souboru, kde rozbalování 409 SKUTEČNĚ žije.

    ⚖️ 22. 9. 2026 se logika přestěhovala z ``odvolani_s_potvrzenim.dart``
    do ``core/utils/server_error_message.dart`` (``konfliktniTelo``),
    protože ji potřebuje i ``describeApiError``.

    ⭐⭐ ⛔ TOHLE NENÍ „oprava červené změnou testu". Co se měří, zůstává
    **beze změny**: *mobil čte obal ``error`` a rozhoduje podle ``code``*.
    Mění se jen to, **kam se test dívá** — a přibývá tvrzení, že
    ``odvolani_s_potvrzenim.dart`` na ten rozbalovač ⭐ opravdu ukazuje.
    ⇒ Test je po téhle změně **přísnější**, ⛔ ne shovívavější.
    🪤 Přesně tohle je ta hranice: posunout měřidlo za měřenou věcí je
    v pořádku; zmenšit, co měří, ⛔ není.
    """
    return ROZBALOVAC.read_text(encoding="utf-8")


def test_rozbalovac_existuje():
    """⭐ Pozitivní kontrola — bez ní by testy níž prošly naprázdno."""
    assert ROZBALOVAC.exists(), f"⛔ Nenasel jsem {ROZBALOVAC}"


def test_mobil_cte_ten_obal_ktery_server_posila():
    """🔴 TA ROVNICE. Co server balí, to mobil musí rozbalit."""
    assert f"data['{OBAL}']" in _rozbalovac(), (
        f"⛔ Mobil necte klic '{OBAL}', do ktereho main.py bali telo chyby. "
        f"Presne tohle 15. 9. 2026 zpusobilo, ze se dialog pred odvolanim "
        f"souhlasu NEUKAZAL a clovek dostal jen 'Zmenu se nepodarilo ulozit'."
    )


def test_mobil_zvlada_i_holy_fastapi_tvar():
    """⭐ Cesta zpátky: kdyby rutina zmizela, ⛔ nesmí to appku rozbít.

    🪤 **Tenhle test byl 22. 9. FALEŠNĚ ZELENÝ.** Hledal ``data['detail']``
    v ``odvolani_s_potvrzenim.dart`` — a našel ho, jenže na řádku 368
    v ``_cernaSkrinka`` (diagnostika do logu), což je ⛔ **úplně jiná cesta**
    než rozbalování odpovědi. Po přestěhování logiky by tu tedy zůstal
    zelený nad souborem, kde rozbalovač ⛔ už vůbec není.
    ⭐⭐ *Test, který najde své slovo na jiném místě, než kam patří,
    netvrdí nic — jen se trefil do stejného řetězce.*
    """
    assert "data['detail']" in _rozbalovac(), (
        "⛔ Mobil uz nezvlada holy FastAPI tvar {'detail': …}. Kdyby nekdo "
        "obslouznou rutinu v main.py odstranil, appka by 409 opet nepoznala."
    )


def test_mobil_rozhoduje_podle_kodu_ne_podle_obalu():
    """⭐⭐ Fail-safe: rozhoduje `code`, ⛔ ne jméno obalu."""
    assert "kandidat['code'] is String" in _rozbalovac(), (
        "⛔ Rozbalovac uz nerozhoduje podle pritomnosti 'code'. Pak zalezi "
        "na poradi obalu — a to je presne ta krehkost, kterou tohle resi."
    )


def test_obrazovka_odvolani_na_rozbalovac_OPRAVDU_ukazuje():
    """🔴🔴 Řetěz musí držet až k obrazovce, ⛔ ne jen „někde v repu".

    ⭐ Bez tohohle tvrzení by testy výš prošly i tehdy, kdyby
    ``odvolani_s_potvrzenim.dart`` mělo **vlastní kopii** rozbalování —
    a *dvě různá čtení téhož těla se dřív nebo později rozejdou*.
    ⇒ Vyžaduje se **delegace**, ⛔ ne podobnost.
    """
    text = MOBIL.read_text(encoding="utf-8")
    assert "konfliktniTelo(e)" in text, (
        "⛔ Obrazovka odvolani uz nedeleguje na spolecny rozbalovac "
        "(konfliktniTelo). Bud ma vlastni kopii — a ta se rozejde — nebo "
        "rozbalovani ztratila uplne a dialog se zase neukaze."
    )


def test_kod_odmitnuti_je_na_obou_stranach_stejny():
    """🪤 Dva řetězce na dvou místech se dřív nebo později rozejdou."""
    kod = "revoke_stops_data_collection"
    router = (REPO / "backend" / "routers" / "consents.py").read_text(
        encoding="utf-8"
    )
    assert kod in router, "⛔ Server ten kod uz neposila."
    assert kod in MOBIL.read_text(encoding="utf-8"), (
        "⛔ Mobil ten kod uz nehleda."
    )


def test_mericko_umi_zcervenat():
    """⭐ Negativní kontrola: kdyby `in` bralo cokoli, testy výš nic netvrdí."""
    text = MAIN.read_text(encoding="utf-8")
    assert "tenhle_retezec_tam_urcite_neni_12345" not in text


# EOF buffer for OneDrive integrity.
# ..............................................
