"""M261b: MealProtocol builder + outcome evaluator.

build_protocol() — zpětně sestaví MealProtocol z existujících dat.
evaluate_pending_outcomes() — vyhodnotí CGM křivku 4h po jídle.

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md
"""
import statistics as pystats
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.glucose_reading import GlucoseReading
from models.insulin_dose import InsulinDose
from models.iob_timeline import IOBTimeline
from models.meal import Meal
from models.meal_event import MealEvent
from models.insulin_pen_subtype import InsulinPenSubtype
from models.meal_protocol import MealProtocol
from models.rescue_event import RescueEvent
from services.iob_service import calculate_iob_at_time
from utils.logging import get_logger

logger = get_logger(__name__)


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ V2b-A1 (25. 9. 2026) — PRAVIDLA HISTORIE JÍDLA (rozhodnutí majitele)
# ═══════════════════════════════════════════════════════════════════════════
# Tady je JEDINÉ místo, kde se rozhoduje, co smí do historie jídla a kdy je
# jídlo „úspěšné". Volá je kalkulačka (`bolus_calculator_service.suggest_dose`)
# i přestavba historie (V2b-A2: po změně, týdně, celá historie). ⛔ Nekopírovat
# jinam — přestavba i návrh musí jet podle STEJNÝCH pravidel.
#
# * K2-2 B (C01): do historie jídla vstupují JEN dávky přiřazené k tomuto
#   jídlu (`insulin_doses.meal_event_id` ⇒ akce `linked_to == "this_meal"`).
#   Korekce (`unlinked`) ani dávky k jiným jídlům (`other_meal`) ⛔ NIKDY,
#   a ⛔ žádný fallback „první dávka v okně". Majitel: *„ok → nechám si
#   poradit → dejme B"* (KOLO-2).
# * Q3 b / DK3: prostřik nikdy (filtr `is_prime` v `build_protocol`, V2a-A1).
# * Q3 c A (C03): „úspěch" jen s reálným CGM z ≥ 70 % čtyřhodinového okna
#   a bez díry > 30 min; jinak „nelze posoudit" (`success = NULL`,
#   `outcome_evaluated = True`) ⇒ do historie nevstoupí.
# * K4-2 (NEW13): chybí-li IOB timeline, `iob_before` a IOB skupina se
#   spočítají přímo z dávek (`_iob_pred_jidlem_z_davek`).
#
# ⭐ V2c-Z (25. 9. 2026) — rozhodnutí majitele O50, O51, O53, O54
# (PRUBEH.md „Rozhodnutí majitele na konci V2b": *„O49–O54 dle doporučení"*):
# * O50 (c): druhá dávka pizza efektu ⛔ nebere dávku k JINÉMU jídlu
#   (`other_meal`) ani prostřik; nepřiřazené dávky dál ano
#   (`je_druha_davka_pizzy` — jediné místo pravidla; od B8.1 pro velikost
#   a četnost `druhe_davky_pizzy`, viz blok „B8.1" níž).
# * O51 (b): body CGM s `quality_flag` (frozen / warmup / sensor_expired /
#   sensor_inactive = `cgm_ingest_guard.STATS_EXCLUDED_FLAGS`) nevstupují do
#   pokrytí ani metrik ⇒ zamrzlý senzor = „nelze posoudit" (DK11).
# * O53 (b): úspěch jídla jen z JEDNOHO senzoru (`vyber_zdroj_cgm`): prioritní
#   (DK2), když okno nepokryje ⇒ druhý CELÝ; bez priority senzor s větším
#   pokrytím, při shodě hustší. ⛔ Body dvou senzorů se nemíchají.
# * O54 (b): vlastní dávka jídla ⛔ do `iob_before` ani u časové osy IOB.

#: Q3 c A — délka vyhodnocovacího okna po jídle (min).
VYHODNOCENI_OKNO_MIN = 240
#: Q3 c A — minimální časové pokrytí okna reálným CGM (podíl 0–1).
VYHODNOCENI_MIN_POKRYTI = 0.70
#: Q3 c A — největší přípustná díra mezi sousedními body (min), včetně
#: začátku okna → první bod a poslední bod → konec okna.
VYHODNOCENI_MAX_DIRA_MIN = 30.0
#: Kolik času „pokryje" jeden bod CGM na každou stranu (min). 7,5 min =
#: polovina 15min kadence historie Libre; stejná tolerance jako párování
#: CGM s IOB timeline a `cgm_before`. ⇒ 1min, 5min i 15min kadence dají při
#: plné křivce 100 % (pokrytí se měří ČASEM, ne počtem bodů).
VYHODNOCENI_POLOMER_BODU_MIN = 7.5
#: Zdroje, které nejsou reálný CGM (ruční glukometr) — do pokrytí ani do
#: metrik vyhodnocení nevstupují.
_NE_CGM_ZDROJE = ("manual",)


def davky_k_jidlu(protokol) -> list[float]:
    """⭐ K2-2 B: dávky, které smí do historie jídla — JEN ``this_meal``.

    Vrací množství (U) bolusových akcí s ``linked_to == "this_meal"`` v pořadí,
    v jakém jsou v ``actions`` (chronologicky). Prázdný seznam = protokol
    nemá vlastní dávku ⇒ do návrhu z historie se ⛔ nepočítá (ani jako
    „podání" pro K5-3). Protokoly bez značky (před Sprint 10) se berou jako
    bez vlastní dávky — přestavba (V2b-A2) je přepíše se značkami.
    """
    return [
        a.get("amount", 0)
        for a in (getattr(protokol, "actions", None) or [])
        if a.get("type") == "bolus" and a.get("linked_to") == "this_meal"
    ]


#: M262 — druhá dávka pizza efektu = bolus víc než 30 min po jídle.
PIZZA_DRUHA_DAVKA_PO_MIN = 30


def je_druha_davka_pizzy(akce) -> bool:
    """⭐ O50 (c): smí akce protokolu být „druhou dávkou" pizza efektu?

    Bolus víc než ``PIZZA_DRUHA_DAVKA_PO_MIN`` po jídle, ⛔ ale ne dávka
    přiřazená k JINÉMU jídlu (``linked_to == "other_meal"`` — ta nikdy není
    druhou dávkou tohohle jídla, stejná logika jako K2-2 B) a ⛔ ne prostřik
    (DK3; `build_protocol` ho do ``actions`` nedává, tady jen pojistka).
    Nepřiřazené (``unlinked``), vlastní (``this_meal``) i staré akce bez
    značky zůstávají jako dosud — auto-párování „1 jídlo = 1 dávka" druhou
    dávku k jídlu nepřiřadí, striktní K2-2 B by detekci pizzy vypnulo.

    ⚠️ B8.1 (2. 10. 2026): CO je druhá dávka pro velikost a četnost určuje
    nově ``druhe_davky_pizzy`` (s první dávkou a ``pizza_label``). Tahle
    funkce zůstává JEN pro potlačení rušivé dávky v detekci z křivky
    (BUG-013) — ⛔ B8.5 / NOC-OTAZKY B21: detekce z křivky se nemění.
    """
    return (
        akce.get("type") == "bolus"
        and (akce.get("time_offset_min") or 0) > PIZZA_DRUHA_DAVKA_PO_MIN
        and akce.get("linked_to") != "other_meal"
        and not akce.get("is_prime")
    )


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ B8.1 (medicínský audit 2026-10, M-040; implementace 2. 10. 2026)
# ═══════════════════════════════════════════════════════════════════════════
# Rozhodnutí majitele (runbook B8, NOC-OTAZKY B20–B23, „vše podle doporučení"):
# druhá (pizza) dávka je jen bolus, kterému u jídla PŘEDCHÁZELA první dávka.
# * „První dávka" = NEJDŘÍVĚJŠÍ bolus, který může k jídlu patřit (⛔ ne
#   `other_meal`, ⛔ ne prostřik — B22), v okně [−30 min, +6 h] od času jídla
#   (B20). Je to první dávka VŽDY — i když přišla pozdě (zpětně zapsané jídlo
#   s jedinou dávkou v +47 min už NENÍ pizza; pozdní první dávka zůstává
#   v protokolu pro budoucí učení načasování).
# * Druhá dávka = jiný takový bolus > 30 min po jídle, který uživatel
#   neoznačil `pizza_label == "ne"` (B8.2, „Ne, korekce").
# * ⛔ B21 / B8.5: potlačení rušivé dávky v detekci z KŘIVKY (BUG-013) dál
#   čte starou `je_druha_davka_pizzy` — detekce z křivky se nemění.
# * ⛔ Výpočet `/suggest` (první dávka) to nečte — mění se jen VSTUP velikosti
#   a četnosti druhé dávky (`_detect_from_protocols`, cesta „z tvých dávek").

#: B20: okno, ve kterém se hledá „první dávka" jídla (min od času jídla).
PIZZA_PRVNI_DAVKA_OD_MIN = -30
PIZZA_PRVNI_DAVKA_DO_MIN = 360

#: B8.2: hodnoty `insulin_doses.pizza_label` (NULL = neoznačeno ⇒ jako dřív).
PIZZA_LABEL_ANO = "ano"
PIZZA_LABEL_NE = "ne"
PIZZA_LABELS = (PIZZA_LABEL_ANO, PIZZA_LABEL_NE)


def muze_patrit_k_jidlu(akce) -> bool:
    """NOC-OTAZKY B22: bolus, který může k jídlu patřit — ⛔ ne dávka k JINÉMU jídlu
    (``other_meal``), ⛔ ne prostřik. Vlastní, nepřiřazené i staré akce bez
    značky ano."""
    return (
        akce.get("type") == "bolus"
        and akce.get("linked_to") != "other_meal"
        and not akce.get("is_prime")
    )


def prvni_davka_jidla(actions) -> int | None:
    """B8.1 (b) + B20 + B22: index „první dávky" jídla v ``actions`` —
    nejdřívější bolus, který může k jídlu patřit, v okně [−30 min, +6 h].
    ``None`` = jídlo první dávku nemá (⇒ žádná druhá dávka)."""
    nejlepsi: int | None = None
    nejlepsi_off: float | None = None
    for i, a in enumerate(actions or []):
        if not muze_patrit_k_jidlu(a):
            continue
        off = a.get("time_offset_min")
        if off is None:
            continue
        if not (PIZZA_PRVNI_DAVKA_OD_MIN <= off <= PIZZA_PRVNI_DAVKA_DO_MIN):
            continue
        if nejlepsi_off is None or off < nejlepsi_off:
            nejlepsi, nejlepsi_off = i, off
    return nejlepsi


def druhe_davky_pizzy(actions) -> list[dict]:
    """⭐ B8.1: druhé (pizza) dávky jídla, chronologicky (pořadí ``actions``).

    Bolus je druhá dávka, když (a) je > 30 min po čase jídla, (b) ⛔ není
    první dávka jídla (`prvni_davka_jidla`), (c) ⛔ není ``other_meal``,
    (d) ⛔ není prostřik a (e) ⛔ nemá ``pizza_label == "ne"``. Jídlo bez
    první dávky ⇒ prázdný seznam."""
    akce = list(actions or [])
    prvni = prvni_davka_jidla(akce)
    if prvni is None:
        return []
    return [
        a for i, a in enumerate(akce)
        if i != prvni
        and muze_patrit_k_jidlu(a)
        and (a.get("time_offset_min") or 0) > PIZZA_DRUHA_DAVKA_PO_MIN
        and a.get("pizza_label") != PIZZA_LABEL_NE
    ]


def pizza_dotaz_pro_davku(actions, offset_davky: float) -> bool:
    """⭐ B8.2: zeptat se „Byla to pizza dávka?" u dávky v ``offset_davky``
    (min od jídla)? Ano jen když je dávka mezi druhými dávkami jídla podle
    B8.1 (k jídlu už byla první dávka, > 30 min po jídle) a do 6 h
    (``PIZZA_PRVNI_DAVKA_DO_MIN``). Dávka je v ``actions`` označená
    ``"tato_davka": True``; ⛔ už označená (``pizza_label``) ⇒ neptat."""
    if offset_davky is None or offset_davky > PIZZA_PRVNI_DAVKA_DO_MIN:
        return False
    for a in druhe_davky_pizzy(actions):
        if a.get("tato_davka"):
            return a.get("pizza_label") is None
    return False


#: B8.2: jak daleko zpět se hledají dávky, na které se appka může zeptat.
PIZZA_DOTAZ_OKNO_H = 6


async def pizza_dotaz_k_davce(db: AsyncSession, user_id: int, dose) -> dict | None:
    """⭐ B8.2 (M-041): jídlo, ke kterému se u dávky ``dose`` ptát „Byla to
    pizza dávka?", nebo ``None`` (neptat).

    Kandidáti = nesmazaná jídla v [čas dávky − 6 h, čas dávky − 30 min],
    od nejnovějšího. U každého se sestaví akce jako v ``build_protocol``
    (rychlé dávky bez prostřiku, ``linked_to`` vůči tomu jídlu, okno první
    dávky [−30 min, +6 h]) a rozhodne čistá ``pizza_dotaz_pro_davku``.
    ⛔ Dávka k jinému jídlu, prostřik, smazaná, nerychlá nebo už označená
    ⇒ ``None``."""
    if (
        dose is None or dose.is_deleted or dose.is_prime
        or dose.insulin_type != "rapid" or dose.pizza_label is not None
    ):
        return None
    ts = dose.timestamp
    jidla = (await db.execute(
        select(MealEvent)
        .where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp >= ts - timedelta(hours=PIZZA_DOTAZ_OKNO_H),
            MealEvent.timestamp <= ts - timedelta(minutes=PIZZA_DRUHA_DAVKA_PO_MIN),
        )
        .order_by(MealEvent.timestamp.desc())
    )).scalars().all()
    for me in jidla:
        if dose.meal_event_id is not None and dose.meal_event_id != me.id:
            continue  # ⛔ dávka patří k jinému jídlu (NOC-OTAZKY B22)
        davky = (await db.execute(
            select(InsulinDose)
            .where(
                InsulinDose.user_id == user_id,
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.insulin_type == "rapid",
                InsulinDose.is_prime.is_(False),
                InsulinDose.timestamp >= me.timestamp + timedelta(
                    minutes=PIZZA_PRVNI_DAVKA_OD_MIN),
                InsulinDose.timestamp <= me.timestamp + timedelta(
                    minutes=PIZZA_PRVNI_DAVKA_DO_MIN),
            )
            .order_by(InsulinDose.timestamp.asc())
        )).scalars().all()
        akce = []
        for d in davky:
            if d.meal_event_id == me.id:
                linked = "this_meal"
            elif d.meal_event_id is not None:
                linked = "other_meal"
            else:
                linked = "unlinked"
            a = {
                "time_offset_min": round((d.timestamp - me.timestamp).total_seconds() / 60),
                "type": "bolus",
                "amount": round(d.amount, 1),
                "linked_to": linked,
            }
            if d.pizza_label in PIZZA_LABELS:
                a["pizza_label"] = d.pizza_label
            if d.id == dose.id:
                a["tato_davka"] = True
            akce.append(a)
        offset = (ts - me.timestamp).total_seconds() / 60
        if pizza_dotaz_pro_davku(akce, offset):
            return {
                "dose_id": dose.id,
                "amount": round(float(dose.amount), 1),
                "timestamp": ts.isoformat(),
                "meal_event_id": me.id,
                "meal_name": me.meal_name_snapshot,
                "meal_timestamp": me.timestamp.isoformat(),
            }
    return None


async def pizza_dotazy(db: AsyncSession, user_id: int, now: datetime | None = None) -> list[dict]:
    """⭐ B8.2: otevřené dotazy „Byla to pizza dávka?" — neoznačené rychlé
    dávky posledních 6 h, u kterých ``pizza_dotaz_k_davce`` najde jídlo.
    Nejnovější první. Mobil je ukáže jako kartu (NOC-OTAZKY B26)."""
    now = now or datetime.now(timezone.utc)
    davky = (await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.insulin_type == "rapid",
            InsulinDose.pizza_label.is_(None),
            InsulinDose.timestamp >= now - timedelta(hours=PIZZA_DOTAZ_OKNO_H),
            InsulinDose.timestamp <= now,
        )
        .order_by(InsulinDose.timestamp.desc())
        .limit(20)
    )).scalars().all()
    out = []
    for d in davky:
        dotaz = await pizza_dotaz_k_davce(db, user_id, d)
        if dotaz is not None:
            out.append(dotaz)
    return out


def _klic_zdroje_cgm(source: str | None) -> str:
    """``glucose_readings.source`` → senzor (ID z registru, např. ``'libre3'``
    → ``'libre_linkup'``). Neznámý zdroj = sám sebe (⛔ nezahazovat)."""
    from services.cgm_source_priority import source_id_for_reading

    return source_id_for_reading(source) or (source or "?")


def vyber_zdroj_cgm(
    body: list[tuple[datetime, str]], meal_ts: datetime, prioritni: str | None,
) -> tuple[str | None, str]:
    """⭐ O53 (b): ze kterého JEDNOHO senzoru se jídlo vyhodnotí.

    ``body`` = ``(čas, senzor)`` reálných bodů v okně, ``prioritni`` = ID
    prioritního senzoru z profilu (``None`` = priorita nenastavená).
    Vrací ``(senzor | None, důvod)``:
      * jediný senzor ⇒ ten (DK2: bez ohledu na prioritu; dostatek dat se
        posoudí až potom);
      * prioritní okno pokryje (`dostatek_dat_cgm`) ⇒ prioritní;
      * jinak (prioritní nepokryje / nemá data, nebo priorita nenastavená)
        ⇒ senzor, který okno SÁM pokryje — s největším pokrytím, při shodě
        s více body (hustší), při shodě podle ID (stabilně);
      * žádný senzor okno sám nepokryje ⇒ ``None`` („nelze posoudit" /
        čekat). ⛔ Body dvou senzorů se nemíchají, ani když by jejich
        sjednocení stačilo.
    """
    zdroje: dict[str, list[datetime]] = {}
    for ts, z in body:
        zdroje.setdefault(z, []).append(ts)
    if not zdroje:
        return None, "zadna_data"
    if len(zdroje) == 1:
        return next(iter(zdroje)), "jediny_senzor"
    posudek = {z: dostatek_dat_cgm(casy, meal_ts) for z, casy in zdroje.items()}
    if prioritni in zdroje and posudek[prioritni][0]:
        return prioritni, "prioritni"
    kandidati = [z for z in zdroje if z != prioritni and posudek[z][0]]
    if not kandidati:
        return None, "zadny_senzor_nepokryl"
    vybrany = max(kandidati, key=lambda z: (posudek[z][1], len(set(zdroje[z])), z))
    if prioritni is None:
        return vybrany, "bez_priority_vetsi_pokryti"
    return vybrany, "prioritni_nepokryl_druhy_cely"


async def _prioritni_zdroj_cgm(db: AsyncSession, user_id: int) -> str | None:
    """O53: ID prioritního CGM senzoru z profilu (režim ``prefer``), jinak
    ``None``. Tatáž preference a tentýž parser jako obrazovka, alarm
    i kalkulačka (``cgm_source_priority.parse_preference``, FAIL-SAFE)."""
    from models.user_profile import UserProfile
    from services.cgm_source_priority import parse_preference

    prefs = (await db.execute(
        select(UserProfile.data_source_preferences)
        .where(UserProfile.user_id == user_id)
    )).scalar()
    pref = parse_preference(prefs)
    return None if pref.is_latest else pref.preferred


def je_uspesne_podani(protokol) -> bool:
    """⭐ K5-3: „úspěšné podání" = vyhodnocený úspěšný protokol, ne sdílený
    bolus, a s VLASTNÍ dávkou (``davky_k_jidlu``). Počítají se podání, ne
    řádky ``meal_protocols``."""
    return (
        getattr(protokol, "success", None) is True
        and bool(getattr(protokol, "outcome_evaluated", False))
        and not bool(getattr(protokol, "shared_bolus", False))
        and bool(davky_k_jidlu(protokol))
    )


def jen_nejnovejsi_protokol_jidla():
    """V2b-OPRAVY (revize V2b bod 1): SQL podmínka „protokol je NEJNOVĚJŠÍ
    (nejvyšší ``id``) ze všech protokolů svého jídla".

    ``meal_protocols.meal_event_id`` nemá unique a souběh přestaveb mohl jednomu
    jídlu založit dva protokoly; starší z nich zůstal se zastaralými ``actions``
    (např. 6 U po opravě na 4 U). Historie návrhu ho tak počítala jako druhé
    „podání". S touhle podmínkou se každé jídlo počítá nejvýš jednou — vždy
    podle nejnovějšího protokolu (toho, který ``build_protocol`` aktualizuje).
    ⚠️ Rozhoduje nejnovější protokol jídla bez ohledu na ostatní filtry
    (úspěch, skupina IOB) ⇒ zastaralá duplicita nemůže „propadnout" filtrem.
    Protokol bez jídla (``meal_event_id`` NULL) se nevyřazuje.
    """
    from sqlalchemy.orm import aliased

    novejsi = aliased(MealProtocol)
    return ~(
        select(novejsi.id)
        .where(
            novejsi.meal_event_id == MealProtocol.meal_event_id,
            novejsi.id > MealProtocol.id,
        )
        .exists()
    )


def zneplatnit_protokol_smazaneho_jidla(p: MealProtocol) -> None:
    """V2b-OPRAVY (revize V2b bod 8): protokol SMAZANÉHO jídla se ⛔ nemaže,
    jen zneplatní — odpojí se od položky katalogu (``meal_id = NULL``, takže ho
    nevidí historie návrhu, statistiky ani přehled katalogu) a vyhodnocení se
    zahodí („nelze posoudit": ``success = NULL``, ``outcome_evaluated = True``,
    metriky NULL). Vratné: když se jídlo obnoví, ``build_protocol`` protokol
    najde, vrátí ``meal_id`` a přestavba ho vyhodnotí znovu. Necommituje."""
    _vynuluj_vysledek(p)
    p.meal_id = None
    p.outcome_evaluated = True
    p.updated_at = datetime.now(timezone.utc)


def dostatek_dat_cgm(
    casy: list[datetime], meal_ts: datetime,
) -> tuple[bool, float, float]:
    """⭐ Q3 c A: stačí data CGM k posouzení jídla?

    ``casy`` = časy REÁLNÝCH bodů CGM (bez smazaných, kalibrací a ručních
    měření) v okně 0–240 min od ``meal_ts``.
    Vrací ``(dost, pokryti, nejvetsi_dira_min)``:
      * pokrytí = sjednocení intervalů ±7,5 min kolem bodů, oříznuté na okno,
        děleno délkou okna (měří se ČASEM, ne počtem bodů);
      * díra = největší mezera mezi sousedními body včetně okrajů okna;
      * ``dost`` ⇔ pokrytí ≥ 70 % a díra ≤ 30 min.
    """
    okno = float(VYHODNOCENI_OKNO_MIN)
    minuty = sorted({
        (t - meal_ts).total_seconds() / 60 for t in casy
        if 0 <= (t - meal_ts).total_seconds() / 60 <= okno
    })
    if not minuty:
        return False, 0.0, okno
    r = VYHODNOCENI_POLOMER_BODU_MIN
    pokryto = 0.0
    zac, kon = max(0.0, minuty[0] - r), min(okno, minuty[0] + r)
    for m in minuty[1:]:
        a, b = max(0.0, m - r), min(okno, m + r)
        if a <= kon:
            kon = max(kon, b)
        else:
            pokryto += kon - zac
            zac, kon = a, b
    pokryto += kon - zac
    pokryti = pokryto / okno
    hranice = [0.0] + minuty + [okno]
    dira = max(b - a for a, b in zip(hranice, hranice[1:]))
    dost = pokryti >= VYHODNOCENI_MIN_POKRYTI and dira <= VYHODNOCENI_MAX_DIRA_MIN
    return dost, pokryti, dira


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ V3-D (26. 9. 2026) — METRIKY JÍDLA MIMO ÚSPĚCH: AUC, epizody, trend
# ═══════════════════════════════════════════════════════════════════════════
# * C06 / O55 (majitel: *„otázky … dle doporučení"*): AUC a epizody nad / pod
#   rozmezím ČASEM — lichoběžník přes skutečné rozestupy bodů, epizoda podle
#   skutečné délky v minutách, přes mezeru > 20 min se ⛔ neintegruje ani
#   nespojuje (stejně jako `meal_auc_service`, A5). Dřív `× 5 min` na bod
#   a „6 / 3 body" ⇒ minutové Libre mělo 5× větší AUC a „epizodu" po 6 min.
# * O85 (V2c-4): výchozí hodnota pro AUC a trend ze STEJNÉHO výběru jako
#   úspěch (reálný CGM, `stats_exclusion_clause`, jeden senzor
#   `vyber_zdroj_cgm`). AUC a epizody už z něj počítal V2c-Z (O51/O53).
# * ⛔ Úspěch (`success`) na tom nezávisí ⇒ historie jídla ani dávka se
#   nemění. Mění se jen `auc`, `tar_episode`, `tbr_episode`, `cgm_trend(_rate)`
#   a tím `success_score` (zobrazení) a `tar_rate_pct` (přehled jídla).
# * ⛔🔒 Uložené `cgm_before` se NEMĚNÍ: čte ho brána cesty z druhých dávek
#   pizza efektu a (jen jako záloha) výchozí hodnota „druhého vzestupu"
#   (`_detect_from_protocols`; od O94 B jinak ze senzoru — viz blok „O94 B").
#   Výchozí hodnota pro AUC se proto bere zvlášť (`hodnota_pri_jidle`).

#: C06: mezera mezi sousedními body (min), přes kterou se AUC neintegruje
#: a epizoda se přeruší. = `meal_auc_service.MAX_AUC_GAP_MIN`.
METRIKY_MAX_MEZERA_MIN = 20
#: C06: epizoda nad rozmezím = > 10,0 mmol/l alespoň 30 min (dřív 6 bodů).
TAR_EPIZODA_PRAH = 10.0
TAR_EPIZODA_MIN = 30.0
#: C06: epizoda pod rozmezím = < 3,9 mmol/l alespoň 15 min (dřív 3 body).
TBR_EPIZODA_PRAH = 3.9
TBR_EPIZODA_MIN = 15.0
#: O85: trend před jídlem z bodů v posledních 25 min (jako dosud okno dotazu).
TREND_OKNO_MIN = 25


def auc_nad_baseline(body: list[tuple[datetime, float]], baseline: float) -> float:
    """⭐ C06: plocha nad ``baseline`` (mmol/l·min) lichoběžníkově přes
    skutečné časy. ``body`` = ``(čas, hodnota)`` JEDNOHO senzoru. Úsek
    s rozestupem ≤ 0 (duplicitní čas) nebo > 20 min se nepočítá."""
    body = sorted(body)
    auc = 0.0
    for (ta, va), (tb, vb) in zip(body, body[1:]):
        dt = (tb - ta).total_seconds() / 60
        if dt <= 0 or dt > METRIKY_MAX_MEZERA_MIN:
            continue
        auc += (max(0.0, va - baseline) + max(0.0, vb - baseline)) / 2 * dt
    return round(auc, 1)


def _kadence_min(casy: list[datetime]) -> float:
    """Typický rozestup bodů (medián úseků 0 < dt ≤ 20 min); 0 = nelze."""
    kroky = [
        (b - a).total_seconds() / 60 for a, b in zip(casy, casy[1:])
        if 0 < (b - a).total_seconds() / 60 <= METRIKY_MAX_MEZERA_MIN
    ]
    return float(pystats.median(kroky)) if kroky else 0.0


def ma_epizodu(body: list[tuple[datetime, float]], podminka, min_delka_min: float) -> bool:
    """⭐ C06: je v řadě souvislý úsek bodů splňujících ``podminka``, dlouhý
    alespoň ``min_delka_min``? Délka úseku = čas prvního → posledního bodu
    + jeden typický rozestup (každý bod zastupuje svůj interval — tak to
    dělalo „6 bodů × 5 min = 30 min", jen teď pro libovolnou kadenci).
    Mezera > 20 min úsek přeruší."""
    body = sorted(body)
    krok = _kadence_min([t for t, _ in body])
    zac = posl = None
    for t, v in body:
        if not podminka(v):
            zac = posl = None
            continue
        if posl is None or (t - posl).total_seconds() / 60 > METRIKY_MAX_MEZERA_MIN:
            zac = t
        posl = t
        if (posl - zac).total_seconds() / 60 + krok >= min_delka_min:
            return True
    return False


def hodnota_pri_jidle(body: list[tuple[datetime, float]], meal_ts: datetime) -> float | None:
    """O85: glykémie v okamžiku jídla z vybraného senzoru — nejbližší bod
    v ±7,5 min (tolerance `cgm_before`), při shodě ten před jídlem."""
    r = VYHODNOCENI_POLOMER_BODU_MIN * 60
    kandidati = [
        (abs((t - meal_ts).total_seconds()), t > meal_ts, v) for t, v in body
        if abs((t - meal_ts).total_seconds()) <= r
    ]
    return min(kandidati)[2] if kandidati else None


def trend_pred_jidlem(
    body: list[tuple[datetime, float]], meal_ts: datetime,
) -> tuple[str | None, float | None]:
    """O85: trend z bodů JEDNOHO senzoru v posledních 25 min před jídlem
    (včetně okamžiku jídla): rychlost první → poslední bod (mmol/l/min),
    prahy ±0,03 beze změny. Dřív „první 4 body" libovolných zdrojů ⇒ při
    minutovém CGM jen 3 minuty a směs dvou senzorů."""
    body = sorted(
        (t, v) for t, v in body
        if meal_ts - timedelta(minutes=TREND_OKNO_MIN) <= t <= meal_ts
    )
    if len(body) < 2:
        return None, None
    (t0, v0), (t1, v1) = body[0], body[-1]
    dt = (t1 - t0).total_seconds() / 60
    if dt <= 0:
        return None, None
    rate = (v1 - v0) / dt
    if rate > 0.03:
        smer = "rising"
    elif rate < -0.03:
        smer = "falling"
    else:
        smer = "stable"
    return smer, round(rate, 4)


def _podminky_realneho_cgm(user_id: int, od: datetime, do: datetime) -> list:
    """Q3 c A + O51: JEDINÁ definice „reálného CGM" pro vyhodnocení jídla —
    bez smazaných, kalibračních, ručních bodů a bodů s příznakem kvality
    (`cgm_ingest_guard.stats_exclusion_clause`). V3-D: sdílí ji úspěch,
    AUC, výchozí hodnota pro AUC i trend (O85)."""
    from services import cgm_ingest_guard

    return [
        GlucoseReading.user_id == user_id,
        GlucoseReading.timestamp >= od,
        GlucoseReading.timestamp <= do,
        GlucoseReading.is_deleted == False,  # noqa: E712
        GlucoseReading.is_calibration == False,  # noqa: E712
        GlucoseReading.source.notin_(_NE_CGM_ZDROJE),
        cgm_ingest_guard.stats_exclusion_clause(GlucoseReading.quality_flag),
    ]


async def _body_kolem_jidla(
    db: AsyncSession, user_id: int, meal_ts: datetime,
) -> list[tuple[datetime, float, str]]:
    """O85: reálné body (čas, hodnota, senzor) od −25 min do +7,5 min kolem
    jídla — pro trend a výchozí hodnotu AUC. ⛔ Nevstupují do výběru senzoru
    ani do úspěchu (ty berou jen okno 0–240 min)."""
    r = await db.execute(
        select(GlucoseReading.timestamp, GlucoseReading.value, GlucoseReading.source)
        .where(*_podminky_realneho_cgm(
            user_id,
            meal_ts - timedelta(minutes=TREND_OKNO_MIN),
            meal_ts + timedelta(minutes=VYHODNOCENI_POLOMER_BODU_MIN),
        ))
        .order_by(GlucoseReading.timestamp.asc())
    )
    return [(t, float(v), _klic_zdroje_cgm(s)) for t, v, s in r.fetchall()]


async def _iob_pred_jidlem_z_davek(
    db: AsyncSession, user_id: int, meal_event_id: int, meal_ts: datetime,
) -> float:
    """⭐ K4-2 (NEW13): IOB v čase jídla spočítaný přímo z dávek, když IOB
    timeline chybí (C20: přepočet timeline je omezený oknem ⇒ stará jídla
    ji nemají).

    Stejný model jako serverový IOB kalkulačky (`calculate_iob_at_time`,
    per-dávka → per-pero subtyp). Vylučuje prostřik (DK3), smazané dávky
    a ⭐ dávky přiřazené k TOMUTO jídlu — IOB „před jídlem" = inzulin
    z dřívějška, srovnatelný s IOB v okamžiku návrhu (kdy vlastní dávka
    ještě podaná není). ⭐ O54 (V2c-Z): tahle cesta se použije i tehdy, když
    časová osa existuje, ale obsahuje vlastní předstřik jídla.

    ⭐ B7: parametry uživatele platné v čase jídla (A6 — přestavba protokolů
    tak minulost novými hodnotami nepřepíše), okno = jeho max DIA.
    """
    from services.iob_parametry import efektivni_iob_parametry
    from services.iob_service import max_dia as _iob_max_dia

    iob_par = await efektivni_iob_parametry(db, user_id)
    _max_dia = _iob_max_dia(iob_par)
    doses_r = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.is_prime.is_(False),
            InsulinDose.timestamp >= meal_ts - timedelta(minutes=_max_dia),
            InsulinDose.timestamp <= meal_ts,
            (InsulinDose.meal_event_id.is_(None))
            | (InsulinDose.meal_event_id != meal_event_id),
        )
        .order_by(InsulinDose.timestamp.asc())
    )
    doses = doses_r.scalars().all()
    pen_r = await db.execute(
        select(InsulinPenSubtype.insulin_name, InsulinPenSubtype.insulin_subtype)
        .where(InsulinPenSubtype.user_id == user_id)
    )
    pen_subtypes = {row.insulin_name: row.insulin_subtype for row in pen_r}
    iob, _ = calculate_iob_at_time(doses, meal_ts, pen_subtypes=pen_subtypes,
                                   iob_params=iob_par)
    return float(iob)


def _iob_skupina(iob_before: float | None) -> str | None:
    """M312: IOB skupina (hranice beze změny)."""
    if iob_before is None:
        return None
    return "low" if iob_before < 0.5 else "medium" if iob_before < 2.0 else "high"

# Time-of-day blocks (consistent with PERSONA-INSULIN-ASSISTANT.md)
_TOD_BLOCKS = {
    range(6, 12): "morning",
    range(12, 18): "afternoon",
    range(18, 22): "evening",
}


def _time_of_day(hour: int) -> str:
    for rng, label in _TOD_BLOCKS.items():
        if hour in rng:
            return label
    return "night"  # 22-06


def _day_type(dt: datetime) -> str:
    return "weekend" if dt.weekday() >= 5 else "workday"


# ─── 2026-09-02: NORMALIZACE DRUHÉ (pizza) DÁVKY NA PORCI ────────────────────
#
# ⭐⭐ ZDE SE ZMĚNIL VÝPOČET DRUHÉ DÁVKY. Na VÝSLOVNÝ pokyn majitele
#    (2. 9. 2026). ⛔ Trvalé pravidlo „NESAHAT NA MATEMATIKU VÝPOČTU BOLUSU"
#    PLATÍ DÁL pro všechno ostatní — první dávku, IOB, prahy i alarmy.
#    Zrušeno bylo výhradně pro tenhle jeden výpočet a výhradně majitelem.
#    ⛔ Nepovažuj to za precedens a nerozšiřuj to na nic dalšího.
#
# CO BYLO ŠPATNĚ (doloženo):
#   `avg_second_dose` byl prostý aritmetický průměr naměřených druhých bolusů
#   v U — ⛔ bez normalizace na porci a ⛔ bez násobení zadanou porcí. PRVNÍ
#   dávka přitom obojí dělá. ⇒ dvojnásobná porce = dvojnásobná první dávka,
#   ale STEJNÁ druhá. Nekonzistentní; majitel to nahlásil z reálného provozu
#   („po úpravě porce zůstává dávka stejná, to ale není reálně pravda").
#
# JAK SE TO POČÍTÁ TEĎ — ⭐ KOPIE POSTUPU PRVNÍ DÁVKY, ne nový vzorec:
#   1. `bolus_calculator_service._normalize_first_doses`:
#        za_katalogovou_porci_i = dávka_i × default_portion_value / porce_i
#   2. `bolus_calculator_service` řádek s `meal_dose`:
#        výsledek = průměr(za_katalogovou_porci) × portion_multiplier
#      kde `portion_multiplier = portions / default_portion_value`
#        (`_resolve_portion_multiplier`).
#   ⚠️ Obě strany MUSÍ vycházet ze STEJNÉ reference (`catalog_portion_value`),
#      jinak se škáluje dvakrát — viz varování v docstringu
#      `_normalize_first_doses`. Proto se sem reference PŘEDÁVÁ od volajícího
#      a ⛔ NEDOHLEDÁVÁ se tu vlastním dotazem.
#
# TŘI VĚDOMÉ ODCHYLKY OD PRVNÍ DÁVKY — všechny směrem k OPATRNOSTI:
#   a) První dávka bere protokol BEZ zaznamenané porce jako 1× katalogovou
#      porci (dokumentovaný zpětně kompatibilní předpoklad). Druhá dávka to
#      ⛔ NEDĚLÁ: chybí-li porce byť u jediného protokolu, NENORMALIZUJE se
#      vůbec a řekne se to (`second_dose_basis`). „Nemám z čeho" ≠ „1.0".
#   b) Extrapolace mimo naměřený rozsah porcí → ⛔ číslo se NEUKÁŽE.
#   c) Fail-safe: cokoli se nepovede → vrací se PŘESNĚ dosavadní hodnota
#      (aritmetický průměr), nikdy výjimka.
#   Důvod pro (b) i (c): první dávku hlídá G12 proti historii + sada stropů;
#   druhá dávka ⛔ žádnou takovou vrstvu nemá a končí v NOTIFIKACI, kde ji
#   uživatel může použít bez zbytku kontextu (bez IOB, bez korekce na CGM).

#: Kolikrát smí zadaná porce přesáhnout NAMĚŘENÝ rozsah porcí, než se číslo
#: druhé dávky přestane ukazovat. Naměřený rozsah = [min, max] poměrů
#: `porce_protokolu / katalogová_porce` z protokolů, ze kterých průměr vznikl;
#: povolený pás je tedy [min/2, max×2].
#:
#: PROČ PRÁVĚ 2.0 — ⚠️ 1.5 bylo zkoušené a ZAMÍTNUTÉ:
#:   * Většina jídel má VŠECHNY protokoly na 1× katalogové porci, takže
#:     naměřený rozsah je degenerovaný ([1.0, 1.0]). S faktorem 1.5 by pás byl
#:     [0,67; 1,5] a při 2 porcích by se ⛔ NEUKÁZALO NIC — tedy přesně ten
#:     scénář, kvůli kterému se tahle změna dělá („dvojnásobná porce → druhá
#:     dávka zůstává stejná"). Oprava, která v hlavním případě mlčí, není
#:     oprava; byla by to jen jinak vypadající tatáž stížnost.
#:   * 2.0 dává pravidlo, které jde říct jednou větou: ⭐ „nikdy víc než
#:     dvojnásobek NEJVĚTŠÍ porce, u které to bylo naměřeno". Trojnásobek
#:     u historie měřené na jedné porci už appka odmítne.
#:   * Je to pořád ŘÁDOVĚ PŘÍSNĚJŠÍ než první dávka: ta násobí až
#:     `PORTION_MULTIPLIER_MAX` = 20× katalogovou porci a spoléhá na G12
#:     (`MEAL_DOSE_HISTORY_FACTOR` = 3× největší historická dávka + 2 U).
#:     Druhá dávka žádné G12 nemá, tak si drží 2×.
#:   * Dolů (menší porce, než se měřilo) je směr bezpečný (méně inzulinu);
#:     symetrických /2 se drží jen proto, aby se neukazovalo číslo pro
#:     „desetinu porce", které už nic neznamená.
#: ⛔ Radši žádné číslo než vymyšlené — proto se při překročení NIC neořezává,
#: číslo se prostě NEUKÁŽE a řekne se proč (`hidden_out_of_measured_range`).
SECOND_DOSE_RANGE_FACTOR = 2.0

#: Poslední fail-closed pojistka na ABSOLUTNÍ výši škálované druhé dávky.
#: ⛔ NENÍ to terapeutický limit a ⛔ nic neořezává — nad tímhle číslem se
#: prostě NIC neukáže.
#: ⭐ B2 (medicínský audit 2026-10, majitel K13: „Limit 30 U pro jakoukoli
#: dávku — doporučila lékařka"; implementace 2. 10. 2026): 30 U, stejně jako
#: `bolus_calculator_service.ABSOLUTE_MAX_BOLUS_U`. Dřív 10 U (polovina tehdejších
#: 20 U) — typických ~10 U pizza dávky bylo přesně na hraně a 10,1 U se
#: neukázalo. ⭐ B8.4 (2. 10. 2026): strop platí i ve větvích `unscaled_*`
#: (M-045, `_unscaled_se_stropy`); upozornění nad 40 % TDD = `pizza_tdd40`.
SECOND_DOSE_ABSOLUTE_MAX_U = 30.0

#: Pod tímhle se nezobrazí nic: `round(0.04, 1)` je `0.0` a „doporučeno
#: 0,0 U" je horší než ticho.
SECOND_DOSE_MIN_SHOWN_U = 0.1

#: Prázdný tvar výsledku normalizace. Klíče jsou ve VŠECH větvích stejné, ať
#: se UI nemusí ptát, která pole existují (stejný princip jako `reason`).
_SECOND_DOSE_EMPTY: dict = {
    "avg_second_dose": None,
    "avg_second_dose_per_portion": None,
    "second_dose_basis": None,
    "second_dose_portion_multiplier": None,
    "second_dose_measured_portion_range": None,
    "second_dose_sample_count": 0,
    # ⭐ B8.4 (M-045, K3): osobní maximum = největší SKUTEČNĚ PODANÁ druhá
    # dávka u jídla (surové jednotky, ⛔ bez přepočtu na porci — R4, OPR-2,
    # NOC-B8-01, 3. 10. 2026; nahrazuje definici NOC-OTAZKY B25). Vydané
    # (přepočtené) číslo nad ním ⇒ `second_dose_above_usual_max` (číslo se
    # UKÁŽE s upozorněním, ⛔ nemění se).
    "second_dose_usual_max": None,
    "second_dose_above_usual_max": False,
}


def _unscaled_se_stropy(out: dict, basis: str, second_doses) -> dict:
    """⭐ B8.4 bod 3 (M-045): větve ``unscaled_*`` dřív obcházely tvrdý strop
    i osobní maximum. Nově: nad ``SECOND_DOSE_ABSOLUTE_MAX_U`` ⇒ číslo se
    ⛔ neukáže (``hidden_above_absolute_max``, stejně jako u přepočtu);
    osobní maximum = max surových dávek (NOC-OTAZKY B25)."""
    out["second_dose_basis"] = basis
    try:
        out["second_dose_usual_max"] = round(max(float(d) for d in second_doses), 1)
    except (TypeError, ValueError):
        out["second_dose_usual_max"] = None
    avg = out.get("avg_second_dose")
    if avg is not None and avg > SECOND_DOSE_ABSOLUTE_MAX_U:
        out["avg_second_dose"] = None
        out["second_dose_basis"] = "hidden_above_absolute_max"
        return out
    usual = out["second_dose_usual_max"]
    out["second_dose_above_usual_max"] = bool(
        avg is not None and usual is not None and avg > usual)
    return out


def _normalize_second_dose(
    *,
    second_doses,
    second_dose_portions,
    catalog_portion_value: float | None,
    portion_multiplier: float | None,
) -> dict:
    """Druhá (pizza) dávka přepočtená na ZADANOU porci. Viz blok výše.

    ``second_doses`` a ``second_dose_portions`` jsou zarovnané 1:1;
    ``None`` v porcích = protokol ji nenese (starší zápis).

    ``second_dose_basis`` říká, na čem výsledek stojí:
      * ``scaled_to_portion``               — normalizováno i vynásobeno porcí
      * ``unscaled_no_portion_context``     — volající porci neřeší (katalog,
        detail jídla) → vrací se DOSAVADNÍ průměr, beze změny
      * ``unscaled_no_catalog_portion``     — chybí katalogová porce
      * ``unscaled_missing_protocol_portions`` — protokoly porci nenesou
      * ``unscaled_error``                  — výpočet selhal (fail-safe)
      * ``hidden_out_of_measured_range``    — porce mimo naměřený rozsah
      * ``hidden_above_absolute_max`` / ``hidden_below_minimum``
      * ``scaled_above_usual_max``          — ⭐ B8.4: přepočteno, ale nad
        osobním maximem ⇒ číslo se UKÁŽE s upozorněním
    U všech ``hidden_*`` je ``avg_second_dose`` ⛔ ``None`` (číslo se neukáže).
    ⭐ B8.4: strop 30 U platí nově i ve větvích ``unscaled_*`` (M-045).
    """
    from services.bolus_calculator_service import _is_finite_positive

    out = dict(_SECOND_DOSE_EMPTY)

    if not second_doses:
        return out
    out["second_dose_sample_count"] = len(second_doses)

    # ⭐ FAIL-SAFE ZÁKLAD: přesně to, co funkce vracela do 2. 9. 2026. Každá
    # větev, která nedojde k přepočtu, ho vrátí NEDOTČENÝ.
    try:
        out["avg_second_dose"] = round(pystats.mean(second_doses), 1)
    except (TypeError, ValueError, pystats.StatisticsError):
        out["second_dose_basis"] = "unscaled_error"
        return out

    # Volající neřeší konkrétní porci (GET detailu jídla, deklarace) — nebo ji
    # kalkulačka neuměla bezpečně určit (fail-closed brána `portion_basis`).
    # ⭐ B8.4 bod 3: všechny větve `unscaled_*` nově se stropem 30 U
    # a osobním maximem (`_unscaled_se_stropy`).
    if not _is_finite_positive(portion_multiplier):
        return _unscaled_se_stropy(out, "unscaled_no_portion_context", second_doses)

    # ⛔ Reference se sem PŘEDÁVÁ. Kdyby se dohledala vlastním dotazem, mohla
    # by se lišit od té, ze které volající spočítal `portion_multiplier`, a
    # dávka by se škálovala dvakrát.
    if not _is_finite_positive(catalog_portion_value):
        return _unscaled_se_stropy(out, "unscaled_no_catalog_portion", second_doses)
    reference = float(catalog_portion_value)

    # ⛔ „Nemám z čeho" se NEDOSAZUJE jako 1.0 (na rozdíl od první dávky).
    if len(second_dose_portions) != len(second_doses) or any(
        not _is_finite_positive(p) for p in second_dose_portions
    ):
        return _unscaled_se_stropy(
            out, "unscaled_missing_protocol_portions", second_doses)

    try:
        ratios = [float(p) / reference for p in second_dose_portions]
        _za_porci = [
            float(d) * reference / float(p)
            for d, p in zip(second_doses, second_dose_portions)
        ]
        per_portion = round(pystats.mean(_za_porci), 2)
        # ⭐ R4 (OPR-2, NOC-B8-01, 3. 10. 2026): osobní maximum = největší
        # skutečně podaná druhá dávka (surové U). Dřív max přepočtené na porci
        # × násobek ⇒ průměr ho nikdy nepřelezl a upozornění nemohlo nastat.
        usual_max = round(max(float(d) for d in second_doses), 1)
    except (TypeError, ValueError, ZeroDivisionError, pystats.StatisticsError):
        return _unscaled_se_stropy(out, "unscaled_error", second_doses)

    out["avg_second_dose_per_portion"] = per_portion
    out["second_dose_measured_portion_range"] = [
        round(min(ratios), 3), round(max(ratios), 3),
    ]

    multiplier = float(portion_multiplier)
    out["second_dose_portion_multiplier"] = round(multiplier, 4)

    # ⛔ EXTRAPOLACE: mimo naměřený rozsah × faktor se NENÁSOBÍ naslepo.
    low = min(ratios) / SECOND_DOSE_RANGE_FACTOR
    high = max(ratios) * SECOND_DOSE_RANGE_FACTOR
    if multiplier < low or multiplier > high:
        out["avg_second_dose"] = None
        out["second_dose_basis"] = "hidden_out_of_measured_range"
        return out

    scaled = round(per_portion * multiplier, 1)
    out["second_dose_usual_max"] = usual_max
    if scaled > SECOND_DOSE_ABSOLUTE_MAX_U:
        out["avg_second_dose"] = None
        out["second_dose_basis"] = "hidden_above_absolute_max"
        return out
    if scaled < SECOND_DOSE_MIN_SHOWN_U:
        out["avg_second_dose"] = None
        out["second_dose_basis"] = "hidden_below_minimum"
        return out

    out["avg_second_dose"] = scaled
    # ⭐ B8.4 bod 2 (K3): nad osobním maximem ⇒ číslo se UKÁŽE, ale s novým
    # basis `scaled_above_usual_max` (mobil: „⚠️ Vyšší než tvoje dosavadní
    # druhá dávka u tohoto jídla (max. M U). Zvaž sám."). ⭐ R4: nastane
    # typicky u větší porce (dávky 8 / 10 / 9 U, teď 2 porce ⇒ 18 U > 10 U).
    if scaled > usual_max:
        out["second_dose_basis"] = "scaled_above_usual_max"
        out["second_dose_above_usual_max"] = True
        return out
    out["second_dose_basis"] = "scaled_to_portion"
    return out


def pizza_tdd40(avg_second_dose, tdd) -> dict:
    """⭐ B8.4 bod 5 (B2 „dvojí kontrola", NOC-OTAZKY B7): upozornění, když
    vydaná druhá dávka je víc než 40 % průměrné denní dávky.

    ⛔ Číslo se NEMĚNÍ — jen informace pro kartu a notifikaci („⚠️ {D} U je víc
    než 40 % tvé průměrné denní dávky ({S} U)."). Práh je tentýž jako
    u první dávky (`bolus_calculator_service.TDD_WARNING_FRACTION`).
    Denní dávka neznámá ⇒ ``second_dose_tdd_avg = None`` a kontrola neběží."""
    from services.bolus_calculator_service import TDD_WARNING_FRACTION, _is_finite_positive

    out = {
        "second_dose_tdd_avg": None,
        "second_dose_tdd40_limit_u": None,
        "second_dose_above_tdd40": False,
    }
    if not _is_finite_positive(tdd):
        return out
    out["second_dose_tdd_avg"] = round(float(tdd), 1)
    limit = round(float(tdd) * TDD_WARNING_FRACTION, 1)
    out["second_dose_tdd40_limit_u"] = limit
    out["second_dose_above_tdd40"] = bool(
        _is_finite_positive(avg_second_dose) and float(avg_second_dose) > limit)
    return out


async def build_protocol(db: AsyncSession, user_id: int, meal_event_id: int) -> int | None:
    """Zpětně sestaví MealProtocol z existujících dat.

    Returns meal_protocol.id or None if meal_event not found (nebo je smazané).

    V2b-OPRAVY (revize V2b):
      * bod 1 — celé sestavení běží pod transakčním advisory lockem na
        ``meal_event_id`` (``utils.db_locks.meal_protocol_build_lock``) ⇒ dvě
        souběžné přestavby téhož jídla už nezaloží dva protokoly (druhá počká
        a protokol první jen aktualizuje). Kdyby už duplicita existovala
        (starší data), aktualizuje se NEJNOVĚJŠÍ (nejvyšší ``id``) — stejný
        protokol, který bere dedup v ``suggest_dose``; skript
        ``prestavba_historie_jidel`` staré duplicity sloučí.
      * bod 8 — smazané jídlo (``deleted_at``) protokol NEzaloží; existující
        protokol smazaného jídla se zneplatní (``zneplatnit_protokol_
        smazaneho_jidla``), ⛔ nemaže se.
    """
    # V2b-OPRAVY bod 1: zámek PŘED čtením jídla i protokolu (drží se do commitu).
    from utils.db_locks import meal_protocol_build_lock

    await meal_protocol_build_lock(db, meal_event_id)

    # 1. Load meal_event
    me_r = await db.execute(
        select(MealEvent)
        .where(MealEvent.id == meal_event_id, MealEvent.user_id == user_id)
        .execution_options(populate_existing=True)
    )
    me = me_r.scalar()
    if me is None:
        logger.warning("build_protocol.meal_event_not_found", meal_event_id=meal_event_id)
        return None
    if me.deleted_at is not None:
        # V2b-OPRAVY bod 8: smazané jídlo ⇒ ⛔ nezakládat; existující zneplatnit.
        stare_r = await db.execute(
            select(MealProtocol).where(
                MealProtocol.user_id == user_id,
                MealProtocol.meal_event_id == meal_event_id,
            )
        )
        stare = list(stare_r.scalars().all())
        for p in stare:
            zneplatnit_protokol_smazaneho_jidla(p)
        if stare:
            await db.commit()
        logger.info(
            "build_protocol.meal_event_deleted",
            meal_event_id=meal_event_id, zneplatneno=len(stare),
        )
        return None

    meal_ts = me.timestamp
    meal_id = me.meal_id

    # 2. Context (T-60min → T+0)
    # CGM before meal (±7.5 min)
    cgm_r = await db.execute(
        select(GlucoseReading.value)
        .where(
            GlucoseReading.user_id == user_id,
            # ⭐ K-U3-2 (majitel 3. 11. 2026: *„2 -> A“*): smazané (ruční)
            # měření ⛔ nesmí být „glykémií před jídlem“ protokolu. Jinak
            # zdroj beze změny (nejbližší bod libovolného zdroje).
            GlucoseReading.is_deleted.is_(False),
            GlucoseReading.timestamp >= meal_ts - timedelta(minutes=7, seconds=30),
            GlucoseReading.timestamp <= meal_ts + timedelta(minutes=7, seconds=30),
        )
        .order_by(func.abs(func.extract("epoch", GlucoseReading.timestamp - meal_ts)))
        .limit(1)
    )
    cgm_before = cgm_r.scalar()
    cgm_before_val = round(float(cgm_before), 1) if cgm_before is not None else None

    # ⛔🔒 V3-D: `cgm_before` (nejbližší bod libovolného zdroje) zůstává beze
    # změny — čte ho brána cesty z druhých dávek pizza efektu (O94 B: ta se
    # nemění) a záloha výchozí hodnoty „druhého vzestupu".

    # CGM trend před jídlem — ⭐ O85 (V3-D): jen reálný CGM (stejný filtr jako
    # úspěch) z JEDNOHO senzoru, čas místo „první 4 body". Při sestavení ještě
    # není známo, který senzor vybere vyhodnocení ⇒ prioritní, má-li body,
    # jinak ten s nejvíc body; `vyhodnot_protokol` trend přepočítá z vybraného.
    cgm_trend_str = None
    cgm_trend_rate = None
    if cgm_before_val is not None:
        _kolem = await _body_kolem_jidla(db, user_id, meal_ts)
        _pocty: dict[str, int] = {}
        for _t, _v, _z in _kolem:
            if _t <= meal_ts:
                _pocty[_z] = _pocty.get(_z, 0) + 1
        if _pocty:
            _prio = await _prioritni_zdroj_cgm(db, user_id)
            _z_trend = _prio if _prio in _pocty else max(_pocty, key=lambda z: (_pocty[z], z))
            cgm_trend_str, cgm_trend_rate = trend_pred_jidlem(
                [(t, v) for t, v, z in _kolem if z == _z_trend], meal_ts,
            )

    # IOB before meal
    iob_r = await db.execute(
        select(IOBTimeline.iob_value, IOBTimeline.timestamp)
        .where(
            IOBTimeline.user_id == user_id,
            IOBTimeline.timestamp >= meal_ts - timedelta(minutes=15),
            IOBTimeline.timestamp <= meal_ts + timedelta(minutes=5),
        )
        .order_by(func.abs(func.extract("epoch", IOBTimeline.timestamp - meal_ts)))
        .limit(1)
    )
    iob_row = iob_r.first()
    iob_before = round(float(iob_row.iob_value), 2) if iob_row is not None else None
    # ⭐ O54 (V2c-Z, majitel *„dle doporučení"*): vlastní dávka jídla ⛔ do „IOB
    # před jídlem" nepatří ani u časové osy (osa ji obsahuje, byla-li píchnutá
    # před bodem osy — předstřik). Pak se IOB spočítá z dávek bez ní — stejná
    # cesta jako NEW13 ⇒ obě cesty dají totéž. (Odečet od osy by u osy, která
    # vlastní dávku ještě neobsahuje — přepočet běží na pozadí, V2b-A2 Předat
    # 3 — vyšel falešně nízko.)
    if iob_row is not None:
        vlastni_r = await db.execute(
            select(func.count(InsulinDose.id)).where(
                InsulinDose.user_id == user_id,
                InsulinDose.meal_event_id == meal_event_id,
                InsulinDose.is_deleted == False,  # noqa: E712
                InsulinDose.is_prime.is_(False),
                InsulinDose.timestamp <= iob_row.timestamp,
            )
        )
        if (vlastni_r.scalar() or 0) > 0:
            iob_before = None
    # ⭐ K4-2 (NEW13, V2b-A1): timeline v čase jídla chybí (typicky jídla
    # starší než okno přepočtu IOB, C20) ⇒ spočítat přímo z dávek. Dřív
    # zůstalo NULL a záznam se u jídel se sacharidy nepoužil nikdy (44 %).
    if iob_before is None:
        iob_before = round(
            await _iob_pred_jidlem_z_davek(db, user_id, meal_event_id, meal_ts), 2)
    # M312: IOB cluster bucket
    iob_cluster_bucket = _iob_skupina(iob_before)

    # Garmin context (stress, HR, BB, steps) — optional
    stress_level = None
    heart_rate_val = None
    body_battery_val = None
    steps_today_val = None
    try:
        from models.garmin_realtime_reading import GarminRealtimeReading as GRR
        garmin_r = await db.execute(
            select(GRR.stress, GRR.heart_rate, GRR.body_battery, GRR.steps)
            .where(
                GRR.user_id == user_id,
                GRR.timestamp >= meal_ts - timedelta(minutes=15),
                GRR.timestamp <= meal_ts + timedelta(minutes=15),
            )
            .order_by(func.abs(func.extract("epoch", GRR.timestamp - meal_ts)))
            .limit(1)
        )
        garmin_row = garmin_r.fetchone()
        if garmin_row:
            stress_level = garmin_row.stress
            heart_rate_val = garmin_row.heart_rate
            body_battery_val = garmin_row.body_battery
            steps_today_val = garmin_row.steps
    except Exception:
        pass  # Garmin data is optional

    # Hours since last meal
    prev_meal_r = await db.execute(
        select(MealEvent.timestamp)
        .where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.timestamp < meal_ts,
            MealEvent.id != meal_event_id,
        )
        .order_by(MealEvent.timestamp.desc())
        .limit(1)
    )
    prev_meal_ts = prev_meal_r.scalar()
    hours_since = round((meal_ts - prev_meal_ts).total_seconds() / 3600, 1) if prev_meal_ts else None

    # 3. Actions (T-90min → T+240min)
    actions = []
    window_start = meal_ts - timedelta(minutes=90)
    window_end = meal_ts + timedelta(minutes=240)

    # ⭐ B3: první VLASTNÍ dávka jídla (= `davky_k_jidlu(p)[0]`) pro rozpad.
    _prvni_vlastni = None

    # Boluses in window
    dose_r = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.insulin_type == "rapid",
            # ⭐ C18 / DK3 (V2a-A1, 2026-09-25): prostřik nevstupuje do historie
            # jídla (ani jako „první", ani jako „druhý" bolus pizza efektu).
            InsulinDose.is_prime.is_(False),
            InsulinDose.timestamp >= window_start,
            InsulinDose.timestamp <= window_end,
        )
        .order_by(InsulinDose.timestamp.asc())
    )
    for d in dose_r.scalars():
        offset = round((d.timestamp - meal_ts).total_seconds() / 60)
        # Sprint 10 C1: tag each bolus with how it relates to THIS meal_event.
        # suggest_dose() prefers "this_meal" tagged boluses for MIDI so
        # unrelated corrections / other meals' follow-ups don't skew the
        # per-portion average. Old protocols without the tag keep working
        # through the fallback path in suggest_dose (C2).
        if d.meal_event_id == meal_event_id:
            linked_to = "this_meal"
            if _prvni_vlastni is None:
                _prvni_vlastni = d
        elif d.meal_event_id is not None:
            linked_to = "other_meal"
        else:
            linked_to = "unlinked"
        akce_davky = {
            "time_offset_min": offset,
            "type": "bolus",
            "amount": round(d.amount, 1),
            "insulin_subtype": d.insulin_subtype,
            "linked_to": linked_to,
        }
        # ⭐ B8.2 / NOC-OTAZKY B23: odpověď „Byla to pizza dávka?" do akce —
        # `druhe_davky_pizzy` vyřadí `ne`. Klíč jen u označené dávky
        # (neoznačené protokoly se tím nemění).
        _label = getattr(d, "pizza_label", None)
        if _label in PIZZA_LABELS:
            akce_davky["pizza_label"] = _label
        actions.append(akce_davky)

    # This meal event
    actions.append({
        "time_offset_min": 0,
        "type": "meal",
        "portions": me.portion_value,
        "meal_name": me.meal_name_snapshot,
    })

    # Rescue events in window
    rescue_r = await db.execute(
        select(RescueEvent)
        .where(
            RescueEvent.user_id == user_id,
            # M3-003 Vlna C: rescue má soft delete → smazané neber v potaz.
            RescueEvent.is_deleted == False,  # noqa: E712
            RescueEvent.timestamp >= window_start,
            RescueEvent.timestamp <= window_end,
        )
        .order_by(RescueEvent.timestamp.asc())
    )
    for r in rescue_r.scalars():
        offset = round((r.timestamp - meal_ts).total_seconds() / 60)
        actions.append({
            "time_offset_min": offset,
            "type": "rescue_carbs",
            "amount": float(r.amount) if r.amount else None,
            "unit_type": r.unit_type,
        })

    # Sort actions chronologically
    actions.sort(key=lambda a: a["time_offset_min"])

    # 4. Shared bolus detection: another meal_event from same user within ±15 min
    shared_r = await db.execute(
        select(func.count(MealEvent.id))
        .where(
            MealEvent.user_id == user_id,
            MealEvent.deleted_at.is_(None),
            MealEvent.id != meal_event_id,
            MealEvent.timestamp >= meal_ts - timedelta(minutes=15),
            MealEvent.timestamp <= meal_ts + timedelta(minutes=15),
        )
    )
    shared_count = shared_r.scalar() or 0
    shared_bolus = shared_count > 0

    # 5. Upsert into meal_protocols
    # ⭐ TZ-N3 (run5, 31. 10. 2026; majitel *„oprav VSECHNO“*): denní doba
    # a pracovní den / víkend z MÍSTNÍHO času pacienta (`user_profiles.timezone`,
    # bez zóny ⇒ `settings.tz` = Europe/Prague). Dřív hodina UTC („Simplified")
    # ⇒ oběd ve 12:30 v Praze (10:30 UTC) stál v historii jako „ráno".
    # Jen popisek historie jídla (`get_meal_history`) — ⛔ do dávky nevstupuje.
    from utils.time_utils import resolve_user_timezone

    _meal_aware = meal_ts if meal_ts.tzinfo is not None else meal_ts.replace(
        tzinfo=timezone.utc)  # naivní = UTC (sloupce jsou timestamptz, pojistka)
    meal_local = _meal_aware.astimezone(await resolve_user_timezone(db, user_id))
    tod = _time_of_day(meal_local.hour)
    dt = _day_type(meal_local)

    # V2b-OPRAVY bod 1: při staré duplicitě aktualizovat NEJNOVĚJŠÍ (max id).
    existing_r = await db.execute(
        select(MealProtocol)
        .where(MealProtocol.meal_event_id == meal_event_id)
        .order_by(MealProtocol.id.desc())
        .limit(1)
    )
    existing = existing_r.scalar()

    if existing:
        existing.meal_id = meal_id
        existing.cgm_before = cgm_before_val
        existing.cgm_trend = cgm_trend_str
        existing.cgm_trend_rate = cgm_trend_rate
        existing.iob_before = iob_before
        existing.iob_cluster_bucket = iob_cluster_bucket
        existing.time_of_day = tod
        existing.stress_level = stress_level
        existing.heart_rate = heart_rate_val
        existing.body_battery = body_battery_val
        existing.steps_today = steps_today_val
        existing.hours_since_last_meal = hours_since
        existing.day_type = dt
        existing.actions = actions
        existing.shared_bolus = shared_bolus
        existing.updated_at = datetime.now(timezone.utc)
        await db.flush()
        protocol_id = existing.id
    else:
        protocol = MealProtocol(
            user_id=user_id,
            meal_id=meal_id,
            meal_event_id=meal_event_id,
            cgm_before=cgm_before_val,
            cgm_trend=cgm_trend_str,
            cgm_trend_rate=cgm_trend_rate,
            iob_before=iob_before,
            iob_cluster_bucket=iob_cluster_bucket,
            time_of_day=tod,
            stress_level=stress_level,
            heart_rate=heart_rate_val,
            body_battery=body_battery_val,
            steps_today=steps_today_val,
            hours_since_last_meal=hours_since,
            day_type=dt,
            actions=actions,
            shared_bolus=shared_bolus,
            created_at=meal_ts,  # M261 fix: use meal timestamp, not NOW()
        )
        db.add(protocol)
        await db.flush()
        protocol_id = protocol.id

    # ⭐ B3 (medicínský audit 2026-10, M-003/M-004): rozpad první vlastní
    # dávky — jen se ULOŽÍ (nanečisto), ⛔ návrh dávky ho nečte (B4 🟡).
    # ⛔ FAIL-SAFE: chyba rozpadu nesmí shodit sestavení protokolu ⇒ pole
    # se nezmění (dotazy běží v savepointu).
    _cil = existing if existing else protocol
    try:
        async with db.begin_nested():
            _rozpad = await rozpad_pro_protokol(
                db, user_id, prvni_davka=_prvni_vlastni,
                cgm_before=cgm_before_val, iob_before=iob_before,
                cgm_trend=cgm_trend_str, cgm_trend_rate=cgm_trend_rate,
            )
        nastav_rozpad(_cil, _rozpad)
    except Exception:  # noqa: BLE001 — viz fail-safe
        logger.warning("build_protocol.rozpad_failed",
                       meal_event_id=meal_event_id, exc_info=True)

    await db.commit()
    logger.info("meal_protocol.built", protocol_id=protocol_id, meal_event_id=meal_event_id)
    return protocol_id


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ B3 — rozpad první dávky jídla (NANEČISTO; implementace 2. 10. 2026)
# ═══════════════════════════════════════════════════════════════════════════
#: Sloupce `meal_protocols`, které plní rozpad (`historie_rozpad.rozpad_davky`).
ROZPAD_SLOUPCE = (
    "meal_part_u", "correction_part_u", "iob_part_u", "trend_part_u",
    "split_source", "split_isf", "split_target",
)


def nastav_rozpad(protokol, rozpad: dict | None) -> None:
    """Zapíše rozpad do protokolu; ``None`` (jídlo bez vlastní dávky) ⇒
    všechna pole NULL (starý rozpad by po odpojení dávky lhal)."""
    for k in ROZPAD_SLOUPCE:
        setattr(protokol, k, (rozpad or {}).get(k))


async def nacti_prvni_vlastni_davku(
    db: AsyncSession, user_id: int, meal_event_id: int, meal_ts: datetime,
):
    """První vlastní (``this_meal``) bolus jídla ve stejném okně a se stejnými
    filtry jako akce `build_protocol` (−90 / +240 min, rychlý, bez prostřiku
    a smazaných) ⇒ odpovídá ``davky_k_jidlu(p)[0]``. Pro skript přestavby."""
    r = await db.execute(
        select(InsulinDose)
        .where(
            InsulinDose.user_id == user_id,
            InsulinDose.meal_event_id == meal_event_id,
            InsulinDose.is_deleted == False,  # noqa: E712
            InsulinDose.insulin_type == "rapid",
            InsulinDose.is_prime.is_(False),
            InsulinDose.timestamp >= meal_ts - timedelta(minutes=90),
            InsulinDose.timestamp <= meal_ts + timedelta(minutes=240),
        )
        .order_by(InsulinDose.timestamp.asc(), InsulinDose.id.asc())
        .limit(1)
    )
    return r.scalars().first()


async def rozpad_pro_protokol(
    db: AsyncSession,
    user_id: int,
    *,
    prvni_davka,
    cgm_before: float | None,
    iob_before: float | None,
    cgm_trend: str | None,
    cgm_trend_rate: float | None,
) -> dict | None:
    """⭐ B3: rozpad první vlastní dávky jídla (runbook B3 „Výpočet rozpadu").

    A) dávka má ``bolus_suggestion_id`` a návrh existuje (a nebyl 0 U —
       OPR-1 bod 12) ⇒ ze snímku návrhu (``split_source='navrh'``);
    B) jinak dopočet: ISF a korekční cíl k ČASU DÁVKY (`_vyber_korekce`
       s ``now`` = čas dávky — vypočtený ISF k tomu okamžiku; ruční ISF
       a cíl z dnešního profilu, historii profilu appka nemá).
    ``None`` = jídlo nemá vlastní dávku. ⛔ Do návrhu dávky nevstupuje."""
    from services.historie_rozpad import rozpad_davky

    if prvni_davka is None:
        return None
    davka = round(float(prvni_davka.amount), 1)
    sid = getattr(prvni_davka, "bolus_suggestion_id", None)
    if sid is not None:
        from models.bolus_suggestion import BolusSuggestion

        s_r = await db.execute(
            select(BolusSuggestion).where(
                BolusSuggestion.id == sid, BolusSuggestion.user_id == user_id,
            )
        )
        snimek = s_r.scalars().first()
        # ⭐ OPR-1 bod 12 (NOC-B30-04): dávka po NULOVÉM návrhu (výzva
        # k jídlu, korekce 0 U) = „bez návrhu" ⇒ dopočet B) níž.
        from services.historie_rozpad import snimek_bez_davky
        if snimek is not None and not snimek_bez_davky(snimek):
            return rozpad_davky(davka=davka, snimek=snimek)
    isf = cil = None
    if cgm_before is not None:
        from services.bolus_calculator_service import _vyber_korekce

        cil, isf, _w, _src, _ev = await _vyber_korekce(
            db, user_id, now=prvni_davka.timestamp, current_cgm=cgm_before,
        )
    return rozpad_davky(
        davka=davka, cgm_before=cgm_before, iob_before=iob_before,
        cgm_trend=cgm_trend, cgm_trend_rate=cgm_trend_rate, isf=isf, cil=cil,
    )


#: Stav vyhodnocení jednoho protokolu (návratová hodnota `vyhodnot_protokol`).
USPECH = "uspech"
NEUSPECH = "neuspech"
NELZE_POSOUDIT = "nelze_posoudit"      # Q3 c A: málo dat ⇒ success NULL
CEKA_NA_DATA = "ceka_na_data"          # < 24 h: data mohou ještě dorazit
JIDLO_NENALEZENO = "jidlo_nenalezeno"

#: Do kolika hodin od jídla se na chybějící CGM data ještě čeká (M313b).
_CEKANI_NA_DATA_H = 24


def _vynuluj_vysledek(p: MealProtocol) -> None:
    """„Nelze posoudit": ⛔ žádné metriky, ať je nic (ani ruční endpoint
    `reevaluate-protocols` se `reset_all`) nepřečte jako úspěch."""
    p.peak_cgm = None
    p.peak_time_min = None
    p.nadir_cgm = None
    p.time_in_range_pct = None
    p.auc = None
    p.tar_episode = None
    p.tbr_episode = None
    p.rescue_needed = None
    p.success = None
    p.success_score = None


async def vyhodnot_protokol(
    db: AsyncSession, user_id: int, p: MealProtocol, now: datetime | None = None,
) -> str:
    """⭐ Vyhodnotí JEDEN protokol podle pravidel Q3 c A (V2b-A1).

    ⭐ Tuhle funkci volá i přestavba historie (V2b-A2) — ⛔ nevyhodnocovat
    jinudy. Nekontroluje `outcome_evaluated` (přestavba smí přehodnotit
    i už vyhodnocený protokol). Mění jen objekt `p`; ⛔ necommituje.

    Vrací jeden ze stavů `USPECH` / `NEUSPECH` / `NELZE_POSOUDIT` /
    `CEKA_NA_DATA` / `JIDLO_NENALEZENO`:
      * reálný CGM (bez smazaných, kalibrací, ručních měření a — O51 — bodů
        s příznakem kvality) z okna 0–240 min, z JEDNOHO senzoru
        (`vyber_zdroj_cgm`, O53); `dostatek_dat_cgm` ⇒ ≥ 70 % času a díra
        ≤ 30 min;
      * málo dat a protokol < 24 h ⇒ `CEKA_NA_DATA` (nic se nemění, zkusí se
        znovu); ≥ 24 h ⇒ `NELZE_POSOUDIT` (`success = NULL`,
        `outcome_evaluated = True`, metriky NULL) ⇒ do historie nevstoupí;
      * jinak úspěch podle M313c beze změny (TIR ≥ 70 %, bez záchrany,
        nadir ≥ 3,9).
    """
    now = now or datetime.now(timezone.utc)
    me_r = await db.execute(
        select(MealEvent.timestamp).where(MealEvent.id == p.meal_event_id)
    )
    meal_ts = me_r.scalar()
    if meal_ts is None:
        # Beze změny: jídlo neexistuje ⇒ vyřadit.
        p.outcome_evaluated = True
        p.success = False
        p.success_score = 0.0
        return JIDLO_NENALEZENO

    window_start = meal_ts
    window_end = meal_ts + timedelta(minutes=VYHODNOCENI_OKNO_MIN)
    baseline = p.cgm_before or 6.0  # fallback

    # ⭐ Q3 c A: jen REÁLNÝ CGM — bez smazaných, kalibračních a ručních bodů.
    # ⭐ O51 (V2c-Z): ⛔ ani body s příznakem kvality (zamrzlý senzor, zahřívání,
    # konec životnosti, senzor neaktivní) — stejný filtr jako statistiky
    # (`cgm_ingest_guard.stats_exclusion_clause`; `trend_unreliable` projde).
    # V3-D: tytéž podmínky sdílí trend a výchozí hodnota AUC (O85).
    cgm_r = await db.execute(
        select(GlucoseReading.value, GlucoseReading.timestamp, GlucoseReading.source)
        .where(*_podminky_realneho_cgm(user_id, window_start, window_end))
        .order_by(GlucoseReading.timestamp.asc())
    )
    readings = cgm_r.fetchall()

    # ⭐ O53 (V2c-Z): jen JEDEN senzor — prioritní, když okno pokryje; jinak
    # druhý CELÝ; bez priority ten s větším pokrytím (⛔ nemíchat body obou).
    klice = [_klic_zdroje_cgm(r.source) for r in readings]
    zdroj, duvod_zdroje = vyber_zdroj_cgm(
        [(r.timestamp, k) for r, k in zip(readings, klice)], meal_ts,
        await _prioritni_zdroj_cgm(db, user_id),
    )
    if zdroj is None:
        _, pokryti, dira = dostatek_dat_cgm([r.timestamp for r in readings], meal_ts)
        dost = False
    else:
        readings = [r for r, k in zip(readings, klice) if k == zdroj]
        dost, pokryti, dira = dostatek_dat_cgm([r.timestamp for r in readings], meal_ts)
    if not dost:
        age_hours = (now - p.created_at).total_seconds() / 3600
        if age_hours < _CEKANI_NA_DATA_H:
            logger.info(
                "meal_protocol.skip_no_cgm_data",
                extra={"protocol_id": p.id, "age_hours": round(age_hours, 1),
                       "readings_count": len(readings),
                       "pokryti": round(pokryti, 2), "dira_min": round(dira, 1),
                       "zdroj": zdroj, "duvod_zdroje": duvod_zdroje},
            )
            return CEKA_NA_DATA
        logger.info(
            "meal_protocol.nelze_posoudit",
            extra={"protocol_id": p.id, "readings_count": len(readings),
                   "pokryti": round(pokryti, 2), "dira_min": round(dira, 1),
                   "zdroj": zdroj, "duvod_zdroje": duvod_zdroje},
        )
        _vynuluj_vysledek(p)
        p.outcome_evaluated = True
        p.updated_at = now
        return NELZE_POSOUDIT

    values = [r.value for r in readings]
    peak_val = max(values)
    nadir_val = min(values)

    # Peak time (minutes from meal)
    peak_reading = max(readings, key=lambda r: r.value)
    peak_time = round((peak_reading.timestamp - meal_ts).total_seconds() / 60)

    # TIR: % readings in 3.9-7.8 (tighter target for post-meal)
    tir_count = sum(1 for v in values if 3.9 <= v <= 7.8)
    tir_pct = round(tir_count / len(values) * 100, 1)

    # ⭐ V3-D (C06 / O55 / O85): metriky MIMO úspěch — ze stejného výběru
    # (vybraný senzor, reálný CGM) a ČASEM. ⛔ `success` níž na nich nezávisí.
    okno_body = [(r.timestamp, float(r.value)) for r in readings]
    kolem = [(t, v) for t, v, z in await _body_kolem_jidla(db, user_id, meal_ts)
             if z == zdroj]
    # Výchozí hodnota pro AUC: glykémie vybraného senzoru v okamžiku jídla;
    # když ji senzor nemá, jako dosud `cgm_before` (⛔ ten se nemění, 🔒 O84).
    baseline_zdroj = hodnota_pri_jidle(kolem + okno_body, meal_ts)
    if baseline_zdroj is not None:
        baseline = baseline_zdroj

    # AUC nad výchozí hodnotou — lichoběžník přes skutečné časy (C06).
    auc = auc_nad_baseline(okno_body, baseline)

    # Epizoda nad rozmezím: > 10,0 alespoň 30 min; pod: < 3,9 alespoň 15 min
    # (C06: skutečná délka, přerušení mezerou > 20 min).
    tar_ep = ma_epizodu(okno_body, lambda v: v > TAR_EPIZODA_PRAH, TAR_EPIZODA_MIN)
    tbr_ep = ma_epizodu(okno_body, lambda v: v < TBR_EPIZODA_PRAH, TBR_EPIZODA_MIN)

    # Trend před jídlem z vybraného senzoru (O85) — jen uložená informace.
    trend_str, trend_rate = trend_pred_jidlem(kolem + okno_body, meal_ts)

    # Rescue needed
    rescue_r = await db.execute(
        select(func.count(RescueEvent.id))
        .where(
            RescueEvent.user_id == user_id,
            # M3-003 Vlna C: soft delete → smazané nepočítej.
            RescueEvent.is_deleted == False,  # noqa: E712
            RescueEvent.timestamp >= window_start,
            RescueEvent.timestamp <= window_end,
        )
    )
    rescue_cnt = rescue_r.scalar() or 0
    rescue_needed = rescue_cnt > 0

    # M313c: Success — ADA 2024 aligned (was TIR>80%, nadir>=3.0)
    success = (
        tir_pct >= 70                  # ADA standard: TIR >= 70%
        and not rescue_needed          # No rescue carbs needed
        and nadir_val >= 3.9           # Nadir above hypo threshold (safer)
    )

    # M313c: Success score — improved formula
    score = (
        tir_pct * 0.5                                          # TIR weight (0-50)
        + (0 if rescue_needed else 20)                         # Rescue penalty
        + (0 if tbr_ep else 15)                                # TBR penalty
        + (0 if (tar_ep and tir_pct < 70) else 10)             # TAR penalty (only if also low TIR)
        + min(5, max(0, (nadir_val - 3.9)) * 3)               # Nadir bonus (0-5)
    )
    score = round(min(100, score), 1)

    # Update protocol
    p.peak_cgm = round(peak_val, 2)
    p.peak_time_min = peak_time
    p.nadir_cgm = round(nadir_val, 2)
    p.time_in_range_pct = tir_pct
    p.auc = auc
    p.tar_episode = tar_ep
    p.tbr_episode = tbr_ep
    p.cgm_trend = trend_str
    p.cgm_trend_rate = trend_rate
    p.rescue_needed = rescue_needed
    p.success = success
    p.success_score = score
    p.outcome_evaluated = True
    p.updated_at = now
    logger.info(
        "meal_protocol.outcome_evaluated",
        extra={"protocol_id": p.id, "success": success,
               "tir": tir_pct, "score": score, "pokryti": round(pokryti, 2),
               "zdroj": zdroj, "duvod_zdroje": duvod_zdroje},
    )
    return USPECH if success else NEUSPECH


#: Kolik čekajících protokolů vyhodnotí jedno volání `evaluate_pending_outcomes`.
VYHODNOCENI_DAVKA = 20

#: ⭐ V2b-Z: posun (kurzor) fronty čekajících protokolů per uživatel —
#: (created_at, id) posledního protokolu minulé dávky. In-process stav
#: (backend běží na 1 workeru); restart ⇒ začne se znovu od nejstaršího.
_posun_cekajicich: dict[int, tuple[datetime, int]] = {}


async def evaluate_pending_outcomes(db: AsyncSession, user_id: int) -> int:
    """M313: Evaluate CGM outcome for protocols older than 4h.

    ⭐ V2b-A1 (Q3 c A): samotné vyhodnocení je v `vyhodnot_protokol` (stejná
    pravidla používá přestavba historie). Tahle funkce jen vybere dávku
    nevyhodnocených protokolů (max `VYHODNOCENI_DAVKA`, nejstarší první,
    s posunem mezi voláními) a commitne.
    - „nelze posoudit" (málo dat, protokol ≥ 24 h) ⇒ success NULL,
      vyhodnoceno — dřív success False (a s ≥ 5 body klidně „úspěch").
    - Threshold: ADA 2024 aligned (TIR >= 70%, nadir >= 3.9) — beze změny.

    Returns count of evaluated protocols (úspěch + neúspěch).
    """
    cutoff = datetime.now(timezone.utc) - timedelta(hours=4)
    now = datetime.now(timezone.utc)

    # ⭐ V2b-Z (upozornění V2b-A1): dřív dotaz BEZ `ORDER BY` + limit 20 ⇒
    # když zůstalo ≥ 20 mladých protokolů (< 24 h) bez dat („čeká na data"),
    # vybírala se pořád stejná dvacítka a ostatní (i s kompletními daty) se
    # nevyhodnotily. Teď stabilní řazení (nejstarší první, pak id) a POSUN:
    # další volání pokračuje ZA posledním protokolem minulé dávky; na konci
    # fronty se začne znovu od nejstaršího. Pravidla vyhodnocení beze změny.
    zaklad = (
        select(MealProtocol)
        .where(
            MealProtocol.user_id == user_id,
            MealProtocol.outcome_evaluated == False,  # noqa: E712
            MealProtocol.created_at < cutoff,
        )
        .order_by(MealProtocol.created_at.asc(), MealProtocol.id.asc())
        .limit(VYHODNOCENI_DAVKA)
    )
    posun = _posun_cekajicich.get(user_id)
    protocols = []
    if posun is not None:
        po_ts, po_id = posun
        protocols = list((await db.execute(zaklad.where(or_(
            MealProtocol.created_at > po_ts,
            and_(MealProtocol.created_at == po_ts, MealProtocol.id > po_id),
        )))).scalars().all())
    if not protocols:
        # Bez posunu, nebo za posunem už nic není ⇒ znovu od nejstaršího.
        protocols = list((await db.execute(zaklad)).scalars().all())
    if not protocols:
        _posun_cekajicich.pop(user_id, None)
        return 0
    if len(protocols) >= VYHODNOCENI_DAVKA:
        posledni = protocols[-1]
        _posun_cekajicich[user_id] = (posledni.created_at, posledni.id)
    else:
        # Konec fronty ⇒ příště od začátku.
        _posun_cekajicich.pop(user_id, None)

    # M313e: Stats tracking
    stats = {"evaluated": 0, "successful": 0, "failed": 0,
             "skipped_no_data": 0, "discarded_old": 0, "nelze_posoudit": 0,
             "errored": 0}

    for p in protocols:
        try:
            stav = await vyhodnot_protokol(db, user_id, p, now)
            if stav == USPECH:
                stats["evaluated"] += 1
                stats["successful"] += 1
            elif stav == NEUSPECH:
                stats["evaluated"] += 1
                stats["failed"] += 1
            elif stav == NELZE_POSOUDIT:
                stats["nelze_posoudit"] += 1
            elif stav == CEKA_NA_DATA:
                stats["skipped_no_data"] += 1
            else:
                stats["discarded_old"] += 1
        except Exception as e:
            # M313b: Retry for young protocols, discard for old ones
            age_hours = (now - p.created_at).total_seconds() / 3600
            if age_hours < 24:
                # Young — don't set outcome_evaluated, will retry next hour
                logger.warning(
                    "meal_protocol.will_retry",
                    extra={"protocol_id": p.id, "error": str(e),
                           "age_hours": round(age_hours, 1)},
                )
            else:
                # Old — discard
                p.outcome_evaluated = True
                p.success = False
                p.success_score = 0.0
                logger.error(
                    "meal_protocol.discard_after_error",
                    extra={"protocol_id": p.id, "error": str(e)},
                )
            stats["errored"] += 1

    await db.commit()

    # M313e: Summary log
    total = (stats["evaluated"] + stats["skipped_no_data"] + stats["discarded_old"]
             + stats["nelze_posoudit"] + stats["errored"])
    if total > 0:
        logger.info("outcome_evaluator.batch_complete", extra=stats)

    return stats["evaluated"]


# ─── M262a: Pizza Effect (Delayed Absorption) Detection ──────────
#
# 2026-08-07: funkce se rozpadla na DVĚ vrstvy, protože se v ní mísily dvě
# různé věci — co appka NAMĚŘILA a co má uživateli ŘÍCT:
#
#   `_detect_from_protocols()`  = čisté MĚŘENÍ z historických protokolů.
#                                 Beze změny logiky, jen doplněné `reason`,
#                                 aby šlo vysvětlit, PROČ appka mlčí.
#   `detect_delayed_absorption()` = měření + RUČNÍ ZADÁNÍ uživatele
#                                 (`meals.second_rise_*`), sladěné přes
#                                 `services/delayed_absorption.reconcile()`.
#
# Jméno `detect_delayed_absorption` ZÁMĚRNĚ zůstává, protože je to jediný
# vstupní bod pro všechny volající (bolus kalkulačka, router jídel, testy)
# a jeho výstup je NADMNOŽINOU původního tvaru — starý kód se nemusí měnit.
#
# ⛔ Ruční zadání smí ovlivnit JEN to, jestli a KDY přijde připomínka.
#    Počet jednotek (`avg_second_dose`) pochází výhradně z měření — vysvětlení
#    a pojistky viz docstring `services/delayed_absorption.py`.


async def detect_delayed_absorption(
    db: AsyncSession,
    user_id: int,
    meal_id: int,
    *,
    portion_multiplier: float | None = None,
    catalog_portion_value: float | None = None,
) -> dict:
    """Pizza efekt pro jedno jídlo: co appka naměřila + co řekl uživatel.

    Vrací sladěný pohled (viz ``services/delayed_absorption.reconcile``).
    ``detected`` a ``suggested_notification_delay_min`` jsou VÝSLEDNÉ hodnoty;
    původní naměřená čísla zůstávají dostupná pod klíčem ``measured``.

    ``portion_multiplier`` + ``catalog_portion_value`` (2026-09-02): kontext
    porce pro přepočet DRUHÉ dávky — viz blok „NORMALIZACE DRUHÉ (pizza)
    DÁVKY" nahoře. Volitelné: bez nich se vrací dosavadní aritmetický průměr
    a ``second_dose_basis="unscaled_no_portion_context"``. ⚠️ Předávej OBOJÍ
    ze STEJNÉHO zdroje, ze kterého sis spočítal násobitel první dávky.
    """
    from services import delayed_absorption as da

    measured = await _detect_from_protocols(
        db, user_id, meal_id,
        portion_multiplier=portion_multiplier,
        catalog_portion_value=catalog_portion_value,
    )
    declared = await _load_second_rise_declaration(db, user_id, meal_id)
    return da.reconcile(measured=measured, declared=declared)


def pridej_tdd40(pizza: dict, tdd) -> dict:
    """⭐ B8.4 bod 5: k výstupu ``detect_delayed_absorption`` přidá denní
    dávku a příznak „víc než 40 % TDD" (`pizza_tdd40`) pro VÝSLEDNÉ číslo
    ``avg_second_dose``. Vrací NOVÝ slovník; ⛔ číslo dávky se nemění.
    Chyba ⇒ beze změny (jen informace, nesmí nic shodit)."""
    try:
        out = dict(pizza or {})
        out.update(pizza_tdd40(out.get("avg_second_dose"), tdd))
        return out
    except Exception:  # noqa: BLE001
        logger.warning("pizza_effect.tdd40_failed", exc_info=True)
        return pizza


async def _load_second_rise_declaration(db: AsyncSession, user_id: int, meal_id: int):
    """Načte, co o druhém vzestupu řekl UŽIVATEL (řádek ``meals``).

    Chybějící jídlo (``meal_id=0`` u položek z databáze potravin / čárového
    kódu) není chyba — vrací se prázdná deklarace a chová se to jako dřív.
    """
    from services.delayed_absorption import NO_DECLARATION, DeclaredSecondRise

    if not meal_id:
        return NO_DECLARATION
    row = (
        await db.execute(
            select(
                Meal.second_rise_declared,
                Meal.second_rise_delay_min,
                Meal.second_rise_source,
                Meal.second_rise_declared_at,
                Meal.second_rise_reviewed_delay_min,
                Meal.second_rise_reviewed_at,
            ).where(Meal.id == meal_id, Meal.user_id == user_id)
        )
    ).fetchone()
    if row is None:
        return NO_DECLARATION
    return DeclaredSecondRise(
        has_second_rise=row.second_rise_declared,
        delay_min=row.second_rise_delay_min,
        source=row.second_rise_source,
        declared_at=row.second_rise_declared_at,
        reviewed_delay_min=row.second_rise_reviewed_delay_min,
        reviewed_at=row.second_rise_reviewed_at,
    )


# ═══════════════════════════════════════════════════════════════════════════
# ⭐ O94 B (V3-5, 26. 9. 2026) — „DRUHÝ VZESTUP" Z ČISTÉ KŘIVKY
# ═══════════════════════════════════════════════════════════════════════════
# Majitel (PRUBEH.md, O94 → B, po vyjasnění `vyjasneni/O94-pizza-efekt.md`):
# 🗣️ *„ok diky za vysvetleni te otazky ok necham na tvem doporuceni"*.
# * Rozpoznání druhého vzestupu čte křivku STEJNĚ jako vyhodnocení jídla
#   (`vyhodnot_protokol`): `_podminky_realneho_cgm` (bez smazaných, kalibrací,
#   ručních měření, filtr kvality) + ⛔ bez bodů z budoucnosti, JEDEN senzor
#   (`vyber_zdroj_cgm`, DK2), „málo dat" časem (`dostatek_dat_cgm`, dřív
#   „< 10 bodů"), výchozí hodnota = glykémie vybraného senzoru v okamžiku
#   jídla (`hodnota_pri_jidle`; když ji senzor nemá, jako dosud `cgm_before`,
#   jinak 6,0).
# * ⛔ Beze změny: prahy (údolí < výchozí + 1,0, vzestup > 1,5, 50 %), potlačení
#   rušivé události, výpočet času připomínky, velikost druhé dávky.
# * ⛔ Cesta „z tvých druhých dávek": dosavadní kód do ní pouštěl jen večery,
#   které prošly „bránou" křivky (≥ 10 bodů, první vrchol, údolí u výchozí
#   hodnoty, něco po údolí). Aby se O94 B cesty z dávek ani velikosti dávky
#   NEDOTKLO, brána se dál počítá z PŮVODNÍ křivky (`_krivka_pizzy_puvodni`).
#   Rozvázání (cesta z dávek úplně bez CGM) = otázka pro majitele (V3-O94).
#   ⇒ ⭐ Rozhodnuto O102 → B (V4-PIZZA, blok níž): brána pro cestu z dávek
#   v aplikaci ZRUŠENA; `_krivka_pizzy_puvodni` zůstává jen pro výpis
#   přestavby historie (režimy „před").
# * Uložené `cgm_before` se nemění (čte se jen jako záloha výchozí hodnoty).
#
# ═══════════════════════════════════════════════════════════════════════════
# ⭐ V4-PIZZA (26. 9. 2026) — O102 B + O103 B
# ═══════════════════════════════════════════════════════════════════════════
# Majitel (PRUBEH.md, „🔌 V4 — otázky"):
# * **O102 → B** 🗣️ *„O102 ok dle tveho doporuceni"*: cesta „z tvých druhých
#   dávek" je BEZ závislosti na křivce CGM — do vzorku se počítá každý
#   vyhodnocený večer, kdy sis druhou dávku píchl, bez ohledu na tvar křivky
#   (dosavadní `continue` při < 10 bodech / bez prvního vrcholu / údolí
#   ≥ výchozí + 1,0 / nic po údolí pro cestu z dávek zrušeno).
# * **O103 → B** (dočasně, do projektu „🍕🧠 Učení pizza efektu" po auditu —
#   🗣️ *„ok udelejme to jako dalsi projekt po auditu"*): čas připomínky =
#   MEDIÁN ČASU TVÝCH DRUHÝCH DÁVEK (tvůj obvyklý čas) má přednost — ⭐ bez
#   dosavadních −15 min (je to čas, kdy sis skutečně píchl; předstih je tvoje
#   rozhodnutí, otázka O103: „60 min … po B 60 min"). Vrchol CGM − 15 jen
#   když druhé dávky nemáš (beze změny).
# * ⛔ Beze změny: CO je druhá dávka (`je_druha_davka_pizzy` — ⭐ od B8.1
#   2. 10. 2026 `druhe_davky_pizzy`, jiné jídlo v okně dávky), velikost (`second_doses` = první druhá dávka večera,
#   `_normalize_second_dose`, meze), prahy detekce (50 %, údolí, vzestup),
#   cesta z čisté křivky (O94 B), uložené `cgm_before`, návrh dávky.
# * ⚠️ Co se tím SMÍ pohnout (DK11 — výpis přestavby to ukáže):
#   - nabídka ANO/NE a četnost u jídel, kde brána večery s dávkou vyřazovala;
#   - ČÍSLO druhé dávky jen tak, že do PRŮMĚRU (ne mediánu) vstoupí víc
#     večerů: nově započtené večery mají jinou dávku / porci ⇒ jiný průměr;
#     širší naměřený rozsah porcí může číslo i nově ukázat (pás ×2). Jiná
#     změna čísla = chyba (výpis ji označí ⛔);
#   - medián času druhých dávek (víc večerů) a ČAS připomínky (O103).

async def _krivka_pizzy_puvodni(db, user_id, p, meal_ts, prioritni, now):
    """Křivka pro detekci PŘED O94 B (bitově): všechny body uživatele
    v T+0…T+240 bez filtrů, výchozí = ``cgm_before`` (jinak 6,0), < 10 bodů
    ⇒ ``None``. Od V4-PIZZA (O102 B) JEN pro výpis přestavby (DK11):
    „před O94" (vzestup) a „před O102" (brána cesty z druhých dávek);
    ⛔ aplikace ji nečte. ``prioritni`` a ``now`` se nečtou (stejný podpis)."""
    cgm_r = await db.execute(
        select(GlucoseReading.value, GlucoseReading.timestamp)
        .where(
            GlucoseReading.user_id == user_id,
            GlucoseReading.timestamp >= meal_ts,
            GlucoseReading.timestamp <= meal_ts + timedelta(minutes=240),
        )
        .order_by(GlucoseReading.timestamp.asc())
    )
    readings = cgm_r.fetchall()
    if len(readings) < 10:
        return None
    curve = [(round((r.timestamp - meal_ts).total_seconds() / 60), r.value) for r in readings]
    return curve, p.cgm_before or 6.0


async def _krivka_pizzy(db, user_id, p, meal_ts, prioritni, now):
    """⭐ O94 B: křivka pro „druhý vzestup" jako u vyhodnocení jídla.

    Vrací ``(curve, baseline)`` — ``curve`` = ``[(minuta od jídla, hodnota)]``
    JEDNOHO vybraného senzoru v T+0…T+240 —, nebo ``None`` (žádný senzor
    okno nepokryje / málo dat časem ⇒ večer se do cesty vzestupu nezapočte,
    ve jmenovateli zůstává jako dosud)."""
    konec = min(meal_ts + timedelta(minutes=VYHODNOCENI_OKNO_MIN), now)
    r = await db.execute(
        select(GlucoseReading.timestamp, GlucoseReading.value, GlucoseReading.source)
        .where(*_podminky_realneho_cgm(
            user_id, meal_ts - timedelta(minutes=TREND_OKNO_MIN), konec))
        .order_by(GlucoseReading.timestamp.asc())
    )
    body = [(t, float(v), _klic_zdroje_cgm(s)) for t, v, s in r.fetchall()]
    zdroj, _ = vyber_zdroj_cgm(
        [(t, z) for t, _, z in body if t >= meal_ts], meal_ts, prioritni)
    if zdroj is None:
        return None
    senzor = [(t, v) for t, v, z in body if z == zdroj]
    okno = [(t, v) for t, v in senzor if t >= meal_ts]
    if not dostatek_dat_cgm([t for t, _ in okno], meal_ts)[0]:
        return None
    baseline = hodnota_pri_jidle(senzor, meal_ts)
    if baseline is None:
        baseline = p.cgm_before or 6.0
    curve = [(round((t - meal_ts).total_seconds() / 60), v) for t, v in okno]
    return curve, baseline


def _analyza_druheho_vzestupu(krivka) -> dict:
    """Tvar křivky beze změny od 2026-06 (prahy ⛔ neměnit): první vrchol
    v 0–90 min → údolí v dalších 60 min → údolí < výchozí + 1,0 → vrchol po
    údolí. ``brana`` = křivka došla až k vrcholu po údolí (tj. dosavadní kód
    by pokračoval), ``vzestup`` = vrchol po údolí − údolí."""
    nic = {"brana": False, "vrchol_min": None, "vzestup": 0.0}
    if krivka is None:
        return nic
    curve, baseline = krivka
    early = [(o, v) for o, v in curve if 0 <= o <= 90]
    if not early:
        return nic
    first_peak_offset, _ = max(early, key=lambda x: x[1])
    post_peak = [(o, v) for o, v in curve if first_peak_offset < o <= first_peak_offset + 60]
    if not post_peak:
        return nic
    valley_offset, valley_val = min(post_peak, key=lambda x: x[1])
    if valley_val >= baseline + 1.0:
        return nic  # No significant drop → no second rise pattern
    post_valley = [(o, v) for o, v in curve if o > valley_offset]
    if not post_valley:
        return nic
    second_peak_offset, second_peak_val = max(post_valley, key=lambda x: x[1])
    return {"brana": True, "vrchol_min": second_peak_offset,
            "vzestup": second_peak_val - valley_val}


async def _detect_from_protocols(
    db: AsyncSession,
    user_id: int,
    meal_id: int,
    *,
    portion_multiplier: float | None = None,
    catalog_portion_value: float | None = None,
    _krivka_vzestupu=None,
    _brana_davek_z_krivky: bool = False,
    _cas_z_vrcholu_prednost: bool = False,
) -> dict:
    """M262: Detect second CGM rise (pizza effect) from historical protocols.

    Analyzes CGM curves + action sequences for a given meal.
    Returns detection result with suggested second dose timing.

    ⚠️ DETEKČNÍ matematika (druhý vzestup, frekvence, čas) je od 2026-06
    NEDOTČENÁ. 2026-08-07 přibyl jen ``reason`` ve VŠECH větvích (dřív ho měla
    jen větev „málo dat"), aby uměl detail jídla vysvětlit, proč appka mlčí.

    ⭐ 2026-09-02 se změnilo JEDINÉ číslo: ``avg_second_dose`` se nově dá
    přepočítat na zadanou porci (``portion_multiplier`` +
    ``catalog_portion_value``). ⛔ Bez nich je výstup BITOVĚ shodný s dosavadním.
    Zdůvodnění, meze a kdo to schválil: blok „NORMALIZACE DRUHÉ (pizza) DÁVKY"
    nahoře v tomhle souboru.

    ⭐ 2026-09-25 (V2c-Z, O50 c — majitel *„dle doporučení"*): co smí být
    „druhou dávkou" (i „MIDI druhou dávkou", která nepotlačí vzestup), určuje
    ``je_druha_davka_pizzy`` — ⛔ dávka k jinému jídlu (``other_meal``) ani
    prostřik; nepřiřazené dávky dál ano. Jinak matematika beze změny.

    ⭐ 2026-09-26 (V3-5, O94 B — majitel *„ok diky za vysvetleni te otazky ok
    necham na tvem doporuceni"*): „druhý vzestup" se čte z ČISTÉ křivky
    (`_krivka_pizzy`: jeden vybraný senzor, reálný CGM, bez budoucích bodů,
    „málo dat" časem, výchozí hodnota ze senzoru). ⛔ Beze změny: prahy,
    cesta z druhých dávek (i to, které večery do ní vstupují — brána
    `_krivka_pizzy_puvodni`), velikost druhé dávky, výpočet času.
    ``_krivka_vzestupu`` = jen pro výpis přestavby historie (DK11: „před"
    = `_krivka_pizzy_puvodni`); ⛔ v aplikaci se nepředává.

    ⭐ 2026-09-26 (V4-PIZZA — O102 B: 🗣️ *„O102 ok dle tveho doporuceni"*;
    O103 B: 🗣️ *„ok udelejme to jako dalsi projekt po auditu"*): cesta
    „z tvých druhých dávek" nezávisí na křivce CGM (každý večer s druhou
    dávkou) a čas připomínky = medián tvých druhých dávek (⛔ bez −15), vrchol
    CGM − 15 jen bez druhých dávek. Viz blok „V4-PIZZA" nahoře.
    ``_brana_davek_z_krivky`` (= před O102 B) a ``_cas_z_vrcholu_prednost``
    (= před O103 B) jsou JEN pro výpis přestavby historie (DK11, režimy
    „před"); ⛔ v aplikaci se nepředávají.

    ⭐ 2026-10-02 (B8, medicínský audit — runbook B8, NOC-OTAZKY B20–B25):
    jen platné protokoly (B8.1b), druhá dávka jen s první dávkou a bez
    „Ne, korekce" (B8.1, ``druhe_davky_pizzy``), strop 30 U i v ``unscaled_*``
    a osobní maximum (B8.4). ⛔ Detekce z křivky, čas připomínky, přepočet na
    porci a pás ×2 beze změny (B8.5).
    """
    # ⭐ B8.1b (M-049, 2. 10. 2026): jen PLATNÉ protokoly — ⛔ sdílený bolus
    # (příloha / nápoj ±15 min k pizze nezdědí pizza efekt ani číslo) a
    # ⛔ duplicitní protokoly téhož jídla (jen nejnovější). Stejné podmínky
    # jako historie kalkulačky (`bolus_calculator_service`, `_base_where`).
    proto_r = await db.execute(
        select(MealProtocol)
        .where(
            MealProtocol.user_id == user_id,
            MealProtocol.meal_id == meal_id,
            MealProtocol.outcome_evaluated == True,  # noqa: E712
            MealProtocol.shared_bolus == False,  # noqa: E712
            jen_nejnovejsi_protokol_jidla(),
        )
        .order_by(MealProtocol.created_at.desc())
        .limit(20)
    )
    protocols = proto_r.scalars().all()

    if len(protocols) < 3:
        # PRŮHLEDNOST (2026-08-07): dřív se vracel jen `reason` a `protocol_count`
        # — volající tak neuměl říct „mám 3 záznamy, druhá dávka u 1 ze 3".
        # Tvar odpovědi je teď ve VŠECH větvích stejný, aby se UI nemuselo ptát,
        # která pole existují.
        return {
            "detected": False,
            "reason": "insufficient_data",
            "frequency": f"0/{len(protocols)}",
            "avg_second_rise_time_min": None,
            "avg_second_rise_magnitude": None,
            "avg_second_delay_min": None,
            "suggested_notification_delay_min": None,
            "protocols_with_second_dose": 0,
            "protocols_successful_with_second": 0,
            "protocol_count": len(protocols),
            # Tvar druhé dávky je stejný ve VŠECH větvích (viz `_SECOND_DOSE_EMPTY`).
            **_SECOND_DOSE_EMPTY,
        }

    second_rise_count = 0
    second_rise_times: list[int] = []
    second_rise_magnitudes: list[float] = []
    second_doses: list[float] = []
    # 2026-09-02: velikost porce, PŘI KTERÉ ta druhá dávka vznikla. Zarovnané
    # 1:1 se `second_doses`; None = protokol ji nenese (starší zápis).
    second_dose_portions: list[float | None] = []
    second_delays: list[int] = []
    protocols_with_second_dose = 0
    protocols_successful_with_second = 0

    # ⭐ O94 B: prioritní senzor jednou za volání (stejný zdroj jako vyhodnocení).
    prioritni = await _prioritni_zdroj_cgm(db, user_id)
    now = datetime.now(timezone.utc)
    nacti_krivku_vzestupu = _krivka_vzestupu or _krivka_pizzy
    for p in protocols:
        # Load CGM curve for this protocol (T+0 → T+240)
        if p.meal_event_id is None:
            continue
        me_r = await db.execute(
            select(MealEvent.timestamp).where(MealEvent.id == p.meal_event_id)
        )
        meal_ts = me_r.scalar()
        if meal_ts is None:
            continue

        # ⭐ O102 B (V4-PIZZA): cesta „z tvých druhých dávek" BEZ brány
        # křivky — počítá se každý večer s druhou dávkou. Dosavadní brána
        # (O94 B: původní křivka ze všech bodů, ``cgm_before``, ≥ 10 bodů,
        # údolí u výchozí hodnoty) jen pro výpis přestavby („před O102").
        brana_davek = True
        if _brana_davek_z_krivky:
            brana_davek = _analyza_druheho_vzestupu(
                await _krivka_pizzy_puvodni(db, user_id, p, meal_ts, prioritni, now))["brana"]

        # ⭐ O94 B: „druhý vzestup" z ČISTÉ křivky vybraného senzoru
        # (nezávisle na bráně dávek — vzestup se může i nově započíst).
        vzestup = _analyza_druheho_vzestupu(
            await nacti_krivku_vzestupu(db, user_id, p, meal_ts, prioritni, now))
        second_peak_offset, rise = vzestup["vrchol_min"], vzestup["vzestup"]

        if vzestup["brana"] and rise > 1.5:
            # BUG-013: Check for interfering events (next meal or bolus within 180min)
            # If another meal/bolus exists in the second rise window, suppress detection
            _next_meal_r = await db.execute(
                select(func.count(MealEvent.id)).where(
                    MealEvent.user_id == user_id,
                    MealEvent.deleted_at.is_(None),
                    MealEvent.timestamp > meal_ts + timedelta(minutes=30),
                    MealEvent.timestamp <= meal_ts + timedelta(minutes=180),
                    MealEvent.id != p.meal_event_id,
                )
            )
            _has_next_meal = (_next_meal_r.scalar() or 0) > 0

            _next_bolus_r = await db.execute(
                select(func.count(InsulinDose.id)).where(
                    InsulinDose.user_id == user_id,
                    InsulinDose.is_deleted == False,  # noqa: E712
                    # ⭐ C18 / DK3 (2026-09-25): prostřik není „další bolus",
                    # který by druhý vzestup potlačil.
                    InsulinDose.is_prime.is_(False),
                    InsulinDose.timestamp > meal_ts + timedelta(minutes=30),
                    InsulinDose.timestamp <= meal_ts + timedelta(minutes=180),
                )
            )
            _has_next_bolus = (_next_bolus_r.scalar() or 0) > 0

            # Suppress if interfering event exists (unless it's a MIDI second dose)
            if _has_next_meal or _has_next_bolus:
                # Check if the bolus was a MIDI-suggested second dose (not interfering)
                actions_list = p.actions or []
                # ⭐ O50 (V2c-Z): dávka k JINÉMU jídlu (dezert zapsaný zvlášť)
                # není druhou dávkou tohohle jídla ⇒ vzestup od něj se potlačí.
                _is_midi_second = any(
                    je_druha_davka_pizzy(a) for a in actions_list
                )
                if not _is_midi_second:
                    logger.info(
                        "pizza_effect.suppressed_interfering_event",
                        extra={"protocol_id": p.id, "has_next_meal": _has_next_meal,
                               "has_next_bolus": _has_next_bolus},
                    )
                    continue  # Skip this protocol's second rise — it's from next meal

            second_rise_count += 1
            second_rise_times.append(second_peak_offset)
            second_rise_magnitudes.append(round(rise, 1))

        # ⛔ Před O102 B: cesta z dávek jen přes původní bránu (jen výpis).
        if not brana_davek:
            continue

        # Check for second bolus in actions (offset > 30min)
        actions = p.actions or []
        # ⭐ O50 (V2c-Z): ⛔ other_meal ani prostřik; nepřiřazené dál ano.
        # ⭐ B8.1 (M-040): druhá dávka jen když jídlo mělo PRVNÍ dávku
        # (nejdřívější bolus v [−30 min, +6 h] je první dávka vždy) a ⛔ bez
        # dávek označených „Ne, korekce" (`pizza_label`).
        second_boluses = druhe_davky_pizzy(actions)
        if second_boluses:
            # Sprint 5 FIX-1: Check for interfering meal_event (different meal)
            # within second bolus window — if present, second bolus is for THAT
            # meal, not a pizza follow-up. Skip this protocol from pizza count.
            _second_offset = second_boluses[0].get("time_offset_min", 60)
            _check_start = meal_ts + timedelta(minutes=30)
            _check_end = meal_ts + timedelta(minutes=_second_offset + 15)
            _inter_r = await db.execute(
                select(func.count(MealEvent.id))
                .where(
                    MealEvent.user_id == user_id,
                    MealEvent.deleted_at.is_(None),
                    MealEvent.timestamp >= _check_start,
                    MealEvent.timestamp <= _check_end,
                    MealEvent.id != p.meal_event_id,
                )
            )
            _has_interfering = (_inter_r.scalar() or 0) > 0
            if _has_interfering:
                # Another meal in second-bolus window → second bolus targets
                # THAT meal, not pizza effect. Skip from pizza pattern.
                continue

            protocols_with_second_dose += 1
            second_doses.append(second_boluses[0].get("amount", 0))
            # ⭐ 2026-09-02: TÁŽ funkce, kterou používá první dávka
            # (`bolus_calculator_service._protocol_portion_value`) — čte
            # `actions[type="meal"].portions`, což je `meal_events.portion_value`.
            # Import je líný záměrně: `bolus_calculator_service` si tenhle
            # modul také importuje až uvnitř funkce.
            from services.bolus_calculator_service import _protocol_portion_value
            second_dose_portions.append(_protocol_portion_value(p))
            second_delays.append(second_boluses[0].get("time_offset_min", 60))
            if p.success:
                protocols_successful_with_second += 1

    total = len(protocols)
    # Detection: ≥50% have second rise OR ≥50% have second dose
    has_second_rise = second_rise_count >= total * 0.5
    has_second_dose = protocols_with_second_dose >= total * 0.5
    detected = has_second_rise or has_second_dose

    avg_second_rise_time = (
        round(pystats.median(second_rise_times)) if second_rise_times else None
    )
    # ⭐ 2026-09-02 — DRUHÁ DÁVKA ŠKÁLUJE S PORCÍ STEJNĚ JAKO PRVNÍ.
    # ⛔ FAIL-SAFE: cokoli tady selže → chová se to jako dřív (aritmetický
    #    průměr) a NIKDY to nesmí shodit `/bolus` ani detail jídla.
    try:
        _second_dose = _normalize_second_dose(
            second_doses=second_doses,
            second_dose_portions=second_dose_portions,
            catalog_portion_value=catalog_portion_value,
            portion_multiplier=portion_multiplier,
        )
    except Exception:  # noqa: BLE001 — viz fail-safe výše
        logger.warning("pizza_effect.second_dose_normalize_failed", exc_info=True)
        _second_dose = dict(_SECOND_DOSE_EMPTY)
        _second_dose["second_dose_basis"] = "unscaled_error"
        try:
            _second_dose["avg_second_dose"] = (
                round(pystats.mean(second_doses), 1) if second_doses else None
            )
            _second_dose["second_dose_sample_count"] = len(second_doses)
            # ⭐ B8.4 bod 3: i nouzová větev se stropem 30 U a osobním max.
            if second_doses:
                _unscaled_se_stropy(_second_dose, "unscaled_error", second_doses)
        except Exception:  # noqa: BLE001
            pass

    avg_second_delay = (
        round(pystats.median(second_delays)) if second_delays else None
    )
    if _cas_z_vrcholu_prednost:
        # Před O103 B (jen výpis přestavby): vrchol CGM − 15 má přednost,
        # tvé druhé dávky − 15 jen bez vrcholu.
        suggested_delay = (
            max(15, avg_second_rise_time - 15) if avg_second_rise_time else
            max(15, avg_second_delay - 15) if avg_second_delay else None
        )
    else:
        # ⭐ O103 B (V4-PIZZA): TVŮJ OBVYKLÝ ČAS druhé dávky má přednost —
        # medián, ⛔ bez −15 (je to čas, kdy sis skutečně píchl). Vrchol
        # CGM − 15 (beze změny) jen když druhé dávky nemáš. `max(15, …)` je
        # jen pojistka: druhá dávka je vždy > 30 min po jídle.
        suggested_delay = (
            max(15, avg_second_delay) if avg_second_delay else
            max(15, avg_second_rise_time - 15) if avg_second_rise_time else None
        )

    return {
        "detected": detected,
        # PRŮHLEDNOST (2026-08-07): `reason` nově i tady. `no_pattern` = dat je
        # dost, ale vzorec se nepotvrdil (to je jiná zpráva než „málo dat"
        # a uživatel má právo ten rozdíl vidět).
        "reason": "pattern_detected" if detected else "no_pattern",
        "frequency": f"{max(second_rise_count, protocols_with_second_dose)}/{total}",
        "avg_second_rise_time_min": avg_second_rise_time,
        "avg_second_rise_magnitude": (
            round(pystats.mean(second_rise_magnitudes), 1) if second_rise_magnitudes else None
        ),
        "avg_second_delay_min": avg_second_delay,
        "suggested_notification_delay_min": suggested_delay,
        "protocols_with_second_dose": protocols_with_second_dose,
        "protocols_successful_with_second": protocols_successful_with_second,
        "protocol_count": total,
        # `avg_second_dose` + průhlednostní pole k němu (2026-09-02).
        # ⚠️ Rozbaluje se AŽ TADY, aby bylo na jednom místě vidět, že klíč
        # `avg_second_dose` má právě jeden zdroj.
        **_second_dose,
    }


# ─── M262b: Historical Backfill ──────────────────────────────────


async def backfill_protocols(db: AsyncSession, user_id: int, days: int = 90) -> dict:
    """M262b: zpětně přestaví protokoly jídel za posledních ``days`` dní.

    ⭐ V2b-Z (2026-09-25): tenká DELEGACE na jednotný modul přestavby
    (``services.meal_protocol_rebuild.prestav_okno`` — V2b-A2). Nikdo z kódu ji
    už nevolá (admin ``POST /bolus-calculator/backfill`` jde přímo přes modul
    přestavby), ⛔ nemazat — zůstává kvůli kompatibilitě (ruční volání,
    starší skripty). Dřív: vlastní smyčka ``build_protocol`` bez resetu
    starého vyhodnocení + jen 20 kusů přes ``evaluate_pending_outcomes``.
    Teď: stejná cesta jako přestavba (reset vyhodnocení + ``vyhodnot_protokol``,
    pravidla C01/C03). Klíče odpovědi zachované, přibylo ``errors``.
    """
    from services.meal_protocol_rebuild import prestav_okno  # late: cyklus importů

    v = await prestav_okno(
        db, user_id, datetime.now(timezone.utc) - timedelta(days=days), None,
    )
    logger.info(
        "backfill.completed",
        user_id=user_id, days=days, created=v.prestaveno, evaluated=v.vyhodnoceno,
    )
    return {
        "status": "completed",
        "protocols_created": v.prestaveno,
        "outcomes_evaluated": v.vyhodnoceno,
        "errors": v.chyb,
    }
