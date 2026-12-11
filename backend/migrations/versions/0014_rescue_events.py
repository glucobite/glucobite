"""Add rescue_events table — léčba hypoglykémie

Revision ID: 0014
Revises: 0013
Create Date: 2026-04-08

Tabulka pro záznamy léčby hypo.
Pseudojednotky (kostky/lžičky) — NIKDY gramy sacharidů.
Párování s hypo_event_id (logické ID z detect_hypo_events, ne FK).
"""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'rescue_events',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('timestamp', sa.DateTime(timezone=True), nullable=False),
        sa.Column('unit_type', sa.String(length=20), nullable=True),
        sa.Column('amount', sa.Numeric(precision=4, scale=1), nullable=True),
        sa.Column('note', sa.String(length=200), nullable=True),
        sa.Column('hypo_event_id', sa.Integer(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index(
        'ix_rescue_events_user_timestamp',
        'rescue_events',
        ['user_id', 'timestamp'],
    )


def downgrade():
    op.drop_index('ix_rescue_events_user_timestamp', table_name='rescue_events')
    op.drop_table('rescue_events')
