"""Kontrakt PROVOZNÍHO tepu telefonu (``POST /api/v1/monitor-heartbeat``).

⛔ NEJDŮLEŽITĚJŠÍ VLASTNOST TOHOHLE SOUBORU: **není v něm jediné ``float``
pole.** Glykémie, sacharidy, dávky i prahy alarmů jsou v celé aplikaci
desetinná čísla — tím, že tudy žádné desetinné číslo nesmí projít, je únik
zdravotního údaje do dohledu vyloučen STRUKTUROU, ne kázní recenzenta.

Druhá pojistka je ``extra="forbid"``: cokoli, co mobil pošle navíc (třeba
omylem přibalený ``value``), skončí jako 422 a **neuloží se nic**. Fail-closed
je tu správně — tep je diagnostika, jeho ztráta nikoho neohrozí, kdežto tichý
průnik dat ano.

Test ``tests/test_patient_ops_2026_08.py::test_heartbeat_schema_has_no_float_fields``
tohle hlídá reflexí, aby to nešlo rozbít přidáním pole.

⚠️ Časy: všechno přichází jako ISO-8601 **s timezone**. Naivní datetime se
odmítá — hodiny telefonu se od serverových běžně liší a naivní razítko by
se tiše vyložilo jako UTC (přesně ta třída chyb, kterou projekt už jednou
zaplatil u CGM dedup).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


#: Malý technický enum — cokoli jiného se ořízne na `other`, ať se do sloupce
#: nedostane volný text z klienta.
_ALLOWED_OS = {"android", "ios"}

#: Horní mez čítačů. Telefon nemá důvod poslat víc a SmallInteger by přetekl.
_COUNTER_MAX = 9999

TechStr = Annotated[str, Field(max_length=48)]


def _require_aware(value: Optional[datetime]) -> Optional[datetime]:
    if value is None:
        return None
    if value.tzinfo is None:
        raise ValueError("timestamp_must_be_timezone_aware")
    return value.astimezone(timezone.utc)


class MonitorHeartbeatIn(BaseModel):
    """Jeden tep. Všechno kromě ``device_id`` je volitelné — telefon, který
    zrovna něco neumí zjistit, má poslat ``null``, NE si vymyslet ``true``.
    ``null`` se v dohledu zobrazí jako „nevím" (a to je informace), zatímco
    vymyšlená ``true`` by byla falešná zelená."""

    model_config = ConfigDict(extra="forbid")

    # ── Identita instalace ──────────────────────────────────────────────────
    device_id: Annotated[str, Field(min_length=4, max_length=64, pattern=r"^[A-Za-z0-9_.\-]+$")]
    sent_at: Optional[datetime] = None
    app_version: Annotated[Optional[str], Field(max_length=32)] = None
    os_name: Annotated[Optional[str], Field(max_length=16)] = None
    os_sdk: Annotated[Optional[int], Field(ge=0, le=999)] = None

    # ── Běží sběr? ──────────────────────────────────────────────────────────
    monitoring_enabled: Optional[bool] = None
    fgs_running: Optional[bool] = None
    last_cycle_fgs_at: Optional[datetime] = None
    last_cycle_wm_at: Optional[datetime] = None
    last_cycle_fg_at: Optional[datetime] = None
    last_reading_measured_at: Optional[datetime] = None
    last_reading_source: Annotated[Optional[str], Field(max_length=32)] = None
    last_push_success_at: Optional[datetime] = None

    # ── Co se rozbilo ───────────────────────────────────────────────────────
    consecutive_failures: Annotated[Optional[int], Field(ge=0, le=_COUNTER_MAX)] = None
    last_error_code: Optional[TechStr] = None
    last_error_at: Optional[datetime] = None
    backend_token_fault_code: Optional[TechStr] = None
    backend_token_unavailable_since: Optional[datetime] = None

    # ── Pojistka mrtvého muže ───────────────────────────────────────────────
    watchdog_armed_for: Optional[datetime] = None
    watchdog_last_fired_at: Optional[datetime] = None
    watchdog_fired_count: Annotated[Optional[int], Field(ge=0, le=_COUNTER_MAX)] = None

    # ── Oprávnění ───────────────────────────────────────────────────────────
    perm_notifications: Optional[bool] = None
    perm_battery_unrestricted: Optional[bool] = None
    perm_exact_alarms: Optional[bool] = None
    perm_dnd_policy: Optional[bool] = None
    dnd_bypass_active: Optional[bool] = None
    #: 🩺 Má appka oprávnění k Health Connectu? (2026-09-21, dávka C1)
    #: ⭐ Tři stavy: ``True`` / ``False`` / ``None`` = ❔ nevíme (starší APK
    #: pole neposílá, nebo ho telefon zrovna neumí zjistit). ⛔ ``None`` NENÍ
    #: ``False``. Bez oprávnění data z Health Connectu přestanou chodit a
    #: dohled by to bez tohohle pole poznal až po prahu čerstvosti — bez
    #: příčiny. ⚠️ Backend musí pole znát DŘÍV než mobil: ``extra="forbid"``
    #: by jinak shodilo KAŽDÝ tep na 422 a dohled by přestal existovat.
    hc_permissions_granted: Optional[bool] = None

    # ── Přepínače alarmů (⛔ jen zap/vyp, NIKDY prahy) ──────────────────────
    alarm_low_enabled: Optional[bool] = None
    alarm_high_enabled: Optional[bool] = None
    alarm_signal_loss_enabled: Optional[bool] = None

    # ── Zdroj CGM ───────────────────────────────────────────────────────────
    cgm_source: Annotated[Optional[str], Field(max_length=32)] = None
    cgm_source_connected: Optional[bool] = None

    @field_validator(
        "sent_at",
        "last_cycle_fgs_at",
        "last_cycle_wm_at",
        "last_cycle_fg_at",
        "last_reading_measured_at",
        "last_push_success_at",
        "last_error_at",
        "backend_token_unavailable_since",
        "watchdog_armed_for",
        "watchdog_last_fired_at",
    )
    @classmethod
    def _tz_aware(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _require_aware(value)

    @field_validator("os_name")
    @classmethod
    def _os(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        normalized = value.strip().lower()
        return normalized if normalized in _ALLOWED_OS else "other"


class MonitorHeartbeatAck(BaseModel):
    """Odpověď: co si server o tepu myslí.

    ``next_after_seconds`` je jediná páka, kterou lze frekvenci tepu měnit BEZ
    nového APK — telefon ji respektuje jako dolní mez. Kdyby se ukázalo, že tep
    stojí baterii, zvedne se tady, ne v obchodě s aplikacemi.
    """

    received_at: datetime
    next_after_seconds: int


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
