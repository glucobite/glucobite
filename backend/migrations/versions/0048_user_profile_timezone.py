"""user_profiles.timezone — per-user IANA timezone (P-04).

Systém dosud počítal reporty, statistiky i část alertů natvrdo v Europe/Prague.
Tento sloupec nese IANA zónu uživatele (např. "Europe/Prague", "Europe/London");
mobil ji plní z OS zóny zařízení přes PUT /profile.

Přidává jeden nullable sloupec:
  - timezone : VARCHAR(64) nullable — IANA název zóny. NULL (všichni stávající
               uživatelé) i nevalidní hodnota → čtení fallbackne na
               Europe/Prague (utils.time_utils.safe_zoneinfo), takže chování
               současného pražského uživatele je BEZE ZMĚNY.

Additivní migrace — jen add_column (nullable, bez server_default). Z existujících
dat se NIC nemění (staré řádky dostanou timezone = NULL). Downgrade = drop.

Revision ID: 0048
Revises: 0047
Create Date: 2026-07-10
"""
from alembic import op
import sqlalchemy as sa

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("timezone", sa.String(length=64), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "timezone")
