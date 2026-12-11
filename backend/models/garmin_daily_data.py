"""
M134: Garmin daily data — stores per-day health metrics pushed from Flutter.

Each row represents one calendar day of Garmin data for one user.
Data is pushed by the Flutter app after fetching directly from Garmin Connect.
"""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminDailyData(Base):
    __tablename__ = "garmin_daily_data"
    __table_args__ = (
        UniqueConstraint("user_id", "date", name="uq_garmin_daily_user_date"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    date: Mapped[date] = mapped_column(Date, nullable=False)

    # Health metrics — all nullable
    steps: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    step_goal: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    body_battery_high: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    body_battery_low: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_stress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    max_stress: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sleep_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    deep_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    light_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rem_sleep_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    resting_heart_rate: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    avg_spo2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    #: ⭐ MAXIMUM za pražský den — kumulativní denní čítač (reset o půlnoci).
    #: NE průměr. Plní `GarminService.aggregate_realtime_to_daily` z metriky
    #: `calories` v `garmin_ciq_samples` (a `POST /garmin/push-data` z mobilu).
    calories: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ── migrace 0078: metriky, které widget v2 posílal, ale nikdo nečetl ────
    # ⚠️ NÁZEV SLOUPCE ŘÍKÁ AGREGACI SCHVÁLNĚ. Do W24 se `resting_heart_rate`
    # plnil jako `MIN(heart_rate)` a s hustšími daty systematicky klesal →
    # v doktorském reportu vznikl sestupný trend, který na pacientovi
    # neexistoval (nález B2). Sloupec, ze kterého agregace není poznat, tenhle
    # druh lži umožňuje. Plné odůvodnění je v migraci 0078 a v komentáři SQL
    # v `services/garmin_service.aggregate_realtime_to_daily`.

    #: PRŮMĚR dechů/min. Respirace je intenzivní veličina (rychlost) → průměr
    #: dává smysl. ⛔ NE součet, ⛔ NE maximum (mluvení/pohyb = artefakt).
    avg_respiration_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    #: MINIMUM dechů/min ≈ klidová dechová frekvence (spánek). Vzestup proti
    #: vlastní baseline = časný znak infekce → sick-day → inzulínová rezistence.
    #: ⭐ Minimum je tu oprávněné (klid = fyziologické minimum této veličiny);
    #: u TEPU tatáž úvaha NEPLATÍ — viz nález B2 výš.
    min_respiration_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    #: NEJNIŽŠÍ saturace dne. Pro screening spánkové apnoe rozhoduje pokles,
    #: ne průměr. ⛔ NE maximum (strop 100 % = bezcenné).
    min_spo2: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    #: ⭐ POČET vzorků SpO₂ za den. ⚠️ Bez něj je `avg_spo2` nečitelný: Venu
    #: Sq 2 měří SpO₂ jen občas (hlavně ve spánku), takže „průměr 94 %" ze 3
    #: a ze 300 vzorků jsou dvě úplně jiná tvrzení. Čtenář musí vidět n.
    spo2_measurements: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: MAXIMUM za den — kumulativní čítač (reset o půlnoci). ⛔ NE průměr.
    floors_climbed: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: MAXIMUM za den (kumulativní čítač).
    #: ⚠️ Widget tuhle metriku dnes NEPOSÍLÁ → sloupec zůstává NULL. Je to
    #: připravené místo, ⛔ nedopočítávat z ničeho jiného.
    active_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    #: MAXIMUM za den v METRECH (kumulativní čítač).
    #: ⚠️ Widget tuhle metriku dnes NEPOSÍLÁ → sloupec zůstává NULL.
    distance_meters: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    source: Mapped[str] = mapped_column(
        String(50), nullable=False, server_default="flutter_direct"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
