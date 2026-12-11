from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class MealCategory(Base):
    """
    Categories as a SEPARATE TABLE — not strings.
    Ensures consistency: 'Snídaně' ≠ 'snídaně' ≠ 'snidane'.
    """

    __tablename__ = "meal_categories"
    __table_args__ = (
        Index("ix_meal_categories_user_id", "user_id"),
        UniqueConstraint("user_id", "name_normalized", name="uq_categories_user_name"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    name_normalized: Mapped[str] = mapped_column(String(100), nullable=False)
    color: Mapped[Optional[str]] = mapped_column(String(7))   # "#f59e0b"
    icon: Mapped[Optional[str]] = mapped_column(String(50))   # "🌅"
    sort_order: Mapped[int] = mapped_column(default=0, nullable=False)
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
