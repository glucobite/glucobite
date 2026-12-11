"""⭐ U2-1 C (7. 10. 2026): PROČ se dávka „Z historie" nenabízí — jen počty.

PROČ
----
Majitel se ptal „Přepočet jídel, aby se nabízela — běží to?". Přepočet běží,
ale appka neřekla, proč se historie u jídla přesto nenabízí (DK11). Historie
je předvybraná až od ``MIDI_PREDVYBER_MIN_PODANI`` (3) úspěšně vyhodnocených
podání s VLASTNÍ dávkou; jídlo pod tím prahem má protokoly, které „propadly"
z různých důvodů (čeká na vyhodnocení, nelze posoudit — mezera CGM,
neúspěch, sdílený bolus, bez vlastní dávky, jiná skupina aktivního inzulinu).

⛔ CO SE NEMĚNÍ
---------------
* Výpočet dávky, návrh, prahy ani pravidla úspěchu protokolu — tahle funkce
  se volá v routeru AŽ PO hotovém návrhu (``suggest_dose``) a jen PŘIDÁ nové
  pole ``historie_nabidka`` do odpovědi. Žádné existující pole nečte kromě
  ``midi_count`` / ``midi_suggestion`` / ``breakdown.guardrails_applied``
  (jen aby věděla, zda se historie v tomhle návrhu vůbec vyhodnocovala) a
  žádné nemění.
* ``meal_protocol_service`` ani zmrazené měření (B+, ``historie_rozpad``,
  ``build_protocol``, dotazy 8 a 10) se nemění; odsud se jen ČTOU dvě čisté
  pomocné funkce (``davky_k_jidlu``, ``jen_nejnovejsi_protokol_jidla``), aby
  počty seděly se stejnými daty, ze kterých počítá návrh.
* Jen čtení (jeden SELECT), žádný zápis, žádná migrace.

ŠKATULKY (každý protokol jídla právě jednou, v tomhle pořadí)
--------------------------------------------------------------
``ceka_na_vyhodnoceni`` (``outcome_evaluated`` není True) →
``nelze_posoudit`` (vyhodnoceno, ``success`` NULL — typicky mezera CGM) →
``neuspech`` (``success`` False) → ``sdileny_bolus`` (úspěch, jedna dávka na
víc jídel) → ``bez_vlastni_davky`` (úspěch, ale žádná dávka ``this_meal``) →
``pouzitelna`` (úspěch + vlastní dávka = „podání" stejně jako v návrhu).
Z použitelných návrh bere se sacharidy jen ty ze stejné skupiny aktivního
inzulinu (M312b) — rozdíl proti ``midi_count`` návrhu = ``jina_skupina_iob``.
"""
from __future__ import annotations

from typing import Any, Iterable, Optional

#: Strop historie v návrhu (``_MIDI_MAX_PROTOKOLU`` v ``suggest_dose``) — nad
#: ním rozdíl „použitelná − započtená" neznamená jinou skupinu IOB.
_STROP_HISTORIE = 30

#: Guardraily, u kterých návrh historii jídla OPRAVDU vyhodnotil a
#: ``midi_count`` je počet započtených podání (krátké odpovědi bez
#: ``midi_suggestion``).
_GUARDRAILY_S_HISTORII = ("G7_insufficient_data", "G12_meal_dose_vs_history")


def roztrid_protokoly(protokoly: Iterable[Any]) -> dict[str, int]:
    """Čistá funkce: rozdělí protokoly jídla do škatulek (viz modul).

    ``protokoly`` = objekty / řádky s atributy ``outcome_evaluated``,
    ``success``, ``shared_bolus`` a ``actions``.
    """
    from services.meal_protocol_service import davky_k_jidlu

    pocty = {
        "celkem": 0,
        "ceka_na_vyhodnoceni": 0,
        "nelze_posoudit": 0,
        "neuspech": 0,
        "uspech": 0,
        "sdileny_bolus": 0,
        "bez_vlastni_davky": 0,
        "pouzitelna": 0,
    }
    for p in protokoly:
        pocty["celkem"] += 1
        if getattr(p, "outcome_evaluated", None) is not True:
            pocty["ceka_na_vyhodnoceni"] += 1
            continue
        uspech = getattr(p, "success", None)
        if uspech is None:
            pocty["nelze_posoudit"] += 1
            continue
        if not uspech:
            pocty["neuspech"] += 1
            continue
        pocty["uspech"] += 1
        if getattr(p, "shared_bolus", None):
            pocty["sdileny_bolus"] += 1
        elif not davky_k_jidlu(p):
            pocty["bez_vlastni_davky"] += 1
        else:
            pocty["pouzitelna"] += 1
    return pocty


def zapocteno_v_navrhu(navrh: dict) -> Optional[int]:
    """Kolik podání návrh opravdu započítal (``midi_count``), ale JEN když
    se historie v tomhle návrhu vyhodnocovala. Jinak ``None`` — návrh skončil
    dřív z jiného důvodu (porce, smíšený inzulin…) a ten říká jeho ``message``.
    """
    if not isinstance(navrh, dict):
        return None
    n = navrh.get("midi_count")
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return None
    if "midi_suggestion" in navrh:  # plná odpověď — historie prošla celá
        return n
    gr = (navrh.get("breakdown") or {}).get("guardrails_applied") or []
    if any(g in gr for g in _GUARDRAILY_S_HISTORII):
        return n
    return None


def sestav_pole(
    pocty: Optional[dict[str, int]],
    *,
    meal_id: int,
    zapocteno: Optional[int],
    min_podani: int,
) -> dict:
    """Čistá funkce: hodnota pole ``historie_nabidka`` do odpovědi ``/suggest``."""
    meal_id_chybi = not meal_id or meal_id <= 0
    p = dict(pocty or roztrid_protokoly([]))
    jina: Optional[int] = None
    if zapocteno is not None and zapocteno < _STROP_HISTORIE:
        jina = max(0, p["pouzitelna"] - zapocteno)
    return {
        "min_podani": min_podani,
        "meal_id_chybi": meal_id_chybi,
        **p,
        "zapocteno": zapocteno,
        "jina_skupina_iob": jina,
        "nabizi_se": (zapocteno >= min_podani) if zapocteno is not None else None,
    }


async def historie_nabidka(
    db,
    *,
    user_id: int,
    meal_id: int,
    navrh: dict,
    min_podani: int,
) -> dict:
    """Pole ``historie_nabidka`` pro hotový návrh. Jeden SELECT, jen čtení.

    Bez ``meal_id`` (jídlo nemá serverové id) se DB nečte vůbec.
    """
    zapocteno = zapocteno_v_navrhu(navrh)
    if not meal_id or meal_id <= 0:
        return sestav_pole(None, meal_id=meal_id, zapocteno=zapocteno,
                           min_podani=min_podani)

    from sqlalchemy import select

    from models.meal_protocol import MealProtocol
    from services.meal_protocol_service import jen_nejnovejsi_protokol_jidla

    r = await db.execute(
        select(
            MealProtocol.outcome_evaluated,
            MealProtocol.success,
            MealProtocol.shared_bolus,
            MealProtocol.actions,
        ).where(
            MealProtocol.user_id == user_id,
            MealProtocol.meal_id == meal_id,
            jen_nejnovejsi_protokol_jidla(),
        )
    )
    return sestav_pole(roztrid_protokoly(r.all()), meal_id=meal_id,
                       zapocteno=zapocteno, min_podani=min_podani)
