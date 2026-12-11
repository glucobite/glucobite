"""Add iob_timeline table

Revision ID: 0010
Revises: 0009
Create Date: 2026-04-06
"""
from alembic import op
import sqlalchemy as sa

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'iob_timeline',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('iob_value', sa.Float(), nullable=False),
        sa.Column('cgm_value', sa.Float(), nullable=True),
        sa.Column('active_doses', sa.Integer(), nullable=True),
        sa.Column('calculation_basis', sa.String(length=20), nullable=False, server_default='pen_scan'),
        sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'timestamp', name='uq_iob_user_timestamp'),
    )
    op.create_index('ix_iob_user_timestamp', 'iob_timeline', ['user_id', 'timestamp'])


def downgrade():
    op.drop_index('ix_iob_user_timestamp')
    op.drop_table('iob_timeline')
