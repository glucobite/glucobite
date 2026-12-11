"""AUDIT-FIX 2026-06 2.3: Kanonicke mnoziny typu inzulinu + sdileny TDD vypocet.

Jediny zdroj pravdy pro filtrovani `insulin_doses.insulin_type` napric
backendem. Drive mel kazdy konzument vlastni seznam:
  - report TDD:    rapid + (long, slow)
  - graf daily_tdd: VSECHNY typy bez filtru (vc. "mixed" a volneho textu)
  - IOB service:   {rapid, novorapid, humalog, apidra, fiasp, lispro, aspart}
  - meal_auc:      (rapid, novorapid, humalog, fiasp)
→ tri ruzne hodnoty TDD v jednom reportu a nekonzistentni IOB/AUC parovani.

Hodnoty v DB se NEPREJMENOVAVAJI — tohle je jen sdileny filtr.
"""
from datetime import date, timedelta

from utils.time_utils import PRAGUE_TZ

# Rychle (bolusove) inzuliny — zapocitavaji se do IOB a bolusove casti TDD.
# Mnozina prevzata 1:1 z services/iob_service.py (tam byla definovana lokalne).
RAPID_TYPES = frozenset(
    {"rapid", "novorapid", "humalog", "apidra", "fiasp", "lispro", "aspart"}
)

# Bazalni (dlouhodobe) inzuliny — bazalni cast TDD.
# Prevzato z report TDD filtru ("long", "slow").
BASAL_TYPES = frozenset({"long", "slow"})

# GB-003: premix cannot be split safely into rapid/basal components without a
# validated product-specific model, but the full delivered amount still counts
# toward total daily insulin exposure.
MIXED_TYPES = frozenset({"mixed"})

# Typy zapocitavane do TDD (Total Daily Dose). Mixed se pocita celou podanou
# davkou; pouze jeho rozpad na rapid/basal zustava umyslne neznamy.
TDD_TYPES = RAPID_TYPES | BASAL_TYPES | MIXED_TYPES


def is_rapid_type(insulin_type) -> bool:
    """True pokud typ patri mezi rychle inzuliny (case-insensitive)."""
    return bool(insulin_type) and insulin_type.lower() in RAPID_TYPES


def is_basal_type(insulin_type) -> bool:
    """True pokud typ patri mezi bazalni inzuliny (case-insensitive)."""
    return bool(insulin_type) and insulin_type.lower() in BASAL_TYPES


def is_tdd_type(insulin_type) -> bool:
    """True pokud se typ zapocitava do TDD (case-insensitive)."""
    return bool(insulin_type) and insulin_type.lower() in TDD_TYPES


def daily_tdd_local(doses, tz=None) -> dict:
    """AUDIT-FIX 2026-06 2.3: JEDEN sdileny vypocet dennich TDD hodnot.

    - filtruje na TDD_TYPES (rapid + bazal + mixed),
    - seskupuje per LOKALNI kalendarni den — drive per UTC datum, takze
      davky 00:00-02:00 padaly do predchoziho dne,
    - vraci {date: tdd_units} serazene podle data.

    P-04 (2026-07): volitelny `tz` (ZoneInfo) = per-user zona pro bucketovani
    dni (resolve_user_timezone / report tz). None = Europe/Prague → vsichni
    stavajici volajici BEZE ZMENY.

    `doses`: iterable objektu/Row s atributy .timestamp (aware datetime),
    .amount a .insulin_type.
    """
    _tz = tz if tz is not None else PRAGUE_TZ
    out: dict[date, float] = {}
    for d in doses:
        if not is_tdd_type(getattr(d, "insulin_type", None)):
            continue
        ts = d.timestamp
        if ts is None:
            continue
        if ts.tzinfo is not None:
            local_day = ts.astimezone(_tz).date()
        else:
            # Naivni timestamp — bereme jak je (DB sloupce jsou
            # DateTime(timezone=True), tohle je jen pojistka).
            local_day = ts.date()
        out[local_day] = out.get(local_day, 0.0) + float(d.amount)
    return {k: round(v, 1) for k, v in sorted(out.items())}


def daily_sum_local(doses, type_filter, tz=None) -> dict:
    """Denni sumy IU seskupene per LOKALNI den, filtrovane predikatem
    `type_filter` nad insulin_type (napr. is_rapid_type / is_basal_type).

    Stejna logika jako daily_tdd_local (lokalni den, round na 1 des. misto), ale
    s libovolnym filtrem misto pevneho is_tdd_type — pouziti: rozpad denni
    spotreby na KRATKY (rapid) vs DLOUHY (basal) inzulin pro odhad zasob (napojeni
    „vydrzi X dni" na spotrebu daneho typu). Existujici daily_tdd_local zustava beze zmeny.

    P-04 (2026-07): volitelny `tz` (ZoneInfo) = per-user zona; None =
    Europe/Prague (stavajici volajici beze zmeny).

    `doses`: iterable objektu/Row s atributy .timestamp (aware datetime),
    .amount a .insulin_type.
    """
    _tz = tz if tz is not None else PRAGUE_TZ
    out: dict[date, float] = {}
    for d in doses:
        if not type_filter(getattr(d, "insulin_type", None)):
            continue
        ts = d.timestamp
        if ts is None:
            continue
        if ts.tzinfo is not None:
            local_day = ts.astimezone(_tz).date()
        else:
            local_day = ts.date()
        out[local_day] = out.get(local_day, 0.0) + float(d.amount)
    return {k: round(v, 1) for k, v in sorted(out.items())}


def uzavrene_dny(daily: dict, *, dnes: date, pocet_dnu: int = 14) -> dict:
    """K-Z133-1 (majitel 3. 11. 2026, varianta A): z denni mapy {den: U}
    ponecha jen presne `pocet_dnu` UZAVRENYCH mistnich dnu pred `dnes`
    (dnes-pocet_dnu … dnes-1). Dnesek (rozjety den) i cokoli starsiho vypadne.

    Dny bez davek v mape nejsou a ⛔ nedoplnuji se nulou (prumer dal deli
    poctem dnu S DATY — semantika chybejicich dnu beze zmeny)."""
    od = dnes - timedelta(days=pocet_dnu)
    return {k: v for k, v in daily.items() if od <= k < dnes}


def avg_tdd_from_daily(daily: dict) -> float:
    """avg_tdd = sum(dennich hodnot) / pocet dnu S DATY.

    Z konstrukce plati avg_tdd <= max(denni hodnota) — opravuje bug
    "prumer 29,6 U/den > max den 25,3 U" (ruzne jmenovatele a sady).
    """
    if not daily:
        return 0.0
    return round(sum(daily.values()) / len(daily), 1)
