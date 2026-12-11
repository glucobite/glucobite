"""Pizza efekt (opožděné vstřebávání) — RUČNÍ ZADÁNÍ vs. MĚŘENÍ (2026-08-07).

PROČ TENHLE MODUL VZNIKL
------------------------
``detect_delayed_absorption`` (``services/meal_protocol_service.py``) uměl jen
jedno: spočítat druhý vzestup z historických protokolů. Vyžaduje **≥3
vyhodnocené protokoly na JEDNO ``meal_id``** a pak ≥50 % s druhým vzestupem
nebo druhou dávkou. Uživatel ale může mít pizzu rozepsanou do PĚTI katalogových
položek (jiná pizzerie = jiná velikost, jiná mouka, jiné těsto — a to je
správně, slučovat se to nemá). Data vypadají takhle:

    Pizza - pizza house              4 protokoly / 3 vyhodnocené / 1 s 2. dávkou
    Pizza - Postřižín - salamová     2 / 2 / 2
    Pizza - La Pastorela - quattro   1 / 1 / 1
    Pizza - Pizzeti                  1 / 1 / 0
    Pizza La Pastorela               1 / 1 / 1

Ani jedna položka na práh nedosáhne → **appka mlčí**. Dohromady by to přitom
vyšlo (8 vyhodnocených, 5 s druhou dávkou = 62 %), jenže sloučit do kategorie
NECHCEME. Zůstává per jídlo.

Uživatel to přitom **ví**: „mám pizzu zmáknutou a vím, že je to přesně po
hodině nutné kompenzovat znovu." U tohohle jídla je jeho tvrzení spolehlivější
než tři měření — a appka ho dosud neměla jak přijmout. Tenhle modul ho přijme.

⛔ TENHLE MODUL NEVSTUPUJE DO VÝPOČTU VÝŠE DÁVKY
------------------------------------------------
Bolus kalkulačka (``services/bolus_calculator_service.py``) je klinické
jádro projektu. Ručně zadaný příznak proto smí spustit
**PŘIPOMÍNKU** („tohle jídlo mívá druhý vzestup, zkontrolujte se") a smí určit
JEJÍ ČAS, ale **nikdy nesmí změnit počet jednotek**.

Technicky je to zajištěné tvarem dat, ne dobrým úmyslem:

* ``avg_second_dose`` (= kolik U na druhou dávku) se plní **výhradně
  z NAMĚŘENÝCH protokolů**. Ruční zadání nemá kam jednotky zapsat — pole pro ně
  v deklaraci NEEXISTUJE. Když uživatel jen řekne „má to druhý vzestup po
  hodině" a data ještě nedorostla, ``avg_second_dose`` zůstane ``None``
  a připomínka vyjde bez čísla („zkontrolujte se").

  ⭐ **2026-09-02:** to číslo se nově **přepočítává na zadanou porci** (stejně
  jako první dávka) — na výslovný pokyn majitele. ⛔ Tenhle modul se tím
  NEMĚNÍ: přepočet je celý v ``meal_protocol_service._normalize_second_dose``
  a stojí **jen na měření**, ⛔ ruční zadání do něj dál nemá jak vstoupit.
  ``measured.second_dose_basis`` říká, na čem výsledek stojí.
* ``suggested_dose`` z kalkulačky se počítá o stovky řádků výš a výsledek
  detekce se do něj **nikde nezapisuje** — pizza dict jde jen do odpovědi
  a do auditního záznamu ``bolus_suggestions``. Hlídá to test
  ``tests/test_delayed_absorption_2026_08.py::
  test_declaration_does_not_change_suggested_dose``.

SLOVNÍK — VĚDOMĚ TENTÝŽ JAKO U ``rescue_events.carbs_source``
--------------------------------------------------------------
``services/rescue_carbs.py`` už jednu takovou lekci obsahuje: *hodnota bez
kontextu lže*. Gram bez ``carbs_source`` nejde vyhodnotit, protože příjemce
neví, jestli ho uživatel opsal z obalu, nebo jestli ho appka dopočítala
z pseudojednotky. Přesně totéž platí o minutách u pizza efektu. Nový slovník
si proto nevymýšlím:

* ``declared`` — **od uživatele**. Odpovídá ``carbs_source='declared'``
  („uživatel POTVRDIL / zadal přímo"). Platí okamžitě, od prvního jídla.
* ``detected`` — **spočítala aplikace z naměřených dat** (CGM křivky
  + skutečné druhé dávky z protokolů).
* ``both``     — obojí existuje a **shoduje se** (jen ve VÝSLEDKU, na řádku
  jídla nikdy — řádek jídla má vždy právě jeden původ).

``meals.second_rise_source`` tedy nese původ ULOŽENÉ hodnoty a nabývá obou
hodnot doopravdy:

* ``declared`` — uživatel číslo napsal sám,
* ``detected`` — uživatel **přijal číslo, které appka naměřila** (tlačítko
  „přijmout naměřené" při rozporu). Není to kopie kvůli kopii: uloženou
  hodnotou je jídlo popsané i ve chvíli, kdy data později prořídnou, a zároveň
  je to auditní stopa toho, s čím uživatel souhlasil.

JAK SE RUČNÍ ZADÁNÍ A MĚŘENÍ „BAVÍ" (``reconcile``)
---------------------------------------------------
=====================  ==========================================  ============
stav                   co se stane                                 kdo rozhoduje
=====================  ==========================================  ============
``declared_only``      Platí uživatel. Appka funguje HNED, i když   uživatel
                       protokoly ještě nejsou (3 se nasbírají
                       třeba za měsíc). Jednotky nikdo nenavrhuje.
``detected_only``      Klasické chování, beze změny.                měření
``agreement``          Časy sedí (|Δ| ≤ 20 min). Appka to POTVRDÍ   shoda
                       („váš odhad sedí, měřím ~62 min") a smí
                       doplnit NAMĚŘENÉ jednotky.
``conflict_timing``    Obojí říká „ano", ale časy se rozcházejí     ⚠️ uživatel
                       o víc než 20 min. Platí dál UŽIVATELOVA
                       hodnota, appka jen HLÁSÍ rozdíl.
``conflict_presence``  Jeden říká „má", druhý „nemá".               ⚠️ uživatel
                       Platí dál UŽIVATELOVA hodnota.
``unknown``            Nic zadáno, nic naměřeno → transparence      —
                       řekne, KOLIK dat ještě chybí.
=====================  ==========================================  ============

⚠️ **Rozpor se NIKDY nepřepíše potichu.** Legitimní jsou obě vysvětlení: mohl
se změnit uživatelův zvyk (jiná porce, jiný čas jídla) NEBO pizzerie recepturu.
Ani jedno nedokáže server rozhodnout za člověka. Proto ``needs_user_decision``
a rozhodnutí zůstává na uživateli.

Aby appka rozpor neopakovala donekonečna, ukládá se ``second_rise_reviewed_*``
= naměřená hodnota, kterou už uživatel VIDĚL a rozhodl se ji nepřijmout. Dokud
se měření nepohne, ``needs_user_decision`` je ``False`` (stav je pořád vidět,
jen neotravuje). Jakmile se měření změní, ptá se znovu — protože to je nová
informace.

PROČ TOLERANCE 20 MINUT
-----------------------
Není to kulaté číslo od oka, ale součet tří známých nepřesností:

1. **Kadence CGM.** Libre/Dexcom dávají bod po 5 minutách a náš gap kontrakt
   toleruje mezery do 15 min (``services/cgm_data_contract.py``). Poloha
   druhého vrcholu je tedy sama o sobě přesná na ±1 vzorek.
2. **Odečet 15 min v detekci — jen u času z vrcholu.** Když se čas bere
   z druhého vrcholu křivky (člověk druhé dávky nemá), je
   ``suggested_notification_delay_min`` = ``median(druhý vrchol) − 15`` —
   připomínka má přijít PŘED vzestupem, ne na něm. Ta konstanta je
   v ``meal_protocol_service`` a míchá se do výsledku. ⭐ Od O103 B
   (V4-PIZZA, 26. 9. 2026) má přednost čas **z druhých dávek**, a ten se
   bere bez odečtu (člověk si dávku píchl už v „správnou" chvíli).
   Tolerance 20 min sedí dál — body 1 a 3 platí pro obě cesty.
3. **Člověk mluví v kulatých číslech.** „Po hodině" znamená 45–75 min, ne
   60,0. Kdyby byla tolerance užší, hlásil by se rozpor při každé shodě.

Užší tolerance = falešné rozpory (a uživatel si přestane všímat). Širší =
appka potvrdí i zjevný nesouhlas (30 vs. 90 min). 20 min je nejmenší hodnota,
která pokryje body 1–3 dohromady.

CO TENHLE MODUL VĚDOMĚ NEDĚLÁ
-----------------------------
* **Nesbírá pizza jídla do kategorie.** Majitel to odmítl a má pravdu —
  jiná pizzerie je jiné jídlo. Řešením je ruční zadání, ne slučování dat.
* **Nenavrhuje jednotky druhé dávky z ručního zadání.** Viz omezení výše.
* **Nepřepisuje uživatelovu hodnotu naměřenou.** Nikdy, ani při „drtivé"
  převaze dat. Jen se zeptá.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

# ── původ hodnoty ────────────────────────────────────────────────────────────
# Stejný jazyk jako `rescue_carbs.CARBS_SOURCE_*` (viz docstring modulu).
SOURCE_DECLARED = "declared"   # zadal uživatel
SOURCE_DETECTED = "detected"   # spočítala aplikace z naměřených dat
SOURCE_BOTH = "both"           # obojí a shodují se (jen ve VÝSLEDKU)

#: Co smí stát v ``meals.second_rise_source``. ``both`` tam být NESMÍ — řádek
#: jídla má vždy právě jeden původ; ``both`` je až závěr porovnání.
VALID_STORED_SOURCES = frozenset({SOURCE_DECLARED, SOURCE_DETECTED})

#: Co může vyjít z ``reconcile()`` jako ``source``.
VALID_EFFECTIVE_SOURCES = frozenset({SOURCE_DECLARED, SOURCE_DETECTED, SOURCE_BOTH})

# ── stavy „bavení se" ────────────────────────────────────────────────────────
STATUS_UNKNOWN = "unknown"
STATUS_DECLARED_ONLY = "declared_only"
STATUS_DETECTED_ONLY = "detected_only"
STATUS_AGREEMENT = "agreement"
STATUS_CONFLICT_TIMING = "conflict_timing"
STATUS_CONFLICT_PRESENCE = "conflict_presence"

#: Statusy, které znamenají „ruční zadání a měření si odporují".
CONFLICT_STATUSES = frozenset({STATUS_CONFLICT_TIMING, STATUS_CONFLICT_PRESENCE})

# ── konstanty detekce (zrcadlí `meal_protocol_service`) ──────────────────────
#: Kolik VYHODNOCENÝCH protokolů na jedno `meal_id` chce automatická detekce.
#: Drž v souladu s `meal_protocol_service._detect_from_protocols`.
MIN_PROTOCOLS_FOR_DETECTION = 3

#: Podíl protokolů s druhým vzestupem / druhou dávkou nutný pro detekci.
DETECTION_FREQUENCY_RATIO = 0.5

#: Shoda ručního zadání a měření. Zdůvodnění je v docstringu modulu.
AGREEMENT_TOLERANCE_MIN = 20

# ── meze ručně zadaného zpoždění ─────────────────────────────────────────────
# Dolní mez: pod 20 min už nejde o DRUHÝ vzestup, ale o první peak — takový
# údaj by vyrobil připomínku uprostřed normálního vzestupu po jídle.
# Horní mez: 300 min = konec okna, ve kterém protokol vůbec sleduje CGM
# (`detect` čte T+0…T+240) plus rezerva. Vyšší číslo by appka neuměla ověřit.
DECLARED_DELAY_MIN_MINUTES = 20
DECLARED_DELAY_MAX_MINUTES = 300


@dataclass(frozen=True)
class DeclaredSecondRise:
    """Co o jídle řekl UŽIVATEL (řádek ``meals.second_rise_*``).

    ``has_second_rise`` je tříhodnotové schválně:
      * ``True``  — „tohle jídlo má druhý vzestup"
      * ``False`` — „tohle jídlo ho NEMÁ" (vědomé popření, ne prázdno)
      * ``None``  — uživatel se nevyjádřil

    Rozdíl mezi ``False`` a ``None`` je podstatný: ``False`` je informace
    (a smí umlčet připomínku), ``None`` je nevědomost (a nesmí nic).
    """

    has_second_rise: Optional[bool] = None
    delay_min: Optional[int] = None
    source: Optional[str] = None
    declared_at: Optional[datetime] = None
    reviewed_delay_min: Optional[int] = None
    reviewed_at: Optional[datetime] = None

    @property
    def is_empty(self) -> bool:
        return self.has_second_rise is None


#: Prázdná deklarace — používej místo ``None``, ať volající nemusí větvit.
NO_DECLARATION = DeclaredSecondRise()


def clamp_declared_delay(delay_min: Optional[int]) -> Optional[int]:
    """Ořízne ručně zadané zpoždění do smysluplných mezí (``None`` projde).

    Vědomě ořezává místo aby vyhazovalo — validaci vstupu dělá schéma na
    hranici API; tohle je poslední pojistka pro data, která už v DB jsou
    (třeba z dřívější verze klienta).
    """
    if delay_min is None:
        return None
    return max(DECLARED_DELAY_MIN_MINUTES, min(int(delay_min), DECLARED_DELAY_MAX_MINUTES))


def protocols_needed(protocol_count: int) -> int:
    """Kolik dalších VYHODNOCENÝCH protokolů chybí do automatické detekce."""
    return max(0, MIN_PROTOCOLS_FOR_DETECTION - max(0, protocol_count))


def occurrences_needed_for_pattern(protocol_count: int) -> int:
    """Kolik protokolů s druhým vzestupem/dávkou je potřeba při daném počtu.

    ``detect`` používá `>= total * 0.5`, takže práh je horní celá část
    poloviny. U 3 protokolů to jsou 2, u 4 také 2, u 5 tři.
    """
    if protocol_count <= 0:
        return MIN_PROTOCOLS_FOR_DETECTION
    return max(1, math.ceil(protocol_count * DETECTION_FREQUENCY_RATIO))


def reconcile(*, measured: Optional[dict], declared: Optional[DeclaredSecondRise]) -> dict:
    """Spojí MĚŘENÍ a RUČNÍ ZADÁNÍ do jednoho pohledu („bavení se").

    ``measured`` je výstup ``meal_protocol_service._detect_from_protocols``
    (nebo cokoliv s podmnožinou jeho klíčů — testy si ho mockují na
    ``{"detected": False}``, takže se čte výhradně přes ``.get()``).

    Výsledek je **nadmnožinou** ``measured``: všechny původní klíče zůstávají
    se stejným významem, ``detected`` a ``suggested_notification_delay_min``
    se ale stávají VÝSLEDNÝMI hodnotami (viz tabulka v docstringu modulu).

    ⛔ ``avg_second_dose`` se NIKDY nedoplňuje z deklarace — jednotky smí
    pocházet jen z měření. Viz omezení v docstringu modulu.
    """
    measured = dict(measured or {})
    declared = declared or NO_DECLARATION

    detected_flag = bool(measured.get("detected"))
    detected_delay = measured.get("suggested_notification_delay_min")
    detected_rise_time = measured.get("avg_second_rise_time_min")

    declared_flag = declared.has_second_rise
    declared_delay = clamp_declared_delay(declared.delay_min)

    # ── stav + výsledná hodnota ──────────────────────────────────────────────
    if declared_flag is None:
        status = STATUS_DETECTED_ONLY if detected_flag else STATUS_UNKNOWN
        effective_flag = detected_flag
        effective_delay = detected_delay
        source = SOURCE_DETECTED if detected_flag else None
    else:
        # Uživatel se vyjádřil → jeho hodnota platí, ať data říkají cokoliv.
        effective_flag = declared_flag
        effective_delay = declared_delay if declared_flag else None
        source = declared.source or SOURCE_DECLARED

        if declared_flag != detected_flag:
            # Jeden říká „má", druhý „nemá". Když měření ještě nic neví
            # (nedost dat), NENÍ to rozpor — jen ještě nedorostlo.
            if not detected_flag and not _measurement_has_verdict(measured):
                status = STATUS_DECLARED_ONLY
            else:
                status = STATUS_CONFLICT_PRESENCE
        elif not declared_flag:
            # Oba říkají „nemá" → shoda v negativu.
            status = STATUS_AGREEMENT
            source = SOURCE_BOTH
        elif declared_delay is None or detected_delay is None:
            # Oba říkají „má", ale nemáme co porovnat (chybí čas).
            status = STATUS_AGREEMENT
            source = SOURCE_BOTH
        elif abs(declared_delay - detected_delay) <= AGREEMENT_TOLERANCE_MIN:
            status = STATUS_AGREEMENT
            source = SOURCE_BOTH
        else:
            status = STATUS_CONFLICT_TIMING

    # ── potřebuje to rozhodnutí uživatele? ───────────────────────────────────
    # Ptáme se jen na to, co uživatel ještě NEVIDĚL. `reviewed_delay_min` je
    # naměřená hodnota, kterou už jednou odmítl — dokud se měření nepohne,
    # mlčíme (stav je pořád vidět v detailu jídla, jen neotravuje).
    if status in CONFLICT_STATUSES:
        needs_decision = declared.reviewed_delay_min != _review_key(
            detected_flag, detected_delay
        )
    else:
        needs_decision = False

    protocol_count = int(measured.get("protocol_count") or 0)
    with_second_dose = int(measured.get("protocols_with_second_dose") or 0)

    result = dict(measured)
    result.update(
        {
            # ── VÝSLEDEK (co appka udělá) ────────────────────────────────────
            "detected": effective_flag,
            "suggested_notification_delay_min": effective_delay,
            "source": source,
            "status": status,
            "needs_user_decision": needs_decision,
            # ── co řekl UŽIVATEL ─────────────────────────────────────────────
            "declared": {
                "has_second_rise": declared_flag,
                "delay_min": declared_delay,
                "source": declared.source,
                "declared_at": (
                    declared.declared_at.isoformat() if declared.declared_at else None
                ),
            } if not declared.is_empty else None,
            # ── co naměřila APLIKACE (nedotčené, i když neplatí) ─────────────
            "measured": {
                "detected": detected_flag,
                "delay_min": detected_delay,
                "second_rise_time_min": detected_rise_time,
                "avg_second_dose": measured.get("avg_second_dose"),
                "frequency": measured.get("frequency"),
                "reason": measured.get("reason"),
                # 2026-09-02: NA ČEM to číslo stojí. ⛔ Číslo jednotek bez
                # kontextu lže (tatáž lekce jako `rescue_events.carbs_source`):
                # „3 U" spočítané pro jinou porci a „3 U" pro tuhle porci
                # nejsou zaměnitelná tvrzení. Význam hodnot viz
                # `meal_protocol_service._normalize_second_dose`.
                "second_dose_basis": measured.get("second_dose_basis"),
                "avg_second_dose_per_portion": measured.get(
                    "avg_second_dose_per_portion"),
                "second_dose_portion_multiplier": measured.get(
                    "second_dose_portion_multiplier"),
                "second_dose_measured_portion_range": measured.get(
                    "second_dose_measured_portion_range"),
                "second_dose_sample_count": measured.get(
                    "second_dose_sample_count"),
            },
            # ── PRŮHLEDNOST: proč appka (ne)mluví ────────────────────────────
            "transparency": {
                "protocol_count": protocol_count,
                "protocols_with_second_dose": with_second_dose,
                "protocols_needed": protocols_needed(protocol_count),
                "occurrences_needed": occurrences_needed_for_pattern(protocol_count),
                "min_protocols": MIN_PROTOCOLS_FOR_DETECTION,
                "reason": measured.get("reason"),
            },
            # ⛔ Odkud smí pocházet POČET JEDNOTEK druhé dávky. Vždy a jen
            # měření — ruční zadání jednotky nemá kde vzít (a nemá je mít).
            "second_dose_source": (
                SOURCE_DETECTED if measured.get("avg_second_dose") is not None else None
            ),
        }
    )
    return result


def _measurement_has_verdict(measured: dict) -> bool:
    """Má měření dost dat na to, aby jeho „ne" znamenalo „ne"?

    Pod ``MIN_PROTOCOLS_FOR_DETECTION`` protokolů detekce vůbec neběží —
    její ``detected=False`` je tedy „nevím", ne „nemá". Rozpor by z toho
    dělat nešlo (a přesně tahle záměna je důvod, proč appka majiteli mlčela).
    """
    return int(measured.get("protocol_count") or 0) >= MIN_PROTOCOLS_FOR_DETECTION


def _review_key(detected_flag: bool, detected_delay: Optional[int]) -> int:
    """Jedno číslo, které identifikuje NAMĚŘENÝ stav pro účely „už jsem viděl".

    Záporná hodnota = měření říká „nemá druhý vzestup" (aby šlo odlišit od
    zpoždění 0). ``-1`` je tedy „viděl jsem, že appka nic nenašla".
    """
    if not detected_flag:
        return -1
    return int(detected_delay) if detected_delay is not None else -2


def review_key_for(measured: Optional[dict]) -> int:
    """Hodnota do ``meals.second_rise_reviewed_delay_min`` při „nechávám svoje"."""
    measured = measured or {}
    return _review_key(
        bool(measured.get("detected")),
        measured.get("suggested_notification_delay_min"),
    )
