"""ISF (Insulin Sensitivity Factor) — denní snímky po blocích + jednotlivé čisté korekce.

⭐ V2c-A (K5-1, 25. 9. 2026):
* ``isf_estimates`` = DENNÍ SNÍMEK (jeden řádek na místní den × blok). Hodnota =
  MEDIÁN čistých korekcí za 90 dní, ``sample_count`` = počet RŮZNÝCH korekcí.
  ⛔ Snímky se NESČÍTAJÍ napříč dny (stejná korekce je v každém denním snímku
  znovu — C10). Slouží jen pro statistiku/report a historii.
* ``isf_korekce`` = JEDNA čistá korekce (klíč ``insulin_dose_id`` — každá
  korekce jen jednou, C10). Z ní čte výběr ISF pro návrh
  (``services.isf_service.odhad_isf``)."""
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    BigInteger,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class ISFEstimate(Base):
    __tablename__ = "isf_estimates"
    # C2 (AUDIT-CODEX-2 2026-07): unique (user_id, date, time_block) — arbiter pro
    # ON CONFLICT DO UPDATE v isf_service (idempotentní recalc). V produkční DB
    # existuje od migrace 0012 (uq_isf_user_date_block); doplněno i do modelu, aby
    # ho měl i create_all (test schema) a model odpovídal reálné DB.
    __table_args__ = (
        UniqueConstraint("user_id", "date", "time_block", name="uq_isf_user_date_block"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    date: Mapped[date] = mapped_column(Date, nullable=False)
    time_block: Mapped[str] = mapped_column(String(20), nullable=False)
    isf_value: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_score: Mapped[str] = mapped_column(String(10), nullable=False)
    sample_count: Mapped[int] = mapped_column(Integer, nullable=False)
    avg_cgm_drop: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    avg_dose: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)


class ISFKorekce(Base):
    """⭐ V2c-A (C10, K5-1): jedna čistá korekce, která prošla pravidly K5-1.

    Klíč = ``insulin_dose_id`` (UNIQUE) ⇒ korekce je v tabulce nejvýš jednou,
    ať přepočet běží kolikrát chce. Přepočet řádky upsertuje a v přepočítaném
    okně maže ty, které pravidly už neprojdou (dávka smazaná / přibylo jídlo).
    Migrace: ``0090_isf_korekce``.
    """
    __tablename__ = "isf_korekce"
    __table_args__ = (
        UniqueConstraint("insulin_dose_id", name="uq_isf_korekce_dose"),
        Index("ix_isf_korekce_user_ts", "user_id", "dose_timestamp"),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    insulin_dose_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("insulin_doses.id", ondelete="CASCADE"), nullable=False)
    # čas korekce (UTC) a blok dne v MÍSTNÍM čase pacienta v okamžiku korekce
    dose_timestamp: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    time_block: Mapped[str] = mapped_column(String(20), nullable=False)
    isf_value: Mapped[float] = mapped_column(Float, nullable=False)
    # pokles po 3 h (mmol/l) = start − konec okna
    cgm_drop: Mapped[float] = mapped_column(Float, nullable=False)
    # jmenovatel: inzulin, který za 3 h opravdu zapůsobil (U), vč. jiného rychlého
    insulin_acted: Mapped[float] = mapped_column(Float, nullable=False)
    dose_amount: Mapped[float] = mapped_column(Float, nullable=False)
    baseline_cgm: Mapped[float] = mapped_column(Float, nullable=False)
    end_cgm: Mapped[float] = mapped_column(Float, nullable=False)
    # podíl ČASU 3h okna pokrytý CGM (0–1) a zdroj (jeden senzor)
    cgm_coverage: Mapped[float] = mapped_column(Float, nullable=False)
    cgm_source: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    calculated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False)
