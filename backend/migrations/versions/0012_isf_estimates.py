"""Add isf_estimates table

Revision ID: 0012
Revises: 0011
Create Date: 2026-04-06
"""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'isf_estimates',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('time_block', sa.String(length=20), nullable=False),
        sa.Column('isf_value', sa.Float(), nullable=False),
        sa.Column('confidence_score', sa.String(length=10), nullable=False),
        sa.Column('sample_count', sa.Integer(), nullable=False),
        sa.Column('avg_cgm_drop', sa.Float(), nullable=True),
        sa.Column('avg_dose', sa.Float(), nullable=True),
        sa.Column('calculated_at', sa.DateTime(timezone=True), server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', 'date', 'time_block', name='uq_isf_user_date_block'),
    )
    op.create_index('ix_isf_user_date', 'isf_estimates', ['user_id', 'date'])


def downgrade():
    op.drop_table('isf_estimates')
