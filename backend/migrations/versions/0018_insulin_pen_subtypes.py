"""M236b: insulin_pen_subtypes — per-pero mapování insulin_name → IOB subtype

Revision ID: 0018
Revises: 0017
Create Date: 2026-04-09

M236b: Refactor IOB subtypů z globálního user_profiles.rapid_insulin_subtype
na per-pero mapování. Nová tabulka insulin_pen_subtypes umožňuje mít dvě rapid
pera s různými inzulíny (např. NovoRapid + Fiasp experimentálně).

Důvod:
  M236 uložil rapid_insulin_subtype do user_profiles (jedno globální nastavení).
  Špatná architektura — pacient může mít:
    "NovoPen 6"      → Fiasp (DIA=240, peak=55)
    "NovoPen AC4R72" → Fiasp (DIA=240, peak=55)
    Budoucí pero     → NovoRapid (DIA=300, peak=75)
  Správné řešení: pero (insulin_name) → subtype → IOB params.

Změny:
  1. CREATE TABLE insulin_pen_subtypes (user_id, insulin_name, insulin_subtype, ...)
     UNIQUE (user_id, insulin_name)
  2. DROP COLUMN user_profiles.rapid_insulin_subtype (přidáno v 0017 — rušíme)

Validní hodnoty insulin_subtype:
  novorapid, aspart, humalog, lispro, apidra, glulisine, fiasp, lyumjev, other

Downgrade (reversible):
  DROP TABLE insulin_pen_subtypes
  ADD COLUMN user_profiles.rapid_insulin_subtype VARCHAR(50) NULL
"""
from alembic import op
import sqlalchemy as sa

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade():
    # 1. Nová tabulka per-pero mapování
    op.create_table(
        'insulin_pen_subtypes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('user_id', sa.Integer(), nullable=False),
        sa.Column('insulin_name', sa.String(length=200), nullable=False),
        sa.Column('insulin_subtype', sa.String(length=50), nullable=False),
        sa.Column(
            'created_at', sa.DateTime(timezone=True),
            server_default=sa.text('now()'), nullable=False
        ),
        sa.Column(
            'updated_at', sa.DateTime(timezone=True),
            server_default=sa.text('now()'), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ['user_id'], ['users.id'],
            name='fk_insulin_pen_subtypes_user_id',
            ondelete='CASCADE',
        ),
        sa.PrimaryKeyConstraint('id', name='pk_insulin_pen_subtypes'),
        sa.UniqueConstraint(
            'user_id', 'insulin_name',
            name='uq_insulin_pen_subtypes_user_name',
        ),
    )
    op.create_index(
        'ix_insulin_pen_subtypes_user_id',
        'insulin_pen_subtypes',
        ['user_id'],
    )

    # 2. Odebrat sloupec z user_profiles (přidán v 0017, nyní přesouváme)
    op.drop_column('user_profiles', 'rapid_insulin_subtype')


def downgrade():
    # 1. Obnovit sloupec v user_profiles (nullable — žádná data se neztratí kriticky)
    op.add_column(
        'user_profiles',
        sa.Column('rapid_insulin_subtype', sa.String(length=50), nullable=True),
    )
    # 2. Drop tabulky per-pero mapování
    op.drop_index('ix_insulin_pen_subtypes_user_id', table_name='insulin_pen_subtypes')
    op.drop_table('insulin_pen_subtypes')
