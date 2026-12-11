from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, query_expression

from models.base import Base
from models.change_seq import ChangeSeqMixin


class InsulinDose(ChangeSeqMixin, Base):
    __tablename__ = "insulin_doses"
    __table_args__ = (
        Index("ix_insulin_doses_user_id", "user_id"),
        Index("ix_insulin_doses_timestamp", "timestamp"),
        Index("ix_insulin_doses_user_timestamp", "user_id", "timestamp"),
        # Kurzor v2 change-feedu (migrace 0070): keyset dle POŘADÍ ZÁPISU.
        Index(
            "ix_insulin_doses_user_change_seq",
            "user_id", "change_txid", "change_seq",
        ),
        UniqueConstraint("user_id", "idempotency_key", name="uq_insulin_doses_idempotency"),
        CheckConstraint("amount >= 0.1 AND amount <= 300", name="ck_insulin_amount_range"),
        CheckConstraint("char_length(note) <= 1000", name="ck_insulin_note_max"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    amount: Mapped[float] = mapped_column(Float, nullable=False)  # units (IU)
    insulin_type: Mapped[str] = mapped_column(String(50), nullable=False)  # rapid|long|mixed
    insulin_name: Mapped[str] = mapped_column(String(100), nullable=False)
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    source: Mapped[str] = mapped_column(String(50), nullable=False)  # novopen6|manual|mock
    pen_serial: Mapped[Optional[str]] = mapped_column(String(100))
    idempotency_key: Mapped[str] = mapped_column(String(36), nullable=False)
    note: Mapped[Optional[str]] = mapped_column(String(1000))
    # M236c: IOB subtype uložen per-dávka (kazeta se může měnit)
    insulin_subtype: Mapped[Optional[str]] = mapped_column(String(50))
    # Sprint 7 FIX-4: link bolus to a specific meal_event for IOB pairing.
    # NULL = "free" IOB (correction or unmatched). Subtracted normally.
    # NOT NULL = "matched" IOB (meal-bound). Excluded when suggesting for a new meal.
    meal_event_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("meal_events.id", ondelete="SET NULL"), nullable=True
    )
    # Model B M0 (2026-07): point-in-time snapshot sacharidů jídla v čase navázání
    # dávky. meal_events.updated_at se bumpuje při KAŽDÉ editaci jídla (onupdate),
    # takže nešlo doložit, že carbs byly známé v čase dávky → kontrakt epizodu
    # vyřadil. Snímek zmrazený NA dávce je vůči pozdějším editacím jídla imunní.
    # NULL = nenavázáno / carbs neznámé v čase linku. Plní services.dose_enrichment
    # .set_dose_meal_link (jediné místo linku). Forward-only (staré řádky NULL).
    meal_carbs_snapshot: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    meal_carbs_snapshot_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # F1 (2026-07): ŽELEZNÝ link na konkrétní bolus návrh (dřív jen fuzzy 30min
    # SharedPreferences token). Mobil ho pošle při ingest dávky. SET NULL —
    # smazaný návrh nesmí smazat dávku. → spolehlivý override rate + outcome.
    bolus_suggestion_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("bolus_suggestions.id", ondelete="SET NULL"), nullable=True
    )
    # 2026-07: "Průtok pera" (pen priming / flush). Mobil = zdroj pravdy.
    # Priming (klidně 8 U při výměně kazety) NENÍ terapeutická dávka →
    # vyloučeno ze VŠECH statistik (TDD, IOB, korekce, párování s jídlem).
    is_prime: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    is_deleted: Mapped[bool] = mapped_column(
        Boolean, server_default="false", nullable=False
    )
    # ⭐ B8.2 (medicínský audit 2026-10, M-041; migrace 0097): odpověď na
    # „Byla to pizza dávka?" — 'ano' / 'ne' / NULL = neoznačeno (počítá se
    # jako dřív, O50). 'ne' ⇒ dávka se ⛔ nepočítá jako druhá (pizza) dávka
    # (`meal_protocol_service.druhe_davky_pizzy`). Do IOB ani TDD nevstupuje.
    pizza_label: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    # ⭐ TZ-N1 (run5, 31. 10. 2026, majitel *„oprav VSECHNO“*): pásmo pacienta
    # (`user_profiles.timezone`) načtené TÝMŽ dotazem jako dávky (⛔ sloupec,
    # ⛔ migrace — jen `with_expression` v `_get_tdd_stats`). Mimo ten dotaz
    # je None. Viz `services/bolus_calculator_service._get_tdd_stats`.
    tz_pacienta: Mapped[Optional[str]] = query_expression()
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
