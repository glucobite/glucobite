"""Číselníky ``Toybox.Activity.Sport`` / ``SubSport`` → čitelná česká jména
a hrubé zařazení podle **typu zátěže**.

PROČ TENHLE MODUL EXISTUJE SAMOSTATNĚ
-------------------------------------
Do 27. 8. 2026 žila zkrácená mapa sportů uvnitř
``services/activity_glucose_service.py``. Byla neúplná (19 z 78 hodnot) a
u tří čísel **věcně špatná** — ``25`` bylo popsané jako „Vnitřní kolo",
``26`` jako „Stepper" a ``27`` jako „Eliptical", zatímco Garmin má na těch
číslech ``SPORT_GOLF``, ``SPORT_HANG_GLIDING`` a ``SPORT_HORSEBACK_RIDING``.
Do reportu pro lékařku by tedy šlo „Vnitřní kolo" u partie golfu. (Ty tři
hodnoty vypadají jako záměna se **SubSport** čísly, kde 6 = indoor cycling
a 15 = elliptical.)

Mapa je proto na **jednom místě** a je **kompletní** — opsaná z
`developer.garmin.com/connect-iq/api-docs/Toybox/Activity.html`
(Sport od API 3.2.0 + rozšíření 58–77 z API 4.1.6, SubSport tamtéž).

KDE MAPA ŽIJE — ROZHODNUTÍ
--------------------------
**Jen na serveru.** Ne na hodinkách, ne v mobilu.

* Hodinky posílají **číslo** (kontrakt v2, blok ``activities``). Text by byl
  větší, závislý na jazyce hodinek a hlavně by se nedal zpětně opravit —
  aktivita se po potvrzení už znovu neposílá.
* Mobil aktivity **vůbec nezobrazuje** (ověřeno: v ``mobile/lib`` není žádná
  obrazovka nad ``garmin_activities``). Kdyby někdy byla, ať si název vyžádá
  ze serveru — druhá kopie 78položkové mapy v Dartu je záruka, že se ty dvě
  jednou rozejdou. Přesně to se v tomhle projektu už stalo u
  ``resting_heart_rate`` (widget posílal, server zahazoval, kontrakt tvrdil
  třetí věc a nic nespadlo — viz ``API-KONTRAKT-WIDGET-V2.md``).

⚠️ NEZNÁMÉ ČÍSLO SE NESMÍ ZTRATIT
---------------------------------
Garmin enum **rozšiřuje** (58–77 přibylo v API 4.1.6). Neznámý kód proto
nesmí spadnout, nesmí se zobrazit jako prázdno a nesmí se schovat pod „Jiné".
Ukáže se jako ``Aktivita (kód 63)`` — lékařka i my z toho poznáme, že jméno
neznáme, a číslo se dá dohledat v dokumentaci.

⛔⛔ CO Z TOHOHLE MODULU NIKDY NESMÍ VZNIKNOUT
---------------------------------------------
**Úprava dávky inzulínu.** Ani přímo, ani „u aerobní aktivity bývá".
Klasifikace slouží k **řazení dat** (abychom uměli oddělit „po čem glykémie
klesá" od „po čem stoupá"), ne k rozhodování. Kalkulačka bolusu je
klinické jádro projektu a tenhle modul se jí nesmí dotknout.
"""
from __future__ import annotations

from typing import Dict, Optional

# ═══════════════════════════════════════════════════════════════════════════
#  1. Jména — ``Toybox.Activity.Sport`` (API 3.2.0 + 4.1.6)
# ═══════════════════════════════════════════════════════════════════════════

#: Kompletní ``Activity.Sport``. Čeština je záměrně **krátká** — jde do
#: tabulky v reportu, kde je na sloupec pár centimetrů.
SPORT_LABELS: Dict[int, str] = {
    0: "Obecná aktivita",
    1: "Běh",
    2: "Kolo",
    3: "Přechod (triatlon)",
    4: "Posilovna / stroje",
    5: "Plavání",
    6: "Basketbal",
    7: "Fotbal",
    8: "Tenis",
    9: "Americký fotbal",
    10: "Trénink",
    11: "Chůze",
    12: "Běžky",
    13: "Sjezdové lyžování",
    14: "Snowboard",
    15: "Veslování",
    16: "Horolezectví",
    17: "Turistika",
    18: "Multisport",
    19: "Pádlování",
    20: "Létání",
    21: "Elektrokolo",
    22: "Motocykl",
    23: "Loď",
    24: "Řízení auta",
    25: "Golf",
    26: "Závěsné létání",
    27: "Jízda na koni",
    28: "Lov",
    29: "Rybaření",
    30: "Kolečkové brusle",
    31: "Lezení",
    32: "Plachtění",
    33: "Bruslení",
    34: "Seskok padákem",
    35: "Sněžnice",
    36: "Sněžný skútr",
    37: "Paddleboard",
    38: "Surfing",
    39: "Wakeboard",
    40: "Vodní lyže",
    41: "Kajak",
    42: "Rafting",
    43: "Windsurfing",
    44: "Kitesurfing",
    45: "Taktický trénink",
    46: "Jumpmaster",
    47: "Box",
    48: "Výstup po schodech",
    49: "Baseball",
    50: "Softball (rychlý nadhoz)",
    51: "Softball (pomalý nadhoz)",
    56: "Střelba",
    57: "Automobilové závody",
    58: "Zimní sport",
    59: "Grinding",
    60: "Sledování zdraví",
    61: "Vodní aktivita",
    62: "HIIT",
    63: "Videohry",
    64: "Raketový sport",
    65: "Vozík — chůze",
    66: "Vozík — běh",
    67: "Meditace",
    68: "Parasport",
    69: "Diskgolf",
    70: "Týmový sport",
    71: "Kriket",
    72: "Ragby",
    73: "Hokej",
    74: "Lakros",
    75: "Volejbal",
    76: "Tubing",
    77: "Wakesurfing",
    255: "Neplatný záznam",
}

#: Kompletní ``Activity.SubSport``.
#: ⚠️ Chodí **jen** z události ``onActivityCompleted`` — ve zpětné historii
#: ``UserProfile.UserActivity`` vůbec není (to pole tam neexistuje). U části
#: aktivit proto bude ``None`` a je to **normální stav, ne chyba**.
SUB_SPORT_LABELS: Dict[int, str] = {
    0: "obecné",
    1: "běžecký pás",
    2: "ulice",
    3: "terén",
    4: "dráha",
    5: "spinning",
    6: "uvnitř",
    7: "silnice",
    8: "hory",
    9: "sjezd",
    10: "lehokolo",
    11: "cyklokros",
    12: "handbike",
    13: "dráhová cyklistika",
    14: "veslařský trenažér",
    15: "eliptical",
    16: "schodový trenažér",
    17: "bazén",
    18: "otevřená voda",
    19: "protahování",
    20: "silový trénink",
    21: "rozcvička",
    22: "zápas",
    23: "cvičení",
    24: "výzva",
    25: "lyžování uvnitř",
    26: "kardio",
    27: "chůze uvnitř",
    28: "elektrokolo — kondice",
    29: "BMX",
    30: "volná chůze",
    31: "svižná chůze",
    32: "přechod kolo→běh",
    33: "přechod běh→kolo",
    34: "přechod plavání→kolo",
    35: "čtyřkolka",
    36: "motokros",
    37: "skialp",
    38: "sjezdovka",
    39: "dron",
    40: "wingsuit",
    41: "divoká voda",
    42: "bruslení na lyžích",
    43: "jóga",
    44: "pilates",
    45: "běh uvnitř",
    46: "gravel",
    47: "elektrokolo — hory",
    48: "dojíždění",
    49: "smíšený povrch",
    50: "navigace",
    51: "sledování trasy",
    52: "mapa",
    53: "potápění (1 směs)",
    54: "potápění (více směsí)",
    55: "potápění (gauge)",
    56: "freediving",
    57: "lov na nádech",
    58: "virtuální",
    59: "překážkový běh",
    60: "asistence",
    61: "detekovaná nehoda",
    62: "dechové cvičení",
    63: "potápění CCR",
    64: "výpočet plochy",
    65: "závod plachetnic",
    66: "expedice",
    67: "ultra",
    68: "lezení uvnitř",
    69: "bouldering",
    70: "HIIT",
    71: "grinding uvnitř",
    72: "lov se psy",
    73: "AMRAP",
    74: "EMOM",
    75: "Tabata",
    76: "detekovaný pád",
    77: "esport",
    78: "triatlon",
    79: "duatlon",
    80: "brick",
    81: "swimrun",
    82: "adventure race",
    83: "trucker workout",
    84: "pickleball",
    85: "padel",
    86: "vozík uvnitř — chůze",
    87: "vozík uvnitř — běh",
    88: "handbike uvnitř",
    89: "kotva",
    90: "hřiště",
    91: "led",
    92: "ultimate",
    93: "plošina",
    94: "squash",
    95: "badminton",
    96: "racketball",
    97: "stolní tenis",
    255: "neplatný",
}


def sport_label(sport: Optional[int], sub_sport: Optional[int] = None) -> str:
    """Čitelný název aktivity, ``„Běh — terén"``.

    ⚠️ **Nikdy nevyhazuje výjimku a nikdy nevrací prázdný řetězec.**
    Neznámé číslo → ``„Aktivita (kód 63)"``. Neznámý subsport se prostě
    vynechá (základní sport je pořád použitelná informace).
    ``sport is None`` (v DB nemůže nastat, sloupec je NOT NULL — ale sekce
    reportu si vozí i ručně sestavené záznamy v testech) → „Neznámá aktivita".
    """
    if sport is None:
        return "Neznámá aktivita"
    try:
        code = int(sport)
    except (TypeError, ValueError):
        # Radši čitelná nula než pád reportu na cizím typu z DB/JSONu.
        return "Neznámá aktivita"
    base = SPORT_LABELS.get(code) or f"Aktivita (kód {code})"
    if sub_sport is not None:
        try:
            detail = SUB_SPORT_LABELS.get(int(sub_sport))
        except (TypeError, ValueError):
            detail = None
        # ⚠️ „obecné" / „neplatný" nesou nulovou informaci — do reportu
        #    přidávají jen šum („Běh — obecné").
        if detail and int(sub_sport) not in (0, 255):
            return f"{base} — {detail}"
    return base


# ═══════════════════════════════════════════════════════════════════════════
#  2. ⭐ Typ zátěže — klinické jádro
# ═══════════════════════════════════════════════════════════════════════════
#
# PROČ: aerobní a anaerobní zátěž mají na glykémii **opačný** vliv.
#   * Aerobní (běh, kolo, plavání, chůze) — svaly berou glukózu nezávisle na
#     inzulínu, glykémie během zátěže typicky **klesá** a citlivost na inzulín
#     zůstává zvýšená ještě hodiny potom (odtud pozdní hypoglykémie).
#   * Anaerobní (silový trénink, sprinty, HIIT, box) — katecholaminy
#     a glukagon vyplaví glukózu z jater a glykémie během zátěže často
#     **stoupá**, i když člověk nic nesnědl.
#   * Smíšená (týmové a raketové sporty) — obojí v jednom tréninku.
#   * Klidová (jóga, meditace, řízení, rybaření) — bez podstatného
#     metabolického dopadu; je tu proto, aby nám neznečistila první dvě.
#
# ⚠️⚠️ TOHLE JE HRUBÉ ZJEDNODUŠENÍ. Napsat to nahlas patří k věci:
#   1. **Intenzita rozhoduje víc než druh sportu.** Vyjížďka na kole
#      a intervalový trénink na tomtéž kole mají opačný efekt a Garmin je
#      pošle pod stejným ``sport = 2``.
#   2. Sport 10 (TRAINING) je na hodinkách sběrný koš — bez ``sub_sport``
#      z toho nepoznáme posilovnu od kruhového tréninku.
#   3. Klasifikace **nezná délku ani tep**. Desetiminutová a dvouhodinová
#      procházka dostanou stejnou nálepku.
#
# ⛔ SLOUŽÍ K ŘAZENÍ DAT, NIKDY SAMA O SOBĚ K ÚPRAVĚ DÁVKY INZULÍNU.

LOAD_AEROBIC = "aerobic"
LOAD_ANAEROBIC = "anaerobic"
LOAD_MIXED = "mixed"
LOAD_REST = "rest"
#: Neznámý nebo neurčitelný kód. **Není to chyba** — je to poctivé „nevíme".
LOAD_UNKNOWN = "unknown"

LOAD_LABELS: Dict[str, str] = {
    LOAD_AEROBIC: "aerobní",
    LOAD_ANAEROBIC: "anaerobní",
    LOAD_MIXED: "smíšená",
    LOAD_REST: "klidová",
    LOAD_UNKNOWN: "neurčeno",
}

#: Jak zátěž typicky působí na glykémii. Jen popis do legendy reportu —
#: ⛔ žádné číslo, žádný koeficient, nic, co by šlo dosadit do vzorce.
LOAD_GLUCOSE_HINT: Dict[str, str] = {
    LOAD_AEROBIC: "typicky snižuje glykémii, i hodiny po skončení",
    LOAD_ANAEROBIC: "typicky glykémii krátkodobě zvyšuje",
    LOAD_MIXED: "obojí v jednom tréninku, směr se předem odhadnout nedá",
    LOAD_REST: "bez podstatného metabolického dopadu",
    LOAD_UNKNOWN: "typ zátěže neznáme",
}

#: ``Activity.Sport`` → typ zátěže. Co v mapě není, je ``LOAD_UNKNOWN``.
SPORT_LOAD: Dict[int, str] = {
    0: LOAD_UNKNOWN,        # GENERIC — sběrný koš, hádat by bylo horší než mlčet
    1: LOAD_AEROBIC,        # RUNNING
    2: LOAD_AEROBIC,        # CYCLING  ⚠️ intervaly na kole jsou anaerobní; nepoznáme
    3: LOAD_REST,           # TRANSITION (triatlonový depot)
    4: LOAD_MIXED,          # FITNESS_EQUIPMENT — běžecký pás i činky pod jedním číslem
    5: LOAD_AEROBIC,        # SWIMMING
    6: LOAD_MIXED,          # BASKETBALL
    7: LOAD_MIXED,          # SOCCER
    8: LOAD_MIXED,          # TENNIS
    9: LOAD_MIXED,          # AMERICAN_FOOTBALL
    10: LOAD_MIXED,         # TRAINING — bez sub_sportu se posilovna nepozná
    11: LOAD_AEROBIC,       # WALKING
    12: LOAD_AEROBIC,       # CROSS_COUNTRY_SKIING
    13: LOAD_MIXED,         # ALPINE_SKIING — krátké intenzivní sjezdy + odpočinek na vleku
    14: LOAD_MIXED,         # SNOWBOARDING
    15: LOAD_AEROBIC,       # ROWING
    16: LOAD_AEROBIC,       # MOUNTAINEERING
    17: LOAD_AEROBIC,       # HIKING
    18: LOAD_MIXED,         # MULTISPORT
    19: LOAD_AEROBIC,       # PADDLING
    20: LOAD_REST,          # FLYING
    21: LOAD_AEROBIC,       # E_BIKING — nižší intenzita, pořád vytrvalostní
    22: LOAD_REST,          # MOTORCYCLING
    23: LOAD_REST,          # BOATING
    24: LOAD_REST,          # DRIVING
    25: LOAD_AEROBIC,       # GOLF — několik hodin chůze; u DM1 glykémii prokazatelně sráží
    26: LOAD_REST,          # HANG_GLIDING
    27: LOAD_MIXED,         # HORSEBACK_RIDING
    28: LOAD_REST,          # HUNTING
    29: LOAD_REST,          # FISHING
    30: LOAD_AEROBIC,       # INLINE_SKATING
    31: LOAD_ANAEROBIC,     # ROCK_CLIMBING
    32: LOAD_REST,          # SAILING
    33: LOAD_AEROBIC,       # ICE_SKATING
    34: LOAD_REST,          # SKY_DIVING
    35: LOAD_AEROBIC,       # SNOWSHOEING
    36: LOAD_REST,          # SNOWMOBILING
    37: LOAD_AEROBIC,       # STAND_UP_PADDLEBOARDING
    38: LOAD_MIXED,         # SURFING
    39: LOAD_MIXED,         # WAKEBOARDING
    40: LOAD_MIXED,         # WATER_SKIING
    41: LOAD_AEROBIC,       # KAYAKING
    42: LOAD_MIXED,         # RAFTING
    43: LOAD_MIXED,         # WINDSURFING
    44: LOAD_MIXED,         # KITESURFING
    45: LOAD_UNKNOWN,       # TACTICAL — může být cokoli
    46: LOAD_REST,          # JUMPMASTER
    47: LOAD_ANAEROBIC,     # BOXING
    48: LOAD_AEROBIC,       # FLOOR_CLIMBING (výstup po schodech)
    49: LOAD_MIXED,         # BASEBALL
    50: LOAD_MIXED,         # SOFTBALL_FAST_PITCH
    51: LOAD_MIXED,         # SOFTBALL_SLOW_PITCH
    56: LOAD_REST,          # SHOOTING
    57: LOAD_REST,          # AUTO_RACING
    58: LOAD_MIXED,         # WINTER_SPORT
    59: LOAD_UNKNOWN,       # GRINDING
    60: LOAD_REST,          # HEALTH_MONITORING — vůbec to není trénink
    61: LOAD_UNKNOWN,       # MARINE
    62: LOAD_ANAEROBIC,     # HIIT
    63: LOAD_REST,          # VIDEO_GAMING
    64: LOAD_MIXED,         # RACKET
    65: LOAD_AEROBIC,       # WHEELCHAIR_PUSH_WALK
    66: LOAD_AEROBIC,       # WHEELCHAIR_PUSH_RUN
    67: LOAD_REST,          # MEDITATION
    68: LOAD_UNKNOWN,       # PARA_SPORT — zastřešující kategorie
    69: LOAD_AEROBIC,       # DISC_GOLF — opět hlavně chůze
    70: LOAD_MIXED,         # TEAM_SPORT
    71: LOAD_MIXED,         # CRICKET
    72: LOAD_MIXED,         # RUGBY
    73: LOAD_MIXED,         # HOCKEY
    74: LOAD_MIXED,         # LACROSSE
    75: LOAD_MIXED,         # VOLLEYBALL
    76: LOAD_REST,          # WATER_TUBING
    77: LOAD_MIXED,         # WAKESURFING
    255: LOAD_UNKNOWN,      # INVALID
}

#: ``Activity.SubSport`` → typ zátěže, **přebíjí** sport.
#: Jsou tu jen ty subsporty, které klasifikaci opravdu **otáčejí** — jinak by
#: se mapa jen zdvojila. Klíčový případ: ``sport=10 (TRAINING)`` +
#: ``sub_sport=20 (STRENGTH_TRAINING)`` = posilovna → anaerobní, ne smíšená.
#: A obráceně ``sport=2 (CYCLING)`` + ``sub_sport=70 (HIIT)`` = intervaly na
#: kole → anaerobní, ne aerobní.
SUB_SPORT_LOAD: Dict[int, str] = {
    5: LOAD_AEROBIC,        # SPIN
    6: LOAD_AEROBIC,        # INDOOR_CYCLING
    14: LOAD_AEROBIC,       # INDOOR_ROWING
    15: LOAD_AEROBIC,       # ELLIPTICAL
    16: LOAD_AEROBIC,       # STAIR_CLIMBING
    19: LOAD_REST,          # FLEXIBILITY_TRAINING
    20: LOAD_ANAEROBIC,     # STRENGTH_TRAINING  ⭐ hlavní důvod téhle mapy
    26: LOAD_AEROBIC,       # CARDIO_TRAINING
    30: LOAD_AEROBIC,       # CASUAL_WALKING
    31: LOAD_AEROBIC,       # SPEED_WALKING
    43: LOAD_REST,          # YOGA
    44: LOAD_REST,          # PILATES
    45: LOAD_AEROBIC,       # INDOOR_RUNNING
    59: LOAD_MIXED,         # OBSTACLE (překážkový běh)
    62: LOAD_REST,          # BREATHING
    67: LOAD_AEROBIC,       # ULTRA
    68: LOAD_ANAEROBIC,     # INDOOR_CLIMBING
    69: LOAD_ANAEROBIC,     # BOULDERING
    70: LOAD_ANAEROBIC,     # HIIT  ⭐ otáčí i kolo/běh
    73: LOAD_ANAEROBIC,     # AMRAP
    74: LOAD_ANAEROBIC,     # EMOM
    75: LOAD_ANAEROBIC,     # TABATA
    77: LOAD_REST,          # ESPORT
    78: LOAD_AEROBIC,       # TRIATHLON
    79: LOAD_AEROBIC,       # DUATHLON
    80: LOAD_AEROBIC,       # BRICK
    81: LOAD_AEROBIC,       # SWIM_RUN
    82: LOAD_AEROBIC,       # ADVENTURE_RACE
    84: LOAD_MIXED,         # PICKLEBALL
    85: LOAD_MIXED,         # PADEL
    94: LOAD_MIXED,         # SQUASH
    95: LOAD_MIXED,         # BADMINTON
    96: LOAD_MIXED,         # RACQUETBALL
    97: LOAD_MIXED,         # TABLE_TENNIS
}


def load_type(sport: Optional[int], sub_sport: Optional[int] = None) -> str:
    """Hrubé zařazení podle typu zátěže. Vždy vrátí jednu z ``LOAD_*`` hodnot.

    ``sub_sport`` **přebíjí** ``sport`` — je konkrétnější a je to jediné, čím
    se pozná posilovna (``TRAINING`` + ``STRENGTH_TRAINING``) od kruhového
    tréninku, nebo intervaly na kole od vyjížďky.

    ⚠️ Nikdy nevyhazuje výjimku: neznámé číslo → ``LOAD_UNKNOWN``.
    ⛔ Výsledek nesmí sám o sobě ovlivnit výpočet dávky inzulínu.
    """
    if sub_sport is not None:
        try:
            override = SUB_SPORT_LOAD.get(int(sub_sport))
        except (TypeError, ValueError):
            override = None
        if override:
            return override
    if sport is None:
        return LOAD_UNKNOWN
    try:
        return SPORT_LOAD.get(int(sport), LOAD_UNKNOWN)
    except (TypeError, ValueError):
        return LOAD_UNKNOWN


def load_label(load: Optional[str]) -> str:
    """České jméno typu zátěže; neznámý klíč → „neurčeno" (nikdy prázdno)."""
    return LOAD_LABELS.get(load or "", LOAD_LABELS[LOAD_UNKNOWN])
