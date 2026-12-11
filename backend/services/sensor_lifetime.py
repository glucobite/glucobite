"""Sledování životnosti CGM senzoru — ČISTÝ výpočet (bez DB, bez FastAPI).

Návrh: ``docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md``.

PROČ SAMOSTATNÝ MODUL
--------------------
Výpočet „kolik dní zbývá" musí být identický na serveru i v mobilu a musí jít
otestovat bez databáze (``pytest --noconftest``). Proto je tady bez jediného
importu z ``fastapi``/``sqlalchemy``. Dartový dvojník:
``mobile/lib/core/services/sensor_session_service.dart`` (stejné konstanty,
stejné hranice — když měníš tady, měň i tam).

PRAVIDLO PŘETEČENÍ (majitel, viz návrh §4)
------------------------------------------
Když senzor běží DÉLE než nastavená životnost, stav NEZMIZÍ — vrací se
``overdue``. Je to ručně udržovaný údaj; když uživatel zapomene zaznamenat
výměnu, odpočet lže. **Lepší přiznat nejistotu než tiše ukazovat nesmysl**
(stejné pravidlo jako u CGM banneru — ``docs/KB-PRAVIDLO-pozitivni-detekce``).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Optional

# ── výchozí životnosti (dny) ─────────────────────────────────────────────────
# Editovatelné uživatelem — výrobci to mění (Libre 2 Plus šel z 14 na 15 dní).
# Klíč = `sensor_type`; hodnoty z návrhu §4.
DEFAULT_DURATION_DAYS: dict[str, int] = {
    "libre2plus": 15,   # FreeStyle Libre 2 Plus
    "libre3": 14,       # FreeStyle Libre 3
    "libre3plus": 15,   # FreeStyle Libre 3 Plus (stejná řada, delší běh)
    "dexcom_one_plus": 10,  # Dexcom ONE+
    "dexcom_g6": 10,
    "dexcom_g7": 10,
    # Hodnoty, které v appce reprezentují VOLBU ZDROJE (wizard `sensor_type`),
    # ne konkrétní model. Držíme je tu, aby prefill fungoval i pro ně.
    "libre2": 14,
    "dexcom": 10,
    # ⭐ SYAI-1 (27. 10. 2026, runbook vlny §3.4): Syai Tag = 14 dní, model
    # `syai_tag`, rodina `syai`; `syai` = volba zdroje ve wizardu (jako `dexcom`).
    # ⚠️ Dvojník v mobilu (`SensorSessionService`) doplňuje agent mobilu.
    "syai_tag": 14,
    "syai": 14,
}

#: Fallback, když typ neznáme (nejběžnější Libre životnost).
FALLBACK_DURATION_DAYS = 14

#: Bezpečnostní meze na uživatelský vstup (server i mobil).
MIN_DURATION_DAYS = 1
MAX_DURATION_DAYS = 30

#: Od kolika zbývajících dní je karta „blíží se konec" (žlutooranžová).
WARN_DAYS = 2

#: Prahy notifikací s předstihem (návrh §3b). Dny PŘED koncem životnosti.
NOTIFY_DAYS_BEFORE = (2, 1)

#: Pod kolik zbývajících dní se odpočet ukazuje i v HODINÁCH (mobil:
#: ``SensorSessionService.detailHoursBelowDays``).
DETAIL_HOURS_BELOW_DAYS = 3

#: Grace period Dexcom ONE+/G7 po konci 10denní session (hodiny).
#: ⚠️ ZÁMĚRNĚ SE NEPŘIČÍTÁ K ODPOČTU — je to nouzová rezerva, ne čas, na který
#: se plánuje výměna. Kdybychom ji započítali, slíbili bychom o půl dne víc,
#: než na kolik je spoleh, a to je právě ten směr chyby, po kterém člověk
#: zůstane bez senzoru. Konstanta tu je proto, aby bylo dohledatelné, PROČ
#: senzor po ``overdue`` ještě chvíli měří.
DEXCOM_GRACE_HOURS = 12


def family_of(sensor_type: Optional[str]) -> Optional[str]:
    """ZDROJ senzoru: ``'libre'`` | ``'dexcom'`` | ``'syai'`` | ``None`` (neurčeno/neznámý).

    Od 8/2026 smí uživateli běžet víc senzorů zároveň (Libre + Dexcom vedle
    sebe) a rozlišují se právě takhle — je to totéž dělení jako u zdrojů
    glykémie (``libre_api`` vs ``dexcom_share``).

    ⚠️ Dvojník mobilního ``SensorSessionService.familyOf`` — když měníš tady,
    měň i tam.
    """
    if not sensor_type:
        return None
    key = sensor_type.strip().lower()
    if not key or key == "none":
        return None
    if key.startswith("libre"):
        return "libre"
    if key.startswith("dexcom"):
        return "dexcom"
    if key.startswith("syai"):
        # ⭐ SYAI-1 (27. 10. 2026): třetí rodina. Bez ní by se Syai senzor
        # choval jako „neurčený" a LLU detekce (`routers/sensor_sessions.py`)
        # by ho pokládala za možné Libre.
        return "syai"
    return None


def default_duration_days(sensor_type: Optional[str]) -> int:
    """Výchozí délka pro [sensor_type]; neznámý/None → [FALLBACK_DURATION_DAYS]."""
    if not sensor_type:
        return FALLBACK_DURATION_DAYS
    return DEFAULT_DURATION_DAYS.get(sensor_type.strip().lower(), FALLBACK_DURATION_DAYS)


def clamp_duration_days(days: Optional[float]) -> int:
    """Uživatelský vstup → bezpečné celé číslo v <MIN, MAX>.

    None/nečíslo → fallback. Fail-safe: nikdy nevyhodí, nikdy nevrátí 0
    (0 by znamenalo „senzor skončil v okamžiku nasazení").
    """
    if days is None:
        return FALLBACK_DURATION_DAYS
    try:
        value = int(round(float(days)))
    except (TypeError, ValueError):
        return FALLBACK_DURATION_DAYS
    return max(MIN_DURATION_DAYS, min(MAX_DURATION_DAYS, value))


def _as_utc(dt: datetime) -> datetime:
    """Naivní datetime považuj za UTC (asyncpg neumí naive do timestamptz)."""
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@dataclass(frozen=True)
class SensorLifetime:
    """Vyhodnocený stav jedné session senzoru."""

    started_at: datetime
    duration_days: int
    ends_at: datetime
    #: Zbývající čas v sekundách; ZÁPORNÉ = senzor přetekl (běží déle, než měl).
    remaining_seconds: float
    #: Zbývající celé dny pro zobrazení (dolů, tj. konzervativně pro cestování).
    #: Přetečení → 0.
    remaining_days: int
    #: Zbývající celé HODINY (dolů). Přetečení → 0.
    #:
    #: ⚠️ Není to ``remaining_days * 24``. Existuje proto, aby klient uměl
    #: říct „zbývá 1 den a 22 h" místo „zbývá poslední den" — samotné
    #: ``remaining_days`` (celé 24h bloky) se totiž rozchází s tím, jak si
    #: to člověk počítá podle kalendáře, a to až o CELÝ DEN.
    remaining_hours: int
    #: Kolik dní senzor běží NAD rámec životnosti (0, dokud nepřeteče).
    overdue_days: int
    #: ``ok`` | ``ending`` (≤ WARN_DAYS) | ``overdue`` (životnost vypršela)
    state: str

    @property
    def is_overdue(self) -> bool:
        return self.state == "overdue"


def evaluate(
    started_at: datetime,
    duration_days: Optional[float],
    now: Optional[datetime] = None,
) -> SensorLifetime:
    """Spočítej stav senzoru nasazeného v [started_at] s životností [duration_days].

    Zaokrouhlování je ZÁMĚRNĚ konzervativní:
      * ``remaining_days`` = **floor** zbývajícího času → appka radši řekne
        „zbývá 1 den" než „2 dny", protože se podle toho balí náhradní senzor,
      * ``overdue_days``   = **ceil** překročení → „už 1 den navíc" hned první
        hodinu po expiraci (chceme upozornit dřív, ne později).

    ⚠️ ``remaining_days`` počítá CELÉ 24h BLOKY, ne kalendářní dny. Když si
    člověk zbytek odvodí z data konce („dnes 14., končí 16. → dva dny"), vyjde
    mu při zbývajících 1 d 22 h o den víc než appce. Obojí je „správně", jen se
    počítá jiná věc — proto se vedle dní vrací i ``remaining_hours`` a konec se
    v UI ukazuje **včetně hodiny**.

    ⚠️ Čas běží ABSOLUTNĚ (N × 24 h), ne po kalendáři: senzor umírá po
    odběhnutých hodinách, ne o půlnoci. Na přechodu letního času proto konec
    padne o hodinu jinam ve zdejším čase (a u senzorů nasazených těsně po
    půlnoci i o kalendářní den dřív). Nepřepisujeme to na kalendářní počítání
    schválně — to by na podzim slíbilo hodinu, kterou senzor nemá.

    Přetečení nikdy nezmizí — vrací ``state='overdue'`` (viz docstring modulu).
    """
    started = _as_utc(started_at)
    days = clamp_duration_days(duration_days)
    reference = _as_utc(now) if now is not None else datetime.now(timezone.utc)
    ends_at = started + timedelta(days=days)
    remaining_seconds = (ends_at - reference).total_seconds()

    if remaining_seconds <= 0:
        overdue_days = int(math.ceil(-remaining_seconds / 86400.0))
        return SensorLifetime(
            started_at=started,
            duration_days=days,
            ends_at=ends_at,
            remaining_seconds=remaining_seconds,
            remaining_days=0,
            remaining_hours=0,
            # Přesně v okamžiku expirace je „0 dní navíc", ale stav už je overdue.
            overdue_days=overdue_days,
            state="overdue",
        )

    remaining_days = int(remaining_seconds // 86400)
    remaining_hours = int(remaining_seconds // 3600)
    state = "ending" if remaining_seconds <= WARN_DAYS * 86400 else "ok"
    return SensorLifetime(
        started_at=started,
        duration_days=days,
        ends_at=ends_at,
        remaining_seconds=remaining_seconds,
        remaining_days=remaining_days,
        remaining_hours=remaining_hours,
        overdue_days=0,
        state=state,
    )


def notification_times(
    started_at: datetime, duration_days: Optional[float]
) -> list[tuple[int, datetime]]:
    """Časy upozornění s předstihem → ``[(dní_předem, kdy)]`` seřazeně.

    Vrací VŠECHNY prahy včetně těch v minulosti — filtrování „už je pozdě"
    je na volajícím (mobil při plánování do fronty; server je jen nabízí).
    """
    started = _as_utc(started_at)
    days = clamp_duration_days(duration_days)
    ends_at = started + timedelta(days=days)
    out: list[tuple[int, datetime]] = []
    for before in NOTIFY_DAYS_BEFORE:
        if before >= days:
            # Předstih delší než celá životnost → nemá smysl (upozornění by
            # přišlo dřív, než senzor začal běžet).
            continue
        out.append((before, ends_at - timedelta(days=before)))
    out.sort(key=lambda item: item[1])
    return out
