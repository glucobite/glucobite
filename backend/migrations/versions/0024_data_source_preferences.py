"""M293: data_source_preferences JSONB in user_profiles

Revision ID: 0024
Revises: 0023
Create Date: 2026-04-13
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles",
        sa.Column("data_source_preferences", postgresql.JSONB(), server_default="{}", nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "data_source_preferences")
