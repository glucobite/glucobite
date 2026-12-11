"""M311a: isf_manual in user_profiles

Manual ISF override (from endocrinologist). NULL = use computed or Rule of 100.

Revision ID: 0028
Revises: 0027
Create Date: 2026-04-16
"""
from alembic import op
import sqlalchemy as sa

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("user_profiles",
        sa.Column("isf_manual", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "isf_manual")
