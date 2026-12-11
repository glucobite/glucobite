"""Add user_profiles table — pacientský profil (váha, výška, typ inzulínu, HbA1c)

Revision ID: 0015
Revises: 0014
Create Date: 2026-04-09

M213: Fyzické údaje pacienta pro výpočet TDD/kg a výběr správného IOB modelu.
Všechny sloupce krom user_id jsou nullable — vyplnění je dobrovolné.
UNIQUE constraint na user_id zajišťuje maximálně 1 profil per user.
"""
from alembic import op
import sqlalchemy as sa

revision = '0015'
down_revision = '0014'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'user_profiles',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('weight_kg', sa.Float(), nullable=True),
        sa.Column('height_cm', sa.Float(), nullable=True),
        sa.Column('birth_date', sa.Date(), nullable=True),
        sa.Column('diabetes_onset_date', sa.Date(), nullable=True),
        sa.Column('insulin_type', sa.String(length=50), nullable=True),
        sa.Column('target_low', sa.Float(), nullable=True, server_default='3.9'),
        sa.Column('target_high', sa.Float(), nullable=True, server_default='10.0'),
        sa.Column('lab_hba1c', sa.Float(), nullable=True),
        sa.Column('lab_hba1c_date', sa.Date(), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True),
                  server_default=sa.text('now()'), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True),
                  server_default=sa.text('now()'), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_user_profiles_user_id'),
    )


def downgrade():
    op.drop_table('user_profiles')
