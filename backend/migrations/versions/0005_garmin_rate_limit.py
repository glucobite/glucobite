"""Add rate_limited_until to garmin_connections

Revision ID: 0005
Revises: 0004
Create Date: 2026-03-31
"""
from alembic import op
import sqlalchemy as sa

revision = '0005'
down_revision = '0004'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'garmin_connections',
        sa.Column('rate_limited_until', sa.DateTime(timezone=True), nullable=True),
    )


def downgrade():
    op.drop_column('garmin_connections', 'rate_limited_until')
