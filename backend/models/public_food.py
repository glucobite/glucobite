"""M304b: PublicFood model — centralized food database cache."""
from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, Float, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class PublicFood(Base):
    __tablename__ = "public_foods"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    # Identification
    barcode: Mapped[Optional[str]] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(500), nullable=False)
    name_cs: Mapped[Optional[str]] = mapped_column(String(500))
    brand: Mapped[Optional[str]] = mapped_column(String(300))

    # Nutrition per 100g
    carbs_per_100g: Mapped[Optional[float]] = mapped_column(Float)
    fat_per_100g: Mapped[Optional[float]] = mapped_column(Float)
    protein_per_100g: Mapped[Optional[float]] = mapped_column(Float)
    energy_kcal_per_100g: Mapped[Optional[float]] = mapped_column(Float)
    fiber_per_100g: Mapped[Optional[float]] = mapped_column(Float)
    sugar_per_100g: Mapped[Optional[float]] = mapped_column(Float)

    # Serving
    serving_size_g: Mapped[Optional[float]] = mapped_column(Float)
    serving_description: Mapped[Optional[str]] = mapped_column(String(200))

    # Source & quality
    source: Mapped[str] = mapped_column(String(20), nullable=False)
    source_id: Mapped[Optional[str]] = mapped_column(String(100))
    confidence: Mapped[str] = mapped_column(String(1), nullable=False, server_default="C")

    # Category
    category: Mapped[Optional[str]] = mapped_column(String(200))

    # Metadata
    last_fetched_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "barcode": self.barcode,
            "name": self.name,
            "name_cs": self.name_cs,
            "brand": self.brand,
            "carbs_per_100g": self.carbs_per_100g,
            "fat_per_100g": self.fat_per_100g,
            "protein_per_100g": self.protein_per_100g,
            "energy_kcal_per_100g": self.energy_kcal_per_100g,
            "fiber_per_100g": self.fiber_per_100g,
            "sugar_per_100g": self.sugar_per_100g,
            "serving_size_g": self.serving_size_g,
            "serving_description": self.serving_description,
            "source": self.source,
            "source_id": self.source_id,
            "confidence": self.confidence,
            "category": self.category,
        }
