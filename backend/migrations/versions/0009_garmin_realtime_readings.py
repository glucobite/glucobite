"""Add garmin_realtime_readings table

Revision ID: 0009
Revises: 0008
Create Date: 2026-04-03
"""
from alembic import op
import sqlalchemy as sa

revision = '0009'
down_revision = '0008'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'garmin_realtime_readings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('heart_rate', sa.Integer(), nullable=True),
        sa.Column('body_battery', sa.Integer(), nullable=True),
        sa.Column('stress', sa.Integer(), nullable=True),
        sa.Column('steps', sa.Integer(), nullable=True),
        sa.Column('source', sa.String(length=50), nullable=False, server_default='garmin_ciq'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_garmin_rt_user_timestamp', 'garmin_realtime_readings', ['user_id', 'timestamp'])


def downgrade():
    op.drop_index('ix_garmin_rt_user_timestamp')
    op.drop_table('garmin_realtime_readings')
