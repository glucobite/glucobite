"""Add garmin_daily_data table for Flutter direct push

Revision ID: 0006
Revises: 0005
Create Date: 2026-04-03
"""
from alembic import op
import sqlalchemy as sa

revision = '0006'
down_revision = '0005'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'garmin_daily_data',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('steps', sa.Integer(), nullable=True),
        sa.Column('step_goal', sa.Integer(), nullable=True),
        sa.Column('body_battery_high', sa.Integer(), nullable=True),
        sa.Column('body_battery_low', sa.Integer(), nullable=True),
        sa.Column('avg_stress', sa.Integer(), nullable=True),
        sa.Column('max_stress', sa.Integer(), nullable=True),
        sa.Column('sleep_duration_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_score', sa.Integer(), nullable=True),
        sa.Column('deep_sleep_seconds', sa.Integer(), nullable=True),
        sa.Column('light_sleep_seconds', sa.Integer(), nullable=True),
        sa.Column('rem_sleep_seconds', sa.Integer(), nullable=True),
        sa.Column('resting_heart_rate', sa.Integer(), nullable=True),
        sa.Column('avg_spo2', sa.Float(), nullable=True),
        sa.Column('calories', sa.Integer(), nullable=True),
        sa.Column('source', sa.String(50), nullable=False, server_default='flutter_direct'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'date', name='uq_garmin_daily_user_date'),
    )


def downgrade():
    op.drop_table('garmin_daily_data')
