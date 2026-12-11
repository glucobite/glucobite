"""M310c: target_postmeal in user_profiles

Post-meal target CGM (2-3h after meal). Used for correction calculation.
NULL = fallback to (target_low + target_high) / 2.

Revision ID: 0027
Revises: 0026
Create Date: 2026-04-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles",
        sa.Column("target_postmeal", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "target_postmeal")
