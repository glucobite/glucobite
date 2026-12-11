"""⭐ POTRAVINY-BLS (1. 10. 2026) — český výběr z BLS 4.0 v katalogu potravin.

Záznam: docs/tester1/zaznamy/POTRAVINY-BLS.md. Data:
``services/data_bls/bls_4_0_cz_vyber.json`` (Bundeslebensmittelschlüssel (BLS) 4.0,
Max Rubner-Institut, CC BY 4.0 — upraveno, přeloženo).

STATICKÉ testy (bez DB). „Dnes spadne → po opravě projde": před POTRAVINY-BLS
neexistuje datový soubor, `services/bls_katalog.py`, `scripts/bls_sestav_vyber.py`
ani hledání bez diakritiky / podle synonym ⇒ všechny testy tady padají
(ImportError / FileNotFoundError / AssertionError).

    cd backend && python -m pytest --noconftest -q -p no:cacheprovider \
        tests/test_potraviny_bls_2026_10_01.py

DB testy (import, idempotence, hledání přes API): tests/test_potraviny_bls_db_2026_10_01.py
"""
from __future__ import annotations

import os
import re
from pathlib import Path

os.environ.setdefault(
    "DATABASE_URL", "postgresql+asyncpg://glucobite:glucobite@localhost:5432/glucobite_test"
)
os.environ.setdefault("JWT_SECRET_KEY", "test-secret-key-glucobite-min32chars!!")
os.environ.setdefault("ADMIN_EMAIL", "admin@glucobite.local")
os.environ.setdefault("ADMIN_PASSWORD", "TestPassword123!")
os.environ.setdefault("ENVIRONMENT", "test")

import pytest  # noqa: E402

from services import bls_katalog  # noqa: E402

BACKEND = Path(__file__).resolve().parent.parent


def _polozky() -> list[dict]:
    return bls_katalog.nacti()["polozky"]


def _podle_kodu() -> dict[str, dict]:
    return {p["kod"]: p for p in _polozky()}


# ═══════════════════════════════════════════════════════════════════════════
# Datový soubor: velikost, počet, atribuce, jedinečnost
# ═══════════════════════════════════════════════════════════════════════════

def test_datovy_soubor_je_v_repu_a_je_maly():
    assert bls_katalog.DATA_PATH.is_file()
    assert bls_katalog.DATA_PATH.stat().st_size < 1_000_000
    # ⛔ ne v backend/data/ — v kontejneru je /app/data přebitá bind-mountem ../data
    assert "data_bls" in bls_katalog.DATA_PATH.parts
    assert bls_katalog.DATA_PATH.parent.parent.name == "services"


def test_atribuce_cc_by_v_datech():
    data = bls_katalog.nacti()
    assert data["atribuce"] == (
        "Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut, CC BY 4.0 — upraveno, přeloženo")
    assert data["licence"] == "CC BY 4.0"
    assert "creativecommons.org/licenses/by/4.0" in data["licence_url"]
    assert "Max Rubner-Institut" in data["zdroj"]
    assert data["zmeny"]  # CC BY: uvést, že se data změnila
    assert bls_katalog.ATRIBUCE == data["atribuce"]


def test_pocet_polozek_rozumny():
    data = bls_katalog.nacti()
    assert 600 <= len(data["polozky"]) <= 1500
    assert data["pocet"] == len(data["polozky"])


def test_kody_a_ceske_nazvy_jsou_jedinecne():
    """Mobil deduplikuje výsledky bez EAN podle zdroj + jméno ⇒ dva BLS řádky
    stejného jména by se v appce slily do jednoho."""
    kody = [p["kod"] for p in _polozky()]
    nazvy = [p["nazev"].strip().lower() for p in _polozky()]
    assert len(set(kody)) == len(kody)
    assert len(set(nazvy)) == len(nazvy)
    assert all(re.fullmatch(r"[A-Z][0-9A-Z]{6}", k) for k in kody)


def test_kazda_polozka_ma_kategorii_confidence_a_sacharidy():
    for p in _polozky():
        assert p["nazev"] and p["kategorie"], p
        assert p["confidence"] in ("A", "B"), p
        # BLS CHO je „immer berechnet" ⇒ v BLS nikdy nechybí
        assert isinstance(p["sacharidy"], (int, float)), p
        assert isinstance(p["kcal"], (int, float)), p


def test_receptury_a_nejiste_preklady_maji_b():
    """Konvence A = laboratorní tabulka; hotová jídla (BLS „Rezeptberechnung",
    skupiny D/X/Y) a položky s nejistým překladem = B."""
    for p in _polozky():
        if p["kod"][0] in "DXY" or p.get("overit"):
            assert p["confidence"] == "B", p
        else:
            assert p["confidence"] == "A", p


def test_bezna_jidla_jsou_v_cestine():
    k = _podle_kodu()
    assert k["E608032"]["nazev"] == "Knedlík houskový (český), vařený"
    assert k["E608032"]["nazev_de"] == "Böhmische Knödel gekocht"
    assert abs(k["E608032"]["sacharidy"] - 25.33) < 0.01
    assert k["B511000"]["nazev"].startswith("Rohlík")
    assert "rohlík" in k["B511000"]["synonyma"]
    for kod in ("X981662", "X673042", "Y1A1000", "X634012", "C352032"):
        assert kod in k, kod


def test_syrovy_a_vareny_stav_je_odliseny():
    """Rýže / těstoviny / brambory: stav v názvu a syrová má víc sacharidů."""
    k = _podle_kodu()
    pary = [("C352000", "C352032"), ("E401000", "E401032"), ("C118000", "C118032"),
            ("H725100", "H730132"), ("K270000", "K270032")]
    for syrove, varene in pary:
        assert re.search(r"syrov", k[syrove]["nazev"]), k[syrove]["nazev"]
        assert re.search(r"vařen", k[varene]["nazev"]), k[varene]["nazev"]
        assert k[syrove]["sacharidy"] > k[varene]["sacharidy"]


# ═══════════════════════════════════════════════════════════════════════════
# DK11: chybí ≠ 0
# ═══════════════════════════════════════════════════════════════════════════

@pytest.mark.parametrize("vstup", ["-", "TR", "<LOD", "<LOQ", "<LOD or <LOQ", None, "", True])
def test_generator_chybejici_hodnota_je_null(vstup):
    from scripts.bls_sestav_vyber import cislo
    assert cislo(vstup) is None


def test_generator_cisla_a_skutecna_nula():
    from scripts.bls_sestav_vyber import cislo
    assert cislo(0) == 0.0 and cislo(0) is not None
    assert cislo(25.333) == 25.33
    assert cislo(272) == 272.0


def test_v_datech_jsou_null_ne_nula():
    """V BLS chybí u některých položek vláknina/tuky/bílkoviny (``-``, ``TR``,
    ``<LOD``) — v datech musí být null, ne 0."""
    nully = [p for p in _polozky()
             if any(p[k] is None for k in ("vlaknina", "tuky", "bilkoviny", "cukry"))]
    assert nully, "očekáváme aspoň pár chybějících hodnot (BLS je má)"
    k = _podle_kodu()
    assert k["H151000"]["vlaknina"] is None   # kokosová voda: BLS FIBT „-" (chybí)
    assert k["M032100"]["vlaknina"] is None   # mozzarella: BLS FIBT „<LOD"
    assert k["N310400"]["bilkoviny"] is None  # limonáda: BLS PROT625 „TR" (stopy)
    assert k["F301100"]["vlaknina"] is not None  # jahody: vláknina známá


def test_polozka_na_radek_drzi_null():
    p = {"kod": "Z000001", "nazev": "Test", "kategorie": "T", "confidence": "A",
         "kcal": 10, "sacharidy": 0, "cukry": None, "vlaknina": None,
         "bilkoviny": 1.5, "tuky": None}
    r = bls_katalog.polozka_na_radek(p)
    assert r["fiber_per_100g"] is None and r["sugar_per_100g"] is None and r["fat_per_100g"] is None
    assert r["carbs_per_100g"] == 0.0  # skutečná nula zůstává nulou
    assert r["source"] == "bls" and r["source_id"] == "bls:Z000001"
    assert r["name"] == r["name_cs"] == "Test"


def test_generator_sestav_confidence_a_duplicity():
    from scripts.bls_sestav_vyber import sestav
    xlsx = {
        "B000001": {"de": "Brot", "en": "Bread", "kcal": 250, "sacharidy": 50.0,
                    "cukry": "-", "vlaknina": "TR", "bilkoviny": 8, "tuky": 1},
        "X000001": {"de": "Gericht", "en": "Dish", "kcal": 100, "sacharidy": 10.0,
                    "cukry": 1, "vlaknina": 1, "bilkoviny": 5, "tuky": 3},
    }
    preklad = [{"kod": "B000001", "nazev": "Chléb", "kategorie": "Pečivo", "synonyma": []},
               {"kod": "X000001", "nazev": "Jídlo", "kategorie": "Hotová", "synonyma": []}]
    data = sestav(xlsx, preklad)
    a, b = data["polozky"]
    assert a["confidence"] == "A" and b["confidence"] == "B"
    assert a["cukry"] is None and a["vlaknina"] is None  # '-', 'TR' ⇒ null
    assert data["atribuce"] == bls_katalog.ATRIBUCE
    with pytest.raises(SystemExit):
        sestav(xlsx, preklad + [{"kod": "B000001", "nazev": "Jiný", "kategorie": "P"}])
    with pytest.raises(SystemExit):
        sestav(xlsx, [preklad[0], {**preklad[1], "nazev": "chléb"}])


# ═══════════════════════════════════════════════════════════════════════════
# Hledání: bez diakritiky, synonyma, pořadí
# ═══════════════════════════════════════════════════════════════════════════

def test_slozit_bez_diakritiky():
    assert bls_katalog.slozit("  Knedlík   Houskový ") == "knedlik houskovy"
    assert bls_katalog.slozit("Řízek Žluťoučký") == "rizek zlutoucky"


def test_sql_translate_odpovida_pythonu():
    """SQL `translate` musí skládat stejně jako Python (jinak „knedlik" najde
    v DB něco jiného než v synonymech)."""
    z, na = bls_katalog.SQL_DIAKRITIKA_Z, bls_katalog.SQL_DIAKRITIKA_NA
    assert len(z) == len(na)
    for a, b in zip(z, na):
        assert bls_katalog.slozit(a) == b.lower(), (a, b)
    # Všechny znaky s diakritikou, které v názvech BLS výběru jsou, SQL umí
    znaky = {c for p in _polozky() for c in p["nazev"] if ord(c) > 127}
    chybi = {c for c in znaky if bls_katalog.slozit(c) != c.lower() and c not in z}
    assert not chybi, chybi


def test_synonyma_najdou_slovosled_a_hovorove_tvary():
    sids = bls_katalog.source_ids_podle_synonym
    assert "bls:E608032" in sids("houskový knedlík")
    assert "bls:E608032" in sids("knedliky")
    assert "bls:B271000" in sids("chleba")
    assert "bls:B511000" in sids("rohlik")
    assert sids("x") == []
    # krátký dotaz jen přesnou shodou
    assert all(s.startswith("bls:") for s in sids("ry"))
    assert len(sids("ry")) < 5


def test_synonyma_bez_znacek():
    """Obecná BLS položka nesmí „unést" hledání značky: lokální výsledky jsou
    v odpovědi PŘED výsledky OFF ⇒ „snickers" by ukázal průměrnou tyčinku nad
    skutečným výrobkem. Značky proto ⛔ nejsou v synonymech."""
    znacky = {"nutella", "snickers", "mars", "twix", "kitkat", "milka", "oreo", "haribo",
              "coca cola", "pepsi", "kofola", "fanta", "sprite", "pribináček", "lučina",
              "granko", "nesquik", "becherovka", "baileys", "birell", "dvanáctka"}
    for p in _polozky():
        assert not znacky & {s.lower() for s in p["synonyma"]}, p


def test_lokalni_hledani_sql_bez_diakritiky_a_s_poradim():
    from sqlalchemy.dialects import postgresql

    from services import food_lookup_service as fls

    stmt = fls._lokalni_hledani("houskový knedlík", 15)
    sql = str(stmt.compile(dialect=postgresql.dialect()))
    assert "translate(" in sql and "lower(" in sql
    assert "CASE" in sql and "ORDER BY" in sql
    assert "public_foods.source_id IN" in sql  # synonyma BLS
    assert "LIMIT" in sql
    # původní ILIKE zůstává (OFF/seed názvy s jinou diakritikou)
    assert sql.count("ILIKE") >= 3


def test_bls_nese_priznak_bez_vlakniny():
    from models.public_food import PublicFood
    from services import food_lookup_service as fls

    assert fls._carbs_include_fiber("bls") is False
    assert fls._carbs_include_fiber("usda") is True
    assert fls._carbs_include_fiber("off") is None
    d = fls.food_to_dict(PublicFood(name="Rohlík", name_cs="Rohlík", source="bls",
                                    source_id="bls:B511000", carbs_per_100g=53.97,
                                    confidence="A"))
    assert d["carbs_include_fiber"] is False
    assert d["carbs_note"] is None
    assert d["needs_refresh"] is False
    assert d["source"] == "bls" and d["source_id"] == "bls:B511000"


# ═══════════════════════════════════════════════════════════════════════════
# Bezpečnost dávky: BLS nevstupuje nikam jinam než do katalogu potravin
# ═══════════════════════════════════════════════════════════════════════════

def test_bls_a_katalog_potravin_nikde_jinde():
    """Data katalogu (`public_foods`, BLS) smí číst jen katalog potravin —
    ⛔ ne výpočet bolusu, modely, sync… Člověk vybírá potravinu a porci."""
    povolene_bls = {"services/bls_katalog.py", "services/food_lookup_service.py",
                    "scripts/import_bls.py", "scripts/bls_sestav_vyber.py"}
    povolene_katalog = povolene_bls | {
        "routers/foods.py", "models/public_food.py", "models/__init__.py",
        "scripts/seed_food_data.py", "scripts/katalog_slite_stale.py",
        "migrations/versions/0026_public_foods.py"}
    prohledano: list[str] = []
    for koren, adresare, soubory in os.walk(BACKEND):
        # ⛔ testy, virtualenv, cache — jen produkční kód
        adresare[:] = [d for d in adresare
                       if d not in ("tests", "__pycache__", "static", "locales")
                       and not d.startswith(".")]
        for jmeno in soubory:
            if jmeno.endswith(".py"):
                _over_soubor(Path(koren) / jmeno, povolene_bls, povolene_katalog)
                prohledano.append(jmeno)
    # pojistka, že test opravdu něco prošel (bolus, sync, modely…)
    assert len(prohledano) > 100
    assert "bolus_service.py" in prohledano or any("bolus" in j for j in prohledano)


#: ⭐ U7-7 (15. 10. 2026): dohled smí z `food_lookup_service` číst JEN agregát
#: měření „nenalezeno" (`nenalezeno_prehled` — EAN / dotaz, počty, dny; ⛔ žádné
#: hodnoty potravin). Výjimka je úzká: každý řádek s `food_lookup_service` musí
#: jmenovat `nenalezeno_prehled` a `PublicFood` / `public_foods` / BLS ⛔ nesmí
#: být v souboru vůbec.
_JEN_MERENI_NENALEZENO = {"routers/admin_dashboard.py", "services/admin_dashboard_service.py"}


def _over_soubor(cesta: Path, povolene_bls: set, povolene_katalog: set) -> None:
    rel = cesta.relative_to(BACKEND).as_posix()
    text = cesta.read_text(encoding="utf-8", errors="ignore")
    if rel in _JEN_MERENI_NENALEZENO:
        assert not re.search(r"\bPublicFood\b|public_foods|bls_katalog", text), rel
        for radek in text.splitlines():
            if "food_lookup_service" in radek:
                assert "nenalezeno_prehled" in radek, (rel, radek)
        return
    if "bls_katalog" in text:
        assert rel in povolene_bls, rel
    if re.search(r"\bPublicFood\b|public_foods|food_lookup_service", text):
        assert rel in povolene_katalog, rel
