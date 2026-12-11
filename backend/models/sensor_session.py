"""Sledování životnosti CGM senzoru — serverová tabulka ``sensor_sessions``.

Návrh: ``docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md``.

PROČ SERVER (a ne jen lokálně v mobilu)
---------------------------------------
Poučení z 29.–30. 7. 2026: stav v ``FlutterSecureStorage`` se **nepřenáší na
nový telefon** (``allowBackup=false`` + ``data_extraction_rules`` vylučuje
sharedpref + Android Keystore je per-zařízení). Kdyby session „senzor nasazen
30. 7. v 8:12, životnost 15 dní" žila jen v telefonu, při výměně/reinstalaci by
se nenávratně ztratila — a uživatel by přesně před cestou nevěděl, jestli si má
vzít náhradní senzor. Vzor 1:1 podle ``user_pen_configs`` (migrace 0062).

⚠️ ZDROJ PRAVDY = MOBIL (stejně jako u per). Server drží zálohu/obnovovací bod:
  • PUT přepíše svůj řádek tím, co poslal mobil (upsert dle ``client_session_id``),
  • GET jen vydá poslední nahlášený stav,
  • server z těchhle sloupců NIKDY nic klinicky nepočítá (žádný IOB/bolus/TDD).

⚠️ NESOUVISÍ s ``libre_connections.sensor_*``. Ta pole plní LLU poller z Abbott
API (co si myslí cloud) a slouží SENSOR-ACTIVE GUARDu při ingestu glukózy. Tahle
tabulka je naopak *uživatelův* záznam „vyměnil jsem senzor" — nezávislý na tom,
jestli LLU zrovna odpovídá. Automatická detekce z LLU se do ní dostane jen tak,
že uživatel návrh POTVRDÍ (``source='auto_llu'``); nikdy tiše.

IDENTITA ŘÁDKU: ``(user_id, client_session_id)`` — UUID generované mobilem,
stejně jako ``pen_id`` u per. Díky tomu je PUT idempotentní i offline (mobil
založí session bez sítě a pošle ji, až se připojí).

⚠️ VÍC BĚŽÍCÍCH SESSION NARÁZ JE V POŘÁDKU (8/2026). Tabulka ZÁMĚRNĚ nemá
omezení „jen jedna aktivní" — od chvíle, kdy uživatel nosí Libre a Dexcom
zároveň, musí umět běžet dvě session s ``ended_at IS NULL`` současně, každá
s vlastní životností (``expected_duration_days``: Libre 2 Plus 15, Dexcom
ONE+/G7 10). Rozlišují se podle ``sensor_type``
(``services.sensor_lifetime.family_of`` → ``libre`` / ``dexcom``). Kdo případně
bude psát „poslední aktivní session", ať si nejdřív přečte tohle: takový dotaz
by druhý senzor zamlčel a uživatel by prošvihl jeho výměnu.

Multi-user od začátku: ``user_id`` FK ondelete CASCADE, veškeré čtení/zápis
scopované na current_usera v routeru (žádné hardcoded ID). ``is_deleted`` =
soft delete (tombstone), GET vrací jen nesmazané.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class SensorSession(Base):
    __tablename__ = "sensor_sessions"
    __table_args__ = (
        UniqueConstraint(
            "user_id", "client_session_id", name="uq_sensor_sessions_user_client"
        ),
        Index("ix_sensor_sessions_user_id", "user_id"),
        # Dotaz „poslední session uživatele" (karta na dashboardu).
        Index("ix_sensor_sessions_user_started", "user_id", "started_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # UUID z mobilu — identita řádku (idempotentní upsert i offline).
    client_session_id: Mapped[str] = mapped_column(String(64), nullable=False)

    # Kdy byl senzor nasazen. Uživatel může zadat i ZPĚTNĚ (návrh §2.4).
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Nastavitelná životnost — u každého výrobce jiná (návrh §4).
    expected_duration_days: Mapped[int] = mapped_column(Integer, nullable=False)

    # 'libre2plus' | 'libre3' | 'dexcom_one_plus' | … Volný string ZÁMĚRNĚ:
    # kdyby server 422-oval neznámý typ, spadl by celý PUT a ztratila by se
    # záloha session. Server z něj jen předvyplňuje default délky.
    sensor_type: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # 'manual' = uživatel klikl „Vyměněn teď"; 'auto_llu' = návrh z LibreLinkUp,
    # který uživatel POTVRDIL. Tiché automatické zakládání neexistuje.
    source: Mapped[str] = mapped_column(
        String(20), nullable=False, server_default="manual"
    )

    # Sériové číslo senzoru (z LLU ``sensor.sn``), když je známé — slouží
    # k dedup „tenhle senzor už mám zaznamenaný" u automatické detekce.
    sensor_serial: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Konec session (výměna / ruční ukončení). NULL = běžící senzor.
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ZÁSOBY (návrh §3a): odečetl uživatel při TÉHLE výměně 1 senzor ze skladu?
    # Slouží výhradně k tomu, aby se appka neptala podruhé. Odečet je VŽDY
    # potvrzený uživatelem; fail-safe směr = NEodečíst (raději zásoba navíc).
    supply_deducted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )

    # ── metadata ─────────────────────────────────────────────────────────────
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default="false"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
