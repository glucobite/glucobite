"""
M213: UserProfile — fyzické údaje pacienta.
Všechny sloupce krom user_id jsou nullable — vyplnění dobrovolné.
Párování 1:1 s User (UNIQUE constraint na user_id).

M236b: rapid_insulin_subtype odstraněn — přesunuto do insulin_pen_subtypes
(per-pero mapování). Viz migration 0018.
"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class UserProfile(Base):
    __tablename__ = "user_profiles"
    __table_args__ = (UniqueConstraint("user_id", name="uq_user_profiles_user_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    # Fyzické údaje
    weight_kg: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    height_cm: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    birth_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # DM kontext
    diabetes_onset_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Cílové rozmezí (výchozí hodnoty dle ADA)
    target_low: Mapped[Optional[float]] = mapped_column(Float, nullable=True, server_default="3.9")
    target_high: Mapped[Optional[float]] = mapped_column(Float, nullable=True, server_default="10.0")
    # Lab hodnoty (manuální zadání)
    lab_hba1c: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    lab_hba1c_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # M281: Insulin-to-Carb Ratio (nullable, fallback 500/TDD)
    icr: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # M310c / B1 (audit M-013, 2026-10-02): KOREKČNÍ CÍL (historicky target_postmeal;
    # sloupec se nepřejmenovává). Kalkulačka na něj počítá KAŽDOU korekci — po jídle,
    # nalačno i v noci (bolus_calculator_service._vyber_korekce), ne jen „2–3 h po jídle".
    # NULL = střed cílového rozmezí (target_low + target_high) / 2.
    target_postmeal: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # M311a: Manual ISF from endocrinologist (mmol/L per U). NULL = computed or Rule of 100
    isf_manual: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # FIX4: Eating window (nullable, defaults in code: start=6.0, end=20.0)
    eating_window_start: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    eating_window_end: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Sprint 14 FIX-2: user-configurable "high" threshold for the
    # post-meal CGM monitor (tasks/post_meal_monitor.py). Default 10.0
    # mmol/L — matches Sprint 11 hardcoded value; users can dial it down
    # to be more conservative. Hypo (<3.9) and low (<4.5) thresholds
    # stay fixed because they are clinical boundaries.
    post_meal_threshold: Mapped[Optional[float]] = mapped_column(
        Float, nullable=True, server_default="10.0"
    )
    # M293: Data source preferences per metric (JSONB)
    data_source_preferences: Mapped[Optional[dict]] = mapped_column(JSONB, server_default="{}")
    # Termín příští kontroly u lékaře (diabetolog). Aware datetime — ukládáme
    # i čas návštěvy, ne jen datum. NULL = nevyplněno. Zdroj odpočtu na
    # dashboardu + připomínek (mobil: −14 dní / −2 dny).
    next_appointment_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # P-04 (2026-07): per-user IANA timezone (např. "Europe/Prague"). Zapisuje
    # mobil (OS zóna zařízení) přes PUT /profile; validace IANA na zápisu
    # (routers/profile.py). NULL / nevalidní hodnota → všechny výpočty spadnou
    # na Europe/Prague (utils.time_utils.safe_zoneinfo), takže chování
    # současného pražského uživatele se NEMĚNÍ. Viz migrace 0048.
    timezone: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    # P-05 (2026-07): per-user jazyk UI/reportů ("cs"/"en"). Zapisuje mobil přes
    # PUT /profile; validace na zápisu (routers/profile.py) povolí jen podporované
    # jazyky (cs/en), jinak → NULL. NULL / nepodporovaná hodnota → i18n vrstva
    # (utils.i18n.resolve_locale) spadne na Accept-Language a nakonec na češtinu
    # (DEFAULT_LOCALE), takže chování současného českého uživatele se NEMĚNÍ.
    # Viz migrace 0051.
    locale: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    # U4/D1 (2026-07): účet/identita — jméno, příjmení, adresa. Ukládají se sem
    # (users tabulka nese jen login email/username/hashed_password). Všechna
    # nullable — vyplnění dobrovolné; zapisuje mobil přes PUT /profile (account
    # obrazovka). Viz migrace 0052.
    first_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    last_name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    # D2 (2026-07, task #170): per-user bezpečnostní strop sacharidů na jídlo.
    # Nahrazuje hardcode `le=500` ve validaci jídel (services/meal_service.py).
    # server_default "500" → stávající řádky i nové profily bez hodnoty platí
    # 500 g, takže chování současného uživatele se NEMĚNÍ. Mobil ho plní přes
    # PUT /profile (klinický profil). Viz migrace 0052.
    carbs_max_g: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True, server_default="500"
    )
    # ⭐ F9-M (25. 10. 2026, migrace 0106, majitel: „vek pacienta aspon -> pripadne
    # dalsi zakladni data“): pohlaví a těhotenství — DOBROVOLNÉ, NULL = neuvedeno
    # (DK11, ⛔ hádat). Čte je JEN darování dat (subject.json / cycle.json);
    # ⛔ výpočet dávky, IOB ani alarmy je nečtou. Povolené hodnoty:
    # ``services/donation/subjekt.py`` (POHLAVI / TEHOTENSTVI).
    sex: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    pregnancy_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    # M236b: rapid_insulin_subtype odstraněn → insulin_pen_subtypes tabulka
    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
