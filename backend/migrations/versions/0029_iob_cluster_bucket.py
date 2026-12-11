"""M312a: iob_cluster_bucket in meal_protocols

IOB context bucket (low/medium/high) for MIDI cluster filtering.
Backfilled from existing iob_before values.

Revision ID: 0029
Revises: 0028
Create Date: 2026-04-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("meal_protocols",
        sa.Column("iob_cluster_bucket", sa.String(10), nullable=True))

    # Backfill from existing iob_before
    op.execute("""
        UPDATE meal_protocols SET iob_cluster_bucket = CASE
            WHEN iob_before IS NULL THEN NULL
            WHEN iob_before < 0.5 THEN 'low'
            WHEN iob_before < 2.0 THEN 'medium'
            ELSE 'high'
        END
    """)

    op.create_index("ix_meal_protocols_iob_bucket", "meal_protocols",
                     ["meal_id", "user_id", "iob_cluster_bucket"])


def downgrade() -> None:
    op.drop_index("ix_meal_protocols_iob_bucket", table_name="meal_protocols")
    op.drop_column("meal_protocols", "iob_cluster_bucket")
