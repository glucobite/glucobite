"""Add garmin_connections table

Revision ID: 0004
Revises: 0003
Create Date: 2026-03-30
"""
from alembic import op
import sqlalchemy as sa

revision = '0004'
down_revision = '0003'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'garmin_connections',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('garmin_email', sa.String(length=255), nullable=False),
        sa.Column('garmin_token_json', sa.Text(), nullable=False),
        sa.Column('is_active', sa.Boolean(), nullable=False, server_default='true'),
        sa.Column('last_sync_at', sa.DateTime(timezone=True), nullable=True),
        # Daily summary — all nullable
        sa.Column('steps', sa.Integer(), nullable=True),
        sa.Column('step_goal', sa.Integer(), nullable=True),
        sa.Column('body_battery_charged', sa.Integer(), nullable=True),
        sa.Column('body_battery_drained', sa.Integer(), nullable=True),
        sa.Column('body_battery_highest', sa.Integer(), nullable=True),
        sa.Column('body_battery_lowest', sa.Integer(), nullable=True),
        sa.Column('avg_stress', sa.Integer(), nullable=True),
        sa.Column('max_stress', sa.Integer(), nullable=True),
        sa.Column('sleep_duration_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_score', sa.Integer(), nullable=True),
        sa.Column('sleep_deep_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_light_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_rem_seconds', sa.Integer(), nullable=True),
        sa.Column('sleep_awake_seconds', sa.Integer(), nullable=True),
        sa.Column('avg_spo2', sa.Float(), nullable=True),
        sa.Column('avg_heart_rate', sa.Integer(), nullable=True),
        sa.Column('resting_heart_rate', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_garmin_connections_user_id', 'garmin_connections', ['user_id'], unique=True)


def downgrade():
    op.drop_index('ix_garmin_connections_user_id')
    op.drop_table('garmin_connections')
