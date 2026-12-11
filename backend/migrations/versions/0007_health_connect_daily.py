"""Add health_connect_daily table

Revision ID: 0007
Revises: 0006
Create Date: 2026-04-03
"""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'health_connect_daily',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        # Steps
        sa.Column('steps', sa.Integer(), nullable=True),
        # Sleep
        sa.Column('sleep_duration_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_deep_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_rem_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_light_seconds', sa.Integer(), nullable=True),
        # Heart rate
        sa.Column('resting_heart_rate', sa.Integer(), nullable=True),
        sa.Column('avg_heart_rate', sa.Integer(), nullable=True),
        # SpO2
        sa.Column('avg_spo2', sa.Float(), nullable=True),
        # Calories
        sa.Column('calories', sa.Integer(), nullable=True),
        # Metadata
        sa.Column('data_sources', sa.String(500), nullable=True),
        sa.Column('source', sa.String(50), nullable=False, server_default='health_connect'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'date', name='uq_health_connect_daily_user_date'),
    )
    op.create_index('ix_health_connect_daily_user_date', 'health_connect_daily', ['user_id', 'date'])


def downgrade():
    op.drop_index('ix_health_connect_daily_user_date')
    op.drop_table('health_connect_daily')
