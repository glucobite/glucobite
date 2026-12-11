"""Sprint 9 FIX-3: partial index on insulin_doses(user_id, meal_event_id)

The IOB matched/free split in bolus_calculator_service._compute_matched_iob
queries rapid doses with meal_event_id IS NOT NULL in a 5h window. Without
an index, the filter runs as a heap scan for every /suggest call. With a
partial index over user_id + meal_event_id (WHERE meal_event_id IS NOT NULL)
the existence probe is effectively constant time and the main scan walks
only the paired rows.

Revision ID: 0031
Revises: 0030
Create Date: 2026-04-17
"""
from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "CREATE INDEX IF NOT EXISTS ix_insulin_doses_user_meal_event "
        "ON insulin_doses (user_id, meal_event_id) "
        "WHERE meal_event_id IS NOT NULL"
    )


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_insulin_doses_user_meal_event")
