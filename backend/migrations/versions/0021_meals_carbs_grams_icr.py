"""M281: meals.carbs_grams + user_profiles.icr — hybridni sacharidy vstup

Revision ID: 0021
Revises: 0020
Create Date: 2026-04-12

meals.carbs_grams: volitelne gramy sacharidu v katalogu jidel (MIDI funguje i bez).
user_profiles.icr: Insulin-to-Carb Ratio (nullable, fallback na 500/TDD).

Ref: docs/phase4/PERSONA-INSULIN-ASSISTANT.md §9.3, D-BC-001
"""

from alembic import op
import sqlalchemy as sa

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("meals", sa.Column("carbs_grams", sa.Float(), nullable=True))
    op.add_column("user_profiles", sa.Column("icr", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("user_profiles", "icr")
    op.drop_column("meals", "carbs_grams")
