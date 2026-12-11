"""Add meal_responses and missed_bolus_events tables

Revision ID: 0011
Revises: 0010
Create Date: 2026-04-06
"""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'meal_responses',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('meal_event_id', sa.Integer(), nullable=False),
        sa.Column('baseline_cgm', sa.Float(), nullable=True),
        sa.Column('auc_value', sa.Float(), nullable=True),
        sa.Column('peak_value', sa.Float(), nullable=True),
        sa.Column('peak_time_min', sa.Integer(), nullable=True),
        sa.Column('cgm_coverage_pct', sa.Float(), nullable=True),
        sa.Column('is_clean', sa.Boolean(), server_default='true', nullable=False),
        sa.Column('bolus_timing_min', sa.Integer(), nullable=True),
        sa.Column('calculated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['meal_event_id'], ['meal_events.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'meal_event_id', name='uq_meal_response'),
    )
    op.create_index('ix_meal_responses_user', 'meal_responses', ['user_id', 'meal_event_id'])

    op.create_table(
        'missed_bolus_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('meal_event_id', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('cgm_rise_mmol', sa.Float(), nullable=False),
        sa.Column('severity', sa.String(length=10), nullable=False),
        sa.Column('confirmed', sa.Boolean(), server_default='false', nullable=False),
        sa.Column('calculated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.ForeignKeyConstraint(['meal_event_id'], ['meal_events.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'meal_event_id', name='uq_missed_bolus'),
    )
    op.create_index('ix_missed_bolus_user', 'missed_bolus_events', ['user_id', 'timestamp'])


def downgrade():
    op.drop_table('missed_bolus_events')
    op.drop_table('meal_responses')
