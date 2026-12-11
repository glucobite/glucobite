"""Léčba hypoglykémie v GRAMECH sacharidů — jednotná doména (2026-08-05).

PROČ TENHLE MODUL VZNIKL
------------------------
``rescue_events`` byly jediné místo v appce, které neumělo gramy. Ukládaly se
PSEUDOJEDNOTKY (``kostky`` / ``lzicky``) a report si je při každém sestavení
násobil konstantou 5 g. To má dvě vady:

1. **Nedá se to spočítat.** Kdo chce vyhodnotit kompenzaci hypoglykémie
   (kolik gramů na epizodu, ADA 15-15), potřebuje mapovací tabulku
   jednotka→gramy. Ta nikde neexistovala — žila jako jedno číslo v reportu.
2. **Ztrácí se rychlost nástupu.** Kostka cukru je **sacharóza** (disacharid,
   tělo ji musí nejdřív rozštěpit), hroznový cukr je **glukóza** (vstřebává se
   přímo). Klinicky se proto při hypoglykémii doporučuje glukóza. „2 kostky"
   a „2 glukózové tablety" tedy NEJSOU zaměnitelné údaje, ale stará doména je
   od sebe nedokázala odlišit.

Proto se doména překlápí na gramy + typ sacharidu. ``unit_type`` zůstává jako
POPISEK toho, co uživatel snědl; počítá se ale výhradně z ``carbs_grams``.

⚠️ TENHLE MODUL NEVSTUPUJE DO VÝPOČTU DÁVKY. Bolus kalkulačka
(``services/bolus_calculator_service.py``) je klinické jádro
projektu a rescue ji NEOVLIVŇUJE — viz „NÁVRH, NEIMPLEMENTOVÁNO" dole.

TŘI ÚROVNĚ DŮVĚRY V GRAMÁŽ (``carbs_source``)
---------------------------------------------
Gram jako číslo nestačí — příjemce (report, model, lékař) musí vědět, JAK
vznikl. Proto každý řádek nese původ:

* ``declared``  — uživatel gramáž POTVRDIL (opsal z obalu) nebo zadal gramy
                  přímo. Jediná hodnota, které se dá věřit na desetiny.
* ``catalog``   — z katalogové položky, ale gramáž je pořád náš PŘEDVYPLNĚNÝ
                  návrh, který uživatel neověřil. Řádová, ne přesná.
* ``estimated`` — dopočet ze staré pseudojednotky (kostky/lžičky). Nejslabší.

``catalog`` i ``estimated`` jsou ODHAD (``is_estimate()``). Report je tak
značí, model si podle nich může filtrovat.

KONVERZNÍ FAKTORY PRO HISTORII — ZDŮVODNĚNÍ
-------------------------------------------
Historické řádky (``kostky`` / ``lzicky``) se **nepřepisují**; jen se k nim
dopočte gramáž jako ``estimated``. Faktor je **5,0 g na jednotku pro obě**
pseudojednotky a je to VĚDOMĚ TOTÉŽ ČÍSLO, jaké report používal od
AUDIT-FIX 2026-07 (``export_report.RESCUE_GRAMS_PER_UNIT``). Důvody:

* **Nulová regrese.** Kdyby se historii dosadil jiný faktor, změnila by se
  zpětně čísla ve všech dřív vydaných reportech („celkem sacharidů",
  „průměr na epizodu"). Historie se má zpřístupnit, ne přepsat.
* **Je to jediný doložitelný podklad, který v repu byl** — odvozený z pravidla
  ADA 15-15 („15 g ≈ 3 kostky cukru ≈ 1 lžíce medu"), jak ho cituje report.
* **Reálná kostka je jinde** (běžné balení uvádí 3–6 g podle výrobce a tvaru)
  a lžička taky (zarovnaná ~4 g, vrchovatá ~6 g). Přesně proto je výsledek
  označený ``estimated`` a NE měřená hodnota — a proto se nový záznam pořizuje
  přes katalogovou položku s gramáží OPSANOU Z OBALU.

⚠️ Faktor NIKDY nepoužívej na nový záznam. Slouží výhradně k dopočtu historie
a k fallbacku, když uživatel katalog nemá.

PŘEDVYPLNĚNÉ NÁVRHY — CO JE A CO NENÍ DOLOŽENÉ
----------------------------------------------
Na těchhle číslech stojí léčba hypoglykémie, takže se NEVYMÝŠLEJÍ. Návrhy
v ``DEFAULT_RESCUE_ITEMS`` mají gramáž vyplněnou **jen tam, kde v repu existuje
doložitelný podklad** (= ta samá ADA konverze co u historie), a i tam je
``grams_verified=False`` → aplikace u ní musí zobrazit „ověřte na obalu".
Všude jinde je ``grams_per_unit=None`` = **povinný vstup uživatele**; položka
se bez vyplnění nedá použít k záznamu.

NÁVRH, KTERÝ ZÁMĚRNĚ NEIMPLEMENTUJI
-----------------------------------
Gramy z rescue by technicky šly přičíst do COB a tím ovlivnit doporučenou
dávku (rescue sacharidy jsou reálné sacharidy). To by ale znamenalo zásah do
bolus kalkulačky = klinického jádra projektu. **Nedělám to.**
Kdyby se to někdy dělalo, musí to projít klinickým review, protože rescue se
podává PROTI hypoglykémii — přičíst ho do COB a nabídnout na něj bolus je
potenciálně nebezpečná smyčka.
"""
from __future__ import annotations

from typing import Optional

# ── typ sacharidu = nositel RYCHLOSTI NÁSTUPU ────────────────────────────────
# Proč to ukládáme: sacharóza (kostka, med, džem) je disacharid — střevní
# sacharáza ji musí rozštěpit na glukózu+fruktózu, teprve pak stoupá glykémie.
# Glukóza (hroznový cukr, glukózové tablety) se vstřebává přímo. Stejný počet
# gramů tedy NEZNAMENÁ stejnou dobu do úpravy hypoglykémie.
CARB_TYPE_GLUCOSE = "glucose"   # glukóza / dextróza — nejrychlejší
CARB_TYPE_SUCROSE = "sucrose"   # sacharóza (řepný/třtinový cukr) — pomalejší
CARB_TYPE_MIXED = "mixed"       # směs (med, džus, džem, sladkosti)
CARB_TYPE_OTHER = "other"       # cokoliv jiného / neurčeno

VALID_CARB_TYPES = frozenset(
    {CARB_TYPE_GLUCOSE, CARB_TYPE_SUCROSE, CARB_TYPE_MIXED, CARB_TYPE_OTHER}
)

# Lidský popisek pro report (report je ASCII-only kvůli PDF pipeline).
CARB_TYPE_LABELS_ASCII = {
    CARB_TYPE_GLUCOSE: "glukoza",
    CARB_TYPE_SUCROSE: "sacharoza",
    CARB_TYPE_MIXED: "smes",
    CARB_TYPE_OTHER: "jine",
}

# ── původ gramáže ────────────────────────────────────────────────────────────
CARBS_SOURCE_DECLARED = "declared"
CARBS_SOURCE_CATALOG = "catalog"
CARBS_SOURCE_ESTIMATED = "estimated"

VALID_CARBS_SOURCES = frozenset(
    {CARBS_SOURCE_DECLARED, CARBS_SOURCE_CATALOG, CARBS_SOURCE_ESTIMATED}
)


def is_estimate(carbs_source: Optional[str]) -> bool:
    """Je gramáž ODHAD (a smí se tak prezentovat i vyhodnocovat)?

    ``declared`` = ne (uživatel potvrdil). Cokoliv jiného VČETNĚ ``None``
    = ano. ``None`` schválně padá na stranu odhadu: neznámý původ se nesmí
    tvářit jako ověřené číslo.
    """
    return carbs_source != CARBS_SOURCE_DECLARED


# ── legacy pseudojednotky ────────────────────────────────────────────────────
# Historické hodnoty ``unit_type``. Zůstávají platné navěky — staré APK je
# posílá dál a staré řádky se nepřepisují.
LEGACY_UNIT_TYPES = frozenset({"kostky", "lzicky"})

# Zdůvodnění hodnoty je v docstringu modulu (shoda s report/AUDIT-FIX 2026-07).
LEGACY_GRAMS_PER_UNIT: dict[str, float] = {
    "kostky": 5.0,
    "lzicky": 5.0,
}

# Typ sacharidu, který u legacy pseudojednotek umíme odvodit z popisku.
# ``kostky`` = kostkový cukr = sacharóza (jisté).
# ``lzicky`` = v appce vždy „lžičky medu/džemu" → med je invertní směs
# glukóza+fruktóza, džem sacharóza → ``mixed``. Nepředstírat glukózu.
LEGACY_CARB_TYPES: dict[str, str] = {
    "kostky": CARB_TYPE_SUCROSE,
    "lzicky": CARB_TYPE_MIXED,
}


def legacy_grams(unit_type: Optional[str], amount: Optional[float]) -> Optional[float]:
    """Dopočet gramů ze staré pseudojednotky. Vždy ODHAD (``estimated``).

    Vrací ``None``, když se dopočítat nedá (chybí množství nebo neznámá
    jednotka) — raději prázdno než vymyšlené číslo.
    """
    if amount is None or unit_type is None:
        return None
    factor = LEGACY_GRAMS_PER_UNIT.get(unit_type)
    if factor is None:
        return None
    return round(float(amount) * factor, 1)


def legacy_carb_type(unit_type: Optional[str]) -> Optional[str]:
    """Typ sacharidu odvozený z legacy pseudojednotky (``None`` = neznámý)."""
    if unit_type is None:
        return None
    return LEGACY_CARB_TYPES.get(unit_type)


# ── předvyplněné návrhy katalogu „Čím léčím hypoglykémii" ────────────────────
# ``grams_per_unit=None`` = POVINNÝ VSTUP UŽIVATELE. Není to opomenutí: u těchhle
# položek nemám doložitelnou gramáž a hádat ji u léčby hypoglykémie se nesmí.
# ``grams_verified=False`` u všech → i vyplněný návrh appka označí „ověřit".
#
# ``key`` je stabilní identita (upsert), ne text k zobrazení.
DEFAULT_RESCUE_ITEMS: tuple[dict, ...] = (
    {
        "key": "glucose_tablet",
        "name": "Glukózové tablety",
        "unit_label": "tableta",
        "carb_type": CARB_TYPE_GLUCOSE,
        # NEDOLOŽENO: gramáž se liší podle výrobce (různá balení mají různou
        # hmotnost i podíl glukózy). Musí opsat z obalu.
        "grams_per_unit": None,
        "grams_verified": False,
        "note": "Gramáž opište z obalu — u každé značky se liší.",
    },
    {
        "key": "dextrose_pez",
        "name": "Hroznový cukr — bonbon (např. PEZ s vitaminem C)",
        "unit_label": "bonbon",
        "carb_type": CARB_TYPE_GLUCOSE,
        # NEDOLOŽENO: hmotnost jednoho bonbonu neumím doložit.
        "grams_per_unit": None,
        "grams_verified": False,
        "note": "Gramáž opište z obalu (hmotnost balení ÷ počet kusů).",
    },
    {
        "key": "dextrose_spoon",
        "name": "Hroznový cukr — prášek, lžička",
        "unit_label": "lžička",
        "carb_type": CARB_TYPE_GLUCOSE,
        # NEDOLOŽENO: sypná hmotnost prášku na lžičku není v repu doložená.
        "grams_per_unit": None,
        "grams_verified": False,
        "note": "Zvažte odvážení jedné lžičky — hodnota se liší dle hrubosti.",
    },
    {
        "key": "sugar_cube",
        "name": "Kostka cukru",
        "unit_label": "kostka",
        "carb_type": CARB_TYPE_SUCROSE,
        # PROVIZORNÍ: 5,0 g = tentýž faktor, jakým report počítal `kostky` od
        # AUDIT-FIX 2026-07 (odvozeno z ADA 15-15: 15 g ≈ 3 kostky). Reálná
        # kostka bývá 3–6 g podle výrobce → `grams_verified=False`.
        "grams_per_unit": LEGACY_GRAMS_PER_UNIT["kostky"],
        "grams_verified": False,
        "note": "Předvyplněno 5 g dle ADA 15-15 — OVĚŘTE na balení cukru.",
    },
    {
        "key": "sugar_spoon",
        "name": "Lžička cukru",
        "unit_label": "lžička",
        "carb_type": CARB_TYPE_SUCROSE,
        # PROVIZORNÍ: viz `sugar_cube`. Zarovnaná vs. vrchovatá lžička se liší.
        "grams_per_unit": LEGACY_GRAMS_PER_UNIT["lzicky"],
        "grams_verified": False,
        "note": "Předvyplněno 5 g — zarovnaná a vrchovatá lžička se liší.",
    },
    {
        "key": "honey_jam_spoon",
        "name": "Med / džem — lžička",
        "unit_label": "lžička",
        "carb_type": CARB_TYPE_MIXED,
        # PROVIZORNÍ: 5,0 g = tentýž faktor, jakým report počítal `lzicky`.
        "grams_per_unit": LEGACY_GRAMS_PER_UNIT["lzicky"],
        "grams_verified": False,
        "note": "Předvyplněno 5 g dle ADA 15-15 — OVĚŘTE na obalu.",
    },
    {
        "key": "juice_100ml",
        "name": "Džus / slazený nápoj (100 ml)",
        "unit_label": "100 ml",
        "carb_type": CARB_TYPE_MIXED,
        # NEDOLOŽENO: obsah sacharidů na 100 ml se mezi nápoji liší násobně.
        "grams_per_unit": None,
        "grams_verified": False,
        "note": "Opište „sacharidy na 100 ml“ z nutriční tabulky.",
    },
)

# Legacy pseudojednotka → klíč návrhu, který ji nahrazuje. Používá se jen
# k nabídce v UI („tohle jste dřív zapisoval jako kostky"), NIKDY k přepisu
# historických řádků.
LEGACY_UNIT_TO_ITEM_KEY = {
    "kostky": "sugar_cube",
    "lzicky": "honey_jam_spoon",
}


def resolve_carbs_grams(
    *,
    grams_per_unit: Optional[float],
    count: Optional[float],
    grams_verified: bool,
) -> tuple[Optional[float], Optional[str]]:
    """Katalogová položka + počet kusů → (gramy, původ gramáže).

    Vrací ``(None, None)``, když položka gramáž nemá — appka pak MUSÍ chtít
    doplnit gramáž, ne dosadit nulu.
    """
    if grams_per_unit is None or count is None:
        return None, None
    grams = round(float(grams_per_unit) * float(count), 1)
    source = CARBS_SOURCE_DECLARED if grams_verified else CARBS_SOURCE_CATALOG
    return grams, source


def normalize_carb_type(value: Optional[str]) -> Optional[str]:
    """Očisti/validuj typ sacharidu. Neznámá hodnota → ``other`` (ne 422).

    Fail-open schválně: tohle je záznam LÉČBY HYPOGLYKÉMIE. Když klient pošle
    typ, který server nezná (novější APK), je nekonečně lepší uložit událost
    s ``other`` než ji odmítnout a přijít o ni.
    """
    if value is None:
        return None
    v = value.strip().lower()
    if not v:
        return None
    return v if v in VALID_CARB_TYPES else CARB_TYPE_OTHER
