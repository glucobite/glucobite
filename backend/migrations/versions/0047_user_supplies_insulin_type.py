"""user_supplies.insulin_type — rozlišení KRÁTKÝ (rapid) / DLOUHÝ (long) inzulín.

Uživatel chce u inzulínové zásoby rozlišit krátký (bolus) vs dlouhý (bazál), aby
„vydrží ~X dní" počítalo ze spotřeby TOHO typu (napojení na reálné dávky daného
typu z appky), ne z celkového avg TDD.

Přidává jeden nullable sloupec:
  - insulin_type : VARCHAR(20) nullable — 'rapid' | 'long'. NULL u senzorů a u
                   starých zásob (zpětná kompatibilita) → days_left fallbackne na
                   celkovou avg TDD (nerozbít historii).

Additivní migrace — jen add_column (nullable, bez server_default). Z existujících
dat se NIC nemění (staré řádky dostanou insulin_type = NULL). Downgrade = drop.

Revision ID: 0047
Revises: 0046
Create Date: 2026-07-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_supplies",
        sa.Column("insulin_type", sa.String(length=20), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_supplies", "insulin_type")
