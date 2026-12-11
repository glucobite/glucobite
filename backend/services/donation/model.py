"""F9: interní exportní model (SKUTEČNÝ čas) — jeden model, z něj Nightscout JSON.

⭐ Čtení (``cteni``) plní model jen povolenými sloupci; pseudonymizace
(``pseudonym``) je čistá funkce model → pseudonymní model; mapování
(``nightscout``) je čistá funkce pseudonymní model → soubory.
⭐ DK11: ``chybi`` = pole, které chybí, + důvod (⛔ nikdy 0 místo null).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Optional

# Druhy událostí
D_GLUKOZA = "glucose"
D_INZULIN = "insulin"
D_JIDLO = "meal"
D_ZACHRANA = "rescue"
D_SENZOR_START = "sensor_start"
D_SENZOR_STOP = "sensor_stop"
D_NAVRH = "suggestion"
D_IOB = "iob"
D_UPOZORNENI = "alert"
D_ZMESKANY_BOLUS = "missed_bolus"
D_AKTIVITA = "garmin_activity"
D_TEP_OURA = "oura_hr"
D_TEP_HC = "hc_hr"
D_VAHA = "weight"  # F9-M (kategorie body)
D_HBA1C = "hba1c"  # F9-M (kategorie body)

#: Odkazy na jiné řádky (sloupec → tabulka) ⇒ při pseudonymizaci na UID.
ODKAZY: dict[str, tuple[str, str]] = {
    "meal_event_id": ("meal_events", "linked_meal_uid"),
    "bolus_suggestion_id": ("bolus_suggestions", "linked_suggestion_uid"),
}


@dataclass
class Udalost:
    druh: str
    tabulka: str
    zdroj_id: Any
    t_utc: datetime
    hodnoty: dict[str, Any] = field(default_factory=dict)
    chybi: dict[str, str] = field(default_factory=dict)
    #: Konec (aktivita) — skutečný UTC.
    t_konec_utc: Optional[datetime] = None


@dataclass
class DenniZaznam:
    zdroj: str  # garmin | oura_sleep | oura_readiness | health_connect
    tabulka: str
    zdroj_id: Any
    den: date
    hodnoty: dict[str, Any] = field(default_factory=dict)
    #: Okamžiky uvnitř denního záznamu (Oura bedtime) — skutečný UTC.
    casy: dict[str, Optional[datetime]] = field(default_factory=dict)


@dataclass
class IntervalProfilu:
    klic: str  # stabilní klíč intervalu (pro event_uid)
    start_utc: Optional[datetime]
    hodnoty: dict[str, Any] = field(default_factory=dict)
    iob_settings: list[dict] = field(default_factory=list)
    known_valid_since: Optional[datetime] = None
    reason: Optional[str] = None
    chybi: dict[str, str] = field(default_factory=dict)


@dataclass
class Nahrobek:
    tabulka: str
    zdroj_id: Any
    t_utc: Optional[datetime] = None


@dataclass
class ExportniModel:
    kategorie: dict[str, bool]
    udalosti: list[Udalost] = field(default_factory=list)
    denni: list[DenniZaznam] = field(default_factory=list)
    profily: list[IntervalProfilu] = field(default_factory=list)
    nahrobky: list[Nahrobek] = field(default_factory=list)
    #: Zóna v čase: seřazené (od_utc | None, IANA) — ⛔ do balíčku nejde.
    zony: list[tuple[Optional[datetime], Optional[str]]] = field(default_factory=list)
    tz_history_known_since: Optional[datetime] = None
    dropped: dict[str, int] = field(default_factory=dict)
    meta_chybi: dict[str, str] = field(default_factory=dict)
    mobile_version: Optional[str] = None
    consent_version: Optional[int] = None
    consent_text_sha256: Optional[str] = None
    #: ⭐ F9-M: obsah ``subject.json`` (bez dat ⇒ pseudonymizace ho nemění).
    subjekt: Optional[dict] = None
    #: Skutečné období (jen pro log na serveru dárce).
    period_from_utc: Optional[datetime] = None
    period_to_utc: Optional[datetime] = None
