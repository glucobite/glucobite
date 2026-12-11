"""user_profiles — účet/identita pole (U4/D1) + per-user carbs strop (D2).

Rozděluje „profil" na ÚČET/IDENTITU vs KLINICKÝ profil (feedback 2026-07-11, U4).
Identita se ukládá na user_profiles (users tabulka nese jen login: email/username/
hashed_password). Přidáváme jméno/příjmení/adresu, ať má účet co editovat, a
per-user bezpečnostní strop sacharidů na jídlo (dřív hardcode 500 g).

Přidává čtyři sloupce (všechny additivně, existující data se NEMĚNÍ):
  - first_name  : VARCHAR(100) nullable — křestní jméno (účet/identita, D1).
  - last_name   : VARCHAR(100) nullable — příjmení (účet/identita, D1).
  - address     : VARCHAR(255) nullable — adresa (účet/identita, D1).
  - carbs_max_g : INTEGER server_default 500 — max. sacharidy na jídlo (D2).
                  Nahrazuje hardcode `le=500` ve validaci jídel per-user hodnotou;
                  stávající řádky dostanou 500 (server_default), takže chování
                  současného uživatele je BEZE ZMĚNY.

first_name/last_name/address jsou nullable (vyplnění dobrovolné, mirror ostatních
profilových polí — NULL u všech stávajících uživatelů). carbs_max_g má
server_default "500", takže i staré řádky rovnou platí 500 g.

Downgrade = drop všech čtyř sloupců.

Revision ID: 0052
Revises: 0051
Create Date: 2026-07-11
"""
from alembic import op
import sqlalchemy as sa

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "user_profiles",
        sa.Column("first_name", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "user_profiles",
        sa.Column("last_name", sa.String(length=100), nullable=True),
    )
    op.add_column(
        "user_profiles",
        sa.Column("address", sa.String(length=255), nullable=True),
    )
    op.add_column(
        "user_profiles",
        sa.Column(
            "carbs_max_g",
            sa.Integer(),
            nullable=True,
            server_default="500",
        ),
    )


def downgrade() -> None:
    op.drop_column("user_profiles", "carbs_max_g")
    op.drop_column("user_profiles", "address")
    op.drop_column("user_profiles", "last_name")
    op.drop_column("user_profiles", "first_name")
