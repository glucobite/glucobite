"""M261c: Bolus Calculator — Fáze 1 "Průměrový kamarád".

suggest_dose() — algoritmus z PERSONA-INSULIN-ASSISTANT.md.
Pizza efekt placeholder (M262).

AUDIT-FIX 2026-06 #2 / C7: skutečný seznam guardrailů. G8 nikdy nebyl
implementován — původní docstring sliboval "G1-G11", číslo G8 je vyřazeno
(mrtvé číslování, žádná pojistka nechybí — všechny zamýšlené kontroly
existují pod jinými čísly):
    G1  max cap (2× průměr / 2× ICR dávka)   G2  kombIOB limit (40 % TDD)
    G3  hypo HARD BLOCK pri CGM < 3.9 (C3)   G4  nízká CGM < 4.5 → ×0.8
    G5  high IOB warning (> 20 % TDD)        G6  — ODSTRANEN 2026-09-16
    G7  insufficient data                    G8  — neobsazeno (vyřazeno)
    G9  falling trend (−0.5 U + škálovaná korekce, C5)
    G10 stacking alert (2+ bolusy/60 min)    G11 disclaimer (vždy)
    G_abs_cap  absolutní strop dávky 30 U (C6; B2 2026-10)
    G_tdd40_warning  dávka nad 40 % TDD — jen UPOZORNĚNÍ, dávku nemění (B2)
    G12 porce vs. historie jídla (INCIDENT-PORTION 2026-07-31, viz níže)
    G_portion_unresolved  nelze určit velikost porce vůči katalogu
    G_carbs_catalog_mismatch  sacharidy od klienta nesedí s katalogem (jen
                          varování, dávku NEMĚNÍ)

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md, sekce 3 Fáze 1.

INCIDENT-PORTION (2026-07-31) — KOŘENOVÁ PŘÍČINA HYPOGLYKÉMIE
--------------------------------------------------------------
``portions`` z API NENÍ počet porcí — je to ``meal_events.portion_value``,
tedy ABSOLUTNÍ MNOŽSTVÍ v jednotce jídla (mobil posílá ``state.portionValue``,
viz mobile/lib/presentation/pages/quick_add/quick_add_page.dart). U jídla s
jednotkou "g" je to gramáž: 100 g müsli přišlo jako ``portions=100``.
MIDI větev z toho udělala ``meal_dose = avg_first_dose × 100 ≈ 400 U``;
guardrail G2 (kombIOB) to NÁHODOU srazil na 14,4 U, pacient si píchl 11 U
a strávil ~3 h pod 4,0 mmol/L (minimum 2,9).

Správná sémantika (shodná s ``services.dose_enrichment.resolve_meal_carbs``
a ``services.model_b_personal_data._carbs_available_for``):

    násobitel porcí = portion_value / meals.default_portion_value

U počitatelných jednotek (ks/porce/…) je ``default_portion_value`` typicky
1.0, takže se běžný případ NEMĚNÍ. U měřených jednotek (g/ml) vyjde 1.0
právě tehdy, když pacient snědl katalogovou porci.

Násobitel se ale musí uplatnit na OBOU stranách rovnice, ne jen na požadavku:
historická dávka v protokolu odpovídá porci, která se TEHDY snědla (uložená v
akci ``type="meal"``). Kdyby se přepočítal jen požadavek, kalkulačka by u
pacienta, který si 100 g müsli dlouhodobě píchá 4 U, radila 1,3 U — tedy
poddávkování na třetinu. ``_normalize_first_doses`` proto převede každou
historickou dávku na „dávku za katalogovou porci"; protokoly bez záznamu porce
se berou jako 1× katalogová porce (= původní předpoklad kalkulačky).

Dvě nezávislé vrstvy (ani jedna nesmí sama zabránit incidentu jen náhodou):
  1. správný násobitel (``_resolve_portion_multiplier``) — opravuje příčinu,
  2. G12 sanity check proti HISTORII TÉHOŽ jídla — nezávislá pojistka pro
     případ, že by rozlišení porce selhalo jinou cestou.

Třetí, neterapeutická vrstva: ``response["dose_limited"]`` — každý zásah, který
dávku ZMĚNIL, se do odpovědi propíše i s PŮVODNÍ hodnotou a hlasitým varováním
na začátku ``warnings``. 4. 7. uživatel viděl jen „14,4 U" a nic mu neřeklo, že
to je ořez ze ~400 U; ticho po capu je samo o sobě klinický nález.

INCIDENT-TICHA-UPRAVA (2026-07-31) — TICHO PLATÍ I PRO ÚPRAVY
--------------------------------------------------------------
Stejná vrstva zpočátku hlasitě mluvila jen o STROPECH. Pacient se až zpětně
dozvěděl, že mu G4 (glykémie < 4.5 mmol/L) srazilo dávku o 20 % (13,9 → 11,1 U)
— zásah byl v ``dose_limited.events``, ale nikde nebyl VIDĚT. Od téhle verze má
vlastní hlášku i každý zásah ``kind="adjustment"``, jen v mírnějším stupni
(``dose_limited.severity`` = ``"notice"`` vs. ``"critical"`` u stropů), aby
poplašná hláška o chybném vstupu neztratila váhu opakováním. Viz
``_build_dose_limited``.
"""
import functools  # B7: dekorátor `_s_iob_parametry`
import statistics as pystats
import time  # Sprint 9 FIX-3: timing for suggest() regression diagnosis
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import with_expression

from config import settings

from models.bolus_suggestion import BolusSuggestion
from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.insulin_pen_subtype import InsulinPenSubtype  # A2: per-pero IOB subtypy
# ⛔ V2c-B: `isf_estimates` (denní snímky) se pro návrh NEČTOU — vypočtený ISF
# jen přes `isf_service.odhad_isf` (viz `_nacti_vypocteny_isf`).
from models.meal_event import MealEvent  # B6: tenant-scope ověření meal_event_id
from models.meal_protocol import MealProtocol
from models.user_profile import UserProfile
# A2: serverovy IOB (exponencialni model oref0; B31.5) — autoritativni vstup misto klienta.
from services import cgm_source_priority
from services.iob_service import INSULIN_SUBTYPE_PARAMS, calculate_iob_at_time  # noqa: F401
from services.iob_service import max_dia as _iob_max_dia
# A3: kanonicky TDD sdileny s doktorskym reportem (misto lokalniho /14).
from utils.insulin_types import avg_tdd_from_daily, daily_tdd_local, uzavrene_dny
from utils.i18n import translator
from utils.logging import get_logger
from utils.time_utils import safe_zoneinfo

logger = get_logger(__name__)

#: ⭐ B7 (medicínský audit 2026-10): parametry aktivního inzulinu UŽIVATELE
#: (``services.iob_parametry.EfektivniIobParametry``) pro serverový IOB
#: (`_compute_server_iob`, `_compute_matched_iob_with_detail`). Nastavuje je
#: dekorátor :func:`_s_iob_parametry` z argumentu ``iob_parametry`` (router je
#: načte JEDNÍM dotazem přes dependency `routers.bolus_calculator`). Předává se
#: mimo podpisy funkcí — stejně jako `_BPLUS_DAVKY` — ať se nemění kontrakt
#: počtu DB dotazů (golden FakeDb) ani podpis atrap v testech.
#: ``None`` = nepředáno ⇒ hodnoty před B7 (= migrace 0101), bit po bitu.
_IOB_PARAMETRY: ContextVar[object | None] = ContextVar("gb_iob_parametry", default=None)


def _s_iob_parametry(fn):
    """⭐ B7: dekorátor pro vstupní body výpočtu (návrh k jídlu, korekce,
    potvrzení) — přijme volitelný ``iob_parametry=`` a po dobu volání ho vystaví
    v :data:`_IOB_PARAMETRY` (po návratu vrátí původní stav)."""
    @functools.wraps(fn)
    async def _obal(*args, iob_parametry=None, **kwargs):
        token = _IOB_PARAMETRY.set(iob_parametry)
        try:
            return await fn(*args, **kwargs)
        finally:
            _IOB_PARAMETRY.reset(token)
    return _obal


# AUDIT-FIX 2026-06 C6: tvrdý absolutní strop na jednorázovou doporučenou
# dávku. Relativní capy (2× průměr × porce) škálují se vstupem (validace
# povolí portions až 100) a G2 (40 % TDD) se neaplikuje při TDD=None —
# tohle je poslední backstop nezávislý na datech.
# ⭐ B2 (medicínský audit 2026-10, rozhodnutí majitele K13 kolo 7 + O1 kolo 8,
# „Limit 30 U pro jakoukoli dávku — doporučila lékařka"; implementace
# 2. 10. 2026): strop je 30 U VŽDY, bez ohledu na TDD. Dřívější
# min(20 U, 0,4×TDD) je pryč — 40 % TDD u samotné dávky je nově jen
# UPOZORNĚNÍ (`G_tdd40_warning`, dávku nemění), viz `_apply_shared_guardrails`.
ABSOLUTE_MAX_BOLUS_U = 30.0

# ⭐ B2 „dvojí kontrola": podíl průměrné denní dávky, nad kterým dávka dostane
# výrazné upozornění (⛔ nic neořezává). Stejný podíl používá strop aktivního
# inzulinu G2 (IOB + dávka), ten ale jen při aktivním inzulinu > 0 (A1).
TDD_WARNING_FRACTION = 0.4

# A1 (AUDIT-CODEX-2 2026-07): CGM starší než tolik minut se považuje za
# nečerstvou → bolus kalkulačka NEAPLIKUJE korekci závislou na CGM a označí
# návrh nízkou spolehlivostí. CGM měří po ~5 min; 15 min = 3 zmeškané body.
CGM_FRESH_MAX_AGE_MIN = 15

# A3 (AUDIT-CODEX-2 2026-07): minimalni pocet dnu S DATY, aby se TDD-odvozene
# fallbacky (Rule of 100 pro ISF, Rule of 500 pro ICR) vubec pouzily. Pod tim
# je TDD z ridkych dat klinicky nespolehlivy (napr. 2 dny za 14 -> TDD ~7x
# podhodnoceny -> ICR ~7x nadhodnoceny -> underdose), takze fallback RADSI
# nepouzijeme, nez abychom vydali divoky ICR/ISF.
MIN_TDD_DAYS_FOR_FALLBACK = 5
_TDD_WINDOW_DAYS = 14
BOLUS_SUGGESTION_TTL = timedelta(minutes=5)
IOB_REVALIDATION_TOLERANCE_U = 0.3

# GB-001 (2026-07): maximum inzulinu (U), ktery smi byt "neviditelny" pro
# server (klientske davky, ktere jeste nedorazily do serveroveho ledgeru),
# nez prestane byt serverovy IOB autoritativni. Nad prahem hrozi, ze
# server_iob < realita → mensi odecet IOB + volnejsi G2 strop → doporuceni
# dalsi davky → stacking → hypo.
#
# ⚠️ OPRAVA KOMENTARE 2026-09-16 — ⛔ CISLO SE NEMENILO.
# Drive tu stalo: "Prah 0.5 U = pod klinickou rozlisovaci schopnosti pera
# (min. bolus 0.5 U) a zaroven pod G6 floorem."
# 🪤 OBOJI uz neplati: bezne pero poda nejmene 1 U (16. 9. 2026) a G6
# floor byl tyz den odstranen. ⇒ Zduvodneni bylo nepravdive.
# ⭐ Prah 0.5 U tu ale zustava, protoze jeho SKUTECNY vyznam je jiny: je to
# hranice, pod kterou je neviditelny klientsky inzulin prilis maly na to,
# aby posunul G2 strop o klinicky vyznamnou castku. ⛔ S krokem pera
# ⛔ nema nic spolecneho — to spojeni bylo omyl v komentari.
# ❓ Jestli je 0.5 U spravna hodnota pro TENHLE ucel = otevrena otazka
#    (majitel + doktorka), ⛔ ne vec, kterou zmenim sam.
IOB_AUTHORITY_MAX_UNSEEN_U = 0.5

# AUD8-019 / NALEZ-3 (2026-07): o kolik mmol/L se smi glykemie posunout mezi
# vydanim navrhu a jeho potvrzenim, aniz by se davka musela prepocitat.
#
# KLINICKE ZDUVODNENI prahu 0.5 mmol/L:
#   * Korekcni clen je (CGM − cil) / ISF. Pri nejcitlivejsim realnem ISF,
#     s jakym kalkulacka pracuje (~1.0 mmol/L na 1 U, tj. silne inzulin-
#     rezistentni dospely), znamena 0.5 mmol/L rozdil 0.5 U; pri typickem
#     ISF 2.0 uz jen 0.25 U.
#     ⚠️ OPRAVA KOMENTARE 2026-09-16 — ⛔ CISLO SE NEMENILO. Drive tu stalo
#     "0.5 U je MINIMALNI KROK PERA a zaroven G6 floor — mensi rozdil neni
#     cim podat." 🪤 Obe tvrzeni byla nepravdiva (pero poda nejmene 1 U;
#     G6 floor odstranen tyz den). ⭐ Argument sam ale drzi i BEZ nich —
#     nese ho odrazka nize o sumu CGM, ⛔ ne krok pera.
#   * 0.5 mmol/L je pod analytickym sumem CGM (MARD ~9 % → pri 8 mmol/L
#     ~0.7 mmol/L). Prisnejsi prah by tedy blokoval na sumu senzoru, ne na
#     zmene stavu pacienta.
#   * Za 5 minut (TTL navrhu) se pri "stable" trendu (< 0.05 mmol/L/min)
#     glykemie posune max. o ~0.25 mmol/L — bezny prubeh se do prahu vejde,
#     rychly propad/vzestup uz ne.
# Prah je ZAMERNE hodne pod tolerance IOB prepoctenou na glykemii, aby
# rozhodovala klinika, ne zaokrouhlovani.
CGM_REVALIDATION_TOLERANCE_MMOL = 0.5

# Hranice, na kterych kalkulacka MENI CHOVANI (G3 hypo hard block < 3.9,
# G4 nizka glykemie < 4.5 → davka ×0.8). Prekroceni kterekoli z nich je
# materialni zmena BEZ OHLEDU na velikost kroku: navrh spocteny pri 4.6
# nema G4, pri 4.4 uz ano, i kdyz je rozdil jen 0.2 mmol/L.
_CGM_DECISION_THRESHOLDS = (3.9, 4.5)


# ── INCIDENT-PORTION (2026-07-31): sémantika porce + sanity check ───────────
#
# G12 — MEZ „ŘÁDOVĚ MIMO HISTORII TÉHOŽ JÍDLA".
#
# KLINICKÉ ZDŮVODNĚNÍ PRAHU (proč právě 3× historické maximum + 2 U):
#   * MIDI průměr je postavený JEN z ÚSPĚŠNÝCH protokolů TÉHOŽ jídla, takže
#     `max(first_doses)` je největší dávka, která u tohoto jídla PROKAZATELNĚ
#     dopadla dobře. Cokoli nad ní je extrapolace mimo doložená data.
#   * Legitimní důvod jít nad historii je v praxi jediný: pacient snědl větší
#     porci. Dvojitá porce (2×) je běžná, trojitá už je krajní mez toho, co
#     člověk sní na jedno posezení. Faktor 3 tedy legitimní variabilitu
#     POKRÝVÁ a přitom bezpečně chytí chybu jednotky, která je vždy řádová
#     (100 g vs. 1 porce = 100×, 300 g = 300×).
#   * Klinická asymetrie: 3× nadhodnocená dávka rychlého analoga je u dospělého
#     s DM1 typicky 8–30 U navíc, tj. pokles o desítky mmol/L — těžká
#     hypoglykémie s rizikem křečí/bezvědomí. Opačná chyba (nenavrhnout nic a
#     nechat pacienta dávku spočítat ručně) vede k přechodné hyperglykémii,
#     která je nesrovnatelně méně nebezpečná. Proto fail-closed: při
#     pochybnosti NENAVRHOVAT.
#   * Absolutní přídavek 2 U ošetřuje malé dávky, kde by poměr 3× byl v šumu
#     pera: u historie 0,5 U je 3× jen 1,5 U, což by blokovalo i klinicky
#     nevýznamný rozdíl. 2 U je zhruba korekce ~4 mmol/L při typickém ISF 2.
#   * Práh je ZÁMĚRNĚ NAD guardrailem G1 (2× průměr): G1 dávku ořezává (tiše
#     pokračuje), G12 ji ODMÍTÁ vydat. Když se spustí G12, není to „moc velká
#     dávka", ale „nedůvěryhodný vstup".
MEAL_DOSE_HISTORY_FACTOR = 3.0
MEAL_DOSE_HISTORY_ABS_MARGIN_U = 2.0

# G12 se aktivuje AŽ od tolika historických prvních dávek téhož jídla. Pod tím
# je „historie" jedno dvě čísla — z nich by se dal odvodit falešně těsný strop a
# legitimní větší porce by se blokovala. Pod prahem platí dosavadní capy (G1 2×
# průměr, G2 kombIOB, G_abs 30 U — do B2 20 U), tj. chování BEZE ZMĚNY. Hodnota 3 je shodná
# s minimem, které kalkulačka vyžaduje pro MIDI větev vůbec (G7).
MEAL_DOSE_HISTORY_MIN_SAMPLES = 3

# ⭐ K5-3 (rozhodnutí majitele, nahrazuje D004; V2b-A1 25. 9. 2026):
# od kolika ÚSPĚŠNÝCH PODÁNÍ (jídla s vlastní dávkou, ⛔ ne řádků
# meal_protocols) je návrh „Z historie" předvybraný (`primary_source=midi`).
# Pod tímhle číslem je předvybraný „Z gramů" (ICR) a návrh z historie se
# posílá DÁL, jen s `informativni=True` — ⭐ obě záložky zůstávají.
# Majitel: *„appka navrhuje jak na základě sacharidů, tak na základě
# historie, ty si můžeš překliknout"*.
MIDI_PREDVYBER_MIN_PODANI = 3

# INCIDENT-PORTION #3: guardraily, které dávku ORŽÍZLY (na rozdíl od G4, který
# ji klinicky upravuje). ⛔ G6 („zvedá na minimální krok pera") tu dřív byl
# jmenován jako protipól — ⭐ 16. 9. 2026 byl ODSTRANĚN, viz jeho komentář níž.
# Jen tyhle
# spouštějí NEJVYŠŠÍ stupeň varování „bylo sraženo z X na Y — zkontroluj porci".
#
# INCIDENT-TICHA-UPRAVA (2026-07-31): stupeň „cap" ale NENÍ jediný, který se
# musí ukázat. Pacient si sám všiml až zpětně, že mu G4 (glykémie < 4.5) vzalo
# z dávky 20 % — v odpovědi to bylo zaznamenané, ale nikde to nebylo VIDĚT.
# Nově má hlasitou hlášku i každý zásah typu `kind="adjustment"` (viz
# `_build_dose_limited`), jen v mírnějším stupni „notice".
_CAP_GUARDRAILS = frozenset({
    "G1_max_dose_cap", "G2_kombiob_limit", "G_abs_cap",
})

# Když katalogovou porci NELZE ověřit (jídlo smazané z katalogu, starý klient),
# smí se `portions` použít jako počet porcí jen do této meze. Nad ní už jde
# téměř jistě o absolutní množství (gramáž), ne o počet porcí — 10 porcí
# jednoho jídla na jedno jídlo nikdo nesní.
MAX_UNRESOLVED_PORTIONS = 10.0

# INCIDENT-PORTION #5 (2026-07-31): kolikrát smí být snědená porce větší než
# KATALOGOVÁ, aby se z historie ještě dala odvodit dávka.
#
# Proč vůbec: schéma zná jen holé číslo, ne jednotku ani velikost běžné porce,
# takže jeho strop musí zůstat na úrovni úložiště (2000 = strop
# meal_events.portion_value), jinak by blokoval gramáž — „Chocolate
# 300 g" končila na 422. Skutečnou sémantiku ale server ZNÁ (katalog), takže
# nebezpečný vstup se dá poznat přesně tam, kde na něm záleží: podle POMĚRU.
#
# Proč zrovna 20×:
#   * chyba, která vyrobila incident 4. 7., je vždy ŘÁDOVÁ — gramáž čtená jako
#     počet porcí dá 50–300× (100 g při porci 1 = 100×). 20× tuhle třídu chyb
#     spolehlivě chytí.
#   * naopak reálné jedno jídlo se do 20× běžné porce vejde s obrovskou
#     rezervou: i u nejmenší položky v katalogu (10 g) je 20× = 200 g, u 100 g
#     položky 2 kg. Blokovat legitimní vstup je taky klinická chyba — uživatel
#     si na hlášku zvykne a přestane ji číst.
#   * mez NEBRÁNÍ výpočtu ze sacharidů: při překročení se jen nepoužije MIDI
#     větev (násobení historické dávky). ICR větev počítá z `carbs_grams`, které
#     mají VLASTNÍ, nezávislý strop (per-user 500 / absolutní 2000 g), takže
#     uživatel dostane správnou dávku, ne jen chybu.
PORTION_MULTIPLIER_MAX = 20.0

# Jednotky, ve kterých je `portion_value` POČITATELNÝ POČET KUSŮ (výchozí
# katalogová hodnota bývá 1.0 → násobitel == portions, tj. chování BEZE ZMĚNY).
_COUNTABLE_PORTION_UNITS = frozenset({
    "ks", "kus", "kusy", "kusu", "kusů",
    "porce", "porci", "porcí", "porce.",
    "kostka", "kostky", "kosticka", "kostička", "kosticky", "kostičky",
    "plechovka", "plechovky",
    "baleni", "balení",
    "tableta", "tablety", "tabletka", "tabletky",
    "krajic", "krajíc", "krajice", "krajíce",
    "platek", "plátek", "platky", "plátky",
    "lzice", "lžíce", "lzicka", "lžička",
    "sklenice", "hrnek", "kelimek", "kelímek", "miska",
    "kus/ks",
})

# Jednotky, ve kterých je `portion_value` MĚŘENÉ MNOŽSTVÍ. Tady se s dávkou
# NIKDY nesmí násobit přímo — 100 „g" není 100 porcí.
_MEASURED_PORTION_UNITS = frozenset({
    "g", "gram", "gramy", "gramu", "gramů", "kg",
    "ml", "mililitr", "mililitry", "l", "litr", "litry", "dl",
})


def _normalize_portion_unit(unit: str | None) -> str | None:
    """Normalizace jednotky pro POROVNÁNÍ (ne pro zobrazení)."""
    if not isinstance(unit, str):
        return None
    normalized = unit.strip().lower().rstrip(".")
    return normalized or None


def _is_finite_positive(value) -> bool:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return False
    return number > 0 and number == number and number not in (
        float("inf"), float("-inf")
    )


def _je_presna_nula(value) -> bool:
    """C05 / Q5 A (2026-09-25): je čistá potřeba „přesná nula“?

    ⭐ Rozhodnutí majitele: *„přesná nula = ‚0 U, další inzulin není
    potřeba‘ v obou výpočtech, bez výzvy k jídlu; záporný výsledek ⇒ výzva
    jako dnes.“*

    Přesná nula = −0,05 < x < +0,05 — tedy všechno, co se na 0,1 U
    zaokrouhlí na nulu, **včetně −0,0**. 🪤 `round(2.0 + -1.1 + -0.9, 1)`
    je −0,0; `-0.0 < 0` je False, ale `-0.0 <= 0` je True ⇒ bez téhle funkce
    by o „sněz 5 g“ rozhodoval znak plovoucí nuly.
    ⛔ Nemění žádné číslo dávky — jen rozhoduje, KTEROU odpověď (0 U vs.
    výzva k jídlu) dostane výsledek, který už je spočítaný.
    """
    try:
        x = float(value)
    except (TypeError, ValueError):
        return False
    return -0.05 < x < 0.05


def _resolve_portion_multiplier(
    *,
    portions: float,
    portion_unit: str | None = None,
    catalog_portion_unit: str | None = None,
    catalog_portion_value: float | None = None,
) -> tuple[float | None, str]:
    """INCIDENT-PORTION: kolikrát KATALOGOVOU PORCI pacient snědl.

    ``portions`` == ``meal_events.portion_value`` == absolutní množství v
    ``portion_unit``. Násobitel MIDI dávky je proto poměr k porci, ke které
    se katalog (a tím i historické dávky) vztahuje:

        násobitel = portion_value / meals.default_portion_value

    Vrací ``(násobitel | None, důvod)``. ``None`` = NELZE bezpečně určit →
    volající NESMÍ vydat MIDI dávku (fail-closed).

    Ošetřené hraniční případy:
      * chybějící / neplatný ``portions``            → None ("invalid_portions")
      * jednotka requestu ≠ jednotka katalogu        → None ("unit_mismatch")
        (poměr dvou různých jednotek nemá význam; mobil posílá jednotku
        jídla, takže neshoda znamená rozjetá data mezi klientem a serverem)
      * poměr > PORTION_MULTIPLIER_MAX               → None ("portion_over_catalog_multiple")
        (INCIDENT-PORTION #5: schéma pouští absolutní množství až 2000, protože
        neumí rozlišit gramy od porcí; tady už katalog známe, takže se hlídá
        POMĚR — 300 g při porci 300 g projde, 300 „ks" při porci 1 ks ne)
      * katalog chybí / ``default_portion_value`` <= 0 nebo NULL:
          - měřená jednotka (g/ml/…)                 → None ("measured_unit_without_catalog")
          - ``portions`` > MAX_UNRESOLVED_PORTIONS   → None ("unresolved_large_portions")
          - jinak (počitatelná / neznámá jednotka)   → portions ("legacy_no_catalog"),
            tj. PŮVODNÍ chování pro běžné „1 ks / 2 porce"
    """
    if not _is_finite_positive(portions):
        return None, "invalid_portions"
    portions = float(portions)

    request_unit = _normalize_portion_unit(portion_unit)
    catalog_unit = _normalize_portion_unit(catalog_portion_unit)

    if _is_finite_positive(catalog_portion_value):
        # Jednotku porovnáváme jen když ji známe z OBOU stran. Mobil dnes
        # `portion_unit` neposílá (None) — pak je katalog jediný zdroj pravdy
        # a poměr je platný (klient bere jednotku z TÉHOŽ jídla).
        if request_unit is not None and catalog_unit is not None and request_unit != catalog_unit:
            return None, "unit_mismatch"
        multiplier = portions / float(catalog_portion_value)
        # INCIDENT-PORTION #5: fail-closed strop na POMĚR (viz
        # PORTION_MULTIPLIER_MAX). Tohle je vrstva, která dovoluje mít v
        # schématu volnou absolutní mez pro gramáž, aniž by se otevřela cesta
        # zpět k „100 g = 100× dávka".
        if multiplier > PORTION_MULTIPLIER_MAX:
            return None, "portion_over_catalog_multiple"
        return multiplier, "catalog"

    # ── katalog není k dispozici ──────────────────────────────
    if request_unit is not None and request_unit in _MEASURED_PORTION_UNITS:
        return None, "measured_unit_without_catalog"
    if catalog_unit is not None and catalog_unit in _MEASURED_PORTION_UNITS:
        return None, "measured_unit_without_catalog"
    if portions > MAX_UNRESOLVED_PORTIONS:
        return None, "unresolved_large_portions"
    return portions, "legacy_no_catalog"


def _protocol_portion_value(protocol) -> float | None:
    """Velikost porce, PŘI KTERÉ historická dávka vznikla.

    ``meal_protocols.actions`` obsahuje akci ``{"type": "meal", "portions": …}``
    (services.meal_protocol_service). Klíč se jmenuje „portions", ale nese
    ``meal_events.portion_value`` — tedy ABSOLUTNÍ množství, stejně jako
    ``portions`` na vstupu API. Právě tahle shoda umožňuje historii a požadavek
    porovnat. ``None`` = protokol údaj nenese (starší zápis) nebo je nesmyslný.
    """
    for action in (getattr(protocol, "actions", None) or []):
        if action.get("type") != "meal":
            continue
        value = action.get("portions")
        return float(value) if _is_finite_positive(value) else None
    return None


def _normalize_first_doses(
    first_doses, protocol_portions, catalog_portion_value: float | None,
) -> list[float]:
    """Převede historické dávky na „dávku za KATALOGOVOU porci".

        normalizovaná_i = dávka_i × default_portion_value / porce_i

    Protokol bez zaznamenané porce se bere jako 1× katalogová porce
    (= dosavadní předpoklad kalkulačky), takže se pro něj nic nemění.
    Bez katalogu (``default_portion_value`` chybí) se referencí stává 1.0,
    což u počitatelných jednotek dává PŘESNĚ původní čísla.

    POZOR na kombinaci se ``portion_multiplier``: obojí musí vycházet ze
    STEJNÉ reference (``catalog_portion_value``), jinak by se dávka škálovala
    dvakrát. Proto je reference parametrem, ne konstantou.
    """
    reference = (
        float(catalog_portion_value)
        if _is_finite_positive(catalog_portion_value) else 1.0
    )
    normalized: list[float] = []
    for dose, portion in zip(first_doses, protocol_portions):
        try:
            dose_f = float(dose)
        except (TypeError, ValueError):
            dose_f = 0.0
        if _is_finite_positive(portion):
            normalized.append(dose_f * reference / float(portion))
        else:
            normalized.append(dose_f)
    return normalized


def _history_dose_limit(first_doses) -> float | None:
    """G12: horní mez jídelní dávky odvozená z HISTORIE TÉHOŽ jídla.

    ``None`` = historie je příliš malá na to, aby se z ní dala mez odvodit →
    G12 se NEUPLATNÍ a platí dosavadní capy (chování beze změny).

    Referencí je ``max(first_doses)``, ne medián:
      * ``first_doses`` pocházejí VÝHRADNĚ z ÚSPĚŠNÝCH, vyhodnocených protokolů
        (``success == True``), takže maximum je z definice největší dávka, která
        u tohoto jídla PROKAZATELNĚ dopadla dobře — ne outlier „co se stalo".
      * Medián by u jídla, které pacient jí v různě velkých porcích (rozdělení
        s dlouhým chvostem), blokoval i dávku, kterou si historicky bezpečně
        píchl. To je klinicky horší chyba než propuštění 3× mediánu: kalkulačka,
        která odmítá legitimní vstupy, si vypěstuje reflex „to je zase ta hláška".
      * Chyba jednotky je vždy ŘÁDOVÁ (100 g vs. 1 porce = 100×), takže i
        volnější referencí projde jen zlomek jejího rozsahu.
    """
    doses = [float(d) for d in first_doses if _is_finite_positive(d)]
    if len(doses) < MEAL_DOSE_HISTORY_MIN_SAMPLES:
        return None
    return max(doses) * MEAL_DOSE_HISTORY_FACTOR + MEAL_DOSE_HISTORY_ABS_MARGIN_U


def _record_limit(
    limits: list[dict] | None, guardrail: str, *, kind: str,
    before: float, after: float, limit: float | None = None,
) -> None:
    """INCIDENT-PORTION #3: strukturovaný záznam „dávka se změnila guardrailem".

    Bez něj se do UI dostane jen výsledné číslo (14,4 U) a informace, že bylo
    sraženo ze 400 U, zůstane v textovém varování mezi ostatními hláškami.

    ⭐ B2: ``kind="warning"`` = upozornění bez změny dávky (from == to);
    ``limit`` (volitelné) = hranice, ke které se upozornění vztahuje
    (40 % TDD) — jde do události jako ``limit_u``.
    """
    if limits is None:
        return
    event = {
        "guardrail": guardrail,
        "kind": kind,               # "cap" | "adjustment" | "floor" | "warning"
        "from_u": round(float(before), 1),
        "to_u": round(float(after), 1),
    }
    if limit is not None:
        event["limit_u"] = round(float(limit), 1)
    limits.append(event)


def _guardrail_text(tr, guardrail: str, *prefixes: str) -> str:
    """První existující překlad z ``{prefix}{guardrail}`` (fail-safe).

    Chybějící text NESMÍ shodit doporučení dávky: ``Translator`` na neznámý
    klíč vyhazuje ``KeyError`` a bez tohohle fallbacku by přidání nového
    guardrailu bez doplněného textu udělalo z varování HTTP 500 — tedy přesně
    ten scénář „radši nic neřeknu", kvůli kterému tahle vrstva vznikla.
    """
    for prefix in prefixes:
        try:
            return tr(f"{prefix}{guardrail}")
        except KeyError:
            continue
    return guardrail


def _build_adjustment_message(
    adjustments: list[dict], tr, *, pred_stropem_iob: bool = False,
) -> str:
    """Hlasitá EDUKAČNÍ hláška pro zásah typu ``adjustment`` (dnes G4).

    Čísla se berou z ŘETĚZU úprav (``from_u`` první → ``to_u`` poslední), ne z
    celkového ``original``/``final``: uživatele zajímá přesně to, co mu vzala
    TAHLE pojistka. Celkové hodnoty stejně nese ``dose_limited`` payload i
    (v případě stropu) druhá hláška.

    ⭐ OPR-1 bod 5 (NOC-B2-01, B2.1): ``pred_stropem_iob`` = v řetězu potom
    zasáhl strop aktivního inzulinu (G2). Čísla „X U → Y U" by pak prozradila
    mezivýsledek PŘED stropem (číslo bez stropu má být vidět až po klepnutí
    „Ukázat spočtenou dávku") ⇒ věta jen s důvodem a popiskem („−20 %").
    Bez G2 beze změny. ⛔ Dávka ani payload se nemění.
    """
    from_u = float(adjustments[0]["from_u"])
    to_u = float(adjustments[-1]["to_u"])
    seen: list[str] = []
    for event in adjustments:
        if event["guardrail"] not in seen:
            seen.append(event["guardrail"])
    reasons = " ".join(
        _guardrail_text(tr, code, "bolus.adjust_reason.", "bolus.limit.")
        for code in seen
    )
    if pred_stropem_iob:
        labels = ", ".join(_guardrail_text(tr, code, "bolus.limit.") for code in seen)
        key = (
            "bolus.dose_adjusted_pred_stropem.v1" if to_u < from_u
            else "bolus.dose_adjusted_up_pred_stropem.v1"
        )
        return tr(key, labels=labels, reasons=reasons)
    # Rozdíl se hlásí v JEDNOTKÁCH, ne v procentech: dávka se zaokrouhluje na
    # 0.1 U, takže "×0.8" vyjde po zaokrouhlení klidně jako 19 % nebo 21 % a
    # hláška by si protiřečila s edukačním textem, který mluví o 20 %.
    # Jednotky jsou navíc to, co si pacient reálně píchá.
    delta = abs(from_u - to_u)
    key = (
        "bolus.dose_adjusted.v1" if to_u < from_u
        else "bolus.dose_adjusted_up.v1"
    )
    return tr(key, original=from_u, final=to_u, delta=delta, reasons=reasons)


def _build_dose_limited(
    limits: list[dict], *, original: float | None, final: float | None,
    locale: str | None = None,
) -> tuple[dict, str | None]:
    """Sestaví ``response["dose_limited"]`` + hlasité varování pro uživatele.

    Vrací ``(payload, warning_or_None)``. Varování vzniká pro KAŽDÝ zásah,
    který dávku ZMĚNIL — ale ve DVOU stupních závažnosti (``severity``):

    * ``"critical"`` — zasáhl skutečný STROP (``_CAP_GUARDRAILS``). Strop je
      poslední pojistka, ne výpočet; když se spustí, je to zpravidla příznak
      chybného VSTUPU (špatná porce/jednotka) a výsledné číslo neznamená
      „tolik si píchni". Text proto vyzývá ke kontrole zadání.
    * ``"notice"`` — dávku změnila klinická ÚPRAVA (``kind == "adjustment"``,
      dnes jen G4 = glykémie pod 4.5 → ×0.8). Výpočet funguje, jak má, ale
      uživatel MUSÍ vidět, že dostal jiné číslo, než by vyšlo z jídla, a
      hlavně PROČ.
    * ``"warning"`` — ⭐ B2 (2026-10): dávka je nad 40 % průměrné denní dávky.
      Dávka se NEMĚNÍ (``changed`` zůstává False), ale box je stejně výrazný
      jako u stropu („zkontroluj porci a jednotku, appka dávku nesnížila").
      Nové pole ``warned``; text jde i do ``warnings`` (starší APK).

    INCIDENT-TICHA-UPRAVA (2026-07-31): do téhle verze se hláška skládala JEN
    pro capy. G4 se sice zaznamenalo do ``events``, ale nikde se nezvýraznilo —
    pacient se o 20% snížení dozvěděl až zpětně z dat. Ticho po zásahu je
    stejný klinický nález jako ticho po capu (viz docstring modulu).

    Proč DVA stupně a ne jeden: kdyby úprava mluvila stejně poplašně jako
    strop („zkontroluj porci, než si píchneš"), viděl by ji uživatel při každé
    nižší glykémii, tedy běžně několikrát týdně. Varování, které chodí pořád,
    přestane být varováním — a zlhostejnělo by i pro capy, kde jde o řádovou
    chybu vstupu. Odstupňování drží obojí VIDITELNÉ (obě hlášky jdou na
    začátek ``warnings`` a nesou konkrétní čísla), ale jen jedno z nich
    poplašné.
    """
    tr = translator(locale)
    caps = [e for e in limits if e["guardrail"] in _CAP_GUARDRAILS]
    # Jen zásahy, které dávku SKUTEČNĚ změnily — zaznamenaný no-op by uživateli
    # nic neřekl a jen by rozředil hlášky.
    adjustments = [
        e for e in limits
        if e.get("kind") == "adjustment" and e["to_u"] != e["from_u"]
    ]
    # ⭐ B2 „dvojí kontrola" (O1): upozornění 40 % TDD — dávku NEMĚNÍ, ale
    # musí být vidět stejně výrazně (oranžový box, NOC-OTAZKY B5). Platí jen
    # poslední záznam (po G_abs) a jen když výsledná dávka pořád je nad
    # hranicí (po G2 být nemůže — G2 stahuje pod 40 % TDD).
    warns = [e for e in limits if e.get("kind") == "warning"]
    warn = warns[-1] if warns else None
    payload = {
        "limited": bool(caps),          # zasáhl STROP (beze změny sémantiky)
        "adjusted": bool(adjustments),  # zasáhla klinická ÚPRAVA (G4)
        # ⭐ B2: zasáhlo UPOZORNĚNÍ bez změny dávky (40 % TDD).
        "warned": warn is not None,
        "changed": bool(caps or adjustments),
        # Pořadí závažnosti: strop > upozornění 40 % > úprava G4 > nic.
        "severity": (
            "critical" if caps
            else ("warning" if warn is not None
                  else ("notice" if adjustments else "none"))
        ),
        "original_dose": round(float(original), 1) if original is not None else None,
        "final_dose": round(float(final), 1) if final is not None else None,
        "events": list(limits),
    }
    messages: list[str] = []
    if caps and original is not None and final is not None:
        if {e["guardrail"] for e in caps} == {"G2_kombiob_limit"}:
            # ⭐ O80 → b (majitel 26. 9. 2026 „otazky V2c dle doporuceni"):
            # zasáhl JEN strop aktivního inzulinu (G2) ⇒ příčinou je aktivní
            # inzulin, ne špatně zadaná porce / jednotka. Box zůstává
            # (severity critical, INCIDENT-TICHA-UPRAVA — nic neztišit), jen
            # přestane tvrdit nepravdivou příčinu (DK11). Čísla „bez stropu"
            # nese vedle `iob_strop` (O30 A).
            # ⭐ V2c-OPRAVY-2 S2 (majitel 26. 9. 2026 „souhlasim pokracuj"):
            # „z X U" = vstup do stropu G2 (`from_u` jeho události), ne dávka
            # před G4 — jinak by text připsal stropu i 20% úpravu G4
            # (3,0 → G4 2,4 → G2 1,0 ⇒ „z 2,4 U na 1,0 U"). Jen text;
            # `original_dose` v payloadu beze změny.
            # ⭐ B2.1 (O7, kolo 9): číslo BEZ stropu z výchozího textu PRYČ —
            # uživatel ho uvidí jen po vědomém klepnutí „Ukázat spočtenou
            # dávku" (mobil bere `iob_strop.davka_bez_stropu`, payload
            # `original_dose` zůstává). Box dál říká, ŽE dávku něco změnilo.
            messages.append(tr(
                "bolus.dose_limited.iob_strop", final=float(final),
            ))
        else:
            labels = ", ".join(
                _guardrail_text(tr, e["guardrail"], "bolus.limit.") for e in caps
            )
            if any(e["guardrail"] == "G2_kombiob_limit" for e in caps):
                # ⭐ R8 (OPR-2, K1, 3. 10. 2026): řetěz stropů se stropem
                # aktivního inzulinu (G1 + G2, příp. + G_abs) ⇒ věta ⛔ bez
                # „z X U" (B2.1: číslo před stropy jen po klepnutí).
                # `original_dose` v payloadu beze změny.
                messages.append(tr(
                    "bolus.dose_limited.bez_puvodni",
                    final=float(final), labels=labels,
                ))
            else:
                messages.append(tr(
                    "bolus.dose_limited.v1",
                    original=float(original), final=float(final), labels=labels,
                ))
    if (warn is not None and final is not None
            and float(final) > float(warn.get("limit_u") or 0.0)):
        # ⭐ B2: „⚠️ 18,0 U je víc než 40 % tvé průměrné denní dávky
        # (16,0 U). Zkontroluj porci a jednotku. Appka dávku nesnížila."
        messages.append(tr(
            "bolus.tdd40_warning",
            dose=float(final), limit=float(warn.get("limit_u") or 0.0),
        ))
    elif warn is not None:
        # Výsledná dávka hranici nepřekračuje (nemělo by nastat) ⇒ bez boxu.
        payload["warned"] = False
        payload["severity"] = (
            "critical" if caps else ("notice" if adjustments else "none")
        )
    if adjustments:
        # POŘADÍ: strop první (větší závažnost), úprava druhá.
        # ⭐ OPR-1 bod 5 (NOC-B2-01): zasáhl-li potom G2, věta bez čísel.
        messages.append(_build_adjustment_message(
            adjustments, tr,
            pred_stropem_iob=any(
                e["guardrail"] == "G2_kombiob_limit" for e in limits),
        ))
    if not messages:
        payload["message"] = None
        return payload, None
    message = "\n\n".join(messages)
    payload["message"] = message
    return payload, message


def _upozorneni_tdd40_zalozky(
    limits: list[dict], final: float | None, tr,
) -> str | None:
    """⭐ OPR-1 bod 7 (NOC-B2-02): upozornění 40 % TDD pro VEDLEJŠÍ záložku.

    Stejná logika jako hlavní návrh v `_build_dose_limited` (poslední záznam
    ``kind="warning"`` z `_apply_shared_guardrails` + výsledná dávka pořád
    nad hranicí ⇒ `bolus.tdd40_warning`). None = upozornění neplatí (pole se
    do odpovědi nepřidá). ⛔ Jen text — dávku nemění.
    """
    warns = [e for e in (limits or []) if e.get("kind") == "warning"]
    if not warns or final is None:
        return None
    limit = float(warns[-1].get("limit_u") or 0.0)
    if float(final) > limit:
        return tr("bolus.tdd40_warning", dose=float(final), limit=limit)
    return None


_EMPTY_DOSE_LIMITED = {
    "limited": False, "adjusted": False, "warned": False, "changed": False,
    "severity": "none", "original_dose": None, "final_dose": None,
    "events": [], "message": None,
}


def _cgm_materially_changed(suggestion_cgm: float, latest_cgm: float) -> bool:
    """AUD8-019 / NALEZ-3: zmenila se glykemie tak, ze navrh uz neplati?

    True, kdyz (a) rozdil presahne CGM_REVALIDATION_TOLERANCE_MMOL, NEBO
    (b) nova hodnota lezi na druhe strane nektere rozhodovaci hranice
    kalkulacky (3.9 / 4.5) — v obou smerech, protoze v obou pripadech by
    guardraily vydaly JINOU davku.

    ``round(..., 3)`` je nutny: 8.5 − 8.0 dava 0.5000000000000004 a bez
    zaokrouhleni by prah 0.5 nikdy nesel trefit presne (stejna trida chyby
    jako u IOB_REVALIDATION_TOLERANCE_U, kde 1.8 − 1.5 = 0.30000000000000004).
    """
    if round(abs(latest_cgm - suggestion_cgm), 3) > CGM_REVALIDATION_TOLERANCE_MMOL:
        return True
    for threshold in _CGM_DECISION_THRESHOLDS:
        if (suggestion_cgm < threshold) != (latest_cgm < threshold):
            return True
    return False


def _is_cgm_stale(
    cgm_fresh: bool | None, cgm_ts: datetime | None, now: datetime
) -> bool:
    """A1: je aktualni CGM prilis stara/nejista, aby se z ni pocitala korekce?

    Stale (degradovat), kdyz:
      - klient vyslovne oznaci not-fresh (cgm_fresh is False), NEBO
      - timestamp je starsi nez ~15 min, NEBO
      - nemame ZADNOU informaci o cerstvosti (oba vstupy chybi).
    Fresh jen kdyz to lze POZITIVNE potvrdit (cerstvy timestamp nebo explicitni
    priznak) — bezpecny default je "stale"."""
    if cgm_fresh is False:
        return True
    if cgm_ts is not None:
        if cgm_ts.tzinfo is None:  # defenzivne; AwareDatetime by mel byt aware
            cgm_ts = cgm_ts.replace(tzinfo=timezone.utc)
        age_min = (now - cgm_ts).total_seconds() / 60.0
        return age_min < 0 or age_min > CGM_FRESH_MAX_AGE_MIN
    # Bez timestampu:
    if cgm_fresh is True:
        return False  # klient pozitivne tvrdi cerstvost
    return True  # oba chybi -> nelze potvrdit -> stale (bezpecne)


def _reconcile_iob_authority(
    client_iob: float,
    server_iob: float,
    client_unsynced_iob: float | None,
    client_dose_count_5h: int | None,
    client_max_dose_ts: datetime | None,
) -> tuple[float, bool, str | None]:
    """GB-001 (2026-07) + AUD7-003 (audit #7): fail-closed reconciliace IOB
    autority mobil<->server.

    Server IOB je autoritativni JEN kdyz je duvod verit, ze serverovy ledger
    obsahuje vsechny nedavne davky. Vyhodnocuji se SOUCASNE dva signaly a bere
    se ten HORSI (vetsi):
      - ``client_unsynced_iob`` = IOB spocteny na mobilu JEN z dosud
        NEsynchronizovanych davek (syncStatus != 'synced') = inzulin, ktery
        server MOZNA jeste nedostal (None u starych klientu -> bereno jako 0);
      - kladny gap ``client_iob - server_iob`` = klient hlasi VIC aktivniho
        inzulinu, nez server umi vysvetlit. Zachyti i davku, kterou klient
        omylem povazuje za 'synced', ale server ji v ledgeru NEMA — presne
        AUD7-003, kde ciste spolehnuti na ``client_unsynced_iob`` propustilo
        falesne nizke server IOB (mensi odecet -> stacking/hypo).
    unseen = max(unsynced_term, gap_term), clamp >= 0.

    Za normalniho provozu pocitaji mobil i server STEJNY model (exponenciala oref0, B31.5)
    (mobile IobCalculator == iob_service._iob_fraction_biexp) nad STEJNYMI
    synced davkami -> oba termy ~0 (jen <0.05 U zaokrouhleni) -> autorita OK,
    normalni bolus NEOVLIVNEN. Fail-closed jen pri REALNEM rozporu.

    Pravidlo: unseen > IOB_AUTHORITY_MAX_UNSEEN_U → autorita NENI OK →
    pro matematiku davky se pouzije KONZERVATIVNI ``max(server, client)``
    (vetsi odecet IOB + prisnejsi G2/G_abs strop → brani stackingu).
    Jinak se vraci server_iob (dosavadni chovani, A2).

    ``client_dose_count_5h`` + ``client_max_dose_ts`` jsou diagnosticka cast
    "ledger digestu" — koroboruji rozpor v reason/logu, ale NEJSOU samostatny
    fail-closed trigger: 5h okno klienta a serveru se vzorkuje s par-sekundovym
    rozdilem, takze davka na hranici okna by u dokonale synced dat rozhodila
    pocty o jednu i v NORMALNIM provozu — tvrdy blok na pocet by rozbil bezny
    bolus. Robustni, model-konzistentni signal je IOB gap vyse.

    Returns: (iob_for_math, authority_ok, reason)
      - reason je kompaktni ASCII diagnostika pro logy/breakdown (None kdyz
        OK); lokalizovana zprava pro uzivatele se resi v callerovi pres
        i18n klic ``bolus.iob_unsynced.v1``.
    """
    # AUD7-003: obe slozky se posuzuji SOUCASNE, ne jen ``client_unsynced_iob``.
    unsynced_term = (
        max(0.0, float(client_unsynced_iob))
        if client_unsynced_iob is not None
        else 0.0
    )
    gap_term = max(0.0, float(client_iob) - float(server_iob))
    unseen = max(unsynced_term, gap_term)
    if unseen <= IOB_AUTHORITY_MAX_UNSEEN_U:
        return server_iob, True, None
    # Ktery signal spustil guard (jen diagnostika do reason/logu).
    if unsynced_term > IOB_AUTHORITY_MAX_UNSEEN_U and gap_term > IOB_AUTHORITY_MAX_UNSEEN_U:
        source = "unsynced+gap"
    elif gap_term >= unsynced_term:
        # gap dominuje = AUD7-003 (klient ma vic aktivniho inzulinu, nez server
        # vidi, bez ohledu na jeho 'synced' oznaceni).
        source = "client_server_gap"
    else:
        source = "client_unsynced"
    reason = (
        f"{source}: unseen_iob={unseen:.2f}U"
        f" > {IOB_AUTHORITY_MAX_UNSEEN_U:.1f}U"
        f" (client_iob={float(client_iob):.2f}U,"
        f" server_iob={float(server_iob):.2f}U,"
        f" unsynced={unsynced_term:.2f}U, gap={gap_term:.2f}U)"
    )
    # Digest koroboruje rozpor (viz docstring) — do reason, ne do rozhodnuti.
    if client_dose_count_5h is not None:
        reason += f", client_doses_5h={client_dose_count_5h}"
    if client_max_dose_ts is not None:
        reason += f", client_max_dose_ts={client_max_dose_ts.isoformat()}"
    return max(float(server_iob), float(client_iob)), False, reason


def _text_smesny_inzulin(locale: str | None) -> str:
    """GB-003: text „směsný inzulin nelze modelovat" (sdílí návrh k jídlu
    i kalkulačka korekce B10 — text přesunutý beze změny)."""
    if locale and not locale.lower().startswith("cs"):
        return (
            "Bolus recommendation is unavailable because recent mixed insulin "
            "cannot be modeled safely. Verify the dose with your diabetes team."
        )
    return (
        "Doporučení bolusu není dostupné, protože nedávnou dávku směsného "
        "inzulínu nelze bezpečně modelovat. Ověřte dávku s diabetologem."
    )


def korekcni_cast(
    *,
    current_cgm: float,
    target_cgm: float | None,
    isf_value: float | None,
    current_iob: float,
    current_trend: str,
    current_trend_rate: float,
    cgm_stale: bool,
    iob_authority_uncertain: bool,
    guardrails: list[str],
    warnings: list[str],
    tr,
) -> dict:
    """⭐ B10 (medicínský audit 2026-10, NOC-OTAZKY A3): KOREKČNÍ ČÁST návrhu
    dávky — JEDINÁ kopie výpočtu, kterou volá návrh k jídlu (`suggest_dose`)
    i kalkulačka korekce bez jídla (`korekce_dose`, tlačítko „Korekce").

    ⛔ Žádná nová matematika: kód je PŘESUNUTÝ beze změny z `suggest_dose`
    (kroky „3. Correction on current CGM", IOB odečet, C5/G9 škálování při
    poklesu a „5. Trend adjustment"). Golden testy (`test_bolus_golden.py`)
    procházejí bit po bitu BEZ úpravy testu — podmínka A3. Dvě kopie výpočtu
    by se časem rozjely (poučení AUD8-048), proto jedna funkce.

    Čistá funkce — žádná DB (golden FakeDb počítá dotazy). Mutuje
    ``guardrails`` / ``warnings`` in-place ve STEJNÉM pořadí jako dřív
    (G9_falling_correction_scaled, pak G9_falling_trend).

    Vrací ``{correction, correction_bez_g9, iob_adj, trend_adj,
    predicted_cgm_30}``:
      * ``correction``      — korekce na CGM po G9 (to, co vstupuje do dávky),
      * ``correction_bez_g9`` — korekce před škálováním při poklesu (rozpad),
      * ``iob_adj``         — −celý aktivní inzulin (AUDIT-FIX 2026-06 C2),
      * ``trend_adj``       — ±0,5 U podle trendu (G9),
      * ``predicted_cgm_30`` — predikce za 30 min, když G9 škálování běželo
        (jinak None; jen pro vysvětlení na kartě).
    """
    # 3. Correction on current CGM
    correction = 0.0
    # A1: při NEČERSTVÉ CGM korekci na glykémii NEAPLIKUJEME — spoléhala by se
    # na nedůvěryhodnou/náhradní hodnotu (mobil posílá fallback 6.0). Meal
    # dose (MIDI/ICR) zůstává, jen bez korekce; návrh je označen low-confidence.
    if not cgm_stale and isf_value and isf_value > 0:
        correction = round((current_cgm - target_cgm) / isf_value, 1)
        # GB-001: při nejisté IOB autoritě NEAPLIKUJEME POZITIVNÍ korekci
        # (stejné gate jako _cgm_stale) — korekce navíc k možná neviděnému
        # inzulinu = přímá cesta ke stackingu. ZÁPORNÁ korekce (snižuje
        # dávku při CGM pod targetem) zůstává — je v bezpečném směru.
        if iob_authority_uncertain and correction > 0:
            correction = 0.0
    correction_bez_g9 = correction

    # 4. IOB adjustment — ⛔⛔ ŽELEZNÉ PRAVIDLO: od dávky se odečítá CELÉ
    # aktivní IOB (AUDIT-FIX 2026-06 C2; viz komentář v `suggest_dose`).
    iob_adj = -round(current_iob, 1)

    # AUDIT-FIX 2026-06 C5: pri klesajicim trendu zmirnit KOREKCNI slozku.
    # Vzorec: korekce se prepocita z predikovane CGM za 30 min
    #   predikce_30 = current_cgm + current_trend_rate * 30
    #   (current_trend_rate je mmol/L/min, pri padu zaporny)
    #   korekce_nova = max(0, (predikce_30 - target) / ISF)
    # a pouzije se jen pokud je NIZSI nez puvodni (nikdy nezvysujeme).
    # Horizont 30 min je konzervativni kompromis (OpenAPS pouziva predikci
    # na ~30-60 min); spodni mez 0 — zaporna korekce vznika prirozene uz
    # z (CGM - target)/ISF, tady jen branime over-korekci → hypo.
    # Pevny trend_adj -0.5 U (G9) zustava zachovan jako dalsi konzervativni
    # vrstva; textova varovani zachovana.
    _predicted_cgm_30 = None
    _is_falling = (
        current_trend in ("falling", "fallingFast", "falling_fast")
        or current_trend_rate < 0
    )
    if _is_falling and correction > 0 and isf_value and isf_value > 0:
        _predicted_cgm_30 = current_cgm + current_trend_rate * 30
        _scaled_correction = round(
            max(0.0, (_predicted_cgm_30 - target_cgm) / isf_value), 1
        )
        if _scaled_correction < correction:
            _old_correction = correction
            correction = _scaled_correction
            guardrails.append("G9_falling_correction_scaled")
            warnings.append(tr(
                "bolus.falling_correction", old=_old_correction,
                new=correction, predicted=_predicted_cgm_30))

    # 5. Trend adjustment
    trend_adj = 0.0
    if current_trend == "falling" and current_trend_rate < -0.05:
        trend_adj = -0.5
        guardrails.append("G9_falling_trend")
        warnings.append(tr("bolus.falling_dose"))
        # M279: Extra warning for rapid fall
        if current_trend_rate < -0.08:
            warnings.append(tr("bolus.falling_fast", rate=current_trend_rate))
    elif current_trend == "rising" and current_trend_rate > 0.05:
        trend_adj = 0.5

    return {
        "correction": correction,
        "correction_bez_g9": correction_bez_g9,
        "iob_adj": iob_adj,
        "trend_adj": trend_adj,
        "predicted_cgm_30": _predicted_cgm_30,
    }


def _text_bez_sacharidu(klic: str, catalog_carbs_grams: float | None) -> str:
    """⭐ U14 / F7 (zkušebna U11-A, 18. 10. 2026): JEN VÝBĚR TEXTU.

    V požadavku nepřišly ``carbs_grams``, ale jídlo v katalogu gramy MÁ ⇒
    ⛔ neříkat „nemám ani gramy sacharidů… Doplňte u jídla sacharidy" (to
    není pravda), ale klíč ``<klic>.carbs_not_sent``: gramy jsou u jídla,
    jen se samy do návrhu nedosazují. ⛔ Nemění podmínku větve, vstupy ani
    žádné číslo — vrací jen jméno překladového klíče.
    """
    if _is_finite_positive(catalog_carbs_grams):
        return f"{klic}.carbs_not_sent"
    return klic


@_s_iob_parametry  # B7: volitelné iob_parametry= (router)
async def suggest_dose(
    db: AsyncSession,
    user_id: int,
    meal_id: int,
    portions: float,
    current_cgm: float,
    current_iob: float,
    current_trend: str,
    current_trend_rate: float,
    carbs_grams: float | None = None,  # M280: optional carbs for hybrid
    current_cgm_timestamp: datetime | None = None,  # A1: kdy bylo CGM naměřeno
    cgm_fresh: bool | None = None,  # A1: příznak čerstvosti z mobilu
    # GB-001: "ledger digest" klienta — viz _reconcile_iob_authority.
    client_unsynced_iob: float | None = None,
    client_dose_count_5h: int | None = None,
    client_max_dose_ts: datetime | None = None,
    locale: str | None = None,  # P-05: profile/header locale; default cs
    # INCIDENT-PORTION (2026-07-31): `portions` je ABSOLUTNÍ MNOŽSTVÍ v
    # `portion_unit` (= meal_events.portion_value), NE počet porcí. Aby se z
    # něj dal odvodit násobitel dávky, potřebuje service katalogovou porci.
    # Router ji načte JEDNÍM dotazem (tenant-scoped) a předá sem — service
    # záměrně nedělá vlastní DB dotaz, aby zůstal čistě spočitatelný a
    # testovatelný bez DB.
    portion_unit: str | None = None,
    catalog_portion_unit: str | None = None,
    catalog_portion_value: float | None = None,
    # Katalogové carbs (na `catalog_portion_value`). Slouží JEN k porovnání s
    # `carbs_grams` od klienta — dávku nemění, jen upozorní na rozjetá data.
    catalog_carbs_grams: float | None = None,
    # ⭐ OPR-1 bod 10 (NOC-B30-02): `local_uuid` PRÁVĚ počítaného záznamu jídla
    # (= `meal_events.idempotency_key`, router `meal_event_local_uuid`). Jen pro
    # B+ nanečisto: dávky k tomuto jídlu se do `IOB_jidlo` nepočítají.
    # ⛔ Do výpočtu dávky nevstupuje. Starý klient ho neposílá ⇒ None.
    meal_event_local_uuid: str | None = None,
) -> dict:
    """Fáze 1 bolus suggestion algorithm — M280: hybrid MIDI + ICR.

    Returns structured dict matching the API response spec.
    """
    # Sprint 9 FIX-3: timing breadcrumbs so a future timeout regression is
    # localisable from production logs without adding profiling tooling.
    _t0 = time.perf_counter()

    def _lap(label: str) -> None:
        logger.info(
            "suggest.timing",
            label=label,
            ms=round((time.perf_counter() - _t0) * 1000, 1),
            user_id=user_id,
            meal_id=meal_id,
        )

    tr = translator(locale)
    warnings: list[str] = []
    guardrails: list[str] = []
    # INCIDENT-PORTION: strukturovaný záznam KAŽDÉHO snížení dávky guardrailem
    # (viz `_apply_shared_guardrails`) → response.dose_limited, aby uživatel
    # nikdy neviděl jen výsledné číslo bez informace, z čeho bylo sraženo.
    midi_limits: list[dict] = []
    icr_limits: list[dict] = []

    # Sprint 7 hotfix: meal_id=0 means "no server ID" (food DB / barcode item).
    # bolus_suggestions.meal_id is a nullable FK to meals.id, so we must
    # store NULL — not 0 — to avoid an FK violation. The caller still gets
    # an ICR-only recommendation when carbs_grams is provided.
    _save_meal_id: int | None = meal_id if meal_id and meal_id > 0 else None
    _has_carbs = carbs_grams is not None and carbs_grams > 0

    # INCIDENT-PORTION (KOŘENOVÁ OPRAVA): `portions` NENÍ počet porcí. Násobitel
    # MIDI dávky se počítá JEN tady a nikde jinde se se surovým `portions` už
    # nenásobí. Čistá funkce bez DB → spočítáme hned, ať je hodnota k dispozici
    # ve všech větvích (a ať se v testech dá ověřit izolovaně).
    portion_multiplier, portion_basis = _resolve_portion_multiplier(
        portions=portions,
        portion_unit=portion_unit,
        catalog_portion_unit=catalog_portion_unit,
        catalog_portion_value=catalog_portion_value,
    )

    # G11: Disclaimer VZDY
    warnings.append(tr("bolus.disclaimer.v1"))

    # AUDIT-FIX 2026-06 #2 / C3: G3 vracen z warningu na HARD BLOCK.
    # Pri aktivni hypoglykemii (CGM < 3.9) se NIKDY nedoporucuje pozitivni
    # jidelni davka \u2014 Sprint 10 A degradoval G3 na warning a kalkulator pak
    # pocital dal kladnou davku, coz je pri probihajicim hypo klinicky
    # nebezpecne. Vracime validni response se suggested_dose=0 (ulozeno do
    # bolus_suggestions s guardrailem G3_hypo_block) a jasnou instrukci.
    if current_cgm < 3.9:
        guardrails.append("G3_hypo_block")
        hypo_msg = tr("bolus.hypo_block.v1")
        warnings.insert(0, "\u26A0\uFE0F " + hypo_msg)
        suggestion = BolusSuggestion(
            user_id=user_id, meal_id=_save_meal_id,
            current_cgm=current_cgm, current_iob=current_iob,
            current_trend=current_trend,
            midi_avg=0.0, midi_count=0,
            correction_dose=0.0, iob_adjustment=0.0, trend_adjustment=0.0,
            suggested_dose=0, confidence="high",
            guardrails_triggered=list(guardrails),
            delayed_absorption=False,
        )
        db.add(suggestion)
        await db.commit()
        await db.refresh(suggestion)
        _lap("g3_hypo_block")
        return {
            "suggestion_id": suggestion.id,
            "suggested_dose": 0,
            "primary_source": "guardrail",
            "eat_carbs_instead": True,
            "recommended_carbs_g": 15,  # ADA: ~15 g rychlych sacharidu na osetreni hypo
            "reason": hypo_msg,
            "message": hypo_msg,
            "midi_suggestion": None,
            "icr_suggestion": None,
            "breakdown": {
                "meal_dose": 0.0, "correction": 0.0,
                "iob_adjustment": 0.0, "trend_adjustment": 0.0,
                "guardrails_applied": list(guardrails),
                "iob_total": round(current_iob, 2),
            },
            "confidence": "high",
            "midi_avg": 0.0, "midi_count": 0,
            "history": {"total_occurrences": 0, "successful": 0},
            "delayed_absorption": {"detected": False},
            "warnings": warnings,
            # GB-001: hypo hard-block je NADRAZENY IOB autorite — vysledek
            # (0 U + osetrit hypo) na IOB nezavisi a nesmi ho v UI prekryt
            # stav "sladit davky". Pole vracime neutralni (stejny vzor jako
            # cgm_stale, ktere se tu take nevyhodnocuje).
            "iob_authority_uncertain": False,
            "iob_authority_reason": None,
            "server_ledger_behind": False,
            # INCIDENT-PORTION #3: pole je v KAŽDÉ odpovědi, aby klient nemusel
            # řešit jeho nepřítomnost (tady žádný strop nezasáhl — dávka je 0).
            "dose_limited": dict(_EMPTY_DOSE_LIMITED),
        }

    # GB-003: a premix contains rapid and longer-acting components, but this
    # application has no validated product-specific action model. If mixed
    # insulin appears in the active 14-day treatment window, do not produce any
    # bolus recommendation or correction. TDD still includes the full amount.
    if await _has_recent_mixed_insulin(db, user_id, now=datetime.now(timezone.utc)):
        guardrails.append("G_mixed_insulin_unsupported")
        mixed_msg = _text_smesny_inzulin(locale)  # B10: sdílený text
        warnings.insert(0, mixed_msg)
        _lap("mixed_insulin_block")
        return _build_response(
            db, user_id, meal_id,
            suggested=None,
            confidence="low",
            warnings=warnings,
            guardrails=guardrails,
            message=mixed_msg,
            midi_count=0,
        )

    # === A1 (AUDIT-CODEX-2 2026-07): CGM freshness guard ===
    # Když aktuální CGM není čerstvá (nebo o její čerstvosti nic nevíme),
    # NEAPLIKUJEME korekci závislou na CGM (níže) a označíme návrh nízkou
    # spolehlivostí + signálem cgm_stale, ať UI vyzve k ručnímu změření.
    # Hypo hard-block (výše) platí bez ohledu na čerstvost — do nízké
    # glykémie se nikdy nedávkuje. Meal dose (MIDI/ICR) zůstává, jen bez
    # CGM korekce.
    _now = datetime.now(timezone.utc)
    _cgm_stale = _is_cgm_stale(cgm_fresh, current_cgm_timestamp, _now)
    if _cgm_stale:
        guardrails.append("G_cgm_stale")
        warnings.insert(0, tr("bolus.cgm_stale.v1"))

    # === A2 (AUDIT-CODEX-2 2026-07): serverový IOB je autoritativní ===
    # Klientský current_iob (mobil: lineární model, ignoruje subtypy) se
    # NEPOUŽÍVÁ jako klinický vstup — přímo měnil dávku (iob_adj) i G2 kombIOB
    # strop. Spočteme IOB serverovým modelem (exponenciála oref0) ze SERVEROVÝCH
    # dávek; klientský IOB necháme jen jako diagnostiku, když se liší > 0.3 U.
    _client_iob = current_iob
    server_iob = await _compute_server_iob(db, user_id)
    _iob_diff = round(abs(server_iob - _client_iob), 2)
    _iob_diag: str | None = None
    if _iob_diff > 0.3:
        _iob_diag = tr(
            "bolus.iob_diag", client=_client_iob, server=server_iob,
            difference=_iob_diff)
        logger.info(
            "suggest.iob_mismatch", user_id=user_id, meal_id=meal_id,
            client_iob=_client_iob, server_iob=server_iob, diff=_iob_diff,
        )

    # === GB-001 (2026-07): IOB autorita — fail-closed reconciliace ===
    # A2 udělal server IOB autoritativním, ale server vidí jen SYNCHRONIZOVANÉ
    # dávky. Offline píchnutá dávka je lokálně 'pending' → server_iob < realita
    # → menší odečet + volnější strop → riziko doporučení další dávky →
    # stacking → hypo (fail-open). Mobil proto posílá "ledger digest":
    # client_unsynced_iob = IOB spočtený JEN z nesynchronizovaných dávek
    # (+ počet dávek za 5 h + max timestamp). Když nesynchronizovaný inzulin
    # přesáhne IOB_AUTHORITY_MAX_UNSEEN_U, server IOB NENÍ autoritativní:
    #   1. matematika dávky použije KONZERVATIVNÍ max(server, client),
    #   2. POZITIVNÍ CGM korekce se NEAPLIKUJE (gate níže, jako _cgm_stale),
    #   3. confidence = "low" + guardrail G_iob_unsynced + jasný důvod.
    # Staří klienti (pole None) → fallback max(0, client−server), stejný práh.
    # Hypo hard-block (G3, výše) a _cgm_stale zůstávají NADŘAZENÉ.
    current_iob, _iob_authority_ok, _iob_authority_detail = (
        _reconcile_iob_authority(
            client_iob=_client_iob,
            server_iob=server_iob,
            client_unsynced_iob=client_unsynced_iob,
            client_dose_count_5h=client_dose_count_5h,
            client_max_dose_ts=client_max_dose_ts,
        )
    )
    _iob_authority_uncertain = not _iob_authority_ok
    # Jediný dnešní důvod nejistoty = klientský ledger je NAPŘED (server má
    # méně dávek). Pole je oddělené od iob_authority_uncertain kvůli budoucím
    # důvodům nejistoty, které "behind" nejsou (např. nekonzistentní digest).
    _server_ledger_behind = _iob_authority_uncertain
    _iob_authority_reason: str | None = None
    if _iob_authority_uncertain:
        guardrails.append("G_iob_unsynced")
        _iob_authority_reason = tr("bolus.iob_unsynced.v1")
        warnings.insert(0, "⚠️ " + _iob_authority_reason)
        logger.warning(
            "suggest.iob_authority_uncertain", user_id=user_id,
            meal_id=meal_id, client_iob=_client_iob, server_iob=server_iob,
            iob_for_math=current_iob, detail=_iob_authority_detail,
        )

    # === INCIDENT-PORTION (2026-07-31): fail-closed brána velikosti porce ===
    # Když nejde určit, KOLIKRÁT pacient snědl katalogovou porci, nesmí se
    # historická dávka ničím násobit. MIDI větev se v takovém případě
    # NEPOČÍTÁ. Pokud navíc nejsou k dispozici sacharidy (ICR by nemělo z čeho
    # počítat), končíme rovnou — bez dávky a s vysvětlením.
    _portion_reason_msg = None
    if portion_multiplier is None:
        try:
            _portion_reason_msg = tr(
                f"bolus.portion_unresolved.reason.{portion_basis}")
        except KeyError:
            # Nový/neznámý důvod NESMÍ shodit klinickou cestu na HTTP 500 —
            # blok dávky je správný i bez detailu.
            _portion_reason_msg = portion_basis
    if portion_multiplier is None:
        guardrails.append("G_portion_unresolved")
        _portion_msg = tr("bolus.portion_unresolved.v1", detail=_portion_reason_msg)
        # ⭐ C22 (V2b-A1): se sacharidy návrh VZNIKNE (ICR větev) ⇒ varování
        # nesmí říkat „Nedoporučuji dávku". Jen se řekne, že historie se
        # nepoužila. Bez sacharidů (blok níž) zůstává původní text.
        warnings.insert(0, tr(
            "bolus.portion_unresolved_icr.v1", detail=_portion_reason_msg,
        ) if _has_carbs else _portion_msg)
        logger.warning(
            "suggest.portion_unresolved", user_id=user_id, meal_id=meal_id,
            portions=portions, portion_unit=portion_unit,
            catalog_portion_unit=catalog_portion_unit,
            catalog_portion_value=catalog_portion_value, reason=portion_basis,
        )
        if not _has_carbs:
            _lap("portion_unresolved_block")
            return _build_response(
                db, user_id, meal_id, suggested=None, confidence="insufficient",
                warnings=warnings, guardrails=guardrails,
                message=_portion_msg, midi_count=0, cgm_stale=_cgm_stale,
                iob_authority_uncertain=_iob_authority_uncertain,
                iob_authority_reason=_iob_authority_reason,
                server_ledger_behind=_server_ledger_behind,
            )
    elif (
        _is_finite_positive(catalog_portion_value)
        and abs(portion_multiplier - 1.0) > 0.005
    ):
        # Transparentnost: uživatel má vidět, s jakým poměrem se počítalo.
        warnings.append(tr(
            "bolus.portion_basis.v1",
            amount=float(portions),
            unit=(portion_unit or catalog_portion_unit or ""),
            multiplier=portion_multiplier,
            catalog=float(catalog_portion_value),
        ))

    # Kontrola sacharidů proti katalogu — POUZE informativní (dávku nemění).
    # Klient si carbs škáluje sám (mobile carbs_scaler.dart); když se rozejde s
    # katalogem, je to stejná třída chyby jako INCIDENT-PORTION, jen v ICR větvi.
    if (
        _has_carbs
        and portion_multiplier is not None
        and _is_finite_positive(catalog_carbs_grams)
        and _is_finite_positive(catalog_portion_value)
    ):
        _expected_carbs = float(catalog_carbs_grams) * portion_multiplier
        if _expected_carbs > 0 and (
            carbs_grams > _expected_carbs * 1.5
            or carbs_grams < _expected_carbs / 1.5
        ):
            guardrails.append("G_carbs_catalog_mismatch")
            warnings.append(tr(
                "bolus.carbs_mismatch.v1",
                client=float(carbs_grams), catalog=_expected_carbs,
            ))
            logger.warning(
                "suggest.carbs_catalog_mismatch", user_id=user_id,
                meal_id=meal_id, client_carbs=float(carbs_grams),
                catalog_carbs=round(_expected_carbs, 1),
            )

    # M312: Determine IOB bucket for cluster filtering
    _iob_bucket = "low" if current_iob < 0.5 else "medium" if current_iob < 2.0 else "high"

    # 1. Load successful protocols — FIRST try same IOB bucket (M312b)
    _base_where = [
        MealProtocol.user_id == user_id,
        MealProtocol.meal_id == meal_id,
        MealProtocol.success == True,  # noqa: E712
        MealProtocol.shared_bolus == False,  # noqa: E712
        MealProtocol.outcome_evaluated == True,  # noqa: E712
    ]
    # ⭐ K2-2 B (C01) + K5-3 (C02), V2b-A1: do historie jen protokoly
    # s VLASTNÍ dávkou (`davky_k_jidlu` — jen `linked_to == "this_meal"`).
    # Protokol bez ní (jen korekce / dávka k jinému jídlu / starý bez značky)
    # se ⛔ nepoužije a ⛔ nepočítá se ani do „podání" — všechny prahy níž
    # (fallback skupin, G7, jistota, předvýběr) počítají PODÁNÍ, ne řádky.
    from services.meal_protocol_service import davky_k_jidlu, jen_nejnovejsi_protokol_jidla

    # V2b-OPRAVY (revize V2b body 1 a 5) — oprava PROVEDENÍ K2-2 B, ⛔ ne
    # výpočtu: (a) každé jídlo nejvýš jednou — při duplicitních protokolech
    # (souběh přestaveb) jen NEJNOVĚJŠÍ, zastaralá kopie se ⛔ nepočítá jako
    # další podání; (b) strop 30 nejnovějších se uplatní AŽ PO filtru „vlastní
    # dávka" (`davky_k_jidlu`) — dřív `LIMIT 30` v SQL vybral 30 nejnovějších
    # protokolů a teprve pak se vyřadily ty bez vlastní dávky, takže jich
    # 30 bez dávky vytlačilo všechna platná podání (K5-3 podhodnocené).
    # Strop 30, řazení i pravidlo `davky_k_jidlu` zůstávají beze změny.
    _MIDI_MAX_PROTOKOLU = 30

    async def _historie(*podminky) -> list:
        r = await db.execute(
            select(MealProtocol)
            .where(*podminky, jen_nejnovejsi_protokol_jidla())
            .order_by(MealProtocol.created_at.desc(), MealProtocol.id.desc())
        )
        return [p for p in r.scalars().all() if davky_k_jidlu(p)][:_MIDI_MAX_PROTOKOLU]

    protocols = await _historie(*_base_where, MealProtocol.iob_cluster_bucket == _iob_bucket)
    _midi_cluster = f"same_bucket_{_iob_bucket}"

    # M312b: Fallback — if < 3 in same bucket, use all buckets
    # (Výchozí rozhodnutí 6: se sacharidy se jiná IOB skupina dál NEbere.)
    if len(protocols) < 3 and not carbs_grams:
        protocols = await _historie(*_base_where)
        _midi_cluster = "fallback_all_buckets"

    # G7: Insufficient data
    # Sprint 7 hotfix: only short-circuit when ICR cannot rescue the request.
    # If carbs_grams is provided we keep going so the ICR branch can produce
    # a recommendation even without MIDI history (e.g. food DB / barcode items).
    if len(protocols) < 3 and not _has_carbs:
        # Still return history stats even if can't suggest
        total_r = await db.execute(
            select(func.count(MealProtocol.id))
            .where(MealProtocol.user_id == user_id, MealProtocol.meal_id == meal_id)
        )
        total = total_r.scalar() or 0
        return _build_response(
            db, user_id, meal_id, suggested=None, confidence="insufficient",
            warnings=warnings, guardrails=["G7_insufficient_data"],
            # ⭐ U14 / F7 (18. 10. 2026): JEN VÝBĚR TEXTU — jídlo má v katalogu
            # gramy, jen nepřišly v požadavku ⇒ ⛔ netvrdit „nemám gramy… doplňte
            # u jídla". Podmínka větve i čísla beze změny.
            message=tr(_text_bez_sacharidu(
                "bolus.insufficient_history", catalog_carbs_grams), total=total),
            # Tahle větev nastane JEN když nejsou sacharidy a zároveň je málo
            # protokolů — obojí je tedy jistě „chybějící vstup".
            missing_inputs=["carbs", "meal_history"],
            midi_count=len(protocols), cgm_stale=_cgm_stale,  # A1
            iob_authority_uncertain=_iob_authority_uncertain,  # GB-001
            iob_authority_reason=_iob_authority_reason,  # GB-001
            server_ledger_behind=_server_ledger_behind,  # GB-001
        )

    # 2. Calculate averages from successful protocols
    # ⭐ K2-2 B (C01, V2b-A1 25. 9. 2026): JEN dávky přiřazené k tomuto
    # jídlu (`davky_k_jidlu`). Dřívější fallback „první bolus v okně" pro
    # protokoly bez značky `this_meal` ⛔ ZRUŠEN — historie se z něj učila
    # korekci z 10:45 jako „oběd = 2 U" (OTAZKY Q3, R2 B). Protokoly bez
    # vlastní dávky jsou už vyřazené výš; staré bez značky přepíše přestavba
    # historie (V2b-A2).
    first_doses = []
    total_doses_per_protocol = []
    # INCIDENT-PORTION: velikost porce, PŘI KTERÉ historická dávka vznikla.
    # Zarovnané 1:1 s `first_doses`; None = protokol ji nenese (starý zápis).
    protocol_portions: list[float | None] = []
    for p in protocols:
        matched = davky_k_jidlu(p)
        if not matched:
            continue
        first_doses.append(matched[0])
        total_doses_per_protocol.append(sum(matched))
        protocol_portions.append(_protocol_portion_value(p))

    # Sprint 7 hotfix: same as G7 above — only bail when ICR can't rescue.
    if not first_doses and not _has_carbs:
        return _build_response(
            db, user_id, meal_id, suggested=None, confidence="insufficient",
            warnings=warnings, guardrails=["G7_insufficient_data"],
            message=tr("bolus.no_recorded_boluses"),
            midi_count=len(protocols), cgm_stale=_cgm_stale,  # A1
            iob_authority_uncertain=_iob_authority_uncertain,  # GB-001
            iob_authority_reason=_iob_authority_reason,  # GB-001
            server_ledger_behind=_server_ledger_behind,  # GB-001
        )

    # Sprint 7 hotfix: pystats.mean([]) raises StatisticsError. Skip the
    # MIDI calc entirely when there are no protocols — the ICR branch below
    # (section 6) will still produce a recommendation if carbs_grams is given.
    # meal_dose / suggested are computed in section 6 and gated on first_doses,
    # so guardrails operate on a real number or get skipped via `is not None`.
    # ⭐ B3 NANEČISTO (medicínský audit 2026-10, M-003/M-004): nový základ
    # „Z historie" = medián části „jídlo" nad STEJNÝMI protokoly jako průměr
    # níž. Čistá funkce bez DB (golden FakeDb počítá dotazy). ⛔ Do dávky
    # nevstupuje — jen se uloží (`midi_avg_new`) a pošle v `breakdown`.
    # ⛔ FAIL-SAFE: chyba ⇒ None, návrh beze změny.
    _novy_zaklad: dict | None = None
    if first_doses:
        try:
            from services.historie_rozpad import novy_zaklad_nanecisto
            _novy_zaklad = novy_zaklad_nanecisto(protocols, catalog_portion_value)
            if _novy_zaklad is not None:
                _zaklad = _novy_zaklad.get("zaklad_u")
                # Jídlo za DNEŠNÍ porci (stejný násobitel jako `meal_dose`).
                _novy_zaklad["davka_jidlo_u"] = (
                    round(_zaklad * portion_multiplier, 1)
                    if _zaklad is not None and portion_multiplier is not None
                    else None
                )
                _novy_zaklad["nanecisto"] = True
        except Exception:  # noqa: BLE001 — viz fail-safe
            logger.warning("suggest.novy_zaklad_failed", exc_info=True)
            _novy_zaklad = None
    _midi_avg_new = (_novy_zaklad or {}).get("zaklad_u")

    if first_doses:
        # AUD8-019 / NALEZ-1 (2026-07): MIDI = davka na JEDNU PORCI jidla.
        # Puvodne se delilo POZADOVANYM poctem porci (`/ max(portions, 0.1)`),
        # zatimco davka se pocita jako `avg_first_dose * portions` — pri 2
        # porcich tedy platilo meal_dose = midi_avg × portions², coz nedava
        # smysl v zadne interpretaci.
        #
        # INCIDENT-PORTION (2026-07-31) — DOKONCENI TE SAME MYSLENKY:
        # NALEZ-1 predpokladal, ze "historicke protokoly nesou davku za JEDNU
        # porci". To NEPLATI: protokol nese davku za porci, ktera se tehdy
        # SNEDLA (`meal_events.portion_value`, ulozene v akci type="meal").
        # Nasobitel porce se proto musi uplatnit na OBOU stranach — jinak by se
        # historie merena ve 100 g porovnavala s katalogovou porci 300 g a
        # kalkulacka by radila TRETINU toho, co pacientovi realne fungovalo.
        # `_normalize_first_doses` prevede kazdou historickou davku na "davku za
        # KATALOGOVOU porci"; protokoly bez zaznamu porce se berou jako 1x
        # katalogova porce = PUVODNI chovani (a bez katalogu vychazi cislo
        # totozne s dosavadnim, viz test sekce H).
        avg_first_dose = pystats.mean(_normalize_first_doses(
            first_doses, protocol_portions, catalog_portion_value,
        ))
        midi_avg = round(avg_first_dose, 2)
    else:
        avg_first_dose = 0.0
        midi_avg = 0.0

    # AUDIT-FIX 2026-06 #2 / C1: n a confidence MUSI byt definovane PRED
    # blokem M279 ("snez sacharidy"), ktery je pouziva. Drive byly az ZA nim
    # (puvodni r. ~327-328) → UnboundLocalError → HTTP 500 presne v bezpecne
    # vetvi (vysoke IOB / klesajici CGM). Presunuto sem, duplicitni definice
    # nize odstranena.
    # ⭐ K5-3: `n` = počet ÚSPĚŠNÝCH PODÁNÍ (protokoly s vlastní dávkou —
    # jiné už v `protocols` nejsou), ne řádků meal_protocols (R2 A(2) :1127).
    n = len(protocols)
    # ⭐ K5-3: historie je předvybraná až od 3 podání; pod tím „Z gramů"
    # (pokud ICR návrh vznikne — rozhoduje se u `primary_source` níž).
    _midi_predvybrana = n >= MIDI_PREDVYBER_MIN_PODANI
    confidence = "high" if n >= 5 else "medium" if n >= 3 else "low"
    # A1: nečerstvá CGM → snížená spolehlivost (návrh je bez CGM korekce).
    if _cgm_stale:
        confidence = "low"
    # GB-001: nejistá IOB autorita → NIKDY nevydat medium/high spolehlivost
    # (matematika běží na konzervativním IOB a bez pozitivní korekce).
    if _iob_authority_uncertain:
        confidence = "low"

    # 3. Correction on current CGM
    # ⭐ V2c-B / K5-2 + K4-1 B: blok → den → ruční (jen zadaný) → 100/TDD;
    # noc jen snížit. `_isf_evidence` = původ ISF pro kartu (NEW10–NEW12),
    # jde do odpovědi VŽDY (i při korekci 0 U a i u výzvy k jídlu).
    target_cgm, isf_value, isf_warning, isf_source, _isf_evidence = (
        await _vyber_korekce(db, user_id, locale=locale, current_cgm=current_cgm))
    if isf_warning:
        warnings.append(isf_warning)

    # ⭐ B10 (NOC-OTAZKY A3): korekce na CGM (A1 stale gate, GB-001 gate),
    # odečet celého IOB, C5/G9 škálování při poklesu a trend ±0,5 U jsou
    # JEDNA sdílená čistá funkce `korekcni_cast` — volá ji i kalkulačka
    # korekce bez jídla. Kód přesunutý beze změny; mezi korekcí a G9 tu
    # dřív byl jen rozpad IOB (informativní, nic nepřidává do guardrails /
    # warnings) ⇒ pořadí hlášek i čísla bit po bitu stejná (golden testy).
    _korekce = korekcni_cast(
        current_cgm=current_cgm, target_cgm=target_cgm, isf_value=isf_value,
        current_iob=current_iob, current_trend=current_trend,
        current_trend_rate=current_trend_rate, cgm_stale=_cgm_stale,
        iob_authority_uncertain=_iob_authority_uncertain,
        guardrails=guardrails, warnings=warnings, tr=tr,
    )
    correction = _korekce["correction"]
    trend_adj = _korekce["trend_adj"]

    # 4. IOB adjustment
    # AUDIT-FIX 2026-06 C2: od davky se odecita CELE aktivni IOB, ne jen "free"
    # cast. A2 (2026-07): current_iob je uz SERVEROVY IOB (exponenciala oref0)
    # (prepsan vyse z _compute_server_iob), ne klientska hodnota.
    # Puvodni Sprint 7 FIX-4 split odecital jen free_iob a matched_iob
    # pocital LINEARNIM modelem (1 - elapsed/300) — michani dvou IOB modelu
    # mohlo free_iob umele oriznout na 0 → zadny odecet aktivniho inzulinu
    # → stacking → hypo. Aktivni inzulin snizuje glykemii bez ohledu na to,
    # ke kteremu jidlu "patri". matched/free split zustava JEN informativne
    # v breakdown (transparentnost pro UI), do vypoctu davky nevstupuje.
    # G2 (kombIOB) niz pouziva konzistentne current_iob.
    #
    # 2026-08: _compute_matched_iob uz pocita STEJNYM modelem (exponenciala oref0)
    # a stejnymi per-inzulinovymi parametry jako current_iob (drive linearne,
    # DIA 300 pro vsechny) — zobrazeny rozpad tedy neni rozdil dvou modelu.
    # min() nize je posledni pojistka na mikroposun `now` mezi obema dotazy
    # (current_iob se cetl o par ms driv); matematicky uz je matched
    # PODMNOZINA current, takze v praxi neorezava nic. Davky se to netyka.
    _lap("before_matched_iob")
    # FÁZE 0 ATRIBUCE IOB (2026-08-26) — POUZE ZOBRAZENÍ.
    # ⛔ FAIL-SAFE: cokoli v atribuci selže → chováme se jako dnes
    # (matched=0 → celé IOB jako korekční) a `iob_breakdown` je None.
    # Chyba v informativním rozpadu NESMÍ shodit výpočet dávky.
    _meal_iob_detail: list[dict] | None = None
    # ⭐ B30.1 fáze 1: zbytky dávek k jídlu pro B+ nanečisto (viz
    # `_BPLUS_DAVKY`). None = neznámé (např. atribuce selhala).
    _bplus_tok = _BPLUS_DAVKY.set(None)
    try:
        matched_iob, _meal_iob_detail = await _compute_matched_iob_with_detail(
            db, user_id)
    except Exception:  # noqa: BLE001 — viz fail-safe výše
        logger.warning("iob_attribution_failed", exc_info=True)
        matched_iob, _meal_iob_detail = 0.0, None
    _bplus_davky = _BPLUS_DAVKY.get()
    _BPLUS_DAVKY.reset(_bplus_tok)
    _lap("after_matched_iob")
    matched_iob = min(matched_iob, round(current_iob, 2))
    free_iob = max(0.0, current_iob - matched_iob)
    # ⛔⛔ ŽELEZNÉ PRAVIDLO: od dávky se odečítá CELÉ aktivní IOB (viz komentář
    # AUDIT-FIX 2026-06 C2 výše). `matched_iob` / `free_iob` / `iob_breakdown`
    # jsou VÝHRADNĚ informativní. Tenhle řádek se ve Fázi 0 NESMÍ dotknout.
    # ⭐ B10: hodnota = `-round(current_iob, 1)` ze sdílené `korekcni_cast`.
    iob_adj = _korekce["iob_adj"]
    _iob_breakdown = build_iob_breakdown(
        current_iob=current_iob, matched_iob=matched_iob,
        free_iob=free_iob, meal_doses=_meal_iob_detail)

    # ⭐ B10: C5/G9 škálování korekce při poklesu a trend ±0,5 U (G9) se
    # počítají ve sdílené `korekcni_cast` výš (kód přesunutý beze změny).

    # 6. Calculate suggested dose
    # Sprint 7 hotfix: when there is no MIDI history we leave `suggested` as
    # None. The ICR branch below still produces a recommendation if carbs_grams
    # is provided. All MIDI guardrails are skipped in that case.
    # INCIDENT-PORTION: `portions` je ABSOLUTNÍ MNOŽSTVÍ — násobí se POMĚREM ke
    # katalogové porci (`portion_multiplier`), NIKDY surovou hodnotou. Když
    # poměr nelze určit (multiplier None), MIDI větev se nepočítá vůbec (brána
    # výše už přidala G_portion_unresolved a případně ukončila request).
    if first_doses and portion_multiplier is not None:
        meal_dose = round(avg_first_dose * portion_multiplier, 1)
        suggested = round(meal_dose + correction + iob_adj + trend_adj, 1)
    else:
        meal_dose = 0.0
        suggested = None

    # === G12 (INCIDENT-PORTION): sanity check proti HISTORII TÉHOŽ jídla ===
    # Nezávislá druhá vrstva. Kdyby rozlišení porce selhalo jinou cestou (jiný
    # klient, poškozený katalog, budoucí regrese), tohle to zachytí — a na
    # rozdíl od capů dávku NEOŘEŽE, ale ODMÍTNE vydat (fail-closed). Klinické
    # zdůvodnění prahu viz konstanty nahoře.
    _history_limit = _history_dose_limit(first_doses)
    if (
        suggested is not None
        and _history_limit is not None
        and meal_dose > _history_limit
    ):
        guardrails.append("G12_meal_dose_vs_history")
        _history_max = max(float(d) for d in first_doses if _is_finite_positive(d))
        _block_msg = tr(
            "bolus.history_block.v1",
            history=_history_max, computed=meal_dose, limit=_history_limit,
        )
        warnings.insert(0, _block_msg)
        logger.warning(
            "suggest.history_block", user_id=user_id, meal_id=meal_id,
            portions=portions, portion_multiplier=round(portion_multiplier, 4),
            portion_basis=portion_basis, meal_dose=meal_dose,
            history_max=_history_max, limit=round(_history_limit, 1),
        )
        _lap("g12_history_block")
        return _build_response(
            db, user_id, meal_id, suggested=None, confidence="insufficient",
            warnings=warnings, guardrails=guardrails, message=_block_msg,
            midi_count=n, cgm_stale=_cgm_stale,
            iob_authority_uncertain=_iob_authority_uncertain,
            iob_authority_reason=_iob_authority_reason,
            server_ledger_behind=_server_ledger_behind,
        )

    # 7. Apply guardrails — only if we have a MIDI suggestion to bound.
    # AUDIT-FIX 2026-06 C4+C6: G4/G1/G2/G5 + absolutni strop extrahovany do
    # _apply_shared_guardrails(), ktera je SDILENA s ICR vetvi nize — drive
    # ICR vetev guardraily obchazela. TDD se nacita jednou pro obe vetve.
    tdd = await _get_avg_tdd(db, user_id)
    _midi_before_caps = suggested
    if suggested is not None:
        suggested = _apply_shared_guardrails(
            suggested,
            relative_cap=round(avg_first_dose * 2.0 * portion_multiplier, 1),
            cap_label=tr("bolus.cap.average"),
            current_cgm=current_cgm,
            current_iob=current_iob,
            tdd=tdd,
            guardrails=guardrails,
            warnings=warnings,
            locale=locale,
            limits=midi_limits,
        )

    # G10: Stacking alert — recent boluses in last 60min (independent of MIDI)
    recent_r = await db.execute(
        select(func.count(InsulinDose.id))
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.insulin_type == "rapid",
            InsulinDose.timestamp >= datetime.now(timezone.utc) - timedelta(minutes=60),
        )
    )
    recent_boluses = recent_r.scalar() or 0
    if recent_boluses >= 2:
        guardrails.append("G10_stacking_alert")
        warnings.append(tr("bolus.stacking"))

    # ==========================================================================
    # G6 (min dose floor) — ODSTRANEN 2026-09-16. ⛔ NEVRACET bez rozhodnuti.
    # --------------------------------------------------------------------------
    # Tady stalo:
    #     if suggested is not None and suggested < 0.5 and suggested > 0:
    #         _record_limit(midi_limits, "G6_min_floor", ...)
    #         suggested = 0.5
    #
    # PROC PRYC — dva duvody, kazdy sam o sobe stacil:
    #
    # 1) PREMISA BYLA NEPRAVDIVA. Komentare po celem souboru tvrdily, ze
    #    0.5 U je "minimalni krok pera". Majitel 16. 9. 2026 doslova:
    #    "pero umi podat minimalne 1U ja nejsem schopny dat 0,5 U".
    #    ⇒ Podlaha zvedala davku na cislo, ktere se ⛔ NEDA PODAT.
    #    A appka typ pera sice zna (`user_settings_service.dart:39`), ale
    #    krok davkovani u nej ⛔ neeviduje vubec — takze se to nemelo
    #    jak provalit. Podlaha byla globalni literal nezavisly na uzivateli.
    #
    # 2) PODLAHA BEZELA *ZA* STROPEM. `_apply_shared_guardrails` srazi davku
    #    podle stropu IOB + davka <= 40 % TDD; tenhle blok bezel az POTOM
    #    a strop se uz nikdy nezeptal. ⇒ Vysledek mohl byt az o 0.4 U nad
    #    stropem, ktery si systemem sam vynutil. (Nalez AUD-01 auditu Codexu.)
    #
    # ROZHODNUTI MAJITELE 16. 9. 2026 (⭐ schvaleno vyslovne — pravidlo
    # o bolusove matematice):
    #    "at aplikace ukaze neco ve smyslu dle vypoctu to ma byt treba 5,1 U
    #     -> drahy uzivateli vyhodnot sam kolik si das"
    #    "to 'prekroceni' proste musi rozhodnout uzivatel -> je potreba mu dat
    #     jasne informace na tom vypoctu aby vedel co se spocitalo a vysledna
    #     vyska davky -> o tom rozhoduje VZDY uzivatel -> a aplikace pak
    #     zpetne z NFC z pera vidi kolik si realne dal"
    # ⇒ V souladu se zasadou "nase apka je DOPLNKOVA aplikace ... jsme jen
    #    podpora". Appka radi presnym cislem, ⛔ nezaokrouhluje za cloveka.
    #
    # CO TO ZNAMENA V PRAXI:
    #    davka se dal zaokrouhluje jen na 1 desetinne misto (round(x, 1)).
    #    Vypocet 0.3 U ⇒ ukaze se 0.3 U. Vypocet 5.1 U ⇒ 5.1 U (beze zmeny).
    #    Kladna davka pod 0.05 U spadne na 0.0 U samotnym round() — to je
    #    ⭐ v poradku, "nic" je poctiva odpoved.
    #
    # ⛔ CO SE ZAMERNE NEZMENILO (⚠️ maji JINY klinicky vyznam, i kdyz jejich
    #    komentare se drive odvolavaly na tuhle podlahu):
    #      * IOB_AUTHORITY_MAX_UNSEEN_U   (viz nahore)
    #      * CGM_REVALIDATION_TOLERANCE_MMOL
    #    Oprava se tykala ⭐ jejich KOMENTARE, ⛔ ne cisla.
    #
    # ⚠️ Klic "G6_min_floor" v `dose_limited` a jeho popisky
    #    (locales/cs.py, en.py, meal_insight_card.dart) ZUSTAVAJI —
    #    historicke zaznamy ho nesou a musi jit dal prelozit.
    #    ⭐ Nove uz ho ⛔ nikdo negeneruje.
    # ==========================================================================

    # M279: "Snez sacharidy" — pokud IOB prevysuje potrebu jidla
    # AUDIT-FIX 2026-06 #2 / C1+C4: n/confidence jsou nove definovane PRED
    # timto blokem (fix UnboundLocalError → HTTP 500). Telo extrahovano do
    # _save_eat_carbs_response(), ktere sdili i ICR vetev nize.
    # ⭐ C05 / Q5 A (2026-09-25): přesná nula (−0,05 < x < +0,05, i −0,0) je
    # „0 U, další inzulin není potřeba“ — normalizuje se na KLADNOU nulu, ať
    # do odpovědi / JSON nejde `-0.0`. Záporné ⇒ výzva k jídlu JAKO DNES.
    # ⭐ O30 → A (V2c-B): záporná / nulová dávka JEN kvůli stropu G2 ⇒ 0 U
    # „aktivní inzulin je na stropu", ⛔ bez výzvy k jídlu.
    suggested, _iob_strop_midi = _uplatni_strop_iob(
        midi_limits, suggested, current_iob=current_iob, tdd=tdd, tr=tr)
    if suggested is not None and _je_presna_nula(suggested):
        suggested = 0.0
    # ⭐ O49 → b (rozhodnutí majitele na konci V2b, PRUBEH.md): pod 3 podáními
    # (historie jen informativní, K5-3) rozhoduje o výzvě k jídlu JEN ICR.
    # Záporná informativní historie ⛔ nevyvolá výzvu; ukáže se jen
    # v záložce „Z historie" (`midi_suggestion.zaporna_potreba_u`). Když ICR
    # návrh nevznikne (bez ICR), zůstává historie jediným zdrojem ⇒ výzva
    # k jídlu jako dřív (odloženě, níž za ICR větví).
    _midi_zaporne_odlozeno: float | None = None
    if (suggested is not None and suggested < 0
            and not _midi_predvybrana and _has_carbs):
        _midi_zaporne_odlozeno = suggested
        suggested = 0.0

    async def _spocti_bplus(zdroj: str, icr_dose: float | None = None) -> dict | None:
        """⭐ B30.1 f1 + OPR-1 bod 4 (NOC-B30-01): B+ NANEČISTO pro hlavní
        návrh I pro výzvu k jídlu (obě cesty MIDI i ICR). Základ a strop
        vybírá JEDINÁ funkce `_bplus_zaklad_a_strop`. ⛔ Do dávky ani do
        odpovědi nevstupuje; ⛔ FAIL-SAFE: chyba ⇒ None (NULL)."""
        try:
            zaklad, strop = _bplus_zaklad_a_strop(
                zdroj, icr_dose=icr_dose, meal_dose=meal_dose,
                avg_first_dose=avg_first_dose,
                portion_multiplier=portion_multiplier,
            )
            if zaklad is None or _meal_iob_detail is None:
                return None
            return await _bplus_nanecisto(
                db, user_id,
                davky=_bplus_davky, matched_iob=matched_iob,
                current_iob=current_iob, korekce=correction,
                zaklad=zaklad, trend_adj=trend_adj,
                relative_cap=strop, current_cgm=current_cgm,
                tdd=tdd, locale=locale,
                meal_id=_save_meal_id,  # OPR-1 bod 10
                meal_event_klic=meal_event_local_uuid,  # OPR-1 bod 10
            )
        except Exception:  # noqa: BLE001 — viz fail-safe
            logger.warning("suggest.bplus_failed", user_id=user_id, exc_info=True)
            return None

    async def _midi_vyzva_k_jidlu(zaporna: float, pizza: dict) -> dict:
        _dl_midi, _dl_midi_warning = _build_dose_limited(
            midi_limits, original=_midi_before_caps, final=zaporna,
            locale=locale,
        )
        if _dl_midi_warning:
            warnings.insert(0, _dl_midi_warning)
        # ⭐ OPR-1 bod 4: B+ nanečisto i u výzvy k jídlu (situace 4 runbooku).
        _bplus_vyzva = await _spocti_bplus("midi")
        return await _save_eat_carbs_response(
            db,
            user_id=user_id,
            save_meal_id=_save_meal_id,
            current_cgm=current_cgm,
            current_iob=current_iob,
            current_trend=current_trend,
            midi_avg=midi_avg,
            midi_count=n,
            confidence=confidence,
            correction=correction,
            iob_adj=iob_adj,
            trend_adj=trend_adj,
            guardrails=guardrails,
            warnings=warnings,
            meal_dose=meal_dose,
            matched_iob=matched_iob,
            free_iob=free_iob,
            iob_breakdown=_iob_breakdown,  # FÁZE 0 (informativní)
            excess_insulin=abs(zaporna),
            isf_value=isf_value,
            pizza=pizza,
            cgm_stale=_cgm_stale,  # A1
            iob_diag=_iob_diag,  # A2
            iob_authority_uncertain=_iob_authority_uncertain,  # GB-001
            iob_authority_reason=_iob_authority_reason,  # GB-001
            server_ledger_behind=_server_ledger_behind,  # GB-001
            locale=locale,
            dose_limited=_dl_midi,
            isf_evidence=_isf_evidence,  # NEW10 (V2c-B)
            target_cgm=target_cgm,  # V2c-OPRAVY-2 S1 a)
            midi_avg_new=_midi_avg_new,  # B3 nanečisto (⛔ do dávky ne)
            bplus=_bplus_vyzva,  # OPR-1 bod 4: B+ nanečisto (⛔ do dávky ne)
        )

    if suggested is not None and suggested < 0:
        from services.meal_protocol_service import detect_delayed_absorption
        pizza = await detect_delayed_absorption(db, user_id, meal_id)
        return await _midi_vyzva_k_jidlu(suggested, pizza)
    # (original: suggested = 0.0 was here — now handled above)
    # (AUDIT-FIX 2026-06 C1: puvodni definice n/confidence zde odstranena —
    #  presunuta vys, pred blok M279.)

    # History stats
    # V2b-OPRAVY bod 1: jen informativní počty pro kartu (⛔ nevstupují do
    # dávky) — i tady každé jídlo nejvýš jednou (nejnovější protokol), ať
    # souběhová duplicita nezdvojí „výskyty" a „úspěšné".
    all_proto_r = await db.execute(
        select(MealProtocol)
        .where(
            MealProtocol.user_id == user_id,
            MealProtocol.meal_id == meal_id,
            MealProtocol.outcome_evaluated == True,  # noqa: E712
            jen_nejnovejsi_protokol_jidla(),
        )
    )
    all_protos = all_proto_r.scalars().all()
    total_occ = len(all_protos)
    successful = sum(1 for p in all_protos if p.success)
    # ⭐ O52 → b (rozhodnutí majitele na konci V2b, PRUBEH.md): úspěšnost na
    # kartě jen z VYHODNOCENÝCH jídel — „nelze posoudit" (`success` NULL,
    # MU03) ⛔ nepatří do jmenovatele (soulad s katalogem /meals/stats).
    # Tvaroh 8× úspěch, 2× neúspěch, 5× nelze posoudit ⇒ 80 %, ne 53 %.
    _vyhodnoceno = sum(1 for p in all_protos if p.success is not None)
    _nelze_posoudit = total_occ - _vyhodnoceno
    avg_peak = round(pystats.mean([p.peak_cgm for p in all_protos if p.peak_cgm]), 1) if all_protos and any(p.peak_cgm for p in all_protos) else None
    avg_peak_time = round(pystats.mean([p.peak_time_min for p in all_protos if p.peak_time_min])) if all_protos and any(p.peak_time_min for p in all_protos) else None

    # M262: Pizza effect detection
    # ⛔ 2026-08-07: `detect_delayed_absorption` nově vrací MĚŘENÍ SLADĚNÉ
    #    S RUČNÍM ZADÁNÍM uživatele (`meals.second_rise_*`). Na tomhle místě
    #    se tím NIC nemění: `pizza` se dál používá VÝHRADNĚ jako informace do
    #    odpovědi a do auditního záznamu `bolus_suggestions`. Do žádné
    #    proměnné, ze které se počítá `suggested` / `icr_suggestion` /
    #    `primary_dose`, se nezapisuje — grepni `pizza` v tomhle souboru.
    #    Kalkulačka je klinické jádro projektu: ručně zadaný
    #    příznak smí spustit PŘIPOMÍNKU, ne změnit počet jednotek.
    #    Hlídá to tests/test_delayed_absorption_2026_08.py.
    #
    # ⭐ 2026-09-02 (VÝSLOVNÝ POKYN MAJITELE): druhá (pizza) dávka nově ŠKÁLUJE
    #    S PORCÍ stejně jako první. Předává se jí TENTÝŽ násobitel a TATÁŽ
    #    reference, ze kterých se počítá `meal_dose` — jinak by se škálovalo
    #    dvakrát nebo podle jiného katalogu (viz „POZOR" v docstringu
    #    `_normalize_first_doses`). ⛔ Na `suggested_dose` se tím NIC nemění:
    #    `pizza` do ní dál nevstupuje (grepni `pizza` v tomhle souboru).
    #    ⛔ Trvalé pravidlo „nesahat na matematiku bolusu" platí dál pro
    #    všechno ostatní; zrušeno bylo výhradně pro tenhle jeden výpočet.
    from services.meal_protocol_service import detect_delayed_absorption
    pizza = await detect_delayed_absorption(
        db, user_id, meal_id,
        portion_multiplier=portion_multiplier,
        catalog_portion_value=catalog_portion_value,
    )
    # ⭐ B8.4 bod 5 (2. 10. 2026): denní dávka + „druhá dávka nad 40 % TDD"
    # do pizza výstupu — jen INFORMACE pro kartu a notifikaci. ⛔ `pizza` do
    # `suggested` / `primary_dose` dál nevstupuje; TDD je tentýž jako stropy.
    from services.meal_protocol_service import pridej_tdd40
    pizza = pridej_tdd40(pizza, tdd)

    # M280: ICR-based suggestion (if carbs_grams available)
    # AUDIT-FIX 2026-06 C4: ICR vetev nove prochazi STEJNYMI guardraily jako
    # MIDI vetev (G4 nizka CGM, relativni cap, G2 kombIOB, G5, G_abs_cap)
    # pres sdilenou _apply_shared_guardrails(). Puvodni jediny guard
    # max(0.5, min(x, icr_dose*2)) neodecital IOB stropy a PODLAZOVAL na
    # 0.5 U i pri ciste zaporne potrebe (vysoke IOB / nizka CGM) — nove se
    # pri ciste potrebe < 0 doporuci 0 U / "snez sacharidy" (M279 logika).
    # ⭐ 2026-09-25 (C05 / Q5 A): presna nula = 0 U BEZ vyzvy k jidlu.
    # Hard block hypo (C3/G3) plati globalne — resi se early-returnem vyse.
    icr_suggestion = None
    _iob_strop_icr: dict | None = None
    _icr_before_caps: float | None = None
    # ⛔ ČISTĚ DIAGNOSTICKÉ (2026-08-31): pamatujeme si, jestli ICR vůbec bylo
    # k dispozici, ať umíme uživateli VYSVĚTLIT, proč dávka nevznikla. Do
    # výpočtu tahle proměnná NEVSTUPUJE (jen do textu `message` níže).
    _icr_available = False
    _icr_dose_bplus: float | None = None
    if carbs_grams is not None and carbs_grams > 0:
        icr_val, icr_src = await _get_user_icr(db, user_id)
        _icr_available = bool(icr_val and icr_val > 0)
        if icr_val and icr_val > 0:
            icr_dose = round(carbs_grams / icr_val, 1)
            _icr_dose_bplus = icr_dose  # B30.1 f1: jen pro B+ nanečisto
            icr_total = round(icr_dose + correction + iob_adj + trend_adj, 1)
            _icr_before_caps = icr_total
            icr_total = _apply_shared_guardrails(
                icr_total,
                relative_cap=round(icr_dose * 2.0, 1),
                cap_label=tr("bolus.cap.icr"),
                current_cgm=current_cgm,
                current_iob=current_iob,
                tdd=tdd,
                guardrails=guardrails,
                warnings=warnings,
                locale=locale,
                limits=icr_limits,
            )
            # ⭐ C05 / Q5 A (2026-09-25, rozhodnutí majitele): PŘESNÁ NULA
            # (−0,05 < x < +0,05, včetně −0,0) = „0 U, další inzulin není
            # potřeba“ ⛔ BEZ výzvy k jídlu — stejně jako MIDI větev výše.
            # Dřív tu stálo `<= 0` (AUDIT-FIX C4: „čistá potřeba ≤ 0 ⇒ sněz
            # sacharidy“) a `_save_eat_carbs_response` s excess 0 dala díky
            # podlaze max(5, …) vždy „sněz ~5 g“. Týká se i hranice G2
            # (IOB přesně 40 % TDD ⇒ strop stáhne dávku na 0,0 ⇒ nově 0 U;
            # strop zůstává vidět v guardrailech i v `dose_limited`).
            # ⛔ Záporná potřeba ⇒ výzva k jídlu JAKO DNES. ⛔ Nic jiného se
            # ve výpočtu nemění.
            # ⭐ O30 → A (V2c-B): ≤ 0 JEN kvůli stropu G2 ⇒ 0 U „na stropu",
            # ⛔ bez výzvy k jídlu; kladná dávka se stropem ⇒ výrazné varování.
            icr_total, _iob_strop_icr = _uplatni_strop_iob(
                icr_limits, icr_total, current_iob=current_iob, tdd=tdd, tr=tr)
            if _je_presna_nula(icr_total):
                icr_total = 0.0
            if icr_total < 0:
                # AUDIT-FIX C4: cista potreba < 0 → ZADNY inzulin.
                # ⭐ K5-3 (V2b-A1): pod 3 podáními je „Z gramů" HLAVNÍ návrh
                # ⇒ záporná potřeba ze sacharidů = výzva k jídlu, stejně
                # jako když je ICR jediný zdroj (⛔ ne tichá 0 U vedle
                # informativní historie). Od 3 podání beze změny.
                if suggested is None or not _midi_predvybrana:
                    _dl_icr, _dl_icr_warning = _build_dose_limited(
                        icr_limits, original=_icr_before_caps,
                        final=icr_total, locale=locale,
                    )
                    if _dl_icr_warning:
                        warnings.insert(0, _dl_icr_warning)
                    # ICR je jediny zdroj doporuceni → eat-carbs response
                    return await _save_eat_carbs_response(
                        db,
                        user_id=user_id,
                        save_meal_id=_save_meal_id,
                        current_cgm=current_cgm,
                        current_iob=current_iob,
                        current_trend=current_trend,
                        midi_avg=midi_avg,
                        midi_count=n,
                        confidence=confidence,
                        correction=correction,
                        iob_adj=iob_adj,
                        trend_adj=trend_adj,
                        guardrails=guardrails,
                        warnings=warnings,
                        meal_dose=icr_dose,
                        matched_iob=matched_iob,
                        free_iob=free_iob,
                        iob_breakdown=_iob_breakdown,  # FÁZE 0 (informativní)
                        excess_insulin=abs(icr_total),
                        isf_value=isf_value,
                        pizza=pizza,
                        cgm_stale=_cgm_stale,  # A1
                        iob_diag=_iob_diag,  # A2
                        iob_authority_uncertain=_iob_authority_uncertain,  # GB-001
                        iob_authority_reason=_iob_authority_reason,  # GB-001
                        server_ledger_behind=_server_ledger_behind,  # GB-001
                        locale=locale,
                        dose_limited=_dl_icr,
                        isf_evidence=_isf_evidence,  # NEW10 (V2c-B)
                        target_cgm=target_cgm,  # V2c-OPRAVY-2 S1 a)
                        midi_avg_new=_midi_avg_new,  # B3 nanečisto
                        # OPR-1 bod 4: B+ nanečisto i u výzvy k jídlu.
                        bplus=await _spocti_bplus("icr", icr_dose),
                    )
                icr_total = 0.0
            # ⛔ G6-style min floor (elif icr_total < 0.5 → 0.5) ODSTRANEN
            #    2026-09-16 spolu s podlahou v MIDI vetvi. Duvody a rozhodnuti
            #    majitele viz dlouhy komentar u "G6 (min dose floor) — ODSTRANEN"
            #    vyse v tomhle souboru. ⛔ NEVRACET bez rozhodnuti.
            #    ⭐ Kladna davka se ted ukaze tak, jak vysla z vypoctu.
            icr_suggestion = {
                "dose": round(icr_total, 1),
                "icr": round(icr_val, 1),
                "icr_source": icr_src,  # M311c: "manual" / "rule_500"
                "carbs_grams": carbs_grams,
            }

    # Primary source — ⭐ K5-3 (V2b-A1, nahrazuje D004): historie je hlavní
    # (předvybraná) až od 3 úspěšných podání; pod tím „Z gramů" (ICR), pokud
    # ICR návrh vznikl. Když ICR není (bez sacharidů / bez ICR), zůstává
    # jediným zdrojem historie jako dosud (bez sacharidů ji pod 3 podáními
    # stejně zastaví G7). ⭐ `midi_suggestion` se posílá VŽDY, když vznikl —
    # záložka „Z historie" nesmí zmizet (R2 A(3)).
    # ⭐ O49 (V2c-B): záporná informativní historie odložená výš — když ICR
    # návrh nevznikl, je historie jediný zdroj ⇒ výzva k jídlu jako dřív.
    if _midi_zaporne_odlozeno is not None and icr_suggestion is None:
        return await _midi_vyzva_k_jidlu(_midi_zaporne_odlozeno, pizza)

    if suggested is not None and (_midi_predvybrana or icr_suggestion is None):
        primary_source = "midi"
        primary_dose = suggested
    elif icr_suggestion:
        primary_source = "icr"
        primary_dose = icr_suggestion["dose"]
    else:
        primary_source = "none"
        primary_dose = None
    # C05 / Q5 A: návrh vznikl a je přesně 0 U (záporné už odešlo výše jako
    # výzva k jídlu). Jen příznak do odpovědi — viz „no_more_insulin_needed“.
    # ⭐ O30 → A (V2c-B): strop G2 hlavního návrhu — výrazné varování na
    # ZAČÁTEK `warnings`; „0 U na stropu" ⛔ není „další inzulin není potřeba".
    _iob_strop = (
        _iob_strop_icr if primary_source == "icr"
        else _iob_strop_midi if primary_source == "midi" else None
    )
    _no_more_insulin = (
        primary_dose is not None and _je_presna_nula(primary_dose)
        and not (_iob_strop and _iob_strop["na_strope"])
    )

    # === „PROČ NENÍ DÁVKA" (2026-08-31) — INFORMATIVNÍ, dávku NEMĚNÍ ==========
    # Tahle (plná) odpověď dosud klíč `message` VŮBEC neměla. Když kalkulačka
    # doběhla až sem a přesto nevznikl žádný návrh (`primary_source == "none"`),
    # dostal mobil `suggested_dose: null` bez jediného slova vysvětlení a ukázal
    # jen „Nedostatek dat." — typicky NOVÉMU uživateli, kterému stačilo opsat
    # ICR/ISF od diabetoložky do pacientského profilu.
    # ⛔ Nemění se ŽÁDNÁ podmínka ani žádné číslo; jen se pojmenuje, co chybí.
    _no_dose_message = None
    # Strojově čitelný seznam toho, co chybí — ať mobil umí nabídnout SPRÁVNOU
    # akci (otevřít profil / doplnit sacharidy), ne jen zobrazit text.
    _missing_inputs: list[str] = []
    if primary_dose is None:
        if not _has_carbs:
            _missing_inputs.append("carbs")
        if not _icr_available:
            _missing_inputs.append("icr")
        if not isf_value:
            _missing_inputs.append("isf")
        if n < 3:
            _missing_inputs.append("meal_history")
        if not _has_carbs:
            # ⭐ U14 / F7: jen výběr textu (viz `_text_bez_sacharidu`).
            _no_dose_message = tr(_text_bez_sacharidu(
                "bolus.no_dose.needs_carbs", catalog_carbs_grams), total=total_occ)
        elif not _icr_available:
            _no_dose_message = tr("bolus.no_dose.needs_icr", total=total_occ)
        else:
            _no_dose_message = tr("bolus.no_dose.generic")

    # === INCIDENT-PORTION #3: cap NESMÍ ořezávat potichu ===
    # Uživatel viděl 4. 7. jen "14,4 U" — nikde nebylo, že to bylo sraženo ze
    # ~400 U. Strukturované pole `dose_limited` (původní i výsledná hodnota +
    # které stropy zasáhly) jde do odpovědi VŽDY a hlasité varování se vkládá
    # na ZAČÁTEK `warnings`, aby nezapadlo mezi disclaimery.
    if primary_source == "icr":
        _limits_for_response, _before_caps = icr_limits, _icr_before_caps
    else:
        _limits_for_response, _before_caps = midi_limits, _midi_before_caps
    dose_limited, _dose_limited_warning = _build_dose_limited(
        _limits_for_response, original=_before_caps, final=primary_dose,
        locale=locale,
    )
    if _dose_limited_warning:
        warnings.insert(0, _dose_limited_warning)
    if _iob_strop:
        warnings.insert(0, _iob_strop["text"])
    # ⭐ B2 „dvojí kontrola": kód upozornění 40 % TDD jen podle HLAVNÍHO
    # návrhu (do `guardrails_applied` i do `bolus_suggestions`).
    if dose_limited.get("warned") and "G_tdd40_warning" not in guardrails:
        guardrails.append("G_tdd40_warning")
    # ⭐ B2 bod 4 + NOC-OTAZKY B6: TDD neznámý ⇒ platí jen 30 U a kontrola
    # 40 % neběží — appka to ŘEKNE (nic potichu). Jen když návrh vznikl a je
    # kladný (u 0 U / bez návrhu by věta nic neříkala).
    if (not (tdd and tdd > 0) and primary_dose is not None
            and primary_dose > 0):
        _tdd_neznam = tr("bolus.tdd40_unknown")
        if _tdd_neznam not in warnings:
            warnings.append(_tdd_neznam)
    if _dose_limited_warning:
        # LOG01 (V5-C, rozhodnutí Q22 B): jen FAKT „pojistka zasáhla" + důvod
        # (které guardraily) + meal_id. ⛔ Žádná čísla dávky ani porcí
        # (original/final/portions) — ta jsou v DB (`bolus_suggestions`,
        # `dose_limited` v odpovědi). ⚠️ Jen logovací řádek, výpočet beze změny.
        logger.warning(
            "suggest.dose_limited", user_id=user_id, meal_id=meal_id,
            severity=dose_limited["severity"],
            events=[e["guardrail"] for e in dose_limited["events"]],
        )

    # ⭐ B30.1 fáze 1 — B+ NANEČISTO (O3, DK12, M-015; A9–A11). Spočítá se
    # VEDLE hlavního návrhu (MIDI i ICR větev) a jen se uloží. ⛔ `primary_dose`,
    # `suggested`, `iob_adj` ani nic v odpovědi se tím NEMĚNÍ (O15: do výpočtu
    # až po datech a novém souhlasu majitele). ⛔ FAIL-SAFE: chyba ⇒ None.
    # ⭐ OPR-1 bod 4: výběr základu / stropu je jen v `_bplus_zaklad_a_strop`
    # (přes `_spocti_bplus`, sdílené s výzvou k jídlu).
    _bplus: dict | None = None
    if primary_dose is not None:
        _bplus = await _spocti_bplus(primary_source, _icr_dose_bplus)

    # ⭐ OPR-1 bod 7 (NOC-B2-02): upozornění 40 % TDD i u VEDLEJŠÍ záložky
    # („Z gramů" / „Z historie"), stejnou logikou jako hlavní návrh. Pole
    # `tdd40_warning` se přidá JEN když upozornění platí (jinak odpověď
    # beze změny). ⛔ Jen text — dávky ani `guardrails` se nemění.
    _tdd40_midi = (
        _upozorneni_tdd40_zalozky(midi_limits, suggested, tr)
        if suggested is not None and primary_source != "midi" else None
    )
    _tdd40_icr = (
        _upozorneni_tdd40_zalozky(icr_limits, icr_suggestion["dose"], tr)
        if icr_suggestion and primary_source != "icr" else None
    )
    if _tdd40_icr:
        icr_suggestion = {**icr_suggestion, "tdd40_warning": _tdd40_icr}

    # Save suggestion to DB
    # Sprint 7 hotfix: pass _save_meal_id (None when meal_id==0) to avoid
    # FK violation against meals.id for food-DB / barcode items.
    suggestion = BolusSuggestion(
        user_id=user_id,
        meal_id=_save_meal_id,
        current_cgm=current_cgm,
        current_iob=current_iob,
        current_trend=current_trend,
        midi_avg=midi_avg,
        midi_count=n,
        correction_dose=correction,
        iob_adjustment=iob_adj,
        trend_adjustment=trend_adj,
        suggested_dose=primary_dose or 0,
        confidence=confidence,
        guardrails_triggered=guardrails,
        # 2026-08-07: `detected` je nově VÝSLEDEK (měření sladěné s ručním
        # zadáním uživatele) — tj. přesně to, co appka uživateli řekla.
        # `..._source` říká, čím to bylo podložené, ať to jde v reportu
        # rozlišit. ⛔ Ani jedno pole nevstupuje do `suggested_dose`; obojí
        # se sem jen ZAPISUJE, dávka je spočítaná o stovky řádků výš.
        delayed_absorption=pizza.get("detected", False),
        delayed_absorption_source=pizza.get("source"),
        # Jednotky druhé dávky = jen z měření (`avg_second_dose` deklarace
        # nikdy neplní). Čas připomínky smí následovat uživatele.
        suggested_second_dose=pizza.get("avg_second_dose"),
        suggested_second_delay_min=pizza.get("suggested_notification_delay_min"),
        # ⭐ B3: s čím návrh počítal + nový základ nanečisto (⛔ do dávky ne).
        isf_used=isf_value,
        target_used=target_cgm,
        midi_avg_new=_midi_avg_new,
        # ⭐ B30.1 f1: B+ nanečisto (⛔ do dávky ne; NULL = nepočítalo se).
        davka_bplus=(_bplus or {}).get("davka"),
        iob_jidlo_pouzity=(_bplus or {}).get("iob_jidlo"),
        iob_korekce_pouzity=(_bplus or {}).get("iob_korekce"),
    )
    db.add(suggestion)
    await db.commit()
    await db.refresh(suggestion)
    _lap("response_ready")

    return {
        "suggestion_id": suggestion.id,
        "suggested_dose": primary_dose,
        "primary_source": primary_source,
        # 2026-08-31: „proč není dávka" — None, když návrh vznikl (klient se pak
        # chová přesně jako dřív). Viz blok výše; informativní, dávku nemění.
        "message": _no_dose_message,
        "missing_inputs": _missing_inputs,
        # ⭐ C05 / Q5 A (2026-09-25): PŘESNÁ NULA = „0 U, další inzulin není
        # potřeba“ — pozitivní tvrzení, ⛔ ne „nedostatek dat“ a ⛔ ne výzva
        # k jídlu. Jen informace do odpovědi, číslo dávky se tím nemění.
        # Starší mobil pole ignoruje (`reason` čte jen u eat_carbs_instead).
        "no_more_insulin_needed": _no_more_insulin,
        "reason": (
            tr("bolus.zero_dose_reason") if _no_more_insulin
            else (_iob_strop["reason"] if _iob_strop else None)
        ),
        # ⭐ O30 → A (V2c-B): strop G2 zasáhl hlavní návrh — {iob,
        # davka_bez_stropu, davka_se_stropem, strop_u, na_strope, text,
        # reason}; None = strop nezasáhl. UI MUSÍ `text` ukázat výrazně.
        "iob_strop": _iob_strop,
        # ⭐ NEW10–NEW12 (V2c-B, K5-1 bod 7 + K5-2): původ ISF — VŽDY.
        "isf_evidence": _isf_evidence,
        # M280: dual suggestions
        "midi_suggestion": {
            "dose": suggested,
            "confidence": confidence,
            # ⭐ K5-3: počet úspěšných PODÁNÍ (jídla s vlastní dávkou).
            "count": n,
            "midi_cluster": _midi_cluster,          # M312b
            "current_iob_bucket": _iob_bucket,      # M312b
            # ⭐ K5-3 (V2b-A1): True = záložka „Z historie" je jen
            # informativní (hlavní je „Z gramů"); uživatel ji smí zvolit.
            "informativni": primary_source != "midi",
            "min_podani": MIDI_PREDVYBER_MIN_PODANI,
            # ⭐ O49 (V2c-B): klíč `zaporna_potreba_u` jen když pod 3
            # podáními vyšla historie záporně („z historie by vyšlo −1 U");
            # `dose` je pak 0,0 a výzvu k jídlu ⛔ nedělá (rozhoduje ICR).
            **({"zaporna_potreba_u": _midi_zaporne_odlozeno}
               if _midi_zaporne_odlozeno is not None else {}),
            # ⭐ OPR-1 bod 7: jen když upozornění 40 % TDD platí (vedlejší záložka).
            **({"tdd40_warning": _tdd40_midi} if _tdd40_midi else {}),
        } if suggested is not None else None,
        "icr_suggestion": icr_suggestion,
        "breakdown": {
            "meal_dose": meal_dose,
            "correction": correction,
            "iob_adjustment": iob_adj,
            "trend_adjustment": trend_adj,
            "guardrails_applied": guardrails,
            "target_cgm": target_cgm,       # M311b
            "isf": isf_value,               # M311b
            "isf_source": isf_source,       # M311b: "manual" / "computed" / "rule_100"
            # Sprint 7 FIX-4: matched/free IOB split for transparency in UI
            # A2: iob_total je nově SERVEROVÝ IOB (autoritativní); iob_client
            # + iob_diag jsou jen diagnostika klientské hodnoty.
            "iob_total": round(current_iob, 2),
            "iob_matched": matched_iob,
            "iob_free": round(free_iob, 2),
            # GB-001: při nejisté autoritě je iob_total konzervativní
            # max(server, client) — nelže se, že jde o serverový IOB.
            "iob_source": (
                "server" if not _iob_authority_uncertain
                else "conservative_max"
            ),  # A2 + GB-001
            "iob_client": round(_client_iob, 2),  # A2 diagnostika
            "iob_diag": _iob_diag,               # A2: neprázdné když |klient−server|>0.3
            # GB-001 diagnostika: IOB jen z nesynchronizovaných dávek klienta
            # (None = starý klient bez ledger digestu).
            "iob_client_unsynced": client_unsynced_iob,
            # ⭐ B3 NANEČISTO: nový základ „Z historie" (medián části
            # „jídlo", bez korekce a IOB z historie) — jen informace pro
            # šedý řádek na kartě. ⛔ Do dávky nevstupuje. None = nelze.
            "historie_novy_zaklad": _novy_zaklad,
        },
        # FÁZE 0 atribuce IOB (2026-08-26) — INFORMATIVNÍ rozpad aktivního
        # inzulinu na „kryje předchozí jídlo" vs „volná korekce".
        # ⛔ Dávka se tím NEMĚNÍ (viz build_iob_breakdown). None = atribuci
        # se nepodařilo spočítat → klient se chová jako dřív.
        "iob_breakdown": _iob_breakdown,
        "cgm_stale": _cgm_stale,  # A1: UI má vyzvat k ručnímu změření
        # INCIDENT-PORTION #3: kterýkoli cap, co změnil dávku, i s PŮVODNÍ
        # hodnotou. `limited=True` → UI MUSÍ zobrazit `message` výrazně.
        "dose_limited": dose_limited,
        # Poměr, kterým se násobila historická dávka (1.0 = katalogová porce),
        # + jak byl určen. Diagnostika pro UI i pro audit.
        "portion_multiplier": (
            round(portion_multiplier, 4) if portion_multiplier is not None else None
        ),
        "portion_basis": portion_basis,
        # GB-001: fail-closed signál pro UI — při True klient NEMÁ ukázat
        # číslo, ale stav "ověř/slaď dávky a přepočítej".
        "iob_authority_uncertain": _iob_authority_uncertain,
        "iob_authority_reason": _iob_authority_reason,
        "server_ledger_behind": _server_ledger_behind,
        "confidence": confidence,
        "midi_avg": midi_avg,
        "midi_count": n,
        "history": {
            "total_occurrences": total_occ,
            "successful": successful,
            "avg_peak": avg_peak,
            "avg_peak_time_min": avg_peak_time,
            # O52: jmenovatel = jen vyhodnocená; None = nic vyhodnoceného (⛔ ne 0 %).
            "success_rate_pct": (
                round(successful / _vyhodnoceno * 100, 1) if _vyhodnoceno > 0
                else (None if total_occ > 0 else 0)
            ),
            "evaluated": _vyhodnoceno,
            "nelze_posoudit": _nelze_posoudit,
            "tar_rate_pct": round(sum(1 for p in all_protos if p.tar_episode) / total_occ * 100, 1) if total_occ > 0 else 0,
        },
        "delayed_absorption": pizza,
        "warnings": warnings,
        "pre_bolus_min": 10,
    }


#: ⭐ B10: hodnoty `bolus_suggestions.druh` (migrace 0100). NULL / chybějící
#: u starých řádků = `jidlo` (server_default).
DRUH_JIDLO = "jidlo"
DRUH_KOREKCE = "korekce"

#: ⭐ B10: stav odpovědi kalkulačky korekce (třístavovost DK11: návrh /
#: vědomě nenabízíme proč / nevíme proč).
KOREKCE_STAV_DAVKA = "davka"            # kladná korekce (číslo)
KOREKCE_STAV_NULA = "nula"              # 0 U — další inzulin není potřeba
KOREKCE_STAV_NA_STROPE = "na_strope"    # 0 U — aktivní inzulin na stropu G2
KOREKCE_STAV_HYPO = "hypo"              # G3: CGM < 3,9 ⇒ ošetři hypo
KOREKCE_STAV_SMESNY = "smesny_inzulin"  # GB-003: nelze modelovat
KOREKCE_STAV_NEVIM_CGM = "nevim_cgm"    # A1: CGM není čerstvá
KOREKCE_STAV_NEVIM_IOB = "nevim_iob"    # GB-001: možná nesynchronizovaná dávka
KOREKCE_STAV_NEVIM_ISF = "nevim_isf"    # chybí ISF


@_s_iob_parametry  # B7: volitelné iob_parametry= (router)
async def korekce_dose(
    db: AsyncSession,
    user_id: int,
    *,
    current_cgm: float,
    current_iob: float,
    current_trend: str,
    current_trend_rate: float,
    current_cgm_timestamp: datetime | None = None,
    cgm_fresh: bool | None = None,
    client_unsynced_iob: float | None = None,
    client_dose_count_5h: int | None = None,
    client_max_dose_ts: datetime | None = None,
    locale: str | None = None,
) -> dict:
    """⭐ B10 (medicínský audit 2026-10, kolo 10 „O9 ano"): KALKULAČKA KOREKCE
    BEZ JÍDLA (tlačítko „Korekce" na hlavní obrazovce).

    Proč: téměř všechny korekce ve zkušebních datech vznikly bez návrhu appky (dotaz 6) a 43 %
    z nich bylo o víc než 1 U větších, než by spočítala appka i s aktivním
    inzulinem (hypo do 3 h 23 % × 6–14 %).

    ⛔ ŽÁDNÁ NOVÁ MATEMATIKA. Stejný vzorec a pojistky jako korekční část
    návrhu k jídlu — volá se TATÁŽ funkce :func:`korekcni_cast` a TATÁŽ
    :func:`_apply_shared_guardrails` / :func:`_uplatni_strop_iob`:

        dávka = round(korekce_po_G9 + (−celý IOB) + trend, 1)

    Pojistky (NOC-OTAZKY A4): G3 hypo blok, GB-003 směsný inzulin, A1
    ``G_cgm_stale``, GB-001 ``G_iob_unsynced``, G4, G2 jen při IOB > 0 (A1)
    + B2.1, G5, G_abs 30 U, upozornění 40 % TDD (B2), G9 (škálování
    + trend), G10 (stacking). G1 (relativní strop k jídlu) nemá smysl —
    žádné jídlo ⇒ ``relative_cap=None``.

    Rozdíly proti návrhu k jídlu (rozhodnutí majitele, ne matematika):
      * B14: korekce − IOB ≤ 0 NEBO CGM není nad korekčním cílem ⇒
        „0 U — další inzulin není potřeba", ⛔ BEZ výzvy k sacharidům
        (výzva jen u G3 < 3,9).
      * DK11: stará CGM / nejistý aktivní inzulin / chybějící ISF ⇒ ⛔ žádné
        číslo, ale „nevím — proč" (u jídla by se jen vypustila korekce —
        tady by z korekce nezbylo nic, tichá 0 by lhala).

    Uloží ``BolusSuggestion`` s ``meal_id=None`` a ``druh='korekce'`` (B15)
    ⇒ podaná korekce jde přes stávající ``/confirm``. Upozornění B9 a „Na
    pero" (B6) doplní router z hotové odpovědi (jako u ``/suggest``).
    """
    tr = translator(locale)
    warnings: list[str] = [tr("bolus.disclaimer.v1")]  # G11: disclaimer VŽDY
    guardrails: list[str] = []
    limits: list[dict] = []

    def _bez_cisla(stav: str, message: str, **extra) -> dict:
        """Odpověď BEZ čísla (nevíme / nenabízíme) — DK11: vždy s důvodem."""
        out = {
            "suggestion_id": None,
            "druh": DRUH_KOREKCE,
            "stav": stav,
            "suggested_dose": None,
            "message": message,
            "reason": message,
            "no_more_insulin_needed": False,
            "eat_carbs_instead": False,
            "breakdown": {"guardrails_applied": list(guardrails)},
            "iob_strop": None,
            "isf_evidence": None,
            "cgm_stale": False,
            "iob_authority_uncertain": False,
            "iob_authority_reason": None,
            "server_ledger_behind": False,
            "dose_limited": dict(_EMPTY_DOSE_LIMITED),
            "confidence": "insufficient",
            "warnings": warnings,
        }
        out.update(extra)
        return out

    # G3 — hypo HARD BLOCK (stejně jako `suggest_dose`): 0 U + ošetři hypo.
    if current_cgm < 3.9:
        guardrails.append("G3_hypo_block")
        hypo_msg = tr("bolus.hypo_block.v1")
        warnings.insert(0, "⚠️ " + hypo_msg)
        suggestion = BolusSuggestion(
            user_id=user_id, meal_id=None, druh=DRUH_KOREKCE,
            current_cgm=current_cgm, current_iob=current_iob,
            current_trend=current_trend,
            midi_avg=None, midi_count=0,
            correction_dose=0.0, iob_adjustment=0.0, trend_adjustment=0.0,
            suggested_dose=0, confidence="high",
            guardrails_triggered=list(guardrails),
            delayed_absorption=False,
        )
        db.add(suggestion)
        await db.commit()
        await db.refresh(suggestion)
        return {
            **_bez_cisla(KOREKCE_STAV_HYPO, hypo_msg),
            "suggestion_id": suggestion.id,
            "suggested_dose": 0,
            "eat_carbs_instead": True,
            "recommended_carbs_g": 15,  # ADA: ~15 g rychlých sacharidů
            "confidence": "high",
            "breakdown": {
                "correction": 0.0, "iob_adjustment": 0.0,
                "trend_adjustment": 0.0,
                "guardrails_applied": list(guardrails),
                "iob_total": round(current_iob, 2),
            },
        }

    # GB-003 — směsný inzulin: návrh nevznikne (jako u jídla).
    if await _has_recent_mixed_insulin(db, user_id, now=datetime.now(timezone.utc)):
        guardrails.append("G_mixed_insulin_unsupported")
        mixed_msg = _text_smesny_inzulin(locale)
        warnings.insert(0, mixed_msg)
        return _bez_cisla(KOREKCE_STAV_SMESNY, mixed_msg, confidence="low")

    # A1 — CGM není čerstvá ⇒ „nevím" (DK11; NOC-OTAZKY A4).
    _now = datetime.now(timezone.utc)
    if _is_cgm_stale(cgm_fresh, current_cgm_timestamp, _now):
        guardrails.append("G_cgm_stale")
        msg = tr("korekce.nevim_cgm")
        warnings.insert(0, tr("bolus.cgm_stale.v1"))
        return _bez_cisla(KOREKCE_STAV_NEVIM_CGM, msg, cgm_stale=True,
                          breakdown={"guardrails_applied": list(guardrails)})

    # A2 + GB-001 — serverový IOB je autoritativní; při rozporu „nevím".
    _client_iob = current_iob
    server_iob = await _compute_server_iob(db, user_id)
    current_iob, _iob_ok, _iob_detail = _reconcile_iob_authority(
        client_iob=_client_iob,
        server_iob=server_iob,
        client_unsynced_iob=client_unsynced_iob,
        client_dose_count_5h=client_dose_count_5h,
        client_max_dose_ts=client_max_dose_ts,
    )
    if not _iob_ok:
        guardrails.append("G_iob_unsynced")
        reason = tr("bolus.iob_unsynced.v1")
        warnings.insert(0, "⚠️ " + reason)
        logger.warning(
            "korekce.iob_authority_uncertain", user_id=user_id,
            client_iob=_client_iob, server_iob=server_iob,
            iob_for_math=current_iob, detail=_iob_detail,
        )
        return _bez_cisla(
            KOREKCE_STAV_NEVIM_IOB, tr("korekce.nevim_iob"),
            iob_authority_uncertain=True, iob_authority_reason=reason,
            server_ledger_behind=True, confidence="low",
            breakdown={"guardrails_applied": list(guardrails),
                       "iob_total": round(current_iob, 2),
                       "iob_source": "conservative_max"},
        )

    # Korekční cíl + ISF — STEJNÝ výběr jako návrh k jídlu (`_vyber_korekce`).
    target_cgm, isf_value, isf_warning, isf_source, _isf_evidence = (
        await _vyber_korekce(db, user_id, locale=locale, current_cgm=current_cgm))
    if isf_warning:
        warnings.append(isf_warning)
    if not (isf_value and isf_value > 0):
        return _bez_cisla(
            KOREKCE_STAV_NEVIM_ISF, tr("korekce.nevim_isf"),
            isf_evidence=_isf_evidence,
            missing_inputs=["isf"],
            breakdown={"guardrails_applied": list(guardrails),
                       "target_cgm": target_cgm, "isf": isf_value,
                       "isf_source": isf_source,
                       "iob_total": round(current_iob, 2)},
        )

    # ⭐ JEDINÁ kopie výpočtu korekce (sdílená s `suggest_dose`).
    _kc = korekcni_cast(
        current_cgm=current_cgm, target_cgm=target_cgm, isf_value=isf_value,
        current_iob=current_iob, current_trend=current_trend,
        current_trend_rate=current_trend_rate, cgm_stale=False,
        iob_authority_uncertain=False,
        guardrails=guardrails, warnings=warnings, tr=tr,
    )
    correction = _kc["correction"]
    iob_adj = _kc["iob_adj"]
    trend_adj = _kc["trend_adj"]
    # Stejný tvar jako `suggest_dose` (jídlo 0 U): round(korekce + IOB + trend).
    vypocet = round(correction + iob_adj + trend_adj, 1)

    tdd = await _get_avg_tdd(db, user_id)
    _iob_strop: dict | None = None
    pod_cilem = not (current_cgm > target_cgm)
    # ⭐ R2 (OPR-2, NOC-B10-03, 3. 10. 2026; 🔒 potvrzeno majitelem 2. 10.):
    # podmínka B14 BEZ trendu — když aktivní inzulin pokryje korekci
    # (`round(korekce + iob_adj, 1) ≤ 0`), je to „0 U — aktivní inzulin
    # pokryje" a trend ⛔ nesmí z nuly udělat kladnou dávku. Trend se uplatní
    # jen v kladné dávce. Mění číslo jen na stránce Korekce (směr dolů);
    # `/suggest` (golden) beze změny.
    bez_trendu = round(correction + iob_adj, 1)
    if (pod_cilem or bez_trendu <= 0 or _je_presna_nula(bez_trendu)
            or vypocet <= 0 or _je_presna_nula(vypocet)):
        # ⭐ B14: „0 U — další inzulin není potřeba", ⛔ bez výzvy k jídlu.
        stav = KOREKCE_STAV_NULA
        davka = 0.0
        if pod_cilem:
            vysvetleni = tr("korekce.nula.pod_cilem", cgm=current_cgm,
                            cil=target_cgm)
        elif round(_kc["correction_bez_g9"] + iob_adj, 1) > 0:
            # ⭐ NOC-B10-04 (noc 3. 10. 2026): korekce (před škálováním G9)
            # − aktivní inzulin je kladná, nulu udělal až POKLES (G9 / trend)
            # ⇒ ⛔ nepsat, že ji pokryje aktivní inzulin. Jen text, číslo
            # beze změny.
            vysvetleni = tr("korekce.nula.pokles")
        else:
            vysvetleni = tr("korekce.nula.iob_pokryva",
                            iob=round(current_iob, 1))
        # ⭐ NOC-B10-05 (noc 3. 10. 2026, A4): varování G5 „vysoký aktivní
        # inzulin" i ve stavu 0 U (dřív jen při kladné dávce přes
        # `_apply_shared_guardrails`). Jen text, dávka beze změny.
        if (tdd and tdd > 0 and current_iob > tdd * 0.2
                and "G5_high_iob_warning" not in guardrails):
            guardrails.append("G5_high_iob_warning")
            warnings.append(tr("bolus.high_iob"))
    else:
        # Sdílené pojistky (G4, G2 jen při IOB > 0 + G5, G_abs 30 U,
        # upozornění 40 % TDD). G1 nemá k čemu se vztahovat (bez jídla).
        davka = _apply_shared_guardrails(
            vypocet, relative_cap=None, cap_label="",
            current_cgm=current_cgm, current_iob=current_iob, tdd=tdd,
            guardrails=guardrails, warnings=warnings, locale=locale,
            limits=limits,
        )
        davka, _iob_strop = _uplatni_strop_iob(
            limits, davka, current_iob=current_iob, tdd=tdd, tr=tr)
        if _je_presna_nula(davka):
            davka = 0.0
        vysvetleni = None
        if _iob_strop and _iob_strop["na_strope"]:
            stav = KOREKCE_STAV_NA_STROPE
        elif davka <= 0:
            # Nemělo by nastat (G4 kladnou dávku nezmění na zápornou), ale
            # nic potichu: 0 U s vysvětlením jako výš.
            stav = KOREKCE_STAV_NULA
            davka = 0.0
            vysvetleni = tr("korekce.nula.iob_pokryva", iob=round(current_iob, 1))
        else:
            stav = KOREKCE_STAV_DAVKA

    dose_limited, _dl_warning = _build_dose_limited(
        limits, original=vypocet, final=davka, locale=locale)
    if _dl_warning:
        warnings.insert(0, _dl_warning)
    if _iob_strop:
        warnings.insert(0, _iob_strop["text"])
    if dose_limited.get("warned") and "G_tdd40_warning" not in guardrails:
        guardrails.append("G_tdd40_warning")
    if not (tdd and tdd > 0) and davka > 0:
        warnings.append(tr("bolus.tdd40_unknown"))

    # G10: stacking — ≥ 2 rychlé bolusy za 60 min (stejný dotaz jako u jídla).
    recent_r = await db.execute(
        select(func.count(InsulinDose.id))
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.insulin_type == "rapid",
            InsulinDose.timestamp >= datetime.now(timezone.utc) - timedelta(minutes=60),
        )
    )
    if (recent_r.scalar() or 0) >= 2:
        guardrails.append("G10_stacking_alert")
        warnings.append(tr("bolus.stacking"))

    suggestion = BolusSuggestion(
        user_id=user_id,
        meal_id=None,
        druh=DRUH_KOREKCE,
        current_cgm=current_cgm,
        current_iob=current_iob,
        current_trend=current_trend,
        midi_avg=None,
        midi_count=0,
        correction_dose=correction,
        iob_adjustment=iob_adj,
        trend_adjustment=trend_adj,
        suggested_dose=davka,
        confidence="high",
        guardrails_triggered=guardrails,
        delayed_absorption=False,
        isf_used=isf_value,
        target_used=target_cgm,
    )
    db.add(suggestion)
    await db.commit()
    await db.refresh(suggestion)

    _no_more = stav == KOREKCE_STAV_NULA
    return {
        "suggestion_id": suggestion.id,
        "druh": DRUH_KOREKCE,
        "stav": stav,
        "suggested_dose": davka,
        "message": None,
        "reason": (
            tr("bolus.zero_dose_reason") if _no_more
            else (_iob_strop["reason"] if _iob_strop else None)
        ),
        "vysvetleni": vysvetleni,
        "no_more_insulin_needed": _no_more,
        "eat_carbs_instead": False,
        "iob_strop": _iob_strop,
        "isf_evidence": _isf_evidence,
        "breakdown": {
            "correction": correction,
            "correction_bez_g9": _kc["correction_bez_g9"],
            "predicted_cgm_30": (
                round(_kc["predicted_cgm_30"], 1)
                if _kc["predicted_cgm_30"] is not None else None
            ),
            "iob_adjustment": iob_adj,
            "trend_adjustment": trend_adj,
            "vypocet": vypocet,
            "guardrails_applied": guardrails,
            "target_cgm": target_cgm,
            "isf": isf_value,
            "isf_source": isf_source,
            "iob_total": round(current_iob, 2),
            "iob_source": "server",
            "iob_client": round(_client_iob, 2),
        },
        "cgm_stale": False,
        "dose_limited": dose_limited,
        "iob_authority_uncertain": False,
        "iob_authority_reason": None,
        "server_ledger_behind": False,
        "confidence": "high",
        "warnings": warnings,
    }


async def zaznamenat_odkryti_stropu(
    db: AsyncSession, user_id: int, suggestion_id: int,
    *, now: datetime | None = None,
) -> dict:
    """⭐ B2.1 (O7, kolo 9): uživatel klepl „Ukázat spočtenou dávku (bez
    stropu)" u stropu aktivního inzulinu (G2).

    Zapíše ``bolus_suggestions.strop_odkryt_at`` JEN při PRVNÍM klepnutí
    (NOC-OTAZKY B9) — další klepnutí ani opakovaný požadavek nic nepřepíšou.
    Tenant-scoped (cizí / neexistující návrh ⇒ ``not_found``). Slouží jen
    k rozborům; ⛔ dávku, návrh ani potvrzení nijak neovlivní.
    """
    result = await db.execute(
        select(BolusSuggestion).where(
            BolusSuggestion.id == suggestion_id,
            BolusSuggestion.user_id == user_id,
        )
    )
    suggestion = result.scalar()
    if suggestion is None:
        return {"status": "not_found"}
    if suggestion.strop_odkryt_at is not None:
        return {
            "status": "ok", "first": False,
            "strop_odkryt_at": suggestion.strop_odkryt_at.isoformat(),
        }
    suggestion.strop_odkryt_at = now or datetime.now(timezone.utc)
    await db.commit()
    return {
        "status": "ok", "first": True,
        "strop_odkryt_at": suggestion.strop_odkryt_at.isoformat(),
    }


@_s_iob_parametry  # B7: volitelné iob_parametry= (router)
async def confirm_suggestion(
    db: AsyncSession,
    user_id: int,
    suggestion_id: int,
    actual_dose: float,
    meal_event_id: int | None = None,
    current_cgm: float | None = None,
    current_cgm_timestamp: datetime | None = None,
    current_iob: float | None = None,
    preference: "cgm_source_priority.CgmSourcePreference | None" = None,
) -> dict:
    """Confirm a suggestion via an idempotent state machine (AUD7-008).

    First call: run the full fail-closed revalidation (GB-007 + AUD7-007) and,
    only if it passes, record ``actual_dose`` and pair the injected dose.
    Every subsequent call for the SAME suggestion_id is a pure no-op that
    echoes the original outcome — it must never re-write the audited actual
    dose or attach a second dose to the same suggestion/meal.

    ``suggestion_id`` is the idempotency key; the persisted ``actual_dose`` is
    the state guard. The row is locked FOR UPDATE so two racing confirms
    serialise (the loser observes ``actual_dose`` set and replays). FOR UPDATE
    is a no-op on SQLite (tests) and a real row lock on Postgres (prod).

    ``preference`` (2026-08-25) je uživatelská PRIORITA CGM ZDROJE z profilu —
    předává ji ROUTER, klient ji do requestu podstrčit nemůže. Ovlivňuje
    VÝHRADNĚ to, které řádky glykémie se berou do revalidace („porovnávej
    Dexcom s Dexcomem"), nikdy výpočet dávky. ``None`` = chování beze změny.
    """
    result = await db.execute(
        select(BolusSuggestion)
        .where(BolusSuggestion.id == suggestion_id, BolusSuggestion.user_id == user_id)
        .with_for_update()
    )
    suggestion = result.scalar()
    if suggestion is None:
        return {"status": "not_found"}

    # AUD7-008: idempotent state machine. Once confirmed, return the ORIGINAL
    # persisted result with NO further mutation or dose pairing. Early-return at
    # the very top (before actual_dose is touched and before any meal/dose
    # linking), so a repeated confirm — a retry, a duplicate request, or a
    # later NFC round-trip — can no longer overwrite the audited actual dose /
    # override amount or attach a second dose to the same suggestion/meal.
    #
    # ⭐ M18 / Q9 B (2026-09-25): „SKUTEČNĚ PODÁNO“. Mobil po přijetí návrhu
    # pošle po skenu pera / ruční dávce DRUHÝ confirm se skutečnou sumou —
    # ⛔ BEZ revalidačních polí (pen_scan_helper.dart, insulin_entry_page.dart
    # `_confirmPendingSuggestion`). Dřív se tu to číslo ZAHODILO. Nově:
    #   * replay BEZ current_cgm / current_cgm_timestamp / current_iob
    #     = POZOROVÁNÍ ⇒ `observed_dose`, pokud je ještě NULL (první platí,
    #     retry / jiné číslo nic nepřepíše — stejná filozofie jako AUD7-008);
    #   * replay S revalidačními poli = opakované PŘIJETÍ ⇒ no-op jako dřív.
    # ⛔ `actual_dose` (přijatý plán) ani `override_amount` se NIKDY nemění.
    # ⛔ Do výpočtu dávky, IOB ani párování `observed_dose` nevstupuje.
    if suggestion.actual_dose is not None:
        replay = {
            "status": "confirmed",
            "override_amount": suggestion.override_amount,
            "idempotent_replay": True,
        }
        is_observation = (
            current_cgm is None
            and current_cgm_timestamp is None
            and current_iob is None
        )
        if not is_observation:
            # Opakované PŘIJETÍ — odpověď ZNAK PO ZNAKU jako před 25. 9.
            # (hlídá tests/test_bolus_golden.py::test_confirm_replay_is_a_pure_noop).
            return replay
        observed_recorded = False
        # getattr: ORM řádek atribut má vždy; golden sada podstrkuje
        # SimpleNamespace bez nového pole (test_bolus_golden.py se nemění).
        stored_observed = getattr(suggestion, "observed_dose", None)
        if stored_observed is None:
            suggestion.observed_dose = actual_dose
            await db.commit()
            observed_recorded = True
            logger.info(
                "bolus_suggestion.observed_dose",
                suggestion_id=suggestion_id,
                accepted=suggestion.actual_dose, observed=actual_dose,
            )
        elif abs(float(stored_observed) - float(actual_dose)) > 1e-9:
            # Nic nezmizí potichu: jiné číslo se nepřepíše, ale zaloguje.
            logger.warning(
                "bolus_suggestion.observed_dose_conflict",
                suggestion_id=suggestion_id,
                stored=stored_observed, incoming=actual_dose,
            )
        return {
            **replay,
            "observed_dose": suggestion.observed_dose,
            "observed_recorded": observed_recorded,
        }

    # ---- FIRST and ONLY therapeutic acceptance from here down ----
    # GB-007 + AUD7-007: fail-closed revalidation is mandatory. The suggestion
    # must be fresh AND every clinical input unchanged since it was generated.
    now = datetime.now(timezone.utc)
    created_at = suggestion.created_at
    if created_at.tzinfo is None:
        created_at = created_at.replace(tzinfo=timezone.utc)
    if now >= created_at + BOLUS_SUGGESTION_TTL:
        return {"status": "expired"}
    if (
        current_cgm is None
        or current_cgm_timestamp is None
        or current_iob is None
    ):
        return {"status": "revalidation_required"}

    cgm_ts = current_cgm_timestamp
    if cgm_ts.tzinfo is None:
        cgm_ts = cgm_ts.replace(tzinfo=timezone.utc)
    cgm_age_min = (now - cgm_ts).total_seconds() / 60.0
    if cgm_age_min < 0 or cgm_age_min > CGM_FRESH_MAX_AGE_MIN:
        return {"status": "inputs_changed"}
    if (
        suggestion.current_cgm is None
        or abs(float(suggestion.current_cgm) - current_cgm) > 0.01
    ):
        return {"status": "inputs_changed"}

    # AUD8-019 / NALEZ-2 (2026-07): "zmenila se davka od vzniku navrhu?"
    # Puvodne se pocitaly VSECHNY davky s updated_at > created_at — vcetne
    # davky, kterou pacient prave pichnul PODLE TOHOTO navrhu a mobil ji
    # stihl nasynchronizovat driv, nez odeslal confirm. Bezny tok
    # "pich → sync → confirm" tak koncil 409 a blok parovani davka↔jidlo
    # (link_r nize) byl NEDOSAZITELNY → ztracena auditni stopa i trenovaci
    # signal pro model.
    #
    # Z poctu "zmenenych vstupu" se proto vylucuji tri tridy radku:
    #   1. davka VYSLEDNA PRO TENTO NAVRH — pozna se podle ZELEZNEHO FK
    #      InsulinDose.bolus_suggestion_id == suggestion_id. Fuzzy kriterium
    #      (okno + shoda castky) se ZAMERNE nepouziva: FK plni dve nezavisle
    #      cesty a obe uz maji vlastni pojistky —
    #        (a) mobil ho posle z pending_bolus_suggestion_id pri ingestu
    #            (schemas/insulin.py), tenant-scope overuje
    #            dose_enrichment.resolve_bolus_suggestion_id,
    #        (b) server ho pri ingestu doplni sam
    #            (dose_enrichment.auto_link_dose_to_suggestion) s POVINNOU
    #            shodou mnozstvi, casovym oknem, unambiguous-only pravidlem
    #            a advisory lockem (1 navrh → max 1 davka).
    #      Kdyz link chybi (starsi klient, nejednoznacne parovani), zustava
    #      chovani fail-closed = 409 jako dosud. Radeji 409 nez potvrzeni na
    #      zaklade domnenky, ze "ta davka bude nejspis ta nase".
    #   2. is_prime (prutok pera) — nikdy nevstupuje do TDD/IOB/korekce ani
    #      do parovani, takze nemuze zmenit ani jeden vstup vypoctu.
    #   3. is_deleted — smazany zaznam z ledgeru mizi; jeho vliv na IOB
    #      zachyti prisnejsi kontrola server_iob↔suggestion.current_iob nize.
    #
    # BEZPECNOST: uvolneni se opira o to, ze KAZDOU klinicky vyznamnou zmenu
    # hlida jina, PRISNEJSI kontrola nez pouhy pocet radku — cerstve/pozdeji
    # dorucene davky se projevi na serverovem IOB (tolerance 0.3 U) a na
    # klientskem IOB (unseen 0.5 U).
    # ⚠️ 2026-09-16: tady drive stalo, ze 0.3 U je "pod minimalnim krokem
    # pera" — 🪤 to uz neplati (pero poda nejmene 1 U). ⭐ Cislo 0.3 U
    # ⛔ nemenim: jeho vyznam je "pod hranici ucinneho okna IOB", ⛔ ne
    # "nepodatelne". Davka,
    # ktera se v IOB neprojevi ani o 0.3 U, uz je mimo ucinne okno a na
    # doporuceni nema vliv.
    changed_dose_r = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.user_id == user_id,
            InsulinDose.updated_at > created_at,
            InsulinDose.updated_at <= now,
            InsulinDose.is_deleted.is_(False),
            InsulinDose.is_prime.is_(False),
            or_(
                InsulinDose.bolus_suggestion_id.is_(None),
                InsulinDose.bolus_suggestion_id != suggestion_id,
            ),
        )
    )
    if (changed_dose_r.scalar() or 0) > 0:
        return {"status": "inputs_changed"}

    # AUD8-019 / NALEZ-3 (2026-07): CGM zapisuje po ~5 min a TTL navrhu je
    # take 5 min → puvodni "jakykoli NOVY radek glykemie = 409" strilel
    # prakticky pokazde, kdyz pacient nad davkou 2 minuty premyslel. Pocet
    # radku ale nenese ZADNOU klinickou informaci: rozhoduje HODNOTA.
    # Nove se proto cte NEJNOVEJSI mereni, ktere vzniklo AZ PO tom, s nimz
    # se navrh pocital (viz kotva okna nize), a porovnava se s
    # suggestion.current_cgm. 409 padne, jen kdyz se glykemie materialne
    # zmenila. Kontrolu stale/future CGM i shodu klientske hodnoty s navrhem
    # (obe vyse) to nijak nemeni.
    #
    # POZOR, tohle je oproti puvodnimu stavu i PRIDANA bezpecnost: kontrola
    # `suggestion.current_cgm == current_cgm` porovnava navrh s tim, co posle
    # KLIENT — klient tedy musi poslat STAROU hodnotu, takze novejsi realitu
    # ze serveru nezachyti. Tenhle dotaz ji zachyti nezavisle na klientovi.
    #
    # Kotva okna = min(cgm_ts, created_at). `cgm_ts` posila KLIENT, takze by
    # jim slo okno posunout dopredu a kontrolu umlcet; `created_at` je
    # serverovy fakt. Minimum znamena, ze klientsky vstup muze okno jen
    # ROZSIRIT (= zpristnit), nikdy zuzit. Filtr jede na `timestamp`, ne na
    # `updated_at`: davkovy backfill Libre nahraje najednou desitky STARYCH
    # ctení, ktera o aktualni glykemii nevypovidaji nic.
    #
    # 2026-08-25 (dva CGM zdroje): jediné, co se tu mění, je OKRUH ŘÁDKŮ, se
    # kterými se porovnává — matematika dávky ani tolerance ne (golden sada
    # `tests/test_bolus_golden.py` prochází BEZE ZMĚNY).
    #
    # PROČ TO MUSELO PŘIBÝT: když si uživatel nastaví „preferuj Dexcom", pošle
    # klient do návrhu DEXCOM hodnotu, zatímco tenhle dotaz by (source-blind,
    # Libre ~64/h vs Dexcom ~12/h) prakticky vždy vrátil LIBRE. Dva senzory se
    # běžně liší o víc než tolerance 0,5 mmol/L → revalidace by hlásila
    # „vstupy se změnily" pořád dokola a dávku by NEŠLO potvrdit ANI po
    # přepočtu (přepočet zas vezme Dexcom). Filtr na zdroj tenhle živý zámek
    # odstraňuje tím, že se porovnává JABLKO S JABLKEM.
    #
    # ⛔ Bezpečnostní charakter kontroly zůstává: `preference` sem předává
    # ROUTER z profilu, klient si ji do requestu podstrčit nemůže. Bez
    # preference (výchozí stav, `None`) je dotaz ZNAK PO ZNAKU stejný jako dřív.
    cgm_anchor = min(cgm_ts, created_at)
    latest_cgm_q = (
        select(GlucoseReading.value)
        .where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.is_deleted.is_(False),
            GlucoseReading.is_calibration.is_(False),
            GlucoseReading.timestamp > cgm_anchor,
            GlucoseReading.timestamp <= now,
        )
        .order_by(GlucoseReading.timestamp.desc())
        .limit(1)
    )
    preferred_values = cgm_source_priority.preferred_source_values(preference)
    if preferred_values:
        latest_cgm_q = latest_cgm_q.where(GlucoseReading.source.in_(preferred_values))
    latest_cgm_r = await db.execute(latest_cgm_q)
    latest_cgm = latest_cgm_r.scalar()
    if latest_cgm is not None and _cgm_materially_changed(
        float(suggestion.current_cgm), float(latest_cgm)
    ):
        return {"status": "inputs_changed"}

    server_iob = await _compute_server_iob(db, user_id)
    suggestion_iob = suggestion.current_iob
    # round(..., 3) — bez nej dava 1.8-1.5 == 0.30000000000000004 a prah
    # 0.3 U by se choval nedeterministicky podle binarni reprezentace
    # vstupu (dokumentovana tolerance != skutecna tolerance).
    if (
        suggestion_iob is None
        or round(abs(server_iob - float(suggestion_iob)), 3)
            > IOB_REVALIDATION_TOLERANCE_U
    ):
        return {"status": "inputs_changed"}

    # AUD7-007: independently re-derive the IOB authority from the SERVER
    # ledger instead of trusting that the confirming client policed itself
    # (the official mobile does, but a different/older API client may not).
    # The passed ``current_iob`` is validated against ``server_iob`` with the
    # SAME fail-closed gap policy as suggest (_reconcile_iob_authority): if the
    # client reports materially MORE active insulin than the server can account
    # for (> IOB_AUTHORITY_MAX_UNSEEN_U), a dose is missing from the server
    # ledger (offline / unsynced / misclassified) and the suggestion's inputs
    # are stale → refuse and force a re-suggest. In normal operation the client
    # and server run the SAME model (oref0 exponential, B31.5) over the SAME synced doses,
    # so this gap is ~0 and confirmation proceeds unchanged. The
    # server_iob↔suggestion_iob check above cannot catch this case: the server
    # ledger (and thus server_iob) is unchanged — the missing dose is visible
    # ONLY in the client-reported current_iob.
    _confirm_unseen = round(float(current_iob) - server_iob, 3)
    if _confirm_unseen > IOB_AUTHORITY_MAX_UNSEEN_U:
        logger.warning(
            "bolus_confirm.iob_authority_uncertain",
            suggestion_id=suggestion_id, user_id=user_id,
            client_iob=round(float(current_iob), 2), server_iob=server_iob,
            unseen=_confirm_unseen,
        )
        return {"status": "inputs_changed"}

    suggestion.actual_dose = actual_dose
    suggestion.override_amount = round(actual_dose - suggestion.suggested_dose, 1)

    # B6 (2026-07): meal_event_id přichází od klienta — ověř, že patří TÉMUŽ
    # uživateli. Cizí/neexistující meal_event NELINKUJ (jinak by se cizí id
    # propsalo na vlastní dávku = cross-tenant reference). Neplatné → None,
    # čímž se celý linkovací blok níže přeskočí.
    meal_event_obj = None
    if meal_event_id is not None:
        me_owned = await db.execute(
            select(MealEvent).where(
                MealEvent.id == meal_event_id,
                MealEvent.user_id == user_id,
            )
        )
        meal_event_obj = me_owned.scalar_one_or_none()
        if meal_event_obj is None:
            meal_event_id = None

    prirazena_davka = None  # ⭐ K3 (N1): dávka přiřazená níž ⇒ přestavba po commitu
    if meal_event_id:
        suggestion.meal_protocol_id = None  # Will be linked when protocol is built

        # Sprint 7 FIX-4: pair the most recent unlinked rapid dose with this
        # meal_event so future suggest() calls can split matched/free IOB.
        # Window: 30 min before to 5 min after confirmation (covers pre-bolus).
        now = datetime.now(timezone.utc)
        link_r = await db.execute(
            select(InsulinDose)
            .where(
                InsulinDose.user_id == user_id,
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
                InsulinDose.insulin_type == "rapid",
                InsulinDose.meal_event_id.is_(None),
                InsulinDose.timestamp >= now - timedelta(minutes=30),
                InsulinDose.timestamp <= now + timedelta(minutes=5),
            )
            .order_by(InsulinDose.timestamp.desc())
            .limit(1)
        )
        latest_dose = link_r.scalar()
        if latest_dose is not None:
            from services.dose_enrichment import set_dose_meal_link
            await set_dose_meal_link(db, latest_dose, meal_event_obj)
            prirazena_davka = latest_dose
            logger.info(
                "bolus_suggestion.paired_dose",
                suggestion_id=suggestion_id,
                dose_id=latest_dose.id,
                meal_event_id=meal_event_id,
            )

    await db.commit()
    logger.info(
        "bolus_suggestion.confirmed",
        suggestion_id=suggestion_id, actual=actual_dose,
        override=suggestion.override_amount,
    )
    # ⭐ K3 (N1, Q-A8 A, 28. 9. 2026): přiřazení dávky k jídlu mění historii
    # (dávka „this_meal" místo „unlinked") ⇒ PO commitu přestavět jídla v okně
    # dávky + přiřazené jídlo — stejně jako PATCH /insulin/doses/{id}/link.
    # Oficiální mobil ``meal_event_id`` do /confirm neposílá (dnes
    # nedosažitelné) — levná pojistka pro jiného klienta API. ⛔ Nikdy nevyhodí
    # (``prestav_po_zmene_davky`` chyby jen loguje); výsledek potvrzení ani
    # výpočet dávky se nemění. Bez času dávky (nemělo by nastat) se přeskočí.
    # 🪤 Výsledek sestavit PŘED přestavbou — její rollback při chybě by objekt
    # návrhu „expiroval" a čtení atributu by v async spadlo.
    vysledek = {
        "status": "confirmed",
        "override_amount": suggestion.override_amount,
    }
    cas_davky = getattr(prirazena_davka, "timestamp", None)
    if cas_davky is not None:
        from services import meal_protocol_rebuild  # late: cyklus importů

        await meal_protocol_rebuild.prestav_po_zmene_davky(
            db, user_id, [cas_davky], [meal_event_id], duvod="confirm_link",
        )
    return vysledek


async def get_meal_history(db: AsyncSession, user_id: int, meal_id: int) -> dict:
    """Get protocol history for a meal (for UI card)."""
    proto_r = await db.execute(
        select(MealProtocol)
        .where(
            MealProtocol.user_id == user_id,
            MealProtocol.meal_id == meal_id,
            MealProtocol.outcome_evaluated == True,  # noqa: E712
        )
        .order_by(MealProtocol.created_at.desc())
        .limit(20)
    )
    protocols = proto_r.scalars().all()

    items = []
    for p in protocols:
        bolus_total = sum(a.get("amount", 0) for a in (p.actions or []) if a.get("type") == "bolus")
        items.append({
            "protocol_id": p.id,
            "date": p.created_at.isoformat() if p.created_at else None,
            "time_of_day": p.time_of_day,
            "cgm_before": p.cgm_before,
            "iob_before": p.iob_before,
            "bolus_total": round(bolus_total, 1),
            "peak_cgm": p.peak_cgm,
            "peak_time_min": p.peak_time_min,
            "tir_pct": p.time_in_range_pct,
            "success": p.success,
            "success_score": p.success_score,
            "shared_bolus": p.shared_bolus,
        })

    successful = [p for p in protocols if p.success]
    # ⭐ O52 (V2c-B): jmenovatel jen VYHODNOCENÁ jídla — „nelze posoudit"
    # (`success` NULL) ⛔ ne (stejně jako karta návrhu a katalog, MU03).
    vyhodnocene = [p for p in protocols if p.success is not None]
    return {
        "meal_id": meal_id,
        "total_protocols": len(protocols),
        "successful_count": len(successful),
        "success_rate_pct": (
            round(len(successful) / len(vyhodnocene) * 100, 1) if vyhodnocene
            else (None if protocols else 0)
        ),
        "evaluated": len(vyhodnocene),
        "nelze_posoudit": len(protocols) - len(vyhodnocene),
        "items": items,
    }


# ─── Helpers ──────────────────────────────────────────────

def _apply_shared_guardrails(
    dose: float,
    *,
    relative_cap: float | None,
    cap_label: str,
    current_cgm: float,
    current_iob: float,
    tdd: float | None,
    guardrails: list[str],
    warnings: list[str],
    locale: str | None = None,
    limits: list[dict] | None = None,
) -> float:
    """AUDIT-FIX 2026-06 C4+C6: guardraily sdilene MIDI i ICR vetvi.

    Poradi (zachovava puvodni poradi MIDI vetve):
      G4        nizka CGM (< 4.5)  → davka ×0.8
      G1        relativni cap (2x prumer / 2x ICR davka)
      G2 + G5   kombIOB limit (IOB + davka <= 40 % TDD) — BEZ podlahy 0.5 U;
                pri prekroceni muze vratit <= 0 (volajici resi eat-carbs).
                ⭐ B2 / A1 (majitel 1. 10. 2026): G2 zasahuje JEN pri
                aktivnim inzulinu > 0 — bez aktivniho inzulinu velkou davku
                hlida upozorneni 40 % TDD a tvrdy strop 30 U
      G_abs_cap absolutni strop (C6): ABSOLUTE_MAX_BOLUS_U (30 U) VZDY,
                bez ohledu na TDD (B2) — posledni krok, ktery davku meni
      G_tdd40_warning  ⭐ B2 „dvojí kontrola": davka nad 40 % TDD ⇒ jen
                zaznam `kind="warning"` (from == to), davka se ⛔ NEMENI;
                text sklada `_build_dose_limited` (severity "warning").
                Pri TDD=None se nekontroluje (text „Denni davku zatim
                neznam" pridava volajici, `suggest_dose`).

    Vraci upravenou davku (muze byt <= 0). Eat-carbs vetev resi volajici.
    ⭐ 2026-09-16: minimalni podlaha (G6) ODSTRANENA — davka uz se za
    volajicim ⛔ NEZVEDA; co vyjde z teto funkce, to uzivatel uvidi.
    Mutuje guardrails/warnings in-place;
    dedup pres `not in` chrani pred dvojim zapisem pri volani z obou vetvi.

    INCIDENT-PORTION #3: `limits` (kdyz je predan) sbira STRUKTUROVANY zaznam
    kazde zmeny davky — `{guardrail, kind, from_u, to_u}`. Bez nej se do UI
    dostane jen vysledne cislo a informace "srazeno ze 400 U" zustane jen v
    textovem varovani mezi ostatnimi hlaskami (presne stav ze 4. 7. 2026).
    Dedup se schvalne NETYKA `limits` — zaznam je o TETO davce, ne o kodu
    guardrailu, takze kdyz stejny strop zasahne v MIDI i ICR vetvi, ma se to
    objevit v obou seznamech.
    """
    tr = translator(locale)
    # G4: Low glucose warning (< 4.5 → ×0.8)
    if current_cgm < 4.5:
        _before = dose
        dose = round(dose * 0.8, 1)
        _record_limit(limits, "G4_low_glucose_warning", kind="adjustment",
                      before=_before, after=dose)
        if "G4_low_glucose_warning" not in guardrails:
            guardrails.append("G4_low_glucose_warning")
            warnings.append(tr("bolus.low_cgm"))

    # G1: Max dose cap (relativni)
    _g1_text = None  # ⭐ R8: text G1 z TOHOTO volání (kvůli G2 níž)
    if relative_cap is not None and dose > relative_cap:
        _record_limit(limits, "G1_max_dose_cap", kind="cap",
                      before=dose, after=relative_cap)
        dose = relative_cap
        if "G1_max_dose_cap" not in guardrails:
            guardrails.append("G1_max_dose_cap")
        _g1_text = tr("bolus.relative_cap", cap=relative_cap, label=cap_label)
        warnings.append(_g1_text)

    # G2: KombIOB limit + G5 high IOB warning — need TDD
    # AUDIT-FIX C2: konzistentne pouziva CELE current_iob (stejne jako
    # iob_adj ve vypoctu davky).
    if tdd and tdd > 0:
        max_kombiob = round(tdd * 0.4, 1)
        # ⭐ B2 / A1 (majitel 1. 10. 2026, NOC-OTAZKY A1): strop aktivního
        # inzulinu chrání před „dávkou na dávku" ⇒ zasahuje JEN, když nějaký
        # aktivní inzulin opravdu je (> 0). Dřív stáhl i samotnou velkou dávku
        # při IOB 0 (18 U → 16 U při TDD 40); to teď hlídá upozornění 40 % TDD
        # (dávku nemění) a tvrdý strop 30 U níže.
        # ⭐ 🔒 R3 (OPR-2, NOC-B2-03, 3. 10. 2026; potvrzeno majitelem 2. 10.):
        # hranice A1 = aktivní inzulin ZAOKROUHLENÝ na 0,1 U > 0 — zbytek pod
        # 0,05 U (appka ho ukazuje jako „0,0 U") už strop G2 nespustí.
        if (dose > 0 and round(current_iob, 1) > 0
                and current_iob + dose > max_kombiob):
            old = dose
            # AUDIT-FIX C4: puvodni podlaha max(0.5, ...) odstranena — pri
            # IOB >= 40 % TDD se davka stahne k 0 / zaporne. ⭐ C05 / Q5 A
            # (2026-09-25): presne 0 (IOB = 40 % TDD) → 0 U bez vyzvy
            # k jidlu; zaporne (IOB > 40 % TDD) → ⭐ O30 A (V2c-B): volajici
            # pres `_uplatni_strop_iob` z toho udela 0 U „na stropu" BEZ
            # vyzvy k jidlu (tahle funkce se nemeni, vraci dal zaporne).
            dose = round(max_kombiob - current_iob, 1)
            _record_limit(limits, "G2_kombiob_limit", kind="cap",
                          before=old, after=dose)
            if "G2_kombiob_limit" not in guardrails:
                guardrails.append("G2_kombiob_limit")
            # ⭐ R8 (OPR-2, K1, 3. 10. 2026): po G1 zasáhl i G2 ⇒ „max X U"
            # z G1 je jen mezivýsledek před stropem aktivního inzulinu ⇒ text
            # G1 bez čísla (číslo bez stropu jen po klepnutí, B2.1). Dávka
            # beze změny. Nahrazuje se poslední výskyt (= z tohoto volání).
            if _g1_text is not None:
                for _k in range(len(warnings) - 1, -1, -1):
                    if warnings[_k] == _g1_text:
                        warnings[_k] = tr("bolus.relative_cap_bez_cisla",
                                          label=cap_label)
                        break
            # ⭐ B2.1: text `bolus.combined_iob_cap` už číslo „z X U"
            # neobsahuje (`old` se předává, šablona ho nepoužívá).
            warnings.append(tr(
                "bolus.combined_iob_cap", cap=max_kombiob, old=old,
                new=max(dose, 0.0)))
        if current_iob > tdd * 0.2 and "G5_high_iob_warning" not in guardrails:
            guardrails.append("G5_high_iob_warning")
            warnings.append(tr("bolus.high_iob"))

    # AUDIT-FIX 2026-06 C6: absolutni tvrdy strop — vzdy posledni krok, ktery
    # davku meni. ⭐ B2 (2026-10): 30 U VZDY; relativni cast min(…, 0.4×TDD)
    # odstranena (40 % TDD je nove jen upozorneni, viz nize).
    abs_cap = ABSOLUTE_MAX_BOLUS_U
    if dose > abs_cap:
        _record_limit(limits, "G_abs_cap", kind="cap", before=dose, after=abs_cap)
        dose = abs_cap
        if "G_abs_cap" not in guardrails:
            guardrails.append("G_abs_cap")
        warnings.append(tr("bolus.absolute_cap", cap=abs_cap))

    # ⭐ B2 „dvojí kontrola" (O1, kolo 8): dávka nad 40 % TDD ⇒ UPOZORNĚNÍ,
    # ⛔ dávka se NEMĚNÍ (before == after). Text i `severity="warning"`
    # skládá `_build_dose_limited` jen pro HLAVNÍ návrh (ať se do `warnings`
    # nedostane číslo vedlejší záložky). Po zásahu G2 je dávka vždy pod
    # 40 % TDD ⇒ upozornění vzniká jen bez aktivního inzulinu (A1).
    # Kód do `guardrails` přidá až `suggest_dose` podle HLAVNÍHO návrhu.
    if tdd and tdd > 0:
        _limit40 = round(tdd * TDD_WARNING_FRACTION, 1)
        if dose > _limit40:
            _record_limit(limits, "G_tdd40_warning", kind="warning",
                          before=dose, after=dose, limit=_limit40)
    return dose


def _uplatni_strop_iob(
    limits: list[dict], dose: float | None, *, current_iob: float,
    tdd: float | None, tr,
) -> tuple[float | None, dict | None]:
    """⭐ O30 → A (rozhodnutí majitele na konci V2a, PRUBEH.md; PREDAT V2a-8).

    Strop G2 (IOB + dávka ≤ 40 % TDD) dávku dál STAHUJE (předvyplní se dávka
    se stropem), ale uživatel to musí vidět VÝRAZNĚ, s čísly:
      „⚠️ Máš v těle hodně aktivního inzulinu (X U). Bez stropu by vyšlo Y U —
       dávku pořádně zvaž."
    Když se stropem vyjde ≤ 0 a je to JEN kvůli stropu (G2 zasahuje jen při
    kladné dávce ⇒ čistá potřeba bez stropu > 0): „0 U — aktivní inzulin je
    na stropu" + totéž varování, ⛔ BEZ výzvy k jídlu (výzva jen při skutečném
    přebytku inzulinu vůči glykémii — C05 / Q5 A beze změny).

    Vrací (dávka, iob_strop | None). Dávka se mění jen v jednom případě:
    záporná / přesná nula po G2 ⇒ kladná 0,0. ⛔ Nic jiného ve výpočtu.
    """
    if dose is None:
        return dose, None
    g2 = [e for e in (limits or []) if e.get("guardrail") == "G2_kombiob_limit"]
    if not g2:
        return dose, None
    bez_stropu = float(g2[0]["from_u"])
    na_strope = dose < 0 or _je_presna_nula(dose)
    if na_strope:
        dose = 0.0
    iob = round(float(current_iob), 1)
    strop_u = round(float(tdd) * 0.4, 1) if tdd else None
    # ⭐ B2.1 (O7, kolo 9): box VŽDY, když G2 zasáhl — vysvětlení BEZ čísla
    # „bez stropu". To uživatel uvidí jen po vědomém klepnutí „Ukázat
    # spočtenou dávku" (`text_odkryti`, mobil). Na stropu (0 U) začíná box
    # větou „🛑 0 U — aktivní inzulin je na stropu."
    varovani = tr(
        "bolus.iob_strop_varovani_nula" if na_strope
        else "bolus.iob_strop_varovani",
        cap=round(float(dose), 1), iob=iob, strop=strop_u or 0.0,
    )
    return dose, {
        "iob": iob,
        # ⛔ Pole zůstává (B2.1 bod 4) — mobil ho potřebuje pro tlačítko.
        "davka_bez_stropu": round(bez_stropu, 1),
        "davka_se_stropem": round(float(dose), 1),
        "strop_u": strop_u,
        "na_strope": na_strope,
        "text": varovani,
        # ⭐ B2.1: text po klepnutí (s číslem bez stropu) — jen pro tlačítko.
        "text_odkryti": tr(
            "bolus.iob_strop_odkryti",
            bez=round(bez_stropu, 1), cap=round(float(dose), 1),
        ),
        "reason": tr("bolus.iob_strop_nula") if na_strope else None,
    }


def _isf_pro_radu_k_jidlu(isf_value: float | None, isf_evidence: dict | None) -> float | None:
    """⭐ V2c-OPRAVY-2 S1: ISF pro výzvu „sněz sacharidy" — ``carb_factor`` i
    (varianta a) přebytek pro gramy (`_prebytek_pro_radu_k_jidlu`).

    V noci = větší z porovnaných kandidátů (použitý ISF, noční blok, který
    `vyber_isf` nepoužil = ``noc_isf_nepouzit``, a další úroveň, když se noční
    použil = ``noc_dalsi_nepouzit``). Mimo noc jsou oba klíče None ⇒ beze
    změny. ⛔ Do dávky inzulinu nevstupuje.
    """
    if not isf_value:
        return isf_value
    ev = isf_evidence or {}
    kandidati = [isf_value] + [
        float(ev[k]) for k in ("noc_isf_nepouzit", "noc_dalsi_nepouzit")
        if ev.get(k)
    ]
    return max(kandidati)


def _prebytek_pro_radu_k_jidlu(
    *,
    excess_insulin: float,
    isf_value: float | None,
    isf_rada: float | None,
    correction: float,
    current_cgm: float,
    target_cgm: float | None,
    meal_dose: float,
    iob_adj: float,
    trend_adj: float,
) -> float:
    """⭐ V2c-OPRAVY-2 S1 varianta a) (majitel 26. 9. 2026: „ano dle tveho
    doporuceni"): přebytek inzulinu JEN pro výpočet gramů výzvy „sněz
    sacharidy" — celý přepočet s ISF rady k jídlu (``isf_rada`` = větší
    kandidát z `_isf_pro_radu_k_jidlu`), tj. přesně jako před noční opravou.

    Smíšené ISF (odečet s menším, ``carb_factor`` s větším) dávalo 16 g / 18 g
    místo 13 g. ⛔ Dávka, korekce ani rozhodnutí, ZDA výzva vzniká, se tu
    nemění — to rozhodla stávající dávka u volajícího; tady jen gramy.

    Přepočet = stejný vzorec jako dávka: round(jídlo + korekce + IOB + trend)
    a pak sdílené guardraily (pro zápornou dávku zasahuje jen G4 ×0,8).
    Beze změny (vrací ``excess_insulin``): mimo noc (``isf_rada`` ==
    ``isf_value``), korekce ≥ 0 (nad cílem / na cíli / nečerstvá CGM), bez
    ISF nebo cíle. Výsledek nikdy > ``excess_insulin`` a nikdy < 0 (kdyby
    s větším ISF dávka vyšla ≥ 0, přebytek 0 ⇒ gramy na podlaze 5 g).
    """
    if (not isf_value or not isf_rada or isf_rada <= isf_value
            or correction >= 0 or target_cgm is None):
        return excess_insulin
    korekce_rada = round((current_cgm - target_cgm) / isf_rada, 1)
    davka_rada = round(meal_dose + korekce_rada + iob_adj + trend_adj, 1)
    # Stejné guardraily jako dávka (throwaway seznamy ⇒ nic se nezapíše).
    davka_rada = _apply_shared_guardrails(
        davka_rada, relative_cap=None, cap_label="", current_cgm=current_cgm,
        current_iob=0.0, tdd=None, guardrails=[], warnings=[], limits=None,
    )
    return round(min(excess_insulin, max(0.0, -davka_rada)), 1)


async def _save_eat_carbs_response(
    db: AsyncSession,
    *,
    user_id: int,
    save_meal_id: int | None,
    current_cgm: float,
    current_iob: float,
    current_trend: str,
    midi_avg: float,
    midi_count: int,
    confidence: str,
    correction: float,
    iob_adj: float,
    trend_adj: float,
    guardrails: list[str],
    warnings: list[str],
    meal_dose: float,
    matched_iob: float,
    free_iob: float,
    excess_insulin: float,
    isf_value: float | None,
    pizza: dict,
    cgm_stale: bool = False,  # A1
    iob_diag: str | None = None,  # A2
    iob_authority_uncertain: bool = False,  # GB-001
    iob_authority_reason: str | None = None,  # GB-001
    server_ledger_behind: bool = False,  # GB-001
    locale: str | None = None,
    dose_limited: dict | None = None,  # INCIDENT-PORTION #3
    iob_breakdown: dict | None = None,  # FÁZE 0 atribuce IOB (informativní)
    isf_evidence: dict | None = None,  # NEW10 (V2c-B): původ ISF — vždy
    target_cgm: float | None = None,  # V2c-OPRAVY-2 S1 a): jen pro gramy
    midi_avg_new: float | None = None,  # ⭐ B3 nanečisto — jen se uloží
    bplus: dict | None = None,  # ⭐ OPR-1 bod 4: B+ nanečisto — jen se uloží
) -> dict:
    """M279 "snez sacharidy" — AUDIT-FIX 2026-06 C4: extrahovano z MIDI
    vetve, aby stejnou bezpecnostni logiku (0 U + doporuceni sacharidu pri
    ciste potrebe < 0) pouzivala i ICR vetev. Ulozi suggestion s dose=0.

    ⭐ C05 / Q5 A (2026-09-25): PRESNA NULA sem ⛔ nechodi (viz
    `_je_presna_nula`) — podlaha max(5, …) by z ni udelala „snez 5 g“.
    """
    tr = translator(locale)
    # carb_factor: kolik gramu sacharidu na 1U inzulinu
    # ⭐ V2c-OPRAVY-2 S1 (majitel 26. 9. 2026 „souhlasim pokracuj"; varianta a)
    # „ano dle tveho doporuceni"): v noci OBA kroky gramů — přebytek inzulinu
    # I carb_factor — z VĚTŠÍHO z porovnaných ISF kandidátů
    # (`_isf_pro_radu_k_jidlu`) = přesně jako před noční opravou (13 g, ne
    # smíšené 16 / 18 g). ⛔ Jen gramy; `excess_insulin` (= dávka) od
    # volajícího se nemění, přebytek pro gramy je samostatný přepočet.
    isf_rada = _isf_pro_radu_k_jidlu(isf_value, isf_evidence)
    excess_pro_gramy = _prebytek_pro_radu_k_jidlu(
        excess_insulin=excess_insulin, isf_value=isf_value, isf_rada=isf_rada,
        correction=correction, current_cgm=current_cgm, target_cgm=target_cgm,
        meal_dose=meal_dose, iob_adj=iob_adj, trend_adj=trend_adj,
    )
    if isf_rada:
        carb_factor = max(5, isf_rada * 3)  # heuristika z ISF
    else:
        carb_factor = 10  # default 10g/U
    eat_carbs_g = round(max(5, min(excess_pro_gramy * carb_factor, 40)))
    reason = tr("bolus.eat_carbs_reason", iob=current_iob, carbs=eat_carbs_g)
    # Still save the suggestion (with dose=0)
    suggestion = BolusSuggestion(
        user_id=user_id, meal_id=save_meal_id,
        current_cgm=current_cgm, current_iob=current_iob,
        current_trend=current_trend,
        midi_avg=midi_avg, midi_count=midi_count,
        correction_dose=correction, iob_adjustment=iob_adj,
        trend_adjustment=trend_adj,
        suggested_dose=0, confidence=confidence,
        guardrails_triggered=guardrails + ["M279_eat_carbs"],
        delayed_absorption=pizza.get("detected", False),
        delayed_absorption_source=pizza.get("source"),  # 2026-08-07, viz 0072
        # ⭐ B3: s čím návrh počítal + nový základ nanečisto (⛔ do dávky ne).
        isf_used=isf_value,
        target_used=target_cgm,
        midi_avg_new=midi_avg_new,
        # ⭐ OPR-1 bod 4 (NOC-B30-01, R1): B+ nanečisto se počítá I u výzvy
        # k jídlu (situace 4 runbooku B30.1 — hlavní riziko pro O15). NULL jen
        # hypo blok G3, chybějící vstupy a chyba. ⛔ Odpověď (gramy, texty,
        # `suggested_dose` 0) se tím nemění — jen se uloží.
        davka_bplus=(bplus or {}).get("davka"),
        iob_jidlo_pouzity=(bplus or {}).get("iob_jidlo"),
        iob_korekce_pouzity=(bplus or {}).get("iob_korekce"),
    )
    db.add(suggestion)
    await db.commit()
    await db.refresh(suggestion)
    warnings.insert(0, tr("bolus.eat_carbs_warning"))
    return {
        "suggestion_id": suggestion.id,
        "suggested_dose": 0,
        "eat_carbs_instead": True,
        "recommended_carbs_g": eat_carbs_g,
        "reason": reason,
        "breakdown": {
            "meal_dose": meal_dose, "correction": correction,
            "iob_adjustment": iob_adj, "trend_adjustment": trend_adj,
            "guardrails_applied": guardrails + ["M279_eat_carbs"],
            # Sprint 7 FIX-4: matched/free IOB split — AUDIT-FIX C2: jen
            # informativni, do vypoctu davky vstupuje cele current_iob.
            "iob_total": round(current_iob, 2),
            "iob_matched": matched_iob,
            "iob_free": round(free_iob, 2),
            "iob_diag": iob_diag,  # A2: neprázdné když |klient−server|>0.3
        },
        # FÁZE 0 atribuce IOB — informativní, dávka je tu stejně 0 U.
        "iob_breakdown": iob_breakdown,
        "cgm_stale": cgm_stale,  # A1
        # GB-001: skutečné hodnoty z reconciliace (eat-carbs běží AŽ ZA ní).
        # Dávka je sice 0 (bezpečný směr), ale doporučené sacharidy jsou
        # počítané z konzervativního IOB — klient má při nejistotě ukázat
        # "sladit dávky", ne konkrétní gramy.
        "iob_authority_uncertain": iob_authority_uncertain,
        "iob_authority_reason": iob_authority_reason,
        "server_ledger_behind": server_ledger_behind,
        # INCIDENT-PORTION #3: i cesta k nule mohla vést přes strop.
        "dose_limited": dose_limited or dict(_EMPTY_DOSE_LIMITED),
        "confidence": confidence,
        "midi_avg": midi_avg, "midi_count": midi_count,
        "history": {"total_occurrences": 0, "successful": 0},
        "delayed_absorption": pizza,
        "warnings": warnings,
        # ⭐ NEW10 (V2c-B): i u výzvy k jídlu karta ukáže, s jakým ISF počítala.
        "isf_evidence": isf_evidence,
    }


# ═════════════════════════════════════════════════════════════════════════════
# ⭐ V2c-B (25. 9. 2026) — VÝBĚR ISF PRO NÁVRH DÁVKY (NEW08–NEW12)
# ─────────────────────────────────────────────────────────────────────────────
# Rozhodnutí majitele (docs/audit-realizace-2026-09-25/KOLO-4.md):
#   K5-2 — „pořadí vypočtený (blok → den) → ruční → 100/TDD"; ruční × vypočtený
#          > 25 % ⇒ dialog „smazat / upravit / nechat"; změna vypočteného ISF
#          o > 25 % týdně ⇒ appka to řekne.
#   K5-1 bod 5 — blok ≥ 5 korekcí, celodenní ≥ 10, jinak 100/denní dávka.
#   K5-1 bod 7 — na kartě vždy, s čím appka počítá („ISF 1,7 (večer, z 22 korekcí)").
#   K4-1 B — „ano B": noční blok smí dávku jen SNÍŽIT proti celodennímu.
#   E / DK4 — 🗣️ „když ruční ISF není zadaný, tak se přeskočí".
#   PRUBEH výchozí rozhodnutí 2 — noc bez celodenního ⇒ porovnat s další
#          použitelnou úrovní (ruční, je-li, jinak 100/TDD).
#   PRUBEH výchozí rozhodnutí 4 — týdenní změna po blocích, jen informace
#          v odpovědi, ⛔ ne push notifikace.
# ⭐ NAHRAZUJE D-BOLUS-002 (docs/phase4/DECISIONS-BACKEND-PHASE4.md, „ruční má
#    přednost") — nahrazeno K5-2 (25. 9. 2026).
# ⛔ Vypočtený ISF se čte JEN přes kontrakt V2c-A `isf_service.odhad_isf`
#    (každá čistá korekce jednou, medián). ⛔ `isf_estimates` jsou denní
#    snímky pro report — pro návrh se NEČTOU (C10: jedna korekce je v každém
#    snímku znovu).
# ═════════════════════════════════════════════════════════════════════════════

#: K5-2: ruční × vypočtený celodenní ISF se liší o víc než 25 % ⇒ dialog.
ISF_NESOUHLAS_PRAH = 0.25
#: K5-2: změna použitého ISF proti stavu před týdnem o víc než 25 % ⇒ informace.
ISF_ZMENA_TYDNE_PRAH = 0.25
#: Klíč v `user_profiles.data_source_preferences`, kam mobil uloží volbu
#: „nechat" = dvojici {"rucni": X, "vypocteny": Y}. Dialog se pak znovu ukáže
#: až při změně vypočteného o další > 25 % nebo při jiném ručním ISF (K5-2).
ISF_NECHAT_PREF_KEY = "isf_nesouhlas_nechat"   # = routers.profile.ISF_NECHAT_PREF_KEY
#: Zdroje, které jsou „vypočtené" (z čistých korekcí, V2c-A).
_ISF_VYPOCTENE_ZDROJE = ("blok", "den")
#: Zpětná kompatibilita `breakdown.isf_source` (mobil do V2c-M čte tohle).
_ISF_SOURCE_LEGACY = {
    "blok": "computed", "den": "computed", "rucni": "manual", "rule_100": "rule_100",
}
_BLOK_NAZEV = {
    "cs": {"noc": "noc", "rano": "ráno", "odpoledne": "odpoledne", "vecer": "večer"},
    "en": {"noc": "night", "rano": "morning", "odpoledne": "afternoon", "vecer": "evening"},
}


def _blok_nazev(blok: str | None, locale: str | None) -> str:
    jazyk = "en" if (locale or "").lower().startswith("en") else "cs"
    return _BLOK_NAZEV[jazyk].get(blok or "", blok or "")


def _isf_txt(hodnota: float | None, locale: str | None) -> str:
    """ISF pro text: 1–2 desetinná místa (3,0 · 1,7 · 1,68), v češtině čárka."""
    if hodnota is None:
        return "?"
    s = f"{float(hodnota):.2f}"
    if s.endswith("0"):
        s = s[:-1]
    if not (locale or "").lower().startswith("en"):
        s = s.replace(".", ",")
    return s


def vyber_isf(
    odhad,
    blok: str,
    *,
    isf_manual: float | None,
    isf_100: float | None,
    korekce_smer: float | None = None,
) -> dict:
    """⭐ ČISTÁ funkce (bez DB): pořadí ISF podle K5-2 + noční pravidlo K4-1 B.

    1. vypočtený pro BLOK dne pacienta (≥ 5 korekcí),
    2. vypočtený CELODENNÍ (≥ 10 korekcí),
    3. RUČNÍ — jen je-li zadaný (DK4: nezadaný se přeskočí),
    4. 100 / TDD (``isf_100``; None = TDD není / málo dní),
    5. bez ISF (korekce se neaplikuje).

    Noc (K4-1 B + výchozí rozhodnutí 2): noční blok se porovná s další
    použitelnou úrovní (celodenní, jinak ruční, jinak 100/TDD) a použije se
    ten ISF, se kterým vyjde MENŠÍ DÁVKA. Noc tak dávku nikdy nezvýší.
    ⭐ V2c-OPRAVY (majitel 26. 9. 2026: „s tim navrhem opravy na nocni matiku
    souhlasim"; V2c-REVIZE L1): směr záleží na znaménku korekce
    ``korekce_smer`` = aktuální glykémie − cíl:
      * nad cílem (> 0) nebo neznámé (None) ⇒ VĚTŠÍ ISF (menší korekce) —
        chování před V2c-OPRAVY;
      * pod cílem (< 0) ⇒ MENŠÍ ISF (větší odečet): 4,8 / cíl 6 / noc 3,0 /
        den 1,5 ⇒ −0,8 U (s nočním by bylo −0,4 U = dávka o 0,4 U vyšší);
      * na cíli (= 0) ⇒ korekce 0 U s jakýmkoli ISF (bere se jako nad cílem).
    Když další úroveň vůbec není, použije se noční (O74 a — ponecháno).

    Vrací ``dict`` = jádro ``isf_evidence`` (hodnota, zdroj, blok, pocet_korekci,
    duvod, …); ``hodnota`` None ⇒ korekce se nepočítá.
    """
    ub = odhad.pro_blok(blok) if odhad is not None else None
    den = odhad.den if odhad is not None else None

    def _uroven(hodnota, zdroj, pocet=None, min_k=None):
        return {"hodnota": round(float(hodnota), 2), "zdroj": zdroj,
                "pocet_korekci": pocet, "min_korekci": min_k}

    # Další úroveň POD blokem (pro zálohu i pro noční porovnání).
    if den is not None and den.pouzitelny and den.isf:
        dalsi = _uroven(den.isf, "den", den.pocet_korekci, den.min_korekci)
    elif isf_manual is not None and isf_manual > 0:
        dalsi = _uroven(isf_manual, "rucni")
    elif isf_100 is not None and isf_100 > 0:
        dalsi = _uroven(isf_100, "rule_100")
    else:
        dalsi = None

    vysledek = {
        "blok": blok,
        "blok_pocet_korekci": ub.pocet_korekci if ub is not None else 0,
        "blok_min_korekci": ub.min_korekci if ub is not None else 5,
        "blok_isf": ub.isf if ub is not None else None,
        "den_pocet_korekci": den.pocet_korekci if den is not None else 0,
        "den_min_korekci": den.min_korekci if den is not None else 10,
        "den_isf": den.isf if den is not None else None,
        "noc_isf_nepouzit": None,
        # ⭐ V2c-OPRAVY-2 S1: v noci použitý blokový ISF ⇒ hodnota další
        # úrovně, se kterou se porovnával (jen pro radu k jídlu, ⛔ ne dávku).
        "noc_dalsi_nepouzit": None,
    }
    if ub is not None and ub.pouzitelny and ub.isf:
        vlastni = _uroven(ub.isf, "blok", ub.pocet_korekci, ub.min_korekci)
        pod_cilem = korekce_smer is not None and korekce_smer < 0
        noc_zvysi_davku = dalsi is not None and (
            vlastni["hodnota"] > dalsi["hodnota"] if pod_cilem
            else vlastni["hodnota"] < dalsi["hodnota"])
        if blok == "noc" and noc_zvysi_davku:
            # ⭐ K4-1 B: noční ISF by dal VĚTŠÍ dávku než další úroveň ⇒
            # nepoužít (nad cílem: nižší ISF = větší korekce; pod cílem:
            # vyšší ISF = menší odečet — V2c-OPRAVY).
            vysledek.update(dalsi)
            vysledek["duvod"] = "noc_jen_snizit"
            vysledek["noc_isf_nepouzit"] = vlastni["hodnota"]
            return vysledek
        vysledek.update(vlastni)
        vysledek["duvod"] = "blok"
        if blok == "noc" and dalsi is not None:
            vysledek["noc_dalsi_nepouzit"] = dalsi["hodnota"]
        return vysledek
    if dalsi is not None:
        vysledek.update(dalsi)
        vysledek["duvod"] = {
            "den": "blok_malo_korekci",
            "rucni": "vypocteny_malo_korekci",
            "rule_100": "bez_vlastniho_isf",
        }[dalsi["zdroj"]]
        return vysledek
    vysledek.update({"hodnota": None, "zdroj": None, "pocet_korekci": None,
                     "min_korekci": None, "duvod": "bez_isf"})
    return vysledek


def _potrebuje_isf_100(odhad, blok: str, isf_manual: float | None) -> bool:
    """Je pro výběr potřeba 100/TDD? (Šetří dotaz na TDD, když není.)"""
    if isf_manual is not None and isf_manual > 0:
        return False
    if odhad is not None and odhad.den.pouzitelny:
        return False
    ub = odhad.pro_blok(blok) if odhad is not None else None
    if ub is not None and ub.pouzitelny and blok != "noc":
        return False
    return True


def _isf_evidence_text(ev: dict, tr, locale: str | None) -> str | None:
    """K5-1 bod 7: „ISF 1,7 (večer, z 22 korekcí)" a spol."""
    if ev.get("hodnota") is None:
        return tr("bolus.isf_evidence.bez_isf")
    isf = _isf_txt(ev["hodnota"], locale)
    blok = _blok_nazev(ev.get("blok"), locale)
    zdroj = ev.get("zdroj")
    if ev.get("duvod") == "noc_jen_snizit":
        return tr("bolus.isf_evidence.noc_jen_snizit", isf=isf,
                  noc=_isf_txt(ev.get("noc_isf_nepouzit"), locale),
                  zdroj=tr(f"bolus.isf_evidence.zdroj.{zdroj}"))
    if zdroj == "blok":
        return tr("bolus.isf_evidence.blok", isf=isf, blok=blok,
                  pocet=ev.get("pocet_korekci"))
    if zdroj == "den":
        return tr("bolus.isf_evidence.den", isf=isf, blok=blok,
                  pocet=ev.get("pocet_korekci"))
    if zdroj == "rucni":
        return tr("bolus.isf_evidence.rucni", isf=isf)
    return tr("bolus.isf_evidence.rule_100", isf=isf)


def _isf_manual_nesouhlas(
    isf_manual: float | None, odhad, nechat: dict | None, tr, locale: str | None,
) -> dict | None:
    """⭐ NEW11 / K5-2: ruční × vypočtený CELODENNÍ se liší o > 25 %.

    Rozdíl se měří proti ručnímu (3,0 → 2,1 = −30 % ⇒ dialog; 2,4 = −20 % ⇒ nic).
    ``nechat`` = uložená volba „nechat" ({"rucni", "vypocteny"}): když ruční je
    stejný a vypočtený se od uložené hodnoty nepohnul o > 25 %, dialog se
    neukáže znovu (``zobrazit_dialog`` False; údaj zůstává v odpovědi)."""
    if isf_manual is None or isf_manual <= 0 or odhad is None:
        return None
    den = odhad.den
    if not den.pouzitelny or not den.isf:
        return None
    rucni = round(float(isf_manual), 2)
    vypocteny = round(float(den.isf), 2)
    rozdil = (vypocteny - rucni) / rucni
    if abs(rozdil) <= ISF_NESOUHLAS_PRAH:
        return None
    zobrazit = True
    if isinstance(nechat, dict):
        try:
            n_rucni = float(nechat.get("rucni"))
            n_vyp = float(nechat.get("vypocteny"))
            if (abs(n_rucni - rucni) < 0.005 and n_vyp > 0
                    and abs(vypocteny - n_vyp) / n_vyp <= ISF_NESOUHLAS_PRAH):
                zobrazit = False
        except (TypeError, ValueError):
            pass
    return {
        "rucni": rucni,
        "vypocteny": vypocteny,
        "rozdil_pct": round(rozdil * 100, 1),
        "pocet_korekci": den.pocet_korekci,
        "zobrazit_dialog": zobrazit,
        "nechat_klic": ISF_NECHAT_PREF_KEY,
        "text": tr("bolus.isf_nesouhlas", rucni=_isf_txt(rucni, locale),
                   vypocteny=_isf_txt(vypocteny, locale),
                   pocet=den.pocet_korekci),
    }


def _isf_zmena_tydne(ted: dict, tyden: dict, tr, locale: str | None) -> dict | None:
    """⭐ NEW12 / K5-2 + výchozí rozhodnutí 4: použitý ISF pro TENTÝŽ blok dne
    teď × před 7 dny (stejná výběrová funkce nad `odhad_isf(k_okamziku=now-7d)`).
    > 25 % (proti hodnotě před týdnem) ⇒ informace; ⛔ ne push. Hlídá se změna
    VYPOČTENÉHO ISF ⇒ aspoň jedna strana musí být vypočtená (blok/den);
    změna jen ručního ISF nebo TDD sem nepatří."""
    a, b = tyden.get("hodnota"), ted.get("hodnota")
    if not a or not b:
        return None
    if (tyden.get("zdroj") not in _ISF_VYPOCTENE_ZDROJE
            and ted.get("zdroj") not in _ISF_VYPOCTENE_ZDROJE):
        return None
    zmena = (b - a) / a
    if abs(zmena) <= ISF_ZMENA_TYDNE_PRAH:
        return None
    return {
        "predtim": round(float(a), 2),
        "ted": round(float(b), 2),
        "zmena_pct": round(zmena * 100, 1),
        "blok": ted.get("blok"),
        "zdroj_predtim": tyden.get("zdroj"),
        "zdroj_ted": ted.get("zdroj"),
        "text": tr("bolus.isf_zmena_tydne", predtim=_isf_txt(a, locale),
                   ted=_isf_txt(b, locale),
                   blok=_blok_nazev(ted.get("blok"), locale),
                   zmena=f"{zmena * 100:+.0f}"),
    }


async def _nacti_vypocteny_isf(db: AsyncSession, user_id: int, now: datetime):
    """Blok dne pacienta (místní čas, NEW07) + odhad teď + odhad před 7 dny.

    Jediné místo, kde návrh dávky sahá na vypočtený ISF (kontrakt V2c-A).
    ⛔ FAIL-SAFE: selže-li čtení odhadu, vrátí (blok, None, None) ⇒ výběr
    pokračuje ručním / 100/TDD — chyba v odhadu nesmí shodit návrh dávky."""
    from services import isf_service

    # V2c-REVIZE: čtení v SAVEPOINTu (`begin_nested`). Bez něj chyba SQL
    # (např. chybějící tabulka `isf_korekce` před migrací 0090) nechá celou
    # transakci PostgreSQL „aborted" a další dotaz návrhu spadne na
    # InFailedSQLTransactionError ⇒ fail-safe by byl jen na papíře.
    try:
        async with db.begin_nested():
            blok = await isf_service.blok_dne_pacienta(db, user_id, now)
    except Exception:  # noqa: BLE001 — viz fail-safe
        logger.warning("suggest.isf_blok_failed", user_id=user_id, exc_info=True)
        # ⭐ TZ-N2 (run5, 31. 10. 2026; majitel *„oprav VSECHNO“*): pásmo
        # profilu se nepodařilo přečíst ⇒ výchozí pásmo SERVERU
        # (`settings.tz`, výchozí Europe/Prague ⇒ u majitele beze změny),
        # ⛔ ne natvrdo Praha (self-host v jiném pásmu).
        blok = isf_service.blok_dne(now, safe_zoneinfo(settings.tz))
    try:
        async with db.begin_nested():
            ted = await isf_service.odhad_isf(db, user_id, k_okamziku=now)
            tyden = await isf_service.odhad_isf(
                db, user_id, k_okamziku=now - timedelta(days=7))
    except Exception:  # noqa: BLE001 — viz fail-safe
        logger.warning("suggest.isf_odhad_failed", user_id=user_id, exc_info=True)
        return blok, None, None
    return blok, ted, tyden


async def _vyber_korekce(
    db: AsyncSession, user_id: int, *, locale: str | None = None,
    now: datetime | None = None, current_cgm: float | None = None,
) -> tuple[float, float | None, str | None, str | None, dict]:
    """Korekční cíl + ISF pro korekci + PŮVOD ISF (V2c-B).

    B1 (audit M-013, 2026-10-02): ``target_cgm`` = KOREKČNÍ CÍL — sloupec
    ``user_profiles.target_postmeal`` (historický název, nepřejmenovává se),
    jinak střed ``(target_low + target_high) / 2``. Platí pro KAŽDOU korekci
    (po jídle, nalačno i v noci), ne jen „2–3 h po jídle". Výběr se B1 nemění.

    ``current_cgm`` (V2c-OPRAVY): glykémie návrhu — jen pro SMĚR nočního
    pravidla (pod cílem ⇒ v noci menší ISF, viz :func:`vyber_isf`).
    ``None`` = chování před V2c-OPRAVY (noc jen vyšší ISF).

    Returns: (target_cgm, isf_value, warning, isf_source_legacy, isf_evidence)
    ``isf_evidence`` = NEW10 (vždy) + ``isf_manual_nesouhlas`` (NEW11)
    + ``isf_zmena_tydne`` (NEW12)."""
    tr = translator(locale)
    now = now or datetime.now(timezone.utc)
    prof_r = await db.execute(
        select(UserProfile.target_low, UserProfile.target_high,
               UserProfile.target_postmeal, UserProfile.isf_manual,
               UserProfile.data_source_preferences)
        .where(UserProfile.user_id == user_id)
    )
    prof = prof_r.fetchone()
    target_low = float(prof.target_low) if prof and prof.target_low else 3.9
    target_high = float(prof.target_high) if prof and prof.target_high else 10.0
    if prof and prof.target_postmeal is not None:
        target_cgm = round(float(prof.target_postmeal), 1)
    else:
        target_cgm = round((target_low + target_high) / 2, 1)
    # DK4: nezadaný ruční ISF (NULL) se v pořadí PŘESKOČÍ.
    isf_manual = (
        float(prof.isf_manual)
        if prof is not None and prof.isf_manual is not None and prof.isf_manual > 0
        else None
    )
    prefs = getattr(prof, "data_source_preferences", None) if prof is not None else None
    nechat = prefs.get(ISF_NECHAT_PREF_KEY) if isinstance(prefs, dict) else None

    blok, odhad, odhad_tyden = await _nacti_vypocteny_isf(db, user_id, now)

    # 100/TDD — A3: jen při dostatečném pokrytí dní (≥ MIN_TDD_DAYS_FOR_FALLBACK).
    # Dotaz na TDD jen když ho výběr (teď nebo před týdnem) opravdu potřebuje.
    isf_100 = None
    avg_tdd = None
    _tdd_days = 0
    if (_potrebuje_isf_100(odhad, blok, isf_manual)
            or (odhad_tyden is not None
                and _potrebuje_isf_100(odhad_tyden, blok, isf_manual))):
        avg_tdd, _tdd_days = await _get_tdd_stats(db, user_id)
        if avg_tdd and avg_tdd > 0 and _tdd_days >= MIN_TDD_DAYS_FOR_FALLBACK:
            isf_100 = round(100 / avg_tdd, 2)

    korekce_smer = (
        round(float(current_cgm) - target_cgm, 3) if current_cgm is not None else None)
    ev = vyber_isf(odhad, blok, isf_manual=isf_manual, isf_100=isf_100,
                   korekce_smer=korekce_smer)
    isf_value = ev["hodnota"]
    zdroj = ev["zdroj"]
    warning = None
    if zdroj == "rule_100":
        warning = tr("bolus.isf_rule_100", tdd=avg_tdd, isf=isf_value)
    elif isf_value is None:
        if avg_tdd and avg_tdd > 0:
            # Máme TDD, ale jen z < MIN_TDD_DAYS_FOR_FALLBACK dnů → Rule 100
            # nespolehlivé, fallback nepoužijeme.
            warning = tr(
                "bolus.isf_tdd_sparse", days=_tdd_days,
                minimum=MIN_TDD_DAYS_FOR_FALLBACK)
        else:
            warning = tr("bolus.isf_unavailable")

    ev["text"] = _isf_evidence_text(ev, tr, locale)
    ev["isf_manual_nesouhlas"] = _isf_manual_nesouhlas(
        isf_manual, odhad, nechat, tr, locale)
    ev["isf_zmena_tydne"] = None
    if odhad_tyden is not None:
        ev_tyden = vyber_isf(odhad_tyden, blok, isf_manual=isf_manual, isf_100=isf_100,
                             korekce_smer=korekce_smer)
        ev["isf_zmena_tydne"] = _isf_zmena_tydne(ev, ev_tyden, tr, locale)
    return target_cgm, isf_value, warning, _ISF_SOURCE_LEGACY.get(zdroj), ev


async def _get_correction_params(
    db: AsyncSession, user_id: int, *, locale: str | None = None,
) -> tuple[float, float | None, str | None, str | None]:
    """
    Get target CGM and ISF for correction calculation.
    ⛔ JEN PRO TESTY — produkčně se nevolá (návrh jde přes `_vyber_korekce`
    s ``current_cgm``). Bez směru korekce ⇒ noční pravidlo podle znaménka
    (V2c-OPRAVY, pod cílem menší ISF) zde NEPLATÍ — noc bere vždy větší ISF
    (V2c-OPRAVY-2 S3).
    ⭐ V2c-B / K5-2 (25. 9. 2026): pořadí vypočtený BLOK (≥ 5) → vypočtený
    CELODENNÍ (≥ 10) → RUČNÍ (jen je-li zadaný) → 100/TDD → bez korekce;
    noc jen snížit (K4-1 B). Nahrazuje M311b / D-BOLUS-002 („manual >
    computed > Rule of 100") — viz `_vyber_korekce` a `vyber_isf`.
    Returns: (target_cgm, isf_value, warning, isf_source)
    ``isf_source`` zůstává ve starém tvaru ("computed" / "manual" /
    "rule_100") kvůli starším klientům; původ podrobně = `_vyber_korekce`.
    """
    target, isf, warning, source, _ev = await _vyber_korekce(
        db, user_id, locale=locale)
    return target, isf, warning, source


#: ⭐ B30.1 fáze 1: zbytky dávek k jídlu, které `_compute_matched_iob_with_detail`
#: už spočítal ({zbytek_u, bolus_suggestion_id, pizza_label}). Předává se mimo
#: návratovou hodnotu, ať se nemění kontrakt funkce (testy Fáze 0 ji nahrazují
#: dvojicí) a ať B+ nepotřebuje vlastní dotaz na dávky (golden FakeDb počítá
#: dotazy). None = neznámé (funkce nahrazená / selhala) ⇒ B+ se nepočítá,
#: když nějaký inzulin k jídlu působí.
_BPLUS_DAVKY: ContextVar[list | None] = ContextVar("gb_bplus_davky", default=None)


def _bplus_zaklad_a_strop(
    zdroj: str,
    *,
    icr_dose: float | None,
    meal_dose: float,
    avg_first_dose: float,
    portion_multiplier: float | None,
) -> tuple[float | None, float | None]:
    """⭐ OPR-1 bod 4: JEDINÝ výběr základu a relativního stropu pro B+
    nanečisto — hlavní návrh i výzva k jídlu. STEJNÉ hodnoty jako dnešní
    dávka: MIDI ``meal_dose`` se stropem ``avg_first_dose·2·portion_multiplier``,
    ICR ``icr_dose`` se stropem ``icr_dose·2``. Jinak ``(None, None)`` = B+ se
    nepočítá (chybějící vstupy ⇒ NULL)."""
    if zdroj == "icr" and icr_dose is not None:
        return icr_dose, round(icr_dose * 2.0, 1)
    if zdroj == "midi" and portion_multiplier is not None:
        return meal_dose, round(avg_first_dose * 2.0 * portion_multiplier, 1)
    return None, None


async def _bplus_nanecisto(
    db: AsyncSession,
    user_id: int,
    *,
    davky: list[dict] | None,
    matched_iob: float,
    current_iob: float,
    korekce: float,
    zaklad: float,
    trend_adj: float,
    relative_cap: float | None,
    current_cgm: float,
    tdd: float | None,
    locale: str | None,
    meal_id: int | None = None,
    meal_event_klic: str | None = None,
) -> dict | None:
    """⭐ B30.1 fáze 1 — dávka podle pravidla B+ NANEČISTO (runbook B30.1).

    ⛔⛔ **DO NÁVRHU DÁVKY NEVSTUPUJE.** Volá se až po výpočtu hlavní dávky;
    výsledek jde jen do ``bolus_suggestions.davka_bplus`` (+ použité složky).
    Stejný vzorec jako dnešní dávka, jen krok ``iob_adj`` nahrazuje
    `historie_rozpad.bplus_iob_adj`; pak STEJNÉ pojistky (G4, G1, G2, 30 U)
    a `_uplatni_strop_iob` s odhozenými seznamy (nic se nezapíše).

    ``IOB_jidlo`` = zbytek dávek s ``meal_event_id`` **a** návrhem ×
    podíl jídla ze snímku návrhu (A9). Snímky se čtou JEDNÍM dotazem, jen když
    taková dávka existuje (v savepointu — chyba nesmí zablokovat transakci).
    Vrací ``{"davka", "iob_jidlo", "iob_korekce"}`` nebo None (neznámé).

    ⭐ OPR-1 bod 10 (NOC-B30-02): dávky k PRÁVĚ počítanému jídlu (druhý
    výpočet téhož jídla, přídavek) do ``IOB_jidlo`` nepatří — jsou
    ``IOB_korekce`` (runbook B30.1 „vše ostatní = IOB_korekce"). Které to jsou:
    * klient poslal ``meal_event_klic`` (= ``meal_events.idempotency_key``)
      ⇒ dávky navázané na TENTO záznam jídla (druhý dotaz ve stejném
      savepointu, jen když je co porovnat);
    * starý klient bez klíče ⇒ dávky, jejichž návrh byl pro STEJNÉ jídlo
      z katalogu (``bolus_suggestions.meal_id == meal_id``) — fail-safe
      směrem k dnešku (dřívější porce téhož jídla se bere jako korekce)."""
    from services.historie_rozpad import bplus_iob_adj, iob_jidlo_z_davek

    if davky is None:
        if matched_iob and matched_iob > 0:
            return None  # inzulin k jídlu působí, ale nevíme, z jakých dávek
        davky = []
    ids = sorted({d["bolus_suggestion_id"] for d in davky
                  if d.get("bolus_suggestion_id") is not None})
    snimky: dict = {}
    aktualni_event_id = None
    if ids:
        async with db.begin_nested():
            r = await db.execute(
                select(
                    BolusSuggestion.id, BolusSuggestion.suggested_dose,
                    BolusSuggestion.correction_dose,
                    BolusSuggestion.trend_adjustment,
                    BolusSuggestion.iob_adjustment,
                    BolusSuggestion.meal_id,  # OPR-1 bod 10
                ).where(
                    BolusSuggestion.user_id == user_id,
                    BolusSuggestion.id.in_(ids),
                )
            )
            for row in r.all():
                snimky[row.id] = {
                    "suggested_dose": row.suggested_dose,
                    "correction_dose": row.correction_dose,
                    "trend_adjustment": row.trend_adjustment,
                    "iob_adjustment": row.iob_adjustment,
                    "meal_id": getattr(row, "meal_id", None),
                }
            # OPR-1 bod 10: id právě počítaného záznamu jídla (tenant-scoped).
            if meal_event_klic and any(
                    d.get("meal_event_id") is not None for d in davky):
                r_ev = await db.execute(
                    select(MealEvent.id).where(
                        MealEvent.user_id == user_id,
                        MealEvent.idempotency_key == meal_event_klic,
                    )
                )
                aktualni_event_id = r_ev.scalar_one_or_none()

    def _k_pocitanemu_jidlu(d: dict) -> bool:
        """OPR-1 bod 10: dávka patří k PRÁVĚ počítanému jídlu?"""
        if meal_event_klic:
            return (aktualni_event_id is not None
                    and d.get("meal_event_id") == aktualni_event_id)
        snimek = snimky.get(d.get("bolus_suggestion_id"))
        return (meal_id is not None and snimek is not None
                and snimek.get("meal_id") == meal_id)

    davky_jinych_jidel = [d for d in davky if not _k_pocitanemu_jidlu(d)]
    iob_jidlo = min(max(0.0, iob_jidlo_z_davek(davky_jinych_jidel, snimky)),
                    float(current_iob))
    iob_adj_b = bplus_iob_adj(current_iob, iob_jidlo, korekce)
    davka = round(zaklad + korekce + iob_adj_b + trend_adj, 1)
    _limity: list[dict] = []
    davka = _apply_shared_guardrails(
        davka, relative_cap=relative_cap, cap_label="",
        current_cgm=current_cgm, current_iob=current_iob, tdd=tdd,
        guardrails=[], warnings=[], locale=locale, limits=_limity,
    )
    davka, _ = _uplatni_strop_iob(
        _limity, davka, current_iob=current_iob, tdd=tdd, tr=translator(locale))
    if davka is not None and (davka < 0 or _je_presna_nula(davka)):
        davka = 0.0
    return {
        "davka": davka,
        "iob_jidlo": round(iob_jidlo, 2),
        "iob_korekce": round(float(current_iob) - iob_jidlo, 2),
    }


def build_iob_breakdown(
    *,
    current_iob: float,
    matched_iob: float | None,
    free_iob: float | None,
    meal_doses: list[dict] | None,
) -> dict | None:
    """FÁZE 0 atribuce IOB: informativní rozpad aktivního inzulinu.

    ⛔⛔ **NEVSTUPUJE DO VÝPOČTU DÁVKY.** Od doporučení se dál odečítá CELÉ
    ``current_iob`` (``iob_adj = -round(current_iob, 1)``). Tahle funkce jen
    POJMENOVÁVÁ, kolik z toho IOB už „patří" předchozímu jídlu — přesně to,
    co si dnes uživatel počítá v hlavě. Fáze 1 (atribuce ve výpočtu) je
    samostatné rozhodnutí s lékařem studie, viz
    ``docs/DESIGN-IOB-COB-atribuce-davkovac-2026-07-25.md`` §7.

    Fail-safe: když atribuce není k dispozici (``meal_doses is None`` = výpočet
    selhal), vrací ``None`` → klient nemá co zobrazit a chová se jako dnes.
    Prázdný seznam (``[]``) je legitimní odpověď „nic není připsané jídlu".

    :param current_iob: serverový IOB (exponenciála oref0) celkem, U.
    :param matched_iob: část připsaná jídlu (``meal_event_id`` link), U.
    :param free_iob: zbytek = korekční/volné IOB, U.
    :param meal_doses: rozpad per dávka, nebo None při selhání atribuce.
    """
    if meal_doses is None or matched_iob is None or free_iob is None:
        return None
    try:
        return {
            "total": round(float(current_iob), 2),
            "meal_attributed": round(float(matched_iob), 2),
            "correction": round(float(free_iob), 2),
            "meal_doses": meal_doses,
            # Explicitní kontrakt pro mobil i pro každého, kdo to bude číst:
            # tohle je POPIS, ne vstup do dávky.
            "informational_only": True,
            "phase": 0,
        }
    except (TypeError, ValueError):  # pragma: no cover — fail-safe
        logger.warning("iob_breakdown_build_failed", exc_info=True)
        return None


async def _compute_matched_iob(db: AsyncSession, user_id: int) -> float:
    """Sprint 7 FIX-4: IOB z dávek NAVÁZANÝCH na jídlo (meal_event_id).

    SJEDNOCENÍ IOB MODELŮ (2026-08)
    -------------------------------
    Dřív se tady počítal VLASTNÍ LINEÁRNÍ pokles ``1 - elapsed/300`` s natvrdo
    DIA = 300 min pro všechny rychlé analogy, zatímco ``current_iob``
    (viz `_compute_server_iob`) je SERVEROVÝ model (exponenciála oref0, B31.5), který
    respektuje subtyp inzulinu (`INSULIN_SUBTYPE_PARAMS`: Fiasp 240/55,
    NovoRapid 300/75, Humalog 270/65, Apidra 255/60, Lyumjev 240/50).
    Zobrazovaný rozdíl ``iob_free = current_iob − matched_iob`` tedy odečítal
    DVA RŮZNÉ MODELY od sebe. U Fiaspu se navíc obě chyby sčítaly: matched
    počítal, jako by inzulin účinkoval ještě hodinu po skutečném odeznění →
    ``iob_free`` uměle nízký, v krajním případě ``matched > current``.

    Nyní se používá TÝŽ výpočet jako pro ``current_iob``
    (`services.iob_service.calculate_iob_at_time` + per-pero subtypy
    z `insulin_pen_subtypes`), jen nad PODMNOŽINOU dávek s
    ``meal_event_id IS NOT NULL``. Sémantika „matched" — tedy KTERÉ dávky se
    počítají (link zakládá výhradně `services.dose_enrichment.set_dose_meal_link`)
    — se NEMĚNÍ; mění se jen MODEL výpočtu.

    Protože je dávková množina PODMNOŽINOU té, ze které se počítá
    ``current_iob``, a model i parametry jsou identické, platí nově
    ``matched_iob <= current_iob`` (a tedy ``iob_free >= 0`` bez ořezu).
    Filtr ``insulin_type == "rapid"`` byl proto z SQL odstraněn — o výběr
    rychlých inzulinů se stará `iob_service._is_rapid` (RAPID_TYPES + None =
    konzervativně rapid) PŘESNĚ tak jako u ``current_iob``. Kdyby tu filtr
    zůstal, byla by matched množina užší jinak než definicí „linknuto na
    jídlo" a rozpad by zase lhal.

    DO VÝPOČTU DÁVKY TATO HODNOTA NEVSTUPUJE (AUDIT-FIX 2026-06 C2, viz
    `suggest_dose`) — slouží výhradně k informativnímu rozpadu v ``breakdown``
    (``iob_matched`` / ``iob_free``). Změna modelu tu proto NESMÍ a NEMŮŽE
    pohnout doporučenou dávkou.

    Sprint 9 FIX-3: if the user has ZERO linked doses (the common case
    before any backfill has run), skip the main scan entirely. This
    avoids a full-table pass for users whose NFC-scanned doses have
    never been paired yet.

    Returns matched IOB in units (U). Always >= 0.

    FÁZE 0 ATRIBUCE IOB (2026-08-26): tělo přesunuto do
    :func:`_compute_matched_iob_with_detail`, aby šel vedle součtu vytáhnout
    i rozpad PER DÁVKU (pro informativní text „X U z jídla v HH:MM").
    Návratová hodnota téhle funkce je BIT-IDENTICKÁ s předchozí verzí.
    """
    total, _detail = await _compute_matched_iob_with_detail(db, user_id)
    return total


async def _compute_matched_iob_with_detail(
    db: AsyncSession, user_id: int
) -> tuple[float, list[dict]]:
    """Totéž co :func:`_compute_matched_iob`, ale vrací i rozpad per dávka.

    ⛔ **DO VÝPOČTU DÁVKY NEVSTUPUJE NIC Z TOHOTO.** Fáze 0 návrhu
    ``docs/DESIGN-IOB-COB-atribuce-davkovac-2026-07-25.md`` = POUZE ZOBRAZENÍ.
    Doporučená dávka se nesmí změnit ani o setinu (klinické jádro
    projektu); změna matematiky je samostatné rozhodnutí s lékařkou.

    Součet ``total`` se počítá JEDNÍM voláním ``calculate_iob_at_time`` nad
    celou množinou — přesně jako dřív, tedy bit-identicky. Detail se dopočítá
    zvlášť voláním téže funkce nad JEDNOU dávkou (funkce je prostý součet přes
    dávky, takže se jen rozloží tentýž výpočet); ``total`` se z detailu NIKDY
    neskládá, aby se nemohlo lišit zaokrouhlením.

    Returns: ``(matched_iob_U, [{"dose_amount_u", "remaining_u", "timestamp",
    "minutes_ago"}, ...])`` — seznam je seřazený od nejnovější dávky a obsahuje
    jen dávky, ze kterých ještě něco zbývá (> 0,05 U).
    """
    now = datetime.now(timezone.utc)
    # Lookback = max DIA napříč subtypy — IDENTICKY jako `_compute_server_iob`.
    # (Dřív natvrdo 300; číslo je dnes shodou okolností stejné, ale musí se
    # hýbat společně se subtype tabulkou, ne nezávisle.)
    # ⭐ B7: parametry uživatele (z `_IOB_PARAMETRY`; None = před B7) a okno =
    # jeho max DIA.
    _iob_par = _IOB_PARAMETRY.get()
    _max_dia = _iob_max_dia(_iob_par)
    since = now - timedelta(minutes=_max_dia)

    # Sprint 9 FIX-3: fast existence probe first. Uses the new partial
    # index on insulin_doses(user_id, meal_event_id) WHERE meal_event_id
    # IS NOT NULL (migration 0031) — essentially O(1) when no rows qualify.
    probe_r = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.user_id == user_id,
            InsulinDose.meal_event_id.is_not(None),
            InsulinDose.timestamp >= since,
            InsulinDose.timestamp <= now,
        )
    )
    if (probe_r.scalar() or 0) == 0:
        _BPLUS_DAVKY.set([])  # B30.1 f1: žádná dávka k jídlu ⇒ IOB_jidlo 0
        return 0.0, []

    doses_r = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # 2026-07: priming ("průtok pera") se nepočítá do statistik
            InsulinDose.meal_event_id.is_not(None),
            InsulinDose.timestamp >= since,
            InsulinDose.timestamp <= now,
        )
        .order_by(InsulinDose.timestamp.asc())
    )
    doses = doses_r.scalars().all()
    if not doses:
        # Probe počítá i smazané/priming dávky (běží nad partial indexem);
        # když po plných filtrech nic nezbude, ušetříme dotaz na pera.
        _BPLUS_DAVKY.set([])  # B30.1 f1: žádná dávka k jídlu ⇒ IOB_jidlo 0
        return 0.0, []

    # Per-pero subtypy (M236b) — stejný zdroj jako `_compute_server_iob`,
    # IOB timeline i report.
    pen_r = await db.execute(
        select(InsulinPenSubtype.insulin_name, InsulinPenSubtype.insulin_subtype)
        .where(InsulinPenSubtype.user_id == user_id)
    )
    pen_subtypes = {row.insulin_name: row.insulin_subtype for row in pen_r}

    matched, _active = calculate_iob_at_time(
        doses, now, pen_subtypes=pen_subtypes, iob_params=_iob_par,  # B7
    )

    # FÁZE 0: rozpad per dávka — JEN pro zobrazení. Nikam se nesčítá zpět
    # (viz docstring), takže ani chyba tady nemůže pohnout `matched`.
    detail: list[dict] = []
    # ⭐ B30.1 fáze 1 (B+ NANEČISTO): zbytek KAŽDÉ dávky k jídlu + vazba na
    # návrh — jen pro `_bplus_nanecisto` (přes `_BPLUS_DAVKY`, žádný dotaz
    # navíc). ⛔ Do `matched` ani do dávky nevstupuje.
    _bplus_sber: list[dict] = []
    for d in doses:
        _rem, _ = calculate_iob_at_time([d], now, pen_subtypes=pen_subtypes,
                                        iob_params=_iob_par)  # B7
        _bplus_sber.append({
            "zbytek_u": float(_rem),
            "bolus_suggestion_id": getattr(d, "bolus_suggestion_id", None),
            "pizza_label": getattr(d, "pizza_label", None),
            # OPR-1 bod 10: ke kterému záznamu jídla (B+ pozná „právě
            # počítané jídlo"). ⛔ Do `matched` ani do dávky nevstupuje.
            "meal_event_id": getattr(d, "meal_event_id", None),
        })
        _rem = round(float(_rem), 2)
        if _rem <= 0.05:
            continue
        detail.append({
            "dose_amount_u": round(float(d.amount), 2),
            "remaining_u": _rem,
            "timestamp": d.timestamp.isoformat(),
            "minutes_ago": int((now - d.timestamp).total_seconds() // 60),
        })
    detail.sort(key=lambda x: x["minutes_ago"])
    _BPLUS_DAVKY.set(_bplus_sber)

    return round(float(matched), 2), detail


async def _has_recent_mixed_insulin(
    db: AsyncSession, user_id: int, *, now: datetime
) -> bool:
    """Fail-closed treatment-regimen guard for unsupported premix (GB-003)."""
    since = now - timedelta(days=_TDD_WINDOW_DAYS)
    result = await db.execute(
        select(func.count(InsulinDose.id)).where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.insulin_type == "mixed",
            InsulinDose.timestamp >= since,
            InsulinDose.timestamp <= now,
        )
    )
    return (result.scalar() or 0) > 0


async def _compute_server_iob(db: AsyncSession, user_id: int) -> float:
    """A2 (AUDIT-CODEX-2 2026-07): aktuální IOB spočtený SERVEROVÝM
    modelem — exponenciála oref0 (services.iob_service.calculate_iob_at_time) ze
    SERVEROVÝCH dávek uživatele v `now`. Nahrazuje klientský current_iob
    (mobil: lineární model, DIA 270, ignoruje subtypy) jako autoritativní
    vstup do bolus výpočtu (iob_adj) i do G2 kombIOB stropu.

    Vylučuje is_prime + is_deleted (jako IOB timeline); calculate_iob_at_time
    počítá jen rapid dávky a řeší subtypy (per-dávka → per-pero → detekce
    z názvu → default). Vrací IOB v U (>= 0)."""
    now = datetime.now(timezone.utc)
    # Lookback = max DIA napříč subtypy (starší dávky už mají IOB = 0).
    # ⭐ B7: parametry uživatele (`_IOB_PARAMETRY`, nastaví je router přes
    # `_s_iob_parametry`); None = hodnoty před B7 ⇒ bit po bitu jako dřív.
    _iob_par = _IOB_PARAMETRY.get()
    if _iob_par is None:
        # ⭐ NOC-B7-01 (noc 3. 10. 2026): dřív jen `debug` ⇒ nová cesta bez
        # `iob_parametry=` by uživateli v1 tiše počítala tabulkou před B7.
        # Teď `warning` (výpočet beze změny — pro migrované = bit po bitu).
        logger.warning("iob.parametry.nepredane_server_iob", user_id=user_id)
    _max_dia = _iob_max_dia(_iob_par)
    since = now - timedelta(minutes=_max_dia)

    doses_r = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # priming se nepočítá do IOB
            InsulinDose.timestamp >= since,
            InsulinDose.timestamp <= now,
        )
        .order_by(InsulinDose.timestamp.asc())
    )
    doses = doses_r.scalars().all()

    # Per-pero subtypy (M236b) — stejný zdroj jako IOB timeline / report.
    pen_r = await db.execute(
        select(InsulinPenSubtype.insulin_name, InsulinPenSubtype.insulin_subtype)
        .where(InsulinPenSubtype.user_id == user_id)
    )
    pen_subtypes = {row.insulin_name: row.insulin_subtype for row in pen_r}

    iob_value, _active = calculate_iob_at_time(
        doses, now, pen_subtypes=pen_subtypes, iob_params=_iob_par,  # B7
    )
    return round(float(iob_value), 2)


async def _get_tdd_stats(db: AsyncSession, user_id: int) -> tuple[float | None, int]:
    """A3 (AUDIT-CODEX-2 2026-07): KANONICKÝ průměrný TDD + počet dnů S DATY
    za posledních 14 dní.

    Používá STEJNÝ výpočet jako doktorský report (utils.insulin_types):
      - filtr TDD_TYPES (rapid + bazál + mixed; neznámé texty se NEpočítají),
      - is_prime + is_deleted vyloučeny,
      - seskupení per LOKÁLNÍ den v pásmu PACIENTA (TZ-N1; bez zóny
        `settings.tz` = Europe/Prague),
      - avg_tdd = sum(denních) / POČET DNŮ S DATY (ne fixní /14).

    Dřív se dělilo fixně 14 a bez typového filtru → u řídkých dat nebezpečný
    UNDERDOSE (např. 2 dny po 40 U za 14 dní → TDD 5.7 místo 40 → ICR ~88 g/U
    místo 12.5). TDD krmí Rule 100/500 fallbacky i bezpečnostní stropy G2/G_abs.
    Vrací (avg_tdd | None, day_count).

    ⭐ K-Z133-1 (majitel 3. 11. 2026: *„1 -> jednoznacne A“* = schválená změna
    VSTUPU dávky): průměr jen z přesně posledních 14 CELÝCH UZAVŘENÝCH místních
    dnů pacienta (včera … dnes−14). ⛔ Dnešek (rozjetý den) se nepočítá a ⛔
    ani zbytek dne před 14 dny (dřív okno „teď − 14 × 24 h“ ⇒ dva neúplné dny
    ⇒ průměr závislý na denní hodině). Dny BEZ dávek se dál NEpočítají do
    jmenovatele (dělí se počtem dnů S DATY) — sémantika chybějících dnů
    beze změny."""
    # Dotaz bere o 2 dny širší okno (pásmo pacienta známe až z vrácených
    # dávek — ⛔ žádný další dotaz) a přesné uzavřené dny se vyberou níž.
    _ted = datetime.now(timezone.utc)
    since = _ted - timedelta(days=_TDD_WINDOW_DAYS + 2)
    # ⭐ TZ-N1 (run5, 31. 10. 2026; majitel *„oprav VSECHNO“* = schválená změna
    # VSTUPU): dny se dělí podle pásma PACIENTA (`user_profiles.timezone`),
    # ⛔ ne natvrdo Praha. Pásmo jde TÝMŽ dotazem (korelovaný poddotaz přes
    # `with_expression`) ⇒ ⛔ žádný další `db.execute` (kontrakt počtu dotazů
    # golden FakeDb). `populate_existing`: dávky už načtené v session (IOB)
    # by jinak výraz nedostaly. Bez zóny / nevalidní ⇒ `settings.tz`
    # (výchozí Europe/Prague) ⇒ u pražského pacienta BIT PO BITU beze změny.
    tz_poddotaz = (
        select(UserProfile.timezone)
        .where(UserProfile.user_id == InsulinDose.user_id)
        .correlate(InsulinDose)
        .scalar_subquery()
    )
    r = await db.execute(
        select(InsulinDose)
        .options(with_expression(InsulinDose.tz_pacienta, tz_poddotaz))
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),  # priming se nepočítá do statistik
            InsulinDose.timestamp >= since,
            InsulinDose.timestamp <= datetime.now(timezone.utc),
        )
        .execution_options(populate_existing=True)
    )
    doses = r.scalars().all()
    # {local_day: tdd_units}, filtr TDD_TYPES, den v pásmu pacienta
    _zona = _zona_pacienta_z_davek(doses)
    daily = uzavrene_dny(
        daily_tdd_local(doses, tz=_zona),
        dnes=_ted.astimezone(_zona).date(),
        pocet_dnu=_TDD_WINDOW_DAYS,
    )  # K-Z133-1 (majitel 3. 11. 2026): jen 14 uzavřených dnů
    if not daily:
        return None, 0
    return avg_tdd_from_daily(daily), len(daily)


def _zona_pacienta_z_davek(doses):
    """TZ-N1: zóna pacienta z ``tz_pacienta`` dávek (viz `_get_tdd_stats`).

    Stejný řetěz jako :func:`utils.time_utils.resolve_user_timezone`:
    profil (IANA) → ``settings.tz`` → Europe/Prague. Dávky bez výrazu
    (testovací atrapy, objekt mimo dotaz) ⇒ ``settings.tz``."""
    vychozi = safe_zoneinfo(settings.tz)
    for d in doses:
        nazev = getattr(d, "tz_pacienta", None)
        if nazev:
            return safe_zoneinfo(nazev, default=vychozi)
    return vychozi


async def _get_avg_tdd(db: AsyncSession, user_id: int) -> float | None:
    """A3: kanonický průměrný TDD (pro bezpečnostní stropy G2 / G_abs_cap).

    Vrací avg TDD i při málo dnech — nižší TDD jen ZPŘÍSNÍ stropy (bezpečné,
    tighter cap). Pro Rule 100/500 fallbacky použij _get_tdd_stats() a vyžaduj
    MIN_TDD_DAYS_FOR_FALLBACK dnů pokrytí (jinak by fallback dal divoký ICR/ISF)."""
    tdd, _days = await _get_tdd_stats(db, user_id)
    return tdd


def _build_response(db, user_id, meal_id, *, suggested, confidence, warnings, guardrails, message, midi_count, cgm_stale=False,
                    iob_authority_uncertain=False, iob_authority_reason=None,
                    server_ledger_behind=False, missing_inputs=None):
    """Build a response dict for insufficient-data or error cases.

    GB-001: authority pole mají default neutral (False/None/False) — větve
    PŘED reconciliací (GB-003 mixed insulin) je nepředávají, protože jejich
    odmítnutí dávky je autoritě nadřazené a nesmí ho v UI překrýt stav
    "sladit dávky". Větve ZA reconciliací (G7) předávají skutečné hodnoty.
    """
    return {
        "suggestion_id": None,
        "suggested_dose": suggested,
        "confidence": confidence,
        "midi_count": midi_count,
        "message": message,
        # 2026-08-31: strojově čitelné „co uživateli chybí" (viz suggest_dose).
        # Informativní — na rozhodnutí NEVYDAT dávku nemá vliv.
        "missing_inputs": list(missing_inputs or []),
        "warnings": warnings,
        "breakdown": {"guardrails_applied": guardrails},
        "history": {"total_occurrences": 0, "successful": 0},
        "delayed_absorption": {"detected": False},
        "cgm_stale": cgm_stale,  # A1
        "iob_authority_uncertain": iob_authority_uncertain,  # GB-001
        "iob_authority_reason": iob_authority_reason,  # GB-001
        "server_ledger_behind": server_ledger_behind,  # GB-001
        # INCIDENT-PORTION #3: pole je v KAŽDÉ odpovědi; tahle větev žádnou
        # dávku nevydává, takže žádný strop nezasáhl.
        "dose_limited": dict(_EMPTY_DOSE_LIMITED),
    }


async def _get_user_icr(db: AsyncSession, user_id: int) -> tuple[float | None, str | None]:
    """M280+M311c: Get ICR (Insulin-to-Carb Ratio) with source.

    Priority: user_profiles.icr (manual) → fallback 500/TDD (ADA standard).
    Returns: (icr_value, source) where source is "manual" or "rule_500" or None.
    """
    prof_r = await db.execute(
        select(UserProfile.icr).where(UserProfile.user_id == user_id)
    )
    icr_val = prof_r.scalar()
    if icr_val and icr_val > 0:
        return icr_val, "manual"

    # Fallback: 500 rule — ICR = 500 / TDD
    # A3: jen při dostatečném pokrytí dní (>= MIN_TDD_DAYS_FOR_FALLBACK). Při
    # řídkých datech by fallback dal absurdně velký ICR (např. 88 g/U) →
    # underdose. Raději ICR NEVRACET (kalkulačka pak vyzve k ručnímu zadání).
    tdd, tdd_days = await _get_tdd_stats(db, user_id)
    if tdd and tdd > 0 and tdd_days >= MIN_TDD_DAYS_FOR_FALLBACK:
        return round(500 / tdd, 1), "rule_500"

    return None, None

    return None
