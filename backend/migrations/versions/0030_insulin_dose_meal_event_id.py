"""Sprint 7 FIX-4: insulin_doses.meal_event_id for IOB pairing

Adds nullable FK so a bolus can be linked to a specific meal_event.
suggest_dose() then splits IOB into matched (linked to past meals)
and free (unlinked corrections) — only the free portion is subtracted
when recommending a dose for a new meal.

Revision ID: 0030
Revises: 0029
Create Date: 2026-04-17
"""
from alembic import op
import sqlalchemy as sa

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "insulin_doses",
        sa.Column("meal_event_id", sa.Integer(), nullable=True),
    )
    op.create_foreign_key(
        "fk_insulin_doses_meal_event_id",
        "insulin_doses",
        "meal_events",
        ["meal_event_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        "ix_insulin_doses_meal_event_id",
        "insulin_doses",
        ["meal_event_id"],
    )


def downgrade() -> None:
    op.drop_index("ix_insulin_doses_meal_event_id", table_name="insulin_doses")
    op.drop_constraint(
        "fk_insulin_doses_meal_event_id", "insulin_doses", type_="foreignkey"
    )
    op.drop_column("insulin_doses", "meal_event_id")
