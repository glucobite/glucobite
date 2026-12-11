"""Add health_connect_hr_readings table

Revision ID: 0008
Revises: 0007
Create Date: 2026-04-03
"""
from alembic import op
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'health_connect_hr_readings',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('heart_rate', sa.Integer(), nullable=False),
        sa.Column('source', sa.String(100), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'timestamp', name='uq_hc_hr_user_timestamp'),
    )
    op.create_index('ix_hc_hr_user_timestamp', 'health_connect_hr_readings', ['user_id', 'timestamp'])


def downgrade():
    op.drop_index('ix_hc_hr_user_timestamp')
    op.drop_table('health_connect_hr_readings')
