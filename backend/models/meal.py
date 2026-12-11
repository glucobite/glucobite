from datetime import datetime
from typing import Optional

from sqlalchemy import (
    CheckConstraint,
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


class Meal(Base):
    __tablename__ = "meals"
    __table_args__ = (
        Index("ix_meals_user_id", "user_id"),
        Index("ix_meals_name_normalized", "name_normalized"),
        Index("ix_meals_category_id", "category_id"),
        UniqueConstraint("user_id", "key", name="uq_meals_user_key"),
        CheckConstraint("char_length(name) >= 2", name="ck_meals_name_min"),
        CheckConstraint("char_length(name) <= 255", name="ck_meals_name_max"),
        CheckConstraint("key ~ '^[a-z0-9_]+$'", name="ck_meals_key_format"),
        CheckConstraint(
            "default_portion_value >= 0.01 AND default_portion_value <= 2000",
            name="ck_meals_portion_range",
        ),
        # Původ musí být čitelný — 'both' sem NEPATŘÍ (řádek má vždy jeden
        # původ; 'both' je až závěr porovnání s měřením).
        CheckConstraint(
            "second_rise_source IS NULL OR second_rise_source IN ('declared', 'detected')",
            name="ck_meals_second_rise_source",
        ),
        # Meze zdůvodněné v services/delayed_absorption.DECLARED_DELAY_*.
        CheckConstraint(
            "second_rise_delay_min IS NULL OR "
            "(second_rise_delay_min >= 20 AND second_rise_delay_min <= 300)",
            name="ck_meals_second_rise_delay_range",
        ),
        # T2-B (migrace 0095): meze NOVÝCH výživových sloupců. NULL = nevím.
        CheckConstraint("kcal IS NULL OR kcal >= 0", name="ck_meals_kcal_nonneg"),
        CheckConstraint(
            "protein_g IS NULL OR protein_g >= 0", name="ck_meals_protein_nonneg"
        ),
        CheckConstraint("fat_g IS NULL OR fat_g >= 0", name="ck_meals_fat_nonneg"),
        CheckConstraint("fiber_g IS NULL OR fiber_g >= 0", name="ck_meals_fiber_nonneg"),
        CheckConstraint(
            "portion_grams IS NULL OR portion_grams > 0",
            name="ck_meals_portion_grams_pos",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    category_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("meal_categories.id", ondelete="SET NULL")
    )
    # Snapshot so the event history stays readable even if category is deleted
    category_snapshot: Mapped[Optional[str]] = mapped_column(String(100))
    key: Mapped[str] = mapped_column(String(100), nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    name_normalized: Mapped[str] = mapped_column(String(255), nullable=False)
    default_portion_unit: Mapped[str] = mapped_column(
        String(50), default="porce", nullable=False
    )
    default_portion_value: Mapped[float] = mapped_column(default=1.0, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(String(1000))
    carbs_grams: Mapped[Optional[float]] = mapped_column(Float, nullable=True)  # M281

    # ── T2-B (2026-09-29, migrace 0095): makroživiny — O4a A ────────────────
    # Hodnoty NA VÝCHOZÍ PORCI (`default_portion_value` × `default_portion_unit`),
    # přesně jako `carbs_grams`. Všechno volitelné: NULL = „nevím" (DK11),
    # ⛔ nikdy 0 za neznámé — 0 je platná ZNÁMÁ hodnota.
    # ⛔ Do výpočtu dávky NEVSTUPUJE (bolus router čte jen porci + carbs_grams;
    #    hlídá tests/test_t2b_makra_katalog_2026_09_29.py).
    kcal: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    protein_g: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fat_g: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    fiber_g: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Kolik gramů váží výchozí porce u jednotek ks/porce (u `g` = velikost porce).
    portion_grams: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Původ položky: 'manual' | 'import' | 'barcode' | 'food_db'; NULL = neznámý
    # (vše před 0095 a staré APK). Import katalogu (T1-34) zapisuje 'import'.
    source: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)

    # ── Pizza efekt zadaný UŽIVATELEM (2026-08-07, migrace 0072) ─────────────
    # Automatická detekce chce ≥3 vyhodnocené protokoly NA JEDNO jídlo. Kdo má
    # pizzu rozepsanou po pizzeriích (a má na to právo — jiné těsto, jiná
    # velikost), ten se toho prahu nedočká a appka mlčí, i když uživatel
    # dávno ví, že „po hodině je nutné kompenzovat znovu". Tohle je místo,
    # kam se to jeho vědění dá zapsat.
    #
    # ⛔ Do VÝŠE dávky nevstupuje. Rozbor: services/delayed_absorption.py.
    #
    # NULL = uživatel se nevyjádřil; False = vědomě říká „tohle jídlo ho nemá".
    # Ten rozdíl je informace, ne kosmetika — proto Optional[bool], ne bool.
    second_rise_declared: Mapped[Optional[bool]] = mapped_column(nullable=True)
    # Za jak dlouho po jídle. Meze hlídá services/delayed_absorption.
    second_rise_delay_min: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Původ ULOŽENÉ hodnoty: 'declared' = napsal uživatel, 'detected' = uživatel
    # přijal číslo naměřené aplikací. Stejný jazyk jako rescue_events.carbs_source
    # ("hodnota bez kontextu lže").
    second_rise_source: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    second_rise_declared_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Naměřený stav, který už uživatel VIDĚL a rozhodl se ho nepřijmout.
    # Brání tomu, aby se ten samý rozpor hlásil donekonečna. Záporné hodnoty
    # jsou sentinely (viz delayed_absorption._review_key).
    second_rise_reviewed_delay_min: Mapped[Optional[int]] = mapped_column(
        Integer, nullable=True
    )
    second_rise_reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # 2026-09-23 (migrace 0087): fotka POLOŽKY KATALOGU na serveru — stejný
    # vzor jako `meal_events.photo_path` (F5). Relativní cesta pod upload_dir
    # (`{user_id}/meals/{meal_id}.webp`), nastavuje ji POST /meals/{id}/photo.
    # NULL = bez fotky. Přání majitele: katalog se synchronizuje CELÝ, i s fotkami.
    photo_path: Mapped[Optional[str]] = mapped_column(String(500))

    is_favorite: Mapped[bool] = mapped_column(default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
