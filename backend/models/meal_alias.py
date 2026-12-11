from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class MealAlias(Base):
    """
    Search aliases — 'kase', 'oatmeal' finds 'Ovesná kaše'.

    Note: No user_id here (intentional).
    Access is always via Meal.user_id — an alias without a meal cannot exist.
    FK meal_id + CASCADE DELETE ensures per-user isolation.
    In multi-user queries: always JOIN Meal WHERE Meal.user_id == current_user.id.
    """

    __tablename__ = "meal_aliases"
    __table_args__ = (
        Index("ix_meal_aliases_meal_id", "meal_id"),
        Index("ix_meal_aliases_normalized", "alias_normalized"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    meal_id: Mapped[int] = mapped_column(
        ForeignKey("meals.id", ondelete="CASCADE"), nullable=False
    )
    alias: Mapped[str] = mapped_column(String(255), nullable=False)
    alias_normalized: Mapped[str] = mapped_column(String(255), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
