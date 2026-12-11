"""user_profiles.locale — per-user jazyk UI/reportů (P-05).

i18n vrstva (utils/i18n.py) rozhoduje jazyk zpráv v pořadí: explicitní > profil
(tento sloupec) > Accept-Language > čeština (kompatibilní default). Tento sloupec
nese jazyk preferovaný uživatelem; mobil ho plní přes PUT /profile. Podporujeme
jen "cs"/"en".

Přidává jeden nullable sloupec:
  - locale : VARCHAR(10) nullable — kód jazyka ("cs"/"en"). NULL (všichni
             stávající uživatelé) i nepodporovaná hodnota → resolve_locale
             spadne na Accept-Language a nakonec na češtinu, takže chování
             současného českého uživatele je BEZE ZMĚNY.

Additivní migrace — jen add_column (nullable, bez server_default). Z existujících
dat se NIC nemění (staré řádky dostanou locale = NULL). Downgrade = drop.

Revision ID: 0051
Revises: 0050
Create Date: 2026-07-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("locale", sa.String(length=10), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "locale")
