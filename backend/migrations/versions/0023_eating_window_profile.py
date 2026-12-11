"""Add eating_window_start/end to user_profiles

Revision ID: 0023
Revises: 0022
Create Date: 2026-04-13
"""

from alembic import op
import sqlalchemy as sa

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles", sa.Column("eating_window_start", sa.Float(), nullable=True))
    op.add_column("user_profiles", sa.Column("eating_window_end", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "eating_window_end")
    op.drop_column("user_profiles", "eating_window_start")
