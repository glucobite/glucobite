"""AUD8-028: watermark inkrementální agregace CIQ real-time → daily.

`GarminService.aggregate_realtime_to_daily` dřív při KAŽDÉM běhu (a běží
každých 6 h pro každého uživatele) přepočítal CELOU historii
`garmin_realtime_readings`. Při per-minutovém pushu z hodinek to je řádově
stovky tisíc řádků na uživatele → zbytečná zátěž rostoucí lineárně s časem.

Tahle tabulka drží jediné číslo na uživatele: dokud kam už je agregace hotová
(`aggregated_through` = nejvyšší zpracovaný `garmin_realtime_readings.
created_at`, tj. SERVEROVÝ čas zápisu — klientský `timestamp` může být
rozbitý nebo dorazit se zpožděním). Další běh se pak podívá jen na řádky
novější než watermark, zjistí, KTERÉ pražské dny se jimi změnily, a přepočítá
jen ty dny (celé — MAX/AVG přes den potřebuje všechny jeho vzorky).

Chybějící řádek = „ještě nikdy" → první běh udělá plnou agregaci (přesně
dnešní chování), takže nasazení je bez migrace dat.
"""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Integer, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class GarminCiqAggState(Base):
    __tablename__ = "garmin_ciq_agg_state"

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=True,
    )
    aggregated_through: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
