"""M236: rapid_insulin_subtype do user_profiles — IOB lookup table per subtype

Revision ID: 0017
Revises: 0016
Create Date: 2026-04-09

M236: Přidá nullable VARCHAR(50) sloupec rapid_insulin_subtype do user_profiles.
Umožňuje uživateli explicitně nastavit typ rychlého inzulínu (fiasp/novorapid/humalog/…)
místo detekce z insulin_doses.insulin_name (která selhávala pro pera pojmenovaná
"NovoPen 6", "NovoPen AC4R72" atd.).

IOB model pak použije správné DIA/peak parametry:
  - fiasp:    DIA=240 min, peak=55 min
  - novorapid: DIA=300 min, peak=75 min
  - humalog:  DIA=270 min, peak=65 min
  - apidra:   DIA=255 min, peak=60 min
  - lyumjev:  DIA=240 min, peak=50 min

Downgrade: DROP COLUMN (bezpečné — nullable, žádná FK závislost).
"""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        'user_profiles',
        sa.Column('rapid_insulin_subtype', sa.String(length=50), nullable=True),
    )


def downgrade():
    op.drop_column('user_profiles', 'rapid_insulin_subtype')
