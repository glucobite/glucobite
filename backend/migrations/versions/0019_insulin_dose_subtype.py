"""M236c: insulin_doses.insulin_subtype — IOB subtype uložen přímo u každé dávky

Revision ID: 0019
Revises: 0018
Create Date: 2026-04-09

M236c: Per-dose IOB subtype — subtype se uloží v okamžiku vytvoření dávky.
Motivace: Kazeta v peru se může měnit — v různých časech může mít
stejné pero různý inzulín. insulin_pen_subtypes zůstává jako "aktuální
nastavení pera" = výchozí hodnota pro nové dávky; insulin_doses.insulin_subtype
je trvalý záznam subtypů konkrétní dávky.

Priorita při IOB výpočtu (po M236c):
  1. dose.insulin_subtype (uloženo per-dávka) ← nejvyšší priorita
  2. pen_subtypes[dose.insulin_name] (insulin_pen_subtypes tabulka)
  3. _detect_subtype_from_name(insulin_name) (substring detekce)
  4. FIASP_NAMES legacy pojistka (zachována — nemazat)
  5. DIA=300/peak=75 default (NovoRapid)

Backfill SQL (spustit ručně po migraci):
  UPDATE insulin_doses d
  SET insulin_subtype = s.insulin_subtype
  FROM insulin_pen_subtypes s
  WHERE d.user_id = s.user_id
    AND d.insulin_name = s.insulin_name
    AND d.insulin_subtype IS NULL;

Downgrade (reversible):
  DROP COLUMN insulin_doses.insulin_subtype
"""
from alembic import op
import sqlalchemy as sa

revision = '0019'
down_revision = '0018'
branch_labels = None
depends_on = None


def upgrade():
    # Přidat insulin_subtype do insulin_doses — nullable (historické dávky nemají hodnotu)
    op.add_column(
        'insulin_doses',
        sa.Column('insulin_subtype', sa.String(length=50), nullable=True),
    )


def downgrade():
    op.drop_column('insulin_doses', 'insulin_subtype')
